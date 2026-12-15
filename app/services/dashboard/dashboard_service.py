# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : dashboard_service.py

"""调度总览核心运行指标聚合服务。"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import NodeHealthStatus, ProjectRole, RunStatus
from app.core.security import check_project_permission, get_accessible_project_ids
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.projects.project import Project
from app.models.runs.job_run import JobRun
from app.models.system.admin import Admin
from app.services.jobs.job_service import serialize_job
from app.services.runs.run_service import serialize_run
from app.services.system.node_service import list_cluster_nodes


async def get_dashboard_summary(
    db: AsyncSession,
    *,
    user: Admin,
    project_id: int | None = None,
) -> dict[str, Any]:
    """聚合当前用户权限范围内的任务数、今日执行成功率、近期异常与节点健康摘要。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if project_id is not None:
        await check_project_permission(db, user, project_id, ProjectRole.VIEWER)

    project_conditions = [Project.is_deleted == 0]
    job_conditions = [Job.is_deleted == 0]
    run_conditions = [JobRun.is_deleted == 0]

    if project_id is not None:
        project_conditions.append(Project.id == project_id)
        job_conditions.append(Job.project_id == project_id)
        run_conditions.append(JobRun.project_id == project_id)
    elif accessible_ids is not None:
        if not accessible_ids:
            nodes = await list_cluster_nodes(db)
            return _build_empty_summary(nodes)
        project_conditions.append(Project.id.in_(accessible_ids))
        job_conditions.append(Job.project_id.in_(accessible_ids))
        run_conditions.append(JobRun.project_id.in_(accessible_ids))

    project_count = int((await db.execute(select(func.count(Project.id)).where(*project_conditions))).scalar() or 0)
    job_total = int((await db.execute(select(func.count(Job.id)).where(*job_conditions))).scalar() or 0)
    job_enabled = int((await db.execute(select(func.count(Job.id)).where(*job_conditions, Job.enabled.is_(True)))).scalar() or 0)
    job_disabled = max(job_total - job_enabled, 0)

    now = shanghai_now(naive=True)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    status_rows = (
        await db.execute(
            select(JobRun.run_status, func.count(JobRun.id))
            .where(*run_conditions, JobRun.create_time >= today_start)
            .group_by(JobRun.run_status),
        )
    ).all()
    today_counts = {str(status): int(cnt) for status, cnt in status_rows}
    today_runs_total = sum(today_counts.values())
    today_succeeded = today_counts.get(RunStatus.SUCCEEDED.value, 0)
    today_failed = today_counts.get(RunStatus.FAILED.value, 0)
    today_timed_out = today_counts.get(RunStatus.TIMED_OUT.value, 0)

    active_running = int(
        (
            await db.execute(
                select(func.count(JobRun.id)).where(
                    *run_conditions,
                    JobRun.run_status.in_((RunStatus.QUEUED.value, RunStatus.RUNNING.value)),
                ),
            )
        ).scalar()
        or 0,
    )

    finished_eval = today_succeeded + today_failed + today_timed_out
    today_success_rate = round((today_succeeded / finished_eval) * 100, 2) if finished_eval > 0 else None

    failures_stmt = (
        select(JobRun)
        .where(*run_conditions, JobRun.run_status.in_((RunStatus.FAILED.value, RunStatus.TIMED_OUT.value)))
        .order_by(JobRun.id.desc())
        .limit(10)
    )
    recent_failures = [serialize_run(row) for row in (await db.execute(failures_stmt)).scalars().all()]

    upcoming_stmt = (
        select(Job)
        .where(*job_conditions, Job.enabled.is_(True), Job.next_run_time.is_not(None))
        .order_by(Job.next_run_time.asc())
        .limit(8)
    )
    upcoming_jobs = [serialize_job(row) for row in (await db.execute(upcoming_stmt)).scalars().all()]

    nodes = await list_cluster_nodes(db)
    return {
        "project_count": project_count,
        "job_total": job_total,
        "job_enabled": job_enabled,
        "job_disabled": job_disabled,
        "today_runs_total": today_runs_total,
        "today_succeeded": today_succeeded,
        "today_failed": today_failed,
        "today_timed_out": today_timed_out,
        "today_running": active_running,
        "today_success_rate": today_success_rate,
        "recent_failures": recent_failures,
        "upcoming_jobs": upcoming_jobs,
        "node_summary": _summarize_nodes(nodes),
    }


def _summarize_nodes(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """统计在线、亚健康、离线节点数并提取主节点标识。"""
    online = sum(1 for item in nodes if item.get("health_status") == NodeHealthStatus.ONLINE.value)
    degraded = sum(1 for item in nodes if item.get("health_status") == NodeHealthStatus.DEGRADED.value)
    offline = sum(1 for item in nodes if item.get("health_status") == NodeHealthStatus.OFFLINE.value)
    leader = next((item.get("node_id") for item in nodes if item.get("is_leader")), None)
    return {
        "online": online,
        "degraded": degraded,
        "offline": offline,
        "leader_node_id": leader,
    }


def _build_empty_summary(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """为无可见项目的普通成员构造安全的空统计结构。"""
    return {
        "project_count": 0,
        "job_total": 0,
        "job_enabled": 0,
        "job_disabled": 0,
        "today_runs_total": 0,
        "today_succeeded": 0,
        "today_failed": 0,
        "today_timed_out": 0,
        "today_running": 0,
        "today_success_rate": None,
        "recent_failures": [],
        "upcoming_jobs": [],
        "node_summary": _summarize_nodes(nodes),
    }
