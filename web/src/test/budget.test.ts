// The first visit's download and the speed of a ranking stay within budget. The page downloads the heat
// model (seven ONNX files, shipped gzip-compressed by scripts/sync-model.mjs) and onnxruntime-web's
// WebAssembly file, and ranks the villa with all its single changes after every edit. The budgets are about
// 10% above the sizes measured and about 3 times the speed measured on 26 Nov 2026 (results/web_speed.json;
// npm run measure:speed saves it again). Uses models/uae_heat, or HDL_MODEL_DIR.
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { cpus, tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, beforeAll, describe, expect, test } from "vitest";
import { defaults } from "../domain/design";
import { HeatModel, unpack } from "../domain/model";
import { analyse } from "../domain/rank";

const web = fileURLToPath(new URL("../../", import.meta.url));
const root = resolve(web, "..");
const dir = resolve(root, process.env.HDL_MODEL_DIR ?? join("models", "uae_heat"));
const present = existsSync(join(dir, "inputs.json"));

const MB = 1_000_000;
const MODEL_BUDGET = 7.0 * MB; // the seven .onnx.gz files: 6.31 MB measured (38.38 MB as plain ONNX)
const WASM_BUDGET = 16.3 * MB; // onnxruntime-web's WebAssembly file: 14.85 MB measured
const RANK_BUDGET_MS = 30; // median time to rank the default villa: 9.1 ms measured

const ort = join(web, "node_modules", "onnxruntime-web");
const ortVersion = () => JSON.parse(readFileSync(join(ort, "package.json"), "utf-8")).version as string;

/** The WebAssembly file the build bundles: the one onnxruntime-web/wasm (imported by domain/model.ts) loads. */
function ortWasm(): string {
  const entry: string = JSON.parse(readFileSync(join(ort, "package.json"), "utf-8")).exports["./wasm"].import.default;
  const code = readFileSync(join(ort, entry), "utf-8");
  const names = new Set([...code.matchAll(/new URL\("([\w.-]+\.wasm)",\s*import\.meta\.url\)/g)].map((m) => m[1]));
  expect([...names], entry).toHaveLength(1);
  return join(ort, dirname(entry), [...names][0]);
}

/** A file's bytes as the page receives them from fetch. */
const fetched = (path: string) => Uint8Array.from(readFileSync(path)).buffer;

describe.runIf(present)("the first visit and the ranking stay within budget", () => {
  let shipped = ""; // a fresh folder that sync-model writes the shipped files to
  const gz = () => readdirSync(shipped).filter((f) => f.endsWith(".onnx.gz"));
  const sizes = (folder: string, files: string[]) => files.reduce((s, f) => s + statSync(join(folder, f)).size, 0);
  let model: HeatModel;
  let loadMs = 0;

  beforeAll(async () => {
    shipped = mkdtempSync(join(tmpdir(), "hdl-model-"));
    execFileSync(process.execPath, [join(web, "scripts", "sync-model.mjs"), shipped]); // as npm run sync-model writes them
    const info = JSON.parse(readFileSync(join(shipped, "inputs.json"), "utf-8"));
    const start = performance.now();
    model = await HeatModel.load(info, async (e) => unpack(fetched(join(shipped, `${e}.onnx.gz`))));
    loadMs = performance.now() - start;
  }, 60_000);
  afterAll(() => {
    if (shipped) rmSync(shipped, { recursive: true, force: true });
  });

  test("the model ships as gzip copies only, within the download budget", () => {
    const files = readdirSync(shipped);
    expect(files.filter((f) => f.endsWith(".onnx"))).toEqual([]);
    expect(gz().length).toBe(model.info.elements.length + (model.info.peak ? 1 : 0));
    expect(sizes(shipped, gz())).toBeLessThan(MODEL_BUDGET);
  });

  test("the shipped files decompress to exactly the trained model", async () => {
    for (const f of gz()) {
      const onnx = readFileSync(join(dir, f.slice(0, -".gz".length)));
      expect(Buffer.from(await unpack(fetched(join(shipped, f)))).equals(onnx), f).toBe(true);
    }
    // a server that sends .gz files with Content-Encoding: gzip hands the page bytes already decompressed
    const plain = readFileSync(join(dir, `${model.info.elements[0]}.onnx`));
    expect(Buffer.from(await unpack(fetched(join(dir, `${model.info.elements[0]}.onnx`)))).equals(plain)).toBe(true);
  });

  test("onnxruntime-web's WebAssembly file stays within the download budget", () => {
    expect(statSync(ortWasm()).size).toBeLessThan(WASM_BUDGET);
  });

  test("ranking the default villa (the design and all its single changes) stays fast", async () => {
    const design = defaults();
    for (let i = 0; i < 3; i++) await analyse(model, design); // warm-up
    const ms: number[] = [];
    for (let i = 0; i < 20; i++) {
      const start = performance.now();
      await analyse(model, design);
      ms.push(performance.now() - start);
    }
    ms.sort((a, b) => a - b);
    const median = (ms[9] + ms[10]) / 2;
    const p90 = ms[17]; // nearest rank: the 18th of 20
    if (process.env.WRITE_RESULTS) {
      const options = (await analyse(model, design)).options.length;
      const round = (x: number) => Math.round(10 * x) / 10;
      const doc = {
        description:
          `Speed of ranking the default villa (the design and its ${options} single changes) with the website's code ` +
          "in Node, median and 90th percentile of 20 runs after 3 warm-up runs; the model's loading time from the " +
          "shipped files (decompressing them and starting the sessions, no download); the first visit's download " +
          "(web/src/test/budget.test.ts, npm run measure:speed)",
        rank_ms_median: round(median),
        rank_ms_p90: round(p90),
        load_ms: Math.round(loadMs),
        model_bytes: sizes(
          dir,
          gz().map((f) => f.slice(0, -".gz".length)),
        ),
        model_bytes_shipped: sizes(shipped, gz()),
        wasm_bytes: statSync(ortWasm()).size,
        node: process.version,
        cpu: cpus()[0]?.model.trim() ?? "unknown",
        runtime: `onnxruntime-web ${ortVersion()} (wasm, Node)`,
        date: new Date().toLocaleDateString("en-CA"), // local date, YYYY-MM-DD
      };
      writeFileSync(join(root, "results", "web_speed.json"), `${JSON.stringify(doc, null, 1)}\n`);
    }
    expect(median).toBeLessThan(RANK_BUDGET_MS);
  }, 60_000);
});
