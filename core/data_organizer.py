# -*- coding: utf-8 -*-
"""
数据整理模块
将检索到的文档按来源分组，使用 LLM 整理为可读性强的摘要
"""

from typing import Optional
from core.llm_client import LLMClient
from models.schemas import RetrievedDocument
from utils.logger import logger

# 来源映射: 原始source -> 分组key
SOURCE_MAP = {
    "qdrant": "vector",
    "bm25": "vector",
    "mysql": "mysql",
    "search": "web",
    "graph": "graph",
}

SOURCE_LABELS = {
    "vector": "知识库",
    "mysql": "数据库",
    "web": "网络搜索",
    "graph": "知识图谱",
}


class DataOrganizer:
    """数据整理器：按来源分组并整理检索文档"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        logger.info("数据整理器初始化完成")

    async def organize(
        self, documents: list[RetrievedDocument]
    ) -> dict[str, str]:
        """
        将文档按来源分组并整理为可读摘要

        Args:
            documents: 检索到的文档列表

        Returns:
            {"vector": "...", "mysql": "...", "web": "..."} (仅包含有文档的key)
        """
        if not documents:
            return {}

        groups = self._group_by_source(documents)
        result = {}

        for group_key, docs in groups.items():
            if not docs:
                continue

            if len(docs) <= 2:
                # 少量文档直接拼接，不调用 LLM
                result[group_key] = self._concat_docs(docs)
            else:
                # 多文档用 LLM 整理
                result[group_key] = await self._organize_with_llm(
                    group_key, docs
                )

        logger.info(
            f"数据整理完成，分组: {', '.join(f'{k}({len(groups[k])}篇)' for k in result)}"
        )
        return result

    def _group_by_source(
        self, documents: list[RetrievedDocument]
    ) -> dict[str, list[RetrievedDocument]]:
        """按来源类型分组"""
        groups: dict[str, list[RetrievedDocument]] = {
            "vector": [],
            "mysql": [],
            "web": [],
            "graph": [],
        }
        for doc in documents:
            key = SOURCE_MAP.get(doc.source, "vector")
            groups[key].append(doc)
        return groups

    def _concat_docs(self, docs: list[RetrievedDocument]) -> str:
        """少量文档直接拼接"""
        parts = []
        for i, doc in enumerate(docs, 1):
            parts.append(f"[{i}] {doc.content}")
        return "\n\n".join(parts)

    async def _organize_with_llm(
        self, group_key: str, docs: list[RetrievedDocument]
    ) -> str:
        """使用 LLM 将多篇文档整理为连贯摘要"""
        label = SOURCE_LABELS.get(group_key, group_key)

        docs_text = []
        for i, doc in enumerate(docs, 1):
            docs_text.append(f"--- 文档 {i} ---\n{doc.content}")

        system_prompt = f"""你是数据整理专家。将以下来自「{label}」的多篇检索文档整理为一段连贯、易读的摘要。

## 整理规则
1. 合并重复信息，保留有价值的细节
2. 保持事实准确，不编造内容
3. 使用清晰的段落结构
4. 如有冲突信息，保留更详细的版本并标注差异
5. 输出纯文本，不要使用 markdown 格式"""

        prompt = "以下是需要整理的文档：\n\n" + "\n\n".join(docs_text)

        try:
            summary = await self.llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.3,
                max_tokens=1500,
            )
            return summary.strip()
        except Exception as e:
            logger.error(f"LLM 数据整理失败 ({group_key}): {e}")
            return self._concat_docs(docs)
