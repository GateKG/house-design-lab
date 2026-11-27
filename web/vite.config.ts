/// <reference types="vitest/config" />
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { type Plugin, defineConfig } from "vite";

/**
 * Dev server only: the assistant scoring page (#assistant-eval) reads the AI model's stored answers from
 * results/assistant_llm.json (GET) and saves its scores there (POST).
 */
function saveAssistantScores(): Plugin {
  const file = new URL("../results/assistant_llm.json", import.meta.url);
  return {
    name: "save-assistant-scores",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/__assistant-scores", (req, res) => {
        if (req.method === "GET") {
          const stored = existsSync(file);
          res.statusCode = stored ? 200 : 404;
          res.setHeader("Content-Type", "application/json");
          res.end(stored ? readFileSync(file) : "null");
          return;
        }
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
            writeFileSync(file, `${JSON.stringify(scores, null, 1)}\n`);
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
