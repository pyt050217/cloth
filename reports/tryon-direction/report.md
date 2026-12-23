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

---

## 8. 追加轮次（2026-12-19 晚）：头部建模方案更换与头身结合验证

> 本轮只做视觉验证，用于更新本调研报告；**未修改正式网站试穿实现**，也未接入任何页面。
> 保留已验证成果：Anny 参数化身体、clad-body 测量、胸腰臀独立控制、五种身材类型与三视角离线渲染。
> 新的工作区：`~/workspace/ai-wardrobe/research/v7-head/`。

### 8.1 结论先行

| 项 | 结论 |
|---|---|
| 采用的头部方案 | **方案 A：Microsoft Rocketbox Avatar Library 的现成真人风格女性头部**（MIT 许可，GitHub 直接下载 FBX + 原版 2048 TGA 贴图） |
| 候选头像 | 评估了 4 款成年女性：`Female_Adult_01`（马尾）、`08`（长发）、`13`（短发）、`17`（盘发）；本轮推荐 **`Female_Adult_01`** |
| 头身结合方式 | 头部**只平移、不缩放**：头顶对齐 Anny 身高、颈部开口环中心对齐 Anny 颈轴；沿头部自身颈部边界环向下延展一小段同 UV 颈部短筒，藏入衣领内 |
| 身体颈部处理 | Anny 身体在颈部做干净的平面裁剪（保留肩部），与头部短筒在衣领内衔接；本项目多视角下未见裸露 |
| 视觉档位 | **降级档 C（精致、自然的虚拟人物风），真人风格明显强于上一轮**；脸是扫描级真人质感，仍不是照片级真人模特 |
| 肤色一致性 | 按头部与身体渲染采样做乘色匹配（身体皮肤贴图乘 tint），颈部过渡自然 |
| 姿态 | A-pose 改为自然站姿：上臂放下、前臂内旋使掌心朝向身体，手与躯干间隙约 17 cm（KD-tree 实测 0.172 m）；服装在姿态后重新拟合，仍贴合 |
| 发型 | 使用各头像自带的头皮/头发透明贴图，短发/马尾/盘发为主，背面服装可见 |
| 算力 | 纯 CPU，EEVEE 16 采样；单张 480×720 约 12–18 s，脸部特写约 10 s；无 GPU、无付费 API |
| 2D 扩散试穿模型 | 本轮未启用（结论同上一轮：CPU 不可行） |

**如实说明**：
- Rocketbox 头部是**固定网格**（扫描/手工建模的真人风格头），**没有可调脸型参数**，不同人靠切换 4 款候选头像；它也不含独立眉毛/表情绑定（眉毛已画在头部贴图上），只支持整体平移与轻微姿态；
- 头部与身体仍是**两套拓扑**在衣领内衔接，颈部特写可见极淡的明暗过渡线（见 `rb01_neck.webp`），正面/侧面/背面全身视角不可见；
- 头发是贴图透明片，发丝细节中等，侧面/背面可见片状边缘；
- 服装仍是上一轮的 CC0 低模白 T + 蓝色长裤（无布料模拟/牛仔纹理）。

### 8.2 三种方案的实际评估

| 方案 | 项目 / 许可 | 实际验证 | 结论 |
|---|---|---|---|
| **A. 现成真人风格头部资产** | **Microsoft Rocketbox**（https://github.com/microsoft/Microsoft-Rocketbox），**MIT**；115 个绑定角色，每个角色含 FBX 网格 + 2048px 头部/身体颜色/法线/透明贴图 | 直接从 GitHub 下载 4 个女性角色的 FBX 与贴图，在 Blender 4.5.9 导入成功（单角色 4–5 千面）；与 Anny 身体组合渲染出四组验证图 | ✅ **采用**。许可干净、可离线、真人感最强 |
|  | Sketchfab CC0 / CC BY 头部 | 查询 Sketchfab API：`downloadable` + CC0 的真人女性头部检索结果为 0；同名“写实女性头部”多为 CC BY 的明星/名人 likeness 作品（涉及肖像权），且下载接口需要 Sketchfab 登录（返回 `Authentication credentials were not provided`） | ❌ 本轮不可用（无法免登录获取、且多数存在肖像/许可风险） |
| **B. FLAME + Blender Add-on** | https://github.com/TimoBolkart/FLAME-Blender-Add-on（仓库仅 README + 文档截图，**不含模型文件**）；FLAME 模型需在 https://flame.is.tue.mpg.de/ 注册账号并同意许可后下载（CC BY 4.0，页面需登录） | 已检查仓库内容与官网：模型无法在免注册/免账号条件下下载；未取得模型权重，**无法进行实际效果验证** | ⏸ 不采用（先要通过账号注册获得模型；按“不允许仅凭 README 宣布适用”原则未列入结果） |
| **C. MB-Lab** | https://github.com/animate1978/MB-Lab；**代码 GPL-3.0，数据/网格/贴图 AGPL-3.0** | 实际克隆（357 MB）并在 Blender 4.5.9 加载成功、可无头生成 `f_as01` / `f_ca01` 角色；用其自带贴图与眼睛材质渲染正面/侧面特写 | ❌ 不采用：① 数据 AGPL-3.0，许可负担重；② 头脸是程序化 morph，实测观感僵硬、塑料感明显（见 `sheet_mblab.webp`），明显不如 Rocketbox；③ 需要修补其旧材质节点才能出图 |

### 8.3 候选头像对照（原始资产与头身结合）

**原始资产（Rocketbox 官方仓库预览 + 同摄影棚单独渲染）：**

![original asset](img/v7/sheet_original.webp)

![original rendered](img/v7/sheet_original_render.webp)

**4 款候选与 Anny 身体结合后的正面近景：**

![candidates](img/v7/sheet_candidates.webp)

| 编号 | Rocketbox 角色 | 发型 | 实测观感 | 备注 |
|---|---|---|---|---|
| `rb01` | Female_Adult_01 | 低马尾 | ✅ 五官自然、年龄感适中，正面/侧面都稳定 | **本轮推荐** |
| `rb08` | Female_Adult_08 | 长直发 | ✅ 面容自然；长发遮挡后背服装 | 头发片状感稍明显 |
| `rb13` | Female_Adult_13 | 短发（pixie） | ⚠️ 可用，发际线较贴、偏男孩气 | 背面服装最清晰 |
| `rb17` | Female_Adult_17 | 盘发/丸子头 | ✅ 可用，脸型偏成熟、带耳饰 | 丸子头在特写中发片感明显 |

### 8.4 推荐头像 `rb01`：脸部与全身三视角

正面 / 侧面 / 3/4 脸部特写：

![rb01 face](img/v7/sheet_rb01_face.webp)

全身正面 / 侧面 / 背面（同一人物、同一套白 T + 蓝色长裤）：

![rb01 views](img/v7/sheet_rb01_views.webp)

颈部连接特写（可看到头部短筒与衣领内的过渡）：

![rb01 neck](img/v7/rb01_neck.webp)

### 8.5 同一头部搭配不同身材（5 种身材类型）

![bodies](img/v7/sheet_bodies.webp)

同一 Rocketbox 头部（只平移）放到 5 种 Anny 身体上：胸围/腰围/臀围由 Anny 独立形变键控制；
不同的身体参数下头部自动重新对齐头顶高度与颈轴中心，**未对头部做整体拉伸**。

| 身材类型 | 胸围 (cm) | 腰围 (cm) | 臀围 (cm) | 肩宽 (cm) |
|---|---|---|---|---|
| 苹果型 Apple | 98.0 | 87.0 | 96.8 | 39.6 |
| 梨型 Pear | 86.1 | 73.3 | 104.4 | 39.6 |
| 沙漏型 Hourglass | 95.1 | 68.4 | 99.6 | 39.6 |
| 矩形 Rectangle | 90.0 | 74.9 | 92.1 | 39.6 |
| 倒三角型 Inverted | 99.3 | 77.8 | 87.9 | 42.0 |

### 8.6 不同身高下的头部位置

![heights](img/v7/sheet_heights.webp)

| 身高参数 | 实测身高 | 头部位置检查 |
|---|---|---|
| `height=0.25` | 143.2 cm | 头顶与身高对齐、颈部在衣领内衔接，无浮空/穿模 |
| `height=0.5`（基准） | 168.6 cm | 同上 |
| `height=0.75` | 194.0 cm | 同上（头身比例由身体身高决定，头部几何不变） |

### 8.7 姿态、服装与材质改动

| 改动 | 做法 | 验证结果 |
|---|---|---|
| 自然站姿 | 上臂绕肩关节下放到体侧（`upperarm01` 旋转 [0.30, 0.45, 0.15] / 镜像），前臂沿骨轴内旋 −0.6 rad 使掌心朝向身体 | 正面双手位于髋侧，侧面手掌位于髋侧、不穿模；手–躯干 KD-tree 最小距离 0.172 m |
| 服装贴合 | 服装在**姿态之后**按姿态化身体重新拟合（MHCLO 权重+偏移，常规 +1.4 cm） | 正面/侧面/背面白 T 与蓝裤仍贴合，无破洞 |
| 皮肤材质 | 身体用 CC0 自然肤色贴图（`toigo_light_skin_with_natural_makeup`），再乘以按渲染采样得到的头部/身体色比 tint，使颈部颜色一致 | 颈部过渡自然，无上一轮红斑/UV 错位（顺带修复了上一轮 UV V 轴翻转问题） |
| 眼睛材质 | 使用 Rocketbox 头部贴图中的真实眼睛（含虹膜/高光），随头部法线贴图渲染 | 正面/侧面眼神自然 |
| 发型 | 各头像自带透明贴图头发（马尾/长发/短发/盘发），确认背面服装可见 | 见 8.5/8.4 背面图 |
| 灯光 | 柔光三点面光（主光 520W 面积 2.8m + 补光 200W + 轮廓 280W）+ 浅灰背景 | 与上一轮同一摄影棚设置 |

### 8.8 算力与资源

| 步骤 | 耗时（纯 CPU，无 GPU） |
|---|---|
| 头部资产准备（拆分皮肤/头发、边界环、对齐平移） | < 1 s（纯 NumPy） |
| 场景构建（Anny 前向 + 服装拟合 + 颈筒 + 裁切） | ≈ 3–5 s |
| 单张 480×720 EEVEE 渲染（16 采样） | ≈ 12–18 s |
| 单张脸部特写 480×560 | ≈ 10–14 s |
| 本轮全部产出（4 头像 × 8 视角 + 5 身材 + 3 身高 + MB-Lab 对照） | 约 20 分钟 |
| 新下载素材 | Rocketbox 4 个角色 FBX + 贴图约 155 MB；MB-Lab 仓库 357 MB（仅评估用，不进入项目） |

使用免费工具：现有 Blender 4.5.9 LTS、Anny 0.6.2、clad-body 0.6.1、Rocketbox（MIT）；未购买服务、未安装 CUDA、未下载未经评估的大型神经网络。

### 8.9 是否适合接入现有网站

- **适合**：离线渲染管线与上一轮一致，Anny 身体、三围独立控制、五种身材类型、三视角一致性全部保留；头部资产许可（MIT）比上一轮更清晰。
- **需要你确认的取舍**：
  1. 头部是**固定脸型**（4 款候选切换），不是参数化五官；如果需要“换个脸型”，只能增加候选头像，而不是调参数；
  2. 服装与材质仍是上一轮的 CC0 低模 + 纯色材质（白 T / 蓝裤），本轮按要求只做头部与姿态；
  3. 与你要求一致：**在确认新人物的视觉效果前，不推进服装材质和二维换装功能，也不接入正式试穿页面**。

### 8.10 本轮产出目录

- 新脚本与场景：`~/workspace/ai-wardrobe/research/v7-head/scripts/`（`prep_rb_head.py`、`build_hybrid.py`、`render_hybrid.py`）
- 原始渲染 PNG：`~/workspace/ai-wardrobe/research/v7-head/out/`（`final/`、`body/`、`sheet_*.png`）
- 下载素材：`~/work/head-assets/rocketbox/`（Rocketbox FBX + TGA，MIT）、`~/work/mb-lab/`（仅评估）
- 本报告页面使用 WebP 版本，位于 `img/v7/`。

---

## 9. 追加轮次（2026-12-20）：定位服装悬浮原因、离线贴合与三种版型

> 本轮保留 Anny 身体、Rocketbox 头部（默认 rb01）、clad-body 测量、胸腰臀独立控制、五种身材类型、自然站姿与三视角离线渲染，**不重新开发人体和头部**。
> 只更新调研报告，**未恢复正式网站试穿入口**。新工作区：`~/workspace/ai-wardrobe/research/v9-fit/`（`/mnt/e/ai-wardrobe-work/research/v9-fit`）。

### 9.1 服装悬浮的实际原因（按实测间隙定位）

| 检查项 | 实测结果 | 判定 |
|---|---|---|
| 服装初始尺寸 / 法线外推 | v7 报告中的白 T 在 MHCLO 原始拟合（本身已有约 0.6 cm 设计松量）之上又沿法线外推 +1.4 cm（宽松 +3.0 cm），整件衣服被整体推开 1.4–3 cm | **异常悬浮主因** |
| 肩线与人体肩部 | Anny 身体在 `z=1.40` 被水平裁切，肩部斜方肌上沿（z 1.40–1.445）被切掉，衣服肩线（z≈1.437）下方没有身体支撑，形成“空肩” | **异常悬浮（结构）** |
| 领口与颈部 | 原始 MHCLO 拟合的领口环（z 1.385–1.436）与 Rocketbox 颈部（x ±0.07）间隙 0.1–0.5 cm，属于正常松量；v8 的径向强制放大和平滑把领口拉开成“方盒子” | v8 处理方式破坏了领口 |
| 袖窿与腋下 | 原始拟合袖窿与腋下间隙 0.3–0.8 cm，无穿透；袖口悬空来自整体外推 | 合理松量 |
| 胸部与腰腹间隙 | 原始拟合胸/腰中位间隙 0.6 cm，p90 1.0 cm；外推后变成 2.0–3.2 cm | **异常悬浮** |
| 裤腰与臀部 | 改用带牛仔纹理的 `punkduck_female_tight_jeans`，原始拟合裤腰/臀/裆结构与身体贴合，最小间隙 0.25 cm；旧 `toigo_wool_pants` 在姿态化身体上裤腰位置偏低且无牛仔纹理 | 旧裤装不合格 |
| 姿态调整前后 | 服装在自然站姿（上臂放下）之后重新拟合，MHCLO 权重对姿态后的身体有效；连锁位姿问题来自上述外推，而非姿态本身 | 合理 |
| 后颈 | Rocketbox 头部后颈底部有一片向下外翻的原始多边形（y 0.02–0.13，z 1.34–1.47），会从 T 恤后领后面露出来，被误认为破洞 | 头部拼接瑕疵，已把该片向前压缩藏入领内 |

**结论**：悬浮是「模板自带松量 + 二次法线外推 + 身体肩部裁切过低」三者叠加，而不是模板本身不合身。原始 MHCLO 拟合到姿态化身体后的间隙（中位 0.6 cm）已接近正常穿着。

### 9.2 新的离线贴合方法（不再叠加整体外推）

1. 在**未裁切**的身体上按 MHCLO 权重拟合原始服装（不再整体缩放，也不再沿法线统一外推）；
2. 用精确的三角形表面**有符号距离场**（最近顶点关联三角形 + 最近点投影，已用暴力遍历校验，误差 < 1e-4 mm）按部位约束间隙：
   - 紧身版：最小间隙 2.5 mm，胸部/腰部上限 4.5 mm（贴出曲线）；
   - 常规版：最小间隙 4 mm，保留模板自然松量，只修正穿透；
   - 宽松版：最小间隙 5 mm，胸下到下摆做**径向垂坠松弛**（由胸围包络向下线性放量到下摆 +4.5 cm），再拉普拉斯平滑；
3. 碰撞修正同时检查**顶点、边中点和三角面重心**，任何穿入身体的点沿表面法线推出；
4. 领口/袖口/下摆边界环锁定，不参与平滑，保持原有领口与袖口结构。
5. 裤装在完整 Anny 网格（含 `helper-tights` 等 15556+ 顶点）上拟合，裤腰、门襟、口袋、裆部和裤腿结构来自资产本身。

### 9.3 视觉验收对照

**A. 紧身 / 常规 / 宽松（同一个人、同一款白棉 T + 同一条牛仔裤）**

![fit front](img/v9/sheet_fit_front.webp)

![fit side](img/v9/sheet_fit_side.webp)

| 版型 | 做法 | 实测间隙（中位 / p95） | 视觉 |
|---|---|---|---|
| 紧身 Tight | 2.5 mm 下限 + 胸部上限 4.5 mm | 0.40 / 0.78 cm | 贴合胸腰曲线 |
| 常规 Regular | 4 mm 下限，保留模板松量 | 0.49 / 1.14 cm | 肩部自然、有合理余量 |
| 宽松 Loose | 5 mm 下限 + 下摆径向垂坠放量 | 0.55 / 2.62 cm | 下摆自然垂落、不再整体悬浮 |

单张正面：`img/v9/fit_tight_front.webp`、`img/v9/fit_regular_front.webp`、`img/v9/fit_loose_front.webp`

**B. 胸围 / 腰围 / 臀围独立变化（固定脸、姿态、相机、灯光和款式）**

正面：

![indep front](img/v9/sheet_indep_front.webp)

侧面（变化方向更直观）：

![indep side](img/v9/sheet_indep_side.webp)

**C. 五种身材类型穿相同款式**

![types](img/v9/sheet_types_front.webp)

**D. 正面 / 侧面 / 背面**

![views](img/v9/sheet_views.webp)

**E. 牛仔裤与米色连衣裙（改善材质）**

![dress](img/v9/sheet_dress.webp)

| 服装 | 材质与结构 | 说明 |
|---|---|---|
| 白色棉质 T 恤 | 平纹棉布贴图（v8 生成的 `cotton_white.png` + bump），圆领、袖口保留原模板几何 | 未额外建模罗纹领/袖口厚度 |
| 蓝色牛仔裤 | **CC0 牛仔贴图 2048px + 法线贴图**（`punkduck_female_tight_jeans` 自带：牛仔斜纹、双车线、门襟、前口袋、铆钉、后袋） | 不再是纯蓝色材质 |
| 米色连衣裙 | `toigo_camisole_dress_with_full_skirt`，米色亚麻贴图 + bump | 裙摆中间缝隙是原资产前片开衩，不是穿模 |

单张：`img/v9/body_base_front.webp`、`body_base_side.webp`、`body_base_back.webp`、`body_base_torso.webp`、`body_base_hips.webp`、`dress_front.webp`、`dress_side.webp`、`dress_back.webp`。

### 9.4 如实说明与阶段边界

- 第一阶段是**针对每具人体分别制作合身服装**（同一套参数化流程在不同人体上重新拟合），**不是固定尺码试穿**：尚未建立尺码表、放码规则或“成衣尺寸 → 身体参数”的匹配，**不得声称已经实现精确尺码预测**。
- 没有布料物理模拟；宽松版垂坠来自径向包络放量 + 拉普拉斯平滑，近看下摆褶皱有限。
- 无异常裸露、服装破洞或明显穿模；背面图后颈头皮外翻片已压入领内，后领处仍可见少量发丝贴图边缘。
- 所有 9 组身材（默认、胸/腰/臀独立增加、苹果/梨/沙漏/矩形/倒三角）和三种版型均由同一离线脚本生成，纯 CPU，单张 480×720 渲染约 12–18 s。
- 下一步（服装效果通过验收后再做）：二维试穿页面的资产生成、缓存和参数匹配机制，需要解决预渲染组合数量过多的问题；**本轮未恢复正式网站试穿入口**。

---

## 10. 云端 AI 虚拟试穿模型对照实验（2026-12-21）

> 本轮目标：停止继续开发 Blender 服装适配算法，用已配置的**阿里云 Aidge 虚拟试穿**与**可灵 Kling 虚拟试穿**官方 API 做公平对照实验；所有图片来自真实 API 调用，不使用宣传图。
> 预算约定：本轮付费预算 0 元；阿里云最多消耗 30 张免费额度；暂不调用 PiAPI；不安装本地大模型；不修改正式网站业务逻辑，保持前端 `TRYON_ENABLED = false`。
> 实验代码与原始产物保留在 WSL 工作区 `~/workspace/ai-wardrobe/research/v11-cloud-tryon/`（`scripts/`、`out/`、`logs/`）；报告图片在 `reports/tryon-direction/img/cloud/`，并同步到 `project/frontend/public/tryon-report/img/cloud/`。

### 10.1 结论先行

| 项 | 阿里云 Aidge AiTryOn | 可灵 Kling Virtual Try-on |
|---|---|---|
| 接口连通性 | ✅ 通过（30 次同步调用全部 HTTP 200、`Success=true`） | ❌ Phase A 创建任务返回 HTTP 429 / code 1102 `Account balance not enough`，无 task_id |
| 实际生成数量 | **30 张**（Phase A 1 张 + E1–E5 计划 24 张 + 重试 5 张） | **0 张** |
| 免费额度消耗 | 每次响应 `UsageMap.ProcessedImageCount=1, Resolution=1K`，共 30/30，**剩余 0 张** | 0 张；账号无可用资源包/余额，未确认存在可用免费额度 |
| 生成耗时（同步单张 1K） | 12.34–21.84 s，均值 15.35 s，中位数 13.85 s（30 次合计 460.44 s） | 无成功任务，无耗时数据 |
| 人脸一致性 | Phase A 输出为背面，无法看脸；其余正面输出整体保留同一张脸与发型风格，但肤色更平滑、眼睛颜色/表情有轻微美化或漂移 | 无数据 |
| 胸腰臀视觉保真 | **弱**：输出常向统一标准身材靠拢，输入三围差异只部分保留，不能作为物理尺寸保真 | 无数据 |
| 服装贴合与材质 | 棉 T、牛仔、针织、印花裙、真实照片衣物总体贴合自然，牛仔纹理与针织纹理较好；存在版型/裙长/印花位置变化 | 无数据 |
| 视图稳定性 | **不稳定**：25 次计划调用（Phase A 1 + E1–E5 24）中 **7 次**输出改变视角（Phase A 正面→背面；E1/E2/E3/E4 各 1 次正面/侧面→背面；E5_repeat3 正面→背面）；5 次重试中 3 次恢复目标视角，1 次仍为背面，1 次恢复正面但引入原图没有的黑色皮鞋；30 次总调用共 8 次视角错误 | 无数据 |
| 最终推荐（仅基于真实结果） | **可进入人工确认候选**：视觉质量足以做产品原型评估，但身材保真、视图稳定性和衣物细节保真需要用户复核 | **本轮无法评估，不参与排序**；需补充可用的免费额度或确认付费策略后再测 |

**必须如实说明**：可灵本轮一张图片都没有生成，因此本报告不包含可灵生成结果，也不做“阿里云优于可灵”的结论；两平台公平对照目前只完成了阿里云一侧。本报告不给任何模型宣称“胸腰臀尺寸完全准确”或“可以做真实尺码预测”——第 10.6 节只做了二维视觉轮廓观察，不等同于物理尺寸验证。

### 10.2 两个平台的实际接口配置（不含密钥）

#### 10.2.1 阿里云 Aidge AiTryOn

| 项 | 核实结果（2026-12-21 官方文档 + 实测） |
|---|---|
| 产品 / 接口版本 | 电商经营助手 Aidge，OpenAPI 版本 `2026-04-28`，操作 `AiTryOn`（不是已计划下线的旧版 `VirtualTryOn`） |
| Endpoint | 中国站 `https://aidge.cn-beijing.aliyuncs.com/`（region `cn-beijing`）；国际站 `https://aidge.ap-southeast-1.aliyuncs.com/`（region `ap-southeast-1`）。本轮使用中国站 |
| 调用方式 | HTTP POST，RPC 风格，参数放在 URL query；`Action=AiTryOn&Version=2026-04-28&Format=json&Timestamp=<UTC ISO8601>&SignatureNonce=<uuid>` + 业务参数 |
| 认证 | 环境变量 `ALIBABA_ACCESS_KEY_ID`、`ALIBABA_ACCESS_KEY_SECRET`。官方文档写明 RAM AccessKey AK/SK + SDK 签名；但现有 `ALIBABA_ACCESS_KEY_ID` 是 `SC` 前缀的 RAM API Key / ServiceCredential，官方 Python SDK 的 AK/SK 签名实测返回 `404 InvalidAccessKeyId.NotFound`。实测网关接受 `Authorization: Bearer <ALIBABA_ACCESS_KEY_SECRET>`，并在请求头附加 `x-iop-trial: true` 使用试用额度；鉴权探针（空参数）返回业务参数错误而非 401/403，随后 30 次真实生成均成功 |
| 请求参数 | `ModelImageUrl`（模特图）、`ClothImageUrl`（商品图 URL 列表，逗号分隔；单件最多 2 张同商品视图图，多件最多 2 张图且最多 6 件）、`ClothType`（`tops` / `bottoms` / `dresses` 等）、`Mode`（`lite` / `plus`）、`Resolution`（同步仅 `1K`）、`TryonType`（`singletryon` / `multitryon`）、`Quality`（`high`）、`Ratio`（可选）、`ModelTemplateUrl` / `PoseTemplateUrl`（换模特/换姿势时用，本轮未用） |
| 图片要求 | 必须是公网可达 HTTP/HTTPS URL；JPG/JPEG/PNG/BMP/WEBP；宽高均在 256–2049 px；单张 ≤ 10 MB；lite 建议输入 1K 附近、总像素 ≤ 230 万 |
| 输出格式 | 同步响应直接返回 `Data.ImageUrl`（带签名的临时 OSS URL）+ `Data.ImageWidth` / `ImageHeight` + `Data.UsageMap.ProcessedImageCount` / `Resolution`；本轮全部 832×1248 PNG |
| 异步任务 | 文档另列异步接口仅支持单件试穿，使用 `QueryAsyncTaskResult` 轮询；本轮 30 次均为同步接口，约 12–22 s 返回，实际可用。文档同时存在“仅支持异步调用”与“同步接口支持 1K”的矛盾说明，以实测同步结果为准 |
| 免费额度适用范围 | 官方「免费额度与欠费」页：虚拟试穿 **30 张**，首次开通 SKU 发放，自开通起 90 天内有效；本账号已开通并有 30 张免费额度（本轮全部用完） |
| 计费规则 | 官方计费页：1K ¥0.4/张（同步+异步），2K ¥0.5/张（仅异步）；仅成功调用计费；免费额度用尽后默认按量后付费，除非控制台开启「用完即停」。本轮全程带 `x-iop-trial: true`，未调用任何付费接口；**用完 30 张后不要再调用阿里云接口**，请先在控制台核实「用完即停」和余额状态 |

#### 10.2.2 可灵 Kling Virtual Try-on

| 项 | 核实结果（2026-12-21 官方文档 + 实测） |
|---|---|
| 接口路径 | 创建：`POST /solutions/virtual_try_on`；查询：`GET /solutions?task_ids=<task_id>`（或 `external_task_ids`）；批量查询：`POST /solutions` |
| Endpoint | 官方认证文档注明域名由 `https://api.klingai.com` 改为 **`https://api-singapore.klingai.com`**（适用于中国境外服务器）；本轮按新域名调用，读接口在旧域名也返回相同 `code=0` |
| 认证 | 使用新版 API Key：请求头 `Authorization: Bearer <KLING_API_KEY>`，`Content-Type: application/json`；未使用旧版 AK/SK + JWT 方式 |
| 请求体 | `contents` 必须恰好包含 1 个 `type=product_image` 和 1 个 `type=person_image`，各带公网图片 `url`；`settings` 可选 `keep_face` / `keep_pose` / `keep_background`（默认均为 `true`）；`options` 可选 `callback_url` / `external_task_id` / `watermark.enabled`（默认 false）。**单次请求只支持 1 张商品图 + 1 张人物图**，没有阿里云 `multitryon` 式的单次多件搭配参数 |
| 图片要求 | JPG/JPEG/PNG/WebP；最长边 ≤ 2048 px，最短边 > 300 px，单张 ≤ 10 MB；人物图建议单人、正面或 3/4 视角、目标区域完整可见；商品图支持上身图、模特图、平铺图、白底/干净背景图 |
| 异步与输出 | 创建响应 `code=0` 时返回 `data.task_id`；查询返回 `data[].status`（`submitted`/`processing`/`succeed`/`failed`）、`data[].outputs[].url`（结果图，30 天后清理）、`data[].billing[]`（`charge_type=unit/cash`、`cash_type=balance/test_balance/reward_balance` 等） |
| 账号额度读接口 | `GET /account/costs?start_time=<ms>&end_time=<ms>`（官方说明免费读、查询资源包列表与余量）；`POST /account/billing/balance`、`POST /account/billing/package` 查询扣费明细。本轮只读查询返回空资源包列表/空扣费明细 |
| 免费额度范围 | 所查官方文档只给出按量/资源包计费说明（Virtual Try-On 1K **32 Units / $0.112 每张**），未见明确的“免费 API 额度”文档说明；账号实际查询无可用资源包，创建任务返回 `code=1102 Account balance not enough`，**无法确认存在可用免费额度，按预算 0 元不重试、不充值** |
| 本轮实际结果 | 仅执行 1 次 Phase A 创建请求：HTTP 429，`code=1102`，`message=Account balance not enough`，`request_id=8e1efb49-dcdb-4188-907b-80e3eff96941`，无 `task_id`；其余 E1–E5 均未向可灵提交，避免产生任何费用 |

### 10.3 Phase A：API 连通性测试

使用现有合法公开测试资产：人物图 `https://ai-wardrobe.app.medscu.cn/tryon-report/img/v9/body_base_front.webp`（v9 默认 slim 正面），服装图 `https://ai-wardrobe.app.medscu.cn/tryon-test/jeans.jpg`（Wikimedia Commons 公共领域牛仔裤测试图，见 `project/frontend/public/tryon-test/ATTRIBUTION.md`）。

| 平台 | 请求 | HTTP 状态 | 任务 ID / 请求 ID | 耗时 | 额度消耗 | 结果 |
|---|---|---:|---|---:|---|---|
| 阿里云 | AiTryOn 同步，`Mode=lite`、`Resolution=1K`、`ClothType=bottoms`、`TryonType=singletryon`、`x-iop-trial: true` | 200 | `RequestId=01A29855-6F4C-5BC7-AF07-E66473D68F1A` | 14.55 s | `ProcessedImageCount=1, Resolution=1K` | ✅ `Success=true`，`Data.ImageUrl` 返回 1 张 832×1248 PNG，已下载保存 |
| 可灵 | `POST /solutions/virtual_try_on`，`contents=[product_image(jeans), person_image(slim)]`，`settings` 默认全 true，`watermark.enabled=false`，`external_task_id=aiw-v11-phaseA-1797852250` | 429 | `request_id=8e1efb49-dcdb-4188-907b-80e3eff96941`；无 task_id | 0.84 s | 0（未创建任务） | ❌ `code=1102 Account balance not enough` |

**Phase A 阿里云输出（真实 API 返回，含输入人物与服装）：**

![Phase A Aliyun compare](img/cloud/phase_a_compare.webp)

> **重要**：Phase A 输入是正面人物，阿里云返回的结果却是**背面**（只能看到后脑勺、白色 T 恤背面和牛仔裤背面），说明视角翻转在第一次调用就出现。因此 Phase A 只能证明接口连通、能出图、牛仔裤换装贴合自然；它同时是一个视角稳定性失败案例（见 10.7）。该图也作为 30 张额度中的第 1 张记录在台账。

### 10.4 Phase B：统一实验数据

#### 10.4.1 三种基础模特（使用已验证的 Anny + Rocketbox 资产）

三种模特均由 v9 已验证资产直接选用（相同 Rocketbox `rb01` 头、相同长发/马尾贴图、相同自然站姿、相同三点灯光与浅灰摄影棚背景、相同 480×720 相机参数）；基础人物本身都完整穿着白色短袖 T 恤 + 蓝色牛仔裤，避免裸露并便于观察换装后的轮廓。三围和身高为 clad-body 在对应 Anny 参数上的实测值（`mass_kg` 为体积/密度估算；身高用 clad-body 口径约 165.4 cm，与旧报告网格高度 168.6 cm 口径不同，约差 3 cm，已在报告中保留两套口径差异而不混用）：

| 模特代号 | 使用 v9 资产 | 身高 (cm) | 估算体重 (kg) | BMI | 胸围 (cm) | 腰围 (cm) | 臀围 (cm) | 肩宽 (cm) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `slim`（偏瘦基准） | `base` | 165.4 | 59.8 | 20.0 | 88.1 | 76.5 | 88.2 | 38.8 |
| `pear`（梨型） | `pear` | 165.4 | 61.0 | 20.2 | 84.2 | 71.9 | 102.4 | 38.8 |
| `full`（丰满） | `apple` | 165.4 | 65.2 | 22.1 | 96.1 | 85.7 | 94.8 | 38.8 |

E2 独立变化使用同一基准人体的 v9 资产（固定脸、姿态、灯光、相机、背景、服装）：

| 变体 | v9 资产 | 身高 (cm) | 估算体重 (kg) | BMI | 胸围 (cm) | 腰围 (cm) | 臀围 (cm) |
|---|---|---:|---:|---:|---:|---:|---:|
| 基准 `slim` | `base` | 165.4 | 59.8 | 20.0 | 88.1 | 76.5 | 88.2 |
| 胸围 +0.6 | `bust_up` | 165.4 | 63.0 | 21.0 | 98.6 | 76.5 | 88.2 |
| 腰围 +0.6 | `waist_up` | 165.4 | 60.9 | 20.6 | 88.3 | 82.5 | 88.2 |
| 臀围 +0.6 | `hip_up` | 165.4 | 62.1 | 20.7 | 88.1 | 76.7 | 99.6 |

**原始人物图片（真实离线渲染资产，非本轮 API 生成）：**

![input person slim front](img/cloud/input_person_slim_front.webp)
![input person pear front](img/cloud/input_person_pear_front.webp)
![input person full front](img/cloud/input_person_full_front.webp)
![input person bust up](img/cloud/input_person_bust_up_front.webp)
![input person waist up](img/cloud/input_person_waist_up_front.webp)
![input person hip up](img/cloud/input_person_hip_up_front.webp)
![input person side](img/cloud/input_person_slim_side.webp)
![input person back](img/cloud/input_person_slim_back.webp)

#### 10.4.2 三类服装（及 E4 真实/场景服装）

均使用仓库已有合法实验资产（来源与许可见 `project/frontend/public/tryon-test/ATTRIBUTION.md`，均为 Wikimedia Commons 测试图；不是本轮新下载，也不是真实用户隐私照片）：

| 类别 | 本轮使用的文件 | 说明 | ClothType |
|---|---|---|---|
| 白色紧身 T 恤（替代：白色印花短袖） | `tee-drop.jpg`（960×960，白色短袖 T 恤，胸前/袖口有灰色印花） | 仓库现有测试资产中白色 T 恤；并非纯白无印花紧身款，印花位置可能影响对照判断，如实标注 | `tops` |
| 蓝色牛仔裤 | `jeans.jpg`（435×650，平铺在浅色地毯上的蓝色牛仔裤） | 非白底真实平铺照片 | `bottoms` |
| 连衣裙 | `dress-floral.jpg`（960×960，白底彩色印花无袖连衣裙） | 白底商品图风格 | `dresses` |
| E4 真实照片连衣裙 | `dress.jpg`（960×1280，红背景模特身上的黑色亮片吊带长裙） | 真实场景照片（含背景、首饰） | `dresses` |
| E4 针织衫 | `sweater.jpg`（696×506，木地板上折叠的灰色针织衫） | 真实衣橱折叠照，非白底 | `tops` |
| E4 街拍长裤 | `trousers.jpg`（960×1192，街头模特穿卡其色长裤的低角度街拍） | 复杂背景与穿着状态实拍 | `bottoms` |
| E4 卡其长裤平铺 | `pants-khaki.jpg`（800×1200，白底卡其色工装阔腿裤平铺） | 平铺商品图 | `bottoms` |
| E4 多件搭配 | `tee-drop.jpg` + `pants-khaki.jpg` | 阿里云 `TryonType=multitryon` 一次请求传 2 张商品图 | 不指定 `ClothType`（自动识别） |

**原始服装图片：**

![input garment tee](img/cloud/input_garment_tee.webp)
![input garment jeans](img/cloud/input_garment_jeans.webp)
![input garment dress](img/cloud/input_garment_dress.webp)
![input garment real dress](img/cloud/input_garment_real_dress.webp)
![input garment sweater](img/cloud/input_garment_sweater.webp)
![input garment trousers](img/cloud/input_garment_trousers.webp)
![input garment khaki](img/cloud/input_garment_khaki.webp)
![input garment multi 1](img/cloud/input_garment_multi_tee_khaki.webp)
![input garment multi 2](img/cloud/input_garment_multi_tee_khaki_1.webp)

### 10.5 Phase C：两个平台公平对照（阿里云有结果，可灵无结果）

> 以下所有输出图均来自阿里云 `AiTryOn` 真实 API 调用并已下载到 `out/aliyun/`；每个 `*_compare.webp` 从左到右为「输入人物 → 输入服装（多件时并列）→ 阿里云输出」。**可灵在所有组均无生成结果（Phase A 即被 1102 拒绝，未提交后续任务），本报告不伪造其图片。**

#### E1：三种身材 × 三种服装（9 张）

**总览（3 行 = slim / pear / full；3 列 = tee / jeans / dress）：**

![E1 overview](img/cloud/e1_overview.webp)

逐组「人物 + 服装 + 输出」对照：

![E1 slim tee](img/cloud/e1_slim_tee_compare.webp)
![E1 slim jeans](img/cloud/e1_slim_jeans_compare.webp)
![E1 slim dress](img/cloud/e1_slim_dress_compare.webp)
![E1 pear tee](img/cloud/e1_pear_tee_compare.webp)
![E1 pear jeans](img/cloud/e1_pear_jeans_compare.webp)
![E1 pear dress](img/cloud/e1_pear_dress_compare.webp)
![E1 full tee](img/cloud/e1_full_tee_compare.webp)
![E1 full jeans](img/cloud/e1_full_jeans_compare.webp)
![E1 full dress](img/cloud/e1_full_dress_compare.webp)

**逐项观察（只看真实输出）：**

| 组合 | 输出 ID | 耗时 | 观察 |
|---|---|---:|---|
| slim + tee | `E1_slim_tee` | 15.26 s | 脸/发型保留；白色印花 T 恤贴合、有自然褶皱；身体较纤细，腰臀轮廓与 slim 基准接近 |
| slim + jeans | `E1_slim_jeans` | 13.40 s | 输出为正面，牛仔裤腰头/门襟/水洗纹理自然；人物体型偏瘦，未见悬浮/破洞 |
| slim + dress | `E1_slim_dress` | 14.06 s | 输出为长款及踝印花连衣裙，印花颜色保留；与输入白底商品图相比裙长被拉长、裙摆更宽大 |
| pear + tee | `E1_pear_tee` | 20.34 s | 脸保留；上衣贴合，身体较基准略丰满但梨型“臀宽”在 T 恤下不够明显，视觉体型比输入 pear 更接近平均 |
| pear + jeans | `E1_pear_jeans`（首次 21.84 s；重试 `_retry1` 13.92 s） | 21.84 / 13.92 s | **视角错误**：输入为正面，首次与重试输出均为背面；重试未纠正，报告主图保留首次背面结果，详见 10.7 失败案例 |
| pear + dress | `E1_pear_dress` | 12.34 s | 印花与配色保留，长裙贴合；与 slim 同款输入相比裙长/裙围不同，说明模型会随身体重绘版型 |
| full + tee | `E1_full_tee` | 21.15 s | 脸保留；但输入 apple 的较丰满腰腹在输出中被明显收窄，整体接近 slim/pear 的标准模特身材，**身材保真弱** |
| full + jeans | selected `E1_full_jeans_retry1`（首次 14.28 s 为背面；重试 12.76 s） | 14.28 / 12.76 s | 重试恢复正面；牛仔裤纹理自然，臀围视觉上略宽于 slim 但仍被平均化；首次背面结果见失败案例 |
| full + dress | `E1_full_dress` | 13.77 s | 输入印花裙在 full 输出中变成及膝短裙（slim/pear 输出为及踝长裙），**版型/裙长被改变**；颜色保留 |

#### E2：固定其他参数，分别改变胸围 / 腰围 / 臀围（与基准对照，4 张）

![E2 overview](img/cloud/e2_overview.webp)

![E2 slim tee](img/cloud/e2_slim_tee_compare.webp)
![E2 bust up tee](img/cloud/e2_bust_up_tee_compare.webp)
![E2 waist up tee](img/cloud/e2_waist_up_tee_compare.webp)
![E2 hip up tee](img/cloud/e2_hip_up_tee_compare.webp)

| 变体 | 选用输出 | 耗时 | 观察 |
|---|---|---:|---|
| 基准 slim | `E2_slim_tee` | 13.65 s | 正面；胸腰臀轮廓偏纤细 |
| 胸围 +0.6 | `E2_bust_up_tee_retry1`（首次 21.34 s 变背面；重试 12.42 s） | 21.34 / 12.42 s | 重试恢复正面；胸部视觉上仅有轻微起伏，与输入 98.6 cm 胸围相比差异被明显压缩，不能确认胸围参数被保留 |
| 腰围 +0.6 | `E2_waist_up_tee` | 13.78 s | 正面；腰腹略显宽松/略宽，但与基准的差异较小，无法稳定区分 |
| 臀围 +0.6 | `E2_hip_up_tee` | 12.71 s | 正面；臀腿略宽，但整体仍接近同一标准身材；视觉差异小于输入参数差异 |

#### E3：同一人物、同一服装的正面 / 侧面 / 背面（3 张）

![E3 overview](img/cloud/e3_overview.webp)

![E3 front tee](img/cloud/e3_front_tee_compare.webp)
![E3 side tee](img/cloud/e3_side_tee_compare.webp)
![E3 back tee](img/cloud/e3_back_tee_compare.webp)

| 视角 | 选用输出 | 耗时 | 观察 |
|---|---|---:|---|
| 正面 | `E3_front_tee` | 21.83 s | 正面，脸/服装正面印花正常，贴合自然 |
| 侧面 | `E3_side_tee_retry1`（首次 13.20 s 变背面；重试 12.99 s） | 13.20 / 12.99 s | 重试恢复侧面；侧面轮廓与 T 恤贴合并无悬浮，但脸部与姿势有轻微重绘；首次输出为背面，见失败案例 |
| 背面 | `E3_back_tee` | 12.87 s | 背面，马尾/后颈正常；正面 T 恤印花被复制到后背上（输入商品图只有正面/袖口印花），属于**衣物图案保真问题** |

#### E4：真实衣橱照片及多件服装搭配（5 张）

![E4 overview](img/cloud/e4_overview.webp)

![E4 real dress](img/cloud/e4_real_dress_compare.webp)
![E4 sweater](img/cloud/e4_sweater_compare.webp)
![E4 trousers](img/cloud/e4_trousers_compare.webp)
![E4 khaki](img/cloud/e4_khaki_compare.webp)
![E4 multi tee khaki](img/cloud/e4_multi_tee_khaki_compare.webp)

| 用例 | 选用输出 | 耗时 | 观察 |
|---|---|---:|---|
| 真实照片黑色亮片吊带裙 (`dress.jpg`) | `E4_real_dress` | 17.26 s | 复杂红背景/首饰图仍能提取出黑色亮片长裙并贴合身体；吊带、亮片纹理保留较好，背景被替换为干净摄影棚，未见异常裸露/穿模 |
| 折叠灰色针织衫 (`sweater.jpg`) | `E4_sweater` | 13.10 s | 折叠衣物的针织纹理/领口被还原，宽松长袖贴合自然；裤子自动变成更紧、更干净的蓝色牛仔裤（输入人物原有牛仔裤纹理被改变） |
| 街拍卡其长裤 (`trousers.jpg`) | `E4_trousers`（首次 12.74 s，背面）；重试 `_retry1` 20.87 s，正面 | 12.74 / 20.87 s | **失败/不稳定**：首次输出正面输入却变成背面；重试恢复正面但凭空生成黑色皮鞋（原输入人物赤脚），裤型/裤腰细节也被重绘。该用例不满足“不得改变衣物版型/凭空添加物品”的要求 |
| 卡其工装阔腿裤平铺 (`pants-khaki.jpg`) | `E4_khaki` | 14.23 s | 卡其色、腰带袢、褶、侧袋等细节保留较好，高腰阔腿版型贴合自然；未见明显悬浮 |
| 多件搭配：白色印花 T 恤 + 卡其阔腿裤 | `E4_multi_tee_khaki`（`TryonType=multitryon`，两张商品图） | 18.64 s | 单次请求成功同时换上 T 恤和卡其裤，整体自然；袖子印花位置/大小略有变化。验证了阿里云同步多件搭配接口可用（文档称标准版最多 2 张商品图、最多 6 件，本轮实际用 2 张图 2 件服装） |

#### E5：相同输入重复生成，检查稳定性（3 张）

![E5 compare](img/cloud/e5_compare.webp)

输入均为 `slim_front` + `tee-drop.jpg`，与 E1/E2/E3 正面使用完全相同的公共 URL。

| 重复 | 输出 ID | 耗时 | 输出视角 | 与 repeat1 的平均绝对像素差（RGB，/255） |
|---|---|---:|---|---|
| 第 1 次 | `E5_repeat1` | 13.10 s | 正面 | — |
| 第 2 次 | `E5_repeat2` | 12.73 s | 正面 | 5.34 / 4.32 / 3.93 |
| 第 3 次 | `E5_repeat3` | 15.31 s | **背面（视角改变）** | 5.37 / 5.07 / 5.04 |

- 3 次重复中 2 次正面、1 次背面，**相同输入并不能保证相同视角**；即便同为正面（repeat1 vs repeat2），脸型、T 恤褶皱、身体轮廓仍有可见差异（平均绝对像素差约 4–5/255）。
- 同一输入 `slim_front` + `tee-drop.jpg` 在 E1/E2/E3/E5 共生成 6 次（`E1_slim_tee`、`E2_slim_tee`、`E3_front_tee`、`E5_repeat1–3`），输出之间的平均绝对像素差约 2.5–10.6/255，说明结果存在明显的随机重绘，不是确定性输出。

### 10.6 核心验收指标对照（仅阿里云有图；可灵无图不评分）

| 验收指标 | 阿里云实测观察 | 证据/说明 |
|---|---|---|
| 人脸是否保持一致 | ⚠️ Phase A 输出为背面，无法判断；其余正面输出基本保留（同一张 Rocketbox rb01 脸、金发、马尾/发髻大致一致）；但眼睛颜色从输入偏琥珀色变成偏灰，皮肤更光滑、脸型略有美化，不同调用之间发髻/马尾和表情会有小变化 | 见所有对比图；E5 三次正/背面输出；Phase A 为背面 |
| 胸腰臀变化是否被保留 | ❌ 弱。输入 slim/pear/full 的围度差在输出中被压缩，full 腰腹被收窄，E2 的胸/腰/臀 +0.6 变化在视觉上很难稳定区分 | E1 九图、E2 四图；第 10.5 节逐项说明 |
| 是否擅自将不同人物改成统一标准身材 | ⚠️ 有明显向统一标准身材靠拢的趋势，尤其在 full/apple 与 E2 的三个变体上；脸保持同一人但身体轮廓部分被平均化 | E1_full_tee、E2 四图；不排除模型内部先验导致 |
| 衣服是否真正贴合 | ✅ 多数成功输出贴合自然，尤其是 T 恤、牛仔裤、针织衫、连衣裙、真实黑裙；衣领、袖口、裤腰无悬浮 | E1_slim_tee/jeans、E4_real_dress/sweater/khaki/multi |
| 是否存在悬浮、破洞、异常裸露或穿模 | ✅ 成功输出未见明显悬浮/破洞/异常裸露/穿模；但 E4_trousers_retry1 凭空生成黑色皮鞋，属于衣物配件幻觉 | 见 10.7 失败案例 |
| 衣服颜色、图案、版型是否被改变 | ❌ 有改变：同款印花连衣裙在 slim/pear 输出为及踝长裙、full 输出为及膝短裙；背面 T 恤被复制正面印花；牛仔裤腰头/版型与输入平铺图不完全一致；卡其裤细节保留较好；毛衣纹理保留较好 | E1_slim_dress / E1_full_dress、E3_back_tee、E4_trousers_retry1 |
| 棉布和牛仔材质是否自然 | ✅ 棉质 T 恤有自然褶皱与哑光；牛仔斜纹/车线/水洗纹理自然；针织衫有针织纹理；黑色亮片裙有亮片质感 | E1/E4 全分辨率输出 |
| 是否支持真实衣橱照片 | ✅ 支持非白底、复杂背景、折叠/平铺/穿着照片；但输入街拍长裤时重试产生原图不存在的鞋 | E4 五图 |
| 正面、侧面、背面是否一致 | ⚠️ 单次视图匹配时，同一人物/服装的正面、侧面、背面观感基本一致；但模型会随机翻转视角（25 次计划调用 7 次视角错误，含 Phase A；30 次总调用 8 次错误），需要多次生成/人工挑选 | E3 三图、E5、Phase A、10.7 |
| 单张生成耗时及费用 | 阿里云同步 1K：12.34–21.84 s，均值 15.35 s（中位数 13.85 s）；免费额度内 0 元，30/30 用完；刊例价 1K ¥0.4/张 | 台账见 10.7；可灵无成功耗时，刊例价 32 Units/$0.112 每张 1K |

#### 视觉身材保真 vs 真实物理尺寸保真（必须分开看）

- 本报告只做了**二维图像视觉轮廓对照**：例如对输出图计算高归一化的肩/胸/腰/臀/大腿水平轮廓宽度（`out/silhouette_measurements.json`），该测量受衣服宽松度、手臂姿势、背景分割阈值影响，误差很大，**不是人体测量**。
- 输入参数是 Anny 参数化模型 + clad-body 的**模型内测量值**（且体重为体积估算）；输出是扩散模型生成的 RGB 图片，没有三维几何和标尺。
- 因此**不能**凭这些二维输出宣称“胸腰臀尺寸完全准确”，更**不能**据此做真实尺码预测；只能说“视觉上是否保留体型差异”。本轮观察是：视觉保真中等偏弱，存在向标准身材回归。
- 同样，E1 的“三种身材”来自 v9 已验证资产（`base`/`pear`/`apple`），并非本轮重新生成人体；`full` 使用 apple 资产作为“丰满”代表，其 BMI 22.1 属于正常范围上限而非夸张肥胖，报告如实使用。

### 10.7 失败案例、异常与重试（含 5 张预留额度）

本轮阿里云计划 25 张（Phase A 1 + E1–E5 24），实际使用 **30 张**：24 张 E1–E5 全部执行成功，但其中 6 张出现视角翻转（含 Phase A 共 7 张），对其中的 5 张使用了预留的 5 张重试额度；最终 **30/30 用完，剩余免费额度 0**。

| 用例 | 首次问题 | 是否重试 | 重试结果 | 是否计入结果 |
|---|---|---|---|---|
| `Phase A` | 输入正面，首次输出变成背面 | 未重试（保持每个平台 Phase A 最多 1 次真实生图） | — | 作为连通性结果保留，同时标注视角异常 |
| `E2_bust_up_tee` | 输入正面，首次输出变成背面 | 1 次（12.42 s） | ✅ 恢复正面，输出正常 | 主报告采用 `_retry1` |
| `E3_side_tee` | 输入右侧面，首次输出变成背面 | 1 次（12.99 s） | ✅ 恢复侧面，输出正常 | 主报告采用 `_retry1` |
| `E1_full_jeans` | 输入正面，首次输出变成背面 | 1 次（12.76 s） | ✅ 恢复正面，输出正常 | 主报告采用 `_retry1` |
| `E1_pear_jeans` | 输入正面，首次输出变成背面 | 1 次（13.92 s） | ❌ 重试仍然背面，未纠正 | 主报告保留首次背面结果并标注失败 |
| `E4_trousers` | 输入正面，首次输出变成背面 | 1 次（20.87 s） | ⚠️ 恢复正面，但凭空生成黑色皮鞋、裤型细节改变 | 主报告保留首次结果，并展示重试失败证据 |
| `E5_repeat3` | 与 repeat1/2 相同输入，第 3 次输出变成背面 | 未重试（额度已用尽 30/30） | — | 作为 E5 不稳定证据保留 |

**失败记录补充**：Phase A 背面输出见 10.3 `phase_a_compare.webp`；E1_pear_jeans 首次与重试均为背面；E4_trousers 重试正面但凭空生成黑色皮鞋。

**失败/异常图片（真实 API 输出，仅用于记录问题，不当作成功结果）：**

![failed E2 bust first](img/cloud/failed_e2_bust_up_first_attempt.webp)
![failed E3 side first](img/cloud/failed_e3_side_first_attempt.webp)
![failed E1 full jeans first](img/cloud/failed_e1_full_jeans_first_attempt.webp)
![failed E1 pear jeans first](img/cloud/failed_e1_pear_jeans_first_attempt.webp)
![failed E1 pear jeans retry still back](img/cloud/failed_e1_pear_jeans_retry1_still_back.webp)
![failed E4 trousers first](img/cloud/failed_e4_trousers_first_attempt.webp)
![failed E4 trousers retry shoes](img/cloud/failed_e4_trousers_retry1_invented_shoes.webp)
![failed E5 repeat3 view flip](img/cloud/failed_e5_repeat3_view_flip.webp)

其它异常/限制：
- **可灵 Phase A 失败**：HTTP 429 / `code=1102 Account balance not enough`；未创建任务，无输出图，未扣费。按“付费预算 0、不得自动充值”的要求停止，不重试。
- **阿里云免费额度已用尽**：30 张全部消耗（每次响应 `ProcessedImageCount=1`）。官方说明用完默认会转按量付费（除非控制台开启「用完即停」）；本轮调用均带 `x-iop-trial: true` 且未购买付费包，**后续任何重试前请先在 Aidge 控制台检查额度与「用完即停」开关**。
- **图片 URL 临时性**：阿里云返回的 `ImageUrl` 是带签名的 OSS 临时链接（`Expires` 参数），可灵输出图也会 30 天清理；本报告所有结果已在本轮立即下载保存为本地 PNG/WebP，未把临时 URL 当长期资源。
- **可灵多件限制**：可灵文档的创建请求要求 `contents` 恰好 1 张 `product_image` + 1 张 `person_image`，不支持阿里云 `multitryon` 同等的单次多件服装搭配；即使有额度，E4_multi 也需拆成多次或换接口，不能直接与阿里云单次结果等同比较。
- **真实衣橱照片范围**：本轮 E4 使用的是仓库已有的公开 Wikimedia Commons 测试图（含复杂背景/平铺/街拍/折叠图），不是用户私密照片；真实用户隐私照片未上传任何外部服务。

### 10.8 调用额度台账（防重复扣费）

台账文件：工作区 `out/call_ledger.jsonl`（每次提交与结果都记录时间、平台、实验 ID、HTTP 状态、耗时、`UsageMap`；不记录密钥），脱敏副本与原始结果 JSON 随报告保存在 `reports/tryon-direction/cloud-data/`（`call_ledger.jsonl`、`results.jsonl`、`phase_a_aliyun.json`、`phase_a_kling.json`、`silhouette_measurements.json`）。汇总：

| 平台 | 阶段 | 提交次数 | 成功生成 | 失败/无图 | 免费额度消耗 | 备注 |
|---|---|---:|---:|---:|---|---|
| 阿里云 | Phase A | 1 | 1 | 0 | 1 张 | `RequestId=01A29855-6F4C-5BC7-AF07-E66473D68F1A` |
| 阿里云 | E1 | 9（+1 重试） | 9 | 0 | 9 张 | 其中 `E1_full_jeans` 重试选用；`E1_pear_jeans` 重试不采用 |
| 阿里云 | E2 | 4（+1 重试） | 4 | 0 | 4 张 | `E2_bust_up_tee` 重试后采用 |
| 阿里云 | E3 | 3（+1 重试） | 3 | 0 | 3 张 | `E3_side_tee` 重试后采用 |
| 阿里云 | E4 | 5（+1 重试） | 5 | 0 | 5 张 | `E4_trousers` 重试有鞋幻觉，不采用 |
| 阿里云 | E5 | 3 | 3 | 0 | 3 张 | `E5_repeat3` 视角翻转，未重试 |
| **阿里云合计** | — | **30**（含 5 重试） | **30** | 0 | **30/30，剩余 0** | 全部 `Mode=lite, Resolution=1K, Quality=high, x-iop-trial=true`；总耗时 460.44 s |
| 可灵 | Phase A | 1（创建） | 0 | 1（429/1102） | 0 | 未产生 task_id；未提交 E1–E5；只读查询 `/account/costs`、`/account/billing/balance`、`/account/billing/package` 均返回空/无资源包 |
| **可灵合计** | — | **1** | **0** | **1** | **0** | 按 0 元预算停止 |

> 说明：阿里云 24 张 E1–E5 计划调用全部成功，但其中 6 张计划结果出现视角翻转，加上 Phase A 1 张共 7 张；5 张预留额度全部用于修复视角/异常（3 张修复为正确视角，1 张仍背面，1 张正面但出现鞋幻觉）。实际为对照挑选后采用的结果与首次失败记录均保留在报告和 `out/aliyun/results.jsonl`，无删除原始失败输出。

### 10.9 最终模型推荐（待用户看图确认后再进入产品集成）

1. **阿里云 Aidge AiTryOn（唯一有真实结果的平台）**：可以作为“云端 AI 虚拟试穿”的候选原型继续评估。优点是换装贴合与材质观感明显好于上一轮离线 Blender 方案，真实照片（黑色亮片裙、折叠针织衫、卡其裤）和单次多件搭配都跑通；缺点是**身材差异保留弱、输出视角会随机翻转（Phase A 首次调用即翻成背面，30 次调用共 8 次）、衣物版型/印花/配件存在幻觉**，且 30 张免费额度已用完。
2. **可灵 Kling Virtual Try-on**：接口文档与认证方式已核实、读接口可通，但当前账号创建任务返回 `1102 Account balance not enough`，本轮 0 张图，**无法与阿里云做公平视觉对照**；不在本轮推荐排序中。若后续要测，需先确认可用的免费额度/测试额度或由用户另行决定是否使用付费额度（本轮不做）。
3. **集成前置条件（按用户要求）**：
   - 由用户查看本报告真实图片并确认选择哪个模型后，再开始正式产品集成；
   - 目前仅完成独立实验脚本（`research/v11-cloud-tryon/scripts/`），**未修改正式网站后端业务逻辑、未接入用户功能、未恢复旧版实时三维试穿、`TRYON_ENABLED` 仍为 `false`**；
   - 不做真实尺码预测宣传；如进入产品，需要把“视觉轮廓保真”和“实际尺寸”分开表述，并保留用户确认环节。

## 11. PiAPI Kling 虚拟试穿接口失败记录归档（2026-12-22）

本节只归档 PiAPI 平台上的 Kling `ai_try_on` 第三方接入渠道两次真实请求的失败记录。两次任务均未生成任何图片，不评价 Kling 的视觉能力。PiAPI 是 Kling 模型的第三方接入渠道，不能假定其与可灵官方当前接口使用完全相同的模型版本。按决定已暂停，不再第三次重试。

- 输入：复用上一轮阿里云 Phase A 的相同人物与服装；Phase A.2 转换为标准 RGB baseline JPEG 并发布到 `https://ai-wardrobe.app.medscu.cn/tryon-test/piapi/phase_a2_person.jpg` / `phase_a2_jeans.jpg`（部署 v26，提交 `d928f68`，HTTP 200 image/jpeg，无重定向/Cookie，SHA256 与本地一致）。
- 官方输入方式：`ai_try_on` 只接受公网 URL；官方 File Upload API 对 hobbyist 账户返回 HTTP 403「your plan not allowed to upload」；控制台上传接口用 API Key 返回 401。未升级会员、未购买订阅、未自动充值。
- Phase A（2026-12-21）：任务 `f98c1383-5780-42a6-a4f8-e3d3ab0797f4`，创建 HTTP 200，77 次轮询，总耗时 503.84 s，最终 `failed`，`reason_code=kling_upload_failed`，`error.code=10000 Internal error.`，无图。调用前 $5.50 / available_credits 3780 / used_credits 0；调用后 $5.50 / available_credits 3080 / used_credits 700；`meta.usage` 为 `frozen=0, consume=0`，控制台失败任务用量 $0.00000。700 credits 内部变化原因未解释，不直接认定为扣款或已退款。
- Phase A.2（2026-12-22）：任务 `3bc45ce2-b79b-47b2-bda0-58197ddc39a2`，创建 HTTP 200，73 次轮询，总耗时 444.64 s，最终 `failed`，`reason_code=kling_submit_failed`，`error.code=10000 Internal error.`，无图。调用前后余额完全一致（$5.50、available_credits 3080、used_credits 700、point_remain 10000000），实际费用 $0.00。
- 失败记录完整脱敏归档在 `reports/tryon-direction/cloud-data/`，未删除。

## 12. 多图参考编辑模型用于虚拟试穿的可行性实验（2026-12-22）

目标：使用同一对已发布合法实验 JPEG，在 PiAPI 上测试最多 4 个支持人物图 + 服装图共同输入的多图参考编辑模型，每个模型只生成 1 张，本轮总费用上限 $0.50；不安装本地大模型，不修改正式网站业务逻辑，保持 `TRYON_ENABLED = false`，不推送 main。工作区 `~/workspace/ai-wardrobe/research/v12-piapi-tryon/`。

### 12.1 候选模型调研（官方文档 + 定价页）

| 模型/版本 | 多参考图 | 编辑 | 人物+服装 | 遮罩 | hobbyist PAYG | 官方单张价格 | 证据格式/输出 | 结论 |
|---|---|---|---|---|---|---|---|---|
| Gemini-2.5-flash-image | ✅ image_urls | ✅ | ✅ | 未文档化 | ✅ | $0.03 | 公网 URL；跟随输入比例 | 已选；调用失败无图 |
| Nano Banana 2.1 | ✅ 最多 14 张 | ✅ | ✅ | 未文档化 | ✅ | $0.03 (1K) | 公网 URL；1K/2K/4K | 已选并成功 |
| Nano Banana 2 | ✅ | ✅ | ✅ | 未文档化 | ✅ | $0.06 (1K) | 1K/2K/4K | 同系列更贵未选 |
| Nano Banana Pro | ✅ | ✅ | ✅ | 未文档化 | ✅ | $0.105 | 1K/2K/4K | 超 $0.10 未选 |
| Qwen Image Edit 2509 | ✅ image1/2/3 | ✅ | ✅ | 未文档化 | ✅ | $0.025 | 公网 URL；跟随输入 | 已选并成功 |
| Seedream 5 Lite | ✅ 最多 10 张 | ✅ | ✅ | 未文档化 | ✅ | $0.052 (2K/3K) | 无 1K | 选 Pro 1K |
| Seedream 5 Pro | ✅ 最多 10 张 (+$0.003/额外图) | ✅ | ✅ | 未文档化 | ✅ | $0.068 (1K) + $0.003 ≈ $0.071 | 公网 URL；1K/2K | 已选并成功 |
| FLUX Kontext | ❌ 单图 | ✅ | ❌ | 未见 | ❌ pricing free=false | $0.02 | 单 URL/base64 | 不满足要求未选 |
| GPT Image 2/2-preview | ✅ 最多 16 | ✅ | ✅ | ✅ | 文档称可用 | token 计费≈$0.048（估算）/ preview $0.10 固定 | multipart | 无法硬保证预算未选 |
| MiniMax Image / Z-Image | ❌ | ❌ | ❌ | ❌ | ✅ | $0.01 / $0.002 | 仅 prompt | 不支持参考图未选 |
| Kling ai_try_on | — | 专门接口 | ✅ | — | — | 文档 $0.07/张 | — | 已暂停 |

选定 4 个模型各测 1 张：gemini-2.5-flash-image、nano-banana-2.1、qwen-image-edit-2509、seedream-5-pro（预计合计 $0.156）。完整调研见 `reports/tryon-direction/cloud-data/piapi_model_research.json`。

### 12.2 统一提示词与输入

输入：人物 `https://ai-wardrobe.app.medscu.cn/tryon-test/piapi/phase_a2_person.jpg`（480×720 RGB JPEG）、服装 `https://ai-wardrobe.app.medscu.cn/tryon-test/piapi/phase_a2_jeans.jpg`（435×650 RGB JPEG）。

> Replace only the trousers worn by the woman in the first reference image with the jeans shown in the second reference image. Preserve her original face, hairstyle, body shape, body proportions, waist width, hip width, leg thickness, height proportions, pose, camera angle, and background. Keep the original upper garment unchanged. The jeans should fit naturally with realistic denim texture and folds. Do not slim the body, enlarge the body, change the viewing angle, add accessories, or alter unrelated clothing.

### 12.3 四列并排对照（原始人物 | 原始服装 | 阿里云结果 | 候选模型真实输出）

报告 HTML 中每个案例为四列并排图，并提供高清单图链接：
- 总览：`img/cloud/s12_overview.webp`
- nano-banana-2.1：`img/cloud/s12_nano-banana-2.1_compare.webp`；高清 `s12_full_nano-banana-2.1.jpg`（333,931 B）
- qwen-image-edit-2509：`img/cloud/s12_qwen-image-edit-2509_compare.webp`；高清 `s12_full_qwen-image-edit-2509.png`（588,094 B）
- seedream-5-pro：`img/cloud/s12_seedream-5-pro_compare.webp`；高清 `s12_full_seedream-5-pro.png`（1,370,872 B）
- gemini-2.5-flash-image：失败卡片 `img/cloud/s12_failed_gemini-2.5-flash-image.webp`
- 阿里云同输入对照原图：`s12_full_aliyun.png`

### 12.4 调用台账、耗时与费用

| 模型 | 任务 ID | 状态 | 创建耗时 | 总耗时 | 调用前余额 | 调用后余额 | 实际扣费 | usage (point) | 输出 |
|---|---|---|---|---:|---:|---:|---:|---:|---|---|
| gemini-2.5-flash-image | 0631e590-4af7-4cd8-8503-ba9fabd20454 | failed | 1.12 s | 2.40 s | $5.50 | $5.50 | $0.00 | frozen=0, consume=0 | 无图 |
| nano-banana-2.1 | 1fcc9f80-e430-4822-9ec8-9bd1e22adc9a | completed | 1.09 s | 92.10 s | $5.50 | $5.47 | $0.03 | consume=300000 | 848×1264 JPEG |
| qwen-image-edit-2509 | 3df92edb-41f4-46ba-a5b7-c2e420f4fb05 | completed | 7.84 s | 48.57 s | $5.47 | $5.445 | $0.025 | consume=250000 | 832×1248 PNG |
| seedream-5-pro | a81a62ea-25d0-4ba7-9ca8-278b1027b5fc | completed | 1.12 s | 41.68 s | $5.445 | $5.374 | $0.071 | consume=710000 | 1024×1024 PNG |
| **合计** | — | 3 成功 / 1 失败 | — | — | $5.50 | **$5.374** | **$0.126** | — | 3 张 |

说明：`available_credits` 全程保持 3080、`used_credits` 保持 700；Phase A.1 遗留的 700 credits 变化仍未解释且未变化。gemini-2.5-flash-image 失败时创建响应 logs 为「The `ratio` parameter is not valid. Please use a supported ratio and retry.」，任务随即 failed、`error.code=10000 Internal error.`，初始 frozen 300000 随后恢复为 0，余额未变；按每模型只允许一次、禁止重试的要求未再次调用。完整脱敏数据在 `reports/tryon-direction/cloud-data/piapi_round1_summary.json` 与 `piapi_round1_ledger.jsonl`。

### 12.5 视觉评价（仅基于 3 张真实输出与同输入阿里云结果）

| 检查项 | 阿里云 E1_slim_jeans（上一轮对照） | nano-banana-2.1 | qwen-image-edit-2509 | seedream-5-pro |
|---|---|---|---|---|
| 视角 | ✅ 正面 | ✅ 正面 | ✅ 正面 | ✅ 正面 |
| 人脸 | ⚠️ 同一张脸，肤色更平滑、眼神/表情略漂移 | ✅ 最接近输入，仅轻微柔和 | ⚠️ 眼睛更大更暗、脸更光滑，换脸感较明显 | ✅ 基本保留同一张脸与发型 |
| 上衣 | ✅ 保留但版型略改 | ✅ 基本不变 | ⚠️ 被重绘成更贴身露腰短上衣 | ✅ 保留，下摆略短 |
| 身材/腰臀腿轮廓 | ⚠️ 向平均身材靠拢 | ✅ 接近输入 slim（二维轮廓比例接近输入） | ❌ 大腿明显加粗、臀更宽、腰更细，身材被明显修改 | ✅ 保持纤细，变化很小 |
| 牛仔裤贴合/版型 | ✅ 自然直筒略窄 | ✅ 直筒中蓝，腰头门襟口袋缝线水洗褶皱自然，裤长脚踝 | ❌ 变成高饱和深蓝紧身裤质感，版型差异大 | ✅ 直筒中蓝，纹理褶皱自然，裤长偏长近盖脚面 |
| 材质 | ✅ 自然 | ✅ 自然 | ⚠️ 偏光滑饱和像弹力布 | ✅ 自然 |
| 多余鞋/配饰 | ✅ 无 | ✅ 无（赤脚） | ✅ 无（赤脚） | ✅ 无（赤脚） |
| 异常裸露/结构 | ✅ 未见 | ✅ 未见 | ✅ 未见异常裸露，但上衣变短露腰 | ✅ 未见 |
| 构图/分辨率 | 832×1248（2:3） | 848×1264（约 2:3） | 832×1248（2:3） | ⚠️ 1024×1024（1:1，未传 aspect_ratio），人物更小留白更多 |

二维轮廓测量仅按人体高度归一化水平宽度，受衣服宽松度、手臂姿势与分割阈值影响，不是人体测量，不能宣称真实三围精度；所有评判以“是否忠实保留输入人物、身材、视角和服装”为标准，不因为输出更漂亮就认定更适合本项目。

### 12.6 初步模型推荐（待用户看图决定下一步）

1. **nano-banana-2.1（本轮首选候选）**：人物脸/发型、纤细身材比例、白色上衣、正面视角、自然直筒牛仔裤、无多余鞋/配饰均较好；耗时 92.10 s 最慢，$0.03/张，848×1264 跟随输入比例。缺点：等待长，裤型由紧身变直筒，需多图/多种子确认稳定性。
2. **seedream-5-pro（次选候选）**：人物与身材、上衣保留好，牛仔纹理自然，$0.071/张，41.68 s；默认 1:1 导致构图不一致，后续应显式指定 2:3 或 3:4；裤长偏长。
3. **qwen-image-edit-2509（当前目标下不推荐）**：最便宜（$0.025）且比例正确，但明显改变身材（腿臀加粗、腰更细）和上衣（变短露腰），牛仔变紧身裤质感，违背保持身材和服装版型的要求。
4. **gemini-2.5-flash-image（本轮无结果）**：$0.03 且支持多图 URL，但首次调用即失败且未扣费；按只允许一次未重试。是否另行授权一次带显式 `aspect_ratio` 的排查由用户决定。
5. **阿里云 Aidge AiTryOn**：30 张免费额度已用完，本轮未调用；同输入对照仍自然，但有身材平均化与视角翻转历史问题。

下一步（需用户批准后执行，本轮不自动继续）：对 nano-banana-2.1 与 seedream-5-pro（显式 2:3）做多身材/多视角/真实衣物/重复稳定性对照；若继续测 gemini-2.5-flash-image，需另行授权一次带显式 `aspect_ratio` 的调用。

## 13. 个性化身材保真与多图参考虚拟试穿正式对照实验（2026-12-22）

目标：第一轮（第 12 节）后只保留 nano-banana-2.1 与 seedream-5-pro 做正式视觉对照，确定最终采用的云端虚拟试穿模型；核心需求是保留 Anny + Rocketbox 个性化人体参数，而不是生成漂亮的标准模特。阿里云 Aidge 上一轮 30 张真实结果保留为基准，本轮未调用阿里云；Kling、Qwen、Gemini-2.5-flash-image 及其他候选模型全部暂停，不再调研新模型。预算 $2.20、每模型最多 20 张、总任务最多 40 次；禁止自动重试、自动充值、购买会员或调用其他付费模型。本轮 40/40 成功，实际费用 **$2.023**，余额 $5.374 → **$3.351**。工作区 `~/workspace/ai-wardrobe/research/v12-piapi-tryon/`。

### 13.1 结论先行

| 验收项（按优先级） | Nano Banana 2.1 | Seedream 5 Pro | 说明 |
|---|---|---|---|
| 1. 身材保真 | ⚠️ 中等偏弱：胸/肩相对宽度有一定保留（倒三角最宽、梨型臀最宽），但腰/胸差异被压缩；E2 单项变化几乎不可辨；倒三角窄臀被改宽 | ⚠️ 中等偏弱：梨型臀宽、倒三角肩胸略明显，但差异被压缩；E2 胸围/腰围变化未清晰保留，倒三角窄臀同样被改宽 | 13.3、13.4、13.10；二维轮廓为辅助证据，非真实三围测量 |
| 2. 服装贴合与版型保真 | ✅ 较好：T恤、卡其裤、印花裙、针织衫、黑色亮片裙自然；版型/领口/袖长/裙长/印花/材质基本保留；组合搭配上衣长度正常 | ⚠️ 多数较好但有明显失败：`E4_combo_tee_khaki` 把参考 T 恤改成露腰短上衣（改变衣长、增加露肤） | 13.6、13.7 |
| 3. 人脸和发型一致性 | ✅ 基本保持同一人，轻微柔化；案例间发际/表情轻微随机变化 | ✅ 基本保持同一人；部分脸型略变宽/柔化，E6 重复间脸部/表情差异更明显 | 13.9 |
| 4. 视角一致性 | ✅ E1–E5 全部保持输入视角；E3 正/侧/背全部正确无翻转 | ✅ 同样全部正确无翻转 | 13.5 |
| 5. 产品展示可用性 | ✅ 40/40 干净、无畸形、无异常裸露、无多余鞋/配饰 | ✅ 多数达标；组合搭配露腰短上衣不适合作为版型保真结果 | 13.9 |
| 6. 费用与速度 | ✅ $0.03/张；平均 35.14 s（25.27–53.68 s）；20 张 $0.600 | ⚠️ $0.071/张（双参考图），三参考图组合 $0.074；平均 34.23 s（29.80–40.22 s）；20 张 $1.423 | Nano Banana 便宜约 58%，速度相近 |
| E6 重复稳定性 | ✅ 平均绝对像素差 2.63/255，肉眼几乎一致 | ❌ 8.88/255，牛仔裤腿宽/褶皱/裤长肉眼可见漂移 | 13.8 |
| 失败任务 | 0/20 | 0/20 | 40 次全部 completed |
| **最终推荐** | **推荐 Nano Banana 2.1 作为最终采用的云端虚拟试穿模型**；Seedream 5 Pro 作为次选/备用。两个模型都未达到精确三围保真目标，需用户看图验收并保留“视觉参考、非尺码预测”边界 | | |

E1/E2 初级暂停规则执行说明：E1/E2 中两个模型都压缩了身材差异（E2 胸/腰不可辨、倒三角窄臀未保留），但没有出现所有身材输出完全相同的标准模特，也没有严重人体结构/服装错误，因此未触发暂停条件，继续完成 E3–E6。

### 13.2 实验设置与输入

- 人物：v9 Anny + Rocketbox 离线渲染，480×720（`body_*_front.webp`、`body_base_side.webp`、`body_base_back.webp`）。
- 服装：仓库已有 Wikimedia Commons 测试图（`tee-drop.jpg`、`jeans.jpg`、`dress-floral.jpg`、`pants-khaki.jpg`、`sweater.jpg`、`dress.jpg`），许可见 `project/frontend/public/tryon-test/ATTRIBUTION.md`。
- 全部转为 baseline RGB JPEG（quality=95、4:4:4，尺寸/构图/身材/款式/颜色不变），发布到 `https://ai-wardrobe.app.medscu.cn/tryon-test/piapi/r2/`（提交 `60eff1f`，部署 v28），17/17 URL 验证 200 / image/jpeg / 无重定向 Cookie / SHA256 一致 / 可解码。`person_base_front.jpg`、`garment_jeans.jpg` 与第 12 节 JPEG 字节一致。

**输入人体实际测量参数（clad-body 0.6.1 重新测量，模型内测量值，体重为估算）**

| 模特 | 输入 JPEG | 身高 cm | 估算体重 kg | BMI | 胸围 cm | 腰围 cm | 臀围 cm | 肩宽 cm |
|---|---|---|---|---|---|---|---|---|
| 苹果型（apple） | `apple_front` | 165.4 | 65.2 | 22.1 | 96.1 | 85.7 | 94.8 | 38.8 |
| 梨型（pear） | `pear_front` | 165.4 | 61.0 | 20.2 | 84.2 | 71.9 | 102.4 | 38.8 |
| 沙漏型（hourglass） | `hourglass_front` | 165.4 | 61.5 | 20.1 | 93.2 | 67.1 | 97.7 | 38.8 |
| 矩形（rectangle） | `rectangle_front` | 165.4 | 59.6 | 19.8 | 88.1 | 73.6 | 90.1 | 38.8 |
| 倒三角型（inverted） | `inverted_front` | 165.4 | 62.4 | 20.8 | 97.3 | 76.4 | 85.9 | 41.2 |
| E2 基准 | `base_front` | 165.4 | 59.8 | 20.0 | 88.1 | 76.5 | 88.2 | 38.8 |
| E2 胸围 +0.6 | `bust_up_front` | 165.4 | 63.0 | 21.0 | 98.6 | 76.5 | 88.2 | 38.8 |
| E2 腰围 +0.6 | `waist_up_front` | 165.4 | 60.9 | 20.6 | 88.3 | 82.5 | 88.2 | 38.8 |
| E2 臀围 +0.6 | `hip_up_front` | 165.4 | 62.1 | 20.7 | 88.1 | 76.7 | 99.5 | 38.8 |

**模型参数**：Nano Banana 2.1：`model=gemini`、`task_type=nano-banana-2.1`、`image_urls=[人物,服装..]`、`output_format=png`、`resolution=1K`（不传 aspect_ratio，跟随 2:3）。Seedream 5 Pro：`model=seedream`、`task_type=seedream-5-pro`、`image_urls` 同上、`output_format=png`、`size=1K`、**显式 `aspect_ratio=2:3`**。两模型同一案例提示词语义一致，在上一轮基础上加入保留原始身材轮廓/比例、不要美化或标准化身材、保留服装版型/长度/颜色/图案/面料、不要改视角、只编辑目标服装区域、不要添加鞋/配饰/其他服装等要求；完整逐案例提示词见 `piapi_round2_summary.json`。

### 13.3 E1：五种身材对照（5 张/模型）

横向对照图：`img/cloud/s13_e1_row_inputs.webp`、`s13_e1_row_nano.webp`、`s13_e1_row_seedream.webp`。

逐案例并排对照（原始人物 | 原始服装 | 阿里云已有结果或占位 | Nano Banana | Seedream）：
- `E1_apple_jeans`（苹果型）：`img/cloud/s13_E1_apple_jeans_compare.webp`
- `E1_pear_jeans`（梨型）：`img/cloud/s13_E1_pear_jeans_compare.webp`
- `E1_hourglass_jeans`（沙漏型）：`img/cloud/s13_E1_hourglass_jeans_compare.webp`
- `E1_rectangle_jeans`（矩形）：`img/cloud/s13_E1_rectangle_jeans_compare.webp`
- `E1_inverted_jeans`（倒三角型）：`img/cloud/s13_E1_inverted_jeans_compare.webp`

观察：大方向（苹果腰腹较丰满、梨型臀宽、倒三角肩胸宽）有一定保留，但幅度被压缩，直筒牛仔裤遮盖臀腿；倒三角窄臀在两个模型中都被改为宽臀（方向错误）。没有完全统一的标准模特输出，但也未精确保留五种身材差异。

### 13.4 E2：三围独立控制（4 张/模型）

横向图：`s13_e2_row_inputs.webp`、`s13_e2_row_nano.webp`、`s13_e2_row_seedream.webp`。

- `E2_base_jeans`（基准）：`img/cloud/s13_E2_base_jeans_compare.webp`
- `E2_bust_up_jeans`（胸围+）：`img/cloud/s13_E2_bust_up_jeans_compare.webp`
- `E2_waist_up_jeans`（腰围+）：`img/cloud/s13_E2_waist_up_jeans_compare.webp`
- `E2_hip_up_jeans`（臀围+）：`img/cloud/s13_E2_hip_up_jeans_compare.webp`

观察：胸围 +10.5 cm、腰围 +6.0 cm 的输出变化在正面上几乎不可辨；臀围 +11.3 cm 方向正确但幅度压缩。两个模型都没有稳定保留胸/腰/臀独立变化。

### 13.5 E3：三视角（3 张/模型）

横向图：`s13_e3_row_inputs.webp`、`s13_e3_row_nano.webp`、`s13_e3_row_seedream.webp`。

- `E3_front_jeans`（正面）：`img/cloud/s13_E3_front_jeans_compare.webp`
- `E3_side_jeans`（侧面）：`img/cloud/s13_E3_side_jeans_compare.webp`
- `E3_back_jeans`（背面）：`img/cloud/s13_E3_back_jeans_compare.webp`

观察：正/侧/背全部正确无翻转、无镜像；身份/发型/服装一致。Nano Banana 背面输出 896×1200（其余 843×1264）；背面后袋为模型推断生成（参考平铺图只见正面）。

### 13.6 E4：服装类别（4 张/模型）

- `E4_top_tee`（上衣 T恤）：`img/cloud/s13_E4_top_tee_compare.webp`
- `E4_pants_khaki`（裤子 卡其裤）：`img/cloud/s13_E4_pants_khaki_compare.webp`
- `E4_dress_floral`（连衣裙 印花裙）：`img/cloud/s13_E4_dress_floral_compare.webp`
- `E4_combo_tee_khaki`（上衣+裤子 组合）：`img/cloud/s13_E4_combo_tee_khaki_compare.webp`

观察：T恤/卡其裤/印花裙单件两模型均自然；组合搭配两模型都能同时换两件，但 Seedream 把 T 恤改成露腰短上衣（改变衣长、露出腹部），属于服装保真失败；Nano Banana 上衣长度正常（仅下摆略塞入裤腰）。

### 13.7 E5：真实衣橱照片（2 张/模型）

- `E5_sweater`（真实照片 折叠针织衫）：`img/cloud/s13_E5_sweater_compare.webp`
- `E5_real_dress`（真实照片 黑色亮片裙）：`img/cloud/s13_E5_real_dress_compare.webp`

观察：折叠针织衫（木地板）、红背景人台黑色亮片裙两个模型均自然提取并去除背景/人台/首饰，未添加鞋或配饰。均为合法 Wikimedia Commons 测试资产，非用户隐私照片。

### 13.8 E6：生成稳定性（2 次独立重复）

横向图：`s13_e6_row.webp`。

| 模型 | repeat1 vs repeat2 平均绝对像素差 | 与 E2_base_jeans 同输入对照 | 肉眼观察 |
|---|---|---|---|
| Nano Banana 2.1 | **2.63/255** | base–rep1 2.62；base–rep2 2.74 | 身材/脸/发型/服装几乎一致，仅褶皱细微变化 |
| Seedream 5 Pro | **8.88/255** | base–rep1 6.66；base–rep2 7.13 | 牛仔裤腿宽/裤长/版型明显漂移，人物腿部/脸型略变 |

### 13.9 全量结构化评价表（40 张真实输出）

| 模型 / 案例 | 身材差异/轮廓方向 | 服装版型/颜色/纹理/印花 | 人脸与发型 | 视角 | 问题与备注 | 耗时 | 费用 | 输出尺寸 |
|---|---|---|---|---|---|---|---|---|
| Nano Banana 2.1 `E1_apple_jeans` | 输出较输入略收窄，但腰腹仍为五图中较丰满者；直筒牛仔裤遮住臀腿 | 替换为直筒中蓝牛仔裤（非输入紧身版型），腰头门襟口袋缝线保留 | 脸部/发型保留，略微柔化 | 正面 | 裤型由紧身变直筒（来自参考图版型），腰围略减 | 35.7 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E1_pear_jeans` | 梨型臀宽保留（五图中臀最宽），腰部收窄；整体较输入更接近平均 | 直筒牛仔裤，纹理自然 | 保留 | 正面 | 输入紧身变直筒；差异被压缩 | 30.43 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E1_hourglass_jeans` | 腰最细、臀宽保留较好；但与 pear/rectangle 差异不大 | 直筒牛仔裤，有零星浅色斑点瑕疵 | 保留 | 正面 | 宽松裤装掩盖沙漏腰臀曲线 | 43.7 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E1_rectangle_jeans` | 矩形腰臀差保留（腰相对宽、臀中等） | 直筒牛仔裤 | 保留 | 正面 | 差异幅度小于输入 | 34.75 s | $0.030 | 846x1264 |
| Nano Banana 2.1 `E1_inverted_jeans` | 倒三角肩宽/胸围保留（五图中肩/胸最宽），但输入窄臀被改为较宽臀 | 直筒牛仔裤 | 保留 | 正面 | 窄臀特征未被保留（输出臀围反而增大） | 34.77 s | $0.030 | 846x1264 |
| Nano Banana 2.1 `E2_base_jeans` | 基准身材，接近输入 | 输出直筒牛仔裤，较输入紧身裤变宽 | 保留 | 正面 | 裤型改直筒 | 53.68 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E2_bust_up_jeans` | 胸围增大方向未清晰保留（与基准几乎不可区分） | 直筒牛仔裤 | 保留 | 正面 | 胸围+10.5cm未体现 | 34.73 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E2_waist_up_jeans` | 腰围增大方向未清晰保留（腰线仍收紧） | 直筒牛仔裤 | 保留 | 正面 | 腰围+6cm未体现 | 34.65 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E2_hip_up_jeans` | 臀围略增可辨（输出臀宽略大于基准），方向正确但幅度被压缩 | 直筒牛仔裤 | 保留 | 正面 | 幅度被压缩 | 29.92 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E3_front_jeans` | 与 E2_base 接近；正面保留 | 直筒牛仔裤；正面视图 | 保留 | 正面（正确） | 裤型变直筒 | 39.25 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E3_side_jeans` | 侧面轮廓保留，身材纤细 | 侧面牛仔裤，裤长/直筒自然 | 侧脸/马尾保留 | 侧面（正确） | 裤型由紧身变直筒 | 34.6 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E3_back_jeans` | 背面轮廓保留 | 背面牛仔裤合理，后袋为模型自行生成（参考平铺图只见正面）；画幅 896×1200 与其他输出不同 | 背面发型/马尾保留 | 背面（正确） | 后袋细节为生成，画幅略不同 | 30.38 s | $0.030 | 896x1200 |
| Nano Banana 2.1 `E4_top_tee` | 身材/裤装不变 | 白色印花T恤替换成功，领口/袖长/胸前印花与袖侧印花保留；棉质自然 | 保留 | 正面 | 无严重问题；T恤略宽松 | 34.15 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E4_pants_khaki` | 身材保留 | 卡其阔腿工装裤，褶、腰袢、侧袋、棕色布料保留好 | 保留 | 正面 | 无严重问题 | 39.48 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E4_dress_floral` | 身材保留 | 无袖印花连衣裙，彩色圆点/菱形印花、粉色腰带、膝下裙长保留；鞋子无（赤脚） | 保留 | 正面 | 无明显异常 | 25.27 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E4_combo_tee_khaki` | 身材保留 | 印花T恤+卡其阔腿裤同时替换成功，裤型细节保留 | 保留 | 正面 | T恤下摆略短/塞入裤腰，上衣长度略变 | 39.25 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E5_sweater` | 身材保留 | 灰色针织毛衣从折叠木地板照片中成功还原为穿着状态，圆领、长袖、罗纹下摆、针织纹理自然 | 保留 | 正面 | 无严重问题 | 34.7 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E5_real_dress` | 身材保留 | 黑色亮片吊带短裙从红背景人台照片中提取成功，吊带、亮片质感保留；未复制项链、耳环或红背景 | 保留 | 正面 | 无明显问题 | 30.67 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E6_repeat1` | 与 E2_base 同输入，结果接近 | 直筒牛仔裤，褶皱细微不同 | 保留 | 正面 | 随机轻微差异（与 repeat2 平均像素差 2.63/255） | 34.47 s | $0.030 | 843x1264 |
| Nano Banana 2.1 `E6_repeat2` | 与 repeat1 身材一致 | 牛仔裤褶皱/纹理略有变化 | 保留 | 正面 | 随机轻微差异 | 28.16 s | $0.030 | 843x1264 |
| Seedream 5 Pro `E1_apple_jeans` | 较输入略收窄，仍为五图中腰腹较丰满者 | 直筒偏宽牛仔裤，膝下更松 | 保留 | 正面 | 裤型由紧身变直筒宽松 | 40.22 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E1_pear_jeans` | 臀宽保留（臀围五图最宽），腰较细；梨型特征较明显 | 直筒牛仔裤 | 保留 | 正面 | 输入紧身变直筒，臀腿略放大 | 30.13 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E1_hourglass_jeans` | 腰部收窄、臀中等；五图间差异有限 | 直筒牛仔裤 | 保留 | 正面 | 差异被压缩 | 30.47 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E1_rectangle_jeans` | 腰臀差较小；裤型偏窄直筒 | 直筒牛仔裤 | 保留 | 正面 | 输入差异保留弱 | 30.16 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E1_inverted_jeans` | 肩宽/胸围保留（五图最宽），但输入窄臀被改为较宽臀 | 直筒牛仔裤 | 保留 | 正面 | 窄臀特征未被保留；人物略放大 | 34.65 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E2_base_jeans` | 基准身材 | 直筒牛仔裤（较输入宽松） | 保留 | 正面 | 裤型变直筒 | 35.72 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E2_bust_up_jeans` | 胸围增大仅轻微可辨，与基准差异小 | 直筒牛仔裤 | 保留 | 正面 | 胸围+10.5cm大部分未体现 | 39.35 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E2_waist_up_jeans` | 腰围增大方向未清晰保留 | 直筒牛仔裤 | 保留 | 正面 | 腰围+6cm未体现 | 39.28 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E2_hip_up_jeans` | 臀围略增可辨（输出臀宽大于基准），方向正确但幅度压缩 | 直筒牛仔裤 | 保留 | 正面 | 幅度被压缩 | 34.83 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E3_front_jeans` | 与 E2_base 接近；正面保留 | 直筒牛仔裤 | 保留 | 正面（正确） | 裤型变直筒 | 30.86 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E3_side_jeans` | 侧面轮廓保留 | 侧面牛仔裤自然 | 侧脸/马尾保留 | 侧面（正确） | 裤型变直筒 | 34.8 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E3_back_jeans` | 背面轮廓保留 | 背面牛仔裤自然，后袋为自行生成 | 背面发型保留 | 背面（正确） | 后袋细节生成 | 34.82 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E4_top_tee` | 身材/裤装不变 | 白色印花T恤替换成功，领口/袖长/印花保留，棉质自然 | 保留 | 正面 | 无严重问题 | 30.29 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E4_pants_khaki` | 身材保留 | 卡其阔腿工装裤，褶、腰袢、侧袋保留好 | 保留 | 正面 | 无严重问题 | 34.8 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E4_dress_floral` | 身材保留 | 无袖印花连衣裙，印花/粉色腰带/裙长保留 | 保留 | 正面 | 无明显异常 | 34.62 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E4_combo_tee_khaki` | 身材保留 | 印花T恤+卡其阔腿裤同时替换；但T恤下摆被裁短成露腰短上衣，腹部露出 | 保留 | 正面 | 上衣长度改变（露腰），违背保持服装长度要求 | 39.59 s | $0.074 | 832x1248 |
| Seedream 5 Pro `E5_sweater` | 身材保留 | 灰色针织毛衣还原自然，圆领长袖罗纹纹理保留 | 保留 | 正面 | 无严重问题 | 30.63 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E5_real_dress` | 身材保留 | 黑色亮片吊带裙提取成功，未复制背景/首饰 | 保留 | 正面 | 无明显问题 | 34.91 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E6_repeat1` | 与 E2_base 同输入 | 直筒牛仔裤 | 保留 | 正面 | 重复稳定性差：与 repeat2 平均像素差 8.88/255，牛仔裤腿宽/版型明显不同 | 34.64 s | $0.071 | 832x1248 |
| Seedream 5 Pro `E6_repeat2` | 与 repeat1 相比腿部/牛仔裤版型更宽，身材略有漂移 | 牛仔裤版型与褶皱明显变化 | 保留但表情/脸型略变 | 正面 | 随机漂移明显 | 29.8 s | $0.071 | 832x1248 |

40 张均无异常裸露、无凭空鞋/配饰/其他服装。

高清单图（全部 40 张，WebP quality 92）：
- `E1_apple_jeans`（苹果型）：`img/cloud/s13_full_nano_E1_apple_jeans.webp` · `img/cloud/s13_full_seedream_E1_apple_jeans.webp`
- `E1_pear_jeans`（梨型）：`img/cloud/s13_full_nano_E1_pear_jeans.webp` · `img/cloud/s13_full_seedream_E1_pear_jeans.webp`
- `E1_hourglass_jeans`（沙漏型）：`img/cloud/s13_full_nano_E1_hourglass_jeans.webp` · `img/cloud/s13_full_seedream_E1_hourglass_jeans.webp`
- `E1_rectangle_jeans`（矩形）：`img/cloud/s13_full_nano_E1_rectangle_jeans.webp` · `img/cloud/s13_full_seedream_E1_rectangle_jeans.webp`
- `E1_inverted_jeans`（倒三角型）：`img/cloud/s13_full_nano_E1_inverted_jeans.webp` · `img/cloud/s13_full_seedream_E1_inverted_jeans.webp`
- `E2_base_jeans`（基准）：`img/cloud/s13_full_nano_E2_base_jeans.webp` · `img/cloud/s13_full_seedream_E2_base_jeans.webp`
- `E2_bust_up_jeans`（胸围+）：`img/cloud/s13_full_nano_E2_bust_up_jeans.webp` · `img/cloud/s13_full_seedream_E2_bust_up_jeans.webp`
- `E2_waist_up_jeans`（腰围+）：`img/cloud/s13_full_nano_E2_waist_up_jeans.webp` · `img/cloud/s13_full_seedream_E2_waist_up_jeans.webp`
- `E2_hip_up_jeans`（臀围+）：`img/cloud/s13_full_nano_E2_hip_up_jeans.webp` · `img/cloud/s13_full_seedream_E2_hip_up_jeans.webp`
- `E3_front_jeans`（正面）：`img/cloud/s13_full_nano_E3_front_jeans.webp` · `img/cloud/s13_full_seedream_E3_front_jeans.webp`
- `E3_side_jeans`（侧面）：`img/cloud/s13_full_nano_E3_side_jeans.webp` · `img/cloud/s13_full_seedream_E3_side_jeans.webp`
- `E3_back_jeans`（背面）：`img/cloud/s13_full_nano_E3_back_jeans.webp` · `img/cloud/s13_full_seedream_E3_back_jeans.webp`
- `E4_top_tee`（上衣 T恤）：`img/cloud/s13_full_nano_E4_top_tee.webp` · `img/cloud/s13_full_seedream_E4_top_tee.webp`
- `E4_pants_khaki`（裤子 卡其裤）：`img/cloud/s13_full_nano_E4_pants_khaki.webp` · `img/cloud/s13_full_seedream_E4_pants_khaki.webp`
- `E4_dress_floral`（连衣裙 印花裙）：`img/cloud/s13_full_nano_E4_dress_floral.webp` · `img/cloud/s13_full_seedream_E4_dress_floral.webp`
- `E4_combo_tee_khaki`（上衣+裤子 组合）：`img/cloud/s13_full_nano_E4_combo_tee_khaki.webp` · `img/cloud/s13_full_seedream_E4_combo_tee_khaki.webp`
- `E5_sweater`（真实照片 折叠针织衫）：`img/cloud/s13_full_nano_E5_sweater.webp` · `img/cloud/s13_full_seedream_E5_sweater.webp`
- `E5_real_dress`（真实照片 黑色亮片裙）：`img/cloud/s13_full_nano_E5_real_dress.webp` · `img/cloud/s13_full_seedream_E5_real_dress.webp`
- `E6_repeat1`（重复1）：`img/cloud/s13_full_nano_E6_repeat1.webp` · `img/cloud/s13_full_seedream_E6_repeat1.webp`
- `E6_repeat2`（重复2）：`img/cloud/s13_full_nano_E6_repeat2.webp` · `img/cloud/s13_full_seedream_E6_repeat2.webp`

### 13.10 归一化二维轮廓测量（辅助证据，不是人体测量）

方法：按行边界中位色估计背景（Manhattan 阈值 35），中心躯干连通区域（含 ±6% 宽度内腿部合并），按全身像素高度归一化；`shirt_chest_width`=0.28–0.36H 最大宽度，`torso_waist_width`=0.38–0.44H 最大宽度，`hip_jeans_width`=0.42–0.56H 蓝色牛仔最大宽度，`thigh_jeans_width`=0.56–0.64H 蓝色牛仔宽度。受上衣宽松度、牛仔裤由紧身变直筒、手臂间距、背景渐变与分割阈值影响误差较大，仅说明二维视觉轮廓是否明显变化，**不得据此宣称真实胸腰臀测量精度或尺码预测能力**。数据在 `piapi_round2_silhouette_measurements.json`。

**E1 五种身材二维轮廓宽度 / 身高**

| 阶段 / 身材 | 上衣胸段宽 / 身高 | 躯干腰段宽 / 身高 | 牛仔臀段宽 / 身高 | 牛仔大腿段宽 / 身高 |
|---|---|---|---|---|
| 苹果型 输入 | 0.342 | 0.201 | 0.227 | 0.100 |
| 苹果型 Nano Banana 2.1 | 0.347 | 0.200 | 0.232 | 0.106 |
| 苹果型 Seedream 5 Pro | 0.349 | 0.201 | 0.227 | 0.103 |
| 梨型 输入 | 0.331 | 0.203 | 0.237 | 0.100 |
| 梨型 Nano Banana 2.1 | 0.334 | 0.204 | 0.236 | 0.100 |
| 梨型 Seedream 5 Pro | 0.336 | 0.209 | 0.242 | 0.111 |
| 沙漏型 输入 | 0.331 | 0.194 | 0.231 | 0.100 |
| 沙漏型 Nano Banana 2.1 | 0.334 | 0.198 | 0.236 | 0.110 |
| 沙漏型 Seedream 5 Pro | 0.337 | 0.198 | 0.232 | 0.110 |
| 矩形 输入 | 0.336 | 0.190 | 0.219 | 0.099 |
| 矩形 Nano Banana 2.1 | 0.335 | 0.189 | 0.224 | 0.104 |
| 矩形 Seedream 5 Pro | 0.338 | 0.190 | 0.212 | 0.098 |
| 倒三角型 输入 | 0.339 | 0.187 | 0.215 | 0.099 |
| 倒三角型 Nano Banana 2.1 | 0.344 | 0.195 | 0.236 | 0.111 |
| 倒三角型 Seedream 5 Pro | 0.345 | 0.194 | 0.227 | 0.105 |

输入差异示例：梨型臀段 0.237 vs 矩形 0.219、倒三角 0.215；苹果胸段 0.342 vs 梨型 0.331。输出保留部分方向（梨型臀段 0.236/0.242 高于矩形 0.224/0.212，倒三角胸段 0.344/0.345 最宽）但幅度压缩；倒三角臀段 0.215 → 0.236/0.227（方向相反）。

**E2 三围独立变化二维轮廓宽度 / 身高**

| 阶段 / 身材 | 上衣胸段宽 / 身高 | 躯干腰段宽 / 身高 | 牛仔臀段宽 / 身高 | 牛仔大腿段宽 / 身高 |
|---|---|---|---|---|
| 基准 输入 | 0.333 | 0.189 | 0.219 | 0.099 |
| 基准 Nano Banana 2.1 | 0.338 | 0.191 | 0.229 | 0.105 |
| 基准 Seedream 5 Pro | 0.339 | 0.190 | 0.221 | 0.100 |
| 胸围 +0.6 输入 | 0.338 | 0.189 | 0.219 | 0.099 |
| 胸围 +0.6 Nano Banana 2.1 | 0.341 | 0.196 | 0.234 | 0.108 |
| 胸围 +0.6 Seedream 5 Pro | 0.344 | 0.199 | 0.227 | 0.107 |
| 腰围 +0.6 输入 | 0.338 | 0.192 | 0.219 | 0.099 |
| 腰围 +0.6 Nano Banana 2.1 | 0.342 | 0.192 | 0.228 | 0.104 |
| 腰围 +0.6 Seedream 5 Pro | 0.343 | 0.193 | 0.212 | 0.099 |
| 臀围 +0.6 输入 | 0.334 | 0.202 | 0.232 | 0.100 |
| 臀围 +0.6 Nano Banana 2.1 | 0.337 | 0.198 | 0.237 | 0.109 |
| 臀围 +0.6 Seedream 5 Pro | 0.338 | 0.201 | 0.232 | 0.104 |

输入：胸围+ 胸段 0.338 vs 基准 0.333；腰围+ 腰段 0.192 vs 0.189；臀围+ 0.232 vs 0.219。输出：胸段 ±0.003–0.005（噪声量级）、腰段 ±0.001–0.003、臀段 +0.008（Nano）/ +0.011（Seedream）；仅臀围方向略可辨，胸/腰独立变化未稳定保留。

### 13.11 费用与耗时统计

| 模型 | 提交次数 | 成功 | 失败 | 实际费用 | 耗时 最小 / 平均 / 中位 / 最大 |
|---|---|---|---|---|---|
| Nano Banana 2.1（gemini / nano-banana-2.1） | 20 | 20 | 0 | $0.600 | 25.27 / 35.14 / 34.67 / 53.68 s |
| Seedream 5 Pro（seedream / seedream-5-pro） | 20 | 20 | 0 | $1.423 | 29.80 / 34.23 / 34.72 / 40.22 s |
| **合计** | 40 | 40 | 0 | **$2.023** | — |

余额：本轮开始 `$5.374`、`available_credits=3080`、`used_credits=700`、`point_remain=8,740,000`、`point_used=1,260,000`；结束 `$3.351`、`available_credits=1680`、`used_credits=2100`、`point_remain=8,510,000`、`point_used=21,490,000`。美元扣减与 `usage.consume` 逐次吻合（300000=$0.03；710000=$0.071；740000=$0.074）；40 次合计 $2.023，与 `point_used` 增量一致。内部 credits 本轮又出现两次 700 变化（Nano `E3_front_jeans` 700→1400；Seedream `E6_repeat1` 1400→2100），原因未解释，继续如实记录，不认定为额外扣款或退款。预算 $2.20 内，40 次调用，无重试/充值/购会员/其他付费模型。

### 13.12 失败案例与异常记录（完整保留）

API 任务 0 次失败（40/40 completed，失败扣费 $0）；以下为输出质量/保真失败或异常：

| 案例 | 模型 | 问题 | 处理 |
|---|---|---|---|
| `E4_combo_tee_khaki` | Seedream 5 Pro | 服装版型失败：参考 T 恤被改成露腰短上衣，衣长变短并露出腹部 | 对比图保留，未重试 |
| `E1_inverted_jeans` | 两模型 | 身材保真失败：输入窄臀（85.9 cm，二维轮廓 0.215）被改成宽臀（0.236 / 0.227） | 对比图与 13.10 表格 |
| `E2_bust_up_jeans`、`E2_waist_up_jeans` | 两模型 | 三围独立控制失败：胸围 +10.5 cm、腰围 +6.0 cm 变化几乎不可辨 | 13.4 |
| `E6_repeat1/2` | Seedream 5 Pro | 稳定性异常：同输入两次生成平均像素差 8.88/255，裤腿宽/版型/褶皱漂移 | 两张均保留展示 |
| E1 五身材 | 两模型 | 差异压缩，直筒牛仔裤遮盖臀腿 | 13.3 |
| `E3_back_jeans` | Nano Banana 2.1 | 输出 896×1200（其余 843–846×1264）；后袋为模型推断 | 原图保留 |
| 紧身牛仔裤→直筒牛仔裤 | 两模型 | 以平铺直筒 `jeans.jpg` 为参考的输出均为直筒/略宽松，与人物原紧身裤不同 | 提示词未能保持原裤型，如实记录 |

### 13.13 模型优缺点与最终推荐（待用户最终视觉验收）

- **Nano Banana 2.1**：优点：$0.03/张最低；20/20 成功；服装版型/领口/袖长/裙长/印花/材质和组合搭配保持好；视角 100% 正确；人脸/发型一致；重复稳定（2.63/255）；画面干净无异常裸露/多余鞋配饰。缺点：身材保真中等偏弱（E1 压缩、倒三角窄臀改宽、E2 胸腰独立变化不可辨）；输出直筒裤不保留人物原紧身裤版型；背面后袋为推断；背面画幅偶尔不同。
- **Seedream 5 Pro**：优点：20/20 成功；梨型臀宽/倒三角肩胸略更明显；真实照片还原自然；单件 T恤/卡其裤/印花裙自然；速度相近（34.23 s vs 35.14 s）。缺点：约 2.4 倍价格（$0.071–0.074）；组合搭配把 T 恤改成露腰短上衣；重复稳定差（8.88/255，裤型漂移）；人脸/脸型略有变化；E2 同样不可辨，倒三角窄臀同样改宽。
- **最终推荐**：建议采用 **Nano Banana 2.1** 作为 AI Wardrobe 最终采用的云端虚拟试穿模型（用户看图验收后进入集成）；**Seedream 5 Pro** 作为次选/备用，仅在后续修复组合露腰与重复漂移后再考虑。两个模型均不能宣称真实胸腰臀尺寸精度或尺码预测，产品中只能表述为视觉试穿参考。若最核心卖点是精细身材差异，建议集成前追加 E1/E2 提示词/工作流改进实验（本轮不擅自增加）。保持 `TRYON_ENABLED = false`，未修改正式网站业务逻辑、生产数据库或试穿入口，未推送 main。

## 14. 同一人物多套服装视觉一致性验收（2026-12-22）

最高优先级约束：虚拟形象与虚拟试穿必须是同一个人，而不是两个长相相似的独立人物。每个用户只维护一套当前生效的个人虚拟形象；「我的形象」「虚拟试穿」「每日穿搭推荐上身展示」必须共享同一个人物资产及版本；Nano Banana 每次换装必须以用户当前版本的标准个人形象为第一张人物参考图，禁止以上一次试穿结果作为下次默认输入。正式集成方案见 `project/docs/cloud-tryon-integration-plan.md`，需求变更记录见 `project/docs/brief.md`。

本轮新增 6 次 Nano Banana（上限 8 次 / $0.24），全部成功，实际 **$0.18**，余额 $3.351 → **$3.171**。

### 14.1 结论先行

| 验收项 | 观察 | 结论 |
|---|---|---|
| 同一身材四套试穿是否可识别为同一人 | 脸型、五官、肤色、发型、身高头身比例、站姿、灰底棚拍背景与灯光基本一致，换装后可辨认为同一人 | ✅ 四套试穿内部一致 |
| Anny + Rocketbox 渲染 vs Nano Banana 画风 | 原始为 3D 虚拟人物风（光滑略 CG），试穿为照片写实质感 | ⚠️ 存在明显画风差异 |
| 偏瘦 vs 丰满身材差异 | 仍可区分，但差异幅度被压缩、向平均体型靠拢 | ⚠️ 中等偏弱 |
| 一次性写实个人形象候选 | 偏瘦候选腰/臀/腿变宽、脸变窄；丰满候选肩/胸/腰收窄、脸变瘦且金色马尾变深色束发；与试穿使用的标准人物图不是同一张脸 | ❌ 不采用 |
| 是否可直接上线 | 四套试穿内部一致，但与虚拟形象页 3D 渲染有明显画风差异；一次性写实化牺牲脸和身材保真 | ❌ 暂不上线，先提修正方案 |

### 14.2 偏瘦（v9 slim / base）横向验收

从左到右：默认个人虚拟形象 → T恤 + 牛仔裤（复用 `E2_base_jeans`）→ 针织衫 + 长裤（复用 `E5_sweater`）→ 连衣裙（复用 `E4_dress_floral`）→ 外套 + 内搭 + 裤子（新增 `slim_outerwear_combo`）。

- 验收横排图：`img/cloud/s14_acceptance_slim.webp`；人脸局部：`img/cloud/s14_faces_slim.webp`
- 高清单图：`s14_full_slim_v9.jpg`、`s14_full_slim_tee_jeans.png`、`s14_full_slim_sweater.png`、`s14_full_slim_dress.png`、`s14_full_slim_outerwear.png`

### 14.3 丰满（v9 full / apple）横向验收

从左到右：默认个人虚拟形象 → T恤 + 牛仔裤（复用 `E1_apple_jeans`）→ 针织衫 + 长裤（新增 `full_sweater`）→ 连衣裙（新增 `full_dress_floral`）→ 外套 + 内搭 + 裤子（新增 `full_outerwear_combo`）。所有新增调用第一参考图均为 `person_apple_front.jpg`，未使用上一次试穿图。

- 验收横排图：`img/cloud/s14_acceptance_full.webp`；人脸局部：`img/cloud/s14_faces_full.webp`
- 高清单图：`s14_full_full_v9.jpg`、`s14_full_full_tee_jeans.png`、`s14_full_full_sweater.png`、`s14_full_full_dress.png`、`s14_full_full_outerwear.png`

### 14.4 一次性标准个人形象候选（不采用）

候选对比图：`img/cloud/s14_candidate_compare.webp`；高清单图：`s14_full_slim_candidate.png`、`s14_full_full_candidate.png`。

| 候选 | 人脸/发型 | 身体轮廓 | 与标准人物一致性 | 结论 |
|---|---|---|---|---|
| `avatar_candidate_slim` | 脸型变窄、五官更真实、肤色变深，发际/发色变化 | 腰/臀/腿明显变宽，体型被标准化 | 与试穿标准图不是同一张脸 | ❌ 不采用 |
| `avatar_candidate_full` | 脸明显变瘦变尖，金色马尾变深色后束发，肤色变深 | 肩/胸/腰明显收窄 | 与试穿标准图不是同一张脸 | ❌ 不采用 |

一次性生成方案明显改变脸型和身体轮廓，违反“不得以牺牲身材保真为代价”，本轮否决。

### 14.5 调用台账与费用

| ID | 类型 | 人物参考 | 其余参考图 | 任务 ID | 状态 | 耗时 | 费用 | 输出 |
|---|---|---|---|---|---|---|---|---|
| `full_sweater` | 试穿：丰满针织衫 | `person_apple_front.jpg` | `garment_sweater.jpg` | `19cbf597-6a06-42c3-b8a5-2a53410063b6` | completed | 45.88 s | $0.03 | 843×1264 PNG |
| `full_dress_floral` | 试穿：丰满连衣裙 | `person_apple_front.jpg` | `garment_dress_floral.jpg` | `d999390b-9021-428b-b7c4-9c5b88f42e3b` | completed | 26.65 s | $0.03 | 843×1264 PNG |
| `slim_outerwear_combo` | 试穿：偏瘦外套组合 | `person_base_front.jpg` | 外套+tee+jeans | `f8968201-6676-4407-bdcb-f4fc3a6a30af` | completed | 44.94 s | $0.03 | 843×1264 PNG |
| `full_outerwear_combo` | 试穿：丰满外套组合 | `person_apple_front.jpg` | 外套+tee+jeans | `271ca811-b0af-4706-9e31-793766280913` | completed | 49.01 s | $0.03 | 843×1264 PNG |
| `avatar_candidate_slim` | 一次性形象候选 | `person_base_front.jpg` | 无 | `9ea297a0-8d85-4d99-ad4c-d3bf833b3338` | completed | 35.69 s | $0.03 | 843×1264 PNG（不采用） |
| `avatar_candidate_full` | 一次性形象候选 | `person_apple_front.jpg` | 无 | `5737eddf-d437-41bc-a9b5-5a379db43476` | completed | 35.68 s | $0.03 | 843×1264 PNG（不采用） |
| **合计** | 6 次 | — | — | — | 6/6 成功 | — | **$0.180** | 预算 $0.24，剩 $0.06 |

费用核对：PiAPI 余额 $3.351 → $3.171，差 $0.180，与每次 `usage.consume=300000`（$0.03）一致；无失败任务、无自动重试、未充值、未购会员、未调用其他付费模型。外套输入为 Wikimedia Commons `File:Blue tailored jacket.jpg`（作者 サフィル，CC BY-SA 4.0），转 RGB JPEG 后发布为 `/tryon-test/piapi/r3/garment_outerwear.jpg`（HTTP 200 image/jpeg，SHA256 一致）。脱敏记录：`reports/tryon-direction/cloud-data/piapi_r3_*`。

### 14.6 视觉一致性判断与修正方案（先提出，不直接上线）

- 可直观识别为同一个人（四套试穿之间）：偏瘦与丰满各自四套输出的人脸、发型、身形宽度、站姿、背景灯光和照片写实风格稳定；外套 + 内搭 + 裤子组合同时保留蓝色西装外套、白色印花T恤和牛仔裤。
- 存在问题：①虚拟形象页 Anny + Rocketbox 为 3D 虚拟人物风，云端试穿为照片写实风，画风差异明显；②身材差异仍被压缩；③一次性写实标准形象会改变脸与身材轮廓，不能作为统一人物资产。
- 修正方案（待负责人确认后开发）：
  1. 坚持唯一人物资产：所有页面共享 `avatar_version` 的 Anny + Rocketbox 标准渲染图；试穿始终以当前版本标准图作为第一参考图，禁止使用上一张试穿图作为下次输入。
  2. 在不改变脸型、发型、肩宽、胸腰臀轮廓和腿围前提下继续探索画风统一方案；任何候选写实化结果必须先通过同一人物跨四套服装视觉验收，否则不采用。
  3. 若暂不接受画风差异，先用界面文案明确区分「我的形象（3D 预览）」与「云端 AI 试穿（照片效果）」，说明是同一人物形象的两种呈现，待负责人验收后再恢复 `TRYON_ENABLED`。
  4. 缓存键绑定 `avatar_version`；参数修改后生成新版本并自动切换；历史结果保留并标注版本。
- 边界：只判断二维视觉上是否像同一个人，不宣称精确三围或真实尺码预测精度。本轮未修改正式网站业务逻辑、数据库或试穿入口，`TRYON_ENABLED = false`，未推送 main。

## 15. 基于真实日常照片的个人虚拟形象重建（2026-12-22）

路线调整：个人虚拟形象以用户上传的真实日常照片为主要人物来源，现有 Anny + Rocketbox 参数化人体作为辅助与备用方案；正式进入 Photo-Based Personal Avatar Reconstruction 阶段。保留 Nano Banana 2.1 为虚拟试穿主模型、Anny/clad-body/Rocketbox 及已有实验资产、唯一人物资产 avatar + avatar_version 约束与 TRYON_ENABLED = false；不再优化旧版三维人物外观/实时贴合/穿模。

本轮仅完成无需付费部分：新增付费调用 **0 次、费用 $0.00**；PiAPI 余额保持 **$3.171**，既有预算剩余 **$0.12**。工作区 `~/workspace/ai-wardrobe/research/v14-photo-avatar/`。

### 15.1 结论先行

| 项 | 本轮结论 |
|---|---|
| 合法测试素材 | 选定 2 名不同身材成年女性真实照片：偏瘦（灰底棚拍白衬衫黑打底裤）与丰满（Plus Size Model 室内红上衣牛仔外套黑裤），Wikimedia Commons CC BY 2.0。 |
| 素材缺口 | 未找到合规且同一人物的正面+侧面（+背面）真实全身照片集；不拼接不同人物。缺少侧面/背面的视角若由 AI 推测必须标注“AI 推测视角”。 |
| 方案 C 最小编辑 | 当前不可严格实现：Nano Banana 2.1 文档字段仅 prompt/image_urls/output_format/aspect_ratio/resolution，无 mask/mask_image/mask_url；本地颜色抠图偏瘦图有光晕/白衬衫粘连、丰满图完全失败；本机无可用人体分割模型。 |
| 方案 A 多图参考重建 | API 形态可行（image_urls 最多 14 张），但无遮罩/身份锁定参数，脸与身材是否保留需付费验证；本轮未执行。 |
| 方案 B 照片+Anny 几何参考 | Anny 渲染可作几何参考；PiAPI 无独立身份/几何字段，只能靠提示词与顺序；模型是否区分二者未验证，不得预设可行。 |
| 推荐 | 方案 A 为主线，方案 B 为辅助/校验；方案 C 等支持遮罩或批准本地分割模型后再评估。建议先批 4 个案例 A_slim/A_full/B_slim/B_full，共 4 次 × $0.03 = $0.12。 |
| 本轮付费调用 | 0 次，$0.00；未充值/购会员/调用其他模型。 |

### 15.2 测试素材及授权来源

| 人物 | 角色 | Commons 文件 | 作者 / 许可 | 分辨率 | 说明 |
|---|---|---|---|---|---|
| 偏瘦 slim | 正面全身（主） | `File:Woman in white Shirt and black pants on August 2009 01.jpg` | gcardinal from Norway / CC BY 2.0 | 1365×2048 | 灰底摄影棚；白长袖衬衫+黑腰带+黑七分打底裤+凉鞋；人脸来自同图裁剪 |
| 偏瘦 slim | 同场次备选（同一人） | `File:Woman in white Shirt and black pants on August 2009 02.jpg` | gcardinal from Norway / CC BY 2.0 | 2302×3453 | 同一模特/场次另一张，人脸发型服装一致；无侧面/背面同人照片 |
| 丰满 full | 正面全身（主） | `File:Plus Size Model.jpg` | Michael Oh / CC BY 2.0 | 2592×3888 | 室内礼堂走道；红上衣+牛仔夹克+黑裤+黑长靴；背景虚化有人，画面略暗轻微运动模糊；人脸来自同图裁剪；无侧面/背面同人照片 |

其他已调研未用：Jakayla B 系列（DSC07086/07180/07216，CC BY-SA 4.0，LaShawnda Jones）是同一人但均为半身/近景且与 Plus Size Model 不是同一人，禁止混用。两名人物均成年、许可明确、未使用未经授权社交媒体照片、未拼接不同人物、无私人用户照片上传或公开。

偏瘦预览：`img/cloud/s15_source_slim.webp`；高清 `s15_full_slim_source.jpg`、`s15_full_slim_face.jpg`。
丰满预览：`img/cloud/s15_source_full.webp`；高清 `s15_full_full_source.jpg`、`s15_full_full_face.jpg`。

### 15.3 本地预处理结果

本地 Pillow 仅做分辨率归一与人脸裁剪，不做美颜/瘦身/增高/丰胸/缩腰/身材类型改变；原图在 `out/source_photos/`，结果在 `out/preprocessed/`，未上传公开静态目录。

| 人物 | 原图 | 预处理正面 | 人脸裁剪 | Laplacian var | 背景 | 质量提示 |
|---|---|---|---|---|---|---|
| 偏瘦 | JPEG RGB 1365×2048 / 1,228,339 B | `person_slim_front_1024.jpg` 682×1024 / 144,411 B | `person_slim_face_512.jpg` 446×512 / 105,041 B（框 382,40,846,573） | 321.8 | 浅灰摄影棚，有渐变暗角；边框 RGB 标准差 [26.1,30.6,32.5] | 白衬衫与背景近色，颜色抠图光晕/粘连；无侧面背面 |
| 丰满 | JPEG RGB 2592×3888 / 3,261,568 B | `person_full_front_1024.jpg` 683×1024 / 244,371 B | `person_full_face_512.jpg` 488×512 / 85,988 B（框 777,388,1814,1477） | 90.9 | 复杂虚化室内背景；边框 RGB 标准差 [39.5,34.5,24.4] | 背景复杂、略暗且轻微模糊；人脸细节一般；颜色抠图失败；无侧面背面 |

### 15.4 三条路线可行性

- **方案 A（Nano Banana 多图参考重建）**：`nano-banana-2.1` 的 `image_urls` 最多 14 张、1K $0.03/张，可输入人脸+正面+可选侧面；一次调用融合多图、与下游试穿同模型同画风、无需本地模型。风险：可能美颜/改脸/瘦身/身材标准化；无身份锁定/遮罩，只能提示词约束；需付费验证。状态：待批准。
- **方案 B（真实照片 + Anny 几何参考）**：v9 渲染 `body_base_front.webp`（slim）、`body_apple_front.webp`（full/apple）可作几何参考；但 PiAPI 无独立“身份参考 vs 几何参考”字段，只能用顺序+提示词；模型可能复制 Anny 合成脸/画风或忽略几何参考。状态：几何素材已备，待批准；参考图 `img/cloud/s15_b_geometry_refs.webp`。
- **方案 C（保留原始像素最小编辑）**：Nano Banana 文档输入字段仅 prompt/image_urls/output_format/aspect_ratio/resolution，无 mask/mask_image/mask_url（文档内“mask”只出现在独立 Segment With Prompt API 工具链接）；本机无 rembg/opencv/mediapipe/transformers/segment_anything，缓存 human parser 依赖不全不可直接运行。本地颜色抠图尝试：偏瘦前景 0.730、半透明边缘 4.04%，但白衬衫粘连/光晕；丰满前景 0.850、半透明边缘 8.82%，背景残留、人物孔洞，**失败**；预览 `img/cloud/s15_local_cutout.webp`，高清 `s15_full_slim_cutout_attempt.jpg`、`s15_full_full_cutout_failed.jpg`。不能宣称严格局部编辑。

### 15.5 原始人物与候选对比（本轮无付费候选，不伪造）

本轮未调用 Nano Banana 生成候选形象，因此只展示真实原图、本地预处理、人脸裁剪与 Anny 备用/几何参考（不同人）；不伪造候选图。待生成后按同等口径补充：原图 vs 候选并排、人脸局部、归一化二维轮廓宽度对比（明确非精确三围测量）、五官/肤色/发型核查、是否自动美颜/身材标准化、基础服装自然度、能否作为下游试穿标准参考图。

### 15.6 下游试穿验证计划（待候选通过后）

1. 输入：验收通过的唯一候选形象（同一 avatar_version）作为每次换装第一人物参考；禁止使用上一次试穿结果继续换装。
2. 组合：每人 2 套共 4 次——上衣+裤子、连衣裙；偏瘦/丰满各 1 人。
3. 检查：同一人、画风统一、脸/发型/肤色/身材轮廓、服装贴合版型、额外鞋/配饰/异常裸露、视角保持。
4. 授权：仅用 Wikimedia Commons 公开许可服装；人物照片 CC BY 2.0 署名；私人照片不上公开静态站。
5. 费用：4 次 × $0.03 = $0.12，本轮未执行；需另行批准预算或调整顺序。

### 15.7 推荐方案（条件性）

- 主线：**方案 A**（人脸+正面+可选侧面+身体参数；缺失侧面/背面不强行补造新身份，若推测需标注）。
- 辅助/备用：**方案 B**，仅在 A 出现身材漂移时作为几何参考；若模型不能区分身份/几何参考或复制 Anny 脸则不用。
- 方案 C：在官方支持遮罩或批准安装并验证本地人体分割模型前暂不可用，不放入付费调用。
- 无照片备用入口：保留 Anny + Rocketbox 参数化人体路径，界面明确来源与版本。
- 待批最小付费实验：4 次 $0.12。

### 15.8 拟议付费实验矩阵（未执行）

| 编号 | 路线 | 人物 | 输入参考 | 次数 | 单价 | 小计 | 验收重点 |
|---|---|---|---|---|---|---|---|
| `A_slim` | A 多图重建 | 偏瘦 | `person_slim_face_512.jpg` + `person_slim_front_1024.jpg` + 身体参数文本 | 1 | $0.03 | $0.03 | 脸/发型/肤色/偏瘦轮廓；画风；基础服装 |
| `A_full` | A 多图重建 | 丰满 | `person_full_face_512.jpg` + `person_full_front_1024.jpg` + 身体参数文本 | 1 | $0.03 | $0.03 | 脸/卷发/深肤色/丰满轮廓；是否瘦身；去背景 |
| `B_slim` | B 照片+Anny 几何 | 偏瘦 | `person_slim_front_1024.jpg` + `body_base_front.webp` + 说明第一身份第二几何 | 1 | $0.03 | $0.03 | 是否区分身份/几何；是否复制 Anny 脸/画风 |
| `B_full` | B 照片+Anny 几何 | 丰满 | `person_full_front_1024.jpg` + `body_apple_front.webp` + 说明第一身份第二几何 | 1 | $0.03 | $0.03 | 丰满轮廓保留；是否误用 Anny 脸/发色；标准化 |
| **合计** | — | 2 人 | — | **4** | — | **$0.12** | 等于剩余预算，不突破 |

备选：下游试穿验证 4 次再需 $0.12；完整 8 次链路 $0.24 超出剩余 $0.12，需另行批准。本轮未执行任何付费调用，余额仍 $3.171。

### 15.9 正式产品创建流程设计

上传照片 → 照片质量检查（分辨率/清晰度/光照/单人/全身/遮挡/背景，失败给具体原因并保留输入）→ 输入身体参数（身高、体重必填或明确估计，胸腰臀可选，身材类型）→ 生成/标准化个人形象（优先方案 A；缺失侧面/背面标注 AI 推测；禁止默认美颜/瘦身/增高/丰胸/缩腰/改身材类型）→ 用户预览确认（原图 vs 候选：人脸局部、轮廓、全身；未确认不写入正式资产）→ 保存唯一 avatar_version（新版本递增，旧版本只读，缓存键含版本，历史试穿标版本）→ 虚拟试穿（第一参考图固定当前版本标准形象，禁止链式使用上次试穿结果）。保留不上传照片、仅参数化人体备用入口。

### 15.10 隐私与安全

- 本轮测试素材为公开许可 Commons 照片，仅存 WSL 工作区；未上传 GitHub/公开静态目录/第三方 API；无私人用户照片。
- 正式产品上线前必须落实：用户明示授权、图片处理政策与保留期限、HTTPS 加密传输、仅发送任务所需图片、日志不记录原图、用户可删除、API Key 只读环境变量。
- PiAPI 官方上传渠道沿用实测：`upload.theapi.app/api/ephemeral_resource` 对 hobbyist 返回 403（要求 Creator+）；Playground 上传接口用 API Key 返回 401（依赖浏览器会话）。产品需研究后端短期签名 URL（短 TTL、非公开索引）或未来计划允许时官方 ephemeral upload；禁止用公开静态目录托管私人照片。
- 若付费实验获批，公开许可测试素材可走公开 HTTPS URL，但报告中不得泄露 API Key 或私人照片地址。

### 15.11 预计费用与资源需求

| 项目 | 费用 / 资源 | 说明 |
|---|---|---|
| 本轮已完成 | $0.00（0 次） | 调研、素材、预处理、抠图尝试、报告 |
| PiAPI 余额 | $3.171 | 未变；未充值/购会员 |
| 剩余既有预算 | $0.12 | 原 $0.30 已用 $0.18 |
| 最小付费实验 A/A/B/B | $0.12（4×$0.03） | 需批准 |
| 下游试穿验证 2 人×2 套 | $0.12（4×$0.03） | 需追加预算或二选一 |
| 完整 8 次链路 | $0.24 | 超出剩余 $0.12，需追加批准 |
| 本地预处理 | CPU 秒级，无 GPU | Pillow/NumPy 离线 |
| 方案 C 本地分割模型 | 需先批准新依赖 | 按后端依赖规矩询问；需评估大小/内存/边缘质量 |

脱敏记录：工作区 `out/research_plan.json` 及 `reports/tryon-direction/cloud-data/photo_avatar_*`。

### 15.12 本轮边界声明

不付费、不生成候选、不做下游试穿；不伪造候选图或计费；未改生产数据库、未恢复试穿入口、`TRYON_ENABLED = false`、未推 main、未上线新功能；不宣称二维轮廓或文字参数为精确三围测量；不宣称 Nano Banana 支持遮罩或严格局部编辑。下一步由负责人审阅无需付费结果后决定是否批准 15.8 的 4 次最小矩阵。

## 16. 面向亚洲女性的照片驱动参数化三维人体建模技术调研（2026-12-22）

本轮仅做技术调研、开源代码审查、现有模型检查与无需付费的本地验证；不批准上一轮 A/A/B/B 四次付费实验。最终产品仍用 Nano Banana 2.1 做二维试穿；三维人体建模只用于建立用户参数几何、从照片估计形态、用实测参数修正、生成同人正/侧/背几何参考、辅助写实形象重建与提供身材约束。不恢复旧版实时三维服装贴合，不研究 Cloth Lab/服装网格变形/布料物理仿真。新增付费调用 **0 次、$0.00**；余额保持 **$3.171**，剩余预算 **$0.12**；`TRYON_ENABLED = false`；未改生产数据库/正式网站业务逻辑/未推 main。工作区 `~/workspace/ai-wardrobe/research/v15-asia-body/`。

### 16.1 结论先行

| 问题 | 结论 |
|---|---|
| Anny 是否可保留 | 有条件保留：代码 Apache-2.0、MPFB2 数据 CC0-1.0 可商用；11 phenotype + 254 local-change（20 个 measure 参数）；可微可连续拟合。但旧 v9 只启用默认 6 个 phenotype（未用 asian/caucasian/african/cupsize/firmness），五种身材仅是手工 local-change 组合、非亚洲测量标定。需重新标定和参数优化。 |
| 参数化模型比较 | SMPL-Body CC BY 4.0 但 SMPL-Model 学术非商用/商业需 Meshcapade；SMPL-X 严格非商用；STAR 商用条款未核实；MakeHuman/MPFB 源码 GPL/AGPL 仅作离线资产；**Anny 是当前唯一代码/核心数据均可商用且可微语义控制的候选**。 |
| 照片估计方法 | SHAPY/HMR/SMPLer-X 估计 SMPL(-X) 形态且多依赖非商用模型；PIFuHD/ICON/ECON 恢复穿衣表面而非裸体围度。必须区分 A形态参数 / B穿衣表面 / C姿态 / D真实尺寸；照片单目不能当精确测量。 |
| 亚洲人体数据 | GB/T 10000-2023 现行（2023-08-06 发布，2024-03-01 实施），正文版权受限；Size Korea 第8次（2020–24）公开 8 次 3D 标准人体 OBJ/PLY/STL，条款允许研发/产品设计但禁转售；AIST 1991-92（青年204女/217男，老年50/50）、1997-98（318人）、2003 HQL（97人，含体表网格）需申请个体数据、商用条款未确认；SizeChina 仅头面部；ANSUR II/CAESAR 仅国际对照。 |
| 测试素材 | Commons 有亚洲成年女性候选（韩国全身1、上海群像1、香港半身1），但没有同人正面+侧面+背面合规全身多视角集；不拼接不同人物、不自行凭外貌断族裔、不使用社媒未授权图。 |
| 推荐路线 | 路线 A：亚洲人体数据重新标定 Anny 为主线；路线 C（照片估计形态+用户实测修正）为后续交互初始化方向，但缺完全可商用估计器；B/D 暂不做主线。 |
| 付费调用 | 0 次，$0.00。 |

### 16.2 亚洲人体测量数据来源

| 来源 | 年份/状态 | 样本 | 地区/年龄 | 方法与项目 | 3D 网格 | 公开下载 | 授权 |
|---|---|---|---|---|---|---|---|
| GB/T 10000-2023 中国成年人人体尺寸（openstd.samr.gov.cn） | 现行；2023-08-06 发布，2024-03-01 实施；代替 GB/T 10000-1988、GB/T 13547-1992；TC7 归口 | 官方摘要页未列样本量（正文未公开，不编造） | 中国成年人 | 人体尺寸标准/百分位 | 无公开3D | 标准信息/在线预览，正文需购买 | 正文版权受限，引用需合规 |
| GB/T 1335.2-2008 服装号型 女子 | 现行；2008-12-31 发布，2009-08-01 实施 | 见正文 | 中国成年女性号型 | 服装号型，不是3D数据库 | 无 | 正文需购买 | 号型参考 |
| Size Korea 第8次（2020–24） | 5 年度调查 | 20–69岁 5,092人（男2,319/女2,773）；70–84岁1,015；轮椅338 | 韩国，3地区 | 直接测量137项+3D全身扫描 | ✅ 8次3D标准人体 OBJ/PLY/STL | 官网注册/同意条款下载 | 须注明来源；禁向其他法人/个人出售；允许盈利/非盈利/研究/开发；接受主管部门调查 |
| AIST 1991-92 | 1991-92测量 | 青年18-29岁 男217/女204；60+ 男50/女50 | 日本（东京学生/筑波周边） | Martin计测；男251/女254项 | 无全身3D | 统计量免申请；个人数据Excel邮件申请+同意书 | 申请制，商用未确认 |
| AIST 1997-98 / 2003 HQL | 1997-98 / 2003 | 1997-98：318人（男110/女107青年、男51/女50老年）；2003：97人 | 日本 | 49项 / 91项+点云+标志点+体表多边形+躯干同源模型 | 2003 HQL 有体表/躯干网格 | 统计量公开；个体/网格申请 | 申请制，商用未确认 |
| SizeChina（PolyU） | 2004-2008 | 约2,000人（WDO称3D档案1,700+扫描） | 中国六省市 | 高分辨率头面部3D扫描 | 头面部，不是全身 | 非开放，商业授权向PolyU申请 | 需授权 |
| ANSUR II（国际对照） | 2010-12调查，2017公开 | 6,068美军（男4,082/女1,986） | 美国军人 | 93项测量 | 无 | 公开 | 国际对照，不代表亚洲女性 |
| CAESAR（国际对照） | 1998-2000 | 约2,400欧美平民 | 欧美 | 3D扫描+测量 | 全身3D | 商业付费（SAE J3087/CAESAR） | 付费商业授权 |

不得拼接不同数据集均值成虚构标准；不得把群体差异当个人固定特征。

### 16.3 参数化人体模型比较

| 模型 | 原理/参数 | 亚洲重标定/连续拟合 | 三视角/运行 | 授权 | 算力/磁盘 | 结论 |
|---|---|---|---|---|---|---|
| **Anny**（NAVER 0.6.2，arXiv:2511.03589） | MakeHuman拓扑PyTorch可微；11 phenotype（默认6）+254 local changes（20 measure-*）；AnnyInverter/ShapeDistribution | ✅ 可微，autograd/Inverter拟合，可用亚洲目标损失；无需重训可约束 | 同网格三视角；Python CPU；浏览器需导出GLB/后端 | 代码 Apache-2.0；MPFB2数据 CC0-1.0；smplx拓扑非商用不用 | 加载4.65s、峰值383MB、包108MB | ✅ 首选 |
| SMPL | 线性blend skining；shape β+pose；无直接围度语义 | 需扫描重标定/回归 | Python/浏览器转GLB | SMPL-Body CC BY 4.0；SMPL-Model 学术非商用、商业需Meshcapade；有专利声明 | 小模型、CPU | ⚠️ 授权成本 |
| SMPL-X | SMPL+手+表情 | 同上 | 同上 | 严格非商用科研许可；商用需Meshcapade | 中 | ❌ 不可直接用产品 |
| STAR（ECCV2022） | SMPL替代；稀疏pose correctives+BMI shape-dependent；+10k扫描；gender-neutral | 可拟合，未直接围度语义 | Python多视角 | 注册许可，商用未核实 | 较紧凑，需下载权重 | ⚠️ 待核实授权 |
| MakeHuman/MPFB | MakeHuman资产+MPFB插件；Anny数据源 | 离线网格；无原生PyTorch梯度 | Blender离线 | 源码GPLv3/AGPL；资产CC0 | Blender较重 | ⚠️ 离线备用 |

官方示例图：`img/cloud/s16_anny_official.webp`（Anny teaser，2025/2026展示连续年龄/体型/姿态）、`s16_star_official.webp`（STAR项目页pose-corrective示意）。

### 16.4 现有 Anny 检查与本地验证

- 当前 v9 <code>DEFAULT_PHENO</code> 传了 asian=0.5/caucasian=0.5/cupsize=0.35，但 <code>anny.Anny(phenotypes='default')</code> 默认只启用 6 个 phenotype（gender/age/muscle/weight/height/proportions），**asian/caucasian/african/cupsize/firmness 默认被排除**：实测 default vs all(default值) 最大顶点差 18.95 mm；旧测量值 165.4/88.1/76.5/88.2/38.8 与 asian .5/cauc .5 相符，说明旧 v9 实际到底层只是 6 参数模型。`phenotypes='all'` 下 asian=1/cauc=0 会改变身高/围度（见下表），但是否将所有亚洲女性固定 asian=1 不合理，需要逐人标定。
- 可用 local changes（部分实测）：`measure-bust-circ-incr` 0.5→bust 88.1→96.8；`measure-waist-circ-incr` 0.3→waist 76.5→79.5；`hip-scale-horiz-incr` 0.3→hip 92.0；`hip-scale-depth-incr` 0.3→hip 91.4/thigh 51.6；`measure-shoulder-dist-incr` 0.3→肩 40.2；`measure-upperleg-height-incr` 0.3→身高 168.5；`torso-scale-horiz-incr` 0.3→bust 91.0/shoulder 40.7；`torso-scale-depth-incr` 0.3→bust 90.9/waist 77.2。完整 254 参数清单见 `anny_parameter_inventory.json`。
- cupsize/firmness：默认构造未启；`phenotypes='all'` 下 cupsize 0.35 vs 0.5 顶点差 0.0，需后续排查，不能假定有效。
- 连续拟合演示（本地 CPU）：Anny 三角拓扑+Anthropometry height/waist，Adam 30 步从 (156.3,72.8) 到 (160.7,61.7) 目标 (160,62)，约 14.3 s（加载 6.15 s 后迭代约 8 s）。
- 结论：**保留 Anny 作底层几何，重新标定/多目标优化提高亚洲人群适用性；弃用“偏瘦=body_base/丰满=body_apple”真实照片映射。**
- 本地图：`img/cloud/s16_anny_five_local.webp`、`s16_anny_independent_local.webp`；实测数据 `anny_param_sensitivity.json`。

### 16.5 照片估计人体形态方法

| 方法 | 类别 | 原理 | 代码/链接 | 限制 | 授权 |
|---|---|---|---|---|---|
| SHAPY | A形态参数(+C姿态) | 单图回归SMPL度量体型+语义属性 | shapy.is.tue.mpg.de / github.com/muelea/shapy | 依赖SMPL、宽松衣物/遮挡误差 | 研究许可，商用MPI；SMPL非商用 |
| HMR/4DHumans | A+C | 单帧/视频SMPL参数 | github.com/shubham-goel/4D-Humans | shape偏平均、无绝对尺度 | 代码MIT，SMPL非商用 |
| SMPLer-X | A+C | 大规模预训练 | github.com/MotrixLab/SMPLer-X | 权重/GPU；依赖SMPL(-X) | SMPL(-X)非商用 |
| PIFuHD | B穿衣表面 | 多级像素对齐隐式函数 | github.com/facebookresearch/pifuhd | 非裸体围度、无尺度 | CC BY-NC 4.0 |
| ICON | B+A引导 | 前后法线+occupancy表面 | icon.is.tue.mpg.de | 穿衣表面、依赖SMPL(-X) | MPI研究许可 |
| ECON | B+SMPL-X | 显式穿衣人体 | econ.is.tue.mpg.de | 衣服外表面，非裸体围度；GPU | MPI研究许可 |
| AnnyInverter | A（Anny参数）+C | 目标网格→phenotype/pose拟合 | Anny包内 examples/anny_inverter.py | 需先有目标网格 | Apache-2.0/CC0 |

官方图：`img/cloud/s16_shapy_official.webp`、`s16_icon_official.webp`、`s16_pifuhd_official.webp`。宽松衣物、遮挡、角度、透视会显著影响单目估计；自动输出须标注“初步估计，待用户确认”。

### 16.6 新人体实验矩阵（只设计）

- M1 同身高160cm/体重55kg，不同胸腰臀比例：沙漏倾向84/66/90、矩形84/76/90、梨型84/70/98。
- M2 同三围84/70/90，不同身高152/160/168 cm。
- M3 同身高160、同三围，不同腿长/躯干比例（短躯干长腿/中等/长躯干短腿）。
- M4 同腰72，不同肩宽与臀宽（窄窄/宽窄/窄宽/宽宽）。
- M5 胸/腰/臀分别独立 +6 cm。
- M6 同正面宽度、不同侧面厚度（浅/标准/厚）。
- M7 苹果/梨/沙漏/矩形/倒三角五类型（固定身高体重服装）。
- 参数取值须来自实际人体数据或明确几何约束，不拼接不同数据集均值；先本地 Anny 数值测量，后考虑 Nano Banana 试穿验证。

### 16.7 亚洲测试素材与缺口

候选（Wikimedia Commons）：
- 韩国成年女性全身：`File:0924 예인 r.jpg`，CC BY-SA 4.0，woolliment，仅单张正面全身（户外布景，非标准棚拍，缺侧背）。
- 上海街头促销模特群像：`File:20090823 Promocja Samsunga na ulicy Szanghaju 0930 3933.jpg`，CC BY-SA 4.0，Jakub Hałun，多人同框不采用。
- 香港女性：`File:A Woman in Hong Kong.jpg`，CC BY 2.0，Pingz Man，半身不用于全身形态。
- 日本女照明设计师：`File:Akari-Lisa Ishii.jpg`，CC BY-SA 4.0，半身不适用。

缺口：无同一人物、明确许可、成年亚洲女性、正面+侧面+背面全身多视角集；不拼接不同人、不使用未授权社交媒体照片、不凭外貌断族裔（人群归属只依据 Commons 分类/文件说明）。后续需志愿者知情同意标准拍摄或合法素材委托。图：`img/cloud/s16_asia_candidates.webp`，高清 `s16_asia_test_candidates.jpg`。

### 16.8 四条路线比较与推荐

| 路线 | 身材控制 | 人脸/身份 | 多视角 | 部署 | 算力 | 开发 | 授权 | Nano Banana 兼容 |
|---|---|---|---|---|---|---|---|---|
| A 亚洲数据重标定 Anny | 高（可微语义参数，需解耦/标定） | 需照片/Nano参考承担脸 | 同网格天然一致 | 中 | CPU 加载4.6s/383MB，拟合秒-分钟 | 中 | ✅ Apache/CC0 | ✅ 输出正侧背几何参考 |
| B SMPL/X+亚洲拟合 | 高但不可解释、需重标定 | 需照片参考 | 同网格一致 | 中高 | CPU/GPU+权重 | 高 | ❌ SMPL-X非商用；SMPL复杂/专利 | 中 |
| C 照片估计+实测修正 | 中（单目误差大+用户修正） | 照片提供线索 | 侧背为推测 | 高 | 现成SOTA需GPU/大权重 | 高 | ⚠️多依赖SMPL非商用，缺完全可商用估计器 | 可作A初始化 |
| D 照片直接重建+参数拟合 | 低–中（穿衣表面非裸体三围） | 保留外形但含衣物 | 背面靠推断 | 高 | GPU分钟级 | 高 | ❌ 非商用研究许可 | 差 |

推荐：**主线 A**；C 作为后续交互初始化方向（需解决授权/可商用估计器）；B 仅在明确商业授权且 A 不足时评估；D 不推荐。旧 Anny+Rocketbox 渲染保留无照片备用入口与几何参考。

### 16.9 后续最小验证计划

1. V1（$0）：本地 Anny 多目标参数拟合脚本 + M1–M7 几何矩阵（目标围度/身高/肩宽/腿长比），评估误差与参数耦合（不宣称真实测量精度）。
2. V2（$0，需按条款注册/署名）：用 Size Korea 第8次 3D 标准形态或合法中国/日韩女性测量案例对照 Anny，判断默认参数覆盖度与是否需调整 asian 先验/权重；不拼接多数据均值。
3. V3（需预算批准）：Nano Banana 2.1 下游验证，用同一候选几何参考+真人照片试穿上衣裤子/连衣裙；当前剩余$0.12仅够4次，须批准。
4. V4（后续研究）：评估可商用单目形态估计器或自训轻量模型，结合用户实测参数修正。

### 16.10 算力、磁盘、时间与费用

- 本轮付费：**$0.00（0 次）**；PiAPI 余额 $3.171，剩余预算 $0.12。
- 已有依赖：anny 108 MB、torch 827 MB、clad_body 816 KB；未安装新依赖、未下载大型权重。
- 本地实测：Anny 加载 4.65 s、峰值 RSS 383 MB；三角拓扑 13,717 顶点；autograd 30 步演示 14.3 s；纯 CPU（无 GPU）。
- 磁盘可用约 910 GB；临时文件都在 WSL 工作区。
- V1/V2 后续本地开发约 2–4 工作日；V3 每次 Nano Banana $0.03，4 次 $0.12；路线 C/D 需外权重（数百 MB–数 GB）+GPU+授权，未解决前不进入产品。

### 16.11 边界与留档

未执行付费调用；未安装大型依赖/下载大型权重；未改生产数据库/正式网站业务逻辑；未推 main；`TRYON_ENABLED = false`。数据副本：`reports/tryon-direction/cloud-data/asia_anthropometry_sources.json`、`asia_models_and_methods_research.json`、`anny_parameter_inventory.json`、`anny_param_sensitivity.json`、`asia_body_experiment_matrix.json`。

## 17. 亚洲女性参数化人体标定与个性化三维人体建模验证（2026-12-23）

> 本轮建立可运行、可测量、可重复的个性化三维人体建模系统。新增付费 API 调用 0 次；未修改生产数据库/正式网站业务逻辑；TRYON_ENABLED=false；未推送 main。所有结论为 Anny 合成网格的工程验证，非医学级人体测量承诺。

### 17.1 基线

- Git HEAD `75524016f04f` 分支 `mvp/two-day` 干净；Anny 0.6.2 / clad-body 0.6.1 / torch 2.16.0+cpu；v9 资产 61 文件哈希见 `s17_baseline_record.json`；工作区 `~/workspace/ai-wardrobe/research/v16-asia-body-fitting/`。

### 17.2 数据与字段字典

实际取得 AIST 1991-92 女性 18–29 岁边际统计（GIF 表 123 张）。未取得 GB/T 10000-2023 / Size Korea（401 未登录）等。

| 指标 | 统一字段 | AIST ID | N | 均值 | SD | P5 | P50 | P95 | Min–Max |
|---|---|---|---|---|---|---|---|---|---|
| 身高 | `height_cm` | B1 | 203 | 159.13 | 5.30 | 151.12 | 158.80 | 169.51 | 144.6–173.5 |
| 体重 | `weight_kg` | N1 | 203 | 52.60 | 6.22 | 44.70 | 51.60 | 63.00 | 40.1–87.8 |
| 胸围（静时，女性无胸罩） | `bust_cm` | F5-2 | 203 | 83.30 | 4.98 | 76.01 | 83.10 | 91.99 | 74.5–106.2 |
| 腰围（肋弓下缘-髂嵴中点） | `waist_cm` | F10 | 202 | 65.79 | 5.06 | 58.90 | 64.90 | 74.90 | 54.1–88.0 |
| 最小腰围（最小幅位） | `min_waist_cm` | F11 | 202 | 64.22 | 4.73 | 58.11 | 63.05 | 71.78 | 53.9–84.5 |
| 臀围（臀部最突出） | `hip_cm` | F14 | 203 | 89.84 | 4.27 | 84.02 | 89.20 | 96.48 | 79.0–104.6 |
| 肩峰幅（肩宽，卡尺） | `shoulder_breadth_cm` | D7 | 202 | 35.88 | 1.42 | 33.50 | 35.80 | 38.20 | 31.9–40.2 |
| 臀幅（髋最大宽） | `hip_breadth_cm` | D6 | 201 | 33.07 | 1.62 | 30.60 | 33.10 | 35.90 | 28.6–37.3 |
| 腰幅 | `waist_breadth_cm` | D8 | 201 | 23.55 | 1.59 | 21.40 | 23.20 | 26.20 | 18.0–28.0 |
| 腰厚（前後径） | `waist_depth_cm` | E3 | 202 | 16.62 | 1.62 | 14.51 | 16.40 | 19.70 | 13.1–22.2 |
| 大腿围 | `thigh_cm` | F17 | 202 | 52.79 | 3.63 | 47.22 | 52.80 | 59.09 | 44.3–67.9 |
| 膝围 | `knee_cm` | F19 | 201 | 34.54 | 1.66 | 32.20 | 34.50 | 37.70 | 31.1–40.0 |
| 小腿最大围 | `calf_cm` | F20 | 203 | 33.81 | 2.14 | 30.71 | 33.60 | 37.00 | 29.3–42.5 |
| 踝最小围 | `ankle_cm` | F21 | 203 | 20.44 | 1.17 | 19.00 | 20.50 | 22.30 | 17.7–24.0 |

| 统一字段 | 定义 | 单位 | 来源字段（AIST） |
|---|---|---|---|
| `height_cm` | stature / 身長; floor to vertex (B1) | cm | AIST B1 (mm/10) |
| `weight_kg` | body weight (N1) | kg | AIST N1 |
| `bust_cm` | chest circumference at nipple height, quiet respiration, female measured without bra (F5-2) | cm | AIST F5-2 (mm/10) |
| `waist_cm` | torso waist circumference at midpoint between lowest rib and iliac crest (F10) | cm | AIST F10 (mm/10) |
| `min_waist_cm` | minimum abdominal circumference (F11) | cm | AIST F11 |
| `hip_cm` | buttock circumference at most posterior protrusion (F14) | cm | AIST F14 (mm/10) |
| `shoulder_breadth_cm` | biacromial breadth between acromion points, caliper (D7) | cm | AIST D7 (mm/10) |
| `hip_breadth_cm` | hip breadth at widest point (D6) | cm | AIST D6 |
| `waist_breadth_cm` | waist breadth at minimum waist (D8) | cm | AIST D8 |
| `waist_depth_cm` | waist depth (front-back) at minimum waist (E3) | cm | AIST E3 |
| `thigh_cm` | thigh circumference at maximum bulge perpendicular to long axis (F17) | cm | AIST F17 (mm/10) |
| `knee_cm` | knee circumference at patella centre (F19) | cm | AIST F19 |
| `calf_cm` | maximum calf circumference (F20) | cm | AIST F20 |
| `ankle_cm` | minimum ankle circumference (F21) | cm | AIST F21 |
| `leg_length_cm` | NOT directly published in acquired tables; inseam/crotch height not in AIST F-groups used; missing | cm | missing |
| `torso_length_cm` | NOT directly published in acquired tables; missing | cm | missing |

| 来源 | 链接 | 实际访问结果 | 本轮处理 |
|---|---|---|---|
| GB/T 10000-2023 中国成年人人体尺寸 | `https://openstd.samr.gov.cn/bzgk/gb/std_list?p.p2=GB%2FT%2010000` | abstract only; standard text copyrighted/not publicly downloadable; no numeric tables on official abstract; not purchased | no numeric values acquired |
| GB/T 1335.2-2008 服装号型 女子 | `https://openstd.samr.gov.cn/bzgk/gb/std_list?p.p2=GB%2FT%201335.2-2008` | metadata only; no numeric tables acquired | no numeric values acquired |
| Size Korea 8th survey report/data | `https://sizekorea.kr/human-info/meas-report?measDegree=8 ; https://sizekorea.kr/human-info/meas-report/download` | public pages accessible over HTTPS with relaxed CA verification; report/data download endpoint returns HTTP 401 Unauthorized without login; 3D shape download requires login/terms acceptance | NOT acquired; registration not performed (report to owner before registering) |
| AIST 1991-92 Anthropometric Database public statistics | `https://www.airc.aist.go.jp/dhrt/91-92/index.html ; https://www.airc.aist.go.jp/dhrt/91-92/data/list.html` | public web pages and GIF statistics tables downloaded without application (123 tables in out/data/aist_gif/) | young adult female marginal summary statistics used for Method C partial prior |
| AIST individual data package | `https://www.airc.aist.go.jp/dhrt/91-92/index.html#section4` | free but requires email application, questionnaire and consent form | NOT requested (requires owner approval to submit application) |
| SizeChina | `https://www.sizechina.com/` | commercial license (PolyU); not acquired | head/face only; not relevant to body geometry |
| AIST 1997-98 / 2003 HQL | `https://www.airc.aist.go.jp/dhrt/97-98/index.html` | individual data application; 2003 HQL page unreachable (HTTP 500) during probe; not acquired | no numeric values acquired |

### 17.3 Anny 参数能力

- gender: 0=male 1=female（实测）。旧 v9 DEFAULT_PHENO gender=0 实际为男性端。
- race 为归一化权重；旧 default 模型等价 1/3 each。cupsize/firmness 仅在 gender=1 生效（0→1 胸围 68.5→87.2 cm）。
- local changes +0.3 时 221/254 顶点位移>1 mm；尺寸主控见下表。

| local change（+0.3） | 最大顶点位移 mm | 主要尺寸变化 cm |
|---|---|---|
| `measure-hips-circ-incr` | 13.7 | hip +5.29; thigh +3.57; hip_width +1.71; hip_depth +1.37; pelvis_width +1.71 |
| `hip-scale-horiz-incr` | 11.2 | waist +1.73; hip +3.83; thigh +1.72; waist_width +0.96; waist_depth +0.14; hip_width +2.15; pelvis_width +2.15 |
| `upperlegs-height-incr` | 32.1 | height +3.11; bust -1.22; shoulder_width +1.47; thigh -1.43; leg_length +1.56; torso_length +1.56; bust_width -0.34; bust_depth -0.26; waist_depth +0.11; hip_width -0.06; pelvis_width -0.06 |
| `measure-upperleg-height-incr` | 32.1 | height +3.11; bust -1.22; shoulder_width +1.47; thigh -1.43; leg_length +1.56; torso_length +1.56; bust_width -0.34; bust_depth -0.26; waist_depth +0.11; hip_width -0.06; pelvis_width -0.06 |
| `hip-scale-depth-incr` | 19.9 | waist +1.53; hip +2.99; thigh +3.24; waist_depth +1.19; hip_depth +1.89 |
| `torso-trans-up` | 30.0 | height +3.00; bust -1.14; shoulder_width +1.42; thigh -0.14; torso_length +3.00; bust_width -0.33; bust_depth -0.24; hip_width +0.08; hip_depth -0.11; pelvis_width +0.08 |
| `torso-scale-vert-incr` | 30.8 | height +3.08; bust -0.73; waist -0.06; shoulder_width +1.46; leg_length +0.14; torso_length +2.94; bust_width -0.22; bust_depth -0.13; waist_depth +0.06; hip_width +0.07; hip_depth -0.09; pelvis_width +0.07 |
| `measure-bust-circ-incr` | 13.2 | bust +5.07; waist +0.30; bust_width +1.74; bust_depth +1.67; waist_width +0.09 |
| `torso-scale-horiz-incr` | 10.3 | bust +2.73; waist +1.21; shoulder_width +2.05; bust_width +1.62; waist_width +0.78; waist_depth -0.14 |
| `l-lowerleg-scale-vert-incr` | 26.6 | height +2.50; bust -0.86; shoulder_width +1.21; thigh -0.12; leg_length +2.50; bust_width -0.27; bust_depth -0.16; hip_width +0.09; hip_depth -0.13; pelvis_width +0.09 |
| `r-lowerleg-scale-vert-incr` | 26.6 | height +2.50; bust -0.86; shoulder_width +1.21; thigh -0.12; leg_length +2.50; bust_width -0.27; bust_depth -0.16; hip_width +0.09; hip_depth -0.13; pelvis_width +0.09 |
| `measure-waisttohip-dist-incr` | 22.8 | height +2.28; bust -0.76; shoulder_width +1.12; thigh +0.92; leg_length +1.14; torso_length +1.14; bust_width -0.24; bust_depth -0.13; hip_width -0.06; pelvis_width -0.06 |
| `neck-scale-vert-incr` | 16.1 | height +1.61; bust -0.75; shoulder_width -4.88; thigh -0.08; bust_width -0.24; bust_depth -0.13 |
| `measure-lowerleg-height-incr` | 24.3 | height +2.43; bust -0.83; shoulder_width +1.18; thigh -0.11; leg_length +2.43; bust_width -0.26; bust_depth -0.15; hip_width +0.08; hip_depth -0.12; pelvis_width +0.08 |
| `lowerlegs-height-incr` | 24.3 | height +2.43; bust -0.83; shoulder_width +1.18; thigh -0.11; leg_length +2.43; bust_width -0.26; bust_depth -0.15; hip_width +0.08; hip_depth -0.12; pelvis_width +0.08 |
| `torso-scale-depth-incr` | 10.1 | bust +2.94; waist +1.75; bust_depth +1.62; waist_depth +1.25 |
| `measure-underbust-circ-incr` | 7.8 | bust +2.30; waist +2.21; bust_width +0.81; bust_depth +0.65; waist_width +0.92; waist_depth +0.45 |
| `measure-waist-circ-incr` | 8.4 | bust -1.30; waist +2.86; bust_width -0.36; bust_depth -0.24; waist_width +0.45; waist_depth +1.54 |
| `measure-napetowaist-dist-incr` | 24.0 | height +2.34; bust -0.46; shoulder_width +1.15; leg_length +0.08; torso_length +2.24; bust_width -0.17; hip_width -0.07; pelvis_width -0.07 |
| `torso-vshape-incr` | 8.0 | bust +1.27; waist -0.66; shoulder_width +1.60; bust_width +1.15; waist_width -0.63 |
| `forehead-scale-vert-incr` | 11.4 | height +1.14; shoulder_width -3.15; thigh -0.05; waist_depth +0.11; hip_width +0.08; hip_depth -0.11; pelvis_width +0.08 |
| `stomach-pregnant-incr` | 29.4 | waist +2.81; waist_depth +1.85 |
| `forehead-nubian-incr` | 17.7 | height +1.03; bust -0.10; shoulder_width -2.87; bust_width -0.05; waist_depth +0.10; hip_width +0.10; hip_depth -0.13; pelvis_width +0.10 |
| `head-trans-up` | 9.0 | height +0.90; bust -0.21; shoulder_width -2.50; bust_width -0.09; waist_depth +0.09; hip_width +0.11; hip_depth -0.16; pelvis_width +0.11 |
| `measure-neck-height-incr` | 9.0 | height +0.90; bust -0.21; shoulder_width -2.50; bust_width -0.09; waist_depth +0.09; hip_width +0.11; hip_depth -0.16; pelvis_width +0.11 |

| measure-* local change（+0.3） | 最大顶点位移 mm | 已测尺寸变化 cm |
|---|---|---|
| `measure-upperarm-length-incr` | 20.9 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-upperarm-circ-incr` | 5.2 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-lowerarm-length-incr` | 19.8 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-ankle-circ-incr` | 3.8 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-wrist-circ-incr` | 2.8 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-calf-circ-incr` | 5.9 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-lowerleg-height-incr` | 24.3 | height +2.43; bust -0.83; shoulder_width +1.18; thigh -0.11; leg_length +2.43; bust_width -0.26; bust_depth -0.15; hip_width +0.08; hip_depth -0.12; pelvis_width +0.08 |
| `measure-upperleg-height-incr` | 32.1 | height +3.11; bust -1.22; shoulder_width +1.47; thigh -1.43; leg_length +1.56; torso_length +1.56; bust_width -0.34; bust_depth -0.26; waist_depth +0.11; hip_width -0.06; pelvis_width -0.06 |
| `measure-knee-circ-incr` | 6.1 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-thigh-circ-incr` | 6.4 | hip +0.60; thigh +0.21; hip_width +1.09; hip_depth -0.77; pelvis_width +1.09 |
| `measure-neck-circ-incr` | 3.2 | 对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度） |
| `measure-neck-height-incr` | 9.0 | height +0.90; bust -0.21; shoulder_width -2.50; bust_width -0.09; waist_depth +0.09; hip_width +0.11; hip_depth -0.16; pelvis_width +0.11 |
| `measure-underbust-circ-incr` | 7.8 | bust +2.30; waist +2.21; bust_width +0.81; bust_depth +0.65; waist_width +0.92; waist_depth +0.45 |
| `measure-napetowaist-dist-incr` | 24.0 | height +2.34; bust -0.46; shoulder_width +1.15; leg_length +0.08; torso_length +2.24; bust_width -0.17; hip_width -0.07; pelvis_width -0.07 |
| `measure-waisttohip-dist-incr` | 22.8 | height +2.28; bust -0.76; shoulder_width +1.12; thigh +0.92; leg_length +1.14; torso_length +1.14; bust_width -0.24; bust_depth -0.13; hip_width -0.06; pelvis_width -0.06 |
| `measure-shoulder-dist-incr` | 7.5 | bust +0.39; shoulder_width +1.49; bust_width +0.35 |
| `measure-hips-circ-incr` | 13.7 | hip +5.29; thigh +3.57; hip_width +1.71; hip_depth +1.37; pelvis_width +1.71 |
| `measure-waist-circ-incr` | 8.4 | bust -1.30; waist +2.86; bust_width -0.36; bust_depth -0.24; waist_width +0.45; waist_depth +1.54 |
| `measure-frontchest-dist-incr` | 6.8 | bust -0.71; bust_width -0.18; bust_depth -0.29 |
| `measure-bust-circ-incr` | 13.2 | bust +5.07; waist +0.30; bust_width +1.74; bust_depth +1.67; waist_width +0.09 |

### 17.4 测量验证

| 验证项 | 实测结果 |
|---|---|
| 重复性（同一顶点 3 次） | 最大差 0（精确确定）；重跑 forward 3 次差 0 |
| 对网格分辨率敏感性 | 1 次中点细分（13380→53514 顶点，26756→107024 面）：最大围度差 0.0000 cm |
| 姿态敏感性（上臂下放 15°） | 胸围 -0.39 cm，肩宽 -0.27 cm，腰/臀/大腿 0.00 |
| 姿态敏感性（上臂前伸 15°） | 胸围 +0.15 cm，肩宽 +0.32 cm |
| 姿态敏感性（大腿外展 10°） | 臀围 -2.54 cm，大腿围 -0.46 cm（腿外展改变水平截面形状） |
| 单位 | height_cm=176.863，直接由 z 范围×100 得到：True |
| 精确 vs 可微代理（16 组） | 最大差 cm：height_cm 0.00, bust_cm 1.99, waist_cm 0.41, hip_cm 1.09, shoulder_width_cm 0.09, thigh_cm 0.25, leg_length_cm 0.00, torso_length_cm 0.00 |
| 梯度检查（autograd vs 中心差分 eps=1e-3） | height: -654.09 vs -654.56 (rel 0.001)；weight: -112.53 vs -115.94 (rel 0.029)；muscle: 82.38 vs 48.75 (rel 0.690, 未通过)；asian: 58.98 vs 58.98 (rel 0.000)；measure-bust-circ-incr: -56.22 vs -56.22 (rel 0.000)；measure-waist-circ-incr: -28.99 vs -28.99 (rel 0.000)；measure-hips-circ-incr: -54.06 vs -54.06 (rel 0.000)；measure-shoulder-dist-incr: -17.07 vs -17.07 (rel 0.000) |
| 与 clad-body 独立实现交叉核对（同一网格） | clad-body: height_cm 176.86, bust_cm 91.08, waist_cm 75.58, hip_cm 100.74, shoulder_width_cm 38.96, thigh_cm 53.41, mass_kg 65.75；本模块: height_cm 176.86, bust_cm 92.11, waist_cm 71.62, hip_cm 101.35, shoulder_width_cm 39.98, thigh_cm 53.55 |

### 17.5–17.7 拟合、方法对照与矩阵

| 方法 | 执行案例数 | 全部已提供目标达标 | 平均耗时 s | 平均迭代次数 |
|---|---|---|---|---|
| Baseline A：v9 手工映射 | 32 | 4/32 (12.5%) | 11.2 s | 0.0 |
| Method B：Anny 可微拟合，无亚洲先验 | 32 | 21/32 (65.6%) | 12.7 s | 85.4 |
| Method C：Anny 可微拟合 + AIST 边际弱先验 | 32 | 29/32 (90.6%) | 12.8 s | 86.9 |
| Method C 直接联合优化（8 案例对照子集） | 8 | 8/8 (100.0%) | 8.7 s | 55.0 |

| 案例 | 组 | 来源类型 | 目标 cm | A | B | C | C 实测误差 cm | C 耗时 s |
|---|---|---|---|---|---|---|---|---|
| `M1_a_hourglass` | M1 相同身高、不同胸腰臀比例 | synthetic_controlled | height=160.0; bust=88.0; waist=64.0; hip=94.0; shoulder_width=37.0 | 未达标 | 达标 | 达标 | height +0.07; bust -0.21; waist -0.26; hip -0.08; shoulder_width +0.03 | 12.59 |
| `M1_b_rectangle` | M1 相同身高、不同胸腰臀比例 | synthetic_controlled | height=160.0; bust=88.0; waist=74.0; hip=94.0; shoulder_width=37.0 | 未达标 | 达标 | 达标 | height -0.04; bust -0.18; waist +0.66; hip -0.40; shoulder_width +0.18 | 13.28 |
| `M1_c_pear` | M1 相同身高、不同胸腰臀比例 | synthetic_controlled | height=160.0; bust=88.0; waist=69.0; hip=102.0; shoulder_width=36.0 | 未达标 | 未达标 | 达标 | height -0.05; bust -0.24; waist -0.04; hip +0.38; shoulder_width +0.03 | 13.77 |
| `M1_d_inverted` | M1 相同身高、不同胸腰臀比例 | synthetic_controlled | height=160.0; bust=94.0; waist=72.0; hip=90.0; shoulder_width=41.0 | 未达标 | 未达标 | 达标 | height -0.13; bust +1.44; waist -0.47; hip +0.57; shoulder_width +0.43 | 13.88 |
| `M2_h152` | M2 相同三围、不同身高 | synthetic_controlled | height=152.0; bust=84.0; waist=68.0; hip=92.0 | 未达标 | 达标 | 达标 | height +0.17; bust +0.89; waist -0.37; hip -0.22 | 12.04 |
| `M2_h160` | M2 相同三围、不同身高 | synthetic_controlled | height=160.0; bust=84.0; waist=68.0; hip=92.0 | 未达标 | 达标 | 达标 | height -0.02; bust +0.31; waist -0.46; hip -0.67 | 13.84 |
| `M2_h168` | M2 相同三围、不同身高 | synthetic_controlled | height=168.0; bust=84.0; waist=68.0; hip=92.0 | 未达标 | 达标 | 未达标 | height -0.03; bust +1.91; waist -0.64; hip -0.64 | 13.43 |
| `M3_short_torso_long_legs` | M3 相同身高、不同腿长/躯干比例 | synthetic_controlled | height=160.0; leg_length=80.0; torso_length=58.5 | 未达标 | 达标 | 达标 | height -0.08; leg_length +0.09; torso_length +0.28 | 10.48 |
| `M3_mid` | M3 相同身高、不同腿长/躯干比例 | synthetic_controlled | height=160.0; leg_length=77.0; torso_length=61.5 | 达标 | 达标 | 达标 | height -0.02; leg_length -0.10; torso_length -0.12 | 9.92 |
| `M3_long_torso_short_legs` | M3 相同身高、不同腿长/躯干比例 | synthetic_controlled | height=160.0; leg_length=74.0; torso_length=64.5 | 未达标 | 未达标 | 达标 | height +0.23; leg_length -0.39; torso_length -1.06 | 14.72 |
| `M4_narrow_shoulder_narrow_hip` | M4 相同腰围、不同肩宽/臀宽 | synthetic_controlled | height=160.0; waist=72.0; shoulder_width=34.0; hip=88.0 | 未达标 | 达标 | 达标 | height +0.05; waist -0.02; shoulder_width +0.13; hip +0.00 | 11.96 |
| `M4_wide_shoulder_wide_hip` | M4 相同腰围、不同肩宽/臀宽 | synthetic_controlled | height=160.0; waist=72.0; shoulder_width=42.0; hip=100.0 | 未达标 | 未达标 | 达标 | height +0.07; waist -0.98; shoulder_width -0.07; hip -0.01 | 14.49 |
| `M4_narrow_shoulder_wide_hip` | M4 相同腰围、不同肩宽/臀宽 | synthetic_controlled | height=160.0; waist=72.0; shoulder_width=34.0; hip=100.0 | 未达标 | 达标 | 达标 | height +0.00; waist +0.03; shoulder_width +0.49; hip +0.40 | 13.54 |
| `M4_wide_shoulder_narrow_hip` | M4 相同腰围、不同肩宽/臀宽 | synthetic_controlled | height=160.0; waist=72.0; shoulder_width=42.0; hip=88.0 | 未达标 | 达标 | 达标 | height +0.06; waist -0.45; shoulder_width +0.18; hip +0.91 | 13.04 |
| `M5_base` | M5 胸/腰/臀独立 ±6 cm | synthetic_controlled | height=160.0; bust=87.0; waist=69.0; hip=93.0 | 未达标 | 达标 | 达标 | height -0.03; bust -1.03; waist -0.23; hip -0.09 | 13.69 |
| `M5_bust_plus6` | M5 胸/腰/臀独立 ±6 cm | synthetic_controlled | height=160.0; bust=93.0; waist=69.0; hip=93.0 | 未达标 | 达标 | 达标 | height -0.05; bust -0.06; waist -0.57; hip +0.10 | 13.39 |
| `M5_waist_plus6` | M5 胸/腰/臀独立 ±6 cm | synthetic_controlled | height=160.0; bust=87.0; waist=75.0; hip=93.0 | 未达标 | 达标 | 达标 | height -0.06; bust -0.76; waist -0.42; hip -0.55 | 13.49 |
| `M5_hip_plus6` | M5 胸/腰/臀独立 ±6 cm | synthetic_controlled | height=160.0; bust=87.0; waist=69.0; hip=99.0 | 未达标 | 达标 | 达标 | height +0.05; bust -0.67; waist -0.45; hip -0.40 | 13.83 |
| `M6_shallow` | M6 相同正面宽度、不同侧面厚度 | synthetic_controlled | height=160.0; bust_width=28.0; waist_width=25.0; hip_width=35.0; bust_depth=18.5; waist_depth=14.5; hip_depth=18.0 | 未达标 | 达标 | 达标 | height +0.06; bust_width -0.25; waist_width -0.11; hip_width +0.37; bust_depth +0.10; waist_depth -0.36; hip_depth -0.53 | 12.69 |
| `M6_deep` | M6 相同正面宽度、不同侧面厚度 | synthetic_controlled | height=160.0; bust_width=28.0; waist_width=25.0; hip_width=35.0; bust_depth=25.5; waist_depth=19.5; hip_depth=24.5 | 未达标 | 达标 | 达标 | height +0.00; bust_width +0.08; waist_width -0.44; hip_width +0.26; bust_depth -0.48; waist_depth +0.28; hip_depth -0.41 | 10.12 |
| `M7_apple` | M7 五种身材类型 | synthetic_controlled | height=160.0; bust=92.0; waist=80.0; hip=92.0; shoulder_width=38.0 | 未达标 | 未达标 | 达标 | height -0.22; bust -0.43; waist -0.42; hip -0.22; shoulder_width -0.12 | 13.82 |
| `M7_pear` | M7 五种身材类型 | synthetic_controlled | height=160.0; bust=84.0; waist=68.0; hip=100.0; shoulder_width=35.0 | 未达标 | 未达标 | 达标 | height +0.18; bust -0.33; waist -0.66; hip -0.23; shoulder_width +0.01 | 14.22 |
| `M7_hourglass` | M7 五种身材类型 | synthetic_controlled | height=160.0; bust=92.0; waist=64.0; hip=96.0; shoulder_width=37.0 | 达标 | 未达标 | 达标 | height +0.08; bust -0.43; waist -0.20; hip -0.11; shoulder_width +0.01 | 12.84 |
| `M7_rectangle` | M7 五种身材类型 | synthetic_controlled | height=160.0; bust=86.0; waist=76.0; hip=88.0; shoulder_width=37.0 | 未达标 | 达标 | 达标 | height -0.05; bust +1.05; waist -0.31; hip +0.04; shoulder_width +0.14 | 13.66 |
| `M7_inverted` | M7 五种身材类型 | synthetic_controlled | height=160.0; bust=92.0; waist=72.0; hip=88.0; shoulder_width=41.0 | 未达标 | 未达标 | 达标 | height +0.05; bust +0.95; waist -0.36; hip +0.79; shoulder_width -0.08 | 12.9 |
| `M8_height_only` | M8 部分参数缺失 | synthetic_controlled | height=162.0 | 达标 | 达标 | 达标 | height +0.07 | 11.26 |
| `M8_height_waist` | M8 部分参数缺失 | synthetic_controlled | height=162.0; waist=68.0 | 达标 | 达标 | 达标 | height +0.12; waist -0.47 | 6.75 |
| `M8_base_bust_exact_unreachable` | M9 不可达/越界目标（真实失败案例） | synthetic_unreachable | height=160.0; bust=125.0; waist=55.0; hip=130.0 | 未达标 | 未达标 | 未达标 | height +0.26; bust -5.24; waist +7.41; hip -6.73 | 14.13 |
| `M9_absurd_height` | M9 不可达/越界目标（真实失败案例） | synthetic_unreachable | height=230.0; bust=90.0; waist=70.0; hip=95.0 | 未达标 | 未达标 | 未达标 | height +0.01; bust +1.61; waist -0.54; hip -2.44 | 9.66 |
| `R_aist_mean_marginals` | R 真实数据参考案例（AIST 边际统计组合，非真实个体） | aist_1991_92_marginal_mean | height=159.13; bust=83.3; waist=65.79; hip=89.84; thigh=52.79 | 未达标 | 达标 | 达标 | height -0.04; bust -0.35; waist -0.30; hip +0.55; thigh -0.21 | 13.81 |
| `R_aist_p25_p50_p75` | R 真实数据参考案例（AIST 边际统计组合，非真实个体） | aist_1991_92_marginal_percentile_mix | height=155.5; bust=79.8; waist=64.9; hip=89.2; thigh=52.8 | 未达标 | 达标 | 达标 | height +0.08; bust -0.32; waist -0.07; hip +0.39; thigh -0.42 | 14.0 |
| `R_aist_tall_p75` | R 真实数据参考案例（AIST 边际统计组合，非真实个体） | aist_1991_92_marginal_percentile_mix | height=162.3; bust=86.05; waist=67.98; hip=92.85; thigh=54.7 | 未达标 | 未达标 | 达标 | height -0.06; bust -0.47; waist -0.49; hip +0.01; thigh -0.27 | 13.1 |

直接联合 vs 分阶段（8 案例）：

| 案例 | 分阶段 C | 直接联合 C_direct |
|---|---|---|
| `M1_a_hourglass` | 87 / 12.59 s / True | 80 / 11.95 s / True |
| `M1_c_pear` | 95 / 13.77 s / True | 80 / 11.73 s / True |
| `M2_h160` | 95 / 13.84 s / True | 80 / 11.56 s / True |
| `M3_long_torso_short_legs` | 95 / 14.72 s / True | 80 / 13.72 s / True |
| `M5_bust_plus6` | 91 / 13.39 s / True | 21 / 3.71 s / True |
| `M7_apple` | 95 / 13.82 s / True | 49 / 7.94 s / True |
| `M8_height_waist` | 36 / 6.75 s / True | 9 / 2.23 s / True |
| `R_aist_mean_marginals` | 95 / 13.81 s / True | 41 / 6.88 s / True |

### 17.8 验收统计

| 指标 | 达标阈值 cm | Baseline A | Method B | Method C |
|---|---|---|---|---|
| 身高 | ≤0.5 | 97% \| 0.40 / 0.06 / 10.73 (未达标: M9_absurd_height(-10.7)) | 100% \| 0.09 / 0.07 / 0.29 | 100% \| 0.08 / 0.06 / 0.26 |
| 胸围 | ≤1.5 | 52% \| 3.83 / 1.48 / 32.47 (未达标: M1_a_hourglass(+4.5), M1_b_rectangle(-2.2), M1_c_pear(-5.2) …) | 57% \| 1.35 / 1.27 / 3.05 (未达标: M1_c_pear(+1.6), M1_d_inverted(+2.1), M7_apple(+1.7) …) | 86% \| 0.90 / 0.47 / 5.24 (未达标: M2_h168(+1.9), M8_base_bust_exact_unreachable(-5.2), M9_absurd_height(+1.6)) |
| 腰围 | ≤1.5 | 50% \| 2.82 / 1.54 / 13.90 (未达标: M2_h152(+3.2), M2_h160(+2.2), M2_h168(+4.4) …) | 96% \| 0.61 / 0.25 / 8.19 (未达标: M8_base_bust_exact_unreachable(+8.2)) | 96% \| 0.67 / 0.44 / 7.41 (未达标: M8_base_bust_exact_unreachable(+7.4)) |
| 臀围 | ≤1.5 | 46% \| 3.13 / 1.54 / 33.43 (未达标: M1_a_hourglass(+2.6), M1_b_rectangle(+4.5), M1_d_inverted(-1.8) …) | 88% \| 0.92 / 0.53 / 7.23 (未达标: M4_wide_shoulder_wide_hip(+1.9), M7_inverted(+1.6), M8_base_bust_exact_unreachable(-7.2)) | 92% \| 0.68 / 0.39 / 6.73 (未达标: M8_base_bust_exact_unreachable(-6.7), M9_absurd_height(-2.4)) |
| 肩宽 | ≤1.0 | 38% \| 2.33 / 1.96 / 5.96 (未达标: M1_d_inverted(-5.0), M4_narrow_shoulder_narrow_hip(+2.0), M4_wide_shoulder_wide_hip(-6.0) …) | 100% \| 0.14 / 0.15 / 0.21 | 100% \| 0.15 / 0.12 / 0.49 |
| 大腿围 | ≤1.5 | 0% \| 4.07 / 3.91 / 4.88 (未达标: R_aist_mean_marginals(-3.4), R_aist_p25_p50_p75(-3.9), R_aist_tall_p75(-4.9)) | 100% \| 0.33 / 0.44 / 0.47 | 100% \| 0.30 / 0.27 / 0.42 |
| 腿长 | ≤1.5 | 33% \| 2.34 / 1.97 / 4.03 (未达标: M3_short_torso_long_legs(-4.0), M3_long_torso_short_legs(+2.0)) | 100% \| 0.47 / 0.55 / 0.72 | 100% \| 0.19 / 0.10 / 0.39 |
| 躯干长度 | ≤1.5 | 33% \| 2.26 / 2.23 / 3.77 (未达标: M3_short_torso_long_legs(+2.2), M3_long_torso_short_legs(-3.8)) | 67% \| 0.66 / 0.25 / 1.62 (未达标: M3_long_torso_short_legs(-1.6)) | 100% \| 0.48 / 0.28 / 1.06 |
| 胸厚 | ≤2.0 | 0% \| 3.50 / 3.50 / 4.24 (未达标: M6_shallow(+2.8), M6_deep(-4.2)) | 100% \| 0.42 / 0.42 / 0.73 | 100% \| 0.29 / 0.29 / 0.48 |
| 腰厚 | ≤2.0 | 0% \| 2.50 / 2.50 / 2.63 (未达标: M6_shallow(+2.6), M6_deep(-2.4)) | 100% \| 0.37 / 0.37 / 0.37 | 100% \| 0.32 / 0.32 / 0.36 |
| 臀厚 | ≤2.0 | 50% \| 4.56 / 4.56 / 7.81 (未达标: M6_deep(-7.8)) | 100% \| 0.42 / 0.42 / 0.62 | 100% \| 0.47 / 0.47 / 0.53 |
| 胸宽 | ≤2.0 | 100% \| 0.87 / 0.87 / 0.87 | 100% \| 0.28 / 0.28 / 0.39 | 100% \| 0.17 / 0.17 / 0.25 |
| 腰宽 | ≤2.0 | 0% \| 2.73 / 2.73 / 2.73 (未达标: M6_shallow(+2.7), M6_deep(+2.7)) | 100% \| 0.15 / 0.15 / 0.21 | 100% \| 0.28 / 0.28 / 0.44 |
| 臀宽 | ≤2.0 | 100% \| 0.61 / 0.61 / 0.61 | 100% \| 0.56 / 0.56 / 0.75 | 100% \| 0.32 / 0.32 / 0.37 |

### 17.9–17.11 交互页、照片接口与资产契约

本地研究页 `web/`（three.js 真实 3D 拟合网格 + A/C 对比 + 参数输入 + 实时拟合 API）：`scripts/research_server.py 8765`。照片估计与资产契约仅设计（`out/avatar_contract_and_photo_interface.json`），未实现照片估计、未改生产数据库。

### 17.12–17.13 资源、复现与提交

CPU 无 GPU；单案例 Method C 平均 12.8 s；32 案例约 30 分钟；`scripts/test_all.py` 5 项通过。

## 18. 照片驱动的个性化数字人体与统一人物资产构建（2026-12-23）

> 第 18 阶段：修复胸围测量、补充网格完整性、32 案例效率对照、完整女性外观（Anny 女性人体 + Rocketbox/MPFB/CC0 资产 + Blender 渲染）、照片质量与人工比例原型、6 步个人形象创建本地研究原型与版本资产保存。新增付费调用 0 次；未改生产数据库/正式网站；TRYON_ENABLED=false；未推 main。

### 18.1 代码可复现性
- 第 17 阶段代码原先仅在本地工作区，已补独立提交 `70b88a7`（`research/body-fitting/stage17/`）。
- 第 18 阶段代码 `research/body-fitting/stage18/`（提交 `836a45c`）。
- 保留第 17 阶段 32 案例结果与参数，未覆盖。

### 18.2 胸围精化与精确微调
- 主因为精确（0.68–0.735 步长 .005）与代理（0.68–0.73 步长 .01）采样网格不一致；统一网格与躯干宽过滤后 22 组配置代理-精确最大差：胸 0.45、腰 0.38、臀 0.24、肩 0.06、大腿 0.25 cm（第 16 步法/支撑函数残差）。
- 凸包 vs 真实闭合轮廓：腰几乎相等；胸凸包偏大 0.1–6.3 cm；臀凸包偏大 2.7–18.8 cm（臀沟凹陷被跨接）；拟合/验收沿用凸包口径并附真实轮廓值。
- 精确微调 12 例：M2_h168 由胸 +1.91 cm 未达标 → 全部达标（胸 −0.09/腰 +0.09/臀 +0.04/身高 +0.11），11 个回归案例保持达标且误差下降；额外 24–74 次精确评估（11–33 s）。

| 配置 | 参数 | 精确 | 代理 | 差 | 层 |
|---|---|---|---|---|---|
| base | {} | 92.11 | 92.50 | +0.40 | 0.735 |
| height0.4 | {'height': 0.4} | 87.72 | 88.14 | +0.42 | 0.725 |
| height0.6 | {'height': 0.6} | 95.61 | 96.00 | +0.39 | 0.74 |
| height0.7 | {'height': 0.7} | 99.19 | 99.60 | +0.41 | 0.745 |
| height0.35 | {'height': 0.35} | 86.74 | 87.15 | +0.41 | 0.725 |
| weight0.1 | {'weight': 0.1} | 89.64 | 90.03 | +0.38 | 0.735 |
| muscle0.1 | {'muscle': 0.1} | 93.09 | 93.46 | +0.37 | 0.735 |
| muscle0.9 | {'muscle': 0.9} | 94.49 | 94.87 | +0.38 | 0.735 |

| 案例 | 复核 | 精调前误差 cm | 精调后 | 精调后误差 cm | 评估次数 | 耗时 s |
|---|---|---|---|---|---|---|
| `M2_h168` | fail | height -0.03; bust +1.91; waist -0.64; hip -0.64 | pass | height +0.11; bust -0.09; waist +0.09; hip +0.04 | 74 | 33.24 |
| `M1_a_hourglass` | pass | height +0.08; bust -0.21; waist -0.26; hip -0.08; shoulder_width +0.04 | pass | height +0.08; bust +0.32; waist +0.05; hip -0.08; shoulder_width +0.04 | 26 | 11.68 |
| `M2_h160` | pass | height -0.03; bust +0.31; waist -0.46; hip -0.67 | pass | height -0.01; bust +0.35; waist +0.17; hip -0.03 | 26 | 11.5 |
| `M5_bust_plus6` | pass | height -0.05; bust -0.06; waist -0.57; hip +0.10 | pass | height +0.03; bust +0.08; waist +0.08; hip -0.07 | 51 | 22.12 |
| `M7_apple` | pass | height -0.23; bust -0.43; waist -0.42; hip -0.22; shoulder_width -0.12 | pass | height -0.08; bust -0.11; waist -0.02; hip +0.03; shoulder_width +0.04 | 70 | 30.02 |
| `M8_height_waist` | pass | height +0.12; waist -0.48 | pass | height -0.04; waist +0.08 | 26 | 11.52 |
| `R_aist_mean_marginals` | pass | height -0.04; bust -0.35; waist -0.30; hip +0.55; thigh -0.20 | pass | height -0.04; bust -0.02; waist -0.15; hip -0.24; thigh +0.32 | 50 | 22.22 |
| `M5_hip_plus6` | pass | height +0.05; bust -0.67; waist -0.45; hip -0.40 | pass | height +0.05; bust -0.01; waist -0.11; hip -0.26 | 24 | 10.84 |
| `M1_c_pear` | pass | height -0.05; bust -0.24; waist -0.04; hip +0.38; shoulder_width +0.02 | pass | height -0.05; bust -0.24; waist -0.04; hip +0.24; shoulder_width +0.02 | 27 | 12.0 |
| `M4_wide_shoulder_wide_hip` | pass | height +0.07; waist -0.98; shoulder_width -0.07; hip -0.01 | pass | height +0.07; waist -0.07; shoulder_width -0.07; hip -0.01 | 24 | 11.04 |
| `M6_deep` | pass | height +0.01; bust_width +0.08; waist_width -0.44; hip_width +0.26; bust_depth -0.48; waist_depth +0.28; hip_depth -0.41 | pass | height +0.01; bust_width -0.07; waist_width -0.44; hip_width +0.23; bust_depth -0.48; waist_depth +0.28; hip_depth -0.42 | 27 | 12.05 |
| `M7_hourglass` | pass | height +0.08; bust -0.43; waist -0.20; hip -0.11; shoulder_width +0.01 | pass | height +0.04; bust +0.07; waist +0.12; hip +0.04; shoulder_width +0.04 | 74 | 30.49 |

### 18.3 网格完整性

| 网格 | 水密 | Euler | 体积 | 自交对 | 最大边长比 | >2x边数 |
|---|---|---|---|---|---|---|
| neutral_female | 13380/26756 | True | 2 | 0.06334 | 30 | 1.00 | 0 | 28.26 |
| height_low_0.3 | 13380/26756 | True | 2 | 0.04713 | 30 | 1.00 | 0 | 32.16 |
| height_high_0.7 | 13380/26756 | True | 2 | 0.08282 | 36 | 1.31 | 0 | 25.88 |
| height_absurd_0.95 | 13380/26756 | True | 2 | 0.11222 | 36 | 1.69 | 0 | 21.19 |
| weight0.1 | 13380/26756 | True | 2 | 0.05607 | 30 | 2.26 | 2 | 26.81 |
| weight0.95 | 13380/26756 | True | 2 | 0.07054 | 30 | 1.47 | 0 | 30.05 |
| cup1 | 13380/26756 | True | 2 | 0.06515 | 30 | 4.04 | 188 | 28.04 |
| muscle0.05 | 13380/26756 | True | 2 | 0.06833 | 30 | 1.51 | 0 | 29.08 |
| bust_plus_1 | 13380/26756 | True | 2 | 0.06884 | 30 | 1.78 | 0 | 21.89 |
| waist_plus_1 | 13380/26756 | True | 2 | 0.06635 | 30 | 1.29 | 0 | 27.84 |
| hips_plus_1 | 13380/26756 | True | 2 | 0.06861 | 30 | 1.41 | 0 | 26.93 |
| shoulder_plus_1 | 13380/26756 | True | 2 | 0.06440 | 30 | 1.43 | 0 | 31.44 |
| combo_extreme | 13380/26756 | True | 2 | 0.15764 | 36 | 6.26 | 307 | 14.6 |
| combo_thin | 13380/26756 | True | 2 | 0.04942 | 30 | 2.03 | 2 | 7.79 |
| M9_absurd_height_C_s17 | 13380/26756 | True | 2 | 0.08525 | 36 | 5.12 | 20 | 6.37 |
| M2_h168_C_s17 | 13380/26756 | True | 2 | 0.05224 | 32 | 5.36 | 14 | 7.55 |
| M2_h168_C_refined | 13380/26756 | True | 2 | 0.05230 | 32 | 5.36 | 14 | 7.56 |
| M8_unreachable_C_s17 | 13380/26756 | True | 2 | 0.07720 | 46 | 5.36 | 48 | 7.68 |

- 水密≠无自交：全部 18 网格脚趾有 30 对固有自交（源网格）；身高 0.7+ 为 36 对；M8 不可达 46 对（含腋下/颈部约 16 对）。常规参数胸/腰/腹/胯无自交；极端 cupsize=1（188 边 >2×，最大 4.04×，乳房区）、weight0.1（2 边 >2×，会阴内侧）、combo_extreme（307 边 >2×，最大 6.26×）。head/ear 在精确拟合的 M2/M9/M8 有 5.1–5.4× 局部拉伸（拟合同时调整 proportions 耦合）。
- helper-tights 穿入筛查：neutral 11.1%、weight0.95 12.95%、weight0.1 8.55%（近似筛查，非最终服装）；最终外观改用 CC0 tee/pants 法线外移 10/4 mm 后无可见穿透。

### 18.4 优化效率（32 案例）

<div class="table-wrap"><table><thead><tr><th>方法</th><th>案例数</th><th>全部已提供目标达标</th><th>平均耗时 s</th><th>中位耗时 s</th><th>最大耗时 s</th><th>平均迭代</th></tr></thead><tbody>
<tr><td>分阶段 staged</td><td>32</td><td>31/32</td><td>21.93</td><td>22.15</td><td>28.61</td><td>85.5</td></tr>
<tr><td>直接联合 direct</td><td>32</td><td>29/32</td><td>16.04</td><td>18.83</td><td>21.47</td><td>64.8</td></tr>
<tr><td>direct 失败时回退 staged</td><td>32</td><td>31/32</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>
</tbody></table></div>

直接联合平均 16.0 s vs 分阶段 21.9 s，但直接通过 29/32（M7_apple/M9/M8 失败）；回退分阶段后 31/32（仅刻意不可达 M8）。原型采用直接优先→失败回退分阶段。

### 18.5 完整女性外观
- Rocketbox 4 头头顶对齐 0.00 mm、头高比 17.1%（沿用 v9 cut 工程设定）、仅平移不缩放身体；贴图颈区 L2 最近 warm 皮肤。
- 最终默认外观：Anny 完整头 + MPFB CC0 皮肤/短发/眼/眉/睫毛 + CC0 tee/pants；3 肤色、4 发型、4 发色真实渲染。
- 许可：Anny 代码 Apache-2.0 / mpfb2 数据 CC0；Rocketbox MIT；MPFB 皮肤/头发/眼眉睫毛 mhclo/mhmat 文件头 CC0；toigo 皮肤 CC0；joepal t-shirt 与 toigo wool pants mhclo 文件头 CC0。

### 18.6 照片约束原型与验证

| 方法 | 腰臀比误差 | 臀高比 | 胸高比 | 腿高比 | heldout 平均 cm | 肩宽/腿长/腰宽 |
|---|---|---|---|---|---|---|
| A：仅身高+统计先验 | 0.0431 | 0.0066 | 0.0078 | 0.0187 | 1.71 | 2.57/3.02/1.27 |
| B：身高+用户三围 | 0.0103 | 0.0017 | 0.0038 | 0.0190 | 0.89 | 2.44/3.10/0.49 |
| C：用户参数+照片正面比例 | 0.0084 | 0.0016 | 0.0072 | 0.0025 | 0.61 | 2.04/0.41/0.28 |
| C_side：C + 侧面轮廓厚度 | 0.0112 | 0.0168 | 0.0076 | 0.0033 | 1.84 | 2.82/0.55/1.70 |

- 合成验证 12 GT 案例：C 相对 B 腿长误差 0.019→0.0025、未提供目标平均 0.89→0.61 cm；C_side 因侧面手臂投影混淆而变差（1.84 cm），失败不推荐。
- 真实许可照片不足：slim/full 姿态/背景/宽松衣物导致无法用于比例约束，仅定性；未拼接不同人物。
- 照片质量原型（无 ML）实测启发式：2 张许可全身照及 7 张候选均 pass 但均需人工确认姿态/遮挡等；全部未达自动比例约束条件。

- 交互原型：`stage18_server.py`（127.0.0.1:8766）+ `web/` 六步流程实测通过；唯一资产 v1→v2 版本递增、v1 保留历史、未确认保存被 400 拒绝；仅研究 JSON。

- 下一轮 4 次 Nano Banana 2.1（$0.12）计划已准备未执行；融合失败即停对应人物试穿。

## 19. 真实个人身份融合与统一虚拟试穿闭环验证（2026-12-23）

> 本阶段完成人体建模最后一次必要检查、输入守卫/越界重分类、测量口径披露、普通范围检查、研究页真实性核查、个人形象/虚拟试穿研究原型与版本契约验证；真实东亚女性授权素材缺口导致 19.5 付费实验 E1–E4 未执行（0 次调用，$0.00，PiAPI 余额 $3.171，预算 $0.12 未动）。

### 19.1 越界输入复核（M9_absurd_height）

- 旧判定原因：内部参数子集边界内 height=0.95 + torso-scale-vert-incr=+0.677 + upperlegs-height-incr=+0.623 达到 230.04 cm，四项目标误差在 TOL 内故旧判 pass；但 230 cm 超出当前支持范围，重新归类为 rejected_out_of_range，不计成功拟合。
- 新增 input_guard.py：支持范围见下表；不静默裁剪/不修改原始输入；HTTP 实测已拒绝并提示。

| 字段 | 支持范围 cm | 说明 |
|---|---|---|
| height_cm | 140.0–190.0 | 工程支持包络（成年女性常见范围，非人群统计宣称）：身高 140–190 cm 等；基于 AIST 1991-92 青年女性边际统计（身高 159.13±5.30，P5 151.1/P95 169.5）的宽范围与第17/18阶段普通拟合案例（身高152–168）确定；超出范围明确拒绝，不静默裁剪。 |
| bust_cm | 70.0–125.0 | 超出范围明确拒绝，不静默修改 |
| waist_cm | 48.0–110.0 | 超出范围明确拒绝，不静默修改 |
| hip_cm | 75.0–135.0 | 超出范围明确拒绝，不静默修改 |
| shoulder_width_cm | 30.0–46.0 | 超出范围明确拒绝，不静默修改 |
| thigh_cm | 38.0–70.0 | 超出范围明确拒绝，不静默修改 |
| leg_length_cm | 55.0–110.0 | 超出范围明确拒绝，不静默修改 |
| torso_length_cm | 45.0–85.0 | 超出范围明确拒绝，不静默修改 |

32 案例新分类：{"total": 32, "valid_in_range_fit_pass": 30, "valid_in_range_fit_fail": 1, "rejected_out_of_range": 1}

### 19.2 围度测量定义（凸包 vs 真实轮廓）

| 案例 | 胸 凸包/轮廓/差 | 腰 凸包/轮廓/差 | 臀 凸包/轮廓/差 |
|---|---|---|---|
| neutral_female | 92.11/93.65/-1.54 | 71.62/71.68/-0.06 | 101.35/107.10/-5.75 |
| height0.6 | 95.61/97.20/-1.59 | 74.48/74.54/-0.06 | 105.21/111.57/-6.36 |
| weight0.1 | 89.64/90.91/-1.27 | 67.14/67.21/-0.07 | 95.21/98.19/-2.98 |
| weight0.9 | 96.73/98.68/-1.95 | 76.30/76.37/-0.07 | 108.05/113.34/-5.29 |
| muscle0.9 | 94.49/95.66/-1.17 | 68.92/69.07/-0.15 | 98.70/117.53/-18.83 |
| cup1 | 100.53/106.80/-6.27 | 71.63/71.69/-0.06 | 101.35/107.10/-5.75 |
| hips+0.8 | 92.11/93.65/-1.54 | 71.62/71.68/-0.06 | 115.72/119.93/-4.21 |

- 结论：真实截面折线轮廓更接近软尺围度；腰几乎一致；胸常规差约1.2–1.95cm（cup1 6.27cm）；臀常规差3.0–7.5cm，muscle0.9 达 18.83cm（凸包跨过臀沟/会阴深凹，不能当软尺臀围）。第17–18节拟合用凸包口径；资产契约新增 measurement_caliber 并单列两种口径。

### 19.3 普通范围网格/外观检查

| 案例 | 水密 | 自交对 | 边长比P99/最大 | 局部拉伸P99/最大 | 拟合误差 cm |
|---|---|---|---|---|---|
| M1_a_hourglass | True | 40 | 1.055/1.347 | 1.027/1.183 | height_cm +0.08; bust_cm -0.21; waist_cm -0.24; hip_cm -0.06; shoulder_width_cm +0.03 |
| M1_b_rectangle | True | 40 | 1.082/1.189 | 1.057/1.114 | height_cm -0.02; bust_cm -0.75; waist_cm -0.70; hip_cm -0.62; shoulder_width_cm -0.12 |
| M1_c_pear | True | 44 | 1.082/1.293 | 1.047/1.19 | height_cm +0.28; bust_cm -0.74; waist_cm -0.44; hip_cm -0.29; shoulder_width_cm -0.02 |
| M2_h160 | True | 40 | 1.015/1.232 | 0.996/1.051 | height_cm -0.11; bust_cm -0.62; waist_cm -0.39; hip_cm -0.37 |
| M5_base | True | 40 | 1.031/1.247 | 1.01/1.086 | height_cm +0.06; bust_cm -0.11; waist_cm -0.42; hip_cm -0.63 |
| M5_hip_plus6 | True | 40 | 1.043/1.122 | 1.017/1.077 | height_cm +0.03; bust_cm -0.83; waist_cm -0.36; hip_cm +0.35 |
| M7_apple | True | 40 | 1.147/1.355 | 1.097/1.201 | height_cm +0.25; bust_cm -0.81; waist_cm -0.89; hip_cm -0.14; shoulder_width_cm +0.10 |
| M7_hourglass | True | 40 | 1.085/1.302 | 1.052/1.153 | height_cm +0.09; bust_cm -0.41; waist_cm -0.13; hip_cm -0.11; shoulder_width_cm -0.01 |

- 8 个普通范围案例全部水密、Euler=2、退化面0；脚趾固有自交40–44对（源网格已知限制）；无新增躯干/腋下/胯自交；边长比最大1.12–1.36；头颈比例17.1%为切颈工程设定；CC0 tee/pants 外移后无破洞；外观变体真实渲染保留。

### 19.4 研究页真实性
- Stage18 外观缩略图仅保存配置、不更新模型（如实标注为仅配置）；Stage19 avatar.html 已实现肤色/发色材质实时变化 + 发型真实网格切换；写实重生成不自动发起付费。

### 19.5 真实素材与授权缺口

| 文件 | 标题 | 许可/作者 | 人群来源 | 内容 | 肖像/同意 | 结论 |
|---|---|---|---|---|---|---|
| asia_00.jpg | File:A Woman in Hong Kong.jpg | CC BY 2.0 / Pingz Man | Category:Women of Hong Kong (Commons cat; photo description 一位女士，香港) | head-and-shoulders portrait in cafe, no full body | Template:Personality rights warning present; no model release/consent template | not usable for full-body identity fusion |
| asia_01.jpg | File:0924 예인 r.jpg | CC BY-SA 4.0 / woolliment (blog.naver.com/muzmon) | Category:Women of South Korea (Commons cat; Korean blog photo) | outdoor full-body/three-quarter woman in striped top and shorts on blue stairs with balloons; face clear but stylized makeup, legs crossed, hands/arms raised, background props | no personality rights/consent template; photographer blog copyright only; portrait/AI processing consent not documented | candidate only for technical reference, NOT for paid third-party AI processing without portrait consent |
| asia_02.jpg | File:2015년 10월 경기도 과천시 20151025 DSC04612 최광모 Sony RX10.JPG | CC0 / 최광모 (Choe Kwangmo) | Category:Women of South Korea (Commons cat; location Gwacheon, Gyeonggi, Korea) | two older women sitting on bench in park (not full-body, not single person) | CC0 copyright waiver covers copyright; consent for AI processing not documented | not usable (two people, seated, no full body) |
| asia_03.jpg | File:20090823 Promocja Samsunga na ulicy Szanghaju 0930 3933.jpg | CC BY-SA 4.0 / Jakub Hałun | Category:Women of China, Female promotional models from Shanghai street event (Commons cat/desc) | three promotional models (plus partial fourth) in Shanghai street, full body with hats; multiple people in frame | Template:Personality rights warning; no consent/release | not usable (multiple people, not single subject) |
| asia_04.jpg | File:Akari-Lisa Ishii.jpg | CC BY-SA 4.0 / Audrey ICON | Category:Women of Japan (lighting designer) | portrait/waist-up, no full body | no consent template | not usable for full-body |
| asia_05.jpg | File:At teamLab Planets (48277798316).jpg | CC BY-SA 2.0 / Big Ben in Japan | Category:Women of Japan / image photographed at teamLab Planets (Japan) | full-body woman in striped top and black capris standing barefoot in mirror room, face visible; classic full body standing pose, but mirror reflections duplicate the body, complex lighting/background | no personality rights/consent template; portrait/AI processing consent not documented | technical reference candidate only if permission obtained; currently lacks portrait AI consent |
| asia_06.jpg | File:0B6X8339 (8272950378).jpg | CC BY 2.0 / The United States Army Band | Category:Female train attendants from China (Commons cat) | waist-up train attendant in uniform, no full body | no consent template | not usable for full-body |

结论：未能取得两名满足“明确许可或本人明确同意参与测试”的东亚成年女性测试人物（清晰人脸 + 完整正面全身 + 允许第三方 AI 处理肖像）。公开照片的 CC 版权许可不等于肖像/第三方 AI 处理授权；Commons 上可用的候选要么不是单人/非全身/遮挡/多人，要么仅有版权许可而无肖像及AI处理同意记录。按任务要求先汇报缺口，等待用户提供照片/授权或决定备用方案；因此本阶段不发起任何 Nano Banana 2.1 付费融合调用（0 次，$0.00）。

### 19.6 付费实验与费用
- 计划 4 次 Nano Banana 2.1（E1–E4，$0.12）；前置条件“测试人物授权明确”不满足，实际 0 次调用 $0.00；无失败 API 任务，无重试/充值/会员。

### 19.7 页面与版本契约

| 场景 | 结果 |
|---|---|
| 新请求（v1，tee-banfu2+jeans，front） | True / cache_hit=False / mock_ready / 付费调用 0 |
| 重复相同请求 | ok=True / cache_hit=True（幂等复用） |
| 旧/错误 avatar_version 请求 | 拒绝：avatar_version=0 不是当前版本（当前 v1）；不得复用旧版本人物参考，请在新版本上重新试穿 |
| 以上一次试穿结果作为人物参考 | 拒绝：禁止以上一次试穿结果作为下一次人物参考；必须使用当前 avatar_version 的标准人物图 |
| 保存新版本 v2 后再次用 v1 | stale_avatar_version：avatar_version=1 不是当前版本（当前 v2）；不得复用旧版本人物参考，请在新版本上重新试穿 |
| 新版本 v2 请求相同服装 | ok=True / cache_hit=False / 新缓存键 ca96727ee2ef…（不同于 v1） |
| v2 更换服装组合 | ok=True / cache_hit=False（新键） |

- avatar.html 两模式（我的个人形象 / 三维身材编辑），tryon.html 共享唯一资产+版本/缓存/禁止链式输入；avatar v1→v2 版本递增、旧版本拒绝通过。

### 19.8 未完成/下一步
- 19.6 真实视觉验收（四列对照的写实形象列与试穿结果列）因 19.5 未执行而无真实图，不伪造不冒用旧图；等待用户提供2名同意参与测试的东亚成年女性素材/授权或指定备用方案，再执行 ≤4 次 ≤$0.12 最小实验。

