// "Ask in your own words": the owner describes the villa or asks a question; a parser turns the words
// into settings and a question type, the app checks them against the schema, and the app writes the answer.
import { useState } from "react";
import { foundNothing } from "../assistant/combine";
import { applyIntent, type Intent } from "../assistant/intent";
import { LLM_MODEL, LlmParser, webgpuAvailable } from "../assistant/llm";
import { reply } from "../assistant/reply";
import { parseRules } from "../assistant/rules";
import climate from "../data/climate.json";
import type { Design } from "../domain/design";
import { analyse, type Predictor } from "../domain/rank";

interface Message {
  from: "owner" | "app";
  lines: string[];
  via?: string;
}

const EXAMPLES = [
  "A two-floor L-shaped villa in Dubai, 600 m², front facing south, single glazing",
  "Where does most of the heat come in?",
  "What can I change for free?",
];

interface Props {
  model: Predictor;
  design: Design;
  onDesign: (d: Design) => void;
  billFor: (d: Design) => (heatKwh: number) => number; // yearly bill in AED for a villa's yearly heat
}

export function Assistant({ model, design, onDesign, billFor }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [llm, setLlm] = useState<LlmParser | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function turnOnAi() {
    setProgress("Starting…");
    setNotice(null);
    try {
      setLlm(await LlmParser.load((t, f) => setProgress(`${Math.round(100 * f)}% · ${t}`)));
    } catch (e) {
      setNotice(`The AI model could not start on this device (${(e as Error).message}), so word matching stays on.`);
    } finally {
      setProgress(null);
    }
  }

  async function send(message: string) {
    if (!message.trim() || busy) return;
    setBusy(true);
    setText("");
    setMessages((m) => [...m, { from: "owner", lines: [message] }]);
    try {
      // word matching first (it scored far better); the AI model only reads what word matching cannot
      const rules = parseRules(message);
      let intent: Intent = rules;
      let via = "word matching";
      if (llm && foundNothing(rules)) {
        const ai = await llm.parse(message).catch(() => null);
        if (ai) {
          intent = ai;
          via = "the AI model (word matching found nothing)";
        }
      }
      const applied = applyIntent(design, intent, (location) => location in climate);
      const before = await analyse(model, design);
      const after = applied.changed.length ? await analyse(model, applied.design) : before;
      if (applied.changed.length) onDesign(applied.design);
      const lines = reply({
        before,
        after,
        changed: applied.changed,
        kept: applied.kept,
        rejected: applied.rejected,
        question: intent.question,
        about: intent.about,
        ac: intent.ac,
        chat: intent.chat,
        bill: billFor(applied.design), // the tariff and size of the villa as it is now
      });
      setMessages((m) => [...m, { from: "app", lines, via }]);
    } catch (e) {
      setMessages((m) => [...m, { from: "app", lines: [`Something went wrong: ${(e as Error).message}`] }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card assistant" aria-labelledby="assistant-title">
      <h2 id="assistant-title">Ask in your own words</h2>
      <p className="muted">
        Describe the villa or ask what to change. The form updates, and the app computes every number in the answer from
        the heat model, the tariff and your settings.
      </p>
      {messages.length > 0 && (
        <ol className="messages" aria-live="polite">
          {messages.map((m, i) => (
            <li key={i} className={`message from-${m.from}`}>
              {m.lines.map((line, k) => (
                <p key={k}>{line}</p>
              ))}
              {m.via && <span className="via">Understood with {m.via}</span>}
            </li>
          ))}
        </ol>
      )}
      <form
        className="ask"
        onSubmit={(e) => {
          e.preventDefault();
          void send(text);
        }}
      >
        <input
          aria-label="Your message"
          placeholder="e.g. a G+1 courtyard villa in Al Ain facing east"
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={busy}
        />
        <button type="submit" disabled={busy || !text.trim()}>
          Send
        </button>
      </form>
      <div className="examples">
        {EXAMPLES.map((x) => (
          <button type="button" key={x} onClick={() => void send(x)} disabled={busy}>
            {x}
          </button>
        ))}
      </div>
      <p className="ai-status">
        {llm ? (
          <>
            Word matching first; the AI model ({LLM_MODEL.split("-q")[0]}, running on this device) reads only messages
            word matching cannot.
          </>
        ) : progress ? (
          <>Loading the AI model: {progress}</>
        ) : webgpuAvailable() ? (
          <>
            Using word matching.{" "}
            <button type="button" className="link" onClick={() => void turnOnAi()}>
              Also use the AI model
            </button>{" "}
            for messages word matching cannot read (experimental; downloads about 1 GB once and runs on this device;
            nothing is sent anywhere).
          </>
        ) : (
          <>Using word matching: this browser cannot run the AI model (it needs WebGPU).</>
        )}
      </p>
      {notice && <p className="warning">{notice}</p>}
    </section>
  );
}
