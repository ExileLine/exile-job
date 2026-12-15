# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:46:00
# @Author  : yangyuexiong
# @File    : admin.py

"""系统用户模型定义。"""

from datetime import datetime

from sqlalchemy import BigInteger, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import LoginType, SystemRole
from app.core.password import async_hash_password, async_verify_password
from app.models.base import CustomBaseModel, ShanghaiDateTime


class Admin(CustomBaseModel):
    """系统用户与管理员模型。"""

    __table_name__ = "admin"
    __table_args__ = (
        Index("uq_ej_admin_username", "username", unique=True),
        Index("uq_ej_admin_mail", "mail", unique=True),
        {
            "comment": "用户表",
        },
    )

    username: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="用户名")
    password: Mapped[str] = mapped_column(String(255), nullable=False, comment="密码")
    nickname: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="昵称")
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="手机号")
    mail: Mapped[str | None] = mapped_column(String(191), nullable=True, comment="邮箱")
    code: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="用户编号")
    seat: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="座位编号")
    department: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="部门")
    position: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="职位")
    superior: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="上级")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=SystemRole.MEMBER.value, comment="系统角色:super_admin;member")
    login_type: Mapped[str | None] = mapped_column(String(64), nullable=True, default=LoginType.single.value, comment="登录类型:single;many")
    is_tourist: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="0-游客账户;1-非游客账户")
    last_login_time: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="最近登录时间")
    creator: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="创建人")
    creator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="创建人id")
    modifier: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="更新人")
    modifier_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="更新人id")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")

    async def set_password(self, raw_password: str) -> None:
        """异步计算并设置当前用户的密码哈希。"""
        self.password = await async_hash_password(raw_password)

    async def verify_password(self, raw_password: str) -> bool:
        """异步校验当前用户的原始密码。"""
        return await async_verify_password(raw_password, self.password)
