import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The API runs on 8000 by default; set API_PROXY_TARGET when that port is taken.
const apiTarget = process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
