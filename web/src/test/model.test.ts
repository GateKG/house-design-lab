// The browser runs the exported ONNX files and must reproduce Python's golden cases: same model
// matrix (encoding) and the same heat per element. Uses models/uae_heat, or HDL_MODEL_DIR.
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { beforeAll, describe, expect, test } from "vitest";
import type { Design } from "../domain/design";
import { designFeatures } from "../domain/features";
import { HeatModel, type ModelInfo, encode, outOfRange } from "../domain/model";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const dir = resolve(root, process.env.HDL_MODEL_DIR ?? join("models", "uae_heat"));
const present = existsSync(join(dir, "inputs.json"));

interface Golden {
  design: Design;
  inputs: Record<string, number | null>;
  expected_per_m2: Record<string, number>;
  expected_peak_kw_m2?: number;
  floor_area_m2: number;
}

const info: ModelInfo = {
  inputs: ["a", "kind"],
  categories: { kind: ["x", "y"] },
  ranges: { a: [1, 2] },
  elements: [],
  per_m2: true,
};

describe("encoding", () => {
  test("numbers go to single precision and categories to their position", () => {
    const x = encode(info, [
      { a: 0.35, kind: "y" },
      { a: 2, kind: "unknown" },
    ]);
    expect(Array.from(x.slice(0, 2))).toEqual([Math.fround(0.35), 1]);
    expect(x[2]).toBe(2);
    expect(Number.isNaN(x[3])).toBe(true);
  });

  test("inputs outside the training range are reported", () => {
    expect(outOfRange(info, { a: 1.5 })).toEqual([]);
    expect(outOfRange(info, { a: 3 })).toEqual([{ input: "a", value: 3, min: 1, max: 2 }]);
  });

  test("a value past an end by less than the slack is in range, by more is out", () => {
    // slack = 1e-6 x max(1, |min|, |max|): 1e-6 x 1200 = 0.0012 m2 at both ends of 250 to 1,200 m2
    const area: ModelInfo = { ...info, ranges: { floor_area_m2: [250, 1200] } };
    expect(outOfRange(area, { floor_area_m2: 1200.0011 })).toEqual([]);
    expect(outOfRange(area, { floor_area_m2: 249.9989 })).toEqual([]);
    expect(outOfRange(area, { floor_area_m2: 1200.0013 })).toEqual([
      { input: "floor_area_m2", value: 1200.0013, min: 250, max: 1200 },
    ]);
    expect(outOfRange(area, { floor_area_m2: 249.9987 })).toEqual([
      { input: "floor_area_m2", value: 249.9987, min: 250, max: 1200 },
    ]);
    // ends below 1 still get 1e-6: air changes of 0.2 to 0.5 an hour
    const air: ModelInfo = { ...info, ranges: { ach: [0.2, 0.5] } };
    expect(outOfRange(air, { ach: 0.5000009 })).toEqual([]);
    expect(outOfRange(air, { ach: 0.5000011 })).toEqual([{ input: "ach", value: 0.5000011, min: 0.2, max: 0.5 }]);
  });
});

// In CI the trained model must be there; locally the check waits until it has been trained.
test.runIf(process.env.CI)("the trained model is in the repository", () => {
  expect(present, dir).toBe(true);
});

describe.runIf(present)("the browser reproduces the trained model", () => {
  const golden: Golden[] = present ? JSON.parse(readFileSync(join(dir, "golden_cases.json"), "utf-8")).cases : [];
  let model: HeatModel;
  beforeAll(async () => {
    const info = JSON.parse(readFileSync(join(dir, "inputs.json"), "utf-8"));
    model = await HeatModel.load(info, async (e) => readFileSync(join(dir, `${e}.onnx`)));
  });

  test.each(golden.map((g, i) => [i, g] as const))("golden case %i", async (_, g) => {
    const row = designFeatures(g.design);
    const x = encode(model.info, [row]);
    model.info.inputs.forEach((name, j) => {
      const want = g.inputs[name];
      if (want === null) expect(Number.isNaN(x[j]), name).toBe(true);
      else expect(x[j], name).toBe(Math.fround(want));
    });
    const [got] = await model.predictRaw([row]);
    for (const [element, want] of Object.entries(g.expected_per_m2)) {
      expect(Math.abs(got[element] - want), element).toBeLessThanOrEqual(0.01); // kWh per m2 a year
    }
    if (model.info.peak) {
      expect(Math.abs(got[model.info.peak] - Number(g.expected_peak_kw_m2))).toBeLessThanOrEqual(1e-4); // kW per m2
    }
    const [kwh] = await model.predict([row]);
    expect(kwh[model.info.elements[0]]).toBeCloseTo(got[model.info.elements[0]] * g.floor_area_m2, 6);
  });
});
