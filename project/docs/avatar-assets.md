# 3D 资产清单（个人虚拟形象）

> **2026-12-14 定稿：** 虚拟形象最终采用 **Quaternius 的三套 CC0 完整角色**
> （经 Poly Pizza 下载），切换造型 = 整套替换角色，不拆件换装。
> 早期调研过的 `kblood/CharacterCreator` 拆件方案**未采用**：
> 其服装网格依赖 GPL 布料仿真才能闭合，在 three.js 下会破洞。
> 完整调研过程与证据见 `reports/avatar_asset_research/`。

## 实际采用的三套资产

| 造型 | 文件 | 字节 | sha256[:16] | 许可 | 作者 |
|---|---|---|---|---|---|
| Casual Pants | `c1_animated_woman_a.glb` | 1,530,616 | a2212729826b718e | **CC0-1.0** | Quaternius |
| Summer Look | `c2_animated_woman_b.glb` | 1,585,676 | 38e4e6429d8af584 | **CC0-1.0** | Quaternius |
| Dress Look | `c4_woman_casual.glb` | 481,600 | 53db49ba84193beb | **CC0-1.0** | Quaternius |

- 来源页面：
  - <https://poly.pizza/m/qJ2gsTUBHL>（C1）
  - <https://poly.pizza/m/ZwF0K7WBmu>（C2）
  - <https://poly.pizza/m/zMyPlQXBzq>（C4）
- 每套都是**完整的单人角色**（人体 + 服装 + 头发一体），网格闭合、无缺面，
  经实测加载与正/侧/背三视角渲染验证（见技术验证报告）。
- CC0-1.0：免署名、可商用、可修改、可闭源集成。

目录：`project/frontend/public/avatar/models/`

## 许可核查

- 每个资产以 **poly.pizza 详情页标注的许可**为准，全部为 CC0-1.0。
- 未采用的候选（见 `reports/avatar_asset_research/license_audit.md`）：
  许可不明的 `Woman Dress 2 / Suit / T-shirt` **不进正式资产**；
  CC-BY 的 `Woman in Dress` 若启用必须署名，本期未启用。

## 产品口径（必须保留）

- 页面名称是「预设造型」，**不是**「单件服装自由换装」。
- 切换造型 = 整套替换角色模型；不拆件、不混用骨骼。
- 用户真实衣物仍以照片展示；3D 造型只是**视觉参考**，不会把用户衣物
  贴到 3D 模型上，也不宣传为「精确虚拟试穿」。
- 从虚拟形象页保存计划时只保存**当前地点的真实衣物**，预设造型本身不写入计划。

## 代码位置

- 资产注册表：`project/frontend/src/avatar/assets.ts`
- 加载与缓存：`project/frontend/src/avatar/loader.ts`
- 3D 舞台与取景：`project/frontend/src/avatar/AvatarStage.tsx`
- 页面：`project/frontend/src/pages/AvatarPage.tsx`

## 未采用的 CharacterCreator 资产（已移出仓库）

早期调研下载的 CharacterCreator 文件（`base_body*.glb`、`clothing_*.glb`、
`hair_*.glb`，共 20 个）、`data/*.json` 与处理脚本已**移出项目目录**，
归档到仓库之外的本地备份：

```
/home/pyt/backups/cloth-charactercreator-20261215/
```

- 不是永久删除：未来研究可从这里取回，无需重新下载。
- 这些文件从未被页面加载，许可为 CC0-1.0；移出后仓库与部署包只保留
  实际使用的 C1/C2/C4 三个模型。
- 若将来恢复使用，需把它们放回 `public/avatar/models/` 并更新本清单。
