# exile-job 首次上线保姆级部署手册（Linux x86_64 离线内网｜通用适配 Debian 12 / CentOS 7.9）

> 这份文档专为 **Linux x86_64 首次内网离线部署**编写：**一套通用离线包（`exile-job-wheels-linux-x86_64-cp312.tar.gz` + `runtime/`）同时兼容 Debian 12 bookworm (`glibc 2.36`) 和 CentOS 7.9 (`glibc 2.17`)**，打包一次即可部署到两类服务器。
>
> **和 `zwy-task` 同机部署提示**：请**先按本文装好 `exile-job`**。过程中会把公用的 Python 3.12（`/opt/python3.12` + `/usr/local/bin/python3.12`）和 `uv`（`/usr/local/bin/uv`）一次性装到宿主机全局环境，后面装 `zwy-task` 时直接复用这套即可，不用重复装第二遍。
>
> **部署目录说明**：下文统一以 `/opt/exile-job` 为例；如果你习惯部署在 `/srv/exile-job`，只需把下文命令、`deploy/nginx/exile-job.conf` 中的 `root` 以及 `deploy/systemd/exile-job-api.service` 中的 `WorkingDirectory`/`ExecStart` 同步改成 `/srv/exile-job` 即可。

---

## 先花 30 秒看懂：服务器上会跑哪些东西？

1. **Nginx（默认 80 端口，可改 8080）**：负责把前端网页展示给浏览器，顺便把 `/api/` 接口请求转发给本机的后端（前端已经提前打包进 `web/dist/`，服务器**不用装 Node.js**）。
2. **`exile-job-api` 后台服务（只监听本机 `127.0.0.1:7701`）**：由系统自带的 `systemd` 托管，自带开机自启和挂了自动重启（**不用装 Supervisor**）。首次上线采用「单进程一体化模式」，API 接口和定时调度器在同一个进程里运行，最稳最省心。
3. **MySQL / MariaDB + Redis**：服务器原本的数据库和缓存服务。
4. **你打包出来的 `release/` 里，两个文件夹分别是干嘛的？**
   - `release/runtime/`：**免安装的 Python 3.12.13（`glibc 2.17` 预编译）+ 静态链接 `uv`**（直接解压就能在 Debian 12 / CentOS 7.9 上运行，完全不影响系统自带 Python）。
   - `release/ej_20261221_v0.1.0/`：**本次工程代码 + 前端静态页 + 47 个离线 Python 依赖库**（默认 `linux` 通用包按 `manylinux2014` / `glibc <= 2.17` / `GLIBCXX <= 3.4.19` 基线校验，一套包通吃 Debian 12 与 CentOS 7.9；以后换日期打包时，把命令里的 `ej_20261221_v0.1.0` 替换成实际目录名即可）。

---

## 打包命令速查（在有外网的开发机执行，已打包可跳过）

```bash
cd /Users/yangyuexiong/Desktop/exile-job

# 0) 每次改动过前端页面时，先重新构建前端静态产物 web/dist
npm --prefix web run build

# 1) 首次全量打包（默认 --target linux 通用包，同时兼容 Debian 12 与 CentOS 7.9）
uv run python deploy/build_offline_bundle.py

# 2) 跳过 runtime（服务器已装过 Python 3.12 + uv 时使用，推荐）
uv run python deploy/build_offline_bundle.py --skip-python

# 3) 可选：按需指定特定发行版基线（仅在未来引入 Debian 12 专属库时才需要用 --target debian12）
uv run python deploy/build_offline_bundle.py --skip-python --target debian12
uv run python deploy/build_offline_bundle.py --skip-python --target centos7

# 4) 后续纯代码更新（1 秒完成，只打干净代码与前端 dist 包）
uv run python deploy/build_offline_bundle.py --app-only --tag ej_20261225_v0.1.1

# 5) 后续新增/升级了第三方库时，对比历史目录生成增量库包
uv run python deploy/build_offline_bundle.py --skip-python --since release/ej_20261221_v0.1.0 --tag ej_20261230_v0.2.0
```

---

## 首次部署：按顺序做完这 7 步

### 第 1 步：把打包文件传到内网服务器

在服务器上先建一个临时存放目录 `/tmp/exile-job-release`：

```bash
mkdir -p /tmp/exile-job-release
```

用你平时传文件的方式（SFTP / FinalShell / Xftp / `scp` 等），把开发机 `exile-job/release/` 里的 **`runtime/`** 和 **`ej_20261221_v0.1.0/`** 这 2 个文件夹传进去。

传完后在服务器上看一眼，确认文件都在：

```bash
ls -lh /tmp/exile-job-release/runtime /tmp/exile-job-release/ej_20261221_v0.1.0
```

**看到什么算成功**：
- `runtime/` 下能看到 `python-3.12.13-linux-x86_64-glibc217.tar.gz` 和 `uv-0.11.16-x86_64-unknown-linux-musl.tar.gz`。
- `ej_20261221_v0.1.0/` 下能看到 `exile-job-app-v0.1.0.tar.gz` 和 `exile-job-wheels-linux-x86_64-cp312.tar.gz`。

---

### 第 2 步：检查时区并在 MySQL 里建好空库

**这一步在干嘛**：确保服务器时间是北京时间（定时任务 Cron 依赖它），并在 MySQL / MariaDB 里给 `exile-job` 建好存放任务和日志的数据库。

#### 2.1 检查服务器时区与基础服务

```bash
# 1) 确认时区是 Asia/Shanghai（如果不是，执行下面注释那行改过来）
timedatectl | grep "Time zone"
# sudo timedatectl set-timezone Asia/Shanghai

# 2) 确认 MySQL/MariaDB、Redis、Nginx 都在运行（兼容 Debian 12 与 CentOS 7.9 服务名）
systemctl status mariadb --no-pager || systemctl status mysql --no-pager || systemctl status mysqld --no-pager
systemctl status redis-server --no-pager || systemctl status redis --no-pager || true
nginx -v
```

#### 2.2 登录 MySQL 创建数据库和账号

执行 `mysql -u root -p` 进入 MySQL 命令行，粘贴下面 4 条 SQL（**把密码替换成你自己的强密码并记住**）：

```sql
CREATE DATABASE IF NOT EXISTS `exile_job`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'exile_job'@'127.0.0.1' IDENTIFIED BY '请替换为你的MySQL密码';
GRANT ALL PRIVILEGES ON `exile_job`.* TO 'exile_job'@'127.0.0.1';
FLUSH PRIVILEGES;
```

（如果你打算直接用服务器现有的 MySQL 账号，只执行第一条 `CREATE DATABASE` 即可。）

---

### 第 3 步：解压代码、在宿主机装好 Python 3.12 + `uv`，并离线装完 47 个库

**这一步在干嘛**：把代码放到 `/opt/exile-job`（或 `/srv/exile-job`），把免编译的 Python 3.12 和 `uv` 装到宿主机全局（不覆盖系统自带 Python，后面 `zwy-task` 也直接复用这套），再建好专属虚拟环境 `.venv` 并把 47 个离线依赖库一次性装完。

```bash
# 1) 解压工程代码（内含后端源码 + 已编译的前端 web/dist + deploy 配置）
sudo mkdir -p /opt/exile-job
sudo tar -xzf /tmp/exile-job-release/ej_20261221_v0.1.0/exile-job-app-v0.1.0.tar.gz -C /opt/exile-job

# 2) 解压免编译 Python 3.12 到宿主机公共目录 /opt/python3.12，并链接到 /usr/local/bin
sudo mkdir -p /opt/python3.12
sudo tar -xzf /tmp/exile-job-release/runtime/python-3.12.13-linux-x86_64-glibc217.tar.gz \
  -C /opt/python3.12 --strip-components=1
sudo ln -sf /opt/python3.12/bin/python3.12 /usr/local/bin/python3.12
sudo ln -sf /opt/python3.12/bin/pip3.12 /usr/local/bin/pip3.12

# 3) 安装静态版 uv / uvx 到宿主机 /usr/local/bin（全局可用）
sudo tar -xzf /tmp/exile-job-release/runtime/uv-0.11.16-x86_64-unknown-linux-musl.tar.gz \
  -C /usr/local/bin --strip-components=1

# 4) 给 exile-job 创建独立虚拟环境 .venv
cd /opt/exile-job
sudo python3.12 -m venv .venv

# 5) 解压 47 个离线依赖库并离线安装（--no-index 表示严禁联网）
tar -xzf /tmp/exile-job-release/ej_20261221_v0.1.0/exile-job-wheels-linux-x86_64-cp312.tar.gz \
  -C /tmp/exile-job-release/ej_20261221_v0.1.0/

sudo .venv/bin/pip install --no-index \
  --find-links=/tmp/exile-job-release/ej_20261221_v0.1.0/exile-job-wheels/wheels \
  -r deploy/requirements-prod.txt
```

> **系统 Python 安全提示**：
> - **Debian 12**：**严禁**覆盖 `/usr/bin/python3`（系统自带 Python 3.11 绑定了 `apt` 等工具且受 PEP 668 保护）。
> - **CentOS 7.9**：**严禁**覆盖 `/usr/bin/python`（系统自带 Python 2.7 绑定了 `yum`、`firewall-cmd`）。
> - 只建立 `/usr/local/bin/python3.12` 并让每个项目使用各自 `.venv` 是两类系统都最稳妥的做法。

#### 检查 Python 环境是否装好

```bash
python3.12 --version
uv --version
/opt/exile-job/.venv/bin/python -c "import fastapi, uvicorn, sqlalchemy, greenlet, asyncmy, redis, cryptography, bcrypt, alembic; print('PYTHON_ENV_OK')"
```

**看到什么算成功**：依次打印 `Python 3.12.13`、`uv 0.11.16`、`PYTHON_ENV_OK` 且没有任何报错！

---

### 第 4 步：生成安全密钥，并填写生产配置文件 `.env.production`

**这一步在干嘛**：生成两个加密密钥，把 MySQL / Redis 地址填进 `/opt/exile-job/.env.production`。

#### 4.1 先生成两个随机密钥

```bash
cd /opt/exile-job
.venv/bin/python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48))"
.venv/bin/python -c "from cryptography.fernet import Fernet; print('CRYPTO_MASTER_KEY=' + Fernet.generate_key().decode())"
```

> **务必把这两行复制保存到一个安全的地方！** 尤其是 `CRYPTO_MASTER_KEY`，它用来加密存进数据库的凭据和告警 Webhook，**以后绝对不能丢、也不能随便改**，否则已经录入的密码会解不开。

#### 4.2 编辑 `/opt/exile-job/.env.production`

打开配置文件：

```bash
sudo vim /opt/exile-job/.env.production
```

直接复制下面整份内容覆盖进去，**你只需要改标了 `⬅️ 必改` 的 3~4 处，其余全部照抄不用动**：

```ini
ENV=production
DEBUG=False
DOCS_ENABLE=False

# ⬅️ 必改：粘贴 4.1 生成的两行密钥
SECRET_KEY=请替换为刚才生成的SECRET_KEY
CRYPTO_MASTER_KEY=请替换为刚才生成的CRYPTO_MASTER_KEY

# 后端只监听本机 7701，外面统一走 Nginx 访问
RUN_HOST=127.0.0.1
RUN_PORT=7701
SENSITIVE_HEADERS=authorization,cookie,set-cookie,x-api-key

ALLOW_ORIGINS=["*"]
ALLOW_CREDENTIALS=False
ALLOW_METHODS=["*"]
ALLOW_HEADERS=["*"]

# ⬅️ 必改：填你第 2 步建好的 MySQL 账号密码
DB_BACKEND=mysql
MYSQL_HOSTNAME=127.0.0.1
MYSQL_PORT=3306
MYSQL_USERNAME=exile_job
MYSQL_PASSWORD=请替换为MySQL密码
MYSQL_DATABASE=exile_job

# ⬅️ 按实际改：如果本机有 Redis 保持 True（有密码填 REDIS_PWD）；若没装 Redis 改成 False
REDIS_ENABLED=True
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_PWD=
REDIS_DB=0
DECODE_RESPONSES=True

# 首次上线采用单进程一体化部署（API + 调度器一起跑），保持 True
SCHEDULER_ENABLED=True

# 关键：内网直接用 http://IP 访问时必须保持 False（只有配了 HTTPS 才改 True）
AUTH_REFRESH_COOKIE_SECURE=False

# 关键：允许 HTTP 任务请求内网 IP（10.x / 172.16.x / 192.168.x）
EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK=True
EXECUTOR_COMMAND_ALLOWED_CWDS=[]
```

保存退出后收紧文件权限：

```bash
sudo chmod 600 /opt/exile-job/.env.production
```

---

### 第 5 步：自动建表 + 创建管理员账号

**这一步在干嘛**：往刚建好的 MySQL `exile_job` 库里自动建 13 张 `ej_*` 表，并创建一个用来登录网页后台的超级管理员账号。

> **注意**：在命令行跑生产维护命令时，前面必须带上 `FAST_API_ENV=production`（不带的话会误读本地开发配置）。

```bash
cd /opt/exile-job

# 1) 自动创建全部 13 张 ej_* 数据表
sudo FAST_API_ENV=production .venv/bin/alembic upgrade head

# 2) 核对表结构无异常
sudo FAST_API_ENV=production .venv/bin/alembic check

# 3) 创建超级管理员账号（密码至少 8 位，请改成你自己的强密码）
sudo FAST_API_ENV=production .venv/bin/python scripts/init_admin.py \
  --username admin \
  --password '请替换为管理员强密码'
```

**看到什么算成功**：`alembic upgrade head` 正常执行完毕、`alembic check` 输出 `No new upgrade operations detected.`、`init_admin.py` 提示管理员创建成功。

---

### 第 6 步：配好 Nginx 网页入口 + 防火墙/SELinux 放行 + 启动后台服务

**这一步在干嘛**：把现成的 Nginx 配置放到 `/etc/nginx/conf.d/`（Debian 12 与 CentOS 7.9 都会自动加载该目录），按发行版做好端口/SELinux 放行，再用 `systemd` 启动常驻后台服务。

#### 6.1 启用 Nginx 配置（Debian 12 / CentOS 7.9 通用）

```bash
# 1) 复制配置到 /etc/nginx/conf.d/
sudo cp /opt/exile-job/deploy/nginx/exile-job.conf /etc/nginx/conf.d/exile-job.conf

# 2) 按实际需要调整 server_name / root（如 /srv/exile-job/web/dist 或 /opt/exile-job/web/dist）与端口
sudo vim /etc/nginx/conf.d/exile-job.conf

# 3) Debian 12 提示：如果使用 80 端口且与默认欢迎页冲突，移除 default 软链
# sudo rm -f /etc/nginx/sites-enabled/default

# 4) 检查语法并启动/重载 Nginx
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
```

#### 6.2 防火墙与 SELinux 放行（按实际系统二选一）

- **Debian 12**：默认未开启 SELinux；若启用了 `ufw`，放行端口即可：
  ```bash
  sudo ufw status 2>/dev/null || true
  # 如处于 active 状态：
  # sudo ufw allow 80/tcp   # 若改用 8080 端口则写 8080/tcp
  ```
- **CentOS 7.9**：检查 SELinux 与 `firewalld`：
  ```bash
  # 1) 若 getenforce 输出 Enforcing，放行 Nginx 反代与静态目录读取
  getenforce
  # sudo setsebool -P httpd_can_network_connect 1
  # sudo chcon -Rt httpd_sys_content_t /opt/exile-job/web/dist   # 如部署在 /srv/exile-job 请改为对应路径

  # 2) 若 firewalld 正在运行，放行 80 端口（改用 8080 时换成 --add-port=8080/tcp）
  systemctl is-active firewalld && {
    sudo firewall-cmd --permanent --add-service=http
    sudo firewall-cmd --reload
  }
  ```

#### 6.3 启动 `exile-job` 后台服务并设为开机自启

```bash
sudo cp /opt/exile-job/deploy/systemd/exile-job-api.service /etc/systemd/system/
# 如果你部署在 /srv/exile-job 而非 /opt/exile-job，记得先编辑 WorkingDirectory 与 ExecStart：
# sudo vim /etc/systemd/system/exile-job-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now exile-job-api
sudo systemctl status exile-job-api --no-pager
```

**看到什么算成功**：`nginx -t` 显示 `syntax is ok / test is successful`，`systemctl status exile-job-api` 显示绿色的 **`active (running)`**。

---

### 第 7 步：验收上线成功（+ 开启日志定期清理）

#### 7.1 先在服务器跑 2 条命令自检

```bash
# 1) 检查后端 + MySQL + Redis 全部就绪（看到 ready / ok 即正常）
curl -sS http://127.0.0.1:7701/api/v1/health/ready; echo ""

# 2) 检查通过 Nginx 访问前端和接口是否正常
curl -I http://127.0.0.1/ | head -n 1
curl -sS http://127.0.0.1/api/v1/health; echo ""
```

#### 7.2 打开浏览器完成最终验收

在浏览器访问 `http://<内网服务器IP>`（如果第 6.1 步改了端口就访问 `http://<内网服务器IP>:8080`）：

1. 用第 5 步创建的 `admin` 账号登录，**按一下 F5 刷新页面**，确认不会掉登录。
2. 点左侧 **「系统管理 → 节点监控」**，确认能看到一个状态为 `online` 且带 **`Leader`** 标记的节点。
3. 试跑一条自带测试任务：新建一个 `command` 任务，命令填 `/opt/exile-job/.venv/bin/python -u /opt/exile-job/examples/demo_metric_job.py`，点 **保存并立即试跑**，确认日志抽屉能逐行实时打印且退出码为 `0`。
4. **强烈建议顺手建 1 个内置清理任务（防日志越积越多撑爆磁盘）**：
   - 新建任务 -> 执行器类型选 **`builtin`** -> 函数选 **`cleanup_history_task`** -> Cron 填 **`30 3 * * *`**（每天凌晨 3:30 自动清理过期历史记录与日志）。

**到这里，`exile-job` 就已经全部部署并上线成功了！** 接下来直接按照 `zwy-task` 的 `DEPLOY_LINUX_OFFLINE.md` 把业务脚本放上来并配进网页即可。

---

## 附录：以后维护时才需要看的内容（首次部署可先跳过）

### A. 日常重启与查看日志

```bash
sudo systemctl restart exile-job-api          # 改完配置或发版后重启
sudo systemctl stop exile-job-api             # 停止服务
sudo systemctl status exile-job-api           # 查看是否在运行
sudo journalctl -u exile-job-api -f -n 100    # 实时滚动查看最近 100 行日志
```

### B. 以后只改了代码，怎么快速更新与回滚？

1. 在有外网的开发机（重新编译前端 + 1 秒只打代码包，仅 ~0.6 MB）：
   ```bash
   npm --prefix web run build
   uv run python deploy/build_offline_bundle.py --app-only --tag ej_20261225_v0.1.1
   ```
2. 把新 `exile-job-app-v0.1.1.tar.gz` 传到服务器，**先备份库，再解压（务必带 `--exclude='.env.production'` 保护生产密码！）**：
   ```bash
   mysqldump -u exile_job -p exile_job > /tmp/exile_job_backup_$(date +%F_%H%M).sql
   sudo tar -xzf /tmp/exile-job-release/ej_20261225_v0.1.1/exile-job-app-v0.1.1.tar.gz \
     --exclude='.env.production' -C /opt/exile-job
   cd /opt/exile-job
   sudo FAST_API_ENV=production .venv/bin/alembic upgrade head
   sudo systemctl restart exile-job-api
   ```
3. 如需回滚代码：把上面 `tar -xzf` 换成上一日期目录的 `exile-job-app-*.tar.gz`（同样加 `--exclude='.env.production'`），再 `sudo systemctl restart exile-job-api` 即可。

### C. 以后新加了 Python 依赖库，怎么离线增量更新？

1. 在开发机对比上次发布目录，自动生成增量依赖包（默认 `--target linux` 自动校验所有新增库兼容 Debian 12 与 CentOS 7.9）：
   ```bash
   npm --prefix web run build
   uv run python deploy/build_offline_bundle.py --skip-python --since release/ej_20261221_v0.1.0 --tag ej_20261230_v0.2.0
   ```
2. 把新代码包和 `exile-job-wheels-delta-linux-x86_64-cp312.tar.gz` 传到服务器：
   ```bash
   tar -xzf /tmp/exile-job-release/ej_20261230_v0.2.0/exile-job-wheels-delta-linux-x86_64-cp312.tar.gz \
     -C /tmp/exile-job-release/ej_20261230_v0.2.0/
   cd /opt/exile-job
   sudo .venv/bin/pip install --no-index \
     --find-links=/tmp/exile-job-release/ej_20261230_v0.2.0/exile-job-wheels-delta/wheels \
     -r /tmp/exile-job-release/ej_20261230_v0.2.0/exile-job-wheels-delta/requirements-delta.txt
   ```
   随后按附录 B 覆盖代码包、跑 `alembic upgrade head` 并重启即可。

### D. 以后任务量大了，怎么切多 Worker + 独立调度进程？

1. 在 `/opt/exile-job/.env.production` 里把 `SCHEDULER_ENABLED=True` 改成 `False`，并确认 `REDIS_ENABLED=True`；
2. 编辑 `/etc/systemd/system/exile-job-api.service`，把 `--workers 1` 改成 `--workers 4`；
3. 启用独立调度进程：
   ```bash
   sudo cp /opt/exile-job/deploy/systemd/exile-job-scheduler.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl restart exile-job-api
   sudo systemctl enable --now exile-job-scheduler
   ```

### E. 可选校验与 Debian 12 / CentOS 7.9 常见踩坑一句话排查

- **可选：拷贝后校验文件有没有传坏**：
  ```bash
  (cd /tmp/exile-job-release/runtime && sha256sum -c SHA256SUMS.txt)
  (cd /tmp/exile-job-release/ej_20261221_v0.1.0 && sha256sum -c SHA256SUMS.txt)
  ```

| 现象 / 报错 | 原因 | 解决方法 |
| --- | --- | --- |
| Debian 12 访问 80 端口显示 Nginx 默认欢迎页 | `/etc/nginx/sites-enabled/default` 抢占了 80 端口 | 执行 `sudo rm -f /etc/nginx/sites-enabled/default && sudo systemctl reload nginx` |
| CentOS 7 访问 `/api/` 返回 `502 Bad Gateway`，但本机 `curl 127.0.0.1:7701` 正常 | CentOS 7 开启了 SELinux 拦截 Nginx 反代连接 | 执行 `sudo setsebool -P httpd_can_network_connect 1` |
| 访问网页返回 `403 Forbidden` | Nginx 进程用户无权读取静态目录，或 CentOS 7 SELinux 拦截 | 检查目录上层 `+x` 权限；CentOS 7 额外执行 `sudo chcon -Rt httpd_sys_content_t <你的web/dist路径>` |
| 本机 `curl 127.0.0.1` 正常，外部浏览器打不开 | 防火墙未放行端口 | Debian 12：`sudo ufw allow 80/tcp`；CentOS 7：`sudo firewall-cmd --permanent --add-service=http && sudo firewall-cmd --reload` |
| 登录成功后一刷新页面就退回登录页 | 用 `http://IP` 访问但 `.env.production` 把 `AUTH_REFRESH_COOKIE_SECURE` 设成了 `True` | 改为 `AUTH_REFRESH_COOKIE_SECURE=False` 并重启服务（只有启用 HTTPS 才改 `True`） |
| 跑 HTTP 类型任务调内网 IP 报错被拦截 | SSRF 防护默认拦截私网 IP | `.env.production` 中确认 `EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK=True` 并重启 |
| 执行 `alembic` 或 `init_admin.py` 建到了本地 SQLite 没进 MySQL | 命令前面忘了加 `FAST_API_ENV=production` | 务必写成 `sudo FAST_API_ENV=production .venv/bin/alembic upgrade head` |
| 实时日志抽屉卡到任务结束才一次性刷出 | Nginx 没用工程自带的 `deploy/nginx/exile-job.conf` 或漏了 `proxy_buffering off` | 确认 `/api/v1/runs/.+/logs/stream` 段已关闭缓冲，且业务命令带了 `python -u` |
| 为什么锁定 `greenlet==3.2.5` 且剔除 `asyncpg` | 为让一套离线包同时兼容 Debian 12 (`glibc 2.36`) 与 CentOS 7.9 (`glibc 2.17`)，`greenlet==3.2.5` 提供通用 `manylinux2014`；生产用 MySQL (`asyncmy`) 无需 `asyncpg` | 打包脚本默认 `--target linux` 自动校验全量 ELF ABI；如需仅针对 Debian 12 放宽基线可传 `--target debian12` |
