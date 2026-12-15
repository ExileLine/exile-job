# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : credential_service.py

"""项目加密凭据管理、引用保护与运行时解密加载服务。"""

import time
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_secret, encrypt_secret, extract_secret_keys, mask_secret_preview
from app.core.custom_exception import CustomException
from app.core.enums import ProjectRole
from app.core.security import check_project_permission, get_accessible_project_ids
from app.models.jobs.job import Job
from app.models.projects.credential import Credential
from app.models.system.admin import Admin
from app.schemas.pagination import page_size, query_result
from app.schemas.projects.credential import CredentialCreateIn, CredentialQuery, CredentialUpdateIn
from app.services.system.audit_service import record_audit_log


def _serialize_credential(cred: Credential, *, reference_count: int = 0) -> dict[str, Any]:
    """序列化脱敏后的凭据信息，绝不输出明文或密文。"""
    data = cred.to_dict(
        include={
            "id",
            "project_id",
            "key",
            "name",
            "secret_type",
            "description",
            "masked_preview",
            "creator",
            "modifier",
            "create_time",
            "update_time",
        },
    )
    data["placeholder"] = f"{{{{secret.{cred.key}}}}}"
    data["reference_count"] = reference_count
    return data


async def _find_referencing_jobs(db: AsyncSession, *, project_id: int, secret_key: str) -> list[str]:
    """扫描同项目下引用指定凭据键的未删除任务标识列表。"""
    stmt = select(Job).where(Job.project_id == project_id, Job.is_deleted == 0)
    jobs = (await db.execute(stmt)).scalars().all()
    referencing: list[str] = []
    for job in jobs:
        if secret_key in extract_secret_keys(job.executor_config):
            referencing.append(job.job_key)
    return referencing


async def _count_project_references(db: AsyncSession, project_ids: set[int]) -> dict[tuple[int, str], int]:
    """批量统计多个项目内每个凭据键被引用的活跃任务数。"""
    if not project_ids:
        return {}
    stmt = select(Job).where(Job.project_id.in_(project_ids), Job.is_deleted == 0)
    jobs = (await db.execute(stmt)).scalars().all()
    counts: dict[tuple[int, str], int] = {}
    for job in jobs:
        for key in extract_secret_keys(job.executor_config):
            pair = (job.project_id, key)
            counts[pair] = counts.get(pair, 0) + 1
    return counts


async def list_credentials(db: AsyncSession, *, query: CredentialQuery, user: Admin) -> dict[str, Any]:
    """按权限与条件分页查询脱敏凭据列表并附带引用计数。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if query.project_id is not None:
        await check_project_permission(db, user, query.project_id, ProjectRole.VIEWER)
    elif accessible_ids is not None and not accessible_ids:
        return query_result(records=[], now_page=query.page, total=0)

    conditions = [Credential.is_deleted == 0]
    if query.project_id is not None:
        conditions.append(Credential.project_id == query.project_id)
    elif accessible_ids is not None:
        conditions.append(Credential.project_id.in_(accessible_ids))
    if query.keyword:
        pattern = f"%{query.keyword.strip()}%"
        conditions.append(or_(Credential.key.ilike(pattern), Credential.name.ilike(pattern)))
    if query.secret_type is not None:
        conditions.append(Credential.secret_type == query.secret_type.value)

    total = int((await db.execute(select(func.count(Credential.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(Credential).where(*conditions).order_by(Credential.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()

    ref_counts = await _count_project_references(db, {row.project_id for row in rows})
    records = [_serialize_credential(row, reference_count=ref_counts.get((row.project_id, row.key), 0)) for row in rows]
    return query_result(records=records, now_page=query.page, total=total)


async def create_credential(
    db: AsyncSession,
    *,
    payload: CredentialCreateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """加密保存项目凭据并返回脱敏预览。"""
    await check_project_permission(db, operator, payload.project_id, ProjectRole.MAINTAINER)
    key = payload.key.strip()

    dup_stmt = select(Credential).where(
        Credential.project_id == payload.project_id,
        Credential.key == key,
        Credential.is_deleted == 0,
    )
    if (await db.execute(dup_stmt)).scalars().first():
        raise CustomException(status_code=409, custom_code=10003, detail=f"项目内已存在凭据键 {key}")

    cred = Credential(
        project_id=payload.project_id,
        key=key,
        name=payload.name.strip(),
        secret_type=payload.secret_type.value,
        description=payload.description,
        encrypted_value=encrypt_secret(payload.value),
        masked_preview=mask_secret_preview(payload.value),
        creator=operator.username,
        creator_id=operator.id,
        modifier=operator.username,
        modifier_id=operator.id,
        remark=payload.remark,
    )
    db.add(cred)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise CustomException(status_code=409, custom_code=10003, detail=f"凭据键 {key} 冲突") from exc

    await record_audit_log(
        db,
        action="credential.create",
        resource_type="credential",
        resource_id=cred.id,
        project_id=cred.project_id,
        summary=f"创建项目凭据 {cred.key} ({cred.name})",
        operator=operator,
        detail={
            "key": cred.key,
            "secret_type": cred.secret_type,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    refs = await _find_referencing_jobs(db, project_id=cred.project_id, secret_key=cred.key)
    return _serialize_credential(cred, reference_count=len(refs))


async def get_credential_detail(db: AsyncSession, *, credential_id: int, user: Admin) -> dict[str, Any]:
    """查询单个脱敏凭据详情及其引用任务数。"""
    cred = (await db.execute(select(Credential).where(Credential.id == credential_id, Credential.is_deleted == 0))).scalars().first()
    if not cred:
        raise CustomException(status_code=404, custom_code=10002, detail=f"凭据 {credential_id} 不存在")
    await check_project_permission(db, user, cred.project_id, ProjectRole.VIEWER)
    refs = await _find_referencing_jobs(db, project_id=cred.project_id, secret_key=cred.key)
    return _serialize_credential(cred, reference_count=len(refs))


async def update_credential(
    db: AsyncSession,
    *,
    credential_id: int,
    payload: CredentialUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """编辑凭据元信息或安全轮换凭据值。"""
    cred = (await db.execute(select(Credential).where(Credential.id == credential_id, Credential.is_deleted == 0))).scalars().first()
    if not cred:
        raise CustomException(status_code=404, custom_code=10002, detail=f"凭据 {credential_id} 不存在")
    await check_project_permission(db, operator, cred.project_id, ProjectRole.MAINTAINER)

    updates = payload.model_dump(exclude_unset=True)
    rotated = False
    if "name" in updates and updates["name"]:
        cred.name = updates["name"].strip()
    if "secret_type" in updates and updates["secret_type"] is not None:
        cred.secret_type = updates["secret_type"].value if hasattr(updates["secret_type"], "value") else str(updates["secret_type"])
    if "description" in updates:
        cred.description = updates["description"]
    if "remark" in updates:
        cred.remark = updates["remark"]
    if "value" in updates and updates["value"]:
        cred.encrypted_value = encrypt_secret(updates["value"])
        cred.masked_preview = mask_secret_preview(updates["value"])
        rotated = True

    cred.modifier = operator.username
    cred.modifier_id = operator.id

    await record_audit_log(
        db,
        action="credential.update",
        resource_type="credential",
        resource_id=cred.id,
        project_id=cred.project_id,
        summary=f"{'轮换并更新' if rotated else '更新'}项目凭据 {cred.key}",
        operator=operator,
        detail={
            "key": cred.key,
            "rotated": rotated,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    refs = await _find_referencing_jobs(db, project_id=cred.project_id, secret_key=cred.key)
    return _serialize_credential(cred, reference_count=len(refs))


async def delete_credential(
    db: AsyncSession,
    *,
    credential_id: int,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """删除凭据前校验是否被同项目任务引用，无引用时执行逻辑删除。"""
    cred = (await db.execute(select(Credential).where(Credential.id == credential_id, Credential.is_deleted == 0))).scalars().first()
    if not cred:
        raise CustomException(status_code=404, custom_code=10002, detail=f"凭据 {credential_id} 不存在")
    await check_project_permission(db, operator, cred.project_id, ProjectRole.MAINTAINER)

    refs = await _find_referencing_jobs(db, project_id=cred.project_id, secret_key=cred.key)
    if refs:
        preview = ", ".join(refs[:5])
        raise CustomException(
            status_code=400,
            custom_code=10005,
            detail=f"凭据 {cred.key} 正被 {len(refs)} 个任务引用（{preview}），请先移除引用后再删除",
        )

    cred.is_deleted = int(time.time())
    cred.modifier = operator.username
    cred.modifier_id = operator.id
    await record_audit_log(
        db,
        action="credential.delete",
        resource_type="credential",
        resource_id=cred.id,
        project_id=cred.project_id,
        summary=f"删除项目凭据 {cred.key}",
        operator=operator,
        detail={
            "key": cred.key,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()


async def load_project_secret_map(db: AsyncSession, *, project_id: int, keys: set[str]) -> dict[str, str]:
    """在任务执行阶段按需加载并解密项目凭据映射，供占位符替换使用。"""
    if not keys:
        return {}
    stmt = select(Credential).where(
        Credential.project_id == project_id,
        Credential.key.in_(keys),
        Credential.is_deleted == 0,
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {row.key: decrypt_secret(row.encrypted_value) for row in rows}
