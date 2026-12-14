# 许可核查报告

核查日期：2026-12-14
原则：**代码许可与模型资产许可分开判断**；每个资产以原始详情页为准。

## 一、本次实际下载的资产

| 资产 | 详情页 | 页面标注许可 | 作者 | 可商用 | 可修改 | 可集成闭源 | 备注 |
|---|---|---|---|---|---|---|---|
| Animated Woman（A） | https://poly.pizza/m/qJ2gsTUBHL | **CC0** | Quaternius | ✅ | ✅ | ✅ | 无需署名 |
| Animated Woman（B） | https://poly.pizza/m/ZwF0K7WBmu | **CC0** | Quaternius | ✅ | ✅ | ✅ | 无需署名 |
| Woman in Dress | https://poly.pizza/m/qot6C6GS9U | **CC-BY** | J-Toastie | ✅ | ✅ | ✅ | **必须署名** |
| Woman Casual | https://poly.pizza/m/zMyPlQXBzq | **CC0** | Quaternius | ✅ | ✅ | ✅ | 无需署名 |
| Woman Dress 2 | https://poly.pizza/m/0R3kFJC3CKc | 页面未标 CC0/CC-BY | 未明 | ❓ | ❓ | ❓ | **不得直接集成**，待查 |
| Suit | https://poly.pizza/m/NfMffTkeBa | 页面未标 CC0/CC-BY | 未明 | ❓ | ❓ | ❓ | 无骨骼，不可用 |
| T-shirt | https://poly.pizza/m/eeK3ObCbf | 页面未标 CC0/CC-BY | 未明 | ❓ | ❓ | ❓ | 无骨骼，不可用 |

## 二、CC0 与 CC-BY 的权利对照

| 项 | CC0-1.0 | CC-BY 4.0 |
|---|---|---|
| 商业使用 | 允许 | 允许 |
| 修改 | 允许 | 允许 |
| 闭源项目 | 允许 | 允许 |
| 署名 | 不要求 | **必须**（作者 + 许可 + 来源链接） |
| 再分发 | 允许 | 允许，但须保留署名 |

## 三、已排除的来源与原因

| 来源 | 排除原因 |
|---|---|
| Mixamo / 三个 three.js 示例里的 `Michelle.glb`、`Soldier.glb` | 可免费使用，但条款不允许把模型文件再分发；且仓库未附资产许可文件 |
| Khronos glTF-Sample-Assets 的 `RiggedFigure` / `CesiumMan` | 许可清楚（CC-BY 4.0），但为身高 1.14–1.45 m 的测试人形，无服装、非自然比例 |
| kblood/CharacterCreator 的 `output/*.glb` | 资产 CC0 没问题，但服装是布料仿真**之前**的原始网格，缺面、需 GPL 仿真才闭合 |
| Sketchfab 搜索页 | 页面未提供可靠的可下载直链；按要求不把 Sketchfab 模型默认当 CC0 |

## 四、本项目当前仓库内的既有资产

| 路径 | 许可 | 结论 |
|---|---|---|
| `project/frontend/public/avatar/models/*.glb`（CharacterCreator） | CC0（记录在 `docs/avatar-assets.md`） | 许可保留，但**技术验证未通过**，暂不对外开放 |
| `project/frontend/src/three/human.ts`（程序化几何体） | 项目自建 | 不涉及第三方许可 |

## 五、结论

- 可以立即安全使用的是 **Quaternius 的 CC0 系列（C1/C2/C4）**。
- `Woman in Dress`（C3）若采用，必须在页面与文档中署名。
- `Woman Dress 2`、`Suit`、`T-shirt` 三个来源许可不明或资产不可用，**不得进入正式资产**。
