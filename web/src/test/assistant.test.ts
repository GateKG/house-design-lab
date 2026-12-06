import type { AppConfig } from "@mlc-ai/web-llm";
import { describe, expect, test } from "vitest";
import cases from "../assistant/cases.json";
import { type Case, score } from "../assistant/evaluate";
import { applyIntent, intentSchema, readIntent } from "../assistant/intent";
import { generateCases } from "../assistant/generate";
import { drivers, optionName, reply, valueText } from "../assistant/reply";
import { parseRules } from "../assistant/rules";
import { LLM_MODEL, LLM_REVISION, extractJson, pinned, systemPrompt } from "../assistant/llm";
import { defaults, isValid, schema } from "../domain/design";
import { type Predictor, analyse } from "../domain/rank";
import { aed, kwh } from "../ui/format";
import { setField } from "../ui/rules";
import { knownNumbers, unknownNumbers } from "./replyNumbers";

const sets = cases as unknown as { dev: Case[]; heldout: Case[]; blind?: Case[] };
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
    for (const c of [...sets.dev, ...sets.heldout, ...(sets.blind ?? [])]) {
      // set the way the app sets them: each value in turn, the rest pulled into range (the front of an L, T, U, H or Z
      // was simulated with at most 35% glass, so "big windows on the front" of an H is held at 35%)
      for (const k of Object.keys(c.set)) expect(schema.properties[k], k).toBeDefined();
      const d = Object.entries(c.set).reduce((acc, [k, v]) => setField(acc, k, v as string | number), defaults());
      expect(isValid(d), c.text).toBe(true);
    }
  });

  test("word matching handles the messages its rules were written from", async () => {
    const s = await score(sets.dev, parseRules);
    expect(s.failures.map((f) => f.text)).toEqual([]);
  });

  test("word matching on the 20 'heldout' messages stays at or above its first measured score", async () => {
    // Measured once when these messages were written; a regression gate. They were written with the first rules,
    // so this is not a clean test of new wording.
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
    const a = applyIntent(
      defaults(),
      { set: { location: "al_dhafra" }, question: "summary" },
      (l) => l !== "al_dhafra",
    );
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

  test("the LLM's files are read from the commit it was scored with, with WebLLM's own compiled library", async () => {
    const { prebuiltAppConfig } = await import("@mlc-ai/web-llm");
    const record = (c: AppConfig) => c.model_list.find((m) => m.model_id === LLM_MODEL);
    expect(record(pinned(prebuiltAppConfig))?.model).toBe(
      `https://huggingface.co/mlc-ai/${LLM_MODEL}/resolve/${LLM_REVISION}/`,
    );
    expect(record(pinned(prebuiltAppConfig))?.model_lib).toBe(record(prebuiltAppConfig)?.model_lib);
  });
});

describe("replies are written by the app from the model's numbers", () => {
  test("a change is applied and reported with before and after heat", async () => {
    const design = defaults();
    const intent = parseRules("we have low-e glass");
    const applied = applyIntent(design, intent, everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const lines = reply({
      before,
      after,
      changed: applied.changed,
      rejected: [],
      question: intent.question,
      bill: (h) => h / 10,
    });
    expect(lines[0]).toContain("Solar-control low-e");
    // the villa's own heat and bill first, then the difference the change made to the same villa
    expect(lines[1]).toBe(
      `Your villa now takes in about ${kwh(after.heat.total)} of heat a year for its air conditioner to remove (${kwh(after.heat.total / 500)} for each m² of floor), and its electricity bill is about ${aed(after.heat.total / 10)} a year at the TAQA tariff.`,
    );
    expect(lines[2]).toContain(`${kwh(before.heat.total - after.heat.total, 2)} less heat`);
    expect(lines[2]).toContain("than before this update");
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
  const text = reply({
    before: a,
    after: b,
    changed: applied.changed,
    kept: applied.kept,
    rejected: [],
    question: "summary",
    bill: (h) => h / 10,
  }).join(" ");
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

describe("every number in a reply is one the app computed", () => {
  // The app's templates (reply.ts) write every reply from the analysis, the design, the change catalogue and
  // the schema, so this holds by construction; these tests check it on every build. The check compares whole
  // numbers, so a changed or added number fails it, even one that appears inside a known number.
  const bill = (h: number) => 2000 + h / 25;

  test.each(generateCases(40, 7).map((c, i) => [i, c] as const))("generated message %i", async (_, c) => {
    const design = defaults();
    const intent = parseRules(c.text);
    const applied = applyIntent(design, intent, everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const known = knownNumbers(before, after, bill, applied.rejected);
    for (const question of ["summary", "biggest_source", "best_free", "best_paid", "best_overall"] as const) {
      const text = reply({ before, after, changed: applied.changed, rejected: applied.rejected, question, bill }).join(
        " ",
      );
      expect(unknownNumbers(text, known), text).toEqual([]);
    }
  });

  describe("the check catches a number the app did not compute", () => {
    // "Your villa now takes in about 117,000 kWh of heat a year ... That is 32,000 kWh less heat (22%) than
    // before this update ... Changes that would cut the heat most: Insulate the walls to Estidama level ..."
    async function lowEGlass() {
      const design = { ...defaults(), front_faces: "W", wall_colour: "dark", roof_colour: "dark" }; // a fixed villa, whatever the form starts with
      const applied = applyIntent(design, parseRules("we have low-e glass"), everywhere);
      const before = await analyse(fake, design);
      const after = await analyse(fake, applied.design);
      const text = reply({
        before,
        after,
        changed: applied.changed,
        rejected: [],
        question: "best_overall",
        bill,
      }).join(" ");
      return { text, known: knownNumbers(before, after, bill) };
    }

    test("the reply as the app wrote it passes", async () => {
      const { text, known } = await lowEGlass();
      expect(unknownNumbers(text, known)).toEqual([]);
    });

    test("the heat figure 1 kWh higher", async () => {
      const { text, known } = await lowEGlass();
      expect(text).toContain("about 117,000 kWh of heat a year");
      expect(unknownNumbers(text.replace("117,000 kWh of heat", "117,001 kWh of heat"), known)).toEqual(["117,001"]);
    });

    test("a different percentage, even one that appears inside a known number", async () => {
      const { text, known } = await lowEGlass();
      expect(text).toContain("less heat (22%) than before this update");
      // 17 is part of 117,000 and 17,000, so a search of the known text would have let it through
      expect(unknownNumbers(text.replace("(22%) than before", "(17%) than before"), known)).toEqual(["17"]);
    });

    test("an invented number added", async () => {
      const { text, known } = await lowEGlass();
      expect(unknownNumbers(`${text} Deep overhangs would save another 9,000 kWh.`, known)).toEqual(["9,000"]);
    });
  });

  // The language model only returns an Intent (llm.ts). The app reads it with readIntent, applies it with
  // applyIntent and writes the reply, the same path as for word matching (ui/Assistant.tsx).
  test.each([
    {
      answer: '<think>\n\n</think>\n\n{"set": {"floor_area_m2": 650, "glass_front_pct": 25}, "question": "summary"}',
      updated: "Updated: Built-up floor area → 650 m²; Glass on the front → 25%.",
      left: [],
    },
    {
      answer: '{"set": {"floors": 1, "floor_area_m2": 900, "glass_front_pct": 25}, "question": "best_overall"}',
      updated: "Updated: Floors → Ground floor only; Glass on the front → 25%.",
      left: [
        "Left as it was: Built-up floor area 900 m², not possible for this villa (the tool covers 250 to 700 here).",
      ],
    },
  ])("settings a language model picks are listed in the reply ($updated)", async ({ answer, updated, left }) => {
    const intent = readIntent(extractJson(answer));
    if (!intent) throw new Error(`the answer does not fit the schema: ${answer}`);
    const design = defaults();
    const applied = applyIntent(design, intent, everywhere);
    const before = await analyse(fake, design);
    const after = await analyse(fake, applied.design);
    const lines = reply({
      before,
      after,
      changed: applied.changed,
      kept: applied.kept,
      rejected: applied.rejected,
      question: intent.question,
      bill,
    });
    expect(lines[0]).toBe(updated);
    expect(lines.filter((l) => l.startsWith("Left as it was:"))).toEqual(left);
    expect(unknownNumbers(lines.join(" "), knownNumbers(before, after, bill, applied.rejected))).toEqual([]);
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
  const lines = reply({
    before: a,
    after: a,
    changed: [],
    rejected: [],
    question: "biggest_source",
    bill: (h) => h / 10,
  });
  expect(lines).toHaveLength(4); // the three largest sources, each with the design facts behind it
  expect(lines[0]).toMatch(/^In the villa on the form, most heat comes from the /);
  expect(lines.slice(1).join(" ")).toMatch(/glass|insulation|air|heat inside/);
});

describe("an advice question is answered without changing the villa", () => {
  const bill = (h: number) => 2000 + h / 25;
  test.each([
    ["Should I invest in better insulation?", ["roof", "walls"]],
    ["Is it worth changing to solar control glass?", ["glass_type"]],
    ["Would deep overhangs help?", ["shading"]],
    ["How much would I save with a white roof?", ["roof_colour"]],
  ])("%s", async (message, fields) => {
    const intent = parseRules(message);
    expect(intent.set).toEqual({});
    expect([...(intent.about ?? [])].sort()).toEqual(fields);
    const design = defaults();
    expect(applyIntent(design, intent, everywhere).changed).toEqual([]);
    const a = await analyse(fake, design);
    const lines = reply({
      before: a,
      after: a,
      changed: [],
      rejected: [],
      question: intent.question,
      about: intent.about,
      bill,
    });
    expect(lines[0]).toMatch(
      /would do for the villa on the form \(the form is not changed\):$|would not lower the heat/,
    );
    expect(unknownNumbers(lines.join(" "), knownNumbers(a, a, bill))).toEqual([]);
  });

  test("a statement next to the question is still read as what the villa has", () => {
    const intent = parseRules("Our villa has no insulation, should I add some?");
    expect(intent.set).toEqual({ walls: "none", roof: "none" });
    expect(intent.about).toBeUndefined();
  });

  test("a what-if still sets the change", () => {
    expect(parseRules("What if I add double glazing?").set).toEqual({ glass_type: "double_clear" });
  });
});

test.each([
  ["What would give me the biggest reduction in heat?", "best_overall"],
  ["Which change would cut the most heat?", "best_overall"],
  ["What lets in the most heat?", "biggest_source"],
  ["Where does most of the heat come in?", "biggest_source"],
])("the question in %s is %s", (message, question) => {
  expect(parseRules(message).question).toBe(question);
});

test("free changes are said to be for the drawings, with the best upgrade for a built villa", async () => {
  const a = await analyse(fake, defaults());
  const bill = (h: number) => 2000 + h / 25;
  const lines = reply({ before: a, after: a, changed: [], rejected: [], question: "best_free", bill });
  expect(lines[0]).toBe("Free changes, made on the drawings before the villa is built:");
  expect(lines).toContain("For a villa that is already built, these upgrades cut the most:");
  expect(lines.at(-1)).toBe(
    "The tool does not price upgrades: weigh these yearly savings against what each one costs.",
  );
  expect(unknownNumbers(lines.join(" "), knownNumbers(a, a, bill))).toEqual([]);
});

test("a turn says where the front ends up, and a glass cut what it leaves", async () => {
  const a = await analyse(fake, { ...defaults(), front_faces: "W", wall_colour: "dark", roof_colour: "dark" });
  const names = a.options.map((o) => optionName(o, a.design));
  expect(names).toContain("Turn the house a quarter turn clockwise (front faces north)");
  expect(names).toContain("Smaller windows on the back (from 20% to 10% of that wall)");
  expect(names).toContain("Smaller windows on both sides (from 20% to 10% of each wall)");
});

test("air leaks are described as how often the air inside is replaced", () => {
  expect(drivers("air", defaults())).toContain("replaces all the air inside about every 2 hours");
});

describe("everyday questions about a topic are answered for the villa as it is", () => {
  test.each([
    ["What would be the best type of windows to use?", ["glass_type"]],
    ["Which glass is best for my villa?", ["glass_type"]],
    ["Do I need double glazing?", ["glass_type"]],
    ["What's the best insulation for the walls?", ["walls"]],
    ["Which roof insulation is best?", ["roof"]],
    ["What shading should I put on the windows?", ["shading"]],
    ["What colour should I paint the walls?", ["wall_colour"]],
    ["How do I stop air leaks?", ["air_tightness"]],
    ["Which direction should my villa face?", ["front_faces"]],
    ["What if I insulate the roof?", ["roof"]],
  ])("%s", (text, about) => {
    const intent = parseRules(text);
    expect(intent.about).toEqual(about);
    expect(intent.set).toEqual({}); // a question changes nothing on the form
  });

  test("a statement before the question is still what the villa has", () => {
    const intent = parseRules("We have single glazing. Which glass is best?");
    expect(intent.set).toEqual({ glass_type: "single_clear" });
    expect(intent.about).toEqual(["glass_type"]);
  });

  test("a what-if that names a value still sets it", () => {
    expect(parseRules("What if the front faced north?").set).toEqual({ front_faces: "N" });
    expect(parseRules("Let's say the roof were white").set).toEqual({ roof_colour: "light" });
    expect(parseRules("What happens if we rotate the main front to face north?").set).toEqual({ front_faces: "N" });
  });

  test("a question about one topic compares its best options", async () => {
    const a = await analyse(fake, defaults());
    const lines = reply({
      before: a,
      after: a,
      changed: [],
      rejected: [],
      question: "best_paid",
      about: ["glass_type"],
      bill: (h) => h / 10,
    });
    const glass = a.options.filter((o) => o.saving > 0 && o.design.glass_type !== a.design.glass_type);
    expect(lines.filter((l) => glass.some((o) => l.startsWith(o.change.label))).length).toBe(Math.min(3, glass.length));
  });
});

test.each([
  ["How big should my AC be?", { ac: true }],
  ["What size AC do I need?", { ac: true }],
  ["Hi", { chat: "greeting" }],
  ["Thanks!", { chat: "thanks" }],
  ["How does this work?", { chat: "help" }],
  ["What is a U-value?", { chat: "u_value" }],
  ["Can I install solar panels?", { chat: "outside" }],
  ["What temperature should I set my AC to?", { chat: "setpoint" }],
  ["Which room is the hottest?", { chat: "rooms" }],
])("%s gets its own answer", (text, expected) => {
  expect(parseRules(text)).toMatchObject(expected);
});

test("the AC size is answered from the model's peak, and a greeting with a fixed line", async () => {
  const a = { ...(await analyse(fake, defaults())), peakKw: 47 };
  const ac = reply({
    before: a,
    after: a,
    changed: [],
    rejected: [],
    question: "summary",
    ac: true,
    bill: (h) => h / 10,
  });
  expect(ac[0]).toContain("13.5 tons");
  const hi = reply({
    before: a,
    after: a,
    changed: [],
    rejected: [],
    question: "summary",
    chat: "greeting",
    bill: (h) => h / 10,
  });
  expect(hi).toHaveLength(1);
});
