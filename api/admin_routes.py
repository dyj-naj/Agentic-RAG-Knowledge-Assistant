# -*- coding: utf-8 -*-
"""
管理端 API 路由
提供用户管理、对话管理、知识库管理、系统统计等管理员接口
"""

import json
import os
import shutil
import tempfile
import uuid
import asyncio
from pathlib import Path
from fastapi import APIRouter, HTTPException, Depends, Query, Request, UploadFile, File
from pydantic import BaseModel, Field
from typing import Optional

from api.deps import get_current_user, get_mysql_store, require_admin
from config.settings import settings
from utils.logger import logger

admin_router = APIRouter(prefix="/api/admin", tags=["管理端"])


# ==================== 请求模型 ====================


class UpdateUserRequest(BaseModel):
    role: Optional[str] = Field(None, pattern="^(admin|user)$")
    status: Optional[int] = Field(None, ge=0, le=1)


class AddGlobalDocRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)
    source: str = Field(default="admin")


class UpdateGlobalDocRequest(BaseModel):
    content: str = Field(..., min_length=1)


# ==================== 系统统计 ====================


@admin_router.get("/stats")
async def get_stats(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """获取系统统计数据（仅管理员）"""
    await require_admin(user)

    try:
        user_count = await mysql_store.execute_query(
            "SELECT COUNT(*) as total FROM users WHERE deleted_at IS NULL"
        )
        conv_count = await mysql_store.execute_query(
            "SELECT COUNT(*) as total FROM conversations"
        )
        msg_count = await mysql_store.execute_query(
            "SELECT COUNT(*) as total FROM messages"
        )
        doc_count = await mysql_store.execute_query(
            "SELECT COUNT(*) as total FROM knowledge_documents"
        )

        # 最近注册用户
        recent_users = await mysql_store.execute_query(
            """SELECT id, username, nickname, email, role, status, created_at
               FROM users WHERE deleted_at IS NULL
               ORDER BY created_at DESC LIMIT 5"""
        )

        # 最近对话
        recent_convs = await mysql_store.execute_query(
            """SELECT c.id, c.title, c.message_count, c.created_at,
                      u.username, u.nickname
               FROM conversations c
               LEFT JOIN users u ON c.user_id = u.id
               ORDER BY c.created_at DESC LIMIT 5"""
        )

        # 今日新增
        today_users = await mysql_store.execute_query(
            "SELECT COUNT(*) as total FROM users WHERE deleted_at IS NULL AND DATE(created_at) = CURDATE()"
        )
        today_msgs = await mysql_store.execute_query(
            "SELECT COUNT(*) as total FROM messages WHERE DATE(created_at) = CURDATE()"
        )

        return {
            "users": user_count[0]["total"] if user_count else 0,
            "conversations": conv_count[0]["total"] if conv_count else 0,
            "messages": msg_count[0]["total"] if msg_count else 0,
            "documents": doc_count[0]["total"] if doc_count else 0,
            "today_users": today_users[0]["total"] if today_users else 0,
            "today_messages": today_msgs[0]["total"] if today_msgs else 0,
            "recent_users": recent_users,
            "recent_conversations": recent_convs,
        }
    except Exception as e:
        logger.error(f"获取统计数据失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取统计数据失败: {str(e)}")


# ==================== 用户管理 ====================


@admin_router.get("/users")
async def list_users(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = Query(None),
):
    """获取用户列表（仅管理员）"""
    await require_admin(user)

    offset = (page - 1) * page_size
    where = "WHERE deleted_at IS NULL"
    params = {"limit": page_size, "offset": offset}

    if keyword:
        where += " AND (username LIKE :kw OR email LIKE :kw OR nickname LIKE :kw)"
        params["kw"] = f"%{keyword}%"

    rows = await mysql_store.execute_query(
        f"""SELECT id, username, nickname, email, role, status, created_at, updated_at
            FROM users {where}
            ORDER BY created_at DESC
            LIMIT :limit OFFSET :offset""",
        params,
    )

    count_params = {}
    if keyword:
        count_params["kw"] = f"%{keyword}%"
    count_rows = await mysql_store.execute_query(
        f"SELECT COUNT(*) as total FROM users {where}",
        count_params,
    )
    total = count_rows[0]["total"] if count_rows else 0

    return {"items": rows, "total": total, "page": page, "page_size": page_size}


@admin_router.put("/users/{user_id}")
async def update_user(
    user_id: int,
    req: UpdateUserRequest,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """修改用户信息（仅管理员）"""
    await require_admin(user)

    # 不能修改自己
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="不能修改自己的账户")

    # 检查目标用户存在
    rows = await mysql_store.execute_query(
        "SELECT id FROM users WHERE id = :id AND deleted_at IS NULL LIMIT 1",
        {"id": user_id},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="用户不存在")

    updates = []
    params = {"id": user_id}
    if req.role is not None:
        updates.append("role = :role")
        params["role"] = req.role
    if req.status is not None:
        updates.append("status = :status")
        params["status"] = req.status

    if not updates:
        raise HTTPException(status_code=400, detail="未提供修改内容")

    await mysql_store.execute_query(
        f"UPDATE users SET {', '.join(updates)} WHERE id = :id",
        params,
    )

    # 如果禁用用户，清除其所有会话
    if req.status == 0:
        await mysql_store.execute_query(
            "DELETE FROM user_sessions WHERE user_id = :id",
            {"id": user_id},
        )

    return {"message": "修改成功"}


@admin_router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """删除用户（软删除，仅管理员）"""
    await require_admin(user)

    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="不能删除自己")

    rows = await mysql_store.execute_query(
        "SELECT id FROM users WHERE id = :id AND deleted_at IS NULL LIMIT 1",
        {"id": user_id},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="用户不存在")

    from datetime import datetime
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    await mysql_store.execute_query(
        "UPDATE users SET deleted_at = :now, status = 0 WHERE id = :id",
        {"id": user_id, "now": now},
    )

    # 清除会话
    await mysql_store.execute_query(
        "DELETE FROM user_sessions WHERE user_id = :id",
        {"id": user_id},
    )

    return {"message": "删除成功"}


# ==================== 对话管理 ====================


@admin_router.get("/conversations")
async def list_all_conversations(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user_id: Optional[int] = Query(None),
):
    """获取所有对话列表（仅管理员）"""
    await require_admin(user)

    offset = (page - 1) * page_size
    where = ""
    params = {"limit": page_size, "offset": offset}

    if user_id:
        where = "WHERE c.user_id = :filter_user_id"
        params["filter_user_id"] = user_id

    rows = await mysql_store.execute_query(
        f"""SELECT c.id, c.title, c.message_count, c.created_at, c.updated_at,
                   u.username, u.nickname, u.id as user_id
            FROM conversations c
            LEFT JOIN users u ON c.user_id = u.id
            {where}
            ORDER BY c.updated_at DESC
            LIMIT :limit OFFSET :offset""",
        params,
    )

    count_params = {}
    if user_id:
        count_params["filter_user_id"] = user_id
    count_rows = await mysql_store.execute_query(
        f"SELECT COUNT(*) as total FROM conversations c {where}",
        count_params,
    )
    total = count_rows[0]["total"] if count_rows else 0

    return {"items": rows, "total": total, "page": page, "page_size": page_size}


@admin_router.get("/conversations/{conversation_id}")
async def get_conversation_detail(
    conversation_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """获取对话详情及消息（仅管理员）"""
    await require_admin(user)

    conv_rows = await mysql_store.execute_query(
        """SELECT c.id, c.title, c.message_count, c.created_at, c.updated_at,
                  u.username, u.nickname, u.id as user_id
           FROM conversations c
           LEFT JOIN users u ON c.user_id = u.id
           WHERE c.id = :id LIMIT 1""",
        {"id": conversation_id},
    )
    if not conv_rows:
        raise HTTPException(status_code=404, detail="对话不存在")

    msg_rows = await mysql_store.execute_query(
        """SELECT id, role, content, sources, organized_sources, confidence, processing_time, created_at
           FROM messages WHERE conversation_id = :conv_id
           ORDER BY created_at ASC""",
        {"conv_id": conversation_id},
    )

    conversation = conv_rows[0]
    conversation["messages"] = msg_rows
    return conversation


@admin_router.delete("/conversations/{conversation_id}")
async def delete_conversation_admin(
    conversation_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """删除对话（仅管理员）"""
    await require_admin(user)

    rows = await mysql_store.execute_query(
        "SELECT id FROM conversations WHERE id = :id LIMIT 1",
        {"id": conversation_id},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="对话不存在")

    await mysql_store.execute_query(
        "DELETE FROM messages WHERE conversation_id = :id",
        {"id": conversation_id},
    )
    await mysql_store.execute_query(
        "DELETE FROM conversations WHERE id = :id",
        {"id": conversation_id},
    )

    # 删除对话记忆文件
    memory_dir = Path("memory") / str(conversation_id)
    if memory_dir.exists():
        shutil.rmtree(memory_dir, ignore_errors=True)

    return {"message": "删除成功"}


# ==================== 知识库管理 ====================


@admin_router.get("/knowledge")
async def list_all_knowledge(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user_id: Optional[int] = Query(None),
):
    """获取所有知识文档列表（仅管理员）"""
    await require_admin(user)

    offset = (page - 1) * page_size
    where = ""
    params = {"limit": page_size, "offset": offset}

    if user_id:
        where = "WHERE k.user_id = :filter_user_id"
        params["filter_user_id"] = user_id

    rows = await mysql_store.execute_query(
        f"""SELECT k.id, k.title, k.filename, k.content_preview, k.file_size,
                   k.created_at, u.username, u.nickname, u.id as user_id
            FROM knowledge_documents k
            LEFT JOIN users u ON k.user_id = u.id
            {where}
            ORDER BY k.created_at DESC
            LIMIT :limit OFFSET :offset""",
        params,
    )

    count_params = {}
    if user_id:
        count_params["filter_user_id"] = user_id
    count_rows = await mysql_store.execute_query(
        f"SELECT COUNT(*) as total FROM knowledge_documents k {where}",
        count_params,
    )
    total = count_rows[0]["total"] if count_rows else 0

    return {"items": rows, "total": total, "page": page, "page_size": page_size}


@admin_router.delete("/knowledge/{doc_id}")
async def delete_knowledge_admin(
    doc_id: int,
    request: Request,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """删除知识文档（仅管理员，同时清理 Qdrant）"""
    await require_admin(user)

    rows = await mysql_store.execute_query(
        "SELECT id, qdrant_doc_ids, user_id FROM knowledge_documents WHERE id = :id LIMIT 1",
        {"id": doc_id},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="文档不存在")

    doc = rows[0]

    # 从 Qdrant 删除向量
    try:
        agent = request.app.state.agent
        if agent and doc.get("qdrant_doc_ids"):
            doc_ids = doc["qdrant_doc_ids"]
            if isinstance(doc_ids, str):
                doc_ids = json.loads(doc_ids)
            if doc_ids:
                await agent.qdrant_store.delete_documents(doc_ids)
    except Exception as e:
        logger.warning(f"从 Qdrant 删除文档失败: {e}")

    # 从 MySQL 删除
    await mysql_store.execute_query(
        "DELETE FROM knowledge_documents WHERE id = :id",
        {"id": doc_id},
    )

    return {"message": "删除成功"}


# ==================== 全局知识库管理（Agentic-RAG-Knowledge） ====================


@admin_router.get("/global-knowledge")
async def list_global_knowledge(
    user: dict = Depends(get_current_user),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    request: Request = None,
):
    """获取全局知识库文档列表（仅管理员，分页）"""
    await require_admin(user)

    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="Agent 未初始化")

    qdrant_store = agent.qdrant_store

    # 计算需要跳过的文档数（Qdrant scroll 不支持 offset 数字，需逐页翻）
    total = await qdrant_store.get_total_count()

    # 通过 scroll 翻页到目标页
    scroll_offset = None
    skip = (page - 1) * page_size
    if skip > 0:
        remaining = skip
        while remaining > 0:
            batch_size = min(remaining, 100)
            _, scroll_offset = await qdrant_store.scroll_documents(
                offset=scroll_offset, limit=batch_size
            )
            remaining -= batch_size
            if scroll_offset is None:
                break

    # 获取当前页
    docs, next_offset = await qdrant_store.scroll_documents(
        offset=scroll_offset, limit=page_size
    )

    items = []
    for doc in docs:
        items.append({
            "doc_id": doc.doc_id,
            "content": doc.content,
            "source": doc.source,
            "metadata": doc.metadata,
        })

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@admin_router.post("/global-knowledge")
async def add_global_knowledge_text(
    req: AddGlobalDocRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """添加文本文档到全局知识库（仅管理员）"""
    await require_admin(user)

    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="Agent 未初始化")

    try:
        from knowledge.file_parser import recursive_split

        # 分块
        chunks = recursive_split(req.content, settings.chunk_size, settings.chunk_overlap)
        if not chunks:
            raise HTTPException(status_code=400, detail="文档内容为空")

        # 构建文档
        documents = []
        for i, chunk in enumerate(chunks):
            documents.append({
                "id": str(uuid.uuid4()),
                "content": chunk,
                "source": req.source,
                "metadata": {
                    "title": req.title,
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                },
            })

        # 生成 Embedding
        embeddings = []
        batch_size = 10
        for batch_start in range(0, len(documents), batch_size):
            batch = documents[batch_start:batch_start + batch_size]
            batch_texts = [d["content"] for d in batch]
            batch_embeddings = await agent.llm_client.generate_embeddings_batch(batch_texts)
            embeddings.extend(batch_embeddings)

        # 存入全局 Qdrant
        doc_ids = await agent.qdrant_store.add_documents(documents, embeddings)

        # 异步构建知识图谱（全局知识，user_id=None）
        _trigger_admin_graph_build(agent, documents, user_id=None)

        return {
            "message": f"添加成功，共 {len(chunks)} 个分块",
            "doc_ids": doc_ids,
            "chunks": len(chunks),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"添加全局知识文档失败: {e}")
        raise HTTPException(status_code=500, detail=f"添加失败: {str(e)}")


@admin_router.post("/global-knowledge/upload")
async def upload_global_knowledge_file(
    file: UploadFile = File(...),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """上传文件到全局知识库（仅管理员）"""
    await require_admin(user)

    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="Agent 未初始化")

    from knowledge.file_parser import parse_file, recursive_split

    allowed_ext = {".pdf", ".doc", ".docx", ".txt", ".md", ".csv", ".xlsx", ".pptx", ".json"}
    ext = Path(file.filename or "").suffix.lower()
    if ext not in allowed_ext:
        raise HTTPException(status_code=400, detail=f"不支持的文件格式: {ext}")

    content_bytes = await file.read()
    if len(content_bytes) > settings.knowledge_max_file_size:
        max_mb = settings.knowledge_max_file_size / (1024 * 1024)
        raise HTTPException(status_code=400, detail=f"文件超过 {max_mb:.0f}MB 限制")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(content_bytes)
            tmp_path = tmp.name

        text = parse_file(tmp_path)
        if not text.strip():
            raise HTTPException(status_code=400, detail="文件内容为空")

        chunks = recursive_split(text, settings.chunk_size, settings.chunk_overlap)
        if len(chunks) > 500:
            chunks = chunks[:500]

        title = Path(file.filename).stem if file.filename else "未命名文档"
        documents = []
        for i, chunk in enumerate(chunks):
            documents.append({
                "id": str(uuid.uuid4()),
                "content": chunk,
                "source": file.filename or "upload",
                "metadata": {
                    "title": title,
                    "file_name": file.filename,
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                },
            })

        # 生成 Embedding
        embeddings = []
        batch_size = 10
        for batch_start in range(0, len(documents), batch_size):
            batch = documents[batch_start:batch_start + batch_size]
            batch_texts = [d["content"] for d in batch]
            batch_embeddings = await agent.llm_client.generate_embeddings_batch(batch_texts)
            embeddings.extend(batch_embeddings)

        doc_ids = await agent.qdrant_store.add_documents(documents, embeddings)

        # 异步构建知识图谱（全局知识，user_id=None）
        _trigger_admin_graph_build(agent, documents, user_id=None)

        return {
            "message": f"上传成功，共 {len(chunks)} 个分块",
            "title": title,
            "filename": file.filename,
            "chunks": len(chunks),
            "doc_ids": doc_ids,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"上传全局知识文件失败: {e}")
        raise HTTPException(status_code=500, detail=f"上传失败: {str(e)}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


@admin_router.delete("/global-knowledge/{doc_id}")
async def delete_global_knowledge_doc(
    doc_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """删除全局知识库中的单个文档块（仅管理员）"""
    await require_admin(user)

    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="Agent 未初始化")

    success = await agent.qdrant_store.delete_documents([doc_id])
    if not success:
        raise HTTPException(status_code=500, detail="删除失败")

    return {"message": "删除成功"}


@admin_router.put("/global-knowledge/{doc_id}")
async def update_global_knowledge_doc(
    doc_id: str,
    req: UpdateGlobalDocRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """更新全局知识库中的文档内容（删除旧的，重新嵌入）"""
    await require_admin(user)

    agent = request.app.state.agent
    if not agent:
        raise HTTPException(status_code=503, detail="Agent 未初始化")

    try:
        # 生成新 Embedding
        embeddings = await agent.llm_client.generate_embeddings_batch([req.content])
        if not embeddings:
            raise HTTPException(status_code=500, detail="Embedding 生成失败")

        # 删除旧文档
        await agent.qdrant_store.delete_documents([doc_id])

        # 用相同 ID 插入新文档
        from qdrant_client.models import PointStruct
        agent.qdrant_store.client.upsert(
            collection_name=agent.qdrant_store.collection_name,
            points=[
                PointStruct(
                    id=doc_id,
                    vector=embeddings[0],
                    payload={
                        "content": req.content,
                        "source": "admin-edit",
                        "metadata": {},
                    },
                )
            ],
        )

        return {"message": "更新成功", "doc_id": doc_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"更新全局知识文档失败: {e}")
        raise HTTPException(status_code=500, detail=f"更新失败: {str(e)}")


# ==================== 系统配置 ====================


@admin_router.get("/settings")
async def get_settings(
    user: dict = Depends(get_current_user),
):
    """获取系统配置信息（仅管理员，API Key 脱敏）"""
    await require_admin(user)

    def mask_key(key: str) -> str:
        if not key or len(key) <= 8:
            return "****"
        return key[:4] + "****" + key[-4:]

    return {
        "llm": {
            "model": settings.openai_model,
            "base_url": settings.openai_base_url,
            "api_key": mask_key(settings.openai_api_key),
        },
        "embedding": {
            "model": settings.embedding_model,
            "base_url": settings.embedding_base_url,
            "dimensions": settings.embedding_dimensions,
            "api_key": mask_key(settings.embedding_api_key or ""),
        },
        "qdrant": {
            "host": settings.qdrant_host,
            "port": settings.qdrant_port,
            "collection": settings.qdrant_collection_name,
        },
        "mysql": {
            "host": settings.mysql_host,
            "port": settings.mysql_port,
            "database": settings.mysql_database,
        },
        "reranker": {
            "model": settings.reranker_model or "未配置",
            "top_k": settings.reranker_top_k,
        },
        "neo4j": {
            "enabled": settings.neo4j_enabled,
            "uri": settings.neo4j_uri if settings.neo4j_enabled else "未启用",
            "max_hops": settings.graph_max_hops,
        },
        "retrieval": {
            "top_k": settings.top_k,
            "vector_threshold": settings.vector_search_threshold,
            "bm25_threshold": settings.bm25_search_threshold,
            "hybrid_weight": settings.hybrid_vector_weight,
        },
        "quality": {
            "enable_retry": settings.enable_retry,
            "max_retries": settings.max_retries,
            "relevance_threshold": settings.relevance_threshold,
            "quality_threshold": settings.quality_threshold,
        },
        "chunking": {
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
        },
        "memory": {
            "l2_turns": settings.l2_turns,
            "l1_turns": settings.l1_turns,
            "l0_max_entries": settings.l0_max_entries,
        },
    }


def _trigger_admin_graph_build(agent, documents: list[dict], user_id: Optional[int] = None):
    """异步触发知识图谱构建（管理员操作，不阻塞响应）"""
    if not settings.neo4j_enabled or not agent.neo4j_store:
        return

    async def _build():
        try:
            from knowledge.graph_builder import GraphBuilder
            builder = GraphBuilder(agent.llm_client, agent.neo4j_store)
            await builder.build_from_chunks(documents, user_id=user_id)
        except Exception as e:
            logger.warning(f"异步图谱构建失败: {e}")

    asyncio.create_task(_build())
