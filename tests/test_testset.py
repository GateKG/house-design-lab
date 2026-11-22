"""Unit tests: sampling and planning the Abu Dhabi villa test set (no EnergyPlus needed)."""

from collections import Counter

from hdl import design as dz
from hdl.sim import testset as ts


def test_sample_is_reproducible_and_valid():
    first = ts.sample_designs(20, seed=7)
    assert first == ts.sample_designs(20, seed=7)
    assert first != ts.sample_designs(20, seed=8)
    assert all(dz.is_valid(d) for d in first)


def test_shapes_are_balanced():
    counts = Counter(d["shape"] for d in ts.sample_designs(300))
    assert set(counts.values()) == {60}


def test_plan_has_a_base_run_and_every_fitting_change_for_each_villa():
    designs = ts.sample_designs(5)
    runs = ts.plan_runs(designs)
    ids = [r["run_id"] for r in runs]
    assert len(ids) == len(set(ids))
    for i, design in enumerate(designs):
        villa = [r for r in runs if r["villa_id"] == f"v{i:03d}"]
        assert villa[0]["change_id"] is None
        assert villa[0]["design"] == design
        assert len(villa) == 1 + len(dz.variants(design))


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
    }
    rec = ts.summarise(raw, _run())
    assert rec["closure_pct"] == 5.0
    assert not rec["qa_passed"]
    annual["sensible_closure_err"] = 100.0
    assert ts.summarise(raw, _run())["qa_passed"]
