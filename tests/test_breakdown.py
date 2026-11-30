"""Regression test of the heat breakdown, without EnergyPlus: `hdl.sim.runner.breakdown` must turn the report rows of
one real EnergyPlus run (tests/fixtures/breakdown_run.json, written by scripts/make_breakdown_fixture.py) into the
heat by element that run gave, for the cooling design day and for the year."""

import json
from pathlib import Path

import pandas as pd
import pytest

from hdl.sim.runner import WEATHER_FILE_RUN, breakdown
from hdl.uae_model import true_elements

FIXTURE = Path(__file__).parent / "fixtures" / "breakdown_run.json"
DESIGN_DAY = 1  # EnergyPlus's EnvironmentType of a design day (the year, from the weather file, is 3)


@pytest.fixture(scope="module")
def run():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rows(run):
    """The report rows of both environments together, in the shape `runner.parse_sql` hands to `breakdown`."""
    return pd.DataFrame(
        [
            {"key": key, "var": var, "env": int(env), "value": value}
            for env, by_var in run["report_rows_j"].items()
            for var, by_key in by_var.items()
            for key, value in by_key.items()
        ]
    )


def _environment(run, kind: int) -> dict:
    return next(e for e in run["environments"] if e["type"] == kind)


@pytest.mark.parametrize("kind", [DESIGN_DAY, WEATHER_FILE_RUN], ids=["design day", "year"])
def test_breakdown_reproduces_the_heat_by_element_of_a_real_run(run, rows, kind):
    env = _environment(run, kind)
    assert breakdown(rows, run["meta"], env["env"]) == pytest.approx(env["breakdown_kwh"], rel=1e-12, abs=1e-9)


def test_the_years_heat_comes_in_through_the_envelope_air_and_indoor_gains(run, rows):
    year = _environment(run, WEATHER_FILE_RUN)
    heat = true_elements(breakdown(rows, run["meta"], year["env"]))  # the six elements the model learns
    assert all(heat[e] > 0 for e in ("windows", "walls", "roof", "air", "indoor"))
    assert year["breakdown_kwh"]["cooling_total"] > 0
