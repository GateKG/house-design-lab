// The assistant's answers are written here, by the app, from the model's numbers. The language model only
// chooses settings and a question type, so by construction it writes no sentence or number the owner sees;
// the website's tests check every number of a reply against the numbers the app computed.
import { type Design, label, optionValues, schema } from "../domain/design";
import { UTILITY } from "../domain/money";
import { ELEMENTS, type Analysis, type Element, type Option } from "../domain/rank";
import { ORIENTATION_LABEL, acTons, aed, kwh, pct } from "../ui/format";
import type { Chat, Question, Rejected } from "./intent";

/** The fixed answers to messages the heat model cannot answer. */
export const CHAT: Record<Chat, string> = {
  greeting:
    "Hello! Tell me about your villa (where it is, its size and floors, the glass and the insulation) or ask what to change, for example “Which glass is best for my villa?”",
  thanks: "You’re welcome. Ask me anything else about your villa’s heat or what to change.",
  help: "I read your words into the form’s settings and answer from the heat model: where the heat comes in, what a change would save, the best free change or upgrade, and the AC size. Try “Which glass is best for my villa?” or “What can I change for free?”",
  u_value:
    "A U-value is how much heat passes through one square metre of wall, roof or glass for each degree between outside and inside: the lower it is, the less heat gets through. The form’s insulation and glass choices set them.",
  setpoint:
    "Every estimate assumes the air conditioner holds 22 °C, a typical UAE household’s setting; the tool does not change it yet. A warmer setting means less heat to remove.",
  outside:
    "That is outside what this tool covers: it estimates the heat a villa takes in and what single design changes save. Ask about glass, insulation, shading, colours, air leaks, the plan shape or which way the villa faces.",
  rooms:
    "The tool works out the heat of the whole villa, not room by room. Ask “Where does most of the heat come in?” to see which parts let it in.",
  price:
    "The tool does not price upgrades: it gives each change’s saving in heat and dirhams a year, to weigh against a quote. Ask, for example, “How much would low-e glass save?”",
};

// where heat comes in, as a reply names it (the page's labels are short headings)
const SOURCE: Record<Element, string> = {
  windows: "windows",
  walls: "walls",
  roof: "roof",
  floor: "ground",
  air: "outside air leaking in",
  indoor: "people and appliances inside",
};

// the utility whose tariff prices the bill, by its short name
const utilityName = (d: Design) => (UTILITY[String(d.location)] ?? "").replace(/ Distribution.*$/, "");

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
        `glass covers ${d.glass_front_pct}% of the ${facing}-facing front, and its ${glass} glass ` +
        `lets ${Math.round(100 * Number(v("glass_type").shgc))}% of the sun's heat through` +
        (d.shading === "none" ? ", with no overhangs to shade it" : "")
      );
    }
    case "walls":
      return d.walls === "none"
        ? `the walls have no insulation and are ${d.wall_colour}, so the sun-heated walls pass their heat inside`
        : `the walls are insulated to ${label("walls", d.walls)} and are ${d.wall_colour}`;
    case "roof":
      return (
        (d.roof === "none" ? "the roof has no insulation" : `the roof is insulated to ${label("roof", d.roof)}`) +
        `, is ${d.roof_colour}` +
        (d.roof_shade === "none" ? " and has no shade" : "")
      );
    case "air": {
      const ach = Number(v("air_tightness").ach);
      return (
        `the villa is ${SEALING[String(d.air_tightness)] ?? d.air_tightness}, so outside air replaces all the air inside ` +
        `about every ${Math.round(1 / ach)} hours (${ach} air changes an hour), and that hot, humid air has to be cooled and dried`
      );
    }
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
  about?: string[]; // settings an advice question asks about: their upgrades are priced, not applied
  ac?: boolean; // the message asks the AC's size
  chat?: Chat; // a message the heat model cannot answer
  bill: (heatKwh: number) => number; // yearly bill in AED for a yearly heat of the villa as it is now
}

const GLASS_SIDES = ["glass_front_pct", "glass_back_pct", "glass_left_pct", "glass_right_pct"];

/** A change's name with what it leaves the villa with: the direction a turn faces, the glass a cut leaves. */
export function optionName(o: Option, d: Design): string {
  const c = o.change;
  if (c.op.rotate !== undefined) {
    return `${c.label} (front faces ${(ORIENTATION_LABEL[String(o.design.front_faces)] ?? String(o.design.front_faces)).toLowerCase()})`;
  }
  const sides = GLASS_SIDES.filter((f) => o.design[f] !== d[f]);
  if (sides.length)
    return `${c.label} (from ${d[sides[0]]}% to ${o.design[sides[0]]}% of ${sides.length > 1 ? "each" : "that"} wall)`;
  return c.label;
}

function optionLine(o: Option, d: Design, bill: (heat: number) => number, base: number, markFree = false): string {
  return (
    `${optionName(o, d)}: about ${kwh(o.saving, 2)} less heat a year (${pct(o.savingPct)}), roughly ` +
    `${aed(bill(base) - bill(o.heat.total))} a year off the bill${markFree && o.change.cost === "free" ? " (free, but only at the design stage)" : ""}.`
  );
}

// what an advice question is about, in an owner's words
const TOPIC: Record<string, string> = {
  walls: "wall insulation",
  roof: "roof insulation",
  glass_type: "better glass",
  glass_front_pct: "less glass on the front",
  glass_back_pct: "less glass on the back",
  glass_left_pct: "less glass on the sides",
  glass_right_pct: "less glass on the sides",
  shading: "overhangs over the windows",
  roof_shade: "shade over the roof",
  wall_colour: "lighter walls",
  roof_colour: "a light (cool) roof",
  air_tightness: "sealing air leaks",
  front_faces: "turning the villa",
  shape: "a different plan shape",
};
const RANK = [
  "best",
  "second best",
  "third best",
  "fourth best",
  "fifth best",
  "sixth best",
  "seventh best",
  "eighth best",
];

export function reply({
  before,
  after,
  changed,
  kept = [],
  rejected,
  question,
  about = [],
  ac = false,
  chat,
  bill,
}: ReplyInput): string[] {
  const lines: string[] = [];
  const design: Design = after.design;
  if (chat && !changed.length && !kept.length && !rejected.length) return [CHAT[chat]];
  // the AC's size, from the model's design-day peak
  const acLine =
    after.peakKw === undefined
      ? undefined
      : `It needs an air conditioner of about ${acTons(after.peakKw)} tons (${Math.round(after.peakKw)} kW of cooling at the hottest hour).`;
  if (ac && acLine) lines.push(acLine);
  if (changed.length)
    lines.push(`Updated: ${changed.map((f) => `${fieldTitle(f)} → ${valueText(f, design[f])}`).join("; ")}.`);
  if (kept.length)
    lines.push(
      `Already set as you said: ${kept.map((f) => `${fieldTitle(f)} → ${valueText(f, design[f])}`).join("; ")}.`,
    );
  for (const r of rejected)
    lines.push(`Left as it was: ${fieldTitle(r.field)} ${valueText(r.field, r.value)}, ${r.reason}.`);

  const total = after.heat.total;
  const gains = ELEMENTS.filter((e) => after.heat[e] > 0).sort((a, b) => after.heat[b] - after.heat[a]);
  const gross = gains.reduce((s, e) => s + after.heat[e], 0);
  const share = (e: (typeof ELEMENTS)[number]) => `${SOURCE[e]} (${pct((100 * after.heat[e]) / gross)})`;
  // "kWh of heat" is the heat the AC removes, not the electricity on the bill, so the reply says so
  const ownNumbers =
    `about ${kwh(total)} of heat a year for its air conditioner to remove (${kwh(total / Number(design.floor_area_m2))} for each m² of floor), ` +
    `and its electricity bill is about ${aed(bill(total))} a year at the ${utilityName(design)} tariff`;
  // when the message described nothing, the answer is about the villa on the form, and says so
  const subject = changed.length || kept.length ? "your villa" : "the villa on the form";

  if (changed.length) {
    lines.push(`Your villa now takes in ${ownNumbers}.`);
    // A new region or size changes the tariff and the floor area, so a difference would mostly be those; the
    // villa's own numbers say it. For the same villa with a changed setting, the difference is the change.
    const moved = changed.includes("location") || changed.includes("floor_area_m2");
    if (!moved) {
      const diff = total - before.heat.total;
      const money = bill(before.heat.total) - bill(total);
      lines.push(
        `That is ${kwh(Math.abs(diff), 2)} ${diff <= 0 ? "less" : "more"} heat (${pct((100 * Math.abs(diff)) / before.heat.total)}) than before this update, ` +
          `and about ${aed(Math.abs(money))} ${money >= 0 ? "less" : "more"} a year on the bill.`,
      );
    }
  }

  const helpful = after.options.filter((o) => o.saving > 0);
  const top = (cost?: "free" | "paid") => helpful.filter((o) => !cost || o.change.cost === cost);

  const NO_PRICES = "The tool does not price upgrades: weigh these yearly savings against what each one costs.";

  if (about.length) {
    // an advice question: price the upgrades it names against the villa as it is, without changing it
    const topic = [...new Set(about.map((f) => TOPIC[f] ?? fieldTitle(f).toLowerCase()))].join(" and ");
    // the best options for the settings asked about ("insulation": the walls and the roof), best first; for one
    // setting ("which glass?") its best three, so the options can be compared
    const perField = new Set(about.map((f) => TOPIC[f] ?? f)).size === 1 ? 3 : 1;
    const asked = [
      ...new Set(about.flatMap((f) => helpful.filter((o) => o.design[f] !== design[f]).slice(0, perField))),
    ].sort((a, b) => helpful.indexOf(a) - helpful.indexOf(b));
    if (!asked.length) {
      lines.push(
        `For ${subject}, ${topic} would not lower the heat: it already has the best option the tool offers, or the change does not fit it.`,
      );
    } else {
      lines.push(`What ${topic} would do for ${subject} (the form is not changed):`);
      for (const o of asked.slice(0, perField === 3 ? 3 : 4)) {
        const rank = helpful.indexOf(o);
        const place = rank < RANK.length ? ` It is the ${RANK[rank]} of all the changes for this villa.` : "";
        lines.push(`${optionLine(o, design, bill, total, true)}${place}`);
      }
      if (!asked.includes(helpful[0]))
        lines.push(
          `For comparison, the change that cuts the most: ${optionLine(helpful[0], design, bill, total, true)}`,
        );
      if (asked.some((o) => o.change.cost === "paid")) lines.push(NO_PRICES);
    }
    return lines;
  }

  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  switch (question) {
    case "biggest_source":
      lines.push(
        `In ${subject}, most heat comes from the ${share(gains[0])}, then the ${share(gains[1])} and the ${share(gains[2])}.`,
      );
      for (const e of gains.slice(0, 3)) lines.push(`${cap(SOURCE[e])}: ${drivers(e, design)}.`);
      break;
    case "best_free": {
      const best = top("free").slice(0, 2);
      if (!best.length) lines.push(`No free single change lowers the heat for ${subject}.`);
      else
        lines.push(
          "Free changes, made on the drawings before the villa is built:",
          ...best.map((o) => optionLine(o, design, bill, total)),
        );
      const paid = top("paid").slice(0, 2);
      if (paid.length) {
        lines.push(
          "For a villa that is already built, these upgrades cut the most:",
          ...paid.map((o) => optionLine(o, design, bill, total)),
          NO_PRICES,
        );
      }
      break;
    }
    case "best_paid": {
      const best = top("paid").slice(0, 2);
      if (!best.length) lines.push(`No paid single change lowers the heat for ${subject}.`);
      else
        lines.push(`Best upgrades for ${subject}:`, ...best.map((o) => optionLine(o, design, bill, total)), NO_PRICES);
      break;
    }
    case "best_overall": {
      const best = top().slice(0, 3);
      if (!best.length) lines.push(`No single change lowers the heat for ${subject}.`);
      else
        lines.push(
          `Changes that would cut the heat most for ${subject}:`,
          ...best.map((o) => optionLine(o, design, bill, total, true)),
        );
      break;
    }
    default:
      if (changed.length) lines.push(`The largest share of its heat comes from the ${share(gains[0])}.`);
      else if (!rejected.length) {
        lines.push(`${cap(subject)} takes in ${ownNumbers}; the largest share comes from the ${share(gains[0])}.`);
        if (acLine && !ac) lines.push(acLine);
        if (!kept.length) {
          lines.push(
            "Tell me about the villa (for example: “a two-floor L-shaped villa in Dubai, 600 m², front facing south, single glazing”) or ask what to change.",
          );
        }
      }
  }
  return lines;
}
