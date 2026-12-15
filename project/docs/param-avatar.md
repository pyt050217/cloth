# 参数化人体资产（个人形象）

## 技术路线

- **基础网格**：MakeHuman hm08 basemesh（经 MPFB 2.0.18 生成）
- **工具链**：Blender 4.5.9 LTS + MPFB 2.0.18（离线资产制作，不进运行时）
- **形态来源**：MPFB 的 `measure-*` target（肩宽 / 胸围 / 腰围 / 臀围 / 身高）
- **导出**：glTF 2.0 GLB，10 个命名 morph，three.js 直接驱动

## 资产

| 文件 | 大小 | 说明 |
|---|---|---|
| `public/avatar/param/body.glb` | 1.2 MB | 人体 + 基础衣物材质，10 个 morph |
| `src/avatar/calibration.json` | — | 每个 morph 的实测增量（米），前端据此反推权重 |

## 形态（morph）

每组 morph 两端都有实测标定：

| 名称 | 测量项 | inc 端点 | dec 端点 |
|---|---|---|---|
| `shoulder_inc/dec` | 肩宽 | +0.050 m | −0.027 m |
| `bust_inc/dec` | 胸围 | +0.078 m | −0.045 m |
| `waist_inc/dec` | 腰围 | +0.082 m | −0.078 m |
| `hip_inc/dec` | 臀围 | +0.132 m | −0.064 m |
| `height_inc/dec` | 身高 | +0.723 m | −0.367 m |

基础形态（所有 morph 为 0）：身高 1.592 m / 肩宽 0.424 m / 胸围 0.904 m / 腰围 0.624 m / 臀围 0.795 m。

### 可达范围与限制（2026-12-15 定稿）

以当前标定，单个 morph 的全量程给出：

| 测量项 | 可达范围 |
|---|---|
| 胸围 | 85.9 – 98.3 cm |
| 腰围 | 54.6 – 70.6 cm |
| 臀围 | 73.1 – 92.7 cm |
| 身高 | 122.5 – 231.4 cm |

**这些是「该 morph 单独从 0 到 1」的范围，不是所有身高体重组合下的固定范围。**
不同基础参数下实际可达值会变化（见下节「组合验证」）。

**为什么胸围到不了 100–110 cm**：MPFB hm08 基础网格偏瘦，即使把宏观
weight 调到 0.8 也只有约 95 cm；`measure-*` target 权重上限为 1.0，
无法继续外推。**刻意不通过外推权重或整体缩放来凑数字**——
那会让几何与显示值不一致，违反「不允许显示一个尺寸、实际是另一个数值」。

**后续待办**：如需覆盖 100–110 cm，需要换更丰满的基础网格或自行制作
额外的 target（不在本轮范围）。

### 组合验证（2026-12-15）

多个 morph 同时作用时，尺寸线性叠加，网格完整（boundary edges 恒为 2550，
与基础形态相同；无翻转面）：

| 组合 | 身高 | 肩宽 | 胸围 | 腰围 | 臀围 |
|---|---|---|---|---|---|
| 全 0 | 159 | 42 | 90 | 62 | 80 |
| bust+ waist− hip+ | 159 | 42 | 98 | 59 | 91 |
| bust+ hip+ waist− height+0.4 | 188 | 50 | 94 | 63 | 96 |
| 全部 inc = 1.0 | 231 | 60 | 106 | 90 | 102 |

完整的人体围度是**近似测量**：用水平截面的椭圆周长近似，不是真实软尺测量。

## 衣物

**衣物与人体是同一个网格**，用两个材质槽区分上衣与长裤：

- `TopCloth`：0.535–0.855 身高比例，外加短袖段
- `PantsCloth`：0.045–0.540 身高比例

这是刻意的选择。实测确认 MPFB 的 MHCLO 服装**不会跟随 morph**：

```
before height: 1.6594 cloth height: 1.3353
after height:  1.9124 cloth height: 1.3353   ← 服装不变
```

独立服装网格在参数化人体上会穿模。同网格材质分区从根上避免这个问题，
代价是衣物只能是紧身基础款。正式的用户衣物试穿由第二阶段的 AI 试穿负责。

## 许可

- MakeHuman hm08 basemesh 与 MPFB 导出的 target：**CC0-1.0**
- MakeHuman 系统资产（clothes / skins / hair / eyes）：**CC0-1.0**
  （`packs/makehuman_system_assets.json` 逐项标注 CC0）
- 项目不复制 MPFB 的 GPL 程序代码；Blender/MPFB 只在离线制作时使用

## 前端限制（已修复，记录以免复发）

- **不能**用 `Box3.setFromObject()` 量身高：three.js 会包含所有 morph 的极值，
  得到“全部形态全开”的尺寸（实测 3.10 m）。取景与回显都用标定值。
- **不能**用 `export_apply=True` 导出：会静默丢掉所有 morph。
- MPFB 的 helper 几何（颅骨切面、眼球、关节方块）由 MASK 修改器隐藏，
  `export_apply=False` 不会应用它，必须在导出前按顶点组删除。

## 复现

```bash
# 一次性环境（约 5 GB）
# 1. Blender 4.5.9 LTS
curl -O https://download.blender.org/release/Blender4.5/blender-4.5.9-linux-x64.tar.xz
# 2. MPFB 2.0.18（Blender 扩展）
blender -b --python-expr 'import bpy; bpy.ops.extensions.package_install_files(
  filepath="mpfb2.zip", repo="user_default", enable_on_install=True)'
# 3. MakeHuman CC0 系统资产
curl -O https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip

# 导出资产
blender -b --python scripts/build_avatar.py
```

> 资产制作脚本目前保存在开发机 `/home/pyt/work/avatar-param/`，尚未纳入仓库；
> 仓库只保留最终 GLB 与标定文件。
