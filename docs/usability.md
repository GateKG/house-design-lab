# Usability and graded replies

The proposal's fourth success criterion: **in five sessions, at least four people find their villa's
biggest heat source and its best free change within five minutes.** It also promises a sample of the
assistant's replies graded by hand (part of criterion 3). This page says what was run and how. I graded ten
replies myself on 6 Dec 2026 (correct 4.8, clear 4.3; `results/assistant_grading_by_me.json`); before that, blind
panels of AI graders (Claude Opus, Sonnet and Fable models) had graded them, and AI-agent walkthroughs stood in for the sessions (prompts and settings in [`agent_evaluations/`](agent_evaluations/));
both are changes from the proposal. On 6 Dec 2026 five friends of mine then used the live site on their own:
all five found both answers within five minutes, so criterion 4 is met (below).

## Sessions with people (run)

Five friends of mine, none of them building-energy people, opened the live site on their own devices,
described a villa and sent me back the biggest heat source, the best free change, how long it took and one
comment. This differs from the protocol further down: I did not watch, they timed themselves, and they gave one
time for both answers. Each answer was copied from the site's own cards ("Where the heat comes in" and the top
of "Free at the design stage"), so each is right for the villa they entered.

| Person | Site | Heat source | Best free change | Minutes for both | Found both |
|---|---|---|---|---:|---|
| 1 | v1.10 or earlier | Outside air | 10 points less glass on the front | under 4 | yes |
| 2 | v1.10.1 or later | Windows (45%) | A compact box shape | 3 | yes |
| 3 | v1.10.1 or later | Windows (37%) | A compact box shape | 5 | yes |
| 4 | v1.10.1 or later | Windows (33%) | Smaller windows on both sides | 3 | yes |
| 5 | v1.10.1 or later | Windows (53%) | A compact box shape | 4 | yes |

All five found both within five minutes (person 3 at five exactly). Full records:
`results/usability_sessions.csv`.

What they said (paraphrased), and what was done:

- Person 1: explain the technical terms (COP, Estidama, Al Sa'fat); turn the compass, not the house. Done in
  v1.10.1–v1.10.2: plain help lines and change names, and a needle that shows north on a front-up villa.
- Person 2: very intuitive.
- Person 3: the assistant worked well but needed specific phrasing (the word-matching limit of criterion 3).
- Person 4: easy to set up; liked seeing free and paid changes apart.
- Person 5: could not describe an upside-down U or T, as a letter shape's front is one fixed side. Not fixed.

## AI-agent findability checks (run before the sessions)

Before the sessions with people, five AI-agent first-time walkthroughs were run on
the local site (`npm run dev`), one at a time:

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

All five found both answers, right, within 2.5 minutes (median 78 seconds for both). The form held the villa they meant to describe in four of five cases: for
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

## Sessions with people (the protocol as planned)

Five people who might plan or own a villa, without building-energy training. About 15 minutes each:

1. Open the website on a laptop or phone, on the default villa ("Start again").
2. Read the script below; do not help with the site after that. Answer only "what does this word mean?".
3. Start a timer at the start of the task; note when they name each answer out loud.

> "This website estimates how much heat gets into a villa in the UAE and what would cut it. Please
> describe a villa you know: your own, your family's, or one you would like to build. You can use the form
> or type a description in your own words. Then tell me two things: which part of the villa lets in the
> most heat, and the best change that costs nothing at the design stage. Think aloud as you go. There are
> no wrong answers; I am testing the website, not you."

The plan was one row per person with seconds for each answer; the sessions as run fill the columns
they could (above). A session
succeeds when both answers are right and each took under five minutes; the criterion is met with four or
more successes out of five.

## Graded replies (run)

The proposal said I would grade a sample of replies by hand; I did so on 6 Dec 2026, for the v1.8 replies to the ten
unseen messages below: correct 4.8, clear 4.3, 9 of 10 at 4 or 5 on both. Before that, blind panels of AI graders marked them, with the written rubric in [`agent_evaluations/`](agent_evaluations/), a change from the proposal. Each reply gets two marks from 1 to 5:

- **correct**: took every setting the message states and nothing else, and answers the question asked;
- **clear**: an owner understands it at once.

A reply's mark is the median of its graders; the table gives the mean over the ten replies.

| Round | Replies | Graders | Correct | Clear | 4 or 5 on both | Agreement (kappa): correct, clear |
|---|---|---|---|---|---|---|
| 1-3 (25 Nov) | ten replies of release v1.0: the four questions and the first five descriptions among the 20 the coding assistant wrote, and "Why is my villa so hot?" | three Claude Opus | 4.1 | 3.6 | 7 of 10 | 0.96, 0.73 (round 3) |
| 4 (26 Nov) | the same ten messages, release v1.2 | five, blind: two Opus, two Sonnet, one Fable | 4.2 | 3.5 | 6 of 10 | 0.91, 0.48 |
| 5 (26 Nov) | the same ten messages after the v1.3 fixes | five, blind | 4.4 | 3.8 | 7 of 10 | 0.58, 0.13 |
| 6 (26 Nov) | ten unseen messages from the blind set, release v1.3 | five, blind | **4.4** | **3.8** | 7 of 10 | 0.78, 0.45 |

Round 6 is the fair measure: its messages come from the blind set (written by agents that never saw the
rules), picked by a rule fixed before any reply was made, and were never used to change the assistant.
Rounds 4 and 5 use the ten messages the fixes were made for, so their rise shows that the fixes worked, not
how the assistant does on new wording. Agreement is the mean quadratic-weighted kappa over every pair of
graders (round 3's from the three graders' marks in `results/assistant_graded.csv`). The graders agreed
closely on correctness and less on clarity, where kappa fell to 0.13 in round 5 (its clarity marks bunched
between 3 and 5, 58% of them 4, which leaves kappa little spread to work with); in every round 94-100% of
all pairs of marks were within one point of each other. Clarity
marks are therefore the weaker evidence. Every grader's marks and notes are in
`results/assistant_grading.json`; rounds 1-3 are in `results/assistant_graded.csv`.

What round 4 found, and what changed in v1.3:

- "Should I invest in better insulation?" set insulation on the villa and ranked glass upgrades on the
  changed villa. A question that asks whether to make a change is now answered without changing the villa:
  the best option for each setting named, priced against the villa as it is, where it ranks, and the change
  that cuts the most.
- "What would give me the biggest reduction in heat?" was read as a summary; "reduction" and "cut the most
  heat" now ask what to change.
- "What is the cheapest thing I can do to cool it down?" got design-stage changes that a built villa cannot
  make. Free changes are now marked as design-stage, followed by the best upgrades for a built villa; a turn
  says where the front ends up, and a cut in glass what it leaves.
- Descriptions compared the villa with the page's starting villa, which the owner never described. Replies
  now give the villa's own heat and bill (with the tariff), and a difference only for the same villa.
- "kWh" was read as electricity; replies now say the heat is for the air conditioner to remove.

What rounds 5 and 6 found, left for a later release (changing the replies now would make round 6's messages
development data too):

- Villas in Ajman and Umm Al Quwain are billed at SEWA's tariff, because the weather region groups them with
  Sharjah; their supplier is Etihad Water and Electricity, whose tariff is lower. Naming the tariff in the
  reply made this visible.
- When the owner gives only a region or asks a question, the reply describes the form's starting villa (front
  facing west, single glass, no insulation, leaky) without saying which settings are still assumptions.
- The tool does not price upgrades, so "the cheapest thing" cannot be answered for a built villa, and the top
  three changes can all be glass types, alternatives whose savings do not add up, which the reply does not say.
- A neighbourhood the rules do not know (The Springs) left a Dubai villa in Abu Dhabi, with the wrong tariff.
