// The assistant's word matching, scored on every labelled set on every run: the scores must equal the record in
// results/assistant_word_matching.json and stay above the quality gate's floors (tests/test_quality_gate.py), so
// a change to the rules cannot leave a stale record. With WRITE_RESULTS=1 the record is written instead
// (npm run eval:assistant). The AI model is scored in the browser (#assistant-eval) because it needs WebGPU.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, test } from "vitest";
import cases from "../assistant/cases.json";
import { choose, combine } from "../assistant/combine";
import { type Case, score } from "../assistant/evaluate";
import { fingerprint, generateCases } from "../assistant/generate";
import type { Intent } from "../assistant/intent";
import { parseRules } from "../assistant/rules";
import { defaults, isValid } from "../domain/design";

const sets = cases as unknown as { dev: Case[]; heldout: Case[]; blind?: Case[] };

describe("generated owner messages", () => {
  test("are the same 300 on every machine and describe possible villas", () => {
    const a = generateCases();
    expect(a).toHaveLength(300);
    expect(generateCases().map((c) => c.text)).toEqual(a.map((c) => c.text));
    // pinned, so a different JavaScript engine (Node, a browser) cannot quietly score other messages
    expect(fingerprint(a)).toBe("c67b8e7f");
    for (const c of a) expect(isValid({ ...defaults(), ...c.set }), c.text).toBe(true);
  });

  test("word matching scores as recorded and above the floors", async () => {
    const all = {
      parser: "word matching (src/assistant/rules.ts)",
      generated: await score(generateCases(), parseRules),
      dev: await score(sets.dev, parseRules),
      heldout: await score(sets.heldout, parseRules),
      // written and labelled after the rules were frozen by agents that never saw the rules (cases.json)
      ...(sets.blind?.length ? { blind: await score(sets.blind, parseRules) } : {}),
    };
    expect(all.generated.fieldF1).toBeGreaterThanOrEqual(0.95);
    expect(all.heldout.fieldF1).toBeGreaterThanOrEqual(0.9);
    if (all.blind) expect(all.blind.fieldF1).toBeGreaterThanOrEqual(0.9); // the proposal's target
    const record = fileURLToPath(new URL("../../../results/assistant_word_matching.json", import.meta.url));
    if (process.env.WRITE_RESULTS) writeFileSync(record, `${JSON.stringify(all, null, 1)}\n`);
    else expect(rounded(all)).toEqual(rounded(JSON.parse(readFileSync(record, "utf-8"))));
  });
});

/** The same object with every number to 12 significant digits, so a record compares across JavaScript engines. */
function rounded(x: unknown): unknown {
  return JSON.parse(JSON.stringify(x, (_, v) => (typeof v === "number" ? Number(v.toPrecision(12)) : v)));
}

// The in-browser AI model was scored once in the browser (#assistant-eval, 23 November 2026); its answer to every
// message is in results/assistant_llm.json. Scoring those stored answers again must give the AI model's recorded
// scores. The policies that also use word matching are scored with today's rules (the record holds their scores
// with the rules of that day), and every policy gets its 95% interval (results/assistant_intervals.json with
// WRITE_RESULTS=1).
const llmFile = fileURLToPath(new URL("../../../results/assistant_llm.json", import.meta.url));

describe.runIf(existsSync(llmFile))("the stored AI answers", () => {
  const llm = existsSync(llmFile) ? JSON.parse(readFileSync(llmFile, "utf-8")) : { answers: {} };
  const answers = new Map<string, Intent>(Object.entries(llm.answers));
  const policies: Record<string, (text: string) => Intent | null> = {
    word_matching: (t) => parseRules(t),
    ai_model: (t) => answers.get(t) ?? null,
    site_policy_ai_only_where_word_matching_finds_nothing: (t) => choose(parseRules(t), answers.get(t) ?? null),
    word_matching_plus_ai: (t) => combine(parseRules(t), answers.get(t) ?? null),
  };
  // the blind set once the AI model has answered it (it was scored on the blind set later, with the same files)
  const blind = sets.blind?.length && sets.blind.every((c) => answers.has(c.text)) ? { blind: sets.blind } : {};
  const all = { generated: generateCases(), dev: sets.dev, heldout: sets.heldout, ...blind };

  test("the AI model scores as recorded, and every policy gets its interval", async () => {
    const out: Record<string, Record<string, unknown>> = {};
    for (const [name, parse] of Object.entries(policies)) {
      out[name] = {};
      for (const [set, cs] of Object.entries(all)) {
        const s = await score(cs, parse);
        // one dev label changed in v1.3 (an advice question no longer sets the setting it names), so the AI
        // model's recorded dev score was made against the old label
        if (name === "ai_model" && set !== "dev") {
          expect(s.fieldF1, `${name} ${set}`).toBeCloseTo(llm[name][set].fieldF1, 12);
          expect(s.questionAccuracy, `${name} ${set}`).toBeCloseTo(llm[name][set].questionAccuracy, 12);
        }
        out[name][set] = {
          cases: s.cases,
          fieldF1: s.fieldF1,
          fieldF1Ci95: s.fieldF1Ci95,
          questionAccuracy: s.questionAccuracy,
          questionAccuracyCi95: s.questionAccuracyCi95,
        };
      }
    }
    if (process.env.WRITE_RESULTS) {
      const note = "95% bootstrap intervals over messages (1,000 resamples, seed 7), from the stored AI answers";
      writeFileSync(
        new URL("../../../results/assistant_intervals.json", import.meta.url),
        `${JSON.stringify({ note, ...out }, null, 1)}\n`,
      );
    }
  });
});
