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

Our own EnergyPlus 26.2 simulations (`data/uae_trainset/`): 20,000 villas spread evenly over every
design option, in all seven UAE regions (at least 700 per region, the rest in proportion to the stock) (Abu Dhabi, Al Ain, Al Dhafra, Dubai, Sharjah, Ras Al
Khaimah, Fujairah), 59,961 quality-checked runs including every single change for the first 2,840 of them. Usage is a typical UAE household (Akin et
al., 2023): 9 people per 365 m², lighting 6.8 W/m², appliances 5.4 W/m², cooling to 22 °C, typical-year
weather of each region. Targets are heat per m² of floor; inputs are physical descriptors of the design
plus the region's climate statistics (`src/hdl/uae_model.py`).

## Evaluation

On 925 test villas sampled like the UAE villa stock, each simulated with every single change that fits
it (14,952 runs, `data/uae_testset/`), never used for training or model choices:

| Measure | Result |
|---|---|
| Yearly heat, CV(RMSE) / bias (NMBE) / within 10% | 0.99% / +0.36% / 100% of villas (all 14,952 runs: 0.98%) |
| Largest heat source named correctly | 97.8% of villas |
| Best change in the model's top three (rule of thumb, random) | 100% (73.3%, 20.5%); top one 96.2% (39.9%) |
| Plan shapes left out of training (courtyard, H, T, Z) | CV(RMSE) 1.04%, 1.42%, 0.92%, 1.34%; top three 100% for each |
| Peak load (AC size), CV(RMSE) | 1.6%; same half-ton AC size for 77%, within half a ton for 99.7% |

Tuning used a validation split of 3,998 whole training villas: LightGBM reached 1.31% and the challenger
(scikit-learn HistGradientBoosting) 2.14% with the same 40-trial Optuna budget. The learning curve falls
from 3.46% with 500 villas to 1.31% with 15,994; the before/after pairs improve it slightly (1.41% with
single runs only). Full results: `results/uae_model.json`, `results/uae_test_predictions.csv`.

The release check (`models/uae_heat/parity.json`) confirms that the ONNX files reproduce the trained
models within 0.01 kWh/m² on every training row; the website and the API reproduce the golden cases.

## Limits

- It learns a simulator, not measured villas: it inherits EnergyPlus's assumptions and the usage profile
  above. Real bills depend on occupants, set-points and equipment.
- Al Dhafra villas rest on weaker weather data: ten of the twelve typical months of its station (Al
  Hamra) are reanalysis fill, which smooths daily highs, and the AC is sized on Abu Dhabi's design day
  because Al Hamra has none (`data/weather/README.md`).
- Inputs outside the training ranges trigger a warning; results there are rough.
- Single changes only: two changes together usually save less than the sum of both.

## Responsible use

The site states that results are estimates for comparing designs. Nothing a visitor enters leaves the
browser. The optional language model only fills in settings, and only for messages word matching
cannot read; every number shown comes from this model.
