# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:10:00
# @Author  : yangyuexiong
# @File    : test_trigger.py

"""触发器校验与未来触发时间计算单元测试。"""

from datetime import datetime

import pytest

from app.core.custom_exception import CustomException
from app.core.enums import TriggerType
from app.scheduler.trigger import compute_next_fire_time, preview_fire_times


def test_cron_5_and_6_field_preview():
    """验证 5 位与 6 位 Cron 表达式能够正确预览连续触发时间。"""
    start = datetime(2026, 12, 15, 10, 0, 0)
    times_5 = preview_fire_times(
        TriggerType.cron,
        {
            "expression": "*/15 * * * *",
        },
        "Asia/Shanghai",
        count=3,
        start_from=start,
    )
    assert times_5 == [
        datetime(2026, 12, 15, 10, 0, 0),
        datetime(2026, 12, 15, 10, 15, 0),
        datetime(2026, 12, 15, 10, 30, 0),
    ]

    times_6 = preview_fire_times(
        TriggerType.cron,
        {
            "expression": "*/10 * * * * *",
        },
        "Asia/Shanghai",
        count=3,
        start_from=start,
    )
    assert times_6 == [
        datetime(2026, 12, 15, 10, 0, 0),
        datetime(2026, 12, 15, 10, 0, 10),
        datetime(2026, 12, 15, 10, 0, 20),
    ]


def test_cron_utc_timezone_converts_to_shanghai():
    """验证使用 UTC 时区定义的 Cron 会转换为上海本地无时区时间持久化。"""
    start = datetime(2026, 12, 15, 8, 0, 0)  # 上海 08:00 == UTC 00:00
    nxt = compute_next_fire_time(
        TriggerType.cron,
        {
            "expression": "0 1 * * *",
        },
        "UTC",
        after=start,
    )
    assert nxt == datetime(2026, 12, 15, 9, 0, 0)


def test_interval_date_and_manual_triggers():
    """验证 interval、date 与 manual 三类触发器的计算语义。"""
    base = datetime(2026, 12, 15, 12, 0, 0)
    interval_times = preview_fire_times(
        TriggerType.interval,
        {
            "seconds": 30,
            "start_date": "2026-12-15 12:00:00",
        },
        "Asia/Shanghai",
        count=3,
        start_from=base,
    )
    assert interval_times == [
        datetime(2026, 12, 15, 12, 0, 0),
        datetime(2026, 12, 15, 12, 0, 30),
        datetime(2026, 12, 15, 12, 1, 0),
    ]

    date_times = preview_fire_times(
        TriggerType.date,
        {
            "run_at": "2026-12-15 18:30:00",
        },
        "Asia/Shanghai",
        count=5,
        start_from=base,
    )
    assert date_times == [datetime(2026, 12, 15, 18, 30, 0)]

    assert compute_next_fire_time(TriggerType.manual, {}, "Asia/Shanghai", after=base) is None
    assert preview_fire_times(TriggerType.manual, {}, "Asia/Shanghai", count=5, start_from=base) == []


def test_invalid_triggers_raise_custom_exception():
    """验证非法 Cron、非正数间隔与无效时区均返回 400 业务异常。"""
    with pytest.raises(CustomException) as exc_cron:
        compute_next_fire_time(
            TriggerType.cron,
            {
                "expression": "invalid cron",
            },
            "Asia/Shanghai",
        )
    assert exc_cron.value.status_code == 400

    with pytest.raises(CustomException) as exc_interval:
        compute_next_fire_time(
            TriggerType.interval,
            {
                "seconds": 0,
            },
            "Asia/Shanghai",
        )
    assert exc_interval.value.status_code == 400

    with pytest.raises(CustomException) as exc_tz:
        compute_next_fire_time(
            TriggerType.cron,
            {
                "expression": "0 * * * *",
            },
            "Invalid/Timezone",
        )
    assert exc_tz.value.status_code == 400
