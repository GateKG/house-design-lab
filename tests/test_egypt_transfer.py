"""The Cairo test: the Egyptian dataset, the mapping of a UAE villa into its terms, and the scoring."""

import numpy as np
import pandas as pd
import pytest

from hdl.design import apply_change, change_catalog, defaults, option_values, schema
from hdl.evaluation import egypt_transfer as eg
from hdl.sim import spec

pytestmark = pytest.mark.skipif(not eg.SOURCE.exists(), reason="Egyptian source file missing")


@pytest.fixture(scope="module")
def source():
    return eg.load()


def test_source_file_has_every_input(source):
    assert len(source) == 12_000
    assert set(eg.INPUTS + [eg.LABEL]) <= set(source.columns)


def test_a_villa_becomes_a_box_with_its_ground_floor_and_height():
    d = defaults()
    x = eg.egypt_inputs(d)
    assert list(x) == eg.INPUTS
    footprint = spec.massing_params(d)["footprint_m2"]
    assert x["Length"] * x["Depth"] == pytest.approx(footprint, rel=1e-3)
    assert x["Height"] == pytest.approx(spec.FLOOR_HEIGHT_M * d["floors"])
    assert all(0 <= x[o] <= 1 for o in ("South", "East", "Nourth", "West"))


def test_turning_the_villa_moves_its_windows_between_directions():
    d = defaults()  # front faces west
    turned = apply_change(d, next(c for c in change_catalog() if c["id"] == "turn_180"))
    a, b = eg.egypt_inputs(d), eg.egypt_inputs(turned)
    assert a["West"] == pytest.approx(b["East"]) and a["East"] == pytest.approx(b["West"])


def test_every_uae_glass_is_outside_the_egyptian_glazing_range(source):
    top = source["UValue"].max()
    for glass in schema()["properties"]["glass_type"]["enum"]:
        assert option_values("glass_type", glass)["u"] > top


def test_site_energy_adds_lights_and_appliances():
    assert eg.other_kwh_per_m2() == pytest.approx(42.016, abs=0.01)
    assert eg.site_energy(30_000, 0, cop=3.0) == pytest.approx(10_000)


def test_scoring_with_a_stand_in_model(source):
    d = defaults()
    rows = [{"villa_id": "v1", "change_id": "base", "design": d}]
    for c in change_catalog()[:6]:
        rows.append({"villa_id": "v1", "change_id": c["id"], "design": apply_change(d, c)})
    df = pd.DataFrame(rows)
    df["location"], df["floor_area_m2"] = d["location"], float(d["floor_area_m2"])
    df["heat_total"] = 200_000 - 1_000 * np.arange(len(df))
    res = eg.compare(df, lambda x: x["UValue"].to_numpy() * 10_000, source)
    assert res["villas"] == 1
    assert res["inputs_outside_share"]["UValue"] == 1.0
    assert 0 <= res["change_runs_invisible_to_it"] <= 1
