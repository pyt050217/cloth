# 第八阶段验收报告 — 清理 CLI（cleanup-photos）

- 日期：2026-12-12
- 分支：`mvp/two-day`
- 依据：MVD D21、`vision-clothing-architecture.md` §4B、`vision-test-plan.md` §2.10。
- 提交：`70f5abb`。

---

## 1. 交付内容

| 文件 | 作用 |
|---|---|
| `src/app/maintenance/cleanup.py` | 清理编排：到期批次、删除队列、孤儿回收（默认关闭） |
| `src/app/maintenance/__init__.py` | 子包说明 |
| `src/app/cli.py` | `cleanup-photos [--dry-run]` 子命令 |
| `tests/test_cleanup_photos.py` | 19 条 |

复用既有 `db/file_deletions.py`、`storage/photos.py`；**未**重写清理架构、**未**新增依赖、**未**引入进程内定时线程。

---

## 2. 与 D21 要求逐条对照

| # | 要求 | 实现 | 测试 |
|---|---|---|---|
| 1 | 独立 cleanup-photos 命令 | `python -m app cleanup-photos` | `test_the_cli_cleans_through_the_real_dsn` |
| 2 | 按 `expires_at` 判断 | SQL 只用 `expires_at < now()` | `test_expiry_uses_the_database_not_file_mtime` |
| 3 | 清理 24h 过期未确认批次 | `status <> 'consumed'` | `test_an_expired_unconfirmed_batch_is_deleted_with_its_files` |
| 4 | consumed 只清临时元数据与原图 | `include_crops=False` | `test_a_consumed_batch_only_queues_originals` |
| 5 | 正式 `garment_photos` 永久排除 | 入队与删除两处都拒绝 `garments/` | `test_a_garments_prefix_path_is_never_enqueued`、`test_a_garments_path_already_in_the_queue_is_refused` |
| 6 | 先入队再删追踪 | 入队 → 删批次行 → 删文件 → 删队列行 | 代码顺序 + 中断用例 |
| 7 | 失败重试 | `attempts`/`last_error`/`next_attempt_at` | `test_a_failed_deletion_keeps_the_queue_row_and_backs_off` |
| 8 | 文件不存在视为成功 | `storage.delete` 幂等 | `test_a_missing_file_counts_as_deleted` |
| 9 | `SKIP LOCKED` 防重复 | `for update skip locked` | `test_two_claims_do_not_share_a_queue_row` |
| 10 | `--dry-run` | 只统计 | `test_dry_run_writes_nothing_and_deletes_nothing`、`test_the_cli_dry_run_does_not_touch_anything` |
| 11 | 记录数量/失败/耗时/批次 | `CleanupReport.as_line()` | `test_the_report_line_contains_counts_but_no_identity` |
| 12 | 不输出图片内容与密钥 | 只打印计数、相对路径、原因；错误经 `_redact` | `test_the_cli_reports_a_redacted_error_when_the_database_is_down` |
| 13 | 孤儿回收默认关闭 | `collect_orphans=False` | 默认调用路径 |

---

## 3. 特别验证

| 场景 | 结果 |
|---|---|
| 删除失败后队列记录仍在 | 通过：`attempts=1`、`last_error` 含原因、`next_attempt_at > now()` |
| 进程中断后下次继续 | 通过：队列行保留，下一轮处理完 |
| 重复运行不破坏正式照片 | 通过：`garments/` 文件始终存在 |
| dry-run 无写入 | 通过：批次行、队列行、文件均未变 |

---

## 4. 输出示例

```
cleanup-photos: expired_batches=12 consumed_batches=3 files_deleted=27
                files_failed=1 orphans_queued=0 elapsed_ms=1843 backlog=1
cleanup-photos: failed path=staging/<uuid>/<uuid>/original/<uuid>.jpg reason=permission denied attempts=2
```

不含图片内容、用户身份、密钥或绝对路径。

---

## 5. 测试

| 项 | 值 |
|---|---|
| `tests/test_cleanup_photos.py` | 19 passed |
| 相关回归 | `test_cli.py`、`test_db_file_deletions.py`、`test_storage_photos.py` 全通过 |

---

## 6. 已知限制

- 孤儿文件回收（扫描 `staging/` 无 DB 引用）默认关闭，未获批准不开启。
- 清理由外部 cron/systemd 触发；本阶段未写 cron 配置（属部署事项）。
