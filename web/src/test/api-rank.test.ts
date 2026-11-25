// Contract test: the website ranks every change exactly as the Python API does, with the same shipped model
// files. `uv run hdl web-fixtures` writes the API's answers to src/data/rank_golden.json after each release.
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { beforeAll, describe, expect, test } from "vitest";
import type { Design } from "../domain/design";
import { HeatModel } from "../domain/model";
import { ELEMENTS, analyse } from "../domain/rank";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const dir = resolve(root, process.env.HDL_MODEL_DIR ?? join("models", "uae_heat"));
const fixture = fileURLToPath(new URL("../data/rank_golden.json", import.meta.url));
const present = existsSync(join(dir, "inputs.json")) && existsSync(fixture);

interface ApiCase {
  design: Design;
  heat_kwh: Record<string, number>;
  options: { change: string; heat_kwh: number }[];
}

describe.runIf(present)("the website and the API rank changes the same way", () => {
  const data = present ? JSON.parse(readFileSync(fixture, "utf-8")) : { cases: [], model_files_sha256: {} };
  const cases: ApiCase[] = data.cases;
  let model: HeatModel;
  beforeAll(async () => {
    const info = JSON.parse(readFileSync(join(dir, "inputs.json"), "utf-8"));
    model = await HeatModel.load(info, async (e) => readFileSync(join(dir, `${e}.onnx`)));
  });

  test("the API's answers were written with the shipped model files", () => {
    const meta = JSON.parse(readFileSync(join(dir, "model.json"), "utf-8"));
    expect(meta.release?.onnx_sha256).toEqual(data.model_files_sha256);
  });

  test.each(cases.map((c, i) => [i, c] as const))("design %i", async (_, c) => {
    const result = await analyse(model, c.design);
    for (const e of ELEMENTS) expect(result.heat[e]).toBeCloseTo(c.heat_kwh[e], 2);
    expect(result.heat.total).toBeCloseTo(c.heat_kwh.total, 2);
    const ours = [...result.options].sort((a, b) => a.heat.total - b.heat.total);
    expect(ours.map((o) => o.change.id)).toEqual(c.options.map((o) => o.change));
    ours.forEach((o, i) => expect(o.heat.total).toBeCloseTo(c.options[i].heat_kwh, 2));
  });
});
