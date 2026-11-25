// Copy the trained UAE heat model (and its test scores, when present) into public/model/, where the site
// serves it. Source: models/uae_heat, or HDL_MODEL_DIR (relative to the repo root). Each ONNX file is
// written gzip-compressed as <name>.onnx.gz (about a sixth of its size) and the page decompresses it
// (src/domain/model.ts). An optional argument names another, empty folder to write to (budget.test.ts).
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const web = fileURLToPath(new URL("..", import.meta.url));
const root = resolve(web, "..");
const from = resolve(root, process.env.HDL_MODEL_DIR ?? join("models", "uae_heat"));
const to = process.argv[2] ? resolve(process.argv[2]) : join(web, "public", "model");

if (!existsSync(join(from, "inputs.json"))) {
  console.error(`No model in ${from}. Train it first: uv run hdl train-uae-model`);
  process.exit(1);
}
if (!process.argv[2]) rmSync(to, { recursive: true, force: true }); // public/model holds only these files
mkdirSync(to, { recursive: true });
for (const f of readdirSync(from)) {
  if (f.endsWith(".onnx")) writeFileSync(join(to, `${f}.gz`), gzipSync(readFileSync(join(from, f))));
  else if (f === "inputs.json" || f === "parity.json") copyFileSync(join(from, f), join(to, f));
}
const scores = join(root, "results", "uae_model_test.json"); // the shipped files' test scores (hdl score-uae-model)
if (existsSync(scores)) copyFileSync(scores, join(to, "scores.json"));
console.log(`Model copied from ${from} to ${to}`);
