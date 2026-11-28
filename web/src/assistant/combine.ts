// How the two parsers work together. Word matching is precise, so it always goes first. The policy the
// site uses (chosen after a first full scoring run): the AI model only reads messages in which word matching finds
// nothing. `combine` (word matching plus the AI's extra settings) is scored too, for comparison.
import type { Intent } from "./intent";

export const foundNothing = (i: Intent) => Object.keys(i.set).length === 0 && i.question === "summary";

/** The site's policy: word matching, or the AI model's reading when word matching found nothing. */
export function choose(rules: Intent, ai: Intent | null): Intent {
  return foundNothing(rules) && ai ? ai : rules;
}

/** Word matching plus the settings only the AI model found (scored for comparison, not used). */
export function combine(rules: Intent, ai: Intent | null): Intent {
  if (!ai) return rules;
  return {
    set: { ...ai.set, ...rules.set },
    question: rules.question !== "summary" ? rules.question : ai.question,
  };
}
