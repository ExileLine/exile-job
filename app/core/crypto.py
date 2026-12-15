# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : crypto.py

"""凭据对称加解密、占位符解析与执行日志防泄漏工具。"""

import base64
import hashlib
import re
from collections.abc import Iterable
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_config
from app.core.custom_exception import CustomException

SECRET_PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*secret\.([a-zA-Z0-9_.-]+)\s*\}\}")
CIPHERTEXT_PREFIX = "v1:"


def _build_fernet() -> Fernet:
    """基于 CRYPTO_MASTER_KEY（未配置时回退 SECRET_KEY）派生 32 字节 Fernet 密钥。"""
    settings = get_config()
    raw_key = (settings.CRYPTO_MASTER_KEY or settings.SECRET_KEY or "").strip()
    if not raw_key:
        raise CustomException(status_code=500, custom_code=500, detail="未配置有效的加密主密钥")
    digest = hashlib.sha256(f"exile-job:v1:{raw_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    """对明文凭据执行认证加密并返回带版本前缀的密文字符串。"""
    token = _build_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{CIPHERTEXT_PREFIX}{token}"


def decrypt_secret(ciphertext: str) -> str:
    """解密带版本前缀的密文凭据并返回明文。"""
    if not ciphertext:
        return ""
    raw = ciphertext[len(CIPHERTEXT_PREFIX) :] if ciphertext.startswith(CIPHERTEXT_PREFIX) else ciphertext
    try:
        return _build_fernet().decrypt(raw.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise CustomException(status_code=500, custom_code=500, detail="凭据解密失败，请检查加密主密钥配置") from exc


def mask_secret_preview(plaintext: str) -> str:
    """生成用于界面展示的安全掩码预览，绝不暴露完整明文。"""
    value = plaintext or ""
    if len(value) <= 6:
        return "******"
    return f"{value[:2]}****{value[-2:]}"


def extract_secret_keys(data: Any) -> set[str]:
    """递归扫描任意嵌套配置结构中引用的全部 {{secret.<key>}} 凭据键。"""
    keys: set[str] = set()
    if isinstance(data, str):
        keys.update(SECRET_PLACEHOLDER_PATTERN.findall(data))
    elif isinstance(data, dict):
        for item in data.values():
            keys.update(extract_secret_keys(item))
    elif isinstance(data, (list, tuple)):
        for item in data:
            keys.update(extract_secret_keys(item))
    return keys


def resolve_secret_placeholders(data: Any, secret_map: dict[str, str]) -> tuple[Any, list[str]]:
    """将配置中的 {{secret.<key>}} 占位符替换为真实明文，并返回注入过的明文集合用于日志防泄漏。"""
    injected: list[str] = []

    def _walk(node: Any) -> Any:
        """递归替换字符串中的占位符并收集明文。"""
        if isinstance(node, str):

            def _replace(match: re.Match[str]) -> str:
                key = match.group(1)
                if key not in secret_map:
                    raise CustomException(status_code=400, custom_code=10002, detail=f"引用的项目凭据不存在: {key}")
                val = secret_map[key]
                injected.append(val)
                return val

            return SECRET_PLACEHOLDER_PATTERN.sub(_replace, node)
        if isinstance(node, dict):
            return {k: _walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, tuple):
            return [_walk(item) for item in node]
        return node

    return _walk(data), injected


def redact_secret_values(text: str, secret_values: Iterable[str]) -> str:
    """将日志或错误文本中出现的已注入明文凭据统一替换为 ***。"""
    if not text:
        return text
    sanitized = text
    for secret in sorted({val for val in secret_values if val and len(val) >= 4}, key=len, reverse=True):
        sanitized = sanitized.replace(secret, "***")
    return sanitized
