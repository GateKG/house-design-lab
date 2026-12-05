// The numbers a reply may contain, as whole numbers: every one the app formats from the analysis, the
// design, the change catalogue, the schema's limits or the design's physical values. The app's templates
// (reply.ts) write every reply, so this holds by construction; the tests check it on every build, and a
// number changed or added anywhere (for example by a language model) fails the check.
import type { Rejected } from "../assistant/intent";
import { CHAT, drivers, valueText } from "../assistant/reply";
import { catalogue } from "../domain/design";
import { ELEMENTS, type Analysis } from "../domain/rank";
import { acTons, aed, kwh, pct } from "../ui/format";
import { bounds } from "../ui/rules";

/** Every number written in a text, as the replies write them: "149,000", "0.32", "22" (from "22%"). */
export const numbersIn = (text: string): string[] => text.match(/\d+(?:,\d{3})*(?:\.\d+)?/g) ?? [];

// the example the first reply gives of how to describe a villa (reply.ts)
const EXAMPLE = "“a two-floor L-shaped villa in Dubai, 600 m², front facing south, single glazing”";

export function knownNumbers(
  before: Analysis,
  after: Analysis,
  bill: (heatKwh: number) => number,
  rejected: Rejected[] = [],
): Set<string> {
  const out = [
    kwh(before.heat.total),
    kwh(after.heat.total),
    kwh(after.heat.total / Number(after.design.floor_area_m2)),
  ];
  const diff = Math.abs(after.heat.total - before.heat.total);
  out.push(
    kwh(diff, 2),
    pct((100 * diff) / before.heat.total),
    aed(Math.abs(bill(before.heat.total) - bill(after.heat.total))),
  );
  out.push(aed(bill(after.heat.total))); // the villa's own bill
  const gross = ELEMENTS.reduce((s, e) => s + Math.max(0, after.heat[e]), 0);
  for (const e of ELEMENTS) out.push(pct((100 * after.heat[e]) / gross));
  for (const o of after.options) {
    out.push(kwh(o.saving, 2), pct(o.savingPct), aed(bill(after.heat.total) - bill(o.heat.total)));
    // what a change leaves the villa with ("from 20% to 10% of that wall")
    for (const [k, v] of Object.entries(o.design)) if (v !== after.design[k]) out.push(valueText(k, v));
  }
  for (const [k, v] of Object.entries(after.design)) out.push(valueText(k, v));
  for (const r of rejected) {
    out.push(valueText(r.field, r.value));
    // the range a refused number is checked against (ui/rules.ts), for the villa before and after the message
    for (const d of [before.design, after.design]) {
      const { min, max } = bounds(d, r.field);
      out.push(`${min ?? ""} to ${max ?? ""}`);
    }
  }
  for (const c of catalogue) out.push(c.label);
  for (const e of ELEMENTS) out.push(drivers(e, after.design)); // design facts from the schema, not model output
  out.push(EXAMPLE, ...Object.values(CHAT));
  if (after.peakKw !== undefined) out.push(String(acTons(after.peakKw)), String(Math.round(after.peakKw)));
  return new Set(out.flatMap(numbersIn));
}

/** The numbers in a reply that are not known ones (empty when the reply passes the check). */
export const unknownNumbers = (text: string, known: Set<string>): string[] =>
  numbersIn(text).filter((n) => !known.has(n));
