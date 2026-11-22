/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The site is served from a sub-path on GitHub Pages (https://<user>.github.io/house-design-lab/).
export default defineConfig({
  base: "./",
  plugins: [react()],
  server: { fs: { allow: [".."] } }, // the shared schema lives in ../schema
  // the assistant's AI runtime (WebLLM, ~6 MB) is its own chunk, loaded only when a visitor turns it on
  build: { chunkSizeWarningLimit: 7000 },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
  },
});
