# -*- coding: utf-8 -*-
"""
Agent 主控模块
协调整个 Agentic-RAG 流程：
1. 查询优化
2. 意图识别
3. 智能检索（ReAct Agent）
4. 答案生成
5. 质量检测
"""

import json
import time
from typing import Optional

from config.settings import settings
from core.llm_client import LLMClient
from core.query_optimizer import QueryOptimizer
from core.task_planner import TaskPlanner
from core.retriever import Retriever
from core.reranker import Reranker
from core.generator import Generator
from core.evaluator import Evaluator
from core.retrieval_agent import RetrievalAgent
from core.context_compressor import ContextCompressor
from core.data_organizer import DataOrganizer
from knowledge.qdrant_store import QdrantStore
from knowledge.mysql_store import MySQLStore
from knowledge.search_tool import SearchTool
from models.schemas import (
    QueryState,
    AnswerResult,
    TaskStatus,
    QueryIntent,
)
from utils.logger import logger
from memory.conversation_memory import ConversationMemory


class AgenticRAGAgent:
    """Agentic-RAG 智能代理"""

    def __init__(self):
        logger.info("正在初始化 Agentic-RAG Agent...")

        self.llm_client = LLMClient()

        # 知识源
        self.qdrant_store = QdrantStore()
        self.mysql_store = MySQLStore()
        self.search_tool = SearchTool()

        # Neo4j 图数据库（可选）
        self.neo4j_store = None
        if settings.neo4j_enabled:
            try:
                from knowledge.neo4j_store import Neo4jStore
                self.neo4j_store = Neo4jStore()
                logger.info("Neo4j 图数据库已启用")
            except Exception as e:
                logger.warning(f"Neo4j 初始化失败，图检索不可用: {e}")

        # 核心组件
        self.query_optimizer = QueryOptimizer(self.llm_client)
        self.task_planner = TaskPlanner(self.llm_client)
        self.retriever = Retriever(
            self.llm_client,
            self.qdrant_store,
            self.mysql_store,
            self.search_tool,
            self.neo4j_store,
        )
        self.reranker = Reranker()
        self.generator = Generator(self.llm_client)
        self.evaluator = Evaluator(self.llm_client)
        self.retrieval_agent = RetrievalAgent(self.llm_client, self.retriever, self.reranker)
        self.context_compressor = ContextCompressor(self.llm_client)
        self.data_organizer = DataOrganizer(self.llm_client)

        logger.info("Agentic-RAG Agent 初始化完成")

    async def process_query(
        self,
        query: str,
        user_id: Optional[int] = None,
        conversation_memory: Optional[ConversationMemory] = None,
    ) -> AnswerResult:
        """
        处理用户查询

        Args:
            query: 用户原始问题
            user_id: 当前用户 ID（用于查询用户画像）
            conversation_memory: 对话记忆实例

        Returns:
            最终答案结果
        """
        start_time = time.time()
        logger.info(f"{'='*60}")
        logger.info(f"开始处理查询: {query}")
        logger.info(f"{'='*60}")

        # 获取对话上下文
        conv_context_text = None
        if conversation_memory:
            ctx = conversation_memory.get_context()
            conv_context_text = ctx.to_prompt_text()
            if conv_context_text:
                logger.info(f"已加载对话上下文 ({len(conv_context_text)} 字)")
            await conversation_memory.add_turn("user", query)

        # 压缩上下文（如果超过阈值）
        if conv_context_text and len(conv_context_text) > settings.context_compression_threshold:
            conv_context_text = await self.context_compressor.compress(
                conv_context_text, current_query=query
            )

        # 初始化查询状态
        query_state = QueryState(
            original_query=query,
            user_id=user_id,
            status=TaskStatus.PROCESSING,
        )

        try:
            # ===== 阶段1: 意图识别（先判断是否需要外部知识） =====
            logger.info("【阶段1】意图识别")
            query_state = await self.task_planner.analyze_intent(
                query_state, conversation_context=conv_context_text
            )

            # 判断是否需要外部知识
            if not query_state.needs_external_knowledge:
                logger.info("【分支】无需外部知识，直接生成答案")
                query_state = await self.generator.generate_direct_answer(
                    query_state, conversation_context=conv_context_text
                )

                # 质量检测
                logger.info("【阶段2】质量检测")
                quality_result = await self.evaluator.evaluate(
                    query_state, conversation_context=conv_context_text
                )
                if quality_result.is_acceptable:
                    logger.info(f"直接答案质量合格，得分: {quality_result.quality_score}")
                    query_state.status = TaskStatus.COMPLETED
                elif not settings.enable_retry:
                    logger.warning(f"直接答案质量不合格但已关闭重试，直接返回: {quality_result.feedback}")
                    query_state.status = TaskStatus.COMPLETED
                else:
                    # 质量不合格，降级走检索流程
                    logger.warning(f"直接答案质量不合格: {quality_result.feedback}，降级走检索流程")
                    query_state.needs_external_knowledge = True
                    query_state = await self._query_optimize_and_retrieve(
                        query_state, conv_context_text
                    )
            else:
                # ===== 需要外部知识：先优化查询再检索 =====
                query_state = await self._query_optimize_and_retrieve(
                    query_state, conv_context_text
                )

            # 计算处理时间
            processing_time = time.time() - start_time

            # 保存助手回答到记忆
            if conversation_memory:
                await conversation_memory.add_turn(
                    "assistant",
                    query_state.final_answer,
                    metadata={"confidence": self._calculate_confidence(query_state)},
                )

            result = AnswerResult(
                answer=query_state.final_answer,
                sources=query_state.answer_sources,
                confidence=self._calculate_confidence(query_state),
                query=query_state.original_query,
                optimized_query=query_state.optimized_query,
                retry_count=query_state.retry_count,
                sub_queries_count=0,
                processing_time=processing_time,
                organized_sources=query_state.organized_sources,
            )
            logger.info(f"查询处理完成，耗时: {processing_time:.2f}秒")
            return result

        except Exception as e:
            logger.error(f"查询处理异常: {e}")
            processing_time = time.time() - start_time
            return AnswerResult(
                answer=f"抱歉，处理您的问题时出现错误: {str(e)}",
                sources=[],
                confidence=0.0,
                query=query,
                processing_time=processing_time,
            )

    async def process_query_stream(
        self,
        query: str,
        user_id: Optional[int] = None,
        conversation_memory: Optional[ConversationMemory] = None,
    ):
        """
        流式处理用户查询，通过 SSE 事件逐条推送

        Yields:
            SSE 事件字典:
            - event: "status" | "token" | "sources" | "done" | "error"
            - data: JSON 字符串
        """
        start_time = time.time()
        logger.info(f"{'='*60}")
        logger.info(f"开始流式处理查询: {query}")
        logger.info(f"{'='*60}")

        # 获取对话上下文
        conv_context_text = None
        if conversation_memory:
            ctx = conversation_memory.get_context()
            conv_context_text = ctx.to_prompt_text()
            if conv_context_text:
                logger.info(f"已加载对话上下文 ({len(conv_context_text)} 字)")
            await conversation_memory.add_turn("user", query)

        # 压缩上下文（如果超过阈值）
        if conv_context_text and len(conv_context_text) > settings.context_compression_threshold:
            conv_context_text = await self.context_compressor.compress(
                conv_context_text, current_query=query
            )

        # 初始化查询状态
        query_state = QueryState(
            original_query=query,
            user_id=user_id,
            status=TaskStatus.PROCESSING,
        )

        try:
            # ===== 阶段1: 意图识别 =====
            yield self._sse_event("status", {"stage": "intent", "message": "正在分析问题意图..."})
            query_state = await self.task_planner.analyze_intent(
                query_state, conversation_context=conv_context_text
            )

            answer_parts = []
            sources = []

            if not query_state.needs_external_knowledge:
                # 直接生成答案
                yield self._sse_event("status", {"stage": "generating", "message": "正在生成答案..."})
                async for token in self.generator.generate_direct_answer_stream(
                    query_state, conversation_context=conv_context_text
                ):
                    answer_parts.append(token)
                    yield self._sse_event("token", {"content": token})

                query_state.final_answer = "".join(answer_parts)
                query_state.answer_sources = ["模型直接生成"]
                sources = ["模型直接生成"]

                # 质量检测
                yield self._sse_event("status", {"stage": "evaluating", "message": "正在评估答案质量..."})
                quality_result = await self.evaluator.evaluate(
                    query_state, conversation_context=conv_context_text
                )
                if quality_result.is_acceptable or not settings.enable_retry:
                    query_state.status = TaskStatus.COMPLETED
                else:
                    # 质量不合格，降级走检索流程
                    yield self._sse_event("status", {"stage": "retrieval", "message": "答案质量不足，正在检索补充..."})
                    query_state.needs_external_knowledge = True
                    answer_parts.clear()
                    async for event in self._stream_retrieval_and_generation(
                        query_state, conv_context_text
                    ):
                        if event["event"] == "token":
                            answer_parts.append(event["data"]["content"])
                        elif event["event"] == "sources":
                            sources = event["data"]["sources"]
                        yield event
                    query_state.final_answer = "".join(answer_parts)
            else:
                # 需要外部知识：优化查询 → 检索 → 流式生成
                yield self._sse_event("status", {"stage": "optimizing", "message": "正在优化查询..."})
                query_state = await self.query_optimizer.optimize(
                    query_state, conversation_context=conv_context_text
                )

                async for event in self._stream_retrieval_and_generation(
                    query_state, conv_context_text
                ):
                    if event["event"] == "token":
                        answer_parts.append(event["data"]["content"])
                    elif event["event"] == "sources":
                        sources = event["data"]["sources"]
                    yield event
                query_state.final_answer = "".join(answer_parts)

            # 计算处理时间
            processing_time = time.time() - start_time
            confidence = self._calculate_confidence(query_state)

            # 保存助手回答到记忆
            if conversation_memory:
                await conversation_memory.add_turn(
                    "assistant",
                    query_state.final_answer,
                    metadata={"confidence": confidence},
                )

            # 发送完成事件
            yield self._sse_event("done", {
                "confidence": confidence,
                "processing_time": round(processing_time, 2),
                "retry_count": query_state.retry_count,
                "organized_sources": query_state.organized_sources,
            })

        except Exception as e:
            logger.error(f"流式查询处理异常: {e}")
            yield self._sse_event("error", {"message": f"处理查询时出现错误: {str(e)}"})

    async def _stream_retrieval_and_generation(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ):
        """
        流式检索与生成循环

        Yields:
            SSE 事件字典
        """
        max_retries = settings.max_retries

        while query_state.retry_count <= max_retries:
            # 检索阶段
            yield self._sse_event("status", {"stage": "retrieval", "message": "正在检索相关知识..."})
            query_state = await self.retrieval_agent.retrieve(
                query_state, conversation_context=conversation_context
            )

            # 相关性检查
            relevance_result = await self.retriever.check_relevance(
                query_state.optimized_query or query_state.original_query,
                query_state.retrieved_documents,
            )

            if not relevance_result.is_relevant and settings.enable_retry:
                query_state = await self._handle_low_relevance(
                    query_state, relevance_result,
                    conversation_context=conversation_context
                )
                continue

            # 数据整理
            yield self._sse_event("status", {"stage": "organizing", "message": "正在整理检索数据..."})
            query_state.organized_sources = await self.data_organizer.organize(
                query_state.retrieved_documents
            )

            # 流式生成答案
            yield self._sse_event("status", {"stage": "generating", "message": "正在生成答案..."})
            answer_parts = []
            async for token in self.generator.generate_stream(
                query_state, conversation_context=conversation_context
            ):
                answer_parts.append(token)
                yield self._sse_event("token", {"content": token})

            query_state.final_answer = "".join(answer_parts)

            # 质量检测
            yield self._sse_event("status", {"stage": "evaluating", "message": "正在评估答案质量..."})
            quality_result = await self.evaluator.evaluate(
                query_state, conversation_context=conversation_context
            )

            if quality_result.is_acceptable or not settings.enable_retry:
                query_state.status = TaskStatus.COMPLETED
                # 提取来源
                sources = self.generator._extract_sources(query_state.retrieved_documents)
                yield self._sse_event("sources", {
                    "sources": sources,
                    "organized_sources": query_state.organized_sources,
                })
                return
            else:
                query_state = await self._handle_low_quality(
                    query_state, quality_result,
                    conversation_context=conversation_context
                )

        # 超过最大重试次数
        sources = self.generator._extract_sources(query_state.retrieved_documents)
        yield self._sse_event("sources", {
            "sources": sources,
            "organized_sources": query_state.organized_sources,
        })

    @staticmethod
    def _sse_event(event: str, data: dict) -> dict:
        """构建 SSE 事件"""
        return {"event": event, "data": data}

    async def _query_optimize_and_retrieve(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """先优化查询，再进入检索与生成循环"""
        logger.info("【阶段2】查询优化")
        query_state = await self.query_optimizer.optimize(
            query_state, conversation_context=conversation_context
        )
        return await self._retrieval_and_generation_loop(
            query_state, conversation_context=conversation_context
        )

    async def _retrieval_and_generation_loop(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """
        检索与生成主循环
        """
        max_retries = settings.max_retries

        while query_state.retry_count <= max_retries:
            logger.info(f"检索与生成循环 - 第 {query_state.retry_count + 1} 次")

            # ===== 阶段3: 智能检索 (ReAct Agent) =====
            logger.info("【阶段3】智能检索 (ReAct Agent)")
            query_state = await self.retrieval_agent.retrieve(
                query_state, conversation_context=conversation_context
            )

            # ===== 阶段4: 相关性检查 =====
            logger.info("【阶段4】相关性检查")
            relevance_result = await self.retriever.check_relevance(
                query_state.optimized_query or query_state.original_query,
                query_state.retrieved_documents,
            )

            if not relevance_result.is_relevant:
                logger.warning(f"检索结果不相关: {relevance_result.reason}")
                if not settings.enable_retry:
                    logger.warning("已关闭重试，跳过相关性检查继续生成")
                else:
                    query_state = await self._handle_low_relevance(
                        query_state, relevance_result,
                        conversation_context=conversation_context
                    )
                    continue

            # ===== 阶段5: 数据整理 =====
            logger.info("【阶段5】数据整理")
            query_state.organized_sources = await self.data_organizer.organize(
                query_state.retrieved_documents
            )

            # ===== 阶段6: 答案生成 =====
            logger.info("【阶段6】答案生成")
            query_state = await self.generator.generate(
                query_state, conversation_context=conversation_context
            )

            # ===== 阶段7: 质量检测 =====
            logger.info("【阶段7】质量检测")
            quality_result = await self.evaluator.evaluate(
                query_state, conversation_context=conversation_context
            )

            if quality_result.is_acceptable:
                logger.info(f"答案质量合格，得分: {quality_result.quality_score}")
                query_state.status = TaskStatus.COMPLETED
                return query_state
            elif not settings.enable_retry:
                logger.warning(f"答案质量不合格但已关闭重试，直接返回: {quality_result.feedback}")
                query_state.status = TaskStatus.COMPLETED
                return query_state
            else:
                logger.warning(f"答案质量不合格: {quality_result.feedback}")
                query_state = await self._handle_low_quality(
                    query_state, quality_result,
                    conversation_context=conversation_context
                )

        logger.warning("超过最大重试次数，返回当前最佳答案")
        query_state.status = TaskStatus.COMPLETED
        return query_state

    async def _handle_low_relevance(
        self,
        query_state,
        relevance_result,
        conversation_context: Optional[str] = None,
    ):
        query_state.retry_count += 1
        query_state.status = TaskStatus.RETRYING

        if relevance_result.suggestions:
            suggestion = relevance_result.suggestions[0]
            query_state.optimized_query = (
                f"{query_state.original_query} {suggestion}"
            )

        query_state = await self.query_optimizer.optimize(
            query_state, conversation_context=conversation_context
        )
        return query_state

    async def _handle_low_quality(
        self,
        query_state,
        quality_result,
        conversation_context: Optional[str] = None,
    ):
        query_state.retry_count += 1
        query_state.status = TaskStatus.RETRYING

        from models.schemas import QualityIssue

        if QualityIssue.HALLUCINATION.value in [i.value for i in quality_result.issues]:
            logger.info("检测到幻觉，将更严格地基于参考资料生成")

        if QualityIssue.INCOMPLETE.value in [i.value for i in quality_result.issues]:
            logger.info("检测到回答不完整，将扩大检索范围")
            query_state.optimized_query = (
                f"{query_state.original_query} 详细解释"
            )

        query_state = await self.query_optimizer.optimize(
            query_state, conversation_context=conversation_context
        )
        return query_state

    def _calculate_confidence(self, query_state: QueryState) -> float:
        confidence = 0.5

        if query_state.retrieved_documents:
            avg_score = sum(d.score for d in query_state.retrieved_documents) / len(query_state.retrieved_documents)
            confidence += avg_score * 0.2

        if query_state.retry_count == 0:
            confidence += 0.1
        elif query_state.retry_count >= 2:
            confidence -= 0.1

        if query_state.answer_sources:
            confidence += 0.1

        return min(max(confidence, 0.0), 1.0)

    async def add_documents(self, documents: list[dict]) -> list[str]:
        logger.info(f"开始添加 {len(documents)} 个文档")
        contents = [doc["content"] for doc in documents]
        embeddings = await self.llm_client.generate_embeddings_batch(contents)
        doc_ids = await self.qdrant_store.add_documents(documents, embeddings)
        logger.info(f"成功添加 {len(doc_ids)} 个文档")
        return doc_ids

    async def get_system_status(self) -> dict:
        qdrant_info = await self.qdrant_store.get_collection_info()
        status = {
            "qdrant": qdrant_info,
            "search_enabled": self.search_tool.enabled,
            "neo4j_enabled": settings.neo4j_enabled and self.neo4j_store is not None,
            "settings": {
                "max_retries": settings.max_retries,
                "relevance_threshold": settings.relevance_threshold,
                "quality_threshold": settings.quality_threshold,
                "top_k": settings.top_k,
            },
        }
        if self.neo4j_store:
            try:
                neo4j_stats = await self.neo4j_store.get_stats()
                status["neo4j"] = neo4j_stats
            except Exception:
                status["neo4j"] = {"error": "无法获取统计"}
        return status
