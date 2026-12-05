// What the assistant may ask the app to do: set design fields and name a question. Nothing else.
// Both parsers (word matching and the optional in-browser LLM) return an Intent, and the app checks
// it against the design schema before anything changes. Replies are written by the app (reply.ts).
import Ajv2020 from "ajv/dist/2020";
import { type Design, isValid, schema } from "../domain/design";
import { bounds, setField } from "../ui/rules";

export const QUESTIONS = ["summary", "biggest_source", "best_free", "best_paid", "best_overall"] as const;
export type Question = (typeof QUESTIONS)[number];

export interface Intent {
  set: Partial<Record<string, string | number>>;
  question: Question;
  // settings an advice question is about ("Should I invest in better insulation?"): the reply prices their
  // upgrades against the villa as it is, and they are not set. Only word matching gives it; the LLM's output
  // schema (intentSchema) has no such field.
  about?: string[];
  ac?: boolean; // the message asks the AC's size
  chat?: Chat; // a message the heat model cannot answer (word matching only)
}

/** Messages answered with a fixed line: a greeting, thanks, how the tool works, or a topic it does not cover. */
export type Chat = "greeting" | "thanks" | "help" | "u_value" | "setpoint" | "outside" | "price" | "rooms";

/** JSON schema of an Intent; the LLM's output is constrained to it while it is generated. */
export function intentSchema(): object {
  const fields: Record<string, object> = {};
  for (const [name, p] of Object.entries(schema.properties)) {
    fields[name] = p.enum ? { enum: p.enum } : { type: "integer", minimum: p.minimum, maximum: p.maximum };
  }
  return {
    type: "object",
    properties: {
      set: { type: "object", properties: fields, additionalProperties: false },
      question: { enum: [...QUESTIONS] },
    },
    required: ["set", "question"],
    additionalProperties: false,
  };
}

const ajv = new Ajv2020({ allErrors: true, strict: false });
const checkIntent = ajv.compile(intentSchema());

/** Parse and check a raw LLM answer; anything that does not fit the schema is refused. */
export function readIntent(raw: string): Intent | null {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  return checkIntent(value) ? (value as Intent) : null;
}

export interface Rejected {
  field: string;
  value: string | number;
  reason: string;
}

export interface Applied {
  design: Design;
  changed: string[]; // fields whose value changed
  kept: string[]; // fields the message stated that already had that value
  rejected: Rejected[];
}

/** Apply the requested fields one by one, keeping the design valid; report what could not be used. */
export function applyIntent(design: Design, intent: Intent, available: (location: string) => boolean): Applied {
  let next = design;
  const rejected: Rejected[] = [];
  // floors first, so a requested floor area is checked against the requested number of floors
  const order = Object.entries(intent.set).sort(([a], [b]) => (a === "floors" ? -1 : b === "floors" ? 1 : 0));
  for (const [field, value] of order) {
    if (value === undefined) continue;
    const p = schema.properties[field];
    if (!p) {
      rejected.push({ field, value, reason: "not a setting of this tool" });
      continue;
    }
    if (field === "location" && !available(String(value))) {
      rejected.push({ field, value, reason: "its weather file has not been added yet" });
      continue;
    }
    const candidate = setField(next, field, value);
    if (!isValid(candidate) || candidate[field] !== value) {
      const b = bounds(next, field);
      const range = p.enum ? "" : ` (the tool covers ${b.min} to ${b.max} here)`;
      rejected.push({ field, value, reason: `not possible for this villa${range}` });
      continue;
    }
    next = candidate;
  }
  const changed = Object.keys(schema.properties).filter((f) => next[f] !== design[f]);
  const refused = new Set(rejected.map((r) => r.field));
  const kept = Object.keys(intent.set).filter(
    (f) => schema.properties[f] && !changed.includes(f) && !refused.has(f) && next[f] === intent.set[f],
  );
  return { design: next, changed, kept, rejected };
}
