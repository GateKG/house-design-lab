# Model card: UAE villa heat model

`models/uae_heat/`: six LightGBM regressors (one per heat element) and one for the design-day peak
cooling load, exported to ONNX. They run in the website (onnxruntime-web) and in the API (onnxruntime).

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

Our own EnergyPlus 26.2 simulations (`data/uae_trainset/`): 18,952 villas spread evenly over every
option of the schema in six UAE regions (Abu Dhabi, Al Ain, Dubai, Sharjah, Ras Al Khaimah, Fujairah),
56,820 quality-checked runs including every single change for the first 2,840 of them. Usage is a typical UAE household (Akin et
al., 2023): 9 people per 365 m², lighting 6.8 W/m², appliances 5.4 W/m², cooling to 22 °C, typical-year
weather of each region. Targets are heat per m² of floor; inputs are physical descriptors of the design
plus the region's climate statistics (`src/hdl/uae_model.py`).

## Evaluation

On 878 test villas sampled like the UAE villa stock, each simulated with every single change that fits
it (14,198 runs, `data/uae_testset/`), never used for training or model choices:

| Measure | Result |
|---|---|
| Yearly heat, CV(RMSE) / bias (NMBE) / within 10% | 1.04% / +0.39% / 100% of villas (all 14,198 runs: 1.02%) |
| Largest heat source named correctly | 97.9% of villas |
| Best change in the model's top three (rule of thumb, random) | 100% (72.8%, 20.5%); top one 95.0% (7.9%) |
| Plan shapes left out of training (courtyard, H, T, Z) | CV(RMSE) 1.10%, 1.48%, 0.96%, 1.05%; top three 100% for each |
| Peak load (AC size), CV(RMSE) | 1.8%; same half-ton AC size for 77%, within half a ton for 99.2% |

Tuning used a validation split of 3,789 whole training villas: LightGBM reached 1.24% and the challenger
(scikit-learn HistGradientBoosting) 2.07% with the same 40-trial Optuna budget. The learning curve falls
from 3.98% with 500 villas to 1.24% with 15,155; the before/after pairs improve it slightly (1.35% with
single runs only). Full results: `results/uae_model.json`, `results/uae_test_predictions.csv`.

The release check (`models/uae_heat/parity.json`) confirms that the ONNX files reproduce the trained
models within 0.01 kWh/m² on every training row; the website and the API reproduce the golden cases.

## Limits

- It learns a simulator, not measured villas: it inherits EnergyPlus's assumptions and the usage profile
  above. Real bills depend on occupants, set-points and equipment.
- The Al Dhafra region is not covered yet (no suitable weather file); the website disables it.
- Inputs outside the training ranges trigger a warning; results there are rough.
- Single changes only: two changes together usually save less than the sum of both.

## Responsible use

The site states that results are estimates for comparing designs. Nothing a visitor enters leaves the
browser. The optional language model only fills in settings, and only for messages word matching
cannot read; every number shown comes from this model.
