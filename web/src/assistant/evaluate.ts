// Scores a parser on labelled owner messages (cases.json): every stated setting must come back with
// the right value, nothing unstated may be set, and the question type must match.
import { rng } from "./generate";
import type { Intent } from "./intent";

export interface Case {
  text: string;
  set: Record<string, string | number>;
  question: string;
}

export interface CaseResult {
  text: string;
  correct: number;
  missing: string[];
  wrong: string[];
  extra: string[];
  questionOk: boolean;
  exact: boolean;
}

export interface Score {
  cases: number;
  fieldRecall: number; // stated settings recovered with the right value
  fieldPrecision: number; // settings returned that were stated and right
  fieldF1: number; // harmonic mean of the two (the proposal's measure)
  fieldF1Ci95: [number, number]; // 95% bootstrap interval over messages
  questionAccuracy: number;
  questionAccuracyCi95: [number, number];
  exactMatch: number; // every setting and the question right
  failures: CaseResult[];
}

export function scoreCase(c: Case, got: Intent | null): CaseResult {
  const set = got?.set ?? {};
  const missing = Object.keys(c.set).filter((k) => !(k in set));
  const wrong = Object.keys(c.set).filter((k) => k in set && set[k] !== c.set[k]);
  const extra = Object.keys(set).filter((k) => !(k in c.set));
  const correct = Object.keys(c.set).length - missing.length - wrong.length;
  const questionOk = got?.question === c.question;
  return {
    text: c.text,
    correct,
    missing,
    wrong,
    extra,
    questionOk,
    exact: !missing.length && !wrong.length && !extra.length && questionOk,
  };
}

/** 95% bootstrap interval: the 2.5th and 97.5th percentiles of `stat` over the messages resampled with
 *  replacement (1,000 times, seeded, so every run gives the same interval). */
export function bootstrap(n: number, stat: (picked: number[]) => number, resamples = 1000, seed = 7): [number, number] {
  const r = rng(seed);
  const values: number[] = [];
  for (let b = 0; b < resamples; b++) values.push(stat(Array.from({ length: n }, () => Math.floor(r() * n))));
  values.sort((a, b) => a - b);
  return [values[Math.floor(0.025 * resamples)], values[Math.ceil(0.975 * resamples) - 1]];
}

function f1(stated: number, correct: number, returned: number): number {
  const recall = stated ? correct / stated : 1;
  const precision = returned ? correct / returned : 1;
  return recall + precision ? (2 * recall * precision) / (recall + precision) : 0;
}

export async function score(
  cases: Case[],
  parse: (text: string) => Promise<Intent | null> | Intent | null,
): Promise<Score> {
  const results: CaseResult[] = [];
  for (const c of cases) results.push(scoreCase(c, await parse(c.text)));
  const statedOf = cases.map((c) => Object.keys(c.set).length);
  const returnedOf = results.map((r) => r.correct + r.wrong.length + r.extra.length);
  const sum = (xs: number[], picked: number[]) => picked.reduce((s, i) => s + xs[i], 0);
  const all = results.map((_, i) => i);
  const correctOf = results.map((r) => r.correct);
  const questionOf = results.map((r) => (r.questionOk ? 1 : 0));
  const stated = sum(statedOf, all);
  const correct = sum(correctOf, all);
  const returned = sum(returnedOf, all);
  const recall = stated ? correct / stated : 1;
  const precision = returned ? correct / returned : 1;
  return {
    cases: cases.length,
    fieldRecall: recall,
    fieldPrecision: precision,
    fieldF1: f1(stated, correct, returned),
    fieldF1Ci95: bootstrap(cases.length, (p) => f1(sum(statedOf, p), sum(correctOf, p), sum(returnedOf, p))),
    questionAccuracy: results.filter((r) => r.questionOk).length / cases.length,
    questionAccuracyCi95: bootstrap(cases.length, (p) => sum(questionOf, p) / p.length),
    exactMatch: results.filter((r) => r.exact).length / cases.length,
    failures: results.filter((r) => !r.exact),
  };
}
