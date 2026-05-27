# -*- coding: utf-8 -*-
"""
LLM 客户端模块
提供统一的大语言模型调用接口，支持 OpenAI 兼容 API
"""

import json
from typing import Optional, Any
from openai import AsyncOpenAI

from config.settings import settings
from utils.logger import logger
from utils.helpers import retry_decorator


class LLMClient:
    """
    LLM 客户端类
    封装大语言模型的调用，支持：
    - 文本生成
    - 结构化输出（JSON）
    - Embedding 生成
    """

    def __init__(self):
        """初始化 LLM 客户端"""
        # 主模型客户端
        self.client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
        )
        self.model = settings.openai_model

        # Embedding 模型客户端
        self.embedding_client = AsyncOpenAI(
            api_key=settings.effective_embedding_api_key,
            base_url=settings.effective_embedding_base_url,
        )
        self.embedding_model = settings.embedding_model

        logger.info(f"LLM 客户端初始化完成，模型: {self.model}")

    @retry_decorator()
    async def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> str:
        """
        生成文本响应

        Args:
            prompt: 用户提示
            system_prompt: 系统提示
            temperature: 温度参数（0-1）
            max_tokens: 最大生成 token 数

        Returns:
            生成的文本
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content
            logger.debug(f"LLM 生成完成，长度: {len(content)}")
            return content

        except Exception as e:
            logger.error(f"LLM 生成失败: {e}")
            raise

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ):
        """
        流式生成文本响应（逐 token yield）

        Args:
            prompt: 用户提示
            system_prompt: 系统提示
            temperature: 温度参数（0-1）
            max_tokens: 最大生成 token 数

        Yields:
            逐个生成的 token 文本片段
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except Exception as e:
            logger.error(f"LLM 流式生成失败: {e}")
            raise

    @retry_decorator()
    async def generate_json(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.3,
    ) -> dict[str, Any]:
        """
        生成 JSON 格式的响应

        Args:
            prompt: 用户提示（应要求返回 JSON）
            system_prompt: 系统提示
            temperature: 温度参数

        Returns:
            解析后的 JSON 字典
        """
        response = await self.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=2000,
        )

        try:
            # 尝试直接解析
            return json.loads(response)
        except json.JSONDecodeError:
            # 尝试提取 JSON 部分
            try:
                # 查找 JSON 开始和结束位置
                start = response.find("{")
                end = response.rfind("}") + 1
                if start != -1 and end > start:
                    return json.loads(response[start:end])

                # 尝试数组格式
                start = response.find("[")
                end = response.rfind("]") + 1
                if start != -1 and end > start:
                    return json.loads(response[start:end])
            except json.JSONDecodeError:
                pass

            logger.warning(f"无法解析 JSON 响应: {response[:200]}")
            return {"error": "JSON 解析失败", "raw_response": response}

    @retry_decorator()
    async def generate_embedding(self, text: str) -> list[float]:
        """
        生成文本的向量表示

        Args:
            text: 输入文本

        Returns:
            向量列表
        """
        try:
            response = await self.embedding_client.embeddings.create(
                model=self.embedding_model,
                input=text,
            )
            embedding = response.data[0].embedding
            return embedding

        except Exception as e:
            logger.error(f"Embedding 生成失败: {e}")
            raise

    async def generate_embeddings_batch(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        """
        批量生成向量

        Args:
            texts: 文本列表

        Returns:
            向量列表
        """
        try:
            response = await self.embedding_client.embeddings.create(
                model=self.embedding_model,
                input=texts,
            )
            embeddings = [item.embedding for item in response.data]
            return embeddings

        except Exception as e:
            logger.error(f"批量 Embedding 生成失败: {e}")
            raise

    async def generate_with_history(
        self,
        messages: list[dict],
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> str:
        """
        基于完整消息历史生成响应（支持多轮对话）

        Args:
            messages: 消息列表，每条 {"role": "user"|"assistant"|"system", "content": "..."}
            system_prompt: 系统提示（如果 messages 已含 system 消息则可留空）
            temperature: 温度参数
            max_tokens: 最大生成 token 数

        Returns:
            生成的文本
        """
        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=full_messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content
            logger.debug(f"多轮生成完成，长度: {len(content)}")
            return content

        except Exception as e:
            logger.error(f"多轮生成失败: {e}")
            raise

    async def chat_with_context(
        self,
        question: str,
        context: str,
        system_prompt: str = "",
        temperature: float = 0.7,
    ) -> str:
        """
        带上下文的对话

        Args:
            question: 用户问题
            context: 上下文信息
            system_prompt: 系统提示
            temperature: 温度参数

        Returns:
            回答文本
        """
        if not system_prompt:
            system_prompt = """你是一个知识问答助手。请根据提供的上下文信息回答用户的问题。
如果上下文中没有相关信息，请如实说明，不要编造答案。"""

        prompt = f"""请根据以下上下文信息回答问题。

## 上下文信息
{context}

## 用户问题
{question}

请基于上述上下文信息，给出准确、详细的回答。如果上下文中没有相关信息，请说明无法从提供的资料中找到答案。"""

        return await self.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
        )
