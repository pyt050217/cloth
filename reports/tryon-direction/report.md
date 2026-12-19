# 新版虚拟试穿方向 — 外部工具调研与四组最小视觉对照（2026-12-19）

> 本轮目标：找到「好看、身材可控、资源消耗合理」的技术基础，**先不改正式网站的试穿实现**。
> 线上试穿入口已于 2026-12-18（提交 `22ddb7d`，部署 v18）隐藏，历史代码与资产保留。
> 工作区：`~/workspace/ai-wardrobe/research/v6-direction/`
> 实验产出：`~/workspace/ai-wardrobe/reports/v6-direction/`

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| 实际跑通并产出四组对照图的方案 | **Anny 参数化人体 + clad-body 测量 + CC0 服装/皮肤资产 + 离线 Blender EEVEE 渲染** |
| 视觉风格定位 | **降级档 C（精致、自然的虚拟人物风）**，偏写实 3D 渲染；**未达到首选档 B（真人模特风）** |
| 胸/腰/臀独立控制 | ✅ 三个独立的 Anny local-change 形变键，实测互不干扰（其余维度变化 ≤ 0.3 cm） |
| 五种身材类型 | ✅ 苹果 / 梨 / 沙漏 / 矩形 / 倒三角，均由同一套测量表标定 |
| 正 / 侧 / 背三视角一致 | ✅ 同一 3D 人体 + 同一套服装，从同一场景渲染，天然一致 |
| 体型参数 → 视觉差异 | ✅ 正面 + 侧面都明显可见（见实验 2 侧视图） |
| 算力 | 纯 CPU（20 核 / 15 GB RAM，无 GPU）；建场景 ≈ 5 s，单张 480×720 渲染 ≈ 13 s |
| 是否适合接入现有网站 | **有条件适合**：作为「离线制图 + 浏览器展示」的资产生产管线可行；但需要先确认以下限制（见 §6） |
| 2D 扩散试穿模型（FASHN VTON v1.5） | 本地 CPU 已验证可出图，但 4 步采样 ≈ 8.5 分钟/张（正常 30 步 ≈ 1 小时/张），**不适合本机/线上** |

> **如实说明**：本轮没有找到能在本机免费、无 GPU 条件下产出「真人模特照片级」2D 试穿的成熟开源方案。
> 实际可用的是 3D 写实风格虚拟人物的离线渲染。它在身材还原与三视角一致性上是硬保证，但面部细节与布料真实感有限。


### 0.1 按需求逐项交付对照

| 交付项 | 结果 |
|---|---|
| 外部工具名称及源码链接 | Anny（https://github.com/naver/anny）、clad-body（https://github.com/datar-psa/clad-body）、MakeHuman CC0 资产；2D 试穿对照 FASHN VTON v1.5（https://github.com/fashn-AI/fashn-vton-1.5） |
| 许可证 | Anny 代码 Apache-2.0 + 内置 mpfb2 数据 CC0-1.0；clad-body Apache-2.0；服装/皮肤/头发 CC0-1.0；FASHN VTON v1.5 Apache-2.0（DWPose Apache-2.0） |
| 实际算力需求 | 纯 CPU 即可离线出图：建场景 ≈ 5 s，单张 480×720 EEVEE 渲染 ≈ 13 s；无 GPU、无付费 API；生产服务器不参与计算 |
| 身材参数控制能力 | 身高/体重/罩杯等 phenotype + `measure-bust-circ-incr` / `measure-waist-circ-incr` / `measure-hips-circ-incr` 三个独立键；实测单项变化时其余围度变化 ≤ 0.3 cm（实验 2）；五种身材类型表见实验 1 |
| 三视角一致性 | 同一 3D 人体与同一套服装只换相机角度，比例、款式、颜色按构造一致（实验 4） |
| 实际效果图片 | 实验 1–4 的对照拼图与全部单张原图均在本报告下方，原始 PNG 在工作区 `reports/v6-direction/` |
| 是否适合接入现有网站 | **有条件适合**：作为「离线制图 + 浏览器展示」的资产生产管线可行；但视觉档位为降级档 C、服装品类少、无布料模拟、预渲染需要接受档位化，详见 §6 |

### 0.2 关于 Claude Code Skill 与 MCP（按需求第 7 项）

本轮重查了已有工作区记录（`research/tooling-audit/AUDIT.md`）与调研过程中的检索结果：

| 候选 | 类型 | 许可证 | 结论 |
|---|---|---|---|
| EL4CTEO/blender-skills | Claude Code Skill（Blender 通用建模） | MIT | 目标 Blender 5.2/5.3，与本机 4.5.9 不兼容；不含服装贴合/身材控制能力，**不适用** |
| elithril/blender-kiln | Claude Code Skill + Blender MCP（照片→资产） | MIT | 支持 Blender 4.4+，但能力是通用资产制作，不解决身材控制与三维试穿，**不适用** |

**未找到**面向「参数化身材 + 二维试穿」且许可明确、有完整实际效果展示的专用 Claude Code Skill / MCP 项目；本轮产出不依赖任何 Skill 或 MCP。

---

## 1. 外部工具调研结果

### 1.1 参数化人体与测量（本轮采用）

| 项目 | Anny | clad-body |
|---|---|---|
| 源码链接 | https://github.com/naver/anny | https://github.com/datar-psa/clad-body |
| 许可证 | **Apache-2.0**（代码）；内置 `data/mpfb2` 来自 MPFB2，**CC0-1.0** | **Apache-2.0** |
| 实际算力 | 纯 CPU 可跑；模型初始化 ~0.5 s（首次编译 warp 约 5 s），单次前向 ~1.3 s（缓存后） | 测量一次 ~0.5 s（CPU） |
| 身材参数控制能力 | 11 个 phenotype（gender / age / muscle / weight / height / proportions / cupsize / firmness / african / asian / caucasian）+ 254 个 local-change 局部形变；本轮用到的：`measure-bust-circ-incr`、`measure-waist-circ-incr`、`measure-hips-circ-incr`、`measure-shoulder-dist-incr` | 提供 ISO 8559-1 身体测量（胸围 / 腰围 / 臀围 / 身高 / 肩宽等 25 项），用于**实测标定**；另有 autograd 可微测量可用于拟合目标三围（本轮未用梯度拟合，用手动系数标定） |
| 三视角一致性 | 同一 3D 网格，任意视角天然一致 | — |
| 是否适合接入 | 适合作为**离线资产制作**的人体源；是否进浏览器运行时需另评估（见 §6） | 适合离线标定/验收测量 |

**实测的版本兼容问题与修复**：Anny 0.6.2 移除了 `pose_parameterization='root_relative_world'`，
而 clad-body 0.6.1 的 `load_anny_from_params` 仍在传它，直接调用会抛 `NotImplementedError`。
Anny 的 `legacy.py` 给出等价替换 `'local-bone'` + `bone_orientation='blender-rootidentity'`，
本轮在调用侧做了透明映射（`scripts/anny_compat.py`），未改第三方包。
另外本轮自制了纯 Python 的 MHCLO 服装拟合（`scripts/mhclo.py`，与 MPFB `ClothesService` 同一套权重+偏移公式），
使 CC0 服装能直接穿在 Anny 的 MakeHuman 拓扑网格上（顶点索引与 hm08 基础网格完全对齐）。

### 1.2 服装 / 皮肤 / 头发资产（全部 CC0）

| 用途 | 资产 | 许可 | 来源 |
|---|---|---|---|
| 白色短袖 T 恤（网格） | `joepal_crude_t-shirt_female` | CC0 | MakeHuman shirts01 资产包 |
| 长裤（网格） | `toigo_wool_pants` | CC0 | MakeHuman pants01 资产包（本轮把贴图色改为蓝色牛仔裤效果） |
| 皮肤贴图 | `young_asian_female` (`young_lightskinned_female_diffuse3.png`) | CC0 | MakeHuman 系统资产 |
| 头发 | `long01` | CC0 | MakeHuman 系统资产 |
| 眼睛 / 眉毛 / 睫毛 | `high-poly` / `eyebrow001` / `eyelashes01` | CC0 | MakeHuman 系统资产 |
| 眼睛贴图 | `assets/processed/tex/eye_natural.png` | 项目自产 | 上轮 v9 阶段生成 |

**已知瑕疵（如实记录）**：
- 皮肤贴图与 Anny 的 UV 布局存在局部错位（颈部和锁骨处可见淡红色斑块/条纹，面部略有模糊）。
  这是 MakeHuman 皮肤贴图（为 hm08 原始 UV 设计）与 Anny 拓扑之间的细微差异，需要换贴图或做 UV 修正，本轮未修。
- 服装是 CC0 低模，贴合后没有褶皱/布料模拟；「版型」用沿法线外推实现（与已退役的 `catalog.ts` 逻辑相同）。
- 牛仔裤颜色是把 `Pants_wool` 的贴图改为蓝色纯色得到的，并非真正的牛仔纹理。
- 姿态为 A-pose（手臂斜向下 ~45°），不是自然站姿；没有做姿态调整。

### 1.3 2D 虚拟试穿模型（评估结论：本机不可用）

| 项目 | 源码链接 | 许可证 | 算力需求 | 本机实测 |
|---|---|---|---|---|
| **FASHN VTON v1.5** | https://github.com/fashn-AI/fashn-vton-1.5 | Apache-2.0（权重同）；依赖 DWPose（Apache-2.0） | 权重 2 GB；GPU 推荐；CPU 可降级 | **CPU 可跑通**：4 步采样 ≈ 8.5 分钟/张（864×576）；默认 30 步 ≈ 1 小时/张。**本地离线少量验证可用，无法进线上容器**（1 核 1 GB） |
| CatVTON | https://github.com/Zheng-Chong/CatVTON-Page | 仓库无 SPDX（模型权重页面另述） | 官方称 <8 GB VRAM；CPU 不可行 | 未在本机试跑（需要 GPU 和数 GB 权重） |
| IDM-VTON / OOTDiffusion / StableVITON | GitHub 搜索前列（5k+ stars） | 多为 NOASSERTION（研究用途为主） | GPU 8–16 GB | 未在本机试跑；推理成本对 5 身材 × 3 视角 × 4 实验不可接受 |
| Leffa（Meta） | 第三方镜像 `ai-anchorite/Leffa`（MIT） | 原版权重许可需另核 | 12 GB VRAM | 未试跑 |

> 2D 扩散试穿模型的核心限制是：**它们无法从参数直接控制身材**（只能吃一张已有的变形人物图），
> 而本需求「胸围/腰围/臀围必须独立影响视觉」需要可控的三维人体或大量生成样本。
> 即使有 GPU，也需要「先用参数化人体生成不同身材底图 → 再用 2D 试穿模型换装」的两段式方案。

### 1.4 其它已看过的项目（不适用或仅参考）

| 项目 | 许可 | 结论 |
|---|---|---|
| HumanForge（`~/work/avatar-candidates/humanforge`） | MIT（资产 CC0） | Forge2D 是 SVG 卡通风（偏 A 档，但非写实）；其 Realistic human 是 three.js 实时 3D，与「离线对面 2D」路线不冲突，可作备选 |
| Ara 3D Gen | MIT | 通用 3D 角色/动画工具，无身材测量控制，不适用 |
| MakeHuman / MPFB2 | CC0（资产） / GPL（插件代码） | 仅作离线资产与参考实现；本轮不依赖 Blender 插件运行 |
| Chameleon Warp / opensew-2 / MeshTailor | MIT / GPL-3.0 / — | 属旧路线（3D 服装贴合），按用户要求停止继续修复，未再投入 |

---

## 2. 四组最小视觉对照实验

所有实验的公共条件：
- 人物：Anny `makehuman` 拓扑，`gender=0.0`（女），`age=0.5`，`muscle=0.5`，`weight=0.5`，`height=0.5`（**168.6 cm**），`cupsize=0.35`，`firmness=0.5`，`proportions=0.5`，`asian=0.5`，`caucasian=0.5`。
- 服装：白色短袖 T 恤（`joepal_crude_t-shirt_female`，白/米白纯色材质）+ 蓝色长裤（`toigo_wool_pants` 网格，蓝色材质）。
- 渲染：Blender 4.5.9 EEVEE Next，480×720，AgX Punchy，三点面光 + 灰背景，A-pose。
- 服装贴合：MHCLO 权重拟合到当前人体 → 沿外法线外推（常规版 +1.4 cm，紧身 +0.7 cm，宽松 +3.0 cm）。

### 实验 1：不同身材穿同一件白 T 恤 + 蓝牛仔裤

![exp1](img/exp1/comparison.webp)

| 身材类型 | 胸围 (cm) | 腰围 (cm) | 臀围 (cm) | 肩宽 (cm) | Anny local changes |
|---|---|---|---|---|---|
| 苹果型 Apple | 98.0 | 87.0 | 96.8 | 39.6 | bust +0.45, waist +0.9, hip +0.35 |
| 梨型 Pear | 86.1 | 73.3 | 104.4 | 39.6 | bust −0.25, waist −0.5, hip +0.75 |
| 沙漏型 Hourglass | 95.1 | 68.4 | 99.6 | 39.6 | bust +0.3, waist −1.0, hip +0.5 |
| 矩形 Rectangle | 90.0 | 74.9 | 92.1 | 39.6 | waist −0.3, hip +0.1 |
| 倒三角型 Inverted triangle | 99.3 | 77.8 | 87.9 | **42.0** | bust +0.45, hip −0.25, shoulder +0.5 |

原图目录：`reports/v6-direction/exp1/`

单张原图：

| 苹果型 | 梨型 | 沙漏型 | 矩形 | 倒三角型 |
|---|---|---|---|---|
| ![苹果型](img/exp1/e1_apple_front.webp) | ![梨型](img/exp1/e1_pear_front.webp) | ![沙漏型](img/exp1/e1_hourglass_front.webp) | ![矩形](img/exp1/e1_rectangle_front.webp) | ![倒三角型](img/exp1/e1_inverted_front.webp) |


### 实验 2：固定身高，分别增加胸围 / 腰围 / 臀围

正面：

![exp2 front](img/exp2/comparison.webp)

侧面（变化方向更直观）：

![exp2 side](img/exp2/comparison_side.webp)

| 项目 | 胸围 (cm) | 腰围 (cm) | 臀围 (cm) | 身高 (cm) |
|---|---|---|---|---|
| 基准 Base | 90.1 | 77.8 | 90.2 | 168.6 |
| 胸围 +（`measure-bust-circ-incr=0.6`） | **100.5 (+10.4)** | 77.8 (+0.0) | 90.2 (0.0) | 168.6 |
| 腰围 +（`measure-waist-circ-incr=0.6`） | 90.2 (+0.1) | **83.8 (+6.0)** | 90.2 (0.0) | 168.6 |
| 臀围 +（`measure-hips-circ-incr=0.6`） | 90.1 (0.0) | 78.1 (+0.3) | **101.5 (+11.3)** | 168.6 |

**结论**：三个键只改对应的围度（其余项变化 ≤ 0.3 cm），且侧视图可见方向不同——
胸围向前、腰围主要向两侧且腹部微凸、臀围向后/外侧。
原图目录：`reports/v6-direction/exp2/`

单张原图（正面）：

| 基准 | 胸围 + | 腰围 + | 臀围 + |
|---|---|---|---|
| ![base front](img/exp2/e2_base_front.webp) | ![bust up front](img/exp2/e2_bust_up_front.webp) | ![waist up front](img/exp2/e2_waist_up_front.webp) | ![hip up front](img/exp2/e2_hip_up_front.webp) |

单张原图（侧面）：

| 基准 | 胸围 + | 腰围 + | 臀围 + |
|---|---|---|---|
| ![base side](img/exp2/e2_base_side.webp) | ![bust up side](img/exp2/e2_bust_up_side.webp) | ![waist up side](img/exp2/e2_waist_up_side.webp) | ![hip up side](img/exp2/e2_hip_up_side.webp) |


### 实验 3：同一个人物穿紧身 / 常规 / 宽松三种版型

![exp3](img/exp3/comparison.webp)

| 版型 | 做法 | 视觉 |
|---|---|---|
| 紧身 Tight | 贴合后沿法线 +0.7 cm（仅足够盖住裤腰） | 上衣与身体轮廓几乎重合 |
| 常规 Regular | +1.4 cm | 自然余量 |
| 宽松 Loose | +3.0 cm | 下摆与袖子明显外扩、垂坠感缺失（无布料模拟） |

原图目录：`reports/v6-direction/exp3/`

单张原图：

| 紧身 | 常规 | 宽松 |
|---|---|---|
| ![紧身](img/exp3/e3_tight_front.webp) | ![常规](img/exp3/e3_regular_front.webp) | ![宽松](img/exp3/e3_loose_front.webp) |


### 实验 4：同一人物、同一套服装的正面 / 侧面 / 背面

![exp4](img/exp4/comparison.webp)

三张图来自**同一场景、同一人体与服装网格**，只移动相机角度，所以比例、款式、颜色天然一致。
原图目录：`reports/v6-direction/exp4/`

单张原图：

| 正面 | 侧面 | 背面 |
|---|---|---|
| ![正面](img/exp4/e4_front.webp) | ![侧面](img/exp4/e4_side.webp) | ![背面](img/exp4/e4_back.webp) |


---

## 3. 身材参数控制能力汇总

| 需求项 | 实现方式 | 实测 |
|---|---|---|
| 身高 | Anny phenotype `height` | 可调；本轮固定 168.6 cm（未专门扫范围） |
| 体重 | Anny phenotype `weight` | 可调（未单独出图） |
| 胸围 / 腰围 / 臀围独立 | Anny `measure-*-circ-incr` local change，各用系数 | ✅ 见表（实验 2） |
| 五种身材类型 | 上述 local change 的组合 + shoulder 调整 | ✅ 见表（实验 1） |
| 肤色 | 换皮肤贴图（MakeHuman 系统资产，6 档已有） | 支持（本轮统一用 `young_asian_female`） |
| 发型 | 换 mhclo 资产（`long01` / `ponytail01` / `short02` 等） | 支持（本轮统一用 `long01`） |
| 三围实测标定 | clad-body `measure()` | 已验证可在 Anny 网格上测量身高/胸/腰/臀/肩宽 |

**未做**：用 clad-body 可微测量做「输入目标三围 → 反解系数」的自动拟合（本轮用手动标定系数，误差可接受）。
**范围限制**：`measure-*-circ-incr` 单独权重 0..1 的范围已覆盖常见体型；极端体型需要叠加 `cupsize`/`weight` 等 phenotype，本轮未扫边界。

---

## 4. 实际算力需求（实测）

| 步骤 | 耗时（WSL2，20 vCPU，15 GB RAM，无 GPU） |
|---|---|
| 场景构建（Anny 前向 + 6 件 mhclo 拟合 + 写 OBJ） | ≈ 5 s（Anny 模型首次加载约 5–10 s，之后缓存） |
| 单张 480×720 EEVEE Next 渲染（16 采样） | ≈ 12–13 s |
| 4 组实验共 19 张图 + 4 张拼图 | 约 5 分钟（不含安装） |
| 依赖体积 | 研究 venv 1.7 GB（CPU 版 torch 等；不碰项目依赖） |
| FASHN VTON（对照） | 4 步 8.5 分钟/张，30 步约 1 小时/张（CPU） |

全部计算离线完成，**生产服务器不参与推理**；浏览器只需展示预先渲染好的图片。

---

## 5. 三视角一致性

- 由同一 3D 场景换相机渲染得到，三视角的人体比例、服装款式与颜色**按构造一致**。
- 实验 4 的正面/侧面/背面已目视核对。
- 副作用：侧面与背面受长发遮挡，背面只能看到头发与裤子；如需要背面服装细节，可改用短发或把头发做成可隐藏层。
- 任何视角下人物都穿着完整白 T 恤 + 蓝长裤，不存在裸露情况。

---

## 6. 是否适合接入现有网站

### 适合的部分

1. **架构吻合**：用户要求「离线资产制作 + 浏览器二维合成」。本管线把所有 3D 计算放在离线环境，产出静态 PNG/WebP，
   前端只需按用户参数（身高/体重/三围/身材类型/肤色/发型）选择对应的预渲染图或做图层切换。
2. **身材与三视角可控**：同一人体可批量渲染任意视角与身材，参数溯源清晰（系数表 + 实测围度表）。
3. **许可干净**：Anny / clad-body 为 Apache-2.0，服装/皮肤/头发资产为 CC0。
4. **无新增服务器依赖**：生成图片是离线步骤；线上不跑模型、不占 GPU/内存。

### 限制与风险

1. **视觉上限是「虚拟人物风」而非真人模特风**。当前皮肤贴图与 Anny UV 有局部错位（颈部红斑），
   需要修正 UV 或重制皮肤贴图；否则观感达不到「精致自然」。
2. **服装品类有限且无布料模拟**：只有上衣 + 长裤，版型靠法线外推；没有纹理/褶皱。若要对应用户衣橱的真实衣服，
   仍需要「真实衣物 → 3D 资产」或「2D 换装」的环节（目前 2D 模型本机不可行，只能离线极慢地少量制作，或另找带 GPU 环境）。
3. **参数组合数量**：预渲染无法覆盖身高×体重×三围×5 身材×肤色×发型×多套服装的连续组合。
   两种落地方向：
   - **A. 浏览器实时 3D**（旧路线已停）→ 用户已明确停止；
   - **B. 有限档位预渲染**（如三围档位 × 5 身材 × N 套服装 × 3 视角 × N 肤色/发型）→ 需要在产品上接受档位化，并评估资产数量与体积；
   - **C. 在线按需渲染**（服务器无 GPU 时 EEVEE 需要 GL 环境，容器 1 核 1 GB 跑不动）→ 不满足现有部署约束。
4. **本轮未改正式网站**，也未做前端集成。是否采用此方向、以及采用 B 还是其它折中，需要你确认视觉效果后再决定。

---

## 7. 复现路径

脚本位于 `~/workspace/ai-wardrobe/research/v6-direction/scripts/`：

| 脚本 | 作用 |
|---|---|
| `anny_core.py` | 加载 Anny（makehuman 拓扑）并生成人体网格 |
| `mhclo.py` | 纯 Python MHCLO 拟合 + 沿法线外推（版型） |
| `build_scene.py` | 按参数生成 `body.obj` + 6 件贴合 OBJ，写 `info.json` |
| `render_scene.py` | Blender 无头 EEVEE 渲染（front/side/back/quarter/face） |
| `run_experiments.py` | 批量跑四组实验：`./venv/bin/python scripts/run_experiments.py [1|2|3|4|all]` |
| `compose.py` | 用 Pillow 拼带标签的对照图 |

依赖装在**研究目录的独立 venv**（`research/v6-direction/venv`）：`torch`（CPU 2.16.0）、`anny 0.6.2`、`clad-body 0.6.1`、
`trimesh`、`pillow`、`numpy`、`scipy`、`roma`、`warp-lang`、`matplotlib`；Blender 使用既有的
`~/work/avatar-param/blender-4.5.9-linux-x64/blender`。**未改动项目依赖、未改动 `project/` 代码、未创建 .env、未生成 Dockerfile/CI。**
