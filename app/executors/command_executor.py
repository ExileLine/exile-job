# -*- coding: utf-8 -*-
# @Time    : 2026-12-16 00:22:00
# @Author  : yangyuexiong
# @File    : command_executor.py

"""异步子进程命令与脚本执行器（支持实时流式日志、进程组强杀、凭据环境变量注入与目录白名单）。"""

import asyncio
import os
import shlex
import signal
import time
from collections import deque
from contextlib import suppress
from pathlib import Path
from typing import Any

from app.core.config import get_config
from app.core.custom_exception import CustomException
from app.core.enums import LogStreamType
from app.executors.base import BaseExecutor, ExecutionContext, ExecutionResult
from app.utils.sanitize import mask_sensitive_data

LOG_FLUSH_INTERVAL_SECONDS = 0.2
LOG_FLUSH_MAX_LINES = 20
LOG_FLUSH_MAX_BYTES = 4096


def _resolve_and_validate_cwd(raw_cwd: str | None, allowed_cwds: list[str]) -> str | None:
    """校验工作目录存在且命中可选安全白名单，返回规范化绝对路径。"""
    if raw_cwd is None or not str(raw_cwd).strip():
        if allowed_cwds:
            raise CustomException(status_code=400, custom_code=10006, detail="已启用工作目录白名单，必须显式指定 cwd")
        return None

    target = Path(str(raw_cwd).strip()).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        raise CustomException(status_code=400, custom_code=10006, detail=f"工作目录不存在或不是目录: {target}")

    if allowed_cwds:
        allowed_paths = [Path(item).expanduser().resolve() for item in allowed_cwds if str(item).strip()]
        if not any(target.is_relative_to(base) for base in allowed_paths):
            raise CustomException(status_code=403, custom_code=403, detail=f"工作目录 {target} 不在允许的白名单路径范围内")
    return str(target)


async def _terminate_process_group(proc: asyncio.subprocess.Process, grace_seconds: int) -> None:
    """优先按进程组发送 SIGTERM，超时后发送 SIGKILL 并回收子进程，防止僵尸进程残留。"""
    if proc.returncode is not None:
        return

    def _signal_group(sig: int) -> None:
        """向进程组发送信号，权限受限时回退到单进程信号。"""
        if hasattr(os, "killpg") and proc.pid:
            try:
                os.killpg(proc.pid, sig)
                return
            except (ProcessLookupError, PermissionError):
                pass
        with suppress(ProcessLookupError):
            if sig == signal.SIGTERM:
                proc.terminate()
            else:
                proc.kill()

    _signal_group(signal.SIGTERM)
    try:
        await asyncio.wait_for(proc.wait(), timeout=max(int(grace_seconds), 1))
    except TimeoutError:
        _signal_group(signal.SIGKILL)
        with suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=5)


class CommandExecutor(BaseExecutor):
    """基于 asyncio.create_subprocess_exec 的同机命令/脚本执行器。"""

    def validate_config(self, config: dict[str, Any]) -> None:
        """校验命令、参数、工作目录白名单、环境变量及期望退出码配置。"""
        settings = get_config()
        if not settings.EXECUTOR_COMMAND_ENABLED:
            raise CustomException(status_code=403, custom_code=403, detail="当前环境未开启命令/脚本执行器 (EXECUTOR_COMMAND_ENABLED=False)")

        if not isinstance(config, dict):
            raise CustomException(status_code=400, custom_code=10006, detail="executor_config 必须为对象")

        command = str(config.get("command", "")).strip()
        if not command:
            raise CustomException(status_code=400, custom_code=10006, detail="command 执行器缺少 command 参数")

        use_shell = bool(config.get("use_shell", False))
        if use_shell and not settings.EXECUTOR_COMMAND_ALLOW_SHELL:
            raise CustomException(status_code=403, custom_code=403, detail="当前环境禁止启用 shell 模式执行命令 (EXECUTOR_COMMAND_ALLOW_SHELL=False)")

        args = config.get("args")
        if args is not None:
            if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
                raise CustomException(status_code=400, custom_code=10006, detail="command 参数 args 必须为字符串列表")
        elif not use_shell:
            try:
                parsed = shlex.split(command)
            except ValueError as exc:
                raise CustomException(status_code=400, custom_code=10006, detail=f"命令参数语法解析失败: {exc}") from exc
            if not parsed:
                raise CustomException(status_code=400, custom_code=10006, detail="command 解析后为空")

        _resolve_and_validate_cwd(config.get("cwd"), settings.EXECUTOR_COMMAND_ALLOWED_CWDS)

        env = config.get("env")
        if env is not None:
            if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, (str, int, float, bool)) for k, v in env.items()):
                raise CustomException(status_code=400, custom_code=10006, detail="command 参数 env 必须为键值对象")

        expected_codes = config.get("expected_exit_codes")
        if expected_codes is not None:
            if not isinstance(expected_codes, list) or not expected_codes or not all(isinstance(c, int) and not isinstance(c, bool) for c in expected_codes):
                raise CustomException(status_code=400, custom_code=10006, detail="expected_exit_codes 必须为非空整数列表")

    async def execute(self, ctx: ExecutionContext) -> ExecutionResult:
        """启动子进程实时流式采集 stdout/stderr，按退出码判定结果，支持超时和取消强杀进程组。"""
        config = ctx.executor_config
        self.validate_config(config)

        settings = get_config()
        command = str(config["command"]).strip()
        args = config.get("args")
        use_shell = bool(config.get("use_shell", False))
        resolved_cwd = _resolve_and_validate_cwd(config.get("cwd"), settings.EXECUTOR_COMMAND_ALLOWED_CWDS)
        extra_env = {str(k): str(v) for k, v in (config.get("env") or {}).items()}
        expected_codes: list[int] = config.get("expected_exit_codes") or [0]

        merged_env = os.environ.copy()
        merged_env.setdefault("PYTHONUNBUFFERED", "1")
        merged_env.update(extra_env)

        await ctx.log(
            f"启动子进程任务: command={command} cwd={resolved_cwd or os.getcwd()} env={mask_sensitive_data(extra_env)}",
            LogStreamType.SYSTEM,
        )

        try:
            if use_shell:
                proc = await asyncio.create_subprocess_shell(
                    command,
                    cwd=resolved_cwd,
                    env=merged_env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    start_new_session=True,
                )
            else:
                argv = [command, *args] if args is not None else shlex.split(command)
                proc = await asyncio.create_subprocess_exec(
                    *argv,
                    cwd=resolved_cwd,
                    env=merged_env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    start_new_session=True,
                )
        except OSError as exc:
            error_msg = f"启动子进程失败: {exc}"
            await ctx.log(error_msg, LogStreamType.STDERR)
            return ExecutionResult(succeeded=False, error_message=error_msg)

        tail_lines: deque[str] = deque(maxlen=6)

        async def _pump_stream(reader: asyncio.StreamReader | None, stream_type: LogStreamType) -> None:
            """微批读取子进程输出流并实时写入日志表，平衡实时性与数据库写入频率。"""
            if reader is None:
                return
            buffer_lines: list[str] = []
            buffer_bytes = 0
            last_flush = time.monotonic()

            async def _flush() -> None:
                """将当前缓冲的多行日志合并写入日志采集器。"""
                nonlocal buffer_lines, buffer_bytes, last_flush
                if not buffer_lines:
                    return
                chunk = "\n".join(buffer_lines)
                buffer_lines = []
                buffer_bytes = 0
                last_flush = time.monotonic()
                await ctx.log(chunk, stream_type)

            while True:
                raw_line = await reader.readline()
                if not raw_line:
                    break
                text_line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                buffer_lines.append(text_line)
                buffer_bytes += len(raw_line)
                if text_line.strip():
                    tail_lines.append(text_line.strip())

                now_mono = time.monotonic()
                if (
                    len(buffer_lines) >= LOG_FLUSH_MAX_LINES
                    or buffer_bytes >= LOG_FLUSH_MAX_BYTES
                    or (now_mono - last_flush) >= LOG_FLUSH_INTERVAL_SECONDS
                ):
                    await _flush()

            await _flush()

        stdout_task = asyncio.create_task(_pump_stream(proc.stdout, LogStreamType.STDOUT))
        stderr_task = asyncio.create_task(_pump_stream(proc.stderr, LogStreamType.STDERR))

        try:
            await asyncio.gather(stdout_task, stderr_task)
            returncode = await proc.wait()
        except asyncio.CancelledError:
            await _terminate_process_group(proc, settings.EXECUTOR_COMMAND_KILL_GRACE_SECONDS)
            for reader_task in (stdout_task, stderr_task):
                reader_task.cancel()
            with suppress(Exception):
                await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
            raise

        await ctx.log(f"子进程退出，exit_code={returncode}", LogStreamType.SYSTEM)
        tail_summary = " | ".join(tail_lines)[-500:] if tail_lines else f"exit_code={returncode}"

        if returncode not in expected_codes:
            error_msg = f"命令进程退出码 {returncode} 不在预期列表 {expected_codes} 中"
            await ctx.log(error_msg, LogStreamType.STDERR)
            return ExecutionResult(
                succeeded=False,
                exit_code=returncode,
                result_summary=tail_summary,
                error_message=error_msg,
            )

        return ExecutionResult(
            succeeded=True,
            exit_code=returncode,
            result_summary=f"exit_code={returncode}: {tail_summary}"[:1000],
        )
