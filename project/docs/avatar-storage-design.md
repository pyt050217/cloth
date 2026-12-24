# 个人形象（Avatar）数据库与私有照片存储设计

**阶段：Stage 20B（设计草案，等待审批）**
**日期：2026-12-24**
**状态：仅设计与迁移草案；未写生产代码、未执行迁移、未修改生产数据库**
**关联：** `docs/brief.md`（NFR-10）、`docs/cloud-tryon-integration-plan.md`、
Stage 20A 审计结论、Stage 17–19 研究代码与报告第 17–19 节

> 本阶段不安装依赖、不下载模型、不调用付费 API、不修改 `TRYON_ENABLED`，
> 不改变已有 `users / garments / photo_batches / garment_photos / photo_file_deletions` 等表的行为。
> **2026-12-24 Stage 20B 审批更新**：`008_avatar_schema.sql` 已移入
> `backend/src/app/db/migrations/` 并同步到 `schema.sql`，仅在标准 PG16 测试库 `ai_wardrobe_test`
> 完成迁移/回滚/幂等测试；生产数据库未执行迁移。回滚演练脚本仍保存在
> `docs/stage20b/008_avatar_schema_rollback.sql`。

---

## 1. 目标与不变量

1. **一个用户只有一个当前 Avatar**：`avatars.user_id` 唯一；`avatar_versions` 通过部分唯一索引保证每个用户
   至多一个 `is_current = true` 的版本。
2. **允许多个历史版本**：每次修改身材、外观或照片参考都生成新的 `avatar_version`；
   已确认/已退役版本只读保留，历史版本不被覆盖。
3. **照片、三维网格、写实标准人物图分别管理**：
   - `avatar_photos`：用户上传的原始私人照片（face / front / side / back），可独立删除；
   - `avatar_assets`：由拟合/生成得到的派生资产（三维网格 `mesh_*`、标准三视角 `standard_view_*`、
     写实标准人物图 `realistic_standard_image`），每种资产独立成行、独立存储路径与生命周期。
4. **参数来源可区分**：`user_inputs`（原始输入）、`parameter_sources`（每个字段来源：
   `user_measured` / `model_estimated` / `photo_constraint` / `statistical_prior`）、
   `fitted_dimensions_cm`（模型实际拟合结果）、`fitting_errors_cm`（目标误差）分列保存；
   未提供的围度不得标为 `user_measured`。
5. **未确认形象不得用于正式试穿**：试穿只接受 `is_current = true and status = 'confirmed' and user_confirmed = true`
   的版本；`draft / fitting / fit_failed / fit_ready / superseded / discarded` 一律拒绝。
6. **删除照片不得误删历史形象**：照片是独立行与独立文件路径；删除只做软删除
   （`deleted_at`）+ 照片文件入队清理；版本引用外键为 `ON DELETE SET NULL (photo_reference_id)`，
   不会级联删除版本；版本派生资产（mesh / views / realistic）位于独立目录，照片删除队列不触碰它们。
7. **不允许公开托管私人照片**：所有 `avatars/` 文件位于 `$UPLOAD_ROOT/avatars/`（部署即
   `$DATA_DIR/uploads/avatars/`），绝不放入 `frontend/public`、Git、报告或公开静态目录；
   只经会话鉴权的二进制接口返回。
8. **日志不写敏感内容**：日志只允许记录 `user_id` / `avatar_id` / `version` / `photo_id` / `asset_id` /
   `job_id` / 错误码 / 字节数 / 耗时；**不记录**照片内容、文件绝对路径、签名 URL、Token、CSRF、API Key、
   原始文件名。若未来引入短期签名 URL，只记录其 opaque id 或哈希前缀，绝不记录完整 URL。
9. **向后兼容**：迁移只新增表、索引与一条枚举约束扩展，不修改已有业务表的数据结构；
   旧版 v9 资产与 Stage 17–19 研究资产完全不动。

---

## 2. 完整 ER 设计图

### 2.1 Mermaid ER 图

```mermaid
erDiagram
    USERS ||--o| AVATARS : "1 个用户至多 1 个 avatar"
    USERS ||--o{ AVATAR_PHOTOS : "拥有（user_id 隔离）"
    AVATARS ||--o{ AVATAR_VERSIONS : "多历史版本"
    AVATAR_VERSIONS ||--o{ AVATAR_VERSION_PHOTOS : "引用来源照片"
    AVATAR_PHOTOS ||--o{ AVATAR_VERSION_PHOTOS : "被版本引用"
    AVATAR_VERSIONS ||--o{ AVATAR_ASSETS : "网格/三视角/写实图分别管理"
    AVATAR_VERSIONS ||--o{ AVATAR_FIT_JOBS : "拟合任务"
    AVATAR_PHOTOS ||--o{ AVATAR_VERSIONS : "photo_reference_id (SET NULL)"
    PHOTO_FILE_DELETIONS }o--|| AVATAR_PHOTOS : "按相对路径清理(无 FK)"

    USERS {
        uuid id PK
        text username
        timestamptz created_at
    }

    AVATARS {
        uuid id PK
        uuid user_id FK "unique, references users(id) on delete cascade"
        timestamptz created_at
        timestamptz updated_at
        constraint avatars_user_id_id_key "unique (user_id, id)"
    }

    AVATAR_VERSIONS {
        uuid id PK
        uuid user_id FK
        uuid avatar_id FK "composite (user_id, avatar_id)"
        integer version_no ">=1, unique (avatar_id, version_no)"
        text status "draft|fitting|fit_failed|fit_ready|confirmed|superseded|discarded"
        boolean is_current "仅 confirmed 且 user_confirmed 可为 true；每用户部分唯一"
        boolean user_confirmed
        text model_version
        text calibration_version
        jsonb user_inputs
        jsonb parameter_sources
        jsonb fitted_dimensions_cm
        jsonb fitting_errors_cm
        jsonb measurement_caliber
        jsonb anny_parameters
        jsonb appearance_config
        uuid photo_reference_id FK "ON DELETE SET NULL (photo_reference_id)"
        jsonb standard_views
        timestamptz confirmed_at
        timestamptz superseded_at
        timestamptz created_at
        timestamptz updated_at
        constraint avatar_versions_user_id_id_key "unique (user_id, id)"
        constraint avatar_versions_one_current "partial unique (user_id) where is_current"
    }

    AVATAR_PHOTOS {
        uuid id PK
        uuid user_id FK "references users(id) on delete cascade"
        text photo_kind "face|front_full_body|side_full_body|back_full_body"
        text photo_path "avatars/<user_id>/photos/<photo_id>.<ext>"
        text mime_type "image/jpeg|image/png|image/webp"
        integer width
        integer height
        integer byte_size
        bytea sha256 "32 字节"
        jsonb quality_report
        boolean consent_third_party_ai "默认 false；单独授权"
        text consent_text_version
        timestamptz consent_recorded_at
        timestamptz deleted_at "软删除标记"
        timestamptz created_at
        constraint avatar_photos_user_id_id_key "unique (user_id, id)"
        constraint avatar_photos_path_like "photo_path like 'avatars/%/photos/%'"
        constraint avatar_photos_consent_pair "consent 必须成对记录版本与时间"
    }

    AVATAR_VERSION_PHOTOS {
        uuid id PK
        uuid user_id FK
        uuid avatar_version_id FK
        uuid photo_id FK
        text role "face|front_full_body|side_full_body|back_full_body|extra"
        timestamptz created_at
        constraint avp_version_role_key "unique (avatar_version_id, role)"
        constraint avp_version_photo_key "unique (avatar_version_id, photo_id)"
    }

    AVATAR_ASSETS {
        uuid id PK
        uuid user_id FK
        uuid avatar_version_id FK
        text asset_kind "mesh_glb|mesh_obj|standard_view_front|standard_view_side|standard_view_back|standard_view_quarter|realistic_standard_image"
        text storage_path "avatars/<user_id>/<avatar_id>/<version_no>/{mesh|views|realistic}/..."
        text mime_type
        integer width "可为 NULL（网格无像素）"
        integer height "可为 NULL"
        integer byte_size
        bytea sha256
        text view_evidence "photo_observed|inferred|generated|NULL"
        text model_version "可空：写实生成模型版本"
        text prompt_version "可空"
        timestamptz deleted_at
        timestamptz created_at
        constraint avatar_assets_user_id_id_key "unique (user_id, id)"
        constraint avatar_assets_version_kind_key "unique (avatar_version_id, asset_kind)"
    }

    AVATAR_FIT_JOBS {
        uuid id PK
        uuid user_id FK
        uuid avatar_version_id FK
        text idempotency_key "unique (user_id, idempotency_key)"
        text status "queued|running|succeeded|failed|cancelled"
        jsonb input_payload "目标尺寸与来源；不含照片字节"
        jsonb result_summary
        text error_code
        integer attempts ">=0"
        text worker_id
        text model_version
        text calibration_version
        timestamptz created_at
        timestamptz started_at
        timestamptz heartbeat_at
        timestamptz finished_at
        constraint avatar_fit_jobs_status_times "finished_at 与 succeeded/failed/cancelled 对应"
    }

    PHOTO_FILE_DELETIONS {
        bigint id PK
        text path "relative to UPLOAD_ROOT"
        text reason "扩展: avatar_photo_deleted|avatar_photo_expired|avatar_asset_discarded"
        integer attempts
        timestamptz next_attempt_at
        timestamptz created_at
    }
```

### 2.2 关系与多用户隔离说明

- 所有跨表关联沿用项目既有的「父表 `unique (user_id, id)` + 子表组合外键
  `(user_id, xxx_id) references 父表 (user_id, id)`」口径，数据库层面禁止用户 A 的版本/任务/资产
  关联用户 B 的照片或 avatar。
- `users → avatars`：`avatar.user_id` 唯一，一个用户至多一个 `avatar` 行（删除用户时级联删除）。
- `avatars → avatar_versions`：`ON DELETE CASCADE`；版本号在 `(avatar_id, version_no)` 唯一。
- `avatar_versions → avatar_assets`：`ON DELETE CASCADE`；网格、标准三视角、写实标准人物图分别以
  `asset_kind` 行管理；`asset_kind` 与存储子目录一一对应。
- `avatar_versions → avatar_fit_jobs`：`ON DELETE CASCADE`；worker 以 `for update skip locked` 领取
  `queued` 任务。
- `avatar_versions.photo_reference_id`：组合外键指向 `avatar_photos (user_id, id)`，
  使用 PostgreSQL 15+ 的列级 `ON DELETE SET NULL (photo_reference_id)`，硬删除照片不会删除版本，也不会把
  `user_id` 置空。
- `photo_file_deletions` 不建外键（现有清理队列设计就是按相对路径）；新增 reason 取值只供 avatar 照片
  清理使用，清理代码在 20C 落地前不得启用这些路径删除。

---

## 3. 四张核心表字段、类型、约束与索引

> 正式 DDL 为 `backend/src/app/db/migrations/008_avatar_schema.sql`（已同步 `schema.sql`）；本节为设计说明。

### 3.1 `avatars`

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | `uuid` | PK, default `gen_random_uuid()` |
| `user_id` | `uuid` | NOT NULL, UNIQUE, REFERENCES `users(id)` ON DELETE CASCADE |
| `created_at` | `timestamptz` | NOT NULL default `now()` |
| `updated_at` | `timestamptz` | NOT NULL default `now()` |

约束/索引：
- `avatars_user_id_key UNIQUE (user_id)` — 一个用户只有一个当前 Avatar 实体；
- `avatars_user_id_id_key UNIQUE (user_id, id)` — 供子表组合外键；
- 主键索引 + `user_id` 唯一索引（`avatars_user_id_key` 已足够查询）。

### 3.2 `avatar_versions`

| 字段 | 类型 | 约束 / 说明 |
|---|---|---|
| `id` | `uuid` | PK default `gen_random_uuid()` |
| `user_id` | `uuid` | NOT NULL, REFERENCES `users(id)` ON DELETE CASCADE |
| `avatar_id` | `uuid` | NOT NULL, 组合 FK `(user_id, avatar_id)` → `avatars(user_id, id)` ON DELETE CASCADE |
| `version_no` | `integer` | NOT NULL, `> 0`, `UNIQUE (avatar_id, version_no)` |
| `status` | `text` | NOT NULL default `'draft'`, CHECK in `('draft','fitting','fit_failed','fit_ready','confirmed','superseded','discarded')` |
| `is_current` | `boolean` | NOT NULL default `false`；CHECK `not is_current or (status='confirmed' and user_confirmed)` |
| `user_confirmed` | `boolean` | NOT NULL default `false`；CHECK `status in ('confirmed','superseded') or not user_confirmed` |
| `model_version` | `text` | NOT NULL（如 `anny-0.6.2`） |
| `calibration_version` | `text` | NOT NULL（如 `aist1991-92-female-marginal-prior-v0`） |
| `user_inputs` | `jsonb` | NOT NULL, `jsonb_typeof = 'object'`；只存用户输入原值（不被裁剪） |
| `parameter_sources` | `jsonb` | NOT NULL default `'{}'`，`jsonb_typeof = 'object'`；每字段来源枚举，区分 `user_measured` / `model_estimated` / `photo_constraint` / `statistical_prior` |
| `fitted_dimensions_cm` | `jsonb` | NOT NULL default `'{}'`；实际模型尺寸（含真实截面轮廓与凸包口径分项） |
| `fitting_errors_cm` | `jsonb` | NOT NULL default `'{}'`；目标−实测误差（按字段） |
| `measurement_caliber` | `jsonb` | NOT NULL default `'{}'`；`{"primary":"true_section_contour","also_reported":["convex_hull_envelope"],"note":"..."}` |
| `anny_parameters` | `jsonb` | 可空（未拟合/失败时 `null`）；保存可重复生成的参数向量与 phenotype |
| `appearance_config` | `jsonb` | NOT NULL default `'{}'`；肤色/发型/发色等 |
| `photo_reference_id` | `uuid` | 可空；组合 FK `(user_id, photo_reference_id)` → `avatar_photos(user_id, id)` ON DELETE SET NULL (`photo_reference_id`) |
| `standard_views` | `jsonb` | NOT NULL default `'{}'`；视角 → asset id/证据类型摘要 |
| `confirmed_at` | `timestamptz` | 可空；CHECK 与状态一致（`confirmed`/`superseded` 必须有值） |
| `superseded_at` | `timestamptz` | 可空 |
| `created_at` / `updated_at` | `timestamptz` | NOT NULL default `now()` |

约束/索引：
- `UNIQUE (user_id, id)`（组合外键目标）；
- `UNIQUE (avatar_id, version_no)`；
- **部分唯一索引** `avatar_versions_one_current_idx ON avatar_versions (user_id) WHERE is_current` —
  每用户至多一个当前版本；
- 部分唯一索引 `avatar_versions_one_current_per_avatar_idx ON avatar_versions (avatar_id) WHERE is_current`；
- 查询索引 `(user_id, created_at DESC)`、`(avatar_id, version_no DESC)`、`(status) WHERE status IN ('fitting','fit_ready')`；
- `user_confirmed` 与 `status`/`confirmed_at` 的一致性由 CHECK 约束（见迁移草案）。

### 3.3 `avatar_photos`

| 字段 | 类型 | 约束 / 说明 |
|---|---|---|
| `id` | `uuid` | PK default `gen_random_uuid()` |
| `user_id` | `uuid` | NOT NULL, REFERENCES `users(id)` ON DELETE CASCADE |
| `photo_kind` | `text` | NOT NULL, CHECK in `('face','front_full_body','side_full_body','back_full_body')` |
| `photo_path` | `text` | NOT NULL, 非空，CHECK `photo_path LIKE 'avatars/%/photos/%'`（禁止 `garments/`、`staging/` 或库外路径） |
| `mime_type` | `text` | NOT NULL, CHECK in `('image/jpeg','image/png','image/webp')` |
| `width` / `height` | `integer` | NOT NULL, `> 0` |
| `byte_size` | `integer` | NOT NULL, `> 0` |
| `sha256` | `bytea` | NOT NULL, `octet_length(sha256) = 32` |
| `quality_report` | `jsonb` | NOT NULL default `'{}'`；尺寸、亮度、清晰度、宽高比、提示项；不存放图片内容 |
| `consent_third_party_ai` | `boolean` | NOT NULL default `false`；是否已单独授权第三方 AI 处理 |
| `consent_text_version` | `text` | 可空 |
| `consent_recorded_at` | `timestamptz` | 可空 |
| `deleted_at` | `timestamptz` | 可空（软删除；文件清理成功后仍保留墓碑行与元数据） |
| `created_at` | `timestamptz` | NOT NULL default `now()` |

约束/索引：
- `UNIQUE (user_id, id)`；
- CHECK：`consent_third_party_ai = false` 时必须 `consent_text_version IS NULL AND consent_recorded_at IS NULL`，
  为 true 时三者必须齐全；
- `avatar_photos_path_like`：`photo_path LIKE 'avatars/%/photos/%'`；
- 索引 `(user_id, created_at DESC)`、`(user_id, photo_kind)`；
- 索引 `(user_id, sha256)` 用于同用户重复上传查找（非唯一，设计建议；是否去重由应用层决定）。

### 3.4 `avatar_fit_jobs`

| 字段 | 类型 | 约束 / 说明 |
|---|---|---|
| `id` | `uuid` | PK default `gen_random_uuid()` |
| `user_id` | `uuid` | NOT NULL, REFERENCES `users(id)` ON DELETE CASCADE |
| `avatar_version_id` | `uuid` | NOT NULL, 组合 FK `(user_id, avatar_version_id)` → `avatar_versions(user_id, id)` ON DELETE CASCADE |
| `idempotency_key` | `text` | NOT NULL, 非空；`UNIQUE (user_id, idempotency_key)`，防止重复提交/重复扣算力 |
| `status` | `text` | NOT NULL default `'queued'`, CHECK in `('queued','running','succeeded','failed','cancelled')` |
| `input_payload` | `jsonb` | NOT NULL, `jsonb_typeof = 'object'`；身高/体重/三围/来源/照片比例约束；不含照片字节或路径 |
| `result_summary` | `jsonb` | NOT NULL default `'{}'`；迭代次数、收敛、耗时、最大误差；完整参数写回 `avatar_versions` |
| `error_code` | `text` | 可空；固定机器可读码（如 `out_of_range`、`unreachable`、`worker_timeout`、`internal_error`） |
| `attempts` | `integer` | NOT NULL default 0, `>= 0` |
| `worker_id` | `text` | 可空 |
| `model_version` / `calibration_version` | `text` | NOT NULL |
| `created_at` | `timestamptz` | NOT NULL default `now()` |
| `started_at` / `heartbeat_at` / `finished_at` | `timestamptz` | 可空 |
| 约束 | — | `status='running'` 需 `started_at`；`succeeded/failed/cancelled` 需 `finished_at`；`error_code` 在 `failed` 时非空、成功时为空；`finished_at >= started_at` |

索引：
- `(user_id, created_at DESC)`；
- `avatar_fit_jobs_queue_idx ON avatar_fit_jobs (created_at, id) WHERE status = 'queued'` — worker 领取；
- `avatar_fit_jobs_running_idx ON avatar_fit_jobs (heartbeat_at) WHERE status = 'running'` — 超时回收；
- `UNIQUE (user_id, idempotency_key)`；
- `UNIQUE (user_id, id)`。

### 3.5 附属表 `avatar_version_photos` 与 `avatar_assets`

**`avatar_version_photos`**（版本与来源照片的多对多关联，不改照片生命周期）：

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | `uuid` | PK |
| `user_id` | `uuid` | NOT NULL |
| `avatar_version_id` | `uuid` | NOT NULL，组合 FK → `avatar_versions(user_id, id)` ON DELETE CASCADE |
| `photo_id` | `uuid` | NOT NULL，组合 FK → `avatar_photos(user_id, id)` ON DELETE RESTRICT（软删除不触发） |
| `role` | `text` | CHECK in `('face','front_full_body','side_full_body','back_full_body','extra')` |
| `created_at` | `timestamptz` | NOT NULL default `now()` |
| 约束 | — | `UNIQUE (avatar_version_id, role)`, `UNIQUE (avatar_version_id, photo_id)`, `UNIQUE (user_id, id)` |

索引：`(user_id, avatar_version_id)`、`(user_id, photo_id)`。

**`avatar_assets`**（三维网格 / 标准三视角 / 写实标准人物图分别管理）：

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | `uuid` | PK |
| `user_id` | `uuid` | NOT NULL |
| `avatar_version_id` | `uuid` | NOT NULL，组合 FK → `avatar_versions(user_id, id)` ON DELETE CASCADE |
| `asset_kind` | `text` | CHECK in `('mesh_glb','mesh_obj','standard_view_front','standard_view_side','standard_view_back','standard_view_quarter','realistic_standard_image')` |
| `storage_path` | `text` | 非空，CHECK `storage_path LIKE 'avatars/%'` 且 `NOT LIKE 'avatars/%/photos/%'` |
| `mime_type` | `text` | 非空（`model/gltf-binary`、`image/jpeg`、`image/png` 等白名单在应用层校验） |
| `width` / `height` | `integer` | 可空；有值时 `> 0` |
| `byte_size` | `integer` | NOT NULL `> 0` |
| `sha256` | `bytea` | NOT NULL `octet_length=32` |
| `view_evidence` | `text` | 可空；CHECK in `('photo_observed','inferred','generated')`：缺失真实侧/背面照片时必须标 `inferred` |
| `model_version` | `text` | 可空（写实图生成模型） |
| `prompt_version` | `text` | 可空 |
| `deleted_at` | `timestamptz` | 可空 |
| `created_at` | `timestamptz` | NOT NULL default `now()` |
| 约束 | — | `UNIQUE (avatar_version_id, asset_kind)`（当前版本每种资产一条；需要重生成时新版本或先软删），`UNIQUE (user_id, id)` |

索引：`(user_id, avatar_version_id)`、`(avatar_version_id, asset_kind)`。

---

## 4. 用户照片私有存储架构

### 4.1 目录布局（位于 `$UPLOAD_ROOT` = 部署 `$DATA_DIR/uploads`）

```
<UPLOAD_ROOT>/
  staging/...                                     # 既有识别草稿（不变）
  garments/...                                    # 既有正式衣物照片（不变）
  avatars/
    <user_id>/
      photos/<photo_id>.<jpg|png|webp>            # 私人原始照片（EXIF 已剥离，规范重编码）
      <avatar_id>/
        <version_no>/
          mesh/mesh.glb                           # 三维人体网格
          views/front.jpg | side.jpg | back.jpg | quarter.jpg
          realistic/standard.png                  # 写实标准人物图（未来生成后）
```

- 全部文件名由服务端生成 UUID/固定名，**不使用客户端文件名**；
- 根边界校验复用并扩展 `storage/photos.py`：新增 `avatars/` 目录常量、`avatar_photo_path()`、
  `avatar_asset_path()`，仍使用 `_safe_segment()`、`resolve_inside()`（`resolve()` 展开符号链接防逃逸）；
- 新增专用守卫：
  - `is_avatar_photo(relative)`：仅 `avatars/<user_id>/photos/...`；
  - `is_avatar_asset(relative)`：仅 `avatars/<user_id>/<uuid>/<n>/(mesh|views|realistic)/...`；
  - 通用 `ensure_cleanable()` 对 avatar 路径一律拒绝；清理队列按 `reason` 分派到专用删除方法：
    - `avatar_photo_deleted` / `avatar_photo_expired` → 只允许删除 `is_avatar_photo` 路径；
    - `avatar_asset_discarded` → 只允许在版本废弃/用户删除时删除对应版本资产；
    - **照片删除队列永远不会触及版本资产**（满足「删除照片不得误删历史形象」）。
- 部署持久化：`$DATA_DIR` 由 appdeploy 持久化；`.dockerignore`/`.deployignore` 已排除 `backend/var`，新增的 `avatars/` 必须在 `$DATA_DIR`，不进入源码包；`.gitignore` 与公开静态目录不包含 `avatars/`。

### 4.2 图片入库（上传时）

1. 路由仅从会话取 `current_user`，不信任请求里的 `user_id`；写入走统一 CSRF 中间件；
2. 读取 `UploadFile` 字节（单张 5 MB 上限，沿用 `storage/images.py` 的 `MAX_IMAGE_BYTES=5MB`、`MAX_PIXELS=4000万`）；
3. `normalize_image()`：按真实内容嗅探 JPEG/PNG/WebP，拒绝截断/解码失败/像素炸弹，重新编码去 EXIF/GPS；
4. 计算 `sha256`，用 Pillow 做确定性质量检查（分辨率、亮度、对比度、清晰度、宽高比、是否过小/过暗；
   单人/全身/遮挡/人脸可见/透视等无可靠本地模型时只给「需人工确认」提示，不伪装为自动识别）；
5. `PhotoStorage.write_bytes()` 原子写入（先写 `.tmp` 再 `os.replace`）到 `avatars/<user_id>/photos/<photo_id>.<ext>`；
6. 同事务插入 `avatar_photos` 行；任一步失败回滚并清理临时文件；
7. 响应只返回 `photo_id`、`photo_kind`、质量报告、尺寸/哈希、授权状态；**不返回公开 URL 或文件路径**。

### 4.3 读取（鉴权二进制流）

- 接口：`GET /api/avatars/photos/{photo_id}`、`GET /api/avatars/assets/{asset_id}`，或按版本读取 `GET /api/avatars/versions/{version_id}/assets/{kind}`；
- 必须登录会话，SQL 查询强制 `WHERE user_id = current_user AND deleted_at IS NULL`；
- 别人的、不存在的、已删除的统一返回 **404**（不泄露存在性）；
- 响应头：`Content-Type`（DB 记录的白名单类型）、`Content-Length`、`Content-Disposition: inline`、
  `Cache-Control: private, no-store`、`Pragma: no-cache`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`；
- 不使用公开静态挂载、CDN、长期缓存、`ETag` 公开缓存；若未来使用短期签名 URL，token 必须 opaque、短时（≤5 分钟）、单用途、只存哈希，
  不写入访问日志/错误日志/前端 localStorage。

### 4.4 删除流程（不误删历史形象）

```
DELETE /api/avatars/photos/{photo_id}   （需 CSRF，owner-only）
  1. UPDATE avatar_photos SET deleted_at = now()
       WHERE id = ? AND user_id = ? AND deleted_at IS NULL;
  2. INSERT INTO photo_file_deletions(path, reason)
       VALUES (photo_path, 'avatar_photo_deleted')
       ON CONFLICT (path) DO NOTHING;
  3. 文件清理由独立 cleanup 流程执行：
       claim due → 校验 reason + is_avatar_photo(path) → delete_formal_avatar_photo()
       → mark_done；失败退避重试。
  4. 不回滚/不删除 avatar_versions、avatar_assets、avatar_version_photos（保留照片元数据墓碑与历史版本）。
```

- 删除照片后：版本 `photo_reference_id` 仍保留（行软删除，FK 不触发）；若未来硬删除照片，列级 `ON DELETE SET NULL (photo_reference_id)` 仅清空引用，不删版本；
- 已有 `mesh/views/realistic` 文件不受照片删除队列影响；
- 删除整个 `avatar` 或用户账号属于独立、需二次确认的操作：版本与资产行可级联/软删，同时把各资产路径以 `avatar_asset_discarded` 入队；本轮不实现删除界面，只设计接口与约束。

### 4.5 第三方 AI 处理与授权

- `avatar_photos.consent_third_party_ai` 默认 `false`；上传时由用户**单独勾选**并记录 `consent_text_version`、`consent_recorded_at`；
- 任何把照片发送给第三方模型（如 Nano Banana 2.1 / 写实融合）的调用必须同时满足：
  - 用户已登录且为照片 owner；
  - 该照片 `consent_third_party_ai = true`、未删除；
  - 本次操作有明确的用户触发指令（幂等键）；服务端拒绝 `consent=false` 的调用；
- 调用记录只写调用 ID、模型版本、费用/状态、哈希前缀，不写照片字节、路径或临时 URL；
- 正式产品上线前仍需落实平台侧安全上传/短期签名 URL 与图片处理告知文本（Stage 19.9 已列，本轮不实现）。

### 4.6 数据保留与清理（设计建议，待审批确认数字）

| 数据 | 默认保留 | 说明 |
|---|---|---|
| `avatar_photos` 原始照片 | 用户主动删除或账号删除前保留 | 删除后软删 + 清理文件；墓碑行保留元数据用于版本历史 |
| 未确认 draft 版本（`draft/fitting/fit_failed/fit_ready/discarded`） | 建议 7 天后可清理（可配置，默认关闭自动清理） | 只清除未确认草稿与其资产文件；**已确认/历史版本不受影响** |
| 已确认/历史版本（`confirmed/superseded`） | 保留 | 历史试穿记录需要历史版本可追溯 |
| 账号删除 | 级联删除所有 avatar 行 + 所有文件入队 | 需二次确认与审计 |
| `avatar_fit_jobs` | 建议终端状态保留 90 天，错误码/计数保留 | 不含敏感内容 |

- 所有保留期限数字需项目负责人在 20C 实现前确认；自动清理默认关闭，避免误删。

---

## 5. 用户数据隔离、鉴权、CSRF、路径穿越与缓存安全

| 风险 | 设计控制 |
|---|---|
| 读取他人照片/资产/版本 | 所有 SQL 带 `user_id = current_user.id`；组合外键保证子表归属；非本人/不存在/已删除统一 404；路由不接收客户端 `user_id` |
| 未登录写入 / CSRF | 全部写接口要求 `current_user`；沿用全局 `CsrfMiddleware`（双提交 Cookie + `X-CSRF-Token`），JSON/多部分写请求都校验；`SameSite=Lax` 会话 Cookie |
| 路径穿越 / 符号链接 | 客户端不提供路径；路径由服务端 UUID 构造；`resolve_inside()` 断言解析后仍在 `UPLOAD_ROOT` 内；`avatars/` 下按 reason 分派专用删除守卫 |
| 私有文件公开暴露 | `avatars/` 不进 `frontend/public`、不进静态挂载、不进 Git/源码包；只经鉴权接口流式返回 |
| 缓存泄露 | 所有私有响应 `Cache-Control: private, no-store`；不接入 CDN/Service Worker 缓存；无公开 ETag；前端 Blob URL 用完 revoke |
| 日志泄露 | 日志白名单字段（IDs/错误码/耗时/字节数）；中间件 RequestLog 不记录请求体、查询串中的 token、签名 URL、绝对路径；异常统一映射固定错误码，不返回内部堆栈 |
| 图片解析攻击 | 复用 `normalize_image()`：内容嗅探、5MB/40MP 限制、去 EXIF、重编码；SVG/GIF 等不支持；`Content-Type` 以服务端记录为准 |
| 重复提交/费用 | 上传与拟合接口使用 `Idempotency-Key`（`avatar_fit_jobs (user_id, idempotency_key)` 唯一）；第三方 AI 调用必须幂等键且默认不启用；速率限制沿用 `MODEL_ROUTE_PATTERNS` 仅 AI 路由 |
| 数据隔离测试 | 20G 增加跨用户访问测试（他人 photo/asset/version/tryon 全部 404），软删除/历史版本保留测试 |

---

## 6. Avatar Version 状态机与历史版本管理

```
                 ┌──────────┐
  创建新版本 ───▶│  draft   │
                 └────┬─────┘
                      │ 提交拟合（创建 fit job）
                      ▼
                 ┌──────────┐   worker 失败 / 不可达
                 │ fitting  ├──────────────────▶ fit_failed
                 └────┬─────┘
                      │ 成功（写入 fitted_dimensions / anny_parameters / errors）
                      ▼
                 ┌──────────┐
                 │ fit_ready│  用户预览/调整外观（可再触发新拟合，仍本版本草稿）
                 └────┬─────┘
       用户确认 ──────┤──────────────────────────────┐
                      ▼                              │ 用户放弃
                 ┌──────────┐                  ┌───────────┐
                 │ confirmed│                  │ discarded │
                 └────┬─────┘                  └───────────┘
                      │ 新版本被确认（同事务）
                      ▼
                 ┌──────────┐
                 │superseded│ （user_confirmed=true, is_current=false）
                 └──────────┘
```

- **状态定义**：
  - `draft`：已创建版本/输入草稿，未提交拟合或等待开始；
  - `fitting`：拟合任务已入队/运行；
  - `fit_failed`：拟合失败或被输入守卫拒绝（`out_of_range`、`unreachable` 等），保留用户原始输入与错误码，可修改后新建草稿/重试；
  - `fit_ready`：拟合成功但**未确认**，可供预览、外观编辑；不可试穿；
  - `confirmed`：用户确认（`user_confirmed=true`, `confirmed_at`），可成为当前版本；
  - `superseded`：新版本确认后自动退役，只读保留历史；
  - `discarded`：用户放弃的草稿/失败版本，保留审计占位（或按保留策略清理）。
- **当前版本切换事务**（确认新版本时）：
  ```sql
  begin;
  -- 锁住该用户当前版本
  select id from avatar_versions where user_id = $1 and is_current for update;
  update avatar_versions set is_current = false, status = 'superseded',
         superseded_at = now(), updated_at = now()
   where user_id = $1 and is_current;
  update avatar_versions set status = 'confirmed', user_confirmed = true,
         is_current = true, confirmed_at = now(), updated_at = now()
   where id = $new_version_id and user_id = $1 and status = 'fit_ready';
  commit;
  ```
  部分唯一索引 `(user_id) WHERE is_current` 保证并发下也不会出现两个当前版本。
- **版本号**：每个用户从 1 递增（`select coalesce(max(version_no),0)+1 ... for update` 在 `avatars` 行锁内）；
- **修改触发新版本**：任何身高/体重/三围/肩宽/腿长/躯干/外观配置/照片参考变化都不覆盖 `confirmed` 版本，
  而是创建新 `version_no` 的 `draft`；旧 `confirmed` 版本继续作为当前版本，直到新版本确认或旧版本回退；
- **旧试穿缓存**：试穿结果记录其 `avatar_version_id` 与 `avatar_version_no`，新版本确认后旧版本缓存不命中；
  用户放弃新草稿时不改变当前版本；
- **资产与版本**：`avatar_assets` 行随版本创建（拟合完成写 mesh/views；写实图生成成功才写 realistic 行）；
  照片删除不影响版本和资产。

---

## 7. 与未来虚拟试穿服务的接口契约

试穿服务（Stage 20F / 后续正式集成）**只读取当前已确认版本**，不接收客户端上传人物图，不链式使用上次试穿结果。

### 7.1 读取当前人物的服务端约定

```text
get_current_confirmed_avatar(user_id) -> {
  avatar_id, avatar_version_id, version_no,
  model_version, calibration_version,
  person_reference_asset_id,          # 固定取该版本 realistic_standard_image 或代码明确规定的标准人物图
  person_reference_sha256,            # 服务端计算，用于请求/缓存绑定
  appearance_config, fitted_dimensions_cm, measurement_caliber
}
```

- 查询条件：`avatars.user_id = current_user`、`avatar_versions.is_current = true`、`status = 'confirmed'`、`user_confirmed = true`、`is_current`；
- 若没有已确认版本 → 返回明确错误 `avatar_not_confirmed`；
- `person_reference_asset_id` 必须属于同一 `avatar_version_id`；禁止读取 `avatar_photos` 原图直接作人物参考（原始照片仅身份参考，不直接进试穿）；
- 禁止客户端传入 `person_image_url` / 上一次试穿结果作为人物参考；服务端忽略/拒绝此类字段。

### 7.2 试穿请求对象（设计）

| 字段 | 说明 |
|---|---|
| `avatar_id` / `avatar_version_id` | 客户端提交所见的当前版本；服务端校验等于当前已确认版本，否则 `409 stale_avatar_version` |
| `avatar_version_no` | 可选的显示用版本号；仅作校验 |
| `person_reference_asset_id` + `person_reference_sha256` | 服务端从当前版本读取并校验哈希，不接受客户端图片 |
| `garment_refs[]` | 每项 `garment_id`、`photo_id`、`sha256`；来自当前用户衣橱 |
| `garment_combination` | 单品/组合 ID 列表，服务端规范化排序 |
| `view` | `front`（第一阶段固定） |
| `model_version` | 固定 `nano-banana-2.1`（正式集成获批后启用；`TRYON_ENABLED=false` 时返回禁用） |
| `prompt_version` | 提示词版本号 |
| `idempotency_key` | 客户端幂等键 |

### 7.3 缓存键与版本隔离

```text
cache_key = sha256(
  "tryon-v1" + "\n" +
  avatar_id + "\n" + avatar_version_id + "\n" + avatar_version_no + "\n" +
  person_reference_sha256 + "\n" +
  sorted(garment_sha256_list) + "\n" +
  combination_id + "\n" + view + "\n" + model_version + "\n" + prompt_version
)
```

- 缓存表/结果表（20F 设计，本轮不建表）保存 `user_id, avatar_id, avatar_version_id, avatar_version_no,
  person_reference_sha256, garments, combination, view, model_version, prompt_version, cache_key, output_asset, created_at`；
- 查询必须同时带 `user_id`（用户隔离）；同一 `cache_key` 命中直接复用，不重复计费；
- 修改形象产生新版本后，`avatar_version_id`/`person_reference_sha256` 改变 → 旧缓存键自然不命中；
- **禁止链式**：请求中若出现上次试穿输出作为输入参考（字段或哈希等于某 `tryon_result` 输出），服务端拒绝 `rejected_chained_person_input`；
- 旧版本请求（客户端仍带旧 `avatar_version_id`）返回 `409 stale_avatar_version`，不自动用新版本静默替换；
- `TRYON_ENABLED=false` 时所有试穿生成端点返回明确禁用状态，仅保留契约校验/mock（不调用付费模型）。

---

## 8. 数据库迁移测试与回滚测试方案（20C/20G 落地时执行）

### 8.1 迁移激活步骤（审批后才执行）

1. 将 `docs/stage20b/008_avatar_schema.sql` 移入 `backend/src/app/db/migrations/008_avatar_schema.sql`；
2. 同步把新表/约束/索引写入 `backend/src/app/db/schema.sql`（幂等 `create ... if not exists`），
   并保持 `schema.sql` 能覆盖所有迁移（现有 `test_schema_seeds_every_discovered_migration` 保护）；
3. 不修改既有数据；不执行生产迁移；部署时由 `backup-db` → `migrate` 流程按现有机制执行；
4. 先在本机标准 PG16 测试库 `ai_wardrobe_test` 验证（同时设置 `TEST_DATABASE_URL`、`DATABASE_URL`）。

### 8.2 迁移测试用例（在 `backend/tests/` 新增）

| 编号 | 测试 | 期望 |
|---|---|---|
| M1 | 全新库 `init-db` + `migrate` | 新表全部存在；`migrate` 为空操作；版本记录为连续前缀 |
| M2 | 从 007 状态升级到 008 | 只应用 `008`；旧表结构与数据不变 |
| M3 | 结构一致性 | `init-db` 全新建表后的 avatar 结构（表/列/约束/索引）与「旧库执行 008」一致 |
| M4 | 幂等性 | 重复执行 `migrate` 不重复应用、不报错；SQL 可重复执行（`if not exists`） |
| M5 | 失败回滚 | 构造 008 中故意失败的语句（测试用临时 SQL）→ 整体回滚、不写版本记录、旧表无损 |
| M6 | 约束：一个用户一个当前版本 | 并发/顺序插入第二个 `is_current=true` 被唯一索引拒绝；未确认版本不能设 `is_current=true` |
| M7 | 约束：状态与确认一致 | `draft` 且 `user_confirmed=true` 被拒；`confirmed` 且 `confirmed_at` 为空被拒 |
| M8 | 约束：跨用户 FK | 版本/照片/资产/任务引用他人 `user_id` 或他人 `avatar_id/version_id/photo_id` 被拒 |
| M9 | 约束：照片与资产分开 | 照片删除/软删不影响版本行；硬删照片时 `photo_reference_id` 变 NULL 且版本仍在；资产表独立 |
| M10 | 约束：路径与 MIME | 非法 `photo_path`（`garments/...`、绝对路径、无 `/photos/`）被 CHECK 拒绝；非法 `asset_kind` 被拒 |
| M11 | 约束：`avatar_fit_jobs` 幂等与状态 | 同用户同幂等键重复插入被拒；`status='succeeded'` 无 `finished_at` 被拒；`failed` 无 `error_code` 被拒 |
| M12 | 删除队列 reason 扩展 | 新 reason 可入队；旧 reason 仍可用；现有清理测试不变（`garments/` 守卫不放松） |
| M13 | 生产库保护 | `reset_public_schema` 仍拒绝非 `ai_wardrobe_test`；测试不触碰生产库 |
| M14 | 备份/恢复 | 008 应用前 `backup-db` 生成备份；恢复后版本记录一致 |

### 8.3 回滚方案

- 项目迁移框架是**前向迁移**（`apply_migrations` 无自动 down）；生产回滚以 `backup-db` 备份恢复为主，
  且新迁移只新增表，不回写旧表数据，通常可保留旧版本应用运行。
- 在进入生产前提供人工回滚草案 `docs/stage20b/008_avatar_schema_rollback.sql`（**仅草案，不执行**）：
  - 先确认无业务引用，再 `drop table if exists avatar_fit_jobs, avatar_version_photos, avatar_assets, avatar_versions, avatar_photos, avatars cascade;`
  - 恢复 `photo_file_deletions.reason` 原 CHECK（移除新增 avatar reasons；需先清理/迁移对应队列行）；
  - 删除对应 `schema_migrations` 记录（仅离线/恢复演练；生产通过备份恢复）。
- **回滚测试**：在测试库应用 008 → 插入最小测试数据 → 执行回滚草案（单事务）→ 断言 6 张新表不存在、
  旧表结构与数据与 008 前一致、原约束恢复、版本记录回到 007；再重新执行 008 验证可再次升级。
- 生产迁移前必须完成：测试库全部用例通过、备份成功、发布窗口确认；不修改现有生产数据。

---

## 9. Stage 20C 依赖与 Worker 部署方案比较

### 9.1 需要的依赖（审计结论，须单独批准才安装）

生产后端 `.venv` 目前只有 FastAPI/psycopg/Pillow 等，**缺少**拟合引擎所需依赖：

| 依赖 | 用途 | approx 体积/备注 |
|---|---|---|
| `anny`（0.6.2） | 参数化人体模型、可微前向 | 包约 108MB（含 `mpfb2` CC0 数据、`faceunits01` CC0、`soma` Apache-2.0；不使用非商用 `smplx` 拓扑） |
| `torch`（CPU 版） | 自动微分拟合 | 约 827MB（研究 venv 实测） |
| `numpy` | 数值计算/截面轮廓 | 约 35MB |
| `scipy` | `ConvexHull` 等 | 约 88MB |
| `trimesh` | 网格导出/完整性检查（按需） | 研究中用于 mesh 输出与检查 |

- 授权：Anny 代码 Apache-2.0、`mpfb2` CC0、`faceunits01` CC0、`soma` Apache-2.0；CC0 资产随包需在许可证清单登记。
- 模型文件：Anny 数据随包安装，不运行时下载大权重；构建镜像需评估 10 分钟构建上限与镜像/上传压缩包 100MB 限制
  — 生产代码不在 20B 改动，依赖与模型部署路径在 20C 前由负责人批准。
- 性能基线（本机单线程、研究环境）：冷加载 Anny 约 24.6s；子集 local changes（9 个）拟合约 21.8s、峰值 RSS 约 712MB；
  全量 local changes 约 32s、峰值 RSS 约 940MB。平台限额为 **1 核 CPU / 1GB 内存**、单 uvicorn worker。

### 9.2 Worker 部署方案对比

| 方案 | 架构 | 优点 | 风险/成本 | 结论 |
|---|---|---|---|---|
| A. Web 进程内同步拟合 | FastAPI handler 直接加载 Anny 拟合并返回 | 最简单、无额外进程 | 20–30s 阻塞单 worker，整个站点卡死；内存 ~0.7–0.94GB + Web 进程可能 OOM/被重启；冷加载 24s 超健康检查风险 | **不采用** |
| B. Web 进程内后台线程/进程池 | 同一容器内线程/子进程执行，job 表轮询 | 不阻塞请求线程；复用现有部署 | 容器总内存仍 1GB，Web + Anny 子进程合计易超限；GIL 不影响子进程但内存叠加；重启丢任务需恢复队列 | 仅在实测峰值内存余量充足时考虑（需压测） |
| C. 同容器独立 worker 进程（entrypoint 启动 uvicorn + worker） | 两个 OS 进程共享容器 1GB；DB 做队列、`FOR UPDATE SKIP LOCKED`；单并发 | 隔离 CPU 阻塞与崩溃；实现中等；无需新服务；任务持久化在 DB | 总内存仍受 1GB 限制（需 Web ~100–200MB + Anny 子集 ~712MB → 接近上限）；平台单核需与 Web 共享 CPU；需确保 worker 不阻塞启动健康检查 | **推荐的临时首选，但 20C 必须先做峰值内存/超时压测并设单并发与优雅退出** |
| D. 独立 worker 应用/容器（或外部服务） | 第二个 appdeploy 项目/容器独立 1GB/1核，共享 PostgreSQL + 同一 `$DATA_DIR` 文件存储（或 API 中转运私有文件） | 内存/CPU 隔离最好，失败互不影响，可独立扩缩 | 平台是否支持共享持久化卷/跨服务私有存储需确认；运维/费用翻倍；文件访问要么共享存储要么由 Web 提供内部鉴权接口 | **若平台允许共享存储，正式上线优先**；20C 可先按 C 实现同一套 DB 队列协议，后续无痛切 D |
| E. 远程推理服务 | 外部 HTTP 推理 | 不占本地内存 | 增加第三方依赖/费用/隐私传输，当前不采用 | 不采用 |

**推荐路线**：
1. 20C 先用 **方案 C（同容器独立 worker 进程 + DB 队列表）** 实现，worker 单并发、加载前检查可用内存、任务状态持久化、超时回收；
2. 同时在测试库/本机实测「Web + Anny 子集单任务」峰值内存与耗时；若在 1GB 容器下无法留出安全余量，则 20C 只交付 API/队列与 mock/离线验证，待负责人批准方案 D 独立 worker 或提高资源后再启用真实拟合；
3. 不安装任何依赖、不下载模型前不进入 20C 实现。

### 9.3 Stage 20C 最小实现清单（供后续审批）

- 迁移激活与 `schema.sql` 同步；
- `storage/photos.py` 扩展 avatar 私有目录与删除守卫；`maintenance/cleanup.py` 支持 avatar reason；
- 路由：`POST/GET/DELETE /api/avatars/photos`、`POST /api/avatars/versions`、`POST /api/avatars/versions/{id}/fit`、
  `GET /api/avatars/versions/{id}`、`POST /api/avatars/versions/{id}/confirm`、`GET /api/avatars/current`；
- 拟合适配层（复用 Stage 17/18 算法逻辑但迁入受控包，不把研究目录整体放进 `core/`；`core/` 保持纯规则）；
- worker 入口与启动脚本；测试与隐私审计。

---

## 10. 待审批事项（进入 Stage 20C 前）

1. 本设计文档与 `008_avatar_schema.sql` / 回滚草案是否批准？
2. 照片保留期限、未确认草稿自动清理天数的具体数字是否采用第 4.6 节建议（默认关闭自动清理）？
3. 是否批准在 20C 新增后端依赖（`anny`、CPU `torch`、`numpy`、`scipy`、`trimesh`）与 Anny 模型资产部署方式？
4. Worker 方案：是否同意先按方案 C 实现并压测，若 1GB 内存不足再决定方案 D/提高资源？
5. 是否同意 20C 激活迁移（移入 `db/migrations/` 并同步 `schema.sql`）后再在测试库执行测试；生产迁移仍另行审批。
