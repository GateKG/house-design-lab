"""Unit tests: the representative villa sampler and the test/training plans (no EnergyPlus needed)."""

from collections import Counter

import pytest

from hdl import design as dz
from hdl.sim import population as P
from hdl.sim import testset as ts


def test_zone_shares_follow_the_villa_stock_and_add_up():
    shares = P.zone_shares()
    assert sum(shares.values()) == pytest.approx(1.0)
    assert max(shares, key=shares.get) == "dubai"  # the emirate with the most villas
    assert min(shares, key=shares.get) == "al_dhafra"
    # Abu Dhabi emirate's villas are split by its census buildings: city > Al Ain > Al Dhafra
    assert shares["abu_dhabi"] > shares["al_ain"] > shares["al_dhafra"]


def test_allocation_is_exact_and_respects_the_minimum():
    counts = P.allocate(300, P.zone_shares(), minimum=20)
    assert sum(counts.values()) == 300
    assert min(counts.values()) >= 20
    big = P.allocate(10_000, P.zone_shares())
    assert sum(big.values()) == 10_000
    assert big["dubai"] == pytest.approx(10_000 * P.zone_shares()["dubai"], abs=1)
    with pytest.raises(ValueError):
        P.allocate(100, P.zone_shares(), minimum=20)


@pytest.mark.parametrize(
    ("corners", "compactness", "shape"),
    [(4, 0.78, "box"), (4, 0.65, "long_box"), (6, 0.6, "l"), (8, 0.5, "u"), (12, 0.4, "courtyard")],
)
def test_outline_corners_give_the_plan_shape(corners, compactness, shape):
    assert P.shape_from_outline(corners, compactness) == shape


def test_sample_is_reproducible_valid_and_spread_over_zones():
    first = ts.sample_designs(140, seed=7)
    assert first == ts.sample_designs(140, seed=7)
    assert first != ts.sample_designs(140, seed=8)
    assert all(dz.is_valid(d) for d in first)
    assert set(Counter(d["location"] for d in first).values()) >= {20}


def test_old_villas_get_old_construction_most_of_the_time():
    drawn = P.sample(2_000, seed=1)
    old = [d for d, period in drawn if period in ("pre1970", "1970_1990")]
    share_uninsulated = sum(d["walls"] == "none" for d in old) / len(old)
    assert share_uninsulated > 0.7  # typical choice kept ~70% of the time, plus random picks of "none"
    assert {d["walls"] for d, _ in drawn} == {"none", "safat", "estidama"}  # every option still appears


def test_test_plan_has_every_fitting_change_and_train_plan_has_none():
    designs = ts.sample_designs(140, seed=3)[:5]
    runs = ts.plan_runs(designs, with_changes=True)
    ids = [r["run_id"] for r in runs]
    assert len(ids) == len(set(ids))
    for i, design in enumerate(designs):
        villa = [r for r in runs if r["villa_id"] == f"v{i:03d}"]
        assert villa[0]["change_id"] is None and villa[0]["design"] == design
        assert len(villa) == 1 + len(dz.variants(design))
    assert len(ts.plan_runs(designs, with_changes=False, prefix="t")) == 5


def _run():
    return {"run_id": "v000__base", "villa_id": "v000", "change_id": None, "design": dz.defaults()}


def test_failed_runs_are_recorded_not_raised():
    rec = ts.summarise({"ok": False, "parse_error": "boom"}, _run())
    assert rec["ok"] is False
    assert rec["qa_passed"] is False
    assert "boom" in rec["error"]


def test_quality_check_flags_a_heat_breakdown_that_does_not_add_up():
    annual = dict.fromkeys(ts.ANNUAL_KEYS, 0.0) | {"cooling_total": 100_000.0, "sensible_closure_err": 5_000.0}
    raw = {
        "ok": True,
        "severe": 0,
        "warnings": 0,
        "wall_s": 1.0,
        "floor_area_m2": 500.0,
        "annual_breakdown_kwh": annual,
        "features": {},
        "dd_dd_peak_kw": 40.0,
    }
    rec = ts.summarise(raw, _run())
    assert rec["closure_pct"] == 5.0
    assert not rec["qa_passed"]
    assert rec["peak_kw_design_day"] == 40.0
    annual["sensible_closure_err"] = 100.0
    assert ts.summarise(raw, _run())["qa_passed"]
