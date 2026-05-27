# -*- coding: utf-8 -*-
"""
答案生成模块
负责将检索结果与查询融合，生成最终答案
实现 RAG (Retrieval-Augmented Generation) 流程
"""

from typing import Optional
from core.llm_client import LLMClient
from models.schemas import (
    QueryState,
    RetrievedDocument,
    AnswerResult,
)
from utils.logger import logger
from utils.helpers import format_sources


class Generator:
    """答案生成器"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        logger.info("答案生成器初始化完成")

    async def generate(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """
        生成最终答案

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文文本

        Returns:
            更新后的查询状态（包含生成的答案）
        """
        query = query_state.optimized_query or query_state.original_query
        documents = query_state.retrieved_documents

        logger.info(f"开始生成答案，文档数: {len(documents)}")

        try:
            # 优先使用整理后的数据，否则回退到原始文档
            if query_state.organized_sources:
                context = self._build_context_from_organized(query_state.organized_sources)
            else:
                context = self._build_context(documents)
            answer = await self._generate_answer(
                query, context, documents, conversation_context
            )
            sources = self._extract_sources(documents)

            query_state.final_answer = answer
            query_state.answer_sources = sources

            logger.info("答案生成完成")
            return query_state

        except Exception as e:
            logger.error(f"答案生成失败: {e}")
            query_state.final_answer = "抱歉，生成答案时出现错误，请稍后重试。"
            query_state.error_message = str(e)
            return query_state

    async def generate_stream(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ):
        """
        流式生成答案（逐 token yield）

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文文本

        Yields:
            逐个生成的 token 文本片段
        """
        query = query_state.optimized_query or query_state.original_query
        documents = query_state.retrieved_documents

        # 优先使用整理后的数据
        if query_state.organized_sources:
            context = self._build_context_from_organized(query_state.organized_sources)
        else:
            context = self._build_context(documents)

        system_prompt = """你是一位知识渊博的专业助手。用户会向你提问，你需要基于已有的知识储备直接、自然地回答。

## 回答原则

1. 像专家对话一样回答，不要说"根据资料"、"根据检索结果"之类的话
2. 引用信息时使用 [数字] 格式标注来源编号
3. 覆盖问题的所有方面，不遗漏关键信息
4. 使用清晰的结构组织答案（分点或分段）
5. 如果信息不足，坦诚告知用户，不要编造
6. 结合对话历史理解用户意图"""

        prompt_parts = []
        if conversation_context:
            prompt_parts.append(f"## 对话历史\n{conversation_context}")
        prompt_parts.append(f"## 用户问题\n{query}")
        prompt_parts.append(f"## 背景知识\n{context}")
        prompt_parts.append("请直接回答用户的问题。")

        prompt = "\n\n".join(prompt_parts)

        async for token in self.llm.generate_stream(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.6,
            max_tokens=2000,
        ):
            yield token

    async def generate_direct_answer_stream(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ):
        """
        流式直接生成答案（不使用检索结果）

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文文本

        Yields:
            逐个生成的 token 文本片段
        """
        query = query_state.optimized_query or query_state.original_query

        system_prompt = """你是知识问答助手。基于自身知识直接回答用户问题。

## 回答规则

1. 只回答你确定的事实，不确定时明确说明
2. 使用简洁清晰的结构（分点或分段）
3. 区分事实与推测，推测部分必须标注
4. 如果问题涉及对话历史中的实体，结合上下文理解后再回答"""

        prompt_parts = []
        if conversation_context:
            prompt_parts.append(f"## 对话历史\n{conversation_context}")
        prompt_parts.append(f"## 当前问题\n{query}")

        async for token in self.llm.generate_stream(
            prompt="\n\n".join(prompt_parts),
            system_prompt=system_prompt,
            temperature=0.6,
        ):
            yield token

    async def generate_direct_answer(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """
        直接生成答案（不使用检索结果）

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文文本

        Returns:
            更新后的查询状态
        """
        query = query_state.optimized_query or query_state.original_query
        logger.info(f"直接生成答案: {query}")

        try:
            system_prompt = """你是知识问答助手。基于自身知识直接回答用户问题。

## 回答规则

1. 只回答你确定的事实，不确定时明确说明
2. 使用简洁清晰的结构（分点或分段）
3. 区分事实与推测，推测部分必须标注
4. 如果问题涉及对话历史中的实体，结合上下文理解后再回答"""

            prompt_parts = []
            if conversation_context:
                prompt_parts.append(f"## 对话历史\n{conversation_context}")
            prompt_parts.append(f"## 当前问题\n{query}")

            answer = await self.llm.generate(
                prompt="\n\n".join(prompt_parts),
                system_prompt=system_prompt,
                temperature=0.6,
            )

            query_state.final_answer = answer
            query_state.answer_sources = ["模型直接生成"]
            logger.info("直接答案生成完成")
            return query_state

        except Exception as e:
            logger.error(f"直接答案生成失败: {e}")
            query_state.final_answer = "抱歉，生成答案时出现错误。"
            return query_state

    def _build_context(
        self,
        documents: list[RetrievedDocument],
        max_length: int = 4000,
    ) -> str:
        """构建上下文字符串"""
        if not documents:
            return "暂无相关参考资料。"

        context_parts = []
        current_length = 0

        for i, doc in enumerate(documents):
            doc_text = f"【参考资料 {i+1}】"
            if doc.source:
                doc_text += f"（来源：{doc.source}）"
            doc_text += f"\n{doc.content}\n"

            if current_length + len(doc_text) > max_length:
                break

            context_parts.append(doc_text)
            current_length += len(doc_text)

        return "\n".join(context_parts)

    SOURCE_LABELS = {
        "vector": "知识库",
        "mysql": "数据库查询",
        "web": "网络搜索",
    }

    def _build_context_from_organized(
        self,
        organized_sources: dict[str, str],
    ) -> str:
        """从整理后的数据构建上下文"""
        if not organized_sources:
            return "暂无相关背景知识。"

        parts = []
        for key in ["vector", "mysql", "web"]:
            if key in organized_sources and organized_sources[key]:
                label = self.SOURCE_LABELS.get(key, key)
                parts.append(f"【{label}】\n{organized_sources[key]}")

        return "\n\n".join(parts) if parts else "暂无相关背景知识。"

    async def _generate_answer(
        self,
        query: str,
        context: str,
        documents: list[RetrievedDocument],
        conversation_context: Optional[str] = None,
    ) -> str:
        """
        调用 LLM 生成答案

        Args:
            query: 用户查询
            context: 检索到的参考资料
            documents: 参考文档
            conversation_context: 对话历史上下文

        Returns:
            生成的答案
        """
        system_prompt = """你是一位知识渊博的专业助手。用户会向你提问，你需要基于已有的知识储备直接、自然地回答。

## 回答原则

1. 像专家对话一样回答，不要说"根据资料"、"根据检索结果"之类的话
2. 引用信息时使用 [数字] 格式标注来源编号
3. 覆盖问题的所有方面，不遗漏关键信息
4. 使用清晰的结构组织答案（分点或分段）
5. 如果信息不足，坦诚告知用户，不要编造
6. 结合对话历史理解用户意图"""

        prompt_parts = []
        if conversation_context:
            prompt_parts.append(f"## 对话历史\n{conversation_context}")
        prompt_parts.append(f"## 用户问题\n{query}")
        prompt_parts.append(f"## 背景知识\n{context}")
        prompt_parts.append("请直接回答用户的问题。")

        prompt = "\n\n".join(prompt_parts)

        answer = await self.llm.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.6,
            max_tokens=2000,
        )

        return answer

    def _extract_sources(
        self,
        documents: list[RetrievedDocument],
    ) -> list[str]:
        """提取文档来源"""
        sources = []
        for doc in documents:
            if doc.metadata.get("url"):
                sources.append(doc.metadata["url"])
            elif doc.metadata.get("title"):
                sources.append(doc.metadata["title"])
            elif doc.source:
                sources.append(doc.source)
        return list(dict.fromkeys(sources))

    async def generate_with_sub_queries(
        self,
        query_state: QueryState,
    ) -> QueryState:
        """基于子查询结果生成答案"""
        query = query_state.original_query
        sub_queries = query_state.sub_queries

        logger.info(f"基于 {len(sub_queries)} 个子查询生成答案")

        try:
            sub_results = []
            for sq in sub_queries:
                if sq.result:
                    sub_results.append(
                        f"问题：{sq.query}\n回答：{sq.result}"
                    )

            all_documents = []
            for sq in sub_queries:
                all_documents.extend(sq.documents)

            context = self._build_context(all_documents)

            system_prompt = """你是知识问答助手。根据多个子问题的回答和参考资料，综合回答用户的原始问题。

## 回答规则

1. 综合所有子问题结果，给出完整统一的回答
2. 保持逻辑清晰，结构合理
3. 信息有冲突时以参考资料为准
4. 使用 [数字] 格式标注来源
5. 资料不相关或不足时，直接说无法回答，不要描述或提及检索到了什么资料"""

            sub_results_text = "\n\n".join(sub_results)
            prompt = f"""## 原始问题
{query}

## 子问题分析结果
{sub_results_text}

## 参考资料
{context}

请综合以上信息，回答用户的原始问题。"""

            answer = await self.llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.6,
            )

            sources = self._extract_sources(all_documents)

            query_state.final_answer = answer
            query_state.answer_sources = sources

            logger.info("基于子查询的答案生成完成")
            return query_state

        except Exception as e:
            logger.error(f"子查询答案生成失败: {e}")
            query_state.final_answer = "抱歉，处理复杂问题时出现错误。"
            return query_state
