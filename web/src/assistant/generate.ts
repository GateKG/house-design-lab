// About 300 owner descriptions with known answers, for scoring the assistant's parsers (the proposal's
// third success criterion: F1 >= 0.90). A seeded random villa is described with 2-7 of its settings in
// varied everyday wording, sometimes followed by a question. The wording lists below were written by the
// same author shortly after the word-matching rules and reuse some of their place names and phrasings, so a
// high score here mainly shows the rules cover their own vocabulary. The 20 messages written one by one in cases.json
// are harder, but they were written with the first rules, so neither set is a clean test. The rules were not
// adjusted to this set afterwards.
import type { Case } from "./evaluate";

/** Small seeded random generator (mulberry32), so the set is the same on every machine. */
export function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Rand = () => number;
const pick = <T>(r: Rand, xs: readonly T[]): T => xs[Math.floor(r() * xs.length)];

/** 1080 -> "1,080" without the engine's locale data. */
const thousands = (n: number) =>
  n >= 1000 ? `${Math.floor(n / 1000)},${String(n % 1000).padStart(3, "0")}` : String(n);

/** Fisher-Yates with the seeded generator: the same order in every JavaScript engine (sorting with a
 *  random comparator is not, because engines call the comparator a different number of times). */
function shuffle<T>(r: Rand, xs: readonly T[]): T[] {
  const out = [...xs];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(r() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

const PLACES: Record<string, string[]> = {
  abu_dhabi: ["Abu Dhabi", "Khalifa City", "Al Reem Island", "Abu Dhabi island"],
  al_ain: ["Al Ain"],
  dubai: ["Dubai", "Jumeirah", "Al Barsha", "Mirdif", "Arabian Ranches"],
  sharjah: ["Sharjah", "Ajman", "Umm Al Quwain"],
  ras_al_khaimah: ["Ras Al Khaimah", "RAK"],
  fujairah: ["Fujairah", "Khor Fakkan", "Dibba"],
};
const FLOORS: Record<number, string[]> = {
  1: ["single-storey", "one-floor", "ground-floor-only"],
  2: ["two-storey", "G+1", "two-floor"],
  3: ["three-storey", "G+2", "three-floor"],
};
const SHAPES: Record<string, string[]> = {
  box: ["compact box", "square", "box-shaped"],
  long_box: ["long rectangular", "elongated"],
  l: ["L-shaped"],
  t: ["T-shaped"],
  u: ["U-shaped"],
  h: ["H-shaped"],
  z: ["Z-shaped", "staggered"],
  courtyard: ["courtyard"],
};
const DIRECTIONS: Record<string, string[]> = {
  N: ["north"],
  NE: ["north-east", "northeast"],
  E: ["east"],
  SE: ["south-east", "southeast"],
  S: ["south"],
  SW: ["south-west", "southwest"],
  W: ["west"],
  NW: ["north-west", "northwest"],
};

interface Clause {
  set: Record<string, string | number>;
  text: string;
}

const clauseMakers: ((r: Rand, floors: number) => Clause | null)[] = [
  (r) => {
    const loc = pick(r, Object.keys(PLACES));
    return { set: { location: loc }, text: `${pick(r, ["in", "located in", "based in"])} ${pick(r, PLACES[loc])}` };
  },
  (r, floors) => {
    const max = floors === 1 ? 700 : 1200;
    const m2 = 250 + 10 * Math.floor(r() * ((max - 250) / 10 + 1));
    const how = pick(r, ["m2", "m²", "square metres", "sqm", "square meters"]);
    return { set: { floor_area_m2: m2 }, text: `${pick(r, ["", "about ", "roughly "])}${thousands(m2)} ${how}` };
  },
  (r) => {
    const dir = pick(r, Object.keys(DIRECTIONS));
    const word = pick(r, DIRECTIONS[dir]);
    return {
      set: { front_faces: dir },
      text: pick(r, [`facing ${word}`, `the front faces ${word}`, `${word}-facing`]),
    };
  },
  (r) => {
    const [value, words] = pick(r, [
      ["single_clear", ["single glazing", "single clear glass"]],
      ["single_tinted", ["tinted windows", "tinted single glass"]],
      ["double_clear", ["double glazing", "double-glazed windows"]],
      ["estidama_double", ["Estidama double glazing"]],
      ["lowe_solar", ["low-e glass", "solar control glass"]],
    ] as const);
    return { set: { glass_type: value }, text: `with ${pick(r, words)}` };
  },
  (r) => {
    const [set, words] = pick(r, [
      [{ walls: "none", roof: "none" }, ["no insulation at all", "no insulation"]],
      [{ walls: "estidama", roof: "estidama" }, ["very well insulated", "fully insulated"]],
      [{ roof: "none" }, ["no roof insulation"]],
    ] as const);
    return { set: { ...set }, text: pick(r, words) };
  },
  (r) => {
    const [field, value, words] = pick(r, [
      ["wall_colour", "light", ["white walls", "beige walls", "light-coloured walls"]],
      ["wall_colour", "dark", ["dark walls", "brown walls"]],
      ["roof_colour", "light", ["a white roof", "a cool roof"]],
      ["roof_colour", "dark", ["a dark roof", "a black roof"]],
    ] as const);
    return { set: { [field]: value }, text: `with ${pick(r, words)}` };
  },
  (r) => {
    const [field, value, words] = pick(r, [
      ["shading", "none", ["no overhangs over the windows", "no shading on the windows"]],
      ["shading", "deep", ["deep overhangs over the windows"]],
      ["roof_shade", "half", ["a pergola over part of the roof"]],
      ["roof_shade", "full", ["the whole roof shaded by a canopy"]],
      ["air_tightness", "leaky", ["quite leaky", "draughty"]],
      ["air_tightness", "tight", ["well sealed", "airtight"]],
    ] as const);
    return { set: { [field]: value }, text: pick(r, words) };
  },
  (r) => {
    const side = pick(r, ["front", "back"] as const);
    const pct = side === "front" ? pick(r, [15, 20, 30, 35, 45]) : pick(r, [10, 15, 25, 30]);
    return { set: { [`glass_${side}_pct`]: pct }, text: `the ${side} is ${pct}% glass` };
  },
  (r, floors): Clause | null => {
    if (floors === 1) return null;
    if (r() < 0.5) return { set: { roof_room: "yes" }, text: pick(r, ["with a roof room", "with a room on the roof"]) };
    return { set: { upper_floor_pct: 60 }, text: "the upper floors are much smaller" };
  },
];

const QUESTIONS: [Case["question"], string[]][] = [
  ["biggest_source", ["Where does most heat get in?", "What lets in the most heat?"]],
  ["best_free", ["What could I change for free?", "Any free changes?"]],
  ["best_paid", ["Which upgrades are worth paying for?", "What upgrade should I spend on?"]],
  ["best_overall", ["What should I change to cut the heat?", "How do I lower my cooling bill?"]],
];

export function generateCases(n = 300, seed = 2026): Case[] {
  const r = rng(seed);
  const out: Case[] = [];
  while (out.length < n) {
    const floors = pick(r, [1, 2, 3]);
    const set: Record<string, string | number> = {};
    const parts: string[] = [];
    let head = "villa";
    if (r() < 0.6) {
      set.floors = floors;
      head = `${pick(r, FLOORS[floors])} ${head}`;
    }
    if (r() < 0.5) {
      const shape = pick(r, Object.keys(SHAPES));
      set.shape = shape;
      head = `${pick(r, SHAPES[shape])} ${head}`;
    }
    const k = 1 + Math.floor(r() * 4);
    const makers = shuffle(r, clauseMakers);
    for (const make of makers) {
      if (parts.length >= k) break;
      const c = make(r, floors);
      if (!c || Object.keys(c.set).some((f) => f in set)) continue;
      Object.assign(set, c.set);
      parts.push(c.text);
    }
    if (Object.keys(set).length < 2) continue;
    const opener = pick(r, ["We have a", "Our house is a", "I own a", "It's a"]);
    const list =
      parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : (parts[0] ?? "");
    const joiner =
      list.startsWith("in ") || list.startsWith("with ") || list.startsWith("located") || list.startsWith("based")
        ? " "
        : ", ";
    let text = `${opener} ${head}${list ? joiner + list : ""}.`;
    let question: Case["question"] = "summary";
    if (r() < 0.3) {
      const [q, words] = pick(r, QUESTIONS);
      question = q;
      text += ` ${pick(r, words)}`;
    }
    out.push({ text, set, question });
  }
  return out;
}

/** A short fingerprint of a set of messages (FNV-1a), to confirm two runs scored the same messages. */
export function fingerprint(cases: Case[]): string {
  let h = 0x811c9dc5;
  for (const ch of cases.map((c) => c.text).join("|")) {
    h ^= ch.codePointAt(0) ?? 0;
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}
