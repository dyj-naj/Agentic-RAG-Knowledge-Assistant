# -*- coding: utf-8 -*-
"""
FastAPI Web 应用模块
提供 RESTful API 接口，支持认证、多轮对话、流式查询
"""

import traceback

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.agent import AgenticRAGAgent
from api.routes import router
from api.knowledge_routes import knowledge_router
from api.eval_routes import eval_router
from api.admin_routes import admin_router
from utils.logger import logger

# 创建 FastAPI 应用
app = FastAPI(
    title="Agentic-RAG 知识问答系统",
    description="基于 Agent 的 RAG 知识问答系统，支持认证、多轮对话、流式查询",
    version="2.0.0",
)

# CORS 中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(router)
app.include_router(knowledge_router)
app.include_router(eval_router)
app.include_router(admin_router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """记录所有请求和响应"""
    response = await call_next(request)
    if response.status_code >= 400:
        logger.warning(f"[{response.status_code}] {request.method} {request.url.path}")
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常处理，记录完整错误信息"""
    logger.error(f"未处理异常 [{request.method} {request.url.path}]: {exc}")
    logger.error(traceback.format_exc())
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc)},
    )


# ==================== 生命周期事件 ====================


@app.on_event("startup")
async def startup_event():
    """应用启动时初始化 Agent（非阻塞，失败不影响文档访问）"""
    import asyncio

    app.state.agent = None
    app.state.mysql_store = None
    app.state.startup_error = None

    async def _init():
        try:
            app.state.agent = AgenticRAGAgent()
            app.state.mysql_store = app.state.agent.mysql_store
            await _init_database(app.state.mysql_store)

            # 验证 Neo4j 连接（如果启用）
            if app.state.agent.neo4j_store:
                connected = await app.state.agent.neo4j_store.verify_connectivity()
                if connected:
                    await app.state.agent.neo4j_store.ensure_constraints()
                else:
                    logger.warning("Neo4j 连接失败，图检索将不可用")

            logger.info("API 服务启动成功")
        except Exception as e:
            app.state.startup_error = str(e)
            logger.error(f"API 服务启动失败: {e}")

    asyncio.create_task(_init())


async def _init_database(mysql_store):
    """自动创建所需的数据库表"""
    tables_sql = [
        """CREATE TABLE IF NOT EXISTS users (
            id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            username        VARCHAR(50) NOT NULL UNIQUE,
            email           VARCHAR(100) NOT NULL UNIQUE,
            password_hash   VARCHAR(255) NOT NULL,
            nickname        VARCHAR(50) DEFAULT NULL,
            avatar_url      VARCHAR(500) DEFAULT NULL,
            role            VARCHAR(20) NOT NULL DEFAULT 'user',
            status          TINYINT NOT NULL DEFAULT 1,
            created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            deleted_at      DATETIME DEFAULT NULL,
            INDEX idx_users_role (role),
            INDEX idx_users_status (status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",

        """CREATE TABLE IF NOT EXISTS user_sessions (
            id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            user_id         BIGINT UNSIGNED NOT NULL,
            token           VARCHAR(128) NOT NULL UNIQUE,
            ip_address      VARCHAR(45) DEFAULT NULL,
            user_agent      VARCHAR(500) DEFAULT NULL,
            expires_at      DATETIME NOT NULL,
            created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_sessions_user (user_id),
            INDEX idx_sessions_token (token)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",

        """CREATE TABLE IF NOT EXISTS user_tokens (
            id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            user_id         BIGINT UNSIGNED NOT NULL,
            token           VARCHAR(128) NOT NULL UNIQUE,
            usage_count     INT UNSIGNED NOT NULL DEFAULT 0,
            last_used_at    DATETIME DEFAULT NULL,
            expires_at      DATETIME DEFAULT NULL,
            created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_tokens_user (user_id),
            INDEX idx_tokens_token (token)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",

        """CREATE TABLE IF NOT EXISTS conversations (
            id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            user_id         BIGINT UNSIGNED NOT NULL,
            title           VARCHAR(200) DEFAULT '新对话',
            message_count   INT UNSIGNED NOT NULL DEFAULT 0,
            created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_conversations_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",

        """CREATE TABLE IF NOT EXISTS messages (
            id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            conversation_id  BIGINT UNSIGNED NOT NULL,
            role             VARCHAR(20) NOT NULL,
            content          TEXT NOT NULL,
            sources          JSON DEFAULT NULL,
            organized_sources JSON DEFAULT NULL,
            confidence       DECIMAL(3,2) DEFAULT NULL,
            processing_time  DECIMAL(10,3) DEFAULT NULL,
            created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_messages_conversation (conversation_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",

        """CREATE TABLE IF NOT EXISTS user_profiles (
            id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            user_id         BIGINT UNSIGNED NOT NULL,
            category        VARCHAR(50) NOT NULL,
            content         VARCHAR(500) NOT NULL,
            created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_profiles_user (user_id),
            INDEX idx_profiles_category (category)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",

        """CREATE TABLE IF NOT EXISTS knowledge_documents (
            id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            user_id         BIGINT UNSIGNED NOT NULL,
            title           VARCHAR(200) NOT NULL,
            filename        VARCHAR(255) DEFAULT NULL,
            content_preview TEXT DEFAULT NULL,
            file_size       BIGINT UNSIGNED DEFAULT 0,
            qdrant_doc_ids  JSON NOT NULL,
            created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_knowledge_user (user_id),
            INDEX idx_knowledge_created (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    ]

    try:
        for sql in tables_sql:
            await mysql_store.execute_query(sql)

        # 兼容已有数据库：添加新列（先检查是否已存在）
        existing_cols = await mysql_store.execute_query(
            "SHOW COLUMNS FROM messages LIKE 'organized_sources'"
        )
        if not existing_cols:
            await mysql_store.execute_query(
                "ALTER TABLE messages ADD COLUMN organized_sources JSON DEFAULT NULL AFTER sources"
            )

        logger.info("数据库表初始化完成")
    except Exception as e:
        logger.error(f"数据库表初始化失败: {e}")


@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时清理资源"""
    if hasattr(app.state, "agent") and app.state.agent:
        await app.state.agent.mysql_store.close()
        if app.state.agent.neo4j_store:
            await app.state.agent.neo4j_store.close()
    logger.info("API 服务已关闭")


# ==================== 根路径 ====================


@app.get("/")
async def root():
    """根路径"""
    return {
        "message": "Agentic-RAG 知识问答系统 API",
        "version": "2.0.0",
        "docs": "/docs",
    }


@app.get("/api/status")
async def get_status():
    """获取系统状态"""
    if not app.state.agent:
        return {"status": "initializing", "error": app.state.startup_error}
    try:
        status = await app.state.agent.get_system_status()
        return status
    except Exception as e:
        logger.error(f"获取状态失败: {e}")
        return {"status": "error", "message": str(e)}


@app.get("/api/health")
async def health_check():
    """健康检查"""
    return {
        "status": "healthy",
        "agent_ready": app.state.agent is not None,
        "startup_error": app.state.startup_error,
    }
