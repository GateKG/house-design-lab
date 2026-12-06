# House Design Lab

See where the heat gets into a UAE villa, and which single design change keeps the most of it out.

**Live:** https://house-design-lab.vercel.app

A villa owner or architect describes a villa with a few choices (where it is, size, floors, plan
shape, which way it faces, glass on each side, insulation, colours, shading, air-tightness), on a form
or in their own words. A surrogate model of the EnergyPlus building simulator, trained on simulations of
UAE villas made for this project, estimates the heat the air conditioner must remove each year, split by
element (windows, walls, roof, ground, outside air, people and appliances). It then ranks every single
change by how much heat it keeps out, marks it free (on the drawings) or paid (an upgrade), and turns it
into dirhams with the published tariff of the region's utility (Ajman and Umm Al Quwain share the Sharjah region, so they are billed at Sharjah's SEWA tariff, above their own supplier's). Everything runs in the visitor's browser.

![The website: a villa's yearly heat, bill and AC size, and where the heat comes in](docs/images/site.png)

## Team

| Member | Contribution |
|---|---|
| Ghaith Al Mehairbi | Sole member: problem definition, simulation design, data pipeline, models, evaluation, website, assistant, API, documentation and report |

## Results at a glance

The proposal's success criteria, measured on simulations the models never saw. CV(RMSE) is the
root-mean-square error divided by the mean (ASHRAE Guideline 14 accepts 15% for a model calibrated on monthly data);
bias (NMBE) is the summed error over the summed truth; brackets give 95% bootstrap intervals over villas (or messages).

| Criterion | Target | Result | Met? |
|---|---|---|---|
| 1. Yearly heat of unseen UAE villas, CV(RMSE) | ≤ 10% | **0.99%** (0.91–1.06%) on 925 test villas; worst villa 4.1% | yes |
| 1. Villas of a plan shape left out of training | reported | 0.92–1.42% for courtyard, H, T and Z villas (a) | yes |
| 2. Best change in the model's top three | ≥ 95% of villas | **100%** (top one 96.2%; a fixed rule of thumb 73.3%) | yes |
| 3. Assistant fills the form from descriptions (F1) | ≥ 0.90 | **0.915** (0.886–0.941) on 100 blind messages; **0.893** on the 53 that reuse none of the guide's phrases, examples or places (b) | partly |
| 3. No number in a reply differs from the model's | never | holds by construction; tests check every number of sampled replies (c) | yes |
| 3. A sample of the assistant's replies graded | graded by me | correct **4.8**, clear **4.3** out of 5 on ten unseen replies, graded by me (d) | yes |
| 4. Biggest heat source and best free change found within 5 minutes | 4 of 5 people | **5 of 5** friends found both, in 3 to 5 minutes, timing themselves at home (e) | yes |

(a) Courtyard 1.04%, H 1.42% (15 villas, 0.72–1.99%), T 0.92%, Z 1.34%. Scored with all of each villa's changes (the
compact-box rebuild included), the best change is in the top three for every shape and first for 87–94%.

(b) The 100 blind messages were written and labelled after the rules were frozen by five AI agents whose prompts held
a labelling guide, not the rules or the code; a second agent confirmed each label. These are v1.8 scores: word matching
was extended after the blind test to everyday topic questions, the AC size and small talk, so they are no longer a
fully blind result (at the freeze: 0.910, 0.881–0.938, and 0.884). The stricter score
leaves out every message that reuses one of the guide's phrases, examples or places, or a place from the writers'
briefs. By writer 0.83 to 0.99, three of the five below 0.90. With the interval reaching below 0.90, the target is met
on the measured score but not with full confidence. Development data: 0.975 on 300 messages generated from templates
that reuse some of the rules' wording, 0.987 on 20 messages the coding assistant wrote with the rules. The in-browser
AI model alone scores 0.38 on the generated messages; it was not scored on the blind set, because its 1 GB download
from Hugging Face runs at about 40 KB/s on this connection.

(c) The app writes every reply from the model's numbers; the tests check that every number in the sampled replies is one the app computed, so they fail on an invented or changed number (not on two computed numbers swapped).

(d) The v1.8 replies to ten unseen messages from the blind set, graded by me on 6 Dec 2026; 9 of 10 at 4 or 5 on both
(`results/assistant_grading_by_me.json`). Blind panels of AI graders (Claude Opus, Sonnet and Fable) had marked the v1.3
replies to the same ten 4.4 and 3.8, and the ten earlier messages 4.4 and 3.8 after the v1.3 fixes, 4.2 and 3.5 before (`results/assistant_grading.json`, `docs/usability.md`).

(e) `results/usability_sessions.csv`: five friends of mine used the live site on their own and sent their answers, times and a comment; the first one's comments led to plain help lines and a compass that turns. Not observed sessions as planned, so the times are their own. Before them, 5 of 5 AI-agent walkthroughs found both within 2.5 minutes (`results/usability_walkthroughs.csv`; both in `docs/usability.md`).

Also on the test villas: the largest heat source is named correctly for 97.8% of villas; among
the free changes alone the best one is ranked first for 86.7% and in the top three for
99.0% (the first pick is wrong for 123 villas, 13.3%; those lose a median 0.39 and at most 2.3 points of
the villa's heat, 1.35 at the 95th percentile); and the AC size (design-day peak load, CV(RMSE) 1.6%) is within half a ton
for 99.7% of villas. Two simple baselines fitted on the same training villas show what the model
adds: each region's average heat per m² reaches 25.2% and a linear model on the same inputs
4.0% (best change in its top three: 95%): the physics inputs carry most of the signal, and LightGBM cuts
the error four-fold and ranks the best change first for 96% of villas against 80%. The model learns the simulator, so these
numbers say how faithfully it reproduces EnergyPlus, not metered bills.

Why the model is trained on UAE simulations made for this project: models trained on borrowed
simulations are accurate at home but disagree with this project's UAE simulations, under-predicting by 59% (yearly heat) and 54% (yearly site energy) (925 test villas, 14,952 runs):

| Model | At home: yearly heat CV(RMSE) | On UAE villas: CV(RMSE), bias | Best change in its top three (rule of thumb) |
|---|---|---|---|
| US (NREL ResStock, hot US climates), "Phoenix test" | 8.07 ± 0.17% (5 splits) | 68.5%, −58.5% | 70% (73%) |
| Egyptian (Elbeltagi et al. 2024, 12,000 runs, Cairo), "Cairo test" | 8.9% (yearly site energy) | 62.3%, −54.4% (yearly site energy) | 38% (73%) |
| This project's model (UAE simulations) | 1.31% (validation villas) | 0.99%, +0.36% | 100% (73.3%) |

Across the 925 test villas (simulations only, `uv run hdl findings`): windows are the largest heat source
in 69% of villas; the best single change cuts the yearly heat by a median 18%, the best free change by
4.4%. Every model and transfer number comes from a command below, written to `results/` with the code
version that produced it; the graded replies and the walkthroughs are records of one run of AI agents,
not outputs of a deterministic command.

## Use of AI tools

I used an AI coding assistant, Claude Code (Anthropic's Claude Opus models), throughout. To my
specifications it drafted most of the code, the tests and the first versions of the documents, and it ran
the simulations and experiments I asked for. I set the scope, the data, the success criteria and the main
design choices (simulating UAE villas instead of borrowing data, the 80/20 split by runs, covering every
region, keeping the language model to settings only), and I checked its output the way I check my own:
the tests and CI on every push, the golden cases that Python, the browser and the API must all reproduce,
the release check, and results files that every reported number comes from. It made mistakes
that these checks and reviews caught. AI review agents caught two: a cooling design day it derived for
Al Dhafra was 1-2 °C too mild (most of that weather file is reanalysis fill), so Al Dhafra villas are sized
on Abu Dhabi's published day; and the US transfer test gave the US model a 24 °C thermostat and 6 people
per 400 m² while every UAE run used 22 °C and 9 per 365 m² (fixed, and the transfer results re-run). A
third turned up while the reply sample was being built: a reply after a move to another region priced
the bill with the old region's tariff (fixed, with a test).

The limit of this: the same model family wrote the code and the tests and also acted as the reviewers, the graders of the
sampled replies, the writers of the blind test messages and the first-time visitors of the walkthroughs (the prompts of the last three are in
[`docs/agent_evaluations/`](docs/agent_evaluations/)), so those reviews are not independent of the author.
The checks that rest on no model's judgement are the deterministic ones above. The five usability sessions were run with people (friends of mine, timing themselves). After the reviews, I decided what to change.

## How it works

```mermaid
flowchart LR
  S[schema/design.schema.json<br/>schema/changes.json] --> P[Sampler: representative UAE villas<br/>src/hdl/sim/population.py]
  P --> E[EnergyPlus 26.2 runs<br/>train 59,982 / test 14,952]
  E --> T[Tune and train: LightGBM per element<br/>configs/uae_model.json, MLflow]
  T --> R[Release check + fingerprints<br/>models/uae_heat ONNX, golden cases]
  R --> X[Test scores from the shipped files<br/>hdl score-uae-model, quality gate in CI]
  R --> W[Website: onnxruntime-web<br/>web/]
  R --> A[JSON API: onnxruntime<br/>src/hdl/serve.py, Dockerfile]
  S -.-> W
  S -.-> A
  S -.-> L
  W --> L[Assistant: owner's words to settings<br/>word matching, then WebLLM Qwen3]
  L -->|checked against the schema| W
```

One schema describes a villa for every part: the sampler and simulator, the models' inputs (including
the plan geometry in its `x-geometry` block), the website form, the API's request checks and the
assistant's output shape. The website recomputes the plan geometry and model inputs in TypeScript, and
tests check that it matches Python to 1e-9, that its ONNX predictions match Python's golden cases, and
that it ranks every change exactly as the API does. The simulator's front is the plan's west side; for a
L, T, U, H or Z the owner's front is the north side (the shape's top as drawn on its button, so each reads as its letter), so the
website and the API turn the plan a quarter turn and rename the four glass sides before pricing it (decision 11).

## Project structure

```
house-design-lab/
├─ schema/                 design.schema.json (the villa description, shared by every part) and changes.json
├─ configs/                uae_model.json: the UAE model's training settings (chosen by tuning)
├─ src/hdl/                Python package (the `hdl` command)
│  ├─ design.py            schema loading, validation, single changes ("variants")
│  ├─ sim/                 villa geometry, EnergyPlus model builder and runner, UAE villa population and run sets
│  ├─ uae_model.py         UAE model inputs (physics per m2 of floor) and training tables
│  ├─ models/              LightGBM per element, metrics, one input encoding, ONNX export and release check, MLflow
│  ├─ evaluation/          tuning, training and test scoring of the UAE model; US, US-to-UAE and Egypt-to-UAE tests
│  ├─ data/                SQL build of the US model tables (DuckDB), data checks, dataset manifest
│  ├─ transfer.py          a UAE villa described in the US model's terms
│  ├─ weather.py, design_day.py, climate.py   weather stations, design days and climate statistics
│  ├─ features.py          inputs and targets of the US-trained heat models (ResStock)
│  ├─ config.py, constants.py   project paths and settings (environment or .env); shared constants
│  ├─ serve.py             JSON API (FastAPI) over the exported model
│  └─ cli.py               the `hdl` command
├─ web/                    React + TypeScript website (see web/README.md)
├─ data/                   sources, weather files, reference data, UAE simulation results (see data/README.md)
├─ models/                 uae_heat (shipped to the website and API) and us_heat (Phoenix test)
├─ results/                evaluation results (JSON and CSV)
├─ tests/                  Python tests (pytest); website tests are in web/src/test
├─ docs/                   API contract, design decisions, deployment, usability, extending, AI-agent evaluations
├─ report/                 the final report (report.html; report/build.py prints the PDF)
├─ scripts/                extract/ rebuilds the data extracts (optional); measure_api_speed.py times the API
├─ examples/               an example API request
├─ MODEL_CARD.md           what the model is for, how it was tested, its limits
├─ Dockerfile              the API image
└─ .github/                CI and deployment workflows, pull-request template
```

Documentation: [MODEL_CARD.md](MODEL_CARD.md), [docs/api.md](docs/api.md) (API contract),
[docs/decisions.md](docs/decisions.md) (design decisions, costs and alternatives),
[docs/deployment.md](docs/deployment.md), [docs/usability.md](docs/usability.md),
[docs/extending.md](docs/extending.md) (adding a shape, region or glass type),
[docs/agent_evaluations/](docs/agent_evaluations/), [data/README.md](data/README.md) and the
[report](report/report.html).

## Prerequisites

- **Tested on:** Windows 11 Pro (development) and the `ubuntu-latest` and `windows-latest` GitHub
  Actions runners (CI).
- **Python 3.12** (tested 3.12.14) with **[uv](https://docs.astral.sh/uv/)** (tested 0.12.10); uv installs
  Python 3.12 if needed.
- **Node.js 22 or newer** for the website (tested 26.13.0).
- **Optional:** Docker (tested 29.9.2) for the API image; EnergyPlus 26.2.0 only to re-run the
  simulations (their results are in the repository): download it from
  <https://github.com/NatLabRockies/EnergyPlus/releases/tag/v26.2.0>; `.env.example` lists each file's SHA-256.
- **Hardware used:** Intel Core i9-12900H (14 cores, 20 threads), 32 GB RAM. Models, tests and the website
  need no GPU and run on any recent laptop with 8 GB RAM. The simulations used 16 parallel EnergyPlus runs;
  the assistant's AI model was scored on its Intel Iris Xe integrated GPU (about 10 s a message).
- **No paid services or API keys to install, test or run it.** (Re-running the AI-agent evaluations in
  `docs/agent_evaluations/` needs Claude Code, a paid tool; their results are committed.) The assistant reads
  messages with word matching. Its optional AI
  model (Qwen3 1.7B through WebLLM, files pinned to one Hugging Face revision), used only for messages word
  matching cannot read, is downloaded once (about 1 GB) into the visitor's browser and runs on their GPU
  (it needs WebGPU).

## Installation

```
git clone https://github.com/GateKG/house-design-lab.git
cd house-design-lab
uv sync --locked
cd web
npm ci
```

`uv sync --locked` and `npm ci` install the exact versions in `uv.lock` and `web/package-lock.json`.
`uv sync` installs the serving dependencies plus the `train` and `dev` groups; the API alone needs only
`uv sync --locked --no-default-groups`.

## Configuration

Nothing is needed for the models, evaluation, tests, website or API. Optional settings, as environment
variables or in a `.env` file copied from `.env.example` (`.env` is ignored by git and holds no secrets),
except where marked:

- `HDL_ENERGYPLUS_DIR`: the EnergyPlus folder, only for `hdl sim` (which stops without it, after writing the set's plan).
- `HDL_RUNS_DIR`: scratch folder for EnergyPlus run files (default: the system temp folder).
- `HDL_THREADS`: CPU threads for the US models (the UAE model's threads are fixed in `configs/uae_model.json`).
- `HDL_MODEL_DIR`: another model folder for the API, relative to the repository root; the website build
  (`npm run sync-model`) reads it from the environment only.
- `HDL_ROOT`: the repository root, if the package is used from elsewhere (environment only: it locates `.env`).

## Usage

All `hdl` commands run from the repository root; `uv run hdl --help` lists them.

| Command | What it does | Time |
|---|---|---|
| `uv run hdl sim --set test` | Simulates the UAE test set: 925 villas following the UAE stock by region, age, plan shape and size, with every single change that fits, 14,952 runs (needs EnergyPlus; resumable; a run still going after an hour is stopped and recorded as failed) | ~3.5 h |
| `uv run hdl sim --set train` | Simulates the UAE training set: 20,000 villas spread over every option, the first 2,840 with every change, 59,982 runs (needs EnergyPlus; resumable) | ~14 h |
| `uv run hdl pack-runs --set test` (or `train`) | Stores a finished set as `runs.jsonl.gz` and records its SHA-256 in the set's manifest | ~10 s |
| `uv run hdl tune-uae-model` | Tunes LightGBM and HistGradientBoosting with the same 40 trials each on validation villas; writes `configs/uae_model.json` and `results/uae_tuning.json` | ~60 min |
| `uv run hdl train-uae-model` | Trains the UAE model from `configs/uae_model.json` (deterministic): validation scores, learning curve, pairs, sum against a direct total; exports `models/uae_heat`, runs the release check, records the files' SHA-256 | ~10 min |
| `uv run hdl score-uae-model` | Scores the shipped ONNX files on the test villas without training (after checking their SHA-256), with intervals and baselines: `results/uae_model_test.json`, `results/uae_test_predictions.csv` | ~2 min |
| `uv run hdl evaluate-unseen-shapes` | Retrains without each of four plan shapes and scores that shape's test villas | ~5 min |
| `uv run hdl evaluate-uae` | The US model on the UAE test villas (transfer) | ~30 s |
| `uv run hdl evaluate-egypt` | A model trained on 12,000 Egyptian (Cairo) simulations on the UAE test villas (transfer) | ~30 s |
| `uv run hdl findings` | What the test villas' simulations show (largest heat sources, best changes), `results/findings.json` | ~10 s |
| `uv run hdl data` | Builds the US model tables with SQL, runs the data checks, writes `data/manifest.json` | ~10 s |
| `uv run hdl train` | Trains the US heat models, exports ONNX, golden cases, release check (`--from-saved` re-exports) | ~3 min |
| `uv run hdl evaluate-us` | Yearly heat and largest heat source on unseen US homes (5 splits, baselines, hotter-climate splits) | ~10 min |
| `uv run hdl evaluate-us-ranking` | Best upgrade in the top three on the Arizona single-upgrade simulations (5 folds) | ~1 min |
| `uv run hdl web-fixtures` | Writes the climate data, golden designs and the API's ranking that the website's tests compare with | ~20 s |
| `uv run hdl serve` | JSON API (FastAPI) on http://127.0.0.1:8000: `POST /predict`, `POST /rank`, `GET /schema`, `GET /health`; interactive docs at `/docs` | starts in ~4 s |

**Reproducing the shipped model and its scores**, in order, each from a clean commit (`train-uae-model`
and `score-uae-model` overwrite `models/uae_heat` and `results/`): `uv run hdl tune-uae-model` (optional:
its settings are committed), `uv run hdl train-uae-model`, then `uv run hdl score-uae-model`. Training
is deterministic, so with the same data, settings and thread count it reproduces the files byte for byte
on the same platform (checked by training the release commit twice on the laptop above; another CPU or
operating system may differ in the last digits, which the files' recorded SHA-256 would show);
`score-uae-model` alone re-derives every test number from the committed model files in about two minutes.

Website (in `web/`; live at https://house-design-lab.vercel.app): `npm run dev` for a local site at http://localhost:5173, `npm run build` for the
static site in `web/dist/`. A first visit downloads the seven model files gzip-compressed (6.3 MB)
and the onnxruntime WebAssembly file (14.8 MB); later visits reuse the browser's copy. `npm run eval:assistant`
scores word matching on the assistant's 451 labelled messages, the 100 of the blind set included
(`results/assistant_word_matching.json`), and the AI model's stored answers on the first 351
(`results/assistant_intervals.json`). To score the AI model, open the dev site with `#assistant-eval` at the
end of the address and press its button: it downloads the model once (about 1 GB), keeps the answers already
stored in `results/assistant_llm.json` from the same model files and asks only the messages they lack (the
first 351 took about an hour on an integrated GPU). `npm run sample:replies` saves ten replies to the earlier messages and ten to
unseen messages from the blind set, for grading (`results/assistant_reply_sample.json`,
`results/assistant_reply_sample_unseen.json`).

API in Docker:

```
docker build -t house-design-lab-api .
docker run --rm -p 8000:8000 house-design-lab-api
curl -X POST http://localhost:8000/rank -H "Content-Type: application/json" -d @examples/default_villa.json
```

**Speed and scale**, measured on the laptop above (`results/web_speed_browser.json`, `results/web_speed.json`,
`results/api_speed.json`):

- Website: the visitor's device does the work, so more visitors cost no server time. A first visit downloads
  21.2 MB (6.3 MB of model files and 14.8 MB of WebAssembly, then cached); ranking the default villa's 22
  changes takes 7.0 ms (median of 20) in headless Chrome on one thread, once the model has started (3.8 s from the local dev server) (`npm run measure:speed:browser` with
  the dev site running) and 5.1 ms in Node (`npm run measure:speed`).
- API (`uv run python scripts/measure_api_speed.py`): 4.2 s from starting the process to its first answer, including the start-up checks that hash and open the seven ONNX files; then the first ranking takes 0.05 s, and one ranking 20 ms at the median and 40 ms at the 95th percentile, one prediction 12 and 34 ms; one worker answers 70 rankings a second to 8 clients at once. Only one worker was measured; the API keeps no state between requests, so more workers or containers behind a load balancer should add capacity.
- Simulation: every EnergyPlus run is independent. `uv run hdl sim --set train --workers N` runs N at once and appends each
  result as it finishes, and running it again skips recorded runs, so a batch can stop and resume; splitting one batch across machines would need a way to give each machine its own villas, which the command does not have yet. Over 4,000 runs an hour on this laptop: the 74,934 runs took about 17.5 hours.

## Testing

```
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy
uv run pytest
cd web
npm run typecheck
npm run lint
npm run format:check
npm test
```

230 Python tests (229 in CI, where the EnergyPlus run is skipped; 84% line coverage in CI, 86% with it) and 436 website tests. The Python tests cover the schema and change
rules, villa geometry and the EnergyPlus model builder, the villa sampler and run sets (no villa in both
sets; the committed run files match their fingerprints), the metrics in `metrics.py` against hand-worked
values and the ranking scores on small made-up cases, the SQL
build (twice, byte-identical) and data checks, the transfer mappings, training, export and the release
check end to end on small data, the shipped models against their golden cases, the command line, the API (contract, refusals, a streamed oversized body, a real HTTP round trip, and start-up checks that refuse model files differing from the release record or lacking a plan shape or region), the US evaluation code, the heat breakdown of a saved EnergyPlus run, the website's fixtures against the shipped model, and one real EnergyPlus run (skipped when EnergyPlus is not configured). The quality gate (`tests/test_quality_gate.py`) scores the shipped ONNX
files on the committed test villas, checks they reproduce the recorded scores and the release record, and
fails below fixed floors that sit between the proposal's targets and the measured scores (for example CV(RMSE)
at most 1.5% against 0.99% measured, best change in the top three for at least 98% against 100%). The website tests check the TypeScript geometry,
model inputs and ONNX predictions against Python, its ranking against the API's, the tariffs, the
download and speed budgets, and the assistant (schema checks of every request, labelled messages, every
number of a reply against the numbers the app computed, the scoring functions against worked answers); six of them render the page with a stand-in model. On every run the website tests also re-score word matching on all 451 labelled messages and fail
unless the scores equal the record the quality gate reads (`results/assistant_word_matching.json`). CI runs
all of it on every push to `main` (Python on Linux and Windows, at least 70% line coverage; the TypeScript
formatted with Prettier), opens the built site in headless Chrome and checks that it ranks the default villa's 20 changes with the real model, and builds and smoke-tests the API container. A longer test drive, `npm run qa:site` in `web/` (about ten minutes, run by hand), works the built site on a laptop-sized and a phone-sized screen: every option of every control, 25 random combinations, every ranked change tried and undone, and 30 typed messages (Arabic, nonsense and impossible villas among them), checking the numbers, errors and layout after each of its 630 steps. Its first run found one fault, a long unbroken message that widened the page; after the fix it finds none (record: `results/site_test_drive.json`).

## Evaluation

The model, transfer and tuning commands log each run (parameters, metrics, code version) with MLflow and
write a JSON file in `results/` that records the code version; `hdl findings` writes JSON only. To browse
the runs:

```
uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db
```

- Ground truth is always a simulation the model never saw. The UAE test villas were sampled to match
  the UAE villa stock (by emirate, building age, size and plan shape) and none of them, nor any of their
  changed versions, is in the training set. Tuning and every model choice use validation villas held out
  from the training set; the test villas are scored once per model release, from the shipped files.
- Intervals are 95% bootstrap intervals over villas (or messages), 1,000 resamples.
- The assistant is scored on labelled owner messages (`web/src/assistant/cases.json`). The coding assistant
  wrote two sets alongside the rules: 31 development messages that guided them, and 20 more one by one
  (named `heldout` in the file) committed with the first rules, some of whose words appear only in them, so
  neither is a clean test. The test is the `blind` set: 100 messages written and labelled after the rules were
  frozen by five AI agents playing different users, whose prompts held the labelling guide and the form's settings but not the rules or the code, each label confirmed by a second agent on another model (`results/assistant_blind_set.json`). The guide shares some of the rules' phrasing ("should I", "is it worth", "which part", "design stage") and gives example changes and places, so the record also gives the score on the 53 messages that reuse none of what the writers were given (F1 0.893), and by writer. The rules were extended after the blind test (v1.8), so these scores are no longer a fully blind result; at the freeze they were 0.910 and 0.884.
- Metric definitions are in `src/hdl/models/metrics.py` and `src/hdl/evaluation/uae_scores.py`; the first
  are unit-tested against hand calculations, the ranking scores on small made-up cases.

## Data, models and external services

- Data sources, versions and licences: [`data/README.md`](data/README.md). All data are public, and the
  extracts and simulation results used are in the repository.
- Models: `models/uae_heat/` and `models/us_heat/` (ONNX files, input encoding, golden cases, release
  check and file fingerprints; LightGBM text files are regenerated by the training commands).
- External services: none at run time. The website is static; the assistant's AI model is fetched by
  the visitor's browser only if they turn it on.

## Licence

Code: MIT (see `LICENSE`). The UAE simulation results made for this project: CC BY 4.0. The villa outline
table (`data/reference/abu_dhabi_villa_footprints.csv`) is derived from Microsoft's building footprints and
shared under its licence, ODbL 1.0 (share-alike). Third-party sources keep their own licences
(`data/README.md`).
