// Ten replies from the real heat model, for grading by hand (proposal criterion 3) and as an end-to-end
// check that every whole number in a real reply is one the app computed (replyNumbers.ts). With
// WRITE_RESULTS=1 they are saved to results/assistant_reply_sample.json (npm run sample:replies).
// The sample, fixed in advance: the four hand-written questions ('heldout' in cases.json), the on-page "why"
// question and the first five hand-written descriptions, each sent to a fresh page (the default villa).
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { beforeAll, describe, expect, test } from "vitest";
import cases from "../assistant/cases.json";
import type { Case } from "../assistant/evaluate";
import { applyIntent } from "../assistant/intent";
import { reply } from "../assistant/reply";
import { parseRules } from "../assistant/rules";
import climate from "../data/climate.json";
import { type Design, defaults } from "../domain/design";
import { HeatModel } from "../domain/model";
import { DEFAULT_COP, electricityKwh, schedule, yearlyBill } from "../domain/money";
import { analyse } from "../domain/rank";
import { knownNumbers, unknownNumbers } from "./replyNumbers";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const dir = resolve(root, process.env.HDL_MODEL_DIR ?? join("models", "uae_heat"));
const present = existsSync(join(dir, "inputs.json"));

const heldout = (cases as unknown as { heldout: Case[] }).heldout;
export const SAMPLE: string[] = [
  ...heldout.filter((c) => c.question !== "summary").map((c) => c.text),
  "Why is my villa so hot?",
  ...heldout.filter((c) => c.question === "summary").slice(0, 5).map((c) => c.text),
];

// the website's bill: the villa's own tariff (national household) and size, AC efficiency 3
const billFor = (d: Design) => {
  const tariff = schedule(String(d.location), "national");
  return (heat: number) => yearlyBill(tariff, electricityKwh(heat, Number(d.floor_area_m2), DEFAULT_COP));
};

test("the sample is ten messages", () => {
  expect(SAMPLE).toHaveLength(10);
});

describe.runIf(present)("ten replies from the real model", () => {
  let model: HeatModel;
  beforeAll(async () => {
    const info = JSON.parse(readFileSync(join(dir, "inputs.json"), "utf-8"));
    model = await HeatModel.load(info, async (e) => readFileSync(join(dir, `${e}.onnx`)));
  });

  test("hold only numbers the app computed", async () => {
    const out = [];
    for (const message of SAMPLE) {
      const design = defaults();
      const intent = parseRules(message);
      const applied = applyIntent(design, intent, (location) => location in climate);
      const before = await analyse(model, design);
      const after = applied.changed.length ? await analyse(model, applied.design) : before;
      const bill = billFor(applied.design);
      const lines = reply({
        before,
        after,
        changed: applied.changed,
        kept: applied.kept,
        rejected: applied.rejected,
        question: intent.question,
        about: intent.about,
        bill,
      });
      const known = knownNumbers(before, after, bill, applied.rejected);
      const text = lines.join(" ");
      expect(unknownNumbers(text, known), text).toEqual([]);
      out.push({ message, understood: intent, reply: lines });
    }
    if (process.env.WRITE_RESULTS) {
      const file = new URL("../../../results/assistant_reply_sample.json", import.meta.url);
      const doc = { description: "Ten replies from the shipped model for grading (web/src/test/assistant-sample.test.ts)", replies: out };
      writeFileSync(file, `${JSON.stringify(doc, null, 1)}\n`);
    }
  });
});
