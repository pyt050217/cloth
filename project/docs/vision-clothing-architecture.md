# 衣物照片与视觉识别 — 技术架构设计

- 状态：**设计稿（1.1，P1/P2/P3 已并入）；本阶段不实施**
- 依据：MVD 1.6 §13、R1′、D12′、D12″；ADR-0005；`design.md`
- 适用范围：`mvp/two-day` 分支
- 约束：本文只描述设计。**不执行 Migration、不写业务代码、不调用真实 Qwen。**

---

## 1. 当前代码的真实结构（设计依据，非猜测）

| 主题 | 现状（已核对源码） |
|---|---|
| 建表 | `db/schema.sql` 幂等初始化；`init-db` 只在真空库建 baseline |
| 迁移 | `db/migrations/NNN_*.sql`，按文件名升序，单事务，失败回滚且不记版本；已有 001–003 |
| 迁移状态 | `schema_migrations(version, applied_at)`；未知/不一致版本一律 `MigrationStateError` |
| 组合外键 | 父表有 `unique (user_id, id)`；子表用 `(user_id, x_id) → 父(user_id, id)`（MVD §11.2） |
| 衣物表 | `garments` 有 `id, user_id, location_id, name, category, wash_status, ...`，**无任何照片列** |
| 事务边界 | `api/deps.py::get_db` 为每请求一连接，**路由成功返回即 `conn.commit()`**；异常则回滚 |
| 错误体 | `{"error": <固定码>, "message": <中文>, "details"?: {...}}`；码集合固定（含 `model_unavailable` 503、`model_output_invalid` 502） |
| CSRF | `CsrfMiddleware` 在认证前拦截 `POST/PUT/PATCH/DELETE` |
| 模型传输 | `ai/client.py`：标准库 `urllib`，`Transport = Callable[[url, headers, payload, timeout], (status, body)]` 可注入；密钥在异常与 `repr` 中脱敏 |
| Settings | `settings.py` 每个模型一套独立函数（`load_deepseek_settings`），缺失即报变量名、不猜默认值；禁止 `api.deepseek.com` |
| 依赖 | 后端仅 `fastapi / uvicorn / psycopg[binary]`；**未安装 `python-multipart`** |
| 前端 | React 19 + Vite，`App.tsx` 仍是占位页；**未新增任何前端依赖** |

> 结论：照片能力要落地，必须新增**表**（`garment_photos`）与**依赖**（`python-multipart`）；
> 两者都已有批准（MVD D12′ / §13.2），但**均未执行**。

---

## 2. 最终推荐架构

```
前端
 │  multipart/form-data
 ▼
api/photos.py  (新路由)                 ── 认证 + CSRF（复用中间件）
 │  ① 校验文件：大小 / MIME / 解码 / 像素 / EXIF
 │  ② 存盘（随机名，用户隔离目录）
 │  ③ 采样 8 张以内 → VisionClient
 │  ④ Parser 严格校验 → 生成「识别草稿」（不落业务表）
 │  ⑤ 返回原图 id + 区域列表（含坐标/裁剪 URL）
 ▼
ai/vision/          ── 只做「图片 → 结构化草稿」，不碰 DB
 ├ client.py            QwenVisionClient / FakeVisionClient
 ├ prompt.py            SYSTEM_PROMPT + build_user_prompt
 ├ schemas.py           VisionCandidate / VisionRequest / VisionResponse
 └ parser.py            VisionOutputParser（严格，不宽松）
 ▼
storage/photos.py   ── 文件系统读写、路径生成、校验、清理（唯一碰文件的地方）
 ▼
db/garment_photos.py ── 只碰 DB；照片与衣物的关联、计数约束
```

依赖方向严格向下：`api → (ai, storage, db) → core`。
`ai/vision/*` **不得** import `app.db` / `app.api` / `app.core`（Category 映射例外，见 §3.3）。

---

## 3. 关键设计决策

### 3.1 为什么「识别草稿」不落库

现有业务表没有「草稿」概念。为识别结果建草稿表会把**未确认数据**引入正式数据模型，
违反「AI 结果确认后才写入正式数据」。

**方案：识别结果只存在于响应里 + 短生命周期的临时目录。**

- 原图与裁剪图写入 `<uploads>/staging/<user_id>/<batch_id>/`。
- `batch_id`（即任务 ID）由服务端生成，随响应返回。
- 临时目录 30 分钟清理（后台惰性清理：每次上传前扫一次，超过 TTL 的删掉）。
- 用户确认时，把裁剪图从 staging **移动**到正式目录并写 `garment_photos`；同一事务成功后原图一起迁移或删除。

代价：进程重启会丢 staging（内存无状态，磁盘仍在）。**可接受**——草稿本就允许过期。
如果负责人要求草稿跨重启存活，则必须新增 `vision_jobs` 表，见 §7 待决策。

### 3.2 存储布局（路径与命名）

```
UPLOAD_ROOT/                      # 环境变量 UPLOAD_ROOT，默认 ./var/uploads
  staging/<user_uuid>/<batch_uuid>/original/<photo_uuid>.<ext>
  staging/<user_uuid>/<batch_uuid>/crop/<crop_uuid>.<ext>
  garments/<user_uuid>/<garment_uuid>/<photo_uuid>.<ext>
  .tmp/<random>.part              # 写盘时先落这里再 rename
```

规则：

1. **文件名只用服务端生成的 UUID**，绝不使用客户端文件名（含扩展名也从校验后的真实格式推导）。
2. 每个路径在拼接后统一做 `Path.resolve()` 并断言仍在 `UPLOAD_ROOT` 下（防路径穿越）。
3. 目录按 `user_id` 分层，**访问任何文件前都先查 DB 归属**，不靠「URL 难猜」。
4. 先写 `.tmp`，`os.replace` 原子改名；失败只删临时文件。
5. `UPLOAD_ROOT` 不得位于 Web 静态目录内（当前项目也没有静态目录挂载）。

### 3.3 Category 映射

`core.models.Category` 是唯一品类定义（`top/bottom/dress/shoes`）。
`ai/vision/schemas.py` 直接 `from app.core.models import Category`，
**不新建第二套枚举**。Parser 拒绝任何不在该枚举内的值。
（这是 `ai/` 依赖 `core` 的唯一理由，与 `ai/schemas.py` 现有做法一致。）

### 3.4 保暖等级

`warmth_level` 只能是 `1..5` 的整数或 `null`。视觉模型只给**建议**；
Parser 不做「猜测补全」，`null` 原样保留，前端标注「建议值，待确认」。

### 3.5 模型输入：Data URL，不外链

Qwen 请求里图片用 **Base64 Data URL** 内联，不传外部 URL。
理由：项目不允许服务端代客户端抓取任意地址（MVD §13.6），内联也避免了二次下载。

### 3.6 每件衣物 1–3 张照片的保证

数据库层：

- `garment_photos` 上 `check (source_type in ('direct_upload','daily_photo_crop'))`
- 部分唯一索引：同一衣物同一 `position` 唯一。
- **上限 3**：用 `BEFORE INSERT` 触发器计数（`if count >= 3 then raise`）。
  不用「应用层数一下」——并发下会漏。
- **下限 1**：不在 DB 强制（会造成「衣物与照片必须同时插入」的死结）；
  由 `POST /api/garments` 的**同一事务**保证：衣物插入后立刻插入照片，任一步失败整体回滚。
  已有草稿规则不变：`confirmation_status` 默认 `confirmed`，但**照片缺失时不允许创建**。

---

## 4. 数据库 ER 关系（1.2 最终版）

```
users (id)                                   ← 已有
  │
  ├──< locations (user_id, id)                ← 已有，unique(user_id,id)
  │        ▲
  │        │ (user_id, location_id) restrict
  ├──< garments (user_id, id)                 ← 已有，无照片列
  │        ▲
  │        │ (user_id, garment_id) restrict
  │        │
  │   garment_photos (id, user_id, garment_id, ...)   ← 新增
  │
  └──< photo_batches (id, user_id, kind, status, expires_at)   ← 新增（P4）
           ▲
           │ (user_id, batch_id) cascade
           │
      photo_batch_images (id, user_id, batch_id, ...)  ← 新增（原图，24h）
           ▲
           │ (user_id, batch_image_id) cascade
           │
      photo_regions (id, user_id, batch_id, image_id, crop_x/y/w/h, ...) ← 新增（识别区域）
```

> 原图必须**单独建表**：P5 要求原图最长保留 24 小时且可被清理，
> 而 `garment_photos` 存的是**永久**的正式照片。两者生命周期不同，
> 混在一张表里会让清理任务误删正式照片。

### 4.1 `garment_photos`（正式衣物照片，永久）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | `uuid pk default gen_random_uuid()` | |
| `user_id` | `uuid not null references users(id) on delete cascade` | 组合外键与隔离 |
| `garment_id` | `uuid not null` | |
| `photo_path` | `text not null` | **相对** `UPLOAD_ROOT` 的路径 |
| `source_type` | `text not null` | `direct_upload` / `daily_photo_crop` |
| `source_batch_id` | `uuid null` | 溯源用；批次过期后**不级联删正式照片** |
| `crop_x, crop_y, crop_w, crop_h` | `integer null` | 原图像素坐标；direct 为 NULL |
| `width, height` | `integer not null` | 重编码后像素 |
| `byte_size` | `integer not null` | |
| `sha256` | `bytea not null` | 内容指纹（去重提示） |
| `position` | `smallint not null` | 1..3 |
| `created_at` | `timestamptz not null default now()` | |

```sql
constraint garment_photos_user_garment_fkey
    foreign key (user_id, garment_id) references garments (user_id, id)
    on delete restrict,
constraint garment_photos_crop_pair check (
    (source_type = 'direct_upload' and crop_x is null and crop_y is null
     and crop_w is null and crop_h is null)
    or (source_type = 'daily_photo_crop' and crop_x >= 0 and crop_y >= 0
        and crop_w >= 128 and crop_h >= 128)
),
constraint garment_photos_position_range check (position between 1 and 3),
constraint garment_photos_user_id_id_key unique (user_id, id),
constraint garment_photos_garment_position_key unique (garment_id, position)
```

- `on delete restrict`：衣物软删除不动照片；物理删衣物被拦下（与既有风格一致）。
- **用户删除**：`garments.user_id → users on delete cascade` 级联删衣物，照片随之级联。
  已用真实库验证：带衣物的用户可被删除，级联正常。

### 4.2 `photo_batches`（识别草稿，24h）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | `uuid pk default gen_random_uuid()` | |
| `user_id` | `uuid not null references users(id) on delete cascade` | |
| `kind` | `text not null` | `single_garment` / `daily_photo` |
| `status` | `text not null default 'uploaded'` | `uploaded` / `detected` / `consumed` / `cancelled` |
| `created_at` | `timestamptz not null default now()` | |
| `expires_at` | `timestamptz not null default now() + interval '24 hours'` | |
| `consumed_at` | `timestamptz null` | 确认建衣后置位 |

```sql
constraint photo_batches_kind check (kind in ('single_garment','daily_photo')),
constraint photo_batches_status check (
    status in ('uploaded','detected','consumed','cancelled')),
constraint photo_batches_user_id_id_key unique (user_id, id)
```

索引：`(user_id, expires_at)` 供清理任务扫描；`(user_id, created_at)` 供列表。

### 4.3 `photo_batch_images`（原图，24h）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | `uuid pk` | |
| `user_id` | `uuid not null references users(id) on delete cascade` | |
| `batch_id` | `uuid not null` | |
| `original_path` | `text not null` | 原图相对路径 |
| `width, height, byte_size` | `integer not null` | 重编码后 |
| `created_at` | `timestamptz not null default now()` | |

```sql
constraint photo_batch_images_user_batch_fkey
    foreign key (user_id, batch_id) references photo_batches (user_id, id)
    on delete cascade,
constraint photo_batch_images_user_id_id_key unique (user_id, id)
```

### 4.4 `photo_regions`（识别出的衣物区域，24h）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | `uuid pk` | |
| `user_id` | `uuid not null references users(id) on delete cascade` | |
| `batch_id` | `uuid not null` | |
| `image_id` | `uuid not null` | |
| `crop_x, crop_y, crop_w, crop_h` | `integer not null` | **服务端校验后**的坐标 |
| `suggested_category` | `text null` | 非法则为 NULL（T1） |
| `suggested_color` | `text null` | |
| `suggested_style_tags` | `text[] null` | |
| `suggested_warmth_level` | `integer null` | 非法/缺失为 NULL（T2） |
| `confidence` | `text null` | |
| `crop_path` | `text null` | 用户勾选后生成的裁剪图 |
| `created_at` | `timestamptz not null default now()` | |

```sql
constraint photo_regions_user_batch_fkey
    foreign key (user_id, batch_id) references photo_batches (user_id, id)
    on delete cascade,
constraint photo_regions_user_image_fkey
    foreign key (user_id, image_id) references photo_batch_images (user_id, id)
    on delete cascade,
constraint photo_regions_crop_valid check (
    crop_x >= 0 and crop_y >= 0 and crop_w >= 128 and crop_h >= 128),
constraint photo_regions_warmth check (
    suggested_warmth_level is null
    or suggested_warmth_level between 1 and 5)
```

#### 建议属性持久化 —— **已定案：持久化**

负责人倾向持久化，理由成立，且与 P4 的草稿跨重启目标一致：

- 用户可能中途退出审核（关页面、换设备、服务重启）。若不持久化，
  `GET /api/photos/batches/{id}` 只能返回坐标、属性为空 → 必须**重新调用 Qwen**，
  既浪费额度，也让「同一批照片两次识别结果不同」成为可能。
- 持久化后，草稿是**自足**的：只要批次未过期，任何时候都能恢复完整审核界面。
- 代价只是 `photo_regions` 多几个可空列，且都在 24h 内随批次级联删除。

**边界（避免越权）：**

| 规则 | 说明 |
|---|---|
| 只存**模型原始建议**，不存用户修改 | 用户修改只在确认建衣时写入 `garments`，不写回 `photo_regions` |
| 非法值存 `null` | T1 区域非法则整行不建；T2 的 `warmth_level` 非法存 `null` |
| 不存原始提示词/原始回复 | 符合 R9 隐私规则 |
| `crop_path` 仅在用户勾选并裁剪后写入 | 之后转入正式目录，不入清理队列 |

### 4.5 级联与清理矩阵

| 事件 | `garment_photos` | `photo_batches` / images / regions | `photo_file_deletions` | 文件 |
|---|---|---|---|---|
| 衣物软删除 | 保留 | 无关 | 无关 | 保留 |
| 物理删衣物 | **RESTRICT 拦下** | 无关 | — | — |
| 删除用户 | 随衣物 cascade | cascade | 由清理任务处理 | 清理任务回收 |
| 草稿过期（24h，未确认） | — | **入队路径后删行** | **新增行** | 清理任务删除 |
| 用户主动取消 | — | 置 `cancelled` → 同上 | 新增行 | 清理任务删除 |
| 确认建衣成功 | 新增行（指向**已迁移**的裁剪图） | 置 `consumed` | **裁剪图不入队** | 裁剪图**移入正式目录** |
| consumed 批次过期 | **不受影响** | 入队原图后删行 | 新增行（仅原图） | 原图删除，正式照片保留 |
| 文件删除失败 | — | 已删（追踪在队列） | `attempts+1`、退避 | 下轮重试 |
| `--dry-run` | 不变 | 不变 | 不变 | 不变 |

---

## 4A. Migration 004 设计（不执行）

文件名：`004_garment_photos_and_batches.sql`。

内容：

1. `create table if not exists garment_photos (...)` + 约束 + 2 个索引。
2. `create table if not exists photo_batches (...)` + 约束 + 2 个索引。
3. `create table if not exists photo_batch_images (...)` + 约束。
4. `create table if not exists photo_regions (...)` + 约束 + 索引 `(user_id, batch_id)`。
5. **`create table if not exists photo_file_deletions (...)`** —— 待删文件队列（见 §4.6）。
6. **不改任何已有表**：`garments` / `locations` / `users` 原样不动。
7. **可重复执行**：全部 `create ... if not exists`，与 003 风格一致。
8. **不加**「每件衣物至少 1 张照片」的约束（历史数据兼容，见 D17）。

### 4.6 `photo_file_deletions`（待删文件队列，1.3 新增）

存在理由：**数据库行删除后，文件路径不能一起消失**。若先删批次行再删文件，
一旦文件删除失败就永远不知道删哪个文件（违规于「不得先删除数据库追踪信息
再丢失文件清理能力」）。所以文件路径先入队，**只有文件确认删除后**才删队列行。

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | `bigserial pk` | |
| `path` | `text not null` | **相对** `UPLOAD_ROOT` 的路径 |
| `reason` | `text not null` | `expired` / `cancelled` / `consumed` / `orphan` |
| `attempts` | `integer not null default 0` | 已尝试次数 |
| `last_error` | `text null` | 最近一次失败原因（不含密钥/图片内容） |
| `next_attempt_at` | `timestamptz not null default now()` | 退避重试时间 |
| `created_at` | `timestamptz not null default now()` | |

```sql
constraint photo_file_deletions_reason check (
    reason in ('expired','cancelled','consumed','orphan')),
constraint photo_file_deletions_path_not_blank check (length(btrim(path)) > 0)
```

索引：`(next_attempt_at)` 供 worker 取到期任务；`unique (path)` 避免同一文件重复入队
（`insert ... on conflict (path) do nothing`）。

**关键不变量：**

| 规则 | 保证 |
|---|---|
| 正式照片路径**永远**不入队 | `garment_photos.photo_path` 不对应任何入队逻辑；有测试钉住 |
| 队列行只在文件确认不存在后删除 | 删除顺序：删文件 → 删队列行 |
| 多次失败不阻塞其它文件 | 单条失败只更新 `attempts`/`last_error`/`next_attempt_at` |
| 幂等 | 文件已不存在视为成功，直接删队列行 |

---



升级安全性：

- 现有库有数据 → 迁移只新增表，不触碰行。
- 失败 → 单事务回滚，不写 `schema_migrations` 版本（既有机制）。
- 迁移后不自动补历史衣物照片。

回滚：本迁移无 `drop`；如需回退，须人工确认后单独编写（沿用项目「不擅自写破坏性迁移」的规则）。

---

## 4B. 清理流程与异常恢复（1.3 定案）

### 4B.1 触发方式

独立 CLI 命令 + 操作系统定时调度，**不依赖 Web 服务**：

```
python -m app cleanup-photos [--dry-run] [--now ISO8601]
```

- 建议 cron 每小时一次：`0 * * * * cd /path/backend && .venv/bin/python -m app cleanup-photos >> logs/cleanup.log 2>&1`
- 或 systemd timer（等价）。
- **不用** FastAPI 后台线程，不引入 Redis/Celery，不新增运行时依赖。

### 4B.2 过期判据

**一律以数据库 `expires_at` 为准**，绝不以文件 mtime 推断。

### 4B.3 单次运行的步骤

```
1. 取「到期草稿」：select ... from photo_batches
      where expires_at < now() and status <> 'consumed'
2. 对每个批次（同一事务）：
     a. 把其原图路径 + 未转正裁剪图路径 入队 photo_file_deletions
        (insert ... on conflict (path) do nothing)
     b. 删除批次行（级联 images/regions）
     commit
3. 取「consumed 批次」：expires_at < now() and status='consumed'
     a. 只入队其「原图」路径 —— 裁剪图已在正式目录，禁止入队
     b. 删除批次行
     commit
4. 清理队列：select ... from photo_file_deletions
      where next_attempt_at <= now() order by id limit N  (for update skip locked)
     对每条：删文件（不存在也算成功）→ 删队列行；失败 → attempts+1、记 last_error、退避
5. 回收孤儿文件（可选，开关控制）：扫描 staging 下无 DB 引用的文件 → 入队 reason='orphan'
```

### 4B.4 关键安全不变量

| # | 不变量 | 实现 |
|---|---|---|
| 1 | 正式照片永不被临时清理 | 只对 `staging/` 下路径入队；`garments/` 前缀路径**拒绝入队**（代码断言 + 测试） |
| 2 | 数据库追踪不早于文件 | 先把路径写入队列，再删批次行；文件删除后才删队列行 |
| 3 | 幂等 | 文件已不存在 = 成功；`on conflict (path) do nothing` |
| 4 | 可重试 | `attempts`、`last_error`、`next_attempt_at` 退避；不清零追踪 |
| 5 | 并发安全 | 队列行 `select ... for update skip locked`；多进程不会重复处理同一条 |
| 6 | 不误删他人照片 | 路径含 `user_id`，但删除只按队列行走，不按用户扫描 |

### 4B.5 退避策略

`next_attempt_at = now() + interval '5 minutes' * least(attempts, 12)`（上限 1 小时）。
连续失败不会阻塞后续文件；超过阈值只记录、继续重试，**不自动丢弃队列行**
（丢弃追踪等于永远不知道要删哪个文件，违反要求 8）。

### 4B.6 输出格式（不含敏感图片内容）

```
cleanup-photos: expired_batches=12 consumed_batches=3 files_deleted=27
                files_failed=1 elapsed_ms=1843 backlog=1
cleanup-photos: failed path=staging/<uuid>/<uuid>/original/<uuid>.jpg
                reason=permission denied attempts=2
```

- 只输出路径、数量、耗时、原因；**不输出图片内容、不输出用户身份**。
- 路径中的 UUID 不可反推用户；如需更严格可只输出 basename。

### 4B.7 `--dry-run`

只统计与打印将要删除的批次/文件数，**不删行、不删文件、不入队**。

---

## 5. 设计问题逐条回答（1.2，已按 P4/P5/P6 更新）

**1. 原始日常照片是否单独建表？**
**是**（P4/P5 定案后修正初稿）。原图生命周期 ≤24h 且会被清理，正式照片是永久的，
两者不能共用 `garment_photos`。新增 `photo_batch_images` 存原图、
`photo_regions` 存识别区域、`photo_batches` 存批次。

**2. 原图与裁剪图如何关联？**
`photo_regions` 通过 `(user_id, image_id)` 关联原图，并存 `crop_x/y/w/h`（原图像素坐标）。
确认建衣时生成 `garment_photos` 行，用 `source_batch_id` 溯源；批次过期**不级联删**正式照片。

**3. 删除衣物时如何处理关联照片？**
- 软删除衣物 → 照片**保留**（历史计划/事件可能引用）。
- 物理删衣物 → `on delete restrict` 拦下（与既有风格一致）。
- 删除用户 → `garments` cascade，照片随之 cascade（已用真实库验证可行）。

**4. 删除原图时如何处理已确认的衣物照片？**
裁剪图已独立重编码并迁入正式目录，**不依赖原图**。原图 24h 后被清理，
`source_batch_id` 成为可空悬空引用，查询时容忍。

**5. 如何保证 1–3 张有效照片？**
上限 3：`BEFORE INSERT` 触发器计数 + `unique(garment_id, position)`（并发下应用层数数会漏）。
下限 1：**只在新创建事务内**由应用层保证；DB 不强制（D17，历史数据兼容）。

**6. 如何避免文件系统与 PostgreSQL 事务不一致？**
**写临时文件 → 开事务 → 写 DB 行 → rename 到正式目录 → commit**。
- commit 失败但 rename 已发生 → 孤儿文件，由清理任务按「无 DB 引用」删除（幂等）。
- 先 rename 后 commit 的顺序保证 DB 永远不指向不存在的文件。

**7. Migration 如何安全升级现有数据库？**
`004_garment_photos_and_batches.sql`：只 `create table if not exists`，
不改任何已有表，不加「至少一张」约束，可重复执行（见 §4A）。

**8.（新增，P4）草稿如何清理？**
定时任务扫 `photo_batches.expires_at < now()` → 删除 batch 行（级联 images/regions）
→ 删文件 → 记日志。失败保留行、下轮重试。幂等。

**9.（新增，P6）上传目录如何定位？**
`UPLOAD_ROOT` 默认 `./var/uploads`，相对**后端项目根**解析（用 `Path(__file__)` 定位，
不用 cwd）。env 可覆盖。不位于 public/static。加入 `.gitignore`。

---

## 5A. 两条流程共用同一个「正式衣物创建事务」

单件录入（A）与日常照片（B）**最终汇入同一条创建路径**，
差别只在照片从哪来：

```
A: 上传 → Qwen 识别 → 用户确认属性 ─┐
                                      ├→ POST /api/garments (multipart)
B: 上传 → 检测区域 → 用户勾选 → 裁剪 ─┘        │
                                              ▼
                        ┌─────────────────────────────────┐
                        │ 单一事务（api/garments.py）      │
                        │ 1. 校验字段（core.validate_garment）│
                        │ 2. 校验 photo_ids 归属 + 1–3 张  │
                        │ 3. insert garments               │
                        │ 4. insert garment_photos × N     │
                        │ 5. rename 裁剪图 → 正式目录      │
                        │ 6. 置 photo_batches.status=consumed │
                        │ commit                           │
                        └─────────────────────────────────┘
```

要点：

- **A 与 B 不各自实现一遍插入逻辑**。B 只多一步「从 batch 里取已裁剪的图」。
- `photo_ids` 既可以是批次裁剪图，也可以是直接上传图；服务端统一校验
  「属于当前用户 + 未被消费 + 未过期」。
- 任一步失败 → 整个事务回滚；已 rename 的文件成为孤儿，由清理任务回收，
  **不会**出现「有照片行但没文件」或「有衣物但没照片」。
- 未确认草稿（`status != consumed`）不会产生任何 `garments` 行。

---

## 6. 安全策略（对应任务 B）

| 风险 | 措施 |
|---|---|
| 伪装 MIME | 不信任 `Content-Type`；用 `imghdr` 式**魔数检测**（自实现，标准库无稳定 API）判定真实格式，只接受 JPEG/PNG/WebP |
| 超大文件 | 边读边计数，超过 5 MB 立即中止；请求级 20 MB 上限由读取层累计 |
| 图片炸弹（像素） | `Pillow` 解码 + `Image.MAX_IMAGE_PIXELS` 与自设上限；超限 → 400 |
| 解码失败 | 捕获解码异常 → 400，不写盘 |
| EXIF 泄漏（GPS/设备） | **服务端重新编码**为无 EXIF 的图（JPEG/PNG/WebP 重写） |
| 路径穿越 | 文件名全 UUID；拼接后 `resolve()` 断言前缀 |
| 越权读取 | 每次读文件前查 `garment_photos` 归属；URL 用 UUID，不可枚举 |
| 客户端伪造坐标 | 坐标来自模型输出 + 服务端裁剪，**不读客户端坐标** |
| 密钥泄漏 | 复用 `_SafeStr` 式脱敏；异常与 `repr` 不含 Key |
| 临时文件残留 | 写前 `.tmp`，失败即删；定时清理 staging |

> ⚠️ **需要新增依赖**：EXIF 清理、像素上限、重编码、裁剪都需要图像库。
> 标准库只够做「魔数 + 尺寸读取」。见 §7 待批准项。

---

## 7. 决策状态总表（1.2）

| # | 事项 | 状态 |
|---|---|---|
| **P1** | `Pillow` 依赖 | ✅ 批准（`Pillow==13.0.0`） |
| **P2** | `POST /api/garments` 改 multipart | ✅ 批准 A 方案；历史兼容见 §7A |
| **P3** | 新错误码 `payload_too_large`(413) / `photo_required`(422) | ✅ 批准并登记 |
| **P4** | 识别草稿持久化 | ✅ **批准**：`photo_batches` 表、24h、与 user 绑定、跨重启保留 |
| **P5** | 照片保留期限 | ✅ **批准**：正式照片随衣物；原图 ≤24h；裁剪图确认后转正；草稿 24h 清理；取消可提前 |
| **P6** | 上传目录 | ✅ **批准**：`UPLOAD_ROOT=./var/uploads`，相对后端根，可覆盖，不入静态目录，加 `.gitignore` |
| **T1** | 单区域非法 | ✅ **批准**：局部丢弃 + note；顶层结构非法仍 502；坐标服务端校验、裁剪服务端执行 |
| **T2** | `warmth_level` 非法/缺失 | ✅ **批准**：置 `null`，不丢区域 |
| **T3** | `regions=[]` | ✅ **批准**：200 + note；非法 JSON 502；不可用 503 |

**仍待定：** 前端交互细节、历史衣物补录策略（D17 已明确另议）。

---

## 7A. P2 兼容性审计（本阶段核查结果）

审计对象：把 `POST /api/garments` 从 JSON 改为 `multipart` 会破坏什么。

| 项 | 实际情况 | 影响 |
|---|---|---|
| `tests/test_api_garments.py` 里的 POST 调用点 | **2 处直接调用**（第 75 行 `_create` 助手内部、第 601 行鉴权测试）+ **28 处经 `_create()` 助手** | 只需改 `_create()` 一个函数体 + 1 处直接调用，**不是 37 个独立用例逐个改** |
| `tests/test_api_locations.py` | 第 427 行一次 POST 建衣物（衔接生成接口的测试） | 单点修改 |
| 其他测试文件建衣物 | `test_api_outfits_generate.py` / `test_api_outfits_errors.py` **直接调 `db.garments.create_garment`**，不走 HTTP | **完全不受影响** |
| 读路径 | `GET /api/garments`、`GET /api/garments/{id}` 返回的是既有字段 | 响应**新增** `photos` 字段；既有断言用 `g["name"]` 等，不受影响 |
| `PATCH` / `DELETE` | 不涉及照片 | 不受影响 |
| 历史数据 | 现有衣物无照片行 | 读路径返回 `photos: []`；**DB 不强制下限**，历史行不会破坏迁移或查询 |
| 已验收的 DeepSeek 模块 | 不涉及衣物创建 | 不受影响 |

**结论：** 兼容成本集中在 3 个测试调用点，远小于初稿估计的「现有 JSON 测试全要改」。
实施时按 TDD：先让 `_create()` 改发 multipart，再逐个确认断言。

---

## 8. 本阶段实际范围（1.1）

**已做：**
- 安装并锁定 `Pillow==13.0.0` 与 `python-multipart==0.0.34`。
- 同步 `mvp-two-day-plan.md`（T5.1、完工清单第 8 条、§5 错误码与接口表）。
- 更新 MVD 至 1.6（D12″、D17、§13.7 定案、§11.6 第 10 条）。
- 修订三份视觉设计文档，补 P2 兼容性审计。

**未做（按要求）：**
- 不建表、不写 migration、不执行 migration。
- 不写 `api/photos.py`、`ai/vision/*`、`storage/*`、`db/garment_photos.py`。
- 不改 `api/garments.py`、`api/errors.py`（新错误码只登记在契约，未落代码）。
- 不调用真实 Qwen（`VISION_*` 在本进程为 MISSING）。
