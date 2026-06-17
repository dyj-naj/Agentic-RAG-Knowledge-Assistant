# -*- coding: utf-8 -*-
"""
评测数据集管理
支持 YAML/JSON 格式的加载/保存，以及基于知识库文档的自动生成
"""

import json
import random
from pathlib import Path
from typing import Optional

import yaml

from core.llm_client import LLMClient
from evaluation.schemas import EvalDataset, EvalQuestion
from knowledge.qdrant_store import QdrantStore
from knowledge.file_parser import parse_file
from utils.logger import logger


class DatasetManager:
    """评测数据集的加载与保存"""

    @staticmethod
    def load(path: str) -> EvalDataset:
        """
        从 YAML 或 JSON 文件加载评测数据集

        Args:
            path: 文件路径（.yaml / .yml / .json）

        Returns:
            EvalDataset 实例
        """
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"数据集文件不存在: {path}")

        content = p.read_text(encoding="utf-8")

        if p.suffix in (".yaml", ".yml"):
            data = yaml.safe_load(content)
        elif p.suffix == ".json":
            data = json.loads(content)
        else:
            raise ValueError(f"不支持的文件格式: {p.suffix}，请使用 .yaml 或 .json")

        dataset = EvalDataset(**data)
        logger.info(f"加载评测数据集: {dataset.name}，共 {len(dataset.questions)} 条问题")
        return dataset

    @staticmethod
    def save(dataset: EvalDataset, path: str):
        """
        保存评测数据集到 YAML 或 JSON 文件

        Args:
            dataset: 评测数据集
            path: 输出文件路径
        """
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)

        data = dataset.model_dump()

        if p.suffix in (".yaml", ".yml"):
            content = yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False)
        elif p.suffix == ".json":
            content = json.dumps(data, ensure_ascii=False, indent=2)
        else:
            raise ValueError(f"不支持的文件格式: {p.suffix}")

        p.write_text(content, encoding="utf-8")
        logger.info(f"保存评测数据集: {path}，共 {len(dataset.questions)} 条问题")

    @staticmethod
    def merge(*datasets: EvalDataset) -> EvalDataset:
        """合并多个数据集"""
        all_questions = []
        names = []
        for ds in datasets:
            all_questions.extend(ds.questions)
            names.append(ds.name)

        # 去重（按 id）
        seen_ids = set()
        unique_questions = []
        for q in all_questions:
            if q.id not in seen_ids:
                seen_ids.add(q.id)
                unique_questions.append(q)

        return EvalDataset(
            name="+".join(names),
            description=f"合并自: {', '.join(names)}",
            questions=unique_questions,
        )


class DatasetGenerator:
    """从知识库文档自动生成评测数据集"""

    def __init__(self, llm_client: LLMClient, qdrant_store: Optional[QdrantStore] = None):
        self.llm = llm_client
        self.qdrant = qdrant_store

    async def generate_from_documents(
        self,
        documents: list[dict],
        num_questions_per_doc: int = 2,
        dataset_name: str = "auto-generated",
    ) -> EvalDataset:
        """
        从文档列表自动生成评测数据集

        Args:
            documents: 文档列表，每项需有 "content" 字段
            num_questions_per_doc: 每篇文档生成的问题数
            dataset_name: 数据集名称

        Returns:
            生成的评测数据集
        """
        all_questions = []
        doc_count = len(documents)

        for i, doc in enumerate(documents):
            content = doc.get("content", "")
            source = doc.get("source", f"doc_{i}")

            if not content or len(content) < 50:
                continue

            logger.info(f"[{i+1}/{doc_count}] 正在为文档生成评测问题: {source[:30]}...")

            try:
                questions = await self._generate_qa_from_text(
                    content, source, num_questions_per_doc, len(all_questions)
                )
                all_questions.extend(questions)
            except Exception as e:
                logger.error(f"为文档 {source} 生成问题失败: {e}")
                continue

        dataset = EvalDataset(
            name=dataset_name,
            description=f"基于 {doc_count} 篇文档自动生成的评测数据集",
            questions=all_questions,
        )

        logger.info(f"评测数据集生成完成，共 {len(all_questions)} 条问题")
        return dataset

    async def generate_from_qdrant(
        self,
        sample_size: int = 20,
        num_questions_per_doc: int = 2,
        collection_name: Optional[str] = None,
        dataset_name: str = "qdrant-auto-generated",
    ) -> EvalDataset:
        """
        从 Qdrant 知识库采样文档并生成评测数据集

        Args:
            sample_size: 采样文档数
            num_questions_per_doc: 每篇文档生成的问题数
            collection_name: Qdrant 集合名（None 则用默认）
            dataset_name: 数据集名称
        """
        if not self.qdrant:
            raise ValueError("未初始化 QdrantStore，无法从 Qdrant 采样")

        # 从 Qdrant 获取文档
        all_docs = await self.qdrant.get_all_documents(limit=500)

        if not all_docs:
            raise ValueError("Qdrant 中没有文档，请先导入知识库文档")

        # 随机采样
        sampled = random.sample(all_docs, min(sample_size, len(all_docs)))
        documents = [{"content": doc.content, "source": doc.source or doc.doc_id} for doc in sampled]

        return await self.generate_from_documents(
            documents, num_questions_per_doc, dataset_name
        )

    async def generate_from_files(
        self,
        file_paths: list[str],
        num_questions_per_doc: int = 2,
        dataset_name: str = "file-auto-generated",
    ) -> EvalDataset:
        """
        从本地文件生成评测数据集

        Args:
            file_paths: 文件路径列表
            num_questions_per_doc: 每篇文档生成的问题数
            dataset_name: 数据集名称
        """
        documents = []
        for fp in file_paths:
            try:
                text = parse_file(fp)
                if text:
                    documents.append({"content": text, "source": Path(fp).name})
            except Exception as e:
                logger.error(f"解析文件 {fp} 失败: {e}")

        if not documents:
            raise ValueError("未能从任何文件中提取到有效内容")

        return await self.generate_from_documents(
            documents, num_questions_per_doc, dataset_name
        )

    async def _generate_qa_from_text(
        self,
        text: str,
        source: str,
        num_questions: int,
        offset: int = 0,
    ) -> list[EvalQuestion]:
        """
        用 LLM 从一段文本生成 QA 对

        Args:
            text: 文档内容
            source: 文档来源标识
            num_questions: 生成问题数
            offset: ID 偏移量

        Returns:
            生成的评测问题列表
        """
        # 截取文档（避免太长）
        doc_text = text[:2000]

        system_prompt = f"""你是评测数据集生成专家。根据给定的文档内容，生成 {num_questions} 个高质量的问答对，用于评测 RAG 系统。

## 要求

1. 问题类型要多样化：事实查询、多步推理、比较分析、总结归纳
2. 难度分布：1 个 easy、1 个 medium（如果 num_questions >= 2）
3. 标准答案必须完全基于文档内容，不能编造
4. 标注关键上下文：从文档中提取回答该问题所需的关键段落

## 输出格式（严格 JSON 数组）

[
    {{
        "question": "问题内容",
        "ground_truth": "标准答案（基于文档的完整回答）",
        "contexts": ["关键上下文段落1", "关键上下文段落2"],
        "category": "分类（事实查询/多步推理/比较分析/总结归纳）",
        "difficulty": "easy/medium/hard"
    }}
]

只输出 JSON 数组，不要输出其他内容。"""

        prompt = f"""## 文档来源
{source}

## 文档内容
{doc_text}

请根据上述文档生成 {num_questions} 个评测问答对。"""

        try:
            result = await self.llm.generate_json(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.7,
            )

            # generate_json 可能返回 dict 或 list
            if isinstance(result, dict):
                # 尝试从 dict 中提取列表
                qa_list = result.get("questions", result.get("items", [result]))
            elif isinstance(result, list):
                qa_list = result
            else:
                return []

            questions = []
            for j, qa in enumerate(qa_list):
                if not isinstance(qa, dict):
                    continue
                q_id = f"q{offset + j + 1:04d}"
                questions.append(EvalQuestion(
                    id=q_id,
                    question=qa.get("question", ""),
                    ground_truth=qa.get("ground_truth", ""),
                    contexts=qa.get("contexts", []),
                    category=qa.get("category", "general"),
                    difficulty=qa.get("difficulty", "medium"),
                    metadata={"source": source},
                ))

            return questions

        except Exception as e:
            logger.error(f"LLM 生成 QA 对失败: {e}")
            return []
