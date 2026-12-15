# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:47:00
# @Author  : yangyuexiong
# @File    : project_member.py

"""项目成员与角色授权模型定义。"""

from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ProjectRole
from app.models.base import CustomBaseModel


class ProjectMember(CustomBaseModel):
    """项目与成员角色关联模型。"""

    __table_name__ = "project_members"
    __table_args__ = (
        Index("uq_ej_project_members_pair", "project_id", "user_id", unique=True),
        Index("idx_ej_project_members_user", "user_id"),
        {
            "comment": "项目成员表",
        },
    )

    project_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="项目ID")
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="用户ID")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=ProjectRole.VIEWER.value, comment="项目角色:maintainer;operator;viewer")
    creator: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="添加人")
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="添加人ID")
