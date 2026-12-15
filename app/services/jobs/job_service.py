# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:02:00
# @Author  : yangyuexiong
# @File    : job_service.py

"""定时任务管理、启停、乐观锁更新、手动触发与调度预览服务。"""

import time
from typing import Any

import shortuuid
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.custom_exception import CustomException
from app.core.enums import ConcurrencyPolicy, ProjectRole, RunStatus, TriggerSource, TriggerType
from app.core.security import check_project_permission, get_accessible_project_ids
from app.executors.registry import validate_executor_config
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.runs.job_run import JobRun
from app.models.system.admin import Admin
from app.scheduler.engine import ACTIVE_RUN_STATUSES, scheduler_engine
from app.scheduler.trigger import compute_next_fire_time, preview_fire_times, validate_and_build_trigger
from app.schemas.jobs.job import JobCreateIn, JobQuery, JobTriggerIn, JobUpdateIn, SchedulePreviewIn
from app.schemas.pagination import page_size, query_result
from app.services.system.audit_service import record_audit_log
from app.utils.sanitize import mask_sensitive_data


def serialize_job(job: Job) -> dict[str, Any]:
    """序列化任务定义，对执行器配置中的敏感字段做自动脱敏。"""
    data = job.to_dict(
        include={
            "id",
            "project_id",
            "job_key",
            "name",
            "description",
            "tags",
            "enabled",
            "trigger_type",
            "trigger_config",
            "timezone",
            "executor_type",
            "executor_config",
            "concurrency_policy",
            "misfire_policy",
            "timeout_seconds",
            "max_retries",
            "retry_interval_seconds",
            "retry_backoff",
            "next_run_time",
            "last_run_time",
            "last_run_status",
            "version",
            "creator",
            "modifier",
            "create_time",
            "update_time",
        },
    )
    data["executor_config"] = mask_sensitive_data(data.get("executor_config") or {})
    return data


async def _load_job_with_permission(
    db: AsyncSession,
    *,
    job_id: int,
    user: Admin,
    min_role: ProjectRole,
) -> Job:
    """加载未删除任务并校验当前用户对该任务所属项目的权限。"""
    job = (await db.execute(select(Job).where(Job.id == job_id, Job.is_deleted == 0))).scalars().first()
    if not job:
        raise CustomException(status_code=404, custom_code=10002, detail=f"任务 {job_id} 不存在")
    await check_project_permission(db, user, job.project_id, min_role)
    return job


def _compute_initial_next_run(
    trigger_type: str,
    trigger_config: dict[str, Any],
    timezone_name: str,
    enabled: bool,
) -> Any:
    """根据启停状态和触发器配置计算下次计划执行时间。"""
    validate_and_build_trigger(trigger_type, trigger_config, timezone_name)
    if not enabled or trigger_type == TriggerType.manual.value:
        return None
    next_run = compute_next_fire_time(trigger_type, trigger_config, timezone_name)
    if trigger_type == TriggerType.date.value and next_run is None:
        raise CustomException(status_code=400, custom_code=10006, detail="一次性定时任务启用时，run_at 必须晚于当前时间")
    return next_run


async def list_jobs(db: AsyncSession, *, query: JobQuery, user: Admin) -> dict[str, Any]:
    """按权限与筛选条件分页查询任务目录。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if query.project_id is not None:
        await check_project_permission(db, user, query.project_id, ProjectRole.VIEWER)
    elif accessible_ids is not None and not accessible_ids:
        return query_result(records=[], now_page=query.page, total=0)

    conditions = [Job.is_deleted == 0]
    if query.project_id is not None:
        conditions.append(Job.project_id == query.project_id)
    elif accessible_ids is not None:
        conditions.append(Job.project_id.in_(accessible_ids))

    if query.keyword:
        pattern = f"%{query.keyword.strip()}%"
        conditions.append(or_(Job.job_key.ilike(pattern), Job.name.ilike(pattern)))
    if query.enabled is not None:
        conditions.append(Job.enabled.is_(query.enabled))
    if query.trigger_type is not None:
        conditions.append(Job.trigger_type == query.trigger_type.value)
    if query.executor_type is not None:
        conditions.append(Job.executor_type == query.executor_type.value)

    stmt = select(Job).where(*conditions).order_by(Job.id.desc())
    if query.tag:
        # 兼容 SQLite 与 MySQL JSON 标签精确筛选，避免方言差异。
        all_rows = (await db.execute(stmt)).scalars().all()
        target_tag = query.tag.strip()
        filtered = [row for row in all_rows if isinstance(row.tags, list) and target_tag in row.tags]
        total = len(filtered)
        offset, limit = page_size(query.page, query.size)
        page_rows = filtered[offset : offset + limit]
        return query_result(records=[serialize_job(row) for row in page_rows], now_page=query.page, total=total)

    total = int((await db.execute(select(func.count(Job.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    rows = (await db.execute(stmt.offset(offset).limit(limit))).scalars().all()
    return query_result(records=[serialize_job(row) for row in rows], now_page=query.page, total=total)


async def create_job(
    db: AsyncSession,
    *,
    payload: JobCreateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """校验触发器与执行器配置后创建定时任务，写入首次触发时间并唤醒调度器。"""
    await check_project_permission(db, operator, payload.project_id, ProjectRole.MAINTAINER)
    validate_executor_config(payload.executor_type, payload.executor_config)
    next_run_time = _compute_initial_next_run(
        payload.trigger_type.value,
        payload.trigger_config,
        payload.timezone,
        payload.enabled,
    )

    dup_stmt = select(Job).where(
        Job.project_id == payload.project_id,
        Job.job_key == payload.job_key.strip(),
        Job.is_deleted == 0,
    )
    if (await db.execute(dup_stmt)).scalars().first():
        raise CustomException(status_code=409, custom_code=10003, detail=f"项目内已存在任务标识 {payload.job_key}")

    job = Job(
        project_id=payload.project_id,
        job_key=payload.job_key.strip(),
        name=payload.name.strip(),
        description=payload.description,
        tags=[tag.strip() for tag in payload.tags if tag.strip()],
        enabled=payload.enabled,
        trigger_type=payload.trigger_type.value,
        trigger_config=payload.trigger_config,
        timezone=payload.timezone.strip(),
        executor_type=payload.executor_type.value,
        executor_config=payload.executor_config,
        concurrency_policy=payload.concurrency_policy.value,
        misfire_policy=payload.misfire_policy.value,
        timeout_seconds=payload.timeout_seconds,
        max_retries=payload.max_retries,
        retry_interval_seconds=payload.retry_interval_seconds,
        retry_backoff=payload.retry_backoff.value,
        next_run_time=next_run_time,
        version=1,
        creator=operator.username,
        creator_id=operator.id,
        modifier=operator.username,
        modifier_id=operator.id,
        remark=payload.remark,
    )
    db.add(job)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise CustomException(status_code=409, custom_code=10003, detail=f"任务标识 {payload.job_key} 冲突") from exc

    await record_audit_log(
        db,
        action="job.create",
        resource_type="job",
        resource_id=job.id,
        project_id=job.project_id,
        summary=f"创建定时任务 {job.job_key} ({job.name})",
        operator=operator,
        detail={
            "job_key": job.job_key,
            "trigger_type": job.trigger_type,
            "executor_type": job.executor_type,
            "enabled": job.enabled,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    if job.enabled and job.next_run_time is not None:
        await scheduler_engine.notify_wakeup()
    return serialize_job(job)


async def get_job_detail(db: AsyncSession, *, job_id: int, user: Admin) -> dict[str, Any]:
    """校验读取权限后返回单个任务详情。"""
    job = await _load_job_with_permission(db, job_id=job_id, user=user, min_role=ProjectRole.VIEWER)
    return serialize_job(job)


async def update_job(
    db: AsyncSession,
    *,
    job_id: int,
    payload: JobUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """基于乐观锁版本号更新定时任务配置，并重新计算下次执行时间。"""
    job = await _load_job_with_permission(db, job_id=job_id, user=operator, min_role=ProjectRole.MAINTAINER)
    if payload.version != job.version:
        raise CustomException(
            status_code=409,
            custom_code=10008,
            detail="任务配置已被其他操作更新，请刷新获取最新版本后重试",
            data={
                "current_version": job.version,
                "submitted_version": payload.version,
            },
        )

    updates = payload.model_dump(exclude_unset=True)
    updates.pop("version", None)

    new_trigger_type = updates["trigger_type"].value if "trigger_type" in updates and updates["trigger_type"] is not None else job.trigger_type
    new_trigger_config = updates["trigger_config"] if "trigger_config" in updates and updates["trigger_config"] is not None else job.trigger_config
    new_timezone = updates["timezone"].strip() if "timezone" in updates and updates["timezone"] is not None else job.timezone
    new_enabled = updates["enabled"] if "enabled" in updates and updates["enabled"] is not None else job.enabled
    new_executor_type = updates["executor_type"].value if "executor_type" in updates and updates["executor_type"] is not None else job.executor_type
    new_executor_config = updates["executor_config"] if "executor_config" in updates and updates["executor_config"] is not None else job.executor_config

    validate_executor_config(new_executor_type, new_executor_config)
    schedule_changed = any(key in updates for key in ("trigger_type", "trigger_config", "timezone", "enabled"))
    if schedule_changed:
        job.next_run_time = _compute_initial_next_run(new_trigger_type, new_trigger_config, new_timezone, new_enabled)

    if "name" in updates and updates["name"]:
        job.name = updates["name"].strip()
    if "description" in updates:
        job.description = updates["description"]
    if "tags" in updates and updates["tags"] is not None:
        job.tags = [tag.strip() for tag in updates["tags"] if tag.strip()]
    job.enabled = new_enabled
    job.trigger_type = new_trigger_type
    job.trigger_config = new_trigger_config
    job.timezone = new_timezone
    job.executor_type = new_executor_type
    job.executor_config = new_executor_config
    if "concurrency_policy" in updates and updates["concurrency_policy"] is not None:
        job.concurrency_policy = updates["concurrency_policy"].value
    if "misfire_policy" in updates and updates["misfire_policy"] is not None:
        job.misfire_policy = updates["misfire_policy"].value
    if "timeout_seconds" in updates and updates["timeout_seconds"] is not None:
        job.timeout_seconds = updates["timeout_seconds"]
    if "max_retries" in updates and updates["max_retries"] is not None:
        job.max_retries = updates["max_retries"]
    if "retry_interval_seconds" in updates and updates["retry_interval_seconds"] is not None:
        job.retry_interval_seconds = updates["retry_interval_seconds"]
    if "retry_backoff" in updates and updates["retry_backoff"] is not None:
        job.retry_backoff = updates["retry_backoff"].value
    if "remark" in updates:
        job.remark = updates["remark"]

    job.version += 1
    job.modifier = operator.username
    job.modifier_id = operator.id

    await record_audit_log(
        db,
        action="job.update",
        resource_type="job",
        resource_id=job.id,
        project_id=job.project_id,
        summary=f"更新定时任务 {job.job_key} (v{job.version})",
        operator=operator,
        detail=updates,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    if job.enabled and job.next_run_time is not None:
        await scheduler_engine.notify_wakeup()
    return serialize_job(job)


async def set_job_enabled(
    db: AsyncSession,
    *,
    job_id: int,
    enabled: bool,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """启用或停用任务自动调度，并同步刷新 next_run_time 与版本号。"""
    job = await _load_job_with_permission(db, job_id=job_id, user=operator, min_role=ProjectRole.OPERATOR)
    job.enabled = enabled
    job.next_run_time = _compute_initial_next_run(job.trigger_type, job.trigger_config, job.timezone, enabled)
    job.version += 1
    job.modifier = operator.username
    job.modifier_id = operator.id

    action = "job.enable" if enabled else "job.disable"
    await record_audit_log(
        db,
        action=action,
        resource_type="job",
        resource_id=job.id,
        project_id=job.project_id,
        summary=f"{'启用' if enabled else '停用'}定时任务 {job.job_key}",
        operator=operator,
        detail={
            "enabled": enabled,
            "version": job.version,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    if enabled and job.next_run_time is not None:
        await scheduler_engine.notify_wakeup()
    return serialize_job(job)


async def delete_job(
    db: AsyncSession,
    *,
    job_id: int,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """逻辑删除任务并立即停用其后续调度。"""
    job = await _load_job_with_permission(db, job_id=job_id, user=operator, min_role=ProjectRole.MAINTAINER)
    deleted_ts = int(time.time())
    job.enabled = False
    job.next_run_time = None
    job.is_deleted = deleted_ts
    job.version += 1
    job.modifier = operator.username
    job.modifier_id = operator.id

    await record_audit_log(
        db,
        action="job.delete",
        resource_type="job",
        resource_id=job.id,
        project_id=job.project_id,
        summary=f"删除定时任务 {job.job_key}",
        operator=operator,
        detail={
            "job_key": job.job_key,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()


async def trigger_job_manually(
    db: AsyncSession,
    *,
    job_id: int,
    payload: JobTriggerIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """手动触发任务生成一次执行实例并立即派发到本地异步执行池。"""
    job = await _load_job_with_permission(db, job_id=job_id, user=operator, min_role=ProjectRole.OPERATOR)

    effective_config = dict(job.executor_config)
    if payload.executor_config_override:
        effective_config.update(payload.executor_config_override)
        validate_executor_config(job.executor_type, effective_config)

    if not payload.ignore_concurrency and job.concurrency_policy == ConcurrencyPolicy.FORBID.value:
        active_stmt = select(func.count(JobRun.id)).where(
            JobRun.job_id == job.id,
            JobRun.is_deleted == 0,
            JobRun.run_status.in_(ACTIVE_RUN_STATUSES),
        )
        active_count = int((await db.execute(active_stmt)).scalar() or 0)
        if active_count > 0:
            raise CustomException(
                status_code=409,
                custom_code=10005,
                detail="该任务存在运行中实例且并发策略为 forbid；如需强制触发请设置 ignore_concurrency=true",
            )

    now = shanghai_now(naive=True)
    run = JobRun(
        run_id=shortuuid.uuid(),
        project_id=job.project_id,
        job_id=job.id,
        job_key_snapshot=job.job_key,
        job_name_snapshot=job.name,
        job_version=job.version,
        schedule_key=None,
        trigger_source=TriggerSource.MANUAL.value,
        executor_type=job.executor_type,
        executor_config_snapshot=mask_sensitive_data(effective_config),
        run_status=RunStatus.QUEUED.value,
        attempt=1,
        max_retries=job.max_retries,
        scheduled_time=now,
        triggered_by=operator.username,
        request_id=request_id,
    )
    db.add(run)
    await record_audit_log(
        db,
        action="job.trigger",
        resource_type="job",
        resource_id=job.id,
        project_id=job.project_id,
        summary=f"手动触发任务 {job.job_key} -> run_id={run.run_id}",
        operator=operator,
        detail={
            "run_id": run.run_id,
            "ignore_concurrency": payload.ignore_concurrency,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()

    scheduler_engine.dispatcher.dispatch(run.run_id, executor_config_override=payload.executor_config_override)
    return run.to_dict(
        include={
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
        },
    )


def preview_job_schedule(payload: SchedulePreviewIn) -> dict[str, Any]:
    """校验触发器参数并预览未来 N 次计划触发时间。"""
    fire_times = preview_fire_times(
        payload.trigger_type,
        payload.trigger_config,
        payload.timezone,
        count=payload.count,
    )
    return {
        "timezone": payload.timezone,
        "fire_times": [dt.strftime("%Y-%m-%d %H:%M:%S") for dt in fire_times],
    }
