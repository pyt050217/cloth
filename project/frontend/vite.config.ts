import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      input: {
        // 主应用 + 独立的试穿算法验证页（仅开发/验证用，会上线但不出现在导航）
        main: 'index.html',
        'tryon-lab': 'tryon-lab.html',
      },
    },
  },
  server: {
    // 开发期同源：浏览器只和 5173 说话，/api 全部转给后端。
    // 这样会话 Cookie 与 CSRF Cookie 都是同源 Cookie，不需要开 CORS。
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: false,
      },
    },
  },
})
