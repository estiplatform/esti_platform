import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
export default defineConfig({
  base: "./", plugins: [react()], build: { target: "es2022", chunkSizeWarningLimit: 1600 },
  server: { port: 5173, proxy: { "/api": { target: "http://localhost:4310", changeOrigin: true, configure: p => p.on("proxyReq", r => r.removeHeader("origin")) } } }
});
