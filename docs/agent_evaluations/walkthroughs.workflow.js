export const meta = {
  name: 'usability-walkthroughs',
  description: 'Five first-time visitor walkthroughs of the live site, each checked against the page',
  phases: [{ title: 'Walkthrough', detail: 'one visitor at a time in its own browser tab' }, { title: 'Check', detail: 'read the page each visitor left' }],
}

const SITE = 'http://localhost:5173'
const TOOLS = 'select:mcp__Claude_Browser__tabs_create,mcp__Claude_Browser__navigate,mcp__Claude_Browser__computer,mcp__Claude_Browser__find,mcp__Claude_Browser__read_page,mcp__Claude_Browser__get_page_text,mcp__Claude_Browser__form_input,mcp__Claude_Browser__resize_window,mcp__Claude_Browser__tabs_close,mcp__Claude_Browser__tabs_context'

const PEOPLE = [
  { id: 'P1', device: 'laptop', persona: 'a retired teacher with no technical background', villa: "your parents' villa in Al Ain: two floors, L-shaped, about 450 square metres, the front faces south, plain single-glazed windows, no insulation, built in the 1990s" },
  { id: 'P2', device: 'phone', persona: 'a young professional who owns a villa', villa: 'your own villa in Arabian Ranches, Dubai: two floors, about 380 square metres, the front faces west, double-glazed windows, insulated walls, light-coloured walls' },
  { id: 'P3', device: 'laptop', persona: 'someone planning to build a family home', villa: 'the villa you want to build in Khalifa City, Abu Dhabi: three floors with a room on the roof, about 900 square metres, a courtyard plan, the front faces north, lots of glass on the front' },
  { id: 'P4', device: 'phone', persona: 'a man helping his brother', villa: "your brother's villa in Ruwais (Al Dhafra region): one floor, about 300 square metres, a compact box plan, the front faces east, tinted single glass, quite draughty" },
  { id: 'P5', device: 'laptop', persona: 'a mother of four who owns a villa', villa: 'your family villa in Sharjah: two floors, U-shaped, about 600 square metres, the front faces north-west, single glazing, no shading over the windows' },
]

const WALK = {
  type: 'object',
  properties: {
    browser_ok: { type: 'boolean', description: 'false if the browser tools could not be loaded or used' },
    tab_id: { type: 'string' },
    used: { type: 'string', enum: ['form', 'assistant', 'both'] },
    source_answer: { type: 'string', description: 'the part of the villa you found lets in the most heat' },
    free_change_answer: { type: 'string', description: 'the best change you found that costs nothing at the design stage' },
    t_start: { type: 'integer' }, t_source: { type: 'integer' }, t_free: { type: 'integer' },
    actions: { type: 'integer', description: 'browser actions you took (clicks, typing, scrolls, page reads)' },
    comment: { type: 'string', description: 'one line: what was easy or hard, as this visitor' },
  },
  required: ['browser_ok', 'tab_id', 'used', 'source_answer', 'free_change_answer', 't_start', 't_source', 't_free', 'actions', 'comment'],
}
const CHECK = {
  type: 'object',
  properties: {
    page_source: { type: 'string', description: 'the largest share in the page section "Where the heat comes in"' },
    page_free: { type: 'string', description: 'the best free change the page lists (the top free change)' },
    page_villa: { type: 'string', description: 'the villa now on the form: region, floors, area, plan, front direction, glass' },
    source_right: { type: 'boolean' },
    free_change_right: { type: 'boolean' },
    villa_matches_description: { type: 'boolean', description: 'does the form hold the villa the visitor was asked to describe (region, floors, area within 10%, plan, facing)?' },
    note: { type: 'string' },
  },
  required: ['page_source', 'page_free', 'page_villa', 'source_right', 'free_change_right', 'villa_matches_description', 'note'],
}

const results = []
for (const p of PEOPLE) {
  phase('Walkthrough')
  const walk = await agent(
    `You are ${p.persona}, visiting a website for the first time on a ${p.device}. You have never seen it and know nothing about how it is built.
First load the browser tools with ToolSearch, query "${TOOLS}" (max_results 10). Then open your own new tab with mcp__Claude_Browser__tabs_create and use only that tab (pass its tabId on every call). ${p.device === 'phone' ? 'Make it phone-sized with mcp__Claude_Browser__resize_window {preset: "mobile", tabId} before you start, and set it back with {preset: "desktop"} when you finish.' : ''}
Go to ${SITE}. As soon as the page has loaded, run the Bash command: date +%s and keep the number as t_start.
Your task, as this visitor: describe ${p.villa}. You may use the form or type a description in your own words to the page's assistant, whichever you would naturally use. Then find two things: (1) which part of the villa lets in the most heat, and (2) the best change that costs nothing at the design stage. When you know answer 1, run date +%s again (t_source); when you know answer 2, run it again (t_free).
Rules: use the website only as a visitor would: read the page (screenshot, read_page, get_page_text, find), click, type, scroll. Do not run JavaScript in the page, do not open the repository or any source file, do not use any other tab. Count every browser action you take. If the browser tools are unavailable, return browser_ok=false with empty answers and zeros. Leave your tab open at the end (someone will check it) and report your tab id.`,
    { label: `walk:${p.id}`, phase: 'Walkthrough', schema: WALK })
  if (!walk || !walk.browser_ok) {
    log(`${p.id}: the browser could not be used; stopping the walkthroughs`)
    results.push({ person: p.id, device: p.device, walk, check: null })
    break
  }
  phase('Check')
  const check = await agent(
    `Load the browser tools with ToolSearch, query "${TOOLS}" (max_results 10). Read the browser tab ${walk.tab_id} (pass tabId "${walk.tab_id}" on every call) without clicking or changing anything: use get_page_text and read_page. Report what the page shows now: the largest share in "Where the heat comes in", the best free change it lists (the top change that costs nothing at the design stage), and the villa on the form. Then compare with a visitor's answers: biggest heat source "${walk.source_answer}", best free change "${walk.free_change_answer}". A match means the same element or the same change (wording may differ). Also say whether the form holds this villa: ${p.villa} (region, floors, area within 10%, plan shape, facing). Finally close the tab with mcp__Claude_Browser__tabs_close.`,
    { label: `check:${p.id}`, phase: 'Check', schema: CHECK })
  results.push({ person: p.id, device: p.device, walk, check })
}
return results
