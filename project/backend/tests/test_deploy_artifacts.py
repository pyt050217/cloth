"""部署准备：源码包/镜像不会带上真实用户照片，入口脚本安全退出。

不依赖 Docker 守护进程：

- `.deployignore` / `.dockerignore` 的模式用平台 CLI 同一套匹配器验证
  （本测试自带一份等价实现，并逐条列出必须排除/保留的路径）；
- `docker-entrypoint.sh` 用桩命令在临时目录里真实执行，验证失败即退出非零。
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # project/
ENTRYPOINT = PROJECT_ROOT / "docker-entrypoint.sh"
DOCKERFILE = PROJECT_ROOT / "Dockerfile"


def _glob_to_re(pattern: str) -> re.Pattern[str]:
    """与 appdeploy 相同的 gitignore 风格匹配（* 不跨 /，? 单字符）。"""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        if c == "*":
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(c))
        i += 1
    return re.compile("".join(out) + r"\Z")


def _load_ignore(path: Path) -> list[str]:
    patterns = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and not line.startswith("!"):
            patterns.append(line)
    return patterns


def _excluder(patterns):
    compiled = []
    for raw in patterns:
        dir_only = raw.endswith("/")
        rooted = raw.startswith("/")
        body = raw.strip("/")
        if body:
            compiled.append((_glob_to_re(body), dir_only, rooted or "/" in body))

    def is_excluded(relpath: str, is_dir: bool) -> bool:
        # 与 pack_project 一致：目录被排除时整棵子树都不打包。
        parts = relpath.strip("/").split("/")
        for index in range(1, len(parts)):
            ancestor = "/".join(parts[:index])
            if _matches(ancestor, True):
                return True
        return _matches(relpath, is_dir)

    def _matches(relpath: str, is_dir: bool) -> bool:
        base = relpath.rsplit("/", 1)[-1]
        for pattern, dir_only, anchored in compiled:
            if dir_only and not is_dir:
                continue
            if pattern.match(relpath if anchored else base):
                return True
        return False

    return is_excluded


@pytest.fixture(scope="module")
def deploy_ignore():
    return _excluder(_load_ignore(PROJECT_ROOT / ".deployignore"))


@pytest.fixture(scope="module")
def docker_ignore():
    return _excluder(_load_ignore(PROJECT_ROOT / ".dockerignore"))


# ---- 部署源码包：真实用户照片绝不进入 ----


@pytest.mark.parametrize(
    "relative",
    [
        "backend/var/uploads/garments/2026/user/garment/photo.jpg",
        "backend/var/uploads/staging/user/batch/original/photo.png",
        "backend/logs/app.log",
    ],
)
def test_deployignore_excludes_the_private_runtime_files(deploy_ignore, relative):
    assert deploy_ignore(relative, False), relative


def test_deployignore_excludes_upload_directories_entirely(deploy_ignore):
    assert deploy_ignore("backend/var", True)
    assert deploy_ignore("backend/var/uploads", True)


@pytest.mark.parametrize(
    "relative",
    [
        "Dockerfile",
        "docker-entrypoint.sh",
        ".env.example",
        "backend/.env.example",
        "backend/src/app/main.py",
        "frontend/package-lock.json",
        "backend/src/app/db/migrations/006_daily_outfits_and_wear_unique.sql",
    ],
)
def test_deployignore_keeps_what_the_build_needs(deploy_ignore, relative):
    assert not deploy_ignore(relative, False), relative


@pytest.mark.parametrize(
    "relative",
    [
        ".env",
        ".env.production",
        "backend/.env",
        "backend/.env.local",
    ],
)
def test_deployignore_excludes_env_files_but_not_the_example(deploy_ignore, relative):
    assert deploy_ignore(relative, False), relative


def test_deploy_package_really_has_no_user_photo(test_dsn):
    """在真实目录上打包一次，确认没有任何 var/uploads 文件被收进去。"""
    import runpy
    import tempfile

    cli = runpy.run_path(
        str(Path.home() / ".local/bin/appdeploy"), run_name="appdeploy_for_test"
    )
    fd, archive = tempfile.mkstemp(suffix=".tar.gz")
    os.close(fd)
    try:
        info = cli["pack_project"](str(PROJECT_ROOT), archive)
    finally:
        os.unlink(archive)

    files = info["files"]
    assert files, "打包结果为空，测试本身有问题"
    assert not [f for f in files if "backend/var/uploads" in f]
    assert not [f for f in files if "/node_modules/" in f]
    assert not [f for f in files if f.startswith("backend/.venv/")]
    assert "Dockerfile" in files
    assert "docker-entrypoint.sh" in files


# ---- 镜像上下文：同样排除真实照片与本地环境 ----


@pytest.mark.parametrize(
    "relative",
    [
        "backend/var/uploads/garments/u/g/p.jpg",
        "backend/var/uploads/staging/u/b/original/p.png",
        "backend/.venv/bin/python",
        "frontend/node_modules/react/index.js",
        "frontend/dist/index.html",
        "backend/.pytest_cache/v/cache/nodeids",
        ".env",
        "backend/logs/app.log",
    ],
)
def test_dockerignore_excludes_runtime_and_local_files(docker_ignore, relative):
    assert docker_ignore(relative, False), relative


@pytest.mark.parametrize(
    "relative",
    [
        "Dockerfile",
        "docker-entrypoint.sh",
        "backend/pyproject.toml",
        "backend/requirements.lock",
        "backend/src/app/main.py",
        "frontend/package.json",
        "frontend/package-lock.json",
    ],
)
def test_dockerignore_keeps_build_inputs(docker_ignore, relative):
    assert not docker_ignore(relative, False), relative


# ---- Dockerfile 约束（平台旧构建器）----


def test_dockerfile_is_a_multi_stage_node22_python312_build():
    text = DOCKERFILE.read_text(encoding="utf-8")

    assert "FROM node:22-slim AS frontend" in text
    assert "FROM python:3.12-slim AS runtime" in text
    assert "npm ci" in text
    assert "npm run build" in text
    assert "COPY --from=frontend" in text
    assert "uvicorn" in text or "ENTRYPOINT" in text


@pytest.mark.parametrize(
    "forbidden",
    ["RUN --mount", "<<EOF", "# syntax=", "RUN <<"],
)
def test_dockerfile_avoids_buildkit_only_syntax(forbidden):
    assert forbidden not in DOCKERFILE.read_text(encoding="utf-8")


def test_dockerfile_never_copies_user_uploads_or_env_files():
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert not re.search(r"^COPY\s+.*\bvar/uploads", text, re.MULTILINE)
    assert not re.search(r"^COPY\s+.*\s\.env\b", text, re.MULTILINE)


# ---- 入口脚本：缺 DATABASE_URL、初始化/迁移失败都不得启动服务 ----


def _entrypoint_env(**overrides):
    env = {
        "PATH": os.environ["PATH"],
        "HOME": os.environ.get("HOME", "/tmp"),
    }
    env.update(overrides)
    return env


def test_entrypoint_exits_nonzero_without_database_url(tmp_path):
    result = subprocess.run(
        ["sh", str(ENTRYPOINT)],
        env=_entrypoint_env(DATA_DIR=str(tmp_path)),
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "DATABASE_URL" in result.stderr
    assert "uvicorn" not in result.stdout


def _fake_bin(
    tmp_path: Path, *, init_ok=True, backup_ok=True, migrate_ok=True
) -> Path:
    """造一个只含 python / uvicorn 桩的可执行目录，并记录调用顺序。"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "calls.log"
    python_stub = bin_dir / "python"
    python_stub.write_text(
        "#!/bin/sh\n"
        'printf "python %s\\n" "$*" >> "' + str(marker) + '"\n'
        'case "$*" in\n'
        '  *init-db*) exit ' + ("0" if init_ok else "1") + " ;;\n"
        '  *backup-db*) exit ' + ("0" if backup_ok else "1") + " ;;\n"
        '  *migrate*) exit ' + ("0" if migrate_ok else "1") + " ;;\n"
        "esac\n"
        "exit 0\n",
        encoding="utf-8",
    )
    uvicorn_stub = bin_dir / "uvicorn"
    uvicorn_stub.write_text(
        "#!/bin/sh\n"
        'printf "uvicorn %s\\n" "$*" >> "' + str(marker) + '"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    python_stub.chmod(0o755)
    uvicorn_stub.chmod(0o755)
    return bin_dir


def test_entrypoint_runs_init_then_backup_then_migrate_then_uvicorn(tmp_path):
    bin_dir = _fake_bin(tmp_path)
    marker = tmp_path / "calls.log"

    result = subprocess.run(
        ["sh", str(ENTRYPOINT)],
        env=_entrypoint_env(
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            DATABASE_URL="postgresql://u:p@db:5432/ai_wardrobe",
            DATA_DIR=str(tmp_path / "data"),
            PORT="9123",
        ),
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    calls = marker.read_text(encoding="utf-8").splitlines()
    assert calls[0].startswith("python -m app init-db")
    # 备份必须早于迁移：没有备份就不能改库。
    assert calls[1].startswith("python -m app backup-db")
    assert calls[2].startswith("python -m app migrate")
    assert calls[3].startswith("uvicorn app.main:app --host 0.0.0.0 --port 9123")
    assert (tmp_path / "data" / "uploads").is_dir()


@pytest.mark.parametrize(
    "init_ok,backup_ok,migrate_ok",
    [
        (False, True, True),
        (True, False, True),
        (True, True, False),
    ],
)
def test_entrypoint_never_starts_the_server_when_db_setup_fails(
    tmp_path, init_ok, backup_ok, migrate_ok
):
    bin_dir = _fake_bin(
        tmp_path, init_ok=init_ok, backup_ok=backup_ok, migrate_ok=migrate_ok
    )
    marker = tmp_path / "calls.log"

    result = subprocess.run(
        ["sh", str(ENTRYPOINT)],
        env=_entrypoint_env(
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            DATABASE_URL="postgresql://u:p@db:5432/ai_wardrobe",
            DATA_DIR=str(tmp_path / "data"),
        ),
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    calls = marker.read_text(encoding="utf-8").splitlines()
    assert not any(c.startswith("uvicorn") for c in calls)


def test_entrypoint_never_prints_the_database_url(tmp_path):
    bin_dir = _fake_bin(tmp_path)
    secret_dsn = "postgresql://wardrobe:S3CR3T-password@db:5432/ai_wardrobe"

    result = subprocess.run(
        ["sh", str(ENTRYPOINT)],
        env=_entrypoint_env(
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            DATABASE_URL=secret_dsn,
            DATA_DIR=str(tmp_path / "data"),
        ),
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "S3CR3T-password" not in result.stdout
    assert "S3CR3T-password" not in result.stderr


def test_entrypoint_has_no_destructive_database_commands():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    lowered = text.lower()
    for forbidden in ("drop database", "reset_public_schema", "drop schema"):
        assert forbidden not in lowered
