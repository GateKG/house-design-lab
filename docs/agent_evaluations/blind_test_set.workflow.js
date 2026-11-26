export const meta = {
  name: 'blind-assistant-test-set',
  description: 'Five writers who never see the rules write labelled owner messages; a second agent labels each blind; a third settles disagreements',
  phases: [
    { title: 'Write', detail: 'five personas on three models, 20 messages each, in their own words' },
    { title: 'Label', detail: 'a second agent on another model labels every message blind' },
    { title: 'Settle', detail: 'a third agent labels the disputed messages; two of three must agree' },
  ],
}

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

const WRITERS = [
  { id: 'W1', model: undefined, name: 'Claude Opus 5.5', labeller: 'sonnet', settler: 'fable',
    persona: 'An Emirati father in Al Ain whose family villa, built in the 1990s, is hard to keep cool in summer. He writes short, practical messages from his phone, sometimes with typos, and cares about the electricity bill.' },
  { id: 'W2', model: 'sonnet', name: 'Claude Sonnet 5.5', labeller: 'fable', settler: undefined,
    persona: 'An expat engineer renting a villa in a Dubai community (for example Arabian Ranches, The Springs or Mirdif). Precise, uses numbers and units, sometimes square feet, and asks pointed questions.' },
  { id: 'W3', model: 'fable', name: 'Claude Fable 5.2', labeller: undefined, settler: 'sonnet',
    persona: 'An architect in Abu Dhabi preparing concept options for a client\'s new villa. Uses technical terms, glazing percentages, orientations and insulation levels, and asks what changes at the design stage would help.' },
  { id: 'W4', model: 'sonnet', name: 'Claude Sonnet 5.5', labeller: undefined, settler: 'fable',
    persona: 'A retired owner of an older villa in Ras Al Khaimah or Fujairah. Chatty and long-winded, mixes facts about the house with worries about heat and the bill, and is unsure about technical words.' },
  { id: 'W5', model: 'fable', name: 'Claude Fable 5.2', labeller: 'sonnet', settler: undefined,
    persona: 'A young couple in Sharjah or Ajman about to build their first villa. Casual, writes the way people text, asks many questions, uses everyday words rather than technical ones.' },
]

const modelOpt = m => (m ? { model: m } : {})
const NAMES = { sonnet: 'Claude Sonnet 5.5', fable: 'Claude Fable 5.2' }
const nameOf = m => (m ? NAMES[m] : 'Claude Opus 5.5')

async function robust(prompt, opts, ok, tries = 3) {
  for (let i = 0; i < tries; i++) {
    const r = await agent(prompt, { ...opts, label: i ? `${opts.label}:retry${i}` : opts.label })
    if (r && ok(r)) return r
  }
  return null
}

const canon = l => JSON.stringify({ set: Object.fromEntries(Object.entries(l.set || {}).sort(([a], [b]) => a.localeCompare(b))), question: l.question })
const listOf = texts => texts.map((t, i) => `${i + 1}. ${t}`).join('\n')

function writePrompt(w) {
  return `You are helping to test a free website for villa owners in the United Arab Emirates. On the site an owner describes their villa or asks a question in their own words; the site fills in a form and answers about the heat that gets into the villa. You are not shown how the site reads messages: do not open, search or read any file or folder, and use only this prompt.

Persona: ${w.persona}

Write 20 different messages this owner might type, in their own words. Cover the kinds of messages owners send: plain descriptions of the villa (two to five facts each), questions with no description, and descriptions followed by a question. Questions can be about where the heat comes in or why the villa is hot, what to change to cut the heat or the bill, what can be done for free or at the design stage, which upgrades are worth paying for, whether one particular upgrade is worth it, or what would happen if they changed something. Vary the wording, length and order the way real people do: units, abbreviations, informal phrasing and the odd typo are fine, and owners sometimes mention things the site does not model (a pool, solar panels). Keep every stated fact possible for a UAE villa: 250 to 1,200 m² built-up area, one to three floors.

Then label each of your messages exactly as the labelling guide says, using the settings sheet.

${GUIDE}

Settings sheet (the form's settings and their allowed values):
${SHEET}`
}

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

phase('Write')
const batches = await pipeline(
  WRITERS,
  w => robust(writePrompt(w), { label: `write:${w.id}`, phase: 'Write', schema: WRITE_SCHEMA, ...modelOpt(w.model) },
    r => Array.isArray(r.messages) && r.messages.length === 20),
  (written, w) => {
    if (!written) return { writer: w.id, failed: 'write' }
    const texts = written.messages.map(m => m.text)
    return robust(labelPrompt(texts), { label: `label:${w.id}`, phase: 'Label', schema: labelSchema(texts.length), ...modelOpt(w.labeller) }, labelsOk(texts.length))
      .then(lab => ({ w, written, lab }))
  },
  async (prev, w) => {
    if (!prev || prev.failed || !prev.lab) return { writer: w.id, failed: prev && prev.failed ? prev.failed : 'label' }
    const { written, lab } = prev
    const byIndex = Object.fromEntries(lab.labels.map(l => [l.index, l]))
    const items = written.messages.map((m, i) => ({ text: m.text, writer: { set: m.set, question: m.question }, labeller: byIndex[i + 1] ? { set: byIndex[i + 1].set, question: byIndex[i + 1].question } : null }))
    const disputed = items.map((it, i) => (it.labeller && canon(it.writer) === canon(it.labeller) ? -1 : i)).filter(i => i >= 0)
    let settled = null
    if (disputed.length) {
      const texts = disputed.map(i => items[i].text)
      settled = await robust(labelPrompt(texts), { label: `settle:${w.id}`, phase: 'Settle', schema: labelSchema(texts.length), ...modelOpt(w.settler) }, labelsOk(texts.length))
    }
    disputed.forEach((i, k) => {
      const l = settled ? settled.labels.find(x => x.index === k + 1) : null
      items[i].settler = l ? { set: l.set, question: l.question } : null
    })
    for (const it of items) {
      if (it.labeller && canon(it.writer) === canon(it.labeller)) { it.final = it.writer; it.how = 'writer and labeller agree' }
      else if (it.settler && canon(it.settler) === canon(it.writer)) { it.final = it.writer; it.how = 'settler agrees with the writer' }
      else if (it.settler && it.labeller && canon(it.settler) === canon(it.labeller)) { it.final = it.labeller; it.how = 'settler agrees with the labeller' }
      else { it.final = null; it.how = 'no two agree: dropped' }
    }
    return {
      writer: w.id, writerModel: w.name, labellerModel: nameOf(w.labeller), settlerModel: nameOf(w.settler), persona: w.persona,
      disputed: disputed.length, kept: items.filter(i => i.final).length, items,
    }
  },
)
const ok = batches.filter(b => b && !b.failed)
log(`${ok.length} of 5 batches; ${ok.reduce((s, b) => s + b.kept, 0)} messages kept, ${ok.reduce((s, b) => s + b.disputed, 0)} disputed before settling`)
return { batches }
