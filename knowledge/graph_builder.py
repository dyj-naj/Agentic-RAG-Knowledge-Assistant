# -*- coding: utf-8 -*-
"""
知识图谱构建器
从文档文本块中用 LLM 抽取实体和关系，写入 Neo4j 图谱
"""

from typing import Optional

from core.llm_client import LLMClient
from knowledge.neo4j_store import Neo4jStore
from utils.logger import logger


# 实体类型定义
ENTITY_TYPES = "person(人物), concept(概念), technology(技术), organization(组织), location(地点), event(事件), product(产品)"

EXTRACT_SYSTEM_PROMPT = f"""你是一个知识图谱实体抽取专家。从给定文本中抽取实体和它们之间的关系。

## 实体类型
{ENTITY_TYPES}

## 抽取规则
1. 实体名称使用文本中的原始表述，保持简洁（不超过 20 字）
2. 同一实体只出现一次（去重）
3. 关系描述简洁明了（不超过 10 字）
4. 只抽取文本中明确提到的实体和关系，不要推测
5. 每段文本抽取 3-10 个实体

## 输出格式（严格 JSON，不要输出其他内容）
{{
    "entities": [
        {{"name": "实体名", "type": "实体类型"}}
    ],
    "relations": [
        {{"source": "源实体", "target": "目标实体", "relation": "关系描述"}}
    ]
}}"""


class GraphBuilder:
    """
    知识图谱构建器
    从文档块中抽取实体关系，构建 Neo4j 图谱
    """

    def __init__(self, llm_client: LLMClient, neo4j_store: Neo4jStore):
        self.llm = llm_client
        self.neo4j = neo4j_store

    async def build_from_chunks(
        self,
        chunks: list[dict],
        user_id: Optional[int] = None,
    ):
        """
        从文本块列表构建知识图谱

        Args:
            chunks: 文本块列表，每个块包含 id, content, source, metadata
            user_id: 用户 ID
        """
        if not chunks:
            return

        logger.info(f"开始构建知识图谱: {len(chunks)} 个块, user_id={user_id}")
        total_entities = 0
        total_relations = 0

        for i, chunk in enumerate(chunks):
            try:
                # 抽取实体和关系
                extraction = await self._extract_entities(chunk["content"])
                entities = extraction.get("entities", [])
                relations = extraction.get("relations", [])

                if not entities:
                    continue

                # 去重实体（按 name）
                seen_names = set()
                unique_entities = []
                for ent in entities:
                    if ent["name"] not in seen_names:
                        seen_names.add(ent["name"])
                        unique_entities.append(ent)

                # 过滤关系（确保两端实体都存在）
                entity_names = {e["name"] for e in unique_entities}
                valid_relations = [
                    r for r in relations
                    if r["source"] in entity_names and r["target"] in entity_names
                ]

                # 写入图谱
                await self.neo4j.add_document_entities(
                    doc_id=chunk["id"],
                    content=chunk["content"],
                    entities=unique_entities,
                    relations=valid_relations,
                    user_id=user_id,
                    source=chunk.get("source", "unknown"),
                    file_name=chunk.get("metadata", {}).get("file_name", ""),
                    chunk_index=chunk.get("metadata", {}).get("chunk_index", 0),
                )

                total_entities += len(unique_entities)
                total_relations += len(valid_relations)

                if (i + 1) % 10 == 0:
                    logger.info(f"图谱构建进度: {i + 1}/{len(chunks)}")

            except Exception as e:
                logger.warning(f"块 {i} 图谱构建失败，跳过: {e}")
                continue

        logger.info(
            f"知识图谱构建完成: {len(chunks)} 块, "
            f"实体 {total_entities}, 关系 {total_relations}"
        )

    async def extract_entities_from_query(self, query: str) -> list[str]:
        """
        从用户查询中提取实体名称（用于图检索）

        Args:
            query: 用户查询文本

        Returns:
            实体名称列表
        """
        try:
            result = await self._extract_entities(query)
            entities = result.get("entities", [])
            names = [e["name"] for e in entities if e.get("name")]
            logger.info(f"查询实体提取: {names}")
            return names
        except Exception as e:
            logger.warning(f"查询实体提取失败: {e}")
            return []

    async def _extract_entities(self, text: str) -> dict:
        """
        调用 LLM 从文本中抽取实体和关系

        Args:
            text: 输入文本

        Returns:
            {"entities": [...], "relations": [...]}
        """
        prompt = f"""请从以下文本中抽取实体和关系：

---
{text}
---

输出严格 JSON 格式。"""

        result = await self.llm.generate_json(
            prompt=prompt,
            system_prompt=EXTRACT_SYSTEM_PROMPT,
            temperature=0.1,
        )

        # 兼容 LLM 返回异常格式
        if not isinstance(result, dict):
            return {"entities": [], "relations": []}

        entities = result.get("entities", [])
        relations = result.get("relations", [])

        # 过滤无效实体
        valid_entities = [
            e for e in entities
            if isinstance(e, dict) and e.get("name") and e.get("type")
        ]
        valid_relations = [
            r for r in relations
            if isinstance(r, dict) and r.get("source") and r.get("target")
        ]

        return {
            "entities": valid_entities,
            "relations": valid_relations,
        }
