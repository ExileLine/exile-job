# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:52:00
# @Author  : yangyuexiong
# @File    : trigger.py

"""触发器参数校验与未来触发时间计算引擎（复用 APScheduler Trigger 算法）。"""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.custom_exception import CustomException
from app.core.enums import TriggerType
from app.models.base import shanghai_datetime, shanghai_now

INTERVAL_UNIT_KEYS = ("weeks", "days", "hours", "minutes", "seconds")
INTERVAL_ALLOWED_KEYS = set(INTERVAL_UNIT_KEYS) | {"start_date", "end_date", "jitter"}


def validate_timezone(timezone_name: str) -> ZoneInfo:
    """校验 IANA 时区名称并返回 ZoneInfo 对象。"""
    name = (timezone_name or "").strip()
    if not name:
        raise CustomException(status_code=400, custom_code=10006, detail="时区不能为空")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise CustomException(status_code=400, custom_code=10006, detail=f"不支持的时区: {name}") from exc


def parse_trigger_datetime(value: Any, tz: ZoneInfo, field_name: str) -> datetime:
    """将时间字符串或 datetime 解析为目标时区的 aware datetime。"""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            try:
                dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError as exc:
                raise CustomException(
                    status_code=400,
                    custom_code=10006,
                    detail=f"{field_name} 时间格式无效，请使用 YYYY-MM-DD HH:MM:SS 或 ISO-8601 格式",
                ) from exc
    else:
        raise CustomException(status_code=400, custom_code=10006, detail=f"缺少有效的时间参数 {field_name}")

    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def _normalize_cron_dow(field: str) -> str:
    """将标准 Crontab 星期字段中的 7 规范化为 sun，以兼容 APScheduler 3.x。"""
    if field.strip() == "7":
        return "sun"
    return field


def validate_and_build_trigger(
    trigger_type: TriggerType | str,
    trigger_config: dict[str, Any] | None,
    timezone_name: str = "Asia/Shanghai",
) -> BaseTrigger | None:
    """校验触发器配置并构造对应的 APScheduler 触发器对象。

    Args:
        trigger_type: 触发器类型（cron / interval / date / manual）。
        trigger_config: 触发器参数字典。
        timezone_name: IANA 时区名称。

    Returns:
        非 manual 类型返回 BaseTrigger 实例，manual 类型返回 None。

    Raises:
        CustomException: 参数缺失或格式非法时抛出 400 业务异常。
    """
    tz = validate_timezone(timezone_name)
    try:
        resolved_type = TriggerType(trigger_type)
    except ValueError as exc:
        raise CustomException(status_code=400, custom_code=10006, detail=f"不支持的触发器类型: {trigger_type}") from exc

    config = trigger_config or {}
    if not isinstance(config, dict):
        raise CustomException(status_code=400, custom_code=10006, detail="trigger_config 必须为对象")

    if resolved_type == TriggerType.manual:
        return None

    if resolved_type == TriggerType.cron:
        expression = str(config.get("expression", "")).strip()
        if not expression:
            raise CustomException(status_code=400, custom_code=10006, detail="cron 触发器缺少 expression 参数")
        parts = expression.split()
        start_date = parse_trigger_datetime(config["start_date"], tz, "start_date") if config.get("start_date") else None
        end_date = parse_trigger_datetime(config["end_date"], tz, "end_date") if config.get("end_date") else None
        try:
            if len(parts) == 5:
                return CronTrigger(
                    minute=parts[0],
                    hour=parts[1],
                    day=parts[2],
                    month=parts[3],
                    day_of_week=_normalize_cron_dow(parts[4]),
                    start_date=start_date,
                    end_date=end_date,
                    timezone=tz,
                )
            if len(parts) == 6:
                return CronTrigger(
                    second=parts[0],
                    minute=parts[1],
                    hour=parts[2],
                    day=parts[3],
                    month=parts[4],
                    day_of_week=_normalize_cron_dow(parts[5]),
                    start_date=start_date,
                    end_date=end_date,
                    timezone=tz,
                )
        except ValueError as exc:
            raise CustomException(status_code=400, custom_code=10006, detail=f"Cron 表达式无效: {exc}") from exc
        raise CustomException(status_code=400, custom_code=10006, detail="Cron 表达式仅支持 5 位(分 时 日 月 周)或 6 位(秒 分 时 日 月 周)格式")

    if resolved_type == TriggerType.interval:
        unknown_keys = set(config.keys()) - INTERVAL_ALLOWED_KEYS
        if unknown_keys:
            raise CustomException(status_code=400, custom_code=10006, detail=f"interval 触发器包含未知参数: {sorted(unknown_keys)}")
        kwargs: dict[str, Any] = {}
        has_positive = False
        for key in INTERVAL_UNIT_KEYS:
            if key in config and config[key] is not None:
                val = config[key]
                if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                    raise CustomException(status_code=400, custom_code=10006, detail=f"interval 参数 {key} 必须为非负整数")
                if val > 0:
                    has_positive = True
                kwargs[key] = val
        if not has_positive:
            raise CustomException(status_code=400, custom_code=10006, detail="interval 触发器至少需要一个大于 0 的时间间隔参数")
        if config.get("start_date"):
            kwargs["start_date"] = parse_trigger_datetime(config["start_date"], tz, "start_date")
        if config.get("end_date"):
            kwargs["end_date"] = parse_trigger_datetime(config["end_date"], tz, "end_date")
        if config.get("jitter") is not None:
            jitter = config["jitter"]
            if isinstance(jitter, bool) or not isinstance(jitter, int) or jitter < 0:
                raise CustomException(status_code=400, custom_code=10006, detail="interval 参数 jitter 必须为非负整数")
            kwargs["jitter"] = jitter
        try:
            return IntervalTrigger(timezone=tz, **kwargs)
        except ValueError as exc:
            raise CustomException(status_code=400, custom_code=10006, detail=f"interval 触发器参数无效: {exc}") from exc

    if resolved_type == TriggerType.date:
        run_at_raw = config.get("run_at") or config.get("trigger_time")
        run_at = parse_trigger_datetime(run_at_raw, tz, "run_at")
        return DateTrigger(run_date=run_at, timezone=tz)

    raise CustomException(status_code=400, custom_code=10006, detail=f"不支持的触发器类型: {trigger_type}")


def _to_aware(dt: datetime, tz: ZoneInfo) -> datetime:
    """将无时区上海时间或带时区时间转换为目标时区的 aware datetime。"""
    if dt.tzinfo is None:
        shanghai_aware = shanghai_datetime(dt, naive=False)
        assert shanghai_aware is not None
        return shanghai_aware.astimezone(tz)
    return dt.astimezone(tz)


def compute_next_fire_time(
    trigger_type: TriggerType | str,
    trigger_config: dict[str, Any] | None,
    timezone_name: str = "Asia/Shanghai",
    *,
    after: datetime | None = None,
    previous_fire_time: datetime | None = None,
    strict_after: bool = False,
) -> datetime | None:
    """计算下一次触发时间，并统一转换为上海本地无时区 datetime 供数据库持久化。"""
    trigger = validate_and_build_trigger(trigger_type, trigger_config, timezone_name)
    if trigger is None:
        return None

    tz = validate_timezone(timezone_name)
    base_now = _to_aware(after, tz) if after is not None else shanghai_now(naive=False).astimezone(tz)
    if strict_after:
        base_now = base_now + timedelta(microseconds=1)

    prev_aware = _to_aware(previous_fire_time, tz) if previous_fire_time is not None else None
    if prev_aware is not None:
        next_fire = trigger.get_next_fire_time(prev_aware, max(base_now, prev_aware))
    else:
        next_fire = trigger.get_next_fire_time(None, base_now)

    if next_fire is None:
        return None
    return shanghai_datetime(next_fire, naive=True)


def preview_fire_times(
    trigger_type: TriggerType | str,
    trigger_config: dict[str, Any] | None,
    timezone_name: str = "Asia/Shanghai",
    *,
    count: int = 5,
    start_from: datetime | None = None,
) -> list[datetime]:
    """计算未来 N 次触发时间列表（上海本地无时区 datetime）。"""
    trigger = validate_and_build_trigger(trigger_type, trigger_config, timezone_name)
    if trigger is None:
        return []

    tz = validate_timezone(timezone_name)
    cursor = _to_aware(start_from, tz) if start_from is not None else shanghai_now(naive=False).astimezone(tz)
    prev: datetime | None = None
    results: list[datetime] = []
    limit = max(1, min(count, 20))

    for _ in range(limit):
        nxt = trigger.get_next_fire_time(prev, cursor)
        if nxt is None:
            break
        shanghai_naive = shanghai_datetime(nxt, naive=True)
        if shanghai_naive is not None:
            results.append(shanghai_naive)
        prev = nxt
        cursor = nxt + timedelta(microseconds=1)
    return results
