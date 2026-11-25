// The assistant's answers are written here, by the app, from the model's numbers. The language model only
// chooses settings and a question type, so by construction it writes no sentence or number the owner sees;
// the website's tests check every number of a reply against the numbers the app computed.
import { type Design, label, optionValues, schema } from "../domain/design";
import { ELEMENTS, type Analysis, type Element, type Option } from "../domain/rank";
import { ELEMENT_INFO, ORIENTATION_LABEL, aed, kwh, pct } from "../ui/format";
import type { Question, Rejected } from "./intent";

export function valueText(field: string, value: string | number): string {
  const p = schema.properties[field];
  if (field === "front_faces") return ORIENTATION_LABEL[String(value)] ?? String(value);
  if (!p?.enum) return `${value}${p?.["x-unit"] === "m2" ? " m²" : p?.["x-unit"] === "%" ? "%" : ""}`;
  const text = label(field, value);
  return text === String(value) ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

// short names for replies: the form titles without their explanations in brackets
export const fieldTitle = (field: string) => (schema.properties[field]?.title ?? field).replace(/\s*\(.*\)\s*$/, "");

const SEALING: Record<string, string> = { leaky: "leaky", typical: "typically sealed", tight: "tightly sealed" };

/** Why an element lets heat in: facts of the design and the schema's physical values, not model output. */
export function drivers(e: Element, d: Design): string {
  const v = (field: string) => optionValues(field, d[field]);
  const facing = (ORIENTATION_LABEL[String(d.front_faces)] ?? String(d.front_faces)).toLowerCase();
  switch (e) {
    case "windows": {
      const g = label("glass_type", d.glass_type);
      const glass = /^(Al |Estidama)/.test(g) ? g : g.charAt(0).toLowerCase() + g.slice(1); // names keep capitals
      return (
        `${d.glass_front_pct}% of the ${facing}-facing front is glass, and its ${glass} glass ` +
        `lets in ${Math.round(100 * Number(v("glass_type").shgc))}% of the sun's heat that reaches it` +
        (d.shading === "none" ? ", with no overhangs" : "")
      );
    }
    case "walls":
      return d.walls === "none"
        ? `the walls have no insulation (U ${v("walls").u} W/m²K) and are ${d.wall_colour}`
        : `the walls are insulated to ${label("walls", d.walls)} (U ${v("walls").u} W/m²K) and are ${d.wall_colour}`;
    case "roof":
      return (
        (d.roof === "none" ? "the roof has no insulation" : `the roof is insulated (U ${v("roof").u} W/m²K)`) +
        `, is ${d.roof_colour}` +
        (d.roof_shade === "none" ? " and has no shade" : "")
      );
    case "air":
      return `the villa is ${SEALING[String(d.air_tightness)] ?? d.air_tightness}, so the air inside is replaced about ${v("air_tightness").ach} times an hour by hot, humid outside air that has to be cooled and dried`;
    case "floor":
      return "the ground under the villa stays warmer than the cooled rooms for most of the year";
    case "indoor":
      return "people, lights and appliances give off heat inside the cooled rooms";
  }
}

interface ReplyInput {
  before: Analysis;
  after: Analysis;
  changed: string[];
  kept?: string[]; // settings the message stated that the villa already had
  rejected: Rejected[];
  question: Question;
  bill: (heatKwh: number) => number; // yearly bill in AED for a yearly heat of the villa as it is now
}

function optionLine(o: Option, bill: (heat: number) => number, base: number): string {
  return `${o.change.label}: about ${kwh(o.saving, 2)} less heat a year (${pct(o.savingPct)}), roughly ${aed(bill(base) - bill(o.heat.total))} a year off the bill.`;
}

export function reply({ before, after, changed, kept = [], rejected, question, bill }: ReplyInput): string[] {
  const lines: string[] = [];
  const design: Design = after.design;
  if (changed.length) lines.push(`Updated: ${changed.map((f) => `${fieldTitle(f)} → ${valueText(f, design[f])}`).join("; ")}.`);
  if (kept.length) lines.push(`Already set as you said: ${kept.map((f) => `${fieldTitle(f)} → ${valueText(f, design[f])}`).join("; ")}.`);
  for (const r of rejected) lines.push(`Left as it was: ${fieldTitle(r.field)} ${valueText(r.field, r.value)}, ${r.reason}.`);

  const total = after.heat.total;
  if (changed.length) {
    const diff = total - before.heat.total;
    // A new region or size changes the tariff and the base use, so a bill difference would mostly be the
    // tariff; give the villa's new bill then, and the saving only when the same villa changes.
    const moved = changed.includes("location") || changed.includes("floor_area_m2");
    const money = bill(before.heat.total) - bill(total);
    lines.push(
      `Heat a year: ${kwh(before.heat.total)} on the villa as it was → ${kwh(total)} now (${diff <= 0 ? "−" : "+"}${pct((100 * Math.abs(diff)) / before.heat.total)}), ` +
        (moved
          ? `and its electricity bill is about ${aed(bill(total))} a year.`
          : `about ${aed(Math.abs(money))} ${money >= 0 ? "less" : "more"} a year on the bill.`),
    );
  }

  const gains = ELEMENTS.filter((e) => after.heat[e] > 0).sort((a, b) => after.heat[b] - after.heat[a]);
  const gross = gains.reduce((s, e) => s + after.heat[e], 0);
  const share = (e: (typeof ELEMENTS)[number]) => `${ELEMENT_INFO[e].label.toLowerCase()} (${pct((100 * after.heat[e]) / gross)})`;
  const helpful = after.options.filter((o) => o.saving > 0);
  const top = (cost?: "free" | "paid") => helpful.filter((o) => !cost || o.change.cost === cost);

  switch (question) {
    case "biggest_source":
      lines.push(`The largest share of heat comes in through the ${share(gains[0])}, then the ${share(gains[1])} and the ${share(gains[2])}.`);
      for (const e of gains.slice(0, 2)) lines.push(`${ELEMENT_INFO[e].label}: ${drivers(e, design)}.`);
      break;
    case "best_free":
    case "best_paid": {
      const cost = question === "best_free" ? "free" : "paid";
      const best = top(cost).slice(0, 2);
      if (!best.length) lines.push(`No ${cost === "free" ? "free" : "paid"} single change lowers the heat for this villa.`);
      else lines.push(`Best ${cost === "free" ? "free changes" : "upgrades"}:`, ...best.map((o) => optionLine(o, bill, total)));
      break;
    }
    case "best_overall": {
      const best = top().slice(0, 3);
      if (!best.length) lines.push("No single change lowers the heat for this villa.");
      else lines.push("Changes that would cut the heat most:", ...best.map((o) => optionLine(o, bill, total)));
      break;
    }
    default:
      if (!changed.length && !rejected.length) {
        lines.push(
          `Your villa takes in about ${kwh(total)} of heat a year (${kwh(total / Number(design.floor_area_m2))} per m²); the largest share comes in through the ${share(gains[0])}.`,
        );
        if (!kept.length) {
          lines.push("Tell me about the villa (for example: “a two-floor L-shaped villa in Dubai, 600 m², front facing south, single glazing”) or ask what to change.");
        }
      }
  }
  return lines;
}
