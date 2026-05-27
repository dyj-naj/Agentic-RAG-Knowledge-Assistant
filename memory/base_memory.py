# -*- coding: utf-8 -*-
"""
记忆基类
提供通用的文件 I/O 工具，所有记忆类型（对话、技能、数据库操作等）继承此类
"""

import json
import os
from abc import ABC
from pathlib import Path
from typing import Optional

from utils.logger import logger


class BaseMemory(ABC):
    """
    记忆基类
    提供 JSONL 文件读写、目录管理等通用功能
    子类：ConversationMemory, SkillMemory, MySQLMemory 等
    """

    def __init__(self, memory_dir: str, session_id: str):
        self.memory_dir = Path(memory_dir)
        self.session_id = session_id
        self.session_dir = self.memory_dir / session_id
        self.session_dir.mkdir(parents=True, exist_ok=True)

    # ==================== JSONL I/O ====================

    @staticmethod
    def read_jsonl(file_path: Path) -> list[dict]:
        """读取 JSONL 文件，返回字典列表"""
        if not file_path.exists():
            return []
        records = []
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        logger.warning(f"跳过无效 JSONL 行: {file_path}")
        return records

    @staticmethod
    def write_jsonl(file_path: Path, records: list[dict]):
        """将字典列表写入 JSONL 文件（覆盖）"""
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

    @staticmethod
    def append_jsonl(file_path: Path, record: dict):
        """追加单条记录到 JSONL 文件"""
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    # ==================== JSON I/O ====================

    @staticmethod
    def read_json(file_path: Path) -> Optional[dict]:
        """读取 JSON 文件"""
        if not file_path.exists():
            return None
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def write_json(file_path: Path, data: dict):
        """写入 JSON 文件"""
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
