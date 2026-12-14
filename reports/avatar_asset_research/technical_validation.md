# 技术验证报告

验证日期：2026-12-14
环境：three.js 0.181 + GLTFLoader，Edge 159（SwiftShader 软件渲染），视口 680×840

## 一、验证方法

每个候选都**实际下载 GLB**，用独立页面加载并渲染正面 / 侧面 / 背面，
通过 CDP 截取真实画面；骨骼与动画信息从加载结果与 GLB 的 JSON chunk 读取。
未使用任何模型网站的宣传图作为验证依据。

## 二、逐项结果

### C1 — Animated Woman（A，Quaternius，CC0）

| 检查项 | 结果 |
|---|---|
| three.js 加载 | ✅ 1.53 MB，加载成功 |
| 材质纹理 | ✅ 完整（低多边形纯色材质） |
| 人体完整 | ✅ 有头、发、双手、双腿、鞋 |
| 服装缺面 | ✅ **无缺面**（T 恤、长裤、鞋全部闭合） |
| 穿模 | ✅ 未见 |
| 三视角 | ✅ 正面 / 侧面 / 背面均正常 |
| 骨骼 | ✅ 62 关节 |
| 动画 | ✅ 含 Idle / Walk / Run 等 |
| 换装 | ❌ 单角色网格，无法拆分换装 |
| 身高体型调整 | ❌ 无 morph target |
| 体积 | ✅ 1.53 MB，适合浏览器 |

渲染尺寸：0.52 × 1.81 × 0.62 m（正常成年女性比例）。

截图：`assets/animated_woman_a_{front,side,back}.png`

### C2 — Animated Woman（B，Quaternius，CC0）

| 检查项 | 结果 |
|---|---|
| 加载 / 材质 / 人体完整 | ✅ |
| 服装缺面 | ✅ 无 |
| 三视角 | ✅ |
| 骨骼 / 动画 | ✅ 62 关节，带动画 |
| 换装 / 体型调整 | ❌ 同 C1 |
| 体积 | ✅ 1.59 MB |

截图：`assets/animated_woman_b_front.png`

### C3 — Woman in Dress（J-Toastie，CC-BY）

| 检查项 | 结果 |
|---|---|
| 加载 / 材质 | ✅ 1.60 MB |
| 人体完整 | ✅ 戴兜帽、穿连衣裙与长裤 |
| 服装缺面 | ✅ 无 |
| 三视角 | ✅ |
| 骨骼 / 动画 | ✅ 62 关节，带动画 |
| 换装 / 体型调整 | ❌ |
| 许可 | ⚠️ CC-BY，需署名 |

截图：`assets/woman_dress_{front,side,back}.png`

### C4 — Woman Casual（Quaternius，CC0）

| 检查项 | 结果 |
|---|---|
| 加载 / 材质 | ✅ 0.48 MB |
| 人体完整 | ✅ 连衣裙 + 鞋 |
| 服装缺面 | ✅ 无 |
| 骨骼 | ✅ 31 关节 |
| 动画 | ❌ 无 |
| 体积 | ✅ 最小 |

截图：`assets/woman_casual_front.png`

### 不可用候选

| 资产 | 失败原因 |
|---|---|
| Woman Dress 2 | 卡通大头风格，不适合时尚展示 |
| Suit | 无骨骼，包围盒 0.012 m，实为静态小网格 |
| T-shirt | 无骨骼，是衣物网格而非角色 |

## 三、与前一批资产的对比

| 检查项 | CharacterCreator（上一批） | Quaternius（本批） |
|---|---|---|
| 人体缺面 | ❌ 胸部/躯干有真实缺面 | ✅ 完整 |
| 服装缺面 | ❌ 腰腹/裤腿大面积缺面 | ✅ 完整闭合 |
| 需布料仿真才能闭合 | 是 | 否 |
| 体质调整 | ✅ 92 morph | ❌ 无 |
| 换装 | 部分（同骨架） | ❌ 单角色 |
| 三视角渲染 | ❌ 破洞 | ✅ 正常 |

## 四、结论

- 本批资产在**「完整、得体、可直接展示」**上明显优于上一批，解决了破洞问题。
- 限制也很清楚：**不支持拆件换装、不支持体型 morph**。
- 上一批的 CharacterCreator 虽有 92 个 morph 与同骨架服装，但服装网格需要仿真闭合，在 three.js 中不可用。

## 五、验证截图索引

全部位于 `assets/` 目录，均为本机实际渲染：

- `animated_woman_a_front.png` / `animated_woman_a_side.png` / `animated_woman_a_back.png`
- `animated_woman_b_front.png`
- `woman_dress_front.png` / `woman_dress_side.png` / `woman_dress_back.png`
- `woman_casual_front.png`
- `woman_dress2_front.png`、`suit_front.png`、`tshirt_front.png`（失败样本，留档）
