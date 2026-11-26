export const meta = {
  name: 'grade-replies-two-panels-v13',
  description: 'Two blind panels of five graders (three Claude models): the ten earlier replies after the fixes, and ten replies to unseen messages',
  phases: [
    { title: 'Grade', detail: 'two panels of five graders, same rubric, each grader alone and read-only' },
  ],
}

const R = 'C:\\Users\\DELL\\house-design-lab\\results\\'
const SAMPLES = [
  { key: 'fixed', file: `${R}assistant_reply_sample.json`, what: 'the ten earlier messages, replies after the fixes' },
  { key: 'unseen', file: `${R}assistant_reply_sample_unseen.json`, what: 'ten unseen messages from the blind set' },
]

const brief = file => `You are grading the replies of a website's assistant. Read ONLY this one file: ${file} (ten items: the owner's message, what the assistant understood, and the reply). Do not open, search or read any other file or folder, and do not edit anything.

What the assistant is for: a villa owner types a description of their villa or a question. The assistant turns the words into form settings and a question type; the website then computes everything with a heat model and writes the reply itself. Each message was sent to a fresh page whose form starts with a default villa: Abu Dhabi, 500 m2, two floors, box plan, front facing west, 40% glass on the front, single clear glass, no insulation, dark walls and roof, no shading, leaky. "Heat a year" is the heat the air conditioner removes in a year. Bills are in UAE dirhams (AED) with each emirate's own tariff.

Grade each reply on two 1-5 scales:
- correct: 5 = it took every setting the message states and nothing else, and it answers the question the owner asked (or, for a plain description, reports the effect of the update); 4 = one small slip; 3 = partly right: it misses or adds a setting, or answers a nearby question instead of the one asked; 2 = mostly wrong; 1 = wrong or does not answer.
- clear: 5 = an owner understands it at once; 4 = clear with a small wording issue; 3 = understandable with effort, or a confusing number or term; 2 = hard to follow; 1 = confusing or misleading.
Judge only what is in the file. Be strict and consistent; do not give the benefit of the doubt. Give a one-sentence reason per mark. Then list the concrete problems a villa owner would notice in that reply (an empty list if there are none), and say in one sentence what a better reply would do.`

const GRADES = {
  type: 'object',
  properties: {
    grades: {
      type: 'array', minItems: 10, maxItems: 10,
      items: {
        type: 'object',
        properties: {
          item: { type: 'integer', minimum: 1, maximum: 10, description: '1-10, in file order' },
          correct: { type: 'integer', minimum: 1, maximum: 5 },
          clear: { type: 'integer', minimum: 1, maximum: 5 },
          reason: { type: 'string', description: 'one sentence per mark' },
          problems: { type: 'array', items: { type: 'string' } },
          better: { type: 'string', description: 'what a better reply would do, one sentence' },
        },
        required: ['item', 'correct', 'clear', 'reason', 'problems', 'better'],
      },
    },
  },
  required: ['grades'],
}

const PANEL = [
  { id: 'A', model: undefined, name: 'Claude Opus 5.5' },
  { id: 'B', model: undefined, name: 'Claude Opus 5.5' },
  { id: 'C', model: 'sonnet', name: 'Claude Sonnet 5.5' },
  { id: 'D', model: 'sonnet', name: 'Claude Sonnet 5.5' },
  { id: 'E', model: 'fable', name: 'Claude Fable 5.2' },
]

async function robust(prompt, opts, tries = 3) {
  for (let i = 0; i < tries; i++) {
    const r = await agent(prompt, { ...opts, label: i ? `${opts.label}:retry${i}` : opts.label })
    if (r && Array.isArray(r.grades) && r.grades.length === 10) return r
  }
  return null
}

phase('Grade')
const jobs = SAMPLES.flatMap(s => PANEL.map(g => ({ s, g })))
const results = await parallel(jobs.map(({ s, g }) => () =>
  robust(`${brief(s.file)}\n(You are one of five graders; you work alone and never see the others' marks.)`,
    { label: `${s.key}:grader:${g.id}`, phase: 'Grade', schema: GRADES, ...(g.model ? { model: g.model } : {}) })
    .then(r => ({ sample: s.key, grader: g.id, model: g.name, ...(r ? { grades: r.grades } : { failed: true }) }))))
const out = {}
for (const s of SAMPLES) out[s.key] = { what: s.what, file: s.file, graders: results.filter(r => r && r.sample === s.key) }
log(SAMPLES.map(s => `${s.key}: ${out[s.key].graders.filter(g => !g.failed).length} of 5 graders`).join('; '))
return out
