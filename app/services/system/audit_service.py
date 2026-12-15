# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:50:00
# @Author  : yangyuexiong
# @File    : audit_service.py

"""平台操作审计日志写入与查询服务。"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system.admin import Admin
from app.models.system.audit_log import AuditLog
from app.schemas.pagination import page_size, query_result
from app.utils.sanitize import mask_sensitive_data


async def record_audit_log(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | int,
    summary: str,
    operator: Admin | None = None,
    project_id: int | None = None,
    detail: dict[str, Any] | None = None,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> AuditLog:
    """将一条脱敏后的操作审计日志添加到当前数据库事务中。"""
    audit = AuditLog(
        request_id=request_id,
        operator_id=operator.id if operator else None,
        operator_name=operator.username if operator else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        project_id=project_id,
        summary=summary[:255],
        detail=mask_sensitive_data(detail or {}),
        client_ip=client_ip,
    )
    db.add(audit)
    return audit


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    size: int = 20,
    project_id: int | None = None,
    resource_type: str | None = None,
    action: str | None = None,
    operator_id: int | None = None,
) -> dict[str, Any]:
    """按条件分页查询平台操作审计日志。"""
    conditions = [AuditLog.is_deleted == 0]
    if project_id is not None:
        conditions.append(AuditLog.project_id == project_id)
    if resource_type:
        conditions.append(AuditLog.resource_type == resource_type)
    if action:
        conditions.append(AuditLog.action == action)
    if operator_id is not None:
        conditions.append(AuditLog.operator_id == operator_id)

    count_stmt = select(func.count(AuditLog.id)).where(*conditions)
    total = int((await db.execute(count_stmt)).scalar() or 0)

    offset, limit = page_size(page, size)
    stmt = select(AuditLog).where(*conditions).order_by(AuditLog.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return query_result(records=[row.to_dict() for row in rows], now_page=page, total=total)
