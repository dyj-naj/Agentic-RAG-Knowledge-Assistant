# -*- coding: utf-8 -*-
"""
FastAPI 依赖注入模块
提供数据库连接、用户认证等公共依赖
"""

from fastapi import Request, HTTPException
from typing import Optional

from api.auth import verify_session
from utils.logger import logger


async def get_mysql_store(request: Request):
    """从 app.state 获取 MySQLStore 实例"""
    store = request.app.state.mysql_store
    if store is None:
        raise HTTPException(status_code=503, detail="服务正在初始化，请稍后重试")
    return store


async def get_current_user(request: Request) -> dict:
    """
    从请求头提取 token 并校验，返回当前用户信息

    请求头格式: Authorization: Bearer <token>

    Returns:
        用户信息字典（id, username, nickname, role, status 等）

    Raises:
        HTTPException 401: token 缺失、无效或过期
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="缺少认证令牌")

    token = auth_header[7:]  # 去掉 "Bearer " 前缀
    if not token:
        raise HTTPException(status_code=401, detail="认证令牌为空")

    mysql_store = request.app.state.mysql_store
    user = await verify_session(mysql_store, token)
    if not user:
        raise HTTPException(status_code=401, detail="认证令牌无效或已过期")

    return user


async def get_current_user_optional(request: Request) -> Optional[dict]:
    """
    可选的用户认证，不抛出异常

    Returns:
        用户信息字典或 None
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None

    token = auth_header[7:]
    if not token:
        return None

    try:
        mysql_store = request.app.state.mysql_store
        return await verify_session(mysql_store, token)
    except Exception:
        return None


async def require_admin(user: dict) -> dict:
    """
    要求管理员权限

    Args:
        user: 用户信息字典

    Returns:
        用户信息

    Raises:
        HTTPException 403: 非管理员
    """
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user
