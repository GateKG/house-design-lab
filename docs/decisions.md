# Design decisions

Each entry records a decision, why it was taken, and what it costs. The first one is the main change
from the proposal.

## 1. Train on our own EnergyPlus runs of UAE villas, not on borrowed simulations

**Proposal:** train on public simulated datasets (NREL ResStock for the US, an Egyptian hot-arid
dataset) and apply the models to UAE villas.

**What we found:** the US model is accurate at home (CV(RMSE) 8.1% on unseen US homes; best upgrade in
its top three for 99% of Arizona homes), but on our 925 simulated UAE test villas it under-predicts the
yearly heat by 63% on average (CV(RMSE) 72.5%), names the largest heat source correctly for only 64% of
them, and its top three holds the best change for 70% of villas, below a fixed rule of thumb (73%). UAE
villas sit outside the US data in climate, size and construction (`hdl evaluate-uae`). A model trained
on the Egyptian dataset is as good at home (8.9%), but it has one weather file (Cairo), uninsulated walls
only and glazing U-values of at most 1.2 W/m2K, below every glass type in our catalogue: every UAE villa
falls outside its inputs, 30% of the changes are invisible to it, and its top three holds the best
change for 38% of villas (`hdl evaluate-egypt`).

**Decision:** simulate UAE villas ourselves (EnergyPlus 26.2, the weather of each region, a typical UAE
household's usage) and train the shipped model on them. The US and Egyptian models stay in the project
as transfer tests ("Phoenix test", "Cairo test").

**Cost:** 74,934 EnergyPlus runs (about 19 hours on one laptop), and a simulator in the code base.

## 2. Test villas like the real stock, training villas spread over every option

The test set samples villas to match the UAE stock by emirate, building age, size and plan shape
(sources in `data/README.md`), because the scores should describe the villas owners actually have. The
training set spreads villas evenly over every option and region so that the model sees each option's
effect often enough. No test villa, nor any changed version of it, is in the training set, and model
choices use a validation split of whole training villas (a villa and its changed versions are never on
both sides of a split).

## 3. One model per heat element, per m2 of floor, with physics inputs

The heat breakdown is the product, so each element (windows, walls, roof, ground, outside air, people
and appliances) has its own LightGBM model, and the total is their sum, so the parts always add up. The
targets are per m2 of floor, so one model covers villas from 250 to 1,200 m2. The inputs are physical
descriptors (glass area by direction times its solar gain coefficient, wall area times U-value, roof
area in the sun, air changes times volume, climate statistics) rather than raw form fields, which lets
the model generalise to plan shapes it has not seen (checked in the evaluation).

## 4. Run the model in the visitor's browser; serve the same files from an API

The model is exported to ONNX and runs in the browser with onnxruntime-web: nothing the owner enters
leaves the page, hosting is a free static site, and there is no server to keep running. The same ONNX
files run in a small JSON API (`hdl serve`, Docker) for other programs. Training/serving skew is guarded
three ways: inputs and tree thresholds are single precision everywhere, the TypeScript geometry and
inputs are tested against Python, and Python, TypeScript and the API all reproduce the same golden cases.

## 5. The language model chooses settings; the app writes every answer

The assistant lets owners describe their villa in their own words. A language model can state numbers
it did not compute, so here it may only return settings and a question type, in a JSON shape enforced
while it generates and checked again against the design schema. The reply, and every number in it, is
written by the app from the heat model. The language model (Qwen3 1.7B through WebLLM) runs in the
browser, so the privacy argument of decision 4 still holds; on devices without WebGPU, word matching
does the same job. Both are scored on the same labelled messages, including a held-out set.

Revisited after scoring: on the same messages the language model did far worse than word matching
(F1 0.38 against 0.975 on 300 generated messages). It added settings the owner never mentioned and
often picked the wrong question. Word matching therefore reads every message, and the language model
reads only the ones word matching cannot. Whatever it sets still passes the schema check and shows in
the form and in the reply's "Updated:" line, so the owner can see and correct it.

## 6. One schema for every part

`schema/design.schema.json` (fields, options, physical values, rules) and `schema/changes.json` drive the
simulator, the models' inputs, the website form, the API's request checks and the language model's
output shape. Adding an option is one edit plus new simulations.

## 7. Single changes only

The proposal ranks single changes. Two changes together usually save less than the sum of both, so
combinations would need their own simulations; they are left for later work, and the website says so.

## 8. Al Dhafra: its own weather, Abu Dhabi's design day

The Al Dhafra region (about 2% of UAE villas) has three stations with typical-year files: Al Hamra on
the coast near Ruwais, where much of the region's housing is (used here), Dalma (an island) and Buhasa
(an inland oil field). Al Hamra is not in the ASHRAE tables, so it has no published cooling design day.
A design day derived from its own hours, calibrated on the six other stations, was tried and dropped:
ten of its twelve typical months are reanalysis fill that smooths the daily highs, so the derived day
came out about 1-2 C too mild and would have under-sized the AC. Al Dhafra villas are therefore
simulated with Al Hamra's hourly weather and sized on the published day of the nearest station that
has one, Abu Dhabi (`src/hdl/design_day.py`). Their yearly heat is less certain than elsewhere, and the
model card says so. Each set's manifest records which design day every region used, and a resumed
batch refuses to mix runs made on different days.

## 9. FastAPI for the served route

The API uses FastAPI with Uvicorn: requests are typed and validated, the interactive documentation at
`/docs` doubles as the API contract, and both libraries were already installed as dependencies of
MLflow, so the project gains no new code to trust. Requests are size-limited and checked against the
design schema before the model sees them; errors name the field and the reason.
