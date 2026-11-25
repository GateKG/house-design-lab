# Evaluations run by language-model agents

Two of the proposal's human checks were stood in for by language-model agents, because no people could be
recruited in time. They are a proxy, not a replacement: agents read pages and text more patiently and more
literally than people do, and they share the blind spots of the model behind them. Both are listed as
changes from the proposal in the report.

| What | Instead of | Script | Results |
|---|---|---|---|
| Ten assistant replies, each marked 1-5 for correctness and clarity by three graders | the replies graded by me | [`grade_replies.workflow.js`](grade_replies.workflow.js) | `results/assistant_graded.csv` |
| Five first-time walkthroughs of the site, each followed by a checker that reads the page | five usability sessions with people | [`walkthroughs.workflow.js`](walkthroughs.workflow.js) | `results/usability_walkthroughs.csv` |

**How they ran.** Each script is a Claude Code workflow (JavaScript that starts agents and collects their
structured answers). Every grader, visitor and checker was a separate Claude Opus 5.5 agent
(`claude-opus-5-5`, the model's default settings) with its own context and nothing but the prompt in the
script: graders never saw each other's marks, visitors never saw the code. They ran on 25 November 2026.

- **Graders.** The prompt, the rubric and the output format are in the script. The replies come from
  `npm run sample:replies` (`results/assistant_reply_sample.json`). The recorded mark is the median of the
  three graders. Three rounds were run, between wording changes to the replies (see `docs/usability.md`);
  the CSV holds the third round and the first two for comparison.
- **Visitors.** The five personas, their villas and the instructions are in the script. Each visitor used
  only the page in its own browser tab of the local site (`npm run dev`), at laptop or phone size, and
  timed itself with the system clock. A separate checker then read the page the visitor left, without
  touching it, and judged the two answers.

**Running them again** needs Claude Code with workflows and, for the walkthroughs, its built-in browser
and the site running at http://localhost:5173. Agents do not answer the same way twice, so a new run gives
new marks and times: these numbers are records of one run, not outputs of a deterministic command.
