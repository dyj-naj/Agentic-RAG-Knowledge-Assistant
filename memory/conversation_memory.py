# -*- coding: utf-8 -*-
"""
对话记忆管理器
实现 L2/L1/L0 三层压缩对话记忆

层级策略：
- L2 (turns 1-3): 完整对话，无压缩
- L1 (turns 4-10): 压缩到 ~15%，保留关键信息
- L0 (turns 11+): 压缩到 ~5%，仅保留主题和摘要
- 超出 L0: 剔除
"""

import time
import threading
from pathlib import Path
from typing import Optional

from config.settings import settings
from core.llm_client import LLMClient
from memory.base_memory import BaseMemory
from models.memory import MemoryTurn, SessionMeta, ConversationContext
from utils.logger import logger


class ConversationMemory(BaseMemory):
    """
    对话记忆管理器
    按 session_id 组织，文件结构：
        memory/{session_id}/
            meta.json
            conversation/
                L2.jsonl
                L1.jsonl
                L0.jsonl
    """

    def __init__(
        self,
        session_id: str,
        llm_client: LLMClient,
        memory_dir: Optional[str] = None,
    ):
        memory_dir = memory_dir or settings.memory_dir
        super().__init__(memory_dir, session_id)

        self.llm = llm_client
        self.conv_dir = self.session_dir / "conversation"
        self.conv_dir.mkdir(parents=True, exist_ok=True)

        self.meta_path = self.session_dir / "meta.json"
        self.l2_path = self.conv_dir / "L2.jsonl"
        self.l1_path = self.conv_dir / "L1.jsonl"
        self.l0_path = self.conv_dir / "L0.jsonl"

        # 加载或创建会话元数据
        self.meta = self._load_meta()

        # 内存中的对话数据
        self.l2_turns: list[MemoryTurn] = []
        self.l1_turns: list[MemoryTurn] = []
        self.l0_turns: list[MemoryTurn] = []

        self._load_all_turns()

        logger.info(
            f"对话记忆初始化完成 | session={session_id} | "
            f"L2={len(self.l2_turns)} L1={len(self.l1_turns)} L0={len(self.l0_turns)}"
        )

    # ==================== 公开接口 ====================

    async def add_turn(
        self,
        role: str,
        content: str,
        metadata: Optional[dict] = None,
    ) -> MemoryTurn:
        """
        添加一条对话记录

        Args:
            role: "user" 或 "assistant"
            content: 对话内容
            metadata: 附加元数据

        Returns:
            创建的 MemoryTurn
        """
        turn = MemoryTurn(
            role=role,
            content=content,
            turn_id=self.meta.turn_count + 1,
            timestamp=time.time(),
            metadata=metadata or {},
        )

        # 追加到 L2
        self.l2_turns.append(turn)
        self.append_jsonl(self.l2_path, turn.model_dump())

        # 更新元数据
        self.meta.turn_count += 1
        self.meta.last_active = time.time()
        self.meta.l2_count = len(self.l2_turns)
        self._save_meta()

        # 后台线程触发层级晋升（不阻塞当前请求）
        threading.Thread(
            target=self._run_promotion_in_thread,
            daemon=True,
            name=f"memory-promote-{self.session_id}",
        ).start()

        logger.debug(f"添加对话 | turn_id={turn.turn_id} role={role}")
        return turn

    def get_context(self) -> ConversationContext:
        """
        组装当前对话上下文，用于注入 LLM 调用

        Returns:
            ConversationContext 对象
        """
        l1_summary = self._merge_summaries(self.l1_turns)
        l0_summary = self._merge_summaries(self.l0_turns)

        return ConversationContext(
            recent_turns=list(self.l2_turns),
            l1_summary=l1_summary,
            l0_summary=l0_summary,
        )

    def get_session_summary(self) -> dict:
        """获取会话摘要信息"""
        return {
            "session_id": self.session_id,
            "total_turns": self.meta.turn_count,
            "l2_count": len(self.l2_turns),
            "l1_count": len(self.l1_turns),
            "l0_count": len(self.l0_turns),
            "created_at": self.meta.created_at,
            "last_active": self.meta.last_active,
        }

    def get_all_turns_flat(self) -> list[MemoryTurn]:
        """获取所有对话（L0 + L1 + L2），按时间顺序"""
        return self.l0_turns + self.l1_turns + self.l2_turns

    # ==================== 层级晋升 ====================

    def _run_promotion_in_thread(self):
        """在后台线程中执行层级晋升"""
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(self._promote_if_needed())
        except Exception as e:
            logger.error(f"后台晋升线程异常: {e}")
        finally:
            loop.close()

    async def _promote_if_needed(self):
        """检查并执行层级晋升"""
        max_l2 = settings.l2_turns * 2  # 每轮包含 user + assistant 两条
        max_l1 = settings.l1_turns * 2

        # L2 → L1
        if len(self.l2_turns) > max_l2:
            overflow = self.l2_turns[:len(self.l2_turns) - max_l2]
            self.l2_turns = self.l2_turns[len(self.l2_turns) - max_l2:]

            compressed = await self._compress(overflow, settings.compression_ratio_l1)
            summary_turn = MemoryTurn(
                role="system",
                content=compressed,
                turn_id=overflow[0].turn_id,
                timestamp=overflow[0].timestamp,
                metadata={"type": "L1_summary", "source_turns": [t.turn_id for t in overflow]},
            )
            self.l1_turns.append(summary_turn)
            self.append_jsonl(self.l1_path, summary_turn.model_dump())

            # 重写 L2 文件
            self.write_jsonl(self.l2_path, [t.model_dump() for t in self.l2_turns])

            self.meta.l2_count = len(self.l2_turns)
            self.meta.l1_count = len(self.l1_turns)
            self._save_meta()

            logger.info(f"L2→L1 晋升完成 | 压缩 {len(overflow)} 条 → 1 条摘要")

        # L1 → L0
        if len(self.l1_turns) > max_l1:
            overflow = self.l1_turns[:len(self.l1_turns) - max_l1]
            self.l1_turns = self.l1_turns[len(self.l1_turns) - max_l1:]

            compressed = await self._compress(overflow, settings.compression_ratio_l0)
            summary_turn = MemoryTurn(
                role="system",
                content=compressed,
                turn_id=overflow[0].turn_id,
                timestamp=overflow[0].timestamp,
                metadata={"type": "L0_summary", "source_turns": [t.turn_id for t in overflow]},
            )
            self.l0_turns.append(summary_turn)
            self.append_jsonl(self.l0_path, summary_turn.model_dump())

            # 重写 L1 文件
            self.write_jsonl(self.l1_path, [t.model_dump() for t in self.l1_turns])

            self.meta.l1_count = len(self.l1_turns)
            self.meta.l0_count = len(self.l0_turns)
            self._save_meta()

            logger.info(f"L1→L0 晋升完成 | 压缩 {len(overflow)} 条 → 1 条摘要")

        # L0 剔除
        max_l0 = settings.l0_max_entries
        if len(self.l0_turns) > max_l0:
            evicted = self.l0_turns[:len(self.l0_turns) - max_l0]
            self.l0_turns = self.l0_turns[len(self.l0_turns) - max_l0:]

            self.write_jsonl(self.l0_path, [t.model_dump() for t in self.l0_turns])

            self.meta.l0_count = len(self.l0_turns)
            self._save_meta()

            logger.info(f"L0 剔除完成 | 移除 {len(evicted)} 条旧摘要")

    async def _compress(self, turns: list[MemoryTurn], ratio: float) -> str:
        """
        使用 LLM 压缩对话列表

        Args:
            turns: 要压缩的对话列表
            ratio: 目标压缩比例

        Returns:
            压缩后的摘要文本
        """
        # 构建原始文本
        original_lines = []
        for turn in turns:
            role_label = "用户" if turn.role == "user" else "助手"
            original_lines.append(f"{role_label}: {turn.content}")
        original_text = "\n".join(original_lines)

        target_len = max(50, int(len(original_text) * ratio))
        pct = int(ratio * 100)

        prompt = f"""请将以下对话压缩为约 {target_len} 字的摘要（原文 {pct}%），保留关键信息、决策、问题要点和上下文线索。

对话内容：
{original_text}

要求：
1. 保留所有关键问题和回答的核心要点
2. 保留重要的专有名词、数字、结论
3. 用简洁的叙述性语言，不要逐条列举
4. 输出纯文本摘要，不要加标题或格式标记"""

        system_prompt = "你是一个对话摘要专家，擅长将对话压缩为简明摘要。"

        try:
            summary = await self.llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.3,
                max_tokens=target_len * 2,
            )
            return summary.strip()
        except Exception as e:
            logger.error(f"对话压缩失败，使用截断兜底: {e}")
            # 兜底：直接截断
            return original_text[:target_len] + "..."

    # ==================== 内部工具 ====================

    def _load_meta(self) -> SessionMeta:
        """加载或创建会话元数据"""
        data = self.read_json(self.meta_path)
        if data:
            return SessionMeta(**data)
        meta = SessionMeta(session_id=self.session_id)
        self._save_meta(meta)
        return meta

    def _save_meta(self, meta: Optional[SessionMeta] = None):
        """保存会话元数据"""
        meta = meta or self.meta
        self.write_json(self.meta_path, meta.model_dump())

    def _load_all_turns(self):
        """从文件加载所有对话数据到内存"""
        for record in self.read_jsonl(self.l2_path):
            self.l2_turns.append(MemoryTurn(**record))
        for record in self.read_jsonl(self.l1_path):
            self.l1_turns.append(MemoryTurn(**record))
        for record in self.read_jsonl(self.l0_path):
            self.l0_turns.append(MemoryTurn(**record))

    @staticmethod
    def _merge_summaries(turns: list[MemoryTurn]) -> str:
        """合并多条摘要为一段文本"""
        if not turns:
            return ""
        contents = [t.content for t in turns]
        return "\n".join(contents)
