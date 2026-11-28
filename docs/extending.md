# Adding a plan shape, a region or a glass type

Every option a villa can have is listed once, in `schema/design.schema.json`. The simulator, the models,
the API checks, the website form and the plan drawing all read it from there. An option is added in three
parts: its schema entry, the code or data it needs (below), and new simulations with a retrained model,
because the model only knows the options it was trained on.

## A plan shape

1. Schema: add its key to `properties.shape` (`enum` and `x-labels`) and its sizes to `x-geometry.shapes`
   (the block's description explains each value). A new size of an existing plan (box, L, T, U, H, Z or
   courtyard) needs no geometry code.
2. A new kind of plan: draw it with the same formulas in `src/hdl/sim/geometry.py` (`make_shape`) and
   `web/src/domain/geometry.ts` (`makeShape`). A size other than `aspect`, `long_axis`, `depth` or
   `length` must also be read in `shape_params` (`src/hdl/sim/spec.py`) and `shapeParams`
   (`web/src/domain/features.ts`).
3. Real villas: teach `scripts/extract/classify_villa_outlines.py` to recognise it and rebuild
   `data/reference/abu_dhabi_villa_footprints.csv` from the footprint file the script names. The test set
   draws its shapes from these outlines, and `tests/test_testset.py` checks that they cover every shape.
4. Assistant: the words owners use for it in `web/src/assistant/rules.ts`.

## A UAE region

1. Schema: add its key to `properties.location`: `enum`, `x-labels` and `x-values` (weather file stem,
   station, WMO number).
2. Weather: put the station's `.epw` and `.ddy` files (Climate.OneBuilding.org TMYx) in `data/weather/`
   and add its row to `data/weather/README.md`; `src/hdl/weather.py` finds them from the stem. If the
   `.ddy` has no published 0.4% cooling design day, name the nearest station that has one in `LENDERS`
   (`src/hdl/weather.py`; `src/hdl/design_day.py` then picks its day) and update `tests/test_design_day.py`, which names the regions without one.
3. Villa stock: add it to `zones` in `data/reference/uae_villa_population.json` (its emirates, or its Abu
   Dhabi region) so the sampler places villas there; in Abu Dhabi emirate, also to `ABU_DHABI_ZONES`
   (`src/hdl/sim/population.py`).
4. Website: its utility in `UTILITY` (`web/src/domain/money.ts`; a new utility also needs `CUSTOMER` there
   and its rows in `data/reference/uae_electricity_tariffs.csv`) and its place names in
   `web/src/assistant/rules.ts`.

## A glass type

1. Schema: add its key to `properties.glass_type`: `enum`, `x-labels` and `x-values` (`u`, `shgc`, `vt`).
   The simulator and the model use these numbers, not the name, so no code changes.
   `tests/test_egypt_transfer.py` expects every glass's U value to lie above the Egyptian study's range.
2. Changes: in `schema/changes.json`, add an upgrade to it if owners can choose it, and add it to the
   `when` lists of the glass upgrades that should be offered from it.
3. If it is the usual glass of a building period, add it to `TYPICAL` in `src/hdl/sim/population.py`; its
   words go in `web/src/assistant/rules.ts`.

## Then, for any of them

1. Simulate (EnergyPlus 26.2, `HDL_ENERGYPLUS_DIR`). The sampler spreads villas over every option, so both
   sets' plans change: move `data/uae_testset/runs.jsonl` and `data/uae_trainset/runs.jsonl` aside (a run
   refuses records made for other designs), run `uv run hdl sim --set test` and
   `uv run hdl sim --set train`, then pack each with `uv run hdl pack-runs --set test` (and `--set train`).
2. Retrain: `uv run hdl tune-uae-model` (optional; it rewrites `configs/uae_model.json`), commit, then
   `uv run hdl train-uae-model`. A new shape or region is a category the old model has never seen: it reads
   it as the first one in its list (a box plan, or Abu Dhabi), so it must be retrained. The command exports
   `models/uae_heat/` and stops if ONNX and Python disagree. Commit the model, then score it once on the test
   villas with `uv run hdl score-uae-model`.
3. Results and website: `uv run hdl findings` rewrites `results/findings.json`, which the site's card on what matters across UAE villas shows; repeat `uv run hdl evaluate-unseen-shapes`, `evaluate-uae` and `evaluate-egypt` too. `uv run hdl web-fixtures` rewrites `web/src/data/climate.json`, the golden cases
   (`golden.json`) and the API's ranking (`rank_golden.json`) that the website's tests compare with.
4. Tests: `uv run pytest`, then in `web/`: `npm test`, `npm run typecheck`, `npm run lint` and `npm run format:check`. The shape
   tests take the list of shapes from the schema, so they cover a new one.
5. Commit it all together (`docs/deployment.md`) and update the counts quoted in `README.md`,
   `MODEL_CARD.md` and `data/README.md`.

Changing `x-geometry` itself (the storey height or a shape's sizes) changes every villa's plan while its
design stays the same, which the resume check cannot see: repeat steps 1 to 4 with both sets' runs moved
aside.
