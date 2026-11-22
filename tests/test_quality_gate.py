"""Quality gates: the shipped model's recorded scores must clear these floors, or CI fails and the
website does not deploy (`.github/workflows/pages.yml` runs this file first).

The proposal's targets are reported in the README and the report; the floors here are what users are
never shown less than: the ASHRAE Guideline 14 limit for yearly heat, a top-three rate above a fixed rule
of thumb, a passed release check (ONNX equals Python), and the assistant's F1.
"""

import json

import pytest

from hdl import config

MODEL_SCORES = config.RESULTS_DIR / "uae_model.json"
PARITY = config.ROOT / "models" / "uae_heat" / "parity.json"
ASSISTANT = config.RESULTS_DIR / "assistant_word_matching.json"

pytestmark = pytest.mark.skipif(not MODEL_SCORES.exists(), reason="the final UAE model has not been scored yet")


@pytest.fixture(scope="module")
def test_scores():
    return json.loads(MODEL_SCORES.read_text(encoding="utf-8"))["test"]


def test_yearly_heat_is_within_the_ashrae_limit(test_scores):
    assert test_scores["target1_total"]["cv_rmse_pct"] <= 15.0


def test_ranking_beats_a_fixed_rule_of_thumb(test_scores):
    t3 = test_scores["target3"]
    assert t3["target3_top3_hit"] >= 0.90
    assert t3["target3_top3_hit"] > t3["rule_of_thumb_top3_hit"]


def test_the_shipped_onnx_files_passed_the_release_check():
    assert json.loads(PARITY.read_text(encoding="utf-8"))["passed"] is True


def test_the_assistant_fills_the_form_with_an_f1_of_at_least_0_90():
    assert json.loads(ASSISTANT.read_text(encoding="utf-8"))["generated"]["fieldF1"] >= 0.90
