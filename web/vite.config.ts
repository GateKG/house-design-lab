/// <reference types="vitest/config" />
import { writeFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { type Plugin, defineConfig } from "vite";

/** Dev server only: the assistant scoring page (#assistant-eval) saves its scores to results/. */
function saveAssistantScores(): Plugin {
  return {
    name: "save-assistant-scores",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/__assistant-scores", (req, res) => {
        if (req.method !== "POST") {
          res.statusCode = 405;
          res.end();
          return;
        }
        let body = "";
        req.on("data", (chunk) => {
          body += chunk;
        });
        req.on("end", () => {
          try {
            const scores = JSON.parse(body);
            writeFileSync(new URL("../results/assistant_llm.json", import.meta.url), `${JSON.stringify(scores, null, 1)}\n`);
            res.statusCode = 204;
          } catch {
            res.statusCode = 400;
          }
          res.end();
        });
      });
    },
  };
}

// The site is served from a sub-path on GitHub Pages (https://<user>.github.io/house-design-lab/).
export default defineConfig({
  base: "./",
  plugins: [react(), saveAssistantScores()],
  server: { fs: { allow: [".."] } }, // the shared schema lives in ../schema
  // the assistant's AI runtime (WebLLM, ~6 MB) is its own chunk, loaded only when a visitor turns it on
  build: { chunkSizeWarningLimit: 7000 },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
  },
});
