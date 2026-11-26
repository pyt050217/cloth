# AI Wardrobe 前端（骨架）

面向大学生/留学生的 AI 穿搭助手前端，第 8 周只搭 React + TypeScript + Vite 骨架。

## 是什么

一个 Vite 官方 react-ts 模板的最小化工程：首页只显示项目名「AI Wardrobe」和后端健康检查状态的占位说明。

## 怎么用

```bash
npm ci          # 按 package-lock.json 装依赖
npm run dev     # 开发服务器（默认 http://localhost:5173）
npm run build   # 构建到 dist/
npm run preview # 本地预览构建产物
```

## 目录

| 路径 | 作用 |
|---|---|
| `index.html` | 页面入口 |
| `src/main.tsx` | 挂载 React 到页面 |
| `src/App.tsx` | 首页组件 |
| `src/App.css` / `src/index.css` | 样式 |
| `vite.config.ts` | Vite 构建配置 |
| `tsconfig*.json` | TypeScript 配置 |

后续前端只通过 `/api` 接口与后端通信（见 docs/design.md 的分层约定）。
