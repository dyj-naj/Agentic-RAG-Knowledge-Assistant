# -*- coding: utf-8 -*-
"""
辅助工具函数
提供重试装饰器、文本处理等通用功能
"""

import time
from typing import Callable, TypeVar
from functools import wraps

from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from config.settings import settings
from utils.logger import logger

T = TypeVar("T")


def retry_decorator(
    max_retries: int = None,
    exceptions: tuple = (Exception,),
) -> Callable:
    """
    通用重试装饰器

    Args:
        max_retries: 最大重试次数，默认使用配置值
        exceptions: 需要重试的异常类型

    Returns:
        装饰器函数
    """
    max_retries = max_retries or settings.max_retries

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        async def async_wrapper(*args, **kwargs) -> T:
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_retries:
                        wait_time = 2 ** attempt
                        logger.warning(
                            f"函数 {func.__name__} 第 {attempt + 1} 次重试，"
                            f"等待 {wait_time} 秒: {e}"
                        )
                        time.sleep(wait_time)
                    else:
                        logger.error(
                            f"函数 {func.__name__} 重试 {max_retries} 次后失败: {e}"
                        )
            raise last_exception

        @wraps(func)
        def sync_wrapper(*args, **kwargs) -> T:
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_retries:
                        wait_time = 2 ** attempt
                        logger.warning(
                            f"函数 {func.__name__} 第 {attempt + 1} 次重试，"
                            f"等待 {wait_time} 秒: {e}"
                        )
                        time.sleep(wait_time)
                    else:
                        logger.error(
                            f"函数 {func.__name__} 重试 {max_retries} 次后失败: {e}"
                        )
            raise last_exception

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


def truncate_text(text: str, max_length: int = 500) -> str:
    """
    截断文本到指定长度

    Args:
        text: 原始文本
        max_length: 最大长度

    Returns:
        截断后的文本
    """
    if len(text) <= max_length:
        return text
    return text[:max_length] + "..."


def format_sources(sources: list[str]) -> str:
    """
    格式化来源列表为可读字符串

    Args:
        sources: 来源列表

    Returns:
        格式化后的字符串
    """
    if not sources:
        return "无来源"
    return "\n".join(f"[{i+1}] {src}" for i, src in enumerate(sources))


def calculate_tokens(text: str) -> int:
    """
    估算文本的 token 数量（简化版本）
    中文约 1.5 字/token，英文约 4 字符/token

    Args:
        text: 输入文本

    Returns:
        估算的 token 数量
    """
    chinese_chars = sum(1 for c in text if '一' <= c <= '鿿')
    other_chars = len(text) - chinese_chars
    return int(chinese_chars / 1.5 + other_chars / 4)
