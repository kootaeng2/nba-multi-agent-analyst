import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 개발 중에는 백엔드(8000)로 프록시한다. CORS 허용 Origin(5173)과 포트를 맞춰야 WebSocket이 통과한다.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
});
