# 连续开发任务 — 最终交付报告

- 日期：2026-12-12
- 分支：`mvp/two-day`（未改 `main`、未 push、未 amend）
- 起点：`5aefbf0`（第七阶段验收报告归档）
- 依据：AGENTS.md、MVD、`vision-clothing-architecture.md`、`vision-api-contract.md`、`vision-test-plan.md`

> 阶段划分与负责人给出的六段不同：实际按「偏离收尾 / 清理 CLI / 创建事务」
> 三段推进，本报告如实按此组织；没有伪造未完成的阶段。

---

## 1. 完成范围

| 阶段 | 目标 | 状态 |
|---|---|---|
| 收尾 | region_id 决策落实、20 MB 规范化后校验 | ✅ 完成 |
| 清理 | `cleanup-photos` CLI | ✅ 完成 |
| 创建 | 正式衣物创建事务（两条流程共用） | ✅ 完成 |
| 回归 | 全量测试 | ✅ 通过 |
| 审查 | 独立审查 + 自审 | ✅ 已执行，修复见 §6 |

**阻塞（需产品负责人裁定）：** 流程 B「逐件确认」与 §8B「建衣即 consumed」冲突。见 §9。

---

## 2. 提交记录

```
c4fb126 docs(vision): record the formal-photo deletion ambiguity
41e74b2 feat(cli): support --now on cleanup-photos
47b5ae5 fix(api): reject duplicate photo_ids instead of failing on a half move
93d8706 refactor(api): drop imports left over from the multipart refactor
4187085 docs(api): explain why the creation service commits itself
a0f96f9 docs(vision): pin the single-use batch limit and flag the flow-B conflict
3342e48 docs(vision): report the closure, cleanup and creation stages
268418d feat(api): make garment creation multipart with 1-3 photos
778d8d5 feat(api): add the transactional garment-creation service
70f5abb feat(cli): implement the cleanup-photos maintenance command
f733446 fix(photos): enforce the 20 MB cap on normalised bytes at upload
8717b2b fix(photos): identify crops by region_id and prove the URL resolves
```

12 个提交，每个只 `git add` 点名文件，均有说明原因的正文。

---

## 3. 修改文件

新增：
- `src/app/api/garment_creation.py`
- `src/app/db/garment_photos.py`
- `src/app/maintenance/cleanup.py`、`__init__.py`
- `tests/test_garment_creation.py`、`tests/test_cleanup_photos.py`
- `project/docs/phase7-closure-acceptance.md`
- `project/docs/phase8-cleanup-acceptance.md`
- `project/docs/phase9-garment-creation-acceptance.md`

修改：
- `src/app/api/garments.py`（multipart 创建 + 照片列表/删除）
- `src/app/api/photos.py`（crop region_id、20 MB 规范化校验、正式照片读取）
- `src/app/cli.py`（cleanup-photos、--now）
- `src/app/storage/photos.py`（`revert_garment_move`）
- `tests/test_api_garments.py`、`test_api_locations.py`、`test_api_photos.py`、`test_storage_photos.py`
- `project/docs/vision-api-contract.md`、`project/docs/phase7-acceptance.md`

**未改：** DeepSeek Client/Parser/Compose、core 规则、已审定的 Parser 安全规则、`requirements.lock`。

---

## 4. 新增测试

| 文件 | 用例数 |
|---|---|
| `tests/test_garment_creation.py` | 17（新增） |
| `tests/test_cleanup_photos.py` | 21（新增） |
| `tests/test_api_garments.py` | 59（新增 11；其余改为 multipart） |
| `tests/test_api_photos.py` | 69（新增约 14） |
| `tests/test_storage_photos.py` | +3（回滚移动） |

---

## 5. 测试结果

| 组 | 结果 |
|---|---|
| 全量后端（独占测试库、单进程） | **1089 passed**，566s（0:09:26），退出码 0 |
| `test_garment_creation.py` | 17 passed |
| `test_cleanup_photos.py` | 21 passed |
| `test_api_garments.py` | 59 passed |
| `test_api_photos.py` | 69 passed |
| `test_api_locations.py`（helper 改 multipart） | 52 passed |

说明：中途曾有一次全量运行与另一 pytest 并发，报 6 failed / 3 errors；
单独复跑 `test_cleanup_photos.py` 为 21 passed，随后在无并发状态下
全量 1089 passed，确认前述失败是测试库 schema 争用而非代码缺陷。

---

## 6. 审查发现与修复

自审 + 独立审查修复项：

| # | 问题 | 修复 |
|---|---|---|
| 1 | 回滚时 `move()` 拒绝 `garments/` 源，文件无法移回 | 新增 `revert_garment_move`，唯一合法的反向移动 |
| 2 | 重复 `photo_ids` 触发半移动后报错原因错误 | 解析前显式拒绝「同一张照片重复出现」 |
| 3 | multipart 数字字段是字符串，被当成非法 | 交给 core 前还原为 int |
| 4 | 非白名单表单字段被静默丢弃 | 显式放进 payload 交给 `unknown` 校验 |
| 5 | 清理 CLI 缺 `--now` | 补上并加用例 |
| 6 | 幸存的无用 import | 删除 |

---

## 7. 交付检查

| 检查 | 结果 |
|---|---|
| `pip check` | `No broken requirements found.` |
| `git diff --check` | 无空白错误 |
| 工作区 | clean |
| 正式库 `ai_wardrobe` | **未改**：photo 四表不存在、migration 停在 001–002、`garments` 0 行 |
| 测试库 | 只用 `ai_wardrobe_test` |
| 新增依赖 | 无 |
| 文件系统残留 | 无 `project/backend/var/uploads`、无 `.part` 文件（测试用 tmp） |
| 真实 Qwen 调用 | **执行过**：端到端上传→识别→裁剪→建衣→读图成功（见 phase9 §6） |
| Dockerfile / CI | 未生成（第 14 周前禁止） |

---

## 8. 数据库副作用

- 所有写测试与真实冒烟都在 `ai_wardrobe_test`。
- 冒烟用临时 `UPLOAD_ROOT=/tmp/...`，不写仓库内目录。
- 正式库未执行 migration 004，未创建任何衣物或照片。

---

## 9. 未完成 / 阻塞 / 风险

1. **阻塞：流程 B 逐件确认。** §13.2 要求逐件确认，§8B 规定建衣即
   consumed。当前按 §8B 实现，同一日常批次只能建一件衣物。需要产品负责人
   明确：批次保持 detected 直到用户完成、还是每件一个批次、还是最后一件
   确认时才 consumed。改动会触及批次生命周期，未擅自实施。
2. **正式照片删除只删行、不删文件**，会留孤儿；是否物理删除未定。
3. 请求体在 FastAPI 解析阶段已 spool 到临时文件，20 MB 校验是读文件时累计，
   不能阻止超大 multipart 先落盘；如需硬限制要加请求体大小中间件。
4. `cleanup-photos` 的 cron 配置属部署事项，未写。
5. 前端未实现（不在本任务范围）。

---

## 10. 本次执行中的测试库纪律事件

执行 `--dry-run` 输出改进后，曾在**全量测试仍在后台运行**时又启动了一次
`test_cleanup_photos.py`，两个 pytest 并发访问 `ai_wardrobe_test`，导致该文件
出现 8 failed / 2 errors（`relation "users" does not exist` 一类）。这是
**测试库并发争用**，不是代码缺陷；为避免误导，该次结果不计入验收，等全量
结束后在同一时刻只跑一个 pytest 复核。项目测试计划本就要求「同一时刻只允许
一个 pytest 进程」。

---

## 11. 最终结论

- 三项任务（偏离收尾、清理 CLI、创建事务）全部实现并各自提交。
- 全量后端 1089 passed（独占测试库、单进程）。
- 正式库 `ai_wardrobe` 未改：photo 四表不存在、migration 停在 001–002、`garments` 0 行。
- 工作区 clean。
- 唯一需要负责人裁定的是流程 B 的「逐件确认」与 §8B 批次 consumed 的冲突（§9 第 1 条）；
  在裁定前实现严格遵守已批准的 §8B，并用测试与报告钉住该限制。
