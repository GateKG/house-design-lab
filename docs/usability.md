# Usability and graded replies

The proposal's fourth success criterion: **in five sessions, at least four people find their villa's
biggest heat source and its best free change within five minutes.** It also promises a sample of the
assistant's replies graded by hand (part of criterion 3). This page says what was run and how. **Neither
was done by people:** both were stood in for by language-model agents (Claude Opus 5.5 through Claude Code;
prompts and settings in [`agent_evaluations/`](agent_evaluations/)), a change from the proposal. Criterion 4
is therefore not met yet.

## AI-agent findability checks (run)

Sessions with people have not been run. In their place, five AI-agent first-time walkthroughs were run on
the live site (the local build, `npm run dev`), one at a time:

- Each "visitor" was a separate language-model agent with no knowledge of the site or its code, given a
  persona and a villa to describe in its own way (regions: Al Ain, Dubai, Abu Dhabi, Al Dhafra, Sharjah; two
  at phone size), and the script in `agent_evaluations/walkthroughs.workflow.js`. It could only use the
  page: read it, click, type and scroll.
- Times come from the clock (`date +%s`) at page load and when each answer was known.
- A separate checker then read the page each visitor left, without touching it, and compared the answers
  with the "Where the heat comes in" card and the top of "Free at the design stage".

| Visitor | Device | Used | Heat source found (s) | Right | Best free change found (s) | Right |
|---|---|---|---:|---|---:|---|
| P1 | laptop | assistant | 98 | yes | 113 | yes |
| P2 | phone | assistant | 60 | yes | 78 | yes |
| P3 | laptop | assistant | 49 | yes | 49 | yes |
| P4 | phone | both | 62 | yes | 69 | yes |
| P5 | laptop | assistant | 126 | yes | 146 | yes |

All five found both answers, right, within 2.5 minutes (median 78 seconds for both; with five trials the
95% Wilson interval is 57-100%). The form held the villa they meant to describe in four of five cases: for
P2, "insulated walls" also set roof insulation, which P2 never mentioned (the checker, reading the page
alone, counted five; P2's own notes in the CSV say so).
Full records: `results/usability_walkthroughs.csv`. These are a proxy: agents read pages more patiently and
literally than people, so they show the answers are findable, not that people understand them.

What the visitors reported, and what was done:

- Four of five noticed that the assistant confirmed only the settings it changed, not those the form
  already had (two floors, single glazing), so they opened the form to check. The reply now also says
  "Already set as you said: ...".
- One noticed that "insulated walls" also set roof insulation. This is a limit of word matching; the
  rules were not changed, so the assistant's measured scores stay valid.
- One saw the page scroll sideways at the browser pane's first width. It was not reproduced: at 375,
  470, 560, 700, 760, 820 and 1,000 px the page is never wider than the window.

## Sessions with people (protocol, not yet run)

Five people who might plan or own a villa, without building-energy training. About 15 minutes each:

1. Open the website on a laptop or phone, on the default villa ("Start again").
2. Read the script below; do not help with the site after that. Answer only "what does this word mean?".
3. Start a timer at the start of the task; note when they name each answer out loud.

> "This website estimates how much heat gets into a villa in the UAE and what would cut it. Please
> describe a villa you know: your own, your family's, or one you would like to build. You can use the form
> or type a description in your own words. Then tell me two things: which part of the villa lets in the
> most heat, and the best change that costs nothing at the design stage. Think aloud as you go. There are
> no wrong answers; I am testing the website, not you."

Record one row per person in `results/usability_sessions.csv` (`person`, `device`, `owns_villa`, `used`,
`source_seconds`, `source_right`, `free_change_seconds`, `free_change_right`, `comment`). A session
succeeds when both answers are right and each took under five minutes; the criterion is met with four or
more successes out of five.

## Graded replies (run)

Ten replies from the model shipped at the time (release v1.0), chosen in advance: the four hand-written
questions, the on-page "why" question and the first five hand-written descriptions (the 20 hand-written
messages, named `heldout` in `web/src/assistant/cases.json`), each sent to a fresh page
(`npm run sample:replies` writes `results/assistant_reply_sample.json`). Three AI graders (separate Claude
Opus 5.5 agents with the written rubric in `agent_evaluations/grade_replies.workflow.js`) marked each reply on
its own, from 1 to 5, instead of me as the proposal planned:

- **correct**: took every setting the message states and nothing else, and answers the question asked;
- **clear**: an owner understands it at once.

The recorded mark is the median of the three (`results/assistant_graded.csv`, with each grader's marks).
Three rounds were run: on the replies as they first were, after clearer wording (the villa a change is
measured from is named, plain words for the glass and the air), and after the replies began confirming
settings the form already had. The averages of the recorded marks held at 4.1 for correctness and 3.6-3.7 for clarity. On the
replies as shipped (the third round): **correct 4.1, clear 3.6**, with 7 of 10 replies at 4 or 5 on each.

The three low scores: two questions word matching misreads ("Should I invest in better insulation?" sets
insulation instead of answering, and "What would give me the biggest reduction in heat?" gets a summary),
and "What is the cheapest thing I can do to cool it down?", which is read as intended but answered with
free changes that only suit the design stage. They come from the 20 hand-written messages; the rules were
not changed for them after grading, so the measured scores stand.
