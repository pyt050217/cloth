# 第六阶段验收报告 — Qwen VisionClient + Parser

- 日期：2026-12-11
- 分支：`mvp/two-day`
- 状态：**已完成并通过审核**；本报告为事后归档，内容已与代码、提交和测试结果核对。
- 范围：仅新增 `app.ai.vision` 子包与手工冒烟脚本。**未**实现上传 API、**未**执行
  Migration 004、**未**改正式数据库、**未**改 DeepSeek Client/Parser/Compose、
  **未**创建正式衣物。

---

## 1. 新增文件

| 文件 | 作用 |
|---|---|
| `project/backend/src/app/ai/vision/errors.py` | 视觉链路异常：`VisionRequestError`(400)、`VisionUnavailable`(503)、`InvalidVisionResponse`(502) |
| `project/backend/src/app/ai/vision/schemas.py` | `VisionKind` / `VisionImage` / `VisionRequest` / `VisionResponse` / `ImageSize` / `Region` / `ParsedVisionOutput`，含数量与大小常量 |
| `project/backend/src/app/ai/vision/prompt.py` | 两套 system prompt（单件 / 日常）与用户消息文字 |
| `project/backend/src/app/ai/vision/parser.py` | `VisionOutputParser`：严格校验 + T1/T2/T3 + IoU 去重 |
| `project/backend/src/app/ai/vision/client.py` | `QwenVisionClient`（urllib + 可注入 Transport）、`FakeVisionClient`、`describe_vision_env` |
| `project/backend/src/app/ai/vision/__init__.py` | 子包说明 |
| `project/backend/scripts/vision_smoke.py` | 手工真实冒烟；配置不全时不发请求 |
| `project/backend/tests/test_ai_vision_client.py` | 76 个用例 |
| `project/backend/tests/test_ai_vision_parser.py` | 81 个用例 |

`app.ai.client` / `app.ai.parser` / `app.ai.compose` / `app/settings.py` **零改动**
（`git diff 5f9a753..HEAD --name-only` 已核对，命中数为 0）。

---

## 2. VisionClient 请求结构

`POST {VISION_BASE_URL}/chat/completions`，标准库 `urllib`，
`Transport = Callable[[url, headers, payload, timeout], (status, body)]` 可注入。

```json
{
  "model": "<VISION_MODEL>",
  "messages": [
    {"role": "system", "content": "<按 kind 选择的 system prompt>"},
    {"role": "user", "content": [
      {"type": "text", "text": "以上是日常照片，共 N 张（image_index 从 0 开始）…"},
      {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,..."}}
    ]}
  ],
  "temperature": 0.0,
  "response_format": {"type": "json_object"},
  "chat_template_kwargs": {"thinking": false}
}
```

- 认证头：`Authorization: Bearer <VISION_API_KEY>`；模型名只取 `VISION_MODEL`。
- 图片一律**内联 Data URL**，不把外部 URL 交给服务端代抓（MVD §13.6）。
- `response_format` 默认开启，可按请求关闭；`thinking` 默认 `false`，与 DeepSeek 请求一致。

---

## 3. 图片输入与多图限制

| 项 | 规则 | 位置 |
|---|---|---|
| 单件识别 | 1–3 张 | `IMAGE_LIMITS[SINGLE_GARMENT]` |
| 日常识别 | 1–8 张 | `IMAGE_LIMITS[DAILY_PHOTO]` |
| 单张大小 | ≤ 5 MB | `MAX_IMAGE_BYTES` |
| 合计大小 | ≤ 20 MB | `MAX_TOTAL_BYTES` |
| 格式 | JPEG / PNG / WebP（真实 MIME，非扩展名） | `ALLOWED_IMAGE_MIME_TYPES` |
| 超限行为 | `VisionRequestError`，**网络调用次数为 0** | `__post_init__` + 客户端 `_validate` |

- 输入字节是**服务端预处理后的内容**（Pillow 解码、剥 EXIF、重编码由上传层负责，
  本阶段只消费）；`VisionImage` 不接受客户端坐标。
- `VisionRequest.__post_init__` 与客户端的 `_validate` **各校验一次**：
  前者挡正常构造，后者挡绕过构造器造出的非法请求（有测试用 `object.__new__` 钉住）。
- `FakeVisionClient.detect` 同样执行张数校验，避免测试伪造出非法请求。

---

## 4. Parser 字段校验

`VisionOutputParser.parse(content, images=[ImageSize...])`，`images` 来自**服务端**解码结果。

| 情形 | 结果 | 依据 |
|---|---|---|
| 顶层非 JSON / 非对象 / 缺 `regions` / `regions` 非数组 | `InvalidVisionResponse`（整份拒绝） | 契约 §3 |
| 区域非对象 | 丢弃该区域 + note | T1 |
| `image_index` 缺失、越界、非整数 | 丢弃 + note | T1 |
| `category` 缺失或不在 `top/bottom/dress/shoes` | 丢弃 + note | T1 |
| `crop` 缺失、非对象、负值、`x+w>宽`、`y+h>高`、短边 < 128 | 丢弃 + note | T1 / 契约 §3 |
| 坐标布尔值（`true/false`） | 视为非法 | 显式排除 `bool` |
| 坐标整数浮点（`120.0`） | 接受并归一为 int | 容差，不误伤合法输出 |
| 坐标小数（`120.5`） | 视为非法 | 像素必须整数 |
| `warmth_level` 非法（6/0/"3"/2.5/bool/缺失） | 置 `null`，**保留区域** | T2 |
| `regions: []` | 合法空结果 + 「未识别到可用的衣物区域」 | T3 |
| 全部区域非法但顶层合法 | 合法空结果 + 各原因 note | T3 / 用例 62 |
| 同图两区域 IoU > 0.8 | 保留第一个 + 「重复区域」note | 契约 §3 |
| 跨图同区域 | **不**去重（`image_index` 不同） | 用例 68 |
| 未知字段 | 忽略 | 向前兼容 |
| 模型返回 `garment_id` | 丢弃，`Region` 无该字段 | 不信任模型 |

`Region` 只有服务端可校验的字段（image_index + 坐标 + 建议属性），不含任何身份或衣物 ID。

Note 口径：按原因聚合计数，例如「已忽略 2 个无法采用的区域：重复区域（…）」。
多个重复区域会如实计入，不会固定显示 1 个（见 §7 审查修复）。

---

## 5. 错误处理与脱敏

| 异常 | 触发 | 重试 | API 映射 |
|---|---|---|---|
| `VisionUnavailable` | 超时 / `OSError` / 429 / **任意 5xx** | **1 次**，累计 >20s 不再重试 | 503 `model_unavailable` |
| `VisionUnavailable` | 400 / 401 / 403 / 404 | **不重试** | 503 `model_unavailable` |
| `InvalidVisionResponse` | 响应信封非 JSON / 缺 `choices` / `content` 非字符串 | 不重试 | 502 `model_output_invalid` |
| `VisionRequestError` | 张数超限、MIME 不支持、单张/合计超限、尺寸非法 | **不发请求** | 400 `validation_error` |

- 密钥只从 `VisionSettings.api_key` 取，只进 `Authorization`；异常文本与 `repr`
  一律抹成 `<redacted>`。
- 已用真实 401 验证：1 次尝试、0.14s、异常文本无密钥。
- 请求失败时只回 `HTTP <status>` + 最多 200 字响应片段，不回显请求体。

---

## 6. 自动化测试

| 文件 | 用例数 | 结果 |
|---|---|---|
| `tests/test_ai_vision_client.py` | 76 | 全通过 |
| `tests/test_ai_vision_parser.py` | 81 | 全通过 |
| 合计 | **157** | **157 passed** |

- 全部使用 `FakeVisionClient` 或注入 mock `Transport`，**不访问网络**。
- 回归：`tests/test_ai_client.py` / `test_ai_compose.py` / `test_settings.py` 全通过。
- 全量后端：**935 passed**（基线 778 + 本阶段新增 157），单次约 6 分 39 秒。

### 真实冒烟（手工，未进自动化；按执行先后如实记录）

| # | 输入 | HTTP | 耗时 | tokens (prompt/completion) | 结果 |
|---|---|---|---|---|---|
| A | 1 张单件 T 恤，`single_garment` | 200 | 6.43s | 1116 / 334 | 1 个区域通过（`crop` 140,50,470,630，在原图内） |
| B | 同上，重跑（输出宿主名的那次） | 200 | 4.91s | 1116 / 348 | 模型给 `crop` 140,60,**710**,880；宽 710 超出 800px 原图 → 按 T1 丢弃 + note |
| C | 同上，审查修复后复跑 | 200 | 5.89s | 1116 / 350 | 同样越界 → 丢弃 + note，行为稳定 |
| D | 2 张日常穿搭，`daily_photo` | 200 | 28.49s | 1380 / 2223 | 10 个区域中 3 个通过、7 个因短边/越界被丢 + note |
| E | 同上，重跑 | 200 | 26.48s | 1380 / 2129 | 3 个通过、7 个丢弃 |
| F | 3 张日常穿搭，`daily_photo` | 200 | 28.76s | 2007 / 2128 | 10 个区域全部通过 |

**B 次的模型原始输出（节选）**

```json
{
  "regions": [
    {
      "image_index": 0,
      "category": "top",
      "color": "白色",
      "style_tags": ["圆领", "短袖", "合身", "纯色"],
      "warmth_level": 1,
      "confidence": "high",
      "crop": {"x": 140, "y": 60, "w": 710, "h": 880}
    }
  ]
}
```

> 该 `crop` 超出原图 800×800，Parser 依规则丢弃并给出 note。
> **模型并不可靠地遵守图片边界**——这是后续阶段必须保留服务端二次校验的直接证据。

真实错误路径：

- 配置缺失（去掉 `VISION_BASE_URL` 与两个 Key）：脚本打印 `MISSING`，退出码 2，**未发请求**。
- 错误密钥：HTTP 401，1 次尝试，0.14s，`VisionUnavailable`，密钥未出现在异常文本。
- 非图片文件：HTTP 400，1.24s，`VisionUnavailable`，如实报告失败。

---

## 7. 代码审查与修复（提交 `2840c3c`）

独立审查确认 3 个缺陷，均已修复并补测试：

| # | 缺陷 | 严重度 | 修复 |
|---|---|---|---|
| 1 | 多个重复区域时 note 固定写「1 个」，计数未随 `duplicates` 前进 | 中 | `_RejectionCounter.add(reason, count)`；3 个同区域 → 「已忽略 2 个」 |
| 2 | `{500,502,503,504}` 以外的 5xx（501/505/507…）不重试，与「5xx 重试一次」不符 | 中低 | `_is_retryable_status()` 覆盖 `429` 与全部 5xx |
| 3 | `ImageSize` 只挡 `bool`；字符串/`None` 抛裸 `TypeError` | 低 | 严格整数校验，统一抛 `VisionRequestError` |

同时修正了测试质量问题：

- 「发请求前拒绝」的用例原先在构造 `VisionRequest` 时就失败，客户端的
  `_validate` 实际未被覆盖；新增 `object.__new__` 伪造请求的用例，确保真正到达客户端。
- 一个配置用例断言为空转；改为验证「配置缺失时无法构造客户端、未发请求」。
- 补上合计 20 MB 的边界用例（6×4 MB 拒绝、5×4 MB 接受）。
- 解耦检查扩展到 `parser.py` / `schemas.py` / `prompt.py`，并改用 `__file__` 定位，
  不再依赖进程 cwd。

---

## 8. 指令遵守

| 指令 | 状态 |
|---|---|
| 独立 VisionClient，urllib + 可注入 Transport | ✅ |
| OpenAI 兼容视觉请求 | ✅ |
| 单件 1–3 张 | ✅ |
| 日常 ≤ 8 张 | ✅ |
| 严格 Parser | ✅ |
| T1/T2/T3 规则 | ✅ |
| 服务端图片尺寸校验，不信客户端坐标 | ✅ |
| FakeVisionClient + Mock Transport 自动化测试 | ✅ 157 例 |
| 配置缺失不发真实请求 | ✅ 退出码 2 |
| 真实冒烟一次 | ✅ 见 §6（实际做了多次，如实记录） |
| 不实现上传 API / 不执行 Migration / 不改正式库 | ✅ |
| 不改 DeepSeek 模块 | ✅ 零 diff |
| 不创建正式衣物 | ✅ 无 DB 写入 |
| 不使用用户隐私数据 | ✅ 只用公开示例服装图 |

---

## 9. Git 与工作区

```
2840c3c fix(vision): count every duplicate and fix retry/strictness gaps
ed59a49 fix(vision): accept integral float image_index and tidy the duplicate note
c7f62d3 feat(vision): add a manual smoke script for the real Qwen endpoint
9aabd20 test(vision): cover the vision client and parser with fakes and mock transport
2a4658f feat(vision): add Qwen vision client and strict output parser
```

- 工作区 **干净**（`git status --porcelain` 无输出）。
- 改动全部在 `project/backend/src/app/ai/vision/`、
  `project/backend/tests/test_ai_vision_*.py`、`project/backend/scripts/vision_smoke.py`。
- 未 push、未 amend、未使用 `git add -A/.`。
- 五次提交标题均为 `类型(vision): …`，正文说明原因；本阶段未新增依赖
  （`requirements.lock` 未改）。

---

## 10. 留给后续阶段的注意点

1. **Parser 未 `import core.models.Category`**，而在 `parser.py` 内复制了四个品类字符串
   （`ALLOWED_CATEGORIES`），以保持视觉链路与业务层解耦。架构文档 §3.3 建议直接
   import；两者都能满足「拒绝枚举外的值」。后续如需严格对齐 §3.3，可在接入上传层时
   改为 import core，并同步更新解耦测试的白名单。
2. **重复区域阈值用严格 `>` 0.8**（契约原文是「IoU > 0.8」）。
3. **`temperature = 0.0`** 不在文档规定内；取 0 是为了识别结果稳定。
   若课程代理不接受，可在第七阶段调整。
4. **冒烟脚本用 Pillow 读真实尺寸**：仅脚本使用；`client.py` / `parser.py` 不依赖 Pillow
   （有解耦测试钉住）。
5. **`warmth_level` 为 `0` 或 `6` 时置 `null`**，与 T2「非法或缺失置 null」一致。
6. **模型会给出越界坐标**（§6 B/C 次）。第七阶段接入上传层时，必须继续用服务端解码出的
   图片尺寸做二次校验，并用服务端保存的坐标裁剪；不得因为「模型一般会给对」而放松。
