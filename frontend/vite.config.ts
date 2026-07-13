import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Bind to all interfaces so the dev server is reachable over the LAN
    // (e.g. http://<this-machine-ip>:5173). Set HOST=127.0.0.1 to keep it
    // localhost-only. The backend stays on localhost — /api is proxied to it
    // server-side, so FastAPI is never exposed to the network.
    host: process.env.HOST || true,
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
