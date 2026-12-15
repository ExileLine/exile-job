# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:02:00
# @Author  : yangyuexiong
# @File    : run_service.py

"""任务执行实例查询、主动取消、手动重试与增量日志拉取服务。"""

from typing import Any

import shortuuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.custom_exception import CustomException
from app.core.enums import ProjectRole, RunStatus, TriggerSource
from app.core.security import check_project_permission, get_accessible_project_ids
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.models.system.admin import Admin
from app.scheduler.engine import scheduler_engine
from app.schemas.pagination import page_size, query_result
from app.schemas.runs.run import RunQuery
from app.services.system.audit_service import record_audit_log
from app.utils.sanitize import mask_sensitive_data

TERMINAL_RUN_STATUSES = {
    RunStatus.SUCCEEDED.value,
    RunStatus.FAILED.value,
    RunStatus.TIMED_OUT.value,
    RunStatus.CANCELLED.value,
    RunStatus.SKIPPED.value,
}

RUN_SERIALIZE_FIELDS = {
    "id",
    "run_id",
    "project_id",
    "job_id",
    "job_key_snapshot",
    "job_name_snapshot",
    "job_version",
    "schedule_key",
    "trigger_source",
    "executor_type",
    "executor_config_snapshot",
    "run_status",
    "attempt",
    "max_retries",
    "parent_run_id",
    "scheduled_time",
    "retry_at",
    "started_time",
    "finished_time",
    "duration_ms",
    "worker_node",
    "http_status",
    "exit_code",
    "result_summary",
    "error_message",
    "triggered_by",
    "request_id",
    "create_time",
}


def serialize_run(run: JobRun) -> dict[str, Any]:
    """序列化执行实例记录。"""
    return run.to_dict(include=RUN_SERIALIZE_FIELDS)


async def _load_run_with_permission(
    db: AsyncSession,
    *,
    run_id: str,
    user: Admin,
    min_role: ProjectRole,
) -> JobRun:
    """加载执行实例并校验当前用户对其所属项目的操作权限。"""
    run = (await db.execute(select(JobRun).where(JobRun.run_id == run_id, JobRun.is_deleted == 0))).scalars().first()
    if not run:
        raise CustomException(status_code=404, custom_code=10002, detail=f"执行记录 {run_id} 不存在")
    await check_project_permission(db, user, run.project_id, min_role)
    return run


async def list_runs(db: AsyncSession, *, query: RunQuery, user: Admin) -> dict[str, Any]:
    """按权限与筛选条件分页查询执行实例流水。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if query.project_id is not None:
        await check_project_permission(db, user, query.project_id, ProjectRole.VIEWER)
    elif accessible_ids is not None and not accessible_ids:
        return query_result(records=[], now_page=query.page, total=0)

    conditions = [JobRun.is_deleted == 0]
    if query.project_id is not None:
        conditions.append(JobRun.project_id == query.project_id)
    elif accessible_ids is not None:
        conditions.append(JobRun.project_id.in_(accessible_ids))
    if query.job_id is not None:
        conditions.append(JobRun.job_id == query.job_id)
    if query.run_status is not None:
        conditions.append(JobRun.run_status == query.run_status.value)
    if query.trigger_source is not None:
        conditions.append(JobRun.trigger_source == query.trigger_source.value)

    total = int((await db.execute(select(func.count(JobRun.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(JobRun).where(*conditions).order_by(JobRun.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return query_result(records=[serialize_run(row) for row in rows], now_page=query.page, total=total)


async def get_run_detail(db: AsyncSession, *, run_id: str, user: Admin) -> dict[str, Any]:
    """校验读取权限后返回执行实例详情。"""
    run = await _load_run_with_permission(db, run_id=run_id, user=user, min_role=ProjectRole.VIEWER)
    return serialize_run(run)


async def cancel_run(
    db: AsyncSession,
    *,
    run_id: str,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """取消排队中或正在运行的任务执行实例。"""
    run = await _load_run_with_permission(db, run_id=run_id, user=operator, min_role=ProjectRole.OPERATOR)
    if run.run_status in TERMINAL_RUN_STATUSES:
        raise CustomException(status_code=400, custom_code=10005, detail=f"执行记录已处于终态({run.run_status})，无法取消")

    cancelled_local = await scheduler_engine.request_cancel_run(run.run_id)
    if not cancelled_local and run.run_status == RunStatus.QUEUED.value:
        run.run_status = RunStatus.CANCELLED.value
        run.finished_time = shanghai_now(naive=True)
        run.duration_ms = 0
        run.error_message = f"由操作人 {operator.username} 主动取消"

    await record_audit_log(
        db,
        action="run.cancel",
        resource_type="run",
        resource_id=run.run_id,
        project_id=run.project_id,
        summary=f"取消执行实例 {run.run_id}",
        operator=operator,
        detail={
            "run_id": run.run_id,
            "cancelled_local": cancelled_local,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    await db.refresh(run)
    return serialize_run(run)


async def retry_run(
    db: AsyncSession,
    *,
    run_id: str,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """基于历史执行实例创建新的手动重试实例并立即派发。"""
    orig_run = await _load_run_with_permission(db, run_id=run_id, user=operator, min_role=ProjectRole.OPERATOR)
    job = (await db.execute(select(Job).where(Job.id == orig_run.job_id, Job.is_deleted == 0))).scalars().first()
    if not job:
        raise CustomException(status_code=404, custom_code=10002, detail=f"关联任务 {orig_run.job_id} 不存在或已删除，无法重试")

    now = shanghai_now(naive=True)
    new_run = JobRun(
        run_id=shortuuid.uuid(),
        project_id=job.project_id,
        job_id=job.id,
        job_key_snapshot=job.job_key,
        job_name_snapshot=job.name,
        job_version=job.version,
        schedule_key=None,
        trigger_source=TriggerSource.RETRY.value,
        executor_type=job.executor_type,
        executor_config_snapshot=mask_sensitive_data(job.executor_config),
        run_status=RunStatus.QUEUED.value,
        attempt=orig_run.attempt + 1,
        max_retries=job.max_retries,
        parent_run_id=orig_run.run_id,
        scheduled_time=now,
        triggered_by=operator.username,
        request_id=request_id,
    )
    db.add(new_run)
    await record_audit_log(
        db,
        action="run.retry",
        resource_type="run",
        resource_id=new_run.run_id,
        project_id=job.project_id,
        summary=f"手动重试执行实例 {orig_run.run_id} -> {new_run.run_id}",
        operator=operator,
        detail={
            "parent_run_id": orig_run.run_id,
            "new_run_id": new_run.run_id,
            "attempt": new_run.attempt,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    scheduler_engine.dispatcher.dispatch(new_run.run_id)
    return serialize_run(new_run)


async def get_run_logs(
    db: AsyncSession,
    *,
    run_id: str,
    user: Admin,
    after_seq: int = 0,
    limit: int = 200,
) -> dict[str, Any]:
    """按递增序号增量拉取指定执行实例的分段日志。"""
    run = await _load_run_with_permission(db, run_id=run_id, user=user, min_role=ProjectRole.VIEWER)
    safe_limit = max(1, min(limit, 500))
    stmt = (
        select(JobRunLog)
        .where(
            JobRunLog.run_id == run_id,
            JobRunLog.is_deleted == 0,
            JobRunLog.seq > after_seq,
        )
        .order_by(JobRunLog.seq.asc())
        .limit(safe_limit)
    )
    logs = (await db.execute(stmt)).scalars().all()
    items = [log.to_dict(include={"seq", "stream", "content", "logged_at"}) for log in logs]
    next_seq = logs[-1].seq if logs else after_seq
    return {
        "run_id": run.run_id,
        "run_status": run.run_status,
        "is_terminal": run.run_status in TERMINAL_RUN_STATUSES,
        "next_seq": next_seq,
        "items": items,
    }
