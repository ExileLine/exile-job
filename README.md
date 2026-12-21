# exile-job

`exile-job` 是一套前后端分离（Monorepo）的定时任务管理平台，面向内网服务器脚本托管、HTTP 回调任务与运维定时巡检，单 Worker 零额外中间件即可启动，同时原生预留 MySQL + Redis 多 Worker 分布式调度扩展能力。

## 核心能力

- **数据库驱动异步调度引擎**：支持 5/6 位 Cron、固定间隔（Interval）、单次定时（Date）与仅手动触发；内置乐观锁防重复派发、幂等 `schedule_key`、并发冲突策略（`forbid`/`queue`/`replace`/`allow`）、Misfire 补偿策略及固定/指数退避自动重试。
- **多类型执行器**：
  - `command`：子进程托管本机 Python / Shell 脚本，自动注入 `PYTHONUNBUFFERED=1` 实时流式采集 `stdout`/`stderr`，支持超时/取消进程组回收、`cwd` 白名单与退出码校验。
  - `http`：HTTP/Webhook 回调，内置 SSRF 校验、状态码与响应体关键字断言及敏感请求头脱敏。
  - `builtin`：平台白名单内置诊断与清理函数（`echo_task`、`health_ping_task`、`cleanup_history_task`）。
- **凭据保险箱与自动脱敏**：Fernet 加密落库永不回显，任务配置按需使用 `{{secret.<key>}}` 引用，运行期自动注入并在日志与快照中脱敏；删除前自动校验任务引用。
- **多渠道告警联动**：支持飞书、钉钉、企业微信与通用 Webhook，提供连续失败阈值、冷却防风暴抑制、故障恢复通知与在线测试发送。
- **权限、审计与可观测性**：双模式会话鉴权（Redis 缓存优先 + DB 回退，Bearer + HttpOnly Refresh Cookie 轮换）、全局与项目级 RBAC、审计日志、SSE 实时日志流及集群节点心跳监控。
- **现代化控制台（`web/`）**：React 18 + TypeScript + Ant Design 5，采用 Daylight Paper / Obsidian Neutral 深浅双主题、左侧折叠导航、全局 `⌘K` 命令面板、任务宽卡片与侧滑实时日志抽屉、Cron 快捷预设与键值对环境变量编辑器。

## 目录结构

```text
exile-job/
├── app/                # FastAPI 后端（api / core / db / executors / models / scheduler / schemas / services）
├── migrations/         # Alembic 数据库迁移（ej_* 表前缀，兼容 MySQL 与 SQLite）
├── scripts/            # 运维与开发脚本（init_admin.py / dev.sh）
├── examples/           # 本地命令执行器示例脚本（demo_metric_job.py）
├── deploy/             # Linux x86_64（Debian 12 / CentOS 7.9）离线打包脚本、生产依赖清单、Nginx 与 systemd 配置
├── DEPLOY_LINUX_OFFLINE.md     # Linux x86_64 内网首次部署与增量升级保姆级手册（通用适配 Debian 12 / CentOS 7.9）
├── tests/              # pytest 自动化测试套件
└── web/                # React + Vite + Ant Design 5 前端工程
```

## 快速开始

### 1. 后端初始化与启动

```bash
# 安装 Python 依赖
uv sync

# 执行数据库迁移（默认使用 .env.development 下的 SQLite）
uv run alembic upgrade head

# 初始化管理员账号
uv run python scripts/init_admin.py --username admin --password ChangeMe123!

# 启动后端 API（默认内置单 Worker 调度器，监听 7701 端口）
uv run local_run.py
```

如需生产环境分离 API 与调度进程（MySQL + Redis 多 Worker 部署），将 API 节点配置 `SCHEDULER_ENABLED=False`，并单独启动调度 Worker：

```bash
uv run python -m app.scheduler_worker
```

### 2. 前端开发与构建

```bash
npm --prefix web install
npm --prefix web run dev
```

浏览器访问 `http://127.0.0.1:5173`（开发代理自动转发 `/api` 至 `http://127.0.0.1:7701`）。

## 质量校验

```bash
# 后端代码检查与测试
uv run alembic check
uv run ruff check .
uv run pytest -v

# 前端类型检查、生产构建与 Playwright 端到端回归
npm --prefix web run typecheck
npm --prefix web run build
npm --prefix web run verify:core
```

## Linux x86_64 内网离线打包与部署（通用适配 Debian 12 / CentOS 7.9）

完整离线交付、首次 7 步部署及增量升级步骤请查看 [DEPLOY_LINUX_OFFLINE.md](DEPLOY_LINUX_OFFLINE.md)。一套默认 `linux` 通用包可同时部署到 Debian 12 与 CentOS 7.9。

```bash
# 0) 每次改动过前端页面时，先重新构建前端静态产物 web/dist
npm --prefix web run build

# 1) 首次全量打包（默认 --target linux 通用包，生成 release/runtime/ 与 release/ej_YYYYMMDD_v0.1.0/）
uv run python deploy/build_offline_bundle.py

# 2) 跳过 runtime（服务器已装过 Python 3.12 + uv 时使用）
uv run python deploy/build_offline_bundle.py --skip-python

# 3) 可选：仅针对特定发行版打包（debian12 / centos7）
uv run python deploy/build_offline_bundle.py --skip-python --target debian12

# 4) 后续纯代码更新（1 秒完成，只打干净代码与前端 dist 包）
uv run python deploy/build_offline_bundle.py --app-only --tag ej_20261225_v0.1.1

# 5) 后续新增/升级依赖时，对比历史目录生成增量库包
uv run python deploy/build_offline_bundle.py --skip-python --since release/ej_20261221_v0.1.0 --tag ej_20261230_v0.2.0
```
