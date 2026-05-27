# -*- coding: utf-8 -*-
"""
任务规划模块
负责查询意图识别和复杂问题的任务拆解
"""

from typing import Optional
from core.llm_client import LLMClient
from models.schemas import QueryState, QueryIntent, SubQuery, TaskStatus
from utils.logger import logger


class TaskPlanner:
    """
    任务规划器
    功能：
    1. 意图识别 - 判断查询是否需要外部知识
    2. 任务拆解 - 将复杂问题分解为子任务
    """

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        logger.info("任务规划器初始化完成")

    async def analyze_intent(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """
        分析查询意图

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文

        Returns:
            更新后的查询状态
        """
        query = query_state.optimized_query or query_state.original_query
        logger.info(f"分析查询意图: {query}")

        try:
            intent_result = await self._classify_intent(
                query, conversation_context
            )

            query_state.intent = intent_result.get("intent", "need_retrieval")
            query_state.needs_external_knowledge = (
                query_state.intent == QueryIntent.NEED_RETRIEVAL.value
            )

            logger.info(
                f"意图识别完成: {query_state.intent}, "
                f"需要外部知识: {query_state.needs_external_knowledge}"
            )
            return query_state

        except Exception as e:
            logger.error(f"意图识别失败: {e}")
            query_state.intent = QueryIntent.NEED_RETRIEVAL.value
            query_state.needs_external_knowledge = True
            return query_state

    async def _classify_intent(
        self, query: str, conversation_context: Optional[str] = None
    ) -> dict:
        """
        调用 LLM 进行意图分类

        Args:
            query: 查询文本
            conversation_context: 对话历史上下文

        Returns:
            分类结果
        """
        system_prompt = """你是 Query Intent Classifier。

你的任务：
判断用户问题是否需要依赖“模型外部信息”。

只能分类为：

- direct_answer
- need_retrieval
- clarification

---

# 分类规则

## direct_answer

模型自身知识足够回答。

包括：

- 通用知识
- 数学计算
- 编程基础
- 常识
- 简单解释
例如：

- “什么是Redis”
- “Python怎么定义类”
- “1+1等于几”
---
## need_retrieval
只要问题依赖以下任意内容：
- 用户历史
- 长期记忆
- 用户偏好
- 私有知识
- 内部文档
- 实时信息
- 数据库
- RAG
- WebSearch
- API数据
都必须归类：
need_retrieval
例如：
- “我喜欢什么”
- “你还记得我之前做过什么项目吗”
- “我们RAG怎么做的”
- “今天AI圈有什么新闻”
注意：
不能猜测用户信息。
只要依赖真实历史或外部数据，就必须 retrieval。
---
## clarification
问题信息不完整或存在歧义。
例如：
- “那个方案怎么样”
- “它为什么坏了”
---
# 判断原则
1. 只要依赖用户画像 → need_retrieval
2. 只要依赖实时/外部数据 → need_retrieval
3. 不确定时，优先 -> need_retrieval
4. 如果当前的历史对话可以回答当前问题，优先 -> direct_answer
---
# 输出格式（严格 JSON）
{
  "intent": "direct_answer | need_retrieval | clarification",
  "confidence": 0.0-1.0,
  "reason": "一句话原因"
}
"""

        prompt_parts = []
        if conversation_context:
            prompt_parts.append(f"## 对话历史\n{conversation_context}")
        prompt_parts.append(f"## 当前查询\n{query}")

        result = await self.llm.generate_json(
            prompt="\n\n".join(prompt_parts),
            system_prompt=system_prompt,
            temperature=0.1,
        )

        return result

    async def decompose_query(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """
        将复杂问题拆解为子任务

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文

        Returns:
            更新后的查询状态
        """
        query = query_state.optimized_query or query_state.original_query
        logger.info(f"开始任务拆解: {query}")

        try:
            decomposition_result = await self._decompose_with_llm(
                query, conversation_context
            )

            sub_queries = []
            for i, sub in enumerate(decomposition_result.get("sub_queries", [])):
                sub_query = SubQuery(
                    id=i + 1,
                    query=sub.get("query", ""),
                    purpose=sub.get("purpose", ""),
                    status=TaskStatus.PENDING,
                )
                sub_queries.append(sub_query)

            if not sub_queries:
                sub_queries.append(
                    SubQuery(
                        id=1,
                        query=query,
                        purpose="原始查询",
                        status=TaskStatus.PENDING,
                    )
                )

            query_state.sub_queries = sub_queries
            logger.info(f"任务拆解完成，共 {len(sub_queries)} 个子任务")
            return query_state

        except Exception as e:
            logger.error(f"任务拆解失败: {e}")
            query_state.sub_queries = [
                SubQuery(
                    id=1,
                    query=query,
                    purpose="原始查询",
                    status=TaskStatus.PENDING,
                )
            ]
            return query_state

    async def _decompose_with_llm(
        self, query: str, conversation_context: Optional[str] = None
    ) -> dict:
        """调用 LLM 进行任务拆解"""
        system_prompt = """你是问题分析专家。判断用户查询是否需要拆解为多个子问题。

## 拆解规则

**需要拆解的情况：**
- 查询包含多个独立子问题（用"并且"、"另外"、"同时"连接）
- 查询需要多步推理才能回答
- 查询涉及多个不同实体的对比

**不需要拆解的情况：**
- 单一明确的问题，即使较复杂
- 问题虽长但围绕单一主题
- 拆解后子问题之间强耦合，分开反而失去语义

## 输出格式（严格 JSON）

{
    "is_complex": true,
    "reason": "拆解原因",
    "sub_queries": [
        {"query": "子问题1（自包含）", "purpose": "目的", "dependencies": []},
        {"query": "子问题2（自包含）", "purpose": "目的", "dependencies": [1]}
    ]
}

如果不需要拆解，sub_queries 留空数组。"""

        prompt_parts = []
        if conversation_context:
            prompt_parts.append(f"## 对话历史\n{conversation_context}")
        prompt_parts.append(f"## 待分析查询\n{query}")

        result = await self.llm.generate_json(
            prompt="\n\n".join(prompt_parts),
            system_prompt=system_prompt,
            temperature=0.2,
        )

        return result

    async def should_decompose(self, query: str) -> bool:
        """判断是否需要拆解问题（启发式快速判断）"""
        if len(query) < 20:
            return False
        if query.count("？") > 1 or query.count("?") > 1:
            return True
        conjunctions = ["并且", "同时", "另外", "还有", "以及", "和", "与"]
        if any(conj in query for conj in conjunctions):
            return True
        return False
