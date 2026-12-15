# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:04:31
# @Author  : yangyuexiong
# @File    : config.py

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from loguru import logger
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.enums import Environment

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENV = Environment.DEVELOPMENT.value
ENV_FILE_ENV_VAR = "ENV_FILE"
ENV_FILE_MAP = {
    Environment.DEVELOPMENT.value: ".env.development",
    Environment.TEST.value: ".env.test",
    Environment.STAGING.value: ".env.staging",
    Environment.PRODUCTION.value: ".env.production",
}


def normalize_env(env: str | None) -> str:
    """将环境名称或别名规范化为受支持的配置环境。"""
    value = (env or "").strip().lower()
    mapping = {
        "dev": Environment.DEVELOPMENT.value,
        "development": Environment.DEVELOPMENT.value,
        "test": Environment.TEST.value,
        "testing": Environment.TEST.value,
        "prod": Environment.PRODUCTION.value,
        "production": Environment.PRODUCTION.value,
        "stage": Environment.STAGING.value,
        "staging": Environment.STAGING.value,
    }
    return mapping.get(value, value or DEFAULT_ENV)


def resolve_env_files(env_name: str) -> list[Path]:
    """按优先级装载环境配置，开发者本地配置最后覆盖。"""
    if env_name not in ENV_FILE_MAP:
        raise ValueError(f"Unsupported ENV: {env_name}")

    paths: list[Path] = []

    explicit = os.getenv(ENV_FILE_ENV_VAR)
    if explicit:
        explicit_path = Path(explicit)
        if not explicit_path.is_absolute():
            explicit_path = BASE_DIR / explicit_path
        if explicit_path.exists():
            paths.append(explicit_path)
        else:
            raise FileNotFoundError(f"{ENV_FILE_ENV_VAR} 指定的文件不存在: {explicit_path}")

    base_env = BASE_DIR / ".env"
    if base_env.exists():
        paths.append(base_env)

    env_specific = BASE_DIR / ENV_FILE_MAP[env_name]
    if env_specific.exists():
        paths.append(env_specific)

    local_env = BASE_DIR / ".env.development.local"
    if env_name == Environment.DEVELOPMENT.value and local_env.exists():
        paths.append(local_env)

    if paths:
        return paths

    raise FileNotFoundError(f"未找到配置文件，请创建 {ENV_FILE_MAP.get(env_name)} 或设置 {ENV_FILE_ENV_VAR}")


BASE_SETTINGS_CONFIG = SettingsConfigDict(env_file_encoding="utf-8", case_sensitive=False, extra="ignore")


class BaseConfig(BaseSettings):
    """应用全局配置模型。"""

    model_config = BASE_SETTINGS_CONFIG

    DOCS_TITLE: str = "exile-job"
    DOCS_DESCRIPTION: str = "exile-job 定时任务管理平台 API"
    DOCS_SUMMARY: str = "I hope every day is fulfilling, and everything follows best practices."
    DOCS_VERSION: str = "1.0.0"
    DOCS_OPENAPI_URL: str = "/api/v1/openapi.json"
    DOCS_ENABLE: bool = True

    APP_NAME: str = "exile-job"
    ENV: str = "development"
    DB_BACKEND: str = "sqlite"
    SECRET_KEY: str = "change-me"
    DEBUG: bool = True
    RUN_HOST: str = "0.0.0.0"
    RUN_PORT: int = 8000

    ALLOW_ORIGINS: list[str] = ["*"]
    ALLOW_CREDENTIALS: bool = False
    ALLOW_METHODS: list[str] = ["*"]
    ALLOW_HEADERS: list[str] = ["*"]

    MYSQL_HOSTNAME: str = "127.0.0.1"
    MYSQL_USERNAME: str = "root"
    MYSQL_PASSWORD: str = "password"
    MYSQL_PORT: int = 3306
    MYSQL_DATABASE: str = "exile_job"

    POSTGRESQL_HOSTNAME: str = "127.0.0.1"
    POSTGRESQL_USERNAME: str = "postgres"
    POSTGRESQL_PASSWORD: str = "password"
    POSTGRESQL_PORT: int = 5432
    POSTGRESQL_DATABASE: str = "exile_job"

    SQLITE_DATABASE: str = "exile_job.db"

    REDIS_HOST: str = "127.0.0.1"
    REDIS_PORT: int = 6379
    REDIS_PWD: str = ""
    REDIS_DB: int = 0
    REDIS_ENABLED: bool = False
    DECODE_RESPONSES: bool = True

    SENSITIVE_HEADERS: str = "authorization,cookie,set-cookie,x-api-key"

    SCHEDULER_ENABLED: bool = False
    SCHEDULER_LOCK_TTL: int = 60
    SCHEDULER_LOCK_FILE: str | None = None
    SCHEDULER_POLL_INTERVAL_SECONDS: float = 1.0
    SCHEDULER_BATCH_SIZE: int = 50
    SCHEDULER_MISFIRE_GRACE_SECONDS: int = 60
    SCHEDULER_NOTIFY_CHANNEL: str = "exile_job:scheduler:wakeup"
    SCHEDULER_HEARTBEAT_INTERVAL_SECONDS: int = 15
    SCHEDULER_STALE_NODE_SECONDS: int = 60

    AUTH_ACCESS_TOKEN_EXPIRE_SECONDS: int = 7200
    AUTH_REFRESH_TOKEN_EXPIRE_SECONDS: int = 2592000
    AUTH_REFRESH_COOKIE_NAME: str = "ej_refresh_token"
    AUTH_REFRESH_COOKIE_SECURE: bool = False
    AUTH_BOOTSTRAP_ADMIN_USERNAME: str = "admin"
    AUTH_BOOTSTRAP_ADMIN_PASSWORD: str = ""

    EXECUTOR_MAX_CONCURRENCY: int = 20
    EXECUTOR_DEFAULT_TIMEOUT_SECONDS: int = 60
    EXECUTOR_MAX_TIMEOUT_SECONDS: int = 3600
    EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK: bool = True
    EXECUTOR_HTTP_MAX_RESPONSE_BYTES: int = 65536
    EXECUTOR_LOG_MAX_CHUNK_BYTES: int = 16384
    EXECUTOR_LOG_MAX_TOTAL_BYTES: int = 262144
    EXECUTOR_COMMAND_ENABLED: bool = True
    EXECUTOR_COMMAND_ALLOWED_CWDS: list[str] = []
    EXECUTOR_COMMAND_ALLOW_SHELL: bool = False
    EXECUTOR_COMMAND_KILL_GRACE_SECONDS: int = 5

    CRYPTO_MASTER_KEY: str = ""

    ALERT_HTTP_TIMEOUT_SECONDS: int = 10
    ALERT_DEFAULT_COOLDOWN_SECONDS: int = 300

    RETENTION_RUN_DAYS: int = 30
    RETENTION_LOG_DAYS: int = 14
    RETENTION_DELIVERY_DAYS: int = 30

    @property
    def ENV_NAME(self) -> str:
        """返回当前环境的规范名称。"""
        return normalize_env(self.ENV)

    @property
    def IS_DEV(self) -> bool:
        """判断当前是否为开发环境。"""
        return self.ENV_NAME == Environment.DEVELOPMENT

    @property
    def IS_TEST(self) -> bool:
        """判断当前是否为测试环境。"""
        return self.ENV_NAME == Environment.TEST

    @property
    def IS_PROD(self) -> bool:
        """判断当前是否为生产环境。"""
        return self.ENV_NAME == Environment.PRODUCTION

    @property
    def IS_STAGING(self) -> bool:
        """判断当前是否为预发布环境。"""
        return self.ENV_NAME == Environment.STAGING

    @property
    def MASK_SENSITIVE_HEADERS(self) -> bool:
        """判断当前环境是否需要屏蔽敏感请求头。"""
        return True

    @property
    def redis_url(self) -> str:
        """构建包含解码选项的 Redis 连接地址。"""
        auth = f":{quote(self.REDIS_PWD, safe='')}@" if self.REDIS_PWD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}?decode_responses={self.DECODE_RESPONSES}"

    @property
    def redis_transport_url(self) -> str:
        """构建供传输层使用的 Redis 连接地址。"""
        auth = f":{quote(self.REDIS_PWD, safe='')}@" if self.REDIS_PWD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    @property
    def mysql_url(self) -> str:
        """Mysql连接(同步)"""
        return "mysql://{}:{}@{}:{}/{}".format(
            self.MYSQL_USERNAME,
            quote(self.MYSQL_PASSWORD, safe=""),
            self.MYSQL_HOSTNAME,
            self.MYSQL_PORT,
            self.MYSQL_DATABASE,
        )

    @property
    def mysql_async_url(self) -> str:
        """Mysql连接(异步)"""
        return "mysql+asyncmy://{}:{}@{}:{}/{}".format(
            self.MYSQL_USERNAME,
            quote(self.MYSQL_PASSWORD, safe=""),
            self.MYSQL_HOSTNAME,
            self.MYSQL_PORT,
            self.MYSQL_DATABASE,
        )

    @property
    def pg_url(self) -> str:
        """PostgreSQL(同步)"""
        return "postgres://{}:{}@{}:{}/{}".format(
            self.POSTGRESQL_USERNAME,
            quote(self.POSTGRESQL_PASSWORD, safe=""),
            self.POSTGRESQL_HOSTNAME,
            self.POSTGRESQL_PORT,
            self.POSTGRESQL_DATABASE,
        )

    @property
    def pg_async_url(self) -> str:
        """PostgreSQL(异步)"""
        return "postgresql+asyncpg://{}:{}@{}:{}/{}".format(
            self.POSTGRESQL_USERNAME,
            quote(self.POSTGRESQL_PASSWORD, safe=""),
            self.POSTGRESQL_HOSTNAME,
            self.POSTGRESQL_PORT,
            self.POSTGRESQL_DATABASE,
        )

    @property
    def sqlite_async_url(self) -> str:
        """sqlite(异步)"""
        if self.SQLITE_DATABASE == ":memory:":
            return "sqlite+aiosqlite:///:memory:"
        path = Path(self.SQLITE_DATABASE).expanduser()
        if not path.is_absolute():
            path = BASE_DIR / path
        return f"sqlite+aiosqlite:///{path}"

    @property
    def database_url(self) -> str:
        """数据库连接"""
        backend = (self.DB_BACKEND or "mysql").lower()
        if backend == "mysql":
            return self.mysql_async_url
        if backend in {"postgres", "postgresql"}:
            return self.pg_async_url
        if backend == "sqlite":
            return self.sqlite_async_url
        raise ValueError(f"Unsupported DB_BACKEND: {self.DB_BACKEND}")


@lru_cache
def get_config(env: str | None = None) -> BaseConfig:
    """按环境和本地覆盖文件加载并缓存应用配置。"""
    fast_api_env = normalize_env(env or os.getenv("FAST_API_ENV", DEFAULT_ENV))
    env_files = resolve_env_files(fast_api_env)
    logger.info(f"加载配置: env={fast_api_env}, files={[str(p) for p in env_files]}")
    conf = BaseConfig(_env_file=[str(p) for p in env_files])
    if conf.ENV_NAME != fast_api_env:
        logger.warning(f"ENV 不一致：FAST_API_ENV={fast_api_env}, 配置 ENV={conf.ENV_NAME}")
    return conf
