# -*- coding: utf-8 -*-
# @Time    : 2026-12-16 00:26:00
# @Author  : yangyuexiong
# @File    : demo_metric_job.py

"""零外部依赖的本地指标采集演示脚本，用于在 exile-job 中验证 command 执行器。"""

import argparse
import os
import random
import sys
import time
from datetime import datetime


def run_demo(steps: int, delay: float, should_fail: bool) -> None:
    """模拟多节点指标采集、实时日志流、环境变量凭据读取与退出码反馈。"""
    api_key = os.environ.get("DEMO_API_KEY", "")
    target_env = os.environ.get("TARGET_ENV", "local")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print(f"[{now_str}] 开始执行本地演示指标采集 (env={target_env}, cwd={os.getcwd()})", flush=True)
    if api_key:
        # 故意打印凭据原文以验证 exile-job 平台自动将其脱敏为 ***
        print(f"已从环境变量读取凭据 DEMO_API_KEY (len={len(api_key)}, raw={api_key})", flush=True)
    else:
        print("未配置 DEMO_API_KEY，将以匿名模式运行演示采集", flush=True)

    hosts = [
        "CNA10 (10.192.65.122)",
        "CNA11 (10.192.65.123)",
        "CNA12 (10.192.65.124)",
        "CNA13 (10.192.65.125)",
        "CNA14 (10.192.65.126)",
    ]

    for idx in range(1, steps + 1):
        host = hosts[(idx - 1) % len(hosts)]
        cpu = round(random.uniform(15.0, 68.0), 2)
        mem = round(random.uniform(35.0, 82.0), 2)
        print(f"[{idx}/{steps}] 采集主机 {host} -> cpu_usage={cpu}%, mem_usage={mem}%", flush=True)
        if delay > 0:
            time.sleep(delay)

    if should_fail:
        print("模拟采集异常：目标接口返回 502 Bad Gateway，退出码 2", file=sys.stderr, flush=True)
        sys.exit(2)

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 全部 {steps} 步采集完成，模拟写入指标表成功", flush=True)


def main() -> None:
    """解析演示脚本命令行参数并执行。"""
    parser = argparse.ArgumentParser(description="exile-job 本地 command 执行器演示脚本")
    parser.add_argument("--steps", type=int, default=5, help="模拟采集步骤数（默认 5）")
    parser.add_argument("--delay", type=float, default=1.0, help="每步等待秒数（默认 1.0，用于观察实时 SSE 日志）")
    parser.add_argument("--fail", action="store_true", help="模拟失败并以非零退出码退出")
    args = parser.parse_args()
    run_demo(steps=max(args.steps, 1), delay=max(args.delay, 0.0), should_fail=args.fail)


if __name__ == "__main__":
    main()
