# Week09 PostgreSQL 环境准备 — 执行记录与复核

> 本文件已按 2026-12-05 的实际执行结果更新。原先“等待本人执行”的说明已作废；
> 完整证据见 `weeks/week09/pg_setup.log` 与 `weeks/week09/db-setup.txt`。

## 当前状态（2026-12-05）

| 项目 | 结果 |
|---|---|
| Ubuntu | 24.04.4 LTS (Noble Numbat)，amd64，WSL2，systemd 运行中 |
| PostgreSQL | 16.15（postgresql-16 / postgresql-client-16 16.15-0ubuntu0.24.04.1） |
| 集群 | 16/main，`online`，端口 5432，仅监听 127.0.0.1 |
| 服务 | `systemctl enabled` + `active`；Unix socket 可用 |
| 角色 datareport | 已创建（LOGIN，非超级用户） |
| 数据库 datareport | 已创建（OWNER datareport，UTF8） |
| 认证方式 | localhost TCP = scram-sha-256；local = peer；无 trust |
| 密码 | 已由本人设置（未记录密码）；TCP 成功登录见 db-setup.txt 第 5 节的“本人声明 / 待复核”区分 |

## 已执行的步骤

1. `sudo bash weeks/week09/pg_setup.sh`
   - apt 安装、启用服务、仅在缺失时创建角色与数据库；全程输出写入 `pg_setup.log`。
2. 本人执行 `sudo -u postgres psql -c '\password datareport'` 设置密码（交互式，不回显）。

## 仍需本人一次性复核（可选，用于把“本人声明”升级为“已复核证据”）

```bash
psql -h localhost -p 5432 -U datareport -d datareport -W -c 'SELECT current_user, current_database(), version();'
```

预期输出 `datareport | datareport | PostgreSQL 16.15 ...`。把不含密码的输出贴回，
即可在 `db-setup.txt` 第 5 节把“待复核”改为“已复核”。

## 安全边界

- 未修改 `pg_hba.conf`、未修改 `listen_addresses`、未开放 0.0.0.0。
- 未赋予超级用户；脚本对已存在对象只读跳过，不删除、不重建。
- 任何文件均不含密码。
