# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:47:00
# @Author  : yangyuexiong
# @File    : project.py

"""项目与命名空间模型定义。"""

from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CustomBaseModel


class Project(CustomBaseModel):
    """任务所属项目与权限隔离边界模型。"""

    __table_name__ = "projects"
    __table_args__ = (
        Index("uq_ej_projects_code", "code", unique=True),
        {
            "comment": "项目表",
        },
    )

    code: Mapped[str] = mapped_column(String(64), nullable=False, comment="项目唯一标识编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="项目名称")
    description: Mapped[str | None] = mapped_column(String(500), nullable=True, comment="项目描述")
    owner_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="项目负责人ID")
    creator: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="创建人")
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="创建人ID")
    modifier: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="更新人")
    modifier_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="更新人ID")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")
