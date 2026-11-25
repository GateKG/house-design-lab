import { describe, expect, test } from "vitest";
import cases from "../assistant/cases.json";
import { type Case, score } from "../assistant/evaluate";
import { applyIntent, intentSchema, readIntent } from "../assistant/intent";
import { generateCases } from "../assistant/generate";
import { reply, valueText } from "../assistant/reply";
import { parseRules } from "../assistant/rules";
import { extractJson, systemPrompt } from "../assistant/llm";
import { defaults, isValid, schema } from "../domain/design";
import { type Predictor, analyse } from "../domain/rank";
import { aed, kwh } from "../ui/format";
import { knownNumbers, numbersIn } from "./replyNumbers";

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
    expect(lines.join(" ")).toContain(`${kwh(before.heat.total)} on the villa as it was → ${kwh(after.heat.total)} now`);
  });

  test("every question type gets an answer", async () => {
    const a = await analyse(fake, defaults());
    for (const question of ["summary", "biggest_source", "best_free", "best_paid", "best_overall"] as const) {
      const lines = reply({ before: a, after: a, changed: [], rejected: [], question, bill: (h) => h / 10 });
      expect(lines.length, question).toBeGreaterThan(0);
    }
  });
});

test("settings a message states that the villa already had are confirmed, not passed over", async () => {
  const design = defaults(); // two floors, single clear glass
  const applied = applyIntent(design, parseRules("Two floors, single glazing, in Dubai"), everywhere);
  expect(applied.changed).toEqual(["location"]);
  expect(applied.kept.sort()).toEqual(["floors", "glass_type"]);
  const a = await analyse(fake, design);
  const b = await analyse(fake, applied.design);
  const text = reply({ before: a, after: b, changed: applied.changed, kept: applied.kept, rejected: [], question: "summary", bill: (h) => h / 10 }).join(" ");
  expect(text).toContain("Already set as you said:");
  expect(text).toContain(valueText("floors", 2));
  expect(text).toContain(valueText("glass_type", "single_clear"));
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

  test.each(generateCases(40, 7).map((c, i) => [i, c] as const))("generated message %i", async (_, c) => {
    const design = defaults();
    const intent = parseRules(c.text);
    const applied = applyIntent(design, intent, everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const known = knownNumbers(before, after, bill, applied.rejected);
    for (const question of ["summary", "biggest_source", "best_free", "best_paid", "best_overall"] as const) {
      const text = reply({ before, after, changed: applied.changed, rejected: applied.rejected, question, bill }).join(" ");
      for (const n of numbersIn(text)) expect(known, `${n} in: ${text}`).toContain(n);
    }
  });
});

test("a new region or size gives the villa's new bill, not a difference across two tariffs", async () => {
  const design = defaults();
  const bill = (h: number) => 1000 + h / 10; // the new villa's tariff and size
  for (const message of ["Our villa is in Dubai", "It is 650 square metres"]) {
    const applied = applyIntent(design, parseRules(message), everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const text = reply({ before, after, changed: applied.changed, rejected: [], question: "summary", bill }).join(" ");
    expect(text, message).toContain(`its electricity bill is about ${aed(bill(after.heat.total))} a year`);
    expect(text, message).not.toContain("a year on the bill");
  }
  // the same villa with a better glass still gets its saving
  const applied = applyIntent(design, parseRules("we have low-e glass"), everywhere);
  const text = reply({
    before: await analyse(fake, design),
    after: await analyse(fake, applied.design),
    changed: applied.changed,
    rejected: [],
    question: "summary",
    bill,
  }).join(" ");
  expect(text).toMatch(/less a year on the bill/);
});

test("a 'why' question is answered with the design facts behind the biggest sources", async () => {
  expect(parseRules("Why is my villa so hot?").question).toBe("biggest_source");
  const a = await analyse(fake, defaults());
  const lines = reply({ before: a, after: a, changed: [], rejected: [], question: "biggest_source", bill: (h) => h / 10 });
  expect(lines).toHaveLength(3);
  expect(lines.slice(1).join(" ")).toMatch(/glass|insulation|air|heat inside/);
});
