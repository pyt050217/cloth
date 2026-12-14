#!/bin/sh
# 部署入口：准备持久化目录 → 初始化/迁移数据库 → 启动 Uvicorn。
# 任何一步失败都以非零状态退出，绝不在未就绪时启动服务（避免健康检查假通过）。
# 平台提供 DATABASE_URL、DATA_DIR、PORT；本脚本不设置也不信任其它连接串。
set -eu

log() {
    printf '%s ai-wardrobe-entrypoint %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"
}

fail() {
    log "ERROR: $*" >&2
    exit 1
}

# 1. DATABASE_URL 必须存在；只打印「已设置」，不打印连接串（可能含密码）。
if [ -z "${DATABASE_URL:-}" ]; then
    fail "DATABASE_URL is not set; refusing to start (database migrations are required)"
fi
log "DATABASE_URL is set"

# 2. 持久化目录：照片写到 $DATA_DIR/uploads；容器重建后只有这里保留。
DATA_DIR="${DATA_DIR:-/data}"
log "DATA_DIR=${DATA_DIR}"
mkdir -p "${DATA_DIR}/uploads" || fail "cannot create ${DATA_DIR}/uploads"
UPLOAD_ROOT="${UPLOAD_ROOT:-${DATA_DIR}/uploads}"
export UPLOAD_ROOT
log "UPLOAD_ROOT=${UPLOAD_ROOT}"

# 3. 初始 Schema 的幂等初始化（不删除数据；已有结构保持不变）。
log "running init-db"
python -m app init-db || fail "init-db failed; refusing to start the server"

# 4. 迁移前备份（有未应用迁移时用 pg_dump 导出到 $DATA_DIR/backups；失败即拒绝启动）。
log "running backup-db"
BACKUP_DIR="${BACKUP_DIR:-${DATA_DIR}/backups}"
export BACKUP_DIR
python -m app backup-db || fail "backup-db failed; refusing to migrate without a backup"

# 5. 版本化迁移（每个迁移单事务；不一致状态会拒绝而不是猜测）。
log "running migrate"
python -m app migrate || fail "migrate failed; refusing to start the server"

# 6. 启动服务：单 worker，监听平台注入的 PORT。
PORT="${PORT:-8000}"
log "starting uvicorn on 0.0.0.0:${PORT}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}" --workers 1
