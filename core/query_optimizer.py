# -*- coding: utf-8 -*-
"""
查询优化模块
负责对用户原始问题进行改写、扩展和优化，提升检索效果
"""

from typing import Optional
from core.llm_client import LLMClient
from models.schemas import QueryState
from utils.logger import logger


class QueryOptimizer:
    """
    查询优化器
    功能：
    1. 提问重写 - 使问题更清晰明确
    2. 语义扩展 - 添加同义词和相关概念
    3. 补充上下文 - 补充隐式信息
    4. 消歧 - 结合对话历史消解代词和省略
    """

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        logger.info("查询优化器初始化完成")

    async def optimize(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """
        优化用户查询

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文

        Returns:
            更新后的查询状态
        """
        original_query = query_state.original_query
        logger.info(f"开始优化查询: {original_query}")

        try:
            optimized_result = await self._call_llm_for_optimization(
                original_query,
                query_state.optimization_history,
                conversation_context,
            )

            query_state.optimized_query = optimized_result.get(
                "optimized_query", original_query
            )
            query_state.optimization_history.append(original_query)

            logger.info(f"查询优化完成: {query_state.optimized_query}")
            return query_state

        except Exception as e:
            logger.error(f"查询优化失败: {e}")
            query_state.optimized_query = original_query
            return query_state

    async def _call_llm_for_optimization(
        self,
        query: str,
        history: list[str],
        conversation_context: Optional[str] = None,
    ) -> dict:
        """
        调用 LLM 执行查询优化

        Args:
            query: 原始查询
            history: 优化历史
            conversation_context: 对话历史上下文

        Returns:
            优化结果字典
        """
        system_prompt = """你是查询优化专家。你的唯一任务是将用户输入改写为适合向量检索和知识库匹配的独立完整查询。

## 优化规则（必须严格遵守）

1. **指代消解**：将代词（它、他、她、这个、那个、其）替换为对话历史中明确的实体名称
2. **省略补全**：补全用户省略的主语、宾语、限定条件，使查询自包含
3. **去除冗余**：删除口语化的填充词（嗯、那个、就是说），保留核心语义
4. **保留原意**：不得改变用户的真实意图，不得添加用户未表达的需求
5. **生成检索查询**：输出 1-2 个独立的检索查询，覆盖用户意图的不同角度

## 输出格式（严格 JSON，不要输出任何其他内容）

{
    "original_intent": "用户的真实意图（一句话）",
    "optimized_query": "优化后的主查询（自包含、无代词、无歧义）",
    "search_queries": ["检索查询1", "检索查询2"],
    "keywords": ["关键词1", "关键词2", "关键词3"],
    "changes": ["做了哪些修改及原因"]
}"""

        prompt_parts = []

        if conversation_context:
            prompt_parts.append(f"## 对话历史（用于理解上下文和指代关系）\n{conversation_context}")

        prompt_parts.append(f"## 当前用户输入\n{query}")

        if history:
            recent = history[-3:]
            prompt_parts.append(
                "## 已优化过的查询（避免重复）\n"
                + "\n".join(f"- {h}" for h in recent)
            )

        prompt = "\n\n".join(prompt_parts)

        result = await self.llm.generate_json(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.2,
        )

        return result

    async def expand_query(self, query: str) -> list[str]:
        """查询扩展 - 生成多个相关查询"""
        system_prompt = """你是查询扩展专家。请为用户查询生成 3-5 个语义相关的查询，用于扩大检索范围。

规则：
1. 保持原始查询的核心意图不变
2. 使用不同的表述方式和同义词
3. 覆盖不同角度（原因、方法、对比、影响）
4. 每个扩展查询必须是独立完整的句子

返回 JSON：
{"expanded_queries": ["查询1", "查询2", "查询3"]}"""

        result = await self.llm.generate_json(
            prompt=f"请扩展以下查询：\n{query}",
            system_prompt=system_prompt,
            temperature=0.4,
        )

        return result.get("expanded_queries", [query])

    async def extract_keywords(self, query: str) -> list[str]:
        """提取查询关键词"""
        system_prompt = """从用户查询中提取用于检索的关键词。

规则：
1. 核心实体（人名、地名、组织、产品、技术名词）
2. 关键概念和专业术语
3. 时间、地点等限定词
4. 排除停用词和通用词汇

返回 JSON：
{"keywords": ["关键词1", "关键词2"], "entities": ["实体1", "实体2"]}"""

        result = await self.llm.generate_json(
            prompt=f"请提取以下查询的关键词：\n{query}",
            system_prompt=system_prompt,
            temperature=0.1,
        )

        keywords = result.get("keywords", [])
        entities = result.get("entities", [])
        return list(set(keywords + entities))
