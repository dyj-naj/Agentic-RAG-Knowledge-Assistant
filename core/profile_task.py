# -*- coding: utf-8 -*-
"""
后台任务模块
使用独立线程执行，不阻塞主请求流程
- 用户画像提取
- 对话标题生成
"""

import asyncio
import threading

from core.llm_client import LLMClient
from core.profile_extractor import ProfileExtractor
from knowledge.mysql_store import MySQLStore
from utils.logger import logger


# ==================== 用户画像提取 ====================


def run_profile_extraction(
    user_id: int,
    user_msg: str,
    assistant_msg: str,
    llm_client: LLMClient,
    mysql_store: MySQLStore,
) -> None:
    """在后台线程中启动用户画像提取（fire-and-forget）"""
    thread = threading.Thread(
        target=_run_profile_in_thread,
        args=(user_id, user_msg, assistant_msg, llm_client),
        daemon=True,
        name=f"profile-extract-{user_id}",
    )
    thread.start()
    logger.info(f"用户画像提取已启动后台线程: user={user_id}")


def _run_profile_in_thread(
    user_id: int,
    user_msg: str,
    assistant_msg: str,
    llm_client: LLMClient,
) -> None:
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(
            _extract_profile(user_id, user_msg, assistant_msg, llm_client)
        )
    except Exception as e:
        logger.error(f"画像提取线程异常: {e}")
    finally:
        loop.close()


async def _extract_profile(
    user_id: int,
    user_msg: str,
    assistant_msg: str,
    llm_client: LLMClient,
) -> None:
    mysql_store = MySQLStore()
    try:
        extractor = ProfileExtractor(llm_client, mysql_store)
        await extractor.extract_and_save(user_id, user_msg, assistant_msg)
    finally:
        await mysql_store.close()


# ==================== 对话标题生成 ====================


def run_title_generation(
    conversation_id: int,
    user_msg: str,
    llm_client: LLMClient,
) -> None:
    """在后台线程中为新对话生成标题（fire-and-forget）"""
    thread = threading.Thread(
        target=_run_title_in_thread,
        args=(conversation_id, user_msg, llm_client),
        daemon=True,
        name=f"title-gen-{conversation_id}",
    )
    thread.start()
    logger.info(f"标题生成已启动后台线程: conversation={conversation_id}")


def _run_title_in_thread(
    conversation_id: int,
    user_msg: str,
    llm_client: LLMClient,
) -> None:
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(
            _generate_title(conversation_id, user_msg, llm_client)
        )
    except Exception as e:
        logger.error(f"标题生成线程异常: {e}")
    finally:
        loop.close()


TITLE_SYSTEM_PROMPT = """你是对话标题生成专家。根据用户的第一条消息，生成一个简短的对话标题。

## 规则
- 标题不超过 20 个字
- 准确概括用户问题的核心主题
- 不要加引号、句号等标点
- 直接输出标题文本，不要有其他内容"""

import json as _json


async def _generate_title(
    conversation_id: int,
    user_msg: str,
    llm_client: LLMClient,
) -> None:
    mysql_store = MySQLStore()
    try:
        # 截取前 200 字作为输入
        snippet = user_msg[:200]
        title = await llm_client.generate(
            prompt=f"用户消息：{snippet}",
            system_prompt=TITLE_SYSTEM_PROMPT,
            temperature=0.3,
            max_tokens=50,
        )
        title = title.strip().strip('"').strip("'").strip("。").strip(".")

        if not title or len(title) > 50:
            title = snippet[:20]

        await mysql_store.execute_query(
            "UPDATE conversations SET title = :title WHERE id = :id",
            {"title": title, "id": conversation_id},
        )
        logger.info(f"对话标题已更新: conversation={conversation_id}, title={title}")
    finally:
        await mysql_store.close()
