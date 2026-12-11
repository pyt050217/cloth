# 第七阶段验收报告 — 照片上传与识别 API

- 日期：2026-12-11
- 分支：`mvp/two-day`
- 状态：**实现完成，等待审核**。
- 范围依据：`vision-api-contract.md` §1–§8A、`vision-clothing-architecture.md` §4/§6、
  MVD §13、`vision-test-plan.md`。
- 已实现：上传批次、识别、读取批次、服务端裁剪、原图/裁剪图二进制读取。
- 未实现（按审核时的选择延后）：`cleanup-photos` CLI。
- **未**执行 Migration 004、**未**改 `ai_wardrobe` 正式库、**未**创建正式衣物、
  **未**实现建衣事务、**未**改前端、**未**改 DeepSeek 模块、**未**新增依赖。

---

## 1. 本阶段新增/修改

| 文件 | 性质 | 作用 |
|---|---|---|
| `src/app/storage/images.py` | 新 | Pillow 解码、格式探测、像素炸弹防护、EXIF 剥离、重编码、裁剪 |
| `src/app/db/photo_batches.py` | 新 | 批次/原图/区域的读写，用户隔离与过期口径 |
| `src/app/api/photos.py` | 新 | 五个路由（上传、识别、读取、裁剪、二进制） |
| `src/app/api/errors.py` | 改 | 登记已批准的 `payload_too_large`(413)、`photo_required`(422) |
| `src/app/main.py` | 改 | 挂载 photos 路由 |
| `tests/conftest.py` | 改 | `api` fixture 为每个测试分配隔离的 `UPLOAD_ROOT` |
| `tests/test_storage_images.py` | 新 | 22 条 |
| `tests/test_db_photo_batches.py` | 新 | 14 条 |
| `tests/test_api_photos.py` | 新 | 62 条 |

复用的既有基础设施（未重写）：`storage/photos.py`、`db/file_deletions.py`、
`logging_setup.py`、`VisionSettings`、`UPLOAD_ROOT`、`ai/vision/*`。

---

## 2. 接口清单（已实现）

| 方法 | 路径 | 成功 | 失败 |
|---|---|---|---|
| POST | `/api/photos/batches` | 201 `{batch}` | 400 / 413 `payload_too_large` / 401 / 403 |
| POST | `/api/photos/batches/{id}/detect` | 200 `{batch_id,status,images,regions,notes}` | 404 / 400 / 502 / 503 |
| GET | `/api/photos/batches/{id}` | 200 同上 | 404 |
| POST | `/api/photos/batches/{id}/crops` | 200 `{crops,skipped}` | 400 / 404 |
| GET | `/api/photos/{image_id}` | 200 图片二进制 | 401（未登录）/ 404 |
| GET | `/api/photos/crops/{region_id}` | 200 裁剪图 | 404 |

裁剪图以 `region_id` 标识（**1.4 修订已获负责人批准**），不再返回冗余的
`crop_id`；URL 固定为 `/api/photos/crops/{region_id}`，同一区域重新裁剪后
URL 不变。已用测试确认该 URL 真能读回正确尺寸的图片、他人 404、
未裁剪的 region 404。契约 §5 的示例已同步修订。

---

## 3. 照片上传与存储

- 上传字节一律经 `storage/images.py`：按**真实内容**识别格式（只认
  JPEG/PNG/WebP）、拒绝截断与像素炸弹、**重新编码以剥离 EXIF**。
- 重新编码后若超过 5 MB，降级为 JPEG 重压；仍超限则拒绝。
- 落盘只经 `storage/photos.py`：文件名是服务端 UUID，
  `resolve_inside()` 断言仍在 `UPLOAD_ROOT` 内（同时挡住 `..` 与符号链接）。
- 每个批次一个目录：`staging/<user>/<batch>/original/<photo>.<ext>`；
  裁剪图在 `.../crop/`。
- 写库失败时删除已落盘文件；重新裁剪覆盖 `crop_path` 时把旧路径写入
  `photo_file_deletions`（`reason=orphan`），避免留下无引用文件。

---

## 4. 识别流程与坐标信任

```
上传 → 建批次(uploaded) → detect
  → 读回服务端保存的重编码图片
  → VisionRequest（1–3 / 1–8 张，5MB/张，20MB 合计，再校验一次）
  → QwenVisionClient.detect → VisionOutputParser.parse(服务端尺寸)
  → replace_regions（状态检查 + 条件更新）
```

- 坐标只来自模型输出，并由 Parser 用**服务端解码出的尺寸**校验：
  非负、`x+w ≤ 宽`、`y+h ≤ 高`、短边 ≥ 128。
- 客户端提交的 `regions`/`crop`/`user_id` 一律不采信（有测试钉住）。
- 真实 Qwen 再次给出越界框（见 §8），Parser 按 T1 丢弃并给 note。
- 模型调用前**不加行锁、不跨网络持有事务**；并发消费/取消/过期由
  `replace_regions` 的条件更新兜底，不会覆盖已确认状态。

---

## 5. API 安全核对

| 项 | 结论 | 依据 |
|---|---|---|
| 身份只来自会话 | ✅ | 路由无 `user_id` 参数；`current_user` 只读 Cookie |
| 客户端 user_id 被忽略 | ✅ | 上传用例构造库内 `user_id` 验证 |
| CSRF | ✅ | 中间件在认证前拦截；无 CSRF 的上传 403 |
| 未登录 + 有 CSRF | ✅ 401 | 用例 `test_upload_without_a_session_but_with_csrf_is_401` |
| 图片大小/格式/数量 | ✅ | 5MB / 20MB / 1–3 / 1–8，超限 400 或 413 |
| 路径穿越 | ✅ | HTTP 层用例：库里改成 `../../x` 或符号链接都 404 |
| 跨用户隔离 | ✅ | 批次、图片、区域、裁剪全部 404（与不存在同响应） |
| 过期批次 | ✅ 404 | 读取、识别、裁剪、二进制均按 `expires_at` |
| 不泄露 Key/路径/Traceback | ✅ | 模型错误回固定文案；crops 响应不再含 `staging/…` |
| 不信任客户端坐标 | ✅ | 见 §4 |

---

## 6. 测试结果

| 文件 | 用例数 | 结果 |
|---|---|---|
| `tests/test_storage_images.py` | 22 | 通过 |
| `tests/test_db_photo_batches.py` | 14 | 通过 |
| `tests/test_api_photos.py` | 62 | 通过 |
| 本阶段合计 | **98** | **98 passed** |
| 全量后端 | **1033** | **1033 passed**（单次约 9 分 11 秒） |

覆盖点（对应 vision-test-plan.md）：

- 上传成功、0/4/9 张、未知 kind、伪装 MIME、合计超 20 MB(413)、未登录、无 CSRF。
- 单件 1–3 张、日常 1/8 张。
- 多区域识别、空 regions(200+note)、局部非法丢弃、`warmth_level` 非法置 null。
- 模型超时/401/429/503 → 503 且批次保留；顶层非法 → 502。
- 持久化与跨重启读取（建议属性完整，读取不再调模型）。
- 跨用户隔离、过期 404、consumed 拒绝再识别、客户端坐标被忽略。
- 路径穿越与符号链接逃逸（HTTP 层）。
- 声明超大尺寸的 PNG → 400 而非 500；慢模型不阻塞健康检查；
  模型期间过期不写入；旧裁剪图入清理队列；responses 不含内部路径。
- 不创建任何 `garments` 行。
- 并发：慢模型期间健康检查不被阻塞；模型调用期间批次过期则不写入。

所有自动化测试**不访问网络**，模型一律 `FakeVisionClient` 或注入替身。

---

## 7. 数据库副作用

- 只写五张照片相关表：`photo_batches` / `photo_batch_images` /
  `photo_regions` / `photo_file_deletions`（仅重新裁剪时）。
- `garments` 计数在上传与识别后仍为 0（有测试）。
- 所有测试用 `ai_wardrobe_test`；`conftest` 的库名护栏未改动。
- **未**执行 Migration 004；测试库的建表来自 `schema.sql`（既有机制）。

---

## 8. 真实 Qwen 端到端冒烟（手工）

用 `FakeVisionClient` 之外的真实链路（上传 → detect → 读取 → 裁剪），
只读公开示例图，写入临时 `UPLOAD_ROOT` 与测试库。

| # | 输入 | HTTP | 耗时 | 结果 |
|---|---|---|---|---|
| 1 | 1 张单件 T 恤 | 200 | 5.11s | 0 个区域；模型框越界（710px 宽 / 800px 原图）→ T1 丢弃 + note |
| 2 | 1 张日常穿搭 | 200 | 9.56s | 3 个区域，全部通过，读取与裁剪各 200 |
| 3 | 同上（修复后复跑） | 200 | 20.40s | 1 个区域通过、2 个因短边/越界丢弃；crops 200 |

三次均在响应里创建 `garments` 0 行；裁剪图不泄露内部路径。
模型仍会给出越界坐标，说明**服务端二次校验必须保留**。

---

## 9. 需要审核人确认的偏离 / 遗留

1. **裁剪图以 `region_id` 标识**：已获负责人批准并修订契约，不再返回
   `crop_id`。见 §2。
2. **上传按原始字节校验 20 MB，detect 前按重编码后的字节再校验一次**。
   压缩极好的 PNG 重编码后可能变大，此时上传 201、detect 返回 400
   （提示重新上传）。这是服务端行为造成的边界，不是客户端错误。
3. **请求体在 FastAPI 解析阶段就已 spool 到临时文件**：20 MB 上限是在
   读文件时逐张累计检查的，不能阻止超大 multipart 体先落盘。若要更严格，
   需加请求体大小中间件（会改动全局行为，本轮未做）。
4. **`cleanup-photos` CLI 未实现**（审核时选择延后）。当前无入口自动清理
   过期批次；重新裁剪产生的旧文件已入队，但队列暂无消费者。
5. **区域坐标上限 64 个/次**（`MAX_CROPS_PER_REQUEST`）为新增的防护性上限，
   契约未规定。
6. `image_index` 仍由模型给出；Parser 校验它落在已提供图片范围内。

---

## 10. Git 提交与工作区

本阶段提交（在第六阶段归档 `c957c6b` 之后）：

```
1cd382d fix(api): close the security-review findings on the photo routes
790bb06 test(api): prove path traversal and symlink escapes are blocked over HTTP
cd30666 test(api): drop a dead fixture from the photo tests
8982145 fix(api): stop holding a row lock across the model call
9b5410e feat(api): add the photo upload and recognition routes
d572cb1 feat(api): register payload_too_large and photo_required
a42f994 feat(db): add the recognition-batch repository
e97217c feat(storage): normalise uploaded images with Pillow
```

- 工作区 **干净**（`git status --porcelain` 无输出）。
- 未 push、未 amend、未使用 `git add -A/.`。
- 新增依赖：**无**（`requirements.lock` 未改）。
- DeepSeek 的 `client.py` / `parser.py` / `compose.py`：**零 diff**。

---

## 11. 代码审查

本阶段做了一次独立的安全审查，确认 7 个缺陷并已全部修复（`1cd382d`）：

| # | 缺陷 | 修复 |
|---|---|---|
| 1 | 声明超大尺寸的 PNG 抛 `DecompressionBombError` → 500 | 显式捕获 → `InvalidImage` → 400 |
| 2 | async 路由里做同步 DB/磁盘/网络工作，慢识别冻住事件循环 | 改为同步端点 / 线程池执行 |
| 3 | detect 回显旧 status（uploaded） | 返回写入后的 detected |
| 4 | crops 响应泄露 `staging/…` 内部路径 | 移除 `path` 字段 |
| 5 | 重新裁剪覆盖 `crop_path`，旧文件永远清不掉 | 旧路径入删除队列 |
| 6 | 模型调用期间批次过期仍写入区域 | 条件更新加 `expires_at`；过期/消失 → 404 |
| 7 | `/crops` 不限制 `region_ids` 长度 | 上限 64 |
