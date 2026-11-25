# House Design Lab

See where the heat gets into a UAE villa, and which single design change keeps the most of it out.

A villa owner or architect describes a villa with a few choices (where it is, size, floors, plan
shape, which way it faces, glass on each side, insulation, colours, shading, air-tightness), on a form
or in their own words. A surrogate model of the EnergyPlus building simulator, trained on our own
simulations of UAE villas, estimates the heat the air conditioner must remove each year, split by
element (windows, walls, roof, ground, outside air, people and appliances). It then ranks every single
change by how much heat it keeps out, marks it free (on the drawings) or paid (an upgrade), and turns it
into dirhams with each utility's published tariff. Everything runs in the visitor's browser.

## Team

| Member | Contribution |
|---|---|
| Ghaith Al Mehairbi | Sole member: problem definition, simulation design, data pipeline, models, evaluation, website, assistant, API, documentation and report |

## Results at a glance

The proposal's success criteria, measured on simulations the models never saw:

| Criterion | Target | Result |
|---|---|---|
| 1. Yearly heat of unseen UAE villas, CV(RMSE) | ≤ 10% (ASHRAE Guideline 14 allows 15%) | **0.99%** on 925 test villas (bias +0.36%; every villa within 10%) |
| 1. Villas of a plan shape left out of training | reported separately | courtyard 1.04%, H 1.42%, T 0.92%, Z 1.34% (best change in the top three for all of them) |
| 2. Best change in the model's top three | ≥ 95% of villas | **100%** (top one 96.2%; a fixed rule of thumb: 73.3% and 39.9%; random order: 20.5%) |
| 3. Assistant fills the form from ~300 test descriptions (F1) | ≥ 0.90 | **0.975** with word matching on 300 generated messages (0.947 on 20 hand-written held-out ones); the in-browser AI model alone: 0.38 (0.50), so the site uses it only for messages word matching cannot read |
| 3. No number in a reply differs from the model's | always | checked automatically on every test run |
| 3. A sample of the assistant's replies graded | 10 replies marked 1-5 for correctness and clarity | correct **4.1**, clear **3.6** out of 5 (average over the ten replies of the median of three automated graders, written rubric; 7 of 10 replies score 4 or 5 on each; lowest: the two questions word matching misreads and a free-change answer that only suits the design stage; `results/assistant_graded.csv`) |
| 4. Usability: biggest heat source and best free change found within 5 minutes | 4 of 5 people | not yet run with people; **5 of 5** automated first-time walkthroughs found both, right, within 2.5 minutes (`results/usability_walkthroughs.csv`, `docs/usability.md`) |

Also on the test villas: the largest heat source is named correctly for 97.8% of villas, and the AC size
(design-day peak load) has a CV(RMSE) of 1.6%, within half a ton for 99.7% of villas. The model learns
the simulator, so these numbers say how faithfully it reproduces EnergyPlus, not metered bills.

The assistant's optional in-browser AI model (Qwen3 1.7B through WebLLM) was scored on the same 351
messages (`results/assistant_llm.json`). On its own it reached F1 0.38 on the generated messages, 0.53
on the 31 development messages its prompt was written on and 0.50 on the held-out ones: it added
settings nobody had mentioned to 293 of the 300 generated messages and picked the wrong question type
for 42%. So the site reads every message with word matching and asks the AI model only when word
matching finds nothing; with that rule the held-out F1 is 0.974 (the rule was chosen after a first
full run, so this is not a clean test). Word matching alone meets the target.

Why the model is trained on our own UAE simulations: models trained on borrowed simulations are
accurate at home but not on UAE villas (925 test villas, 14,952 runs):

| Model | At home: yearly heat CV(RMSE) | On UAE villas: CV(RMSE), bias | Best change in its top three (rule of thumb) |
|---|---|---|---|
| US (ResStock, hot US climates), "Phoenix test" | 8.07 ± 0.17% | 72.5%, −63.1% | 70% (73%) |
| Egyptian (12,000 runs, Cairo), "Cairo test" | 8.9% | 62.3%, −54.4% (site energy) | 38% (73%) |
| Ours (our UAE simulations) | 1.31% (validation villas) | 0.99%, +0.36% | 100% (73%) |

Across the 925 test villas (simulations only, `uv run hdl findings`): windows are the largest heat source
in 69% of villas; the best single change cuts the yearly heat by a median 18%, the best free change by
4.4%. Every number comes from a command below and is written to `results/`; the model, transfer and findings
results also record the code version, and the model and transfer results the experiment-tracking run.

## How it works

```mermaid
flowchart LR
  S[schema/design.schema.json<br/>schema/changes.json] --> P[Sampler: representative UAE villas<br/>src/hdl/sim/population.py]
  P --> E[EnergyPlus 26.2 runs<br/>train ~60k / test ~15k]
  E --> T[Tables + data checks<br/>src/hdl/uae_model.py]
  T --> M[LightGBM per heat element<br/>tuned with Optuna, tracked in MLflow]
  M --> O[ONNX files + golden cases<br/>models/uae_heat]
  O --> W[Website: onnxruntime-web<br/>web/]
  O --> A[JSON API: onnxruntime<br/>src/hdl/serve.py, Dockerfile]
  W --> L[Assistant: owner's words to settings<br/>word matching, then WebLLM Qwen3]
  L -->|checked against the schema| W
```

One schema describes a villa for every part (simulator, models, website, API, assistant). The website
recomputes the plan geometry and model inputs in TypeScript, and tests check that it matches Python to
1e-9 and that its ONNX predictions match Python's golden cases.

## Project structure

```
house-design-lab/
├─ schema/                 design.schema.json (the villa description, shared by every part) and changes.json
├─ src/hdl/                Python package (the `hdl` command)
│  ├─ design.py            schema loading, validation, single changes ("variants")
│  ├─ sim/                 villa geometry, EnergyPlus model builder and runner, UAE villa population and run sets
│  ├─ uae_model.py         UAE model inputs (physics per m2 of floor) and training tables
│  ├─ models/              LightGBM per element, metrics, ONNX export, run tracking (MLflow)
│  ├─ evaluation/          UAE model evaluation; US, US-to-UAE and Egypt-to-UAE transfer tests
│  ├─ data/                SQL build of the US model tables (DuckDB), data checks, dataset manifest
│  ├─ transfer.py          a UAE villa described in the US model's terms
│  ├─ serve.py             JSON API (FastAPI) over the exported model
│  └─ cli.py               the `hdl` command
├─ web/                    React + TypeScript website (see web/README.md)
├─ data/                   sources, weather files, reference data, UAE simulation results (see data/README.md)
├─ models/                 uae_heat (shipped to the website and API) and us_heat (Phoenix test)
├─ results/                evaluation results (JSON)
├─ tests/                  Python tests (pytest); website tests are in web/src/test
├─ scripts/extract/        rebuild data extracts from the original downloads (optional)
├─ examples/               an example API request
└─ .github/                CI workflow and pull-request template
```

## Prerequisites

- **Tested on:** Windows 11 Pro (development) and the `ubuntu-latest` and `windows-latest` GitHub
  Actions runners (CI).
- **Python 3.12** (tested 3.12.14) with **[uv](https://docs.astral.sh/uv/)** (tested 0.12.10); uv installs
  Python 3.12 if needed.
- **Node.js 22 or newer** for the website (tested 26.13.0).
- **Optional:** Docker (tested 29.9.2) for the API image; EnergyPlus 26.2.0 only to re-run the
  simulations (their results are in the repository).
- **Hardware used:** Intel Core i9-12900H (14 cores), 32 GB RAM. Models, tests and the website need no
  GPU and run on any recent laptop with 8 GB RAM. The simulations used 16 parallel EnergyPlus runs;
  the assistant's AI model was scored on its Intel Iris Xe integrated GPU (about 10 s a message).
- **No paid services or API keys.** The assistant reads messages with word matching. Its optional AI
  model (Qwen3 1.7B through WebLLM), used only for messages word matching cannot read, is downloaded
  once (about 1 GB, from Hugging Face) into the visitor's browser and runs on their GPU (it needs WebGPU).

## Installation

```
git clone https://github.com/GateKG/house-design-lab.git
cd house-design-lab
uv sync --locked
cd web
npm ci
```

`uv sync --locked` and `npm ci` install the exact versions in `uv.lock` and `web/package-lock.json`.

## Configuration

Nothing is needed for the models, evaluation, tests, website or API. Optional settings:

- `HDL_ENERGYPLUS_DIR` (in `.env`, copied from `.env.example`): the EnergyPlus folder, only for `hdl sim`.
- `HDL_THREADS`: CPU threads the models use (for example `HDL_THREADS=4`).
- `HDL_MODEL_DIR`: another model folder for the API and the website (relative to the repository root).

`.env` is ignored by git and holds no secrets.

## Usage

All `hdl` commands run from the repository root; `uv run hdl --help` lists them.

| Command | What it does | Time |
|---|---|---|
| `uv run hdl sim --set test` | Simulates the UAE test set: 925 representative villas with every single change that fits, 14,952 runs (needs EnergyPlus; resumable) | ~3.5 h |
| `uv run hdl sim --set train` | Simulates the UAE training set: 20,000 villas spread over every option, the first 2,840 with every change, 59,982 runs (needs EnergyPlus; resumable) | ~14 h |
| `uv run hdl evaluate-uae-model --tune 40` | Trains the UAE model (validation split, learning curve, tuning, test set, unseen shapes), exports `models/uae_heat` and runs the release check | ~1 h |
| `uv run hdl evaluate-uae` | The US model on the UAE test villas (transfer) | ~2 min |
| `uv run hdl evaluate-egypt` | A model trained on 12,000 Egyptian (Cairo) simulations on the UAE test villas (transfer) | ~2 min |
| `uv run hdl findings` | What the test villas' simulations show (largest heat sources, best changes), `results/findings.json` | ~10 s |
| `uv run hdl data` | Builds the US model tables with SQL, runs the data checks, writes `data/manifest.json` | ~10 s |
| `uv run hdl train` | Trains the US heat models, exports ONNX, golden cases, release check | ~3 min |
| `uv run hdl evaluate-us` | Targets 1 and 2 on unseen US homes (5 splits, baselines, hotter-climate splits) | ~10 min |
| `uv run hdl evaluate-us-ranking` | Target 3 on the Arizona single-upgrade simulations (5 folds) | ~3 min |
| `uv run hdl web-fixtures` | Writes the climate data and golden designs the website's tests compare with | ~10 s |
| `uv run hdl serve` | JSON API (FastAPI) on http://127.0.0.1:8000: `POST /predict`, `POST /rank`, `GET /schema`, `GET /health`; interactive docs at `/docs` | starts in ~3 s |

Website (in `web/`): `npm run dev` for a local site at http://localhost:5173, `npm run build` for the
static site in `web/dist/`. A first visit downloads the seven model files (about 37 MB); later visits
reuse the browser's copy. `npm run eval:assistant` scores word matching on the assistant's 351 test
messages (`results/assistant_word_matching.json`). To score the AI model too, open the dev site with
`#assistant-eval` at the end of the address and press its button (about an hour on an integrated GPU);
the scores are saved to `results/assistant_llm.json`. `npm run sample:replies` saves ten replies from the
shipped model for grading (`results/assistant_reply_sample.json`).

API in Docker:

```
docker build -t house-design-lab-api .
docker run --rm -p 8000:8000 house-design-lab-api
curl -X POST http://localhost:8000/rank -H "Content-Type: application/json" -d @examples/default_villa.json
```

## Testing

```
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run pytest
cd web
npm run typecheck
npm run lint
npm test
```

The Python tests cover the schema and change rules, villa geometry and the EnergyPlus model builder,
the villa sampler and run sets, every metric against hand-worked values, the SQL build (twice,
byte-identical) and data checks, the transfer mappings, ONNX export and the shipped models against
their golden cases, the API (requests, refusals, a real HTTP round trip) and one real EnergyPlus run
(skipped when EnergyPlus is not configured). The website tests check that the TypeScript geometry, model
inputs and ONNX predictions match Python, the ranking, the tariffs, and the assistant (schema checks of
every request, labelled messages). CI runs both on every push.

## Evaluation

Each evaluation command writes a JSON file in `results/` and logs the run (parameters, metrics, git
commit) with MLflow. To browse the runs:

```
uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db
```

- Ground truth is always a simulation the model never saw. The UAE test villas were sampled to match
  the UAE villa stock (by emirate, building age, size and plan shape) and none of them, nor any of their
  changed versions, is in the training set; model choices use a separate validation split of training
  villas.
- The assistant is scored on labelled owner messages; the held-out messages were written before either
  parser was run on them (`web/src/assistant/cases.json`).
- Metric definitions are in `src/hdl/models/metrics.py`; each is unit-tested against hand calculations.

## Data, models and external services

- Data sources, versions and licences: [`data/README.md`](data/README.md). All data are public (CC BY
  4.0 or free with attribution) and the extracts and simulation results used are in the repository.
- Models: `models/uae_heat/` and `models/us_heat/` (ONNX files, input encoding, golden cases, release
  check; LightGBM text files are regenerated by the training commands).
- External services: none at run time. The website is static; the assistant's AI model is fetched by
  the visitor's browser only if they turn it on.

## Licence

Code: MIT (see `LICENSE`). Our UAE simulation results: CC BY 4.0.
