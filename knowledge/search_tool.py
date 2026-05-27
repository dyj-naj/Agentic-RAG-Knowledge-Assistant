# -*- coding: utf-8 -*-
"""
外部搜索工具模块
使用 Serper API 进行实时网络搜索，补充实时信息
"""

from typing import Optional
import httpx

from config.settings import settings
from models.schemas import RetrievedDocument
from utils.logger import logger


class SearchTool:
    """
    外部搜索工具类
    提供网络搜索能力，用于补充实时信息和最新知识
    """

    def __init__(self):
        """初始化搜索工具"""
        self.api_key = settings.serper_api_key
        self.base_url = "https://google.serper.dev/search"
        self.enabled = bool(self.api_key)

        if not self.enabled:
            logger.warning(
                "Serper API Key 未配置，外部搜索功能不可用"
            )

    async def search(
        self,
        query: str,
        num_results: int = 5,
        language: str = "zh-cn",
        country: str = "cn",
    ) -> list[RetrievedDocument]:
        """
        执行网络搜索

        Args:
            query: 搜索查询
            num_results: 返回结果数量
            language: 搜索语言
            country: 搜索地区

        Returns:
            检索到的文档列表
        """
        if not self.enabled:
            logger.warning("搜索功能未启用，跳过搜索")
            return []

        try:
            headers = {
                "X-API-KEY": self.api_key,
                "Content-Type": "application/json",
            }
            payload = {
                "q": query,
                "num": num_results,
                "gl": country,
                "hl": language,
            }

            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.base_url,
                    json=payload,
                    headers=headers,
                    timeout=10.0,
                )
                response.raise_for_status()
                data = response.json()

            # 解析搜索结果
            documents = []
            organic_results = data.get("organic", [])

            for i, result in enumerate(organic_results[:num_results]):
                content_parts = []
                if result.get("title"):
                    content_parts.append(f"标题: {result['title']}")
                if result.get("snippet"):
                    content_parts.append(f"摘要: {result['snippet']}")
                if result.get("link"):
                    content_parts.append(f"链接: {result['link']}")

                doc = RetrievedDocument(
                    content="\n".join(content_parts),
                    source="search",
                    score=max(0.5, 1.0 - i * 0.1),  # 按排名递减
                    metadata={
                        "title": result.get("title", ""),
                        "url": result.get("link", ""),
                        "position": i + 1,
                    },
                    doc_id=f"search_{i}",
                )
                documents.append(doc)

            # 添加知识图谱结果（如果有）
            knowledge_graph = data.get("knowledgeGraph")
            if knowledge_graph:
                kg_content = []
                if knowledge_graph.get("title"):
                    kg_content.append(
                        f"主题: {knowledge_graph['title']}"
                    )
                if knowledge_graph.get("description"):
                    kg_content.append(
                        f"描述: {knowledge_graph['description']}"
                    )
                if knowledge_graph.get("attributes"):
                    for key, value in knowledge_graph["attributes"].items():
                        kg_content.append(f"{key}: {value}")

                if kg_content:
                    doc = RetrievedDocument(
                        content="\n".join(kg_content),
                        source="search_knowledge_graph",
                        score=0.95,
                        metadata={"type": "knowledge_graph"},
                        doc_id="knowledge_graph",
                    )
                    documents.insert(0, doc)

            logger.info(f"搜索到 {len(documents)} 个结果")
            return documents

        except httpx.HTTPStatusError as e:
            logger.error(f"搜索 API 请求失败: {e.response.status_code}")
            return []
        except Exception as e:
            logger.error(f"搜索失败: {e}")
            return []

    async def search_news(
        self,
        query: str,
        num_results: int = 5,
    ) -> list[RetrievedDocument]:
        """
        搜索新闻（补充实时信息）

        Args:
            query: 搜索查询
            num_results: 返回结果数量

        Returns:
            新闻文档列表
        """
        if not self.enabled:
            return []

        try:
            headers = {
                "X-API-KEY": self.api_key,
                "Content-Type": "application/json",
            }
            payload = {
                "q": query,
                "num": num_results,
                "type": "news",
            }

            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.base_url,
                    json=payload,
                    headers=headers,
                    timeout=10.0,
                )
                response.raise_for_status()
                data = response.json()

            documents = []
            news_results = data.get("news", [])

            for i, result in enumerate(news_results[:num_results]):
                content_parts = []
                if result.get("title"):
                    content_parts.append(f"标题: {result['title']}")
                if result.get("snippet"):
                    content_parts.append(f"内容: {result['snippet']}")
                if result.get("date"):
                    content_parts.append(f"日期: {result['date']}")

                doc = RetrievedDocument(
                    content="\n".join(content_parts),
                    source="search_news",
                    score=max(0.6, 1.0 - i * 0.1),
                    metadata={
                        "title": result.get("title", ""),
                        "url": result.get("link", ""),
                        "date": result.get("date", ""),
                        "source": result.get("source", ""),
                    },
                    doc_id=f"news_{i}",
                )
                documents.append(doc)

            return documents

        except Exception as e:
            logger.error(f"新闻搜索失败: {e}")
            return []
