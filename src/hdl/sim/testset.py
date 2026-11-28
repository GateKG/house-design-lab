"""EnergyPlus batches of UAE villas: the test set and the training set.

Both sets come from the UAE villa population in `population.py`, with different random seeds (see SETS).
- Test set (925 villas whose region, age, plan shape and size follow the real villa stock, at least 30 per
  region; floors, glass, facing and colours are assumed or random): each villa plus every single change
  that fits it, so the true best change is known. Used only to test models.
- Training set (20,000 villas, every option spread evenly, at least 700 per region): one run per villa, plus every
  single change for the first 2,840 villas. No test villa or changed version of one is in it.

Results are appended as one JSON line per run (`runs.jsonl`); running the same command again resumes,
skipping runs already recorded. `pack_results` stores a finished set compactly (`runs.jsonl.gz`).
"""

from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import gzip
import hashlib
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from .. import config
from .. import design as dz
from . import population, runner
from .spec import USAGE_FILE, to_spec

# Breakdown keys kept from each run (kWh of heat over the year; + = heat entering the rooms)
ANNUAL_KEYS = (
    [f"windows_{o}" for o in "NESW"]
    + [f"window_solar_{o}" for o in "NESW"]
    + [f"walls_{o}" for o in "NESW"]
    + ["roof", "ground_floor", "interzone", "partition", "internal_mass"]
    + ["infiltration_sensible", "infiltration_latent", "internal_total", "internal_latent"]
    + ["cooling_total", "cooling_sensible", "cooling_latent", "heating_total", "heating_sensible"]
    + ["sensible_closure_err"]
)
CLOSURE_LIMIT_PCT = 3.0  # the heat breakdown must add up to the heat removed within 3%
EUI_RANGE = (30.0, 800.0)  # plausible yearly cooling heat per m2 for a UAE villa
SETS: dict[str, dict[str, Any]] = {
    # 80% of all runs train, 20% test (about 60,000 and 15,000 runs).
    # Test: realistic villas, each with every single change that fits it (the truth for all three targets).
    "test": {"n": 925, "seed": 2026, "minimum_per_zone": 30, "mode": "realistic", "pairs": 925, "prefix": "v"},
    # Training: every option spread evenly; the first 2,840 villas also get every single change (before/after pairs).
    "train": {"n": 20_000, "seed": 7001, "minimum_per_zone": 700, "mode": "balanced", "pairs": 2_840, "prefix": "t"},
}


def sample_designs(n: int, seed: int = 2026, minimum_per_zone: int = 30, mode: str = "realistic") -> list[dz.Design]:
    """Villa designs from `population.sample` (realistic for testing, balanced for training)."""
    return [d for d, _ in population.sample(n, seed, minimum_per_zone, mode)]


def plan_runs(designs: list[dz.Design], with_changes=True, prefix: str = "v", periods=None) -> list[dict]:
    """One run per villa, then one run per single change that fits it for the first `with_changes` villas
    (True means all). Every villa's own run comes before any change run, so a partly finished batch
    already holds a complete set of single villas."""
    n_pairs = len(designs) if with_changes is True else int(with_changes or 0)
    width = max(3, len(str(len(designs) - 1)))
    ids = [f"{prefix}{i:0{width}d}" for i in range(len(designs))]
    runs = [
        {
            "run_id": f"{v}__base",
            "villa_id": v,
            "change_id": None,
            "design": d,
            "period": periods[i] if periods else None,
        }
        for i, (v, d) in enumerate(zip(ids, designs, strict=True))
    ]
    for i in range(min(n_pairs, len(designs))):
        for change, changed in dz.variants(designs[i]):
            runs.append(
                {
                    "run_id": f"{ids[i]}__{change['id']}",
                    "villa_id": ids[i],
                    "change_id": change["id"],
                    "design": changed,
                    "period": periods[i] if periods else None,
                }
            )
    return runs


def plan_set(kind: str) -> list[dict]:
    """The planned runs of the test or training set (SETS); no training villa matches a test villa or a
    changed copy of one."""
    cfg = SETS[kind]
    drawn = population.sample(cfg["n"], cfg["seed"], cfg["minimum_per_zone"], cfg["mode"])
    if kind == "train":  # never train on a villa that is also in the test set, nor on one of its changes
        test_keys = {json.dumps(r["design"], sort_keys=True) for r in plan_set("test")}
        drawn = [(d, p) for d, p in drawn if json.dumps(d, sort_keys=True) not in test_keys]
    designs, periods = [d for d, _ in drawn], [p for _, p in drawn]
    return plan_runs(designs, cfg["pairs"], cfg["prefix"], periods)


def summarise(raw: dict, run: dict) -> dict:
    """Keep only what the evaluation needs (about 2 KB per run) and add quality checks."""
    rec = {
        "run_id": run["run_id"],
        "villa_id": run["villa_id"],
        "change_id": run["change_id"],
        "period": run.get("period"),
        "design": run["design"],
        "ok": bool(raw.get("ok")),
        "severe": raw.get("severe"),
        "warnings": raw.get("warnings"),
        "wall_s": round(float(raw.get("wall_s", 0.0)), 2),
        "design_day_sha256": run.get("design_day_sha256"),  # which design day sized it (see run_set)
    }
    if not rec["ok"]:
        rec["error"] = (raw.get("parse_error") or raw.get("stdout_tail") or "unknown error")[-800:]
        rec["qa_passed"] = False
        return rec
    annual = raw["annual_breakdown_kwh"]
    floor_area = float(raw["floor_area_m2"])
    cooling = float(annual["cooling_total"])
    closure_pct = abs(float(annual["sensible_closure_err"])) / max(cooling, 1.0) * 100.0
    eui = cooling / floor_area
    design_day_peak = next((v for k, v in raw.items() if k.startswith("dd_") and k.endswith("_peak_kw")), None)
    rec.update(
        floor_area_m2=round(floor_area, 2),
        annual_kwh={k: round(float(annual.get(k, 0.0)), 2) for k in ANNUAL_KEYS},
        cooling_kwh=round(cooling, 2),
        cooling_kwh_per_m2=round(eui, 3),
        peak_kw_year=_round(raw.get("annual_peak_kw")),
        peak_kw_design_day=_round(design_day_peak),
        features={k: _round(v) for k, v in raw.get("features", {}).items()},
        closure_pct=round(closure_pct, 3),
    )
    rec["qa_passed"] = bool(
        rec["severe"] == 0
        and closure_pct <= CLOSURE_LIMIT_PCT
        and EUI_RANGE[0] <= eui <= EUI_RANGE[1]
        and (rec["peak_kw_design_day"] or 0.0) > 0.0  # the AC-size target must exist
    )
    return rec


def _round(x, nd: int = 4):
    return None if x is None else round(float(x), nd)


def simulate(run: dict) -> dict:
    """Run EnergyPlus for one planned run and return its summary (never raises)."""
    try:
        raw = runner.run_case(to_spec(run["design"]), name=run["run_id"])
    except Exception as ex:  # noqa: BLE001 - a failed run is recorded, not fatal for the batch
        raw = {"ok": False, "parse_error": repr(ex)}
    return summarise(raw, run)


def read_results(path: Path) -> dict[str, dict]:
    """Latest record per run_id (a retried run appends a newer line). Reads `.jsonl` or `.jsonl.gz`."""
    out: dict[str, dict] = {}
    if path.exists():
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    rec = json.loads(line)
                    out[rec["run_id"]] = rec
    return out


def results_file(folder: Path) -> Path:
    """The run results of a set: the working `runs.jsonl` if present, else the packed `runs.jsonl.gz`."""
    plain = folder / "runs.jsonl"
    return plain if plain.exists() else folder / "runs.jsonl.gz"


def pack_results(folder: Path) -> Path:
    """Write `runs.jsonl.gz`: the latest record per run, sorted by run id, byte-identical on every run."""
    recs = read_results(folder / "runs.jsonl")
    body = "".join(json.dumps(recs[k], ensure_ascii=False) + "\n" for k in sorted(recs)).encode("utf-8")
    out = folder / "runs.jsonl.gz"
    with out.open("wb") as raw, gzip.GzipFile(filename="runs.jsonl", mode="wb", fileobj=raw, mtime=0) as gz:
        gz.write(body)
    return out


def energyplus_version() -> str:
    """What `energyplus --version` prints, or "unknown (...)" with the reason if it cannot run."""
    try:
        p = subprocess.run([str(config.energyplus_exe()), "--version"], capture_output=True, text=True, timeout=60)
        return p.stdout.strip() or p.stderr.strip()
    except Exception as ex:  # noqa: BLE001
        return f"unknown ({ex})"


def sha256(path: Path) -> str:
    """SHA-256 fingerprint of a file, as a hex string."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def design_day_conflicts(records, current: dict[str, str], before: dict[str, str]) -> dict[str, str]:
    """Zones whose recorded runs were made on another design day than today's ("changed") or on one that
    cannot be told ("unknown"). A record's own fingerprint counts first; records from before fingerprints
    were stamped fall back to the previous manifest. Zones not run now (deferred) are skipped."""
    problems: dict[str, str] = {}
    for rec in records:
        zone = rec["design"]["location"]
        if zone not in current:
            continue
        used = rec.get("design_day_sha256") or before.get(zone)
        if used is None:
            problems.setdefault(zone, "unknown")
        elif used != current[zone]:
            problems[zone] = "changed"
    return problems


def design_day_sha256(location: str) -> str:
    """Fingerprint of the cooling design day a zone's villas are sized on (it is not in the run records)."""
    from .. import design_day

    return hashlib.sha256(design_day.cooling_design_day(location).encode("utf-8")).hexdigest()


def require_energyplus() -> None:
    """Stop with a clear message before any run when EnergyPlus is not configured or not found (otherwise every
    run would be recorded as failed)."""
    try:
        config.energyplus_exe()
    except RuntimeError as ex:
        raise SystemExit(f"{ex} No run was started.") from None


def _log_failure(rec: dict, failed: int, log) -> None:
    """Say why a run failed, for the first three failures of a batch (each record keeps its own `error`)."""
    if not rec["ok"] and failed <= 3:
        log(f"  {rec['run_id']} failed: {rec['error'][-300:]}", flush=True)


def run_set(
    kind: str,
    out_dir: Path,
    workers: int,
    max_villas: int | None = None,
    retry_failed: bool = False,
    only_available: bool = False,
    log=print,
) -> dict:
    """Plan and run (or resume) the test or training set. Returns its manifest."""
    from .. import design_day, weather

    out_dir.mkdir(parents=True, exist_ok=True)
    runs = plan_set(kind)
    if max_villas is not None:
        keep = sorted({r["villa_id"] for r in runs})[:max_villas]
        runs = [r for r in runs if r["villa_id"] in set(keep)]
    designs = [r["design"] for r in runs if r["change_id"] is None]
    (out_dir / "designs.json").write_text(json.dumps(designs, indent=1), encoding="utf-8", newline="\n")
    missing = sorted({d["location"] for d in designs if not weather.available(d["location"])})
    if missing and not only_available:
        raise SystemExit(f"Weather files missing for: {', '.join(missing)} (see data/weather/README.md)")

    results_path = out_dir / "runs.jsonl"
    done = read_results(results_path)
    planned = {r["run_id"]: r["design"] for r in runs}
    stale = [rid for rid, rec in done.items() if rid in planned and rec["design"] != planned[rid]]
    if stale:
        raise SystemExit(
            f"{len(stale)} recorded runs in {results_path} were made for different designs (e.g. {stale[0]}); "
            "move that file aside before running this plan"
        )
    design_days = {z: design_day_sha256(z) for z in sorted({d["location"] for d in designs}) if z not in missing}
    old_manifest = out_dir / "manifest.json"
    previous = json.loads(old_manifest.read_text(encoding="utf-8")) if old_manifest.exists() else {}
    before = previous.get("design_day_sha256", {})
    problems = design_day_conflicts((rec for rid, rec in done.items() if rid in planned), design_days, before)
    if problems:
        listed = ", ".join(f"{z} ({p})" for z, p in sorted(problems.items()))
        raise SystemExit(
            f"Recorded runs were made on another or an unknown design day for {listed}; "
            "move those records aside before running this plan"
        )
    for r in runs:  # stamped on each record, so an interrupted or partial batch stays checkable
        r["design_day_sha256"] = design_days.get(r["design"]["location"])
    skip = {rid for rid, rec in done.items() if rec["ok"] or not retry_failed}
    already = sum(r["run_id"] in skip for r in runs)
    deferred = [r for r in runs if r["run_id"] not in skip and r["design"]["location"] in missing]
    todo = [r for r in runs if r["run_id"] not in skip and r["design"]["location"] not in missing]
    if missing:
        log(f"Deferred until their weather files are added: {', '.join(missing)} ({len(deferred)} runs)")
    if todo:
        require_energyplus()
    log(
        f"{kind} set: {len(runs)} runs for {len(designs)} villas; {already} already done; "
        f"{len(todo)} to run now with {workers} workers"
    )
    manifest = {
        "set": kind,
        "description": SETS[kind] | {"note": "representative UAE villas; see src/hdl/sim/population.py"},
        "n_runs_planned": len(runs),
        "villas_by_zone": {
            z: sum(d["location"] == z for d in designs) for z in sorted({d["location"] for d in designs})
        },
        "schema_version": dz.schema()["x-version"],
        "usage_file_sha256": sha256(USAGE_FILE),
        "energyplus_version": energyplus_version(),
        "weather_sha256": {
            z: sha256(weather.epw_path(z)) for z in sorted({d["location"] for d in designs}) if z not in missing
        },
        "design_day_sha256": {**before, **design_days},  # zones not run now keep their entry
        "design_day_source": {
            **previous.get("design_day_source", {}),
            **{z: design_day.source(z) for z in design_days},
        },
        "zones_not_yet_simulated": missing,
        "started": dt.datetime.now().isoformat(timespec="seconds"),
    }
    t0, failed = time.time(), 0
    with results_path.open("a", encoding="utf-8", newline="\n") as fh, cf.ProcessPoolExecutor(workers) as pool:
        futures = [pool.submit(simulate, r) for r in todo]
        for k, fut in enumerate(cf.as_completed(futures), 1):
            rec = fut.result()
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            failed += not rec["ok"]
            _log_failure(rec, failed, log)
            if k % 50 == 0 or k == len(todo):
                rate = k / max(time.time() - t0, 1e-9) * 3600.0
                eta_h = (len(todo) - k) / max(rate, 1e-9)
                log(
                    f"  {k}/{len(todo)} done, {failed} failed, {rate:.0f} runs/hour, about {eta_h:.1f} h left",
                    flush=True,
                )

    final = read_results(results_path)
    planned_ids = {r["run_id"] for r in runs}
    recs = [rec for rid, rec in final.items() if rid in planned_ids]
    manifest.update(
        finished=dt.datetime.now().isoformat(timespec="seconds"),
        n_runs_recorded=len(recs),
        n_runs_ok=sum(r["ok"] for r in recs),
        n_runs_qa_passed=sum(r["qa_passed"] for r in recs),
        results_sha256=sha256(results_path),
    )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8", newline="\n")
    return manifest
