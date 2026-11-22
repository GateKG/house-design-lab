// Copy the trained UAE heat model (and its test scores, when present) into public/model/,
// where the site serves it. Source: models/uae_heat, or HDL_MODEL_DIR (relative to the repo root).
import { copyFileSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const web = fileURLToPath(new URL("..", import.meta.url));
const root = resolve(web, "..");
const from = resolve(root, process.env.HDL_MODEL_DIR ?? join("models", "uae_heat"));
const to = join(web, "public", "model");

if (!existsSync(join(from, "inputs.json"))) {
  console.error(`No model in ${from}. Train it first: uv run hdl evaluate-uae-model`);
  process.exit(1);
}
rmSync(to, { recursive: true, force: true });
mkdirSync(to, { recursive: true });
const keep = (f) => f.endsWith(".onnx") || f === "inputs.json" || f === "parity.json";
for (const f of readdirSync(from).filter(keep)) copyFileSync(join(from, f), join(to, f));
const scores = join(root, "results", "uae_model.json");
if (existsSync(scores)) copyFileSync(scores, join(to, "scores.json"));
console.log(`Model copied from ${from} to ${to}`);
