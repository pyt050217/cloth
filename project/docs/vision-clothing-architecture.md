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

## 4. 数据库 ER 关系

```
users (id)
  │ 1
  │
  ├──< locations (user_id, id)  ── 已有
  │        ▲
  │        │ (user_id, location_id)
  ├──< garments (user_id, id)   ── 已有，无照片列
  │        ▲
  │        │ (user_id, garment_id)   ← 组合外键，与既有风格一致
  │        │
  ├──< garment_photos (id, user_id, garment_id, ...)   ← 新增
  │
  └──< photo_batches (id, user_id, expires_at)          ← 新增（仅当草稿需持久化时；见 §7）
```

`garment_photos`（设计字段）：

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | `uuid pk default gen_random_uuid()` | |
| `user_id` | `uuid not null references users(id) on delete cascade` | 冗余但用于组合外键与隔离 |
| `garment_id` | `uuid not null` | |
| `photo_path` | `text not null` | **相对** `UPLOAD_ROOT` 的路径 |
| `source_type` | `text not null` | `direct_upload` / `daily_photo_crop` |
| `source_original_path` | `text null` | 裁剪来源原图（仅 crop） |
| `crop_x, crop_y, crop_w, crop_h` | `integer null` | 原图像素坐标；direct 时为 NULL |
| `width, height` | `integer not null` | 重编码后的真实像素 |
| `byte_size` | `integer not null` | 重编码后大小 |
| `sha256` | `bytea not null` | 内容指纹，可用于去重提示 |
| `position` | `smallint not null` | 1..3 |
| `created_at` | `timestamptz not null default now()` | |

约束：

```sql
constraint garment_photos_user_garment_fkey
    foreign key (user_id, garment_id) references garments (user_id, id)
    on delete restrict,                       -- 与既有风格一致：不物理删
constraint garment_photos_crop_pair check (
    (source_type = 'direct_upload' and crop_x is null and crop_y is null
     and crop_w is null and crop_h is null)
    or (source_type = 'daily_photo_crop' and crop_x >= 0 and crop_y >= 0
        and crop_w >= 128 and crop_h >= 128)
),
constraint garment_photos_position_range check (position between 1 and 3),
unique (garment_id, position),
unique (user_id, id)
```

> **`on delete restrict` 的含义**：衣物走软删除（`deleted_at`），照片不会被外键级联删。
> 物理删除衣物时会被 RESTRICT 拦下，这是既有风格（garments 也有同样的 restrict 关系）。

---

## 5. 任务 A 的七个问题 —— 逐条回答

**1. 原始日常照片是否单独建表？**
建议**不单独建表**。原图只在 staging 期间存在；确认裁剪后原图可选保留或删除（见 Q4）。
若负责人要求「原图长期保留」，则需 `source_photos` 表——这是**新增产品决策**，列入 §7。

**2. 原图与裁剪图如何关联？**
`garment_photos.source_original_path` 存原图相对路径 + `crop_x/y/w/h`。
坐标是**原图像素坐标**，与裁剪图尺寸一起足以还原。不需要额外表。

**3. 删除衣物时如何处理关联照片？**
衣物是软删除。照片处理建议：
- 软删除衣物 → 照片**保留**（历史计划/事件可能引用）。
- 物理清理由离线任务按保留期限执行（期限未定，见 §7）。
- `garment_photos` 行不随软删除消失，但查询时 join `garments.deleted_at is null`。

**4. 删除原图时如何处理已确认的衣物照片？**
裁剪图已独立重编码存盘，**不依赖原图**。原图删除不影响已确认照片。
`source_original_path` 变成悬空引用——查询时容忍（允许为空）。

**5. 如何保证 1–3 张有效照片？**
上限 3：DB 触发器 + `unique(garment_id, position)`。
下限 1：创建事务内强制（见 §3.6）。**已存在但无照片的历史衣物**
（`garments` 已有数据）不自动补——见 Q7。

**6. 如何避免文件系统与 PostgreSQL 事务不一致？**
顺序：**先写文件（staging）→ 再开 DB 事务 → 提交前把文件 rename 到正式目录 → 提交**。
- 若 rename 成功但 DB 提交失败 → 残留孤儿文件，由清理任务按「无 DB 引用的文件」删除。
- 若 DB 提交成功但 rename 失败 → 不可能（rename 在提交前）。
- 孤儿清理是**幂等**的，不需要分布式事务。

**7. Migration 如何安全升级现有数据库？**
`004_garment_photos.sql`：
- 只 `create table if not exists` + 索引 + 触发器，**不改任何已有表**。
- **不加**「goto 已有衣物」的约束，因为历史衣物没有照片；不得让迁移失败。
- 可重复执行（`if not exists` / `drop ... if exists` 后再建，与 003 风格一致）。
- 迁移后做一次只读核对，不写数据。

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

## 7. 待决策事项（按负责人审核编号；1.1 更新）

> **编号说明：** 本文初稿自用的 P1–P5 与负责人审核回复里的 P1–P6 不是同一套。
> 为避免歧义，此处**统一采用负责人回复的编号**；初稿编号只保留对照。

| # | 事项 | 状态 |
|---|---|---|
| **P1** | 是否引入 `Pillow` | ✅ **已批准**（固定 `Pillow==13.0.0`）。用途：解码验证、EXIF 清理、重新编码、服务端裁剪、像素炸弹防护 |
| **P2** | `POST /api/garments` 是否改 multipart（A/B/C 方案） | ✅ **已批准 A 方案**：新建必须有 1–3 张照片，无照片 422；历史数据读取/修改/删除不受影响，补录另行设计 |
| **P3** | 新增 `payload_too_large`(413) / `photo_required`(422) | ✅ **已批准**，已同步 plan §5 与 MVD 1.6 |
| **P4** | 识别草稿是否需跨重启持久化（是否需要 `photo_batches` 表） | ⏳ **待定**（初稿称 P2） |
| **P5** | 原图保留期限（确认后删除还是长期保留） | ⏳ **待定**（初稿称 P3） |
| **P6** | `UPLOAD_ROOT` 默认值 | ⏳ **待定**（初稿称 P5） |
| — | 是否允许历史「无照片衣物」存在 | ✅ 由 P2 隐含确定：**允许**，只约束新创建（初稿称 P4） |

**仍未定的产品/技术点：** P4、P5、P6，以及 T1/T2/T3 的非法区域处理策略（见测试计划 §4）。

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
