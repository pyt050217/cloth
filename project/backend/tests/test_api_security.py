"""T3.1 密码与令牌原语（MVD R6）。

- PBKDF2-HMAC-SHA256 / 600000 次 / 每用户独立 16 字节随机盐。
- 验证用 `hmac.compare_digest`；同一密码两次哈希必须不同。
- 会话令牌 32 字节安全随机，库里只存 SHA-256。
- 任何返回值与异常文本不得包含明文密码或明文令牌。
"""

from __future__ import annotations

import hashlib
import hmac

import pytest

from app.api import security


def test_algorithm_constants_match_the_decision_record():
    assert security.PBKDF2_ITERATIONS == 600000
    assert security.PBKDF2_ALGORITHM == "sha256"
    assert security.SALT_BYTES == 16
    assert security.TOKEN_BYTES == 32


def test_hash_password_returns_salt_hash_and_iterations():
    password_hash, salt, iterations = security.hash_password("Tr0ub4dor&3")

    assert isinstance(password_hash, bytes)
    assert isinstance(salt, bytes)
    assert len(salt) == security.SALT_BYTES
    assert iterations == security.PBKDF2_ITERATIONS


def test_same_password_hashes_differently_because_of_a_fresh_salt():
    first, first_salt, _ = security.hash_password("same-password")
    second, second_salt, _ = security.hash_password("same-password")

    assert first_salt != second_salt
    assert first != second


def test_hash_is_pbkdf2_hmac_sha256_over_the_password_and_salt():
    password_hash, salt, iterations = security.hash_password("pw", salt=b"\x01" * 16)

    expected = hashlib.pbkdf2_hmac("sha256", "pw".encode(), b"\x01" * 16, iterations)
    assert password_hash == expected


def test_explicit_salt_is_respected_so_verification_is_reproducible():
    password_hash, salt, iterations = security.hash_password("pw", salt=b"\x07" * 16)
    stored = security.PasswordRecord(
        password_hash=password_hash, salt=salt, iterations=iterations
    )

    assert security.verify_password("pw", stored) is True


def test_verify_accepts_the_right_password_and_rejects_the_wrong_one():
    password_hash, salt, iterations = security.hash_password("correct horse")
    stored = security.PasswordRecord(
        password_hash=password_hash, salt=salt, iterations=iterations
    )

    assert security.verify_password("correct horse", stored) is True
    assert security.verify_password("correct horsE", stored) is False
    assert security.verify_password("", stored) is False


def test_verify_uses_compare_digest(monkeypatch):
    """必须走 `hmac.compare_digest`，不能直接 `==` 比较（防时序侧信道）。"""
    password_hash, salt, iterations = security.hash_password("pw")
    stored = security.PasswordRecord(
        password_hash=password_hash, salt=salt, iterations=iterations
    )
    calls: list[tuple[bytes, bytes]] = []
    real = hmac.compare_digest

    def spy(a, b):
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(security.hmac, "compare_digest", spy)

    assert security.verify_password("pw", stored) is True
    assert len(calls) == 1


def test_long_password_is_rejected_with_a_stable_error():
    """600000 次迭代下超长密码会被 PBKDF2 拒绝；必须转成可读的校验错误。"""
    with pytest.raises(security.PasswordTooLong):
        security.hash_password("x" * 5000)


# ---- 令牌 ----


def test_new_session_token_is_32_bytes_of_url_safe_randomness():
    token = security.new_session_token()

    assert isinstance(token, str)
    assert len(token) >= 43  # 32 字节 base64url 无填充
    assert set(token) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    )


def test_two_session_tokens_differ():
    assert security.new_session_token() != security.new_session_token()


def test_token_hash_is_sha256_and_deterministic():
    token = "fixed-token"

    assert security.hash_session_token(token) == hashlib.sha256(b"fixed-token").digest()
    assert security.hash_session_token(token) == security.hash_session_token(token)
    assert len(security.hash_session_token(token)) == 32


def test_token_hash_never_equals_the_token_itself():
    token = security.new_session_token()
    assert security.hash_session_token(token) != token.encode()


def test_repr_and_str_hide_password_material():
    password_hash, salt, iterations = security.hash_password("pw")
    stored = security.PasswordRecord(
        password_hash=password_hash, salt=salt, iterations=iterations
    )

    assert "pw" not in repr(stored)
    assert "pw" not in str(stored)
