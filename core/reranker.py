# -*- coding: utf-8 -*-
"""
重排序模块
使用独立的重排序模型对检索结果进行精排
支持 Dashscope (千问) 和 OpenAI 兼容 API
配置 RERANKER_MODEL 后生效，留空则跳过
"""

from typing import Optional
import httpx

from config.settings import settings
from models.schemas import RetrievedDocument
from utils.logger import logger


class Reranker:
    """
    重排序器
    使用独立配置的重排序模型（非主 LLM），对候选文档精排
    """

    def __init__(self):
        self.model = settings.reranker_model
        self.top_k = settings.reranker_top_k
        self.enabled = bool(self.model)
        self.api_key = settings.effective_reranker_api_key
        self.base_url = settings.effective_reranker_base_url

        if self.enabled:
            logger.info(f"重排序器初始化完成，模型: {self.model}，top_k: {self.top_k}")
        else:
            logger.info("重排序器未配置模型，将跳过重排序")

    async def rerank(
        self,
        query: str,
        documents: list[RetrievedDocument],
        top_k: Optional[int] = None,
    ) -> list[RetrievedDocument]:
        """
        对文档进行重排序

        Args:
            query: 用户查询
            documents: 候选文档列表
            top_k: 返回数量（默认使用配置值）

        Returns:
            重排序后的 top_k 文档
        """
        top_k = top_k or self.top_k

        if not documents:
            return []

        if not self.enabled:
            logger.info("重排序未启用，返回原始排序前 top_k")
            return documents[:top_k]

        if len(documents) <= top_k:
            return documents

        logger.info(f"开始重排序，候选文档数: {len(documents)}，目标: top {top_k}")

        try:
            reranked = await self._call_dashscope_rerank(query, documents, top_k)
            logger.info(f"重排序完成，返回 {len(reranked)} 个文档")
            return reranked

        except Exception as e:
            logger.error(f"重排序失败: {e}")
            return documents[:top_k]

    async def _call_dashscope_rerank(
        self,
        query: str,
        documents: list[RetrievedDocument],
        top_k: int,
    ) -> list[RetrievedDocument]:
        """调用 Dashscope 重排序 API（千问 qwen3-rerank 等）"""
        # 构建文档列表
        doc_texts = [doc.content[:500] for doc in documents]

        # 使用配置的 base_url（Dashscope 原生 API 格式）
        # 如果 .env 配置的是 compatible-mode 格式，自动转换为原生格式
        base_url = self.base_url
        if "compatible-mode" in base_url:
            # compatible-mode 格式不支持 rerank，使用原生 API
            url = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-reranking/text-reranking"
        else:
            url = base_url

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.model,
            "input": {
                "query": query,
                "documents": doc_texts,
            },
            "parameters": {
                "top_n": min(top_k, len(documents)),
                "return_documents": False,
            },
        }

        logger.debug(f"重排序请求 URL: {url}")
        logger.debug(f"重排序请求 payload: model={self.model}, docs={len(doc_texts)}, top_n={min(top_k, len(documents))}")

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, json=payload, headers=headers)

            if response.status_code != 200:
                error_body = response.text
                logger.error(f"重排序 API 返回 {response.status_code}: {error_body}")
                response.raise_for_status()

        result = response.json()

        # 解析结果
        output = result.get("output", {})
        results = output.get("results", [])

        reranked = []
        for item in results:
            idx = item.get("index", -1)
            score = item.get("relevance_score", 0.0)

            if 0 <= idx < len(documents):
                doc = documents[idx]
                doc.score = float(score)
                reranked.append(doc)

        # 按分数排序
        reranked.sort(key=lambda x: x.score, reverse=True)

        return reranked[:top_k]
