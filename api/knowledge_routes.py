# -*- coding: utf-8 -*-
"""
知识库 API 路由模块
提供用户专属知识库的上传、列表、删除等接口
"""

import os
import json
import uuid
import asyncio
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Query
from pydantic import BaseModel, Field

from api.deps import get_current_user, get_mysql_store
from knowledge.file_parser import parse_file, recursive_split
from knowledge.user_knowledge_store import UserKnowledgeStore
from config.settings import settings
from utils.logger import logger

knowledge_router = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt", ".md", ".csv", ".xlsx", ".pptx", ".json"}


class TextDocRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)


# ==================== 文档列表 ====================


@knowledge_router.get("/api/knowledge")
async def list_knowledge_docs(
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """获取用户知识库文档列表"""
    offset = (page - 1) * page_size
    rows = await mysql_store.execute_query(
        """SELECT id, title, filename, content_preview as content, file_size, created_at
           FROM knowledge_documents
           WHERE user_id = :user_id
           ORDER BY created_at DESC
           LIMIT :limit OFFSET :offset""",
        {"user_id": user["id"], "limit": page_size, "offset": offset},
    )

    count_rows = await mysql_store.execute_query(
        "SELECT COUNT(*) as total FROM knowledge_documents WHERE user_id = :user_id",
        {"user_id": user["id"]},
    )
    total = count_rows[0]["total"] if count_rows else 0

    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ==================== 文件上传 ====================


@knowledge_router.post("/api/knowledge/upload")
async def upload_knowledge_file(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """上传文件到用户知识库"""
    # 验证文件扩展名
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式: {ext}，支持: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # 读取文件内容并验证大小
    content_bytes = await file.read()
    if len(content_bytes) > settings.knowledge_max_file_size:
        max_mb = settings.knowledge_max_file_size / (1024 * 1024)
        raise HTTPException(
            status_code=400,
            detail=f"文件大小超过限制: {len(content_bytes) / (1024 * 1024):.1f}MB，最大允许 {max_mb:.0f}MB",
        )

    # 保存到临时文件
    tmp_path = None
    try:
        suffix = ext if ext else ".txt"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content_bytes)
            tmp_path = tmp.name

        # 解析文件
        logger.info(f"正在解析文件: {file.filename}")
        text = parse_file(tmp_path)
        if not text.strip():
            raise HTTPException(status_code=400, detail="文件内容为空")

        # 分块
        chunks = recursive_split(text, settings.chunk_size, settings.chunk_overlap)
        max_chunks = 500
        if len(chunks) > max_chunks:
            logger.warning(f"分块数 {len(chunks)} 超过上限 {max_chunks}，仅保留前 {max_chunks} 个块")
            chunks = chunks[:max_chunks]
        logger.info(f"文件解析完成: {len(text)} 字符, {len(chunks)} 个块")

        # 构建文档
        title = Path(file.filename).stem if file.filename else "未命名文档"
        documents = []
        documents = []
        for i, chunk in enumerate(chunks):
            documents.append({
                "id": str(uuid.uuid4()),
                "content": chunk,
                "source": file.filename or "upload",
                "metadata": {
                    "file_name": file.filename or "unknown",
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                    "chunk_size": len(chunk),
                },
            })

        # 生成 Embedding（每批 10 个）
        agent = get_agent_from_app()
        llm_client = agent.llm_client
        embeddings = []
        batch_size = 10
        for batch_start in range(0, len(documents), batch_size):
            batch_end = min(batch_start + batch_size, len(documents))
            batch_texts = [doc["content"] for doc in documents[batch_start:batch_end]]
            batch_embeddings = await llm_client.generate_embeddings_batch(batch_texts)
            embeddings.extend(batch_embeddings)

        # 存入用户 Qdrant 集合
        user_store = UserKnowledgeStore(user["id"])
        doc_ids = await user_store.add_documents(documents, embeddings)

        # 异步构建知识图谱（不阻塞响应）
        _trigger_graph_build(documents, user["id"])

        # 存入 MySQL
        content_preview = text[:500] if len(text) > 500 else text
        result = await mysql_store.execute_many([
            (
                """INSERT INTO knowledge_documents
                   (user_id, title, filename, content_preview, file_size, qdrant_doc_ids)
                   VALUES (:user_id, :title, :filename, :content_preview, :file_size, :qdrant_doc_ids)""",
                {
                    "user_id": user["id"],
                    "title": title,
                    "filename": file.filename,
                    "content_preview": content_preview,
                    "file_size": len(content_bytes),
                    "qdrant_doc_ids": json.dumps(doc_ids),
                },
            ),
            ("SELECT LAST_INSERT_ID() as id", None),
        ])
        inserted_id = result[1][0]["id"]

        logger.info(f"用户 {user['id']} 上传文件成功: {file.filename}, {len(doc_ids)} 个块")
        return {
            "id": inserted_id,
            "title": title,
            "filename": file.filename,
            "content": content_preview,
            "file_size": len(content_bytes),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"上传文件失败: {e}")
        raise HTTPException(status_code=500, detail=f"上传失败: {str(e)}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


# ==================== 添加文本文档 ====================


@knowledge_router.post("/api/knowledge/text")
async def add_text_document(
    req: TextDocRequest,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """添加文本文档到用户知识库"""
    try:
        # 分块
        chunks = recursive_split(req.content, settings.chunk_size, settings.chunk_overlap)
        max_chunks = 500
        if len(chunks) > max_chunks:
            chunks = chunks[:max_chunks]
        logger.info(f"文本文档分块完成: {len(chunks)} 个块")

        # 构建文档
        documents = []
        for i, chunk in enumerate(chunks):
            documents.append({
                "id": str(uuid.uuid4()),
                "content": chunk,
                "source": req.title,
                "metadata": {
                    "file_name": req.title,
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                    "chunk_size": len(chunk),
                },
            })

        # 生成 Embedding
        agent = get_agent_from_app()
        llm_client = agent.llm_client
        embeddings = []
        batch_size = 10
        for batch_start in range(0, len(documents), batch_size):
            batch_end = min(batch_start + batch_size, len(documents))
            batch_texts = [doc["content"] for doc in documents[batch_start:batch_end]]
            batch_embeddings = await llm_client.generate_embeddings_batch(batch_texts)
            embeddings.extend(batch_embeddings)

        # 存入用户 Qdrant 集合
        user_store = UserKnowledgeStore(user["id"])
        doc_ids = await user_store.add_documents(documents, embeddings)

        # 异步构建知识图谱（不阻塞响应）
        _trigger_graph_build(documents, user["id"])

        # 存入 MySQL
        content_preview = req.content[:500] if len(req.content) > 500 else req.content
        file_size = len(req.content.encode("utf-8"))
        result = await mysql_store.execute_many([
            (
                """INSERT INTO knowledge_documents
                   (user_id, title, filename, content_preview, file_size, qdrant_doc_ids)
                   VALUES (:user_id, :title, NULL, :content_preview, :file_size, :qdrant_doc_ids)""",
                {
                    "user_id": user["id"],
                    "title": req.title,
                    "content_preview": content_preview,
                    "file_size": file_size,
                    "qdrant_doc_ids": json.dumps(doc_ids),
                },
            ),
            ("SELECT LAST_INSERT_ID() as id", None),
        ])
        inserted_id = result[1][0]["id"]

        logger.info(f"用户 {user['id']} 添加文本文档成功: {req.title}")
        return {
            "id": inserted_id,
            "title": req.title,
            "filename": None,
            "content": content_preview,
            "file_size": file_size,
        }

    except Exception as e:
        logger.error(f"添加文本文档失败: {e}")
        raise HTTPException(status_code=500, detail=f"添加失败: {str(e)}")


# ==================== 删除文档 ====================


@knowledge_router.delete("/api/knowledge/{doc_id}")
async def delete_knowledge_doc(
    doc_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """删除用户知识库中的文档"""
    rows = await mysql_store.execute_query(
        "SELECT id, qdrant_doc_ids FROM knowledge_documents WHERE id = :id AND user_id = :user_id LIMIT 1",
        {"id": doc_id, "user_id": user["id"]},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="文档不存在")

    qdrant_doc_ids = rows[0]["qdrant_doc_ids"]
    if isinstance(qdrant_doc_ids, str):
        qdrant_doc_ids = json.loads(qdrant_doc_ids)

    # 从 Qdrant 删除向量
    if qdrant_doc_ids:
        user_store = UserKnowledgeStore(user["id"])
        await user_store.delete_documents(qdrant_doc_ids)

    # 从 MySQL 删除记录
    await mysql_store.execute_query(
        "DELETE FROM knowledge_documents WHERE id = :id",
        {"id": doc_id},
    )

    logger.info(f"用户 {user['id']} 删除文档成功: {doc_id}")
    return {"message": "删除成功"}


# ==================== 获取文档详情 ====================


@knowledge_router.get("/api/knowledge/{doc_id}")
async def get_knowledge_doc(
    doc_id: int,
    user: dict = Depends(get_current_user),
    mysql_store=Depends(get_mysql_store),
):
    """获取文档详情"""
    rows = await mysql_store.execute_query(
        """SELECT id, title, filename, content_preview as content, file_size, created_at
           FROM knowledge_documents
           WHERE id = :id AND user_id = :user_id LIMIT 1""",
        {"id": doc_id, "user_id": user["id"]},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="文档不存在")

    return rows[0]


# ==================== 内部工具 ====================


_agent_cache = None


def get_agent_from_app():
    """获取全局 Agent 实例（延迟获取）"""
    global _agent_cache
    if _agent_cache is not None:
        return _agent_cache
    # 通过 FastAPI app.state 获取
    from starlette.requests import Request
    from api.app import app
    _agent_cache = app.state.agent
    return _agent_cache


def _trigger_graph_build(documents: list[dict], user_id: int):
    """异步触发知识图谱构建（不阻塞调用方）"""
    if not settings.neo4j_enabled:
        return
    agent = get_agent_from_app()
    if not agent or not agent.neo4j_store:
        return

    async def _build():
        try:
            from knowledge.graph_builder import GraphBuilder
            builder = GraphBuilder(agent.llm_client, agent.neo4j_store)
            await builder.build_from_chunks(documents, user_id=user_id)
        except Exception as e:
            logger.warning(f"异步图谱构建失败: {e}")

    asyncio.create_task(_build())
