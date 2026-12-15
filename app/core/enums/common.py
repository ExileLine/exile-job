# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:45:00
# @Author  : yangyuexiong
# @File    : common.py

"""通用与系统角色枚举定义。"""

from enum import StrEnum


class UserStatus(StrEnum):
    """用户账号状态。"""

    normal = "正常"
    disable = "禁用"


class Environment(StrEnum):
    """应用运行环境。"""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LoginType(StrEnum):
    """用户登录并发模式。"""

    single = "single"
    many = "many"


class SystemRole(StrEnum):
    """系统级全局角色。"""

    SUPER_ADMIN = "super_admin"
    MEMBER = "member"


class ProjectRole(StrEnum):
    """项目内成员角色。"""

    MAINTAINER = "maintainer"
    OPERATOR = "operator"
    VIEWER = "viewer"


class CredentialType(StrEnum):
    """项目凭据密钥类型。"""

    API_TOKEN = "api_token"
    BASIC_AUTH = "basic_auth"
    WEBHOOK_SECRET = "webhook_secret"
    GENERIC = "generic"
