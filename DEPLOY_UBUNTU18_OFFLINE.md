# exile-job 内网离线部署手册（Ubuntu 18.04 x86_64）

本文档适用于 **Ubuntu 18.04 LTS（x86_64 / `glibc 2.27`）** 无外网环境的首次上线与后续离线升级。

---

## 1. 离线交付材料清单（按日期分目录管理）

在本地执行打包脚本后，`release/` 目录下按 **`runtime/` 公共运行时 + `YYYYMMDD_v<版本>/` 发布目录** 组织（已加入 `.gitignore`，不入库），便于后续纯代码增量发版、依赖增量更新与版本回滚：

```text
release/
├── runtime/                                            # 公共基础运行时（仅首次部署拷一次，后续复用）
│   ├── python-3.12.13-linux-x86_64-glibc217.tar.gz     # 32.50 MB（免编译 CPython 3.12，glibc 2.17+）
│   ├── uv-0.11.16-x86_64-unknown-linux-musl.tar.gz     # 静态链接 uv + uvx（musl 零 glibc 依赖）
│   └── SHA256SUMS.txt
└── 20261216_v0.1.0/                                    # 每次发版独立一个日期+版本目录
    ├── exile-job-app-v0.1.0.tar.gz                     # 0.61 MB（后端源码 + 预构建前端 web/dist + deploy 配置）
    ├── exile-job-wheels-ubuntu18-x86_64-cp312.tar.gz   # 28.15 MB（47 个 Ubuntu 18.04 离线依赖包）
    ├── requirements-prod.txt                           # 当次依赖基线（供下次 --since 对比生成增量库包）
    └── SHA256SUMS.txt
```

首次部署时，将 `release/runtime/` 和 `release/20261216_v0.1.0/` 拷贝至内网服务器（如 `/tmp/exile-job-release/`）；若内网服务器已安装 Python 3.12 与 `uv`，可按需跳过 `runtime/` 中对应文件。

工程内同步保存的部署模板位于 `deploy/` 目录：
- Nginx 配置：`deploy/nginx/exile-job.conf`
- systemd 托管配置：`deploy/systemd/exile-job-api.service`、`deploy/systemd/exile-job-scheduler.service`
- 锁定生产依赖清单：`deploy/requirements-prod.txt`
- 离线打包脚本：`deploy/build_offline_bundle.py`（支持 `--app-only` 与 `--since` 增量依赖包）

### 拷贝后先校验文件完整性

```bash
# 校验公共 Python 运行时（如拷贝了 runtime/）
(cd /tmp/exile-job-release/runtime && sha256sum -c SHA256SUMS.txt)

# 校验本次发布包
(cd /tmp/exile-job-release/20261216_v0.1.0 && sha256sum -c SHA256SUMS.txt)
```

确认全部输出 `OK` 后再继续执行以下步骤。

---

## 2. 内网服务器前置检查

```bash
# 1) 确认架构与 glibc 版本（Ubuntu 18.04 应为 x86_64 + ldd 2.27）
uname -m
ldd --version | head -n 1

# 2) 确认服务器时区为 Asia/Shanghai（定时任务 Cron 依赖准确时钟与时区）
timedatectl
# 若不是上海时区，执行：
sudo timedatectl set-timezone Asia/Shanghai

# 3) 确认 MySQL、Redis、Nginx 服务正常
systemctl status mysql --no-pager || systemctl status mariadb --no-pager
systemctl status redis-server --no-pager || true
nginx -v
```

### 创建生产 MySQL 数据库（必须使用 `utf8mb4`）

登录 MySQL 执行（请自行替换数据库名、用户名与强密码）：

```sql
CREATE DATABASE IF NOT EXISTS `exile_job`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

-- 建议创建最小权限专用账号（如已有账号可跳过）
CREATE USER IF NOT EXISTS 'exile_job'@'127.0.0.1' IDENTIFIED BY '请替换为高强度密码';
GRANT ALL PRIVILEGES ON `exile_job`.* TO 'exile_job'@'127.0.0.1';
FLUSH PRIVILEGES;
```

---

## 3. 解压工程与离线安装 Python 运行时 + 依赖库

以下默认部署目录为 **`/opt/exile-job`**（如需修改目录，请同步修改 Nginx 和 systemd 配置中的路径）。

### 3.1 解压工程压缩包

```bash
sudo mkdir -p /opt/exile-job
sudo tar -xzf /tmp/exile-job-release/20261216_v0.1.0/exile-job-app-v0.1.0.tar.gz -C /opt/exile-job
cd /opt/exile-job
ls -la
```

确认目录内包含 `app/`、`migrations/`、`scripts/`、`deploy/`、`web/dist/index.html`。

### 3.2 部署免编译 Python 3.12 运行时并创建虚拟环境

Ubuntu 18.04 系统默认只有 Python 3.6。使用随包附带的独立 Python 3.12（无需 `apt` 和源码编译，也不会破坏系统 Python 3.6）：

```bash
# 解压独立 Python 3.12 到 /opt/exile-job/python312
sudo mkdir -p /opt/exile-job/python312
sudo tar -xzf /tmp/exile-job-release/runtime/python-3.12.13-linux-x86_64-glibc217.tar.gz \
  -C /opt/exile-job/python312 --strip-components=1

# 验证 Python 3.12 可正常运行
/opt/exile-job/python312/bin/python3.12 --version

# 创建项目独立虚拟环境 .venv
cd /opt/exile-job
/opt/exile-job/python312/bin/python3.12 -m venv .venv
```

> 若服务器本身已安装 Python 3.12（例如 conda / pyenv），可跳过解压步骤，直接用你已有的 `python3.12 -m venv /opt/exile-job/.venv`。

#### 可选：安装离线 `uv`（静态编译，零 `glibc` 依赖）

```bash
# 将 uv 与 uvx 解压安装到 /usr/local/bin（全局可用）
sudo tar -xzf /tmp/exile-job-release/runtime/uv-0.11.16-x86_64-unknown-linux-musl.tar.gz \
  -C /usr/local/bin --strip-components=1

uv --version
```

安装后既可用 `.venv/bin/pip`，也可用极速离线的 `uv pip install`（需加 `--offline --no-index`，例如）：

```bash
cd /opt/exile-job
uv pip install --python .venv/bin/python --offline --no-index \
  --find-links /tmp/exile-job-release/20261216_v0.1.0/exile-job-wheels/wheels \
  -r deploy/requirements-prod.txt
```

### 3.3 离线安装全部 Python 依赖库（无外网）

```bash
# 解压离线 wheel 包
tar -xzf /tmp/exile-job-release/20261216_v0.1.0/exile-job-wheels-ubuntu18-x86_64-cp312.tar.gz \
  -C /tmp/exile-job-release/20261216_v0.1.0/

# 可选：校验单个 wheel 摘要
(cd /tmp/exile-job-release/20261216_v0.1.0/exile-job-wheels && sha256sum -c WHEEL_SHA256SUMS.txt)

# 离线全量安装（--no-index 严禁联网）
cd /opt/exile-job
.venv/bin/pip install --no-index \
  --find-links=/tmp/exile-job-release/20261216_v0.1.0/exile-job-wheels/wheels \
  -r deploy/requirements-prod.txt

# 验证核心模块可正常导入（尤其是 asyncmy / cryptography / bcrypt / fastapi / uvicorn）
.venv/bin/python -c "import fastapi, uvicorn, sqlalchemy, asyncmy, redis, cryptography, bcrypt, alembic; print('PYTHON_ENV_OK')"
```

---

## 4. 配置生产环境变量（`.env.production`）

### 4.1 先生成强随机密钥（务必妥善备份！）

```bash
cd /opt/exile-job

# 1) 生成 SECRET_KEY（用于会话签名）
.venv/bin/python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48))"

# 2) 生成 CRYPTO_MASTER_KEY（用于 Fernet 加密存储凭据与告警 Webhook）
.venv/bin/python -c "from cryptography.fernet import Fernet; print('CRYPTO_MASTER_KEY=' + Fernet.generate_key().decode())"
```

> **重要警告**：`CRYPTO_MASTER_KEY` 一旦启用并录入了凭据或告警渠道，**绝不可丢失或随意更换**，否则已加密落库的密钥将无法解密！请将两个密钥记录在运维密钥库或安全备份中。

### 4.2 编辑 `/opt/exile-job/.env.production`

参考下方生产配置模板修改 `/opt/exile-job/.env.production`（并限制文件权限 `chmod 600`）：

```ini
ENV=production
DEBUG=False
DOCS_ENABLE=False

# 替换为 4.1 生成的随机强密钥
SECRET_KEY=请替换为随机生成的SECRET_KEY
CRYPTO_MASTER_KEY=请替换为随机生成的CRYPTO_MASTER_KEY

# 后端仅监听本机回环，统一由 Nginx 反向代理对外暴露
RUN_HOST=127.0.0.1
RUN_PORT=7701
SENSITIVE_HEADERS=authorization,cookie,set-cookie,x-api-key

# 前后端经同一 Nginx 同源访问时无需开放跨域；如需独立域名跨域请填写精确源地址
ALLOW_ORIGINS=["*"]
ALLOW_CREDENTIALS=False
ALLOW_METHODS=["*"]
ALLOW_HEADERS=["*"]

# MySQL 生产数据库
DB_BACKEND=mysql
MYSQL_HOSTNAME=127.0.0.1
MYSQL_PORT=3306
MYSQL_USERNAME=exile_job
MYSQL_PASSWORD=请替换为MySQL密码
MYSQL_DATABASE=exile_job

# Redis 生产缓存与调度唤醒（单 Worker 可 False，生产有 Redis 强烈建议 True）
REDIS_ENABLED=True
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_PWD=
REDIS_DB=0
DECODE_RESPONSES=True

# 单 Worker 一体化部署设为 True（若后续拆分为多 Worker + 独立 scheduler_worker，则 API 侧改为 False）
SCHEDULER_ENABLED=True

# 关键：内网 HTTP 访问保持 False；仅当 Nginx 启用 HTTPS 时改为 True（否则浏览器会丢弃刷新 Cookie）
AUTH_REFRESH_COOKIE_SECURE=False

# 关键：若 HTTP 类型任务需要回调内网 IP（10.x / 172.16.x / 192.168.x / 127.0.0.1），必须设为 True
EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK=True

# 可选：限制命令执行器允许的工作目录白名单（JSON 数组，留空 [] 表示不限制）
EXECUTOR_COMMAND_ALLOWED_CWDS=[]
```

限制敏感配置文件权限：

```bash
chmod 600 /opt/exile-job/.env.production
```

---

## 5. 数据库迁移与初始化管理员

> 注意：每次在命令行执行生产环境维护脚本时，必须带上 `FAST_API_ENV=production`（否则默认读取 `.env.development` 的 SQLite！）。

```bash
cd /opt/exile-job

# 1) 执行 Alembic 数据库建表与升级（创建 13 张 ej_* 表）
FAST_API_ENV=production .venv/bin/alembic upgrade head

# 2) 验证数据库结构与 ORM 模型完全一致
FAST_API_ENV=production .venv/bin/alembic check

# 3) 初始化超级管理员账号（密码至少 8 位）
FAST_API_ENV=production .venv/bin/python scripts/init_admin.py \
  --username admin \
  --password '请替换为管理员强密码'
```

---

## 6. 配置 Nginx 反向代理与前端静态托管

```bash
# 1) 复制工程内置的 Nginx 配置
sudo cp /opt/exile-job/deploy/nginx/exile-job.conf /etc/nginx/sites-available/exile-job.conf

# 2) 如需修改监听端口（默认 80）或 server_name，编辑该文件
# sudo vim /etc/nginx/sites-available/exile-job.conf

# 3) 启用站点（若 80 端口与默认站点冲突，可移除 default 软链或改用其他端口如 8080）
sudo ln -sf /etc/nginx/sites-available/exile-job.conf /etc/nginx/sites-enabled/exile-job.conf
# sudo rm -f /etc/nginx/sites-enabled/default

# 4) 校验 Nginx 语法并平滑重载
sudo nginx -t
sudo systemctl reload nginx
```

> **为什么 Nginx 配置中单独写了 `/api/v1/runs/.+/logs/stream`？**  
> 执行详情与侧滑日志抽屉通过 SSE 实时推送子进程输出，必须显式关闭 `proxy_buffering off` 并保持 `HTTP/1.1` 长连接，否则 Nginx 会攒满缓冲区才吐出日志。

---

## 7. 配置服务端后台常驻运行（Ubuntu 原生 `systemd`）

使用 Ubuntu 18.04 原生自带的 `systemd` 托管服务，无需额外安装 Supervisor，原生支持开机自启、崩溃自动拉起与 `journald` 日志轮转：

```bash
# 1) 安装 systemd 服务单元（按需检查文件内 User / WorkingDirectory）
sudo cp /opt/exile-job/deploy/systemd/exile-job-api.service /etc/systemd/system/

# 2) 重载配置、设置开机自启并立即启动
sudo systemctl daemon-reload
sudo systemctl enable --now exile-job-api

# 3) 查看运行状态与实时日志
sudo systemctl status exile-job-api --no-pager
sudo journalctl -u exile-job-api -f -n 100
```

常用运维命令：

```bash
sudo systemctl restart exile-job-api   # 重启服务（改配置或发版后）
sudo systemctl stop exile-job-api      # 停止服务
sudo journalctl -u exile-job-api --since "1 hour ago"
```

### 未来扩展：多 Worker + 独立调度进程切换方式

当任务量增大、需要把 API 扩展为多进程（如 `--workers 4`）时：
1. 在 `.env.production` 中修改 `SCHEDULER_ENABLED=False` 并确保 `REDIS_ENABLED=True`；
2. 将 `/etc/systemd/system/exile-job-api.service` 中的 `--workers 1` 改为 `--workers 4`；
3. 启用独立调度进程：

```bash
sudo cp /opt/exile-job/deploy/systemd/exile-job-scheduler.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart exile-job-api
sudo systemctl enable --now exile-job-scheduler
```

---

## 8. 上线验收清单

```bash
# 1) 检查后端健康与 MySQL / Redis 连通性（应返回 HTTP 200 及 db/redis ready）
curl -sS http://127.0.0.1:7701/api/v1/health/ready
echo ""

# 2) 检查通过 Nginx 代理访问接口与前端首页
curl -I http://127.0.0.1/
curl -sS http://127.0.0.1/api/v1/health
echo ""
```

随后在浏览器访问 `http://<内网服务器IP>`（或自定义的 Nginx 端口）：
1. 使用 `admin` 登录控制台，确认页面刷新后会话不丢失（验证 Refresh Cookie 生效）；
2. 进入 **系统管理 → 节点监控**，确认出现 `online` 且带 `Leader` 标记的调度节点；
3. 新建一条 `command` 测试任务，执行命令填写 `/opt/exile-job/.venv/bin/python -u /opt/exile-job/examples/demo_metric_job.py`，点击 **保存并立即试跑**，确认日志终端逐行实时输出且 `exit_code=0`；
4. 验证重启自启：`sudo systemctl restart exile-job-api` 后再次检查 `/api/v1/health/ready` 与节点状态。

---

## 9. 遗漏补充与内网生产避坑指南

以下是首次在 Ubuntu 18.04 内网服务器部署时最容易踩坑、但容易遗漏的事项，已为你一并处理或列出应对方法：

1. **Ubuntu 18.04 `glibc 2.27` 兼容性坑（已自动避开）**：
   - `uv.lock` 中原本包含 PostgreSQL 驱动 `asyncpg==0.32.0`，该包仅提供 `manylinux_2_28`（要求 `glibc >= 2.28`），在 Ubuntu 18.04 上直接离线安装会报错。
   - 本次生成的 `deploy/requirements-prod.txt` 和离线 wheel 包已自动剔除 `asyncpg`（生产使用 MySQL `asyncmy`），其余 47 个库全部经过 `glibc <= 2.27` 与依赖闭环校验。
2. **业务脚本的虚拟环境与运行账号权限**：
   - 你原有的定时脚本（如 `metric_update.py`）依赖各自独立的第三方库（如 `requests`、`pymysql` 等）。在平台配置 `command` 任务时，**执行命令应填写该业务工程自己虚拟环境的 Python 绝对路径**（例如 `/opt/your-proj/.venv/bin/python -u metric_update.py`）并填写对应 `cwd`，不要与 `/opt/exile-job/.venv` 混用。
   - 确认 `exile-job-api.service` 中的 `User=` 账号对这些业务脚本目录、日志目录及目标数据库/内网接口拥有读写和执行权限。
3. **HTTP 与 HTTPS 下的登录态 Cookie 坑**：
   - 内网若直接用 `http://<IP>` 访问，`.env.production` 必须保持 `AUTH_REFRESH_COOKIE_SECURE=False`；一旦改成 `True` 而未启用 HTTPS，浏览器会拒收 `ej_refresh_token` Cookie，导致刷新页面即掉登录。
4. **内网 HTTP 任务 SSRF 防护开关**：
   - 生产默认 `EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK=False` 会拦截所有私网 IP（`10.x`、`172.16-31.x`、`192.168.x`、`127.0.0.1`）的 HTTP 任务回调。若你的 HTTP 任务要调内网接口，请务必在 `.env.production` 中显式改为 `True`。
5. **历史执行记录与日志定期清理（防磁盘打满）**：
   - 平台内置了白名单清理函数 `cleanup_history_task`（按 `.env.production` 中的 `RETENTION_RUN_DAYS=30`、`RETENTION_LOG_DAYS=14`、`RETENTION_DELIVERY_DAYS=30` 清理历史表数据）。
   - 建议上线后立即在控制台创建一个每天凌晨 `03:30` 执行的 `builtin` 类型任务，选择 `cleanup_history_task`，避免长期运行导致 `ej_job_run_logs` 表膨胀。
6. **Nginx 端口与系统防火墙最小暴露**：
   - FastAPI 仅绑定 `127.0.0.1:7701`，不对外网/局域网直接暴露；仅通过防火墙（如 `ufw allow 80/tcp`）放行 Nginx 端口。
7. **Swagger `/docs` 离线外链问题**：
   - 生产环境建议保持 `DOCS_ENABLE=False`（既安全又避免无外网时 Swagger UI 加载不到 `cdn.jsdelivr.net` 资源）。
8. **后续离线发版（纯代码 / 新增依赖）与快速回滚步骤**：
   - **场景 A：纯代码更新（未新增 Python 依赖，1 秒出包、仅传 ~0.6 MB）**
     ```bash
     # 1) 在有外网的开发机打包（自动生成当天目录 release/YYYYMMDD_vX.Y.Z/）
     npm --prefix web run build
     .venv/bin/python deploy/build_offline_bundle.py --app-only

     # 2) 内网服务器备份数据库后覆盖代码（务必加 --exclude 保护生产 .env.production！）
     mysqldump -u exile_job -p exile_job > /tmp/exile_job_backup_$(date +%F_%H%M).sql
     sudo tar -xzf /tmp/exile-job-release/YYYYMMDD_vX.Y.Z/exile-job-app-vX.Y.Z.tar.gz \
       --exclude='.env.production' -C /opt/exile-job
     cd /opt/exile-job
     FAST_API_ENV=production .venv/bin/alembic upgrade head
     sudo systemctl restart exile-job-api
     ```
   - **场景 B：新增或升级 Python 依赖库（自动生成极小增量库包）**
     ```bash
     # 1) 在有外网的开发机基于上一次发布目录生成增量包（同时保留全量包）
     npm --prefix web run build
     .venv/bin/python deploy/build_offline_bundle.py --skip-python --since release/20261216_v0.1.0

     # 2) 内网服务器仅拷贝当次目录中的 app 包 + wheels-delta 增量包并离线安装
     tar -xzf /tmp/exile-job-release/YYYYMMDD_vX.Y.Z/exile-job-wheels-delta-ubuntu18-x86_64-cp312.tar.gz \
       -C /tmp/exile-job-release/YYYYMMDD_vX.Y.Z/
     cd /opt/exile-job
     .venv/bin/pip install --no-index \
       --find-links=/tmp/exile-job-release/YYYYMMDD_vX.Y.Z/exile-job-wheels-delta/wheels \
       -r /tmp/exile-job-release/YYYYMMDD_vX.Y.Z/exile-job-wheels-delta/requirements-delta.txt
     # 随后按场景 A 覆盖 app 包、执行 alembic upgrade head 并重启服务
     ```
   - **场景 C：快速回滚**
     ```bash
     # 重新解压上一日期目录的 app 包（保留 .env.production），重启服务即可回退代码与前端
     sudo tar -xzf /tmp/exile-job-release/20261216_v0.1.0/exile-job-app-v0.1.0.tar.gz \
       --exclude='.env.production' -C /opt/exile-job
     sudo systemctl restart exile-job-api
     ```
