"""Unit tests: the realistic and balanced villa samplers and the test/training plans (no EnergyPlus)."""

import json
from collections import Counter

import pytest

from hdl import config
from hdl import design as dz
from hdl.sim import population as P
from hdl.sim import testset as ts


def test_zone_shares_follow_the_villa_stock_and_add_up():
    shares = P.zone_shares()
    assert sum(shares.values()) == pytest.approx(1.0)
    assert max(shares, key=shares.get) == "dubai"  # the emirate with the most villas
    assert min(shares, key=shares.get) == "al_dhafra"
    assert shares["abu_dhabi"] > shares["al_ain"] > shares["al_dhafra"]


def test_allocation_is_exact_and_respects_the_minimum():
    counts = P.allocate(500, P.zone_shares(), minimum=30)
    assert sum(counts.values()) == 500
    assert min(counts.values()) >= 30
    with pytest.raises(ValueError):
        P.allocate(100, P.zone_shares(), minimum=20)


def test_real_outlines_cover_every_plan_family():
    shares = P.plan_shares()
    assert set(shares) == set(dz.schema()["properties"]["shape"]["enum"])
    assert sum(shares.values()) == pytest.approx(1.0)
    assert shares["box"] + shares["long_box"] > 0.5  # most real villas are rectangles


def test_realistic_sample_is_reproducible_valid_and_spread_over_zones():
    first = ts.sample_designs(250, seed=7)
    assert first == ts.sample_designs(250, seed=7)
    assert first != ts.sample_designs(250, seed=8)
    assert all(dz.is_valid(d) for d in first)
    assert min(Counter(d["location"] for d in first).values()) >= 30


def test_old_villas_get_old_construction_most_of_the_time():
    drawn = P.sample(2_000, seed=1)
    old = [d for d, period in drawn if period in ("pre1970", "1970_1990")]
    assert sum(d["walls"] == "none" for d in old) / len(old) > 0.7
    assert all(d["floors"] == 1 for d, period in drawn if period == "pre1970")


def test_balanced_sample_spreads_every_option_evenly_within_each_zone():
    drawn = P.sample(1_400, seed=3, minimum_per_zone=200, mode="balanced")
    assert all(dz.is_valid(d) for d, _ in drawn)
    for zone in P.zone_shares():
        villas = [d for d, _ in drawn if d["location"] == zone]
        for field in ("shape", "glass_type", "walls", "roof_shade", "floors", "roof_room"):
            counts = Counter(d[field] for d in villas).values()
            assert max(counts) - min(counts) <= 1, (zone, field)


def test_plans_put_single_villas_first_and_pairs_only_for_the_first_villas():
    designs = ts.sample_designs(250, seed=3)[:6]
    runs = ts.plan_runs(designs, with_changes=2, prefix="t")
    ids = [r["run_id"] for r in runs]
    assert len(ids) == len(set(ids))
    assert [r["change_id"] for r in runs[:6]] == [None] * 6  # every villa's own run comes first
    paired = {r["villa_id"] for r in runs if r["change_id"]}
    assert paired == {"t000", "t001"}
    assert len(runs) == 6 + len(dz.variants(designs[0])) + len(dz.variants(designs[1]))
    assert len(ts.plan_runs(designs, with_changes=True)) == 6 + sum(len(dz.variants(d)) for d in designs)


def _run():
    return {"run_id": "v000__base", "villa_id": "v000", "change_id": None, "design": dz.defaults()}


def _ok_raw(**extra):
    annual = dict.fromkeys(ts.ANNUAL_KEYS, 0.0) | {"cooling_total": 100_000.0, "sensible_closure_err": 100.0}
    raw = {"ok": True, "severe": 0, "warnings": 0, "wall_s": 1.0, "floor_area_m2": 500.0}
    return raw | {"annual_breakdown_kwh": annual, "features": {}} | extra


def test_a_run_without_a_design_day_peak_fails_the_quality_check():
    assert ts.summarise(_ok_raw(dd_dd_peak_kw=40.0), _run())["qa_passed"]
    assert not ts.summarise(_ok_raw(), _run())["qa_passed"]  # no design-day peak at all
    assert not ts.summarise(_ok_raw(dd_dd_peak_kw=0.0), _run())["qa_passed"]


def test_each_record_carries_the_design_day_it_was_sized_on():
    run = _run() | {"design_day_sha256": "abc"}
    assert ts.summarise(_ok_raw(dd_dd_peak_kw=40.0), run)["design_day_sha256"] == "abc"


def _rec(zone, stamp=None):
    return {"design": dz.defaults() | {"location": zone}, "design_day_sha256": stamp}


def test_resuming_refuses_runs_made_on_another_or_an_unknown_design_day():
    now = {"al_dhafra": "new", "dubai": "d"}
    # the records' own fingerprints decide, whatever the last manifest says
    assert ts.design_day_conflicts([_rec("al_dhafra", "new"), _rec("dubai", "d")], now, {}) == {}
    assert ts.design_day_conflicts([_rec("al_dhafra", "old")], now, {"al_dhafra": "new"}) == {"al_dhafra": "changed"}
    # a pilot or a partial run left a manifest without the zone: stamped records still catch the change
    assert ts.design_day_conflicts([_rec("al_dhafra", "old")], now, {"dubai": "d"}) == {"al_dhafra": "changed"}
    # records from before stamping fall back to the manifest, or are unknown without it
    assert ts.design_day_conflicts([_rec("al_dhafra")], now, {"al_dhafra": "new"}) == {}
    assert ts.design_day_conflicts([_rec("al_dhafra")], now, {"al_dhafra": "old"}) == {"al_dhafra": "changed"}
    assert ts.design_day_conflicts([_rec("al_dhafra")], now, {}) == {"al_dhafra": "unknown"}
    # a zone deferred this time (not in today's days) is left alone
    assert ts.design_day_conflicts([_rec("fujairah", "x")], now, {}) == {}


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


def test_packed_results_read_back_the_same_and_pack_identically(tmp_path):
    from hdl.sim.testset import pack_results, read_results, results_file

    recs = [
        {"run_id": "v001__base", "villa_id": "v001", "cooling_kwh": 1.0},
        {"run_id": "v000__base", "villa_id": "v000", "cooling_kwh": 2.0},
        {"run_id": "v001__base", "villa_id": "v001", "cooling_kwh": 3.0},  # a retry: the later line wins
    ]
    (tmp_path / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    assert results_file(tmp_path).name == "runs.jsonl"
    first = pack_results(tmp_path).read_bytes()
    assert pack_results(tmp_path).read_bytes() == first  # byte-identical
    packed = read_results(tmp_path / "runs.jsonl.gz")
    assert packed == read_results(tmp_path / "runs.jsonl")
    assert packed["v001__base"]["cooling_kwh"] == 3.0
    (tmp_path / "runs.jsonl").unlink()
    assert results_file(tmp_path).name == "runs.jsonl.gz"


def test_the_training_plan_drops_every_villa_and_change_of_the_test_plan(monkeypatch):
    small = {"n": 12, "seed": 3, "minimum_per_zone": 0, "mode": "realistic", "pairs": 12, "prefix": "v"}
    monkeypatch.setitem(ts.SETS, "test", small)
    key = lambda r: json.dumps(r["design"], sort_keys=True)  # noqa: E731
    test = {key(r) for r in ts.plan_set("test")}  # every villa with all its changes
    monkeypatch.setitem(ts.SETS, "train", small | {"prefix": "t", "pairs": 4})  # the very same villas
    assert ts.plan_set("train") == []
    monkeypatch.setitem(ts.SETS, "train", small | {"seed": 4, "prefix": "t", "pairs": 4})  # other villas
    train = ts.plan_set("train")
    assert train and test.isdisjoint(key(r) for r in train)


def test_no_villa_or_change_is_in_both_committed_sets():
    def keys(folder):
        return {json.dumps(r["design"], sort_keys=True) for r in ts.read_results(folder / "runs.jsonl.gz").values()}

    assert keys(config.DATA_DIR / "uae_trainset").isdisjoint(keys(config.DATA_DIR / "uae_testset"))


def test_the_committed_run_files_match_their_manifests():
    for name in ("uae_testset", "uae_trainset"):
        folder = config.DATA_DIR / name
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        packed = folder / manifest["packed_file"]
        assert ts.sha256(packed) == manifest["packed_sha256"], name
        assert len(ts.read_results(packed)) == manifest["packed_runs"] == manifest["n_runs_recorded"], name


def test_a_batch_stops_before_any_run_when_energyplus_is_missing(monkeypatch, tmp_path):
    from hdl import weather

    run = {"run_id": "v000__base", "villa_id": "v000", "change_id": None, "design": dz.defaults(), "period": None}
    monkeypatch.setattr(ts, "plan_set", lambda kind: [dict(run)])
    monkeypatch.setattr(weather, "available", lambda zone: True)
    monkeypatch.setattr(ts, "design_day_sha256", lambda zone: "x")

    def missing():
        raise RuntimeError("EnergyPlus is not configured: set HDL_ENERGYPLUS_DIR (see .env.example).")

    monkeypatch.setattr(config, "energyplus_exe", missing)
    with pytest.raises(SystemExit, match="EnergyPlus is not configured.*No run was started"):
        ts.run_set("test", tmp_path, workers=1)
    assert not (tmp_path / "runs.jsonl").exists()


def test_a_run_that_hangs_is_stopped_and_recorded_as_failed(monkeypatch, tmp_path):
    import subprocess

    from hdl.sim import runner

    monkeypatch.setattr(config, "energyplus_exe", lambda: tmp_path / "energyplus")
    monkeypatch.setattr(config, "runs_dir", lambda: tmp_path)

    def hangs(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(runner.subprocess, "run", hangs)
    rec = ts.simulate({"run_id": "hangs", "villa_id": "v", "change_id": None, "design": dz.defaults()})
    assert not rec["ok"] and not rec["qa_passed"]
    assert f"did not finish within {runner.RUN_TIMEOUT_S} s" in rec["error"]
