export const meta = {
  name: 'grade-assistant-replies',
  description: 'Three independent graders mark ten assistant replies for correctness and clarity',
  phases: [{ title: 'Grade', detail: 'three graders, same rubric, no other opinions' }],
}

const BRIEF = `You are grading the replies of a website's assistant. Read C:\\Users\\DELL\\house-design-lab\\results\\assistant_reply_sample.json (ten items: the owner's message, what the assistant understood, and the reply). Read-only: do not edit any file.

What the assistant is for: a villa owner types a description of their villa or a question. The assistant turns the words into form settings and a question type; the website then computes everything with a heat model and writes the reply itself. Each message was sent to a fresh page whose form starts with a default villa: Abu Dhabi, 500 m2, two floors, box plan, front facing west, 40% glass on the front, single clear glass, no insulation, dark walls and roof, no shading, leaky. "Heat a year" is the heat the air conditioner removes in a year. Bills are in UAE dirhams (AED) with each emirate's own tariff.

Grade each reply on two 1-5 scales:
- correct: 5 = it took every setting the message states and nothing else, and it answers the question the owner asked (or, for a plain description, reports the effect of the update); 4 = one small slip; 3 = partly right: it misses or adds a setting, or answers a nearby question instead of the one asked; 2 = mostly wrong; 1 = wrong or does not answer.
- clear: 5 = an owner understands it at once; 4 = clear with a small wording issue; 3 = understandable with effort, or a confusing number or term; 2 = hard to follow; 1 = confusing or misleading.
Judge only what is in the file. Be strict and consistent; do not give the benefit of the doubt. Give a one-sentence reason per mark.`

const GRADES = {
  type: 'object',
  properties: {
    grades: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          item: { type: 'integer', description: '1-10, in file order' },
          correct: { type: 'integer', minimum: 1, maximum: 5 },
          clear: { type: 'integer', minimum: 1, maximum: 5 },
          reason: { type: 'string' },
        },
        required: ['item', 'correct', 'clear', 'reason'],
      },
    },
  },
  required: ['grades'],
}

phase('Grade')
const graders = await parallel([1, 2, 3].map(k => () =>
  agent(`${BRIEF}\n(You are grader ${k} of three; you work alone.)`, { label: `grader:${k}`, phase: 'Grade', schema: GRADES })))
return graders.filter(Boolean)
