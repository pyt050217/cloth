# 布料模拟（借用 MeshTailor 的 drape core）

## 来源与许可

| 项 | 内容 |
|---|---|
| 项目 | [MeshTailor](https://github.com/khelevaster-ship-it/MeshTailor) v0.9 beta |
| 文件 | `drape_core.js`（1413 行，纯 JS、无依赖） |
| 许可 | **MIT**，Copyright (c) 2026 khelevaster-ship-it |
| 采用方式 | **原样内联**，仅在文件末尾追加一段 ESM 导出包装，算法未改 |

分发产品时需保留 `drapeCore.js` 文件头的版权与许可声明。

## 为什么用它

需求要求「低精度模拟网格驱动高精度展示网格、有限次数模拟后缓存」。
`buildProxy` → `Cloth.step` → `applyBind` 正好是这条链路：

1. `buildProxy(pos, tris, targetPoints, minCell, wall)` 把全网格聚类降采样成约 N 点的网；
2. `new Cloth(proxy, { gap, friction, damping, bend })` 建边/弯曲约束；
3. `cloth.step(dt, { gravity, collider, steps, selfHit })` 推进；
4. `bindMesh` / `applyBind` 把网的形状写回全网格。

碰撞用 `new Collider(cell).build([{ P, T, closed: true }])`，人体作为一个闭合件传入。

## 实测（真实 v9 人体 + 白色上衣，2026-12-17）

| 代理点 | 步数 | 子步 | 单件耗时 | 穿模 |
|---|---|---|---|---|
| 260 | 90 | 6 | 1631–2772 ms | 0 |
| 160 | 50 | 4 | 383 ms | 0 |
| 120 | 40 | 4 | 258 ms | 0 |
| 90 | 30 | 3 | **92–108 ms** | 0 |

生产用 90/30/3（`simulate.ts` 的 `DEFAULTS`），满足「切换 1 秒内」。
三件套（上衣+裤+鞋）实测 531–901 ms。

## 关键坑（都写进了 simulate.ts 注释）

1. **`buildProxy` 第三参是目标点数**，不是格距；误传 0.022 会得到 30 点的退化网。
2. **`cloth.step` 的第二参是配置对象**，不是 Collider 实例；漏传 `gravity` 直接抛错。
3. **模拟后必须清空 morph 位移**：顶点已是求值后的绝对位置，保留 morph 会在渲染时
   再叠加一次形变，把布料撕出一个个洞。
4. **同一件衣服的多块几何不要合并后模拟**：各块绕序/法线不一致，合并后模拟方向错乱。
5. 模拟只在生成时跑一次；参数变化就重新生成 + 重新模拟（约 0.1 s）。

## 已知限制

- 模拟后服装不再跟随 morph 实时变形（见坑 3），改身形会重新生成。
- 裤装（臀管 + 腿管）在腰臀区的共面问题**未解决**，本轮未包含裤装重写。
