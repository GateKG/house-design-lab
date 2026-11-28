# Evaluations run by language-model agents

Four checks were done by language-model agents. They are a proxy, not a replacement for people: agents
read pages and text more patiently and more literally than people do, and they share the blind spots of
the models behind them. All of them are Claude models, the family that also drafted most of the code, so
they are independent of the code's rules and of each other's marks, not of the author's model family. Each
is listed as a change from the proposal in the report.

| What | Instead of | Script | Results |
|---|---|---|---|
| Ten replies of the assistant, each marked 1-5 for correctness and clarity by a blind panel of five graders; three panels | the replies graded by me | [`grade_replies_panel_v12.workflow.js`](grade_replies_panel_v12.workflow.js), [`grade_replies_panel_v13.workflow.js`](grade_replies_panel_v13.workflow.js) | `results/assistant_grading.json` |
| The same rubric on the v1.0 replies, three graders, three rounds | the replies graded by me | [`grade_replies.workflow.js`](grade_replies.workflow.js) | `results/assistant_graded.csv` |
| 100 owner messages written and labelled by agents that never saw the assistant's rules or code (the assistant's test set) | descriptions written by people | [`blind_test_set.workflow.js`](blind_test_set.workflow.js) | `results/assistant_blind_set.json`; the `blind` set in `web/src/assistant/cases.json` |
| Five first-time walkthroughs of the site, each followed by a checker that reads the page | five usability sessions with people | [`walkthroughs.workflow.js`](walkthroughs.workflow.js) | `results/usability_walkthroughs.csv` |

The proposal said I would grade the sampled replies myself. Blind AI graders marked them instead, a change
from the proposal. No people were recruited for the usability sessions or to write test messages; both are
still to do.

**How they ran.** Each script is a Claude Code workflow (JavaScript that starts agents and collects their
structured answers). Every agent had its own context and nothing but the prompt in the script.

- **Grading panels (26 November 2026).** Five graders per panel: two Claude Opus 5.5, two Claude Sonnet
  5.5 and one Claude Fable 5.2 agent. Each read only the file of replies and the rubric (the rubric of the
  earlier rounds), never the code, the rules, the other graders' marks or earlier rounds. A reply's mark is
  the median of the five. Agreement is the mean quadratic-weighted kappa over the ten pairs of graders.
  Three panels ran: on the replies of release v1.2 to the ten earlier messages, on the same messages after
  the v1.3 fixes, and on replies to ten unseen messages from the blind set, picked by a rule fixed before
  any reply was made (from each writer, the first message that asks a question and the first plain
  description). The last is the fair measure: those messages were never used to change the assistant.
- **Blind test set (26 November 2026).** After the rules were frozen at commit 83207d8, five writer agents
  (Opus, Sonnet twice, Fable twice), each playing a different user, wrote 20 messages and labelled them with a
  labelling guide and the form's settings; the rules and the code were not in their prompts. A second agent on another
  model labelled every message blind; where the two differed, a third labelled it and two of three had to
  agree. 99 of the 100 labels matched at once, the third agent settled one, and all 100 describe a possible
  villa. The guide, the personas and every label are in the script and the results file. The set is blind to the code, not to its wording: the guide's question phrases ("should I add insulation?", "is it worth…", "which part lets in the most heat", "at the design stage", "the cheapest"), its change examples and places ("paint the roof white", "make it three floors", Khalifa City, Ruwais) and the places in the writers' briefs (Arabian Ranches, The Springs, Mirdif) reappear in 47 messages, and the rules match many of them. On the other 53 word matching scores F1 0.884 (0.910 on all 100); by writer it ranges
  from 0.83 to 0.99 (`results/assistant_word_matching.json`).
- **The earlier graders and the visitors (25 November 2026)** were separate Claude Opus 5.5 agents
  (`claude-opus-5-5`, default settings). The visitors used only the page in their own browser tab of the
  local site (`npm run dev`), at laptop or phone size, and timed themselves with the system clock; a
  separate checker then read the page each visitor left, without touching it, and judged the two answers.

**Running them again** needs Claude Code with workflows and, for the walkthroughs, its built-in browser
and the site running at http://localhost:5173. The replies to grade come from `npm run sample:replies`.
Agents do not answer the same way twice, so a new run gives new messages, marks and times: these are
records of one run, not outputs of a deterministic command.
