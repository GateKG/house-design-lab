import { describe, expect, test } from "vitest";
import cases from "../assistant/cases.json";
import { type Case, score } from "../assistant/evaluate";
import { applyIntent, intentSchema, readIntent } from "../assistant/intent";
import { generateCases } from "../assistant/generate";
import { drivers, reply, valueText } from "../assistant/reply";
import { parseRules } from "../assistant/rules";
import { extractJson, systemPrompt } from "../assistant/llm";
import { catalogue, defaults, isValid, schema } from "../domain/design";
import { ELEMENTS, type Predictor, analyse } from "../domain/rank";
import { aed, kwh, pct } from "../ui/format";

const sets = cases as unknown as { dev: Case[]; heldout: Case[] };
const everywhere = () => true;

// Stand-in model: heat follows a few inputs (as in rank.test.ts)
const fake: Predictor = {
  info: { inputs: [], categories: {}, ranges: {}, elements: [], per_m2: true },
  async predict(rows) {
    return rows.map((r) => {
      const a = Number(r.floor_area_m2);
      return {
        heat_windows_m2: (400 * Number(r.sun_glass_W_per_floor) + 50 * Number(r.ua_glass_per_floor)) * a,
        heat_walls_m2: 30 * Number(r.ua_wall_per_floor) * a,
        heat_roof_m2: 60 * Number(r.roof_sun_per_floor) * a,
        heat_floor_m2: 5 * a,
        heat_air_m2: 100 * Number(r.ach) * a,
        heat_indoor_m2: 80 * a,
      };
    });
  },
};

describe("labelled owner messages", () => {
  test("every labelled setting is a real setting with an allowed value", () => {
    for (const c of [...sets.dev, ...sets.heldout]) {
      const d = { ...defaults(), ...c.set };
      for (const k of Object.keys(c.set)) expect(schema.properties[k], k).toBeDefined();
      expect(isValid(d), c.text).toBe(true);
    }
  });

  test("word matching handles the messages its rules were written from", async () => {
    const s = await score(sets.dev, parseRules);
    expect(s.failures.map((f) => f.text)).toEqual([]);
  });

  test("word matching on held-out messages stays at or above its first measured score", async () => {
    // Measured once when the held-out set was written; a regression gate, not a tuning target.
    const s = await score(sets.heldout, parseRules);
    expect(s.fieldRecall).toBeGreaterThanOrEqual(0.75);
    expect(s.fieldPrecision).toBeGreaterThanOrEqual(0.75);
  });
});

describe("the app checks what a parser asks for", () => {
  test("answers that do not fit the schema are refused", () => {
    expect(readIntent("not json")).toBeNull();
    expect(readIntent('{"set": {"floors": 5}, "question": "summary"}')).toBeNull();
    expect(readIntent('{"set": {"colour": "pink"}, "question": "summary"}')).toBeNull();
    expect(readIntent('{"set": {"shape": "l"}, "question": "tell me a joke"}')).toBeNull();
    expect(readIntent('{"set": {"shape": "l", "floors": 2}, "question": "best_free"}')).toEqual({
      set: { shape: "l", floors: 2 },
      question: "best_free",
    });
  });

  test("a value the villa cannot take is reported and left out", () => {
    const one = applyIntent(defaults(), { set: { floors: 1, floor_area_m2: 900 }, question: "summary" }, everywhere);
    expect(one.design.floors).toBe(1);
    expect(one.design.floor_area_m2).toBe(500); // 900 m2 is too big for one floor, so the area stays
    expect(one.rejected.map((r) => r.field)).toEqual(["floor_area_m2"]);
    expect(isValid(one.design)).toBe(true);
  });

  test("a location without weather data is not used", () => {
    const a = applyIntent(defaults(), { set: { location: "al_dhafra" }, question: "summary" }, (l) => l !== "al_dhafra");
    expect(a.changed).toEqual([]);
    expect(a.rejected[0].reason).toMatch(/weather/);
  });

  test("the LLM's output schema lists every design setting", () => {
    const fields = (intentSchema() as { properties: { set: { properties: object } } }).properties.set.properties;
    expect(Object.keys(fields).sort()).toEqual(Object.keys(schema.properties).sort());
    for (const field of Object.keys(schema.properties)) expect(systemPrompt()).toContain(field);
  });

  test("the JSON is taken out of a model answer that opens with an empty think block", () => {
    const answer = ["<think>", "", "</think>", "", '{"set": {}, "question": "summary"}'].join("\n");
    expect(extractJson(answer)).toBe('{"set": {}, "question": "summary"}');
    expect(readIntent(extractJson(answer))).toEqual({ set: {}, question: "summary" });
  });
});

describe("replies are written by the app from the model's numbers", () => {
  test("a change is applied and reported with before and after heat", async () => {
    const design = defaults();
    const intent = parseRules("we have low-e glass");
    const applied = applyIntent(design, intent, everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const lines = reply({ before, after, changed: applied.changed, rejected: [], question: intent.question, bill: (h) => h / 10 });
    expect(lines[0]).toContain("Solar-control low-e");
    expect(lines.join(" ")).toContain(`${kwh(before.heat.total)} → ${kwh(after.heat.total)}`);
  });

  test("every question type gets an answer", async () => {
    const a = await analyse(fake, defaults());
    for (const question of ["summary", "biggest_source", "best_free", "best_paid", "best_overall"] as const) {
      const lines = reply({ before: a, after: a, changed: [], rejected: [], question, bill: (h) => h / 10 });
      expect(lines.length, question).toBeGreaterThan(0);
    }
  });
});

test("replies use the short name of a setting", async () => {
  const { fieldTitle } = await import("../assistant/reply");
  expect(fieldTitle("floor_area_m2")).toBe("Built-up floor area");
  expect(fieldTitle("glass_front_pct")).toBe("Glass on the front");
  expect(fieldTitle("shape")).toBe("Plan shape");
});

describe("no number in a reply differs from the model's", () => {
  // Every number the assistant shows must be one the app formatted from the analysis, the design or the
  // change catalogue. A number made up anywhere (for example by a language model) would fail this check.
  const bill = (h: number) => 2000 + h / 25;

  function facts(before: Awaited<ReturnType<typeof analyse>>, after: Awaited<ReturnType<typeof analyse>>): string {
    const out = [kwh(before.heat.total), kwh(after.heat.total), kwh(after.heat.total / Number(after.design.floor_area_m2))];
    const diff = Math.abs(after.heat.total - before.heat.total);
    out.push(pct((100 * diff) / before.heat.total), aed(Math.abs(bill(before.heat.total) - bill(after.heat.total))));
    const gross = ELEMENTS.reduce((s, e) => s + Math.max(0, after.heat[e]), 0);
    for (const e of ELEMENTS) out.push(pct((100 * after.heat[e]) / gross));
    for (const o of after.options) out.push(kwh(o.saving, 2), pct(o.savingPct), aed(bill(after.heat.total) - bill(o.heat.total)));
    for (const [k, v] of Object.entries(after.design)) out.push(valueText(k, v));
    for (const c of catalogue) out.push(c.label);
    for (const e of ELEMENTS) out.push(drivers(e, after.design)); // design facts from the schema, not model output
    out.push("“a two-floor L-shaped villa in Dubai, 600 m², front facing south, single glazing”", "250 to 1200 here", "250 to 700 here");
    return out.join(" | ");
  }

  test.each(generateCases(40, 7).map((c, i) => [i, c] as const))("generated message %i", async (_, c) => {
    const design = defaults();
    const intent = parseRules(c.text);
    const applied = applyIntent(design, intent, everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const known = facts(before, after);
    for (const question of ["summary", "biggest_source", "best_free", "best_paid", "best_overall"] as const) {
      const text = reply({ before, after, changed: applied.changed, rejected: applied.rejected, question, bill }).join(" ");
      for (const n of text.match(/\d[\d,]*(?:\.\d+)?/g) ?? []) expect(known, `${n} in: ${text}`).toContain(n);
    }
  });
});

test("a 'why' question is answered with the design facts behind the biggest sources", async () => {
  expect(parseRules("Why is my villa so hot?").question).toBe("biggest_source");
  const a = await analyse(fake, defaults());
  const lines = reply({ before: a, after: a, changed: [], rejected: [], question: "biggest_source", bill: (h) => h / 10 });
  expect(lines).toHaveLength(3);
  expect(lines.slice(1).join(" ")).toMatch(/glass|insulation|air|heat inside/);
});
