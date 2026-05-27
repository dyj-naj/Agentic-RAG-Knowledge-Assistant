# -*- coding: utf-8 -*-
"""
上下文压缩模块
当对话上下文超过阈值时，使用 LLM 智能压缩，保留与当前任务相关的信息
"""

from config.settings import settings
from core.llm_client import LLMClient
from utils.logger import logger


class ContextCompressor:
    """
    上下文压缩器
    使用 LLM 压缩对话上下文，去除重复、无用的检索和工具调用信息
    """

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    async def compress(self, context_text: str, current_query: str) -> str:
        """
        压缩对话上下文

        Args:
            context_text: 原始上下文文本
            current_query: 当前用户查询（用于保留相关内容）

        Returns:
            压缩后的上下文文本
        """
        original_len = len(context_text)
        target_len = max(200, int(original_len * settings.context_compression_ratio))

        system_prompt = """你是一个对话上下文压缩专家。你的任务是压缩对话历史，使其更精炼且不丢失关键信息。

## 压缩规则

1. **保留与当前问题相关的信息**：优先保留能帮助回答当前问题的内容
2. **合并重复内容**：如果同一信息出现多次，只保留一次
3. **删除无用细节**：
   - 失败的检索尝试和错误信息
   - 无用的工具调用日志
   - 冗长的格式标记和过渡语句
4. **保留关键信息**：
   - 重要的结论和决策
   - 专有名词、数字、日期
   - 用户的偏好和需求
5. **用简洁的叙述性语言**：不要逐条列举，用连贯的段落

## 输出要求

- 输出纯文本，不要加标题或格式标记
- 长度控制在目标字数左右
- 保持语义连贯，不要断章取义"""

        prompt = f"""请压缩以下对话上下文。

## 当前用户问题
{current_query}

## 目标
压缩到约 {target_len} 字（原文 {original_len} 字，压缩至 {int(settings.context_compression_ratio * 100)}%）

## 对话上下文
{context_text}

请输出压缩后的上下文："""

        try:
            compressed = await self.llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.3,
                max_tokens=target_len * 2,
            )
            compressed = compressed.strip()
            logger.info(f"上下文压缩: {original_len} → {len(compressed)} 字")
            return compressed
        except Exception as e:
            logger.error(f"上下文压缩失败，使用截断兜底: {e}")
            return context_text[:target_len] + "..."
