/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the UI runs on :5173 and forwards API calls to FastAPI on :8000,
// so the browser sees one origin. In Docker, nginx does the same forwarding.
const API_URL = process.env.API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": API_URL,
      "/health": API_URL,
    },
  },
  test: {
    environment: "jsdom",
  },
});
