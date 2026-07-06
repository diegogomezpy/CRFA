import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Honor an externally assigned port (e.g. the preview harness's PORT).
    port: process.env.PORT ? Number(process.env.PORT) : 5173,
    // Proxy API calls to the FastAPI backend (uvicorn crfa.api.app:app on :8000).
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
