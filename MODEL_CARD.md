# Model card: UAE villa heat model

`models/uae_heat/`: six LightGBM regressors (one per heat element) and one for the design-day peak
cooling load, exported to ONNX. They run in the website (onnxruntime-web) and in the API (onnxruntime).
`model.json` records the training settings, the code version and each ONNX file's SHA-256.

## What it does

For one villa design (the 19 fields of `schema/design.schema.json`), it estimates the heat the air
conditioner must remove in a typical year, per element: windows, walls, roof, ground, outside air
(leaks, including its humidity) and people and appliances; the total is the sum of the six. It also
estimates the cooling load at the hottest design hour, which sizes the air conditioner. The website
uses it to rank every single change that fits the villa.

**Intended use:** comparing design options for a villa in the UAE at the concept stage, by owners and
architects. **Not for:** bills or engineering sizing of a real building, buildings other than detached
villas, or combinations of changes (each change is scored alone).

## Training data

EnergyPlus 26.2 simulations made for this project (`data/uae_trainset/`): 20,000 villas spread evenly over
every design option in all seven UAE regions (Abu Dhabi, Al Ain, Al Dhafra, Dubai, Sharjah, Ras Al
Khaimah, Fujairah; at least 700 villas per region, the rest in proportion to the stock), 59,961
quality-checked runs, including every single change for the first 2,840 villas. Usage is a typical UAE
household (Akin et al., 2023): 9 people per 365 m², lighting 6.8 W/m², appliances 5.4 W/m², cooling to
22 °C, typical-year weather of each region. Targets are heat per m² of floor; inputs are physical
descriptors of the design plus the region's climate statistics (`src/hdl/uae_model.py`).

**Training settings** (`configs/uae_model.json`): 900 trees with 80 leaves, chosen by a
40-trial Optuna search on validation villas (`results/uae_tuning.json`). LightGBM runs deterministically
(fixed seed and thread count), so `hdl train-uae-model` from the same commit reproduces the files byte for
byte on the same platform (two runs of the release commit on one laptop gave identical ONNX files, golden
cases and release check; another CPU or operating system may differ in the last digits).

## Evaluation

On 925 test villas whose region, age, plan shape and size follow the UAE villa stock (floors, glass,
facing and colours are assumed or random), each simulated with every single change that fits it (14,952
runs, `data/uae_testset/`), never used for training, tuning or model choices; scored from the
shipped ONNX files by `hdl score-uae-model` (brackets: 95% bootstrap intervals over villas):

| Measure | Result |
|---|---|
| Yearly heat, CV(RMSE) / bias (NMBE) / within 10% | 0.99% (0.91–1.06%) / +0.36% / 100% of villas (worst villa 4.1%) |
| Largest heat source named correctly | 97.8% of villas |
| Best change in the model's top three (rule of thumb, random) | 100% (73.3%, 20.5%); top one 96.2% (39.9%) |
| Best free change: first / in the top three | 86.7% / 99.0%; the 123 wrong first picks lose a median 0.39 points of the villa's heat (95th percentile 1.35, at most 2.3) |
| Plan shapes left out of training (courtyard, H, T, Z) | CV(RMSE) 1.04%, 1.42%, 0.92%, 1.34%; with all of each villa's changes (the compact-box rebuild included), best change in the top three for every shape, first for 93%, 87%, 94%, 94% |
| Peak load (AC size), CV(RMSE) | 1.6%; same half-ton AC size for 77%, within half a ton for 99.7% |
| Simple baselines (CV(RMSE)) | each region's average heat per m²: 25.2%; linear model on the same inputs: 4.0% |

The bias of +0.36% comes mostly from the simulator itself: EnergyPlus's heat by element, summed, sits
0.35% above the heat its air conditioner removes, and the model learns the elements, so its total
inherits that offset.

On validation villas (held out from the training set): with the same 40-trial budget, same inputs and
same per-element targets, LightGBM reached 1.31% and HistGradientBoosting 1.28% (it was told that plan
shape and region are categories; LightGBM splits their codes as numbers, as the shipped model does). The two
are close, and LightGBM is kept because its ONNX export is the path the website and the API run and the
release check verifies; another learner would need a new export path and new parity checks. The learning
curve falls from 3.46% with 500 villas to 1.31% with 15,994; the before/after pairs help
(1.41% with single runs only). The six element models summed reach 1.31%, against
2.01% for one model of the total on the same inputs. Full results: `results/uae_model.json`
(training and validation), `results/uae_model_test.json` (test), `results/uae_unseen_shapes.json`.

The release check (`models/uae_heat/parity.json`) confirms that the ONNX files reproduce the trained
models within 0.01 kWh/m² on every training row and golden case; the website and the API reproduce the
golden cases, and CI re-scores the shipped files on the test villas (`tests/test_quality_gate.py`).

## Transfer tests (borrowed models on the same test villas)

To answer whether models trained elsewhere carry over, two borrowed models are scored on the same 925
villas. Each mapping of a UAE villa into a borrowed model's inputs is an assumption, listed here:

- **US model ("Phoenix test", `src/hdl/transfer.py`)**: geometry from the simulator's plan; wall and roof
  U-values as added insulation R-values on an uninsulated block wall (U 2.2) and concrete roof (U 1.3); the
  flat roof as ResStock's "Finished Attic or Cathedral Ceilings"; CMU walls, slab, no garage; ducts inside
  the cooled space ("Room AC", no duct losses); air changes at 50 Pa = 20 × air changes per hour; the
  simulator's own household (22 °C, 9 people per 365 m², from `data/reference/uae_usage.json`); each villa's
  own station climate. Result: CV(RMSE) 68.5%, bias −58.5%, best change in the top three for
  70% (rule of thumb 73%). It predicts duct heat the UAE runs do not have (9.0% of its
  total), too much roof heat (19.1% against 6.8%) and too little from outside air
  (3.6% against 19.9%).
- **Egyptian model ("Cairo test", `src/hdl/evaluation/egypt_transfer.py`)**: trained on Elbeltagi et al.
  (2024), 12,000 runs in Cairo's weather, which predict yearly site energy; each villa becomes a box with its
  ground-floor area and height, window shares per direction, glass properties and the 22 °C setpoint. Every
  UAE villa lies outside its inputs (its glazing U-values stop at 1.2 W/m²K) and 30% of the changes are
  invisible to it. Result on yearly site energy: CV(RMSE) 62.3%, bias −54.4%, best change in the top three
  for 38% (rule of thumb 73%).

## Limits

- It learns a simulator, not measured villas: it inherits EnergyPlus's assumptions and the usage profile
  above. Real bills depend on occupants, set-points and equipment.
- Al Dhafra villas rest on weaker weather data: ten of the twelve typical months of its station (Al
  Hamra) are reanalysis fill, which smooths daily highs, and the AC is sized on Abu Dhabi's design day
  because Al Hamra has none (`data/weather/README.md`).
- Inputs outside the training ranges trigger a warning; results there are rough. Plan shapes and regions
  outside the schema cannot be entered; a model extended without retraining would read a new one as the
  first in its list (a box plan, or Abu Dhabi), so a new shape or region needs new simulations.
- Single changes only: two changes together usually save less than the sum of both.
- Bills treat every month as the yearly average, so tiered tariffs are priced on average use. Villas in
  Ajman and Umm Al Quwain are billed at SEWA's tariff, because their region shares Sharjah's weather; their
  supplier, Etihad Water and Electricity, charges less.

## Responsible use

The site states next to its figures that they are "estimates for comparing designs, not a bill or an
engineering calculation". Nothing a visitor enters leaves the browser. The optional language model only
fills in settings, and only for messages word matching cannot read; every heat, bill and AC figure shown
for the visitor's villa comes from this model and the published tariffs (the card on what matters across
UAE villas shows simulation results, with no model involved).
