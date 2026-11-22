// Scoring page for the assistant's parsers (open the site with #assistant-eval). Word matching is
// scored at once; the AI model is scored on the same messages when the visitor starts it.
import { useEffect, useState } from "react";
import cases from "../assistant/cases.json";
import { type Case, type Score, score } from "../assistant/evaluate";
import { generateCases } from "../assistant/generate";
import { LLM_MODEL, LlmParser, webgpuAvailable } from "../assistant/llm";
import { parseRules } from "../assistant/rules";
import { defaults } from "../domain/design";
import { pct } from "./format";

type SetName = "generated" | "dev" | "heldout";
type Results = Record<string, Record<SetName, Score>>;
const sets: Record<SetName, Case[]> = { generated: generateCases(), ...(cases as unknown as { dev: Case[]; heldout: Case[] }) };
const SET_NAMES: [SetName, string][] = [
  ["generated", "generated"],
  ["dev", "dev"],
  ["heldout", "held-out"],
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
            <th key={p} colSpan={3}>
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
            {Object.entries(results).flatMap(([p, r]) => SET_NAMES.map(([k]) => <td key={`${p}${k}`}>{pct(100 * f(r[k]))}</td>))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function AssistantEval() {
  const [results, setResults] = useState<Results>({});
  const [status, setStatus] = useState("");

  useEffect(() => {
    void (async () => {
      const rules = {
        generated: await score(sets.generated, parseRules),
        dev: await score(sets.dev, parseRules),
        heldout: await score(sets.heldout, parseRules),
      };
      setResults((r) => ({ ...r, "Word matching": rules }));
    })();
  }, []);

  async function runLlm() {
    try {
      const llm = await LlmParser.load((t) => setStatus(t));
      const parse = (text: string) => llm.parse(text, defaults());
      setStatus("Scoring…");
      const res = {
        generated: await score(sets.generated, parse),
        dev: await score(sets.dev, parse),
        heldout: await score(sets.heldout, parse),
      };
      setResults((r) => ({ ...r, [LLM_MODEL]: res }));
      setStatus("Done.");
    } catch (e) {
      setStatus(`Could not run the AI model: ${(e as Error).message}`);
    }
  }

  return (
    <main className="app">
      <h1>Assistant scores</h1>
      <p className="muted">
        300 generated owner messages (src/assistant/generate.ts) and hand-written ones (src/assistant/cases.json). The dev set guided the
        word-matching rules; the generated and held-out sets did not.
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
        <pre className="raw">{JSON.stringify(results, null, 1)}</pre>
      </details>
    </main>
  );
}
