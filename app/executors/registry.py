# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:52:00
# @Author  : yangyuexiong
# @File    : registry.py

"""执行器策略注册与分发入口。"""

from typing import Any

from app.core.custom_exception import CustomException
from app.core.enums import ExecutorType
from app.executors.base import BaseExecutor
from app.executors.builtin_executor import BuiltinExecutor
from app.executors.command_executor import CommandExecutor
from app.executors.http_executor import HttpExecutor

_EXECUTORS: dict[ExecutorType, BaseExecutor] = {
    ExecutorType.HTTP: HttpExecutor(),
    ExecutorType.BUILTIN: BuiltinExecutor(),
    ExecutorType.COMMAND: CommandExecutor(),
}


def get_executor(executor_type: ExecutorType | str) -> BaseExecutor:
    """按执行器类型返回对应的执行器策略实例。"""
    try:
        resolved = ExecutorType(executor_type)
    except ValueError as exc:
        raise CustomException(status_code=400, custom_code=10006, detail=f"不支持的执行器类型: {executor_type}") from exc
    executor = _EXECUTORS.get(resolved)
    if executor is None:
        raise CustomException(status_code=400, custom_code=10006, detail=f"未注册的执行器类型: {executor_type}")
    return executor


def validate_executor_config(executor_type: ExecutorType | str, config: dict[str, Any]) -> None:
    """校验指定执行器类型的配置参数合法性。"""
    executor = get_executor(executor_type)
    executor.validate_config(config)
