// The first parser, word matching: keywords and numbers in the owner's words -> an Intent. It needs no download,
// so the assistant works on any device, and it is the baseline the in-browser LLM is scored against.
import type { Chat, Intent, Question } from "./intent";

type Value = string | number;

const DIRECTION = "(north[- ]?east|north[- ]?west|south[- ]?east|south[- ]?west|north|south|east|west)";
const DIRECTION_CODE: Record<string, string> = {
  northeast: "NE",
  northwest: "NW",
  southeast: "SE",
  southwest: "SW",
  north: "N",
  south: "S",
  east: "E",
  west: "W",
};
const NUMBER_WORD: Record<string, number> = { one: 1, single: 1, two: 2, double: 2, three: 3, triple: 3 };

const LOCATIONS: [RegExp, string][] = [
  [/abu ?dhabi|khalifa city|mohammed bin zayed|\bmbz\b|yas island|saadiyat|al reem|al raha/, "abu_dhabi"],
  [/al[- ]?ain\b/, "al_ain"],
  [/dhafra|ruwais|madinat zayed|ghayathi|western region/, "al_dhafra"],
  [/dubai|jumeirah|al barsha|mirdif|arabian ranches|emirates hills/, "dubai"],
  [/sharjah|ajman|umm al[- ]?quwain|\buaq\b/, "sharjah"],
  [/ras al[- ]?khaimah|\brak\b/, "ras_al_khaimah"],
  [/fujairah|khor fakkan|dibba|east coast/, "fujairah"],
];

const SHAPES: [RegExp, string][] = [
  [/\bl[- ]?shaped?\b/, "l"],
  [/\bu[- ]?shaped?\b/, "u"],
  [/\bt[- ]?shaped?\b/, "t"],
  [/\bh[- ]?shaped?\b/, "h"],
  [/\bz[- ]?shaped?\b|stagger/, "z"],
  [/courtyard/, "courtyard"],
  [/\blong (box|villa|house|rectangular|plan)|rectangular|elongated|wide front/, "long_box"],
  [/\bsquare\b(?!\s*(?:met|f|m\b))|compact|\bbox\b|cube/, "box"], // not the "square" of square metres or feet
];

const QUESTION_RULES: [RegExp, Question][] = [
  // "most heat" only where heat comes in ("lets in the most heat"), not "cuts the most heat"
  [
    /biggest (heat )?source|main source|(?:lets?|letting|comes?|gets?|brings?) in (?:the )?most heat|most (?:of the )?heat (?:comes|gets|enters)|heat (?:is )?coming (?:in|through|thru|from)|where (does|do|is) .{0,20}heat|which part|\bwhy\b/,
    "biggest_source",
  ],
  [
    /\bfree\b|no cost|without (spending|paying)|cost nothing|design stage|cheap|still designing|(?:not|haven't|have not) (?:been )?built|before (?:we |i )?build/,
    "best_free",
  ],
  [/upgrade|\bpaid\b|pay for|spend|invest|retrofit|worth/, "best_paid"],
  [
    /what (should|can|could) i (do|change)|best (change|thing|option|way)|reduc(?:e|es|ed|ing|tion)|\bcut\b|lower|save|improve|recommend|biggest (?:difference|impact|effect|saving)|most (?:effective|difference)|cool(?:er\b| (?:it|the (?:house|villa|home)) down)|keep (?:the )?heat out/,
    "best_overall",
  ],
];

// A clause that asks whether to make a change ("Should I invest in better insulation?", "Is it worth changing
// to solar control glass?") names an upgrade, not what the villa has: those settings are answered (priced
// against the villa as it is) and not set. A plain "What if I add double glazing?" still sets them.
const ADVICE =
  /\b(?:should (?:i|we)|is it worth|would it be worth|worth (?:it|adding|installing|getting|doing|changing|switching|the money)|invest(?:ing)? in|thinking (?:of|about)|planning (?:to|on)|consider(?:ing)?|would .{0,40}\bhelp|how much (?:would|will|could|can|do) .{0,50}\bsave)/;
// settings an owner can change on a built villa or a drawing (the location, size and plan stay as stated)
const UPGRADABLE = new Set([
  "walls",
  "roof",
  "glass_type",
  "glass_front_pct",
  "glass_back_pct",
  "glass_left_pct",
  "glass_right_pct",
  "shading",
  "roof_shade",
  "wall_colour",
  "roof_colour",
  "air_tightness",
]);
// clauses: sentences, and a question that follows a comma ("Our villa has no insulation, should I add some?")
const clauses = (t: string) =>
  t
    .split(/[.?!;]+|,\s*(?=(?:so |and |but )?(?:should|is it|would|how much|do you think|what if))/)
    .filter((c) => c.trim());

// A question about a topic ("Which glass is best?", "Do I need double glazing?", "How do I stop air leaks?") asks
// what that change would do for the villa as it is, so the settings it names are priced, not set. A "what if"
// question ("What if the roof were white?") still sets what it names; one that names no value ("What if I insulate
// the roof?") is priced like the others.
const LEAD = String.raw`^\s*(?:(?:so|and|but|ok|okay|also|then|hi|hello|please)[, ]+)?`;
const ASKS = new RegExp(
  `${LEAD}(?:which|what|what's|whats|how|is|are|do|does|should|can|could|would|will|any|recommend|help me|tell me|best|top)\\b`,
);
const WHAT_IF = new RegExp(
  `${LEAD}(?:what if|what happens if|what would happen if|how about|what about|let's say|lets say|suppose|imagine|if (?:i|we)\\b)`,
);

/** The parts of a message that ask something: a sentence that starts with a question word, or the part of a
 * sentence ending in "?" from a comma and a question word on ("We haven't built yet, which shape is best?"). */
function questionParts(t: string): string[] {
  const out: string[] = [];
  for (const m of t.matchAll(/[^.?!;]+[.?!;]*/g)) {
    const body = m[0].replace(/[.?!;]+\s*$/, "");
    if (ASKS.test(body) || WHAT_IF.test(body)) out.push(body);
    else if (m[0].trim().endsWith("?")) {
      const i = body.search(/,\s*(?:so |and |but )?(?:which|what|how|should|can|could|would|do|does|is|are)\b/);
      if (i >= 0) out.push(body.slice(i + 1));
    }
  }
  return out;
}

const GLASS_SIDES = ["glass_front_pct", "glass_back_pct", "glass_left_pct", "glass_right_pct"];

/** What a question is about, from everyday words: "which glass" is the glass type, "insulation" the walls and the
 * roof (or the one it names), "the roof" its insulation, colour and shade. */
function topics(c: string): string[] {
  const out = new Set<string>();
  const walls = /\bwalls?\b/.test(c);
  const roof = /\broofs?\b/.test(c);
  const both = (onWalls: string, onRoof: string) => {
    if (walls || !roof) out.add(onWalls);
    if (roof || !walls) out.add(onRoof);
  };
  if (
    /(?:smaller|fewer|less|reduce|cut|shrink)(?: the)? (?:windows?|glass|glazing)|(?:windows?|glass|glazing) (?:smaller|area)/.test(
      c,
    )
  )
    for (const f of GLASS_SIDES) out.add(f);
  else if (
    /\b(?:windows?|glass|glazing|glazed|low[- ]?e)\b/.test(c) &&
    !/\bshad(?:e|es|ing)\b|overhangs?|sunshades?|awnings?|louv(?:re|er)s?/.test(c)
  )
    out.add("glass_type");
  if (/\binsulat/.test(c)) both("walls", "roof");
  if (/pergola|canopy|roof shade|shade (?:on|over) (?:part of )?the roof|shad(?:e|ing) the roof/.test(c))
    out.add("roof_shade");
  else if (/\bshad(?:e|es|ing)\b|overhangs?|sunshades?|awnings?|louv(?:re|er)s?/.test(c)) out.add("shading");
  if (/\bpaint|colou?r|\bwhite\b|\bdark(?:er)?\b|\blight(?:er)?[- ]colou?red\b/.test(c))
    both("wall_colour", "roof_colour");
  if (/\bleak|draught|\bdraft|\bseal|air ?tight|\bgaps?\b/.test(c)) out.add("air_tightness");
  if (/\b(?:direction|orientation|which way|turn|rotate|fac(?:e|es|ing|ed))\b/.test(c)) out.add("front_faces");
  if (/\b(?:shape|layout|footprint)\b/.test(c)) out.add("shape");
  if (roof && !["roof", "roof_colour", "roof_shade"].some((f) => out.has(f)))
    for (const f of ["roof", "roof_colour", "roof_shade"]) out.add(f);
  if (walls && !["walls", "wall_colour"].some((f) => out.has(f))) for (const f of ["walls", "wall_colour"]) out.add(f);
  return [...out];
}

// The AC's size ("What size AC do I need?", "How big should my air conditioner be?")
const AC = String.raw`(?:\bac\b|\ba\/c\b|air[- ]?con\w*|chiller|split units?|cooling (?:unit|system))`;
const AC_SIZE = new RegExp(
  `${AC}.{0,40}\\b(?:size|sized|big|tons?|capacity|kw)\\b|\\b(?:size|big|tons?|capacity)\\b.{0,40}${AC}`,
);

/** A message the heat model cannot answer: a greeting, thanks, a question about the tool, or a topic it does not
 * cover. Only read when the message names no setting, topic or question. */
function chatOf(t: string): Chat | undefined {
  if (/\bu[- ]?values?\b/.test(t)) return "u_value";
  if (/(?:temperature|thermostat|set ?point|degrees?)\b/.test(t)) return "setpoint";
  if (/solar panels?|\bpv\b|photovoltaic|batter(?:y|ies)|generator|water heater|pool/.test(t)) return "outside";
  if (
    /\b(?:cost|costs|price|prices|quote)\b/.test(t) &&
    !/\bac\b|air[- ]?con|\bbill|electricity|a year|per year|running/.test(t)
  )
    return "price";
  if (/\b(?:rooms?|bedrooms?|kitchen|majlis|upstairs|downstairs)\b/.test(t)) return "rooms";
  if (/how does (?:this|it) work|what can you do|what do you do|how (?:do|can) i use|\bhelp\b/.test(t)) return "help";
  if (/\b(?:thanks|thank you|thx|shukran|cheers)\b/.test(t)) return "thanks";
  if (/^\s*(?:hi|hello|hey|salam|salaam|assalam\w*|good (?:morning|afternoon|evening))\b/.test(t)) return "greeting";
  return undefined;
}

function first<T>(text: string, rules: [RegExp, T][]): T | undefined {
  return rules.find(([re]) => re.test(text))?.[1];
}

const toNumber = (s: string) => Number(s.replace(/,/g, ""));

export function parseRules(message: string): Intent {
  const t = ` ${message.toLowerCase().replace(/[’`]/g, "'")} `;
  const set = readSettings(t);
  const question = first(t, QUESTION_RULES) ?? "summary";
  const parts = questionParts(t);
  let statements = t;
  for (const q of parts) statements = statements.replace(q, " ");
  const advised = new Set<string>();
  const stated = new Set<string>();
  for (const c of clauses(statements)) {
    const advice = ADVICE.test(c);
    for (const f of Object.keys(readSettings(` ${c} `))) (advice && UPGRADABLE.has(f) ? advised : stated).add(f);
  }
  const asked = new Set<string>(); // topics a question names with no value: priced, the form keeps its own
  const fromQuestions = new Set<string>(); // values read only from a question: not what the villa has
  for (const q of parts) {
    const values = Object.keys(readSettings(` ${q} `));
    if (WHAT_IF.test(q)) {
      for (const f of values) stated.add(f);
      if (!values.length) for (const f of topics(q)) asked.add(f);
      continue;
    }
    const named = question === "biggest_source" ? [] : topics(q); // where heat comes in: no pricing
    for (const f of values) if (UPGRADABLE.has(f)) fromQuestions.add(f);
    for (const f of values) if (!UPGRADABLE.has(f)) stated.add(f);
    const about = named.length ? named : values.filter((f) => UPGRADABLE.has(f));
    for (const f of about) (f in set && !stated.has(f) ? advised : asked).add(f);
  }
  for (const f of fromQuestions) if (!stated.has(f)) delete set[f];
  const priced = [...advised].filter((f) => !stated.has(f) && f in set);
  for (const f of priced) delete set[f];
  const about = [...new Set([...priced, ...advised, ...asked])].filter((f) => !stated.has(f) || asked.has(f));
  const ac = AC_SIZE.test(t) || undefined;
  if (!about.length) {
    const chat = Object.keys(set).length || question !== "summary" || ac ? undefined : chatOf(t);
    return { set, question, ...(ac ? { ac } : {}), ...(chat ? { chat } : {}) };
  }
  return { set, question: question === "summary" ? "best_paid" : question, about, ...(ac ? { ac } : {}) };
}

/** The settings a text states, as design fields and values. */
function readSettings(t: string): Record<string, Value> {
  const set: Record<string, Value> = {};
  const put = (field: string, value: Value | undefined) => {
    if (value !== undefined) set[field] = value;
  };

  put("location", first(t, LOCATIONS));
  put("shape", first(t, SHAPES));

  // size: square metres, or square feet converted; rounded to 10 m2 like the form
  const m2 = t.match(
    /(\d{1,3}(?:,\d{3})+|\d+)\s*(?:m2|m²|sqm|sq\.?\s?m\b|sq\.?\s?met|square\s+met|met(?:er|re)s?\s+squared)/,
  );
  const ft2 = t.match(/(\d{1,3}(?:,\d{3})+|\d+)\s*(?:sq\.?\s?ft|square\s+f(?:ee|oo)t|ft2|ft²)/);
  if (m2) put("floor_area_m2", Math.round(toNumber(m2[1]) / 10) * 10);
  else if (ft2) put("floor_area_m2", Math.round((toNumber(ft2[1]) * 0.09290304) / 10) * 10);

  // floors
  const gPlus = t.match(/\b(?:g|ground)\s*\+\s*(\d)/);
  const plusWord = t.match(/ground (?:floor )?(?:plus|and) (one|two|1|2)\b/);
  const count = t.match(/\b(\d|one|two|three|single|double|triple)[- ](?:floors?|stor(?:e)?ys?|stories|levels?)\b/);
  if (gPlus) put("floors", 1 + Number(gPlus[1]));
  else if (plusWord) put("floors", 1 + (NUMBER_WORD[plusWord[1]] ?? Number(plusWord[1])));
  else if (count) put("floors", NUMBER_WORD[count[1]] ?? Number(count[1]));
  else if (/bungalow|ground floor only|one level/.test(t)) put("floors", 1);

  if (/upper floors? (?:is |are )?(?:much|a lot|far) smaller|much smaller upper/.test(t)) put("upper_floor_pct", 60);
  else if (/upper floors? (?:is |are )?(?:a (?:little|bit) |slightly )?smaller|smaller upper|set ?back/.test(t))
    put("upper_floor_pct", 80);
  else if (/upper floors? (?:is |are )?(?:the )?same size/.test(t)) put("upper_floor_pct", 100);

  if (/no (?:roof room|room on the roof)/.test(t)) put("roof_room", "none");
  else if (/roof room|room on (?:the )?(?:top of the )?roof|penthouse|roof annex/.test(t)) put("roof_room", "yes");

  // where the front faces
  const faces = t.match(
    new RegExp(
      `(?:\\bfac(?:e|es|ing|ed)|front(?: door)?(?: is| faces| looks)?(?: on ?to| towards| to)?|looks? (?:on ?to|towards))\\s+(?:the\\s+)?${DIRECTION}\\b`,
    ),
  );
  const facing = t.match(new RegExp(`${DIRECTION}[- ]facing`));
  const dir = faces?.[1] ?? facing?.[1];
  if (dir) put("front_faces", DIRECTION_CODE[dir.replace(/[- ]/g, "")]);

  // glass on each side
  const SIDE: Record<string, string[]> = {
    front: ["glass_front_pct"],
    back: ["glass_back_pct"],
    rear: ["glass_back_pct"],
    left: ["glass_left_pct"],
    right: ["glass_right_pct"],
    side: ["glass_left_pct", "glass_right_pct"],
    sides: ["glass_left_pct", "glass_right_pct"],
  };
  for (const m of t.matchAll(
    /(\d{1,2})\s*%\s*(?:of the )?(?:wall )?(?:glass|glazing|windows?)\s*(?:on|at|in)?\s*(?:the\s*)?(front|back|rear|left|right|sides?)\b/g,
  )) {
    for (const f of SIDE[m[2]]) put(f, Number(m[1]));
  }
  for (const m of t.matchAll(/\b(front|back|rear|left|right|sides?)\b[^.\d%]{0,30}?(\d{1,2})\s*%/g)) {
    for (const f of SIDE[m[1]]) if (set[f] === undefined) put(f, Number(m[2]));
  }
  if (/(?:big|large|huge|lots of|floor[- ]to[- ]ceiling) (?:windows|glass|glazing)/.test(t))
    put("glass_front_pct", set.glass_front_pct ?? 50);
  if (/(?:small|few|little) windows/.test(t)) {
    put("glass_front_pct", 20);
    put("glass_back_pct", 10);
    put("glass_left_pct", 10);
    put("glass_right_pct", 10);
  }

  // glass type, most specific first
  if (/low[- ]?e\b|solar[- ]control/.test(t)) put("glass_type", "lowe_solar");
  else if (/estidama (?:double )?(?:glass|glazing|windows)|windows (?:are )?estidama/.test(t))
    put("glass_type", "estidama_double");
  else if (/sa'?fat (?:silver )?(?:glass|glazing|windows)/.test(t)) put("glass_type", "safat_silver");
  else if (/double[- ](?:glazed|glazing|glass|pane)/.test(t)) put("glass_type", "double_clear");
  else if (/tinted/.test(t)) put("glass_type", "single_tinted");
  else if (/single[- ](?:glazed|glazing|glass|pane)|clear (?:single )?glass/.test(t)) put("glass_type", "single_clear");

  // insulation: the whole villa first, then walls or roof on their own
  if (/no insulation|not insulated|uninsulated|without insulation/.test(t)) {
    put("walls", "none");
    put("roof", "none");
  } else if (
    /(?:well|fully|highly|heavily) insulated|insulated to estidama|estidama insulation|insulation (?:meets|to) estidama/.test(
      t,
    )
  ) {
    put("walls", "estidama");
    put("roof", "estidama");
  } else if (/insulated|insulation/.test(t)) {
    put("walls", "safat");
    put("roof", "safat");
  }
  if (/(?:no|without) wall insulation|walls? (?:are |is )?(?:not insulated|uninsulated)|plain block/.test(t))
    put("walls", "none");
  else if (/walls? (?:are |is )?insulated to estidama|estidama(?: level)? walls?/.test(t)) put("walls", "estidama");
  if (/(?:no|without) roof insulation|roof (?:is )?(?:not insulated|uninsulated)/.test(t)) put("roof", "none");
  else if (/roof (?:is )?insulated to estidama|estidama(?: level)? roof/.test(t)) put("roof", "estidama");

  // colours
  const LIGHT = "(?:white|light|beige|cream|sand|pale)";
  const DARK = "(?:dark|black|brown|grey|gray|red)";
  if (
    new RegExp(
      `${LIGHT}(?:[- ]colou?red)? (?:outside |exterior )?walls|walls (?:are )?(?:painted )?(?:a )?${LIGHT}`,
    ).test(t)
  )
    put("wall_colour", "light");
  else if (
    new RegExp(
      `${DARK}(?:[- ]colou?red)? (?:outside |exterior )?walls|walls (?:are )?(?:painted )?(?:a )?${DARK}`,
    ).test(t)
  )
    put("wall_colour", "dark");
  if (
    new RegExp(
      `(?:${LIGHT}|cool|reflective)(?:[- ]colou?red)? roof|roof (?:is |was |were |that's |that is )?(?:painted )?${LIGHT}`,
    ).test(t)
  )
    put("roof_colour", "light");
  else if (
    new RegExp(`${DARK}(?:[- ](?:colou?red|grey|gray))? roof|roof (?:is |that's |that is )?(?:painted )?${DARK}`).test(
      t,
    )
  )
    put("roof_colour", "dark");

  // shade
  if (/no (?:overhangs|shading|sunshades|shades over the windows)/.test(t)) put("shading", "none");
  else if (/deep (?:overhangs|shading|sunshades)/.test(t)) put("shading", "deep");
  else if (/overhangs|sunshades/.test(t)) put("shading", "small");

  if (
    /(?:whole|entire|full|all of the) roof (?:is )?(?:shaded|covered)|shade over the (?:whole|entire) roof|fully (?:shaded|covered)/.test(
      t,
    )
  )
    put("roof_shade", "full");
  else if (/no (?:roof shade|pergola|canopy)/.test(t)) put("roof_shade", "none");
  else if (
    /pergola|canopy|shade (?:on|over) (?:part of )?the roof|roof shade|roof is (?:partly |half )?(?:shaded|covered)|half of (?:the |our )?roof/.test(
      t,
    )
  )
    put("roof_shade", "half");

  // air leaks
  if (/air ?tight|well sealed|tightly sealed|tight construction/.test(t)) put("air_tightness", "tight");
  else if (/leak|draught|drafty|poorly sealed|old (?:leaky )?(?:house|villa|building)/.test(t))
    put("air_tightness", "leaky");

  return set;
}
