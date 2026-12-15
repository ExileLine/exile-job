# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:50:00
# @Author  : yangyuexiong
# @File    : sanitize.py

"""敏感字段递归脱敏工具。"""

from typing import Any

SENSITIVE_KEY_NAMES = {
    "accesstoken",
    "apikey",
    "authorization",
    "bearertoken",
    "clientsecret",
    "cookie",
    "credential",
    "currentpassword",
    "newpassword",
    "oldpassword",
    "passwd",
    "password",
    "passwordconfirmation",
    "privatekey",
    "pwd",
    "refreshtoken",
    "secret",
    "secretkey",
    "sessionid",
    "setcookie",
    "token",
    "xapikey",
}


def is_sensitive_key(key: str) -> bool:
    """判断键名是否属于凭据、口令或令牌等敏感字段。"""
    normalized = "".join(char for char in key.lower() if char.isalnum())
    if normalized in SENSITIVE_KEY_NAMES:
        return True
    return any(marker in normalized for marker in ("password", "secret", "token", "apikey", "authorization"))


def mask_sensitive_data(value: Any) -> Any:
    """递归屏蔽字典和列表中的敏感字段值，返回安全副本。"""
    if isinstance(value, dict):
        return {
            key: "***" if is_sensitive_key(str(key)) else mask_sensitive_data(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [mask_sensitive_data(item) for item in value]
    if isinstance(value, tuple):
        return [mask_sensitive_data(item) for item in value]
    return value
