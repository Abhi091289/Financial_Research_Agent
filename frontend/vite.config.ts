import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// In development, /api/* is forwarded to the FastAPI backend (no CORS setup needed).
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"] },
});
