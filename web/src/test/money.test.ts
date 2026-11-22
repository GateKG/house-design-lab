import { describe, expect, test } from "vitest";
import { OTHER_KWH_PER_M2, UTILITY, electricityKwh, parseCsv, periodBill, schedule, yearlyBill } from "../domain/money";

describe("tariffs", () => {
  test("the CSV reader keeps quoted commas", () => {
    expect(parseCsv('a,b\r\n"x, ""y""",2\n')).toEqual([{ a: 'x, "y"', b: "2" }]);
  });

  test("every location has a tariff for both kinds of household", () => {
    for (const location of Object.keys(UTILITY)) {
      for (const payer of ["national", "expat"] as const) {
        const s = schedule(location, payer);
        expect(s.slabs.length).toBeGreaterThan(0);
        expect(s.slabs[0].from).toBe(0);
      }
    }
  });

  test("a DEWA month of 3,000 kWh: two slabs, fuel surcharge and VAT", () => {
    // (2,000 x 23 + 1,000 x 28 + 3,000 x 6) fils = AED 920, plus 5% VAT
    expect(periodBill(schedule("dubai", "national"), 3000)).toBeCloseTo(966, 6);
  });

  test("TAQA counts kWh per day and charges nationals and expatriates differently", () => {
    const national = schedule("abu_dhabi", "national");
    expect(national.basis).toBe("day");
    expect(periodBill(national, 300)).toBeCloseTo(300 * 0.067 * 1.05, 6);
    expect(yearlyBill(schedule("abu_dhabi", "expat"), 100_000)).toBeGreaterThan(yearlyBill(national, 100_000));
  });

  test("bills grow with use", () => {
    const s = schedule("sharjah", "national");
    expect(yearlyBill(s, 80_000)).toBeGreaterThan(yearlyBill(s, 60_000));
  });
});

describe("electricity", () => {
  test("lights and appliances follow the simulation's usage profile", () => {
    // 6.8 W/m2 x 8.32 full-load hours + 5.4 W/m2 x 10.84 hours, every day of the year
    expect(OTHER_KWH_PER_M2).toBeCloseTo(42.016, 2);
  });

  test("the AC turns heat into electricity through its COP", () => {
    expect(electricityKwh(30_000, 0, 3)).toBe(10_000);
    expect(electricityKwh(30_000, 100, 3)).toBeCloseTo(10_000 + 100 * OTHER_KWH_PER_M2, 6);
  });
});
