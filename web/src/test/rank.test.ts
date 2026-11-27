import { describe, expect, test } from "vitest";
import { defaults, variants } from "../domain/design";
import { type Predictor, analyse, toHeat } from "../domain/rank";

// A stand-in model whose heat follows a few inputs, so different changes give different savings.
const fake: Predictor = {
  info: { inputs: [], categories: {}, ranges: { floor_area_m2: [250, 1200] }, elements: [], per_m2: true },
  async predict(rows) {
    return rows.map((r) => {
      const area = Number(r.floor_area_m2);
      return {
        heat_windows_m2: 400 * Number(r.sun_glass_W_per_floor) * area + 50 * Number(r.ua_glass_per_floor) * area,
        heat_walls_m2: 30 * Number(r.ua_wall_per_floor) * area,
        heat_roof_m2: 60 * Number(r.roof_sun_per_floor) * area,
        heat_floor_m2: 5 * area,
        heat_air_m2: 100 * Number(r.ach) * area,
        heat_indoor_m2: 80 * area,
      };
    });
  },
};

describe("ranking single changes", () => {
  test("every change that fits is scored, biggest saving first", async () => {
    const design = defaults();
    const a = await analyse(fake, design);
    expect(a.options).toHaveLength(variants(design).length);
    const savings = a.options.map((o) => o.saving);
    expect(savings).toEqual([...savings].sort((x, y) => y - x));
    for (const o of a.options) {
      expect(o.saving).toBeCloseTo(a.heat.total - o.heat.total, 6);
      expect(o.savingPct).toBeCloseTo((100 * o.saving) / a.heat.total, 6);
    }
    expect(a.outOfRange).toEqual([]);
  });

  test("the total is the sum of the elements", () => {
    const h = toHeat({
      heat_windows_m2: 1,
      heat_walls_m2: 2,
      heat_roof_m2: 3,
      heat_floor_m2: 4,
      heat_air_m2: 5,
      heat_indoor_m2: 6,
    });
    expect(h.total).toBe(21);
  });

  test("a model without an element is refused", () => {
    expect(() => toHeat({ heat_windows_m2: 1 })).toThrow(/walls/);
  });

  test("a design outside the training range is flagged", async () => {
    const narrow = { ...fake, info: { ...fake.info, ranges: { floor_area_m2: [250, 400] as [number, number] } } };
    const a = await analyse(narrow, defaults());
    expect(a.outOfRange.map((o) => o.input)).toEqual(["floor_area_m2"]);
  });
});
