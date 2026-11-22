# House Design Lab

See where the heat gets into a UAE villa, and which design change keeps the most of it out.

A villa owner or architect describes a villa with about a dozen choices (size, shape, which way it
faces, glass, insulation, colours, shading, air-tightness). Machine-learning models trained on
simulated homes estimate the heat the air conditioner must remove each year, split by element
(windows, walls, roof, floor, air leaks, indoor heat), and rank every single change by how much heat
it keeps out, marked free (on the drawings) or paid (an upgrade).

## Team

| Member | Contribution |
|---|---|
| Ghaith Al Mehairbi | Sole member: problem definition, data pipeline, simulation test set, models, evaluation, website, documentation and report |

## Results at a glance

| Target (from the proposal) | US homes the models never saw | Abu Dhabi villas (transfer) |
|---|---|---|
| 1. Yearly heat within 10% (CV(RMSE)) | see `results/us_breakdown.json` | see `results/uae_transfer.json` |
| 2. Largest heat source named correctly (>= 90%) | see `results/us_breakdown.json` | see `results/uae_transfer.json` |
| 3. Best change in the top 3 (>= 90%) | 99.1% of 5,446 Arizona homes (fixed order: 96.9%) | see `results/uae_transfer.json` |

Every number comes from a command below and is written to `results/` with the code version and
the experiment-tracking run that produced it.

## Project structure

```
house-design-lab/
├─ schema/                 design.schema.json (the villa description, shared by every part) and changes.json
├─ src/hdl/                Python package
│  ├─ design.py            schema loading, validation, single changes ("variants")
│  ├─ data/                SQL build of the model tables (DuckDB), data checks, dataset manifest
│  ├─ features.py          model inputs and heat elements
│  ├─ models/              heat model (LightGBM per element), metrics, ONNX export, run tracking (MLflow)
│  ├─ evaluation/          the three targets on US homes and on Abu Dhabi villas
│  ├─ sim/                 EnergyPlus villa builder and runner, Abu Dhabi test-set batch
│  ├─ transfer.py          a UAE villa described in the US models' terms
│  ├─ climate.py           climate descriptors from a weather file
│  └─ cli.py               the `hdl` command
├─ data/                   source extracts, processed tables, Abu Dhabi test set, weather (see data/README.md)
├─ models/us_heat/         shipped ONNX models, input encoding, golden cases, release check
├─ results/                evaluation results (JSON)
├─ tests/                  unit, integration and regression tests (pytest)
├─ scripts/extract/        rebuild the data extracts from the original NREL downloads (optional)
└─ .github/                CI workflow (Linux and Windows) and pull-request template
```

## Prerequisites

- **Tested on:** Windows 11 Pro (development) and the `ubuntu-latest` and `windows-latest` GitHub Actions runners (CI).
- **Python 3.12** (tested with 3.12.14) and **[uv](https://docs.astral.sh/uv/)** (tested with 0.12.10); uv installs Python 3.12 if needed.
- **Hardware:** any recent laptop; 8 GB RAM is enough. No GPU.
- **Optional:** EnergyPlus 26.2.0, only to re-run the Abu Dhabi simulations (their results are in the repository).
- **No paid services or API keys** are used anywhere.

## Installation

```
git clone https://github.com/GateKG/house-design-lab.git
cd house-design-lab
uv sync --locked
```

`uv sync --locked` creates `.venv` with the exact package versions in `uv.lock`.

## Configuration

Nothing is needed for the models, evaluation and tests. To re-run the EnergyPlus simulations, copy
`.env.example` to `.env` and set `HDL_ENERGYPLUS_DIR` to the folder that contains the EnergyPlus
executable. `.env` is ignored by git and holds no secrets.

## Usage

All commands run from the repository root. `uv run hdl --help` lists them.

| Command | What it does | Time |
|---|---|---|
| `uv run hdl data` | Builds the model tables with SQL from `data/source/`, runs 16 data checks, writes `data/manifest.json` | ~10 s |
| `uv run hdl train` | Trains the heat models on all 53,038 US homes, exports ONNX, writes golden cases, runs the release check (ONNX = Python) | ~3 min |
| `uv run hdl evaluate-us` | Targets 1 and 2 on unseen US homes: 5 random splits, baselines, two hotter-climate splits | ~10 min |
| `uv run hdl evaluate-us-ranking` | Target 3 on the Arizona single-upgrade simulations (5 folds), against a fixed order | ~3 min |
| `uv run hdl evaluate-uae` | The three targets for the US model on the Abu Dhabi villa test set | ~1 min |
| `uv run hdl sim --set test` | Re-runs the UAE villa test set: 300 villas with every single change, 4,476 runs (needs EnergyPlus; resumable) | ~1 h |
| `uv run hdl sim --set train` | Re-runs the UAE villa training set: 10,000 representative villas (needs EnergyPlus; resumable) | ~2-3 h |

Set `HDL_THREADS` (for example `HDL_THREADS=4`) to limit the CPU threads the models use.

## Testing

```
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run pytest
```

The test suite covers, among others: the schema and change rules; turning a design into an EnergyPlus
model; the test-set sampler; every metric against hand-worked values; the SQL build (twice, byte-identical)
and the data checks; climate descriptors; the US-model input mapping; threshold rounding, save/load and
ONNX export; the shipped models against their golden cases; and one real EnergyPlus run (skipped when
EnergyPlus is not configured). CI runs everything on Linux and Windows for every push.

## Evaluation

Each evaluation command writes a JSON file in `results/` and logs the run (parameters, metrics, git
commit) with MLflow. To browse the runs locally:

```
uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db
```

- Ground truth is always a building simulation the models never saw: held-out NREL ResStock homes
  (US), NREL's Arizona upgrade simulations, and our own EnergyPlus runs of 300 Abu Dhabi villas with
  every single change that fits each villa (4,060 runs, `data/uae_testset/`).
- Metric definitions are in `src/hdl/models/metrics.py`; each is unit-tested against hand calculations.

## Data, models and external services

- Data sources, versions and licences: [`data/README.md`](data/README.md). All data are public
  (CC BY 4.0 or free with attribution) and the extracts used are in the repository.
- Models: `models/us_heat/` (ONNX; LightGBM text files are regenerated by `uv run hdl train`).
- External services: none at run time.

## Licence

Code: MIT (see `LICENSE`). Our Abu Dhabi simulation results: CC BY 4.0.
