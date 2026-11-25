// The numbers a reply may contain: every one the app formats from the analysis, the design, the change
// catalogue or the design's physical values. A number made up anywhere (for example by a language
// model) would not be in this list.
import type { Rejected } from "../assistant/intent";
import { drivers, valueText } from "../assistant/reply";
import { catalogue } from "../domain/design";
import { ELEMENTS, type Analysis } from "../domain/rank";
import { aed, kwh, pct } from "../ui/format";

export function knownNumbers(
  before: Analysis,
  after: Analysis,
  bill: (heatKwh: number) => number,
  rejected: Rejected[] = [],
): string {
  const out = [kwh(before.heat.total), kwh(after.heat.total), kwh(after.heat.total / Number(after.design.floor_area_m2))];
  const diff = Math.abs(after.heat.total - before.heat.total);
  out.push(pct((100 * diff) / before.heat.total), aed(Math.abs(bill(before.heat.total) - bill(after.heat.total))));
  out.push(aed(bill(after.heat.total))); // the new bill, given when the region or size changes
  const gross = ELEMENTS.reduce((s, e) => s + Math.max(0, after.heat[e]), 0);
  for (const e of ELEMENTS) out.push(pct((100 * after.heat[e]) / gross));
  for (const o of after.options) out.push(kwh(o.saving, 2), pct(o.savingPct), aed(bill(after.heat.total) - bill(o.heat.total)));
  for (const [k, v] of Object.entries(after.design)) out.push(valueText(k, v));
  for (const r of rejected) out.push(valueText(r.field, r.value));
  for (const c of catalogue) out.push(c.label);
  for (const e of ELEMENTS) out.push(drivers(e, after.design)); // design facts from the schema, not model output
  out.push("“a two-floor L-shaped villa in Dubai, 600 m², front facing south, single glazing”", "250 to 1200 here", "250 to 700 here");
  return out.join(" | ");
}

/** Every number written in a text, as the replies write them (thousands separators, decimals). */
export const numbersIn = (text: string): string[] => text.match(/\d[\d,]*(?:\.\d+)?/g) ?? [];
