# -*- coding: utf-8 -*-
"""
日志模块
使用 loguru 提供统一的日志管理
"""

import sys
from loguru import logger

from config.settings import settings

# 移除默认的日志处理器
logger.remove()

# 控制台输出配置
logger.add(
    sys.stdout,
    level=settings.log_level,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
           "<level>{level: <8}</level> | "
           "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
           "<level>{message}</level>",
    colorize=True,
)

# 文件输出配置
logger.add(
    "logs/app_{time:YYYY-MM-DD}.log",
    level=settings.log_level,
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | "
           "{name}:{function}:{line} | {message}",
    rotation="00:00",    # 每天午夜轮转
    retention="30 days", # 保留30天
    compression="zip",   # 压缩旧日志
    encoding="utf-8",
)

__all__ = ["logger"]
