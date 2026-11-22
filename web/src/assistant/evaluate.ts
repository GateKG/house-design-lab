// Scores a parser on labelled owner messages (cases.json): every stated setting must come back with
// the right value, nothing unstated may be set, and the question type must match.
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
  questionAccuracy: number;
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
  return { text: c.text, correct, missing, wrong, extra, questionOk, exact: !missing.length && !wrong.length && !extra.length && questionOk };
}

export async function score(cases: Case[], parse: (text: string) => Promise<Intent | null> | Intent | null): Promise<Score> {
  const results: CaseResult[] = [];
  for (const c of cases) results.push(scoreCase(c, await parse(c.text)));
  const stated = cases.reduce((s, c) => s + Object.keys(c.set).length, 0);
  const correct = results.reduce((s, r) => s + r.correct, 0);
  const returned = results.reduce((s, r) => s + r.correct + r.wrong.length + r.extra.length, 0);
  const recall = stated ? correct / stated : 1;
  const precision = returned ? correct / returned : 1;
  return {
    cases: cases.length,
    fieldRecall: recall,
    fieldPrecision: precision,
    fieldF1: recall + precision ? (2 * recall * precision) / (recall + precision) : 0,
    questionAccuracy: results.filter((r) => r.questionOk).length / cases.length,
    exactMatch: results.filter((r) => r.exact).length / cases.length,
    failures: results.filter((r) => !r.exact),
  };
}
