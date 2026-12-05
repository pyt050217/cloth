#!/usr/bin/env bash
# AIAE201 Week09 - PostgreSQL 环境准备（幂等 / 非破坏性）
# 用法（在你的 WSL 终端里执行，会提示一次 sudo 密码）：
#     sudo bash weeks/week09/pg_setup.sh
#
# 本脚本只做：
#   1. apt 安装 postgresql + postgresql-client
#   2. 启用并启动 postgresql 服务
#   3. 若不存在则创建角色 datareport（LOGIN）
#   4. 若不存在则创建数据库 datareport（OWNER datareport）
#   5. 记录检查结果到 weeks/week09/pg_setup.log
# 不做：删除任何角色/数据库、修改 pg_hba.conf、修改监听地址、设置任何密码、
#       赋予超级用户权限、开放外网。

set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="$DIR/pg_setup.log"

main() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: 请用 sudo 运行： sudo bash $0"
    return 1
  fi

  echo "===== AIAE201 Week09 pg_setup $(date -Is) ====="

  echo
  echo "--- [1/6] 系统信息 ---"
  . /etc/os-release 2>/dev/null && echo "OS: $PRETTY_NAME"
  echo "Arch: $(dpkg --print-architecture)"
  echo "Kernel: $(uname -r)"

  echo
  echo "--- [2/6] apt update ---"
  apt-get update
  echo "apt-get update exit=$?"

  echo
  echo "--- [3/6] 安装 postgresql postgresql-client ---"
  DEBIAN_FRONTEND=noninteractive apt-get install -y postgresql postgresql-client
  INSTALL_RC=$?
  echo "apt-get install exit=$INSTALL_RC"
  if [ "$INSTALL_RC" -ne 0 ]; then
    echo "ERROR: 安装失败，后续步骤终止"
    return "$INSTALL_RC"
  fi

  echo
  echo "--- [4/6] 服务与集群 ---"
  systemctl enable --now postgresql
  echo "systemctl enable --now exit=$?"
  systemctl status postgresql --no-pager -l || true
  echo "--- pg_lsclusters ---"
  pg_lsclusters || true
  echo "--- 监听 5432 ---"
  ss -ltn | grep -E '5432' || echo "WARN: 未监听到 5432"
  echo "--- unix socket ---"
  ls -l /var/run/postgresql/ 2>&1 || true

  echo
  echo "--- [5/6] 角色 / 数据库（仅缺失时创建） ---"
  if runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='datareport'" | grep -qx 1; then
    echo "角色 datareport 已存在 -> 保持不变（不删、不改、不重置密码）"
  else
    runuser -u postgres -- psql -v ON_ERROR_STOP=1 -c "CREATE ROLE datareport LOGIN"
    echo "CREATE ROLE datareport exit=$?"
  fi

  if runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='datareport'" | grep -qx 1; then
    echo "数据库 datareport 已存在 -> 保持不变（不删、不改 owner）"
  else
    runuser -u postgres -- createdb -O datareport datareport
    echo "createdb -O datareport datareport exit=$?"
  fi

  echo
  echo "--- [6/6] 检查结果 ---"
  echo "## psql --version"
  psql --version 2>&1
  echo "## postgres --version"
  /usr/lib/postgresql/*/bin/postgres --version 2>&1
  echo "## SELECT version()"
  runuser -u postgres -- psql -tAc "SELECT version()" 2>&1
  echo "## SELECT current_database(), current_user"
  runuser -u postgres -- psql -tAc "SELECT current_database(), current_user" 2>&1
  echo "## 角色属性"
  runuser -u postgres -- psql -c "SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname='datareport'" 2>&1
  echo "## 数据库 owner / 编码"
  runuser -u postgres -- psql -c "SELECT datname, pg_get_userbyid(datdba) AS owner, pg_encoding_to_char(encoding) AS encoding FROM pg_database WHERE datname='datareport'" 2>&1
  echo "## listen_addresses / port"
  runuser -u postgres -- psql -tAc "SHOW listen_addresses" 2>&1
  runuser -u postgres -- psql -tAc "SHOW port" 2>&1
  echo "## pg_hba.conf 有效行（不含密码）"
  grep -vE '^\s*#|^\s*$' /etc/postgresql/*/main/pg_hba.conf 2>&1 || true
  echo "## datareport 是否超级用户（应 false）"
  runuser -u postgres -- psql -tAc "SELECT rolsuper FROM pg_roles WHERE rolname='datareport'" 2>&1

  echo
  echo "===== 完成。下一步：设置密码 ====="
  echo "在你的 WSL 终端执行（会两次提示输入密码，输入不回显）："
  echo "    sudo -u postgres psql -c '\\password datareport'"
  echo "然后按 README 提示把结果回报给我。"
  return 0
}

main 2>&1 | tee -a "$LOG"
RC=${PIPESTATUS[0]}
chmod 0644 "$LOG" 2>/dev/null || true
echo "日志已写入: $LOG"
exit "$RC"
