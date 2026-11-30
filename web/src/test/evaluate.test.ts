// The assistant's scoring (src/assistant/evaluate.ts) on small cases worked out by hand: what one message's settings
// and question count as, the F1 pooled over every setting of every message, and the bootstrap interval.
import { describe, expect, test } from "vitest";
import { type Case, bootstrap, score, scoreCase } from "../assistant/evaluate";
import type { Intent } from "../assistant/intent";

describe("one message", () => {
  const c: Case = {
    text: "Three floors, front facing south, light roof. Which paid upgrade is best?",
    set: { floors: 3, front_faces: "S", roof_colour: "light" },
    question: "best_paid",
  };

  test("every stated setting with its value and the right question is an exact match", () => {
    const got: Intent = { set: { roof_colour: "light", floors: 3, front_faces: "S" }, question: "best_paid" };
    expect(scoreCase(c, got)).toEqual({
      text: c.text,
      correct: 3,
      missing: [],
      wrong: [],
      extra: [],
      questionOk: true,
      exact: true,
    });
  });

  test("each setting is right, wrong, missing or extra, and a wrong question counts", () => {
    // floors right, front_faces wrong, roof_colour not returned, glass_type returned but never stated
    const got: Intent = { set: { floors: 3, front_faces: "N", glass_type: "double_clear" }, question: "best_free" };
    expect(scoreCase(c, got)).toEqual({
      text: c.text,
      correct: 1,
      missing: ["roof_colour"],
      wrong: ["front_faces"],
      extra: ["glass_type"],
      questionOk: false,
      exact: false,
    });
  });

  test("the right settings with the wrong question, or the right question with a setting missing, are not exact", () => {
    const all = { floors: 3, front_faces: "S", roof_colour: "light" };
    expect(scoreCase(c, { set: all, question: "summary" })).toMatchObject({
      correct: 3,
      questionOk: false,
      exact: false,
    });
    expect(scoreCase(c, { set: { floors: 3, front_faces: "S" }, question: "best_paid" })).toMatchObject({
      correct: 2,
      missing: ["roof_colour"],
      questionOk: true,
      exact: false,
    });
  });

  test('a value must match in type too: the text "3" is not the number 3', () => {
    const got: Intent = { set: { floors: "3", front_faces: "S", roof_colour: "light" }, question: "best_paid" };
    expect(scoreCase(c, got)).toMatchObject({ correct: 2, wrong: ["floors"], exact: false });
  });

  test("no answer from the parser misses every stated setting and the question", () => {
    expect(scoreCase(c, null)).toEqual({
      text: c.text,
      correct: 0,
      missing: ["floors", "front_faces", "roof_colour"],
      wrong: [],
      extra: [],
      questionOk: false,
      exact: false,
    });
  });

  test("a message that states no setting: returning none is exact, returning one is extra", () => {
    const q: Case = { text: "Where does most of the heat come in?", set: {}, question: "biggest_source" };
    expect(scoreCase(q, { set: {}, question: "biggest_source" })).toMatchObject({ correct: 0, exact: true });
    expect(scoreCase(q, { set: { location: "dubai" }, question: "biggest_source" })).toMatchObject({
      correct: 0,
      extra: ["location"],
      exact: false,
    });
  });
});

// Three messages and a parser's answers, worked out by hand (stated / right / returned settings):
//   A  3 / 3 / 3  all right, question right: the only exact match
//   B  1 / 0 / 2  the stated glass with the wrong value, plus a roof colour never stated; question wrong
//   C  2 / 0 / 0  the parser found nothing
const A: Case = {
  text: "Two-floor L-shaped villa in Dubai",
  set: { floors: 2, shape: "l", location: "dubai" },
  question: "summary",
};
const B: Case = {
  text: "We have double glazing. What is the cheapest fix?",
  set: { glass_type: "double_clear" },
  question: "best_free",
};
const C: Case = {
  text: "600 m2, front facing south",
  set: { floor_area_m2: 600, front_faces: "S" },
  question: "summary",
};
const answers = new Map<string, Intent | null>([
  [A.text, { set: { floors: 2, shape: "l", location: "dubai" }, question: "summary" }],
  [B.text, { set: { glass_type: "estidama_double", roof_colour: "light" }, question: "best_paid" }],
  [C.text, null],
]);
const parse = async (text: string) => answers.get(text) ?? null;

describe("scores over several messages", () => {
  test("recall, precision and F1 pool every setting of every message", async () => {
    const s = await score([A, B, C], parse);
    // stated 3 + 1 + 2 = 6, right 3 + 0 + 0 = 3, returned 3 + 2 + 0 = 5
    expect(s.cases).toBe(3);
    expect(s.fieldRecall).toBe(3 / 6);
    expect(s.fieldPrecision).toBe(3 / 5);
    // F1 = 2 x 0.5 x 0.6 / (0.5 + 0.6) = 6/11, not the mean of the messages' own F1s, (1 + 0 + 0) / 3
    expect(s.fieldF1).toBeCloseTo(6 / 11, 12);
    expect(s.fieldF1).not.toBeCloseTo(1 / 3, 2);
    expect(s.questionAccuracy).toBe(1 / 3);
    expect(s.exactMatch).toBe(1 / 3);
    expect(s.failures.map((f) => f.text)).toEqual([B.text, C.text]);
  });

  test("nothing stated and nothing returned scores 1, nothing right scores 0", async () => {
    const questions: Case[] = [
      { text: "Where does most of the heat come in?", set: {}, question: "biggest_source" },
      { text: "What should I change first?", set: {}, question: "best_overall" },
    ];
    const none = await score(questions, () => ({ set: {}, question: "best_overall" }));
    expect([none.fieldRecall, none.fieldPrecision, none.fieldF1, none.questionAccuracy]).toEqual([1, 1, 1, 0.5]);
    const twoFloors: Case[] = [{ text: "Two floors", set: { floors: 2 }, question: "summary" }];
    const wrong = await score(twoFloors, () => ({ set: { floors: 3 }, question: "summary" }));
    expect([wrong.fieldRecall, wrong.fieldPrecision, wrong.fieldF1]).toEqual([0, 0, 0]);
  });
});

describe("bootstrap interval", () => {
  test("the same seed gives the same interval, and another seed draws other resamples", () => {
    const right = [1, 0, 1, 1, 0, 0, 1, 0]; // question right or wrong, eight messages
    const accuracy = (picked: number[]) => picked.reduce((s, i) => s + right[i], 0) / picked.length;
    expect(bootstrap(8, accuracy)).toEqual(bootstrap(8, accuracy));
    expect(bootstrap(8, accuracy, 1000, 7)).toEqual(bootstrap(8, accuracy)); // seed 7 is the default
    const draws = (seed: number) => {
      const all: number[][] = [];
      bootstrap(8, (picked) => all.push(picked), 1000, seed); // keeps every resample's messages
      return all;
    };
    expect(draws(11)).toEqual(draws(11));
    expect(draws(12)).not.toEqual(draws(11));
  });

  test("on a tiny input the intervals bracket the point estimates", async () => {
    const s = await score([A, B, C], parse);
    // A resample without A has no right setting (F1 0) and no right question: chance (2/3)^3 = 8/27, about 296 of
    // the 1,000 resamples, far more than the 25 the interval leaves out at the bottom. A resample with A at least
    // twice has an F1 of 0.8 or more (A A B: recall 6/7, precision 6/8) and 2 or 3 questions right: chance 7/27,
    // about 259 resamples, far more than the 25 left out at the top.
    expect(s.fieldF1Ci95[0]).toBe(0);
    expect(s.fieldF1Ci95[1]).toBeGreaterThan(0.79);
    expect(s.fieldF1Ci95[0]).toBeLessThanOrEqual(s.fieldF1);
    expect(s.fieldF1Ci95[1]).toBeGreaterThanOrEqual(s.fieldF1);
    expect(s.questionAccuracyCi95[0]).toBe(0);
    expect(s.questionAccuracyCi95[1]).toBeGreaterThanOrEqual(2 / 3);
    expect(s.questionAccuracyCi95[1]).toBeGreaterThanOrEqual(s.questionAccuracy);
  });

  test("the interval leaves out 2.5% of the resampled values at each end", () => {
    // a statistic that gives 1000, 999, ..., 1 in turn: sorted, the 25 lowest (1 to 25) and the 25 highest
    // (976 to 1000) fall outside, so the interval is the 26th and the 975th value
    let k = 0;
    expect(bootstrap(4, () => 1000 - k++)).toEqual([26, 975]);
    expect(k).toBe(1000); // one value per resample
    k = 0;
    expect(bootstrap(4, () => 40 - k++, 40)).toEqual([2, 39]); // 40 resamples: one value left out at each end
  });

  test("one message: every resample is that message, so the intervals are its own scores", async () => {
    // one of two stated settings returned and nothing else: recall 1/2, precision 1, F1 2/3
    const one: Case[] = [{ text: "Two floors, 600 m2", set: { floors: 2, floor_area_m2: 600 }, question: "summary" }];
    const s = await score(one, () => ({ set: { floors: 2 }, question: "summary" }));
    expect(s.fieldF1).toBeCloseTo(2 / 3, 12);
    expect(s.fieldF1Ci95).toEqual([s.fieldF1, s.fieldF1]);
    expect(s.questionAccuracyCi95).toEqual([1, 1]);
  });

  test("each resample draws n messages with replacement, every message about equally often", () => {
    const counts = [0, 0, 0, 0, 0];
    let repeats = 0;
    bootstrap(5, (picked) => {
      expect(picked).toHaveLength(5);
      for (const i of picked) {
        expect(Number.isInteger(i) && i >= 0 && i < 5, String(i)).toBe(true);
        counts[i]++;
      }
      if (new Set(picked).size < 5) repeats++;
      return 0;
    });
    // 5,000 draws of one of five messages: 1,000 each on average, standard deviation sqrt(5000 x 0.2 x 0.8) = 28
    for (const n of counts) expect(Math.abs(n - 1000)).toBeLessThan(150);
    // with replacement, five different messages has chance 5!/5^5 = 4%: about 962 resamples repeat one
    expect(repeats).toBeGreaterThan(900);
  });
});
