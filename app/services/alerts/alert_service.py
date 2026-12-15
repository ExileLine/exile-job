# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : alert_service.py

"""告警渠道管理、规则管理、冷却防风暴评估与投递历史服务。"""

import asyncio
import json
import time
from datetime import timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
from loguru import logger
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.custom_exception import CustomException
from app.core.enums import AlertDeliveryStatus, AlertEventType, ProjectRole, RunStatus, SystemRole
from app.core.security import check_project_permission, get_accessible_project_ids
from app.db import session as db_session
from app.models.alerts.alert_channel import AlertChannel
from app.models.alerts.alert_delivery import AlertDelivery
from app.models.alerts.alert_rule import AlertRule
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.runs.job_run import JobRun
from app.models.system.admin import Admin
from app.schemas.alerts.alert import (
    AlertChannelCreateIn,
    AlertChannelQuery,
    AlertChannelUpdateIn,
    AlertDeliveryQuery,
    AlertRuleCreateIn,
    AlertRuleQuery,
    AlertRuleUpdateIn,
)
from app.schemas.pagination import page_size, query_result
from app.services.alerts.notifier import send_alert_notification
from app.services.system.audit_service import record_audit_log

FAILURE_RUN_STATUSES = {RunStatus.FAILED.value, RunStatus.TIMED_OUT.value}
TERMINAL_EVAL_STATUSES = {
    RunStatus.SUCCEEDED.value,
    RunStatus.FAILED.value,
    RunStatus.TIMED_OUT.value,
    RunStatus.SKIPPED.value,
}


def _validate_and_preview_channel_config(config: dict[str, Any]) -> dict[str, Any]:
    """校验渠道连接配置并生成脱敏预览字典。"""
    if not isinstance(config, dict):
        raise CustomException(status_code=400, custom_code=10006, detail="渠道 config 必须为对象")
    url = str(config.get("url", "")).strip()
    parsed = urlparse(url)
    if not url or parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise CustomException(status_code=400, custom_code=10006, detail="告警渠道必须提供合法的 http/https webhook url")
    masked_url = f"{parsed.scheme}://{parsed.netloc}/***"
    return {
        "url": masked_url,
        "has_secret": bool(config.get("secret")),
        "header_count": len(config["headers"]) if isinstance(config.get("headers"), dict) else 0,
    }


def _serialize_channel(channel: AlertChannel) -> dict[str, Any]:
    """序列化脱敏后的告警渠道。"""
    return channel.to_dict(
        include={
            "id",
            "project_id",
            "name",
            "channel_type",
            "config_preview",
            "enabled",
            "creator",
            "create_time",
            "update_time",
        },
    )


def _serialize_rule(rule: AlertRule) -> dict[str, Any]:
    """序列化告警规则。"""
    return rule.to_dict(
        include={
            "id",
            "project_id",
            "job_id",
            "name",
            "events",
            "consecutive_failures",
            "cooldown_seconds",
            "channel_ids",
            "enabled",
            "last_triggered_at",
            "creator",
            "create_time",
            "update_time",
        },
    )


def _serialize_delivery(delivery: AlertDelivery) -> dict[str, Any]:
    """序列化告警投递历史记录。"""
    return delivery.to_dict(
        include={
            "id",
            "project_id",
            "rule_id",
            "channel_id",
            "job_id",
            "run_id",
            "event_type",
            "delivery_status",
            "request_summary",
            "response_summary",
            "error_message",
            "sent_at",
        },
    )


async def _check_channel_access(db: AsyncSession, user: Admin, channel: AlertChannel, *, write: bool) -> None:
    """校验用户对全局或项目告警渠道的读写权限。"""
    if channel.project_id is None:
        if write and user.role != SystemRole.SUPER_ADMIN.value:
            raise CustomException(status_code=403, custom_code=403, detail="仅系统管理员可修改全局告警渠道")
        return
    min_role = ProjectRole.MAINTAINER if write else ProjectRole.VIEWER
    await check_project_permission(db, user, channel.project_id, min_role)


async def list_alert_channels(db: AsyncSession, *, query: AlertChannelQuery, user: Admin) -> dict[str, Any]:
    """按权限与条件分页查询告警渠道（包含全局渠道）。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if query.project_id is not None:
        await check_project_permission(db, user, query.project_id, ProjectRole.VIEWER)

    conditions = [AlertChannel.is_deleted == 0]
    if query.project_id is not None:
        conditions.append(or_(AlertChannel.project_id == query.project_id, AlertChannel.project_id.is_(None)))
    elif accessible_ids is not None:
        if accessible_ids:
            conditions.append(or_(AlertChannel.project_id.in_(accessible_ids), AlertChannel.project_id.is_(None)))
        else:
            conditions.append(AlertChannel.project_id.is_(None))
    if query.channel_type is not None:
        conditions.append(AlertChannel.channel_type == query.channel_type.value)
    if query.enabled is not None:
        conditions.append(AlertChannel.enabled.is_(query.enabled))

    total = int((await db.execute(select(func.count(AlertChannel.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(AlertChannel).where(*conditions).order_by(AlertChannel.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return query_result(records=[_serialize_channel(row) for row in rows], now_page=query.page, total=total)


async def create_alert_channel(
    db: AsyncSession,
    *,
    payload: AlertChannelCreateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """创建并加密存储告警通知渠道。"""
    if payload.project_id is None:
        if operator.role != SystemRole.SUPER_ADMIN.value:
            raise CustomException(status_code=403, custom_code=403, detail="仅系统管理员可创建全局告警渠道")
    else:
        await check_project_permission(db, operator, payload.project_id, ProjectRole.MAINTAINER)

    preview = _validate_and_preview_channel_config(payload.config)
    channel = AlertChannel(
        project_id=payload.project_id,
        name=payload.name.strip(),
        channel_type=payload.channel_type.value,
        config_encrypted=encrypt_secret(json.dumps(payload.config, ensure_ascii=False)),
        config_preview=preview,
        enabled=payload.enabled,
        creator=operator.username,
        creator_id=operator.id,
        modifier=operator.username,
        modifier_id=operator.id,
        remark=payload.remark,
    )
    db.add(channel)
    await db.flush()
    await record_audit_log(
        db,
        action="alert_channel.create",
        resource_type="alert_channel",
        resource_id=channel.id,
        project_id=channel.project_id,
        summary=f"创建告警渠道 {channel.name} ({channel.channel_type})",
        operator=operator,
        detail={
            "channel_type": channel.channel_type,
            "config_preview": preview,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return _serialize_channel(channel)


async def update_alert_channel(
    db: AsyncSession,
    *,
    channel_id: int,
    payload: AlertChannelUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """更新告警通知渠道配置。"""
    channel = (await db.execute(select(AlertChannel).where(AlertChannel.id == channel_id, AlertChannel.is_deleted == 0))).scalars().first()
    if not channel:
        raise CustomException(status_code=404, custom_code=10002, detail=f"告警渠道 {channel_id} 不存在")
    await _check_channel_access(db, operator, channel, write=True)

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"]:
        channel.name = updates["name"].strip()
    if "channel_type" in updates and updates["channel_type"] is not None:
        channel.channel_type = updates["channel_type"].value if hasattr(updates["channel_type"], "value") else str(updates["channel_type"])
    if "config" in updates and updates["config"] is not None:
        preview = _validate_and_preview_channel_config(updates["config"])
        channel.config_encrypted = encrypt_secret(json.dumps(updates["config"], ensure_ascii=False))
        channel.config_preview = preview
    if "enabled" in updates and updates["enabled"] is not None:
        channel.enabled = updates["enabled"]
    if "remark" in updates:
        channel.remark = updates["remark"]

    channel.modifier = operator.username
    channel.modifier_id = operator.id
    await record_audit_log(
        db,
        action="alert_channel.update",
        resource_type="alert_channel",
        resource_id=channel.id,
        project_id=channel.project_id,
        summary=f"更新告警渠道 {channel.name}",
        operator=operator,
        detail={
            "name": channel.name,
            "enabled": channel.enabled,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return _serialize_channel(channel)


async def delete_alert_channel(
    db: AsyncSession,
    *,
    channel_id: int,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """删除告警渠道前检查是否仍被活跃告警规则引用。"""
    channel = (await db.execute(select(AlertChannel).where(AlertChannel.id == channel_id, AlertChannel.is_deleted == 0))).scalars().first()
    if not channel:
        raise CustomException(status_code=404, custom_code=10002, detail=f"告警渠道 {channel_id} 不存在")
    await _check_channel_access(db, operator, channel, write=True)

    rules = (await db.execute(select(AlertRule).where(AlertRule.is_deleted == 0))).scalars().all()
    bound_rules = [rule.name for rule in rules if isinstance(rule.channel_ids, list) and channel.id in rule.channel_ids]
    if bound_rules:
        raise CustomException(
            status_code=400,
            custom_code=10005,
            detail=f"告警渠道正被 {len(bound_rules)} 条告警规则引用，请先解绑后再删除",
        )

    channel.is_deleted = int(time.time())
    channel.enabled = False
    channel.modifier = operator.username
    channel.modifier_id = operator.id
    await record_audit_log(
        db,
        action="alert_channel.delete",
        resource_type="alert_channel",
        resource_id=channel.id,
        project_id=channel.project_id,
        summary=f"删除告警渠道 {channel.name}",
        operator=operator,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()


async def test_alert_channel(
    db: AsyncSession,
    *,
    channel_id: int,
    operator: Admin,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """向指定告警渠道发送诊断测试消息并将投递回执持久化。"""
    channel = (await db.execute(select(AlertChannel).where(AlertChannel.id == channel_id, AlertChannel.is_deleted == 0))).scalars().first()
    if not channel:
        raise CustomException(status_code=404, custom_code=10002, detail=f"告警渠道 {channel_id} 不存在")
    await _check_channel_access(db, operator, channel, write=False)

    config = json.loads(decrypt_secret(channel.config_encrypted))
    now = shanghai_now(naive=True)
    title = "[exile-job 告警渠道测试]"
    message = f"渠道名称: {channel.name}\n触发操作人: {operator.username}\n发送时间: {now.strftime('%Y-%m-%d %H:%M:%S')}"
    notify_result = await send_alert_notification(
        channel.channel_type,
        config,
        title=title,
        message=message,
        payload={
            "event_type": "channel_test",
            "channel_id": channel.id,
            "channel_name": channel.name,
            "operator": operator.username,
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        },
        transport=transport,
    )

    delivery = AlertDelivery(
        project_id=channel.project_id,
        rule_id=None,
        channel_id=channel.id,
        job_id=None,
        run_id=None,
        event_type="channel_test",
        delivery_status=AlertDeliveryStatus.SENT.value if notify_result.succeeded else AlertDeliveryStatus.FAILED.value,
        request_summary=f"{title} {channel.name}"[:500],
        response_summary=notify_result.response_summary[:1000] if notify_result.response_summary else None,
        error_message=notify_result.error_message,
        sent_at=now,
    )
    db.add(delivery)
    await db.commit()
    return _serialize_delivery(delivery)


async def _validate_rule_bindings(db: AsyncSession, *, project_id: int, job_id: int | None, channel_ids: list[int]) -> None:
    """校验告警规则绑定的任务和通知渠道均存在且归属合法。"""
    if job_id is not None:
        job = (await db.execute(select(Job).where(Job.id == job_id, Job.project_id == project_id, Job.is_deleted == 0))).scalars().first()
        if not job:
            raise CustomException(status_code=404, custom_code=10002, detail=f"项目内任务 {job_id} 不存在")

    unique_ids = list(dict.fromkeys(channel_ids))
    channels_stmt = select(AlertChannel).where(
        AlertChannel.id.in_(unique_ids),
        AlertChannel.is_deleted == 0,
        or_(AlertChannel.project_id == project_id, AlertChannel.project_id.is_(None)),
    )
    found = (await db.execute(channels_stmt)).scalars().all()
    if len(found) != len(unique_ids):
        raise CustomException(status_code=400, custom_code=10006, detail="包含不存在或不属于当前项目的告警渠道 ID")


async def list_alert_rules(db: AsyncSession, *, query: AlertRuleQuery, user: Admin) -> dict[str, Any]:
    """按权限与条件分页查询告警规则列表。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if query.project_id is not None:
        await check_project_permission(db, user, query.project_id, ProjectRole.VIEWER)
    elif accessible_ids is not None and not accessible_ids:
        return query_result(records=[], now_page=query.page, total=0)

    conditions = [AlertRule.is_deleted == 0]
    if query.project_id is not None:
        conditions.append(AlertRule.project_id == query.project_id)
    elif accessible_ids is not None:
        conditions.append(AlertRule.project_id.in_(accessible_ids))
    if query.job_id is not None:
        conditions.append(AlertRule.job_id == query.job_id)
    if query.enabled is not None:
        conditions.append(AlertRule.enabled.is_(query.enabled))

    total = int((await db.execute(select(func.count(AlertRule.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(AlertRule).where(*conditions).order_by(AlertRule.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return query_result(records=[_serialize_rule(row) for row in rows], now_page=query.page, total=total)


async def create_alert_rule(
    db: AsyncSession,
    *,
    payload: AlertRuleCreateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """创建项目或任务级告警触发规则。"""
    await check_project_permission(db, operator, payload.project_id, ProjectRole.MAINTAINER)
    await _validate_rule_bindings(db, project_id=payload.project_id, job_id=payload.job_id, channel_ids=payload.channel_ids)

    rule = AlertRule(
        project_id=payload.project_id,
        job_id=payload.job_id,
        name=payload.name.strip(),
        events=[event.value for event in dict.fromkeys(payload.events)],
        consecutive_failures=payload.consecutive_failures,
        cooldown_seconds=payload.cooldown_seconds,
        channel_ids=list(dict.fromkeys(payload.channel_ids)),
        enabled=payload.enabled,
        creator=operator.username,
        creator_id=operator.id,
        modifier=operator.username,
        modifier_id=operator.id,
        remark=payload.remark,
    )
    db.add(rule)
    await db.flush()
    await record_audit_log(
        db,
        action="alert_rule.create",
        resource_type="alert_rule",
        resource_id=rule.id,
        project_id=rule.project_id,
        summary=f"创建告警规则 {rule.name}",
        operator=operator,
        detail={
            "events": rule.events,
            "channel_ids": rule.channel_ids,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return _serialize_rule(rule)


async def update_alert_rule(
    db: AsyncSession,
    *,
    rule_id: int,
    payload: AlertRuleUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """更新告警规则配置。"""
    rule = (await db.execute(select(AlertRule).where(AlertRule.id == rule_id, AlertRule.is_deleted == 0))).scalars().first()
    if not rule:
        raise CustomException(status_code=404, custom_code=10002, detail=f"告警规则 {rule_id} 不存在")
    await check_project_permission(db, operator, rule.project_id, ProjectRole.MAINTAINER)

    updates = payload.model_dump(exclude_unset=True)
    next_job_id = updates.get("job_id", rule.job_id)
    next_channels = updates.get("channel_ids", rule.channel_ids)
    await _validate_rule_bindings(db, project_id=rule.project_id, job_id=next_job_id, channel_ids=next_channels)

    if "job_id" in updates:
        rule.job_id = updates["job_id"]
    if "name" in updates and updates["name"]:
        rule.name = updates["name"].strip()
    if "events" in updates and updates["events"]:
        rule.events = [e.value if hasattr(e, "value") else str(e) for e in dict.fromkeys(updates["events"])]
    if "consecutive_failures" in updates and updates["consecutive_failures"] is not None:
        rule.consecutive_failures = updates["consecutive_failures"]
    if "cooldown_seconds" in updates and updates["cooldown_seconds"] is not None:
        rule.cooldown_seconds = updates["cooldown_seconds"]
    if "channel_ids" in updates and updates["channel_ids"]:
        rule.channel_ids = list(dict.fromkeys(updates["channel_ids"]))
    if "enabled" in updates and updates["enabled"] is not None:
        rule.enabled = updates["enabled"]
    if "remark" in updates:
        rule.remark = updates["remark"]

    rule.modifier = operator.username
    rule.modifier_id = operator.id
    await record_audit_log(
        db,
        action="alert_rule.update",
        resource_type="alert_rule",
        resource_id=rule.id,
        project_id=rule.project_id,
        summary=f"更新告警规则 {rule.name}",
        operator=operator,
        detail=updates,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return _serialize_rule(rule)


async def delete_alert_rule(
    db: AsyncSession,
    *,
    rule_id: int,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """逻辑删除告警规则。"""
    rule = (await db.execute(select(AlertRule).where(AlertRule.id == rule_id, AlertRule.is_deleted == 0))).scalars().first()
    if not rule:
        raise CustomException(status_code=404, custom_code=10002, detail=f"告警规则 {rule_id} 不存在")
    await check_project_permission(db, operator, rule.project_id, ProjectRole.MAINTAINER)

    rule.is_deleted = int(time.time())
    rule.enabled = False
    rule.modifier = operator.username
    rule.modifier_id = operator.id
    await record_audit_log(
        db,
        action="alert_rule.delete",
        resource_type="alert_rule",
        resource_id=rule.id,
        project_id=rule.project_id,
        summary=f"删除告警规则 {rule.name}",
        operator=operator,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()


async def list_alert_deliveries(db: AsyncSession, *, query: AlertDeliveryQuery, user: Admin) -> dict[str, Any]:
    """按权限与条件分页查询告警投递历史。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if query.project_id is not None:
        await check_project_permission(db, user, query.project_id, ProjectRole.VIEWER)

    conditions = [AlertDelivery.is_deleted == 0]
    if query.project_id is not None:
        conditions.append(AlertDelivery.project_id == query.project_id)
    elif accessible_ids is not None:
        if accessible_ids:
            conditions.append(AlertDelivery.project_id.in_(accessible_ids))
        else:
            return query_result(records=[], now_page=query.page, total=0)

    if query.rule_id is not None:
        conditions.append(AlertDelivery.rule_id == query.rule_id)
    if query.channel_id is not None:
        conditions.append(AlertDelivery.channel_id == query.channel_id)
    if query.run_id:
        conditions.append(AlertDelivery.run_id == query.run_id.strip())
    if query.delivery_status is not None:
        conditions.append(AlertDelivery.delivery_status == query.delivery_status.value)

    total = int((await db.execute(select(func.count(AlertDelivery.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(AlertDelivery).where(*conditions).order_by(AlertDelivery.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return query_result(records=[_serialize_delivery(row) for row in rows], now_page=query.page, total=total)


def _resolve_alert_event(run_status: str, previous_job_status: str | None) -> AlertEventType | None:
    """将执行终态及任务前一次状态映射为告警事件类型。"""
    if run_status == RunStatus.FAILED.value:
        return AlertEventType.RUN_FAILED
    if run_status == RunStatus.TIMED_OUT.value:
        return AlertEventType.RUN_TIMED_OUT
    if run_status == RunStatus.SKIPPED.value:
        return AlertEventType.RUN_SKIPPED
    if run_status == RunStatus.SUCCEEDED.value and previous_job_status in FAILURE_RUN_STATUSES:
        return AlertEventType.RUN_RECOVERED
    return None


async def _count_consecutive_failures(db: AsyncSession, *, job_id: int, limit: int) -> int:
    """计算指定任务最近连续失败或超时的执行次数。"""
    stmt = (
        select(JobRun.run_status)
        .where(
            JobRun.job_id == job_id,
            JobRun.is_deleted == 0,
            JobRun.run_status.in_(TERMINAL_EVAL_STATUSES),
        )
        .order_by(JobRun.id.desc())
        .limit(max(limit, 1))
    )
    statuses = (await db.execute(stmt)).scalars().all()
    streak = 0
    for status in statuses:
        if status in FAILURE_RUN_STATUSES:
            streak += 1
        else:
            break
    return streak


async def evaluate_and_dispatch_alerts(
    run_id: str,
    *,
    previous_job_status: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """评估已进入终态的执行实例是否命中告警规则，并执行冷却防风暴与异步投递。"""
    now = shanghai_now(naive=True)
    dispatched_count = 0

    try:
        async with db_session.AsyncSessionLocal() as db:
            run = (await db.execute(select(JobRun).where(JobRun.run_id == run_id, JobRun.is_deleted == 0))).scalars().first()
            if not run:
                return 0

            event_type = _resolve_alert_event(run.run_status, previous_job_status)
            if event_type is None:
                return 0

            rules_stmt = select(AlertRule).where(
                AlertRule.project_id == run.project_id,
                AlertRule.enabled.is_(True),
                AlertRule.is_deleted == 0,
                or_(AlertRule.job_id.is_(None), AlertRule.job_id == run.job_id),
            )
            rules = (await db.execute(rules_stmt)).scalars().all()
            matched_rules = [rule for rule in rules if isinstance(rule.events, list) and event_type.value in rule.events]
            if not matched_rules:
                return 0

            max_threshold = max(int(rule.consecutive_failures) for rule in matched_rules)
            streak = (
                await _count_consecutive_failures(db, job_id=run.job_id, limit=max_threshold)
                if event_type in {AlertEventType.RUN_FAILED, AlertEventType.RUN_TIMED_OUT}
                else 0
            )

            all_channel_ids = {cid for rule in matched_rules for cid in (rule.channel_ids or [])}
            if not all_channel_ids:
                return 0

            channels_stmt = select(AlertChannel).where(
                AlertChannel.id.in_(all_channel_ids),
                AlertChannel.enabled.is_(True),
                AlertChannel.is_deleted == 0,
            )
            channels_map = {ch.id: ch for ch in (await db.execute(channels_stmt)).scalars().all()}

            title = f"[exile-job][{event_type.value}] {run.job_name_snapshot}"
            message = (
                f"任务标识: {run.job_key_snapshot}\n"
                f"执行实例: {run.run_id}\n"
                f"执行状态: {run.run_status}\n"
                f"尝试次数: {run.attempt}/{run.max_retries + 1}\n"
                f"错误/摘要: {run.error_message or run.result_summary or '无'}"
            )
            payload_body = {
                "event_type": event_type.value,
                "project_id": run.project_id,
                "job_id": run.job_id,
                "job_key": run.job_key_snapshot,
                "job_name": run.job_name_snapshot,
                "run_id": run.run_id,
                "run_status": run.run_status,
                "error_message": run.error_message,
                "result_summary": run.result_summary,
                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
            }

            send_tasks: list[tuple[AlertRule, AlertChannel, dict[str, Any]]] = []
            for rule in matched_rules:
                if event_type in {AlertEventType.RUN_FAILED, AlertEventType.RUN_TIMED_OUT} and streak < rule.consecutive_failures:
                    continue

                in_cooldown = False
                if rule.cooldown_seconds > 0 and event_type != AlertEventType.RUN_RECOVERED:
                    cutoff = now - timedelta(seconds=rule.cooldown_seconds)
                    recent_sent_stmt = select(AlertDelivery.id).where(
                        AlertDelivery.rule_id == rule.id,
                        AlertDelivery.job_id == run.job_id,
                        AlertDelivery.event_type == event_type.value,
                        AlertDelivery.delivery_status == AlertDeliveryStatus.SENT.value,
                        AlertDelivery.sent_at >= cutoff,
                    )
                    in_cooldown = (await db.execute(recent_sent_stmt)).scalars().first() is not None

                for channel_id in rule.channel_ids or []:
                    channel = channels_map.get(channel_id)
                    if channel is None:
                        continue
                    if in_cooldown:
                        db.add(
                            AlertDelivery(
                                project_id=run.project_id,
                                rule_id=rule.id,
                                channel_id=channel.id,
                                job_id=run.job_id,
                                run_id=run.run_id,
                                event_type=event_type.value,
                                delivery_status=AlertDeliveryStatus.SUPPRESSED.value,
                                request_summary=f"{title} (冷却静默 {rule.cooldown_seconds}s)"[:500],
                                sent_at=now,
                            ),
                        )
                        continue
                    channel_cfg = json.loads(decrypt_secret(channel.config_encrypted))
                    send_tasks.append((rule, channel, channel_cfg))

            if send_tasks:
                results = await asyncio.gather(
                    *(
                        send_alert_notification(
                            channel.channel_type,
                            channel_cfg,
                            title=title,
                            message=message,
                            payload=payload_body,
                            transport=transport,
                        )
                        for _rule, channel, channel_cfg in send_tasks
                    ),
                )
                for (rule, channel, _cfg), notify_res in zip(send_tasks, results, strict=True):
                    status = AlertDeliveryStatus.SENT.value if notify_res.succeeded else AlertDeliveryStatus.FAILED.value
                    db.add(
                        AlertDelivery(
                            project_id=run.project_id,
                            rule_id=rule.id,
                            channel_id=channel.id,
                            job_id=run.job_id,
                            run_id=run.run_id,
                            event_type=event_type.value,
                            delivery_status=status,
                            request_summary=title[:500],
                            response_summary=notify_res.response_summary[:1000] if notify_res.response_summary else None,
                            error_message=notify_res.error_message,
                            sent_at=now,
                        ),
                    )
                    if notify_res.succeeded:
                        rule.last_triggered_at = now
                        dispatched_count += 1

            await db.commit()
    except Exception:
        logger.exception(f"评估与派发告警异常: run_id={run_id}")
    return dispatched_count
