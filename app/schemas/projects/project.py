# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:00:00
# @Author  : yangyuexiong
# @File    : project.py

"""项目与项目成员管理接口契约。"""

from pydantic import BaseModel, Field

from app.core.enums import ProjectRole
from app.schemas.pagination import CommonPage


class ProjectCreateIn(BaseModel):
    """创建项目请求参数。"""

    code: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[a-z0-9][a-z0-9_-]*$",
        description="项目唯一编码（小写字母、数字、下划线或短横线）",
        examples=["billing-jobs"],
    )
    name: str = Field(min_length=1, max_length=128, description="项目名称", examples=["账单中心任务"])
    description: str | None = Field(default=None, max_length=500, description="项目描述", examples=["负责每日对账与账单推送定时任务"])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class ProjectUpdateIn(BaseModel):
    """编辑项目请求参数。"""

    name: str | None = Field(default=None, min_length=1, max_length=128, description="项目名称", examples=["账单中心任务"])
    description: str | None = Field(default=None, max_length=500, description="项目描述", examples=["更新后的描述"])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class ProjectQuery(CommonPage):
    """项目分页查询参数。"""

    keyword: str | None = Field(default=None, max_length=128, description="按编码或名称模糊搜索", examples=["billing"])


class ProjectOut(BaseModel):
    """项目信息响应对象。"""

    id: int = Field(description="项目主键 ID", examples=[1])
    code: str = Field(description="项目编码", examples=["default"])
    name: str = Field(description="项目名称", examples=["默认项目"])
    description: str | None = Field(default=None, description="项目描述", examples=["系统初始化默认任务命名空间"])
    owner_id: int | None = Field(default=None, description="项目负责人 ID", examples=[1])
    creator: str | None = Field(default=None, description="创建人", examples=["admin"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 18:00:00"])
    update_time: str | None = Field(default=None, description="更新时间", examples=["2026-12-15 18:00:00"])


class ProjectMemberIn(BaseModel):
    """添加项目成员请求参数。"""

    user_id: int = Field(ge=1, description="目标用户 ID", examples=[2])
    role: ProjectRole = Field(default=ProjectRole.VIEWER, description="授予的项目角色", examples=[ProjectRole.OPERATOR])


class ProjectMemberUpdateIn(BaseModel):
    """更新项目成员角色请求参数。"""

    role: ProjectRole = Field(description="调整后的项目角色", examples=[ProjectRole.MAINTAINER])


class ProjectMemberOut(BaseModel):
    """项目成员响应对象。"""

    id: int = Field(description="关联记录主键 ID", examples=[1])
    project_id: int = Field(description="项目 ID", examples=[1])
    user_id: int = Field(description="用户 ID", examples=[2])
    username: str | None = Field(default=None, description="成员用户名", examples=["operator01"])
    nickname: str | None = Field(default=None, description="成员昵称", examples=["运维同学"])
    role: ProjectRole = Field(description="项目角色", examples=[ProjectRole.OPERATOR])
    create_time: str | None = Field(default=None, description="加入时间", examples=["2026-12-15 18:00:00"])
