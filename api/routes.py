# -*- coding: utf-8 -*-
"""
API 路由模块
包含认证、对话、查询、画像、文档等所有接口
"""

import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, HTTPException, Depends, Request, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional

from api.auth import hash_password, verify_password, create_session, delete_session
from api.deps import get_current_user, get_mysql_store, require_admin
from utils.logger import logger

router = APIRouter()


# ==================== 请求/响应模型 ====================


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., max_length=100)
    password: str = Field(..., min_length=6, max_length=128)
    nickname: Optional[str] = Field(None, max_length=50)


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=6, max_length=128)


class CreateConversationRequest(BaseModel):
    title: Optional[str] = Field("新对话", max_length=200)


class UpdateConversationRequest(BaseModel):
    title: str = Field(..., max_length=200)


class QueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = None
    conversation_id: Optional[int] = None
    stream: bool = False


class StreamQueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = None


class DocumentRequest(BaseModel):
    content: str
    source: str = "manual"
    metadata: dict = {}


class ProfileRequest(BaseModel):
    category: str = Field(..., max_length=50)
    content: str = Field(..., max_length=500)


# ==================== 认证接口 ====================


@router.post("/api/auth/register")
async def register(
    req: RegisterRequest,
    mysql_store=Depends(get_mysql_store),
):
    """用户注册"""
    try:
        if mysql_store is None:
            raise HTTPException(status_code=503, detail="数据库未连接")

        # 检查用户名是否已存在
        existing = await mysql_store.execute_query(
            "SELECT id FROM users WHERE username = :username LIMIT 1",
            {"username": req.username},
        )
        if existing:
            raise HTTPException(status_code=400, detail="用户名已存在")

        # 检查邮箱是否已存在
        existing = await mysql_store.execute_query(
            "SELECT id FROM users WHERE email = :email LIMIT 1",
            {"email": req.email},
        )
        if existing:
            raise HTTPException(status_code=400, detail="邮箱已被注册")

        # 创建用户
        password_hashed = hash_password(req.password)
        nickname = req.nickname or req.username

        query = """
            INSERT INTO users (username, email, password_hash, nickname, role, status)
            VALUES (:username, :email, :password_hash, :nickname, 'user', 1)
        """
        await mysql_store.execute_query(query, {
            "username": req.username,
            "email": req.email,
            "password_hash": password_hashed,
            "nickname": nickname,
        })

        logger.info(f"用户注册成功: {req.username}")
        return {"message": "注册成功", "username": req.username}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"注册失败: {e}")
        raise HTTPException(status_code=500, detail=f"注册失败: {str(e)}")


@router.post("/api/auth/login")
async def login(
    req: LoginRequest,
    request: Request,
    mysql_store=Depends(get_mysql_store),
):
    """用户登录，返回 token"""
    try:
        if mysql_store is None:
            raise HTTPException(status_code=503, detail="数据库未连接")

        rows = await mysql_store.execute_query(
            "SELECT id, username, password_hash, status, deleted_at FROM users WHERE username = :username LIMIT 1",
            {"username": req.username},
        )
        if not rows:
            raise HTTPException(status_code=401, detail="用户名或密码错误")

        user = rows[0]

        if user["status"] != 1 or user["deleted_at"] is not None:
            raise HTTPException(status_code=403, detail="账号已被禁用")

        if not verify_password(req.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="用户名或密码错误")

        # 获取客户端信息
        ip_address = request.client.host if request.client else None
        user_agent = request.headers.get("User-Agent", "")[:500]

        # 创建会话
        token = await create_session(mysql_store, user["id"], ip_address, user_agent)

        logger.info(f"用户登录成功: {req.username}")
        return {
            "message": "登录成功",
            "token": token,
            "user": {
                "id": user["id"],
                "username": user["username"],
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"登录失败: {e}")
        raise HTTPException(status_code=500, detail=f"登录失败: {str(e)}")


@router.post("/api/auth/logout")
async def logout(
    request: Request,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """用户登出"""
    auth_header = request.headers.get("Authorization")
    token = auth_header[7:]
    await delete_session(mysql_store, token)
    return {"message": "登出成功"}


@router.get("/api/auth/me")
async def get_me(user: dict = Depends(get_current_user)):
    """获取当前用户信息"""
    return {
        "id": user["id"],
        "username": user["username"],
        "nickname": user["nickname"],
        "email": user["email"],
        "avatar_url": user["avatar_url"],
        "role": user["role"],
    }


@router.put("/api/auth/password")
async def change_password(
    req: ChangePasswordRequest,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """修改密码"""
    rows = await mysql_store.execute_query(
        "SELECT password_hash FROM users WHERE id = :id LIMIT 1",
        {"id": user["id"]},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="用户不存在")

    if not verify_password(req.old_password, rows[0]["password_hash"]):
        raise HTTPException(status_code=400, detail="原密码错误")

    new_hash = hash_password(req.new_password)
    await mysql_store.execute_query(
        "UPDATE users SET password_hash = :hash WHERE id = :id",
        {"hash": new_hash, "id": user["id"]},
    )

    return {"message": "密码修改成功"}


# ==================== 对话接口 ====================


@router.get("/api/conversations")
async def list_conversations(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """获取用户对话列表"""
    offset = (page - 1) * page_size
    rows = await mysql_store.execute_query(
        """SELECT id, title, message_count, created_at, updated_at
           FROM conversations
           WHERE user_id = :user_id
           ORDER BY updated_at DESC
           LIMIT :limit OFFSET :offset""",
        {"user_id": user["id"], "limit": page_size, "offset": offset},
    )

    count_rows = await mysql_store.execute_query(
        "SELECT COUNT(*) as total FROM conversations WHERE user_id = :user_id",
        {"user_id": user["id"]},
    )
    total = count_rows[0]["total"] if count_rows else 0

    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/api/conversations")
async def create_conversation(
    req: CreateConversationRequest,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """创建新对话"""
    title = req.title or "新对话"
    results = await mysql_store.execute_many([
        (
            """INSERT INTO conversations (user_id, title, message_count)
               VALUES (:user_id, :title, 0)""",
            {"user_id": user["id"], "title": title},
        ),
        ("SELECT LAST_INSERT_ID() as id", None),
    ])
    conv_id = results[1][0]["id"]

    return {"id": conv_id, "title": req.title or "新对话", "message_count": 0}


@router.get("/api/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """获取对话详情及消息"""
    conv_rows = await mysql_store.execute_query(
        """SELECT id, title, message_count, created_at, updated_at
           FROM conversations
           WHERE id = :id AND user_id = :user_id
           LIMIT 1""",
        {"id": conversation_id, "user_id": user["id"]},
    )
    if not conv_rows:
        raise HTTPException(status_code=404, detail="对话不存在")

    msg_rows = await mysql_store.execute_query(
        """SELECT id, role, content, sources, organized_sources, confidence, processing_time, created_at
           FROM messages
           WHERE conversation_id = :conv_id
           ORDER BY created_at ASC""",
        {"conv_id": conversation_id},
    )

    conversation = conv_rows[0]
    conversation["messages"] = msg_rows
    return conversation


@router.put("/api/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: int,
    req: UpdateConversationRequest,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """更新对话标题"""
    conv_rows = await mysql_store.execute_query(
        "SELECT id FROM conversations WHERE id = :id AND user_id = :user_id LIMIT 1",
        {"id": conversation_id, "user_id": user["id"]},
    )
    if not conv_rows:
        raise HTTPException(status_code=404, detail="对话不存在")

    await mysql_store.execute_query(
        "UPDATE conversations SET title = :title WHERE id = :id",
        {"title": req.title, "id": conversation_id},
    )
    return {"message": "更新成功"}


@router.delete("/api/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """删除对话及其关联的对话记忆文件"""
    conv_rows = await mysql_store.execute_query(
        "SELECT id FROM conversations WHERE id = :id AND user_id = :user_id LIMIT 1",
        {"id": conversation_id, "user_id": user["id"]},
    )
    if not conv_rows:
        raise HTTPException(status_code=404, detail="对话不存在")

    await mysql_store.execute_query(
        "DELETE FROM messages WHERE conversation_id = :id",
        {"id": conversation_id},
    )
    await mysql_store.execute_query(
        "DELETE FROM conversations WHERE id = :id",
        {"id": conversation_id},
    )

    # 删除对话记忆文件（前端以 conversation_id 作为 session_id）
    session_id = str(conversation_id)
    memory_dir = Path("memory") / session_id
    if memory_dir.exists():
        shutil.rmtree(memory_dir, ignore_errors=True)
        logger.info(f"已删除对话记忆目录: {memory_dir}")

    # 清理会话缓存
    _session_cache.pop(session_id, None)

    return {"message": "删除成功"}


# ==================== 查询接口 ====================


@router.post("/api/query")
async def query(
    req: QueryRequest,
    request: Request,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """普通查询（JSON 返回）"""
    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="服务未就绪")

    sid, session = _get_or_create_session(request, req.session_id, user["id"])

    result = await agent.process_query(
        req.query, user_id=user["id"], conversation_memory=session
    )

    # 保存消息到数据库
    await _save_messages(mysql_store, user["id"], sid, req.query, result, req.conversation_id, llm_client=agent.llm_client)

    return {
        "answer": result.answer,
        "sources": result.sources,
        "confidence": result.confidence,
        "query": result.query,
        "optimized_query": result.optimized_query,
        "retry_count": result.retry_count,
        "sub_queries_count": result.sub_queries_count,
        "processing_time": result.processing_time,
        "session_id": sid,
        "turn_count": session.meta.turn_count,
        "organized_sources": result.organized_sources,
    }


@router.get("/api/query/stream")
async def query_stream(
    query: str = Query(...),
    session_id: Optional[str] = Query(None),
    conversation_id: Optional[int] = Query(None),
    request: Request = None,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """流式查询（SSE 返回）"""
    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="服务未就绪")

    sid, session = _get_or_create_session(request, session_id, user["id"])

    async def event_generator():
        full_answer = ""
        sources = []
        organized_sources = {}
        confidence = 0.0
        processing_time = 0.0

        try:
            async for event in agent.process_query_stream(
                query, user_id=user["id"], conversation_memory=session
            ):
                event_type = event["event"]
                data = json.dumps(event["data"], ensure_ascii=False)
                yield f"event: {event_type}\ndata: {data}\n\n"

                if event_type == "token":
                    full_answer += event["data"]["content"]
                elif event_type == "sources":
                    sources = event["data"]["sources"]
                    organized_sources = event["data"].get("organized_sources", {})
                elif event_type == "done":
                    confidence = event["data"]["confidence"]
                    processing_time = event["data"]["processing_time"]
                    if event["data"].get("organized_sources"):
                        organized_sources = event["data"]["organized_sources"]

            # 保存消息到数据库
            from models.schemas import AnswerResult
            mock_result = AnswerResult(
                answer=full_answer,
                sources=sources,
                confidence=confidence,
                query=query,
                optimized_query=query,
                retry_count=0,
                sub_queries_count=0,
                processing_time=processing_time,
                organized_sources=organized_sources,
            )
            await _save_messages(mysql_store, user["id"], sid, query, mock_result, conversation_id, llm_client=agent.llm_client)

        except Exception as e:
            logger.error(f"流式查询异常: {e}")
            error_data = json.dumps({"message": str(e)}, ensure_ascii=False)
            yield f"event: error\ndata: {error_data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ==================== 用户画像接口 ====================


@router.get("/api/profiles")
async def list_profiles(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """获取用户画像列表"""
    rows = await mysql_store.execute_query(
        """SELECT id, category, content, created_at, updated_at
           FROM user_profiles
           WHERE user_id = :user_id
           ORDER BY category, created_at DESC""",
        {"user_id": user["id"]},
    )
    return {"items": rows}


@router.post("/api/profiles")
async def add_profile(
    req: ProfileRequest,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """添加用户画像条目"""
    query = """
        INSERT INTO user_profiles (user_id, category, content)
        VALUES (:user_id, :category, :content)
    """
    await mysql_store.execute_query(query, {
        "user_id": user["id"],
        "category": req.category,
        "content": req.content,
    })
    return {"message": "添加成功"}


@router.delete("/api/profiles/{profile_id}")
async def delete_profile(
    profile_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """删除用户画像条目"""
    rows = await mysql_store.execute_query(
        "SELECT id FROM user_profiles WHERE id = :id AND user_id = :user_id LIMIT 1",
        {"id": profile_id, "user_id": user["id"]},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="画像条目不存在")

    await mysql_store.execute_query(
        "DELETE FROM user_profiles WHERE id = :id",
        {"id": profile_id},
    )
    return {"message": "删除成功"}


# ==================== 文档/系统接口 ====================


@router.post("/api/documents")
async def add_documents(
    documents: list[DocumentRequest],
    request: Request,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """添加文档到知识库（仅管理员）"""
    await require_admin(user)

    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="服务未就绪")

    doc_list = [
        {"content": doc.content, "source": doc.source, "metadata": doc.metadata}
        for doc in documents
    ]
    doc_ids = await agent.add_documents(doc_list)

    return {
        "success": True,
        "message": f"成功添加 {len(doc_ids)} 个文档",
        "doc_ids": doc_ids,
    }


# ==================== 内部工具 ====================

# 会话缓存: session_id -> (user_id, ConversationMemory)
_session_cache: dict = {}


def _get_or_create_session(request, session_id: Optional[str], user_id: int):
    """获取或创建对话记忆会话"""
    from memory.conversation_memory import ConversationMemory
    agent = request.app.state.agent

    if session_id and session_id in _session_cache:
        cached_uid, session = _session_cache[session_id]
        if cached_uid == user_id:
            return session_id, session

    sid = session_id or uuid.uuid4().hex[:12]
    session = ConversationMemory(
        session_id=sid,
        llm_client=agent.llm_client,
    )
    _session_cache[sid] = (user_id, session)
    return sid, session


async def _save_messages(mysql_store, user_id: int, session_id: str, query: str, result, conversation_id: int = None, llm_client=None):
    """保存对话消息到数据库，并在后台提取用户画像"""
    try:
        if conversation_id:
            # 使用前端传来的对话 ID
            conv_id = conversation_id
        else:
            # 查找或创建对话记录
            conv_rows = await mysql_store.execute_query(
                """SELECT id FROM conversations
                   WHERE user_id = :user_id AND title = :title
                   ORDER BY updated_at DESC LIMIT 1""",
                {"user_id": user_id, "title": "新对话"},
            )

            if conv_rows:
                conv_id = conv_rows[0]["id"]
            else:
                # INSERT 和 LAST_INSERT_ID 必须在同一会话中执行
                insert_results = await mysql_store.execute_many([
                    (
                        "INSERT INTO conversations (user_id, title) VALUES (:user_id, :title)",
                        {"user_id": user_id, "title": "新对话"},
                    ),
                    ("SELECT LAST_INSERT_ID() as id", None),
                ])
                conv_id = insert_results[1][0]["id"]

        # 检查是否是第一条消息（用于后续生成标题）
        count_rows = await mysql_store.execute_query(
            "SELECT message_count FROM conversations WHERE id = :id LIMIT 1",
            {"id": conv_id},
        )
        is_first_message = count_rows and count_rows[0]["message_count"] == 0

        # 保存用户消息和助手消息（同一会话中批量执行）
        sources_json = json.dumps(result.sources, ensure_ascii=False) if result.sources else None
        organized_json = json.dumps(result.organized_sources, ensure_ascii=False) if result.organized_sources else None
        await mysql_store.execute_many([
            (
                """INSERT INTO messages (conversation_id, role, content)
                   VALUES (:conv_id, 'user', :content)""",
                {"conv_id": conv_id, "content": query},
            ),
            (
                """INSERT INTO messages (conversation_id, role, content, sources, organized_sources, confidence, processing_time)
                   VALUES (:conv_id, 'assistant', :content, :sources, :organized_sources, :confidence, :time)""",
                {
                    "conv_id": conv_id,
                    "content": result.answer,
                    "sources": sources_json,
                    "organized_sources": organized_json,
                    "confidence": result.confidence,
                    "time": result.processing_time,
                },
            ),
            (
                "UPDATE conversations SET message_count = message_count + 2 WHERE id = :id",
                {"id": conv_id},
            ),
        ])

        # 后台任务（不阻塞响应）
        if llm_client and result.answer:
            from core.profile_task import run_profile_extraction, run_title_generation
            run_profile_extraction(user_id, query, result.answer, llm_client, mysql_store)
            if is_first_message:
                run_title_generation(conv_id, query, llm_client)

    except Exception as e:
        logger.error(f"保存消息失败: {e}")
