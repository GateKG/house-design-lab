export const meta = {
  name: 'people-descriptions',
  description: 'Label villa descriptions written by people: two agents on two models label each blind; a third settles disagreements',
  phases: [
    { title: 'Label', detail: 'two agents on two models label every description blind, with the blind set\'s guide' },
    { title: 'Settle', detail: 'a third agent labels the disputed descriptions; two of three must agree' },
  ],
}

// args: { messages: ["...", ...] }, the descriptions exactly as people sent them (no names).

const SHEET = `- location (Where the villa is): "abu_dhabi" = Abu Dhabi city (Gulf coast); "al_ain" = Al Ain (inland desert); "al_dhafra" = Al Dhafra (western region); "dubai" = Dubai (Gulf coast); "sharjah" = Sharjah, Ajman, Umm Al Quwain (Gulf coast); "ras_al_khaimah" = Ras Al Khaimah (north, foot of the mountains); "fujairah" = Fujairah (east coast and mountains)
- floor_area_m2 (Built-up floor area, all floors and the roof room): a whole number from 250 to 1200 (m²)
- floors (Floors): 1 = Ground floor only; 2 = Ground + 1; 3 = Ground + 2
- upper_floor_pct (Upper floors compared with the ground floor): 100 = Same size; 80 = A little smaller; 60 = Much smaller
- roof_room (Room on the roof): "none"; "yes"
- shape (Plan shape): "box" = Compact box; "long_box" = Long box (wide front); "l" = L-shape; "t" = T-shape; "u" = U-shape; "h" = H-shape; "z" = Z-shape (staggered); "courtyard" = Courtyard
- front_faces (Main front faces): "N"; "NE"; "E"; "SE"; "S"; "SW"; "W"; "NW"
- glass_front_pct (Glass on the front, % of that wall): a whole number from 10 to 50
- glass_back_pct (Glass on the back, % of that wall): a whole number from 5 to 50
- glass_left_pct (Glass on the left side seen from the street, % of that wall): a whole number from 5 to 35
- glass_right_pct (Glass on the right side seen from the street, % of that wall): a whole number from 5 to 35
- glass_type (Glass type): "single_clear" = Single clear; "single_tinted" = Single tinted; "double_clear" = Double clear; "estidama_double" = Estidama double; "safat_silver" = Al Sa'fat Silver; "lowe_solar" = Solar-control low-e
- walls (Wall insulation): "none" = None (plain block); "safat" = Al Sa'fat level; "estidama" = Estidama level
- roof (Roof insulation): "none" = None; "safat" = Al Sa'fat level; "estidama" = Estidama level
- wall_colour (Wall colour): "dark"; "light"
- roof_colour (Roof colour): "dark"; "light"
- shading (Window overhangs): "none" = None; "small" = Small; "deep" = Deep
- roof_shade (Shade over the roof): "none" = None; "half" = Half the roof (canopy or pergola); "full" = The whole roof
- air_tightness (Air-tightness): "leaky" = Leaky (older build); "typical" = Typical; "tight" = Tight`

const GUIDE = `Labelling guide. A label is what the website should put into its form from this one message, plus the type of question asked.
1. Label a setting only if the message states it for the owner's villa: as a fact ("our villa has double glazing"), or as a change the owner wants applied to see its effect ("what if we paint the roof white?", "make it three floors"). Do not label a setting the owner only asks advice about ("should I add insulation?", "is it worth getting low-e glass?", "would overhangs help?", "how much would a white roof save?").
2. Use only the codes in the settings sheet. Numbers are whole numbers within the ranges. Convert square feet to m² (multiply by 0.0929) and round to the nearest 10 m²; label floor_area_m2 only if a size is stated.
3. floors counts every storey including the ground floor (G+1 = 2; a bungalow or single-storey villa = 1). A room on the roof is roof_room "yes", not a floor.
4. location is the region the villa is in: a Dubai neighbourhood is "dubai"; Ajman and Umm Al Quwain are "sharjah"; Al Ain is "al_ain"; western-region towns such as Ruwais are "al_dhafra"; Abu Dhabi neighbourhoods such as Khalifa City are "abu_dhabi".
5. Glass amounts: label a percentage only when the message gives one; vague words ("big windows", "lots of glass") are not labelled. "Both sides" or "the sides" sets glass_left_pct and glass_right_pct. Glass type: single glazing = single_clear; tinted = single_tinted; double glazing = double_clear; low-e or solar-control = lowe_solar; Estidama or Al Sa'fat glass when named.
6. Insulation: "no insulation" or "uninsulated" = none for both walls and roof unless only one of them is named; insulation without a level = safat; "well", "fully" or "highly" insulated, or insulated to Estidama = estidama. Label walls and roof separately when the message names only one.
7. Colours: white, cream, beige, sand or light = light; dark, grey, brown, black or red = dark.
8. shading is overhangs or sunshades over the windows: none, small, deep (overhangs with no size given = small). roof_shade is a canopy, pergola or shade over the roof: half, unless the whole roof is covered (full).
9. air_tightness: old, leaky or draughty = leaky; well sealed or airtight = tight; typical only if stated.
10. front_faces is the compass direction the main front faces (eight points). upper_floor_pct: upper floors the same size = 100, a little smaller = 80, much smaller = 60.
11. question: "biggest_source" = where the heat comes in, which part lets in the most heat, or why the villa is hot; "best_free" = what can be done for free, at no cost, at the design stage, or the cheapest thing to do; "best_paid" = which upgrade or paid change to spend on, or whether a particular upgrade is worth it; "best_overall" = what change would cut the heat or the bill most, without saying free or paid; "summary" = no question, or any other question.`

const SETPROPS = {"location": {"enum": ["abu_dhabi", "al_ain", "al_dhafra", "dubai", "sharjah", "ras_al_khaimah", "fujairah"]}, "floor_area_m2": {"type": "integer", "minimum": 250, "maximum": 1200}, "floors": {"enum": [1, 2, 3]}, "upper_floor_pct": {"enum": [100, 80, 60]}, "roof_room": {"enum": ["none", "yes"]}, "shape": {"enum": ["box", "long_box", "l", "t", "u", "h", "z", "courtyard"]}, "front_faces": {"enum": ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]}, "glass_front_pct": {"type": "integer", "minimum": 10, "maximum": 50}, "glass_back_pct": {"type": "integer", "minimum": 5, "maximum": 50}, "glass_left_pct": {"type": "integer", "minimum": 5, "maximum": 35}, "glass_right_pct": {"type": "integer", "minimum": 5, "maximum": 35}, "glass_type": {"enum": ["single_clear", "single_tinted", "double_clear", "estidama_double", "safat_silver", "lowe_solar"]}, "walls": {"enum": ["none", "safat", "estidama"]}, "roof": {"enum": ["none", "safat", "estidama"]}, "wall_colour": {"enum": ["dark", "light"]}, "roof_colour": {"enum": ["dark", "light"]}, "shading": {"enum": ["none", "small", "deep"]}, "roof_shade": {"enum": ["none", "half", "full"]}, "air_tightness": {"enum": ["leaky", "typical", "tight"]}}
const QUESTIONS = ['summary', 'biggest_source', 'best_free', 'best_paid', 'best_overall']
const SET = { type: 'object', properties: SETPROPS, additionalProperties: false }

const WRITE_SCHEMA = {
  type: 'object',
  properties: {
    messages: {
      type: 'array', minItems: 20, maxItems: 20,
      items: { type: 'object', properties: { text: { type: 'string' }, set: SET, question: { enum: QUESTIONS } }, required: ['text', 'set', 'question'] },
    },
  },
  required: ['messages'],
}
const labelSchema = n => ({
  type: 'object',
  properties: {
    labels: {
      type: 'array', minItems: n, maxItems: n,
      items: { type: 'object', properties: { index: { type: 'integer', minimum: 1, maximum: n }, set: SET, question: { enum: QUESTIONS } }, required: ['index', 'set', 'question'] },
    },
  },
  required: ['labels'],
})

async function robust(prompt, opts, ok, tries = 3) {
  for (let i = 0; i < tries; i++) {
    const r = await agent(prompt, { ...opts, label: i ? `${opts.label}:retry${i}` : opts.label })
    if (r && ok(r)) return r
  }
  return null
}

const canon = l => JSON.stringify({ set: Object.fromEntries(Object.entries(l.set || {}).sort(([a], [b]) => a.localeCompare(b))), question: l.question })
const listOf = texts => texts.map((t, i) => `${i + 1}. ${t}`).join('\n')

function labelPrompt(texts) {
  return `You are checking test data for a website for villa owners in the United Arab Emirates. For each numbered message below, label it exactly as the labelling guide says, from the message alone. Do not open, search or read any file or folder; use only this prompt. Work alone and be careful: label every setting the message states and nothing it does not state.

${GUIDE}

Settings sheet (the form's settings and their allowed values):
${SHEET}

Messages:
${listOf(texts)}

Return one label for every message, with its number.`
}

const labelsOk = n => r => Array.isArray(r.labels) && r.labels.length === n && new Set(r.labels.map(l => l.index)).size === n


const texts = (args && args.messages) || []
if (!texts.length) throw new Error('no messages given')
const n = texts.length
const [a, b] = await parallel([
  () => robust(labelPrompt(texts), { label: 'label:opus', phase: 'Label', schema: labelSchema(n) }, labelsOk(n)),
  () => robust(labelPrompt(texts), { label: 'label:sonnet', phase: 'Label', schema: labelSchema(n), model: 'sonnet' }, labelsOk(n)),
])
if (!a || !b) throw new Error('a labeller returned nothing')
const byIndex = r => Object.fromEntries(r.labels.map(l => [l.index, { set: l.set, question: l.question }]))
const A = byIndex(a)
const B = byIndex(b)
const items = texts.map((text, i) => ({ text, first: A[i + 1], second: B[i + 1] }))
const disputed = items.map((it, i) => (canon(it.first) === canon(it.second) ? -1 : i)).filter(i => i >= 0)
let settled = null
if (disputed.length) {
  const dt = disputed.map(i => items[i].text)
  settled = await robust(labelPrompt(dt), { label: 'settle:opus', phase: 'Settle', schema: labelSchema(dt.length) }, labelsOk(dt.length))
}
disputed.forEach((i, k) => {
  const l = settled ? settled.labels.find(x => x.index === k + 1) : null
  items[i].third = l ? { set: l.set, question: l.question } : null
})
for (const it of items) {
  if (canon(it.first) === canon(it.second)) { it.final = it.first; it.how = 'both labellers agree' }
  else if (it.third && canon(it.third) === canon(it.first)) { it.final = it.first; it.how = 'third agrees with the first' }
  else if (it.third && canon(it.third) === canon(it.second)) { it.final = it.second; it.how = 'third agrees with the second' }
  else { it.final = null; it.how = 'no two agree: dropped' }
}
log(`${n} descriptions; ${disputed.length} disputed; ${items.filter(i => i.final).length} kept`)
return { labellers: ['Claude Opus 5.5', 'Claude Sonnet 5.5'], settler: 'Claude Opus 5.5', disputed: disputed.length, items }
