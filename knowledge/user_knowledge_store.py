# -*- coding: utf-8 -*-
"""
用户专属知识库存储模块
每个用户拥有独立的 Qdrant 集合: Agent-RAG-Knowledge:{user_id}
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
)

from config.settings import settings
from models.schemas import RetrievedDocument
from utils.logger import logger


class UserKnowledgeStore:
    """
    用户专属知识库管理类
    每个用户一个独立的 Qdrant 集合
    """

    def __init__(self, user_id: int):
        self.user_id = user_id
        self.client = QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
        )
        self.collection_name = f"Agent-RAG-Knowledge-{user_id}"
        self._ensure_collection()

    def _ensure_collection(self):
        """确保用户集合存在，不存在则创建"""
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
                logger.info(f"创建用户知识库集合: {self.collection_name}")
        except Exception as e:
            logger.error(f"初始化用户知识库集合失败: {e}")
            raise

    async def add_documents(
        self,
        documents: list[dict],
        embeddings: list[list[float]],
    ) -> list[str]:
        """批量添加文档到用户知识库"""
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

        batch_size = 100
        try:
            for batch_start in range(0, len(points), batch_size):
                batch = points[batch_start:batch_start + batch_size]
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=batch,
                )
            logger.info(f"成功添加 {len(points)} 个文档到用户知识库 {self.collection_name}")
            return doc_ids
        except Exception as e:
            logger.error(f"添加文档到用户知识库失败: {e}")
            raise

    async def delete_documents(self, doc_ids: list[str]) -> bool:
        """删除用户知识库中的指定文档"""
        try:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=doc_ids,
            )
            logger.info(f"成功从用户知识库删除 {len(doc_ids)} 个文档")
            return True
        except Exception as e:
            logger.error(f"删除用户知识库文档失败: {e}")
            return False

    async def search(
        self,
        query_embedding: list[float],
        top_k: int = None,
        score_threshold: float = None,
    ) -> list[RetrievedDocument]:
        """在用户知识库中进行语义检索"""
        top_k = top_k or settings.top_k
        score_threshold = score_threshold or settings.relevance_threshold

        try:
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_embedding,
                limit=top_k,
                score_threshold=score_threshold,
            )

            documents = []
            for result in response.points:
                if result.score < score_threshold:
                    continue
                doc = RetrievedDocument(
                    content=result.payload.get("content", ""),
                    source=result.payload.get("source", "user_knowledge"),
                    score=result.score,
                    metadata=result.payload.get("metadata", {}),
                    doc_id=str(result.id),
                )
                documents.append(doc)

            logger.info(f"用户知识库检索到 {len(documents)} 个文档 (集合: {self.collection_name})")
            return documents
        except Exception as e:
            logger.error(f"用户知识库检索失败: {e}")
            return []

    async def get_all_documents(self, limit: int = 500) -> list[RetrievedDocument]:
        """获取用户知识库中的所有文档（用于 BM25 检索）"""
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
                        source=point.payload.get("source", "user_knowledge"),
                        score=0.0,
                        metadata=point.payload.get("metadata", {}),
                        doc_id=str(point.id),
                    )
                    documents.append(doc)

                if next_offset is None or len(documents) >= limit:
                    break
                offset = next_offset

            logger.info(f"获取用户知识库全部文档: {len(documents)} 条")
            return documents
        except Exception as e:
            logger.error(f"获取用户知识库全部文档失败: {e}")
            return []
