# -*- coding: utf-8 -*-
"""
评测数据模型
定义评测数据集、指标、结果等核心数据结构
"""

from typing import Optional
from pydantic import BaseModel, Field


class EvalQuestion(BaseModel):
    """单条评测问题"""

    id: str
    question: str
    ground_truth: str = Field(description="标准答案")
    contexts: list[str] = Field(default_factory=list, description="标准参考文档片段")
    category: str = Field(default="general", description="分类标签")
    difficulty: str = Field(default="medium", description="easy/medium/hard")
    metadata: dict = Field(default_factory=dict)


class EvalDataset(BaseModel):
    """评测数据集"""

    name: str
    description: str = ""
    questions: list[EvalQuestion] = Field(default_factory=list)


class RetrievalMetrics(BaseModel):
    """检索质量指标"""

    recall_at_k: float = Field(default=0.0, description="top-K 命中率")
    mrr: float = Field(default=0.0, description="平均倒数排名")
    ndcg_at_k: float = Field(default=0.0, description="归一化折损累积增益")
    precision_at_k: float = Field(default=0.0, description="精确率")
    hit_rate: float = Field(default=0.0, description="是否至少命中一个")


class GenerationMetrics(BaseModel):
    """生成质量指标"""

    faithfulness: float = Field(default=0.0, description="忠实度：答案是否基于检索文档")
    answer_relevancy: float = Field(default=0.0, description="相关性：答案是否回答了问题")
    completeness: float = Field(default=0.0, description="完整性：是否覆盖标准答案要点")
    hallucination_score: float = Field(default=0.0, description="幻觉程度（越低越好）")


class EvalResult(BaseModel):
    """单条评测结果"""

    question: EvalQuestion
    generated_answer: str = ""
    retrieved_documents: list[str] = Field(default_factory=list)
    retrieval_metrics: RetrievalMetrics = Field(default_factory=RetrievalMetrics)
    generation_metrics: GenerationMetrics = Field(default_factory=GenerationMetrics)
    latency_ms: float = 0.0
    error: Optional[str] = None


class EvalSummary(BaseModel):
    """汇总统计"""

    avg_recall_at_k: float = 0.0
    avg_mrr: float = 0.0
    avg_ndcg_at_k: float = 0.0
    avg_precision_at_k: float = 0.0
    avg_hit_rate: float = 0.0
    avg_faithfulness: float = 0.0
    avg_answer_relevancy: float = 0.0
    avg_completeness: float = 0.0
    avg_hallucination: float = 0.0
    avg_latency_ms: float = 0.0
    error_count: int = 0
    pass_rate: float = Field(default=0.0, description="通过率（忠实度>0.7且相关性>0.7）")


class EvalReport(BaseModel):
    """评测报告"""

    dataset_name: str
    config_snapshot: dict = Field(default_factory=dict, description="评测时的配置快照")
    total_questions: int = 0
    results: list[EvalResult] = Field(default_factory=list)
    summary: EvalSummary = Field(default_factory=EvalSummary)


class GenerateDatasetRequest(BaseModel):
    """API: 生成评测数据集的请求"""

    source: str = Field(default="qdrant", description="数据源: qdrant / file")
    file_paths: list[str] = Field(default_factory=list, description="文件路径列表（source=file 时）")
    sample_size: int = Field(default=20, description="从 Qdrant 采样的文档数")
    num_questions_per_doc: int = Field(default=2, description="每篇文档生成的问题数")
    collection_name: Optional[str] = Field(default=None, description="Qdrant 集合名")
    output_path: str = Field(default="eval_dataset.yaml", description="输出文件路径")


class RunEvalRequest(BaseModel):
    """API: 运行评测的请求"""

    dataset_path: str = Field(description="评测数据集文件路径")
    concurrency: int = Field(default=3, description="并发数")
    retrieval_only: bool = Field(default=False, description="只评检索")
    top_k: Optional[int] = Field(default=None, description="覆盖检索 top_k")
