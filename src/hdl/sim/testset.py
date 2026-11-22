"""The UAE test set: Abu Dhabi villas simulated in EnergyPlus, used only to test the models.

1. Sample N villa designs with a fixed seed, spread over every input in the design schema.
2. For each villa, add every single change from `schema/changes.json` that fits it.
3. Run EnergyPlus on all of them in parallel and append one JSON line per run to `runs.jsonl`.

Running the same command again resumes: runs already in the file are skipped. No model is ever
trained on these villas.
"""

from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import subprocess
import time
from pathlib import Path

from .. import config
from .. import design as dz
from . import runner
from .spec import to_spec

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
EUI_RANGE = (30.0, 600.0)  # plausible yearly cooling heat per m2 for an Abu Dhabi villa


def sample_designs(n: int, seed: int = 2026) -> list[dz.Design]:
    """N valid villa designs. Shapes are balanced; every other input is drawn uniformly from its options."""
    import random

    rng = random.Random(seed)
    props = dz.schema()["properties"]
    shapes = props["shape"]["enum"]
    designs = []
    for i in range(n):
        floors = 2 if rng.random() < 0.8 else 1
        max_area = 900 if floors == 2 else 600
        design = {
            "floor_area_m2": float(round(rng.uniform(250, max_area) / 10.0) * 10),
            "floors": floors,
            "shape": shapes[i % len(shapes)],
            "front_faces": rng.choice(props["front_faces"]["enum"]),
            "glass_front_pct": float(rng.choice(range(10, 51, 5))),
            "glass_other_pct": float(rng.choice(range(5, 36, 5))),
        }
        for field in ("glass_type", "walls", "roof", "wall_colour", "roof_colour", "shading", "air_tightness"):
            design[field] = rng.choice(props[field]["enum"])
        designs.append(dz.validate(design))
    return designs


def plan_runs(designs: list[dz.Design]) -> list[dict]:
    """The base run for each villa plus one run per applicable single change."""
    runs = []
    for i, design in enumerate(designs):
        villa = f"v{i:03d}"
        runs.append({"run_id": f"{villa}__base", "villa_id": villa, "change_id": None, "design": design})
        for change, changed in dz.variants(design):
            runs.append(
                {"run_id": f"{villa}__{change['id']}", "villa_id": villa, "change_id": change["id"], "design": changed}
            )
    return runs


def summarise(raw: dict, run: dict) -> dict:
    """Keep only what the evaluation needs (about 1 KB per run) and add quality checks."""
    rec = {
        "run_id": run["run_id"],
        "villa_id": run["villa_id"],
        "change_id": run["change_id"],
        "design": run["design"],
        "ok": bool(raw.get("ok")),
        "severe": raw.get("severe"),
        "warnings": raw.get("warnings"),
        "wall_s": round(float(raw.get("wall_s", 0.0)), 2),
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
    rec.update(
        floor_area_m2=round(floor_area, 2),
        annual_kwh={k: round(float(annual.get(k, 0.0)), 2) for k in ANNUAL_KEYS},
        cooling_kwh=round(cooling, 2),
        cooling_kwh_per_m2=round(eui, 3),
        peak_kw_year=_round(raw.get("annual_peak_kw")),
        peak_kw_design_day=_round(raw.get("dd_clm_peak_kw")),
        features={k: _round(v) for k, v in raw.get("features", {}).items()},
        closure_pct=round(closure_pct, 3),
    )
    rec["qa_passed"] = bool(
        rec["severe"] == 0 and closure_pct <= CLOSURE_LIMIT_PCT and EUI_RANGE[0] <= eui <= EUI_RANGE[1]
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
    """Latest record per run_id (a retried run appends a newer line)."""
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["run_id"]] = rec
    return out


def energyplus_version() -> str:
    try:
        p = subprocess.run([str(config.energyplus_exe()), "--version"], capture_output=True, text=True, timeout=60)
        return p.stdout.strip() or p.stderr.strip()
    except Exception as ex:  # noqa: BLE001
        return f"unknown ({ex})"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_testset(
    n: int,
    seed: int,
    out_dir: Path,
    workers: int,
    max_villas: int | None = None,
    retry_failed: bool = False,
    log=print,
) -> dict:
    """Plan and run (or resume) the test set. Returns a short summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    designs = sample_designs(n, seed)
    runs = plan_runs(designs)
    if max_villas is not None:
        keep = {f"v{i:03d}" for i in range(max_villas)}
        runs = [r for r in runs if r["villa_id"] in keep]
    (out_dir / "designs.json").write_text(json.dumps(designs, indent=1), encoding="utf-8", newline="\n")

    results_path = out_dir / "runs.jsonl"
    done = read_results(results_path)
    skip = {rid for rid, rec in done.items() if rec["ok"] or not retry_failed}
    todo = [r for r in runs if r["run_id"] not in skip]
    log(
        f"{len(runs)} runs planned for {len({r['villa_id'] for r in runs})} villas; "
        f"{len(runs) - len(todo)} already done; {len(todo)} to run with {workers} workers"
    )

    manifest = {
        "description": "Abu Dhabi villa test set (EnergyPlus); used only to test models, never to train them",
        "seed": seed,
        "n_villas_sampled": n,
        "n_runs_planned": len(runs),
        "schema_version": dz.schema()["x-version"],
        "energyplus_version": energyplus_version(),
        "weather_file": config.WEATHER_EPW.name,
        "weather_sha256": sha256(config.WEATHER_EPW),
        "started": dt.datetime.now().isoformat(timespec="seconds"),
    }
    t0, failed = time.time(), 0
    with results_path.open("a", encoding="utf-8") as fh, cf.ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(simulate, r) for r in todo]
        for k, fut in enumerate(cf.as_completed(futures), 1):
            rec = fut.result()
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            failed += not rec["ok"]
            if k % 25 == 0 or k == len(todo):
                rate = k / max(time.time() - t0, 1e-9) * 3600.0
                eta_h = (len(todo) - k) / max(rate, 1e-9)
                log(f"  {k}/{len(todo)} done, {failed} failed, {rate:.0f} runs/hour, about {eta_h:.1f} h left")

    final = read_results(results_path)
    planned = {r["run_id"] for r in runs}
    recs = [rec for rid, rec in final.items() if rid in planned]
    manifest.update(
        finished=dt.datetime.now().isoformat(timespec="seconds"),
        n_runs_recorded=len(recs),
        n_runs_ok=sum(r["ok"] for r in recs),
        n_runs_qa_passed=sum(r["qa_passed"] for r in recs),
        results_sha256=sha256(results_path),
    )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8", newline="\n")
    return manifest
