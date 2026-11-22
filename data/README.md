# Data

Every file the project uses, where it comes from, its version and licence. SHA-256 fingerprints and
row counts for all of them are in [`manifest.json`](manifest.json), written by `uv run hdl data`.

| Folder | What | Committed |
|---|---|---|
| `source/` | Small extracts of public simulation datasets (inputs to everything else) | yes |
| `processed/` | Model tables built from `source/` with SQL by `uv run hdl data` | yes |
| `uae_testset/` | Our EnergyPlus runs of Abu Dhabi villas (test only, never for training) | yes |
| `weather/` | Abu Dhabi typical-year weather file | yes |
| `raw/` | Full downloads, if you rebuild the extracts yourself | no (git-ignored) |

## Source extracts (`source/`)

| File | Rows | Dataset and version | Licence |
|---|---:|---|---|
| `resstock_component_loads_hot.parquet` | 55,013 homes | NREL ResStock, "Annual Baseline Results with Component Loads" (OEDI submission 5959, ResStock v3.0.0, typical-year TMY3 weather): <https://data.openei.org/submissions/5959> | CC BY 4.0 |
| `resstock_hot_sfd.parquet` | 57,742 homes | NREL ResStock 2025 Release 1, 2018 weather (`resstock_amy2018_release_1`), baseline annual results | CC BY 4.0 |
| `resstock_upgrades_AZ.parquet` | 55,098 rows | Same release: Arizona homes re-simulated with each upgrade | CC BY 4.0 |
| `uci_energy_efficiency.csv` | 768 buildings | Tsanas & Xifara (2012), UCI Energy Efficiency, DOI 10.24432/C51307 | CC BY 4.0 |
| `egypt_energy_consumption_dataset.xlsx` | 12,000 runs | Elbeltagi et al., synthetic residential energy dataset for hot-arid Egypt, Zenodo DOI 10.5281/zenodo.13622940 (v1, 2024) | CC BY 4.0 |

All ResStock extracts keep the same homes: single-family detached, occupied, cooled, fully conditioned,
in the hottest US climate zones (IECC 1A, 2A, 2B, 3B). `hot_core` marks the 53,038 homes used for
training (coastal-mild California removed).

**ResStock 2025 Release 1 locations:** root
`https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/2025/resstock_amy2018_release_1/`;
baseline `metadata_and_annual_results/by_state/full/parquet/state=<ST>/<ST>_upgrade0.parquet`;
upgrades `.../state=AZ/AZ_upgrade<N>.parquet`.

**Rebuilding the extracts (optional, large downloads):**

```
uv run python scripts/extract/download_resstock.py            # ResStock 2025 R1 baseline + Arizona upgrades
uv run python scripts/extract/build_resstock_subset.py        # -> resstock_hot_sfd.parquet, resstock_upgrades_AZ.parquet
uv run python scripts/extract/build_component_loads_subset.py # downloads the 1.5 GB OEDI 5959 file
```

The two ResStock releases use different weather years, so their heat numbers are never mixed: the
heat-breakdown models use the component-loads release; the upgrade ranking test uses 2025 Release 1
on both sides.

## Processed tables (`processed/`), built by `uv run hdl data`

- `us_homes.parquet`: one row per home: the model inputs (`src/hdl/features.py`), heat by element
  (windows, walls, roof, floor, air leaks, ducts, indoor) and the total heat the AC removes in a year.
- `az_upgrades.parquet`: one row per Arizona home and single upgrade that applies: heat before and after.

The build is SQL (DuckDB, `src/hdl/data/build.py`), runs in seconds, and gives byte-identical files on
every run. Data checks (`src/hdl/data/checks.py`) stop the build if the tables break the checklist:
shape, types, missing values, duplicates, ranges, categories, leakage, plus physics checks (results in
`results/data_checks.json`).

## UAE test set (`uae_testset/`)

Abu Dhabi villas simulated with EnergyPlus 26.2.0 by `uv run hdl sim-testset`: 300 villas, each with
every single change that fits it (4,060 runs). Used only to test how models trained on US and Egyptian
homes carry over to UAE villas. Files: `designs.json` (the 300 villas), `runs.jsonl` (one line per run),
`manifest.json` (seed, versions, weather checksum, counts). Released under CC BY 4.0.
