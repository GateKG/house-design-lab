export const meta = {
  name: 'grade-replies-panel-v12',
  description: 'Five blind graders on three Claude models mark the ten v1.2 assistant replies and list the problems',
  phases: [{ title: 'Grade', detail: 'five graders, same rubric, each alone, read-only' }],
}

const FILE = 'C:\\Users\\DELL\\house-design-lab\\results\\assistant_reply_sample.json'

const BRIEF = `You are grading the replies of a website's assistant. Read ONLY this one file: ${FILE} (ten items: the owner's message, what the assistant understood, and the reply). Do not open, search or read any other file or folder, and do not edit anything.

What the assistant is for: a villa owner types a description of their villa or a question. The assistant turns the words into form settings and a question type; the website then computes everything with a heat model and writes the reply itself. Each message was sent to a fresh page whose form starts with a default villa: Abu Dhabi, 500 m2, two floors, box plan, front facing west, 40% glass on the front, single clear glass, no insulation, dark walls and roof, no shading, leaky. "Heat a year" is the heat the air conditioner removes in a year. Bills are in UAE dirhams (AED) with each emirate's own tariff.

Grade each reply on two 1-5 scales:
- correct: 5 = it took every setting the message states and nothing else, and it answers the question the owner asked (or, for a plain description, reports the effect of the update); 4 = one small slip; 3 = partly right: it misses or adds a setting, or answers a nearby question instead of the one asked; 2 = mostly wrong; 1 = wrong or does not answer.
- clear: 5 = an owner understands it at once; 4 = clear with a small wording issue; 3 = understandable with effort, or a confusing number or term; 2 = hard to follow; 1 = confusing or misleading.
Judge only what is in the file. Be strict and consistent; do not give the benefit of the doubt. Give a one-sentence reason per mark. Then list the concrete problems a villa owner would notice in that reply (an empty list if there are none), and say in one sentence what a better reply would do.`

const GRADES = {
  type: 'object',
  properties: {
    grades: {
      type: 'array',
      minItems: 10,
      maxItems: 10,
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
const results = await parallel(PANEL.map(g => () =>
  robust(`${BRIEF}\n(You are one of five graders; you work alone and never see the others' marks.)`,
    { label: `grader:${g.id}`, phase: 'Grade', schema: GRADES, ...(g.model ? { model: g.model } : {}) })
    .then(r => (r ? { grader: g.id, model: g.name, grades: r.grades } : { grader: g.id, model: g.name, failed: true }))))
const done = results.filter(r => r && !r.failed)
log(`${done.length} of ${PANEL.length} graders returned marks`)
return { round: 'v1.2 replies (results/assistant_reply_sample.json as committed)', graders: results }
