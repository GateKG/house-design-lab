# House Design Lab website

A static React + TypeScript site. It runs the UAE heat model in the browser (onnxruntime-web), so
nothing a visitor enters leaves the page. The main README covers the whole project.

## Commands (run in `web/`)

| Command | What it does |
| --- | --- |
| `npm ci` | Install the exact versions in `package-lock.json` (Node 22 or newer) |
| `npm run sync-model` | Copy the trained model from `../models/uae_heat` into `public/model/`, each ONNX file gzip-compressed as `.onnx.gz` (also runs before `dev` and `build`) |
| `npm run dev` | Local site at http://localhost:5173 |
| `npm test` | Unit, contract and integration tests (Vitest) |
| `npm run typecheck` / `npm run lint` / `npm run format:check` | TypeScript, oxlint and Prettier checks (`npm run format` formats) |
| `npm run build` | Production build in `dist/` |
| `npm run eval:assistant` | Score word matching on the 451 labelled messages and write the record that `npm test` compares with (`../results/assistant_word_matching.json`) |
| `npm run sample:replies` | Ten replies to the earlier messages and ten to unseen messages from the blind set, from the shipped model, for grading (`../results/assistant_reply_sample.json`, `../results/assistant_reply_sample_unseen.json`) |
| `npm run measure:speed` | Time the ranking of the default villa with the real model in Node and measure the first visit's download (`../results/web_speed.json`) |
| `npm run qa:site` | After `npm run build`: a ten-minute test drive of the built site on laptop and phone screens (every option, random combinations, every change tried and undone, typed messages) |
| `npm run measure:speed:browser` | With `npm run dev` running: time the same ranking in headless Chrome or Edge (`../results/web_speed_browser.json`) |

Set `HDL_MODEL_DIR` (a path relative to the repository root) to use another model folder.

## Layout

- `src/domain/`: the villa design, plan geometry and model inputs (ports of the Python code in
  `src/hdl/`), the ONNX model runner, change ranking and electricity bills.
- `src/assistant/`: "Ask in your own words". A parser turns the owner's message into settings and a
  question type (`intent.ts`): word matching (`rules.ts`) and, for messages it cannot read, the
  optional in-browser LLM (`llm.ts`, Qwen3 through WebLLM). The app checks every request against the
  design schema and writes the answer itself from the model's numbers (`reply.ts`).
- `src/ui/`: the page's components.
- `src/test/`: tests. `parity.test.ts` and `model.test.ts` check that the browser computes exactly what
  Python computes, using fixtures from `uv run hdl web-fixtures` and the model's `golden_cases.json`.
  `budget.test.ts` keeps the first visit's download (6.3 MB of model, 14.8 MB of onnxruntime WebAssembly)
  and the ranking's speed within budget.

`npm run eval:assistant` scores word matching on the 300 generated messages (`src/assistant/generate.ts`)
and the labelled ones in `src/assistant/cases.json`. To score the in-browser LLM as well, run
`npm run dev`, open the site with `#assistant-eval` at the end of the address and press its button;
the scores are saved to `../results/assistant_llm.json`.
