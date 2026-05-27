# -*- coding: utf-8 -*-
"""
用户画像提取模块
从对话中自动提取用户个人信息并持久化到数据库
"""

import json
from typing import Optional

from core.llm_client import LLMClient
from knowledge.mysql_store import MySQLStore
from utils.logger import logger

CATEGORIES = "like / dislike / job / hobby / current_project / goal / other"

SYSTEM_PROMPT = f"""你是用户画像分析专家。从对话中提取用户的个人信息。

## 任务
分析用户和助手的对话，提取用户透露的个人信息（职业、爱好、喜好、厌恶、当前项目、目标等）。

## 分类
每个画像条目必须归入以下分类之一：{CATEGORIES}

## 合并规则
- 如果新信息与已有画像冲突（如"喜欢A"变为"喜欢B"），将其放入 updates 并给出已有条目的 id
- 如果新信息是已有画像的补充（如同是 like 类但不同内容），放入 profiles 作为新条目
- 如果对话中没有透露任何个人信息，返回空列表

## 输出格式（严格 JSON）
{{
  "profiles": [{{"category": "分类", "content": "内容"}}],
  "updates": [{{"id": 已有条目id, "content": "更新后的内容"}}]
}}

只输出 JSON，不要有其他文字。"""


class ProfileExtractor:
    """从对话中提取用户画像并保存到数据库"""

    def __init__(self, llm_client: LLMClient, mysql_store: MySQLStore):
        self.llm = llm_client
        self.mysql = mysql_store

    async def extract_and_save(
        self, user_id: int, user_msg: str, assistant_msg: str
    ) -> None:
        """
        提取用户画像并保存。调用方应确保此方法不在主线程执行。

        Args:
            user_id: 用户 ID
            user_msg: 用户最新消息
            assistant_msg: 助手最新回复
        """
        try:
            # 1. 获取已有画像
            existing = await self.mysql.execute_query(
                "SELECT id, category, content FROM user_profiles WHERE user_id = :uid",
                {"uid": user_id},
            )

            # 2. 构建 prompt
            existing_text = "无" if not existing else "\n".join(
                f"- id={r['id']} [{r['category']}] {r['content']}" for r in existing
            )
            prompt = f"""## 已有用户画像
{existing_text}

## 最新对话
用户：{user_msg}
助手：{assistant_msg[:500]}"""

            # 3. 调用 LLM
            result = await self.llm.generate_json(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT,
                temperature=0.2,
            )

            if "error" in result:
                logger.warning(f"画像提取 JSON 解析失败: {result.get('raw_response', '')[:100]}")
                return

            profiles = result.get("profiles", [])
            updates = result.get("updates", [])

            if not profiles and not updates:
                logger.info(f"用户 {user_id} 对话中未发现新画像信息")
                return

            # 4. 执行数据库操作
            ops = []
            for p in profiles:
                cat = str(p.get("category", "other"))[:50]
                content = str(p.get("content", ""))[:500]
                if not content:
                    continue
                ops.append((
                    "INSERT INTO user_profiles (user_id, category, content) VALUES (:uid, :cat, :content)",
                    {"uid": user_id, "cat": cat, "content": content},
                ))

            for u in updates:
                pid = u.get("id")
                content = str(u.get("content", ""))[:500]
                if not pid or not content:
                    continue
                ops.append((
                    "UPDATE user_profiles SET content = :content WHERE id = :id AND user_id = :uid",
                    {"id": pid, "content": content, "uid": user_id},
                ))

            if ops:
                await self.mysql.execute_many(ops)
                logger.info(
                    f"用户画像更新完成: user={user_id}, 新增={len(profiles)}, 更新={len(updates)}"
                )

        except Exception as e:
            logger.error(f"用户画像提取异常: {e}")
