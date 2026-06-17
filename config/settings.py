# -*- coding: utf-8 -*-
"""
配置管理模块
使用 pydantic-settings 管理所有环境变量和系统配置
"""

from typing import Optional
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """
    系统配置类
    所有配置项从环境变量或 .env 文件加载
    """

    # ==================== OpenAI 兼容 API 配置 ====================
    openai_api_key: str = Field(..., description="OpenAI API Key")
    openai_base_url: str = Field(
        default="https://api.openai.com/v1",
        description="OpenAI API Base URL"
    )
    openai_model: str = Field(
        default="gpt-4o",
        description="主模型名称"
    )

    # ==================== Embedding 模型配置 ====================
    embedding_api_key: Optional[str] = Field(
        default=None,
        description="Embedding API Key（为空时使用 openai_api_key）"
    )
    embedding_base_url: Optional[str] = Field(
        default=None,
        description="Embedding API Base URL（为空时使用 openai_base_url）"
    )
    embedding_model: str = Field(
        default="text-embedding-3-small",
        description="Embedding 模型名称"
    )
    embedding_dimensions: int = Field(
        default=1536,
        description="Embedding 向量维度"
    )

    # ==================== Qdrant 向量数据库配置 ====================
    qdrant_host: str = Field(
        default="localhost",
        description="Qdrant 服务地址"
    )
    qdrant_port: int = Field(
        default=6333,
        description="Qdrant 服务端口"
    )
    qdrant_collection_name: str = Field(
        default="knowledge_base",
        description="Qdrant 集合名称"
    )

    # ==================== MySQL 数据库配置 ====================
    mysql_host: str = Field(
        default="localhost",
        description="MySQL 服务地址"
    )
    mysql_port: int = Field(
        default=3306,
        description="MySQL 服务端口"
    )
    mysql_user: str = Field(
        default="root",
        description="MySQL 用户名"
    )
    mysql_password: str = Field(
        default="",
        description="MySQL 密码"
    )
    mysql_database: str = Field(
        default="knowledge_db",
        description="MySQL 数据库名"
    )

    # ==================== Neo4j 图数据库配置 ====================
    neo4j_uri: str = Field(
        default="bolt://localhost:7687",
        description="Neo4j 连接 URI"
    )
    neo4j_user: str = Field(
        default="neo4j",
        description="Neo4j 用户名"
    )
    neo4j_password: str = Field(
        default="",
        description="Neo4j 密码"
    )
    neo4j_database: str = Field(
        default="neo4j",
        description="Neo4j 数据库名"
    )
    neo4j_enabled: bool = Field(
        default=False,
        description="是否启用 Neo4j 图检索"
    )
    graph_max_hops: int = Field(
        default=2,
        description="图检索最大跳数"
    )

    # ==================== 重排序模型配置 ====================
    reranker_api_key: Optional[str] = Field(
        default=None,
        description="重排序模型 API Key（为空时使用 openai_api_key）"
    )
    reranker_base_url: Optional[str] = Field(
        default=None,
        description="重排序模型 API Base URL（为空时使用 openai_base_url）"
    )
    reranker_model: str = Field(
        default="",
        description="重排序模型名称（留空则跳过重排序）"
    )
    reranker_top_k: int = Field(
        default=5,
        description="重排序后返回的文档数量"
    )
    reranker_candidates: int = Field(
        default=50,
        description="重排序前的候选文档数量"
    )

    # ==================== Serper 搜索 API 配置 ====================
    serper_api_key: Optional[str] = Field(
        default=None,
        description="Serper 搜索 API Key"
    )

    # ==================== 系统配置 ====================
    enable_retry: bool = Field(
        default=True,
        description="是否启用质量/相关性不通过时的重试循环（关闭后不通过直接返回）"
    )
    max_retries: int = Field(
        default=3,
        description="最大重试次数"
    )
    vector_search_threshold: float = Field(
        default=0.5,
        description="向量检索相似度阈值（0-1），低于此值的结果将被过滤"
    )
    bm25_search_threshold: float = Field(
        default=0.3,
        description="BM25 检索分数阈值（0-1），低于此值的结果将被过滤"
    )
    hybrid_vector_weight: float = Field(
        default=0.7,
        description="混合检索中向量检索的权重（0-1），BM25权重=1-此值"
    )
    web_max_usage: int = Field(
        default=5,
        description="单次检索流程中 web 搜索的最大使用次数"
    )
    tool_max_usage: int = Field(
        default=5,
        description="单次检索流程中工具调用的最大使用次数"
    )
    relevance_threshold: float = Field(
        default=0.7,
        description="检索相关性阈值（0-1）"
    )
    quality_threshold: float = Field(
        default=0.8,
        description="答案质量阈值（0-1）"
    )
    log_level: str = Field(
        default="INFO",
        description="日志级别"
    )
    top_k: int = Field(
        default=5,
        description="检索返回的文档数量"
    )
    chunk_size: int = Field(
        default=512,
        description="文档分块大小（token 数）"
    )
    chunk_overlap: int = Field(
        default=50,
        description="文档分块重叠大小（token 数）"
    )
    knowledge_max_file_size: int = Field(
        default=10 * 1024 * 1024,
        description="知识库文件上传大小限制（字节），默认 10MB"
    )

    # ==================== 上下文压缩配置 ====================
    context_compression_threshold: int = Field(
        default=2000,
        description="触发上下文压缩的字符数阈值"
    )
    context_compression_ratio: float = Field(
        default=0.4,
        description="上下文压缩比例（保留40%）"
    )

    # ==================== 记忆系统配置 ====================
    memory_dir: str = Field(
        default="memory",
        description="记忆存储根目录"
    )
    l2_turns: int = Field(
        default=3,
        description="L2 层保留的完整对话轮数"
    )
    l1_turns: int = Field(
        default=7,
        description="L1 层保留的压缩对话轮数（第4-10轮）"
    )
    l0_max_entries: int = Field(
        default=5,
        description="L0 层最大摘要条目数"
    )
    compression_ratio_l1: float = Field(
        default=0.15,
        description="L1 压缩比例（保留原文的15%）"
    )
    compression_ratio_l0: float = Field(
        default=0.05,
        description="L0 压缩比例（保留原文的5%）"
    )

    # ==================== Computed Properties ====================
    @property
    def effective_embedding_api_key(self) -> str:
        """获取有效的 Embedding API Key"""
        return self.embedding_api_key or self.openai_api_key

    @property
    def effective_embedding_base_url(self) -> str:
        """获取有效的 Embedding API Base URL"""
        return self.embedding_base_url or self.openai_base_url

    @property
    def effective_reranker_api_key(self) -> str:
        """获取有效的重排序 API Key"""
        return self.reranker_api_key or self.openai_api_key

    @property
    def effective_reranker_base_url(self) -> str:
        """获取有效的重排序 API Base URL（默认使用 Dashscope 原生 API）"""
        return self.reranker_base_url or "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-reranking/text-reranking"

    @property
    def mysql_url(self) -> str:
        """获取 MySQL 连接 URL"""
        return (
            f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
        )

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }


# 创建全局配置实例
settings = Settings()
