# -*- coding: utf-8 -*-
"""
数据模型定义
使用 Pydantic 定义系统中所有的数据结构，确保类型安全和数据验证
"""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ==================== 枚举类型定义 ====================

class QueryIntent(str, Enum):
    """查询意图类型"""
    DIRECT_ANSWER = "direct_answer"      # 可直接回答（常识性问题）
    NEED_RETRIEVAL = "need_retrieval"     # 需要检索外部知识
    CLARIFICATION = "clarification"       # 需要澄清的问题


class TaskStatus(str, Enum):
    """任务状态"""
    PENDING = "pending"          # 待处理
    PROCESSING = "processing"    # 处理中
    COMPLETED = "completed"      # 已完成
    FAILED = "failed"            # 失败
    RETRYING = "retrying"        # 重试中


class QualityIssue(str, Enum):
    """答案质量问题类型"""
    HALLUCINATION = "hallucination"          # 幻觉内容
    INCOMPLETE = "incomplete"                # 回答不完整
    INCONSISTENT = "inconsistent"            # 与问题不一致
    MISSING_INFO = "missing_info"            # 信息缺失
    LOGIC_ERROR = "logic_error"              # 逻辑错误
    NO_ISSUE = "no_issue"                    # 无问题


# ==================== 核心数据模型 ====================

class QueryState(BaseModel):
    """
    查询状态模型
    贯穿整个 RAG 流程的核心数据结构，记录查询的全生命周期状态
    """
    # 用户身份
    user_id: Optional[int] = Field(
        default=None, description="当前用户 ID，用于查询用户画像等个人数据"
    )

    # 原始查询
    original_query: str = Field(..., description="用户原始问题")
    optimized_query: str = Field(default="", description="优化后的查询")
    query_embedding: Optional[list[float]] = Field(
        default=None, description="查询的向量表示"
    )

    # 意图与规划
    intent: Optional[QueryIntent] = Field(
        default=None, description="查询意图分类"
    )
    needs_external_knowledge: bool = Field(
        default=False, description="是否需要外部知识"
    )
    sub_queries: list["SubQuery"] = Field(
        default_factory=list, description="拆解的子查询列表"
    )

    # 检索结果
    retrieved_documents: list["RetrievedDocument"] = Field(
        default_factory=list, description="检索到的文档列表"
    )

    # 整理后的数据（按来源分组）
    organized_sources: dict[str, str] = Field(
        default_factory=dict, description="整理后的数据 {'vector': ..., 'mysql': ..., 'web': ...}"
    )

    # 生成结果
    final_answer: str = Field(default="", description="最终答案")
    answer_sources: list[str] = Field(
        default_factory=list, description="答案来源"
    )

    # 流程控制
    retry_count: int = Field(default=0, description="当前重试次数")
    status: TaskStatus = Field(
        default=TaskStatus.PENDING, description="当前任务状态"
    )
    error_message: Optional[str] = Field(
        default=None, description="错误信息"
    )

    # 上下文历史（用于多轮优化）
    optimization_history: list[str] = Field(
        default_factory=list, description="查询优化历史"
    )

    class Config:
        use_enum_values = True


class SubQuery(BaseModel):
    """
    子查询模型
    用于复杂问题拆解后的子任务表示
    """
    id: int = Field(..., description="子查询编号")
    query: str = Field(..., description="子查询内容")
    purpose: str = Field(default="", description="该子查询的目的")
    status: TaskStatus = Field(
        default=TaskStatus.PENDING, description="子查询状态"
    )
    result: Optional[str] = Field(
        default=None, description="子查询结果"
    )
    documents: list["RetrievedDocument"] = Field(
        default_factory=list, description="子查询检索到的文档"
    )


class RetrievedDocument(BaseModel):
    """
    检索文档模型
    表示从知识源检索到的单个文档
    """
    content: str = Field(..., description="文档内容")
    source: str = Field(
        default="unknown", description="文档来源（qdrant/mysql/search）"
    )
    score: float = Field(
        default=0.0, description="相关性得分（0-1）"
    )
    metadata: dict = Field(
        default_factory=dict, description="文档元数据"
    )
    doc_id: Optional[str] = Field(
        default=None, description="文档唯一标识"
    )


class RelevanceCheckResult(BaseModel):
    """
    相关性检查结果
    用于判断检索结果与查询的相关性
    """
    is_relevant: bool = Field(..., description="是否相关")
    relevance_score: float = Field(
        ..., description="相关性得分（0-1）"
    )
    reason: str = Field(default="", description="判断原因")
    suggestions: list[str] = Field(
        default_factory=list, description="改进建议"
    )


class QualityCheckResult(BaseModel):
    """
    质量检查结果
    用于 Self-RAG 的答案质量评估
    """
    is_acceptable: bool = Field(..., description="答案是否可接受")
    quality_score: float = Field(
        ..., description="质量得分（0-1）"
    )
    issues: list[QualityIssue] = Field(
        default_factory=list, description="发现的问题列表"
    )
    feedback: str = Field(default="", description="质量反馈信息")
    suggestions: list[str] = Field(
        default_factory=list, description="改进建议"
    )


class AnswerResult(BaseModel):
    """
    最终答案结果
    返回给用户的完整答案结构
    """
    answer: str = Field(..., description="答案内容")
    sources: list[str] = Field(
        default_factory=list, description="参考来源列表"
    )
    confidence: float = Field(
        default=0.0, description="答案置信度（0-1）"
    )
    query: str = Field(default="", description="原始查询")
    optimized_query: str = Field(default="", description="优化后的查询")
    retry_count: int = Field(
        default=0, description="重试次数"
    )
    sub_queries_count: int = Field(
        default=0, description="子查询数量"
    )
    processing_time: float = Field(
        default=0.0, description="处理耗时（秒）"
    )
    organized_sources: dict[str, str] = Field(
        default_factory=dict, description="整理后的数据来源"
    )


# 更新 QueryState 的前向引用
QueryState.model_rebuild()
