"""Quality gates on the shipped UAE model: CI fails, and the website does not deploy, unless they pass
(`.github/workflows/pages.yml` runs the whole test suite before it builds the site).

For the heat model the gate does not trust recorded numbers. It scores the shipped ONNX files (models/uae_heat,
the files the website and the API run) on the committed test villas (data/uae_testset/runs.jsonl.gz), checks
that this reproduces the scores recorded in results/uae_model_test.json, and that those files are the ones the
release check passed. The floors sit between the proposal's targets and the measured scores (CV(RMSE) at most
1.5% against 0.99% measured; best change in the top three for at least 98% against 100%), so a clearly worse
model fails the build; the proposal's own targets (CV(RMSE) at most 10%, the best change in the top three for at
least 95% of villas, assistant F1 at least 0.90) are no tighter than these floors.

The assistant runs in TypeScript, so its scores are re-made by the website's tests instead: on every run they
score word matching on every labelled message and fail unless the result equals the record this gate reads
(results/assistant_word_matching.json; web/src/test/assistant-scores.test.ts). This gate holds that record to
the floors.
"""

import json

import pytest

from hdl import config
from hdl.evaluation import uae_model_test as S
from hdl.models.export import sha256
from hdl.sim.testset import results_file
from hdl.uae_model import load_table

FOLDER = config.ROOT / "models" / "uae_heat"
TEST_SET = config.DATA_DIR / "uae_testset"
RECORDED = config.RESULTS_DIR / "uae_model_test.json"
ASSISTANT = config.RESULTS_DIR / "assistant_word_matching.json"
FLOORS = {
    "cv_rmse_pct": 1.5,  # at most; measured about 1.0 (proposal: 10; ASHRAE Guideline 14: 15)
    "within_10pct": 0.99,  # share of test villas within 10% of EnergyPlus; measured 1.0
    "largest_source": 0.95,  # measured about 0.98
    "top3": 0.98,  # best change in the model's top three; measured 1.0 (proposal: 0.95)
    "ac_within_half_ton": 0.98,  # measured about 0.997
    "assistant_generated_f1": 0.95,  # measured 0.975 (proposal: 0.90)
    "assistant_hand_written_f1": 0.90,  # measured 0.987 on 20 messages written with the rules (not a clean test)
    # the test: 100 messages written and labelled blind to the rules and the code; 0.910 at the freeze, 0.915 in v1.8
    "assistant_blind_f1": 0.90,  # the proposal's target
}


@pytest.fixture(scope="module")
def recorded():
    return json.loads(RECORDED.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rescored():
    return S.quick_scores(FOLDER, load_table(results_file(TEST_SET)))


def test_the_shipped_files_are_the_released_and_scored_files(recorded):
    released = S.verify_files(FOLDER)  # raises if a file differs from the release record in model.json
    assert recorded["model_files_sha256"] == released


def test_the_scores_were_made_from_the_committed_test_villas(recorded):
    assert recorded["test_runs_sha256"] == sha256(TEST_SET / "runs.jsonl.gz")
    assert recorded["test_manifest_sha256"] == sha256(TEST_SET / "manifest.json")


def test_the_release_check_passed():
    parity = json.loads((FOLDER / "parity.json").read_text(encoding="utf-8"))
    assert parity["passed"] is True
    assert max(parity["parity_max_gap_kwh_per_m2"].values()) <= parity["limit"]
    assert parity["peak_max_gap_kw_per_m2"] <= parity["peak_limit"]


def test_scoring_the_shipped_files_again_gives_the_recorded_scores(recorded, rescored):
    now, then = rescored["test"], recorded["test"]
    for key in ("cv_rmse_pct", "nmbe_pct", "within_10pct"):
        assert now["target1_total"][key] == pytest.approx(then["target1_total"][key], abs=1e-9)
    assert now["target2_largest_source"]["accuracy"] == then["target2_largest_source"]["accuracy"]
    for key in ("target3_top3_hit", "top1_hit", "rule_of_thumb_top3_hit"):
        assert now["target3"][key] == then["target3"][key]
    assert now["target3"]["free_changes"] == then["target3"]["free_changes"]
    assert rescored["peak"]["ac_size_within_half_ton"] == recorded["peak"]["ac_size_within_half_ton"]


def test_yearly_heat_stays_accurate(rescored):
    t1 = rescored["test"]["target1_total"]
    assert t1["cv_rmse_pct"] <= FLOORS["cv_rmse_pct"]
    assert t1["within_10pct"] >= FLOORS["within_10pct"]


def test_the_largest_heat_source_is_named_correctly(rescored):
    assert rescored["test"]["target2_largest_source"]["accuracy"] >= FLOORS["largest_source"]


def test_the_ranking_finds_the_best_change_and_beats_a_rule_of_thumb(rescored):
    t3 = rescored["test"]["target3"]
    assert t3["target3_top3_hit"] >= FLOORS["top3"]
    assert t3["target3_top3_hit"] > t3["rule_of_thumb_top3_hit"]


def test_the_ac_size_is_within_half_a_ton(rescored):
    assert rescored["peak"]["ac_size_within_half_ton"] >= FLOORS["ac_within_half_ton"]


def test_the_assistant_reads_descriptions_well_enough():
    scores = json.loads(ASSISTANT.read_text(encoding="utf-8"))
    assert scores["generated"]["fieldF1"] >= FLOORS["assistant_generated_f1"]
    assert scores["heldout"]["fieldF1"] >= FLOORS["assistant_hand_written_f1"]
    assert scores["blind"]["cases"] == 100
    assert scores["blind"]["fieldF1"] >= FLOORS["assistant_blind_f1"]
