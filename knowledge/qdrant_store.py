# -*- coding: utf-8 -*-
"""
Qdrant 向量数据库存储模块
负责文档的向量化存储和语义检索
"""

from typing import Optional
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    SearchRequest,
)

from config.settings import settings
from models.schemas import RetrievedDocument
from utils.logger import logger


class QdrantStore:
    """
    Qdrant 向量数据库管理类
    提供向量存储、检索、更新等操作
    """

    def __init__(self):
        """初始化 Qdrant 客户端连接"""
        self.client = QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
        )
        self.collection_name = settings.qdrant_collection_name
        self._ensure_collection()

    def _ensure_collection(self):
        """确保集合存在，不存在则创建"""
        try:
            collections = self.client.get_collections().collections
            collection_names = [c.name for c in collections]

            if self.collection_name not in collection_names:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(
                        size=settings.embedding_dimensions,
                        distance=Distance.COSINE,
                    ),
                )
                logger.info(f"创建 Qdrant 集合: {self.collection_name}")
            else:
                logger.info(f"Qdrant 集合已存在: {self.collection_name}")
        except Exception as e:
            logger.error(f"初始化 Qdrant 集合失败: {e}")
            raise

    async def add_documents(
        self,
        documents: list[dict],
        embeddings: list[list[float]],
    ) -> list[str]:
        """
        批量添加文档到向量数据库

        Args:
            documents: 文档列表，每个文档包含 content 和 metadata
            embeddings: 对应的向量列表

        Returns:
            添加成功的文档 ID 列表
        """
        points = []
        doc_ids = []

        for i, (doc, embedding) in enumerate(zip(documents, embeddings)):
            doc_id = doc.get("id", f"doc_{i}_{hash(doc['content'])}")
            point = PointStruct(
                id=doc_id,
                vector=embedding,
                payload={
                    "content": doc["content"],
                    "source": doc.get("source", "unknown"),
                    "metadata": doc.get("metadata", {}),
                },
            )
            points.append(point)
            doc_ids.append(doc_id)

        # 分批 upsert，避免 payload 超过 Qdrant 的 32MB 限制
        batch_size = 100
        try:
            for batch_start in range(0, len(points), batch_size):
                batch = points[batch_start:batch_start + batch_size]
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=batch,
                )
            logger.info(f"成功添加 {len(points)} 个文档到 Qdrant")
            return doc_ids
        except Exception as e:
            logger.error(f"添加文档到 Qdrant 失败: {e}")
            raise

    async def search(
        self,
        query_embedding: list[float],
        top_k: int = None,
        score_threshold: float = None,
        filter_conditions: Optional[dict] = None,
    ) -> list[RetrievedDocument]:
        """
        语义检索

        Args:
            query_embedding: 查询向量
            top_k: 返回结果数量
            score_threshold: 最低相关性阈值
            filter_conditions: 过滤条件

        Returns:
            检索到的文档列表
        """
        top_k = top_k or settings.top_k
        score_threshold = score_threshold or settings.relevance_threshold

        try:
            # 构建过滤条件
            query_filter = None
            if filter_conditions:
                conditions = []
                for key, value in filter_conditions.items():
                    conditions.append(
                        FieldCondition(
                            key=key,
                            match=MatchValue(value=value),
                        )
                    )
                query_filter = Filter(must=conditions)

            # 执行检索
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_embedding,
                limit=top_k,
                score_threshold=score_threshold,
                query_filter=query_filter,
            )

            # 转换为 RetrievedDocument 列表，二次过滤低分结果
            documents = []
            for result in response.points:
                # 二次过滤：确保分数达到阈值
                if result.score < score_threshold:
                    logger.debug(f"过滤低分文档: score={result.score:.4f} < {score_threshold}")
                    continue

                doc = RetrievedDocument(
                    content=result.payload.get("content", ""),
                    source=result.payload.get("source", "qdrant"),
                    score=result.score,
                    metadata=result.payload.get("metadata", {}),
                    doc_id=str(result.id),
                )
                documents.append(doc)
                logger.debug(f"保留文档: score={result.score:.4f}")

            logger.info(f"Qdrant 检索到 {len(documents)} 个文档 (阈值: {score_threshold})")
            return documents

        except Exception as e:
            logger.error(f"Qdrant 检索失败: {e}")
            return []

    async def delete_documents(self, doc_ids: list[str]) -> bool:
        """
        删除指定文档

        Args:
            doc_ids: 要删除的文档 ID 列表

        Returns:
            是否删除成功
        """
        try:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=doc_ids,
            )
            logger.info(f"成功删除 {len(doc_ids)} 个文档")
            return True
        except Exception as e:
            logger.error(f"删除文档失败: {e}")
            return False

    async def get_collection_info(self) -> dict:
        """获取集合信息"""
        try:
            info = self.client.get_collection(self.collection_name)
            return {
                "name": self.collection_name,
                "vectors_count": info.vectors_count,
                "points_count": info.points_count,
                "status": info.status,
            }
        except Exception as e:
            logger.error(f"获取集合信息失败: {e}")
            return {}

    async def scroll_documents(
        self,
        offset: Optional[str] = None,
        limit: int = 20,
    ) -> tuple[list[RetrievedDocument], Optional[str]]:
        """
        分页滚动获取文档

        Args:
            offset: 上一页返回的 offset（用于翻页）
            limit: 每页数量

        Returns:
            (文档列表, 下一页 offset)，offset 为 None 表示没有更多
        """
        try:
            result = self.client.scroll(
                collection_name=self.collection_name,
                limit=limit,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )

            points, next_offset = result
            documents = []
            for point in points:
                doc = RetrievedDocument(
                    content=point.payload.get("content", ""),
                    source=point.payload.get("source", "qdrant"),
                    score=0.0,
                    metadata=point.payload.get("metadata", {}),
                    doc_id=str(point.id),
                )
                documents.append(doc)

            return documents, next_offset

        except Exception as e:
            logger.error(f"滚动获取文档失败: {e}")
            return [], None

    async def get_total_count(self) -> int:
        """获取集合中的文档总数"""
        try:
            info = self.client.get_collection(self.collection_name)
            return info.points_count or 0
        except Exception as e:
            logger.error(f"获取文档总数失败: {e}")
            return 0

    async def get_all_documents(self, limit: int = 500) -> list[RetrievedDocument]:
        """
        获取所有文档（用于 BM25 检索）

        Args:
            limit: 最大返回数量

        Returns:
            文档列表
        """
        try:
            documents = []
            offset = None

            while True:
                result = self.client.scroll(
                    collection_name=self.collection_name,
                    limit=min(100, limit - len(documents)),
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )

                points, next_offset = result

                for point in points:
                    doc = RetrievedDocument(
                        content=point.payload.get("content", ""),
                        source=point.payload.get("source", "qdrant"),
                        score=0.0,
                        metadata=point.payload.get("metadata", {}),
                        doc_id=str(point.id),
                    )
                    documents.append(doc)

                if next_offset is None or len(documents) >= limit:
                    break
                offset = next_offset

            logger.info(f"获取全部文档: {len(documents)} 条")
            return documents

        except Exception as e:
            logger.error(f"获取全部文档失败: {e}")
            return []
