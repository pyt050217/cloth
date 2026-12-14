# 候选资产对比表

调研日期：2026-12-14
调研方式：实际下载 GLB → three.js 渲染 → 代码检查骨骼/动画 → 核对许可页

## 一、已实际下载并渲染的候选

| # | 资产 | 来源 | 作者 | 许可 | 格式 | 大小 | 骨骼 | 动画 | 服装 | 渲染结论 |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Animated Woman（A） | poly.pizza/m/qJ2gsTUBHL | Quaternius | **CC0** | GLB | 1.53 MB | 62 关节 | 有（Idle 等） | T 恤 + 裤子 + 鞋，完整闭合 | ✅ 完整，无破洞 |
| C2 | Animated Woman（B） | poly.pizza/m/ZwF0K7WBmu | Quaternius | **CC0** | GLB | 1.59 MB | 62 关节 | 有 | 短袖 + 短裤 + 长靴 | ✅ 完整，无破洞 |
| C3 | Woman in Dress | poly.pizza/m/qot6C6GS9U | J-Toastie | **CC-BY** | GLB | 1.60 MB | 62 关节 | 有 | 连衣裙 + 长裤 + 鞋 + 兜帽 | ✅ 完整，无破洞 |
| C4 | Woman Casual | poly.pizza/m/zMyPlQXBzq | Quaternius | **CC0** | GLB | 0.48 MB | 31 关节 | 无 | 连衣裙 + 鞋 | ✅ 完整，无破洞 |
| C5 | Woman Dress 2 | poly.pizza/m/0R3kFJC3CKc | 未知 | 待核 | GLB | 0.29 MB | 27 关节 | 无 | 卡通大头，不适用 | ❌ 风格不符 |
| C6 | Suit | poly.pizza/m/NfMffTkeBa | — | 待核 | GLB | 0.32 MB | **无** | 无 | 静态网格（0.012 m 高） | ❌ 不可用 |
| C7 | T-shirt | poly.pizza/m/eeK3ObCbf | — | 待核 | GLB | 0.37 MB | **无** | 无 | 静态衣物网格，非角色 | ❌ 不可用 |

## 二、未获取到但值得记录的资源包

| 来源 | 许可 | 情况 |
|---|---|---|
| Quaternius Universal Base Characters | CC0 | 6 个角色（含女性），带 Humanoid 骨骼、GLB 导出；**下载走 Google Drive**，无法脚本化获取 |
| Quaternius Animated Women | CC0 | 同上下载方式 |
| Kenney Animated Characters 2 | CC0 | 站点对脚本返回 403，需浏览器手动下载 |
| VRoid Studio / VRM | 自建免费 | 可导出 VRM（glTF 变体），但需用户本机建模，非现成资产 |
| Mixamo | **非 CC0** | 可免费使用，但条款不允许再分发模型文件，且需 Adobe 账号 |

## 三、评分（按你给定的权重）

| 指标 | 权重 | C1 Animated Woman A | C2 Animated Woman B | C3 Woman in Dress | C4 Woman Casual |
|---|---:|---:|---:|---:|---:|
| 人体外观自然程度 | 20 | 12（低多边形风格） | 12 | 13 | 10 |
| 服装完整性 | 25 | **22**（T 恤/裤/鞋全闭合） | 21 | 21 | 18（仅连衣裙） |
| 人体与服装兼容性 | 20 | 8（单角色，无换装） | 8 | 8 | 7 |
| Web GLB 集成难度 | 15 | **14**（1.5 MB，three 直接加载） | 14 | 14 | **15** |
| 许可清晰度 | 15 | **15**（CC0） | **15** | 10（CC-BY 需署名） | **15** |
| 文件体积 | 5 | 4 | 4 | 4 | **5** |
| **合计** | 100 | **75** | 74 | 70 | 70 |

## 四、关键结论

1. **这批 Quaternius 资产解决了此前的核心问题**：人体与服装是**一体建模的成品网格**，没有缺面、不需要布料仿真，T 恤与裤子都完整闭合。
2. **但它们是「单人整套角色」，不是「可换装的角色 + 独立服装」**：不同包的骨骼不一致（31 / 27 / 62 关节），无法把 A 包的裤子穿到 B 包的人体上。
3. 因此它们适合做「**固定几套成衣的虚拟形象**」，不适合做「从用户衣橱任意换装」。

## 五、许可注意事项

- `Woman in Dress`（J-Toastie）是 **CC-BY**，集成时必须署名；其余 Quaternius 资产为 CC0。
- Poly Pizza 上的模型许可以**每个详情页标注为准**，不能因为同一位作者的另一件作品是 CC0 就推定它也 CC0。
- 本次没有使用任何「可免费下载即商用」的模糊来源。
