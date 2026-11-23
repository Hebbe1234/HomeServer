/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Conservative target for older tablets (Safari 15+, Chrome 90+), see the web frontend design.
export default defineConfig({
  plugins: [react()],
  build: {
    target: ["es2020", "safari15", "chrome90"],
    outDir: "dist",
  },
  server: {
    // `npm run dev` talks to a hub running on the dev machine.
    proxy: { "/health": "http://127.0.0.1:8000" },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/setupTests.ts"],
    include: ["src/**/*.test.{ts,tsx}"], // e2e/ belongs to Playwright
  },
});
