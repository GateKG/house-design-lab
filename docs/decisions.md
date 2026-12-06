# Design decisions

Each entry records a decision, why it was taken, the alternatives considered and what it costs. The first
one is the main change from the proposal.

## 1. Train on EnergyPlus runs of UAE villas made for this project, not on borrowed simulations

**Proposal:** train on public simulated datasets (NREL ResStock for the US, an Egyptian hot-arid
dataset) and apply the models to UAE villas.

**What I found:** the US model is accurate at home (CV(RMSE) 8.1% on unseen US homes; best upgrade in
its top three for 99% of Arizona homes), but on the 925 simulated UAE test villas it under-predicts the
yearly heat by 59% on average (CV(RMSE) 68.5%), names the largest heat source correctly for only
65% of them, and its top three holds the best change for 70% of villas, against 73% for a
fixed rule of thumb. UAE villas sit outside the US data in climate, size and construction
(`hdl evaluate-uae`). A model trained on the Egyptian dataset (Elbeltagi et al., 2024) is as good at home
(8.9%), but it has one weather file (Cairo), uninsulated walls only and glazing U-values of at most
1.2 W/m2K, below every glass type in the catalogue: every UAE villa falls outside its inputs, 30% of the
changes are invisible to it, and its top three holds the best change for 38% of villas
(`hdl evaluate-egypt`).

**Decision:** simulate UAE villas (EnergyPlus 26.2, the weather of each region, a typical UAE household's
usage) and train the shipped model on them. The US and Egyptian models stay in the project as transfer
tests ("Phoenix test", "Cairo test").

**Alternatives:** recalibrate the US model with a few UAE runs (it would still lack UAE climates,
humidity and construction in its training range); a UAE dataset (none with villa heat by element exists:
ArchEGraph covers offices only).

**Cost:** 74,934 EnergyPlus runs (about 17.5 hours on one laptop), and a simulator in the code base.

## 2. Test villas like the real stock, training villas spread over every option

The test set samples villas to match the UAE stock by emirate, building age, size and plan shape
(sources in `data/README.md`), because the scores should describe the villas owners actually have.
Floors, glass amounts, facing and colours have no public counts, so they are assumed or random
(`src/hdl/sim/population.py`). The
training set spreads villas evenly over every option and region so that the model sees each option's
effect often enough. No test villa, nor any changed version of it, is in the training set, and model
choices use a validation split of whole training villas (a villa and its changed versions are never on
both sides of a split).

**Alternatives:** one random split of a single sample (the test scores would then over-represent options
that are rare in real villas, and the training set would see too few of the rare upgrades).

**Cost:** two samplers to maintain; test scores describe today's stock, not every possible villa.

## 3. One model per heat element, per m2 of floor, with physics inputs

The heat breakdown is the product, so each element (windows, walls, roof, ground, outside air, people
and appliances) has its own LightGBM model, and the total is their sum, so the parts always add up. The
targets are per m2 of floor, so one model covers villas from 250 to 1,200 m2. The inputs are physical
descriptors (glass area by direction times its solar gain coefficient, wall area times U-value, roof
area in the sun, air changes times volume, climate statistics) alongside a few form fields (floor area, floors,
and plan shape and region as codes), which lets
the model generalise to plan shapes it has not seen (checked in the evaluation).

**Alternatives, measured on validation villas:** one model of the total on the same inputs
(2.01% against 1.31% for the summed elements), which could not show the breakdown;
scikit-learn HistGradientBoosting with the same inputs, targets and 40-trial budget (1.28% against
1.31% for LightGBM; HistGradientBoosting was told that plan shape and region are categories, while
LightGBM splits their codes as numbers, as the shipped model does). The challenger came out level, 0.024 
points ahead; LightGBM was kept because its ONNX export is the path the website and the API run and the
release check verifies, and a new learner would need a new export path and new parity checks for that
small gain.

**Cost:** seven model files instead of one (6.3 MB to download, gzip-compressed); the summed elements
inherit EnergyPlus's own 0.35% gap between its element heats and the heat removed.

## 4. Run the model in the visitor's browser; serve the same files from an API

The model is exported to ONNX and runs in the browser with onnxruntime-web: nothing the owner enters
leaves the page, hosting is a free static site, and there is no server to keep running. The same ONNX
files run in a small JSON API (`hdl serve`, Docker) for other programs. Training/serving skew is guarded
three ways: inputs and tree thresholds are single precision everywhere, every runtime uses one input
encoding, and Python, TypeScript and the API all reproduce the same golden cases (the website also ranks
changes exactly as the API does).

**Alternatives:** only an API (every visitor's villa would be sent to a server, and the server must stay
up); a smaller model in the browser (fewer trees cost accuracy; not measured).

**Cost:** a first visit downloads 21.2 MB (the model files gzip-compressed, 6.3 MB, and the
onnxruntime WebAssembly file, 14.8 MB), within the budget the website's tests enforce; ranking a villa's
changes then takes about 7 ms on a laptop in headless Chrome on one thread, and 5 ms in Node with the same
onnxruntime-web build (`results/web_speed_browser.json`, `results/web_speed.json`). The served API, for
comparison, needs 20 ms per ranking at the median, network aside (`results/api_speed.json`). The geometry is
written twice, in Python and TypeScript.

## 5. The language model chooses settings; the app writes every answer

The assistant lets owners describe their villa in their own words. A language model can state numbers
it did not compute, so here it may only return settings and a question type, in a JSON shape enforced
while it generates and checked again against the design schema. The reply, and every number in it, is
written by the app from the heat model. The language model (Qwen3 1.7B through WebLLM) runs in the
browser, so the privacy argument of decision 4 still holds; on devices without WebGPU, word matching
does the same job. Both are scored on the same labelled messages: 300 generated from templates, 31
development messages and 20 more the coding assistant wrote one by one. The 20 were committed with the
first rules, and some rule words appear only in them, so they are development data too. The test is a blind
set of 100 messages that AI agents wrote and labelled after the rules were frozen, from prompts that held a labelling guide but not the rules or the code, each label confirmed by a second agent on another model (`results/assistant_blind_set.json`);
their labelling guide shares some of the rules' phrasing (F1 0.910 on all 100, 0.884 on the 53 that reuse none of the guide's phrases, examples or places).

Revisited after scoring: on the same messages the language model did far worse than word matching
(F1 0.38 against 0.975 on 300 generated messages; 0.50 against 0.973 on the 20 the coding assistant wrote). It added
settings the owner never mentioned and often picked the wrong question. Word matching therefore reads
every message, and the language model reads only the ones word matching cannot. Whatever it sets still
passes the schema check and shows in the reply's "Updated:" line, and one Undo restores the villa.

Revisited again for v1.3, after a panel of graders marked the replies: a question that asks whether to
make a change ("Should I invest in better insulation?", "Is it worth changing to solar-control glass?")
no longer sets that change. The reply prices the best option for each setting named against the villa as
it is, says where it ranks among all the changes, and names the change that cuts the most. Replies now
lead with the villa's own heat and bill, say which tariff prices the bill, and mark free changes as
design-stage only. With the rules frozen after these changes, word matching scores F1 0.910 (95% interval
0.881-0.938) on the blind set, 0.95 on the question type, and reads 63 of the 100 messages completely
right. Its misses show what to add next: neighbourhood names it does not know, glass percentages given
"on both sides", compass abbreviations (NE, SE), "first floor much smaller" and "old" for a leaky villa.
They are left for a later release, with a new blind set, because changing the rules now would turn this
set into development data.

In v1.8 a review of everyday owner questions ("What would be the best type of windows to use?", "What size AC
do I need?") found that questions about a topic got a general summary, and some set the setting they asked about.
Word matching now prices the options of the topic a question names without changing the form, answers the AC
size, and gives fixed lines for greetings and topics the tool does not cover. Two general fixes (the verb "face",
and "heat coming through" as a where-does-heat-come-in question) came from a look at the blind set's changed
readings. So the v1.8 blind scores (F1 0.915, 0.893 on the stricter subset, question type 0.94) are no longer a
clean test; the scores at the freeze, above, are.

**Alternatives:** a hosted large language model (better reading, but every message would leave the
device and need a paid key); no language model (word matching alone reaches 0.910 on the blind set, written by five owner personas
that never saw the rules or the code).

**Cost:** an optional 1 GB download for visitors who turn it on; a second parser to evaluate.

## 6. One schema for every part

`schema/design.schema.json` (fields, options, physical values, rules, and the plan geometry in
`x-geometry`) and `schema/changes.json` drive the simulator, the models' inputs, the website form, the
API's request checks and contract (`/docs`) and the language model's output shape. `docs/extending.md`
lists what else must change to add a plan shape, a region or a glass type.

**Alternatives:** separate definitions per part (they drift apart; the contract tests would have to catch
every difference).

**Cost:** the website's TypeScript must read the same schema, and every change to it is a cross-language
change covered by contract tests.

## 7. Single changes only

The proposal ranks single changes. Two changes together usually save less than the sum of both, so
combinations would need their own simulations; they are left for later work, and the website says so.

**Alternatives:** sum single changes (overstates the saving); simulate pairs (about 250 runs per villa).

**Cost:** owners who plan several changes get no combined figure.

## 8. Al Dhafra: its own weather, Abu Dhabi's design day

The Al Dhafra region (about 2% of UAE villas) has three stations with typical-year files: Al Hamra on
the coast near Ruwais, where much of the region's housing is (used here), Dalma (an island) and Buhasa
(an inland oil field). Al Hamra is not in the ASHRAE tables, so it has no published cooling design day.
A design day derived from its own hours, calibrated on the six other stations, was tried and dropped:
ten of its twelve typical months are reanalysis fill that smooths the daily highs, so the derived day
came out about 1-2 °C too mild and would have undersized the AC. Al Dhafra villas are therefore
simulated with Al Hamra's hourly weather and sized on the published day of the nearest station that
has one, Abu Dhabi (`src/hdl/design_day.py`). Their yearly heat is less certain than elsewhere, and the
model card says so. Each set's manifest records which design day every region used, and a resumed
batch refuses to mix runs made on different days.

**Alternatives:** leave Al Dhafra out (the site could not serve 2% of villas); the derived day (too mild).

**Cost:** Al Dhafra's AC sizes rest on another station's design day.

## 9. FastAPI for the served route

The API uses FastAPI with Uvicorn: requests are typed and validated, and the OpenAPI document at `/docs`
is the contract, carrying the design schema itself and typed answers and errors. Requests are limited to
64 KB as they are received and checked against the design schema before the model sees them; errors name
the field and the reason. The Docker image installs only the serving dependencies.

**Alternatives:** Flask (no typed contract out of the box); serving from Node with onnxruntime-node
(would split the model code across two server languages).

**Cost:** one more process to run where an API is wanted; it is built and smoke-tested in CI but not
hosted anywhere.

## 10. Working alone: straight to main, with CI on every push

The proposal described issues, feature branches and pull requests merged when CI passes. Working alone,
I committed straight to `main` and relied on CI running on every push (lint, types, tests on Linux and
Windows, the website, the API container) and on tagged releases (`v1.0` to `v1.10.3`).

**Alternatives:** pull requests reviewed by nobody else (the same checks, more ceremony).

**Cost:** no review record in pull requests; a failing push is fixed by the next commit, not blocked.

## 11. The front of a letter-shaped plan (L, T, U, H, Z) is its north side

The simulator puts every villa's front on the plan's west side, so a U's front was the outer wall of one
arm and, with its front to the north, the U opened to the east. Owners read the letter shapes (L, T, U, H, Z) upright, a U by its open side, a T by its long bar, so I
made the top of each letter its front. It is the same simulated
villa, renamed: the website and the API turn the plan a quarter turn and give the four glass sides the
simulator's names before pricing it (front to its left side, back to its right, left to its back, right to
its front). Each side keeps the glass range its simulated wall had, so the front of an L, T, U, H or Z takes 10 to
35% glass, not 50%. The shape picker draws every shape with its front facing north.

**Alternatives:** keep the arm wall as the front and only label it (true, but a U facing north looked
sideways to everyone who tried it); re-simulate the five shapes with the front on the north side (days of
runs and a retrained model).

**Cost:** the front of an L, T, U, H or Z allows less glass than the other shapes', and the training data, the
test set and the simulator keep the old names, so code that reads them must not rename them again.

