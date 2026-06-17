# -*- coding: utf-8 -*-
"""
检索模块
负责从多个知识源检索相关信息
支持向量检索、关键词检索、外部搜索等多种检索方式
"""

import asyncio
from typing import Optional
from rank_bm25 import BM25Okapi
import jieba

from core.llm_client import LLMClient
from knowledge.qdrant_store import QdrantStore
from knowledge.user_knowledge_store import UserKnowledgeStore
from knowledge.mysql_store import MySQLStore
from knowledge.search_tool import SearchTool
from models.schemas import (
    QueryState,
    RetrievedDocument,
    RelevanceCheckResult,
)
from config.settings import settings
from utils.logger import logger


class Retriever:
    """
    多源检索器
    整合多种检索方式，实现混合检索策略：
    1. 向量检索（语义相似度）
    2. BM25 检索（关键词匹配）
    3. MySQL 检索（结构化数据）
    4. 外部搜索（实时信息）
    5. 图数据库检索（知识图谱）
    """

    def __init__(
        self,
        llm_client: LLMClient,
        qdrant_store: QdrantStore,
        mysql_store: MySQLStore,
        search_tool: SearchTool,
        neo4j_store=None,
    ):
        """
        初始化检索器

        Args:
            llm_client: LLM 客户端
            qdrant_store: Qdrant 向量存储
            mysql_store: MySQL 存储
            search_tool: 外部搜索工具
            neo4j_store: Neo4j 图数据库存储（可选）
        """
        self.llm = llm_client
        self.qdrant = qdrant_store
        self.mysql = mysql_store
        self.search = search_tool
        self.neo4j = neo4j_store
        logger.info("多源检索器初始化完成")

    async def retrieve(self, query_state: QueryState) -> QueryState:
        """
        执行多源检索（并行模式，作为兜底）

        Args:
            query_state: 查询状态对象

        Returns:
            更新后的查询状态（包含检索结果）
        """
        query = query_state.optimized_query or query_state.original_query
        logger.info(f"开始多源检索: {query}")

        # 并行执行多种检索
        tasks = [
            self.vector_search(query_state),
            self.bm25_search(query),
            self.mysql_search(query),
            self.web_search(query),
        ]
        # 图检索（仅在启用时加入）
        if self.neo4j and settings.neo4j_enabled:
            tasks.append(self.graph_search(query, user_id=query_state.user_id))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 合并所有检索结果
        all_documents = []
        for result in results:
            if isinstance(result, list):
                all_documents.extend(result)
            elif isinstance(result, Exception):
                logger.warning(f"检索任务异常: {result}")

        # 去重
        unique_documents = self._deduplicate_documents(all_documents)

        query_state.retrieved_documents = unique_documents
        logger.info(f"检索完成，共获取 {len(unique_documents)} 个文档")

        return query_state

    async def vector_search(
        self,
        query_state: QueryState,
        user_knowledge_store: Optional[UserKnowledgeStore] = None,
    ) -> list[RetrievedDocument]:
        """
        向量语义检索

        Args:
            query_state: 查询状态对象
            user_knowledge_store: 用户专属知识库（可选）

        Returns:
            检索到的文档列表
        """
        try:
            query = query_state.optimized_query or query_state.original_query


            # 生成查询向量
            if not query_state.query_embedding:
                query_state.query_embedding = await self.llm.generate_embedding(
                    query
                )

            # 有用户知识库则只检索用户知识库，否则检索全局知识库
            if user_knowledge_store:
                documents = await user_knowledge_store.search(
                    query_embedding=query_state.query_embedding,
                    top_k=settings.top_k,
                    score_threshold=settings.vector_search_threshold,
                )
                logger.info(f"用户知识库向量检索到 {len(documents)} 个文档")
            else:
                documents = await self.qdrant.search(
                    query_embedding=query_state.query_embedding,
                    top_k=settings.top_k,
                    score_threshold=settings.vector_search_threshold,
                )

            logger.info(f"向量检索到 {len(documents)} 个文档")
            logger.info(f"  查询: {query}")
            for i, doc in enumerate(documents[:5]):
                preview = doc.content[:80].replace('\n', ' ')
                logger.info(f"  [{i+1}] score={doc.score:.4f} | {preview}...")
            return documents

        except Exception as e:
            logger.error(f"向量检索失败: {e}")
            return []

    async def bm25_search(
        self,
        query: str,
        user_knowledge_store: Optional[UserKnowledgeStore] = None,
    ) -> list[RetrievedDocument]:
        """
        BM25 关键词检索
        从整个向量库获取候选文档，然后用 BM25 关键词匹配

        Args:
            query: 查询文本
            user_knowledge_store: 用户专属知识库（可选）

        Returns:
            检索到的文档列表
        """
        try:
            # 分词处理
            tokenized_query = list(jieba.cut(query))
            # 过滤停用词
            stop_words = {"的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一", "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看", "好", "自己", "这"}
            keywords = [w for w in tokenized_query if w not in stop_words and len(w) > 1]

            if not keywords:
                logger.info("BM25: 无有效关键词，跳过")
                return []

            logger.info(f"BM25 查询关键词: {keywords}")

            # 有用户知识库则只检索用户知识库，否则检索全局知识库
            if user_knowledge_store:
                candidate_docs = await user_knowledge_store.get_all_documents(limit=500)
                logger.info(f"BM25: 从用户知识库获取 {len(candidate_docs)} 个候选文档")
            else:
                candidate_docs = await self.qdrant.get_all_documents(limit=500)

            if not candidate_docs:
                logger.info("BM25: 向量库无文档")
                return []

            # 使用 BM25 重新排序
            tokenized_docs = [
                list(jieba.cut(doc.content)) for doc in candidate_docs
            ]

            # 计算 BM25 分数
            bm25 = BM25Okapi(tokenized_docs)
            scores = bm25.get_scores(keywords)

            # 按 BM25 分数排序
            scored_docs = list(zip(candidate_docs, scores))
            scored_docs.sort(key=lambda x: x[1], reverse=True)

            # 过滤掉 BM25 分数为 0 的文档（完全不匹配）
            documents = []
            for doc, score in scored_docs:
                if score <= 0:
                    continue
                doc.score = float(score)
                documents.append(doc)
                if len(documents) >= settings.top_k:
                    break

            logger.info(f"BM25 检索到 {len(documents)} 个文档")
            logger.info(f"  查询关键词: {keywords}")
            for i, doc in enumerate(documents[:5]):
                preview = doc.content[:80].replace('\n', ' ')
                logger.info(f"  [{i+1}] score={doc.score:.4f} | {preview}...")
            return documents

        except Exception as e:
            logger.error(f"BM25 检索失败: {e}")
            return []

    async def mysql_search(self, query: str) -> list[RetrievedDocument]:
        """
        MySQL 结构化数据检索

        Args:
            query: 查询文本

        Returns:
            检索到的文档列表
        """
        try:
            # 提取关键词用于 MySQL 查询
            keywords = list(jieba.cut(query))
            # 过滤停用词
            stop_words = {"的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一", "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看", "好", "自己", "这"}
            keywords = [kw for kw in keywords if kw not in stop_words and len(kw) > 1]

            if not keywords:
                return []

            # 执行 MySQL 搜索
            all_documents = []
            for keyword in keywords[:3]:  # 只取前3个关键词
                docs = await self.mysql.search_by_keyword(keyword)
                all_documents.extend(docs)

            logger.info(f"MySQL 检索到 {len(all_documents)} 个文档")
            return all_documents

        except Exception as e:
            logger.error(f"MySQL 检索失败: {e}")
            return []

    async def mysql_raw_query(
        self, sql: str, params: Optional[dict] = None
    ) -> list[RetrievedDocument]:
        """
        执行原始 SQL 查询（由 RetrievalAgent 构建）

        Args:
            sql: SQL 语句
            params: 查询参数

        Returns:
            检索到的文档列表
        """
        return await self.mysql.execute_raw_sql(sql, params)

    async def web_search(self, query: str) -> list[RetrievedDocument]:
        """
        外部网络搜索

        Args:
            query: 查询文本

        Returns:
            检索到的文档列表
        """
        try:
            documents = await self.search.search(query)
            logger.info(f"网络搜索到 {len(documents)} 个文档")
            return documents

        except Exception as e:
            logger.error(f"网络搜索失败: {e}")
            return []

    async def graph_search(
        self,
        query: str,
        user_id: Optional[int] = None,
    ) -> list[RetrievedDocument]:
        """
        图数据库检索：从查询中提取实体，在知识图谱中查找关联文档

        Args:
            query: 查询文本
            user_id: 用户 ID

        Returns:
            检索到的文档列表
        """
        if not self.neo4j or not settings.neo4j_enabled:
            return []

        try:
            from knowledge.graph_builder import GraphBuilder
            builder = GraphBuilder(self.llm, self.neo4j)

            # 从查询中提取实体
            entity_names = await builder.extract_entities_from_query(query)
            if not entity_names:
                logger.info("图检索: 查询中未提取到实体")
                return []

            # 在图谱中搜索关联文档
            documents = await self.neo4j.search_by_entities(
                entity_names=entity_names,
                user_id=user_id,
                max_hops=settings.graph_max_hops,
                limit=settings.top_k,
            )

            logger.info(f"图检索到 {len(documents)} 个文档")
            return documents

        except Exception as e:
            logger.error(f"图检索失败: {e}")
            return []

    def _deduplicate_documents(
        self,
        documents: list[RetrievedDocument],
    ) -> list[RetrievedDocument]:
        """
        文档去重

        Args:
            documents: 原始文档列表

        Returns:
            去重后的文档列表
        """
        seen_contents = set()
        unique_docs = []

        for doc in documents:
            # 使用内容的前100字符作为去重依据
            content_key = doc.content[:100]
            if content_key not in seen_contents:
                seen_contents.add(content_key)
                unique_docs.append(doc)

        # 按分数排序
        unique_docs.sort(key=lambda x: x.score, reverse=True)

        return unique_docs

    async def check_relevance(
        self,
        query: str,
        documents: list[RetrievedDocument],
    ) -> RelevanceCheckResult:
        """
        检查检索结果与查询的相关性

        Args:
            query: 用户查询
            documents: 检索到的文档列表

        Returns:
            相关性检查结果
        """
        if not documents:
            return RelevanceCheckResult(
                is_relevant=False,
                relevance_score=0.0,
                reason="未检索到任何文档",
                suggestions=["尝试使用不同的关键词", "扩大检索范围"],
            )

        # 构建文档摘要
        doc_summaries = "\n".join(
            f"[{i+1}] {doc.content[:200]}..."
            for i, doc in enumerate(documents[:5])
        )

        system_prompt = """你是检索质量评估专家。判断检索到的文档是否能回答用户查询。

## 判定标准

**相关（is_relevant=true）**：
- 文档包含回答查询所需的核心信息
- 文档内容与查询意图语义匹配
- 即使信息不完整，只要方向正确也算相关

**不相关（is_relevant=false）**：
- 文档内容与查询主题完全无关
- 文档虽包含查询中的关键词，但语义不匹配
- 文档信息过时或明显错误

## 输出格式（严格 JSON）

{
    "is_relevant": true/false,
    "relevance_score": 0.0-1.0,
    "reason": "一句话说明判断依据",
    "suggestions": ["如果相关性低，给出具体的改进建议"]
}"""

        prompt = f"""## 用户查询
{query}

## 检索到的文档
{doc_summaries}

请评估这些文档与查询的相关性。"""

        try:
            result = await self.llm.generate_json(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.2,
            )

            return RelevanceCheckResult(
                is_relevant=result.get("is_relevant", False),
                relevance_score=result.get("relevance_score", 0.0),
                reason=result.get("reason", ""),
                suggestions=result.get("suggestions", []),
            )

        except Exception as e:
            logger.error(f"相关性检查失败: {e}")
            # 默认认为相关
            return RelevanceCheckResult(
                is_relevant=True,
                relevance_score=0.5,
                reason="相关性检查失败，默认视为相关",
            )
