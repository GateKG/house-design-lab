// Combining the two parsers: word matching is precise, so its settings win; the AI model adds settings the
// rules did not find, and the question type when the rules found none.
import type { Intent } from "./intent";

export function combine(rules: Intent, ai: Intent | null): Intent {
  if (!ai) return rules;
  return {
    set: { ...ai.set, ...rules.set },
    question: rules.question !== "summary" ? rules.question : ai.question,
  };
}
