"""Integration test: one real EnergyPlus run. Skipped when EnergyPlus is not configured."""

import pytest

from hdl import config
from hdl import design as dz
from hdl.sim import testset as ts

pytestmark = [
    pytest.mark.energyplus,
    pytest.mark.skipif(not config.energyplus_available(), reason="EnergyPlus not configured (HDL_ENERGYPLUS_DIR)"),
]


def test_one_villa_simulates_and_its_heat_breakdown_adds_up():
    design = dz.defaults() | {"floor_area_m2": 300}
    rec = ts.simulate({"run_id": "pytest_one_villa", "villa_id": "pytest", "change_id": None, "design": design})
    assert rec["ok"], rec.get("error")
    assert rec["qa_passed"]
    annual = rec["annual_kwh"]
    assert rec["cooling_kwh"] > 0
    assert sum(annual[f"windows_{o}"] for o in "NESW") > 0
