// Scoring page for the assistant's parsers (open the site with #assistant-eval). Word matching is
// scored at once; the AI model is scored on the same messages when the visitor starts it.
import { useEffect, useState } from "react";
import cases from "../assistant/cases.json";
import { choose, combine } from "../assistant/combine";
import { type Case, type Score, score } from "../assistant/evaluate";
import type { Intent } from "../assistant/intent";
import { fingerprint, generateCases } from "../assistant/generate";
import { LLM_MODEL, LlmParser, webgpuAvailable } from "../assistant/llm";
import { parseRules } from "../assistant/rules";
import { pct } from "./format";

type SetName = "generated" | "dev" | "heldout" | "blind";
type Results = Record<string, Record<SetName, Score>>;
const labelled = cases as unknown as { dev: Case[]; heldout: Case[]; blind?: Case[] };
const sets: Record<SetName, Case[]> = {
  generated: generateCases(),
  dev: labelled.dev,
  heldout: labelled.heldout,
  blind: labelled.blind ?? [],
};
const SET_NAMES: [SetName, string][] = [
  ["generated", "generated"],
  ["dev", "dev"],
  ["heldout", "coding assistant's"],
  ["blind", "blind"],
];

function Table({ results }: { results: Results }) {
  const rows: [string, (s: Score) => number][] = [
    ["Settings found (recall)", (s) => s.fieldRecall],
    ["Settings right (precision)", (s) => s.fieldPrecision],
    ["F1 (target 0.90)", (s) => s.fieldF1],
    ["Question type right", (s) => s.questionAccuracy],
    ["Whole message right", (s) => s.exactMatch],
  ];
  return (
    <table className="eval">
      <thead>
        <tr>
          <th />
          {Object.keys(results).map((p) => (
            <th key={p} colSpan={SET_NAMES.length}>
              {p}
            </th>
          ))}
        </tr>
        <tr>
          <th />
          {Object.keys(results).flatMap((p) =>
            SET_NAMES.map(([k, name]) => (
              <th key={`${p}${k}`}>
                {name} ({sets[k].length})
              </th>
            )),
          )}
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, f]) => (
          <tr key={name}>
            <th>{name}</th>
            {Object.entries(results).flatMap(([p, r]) =>
              SET_NAMES.map(([k]) => <td key={`${p}${k}`}>{pct(100 * f(r[k]))}</td>),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

interface Timing {
  model: string;
  messages: number;
  seconds: number;
  not_fitting_the_form: number; // answers the app refused (no valid JSON for the schema)
  device: string;
}

interface Stored {
  timing: { model: string };
  earlier_runs?: unknown[];
  errors?: Record<string, string>;
  answers: Record<string, Intent | null>;
}

/** The AI model's answers saved by an earlier run on the dev server, if they came from today's model. */
async function storedAnswers(): Promise<Stored | null> {
  const stored = (await fetch("/__assistant-scores")
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)) as Stored | null;
  return stored?.timing?.model === LLM_MODEL ? stored : null;
}

async function scoreAll(parse: (text: string) => Intent | null): Promise<Record<SetName, Score>> {
  return {
    generated: await score(sets.generated, parse),
    dev: await score(sets.dev, parse),
    heldout: await score(sets.heldout, parse),
    blind: await score(sets.blind, parse),
  };
}

export function AssistantEval() {
  const [results, setResults] = useState<Results>({});
  const [timing, setTiming] = useState<Timing | null>(null);
  const [status, setStatus] = useState("");

  useEffect(() => {
    void (async () => {
      const rules = await scoreAll(parseRules);
      setResults((r) => ({ ...r, "Word matching": rules }));
    })();
  }, []);

  async function runLlm() {
    try {
      // On the dev server the answers already stored in results/assistant_llm.json are kept when they came from
      // the same model (its files are pinned to one revision, llm.ts), so only messages added since are asked.
      const stored = import.meta.env.DEV ? await storedAnswers() : null;
      const answers = new Map<string, Intent | null>(Object.entries(stored?.answers ?? {}));
      const texts = [...new Set(Object.values(sets).flatMap((s) => s.map((c) => c.text)))];
      const asked = texts.filter((t) => !answers.has(t));
      let llm = await LlmParser.load((t) => setStatus(t));
      const errors: Record<string, string> = { ...stored?.errors };
      const started = performance.now();
      for (const [i, text] of asked.entries()) {
        setStatus(`Asking the AI model: ${i + 1} of ${asked.length}`);
        try {
          answers.set(text, await llm.parse(text));
        } catch (e) {
          errors[text] = (e as Error).message; // e.g. the GPU was reset: start the model again once
          llm = await LlmParser.load(() => {});
          answers.set(text, await llm.parse(text).catch(() => null));
        }
      }
      const seconds = (performance.now() - started) / 1000;
      const alone = await scoreAll((t) => answers.get(t) ?? null);
      const deployed = await scoreAll((t) => choose(parseRules(t), answers.get(t) ?? null)); // the site's policy
      const merged = await scoreAll((t) => combine(parseRules(t), answers.get(t) ?? null));
      setResults((r) => ({
        ...r,
        [LLM_MODEL]: alone,
        "AI only where word matching finds nothing (the site)": deployed,
        "Word matching + AI additions": merged,
      }));
      const adapter = await (
        navigator as unknown as {
          gpu?: { requestAdapter(): Promise<{ info?: { vendor?: string; architecture?: string } } | null> };
        }
      ).gpu?.requestAdapter();
      const device = [adapter?.info?.vendor, adapter?.info?.architecture].filter(Boolean).join(" ") || "unknown GPU";
      const refused = asked.filter((t) => answers.get(t) === null).length;
      setTiming({ model: LLM_MODEL, messages: asked.length, seconds, not_fitting_the_form: refused, device });
      setStatus(
        `Done: ${asked.length} messages asked in ${Math.round(seconds)} s (${answers.size - asked.length} stored answers kept).`,
      );
      if (import.meta.env.DEV) {
        // on the dev server, save the scores to results/assistant_llm.json (see vite.config.ts)
        const wordMatching = await scoreAll(parseRules);
        const saved = {
          word_matching: wordMatching,
          ai_model: alone,
          site_policy_ai_only_where_word_matching_finds_nothing: deployed,
          word_matching_plus_ai: merged,
          generated_fingerprint: fingerprint(sets.generated),
          timing: { model: LLM_MODEL, messages: asked.length, seconds, refused, device },
          earlier_runs: stored ? [...(stored.earlier_runs ?? []), stored.timing] : [],
          errors,
          answers: Object.fromEntries(answers),
        };
        void fetch("/__assistant-scores", { method: "POST", body: JSON.stringify(saved) });
      }
    } catch (e) {
      setStatus(`Could not run the AI model: ${(e as Error).message}`);
    }
  }

  return (
    <main className="app">
      <h1>Assistant scores</h1>
      <p className="muted">
        300 generated owner messages (src/assistant/generate.ts, fingerprint {fingerprint(sets.generated)}) and labelled
        ones (src/assistant/cases.json). The dev set guided the word-matching rules and the AI prompt. The 20 messages
        the coding assistant wrote one by one were written with the first rules, and some rule words appear only in
        them, so they are development data too; the generated set reuses some rule wording. The blind set is the test:
        written and labelled after the rules were frozen by agents that never saw the rules or the code, each label
        confirmed by a second agent; the labelling guide they followed shares some of the rules' phrasing.
      </p>
      <Table results={results} />
      <p>
        {webgpuAvailable() ? (
          <button type="button" onClick={() => void runLlm()}>
            Score the AI model too (downloads about 1 GB once)
          </button>
        ) : (
          "This browser has no WebGPU, so only word matching can be scored here."
        )}{" "}
        {status}
      </p>
      <details>
        <summary>Raw results (JSON)</summary>
        <pre className="raw" id="raw-results">
          {JSON.stringify({ results, timing }, null, 1)}
        </pre>
      </details>
    </main>
  );
}
