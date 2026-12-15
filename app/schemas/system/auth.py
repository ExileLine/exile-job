# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:00:00
# @Author  : yangyuexiong
# @File    : auth.py

"""认证登录与令牌刷新接口契约。"""

from pydantic import BaseModel, Field

from app.core.enums import LoginType, SystemRole


class LoginIn(BaseModel):
    """用户密码登录请求参数。"""

    username: str = Field(min_length=1, max_length=128, description="登录用户名", examples=["admin"])
    password: str = Field(min_length=1, max_length=128, description="登录密码", examples=["StrongPass123!"])


class RefreshTokenIn(BaseModel):
    """刷新访问令牌请求参数（可选，未传时尝试读取 HttpOnly Cookie）。"""

    refresh_token: str | None = Field(default=None, min_length=16, max_length=256, description="刷新令牌", examples=["refresh-token-value"])


class UserProfileOut(BaseModel):
    """脱敏后的当前用户信息响应。"""

    id: int = Field(description="用户主键 ID", examples=[1])
    username: str | None = Field(default=None, description="用户名", examples=["admin"])
    nickname: str | None = Field(default=None, description="用户昵称", examples=["超级管理员"])
    mail: str | None = Field(default=None, description="电子邮箱", examples=["admin@example.com"])
    phone: str | None = Field(default=None, description="手机号", examples=["13800138000"])
    role: SystemRole = Field(description="系统角色", examples=[SystemRole.SUPER_ADMIN])
    login_type: LoginType | None = Field(default=None, description="登录并发策略", examples=[LoginType.many])
    status: int | None = Field(default=1, description="账号状态(1-启用;0-禁用)", examples=[1])
    last_login_time: str | None = Field(default=None, description="最近登录时间", examples=["2026-12-15 18:00:00"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 18:00:00"])


class TokenOut(BaseModel):
    """登录或刷新成功返回的令牌负载。"""

    access_token: str = Field(description="短期访问令牌（前端仅存内存）", examples=["eyJ..."])
    refresh_token: str = Field(description="长期刷新令牌", examples=["rft_..."])
    token_type: str = Field(default="bearer", description="令牌类型", examples=["bearer"])
    expires_in: int = Field(ge=1, description="访问令牌有效时长(秒)", examples=[7200])
    user: UserProfileOut = Field(description="当前登录用户信息")
