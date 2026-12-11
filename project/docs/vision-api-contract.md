# 视觉衣物识别 — API 契约（设计稿）

- 状态：**设计稿（1.1，已并入 P2/P3 审核决定）；本阶段不实现**
- 依据：MVD 1.6 §13；`vision-clothing-architecture.md`
- 已批准：P2 采用 A 方案（`POST /api/garments` 改 multipart）；P3 新增 `payload_too_large`(413) 与 `photo_required`(422)
- 通用约定（全部沿用既有规范）：
  - 错误体 `{"error": "<固定码>", "message": "<中文>", "details"?: {...}}`
  - 写请求（POST/PUT/PATCH/DELETE）**必须**带 `X-CSRF-Token`，CSRF 在认证前校验
  - 身份只来自会话 Cookie；请求体里的 `user_id` 一律**不参与**身份判定
  - 别人的资源与不存在的资源返回**同一个** 404，不泄露存在性

---

## 1. 流程总览

```
① POST /api/photos/batches            上传图片（1–8 张），创建识别批次
② POST /api/photos/batches/{id}/detect  触发识别，得到区域列表
③ GET  /api/photos/batches/{id}        读取批次与区域（刷新页面用）
④ POST /api/photos/batches/{id}/crops  用户勾选区域 → 服务端裁剪
⑤ POST /api/garments                    创建正式衣物 + 照片（复用既有路由，扩 multipart）
⑥ GET  /api/garments/{id}/photos        查看衣物照片
⑦ DELETE /api/garments/{id}/photos/{pid} 删除单张照片
⑧ GET  /api/photos/{photo_id}           读取图片二进制（鉴权）
```

**本阶段只给出契约，不实现。** 其中 ⑤ 与既有的 `POST /api/garments` 有冲突（现为 JSON），见 §6。

---

## 2. ① 上传批次

`POST /api/photos/batches` · `multipart/form-data` · 需登录 + CSRF

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `kind` | text | 是 | `single_garment` 或 `daily_photo` |
| `images` | file[] | 是 | 1–8 张；JPEG/PNG/WebP |

限制：单张 ≤ 5 MB，合计 ≤ 20 MB，数量 ≤ 8。

**201 响应**

```json
{
  "batch": {
    "id": "uuid",
    "kind": "daily_photo",
    "expires_at": "2026-12-11T12:30:00+08:00",
    "images": [
      {"id": "uuid", "width": 1200, "height": 1600, "url": "/api/photos/uuid"},
      {"id": "uuid", "width": 1600, "height": 1200, "url": "/api/photos/uuid"}
    ]
  }
}
```

**错误**

| 状态 | error | 场景 |
|---|---|---|
| 400 | `validation_error` | 数量 0/9、字段缺失、`kind` 非法 |
| 400 | `validation_error`，`details.invalid.files` | 伪装 MIME、解码失败、超 5 MB |
| 401 | `unauthorized` | 未登录 |
| 403 | `csrf_failed` | CSRF 失败 |
| 413 | `payload_too_large`（**新码**） | 合计超 20 MB |

> `payload_too_large` 已按 P3 批准并登记（见 §8）。

---

## 3. ② 触发识别

`POST /api/photos/batches/{batch_id}/detect` · JSON（可空 body）· 需登录 + CSRF

**200 响应**

```json
{
  "batch_id": "uuid",
  "regions": [
    {
      "id": "uuid",
      "image_id": "uuid",
      "crop": {"x": 120, "y": 340, "w": 480, "h": 620},
      "preview_url": "/api/photos/tmp-uuid",
      "suggested": {
        "category": "top",
        "color": "藏青",
        "style_tags": ["针织", "圆领"],
        "warmth_level": 3
      },
      "confidence": "high",
      "warning": null
    }
  ],
  "notes": ["第 2 张图未识别到完整衣物"]
}
```

规则（**T1/T2/T3 已定案**，Parser 强制）：

| 情形 | 处理 |
|---|---|
| 单个区域 `category` 非法 / 缺必需属性 / 坐标非法 | **只丢弃该区域**，其余合法区域照常返回；`notes` 记录被忽略的数量与原因 |
| `warmth_level` 非法或缺失 | **置 `null`**，**不丢弃区域**（用户确认阶段补充） |
| `crop` 越界（`x+w > 原图宽` 等）或短边 < 128px | 丢弃该区域 + note |
| 区域两两 IoU > 0.8 | 视为重复，保留一个 + note |
| **顶层 JSON 非法 / 顶层不是对象 / 缺 `regions` 数组** | **整份拒绝 → 502 `model_output_invalid`** |
| 模型不可用（超时/连接/401/403/429/5xx） | **503 `model_unavailable`** |
| 没有任何合法区域 | **200** + `regions: []` + 明确 `notes` |

- `color` 为非空字符串或 `null`；`style_tags` 为字符串数组（可为空）。
- **裁剪坐标必须由服务端校验、裁剪必须由服务端执行**；客户端提交的坐标一律不采信。

**错误**

| 状态 | error | 场景 |
|---|---|---|
| 404 | `not_found` | 批次不存在 / 别人的 / 已过期 |
| 502 | `model_output_invalid` | **顶层** JSON 不合规（非「部分区域非法」） |
| 503 | `model_unavailable` | 超时、连接失败、401/403/429/5xx |
| 400 | `validation_error` | 批次状态不允许重复识别 |

---

## 4. ③ 读取批次

`GET /api/photos/batches/{batch_id}` · 需登录

返回与 ② 相同的结构（`regions` 为最后一次识别结果）。
用于前端刷新后恢复。过期 → 404。

---

## 5. ④ 勾选区域并生成裁剪图

`POST /api/photos/batches/{batch_id}/crops` · 需登录 + CSRF

```json
{"region_ids": ["uuid", "uuid"]}
```

服务端按**自己保存的区域坐标**裁剪（**不接受客户端坐标**），写 staging。

> **1.4 修订（负责人已批准）：** 裁剪图以 `region_id` 标识，不再额外返回
> 冗余的 `crop_id`。URL 固定为 `/api/photos/crops/{region_id}`，重新裁剪后
> 同一 URL 仍可读取。读取路由见 §7 的裁剪图条目。

**200 响应**

```json
{
  "crops": [
    {"region_id": "uuid", "url": "/api/photos/crops/region-uuid",
     "width": 480, "height": 620}
  ],
  "skipped": [{"region_id": "uuid", "reason": "too_small"}]
}
```

错误：404（批次/区域不存在或不属于该批次）、400（`region_ids` 为空或含未知 id）。

---

## 6. ⑤ 创建正式衣物 —— **A 方案已批准（P2）**

`POST /api/garments` 改为 `multipart/form-data`。请求字段：

```
multipart/form-data:
  name, category, location_id, wash_status,
  color?, style_tags?, warmth_level?, price_cents?,
  photo_ids[]:   1–3 个已上传图片 id（批次裁剪或直接上传）
```

- `photo_ids` 数量必须是 **1–3**；0 个 → **422 `photo_required`**；>3 → 400。
- 全部字段校验、衣物插入、照片行插入、文件从 staging 迁入正式目录
  **在同一事务内**完成；任一步失败整体回滚，staging 文件保留（可重试）。
- 响应 `201`：`{"garment": {...}, "photos": [{"id","url","position","source_type"}]}`。

### 6.1 历史数据兼容（P2 明确要求）

| 场景 | 处理 |
|---|---|
| **新建**衣物 | 必须有 1–3 张照片，否则 422 |
| **历史**衣物（已存在、无照片行） | `GET /api/garments`、`GET /api/garments/{id}`、`PATCH`、`DELETE` **全部照常工作**，`photos` 返回 `[]` |
| 历史衣物的候选集/穿搭生成 | 不受影响（生成不查照片） |
| 历史衣物补录 | **另行设计**，本阶段不实现、不加约束 |

> 数据库层**不**强制「每件衣物至少 1 张」——否则历史行会让迁移和读路径失败。
> 该约束只在新创建事务里由应用层保证。这一点必须落到实施测试里。

---

## 7. ⑥⑦⑧ 照片读取与删除

**`GET /api/garments/{id}/photos`** → `200 {"photos": [{"id","url","position","source_type","created_at"}]}`；别人的/不存在 → 404。
历史衣物返回 `{"photos": []}`，**不是** 404。

**`DELETE /api/garments/{id}/photos/{photo_id}`** → `204`。
约束：删除后若剩余 0 张 → **422 `photo_required`**；除非同一事务里衣物也被软删除。
（删除逻辑：先 count，再删，同一事务；不依赖 DB 触发器。）

**`GET /api/photos/crops/{region_id}`** → 裁剪图二进制（鉴权同下）。
- 归属按识别区域判断：region 必须属于当前用户未过期的批次。
- 未裁剪的 region（`crop_path is null`）→ 404。
- 他人 → 404（与不存在同响应）。

裁剪响应**不返回**服务端相对路径；只给可读取的 `url`。

**`GET /api/photos/{photo_id}`** → 二进制。
- 鉴权：必须是当前用户拥有的照片，或该批次 staging 属于当前用户。
- `Content-Type` 为服务端判定的真实格式；`Content-Disposition: inline`。
- 不缓存跨用户；加 `Cache-Control: private, max-age=300`。

---

## 8. 新增错误码（**P3 已批准**）

| 码 | HTTP | 用途 |
|---|---|---|
| `payload_too_large` | **413** | 单次上传合计超 20 MB |
| `photo_required` | **422** | 新建衣物无照片；或删除后剩 0 张 |

已同步到 `mvp-two-day-plan.md` §5 的固定集合，并在 MVD 1.6 登记。
实施时需在 `api/errors.py` 的 `ERROR_CODES` 与 `STATUS_BY_CODE` 中加入，
其余错误码语义不变。

---

## 8A. 权限与访问控制核对（1.2）

| 对象 | 规则 |
|---|---|
| 批次（`photo_batches`） | 只有 `user_id == 会话用户` 可读写；他人或不存在的 id → **同一个 404** |
| 原图 | 同上；过期（`expires_at < now()`）→ 404 |
| 识别区域 | 必须属于该 batch；batch 不属于当前用户 → 404 |
| 裁剪图 | 由服务端生成，归属当前用户的 batch |
| 正式照片（`garment_photos`） | 必须属于当前用户；`GET /api/photos/{id}` 未登录 → 401，他人 → 404 |
| 历史衣物 | `GET /api/garments/{id}/photos` 返回 `{"photos": []}`，**不是 404** |
| CSRF | 所有写请求（上传/识别/裁剪/建衣/删照片）必须带 `X-CSRF-Token` |
| 客户端不可控制 | `user_id`、裁剪坐标、`source_type` 由服务端决定 |

---

## 8B. 草稿生命周期（P4/P5）

| 阶段 | status | 可执行操作 |
|---|---|---|
| 上传完成 | `uploaded` | detect |
| 识别完成 | `detected` | 读批次、勾选裁剪 |
| 裁剪完成 | `detected` | 建衣（consumed） |
| 建衣成功 | `consumed` | 只读 |
| 用户取消 | `cancelled` | 无 |
| 超过 24h | 任意 | 404；`cleanup-photos` 入队路径后删行、再删文件 |

**未确认（`status != consumed`）绝不创建 `garments` 行。**

### 8B.1 清理由外部 CLI 触发（1.3）

清理**不是** HTTP 接口，也不在 FastAPI 进程内运行：

```
python -m app cleanup-photos [--dry-run]
```

- 建议 cron 每小时一次；CLI 可独立运行，无需 Web 服务。
- 过期判据只用 `expires_at`，不看文件 mtime。
- `consumed` 批次到期只删原图与元数据；**已转入正式目录的裁剪图与
  `garment_photos` 正式照片永不删除**。
- 失败写入 `photo_file_deletions` 队列并退避重试，**不丢追踪**。

---

## 9. 明确不新增的 API

- 不新增地点/天气/穿搭相关接口。
- 不新增「自动保存识别结果」接口。
- 不新增外部 URL 抓图接口。
- 不新增管理端、批量导入、导出接口。
