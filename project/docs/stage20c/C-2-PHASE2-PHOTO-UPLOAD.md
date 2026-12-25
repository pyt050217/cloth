# Stage 20C-2 Phase 2：正式网站个人照片上传（2026-12-25）

**分支**：`feat/stage20c-avatar-worker`；**线上版本**：v39（未部署）；**生产数据库**：未连接、未迁移；
**费用**：$0.00（未调用任何付费 API）；`TRYON_ENABLED=false`。

## 交付

- 正式 React 页面：`我的形象 → 创建我的个人形象 · 上传照片`，与原「参数化人体预览（本机）」
  通过页内 tab 共存（原 ParamAvatarPage 保留未删除）。
- 文件：
  - 新增 `frontend/src/pages/AvatarPhotoPage.tsx`
  - 修改 `frontend/src/App.tsx`（avatar tab 内切换 photo/params 模式）、`frontend/src/api/client.ts`
    （`getAvatarConsentNotice`、`listAvatarPhotos`、`uploadAvatarPhoto`、`deleteAvatarPhoto`）、
    `frontend/src/types.ts`（AvatarPhoto / quality report / consent 类型）、`frontend/src/App.css`
    （页面样式与移动端适配）
  - 后端微调：`backend/src/app/api/avatar.py` 质量统计下采样 256→512、`backend/src/app/core/avatar.py`
    `SHARPNESS_MIN` 12→8（让正常清晰照片不被误报为模糊；仍为确定性图像统计）
  - 测试：`backend/tests/test_api_avatar.py` 增补 5 项（JPG/PNG/WebP、非图片/超 5MB、EXIF 清理、
    未登录/跨用户/删除后读取、授权默认 false 且无第三方调用）
- 截图：`docs/stage20c/phase2-screenshots/01-upload-page.png` … `07-after-delete.png`，
  浏览器驱动脚本 `cdp-drive.mjs`（真实 Edge headless + CDP，测试图是 Pillow 合成示意图，非真人照片）。

## 功能

- 四种照片类型卡片：人脸（可选）、正面全身（推荐）、侧面全身（可选）、背面全身（可选）；
  至少一张正面全身即可；缺失侧面/背面时页面明确说明后续视角会标注为「模型推测」。
- 选择照片 → 本地 object URL 预览 → 上传（真实 `POST /api/avatars/photos`）→ 服务端质量检查 →
  显示照片卡片（尺寸/文件大小/质量徽标/第三方授权状态）→ 查看质量检查面板（分辨率、构图比例、
  亮度、对比度、清晰度；明确说明是本地图像统计、非 AI 人体识别；列出需用户人工确认的 7 项）。
- 支持删除（`DELETE /api/avatars/photos/{id}`）、替换（新照片保存成功后删除同类型旧照片）、
  刷新后从 `GET /api/avatars/photos` 恢复；照片只通过认证 URL `/api/avatars/photos/{id}` 读取。
- 隐私说明：仅用于创建数字人体、私有存储、不公开、可删除；第三方 AI 授权独立 checkbox，
  默认关闭，每次上传后自动复位；勾选时发送 `consent_third_party_ai=true`（后端记录
  `consent_text_version` + `consent_text_sha256` + `consent_recorded_at`）；未勾选不发送任何第三方请求。
- 不要求先填三围；不调用模型/付费 API。

## 测试

- `tests/test_api_avatar.py`：**28 passed**（原 23 + Phase 2 新增 5）。
- 浏览器 E2E（真实 Edge headless，loca server 用测试库 `ai_wardrobe_test` + 临时 `UPLOAD_ROOT`）：
  注册→登录→我的形象→上传合成测试图→本地预览→上传成功卡片→质量面板→刷新后仍存在→删除→API 列表为空；
  桌面 1440×1000 与移动 390×844 截图已保存。
- 安全：CSRF 未带返回 403；未登录返回 401；他人读取/删除返回 404；EXIF 从响应字节中清除。

## 距离部署 v40 的剩余步骤（需批准）

1. 生产迁移 008（部署入口自动 `backup-db → migrate`；已有测试库全量验证；本轮未执行）。
2. 合并本分支到 `mvp/two-day` 并部署 `ai-wardrobe` 为新版本（当前 v39 没有 `/api/avatars` 与前端页面）。
3. 部署后线上验证：`/api/avatars/consent-notice` 200、上传/读取/删除、`Cache-Control: private, no-store`。
4. Phase 3（真实建模）另需：创建第二个 appdeploy 项目 `avatar-worker`，设置 `AVATAR_WEB_BASE_URL`
   （`https://ai-wardrobe.app.medscu.cn`）与 `AVATAR_WORKER_TOKEN`，验证 Worker 镜像在 10 分钟内构建。
