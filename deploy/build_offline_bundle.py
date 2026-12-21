# -*- coding: utf-8 -*-
# @Time    : 2026-12-16 02:15:00
# @Author  : yangyuexiong
# @File    : build_offline_bundle.py

"""构建 Linux x86_64（通用适配 Debian 12 / CentOS 7.9）按日期分目录的内网离线部署包与增量依赖包。"""

from __future__ import annotations

import argparse
import email
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DEPLOY_DIR = ROOT_DIR / "deploy"
RELEASE_DIR = ROOT_DIR / "release"
RUNTIME_DIR = RELEASE_DIR / "runtime"
LOCK_FILE = ROOT_DIR / "uv.lock"
PYPROJECT_FILE = ROOT_DIR / "pyproject.toml"
REQUIREMENTS_OUT = DEPLOY_DIR / "requirements-prod.txt"

# Astral 预编译独立 CPython 3.12.13（基于 glibc 2.17 构建，原生兼容 Debian 12 / CentOS 7.9 等全部 x86_64 Linux）
STANDALONE_PYTHON_FILENAME = "python-3.12.13-linux-x86_64-glibc217.tar.gz"
STANDALONE_PYTHON_URL = (
    "https://releases.astral.sh/github/python-build-standalone/releases/download/20260510/"
    "cpython-3.12.13%2B20260510-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
)

# Astral 静态链接 Linux x86_64 uv 二进制包（musl 静态编译，零 glibc 依赖，通用兼容 Debian 12 / CentOS 7.9）
UV_VERSION = "0.11.16"
STANDALONE_UV_FILENAME = f"uv-{UV_VERSION}-x86_64-unknown-linux-musl.tar.gz"
STANDALONE_UV_URLS = [
    (
        f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-x86_64-unknown-linux-musl.tar.gz",
        f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-x86_64-unknown-linux-musl.tar.gz.sha256",
    ),
    (
        "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-musl.tar.gz",
        "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-musl.tar.gz.sha256",
    ),
]

# 排除仅开发期工具、Windows 专用包以及仅提供 manylinux_2_28 (glibc>=2.28) 的 PostgreSQL 驱动 asyncpg
EXCLUDED_PACKAGES = {
    "exile-job",
    "pytest",
    "ruff",
    "pluggy",
    "iniconfig",
    "packaging",
    "pygments",
    "asyncpg",
    "win32-setctime",
}

@dataclass(frozen=True)
class TargetProfile:
    """目标 Linux 发行版的 wheel 标签与 ELF ABI 校验基线。"""

    name: str
    archive_tag: str
    label: str
    max_glibc: tuple[int, int]
    max_glibcxx: tuple[int, int, int]
    max_cxxabi: tuple[int, int, int]


TARGET_PROFILES: dict[str, TargetProfile] = {
    "linux": TargetProfile(
        name="linux",
        archive_tag="linux",
        label="Linux x86_64 通用 (Debian 12 / CentOS 7.9, glibc>=2.17 / manylinux2014)",
        max_glibc=(2, 17),
        max_glibcxx=(3, 4, 19),
        max_cxxabi=(1, 3, 7),
    ),
    "centos7": TargetProfile(
        name="centos7",
        archive_tag="centos7",
        label="CentOS 7.9 (x86_64, glibc 2.17 / manylinux2014)",
        max_glibc=(2, 17),
        max_glibcxx=(3, 4, 19),
        max_cxxabi=(1, 3, 7),
    ),
    "debian12": TargetProfile(
        name="debian12",
        archive_tag="debian12",
        label="Debian 12 bookworm (x86_64, glibc 2.36 / GCC 12.2)",
        max_glibc=(2, 36),
        max_glibcxx=(3, 4, 30),
        max_cxxabi=(1, 3, 13),
    ),
}

LEGACY_MANYLINUX_GLIBC: dict[str, tuple[int, int]] = {
    "manylinux1_x86_64": (2, 5),
    "manylinux2010_x86_64": (2, 12),
    "manylinux2014_x86_64": (2, 17),
}

# 国内网络环境下 files.pythonhosted.org 连接重置时的自动镜像回退（仍强制校验 uv.lock SHA-256）
PYPI_FILES_PREFIX = "https://files.pythonhosted.org/packages/"
PYPI_MIRROR_FILES_PREFIX = "https://pypi.tuna.tsinghua.edu.cn/packages/"

APP_ARCHIVE_ITEMS = [
    "app",
    "migrations",
    "scripts",
    "examples",
    "deploy",
    "web/dist",
    "alembic.ini",
    "local_run.py",
    "pyproject.toml",
    "uv.lock",
    ".env.example",
    ".env.production",
    ".env.staging",
    ".env.development",
    "README.md",
    "DEPLOY_LINUX_OFFLINE.md",
    "LICENSE",
]

APP_ARCHIVE_EXCLUDES = [
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "._*",
    "*.db",
    "*.db-shm",
    "*.db-wal",
]


def normalize_pkg_name(name: str) -> str:
    """按 PEP 503 规范化包名，便于依赖核对与版本对比。"""
    return re.sub(r"[-_.]+", "-", name).lower()


def read_project_version() -> str:
    """读取 pyproject.toml 中的项目版本号。"""
    with PYPROJECT_FILE.open("rb") as f:
        data = tomllib.load(f)
    return str(data.get("project", {}).get("version", "0.1.0"))


def _plat_tag_compatible(plat_tag: str, max_glibc: tuple[int, int]) -> bool:
    """判断 wheel 的多平台标签（点分隔）中是否存在兼容目标 glibc 上限的 x86_64 Linux 标签。"""
    for token in plat_tag.split("."):
        if token in LEGACY_MANYLINUX_GLIBC:
            if LEGACY_MANYLINUX_GLIBC[token] <= max_glibc:
                return True
            continue
        match = re.fullmatch(r"manylinux_(\d+)_(\d+)_x86_64", token)
        if match and (int(match.group(1)), int(match.group(2))) <= max_glibc:
            return True
    return False


def select_linux_wheel(pkg: dict, profile: TargetProfile) -> dict:
    """从 uv.lock 的包条目中挑选适配目标 Linux x86_64 + CPython 3.12 的预编译 wheel。"""
    name = pkg["name"]
    version = pkg["version"]
    candidates: list[tuple[int, dict]] = []

    for wheel in pkg.get("wheels", []):
        filename = wheel["url"].rsplit("/", 1)[-1]
        if not filename.endswith(".whl"):
            continue
        parts = filename[:-4].split("-")
        if len(parts) < 5:
            continue
        py_tag, abi_tag, plat_tag = parts[-3], parts[-2], parts[-1]

        py_ok = (
            "py3" in py_tag
            or "cp312" in py_tag
            or (abi_tag == "abi3" and any(tag in py_tag for tag in ("cp37", "cp38", "cp39", "cp310", "cp311", "cp312")))
        )
        if not py_ok:
            continue

        if plat_tag == "any":
            candidates.append((0, wheel))
            continue

        if "x86_64" not in plat_tag or "linux" not in plat_tag or "musllinux" in plat_tag:
            continue

        if _plat_tag_compatible(plat_tag, profile.max_glibc):
            priority = 1 if "cp312" in py_tag else 2
            candidates.append((priority, wheel))

    if not candidates:
        glibc_str = ".".join(str(p) for p in profile.max_glibc)
        raise RuntimeError(f"包 {name}=={version} 缺少兼容 {profile.label} (glibc<={glibc_str}, x86_64, cp312) 的预编译 wheel")

    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def sha256_file(path: Path) -> str:
    """计算文件 SHA-256 十六进制摘要。"""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(url: str, dest: Path, expected_sha256: str | None = None, *, retries: int = 3) -> None:
    """下载文件并在提供摘要时强制校验 SHA-256（支持超时重试与清华 PyPI 镜像回退）。"""
    if dest.exists() and expected_sha256 and sha256_file(dest) == expected_sha256:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)

    urls = [url]
    if url.startswith(PYPI_FILES_PREFIX):
        urls.append(PYPI_MIRROR_FILES_PREFIX + url[len(PYPI_FILES_PREFIX) :])

    last_err: Exception | None = None
    for candidate_url in urls:
        for attempt in range(1, retries + 1):
            try:
                req = urllib.request.Request(candidate_url, headers={"User-Agent": "exile-job-offline-packager/1.0"})
                with urllib.request.urlopen(req, timeout=45) as resp, dest.open("wb") as out:
                    shutil.copyfileobj(resp, out)
                if expected_sha256:
                    actual = sha256_file(dest)
                    if actual != expected_sha256:
                        dest.unlink(missing_ok=True)
                        raise RuntimeError(f"文件校验失败 {dest.name}: 期望 {expected_sha256}，实际 {actual}")
                return
            except Exception as exc:
                last_err = exc
                dest.unlink(missing_ok=True)
                if attempt < retries:
                    print(f"    [retry {attempt}/{retries}] 下载 {dest.name} 失败 ({exc})，重试中...", flush=True)
        if candidate_url != urls[-1]:
            print(f"    [mirror] 切换至国内镜像重试下载 {dest.name} ...", flush=True)
    raise RuntimeError(f"下载 {dest.name} 失败: {last_err}") from last_err


def load_local_wheel_cache(cache_archives: list[Path]) -> dict[str, tuple[Path, str]]:
    """索引本地历史 wheelhouse 压缩包（filename -> (archive_path, member_name)），用于免联网复用。"""
    index: dict[str, tuple[Path, str]] = {}
    for archive in cache_archives:
        if not archive.is_file():
            continue
        try:
            with tarfile.open(archive, "r:gz") as tf:
                for member in tf.getmembers():
                    if member.isfile() and member.name.endswith(".whl"):
                        fname = member.name.rsplit("/", 1)[-1]
                        index.setdefault(fname, (archive, member.name))
        except (tarfile.TarError, OSError):
            continue
    return index


def try_extract_cached_wheel(
    filename: str,
    dest: Path,
    expected_sha256: str | None,
    cache_index: dict[str, tuple[Path, str]],
) -> bool:
    """从本地历史 wheelhouse 中提取指定 wheel，仅当 SHA-256 与 uv.lock 完全匹配时才复用。"""
    entry = cache_index.get(filename)
    if entry is None:
        return False
    archive_path, member_name = entry
    try:
        with tarfile.open(archive_path, "r:gz") as tf:
            extracted = tf.extractfile(member_name)
            if extracted is None:
                return False
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("wb") as out:
                shutil.copyfileobj(extracted, out)
    except (tarfile.TarError, OSError):
        dest.unlink(missing_ok=True)
        return False

    if expected_sha256 and sha256_file(dest) != expected_sha256:
        dest.unlink(missing_ok=True)
        return False
    return True


def _is_marker_applicable_linux_py312(marker: str) -> bool:
    """判断 PEP 508 环境标记在 Linux x86_64 + Python 3.12.13 下是否生效。"""
    try:
        from packaging.markers import Marker

        env = {
            "os_name": "posix",
            "sys_platform": "linux",
            "platform_machine": "x86_64",
            "platform_python_implementation": "CPython",
            "platform_system": "Linux",
            "python_version": "3.12",
            "python_full_version": "3.12.13",
            "implementation_name": "cpython",
            "implementation_version": "3.12.13",
            "extra": "",
        }
        return Marker(marker).evaluate(env)
    except Exception:
        marker_low = marker.lower()
        if any(tok in marker_low for tok in ("extra ==", "extra==", "win32", "darwin", "nt")):
            return False
        if "sys_platform ==" in marker_low and "linux" not in marker_low:
            return False
        ver_lt = re.search(r"python(?:_full)?_version\s*<\s*['\"](\d+)\.(\d+)", marker_low)
        if ver_lt and (int(ver_lt.group(1)), int(ver_lt.group(2))) <= (3, 12):
            return False
        return True


def verify_wheelhouse_closure(wheel_dir: Path, included_names: set[str]) -> None:
    """校验所有已下载 wheel 的必需 Linux 依赖均已完整闭环，无遗漏传递依赖。"""
    missing: list[str] = []
    for whl in sorted(wheel_dir.glob("*.whl")):
        with zipfile.ZipFile(whl) as zf:
            meta_files = [n for n in zf.namelist() if n.endswith(".dist-info/METADATA")]
            if not meta_files:
                continue
            raw = zf.read(meta_files[0]).decode("utf-8", errors="replace")
        msg = email.message_from_string(raw)
        for req in msg.get_all("Requires-Dist") or []:
            if ";" in req:
                spec, marker = req.split(";", 1)
                if not _is_marker_applicable_linux_py312(marker):
                    continue
            else:
                spec = req
            match = re.match(r"^\s*([A-Za-z0-9_.-]+)", spec)
            if not match:
                continue
            dep_norm = normalize_pkg_name(match.group(1))
            if dep_norm not in included_names:
                missing.append(f"{whl.name} -> {req.strip()}")
    if missing:
        raise RuntimeError("离线 wheelhouse 存在未闭环的必需依赖:\n" + "\n".join(missing))


def _parse_abi_version(symbol: str) -> tuple[int, ...]:
    """解析 ELF 版本符号中的版本号元组（如 GLIBC_2.17 -> (2, 17)）。"""
    return tuple(int(part) for part in symbol.split("_", 1)[1].split("."))


def verify_wheels_abi(wheel_dir: Path, profile: TargetProfile) -> None:
    """扫描全部 wheel 内嵌 .so，确保 GLIBC/GLIBCXX/CXXABI 符号严格兼容目标发行版 ABI 上限。"""
    violations: list[str] = []
    checks = (
        (rb"GLIBC_[0-9]+(?:\.[0-9]+)+", profile.max_glibc),
        (rb"GLIBCXX_[0-9]+(?:\.[0-9]+)+", profile.max_glibcxx),
        (rb"CXXABI_[0-9]+(?:\.[0-9]+)+", profile.max_cxxabi),
    )
    for whl in sorted(wheel_dir.glob("*.whl")):
        with zipfile.ZipFile(whl) as zf:
            for member in zf.namelist():
                if not (member.endswith(".so") or ".so." in member):
                    continue
                raw = zf.read(member)
                for pattern, max_ver in checks:
                    for match in sorted(set(re.findall(pattern, raw))):
                        sym = match.decode("ascii")
                        if _parse_abi_version(sym) > max_ver:
                            limit_str = ".".join(str(p) for p in max_ver)
                            violations.append(f"{whl.name} ({member}) 需要 {sym}，超出 {profile.name} 上限 {limit_str}")
    if violations:
        raise RuntimeError(f"检测到不兼容 {profile.label} 的二进制依赖:\n" + "\n".join(violations))


def parse_requirements_map(text: str) -> dict[str, str]:
    """解析 requirements-prod.txt 中的包名与精确版本号映射。"""
    result: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "==" not in stripped:
            continue
        name, ver = stripped.split("==", 1)
        result[normalize_pkg_name(name)] = ver.strip()
    return result


def load_previous_requirements(since_path: Path) -> dict[str, str]:
    """从上一次发布目录（或其离线库压缩包）中读取历史依赖清单，用于计算增量包。"""
    req_file = since_path / "requirements-prod.txt" if since_path.is_dir() else since_path
    if req_file.is_file() and req_file.suffix == ".txt":
        return parse_requirements_map(req_file.read_text(encoding="utf-8"))

    if since_path.is_dir():
        for wheels_tar in sorted(since_path.glob("exile-job-wheels-*-x86_64-cp312.tar.gz"), reverse=True):
            with tarfile.open(wheels_tar, "r:gz") as tf:
                for member in tf.getmembers():
                    if member.name.endswith("requirements-prod.txt"):
                        extracted = tf.extractfile(member)
                        if extracted is not None:
                            return parse_requirements_map(extracted.read().decode("utf-8"))

    raise FileNotFoundError(f"未在 {since_path} 中找到 requirements-prod.txt，无法计算增量依赖包")


def run_tar_gz(archive_path: Path, base_dir: Path, items: list[str], extra_excludes: list[str] | None = None) -> None:
    """调用系统 tar 并禁用 macOS AppleDouble 扩展属性，避免 Linux 解压出现 ._* 杂项文件。"""
    env = os.environ.copy()
    env["COPYFILE_DISABLE"] = "1"
    cmd = ["tar", "--no-xattrs", "-czf", str(archive_path)]
    for pattern in extra_excludes or []:
        cmd.extend(["--exclude", pattern])
    cmd.extend(["-C", str(base_dir), *items])
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        fallback_cmd = ["tar", "-czf", str(archive_path)]
        for pattern in extra_excludes or []:
            fallback_cmd.extend(["--exclude", pattern])
        fallback_cmd.extend(["-C", str(base_dir), *items])
        subprocess.run(fallback_cmd, env=env, check=True)


def write_dir_checksums(target_dir: Path) -> list[str]:
    """为目录中所有 .tar.gz 产物生成 SHA256SUMS.txt 校验清单。"""
    archives = sorted(target_dir.glob("*.tar.gz"))
    lines = [f"{sha256_file(path)}  {path.name}" for path in archives]
    (target_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def fetch_text(url: str) -> str:
    """下载轻量文本文件（如上游 .sha256 摘要）。"""
    req = urllib.request.Request(url, headers={"User-Agent": "exile-job-offline-packager/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8").strip()


def ensure_runtime_bundles() -> None:
    """确保 release/runtime/ 中具备独立的 Python 3.12.13 与静态链接 uv 离线包。"""
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    py_archive = RUNTIME_DIR / STANDALONE_PYTHON_FILENAME
    if not py_archive.exists() or py_archive.stat().st_size < 10_000_000:
        print(f"[runtime] 正在下载公共独立 Python 3.12.13 运行时 -> {py_archive.relative_to(ROOT_DIR)} ...")
        download_file(STANDALONE_PYTHON_URL, py_archive)
    else:
        print(f"[runtime] 复用公共独立 Python 3.12.13 运行时: {py_archive.relative_to(ROOT_DIR)}")
    print(f"          大小: {py_archive.stat().st_size / 1024 / 1024:.2f} MB")

    uv_archive = RUNTIME_DIR / STANDALONE_UV_FILENAME
    if not uv_archive.exists() or uv_archive.stat().st_size < 5_000_000:
        last_err: Exception | None = None
        for tar_url, sha_url in STANDALONE_UV_URLS:
            try:
                sha_text = fetch_text(sha_url)
                expected_sha = sha_text.split()[0]
                print(f"[runtime] 正在下载静态链接 uv 离线包 -> {uv_archive.relative_to(ROOT_DIR)} ...")
                download_file(tar_url, uv_archive, expected_sha256=expected_sha)
                last_err = None
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    last_err = exc
                    continue
                raise
        if last_err is not None:
            raise RuntimeError(f"下载 uv 离线包失败: {last_err}") from last_err
    else:
        print(f"[runtime] 复用静态链接 uv 离线包: {uv_archive.relative_to(ROOT_DIR)}")
    print(f"          大小: {uv_archive.stat().st_size / 1024 / 1024:.2f} MB")

    lines = write_dir_checksums(RUNTIME_DIR)
    print(f"[runtime] 已更新校验清单: {(RUNTIME_DIR / 'SHA256SUMS.txt').relative_to(ROOT_DIR)}")
    for line in lines:
        print(f"          {line}")


def parse_args() -> argparse.Namespace:
    """解析离线打包命令行参数。"""
    parser = argparse.ArgumentParser(description="构建 exile-job Linux x86_64（通用适配 Debian 12 / CentOS 7.9）按日期分目录的离线部署包")
    parser.add_argument(
        "--target",
        choices=tuple(TARGET_PROFILES),
        default="linux",
        help="目标 Linux 发行版（默认 linux 通用包，一次打包同时兼容 Debian 12 与 CentOS 7.9；也可选 debian12 或 centos7）",
    )
    parser.add_argument("--tag", default="", help="本次发布目录名（默认 ej_YYYYMMDD_v<version>，如 ej_20261221_v0.1.0）")
    parser.add_argument("--app-only", action="store_true", help="仅打包干净工程代码与前端 dist（纯代码迭代时 1 秒完成）")
    parser.add_argument("--runtime-only", action="store_true", help="仅下载/更新 release/runtime/ 中的 Python 3.12 与 uv 离线包")
    parser.add_argument("--skip-python", action="store_true", help="跳过下载/更新 release/runtime/ 公共基础运行时")
    parser.add_argument("--since", default="", help="对比指定历史发布目录（如 release/ej_20261221_v0.1.0），额外生成增量依赖包")
    return parser.parse_args()


def main() -> None:
    """按日期目录输出工程包、离线库包（含可选增量包）及公共 Python 3.12 + uv 运行时。"""
    args = parse_args()
    if args.runtime_only:
        ensure_runtime_bundles()
        return

    web_dist = ROOT_DIR / "web" / "dist" / "index.html"
    if not web_dist.exists():
        raise RuntimeError("未找到 web/dist/index.html，请先执行 npm --prefix web run build")

    profile = TARGET_PROFILES[args.target]
    version = read_project_version()
    tag = args.tag.strip() or f"ej_{date.today():%Y%m%d}_v{version}"
    out_dir = RELEASE_DIR / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f">>> 本次发布目录: {out_dir.relative_to(ROOT_DIR)} | 目标基线: {profile.label}")

    # 1. 下载并打包离线 wheel（非 --app-only 模式）
    if not args.app_only:
        with LOCK_FILE.open("rb") as f:
            lock = tomllib.load(f)

        selected: list[tuple[str, str, dict]] = []
        for pkg in lock.get("package", []):
            name = pkg["name"]
            if name in EXCLUDED_PACKAGES:
                continue
            wheel = select_linux_wheel(pkg, profile)
            selected.append((name, pkg["version"], wheel))

        selected.sort(key=lambda item: item[0].lower())

        req_lines = [
            f"# exile-job 生产环境离线依赖清单（{profile.label} / CPython 3.12）",
            "# 由 deploy/build_offline_bundle.py 基于 uv.lock 自动生成（已排除 asyncpg 与 Windows/开发依赖）",
            "",
            *[f"{name}=={ver}" for name, ver, _ in selected],
            "",
        ]
        req_text = "\n".join(req_lines)
        REQUIREMENTS_OUT.write_text(req_text, encoding="utf-8")
        (out_dir / "requirements-prod.txt").write_text(req_text, encoding="utf-8")
        print(f"[1/4] 已生成生产依赖清单（共 {len(selected)} 个）")

        prev_reqs: dict[str, str] | None = None
        if args.since:
            since_path = Path(args.since)
            if not since_path.is_absolute():
                since_path = ROOT_DIR / since_path
            prev_reqs = load_previous_requirements(since_path)
            print(f"      已加载历史依赖基线: {since_path}（{len(prev_reqs)} 个包）")

        wheels_archive = out_dir / f"exile-job-wheels-{profile.archive_tag}-x86_64-cp312.tar.gz"
        with tempfile.TemporaryDirectory(prefix="exile-job-wheels-") as tmp_str:
            tmp_dir = Path(tmp_str)
            bundle_root = tmp_dir / "exile-job-wheels"
            wheels_dir = bundle_root / "wheels"
            wheels_dir.mkdir(parents=True, exist_ok=True)

            wheel_sums: list[str] = []
            included_names: set[str] = set()
            downloaded_map: dict[str, tuple[str, str, Path, str]] = {}

            candidate_archives = sorted(
                RELEASE_DIR.glob("*/exile-job-wheels-*-x86_64-cp312.tar.gz"),
                reverse=True,
            )
            wheel_cache = load_local_wheel_cache(candidate_archives)

            for idx, (name, ver, wheel) in enumerate(selected, start=1):
                url = wheel["url"]
                filename = url.rsplit("/", 1)[-1]
                expected_hash = wheel.get("hash", "")
                expected_sha256 = expected_hash.split(":", 1)[1] if expected_hash.startswith("sha256:") else None
                dest = wheels_dir / filename
                reused = try_extract_cached_wheel(filename, dest, expected_sha256, wheel_cache)
                if not reused:
                    download_file(url, dest, expected_sha256=expected_sha256)
                actual_sha = sha256_file(dest)
                wheel_sums.append(f"{actual_sha}  wheels/{filename}")
                norm_name = normalize_pkg_name(name)
                included_names.add(norm_name)
                downloaded_map[norm_name] = (name, ver, dest, actual_sha)
                src_tag = " [cached]" if reused else ""
                print(f"  - [{idx:02d}/{len(selected):02d}] {name}=={ver} -> {filename}{src_tag}", flush=True)

            verify_wheelhouse_closure(wheels_dir, included_names)
            verify_wheels_abi(wheels_dir, profile)
            shutil.copy2(REQUIREMENTS_OUT, bundle_root / "requirements-prod.txt")
            (bundle_root / "WHEEL_SHA256SUMS.txt").write_text("\n".join(wheel_sums) + "\n", encoding="utf-8")
            run_tar_gz(wheels_archive, tmp_dir, ["exile-job-wheels"])
            print(f"[2/4] 已打包全量离线库包: {wheels_archive.relative_to(ROOT_DIR)} ({wheels_archive.stat().st_size / 1024 / 1024:.2f} MB)")

            if prev_reqs is not None:
                delta_entries = [
                    downloaded_map[norm]
                    for norm in sorted(downloaded_map)
                    if prev_reqs.get(norm) != downloaded_map[norm][1]
                ]
                if delta_entries:
                    delta_root = tmp_dir / "exile-job-wheels-delta"
                    delta_wheels_dir = delta_root / "wheels"
                    delta_wheels_dir.mkdir(parents=True, exist_ok=True)
                    delta_req_lines = [
                        f"# 相对 {args.since} 新增或升级的生产依赖（共 {len(delta_entries)} 个）",
                        "",
                    ]
                    delta_sums: list[str] = []
                    for name, ver, src_whl, sha in delta_entries:
                        shutil.copy2(src_whl, delta_wheels_dir / src_whl.name)
                        delta_req_lines.append(f"{name}=={ver}")
                        delta_sums.append(f"{sha}  wheels/{src_whl.name}")
                    (delta_root / "requirements-delta.txt").write_text("\n".join(delta_req_lines) + "\n", encoding="utf-8")
                    (delta_root / "WHEEL_DELTA_SHA256SUMS.txt").write_text("\n".join(delta_sums) + "\n", encoding="utf-8")
                    delta_archive = out_dir / f"exile-job-wheels-delta-{profile.archive_tag}-x86_64-cp312.tar.gz"
                    run_tar_gz(delta_archive, tmp_dir, ["exile-job-wheels-delta"])
                    print(
                        f"      已打包增量依赖包: {delta_archive.relative_to(ROOT_DIR)} "
                        f"（新增/变更 {len(delta_entries)} 个包，{delta_archive.stat().st_size / 1024 / 1024:.2f} MB）"
                    )
                else:
                    print("      依赖与基线完全一致，无新增或升级包，无需生成增量依赖包")

        # 2. 公共基础运行时存放在 release/runtime/（独立 Python 3.12 + 静态链接 uv）
        if not args.skip_python:
            ensure_runtime_bundles()

    # 3. 打包干净工程压缩包（源码 + 预构建 web/dist + deploy 配置 + 部署文档）
    app_archive = out_dir / f"exile-job-app-v{version}.tar.gz"
    run_tar_gz(app_archive, ROOT_DIR, APP_ARCHIVE_ITEMS, extra_excludes=APP_ARCHIVE_EXCLUDES)
    print(f"[4/4] 已打包工程压缩包: {app_archive.relative_to(ROOT_DIR)} ({app_archive.stat().st_size / 1024 / 1024:.2f} MB)")

    # 4. 生成当次发布目录的 SHA256SUMS.txt
    sums_lines = write_dir_checksums(out_dir)
    print(f">>> 已更新校验清单: {(out_dir / 'SHA256SUMS.txt').relative_to(ROOT_DIR)}")
    for line in sums_lines:
        print(f"    {line}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] 打包失败: {exc}", file=sys.stderr)
        sys.exit(1)
