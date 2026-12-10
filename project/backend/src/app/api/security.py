"""密码与会话令牌原语（MVD R6 / T3.1）。

- 密码：PBKDF2-HMAC-SHA256，600000 次迭代，每个用户独立 16 字节随机盐。
- 验证：`hmac.compare_digest`，不做提前返回的逐字节比较。
- 会话令牌：32 字节安全随机（`secrets.token_urlsafe`），库里只存 SHA-256。

本模块是纯函数，不碰数据库与网络；哈希参数以「记录」形式在存储层往返。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

PBKDF2_ALGORITHM = "sha256"
PBKDF2_ITERATIONS = 600000
SALT_BYTES = 16
TOKEN_BYTES = 32

#: PBKDF2 对密码长度有上限（(2**32 - 1) * 32 位）；这里取一个更实用的界限，
#: 避免用户用几 MB 的「密码」把一次登录拖成拒绝服务。
MAX_PASSWORD_BYTES = 4096


class PasswordTooLong(ValueError):
    """密码超出 PBKDF2 可处理的长度。"""


@dataclass(frozen=True)
class PasswordRecord:
    """存储层往返的密码材料。`repr` 不含哈希与盐（避免误打印到日志）。"""

    password_hash: bytes = field(repr=False)
    salt: bytes = field(repr=False)
    iterations: int


def _password_bytes(password: str) -> bytes:
    try:
        encoded = password.encode("utf-8")
    except UnicodeEncodeError as exc:  # 代理对等非常规输入
        raise ValueError("密码包含无法编码的字符") from exc
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise PasswordTooLong("密码过长：请使用不超过 4096 字节的密码")
    return encoded


def derive_password_hash(
    password: str, *, salt: bytes, iterations: int = PBKDF2_ITERATIONS
) -> bytes:
    return hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM, _password_bytes(password), salt, iterations
    )


def hash_password(
    password: str, *, salt: bytes | None = None
) -> tuple[bytes, bytes, int]:
    """返回 (password_hash, salt, iterations)；不传盐时生成新的随机盐。"""
    if salt is None:
        salt = secrets.token_bytes(SALT_BYTES)
    password_hash = derive_password_hash(
        password, salt=salt, iterations=PBKDF2_ITERATIONS
    )
    return password_hash, salt, PBKDF2_ITERATIONS


def verify_password(password: str, record: PasswordRecord) -> bool:
    """恒定时间比较；任何不匹配（含长度）都返回 False，不抛异常。"""
    try:
        candidate = derive_password_hash(
            password, salt=record.salt, iterations=record.iterations
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, record.password_hash)


def new_session_token() -> str:
    """32 字节安全随机令牌；只在 Cookie 中出现，不落库。"""
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_session_token(token: str) -> bytes:
    """会话令牌的库内形态：SHA-256 摘要。"""
    return hashlib.sha256(token.encode("utf-8")).digest()
