// The assistant's word matching on every labelled set; with WRITE_RESULTS=1 the scores are saved to
// results/assistant_word_matching.json (npm run eval:assistant). The AI model is scored in the browser
// (#assistant-eval) because it needs WebGPU.
import { writeFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import cases from "../assistant/cases.json";
import { type Case, score } from "../assistant/evaluate";
import { fingerprint, generateCases } from "../assistant/generate";
import { parseRules } from "../assistant/rules";
import { defaults, isValid } from "../domain/design";

const sets = cases as unknown as { dev: Case[]; heldout: Case[] };

describe("generated owner messages", () => {
  test("are the same 300 on every machine and describe possible villas", () => {
    const a = generateCases();
    expect(a).toHaveLength(300);
    expect(generateCases().map((c) => c.text)).toEqual(a.map((c) => c.text));
    // pinned, so a different JavaScript engine (Node, a browser) cannot quietly score other messages
    expect(fingerprint(a)).toBe("c67b8e7f");
    for (const c of a) expect(isValid({ ...defaults(), ...c.set }), c.text).toBe(true);
  });

  test("word matching meets the proposal's F1 of 0.90", async () => {
    const s = await score(generateCases(), parseRules);
    expect(s.fieldF1).toBeGreaterThanOrEqual(0.9);
    if (process.env.WRITE_RESULTS) {
      const all = {
        parser: "word matching (src/assistant/rules.ts)",
        generated: s,
        dev: await score(sets.dev, parseRules),
        heldout: await score(sets.heldout, parseRules),
      };
      writeFileSync(new URL("../../../results/assistant_word_matching.json", import.meta.url), `${JSON.stringify(all, null, 1)}\n`);
    }
  });
});
