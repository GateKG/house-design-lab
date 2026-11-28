// Replies from the real heat model, for grading (proposal criterion 3; graded by blind panels of AI graders,
// docs/agent_evaluations/) and as an end-to-end check that every whole number in a real reply is one the app
// computed (replyNumbers.ts). With WRITE_RESULTS=1 they are saved to results/assistant_reply_sample.json and
// results/assistant_reply_sample_unseen.json (npm run sample:replies). The first sample, fixed in advance:
// the four questions in 'heldout' (cases.json, written by the coding assistant), "Why is my villa so hot?" and
// the first five descriptions there, each sent to a fresh page (the default villa); the second is below.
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

const labelled = cases as unknown as { heldout: Case[]; blind?: (Case & { writer: string })[] };
const heldout = labelled.heldout;
export const SAMPLE: string[] = [
  ...heldout.filter((c) => c.question !== "summary").map((c) => c.text),
  "Why is my villa so hot?",
  ...heldout
    .filter((c) => c.question === "summary")
    .slice(0, 5)
    .map((c) => c.text),
];

// Ten unseen messages, picked by a rule fixed before any reply to them was made: from each writer of the
// blind set (messages written and labelled by agents that never saw the rules), the first message that asks
// a question and the first plain description, in writer order.
const blind = labelled.blind ?? [];
export const UNSEEN: string[] = [...new Set(blind.map((c) => c.writer))].flatMap((w) => {
  const mine = blind.filter((c) => c.writer === w);
  return [mine.find((c) => c.question !== "summary"), mine.find((c) => c.question === "summary")].flatMap((c) =>
    c ? [c.text] : [],
  );
});

// the website's bill: the villa's own tariff (national household) and size, AC efficiency 3
const billFor = (d: Design) => {
  const tariff = schedule(String(d.location), "national");
  return (heat: number) => yearlyBill(tariff, electricityKwh(heat, Number(d.floor_area_m2), DEFAULT_COP));
};

test("the samples are ten messages each", () => {
  expect(SAMPLE).toHaveLength(10);
  if (blind.length) expect(UNSEEN).toHaveLength(10);
});

function save(name: string, description: string, replies: unknown[]) {
  const file = new URL(`../../../results/${name}`, import.meta.url);
  writeFileSync(file, `${JSON.stringify({ description, replies }, null, 1)}\n`);
}

describe.runIf(present)("ten replies from the real model", () => {
  let model: HeatModel;
  beforeAll(async () => {
    const info = JSON.parse(readFileSync(join(dir, "inputs.json"), "utf-8"));
    model = await HeatModel.load(info, async (e) => readFileSync(join(dir, `${e}.onnx`)));
  });

  test("hold only numbers the app computed", async () => {
    const out = await replies(SAMPLE);
    if (process.env.WRITE_RESULTS) {
      save(
        "assistant_reply_sample.json",
        "Ten replies from the shipped model for grading (web/src/test/assistant-sample.test.ts)",
        out,
      );
    }
  });

  test.runIf(blind.length > 0)("replies to the ten unseen messages hold only numbers the app computed", async () => {
    const out = await replies(UNSEEN);
    if (process.env.WRITE_RESULTS) {
      const what = "Replies to ten unseen messages (the blind set; web/src/test/assistant-sample.test.ts) for grading";
      save("assistant_reply_sample_unseen.json", what, out);
    }
  });

  async function replies(messages: string[]) {
    const out = [];
    for (const message of messages) {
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
    return out;
  }
});
