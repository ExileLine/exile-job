# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : credential.py

"""项目加密凭据管理接口契约。"""

from pydantic import BaseModel, Field

from app.core.enums import CredentialType
from app.schemas.pagination import CommonPage


class CredentialCreateIn(BaseModel):
    """创建加密凭据请求参数。"""

    project_id: int = Field(ge=1, description="所属项目 ID", examples=[1])
    key: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$",
        description="项目内唯一凭据引用键（用于 {{secret.<key>}} 占位符）",
        examples=["erp_api_token"],
    )
    name: str = Field(min_length=1, max_length=128, description="凭据显示名称", examples=["ERP 接口令牌"])
    secret_type: CredentialType = Field(default=CredentialType.API_TOKEN, description="凭据类型", examples=[CredentialType.API_TOKEN])
    value: str = Field(min_length=1, max_length=8192, description="凭据明文值（仅写入加密存储，永不回显）", examples=["sk-live-secret-token"])
    description: str | None = Field(default=None, max_length=500, description="凭据用途说明", examples=["用于每日同步订单的 Bearer Token"])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class CredentialUpdateIn(BaseModel):
    """编辑或轮换加密凭据请求参数。"""

    name: str | None = Field(default=None, min_length=1, max_length=128, description="凭据显示名称", examples=["ERP 接口令牌"])
    secret_type: CredentialType | None = Field(default=None, description="凭据类型", examples=[CredentialType.API_TOKEN])
    value: str | None = Field(default=None, min_length=1, max_length=8192, description="新凭据明文值（不传则保持原值不变）", examples=["sk-new-secret-token"])
    description: str | None = Field(default=None, max_length=500, description="凭据用途说明", examples=["轮换后的新令牌"])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class CredentialQuery(CommonPage):
    """凭据分页查询参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按项目 ID 筛选", examples=[1])
    keyword: str | None = Field(default=None, max_length=128, description="按凭据键或名称模糊搜索", examples=["erp"])
    secret_type: CredentialType | None = Field(default=None, description="按凭据类型筛选", examples=[CredentialType.API_TOKEN])


class CredentialOut(BaseModel):
    """脱敏后的项目凭据响应对象。"""

    id: int = Field(description="凭据主键 ID", examples=[1])
    project_id: int = Field(description="所属项目 ID", examples=[1])
    key: str = Field(description="引用键", examples=["erp_api_token"])
    placeholder: str = Field(description="任务配置中可粘贴的占位符", examples=["{{secret.erp_api_token}}"])
    name: str = Field(description="凭据名称", examples=["ERP 接口令牌"])
    secret_type: CredentialType = Field(description="凭据类型", examples=[CredentialType.API_TOKEN])
    description: str | None = Field(default=None, description="用途说明", examples=["用于同步接口鉴权"])
    masked_preview: str = Field(description="脱敏预览值", examples=["sk****en"])
    reference_count: int = Field(ge=0, description="当前引用该凭据的未删除任务数量", examples=[2])
    creator: str | None = Field(default=None, description="创建人", examples=["admin"])
    modifier: str | None = Field(default=None, description="更新人", examples=["admin"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 23:30:00"])
    update_time: str | None = Field(default=None, description="更新时间", examples=["2026-12-15 23:30:00"])
