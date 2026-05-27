# -*- coding: utf-8 -*-
"""
记忆系统数据模型
定义对话记忆的层级结构和会话元数据
"""

import time
import uuid
from typing import Optional
from pydantic import BaseModel, Field


class MemoryTurn(BaseModel):
    """单条对话记录"""
    role: str = Field(..., description="角色: user 或 assistant")
    content: str = Field(..., description="对话内容")
    turn_id: int = Field(..., description="对话轮次编号")
    timestamp: float = Field(default_factory=time.time, description="时间戳")
    metadata: dict = Field(default_factory=dict, description="附加元数据")


class SessionMeta(BaseModel):
    """会话元数据"""
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: float = Field(default_factory=time.time)
    last_active: float = Field(default_factory=time.time)
    turn_count: int = Field(default=0, description="总对话轮次数")
    l2_count: int = Field(default=0, description="L2 层对话数")
    l1_count: int = Field(default=0, description="L1 层对话数")
    l0_count: int = Field(default=0, description="L0 层对话数")


class ConversationContext(BaseModel):
    """组装好的对话上下文，用于注入 LLM 调用"""
    recent_turns: list[MemoryTurn] = Field(
        default_factory=list, description="L2 完整近期对话"
    )
    l1_summary: str = Field(default="", description="L1 压缩摘要")
    l0_summary: str = Field(default="", description="L0 压缩摘要")

    def to_prompt_text(self) -> str:
        """转换为可注入 prompt 的文本格式"""
        parts = []

        if self.l0_summary:
            parts.append(f"【早期对话摘要】\n{self.l0_summary}")

        if self.l1_summary:
            parts.append(f"【近期对话摘要】\n{self.l1_summary}")

        if self.recent_turns:
            lines = []
            for turn in self.recent_turns:
                role_label = "用户" if turn.role == "user" else "助手"
                lines.append(f"{role_label}: {turn.content}")
            parts.append("【最近对话】\n" + "\n".join(lines))

        if not parts:
            return ""

        return "\n\n".join(parts)
