# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:00:00
# @Author  : yangyuexiong
# @File    : user.py

"""系统用户管理接口契约。"""

from pydantic import BaseModel, Field

from app.core.enums import LoginType, SystemRole
from app.schemas.pagination import CommonPage


class UserCreateIn(BaseModel):
    """创建系统用户请求参数。"""

    username: str = Field(min_length=2, max_length=128, description="用户名", examples=["operator01"])
    password: str = Field(min_length=8, max_length=128, description="初始密码（至少 8 位）", examples=["InitPass123!"])
    nickname: str | None = Field(default=None, max_length=128, description="用户昵称", examples=["运维同学"])
    mail: str | None = Field(default=None, max_length=191, description="电子邮箱", examples=["op@example.com"])
    phone: str | None = Field(default=None, max_length=64, description="手机号", examples=["13800138000"])
    role: SystemRole = Field(default=SystemRole.MEMBER, description="系统角色", examples=[SystemRole.MEMBER])
    login_type: LoginType = Field(default=LoginType.single, description="登录类型", examples=[LoginType.single])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=["业务值班账号"])


class UserUpdateIn(BaseModel):
    """编辑系统用户请求参数。"""

    nickname: str | None = Field(default=None, max_length=128, description="用户昵称", examples=["运维同学"])
    mail: str | None = Field(default=None, max_length=191, description="电子邮箱", examples=["op@example.com"])
    phone: str | None = Field(default=None, max_length=64, description="手机号", examples=["13800138000"])
    role: SystemRole | None = Field(default=None, description="系统角色", examples=[SystemRole.MEMBER])
    login_type: LoginType | None = Field(default=None, description="登录类型", examples=[LoginType.many])
    status: int | None = Field(default=None, ge=0, le=1, description="账号状态(1-启用;0-禁用)", examples=[1])
    password: str | None = Field(default=None, min_length=8, max_length=128, description="重置密码（可选）", examples=["NewPass123!"])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=["调整权限"])


class UserQuery(CommonPage):
    """系统用户列表分页查询参数。"""

    keyword: str | None = Field(default=None, max_length=128, description="按用户名或昵称模糊搜索", examples=["admin"])
    role: SystemRole | None = Field(default=None, description="按系统角色筛选", examples=[SystemRole.MEMBER])
    status: int | None = Field(default=None, ge=0, le=1, description="按账号状态筛选", examples=[1])


class UserOut(BaseModel):
    """系统用户响应契约。"""

    id: int = Field(description="用户主键 ID", examples=[1])
    username: str | None = Field(default=None, description="用户名", examples=["admin"])
    nickname: str | None = Field(default=None, description="昵称", examples=["超级管理员"])
    mail: str | None = Field(default=None, description="邮箱", examples=["admin@example.com"])
    phone: str | None = Field(default=None, description="手机号", examples=["13800138000"])
    role: SystemRole = Field(description="系统角色", examples=[SystemRole.SUPER_ADMIN])
    login_type: LoginType | None = Field(default=None, description="登录类型", examples=[LoginType.single])
    status: int | None = Field(default=1, description="账号状态", examples=[1])
    last_login_time: str | None = Field(default=None, description="最近登录时间", examples=["2026-12-15 18:00:00"])
    remark: str | None = Field(default=None, description="备注", examples=[""])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 18:00:00"])
