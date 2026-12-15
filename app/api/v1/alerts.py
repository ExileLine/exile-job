# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:40:00
# @Author  : yangyuexiong
# @File    : alerts.py

"""告警渠道、告警规则与投递历史管理路由。"""

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.enums import AlertChannelType, AlertDeliveryStatus
from app.core.response import api_response
from app.core.security import get_current_user
from app.db.session import get_db_session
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
from app.services.alerts.alert_service import (
    create_alert_channel,
    create_alert_rule,
    delete_alert_channel,
    delete_alert_rule,
    list_alert_channels,
    list_alert_deliveries,
    list_alert_rules,
    test_alert_channel,
    update_alert_channel,
    update_alert_rule,
)

router = APIRouter(tags=["alerts"])


@router.get("/alert-channels", summary="分页查询告警通知渠道")
async def api_list_alert_channels(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按项目 ID 筛选"),
    channel_type: AlertChannelType | None = Query(default=None, description="按渠道类型筛选"),
    enabled: bool | None = Query(default=None, description="按启用状态筛选"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """分页返回当前可见的项目及全局告警渠道列表。"""
    query = AlertChannelQuery(page=page, size=size, project_id=project_id, channel_type=channel_type, enabled=enabled)
    result = await list_alert_channels(db, query=query, user=current_user)
    return api_response(data=result)


@router.post("/alert-channels", summary="创建告警通知渠道")
async def api_create_alert_channel(
    payload: AlertChannelCreateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """加密保存告警渠道配置并返回脱敏预览。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await create_alert_channel(db, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.put("/alert-channels/{channel_id}", summary="更新告警通知渠道")
async def api_update_alert_channel(
    channel_id: int,
    payload: AlertChannelUpdateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """更新指定告警渠道名称、配置或启用状态。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_alert_channel(db, channel_id=channel_id, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=203, data=result)


@router.delete("/alert-channels/{channel_id}", summary="删除告警通知渠道")
async def api_delete_alert_channel(
    channel_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """校验无告警规则绑定后逻辑删除指定渠道。"""
    request_id, client_ip, _ = extract_request_meta(request)
    await delete_alert_channel(db, channel_id=channel_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=204)


@router.post("/alert-channels/{channel_id}/test", summary="测试发送告警渠道通知")
async def api_test_alert_channel(
    channel_id: int,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """向指定告警渠道发送一条测试消息并返回脱敏回执记录。"""
    result = await test_alert_channel(db, channel_id=channel_id, operator=current_user)
    return api_response(data=result)


@router.get("/alert-rules", summary="分页查询告警规则")
async def api_list_alert_rules(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按项目 ID 筛选"),
    job_id: int | None = Query(default=None, ge=1, description="按任务 ID 筛选"),
    enabled: bool | None = Query(default=None, description="按启用状态筛选"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """分页返回当前可见的告警触发规则清单。"""
    query = AlertRuleQuery(page=page, size=size, project_id=project_id, job_id=job_id, enabled=enabled)
    result = await list_alert_rules(db, query=query, user=current_user)
    return api_response(data=result)


@router.post("/alert-rules", summary="创建告警规则")
async def api_create_alert_rule(
    payload: AlertRuleCreateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """为项目或指定任务创建告警触发规则。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await create_alert_rule(db, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.put("/alert-rules/{rule_id}", summary="更新告警规则")
async def api_update_alert_rule(
    rule_id: int,
    payload: AlertRuleUpdateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """更新指定告警规则的订阅事件、阈值、冷却窗口与渠道绑定。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_alert_rule(db, rule_id=rule_id, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=203, data=result)


@router.delete("/alert-rules/{rule_id}", summary="删除告警规则")
async def api_delete_alert_rule(
    rule_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """逻辑删除指定告警规则。"""
    request_id, client_ip, _ = extract_request_meta(request)
    await delete_alert_rule(db, rule_id=rule_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=204)


@router.get("/alert-deliveries", summary="分页查询告警投递历史")
async def api_list_alert_deliveries(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按项目 ID 筛选"),
    rule_id: int | None = Query(default=None, ge=1, description="按规则 ID 筛选"),
    channel_id: int | None = Query(default=None, ge=1, description="按渠道 ID 筛选"),
    run_id: str | None = Query(default=None, max_length=64, description="按执行实例 ID 筛选"),
    delivery_status: AlertDeliveryStatus | None = Query(default=None, description="按投递状态筛选"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """按权限与条件分页检索告警发送与抑制历史。"""
    query = AlertDeliveryQuery(
        page=page,
        size=size,
        project_id=project_id,
        rule_id=rule_id,
        channel_id=channel_id,
        run_id=run_id,
        delivery_status=delivery_status,
    )
    result = await list_alert_deliveries(db, query=query, user=current_user)
    return api_response(data=result)
