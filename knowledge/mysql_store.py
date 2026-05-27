# -*- coding: utf-8 -*-
"""
MySQL 结构化数据存储模块
负责 MySQL 数据库的连接管理和结构化数据查询
"""

from typing import Optional, Any
from contextlib import asynccontextmanager

from sqlalchemy import create_engine, text, MetaData, Table
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from config.settings import settings
from models.schemas import RetrievedDocument
from utils.logger import logger


class MySQLStore:
    """
    MySQL 数据库管理类
    提供连接管理、查询执行、结果转换等功能
    """

    def __init__(self):
        """初始化 MySQL 连接"""
        # 同步引擎（用于初始化和简单查询）
        self.sync_engine = create_engine(
            settings.mysql_url,
            pool_size=5,
            max_overflow=10,
            pool_recycle=3600,
            echo=False,
        )

        # 异步引擎（用于异步查询）
        async_url = settings.mysql_url.replace("mysql+pymysql", "mysql+aiomysql")
        self.async_engine = create_async_engine(
            async_url,
            pool_size=5,
            max_overflow=10,
            pool_recycle=3600,
            echo=False,
        )

        # 创建异步会话工厂
        self.async_session_factory = sessionmaker(
            self.async_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        # 元数据
        self.metadata = MetaData()

        logger.info("MySQL 连接初始化成功")

    @asynccontextmanager
    async def get_session(self):
        """获取异步数据库会话的上下文管理器"""
        async with self.async_session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception as e:
                await session.rollback()
                logger.error(f"MySQL 会话错误: {e}")
                raise
            finally:
                await session.close()

    async def execute_query(
        self,
        query: str,
        params: Optional[dict] = None,
    ) -> list[dict[str, Any]]:
        """
        执行 SQL 查询

        Args:
            query: SQL 查询语句
            params: 查询参数

        Returns:
            查询结果列表
        """
        try:
            async with self.get_session() as session:
                result = await session.execute(text(query), params or {})
                # INSERT/UPDATE/DELETE 没有结果集
                if result.returns_rows:
                    columns = result.keys()
                    rows = [dict(zip(columns, row)) for row in result.fetchall()]
                    logger.info(f"MySQL 查询返回 {len(rows)} 条记录")
                    return rows
                return []

        except Exception as e:
            logger.error(f"MySQL 查询失败: {e}")
            raise

    async def execute_many(
        self,
        queries: list[tuple[str, Optional[dict]]],
    ) -> list[list[dict[str, Any]]]:
        """
        在同一会话中执行多条 SQL（用于需要 LAST_INSERT_ID 等跨语句依赖的场景）

        Args:
            queries: [(sql, params), ...] 查询列表

        Returns:
            每条查询的结果列表
        """
        try:
            async with self.get_session() as session:
                results = []
                for query, params in queries:
                    result = await session.execute(text(query), params or {})
                    if result.returns_rows:
                        columns = result.keys()
                        rows = [dict(zip(columns, row)) for row in result.fetchall()]
                        results.append(rows)
                    else:
                        results.append([])
                return results

        except Exception as e:
            logger.error(f"MySQL 批量查询失败: {e}")
            raise

    async def search_by_keyword(
        self,
        keyword: str,
        table: str = "knowledge",
        columns: list[str] = None,
        top_k: int = None,
    ) -> list[RetrievedDocument]:
        """
        关键词搜索

        Args:
            keyword: 搜索关键词
            table: 目标表名
            columns: 搜索的列名列表
            top_k: 返回结果数量

        Returns:
            检索到的文档列表
        """
        top_k = top_k or settings.top_k
        columns = columns or ["content", "title"]

        # 构建 LIKE 查询
        like_conditions = " OR ".join(
            f"{col} LIKE :keyword" for col in columns
        )
        query = f"""
            SELECT *,
                   CASE
                       WHEN title LIKE :keyword THEN 2
                       WHEN content LIKE :keyword THEN 1
                       ELSE 0
                   END as relevance_score
            FROM {table}
            WHERE {like_conditions}
            ORDER BY relevance_score DESC
            LIMIT :limit
        """

        try:
            results = await self.execute_query(
                query,
                {"keyword": f"%{keyword}%", "limit": top_k},
            )

            documents = []
            for row in results:
                # 构建文档内容
                content_parts = []
                if "title" in row:
                    content_parts.append(f"标题: {row['title']}")
                if "content" in row:
                    content_parts.append(row["content"])

                doc = RetrievedDocument(
                    content="\n".join(content_parts),
                    source="mysql",
                    score=row.get("relevance_score", 0) / 2.0,  # 归一化到 0-1
                    metadata={k: v for k, v in row.items()
                             if k not in ["content", "title", "relevance_score"]},
                    doc_id=str(row.get("id", "")),
                )
                documents.append(doc)

            logger.info(f"MySQL 关键词搜索到 {len(documents)} 个文档")
            return documents

        except Exception as e:
            logger.error(f"MySQL 关键词搜索失败: {e}")
            return []



    async def search_by_fields(
        self,
        table: str,
        conditions: dict[str, Any],
        top_k: int = None,
    ) -> list[RetrievedDocument]:
        """
        按字段条件查询

        Args:
            table: 目标表名
            conditions: 查询条件 {字段名: 值}
            top_k: 返回结果数量

        Returns:
            检索到的文档列表
        """
        top_k = top_k or settings.top_k

        where_conditions = " AND ".join(
            f"{key} = :{key}" for key in conditions.keys()
        )
        query = f"""
            SELECT * FROM {table}
            WHERE {where_conditions}
            LIMIT :limit
        """
        params = {**conditions, "limit": top_k}

        try:
            results = await self.execute_query(query, params)

            documents = []
            for row in results:
                content_parts = []
                for key, value in row.items():
                    if key not in ["id", "created_at", "updated_at"]:
                        content_parts.append(f"{key}: {value}")

                doc = RetrievedDocument(
                    content="\n".join(content_parts),
                    source="mysql",
                    score=1.0,  # 精确匹配
                    metadata={"table": table},
                    doc_id=str(row.get("id", "")),
                )
                documents.append(doc)

            return documents

        except Exception as e:
            logger.error(f"MySQL 字段查询失败: {e}")
            return []

    async def execute_raw_sql(
        self,
        sql: str,
        params: Optional[dict] = None,
    ) -> list[RetrievedDocument]:
        """
        执行原始 SQL 并将结果转为 RetrievedDocument

        Args:
            sql: SQL 语句
            params: 查询参数

        Returns:
            检索到的文档列表
        """
        try:
            rows = await self.execute_query(sql, params)
            documents = []
            for row in rows:
                content_parts = []
                for key, value in row.items():
                    if key not in ["id", "created_at", "updated_at", "deleted_at",
                                   "password_hash", "token", "relevance_score"]:
                        content_parts.append(f"{key}: {value}")

                doc = RetrievedDocument(
                    content="\n".join(content_parts),
                    source="mysql",
                    score=1.0,
                    metadata={"table": "custom_query", "raw_row": {k: str(v) for k, v in row.items()}},
                    doc_id=str(row.get("id", "")),
                )
                documents.append(doc)

            logger.info(f"原始 SQL 查询返回 {len(documents)} 条记录")
            return documents

        except Exception as e:
            logger.error(f"原始 SQL 执行失败: {e}")
            return []

    async def get_table_schema(self, table: str) -> dict:
        """获取表结构信息"""
        query = f"DESCRIBE {table}"
        try:
            results = await self.execute_query(query)
            return {
                "table": table,
                "columns": [
                    {
                        "name": row["Field"],
                        "type": row["Type"],
                        "nullable": row["Null"] == "YES",
                        "key": row["Key"],
                    }
                    for row in results
                ],
            }
        except Exception as e:
            logger.error(f"获取表结构失败: {e}")
            return {}

    async def close(self):
        """关闭数据库连接"""
        await self.async_engine.dispose()
        self.sync_engine.dispose()
        logger.info("MySQL 连接已关闭")
