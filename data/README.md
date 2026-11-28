# Data

Every file the project uses, where it comes from, its version and licence. SHA-256 fingerprints and
row counts of the source extracts and model tables are in [`manifest.json`](manifest.json), written by
`uv run hdl data`. Each UAE simulation set's own `manifest.json` fingerprints its weather files, usage file
and design days, and the committed `runs.jsonl.gz` itself (`packed_sha256`, checked by a test).

| Folder | What | Committed |
|---|---|---|
| `source/` | Small extracts of public US and Egyptian simulation datasets (for the US model and the two transfer tests) | yes |
| `processed/` | Model tables built from `source/` with SQL by `uv run hdl data` | yes |
| `uae_trainset/` | This project's EnergyPlus runs of UAE villas spread over every option (training) | yes |
| `uae_testset/` | This project's EnergyPlus runs of UAE villas whose region, age, plan shape and size follow the real stock, with every single change (test only) | yes |
| `reference/` | UAE villa usage, villa stock by emirate and age, Abu Dhabi villa outlines, tariffs | yes |
| `weather/` | Typical-year weather for the seven UAE climate zones (see `weather/README.md`) | yes |
| `raw/` | Full downloads, if you rebuild the extracts yourself | no (git-ignored) |

## UAE reference data (`reference/`)

| File | What | Source and licence |
|---|---|---|
| `uae_usage.json` | How a villa is used in every simulation: 9 people per 365 m2, lighting 6.8 W/m2, appliances 5.4 W/m2, hourly profiles, 22 C thermostat | Akin, Nwagwu, Heeren & Hertwich (2023), UAE residential archetypes, Zenodo DOI 10.5281/zenodo.7907754 (CC BY 4.0) |
| `uae_villa_population.json` | Villas by emirate and building period; Abu Dhabi buildings by region; the seven climate zones | Same study (6_UAE_Stock.xlsx); Statistics Centre Abu Dhabi, Real Estate 2024 (revised Census 2023), <https://census.scad.gov.ae/home/realestate> |
| `abu_dhabi_villa_footprints.csv` | 64,530 machine-traced outlines of villa-sized buildings (120-600 m2): area, corners, aspect ratio, plan shape, right-angled fit | Derived from Microsoft Global ML Building Footprints (release 2026-02-03), ODbL 1.0 (share-alike); this derived table is shared under ODbL 1.0 |
| `uae_electricity_tariffs.csv` | Residential tariffs of the four UAE utilities | The utilities' own tariff pages (URLs in the file) |

## Source extracts (`source/`)

| File | Rows | Dataset and version | Licence |
|---|---:|---|---|
| `resstock_component_loads_hot.parquet` | 55,013 homes | NREL ResStock, "Annual Baseline Results with Component Loads" (OEDI submission 5959, ResStock v3.0.0, typical-year TMY3 weather): <https://data.openei.org/submissions/5959> | CC BY 4.0 |
| `resstock_hot_sfd.parquet` | 57,742 homes | NREL ResStock 2025 Release 1, 2018 weather (`resstock_amy2018_release_1`), baseline annual results | CC BY 4.0 |
| `resstock_upgrades_AZ.parquet` | 55,098 rows | Same release: Arizona homes re-simulated with each upgrade | CC BY 4.0 |
| `egypt_energy_consumption_dataset.xlsx` | 12,000 runs | Elbeltagi et al., synthetic residential energy dataset for hot-arid Egypt, Zenodo DOI 10.5281/zenodo.13622940 (v1, 2024) | CC BY 4.0 |

The proposal also named the UCI Energy Efficiency buildings (Tsanas & Xifara, 2012). They are 768 simulated cases of 12 building shapes, not villas, so they were dropped and are no longer in the repository.

All ResStock extracts keep the same kind of homes: single-family detached, occupied, cooled, fully conditioned,
in the hottest US climate zones (IECC 1A, 2A, 2B, 3B). `hot_core` marks the 53,038 homes used to train the US model (coastal-mild California removed).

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

The two ResStock releases use different weather years, so their heat numbers are never mixed: the US heat-breakdown models use the component-loads release; the upgrade ranking test uses 2025 Release 1
on both sides.

## Processed tables (`processed/`), built by `uv run hdl data`

- `us_homes.parquet`: one row per home: the model inputs (`src/hdl/features.py`), heat by element
  (windows, walls, roof, floor, air leaks, ducts, indoor) and the total heat the AC removes in a year.
- `az_upgrades.parquet`: one row per Arizona home and single upgrade that applies: heat before and after.

The build is SQL (DuckDB, `src/hdl/data/build.py`), runs in seconds, and gives byte-identical files on
every run (`tests/test_data_build.py`). This applies to the US tables; the UAE simulation sets below are
made by the simulator, not by SQL. Data checks (`src/hdl/data/checks.py`) stop the build if the tables break the checklist:
shape, types, missing values, duplicates, ranges, categories, leakage, plus physics checks (results in
`results/data_checks.json`).

## UAE villa simulations (`uae_trainset/`, `uae_testset/`)

EnergyPlus 26.2.0 runs of UAE villas, made by `uv run hdl sim --set train` and `--set test`
(`src/hdl/sim/`), split 80% training and 20% testing by runs. Every villa is used the same way
(`reference/uae_usage.json`) and simulated with its own climate zone's weather. The two sets are drawn
differently on purpose (`src/hdl/sim/population.py`):

- **Test set: realistic villas.** Location in proportion to the villas in each climate zone (villa stock
  by emirate; Abu Dhabi emirate split by its census buildings per region), at least 30 per zone; building
  period from each zone's villa stock, which sets the typical walls, roof, glass and air-tightness (kept
  70% of the time); plan shape and footprint from the real Abu Dhabi villa outlines; floors, upper-floor
  size and roof rooms from a stated assumption (no public counts). Each villa is simulated with every
  single change that fits it, so the true best change is known.
- **Training set: every option spread evenly.** Same locations (at least 700 villas per zone) and real
  footprint sizes, but all eight plan shapes, 1-3 floors, upper-floor sizes, roof rooms, glass amounts,
  glass types, insulation, colours, overhangs, roof shade, air-tightness and facing are spread evenly,
  so the models see the upgrades that are rare in today's stock. The first 2,840 villas also get every
  single change (before/after pairs).

| Set | Villas | Runs | Share of runs |
|---|---:|---:|---:|
| `uae_trainset/` | 20,000 | 59,982 (each villa + every change of the first 2,840) | 80% |
| `uae_testset/` | 925 | 14,952 (each villa plus every single change that fits it) | 20% |

All seven zones are simulated. Al Dhafra (2.3% of the stock) uses the Al Hamra station's hourly
weather and Abu Dhabi's published design day, because Al Hamra has none (see `weather/README.md`).

No test villa, nor any of its changes, appears in the training set (`tests/test_testset.py` checks the
plan and the committed files). Within the training set, 20% of the villas (with their pairs) are held out
as validation villas for tuning and model choices. The test set is never used to train, tune or choose a
model; it is scored once per model release: 878 villas for the first shipped model (before v1.0), all 925 after Al Dhafra was
added, and all 925 again for releases v1.1 and v1.2 (v1.2 ships the same model files, scored again only to add
the free-change statistics), from the shipped files (`hdl score-uae-model`). Files in each
folder: `designs.json` (the villas), `runs.jsonl.gz` (one line per run: the design, heat by element,
totals, peaks, quality checks; `uv run hdl pack-runs` writes it from the working file `runs.jsonl` and
records its SHA-256 in the manifest), `manifest.json` (seed, villas per zone, versions, weather, usage
and design-day checksums, counts). Every run is quality-checked: no EnergyPlus errors, heat breakdown
adding up to the heat removed within 3%, a plausible heat per m2 and a design-day peak (the AC-size
target). All 14,952 test runs pass; 21 of the 59,982 training runs miss the 3% check and are left out. Released under CC BY 4.0.

**Plan shapes of real villas** (`reference/abu_dhabi_villa_footprints.csv`, made by
`scripts/extract/classify_villa_outlines.py`): each villa-sized outline is straightened, snapped to right
angles (jogs under 2.5 m ignored) and classified: box 38%, long box 33%, L 14%, Z 4%, T 4%, complex 4%
(simulated as a courtyard plan), H 1%, U 1%. Machine-traced outlines miss courtyard holes and carry noise,
so the rarer classes are approximate.
