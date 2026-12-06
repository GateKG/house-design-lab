// Contract tests: the website must compute exactly what Python computes, for the same designs.
// The golden cases come from `uv run hdl web-fixtures` (src/hdl/cli.py).
import { describe, expect, test } from "vitest";
import golden from "../data/golden.json";
import { type Design, defaults, fromSim, isValid, toSim, variants } from "../domain/design";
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

describe("an L, T, U, H or Z is named from its north side", () => {
  const u: Design = {
    ...defaults(),
    shape: "u",
    front_faces: "N",
    glass_front_pct: 30,
    glass_back_pct: 15,
    glass_left_pct: 45,
    glass_right_pct: 10,
  };

  test("the simulator sees the same villa turned a quarter turn, its glass sides renamed", () => {
    expect(toSim(u)).toMatchObject({
      front_faces: "W",
      glass_left_pct: 30,
      glass_right_pct: 15,
      glass_back_pct: 45,
      glass_front_pct: 10,
    });
    expect(fromSim(toSim(u))).toEqual(u);
  });

  test("other shapes keep the simulator's names", () => {
    const box = { ...u, shape: "box" };
    expect(toSim(box)).toBe(box);
  });

  test("each side takes the range its simulated side had", () => {
    expect(isValid(u)).toBe(true); // 45% on the left: that wall was simulated up to 50%
    expect(isValid({ ...u, glass_front_pct: 40 })).toBe(false); // the open side was simulated up to 35%
    expect(isValid({ ...u, glass_right_pct: 5 })).toBe(false); // the arm wall was simulated from 10%
  });
});

describe.each(cases.map((c, i) => [i, c] as const))("golden case %i", (_, c) => {
  test("offers exactly the same single changes as Python", () => {
    const got = variants(c.design);
    expect(got.map((v) => v.change.id)).toEqual(c.variants.map((v) => v.id));
    got.forEach((v, k) => expect(v.design).toEqual(c.variants[k].design));
  });

  test("builds the same geometry", () => {
    const g = geometry(toSim(c.design));
    for (const [key, value] of Object.entries(c.geometry)) expectClose(g[key], value, key);
  });

  test("computes the same model inputs", () => {
    const f = designFeatures(toSim(c.design));
    for (const [key, value] of Object.entries(c.features)) {
      if (typeof value === "string") expect(f[key]).toBe(value);
      else expectClose(Number(f[key]), value, key);
    }
  });
});
