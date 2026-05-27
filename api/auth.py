# -*- coding: utf-8 -*-
"""
认证工具模块
提供密码哈希、令牌管理、会话校验等功能
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

from utils.logger import logger

# 密码哈希盐值长度
SALT_LENGTH = 16
# 会话过期时间（小时）
SESSION_EXPIRE_HOURS = 24


def _generate_salt() -> str:
    """生成随机盐值"""
    return secrets.token_hex(SALT_LENGTH)


def hash_password(password: str) -> str:
    """
    对密码进行 SHA-256 + salt 哈希

    Args:
        password: 明文密码

    Returns:
        格式: salt$hash
    """
    salt = _generate_salt()
    hashed = hashlib.sha256(f"{salt}{password}".encode("utf-8")).hexdigest()
    return f"{salt}${hashed}"


def verify_password(password: str, password_hash: str) -> bool:
    """
    校验密码是否匹配

    Args:
        password: 明文密码
        password_hash: 存储的哈希值（salt$hash 格式）

    Returns:
        是否匹配
    """
    try:
        salt, hashed = password_hash.split("$", 1)
        check = hashlib.sha256(f"{salt}{password}".encode("utf-8")).hexdigest()
        return secrets.compare_digest(hashed, check)
    except (ValueError, AttributeError):
        return False


def create_token() -> str:
    """生成 URL-safe 令牌（48 字节 → 64 字符 base64）"""
    return secrets.token_urlsafe(48)


async def create_session(
    mysql_store,
    user_id: int,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> str:
    """
    创建用户会话，写入 user_sessions 表

    Args:
        mysql_store: MySQLStore 实例
        user_id: 用户 ID
        ip_address: 客户端 IP
        user_agent: 客户端 UA

    Returns:
        生成的 token
    """
    token = create_token()
    expires_at = datetime.now() + timedelta(hours=SESSION_EXPIRE_HOURS)

    query = """
        INSERT INTO user_sessions (user_id, token, ip_address, user_agent, expires_at)
        VALUES (:user_id, :token, :ip_address, :user_agent, :expires_at)
    """
    await mysql_store.execute_query(query, {
        "user_id": user_id,
        "token": token,
        "ip_address": ip_address,
        "user_agent": user_agent,
        "expires_at": expires_at.strftime("%Y-%m-%d %H:%M:%S"),
    })

    logger.info(f"用户 {user_id} 创建会话，过期时间: {expires_at}")
    return token


async def verify_session(mysql_store, token: str) -> Optional[dict]:
    """
    校验会话令牌，返回用户信息

    校验逻辑：
    1. token 存在于 user_sessions
    2. 未过期（expires_at > NOW）
    3. 用户状态正常（status=1, deleted_at IS NULL）

    Args:
        mysql_store: MySQLStore 实例
        token: 会话令牌

    Returns:
        用户信息字典（id, username, nickname, role, status）或 None
    """
    query = """
        SELECT
            u.id, u.username, u.nickname, u.email, u.avatar_url, u.role, u.status,
            s.expires_at
        FROM user_sessions s
        JOIN users u ON s.user_id = u.id
        WHERE s.token = :token
          AND s.expires_at > NOW()
          AND u.status = 1
          AND u.deleted_at IS NULL
        LIMIT 1
    """
    rows = await mysql_store.execute_query(query, {"token": token})
    if not rows:
        return None

    return rows[0]


async def delete_session(mysql_store, token: str) -> bool:
    """
    删除会话（登出）

    Args:
        mysql_store: MySQLStore 实例
        token: 会话令牌

    Returns:
        是否删除成功
    """
    query = "DELETE FROM user_sessions WHERE token = :token"
    await mysql_store.execute_query(query, {"token": token})
    logger.info("会话已删除")
    return True


async def clean_expired_sessions(mysql_store) -> int:
    """
    清理过期会话

    Returns:
        清理的会话数量
    """
    query = "DELETE FROM user_sessions WHERE expires_at < NOW()"
    await mysql_store.execute_query(query)
    logger.info("过期会话已清理")
    return 0
