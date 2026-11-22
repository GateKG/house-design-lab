// Contract tests: the website must compute exactly what Python computes, for the same designs.
// The golden cases come from `uv run hdl web-fixtures` (src/hdl/cli.py).
import { describe, expect, test } from "vitest";
import golden from "../data/golden.json";
import { type Design, defaults, isValid, variants } from "../domain/design";
import { designFeatures, geometry } from "../domain/features";

interface Case {
  design: Design;
  variants: { id: string; design: Design }[];
  geometry: Record<string, number>;
  features: Record<string, number | string>;
}

const cases = (golden as unknown as { cases: Case[] }).cases;

function expectClose(actual: number, expected: number, what: string) {
  const tol = 1e-9 * Math.max(1, Math.abs(expected));
  if (Math.abs(actual - expected) > tol) throw new Error(`${what}: ${actual} != ${expected}`);
}

describe("the website follows the shared schema", () => {
  test("the default design is valid", () => {
    expect(isValid(defaults())).toBe(true);
  });

  test("an impossible design is rejected", () => {
    expect(isValid({ ...defaults(), floors: 4 })).toBe(false);
    expect(isValid({ ...defaults(), floors: 1, floor_area_m2: 800 })).toBe(false);
  });
});

describe.each(cases.map((c, i) => [i, c] as const))("golden case %i", (_, c) => {
  test("offers exactly the same single changes as Python", () => {
    const got = variants(c.design);
    expect(got.map((v) => v.change.id)).toEqual(c.variants.map((v) => v.id));
    got.forEach((v, k) => expect(v.design).toEqual(c.variants[k].design));
  });

  test("builds the same geometry", () => {
    const g = geometry(c.design);
    for (const [key, value] of Object.entries(c.geometry)) expectClose(g[key], value, key);
  });

  test("computes the same model inputs", () => {
    const f = designFeatures(c.design);
    for (const [key, value] of Object.entries(c.features)) {
      if (typeof value === "string") expect(f[key]).toBe(value);
      else expectClose(Number(f[key]), value, key);
    }
  });
});
