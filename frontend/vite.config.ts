import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the API runs separately; requests to /api are forwarded so the app stays same-origin
// (the session cookie is SameSite=Strict). In Docker, nginx does the same forwarding.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", changeOrigin: false } },
  },
  preview: {
    port: 4173,
    proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", changeOrigin: false } },
  },
  build: { chunkSizeWarningLimit: 1500 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
