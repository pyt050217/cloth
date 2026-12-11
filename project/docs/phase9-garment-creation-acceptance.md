# 第九阶段验收报告 — 正式衣物创建事务

- 日期：2026-12-12
- 分支：`mvp/two-day`
- 依据：R1′、D17、D18、`vision-api-contract.md` §5–§8A、`vision-clothing-architecture.md` §5A。
- 提交：`778d8d5`（服务）、`268418d`（multipart 路由 + 照片读写）。

---

## 1. 交付内容

| 文件 | 作用 |
|---|---|
| `src/app/api/garment_creation.py` | 两条流程共用的创建事务 |
| `src/app/db/garment_photos.py` | 正式照片读写 |
| `src/app/api/garments.py` | `POST /api/garments` 改 multipart；新增照片列表/删除 |
| `src/app/api/photos.py` | `GET /api/photos/garment/{id}` |
| `src/app/storage/photos.py` | `revert_garment_move`（回滚专用） |
| `tests/test_garment_creation.py` | 16 条 |
| `tests/test_api_garments.py` | 新增 11 条 + 原有 48 条改为 multipart |

---

## 2. 两条流程汇入同一事务

```
A 单件：批次(single_garment) 原图 ────┐
B 日常：批次(daily_photo) 裁剪区域 ───┤→ create_garment_with_photos()
                                       │ 1. core.garments 校验字段
                                       │ 2. 解析 photo_ids → 服务端可信源
                                       │ 3. insert garments
                                       │ 4. move staging → garments/
                                       │ 5. insert garment_photos
                                       │ 6. 条件更新 photo_batches = consumed
                                       │ 7. commit（失败则 rollback + 移回文件）
```

- `photo_ids` 的语义由批次 `kind` 决定：单件流程是原图 id，日常流程是**已裁剪**区域 id。
- 服务端拒绝未裁剪区域、他人批次/区域、来源不在同一批次的 id。
- `source_type` 由服务端决定：`direct_upload` / `daily_photo_crop`，客户端无法指定。

---

## 3. 故障情形与处理

| 情形 | 结果 |
|---|---|
| 字段非法 / 0 张 / >3 张 / 非法地点 | 400/422，**不写任何行、不移动任何文件** |
| 照片移动失败（磁盘满） | 回滚，已移动的文件移回 staging，批次仍可重试 |
| 照片行插入失败（DB 异常） | 回滚，文件移回 staging，衣物行不残留 |
| 批次在确认期间过期 | `BatchNotFound` → 404，不写区域/衣物 |
| 重复确认同一批次 | 条件更新失配 → 400，只有一件衣物 |
| 并发确认同一批次 | 两个线程，一个成功一个被拒，`garments` 只有 1 行 |
| 他人批次 / 他人区域 | 404 / 400，不泄露存在性 |

**提交位置**：在服务内部 `conn.commit()`，而不是交给 `get_db`。原因：文件已移动，
若提交推迟到请求返回后才失败，会出现「正式照片已移动、数据库没有追踪」。
提交失败会进入 `except` → 回滚并把文件移回 staging。

---

## 4. HTTP 契约

| 方法 | 路径 | 成功 | 失败 |
|---|---|---|---|
| POST | `/api/garments` | 201 `{garment, photos[]}` | 400 / 422 `photo_required` |
| GET | `/api/garments/{id}/photos` | 200 `{photos[]}` | 404 |
| DELETE | `/api/garments/{id}/photos/{pid}` | 204 | 404 / 422 `photo_required` |
| GET | `/api/photos/garment/{pid}` | 200 二进制 | 404 |

multipart 字段：`batch_id`、`photo_ids[]`（1–3）、`name`、`category`、`location_id`、
`wash_status`、可选 `color` / `style_tags`（逗号分隔）/ `warmth_level` / `price_cents`。
数字字段在交给 core 前还原成 int；非白名单字段按 `unknown` 报 400。

---

## 5. 历史衣物兼容

- 历史衣物（无 `garment_photos` 行）读取、修改、删除照常；`photos` 返回 `[]`。
- DB 不强制「至少 1 张」；该下限只在新创建事务里由应用层保证。
- 不自动为历史衣物补照片，迁移也不补。

---

## 6. 测试

| 文件 | 用例数 | 结果 |
|---|---|---|
| `tests/test_garment_creation.py` | 16 | 通过 |
| `tests/test_api_garments.py` | 59 | 通过 |
| `tests/test_api_locations.py` | 52 | 通过（helper 已改 multipart） |
| 全量后端 | 1086 | 通过 |

真实端到端（手工，真实 Qwen，测试库 + 临时 UPLOAD_ROOT）：

```
upload: 201 → detect: 200 (15.7s, regions=2) → crops: 200 (2)
create garment: 201 → photos: 2 → 两张照片读取 200
garments=1, garment_photos=2, batch=consumed
```

---

## 7. 未完成 / 后续

- 前端录入界面（本阶段不做）。
- 历史衣物补录照片的策略（D17 明确另议）。
- 删除正式照片时未把文件入删除队列（正式照片不参与临时清理；如需物理删除另行设计）。
- **待产品负责人裁定（阻塞点）：流程 B 的「逐件确认」与批次 consumed 冲突。**
  MVD §13.2 要求用户勾选后**逐件**确认，但 §8B 规定「建衣成功 → 批次
  consumed」。当前实现按 §8B：同一日常批次在第一次建衣后即 consumed，
  其余区域无法再确认（用例
  `test_a_daily_batch_is_single_use_until_the_owner_approves_multi_item_confirmation`
  钉住此行为）。若按「逐件确认」实现，需要新的语义（例如批次保持 detected、
  记录已消费区域，或在最后一件确认后才 consumed），这属于产品规则变更，
  未擅自引入。
- **删除正式照片只删数据库行，不动磁盘文件。** 契约 §7 只规定「先 count 再删行」，
  且 MVD 把正式照片排除在临时清理之外；直接删文件会与「正式照片永久排除」冲突，
  也可能让仍在引用该照片的历史记录失效。代价是留下孤儿文件。是否需要物理删除
  并由谁回收，属未定语义，未擅自实现。
