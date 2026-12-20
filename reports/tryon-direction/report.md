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
