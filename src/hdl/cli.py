"""Command line: `uv run hdl <command>`. Run `uv run hdl --help` for the list of commands."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import config


class _KeepAwake:
    """Ask Windows not to sleep while a long batch runs (per process; settings are not changed)."""

    def __enter__(self):
        if os.name == "nt":
            import ctypes

            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # CONTINUOUS | SYSTEM_REQUIRED
        return self

    def __exit__(self, *exc):
        if os.name == "nt":
            import ctypes

            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)  # back to normal
        return False


def _cmd_sim(args: argparse.Namespace) -> None:
    from .sim.testset import run_set

    out = args.out or config.DATA_DIR / ("uae_testset" if args.set == "test" else "uae_trainset")
    with _KeepAwake():
        manifest = run_set(args.set, out, args.workers, args.max_villas, args.retry_failed, args.only_available)
    print(json.dumps(manifest, indent=1))


def _cmd_data(args: argparse.Namespace) -> None:
    import duckdb
    import pandas as pd

    from .data import build, checks, manifest

    paths = build.build()
    us = pd.read_parquet(paths["us_homes"])
    az = pd.read_parquet(paths["az_upgrades"])
    with duckdb.connect() as con:
        ac_change = con.execute(build.ac_upgrade_heat_change_sql(build.SOURCE)).fetchone()[0]
    results = {
        "us_homes": checks.check_us_homes(us),
        "az_upgrades": checks.check_az_upgrades(az, float(ac_change)),
    }
    failed = [c for group in results.values() for c in group if not c["passed"]]
    config.RESULTS_DIR.mkdir(exist_ok=True)
    (config.RESULTS_DIR / "data_checks.json").write_text(
        json.dumps(results, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    sources = sorted(p for p in build.SOURCE.iterdir() if p.is_file())
    manifest.write_manifest(sources + list(paths.values()))
    for group, items in results.items():
        for c in items:
            print(f"[{'PASS' if c['passed'] else 'FAIL'}] {group}: {c['check']} ({c['detail']})")
    if failed:
        raise SystemExit(f"{len(failed)} data check(s) failed")
    print(f"Data ready: {len(us):,} US homes, {len(az):,} upgrade rows. Manifest: data/manifest.json")


def _write_result(name: str, payload: dict) -> Path:
    config.RESULTS_DIR.mkdir(exist_ok=True)
    path = config.RESULTS_DIR / f"{name}.json"
    path.write_text(json.dumps(payload, indent=1, default=float) + "\n", encoding="utf-8", newline="\n")
    return path


def _cmd_evaluate_us(args: argparse.Namespace) -> None:
    import pandas as pd

    from .evaluation import us_breakdown
    from .models import tracking

    df = pd.read_parquet(config.DATA_DIR / "processed" / "us_homes.parquet")
    with tracking.run("us-breakdown", "targets 1-2 on US homes", {"seeds": us_breakdown.SEEDS}) as t:
        res = us_breakdown.run(df)
        for key, val in res["summary"].items():
            t.metrics({f"{key}_mean": val["mean"], f"{key}_std": val["std"]})
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = tracking.git_commit()
    path = _write_result("us_breakdown", res)
    s = res["summary"]
    print(
        f"Target 1: CV(RMSE) {s['target1_cv_rmse_pct']['mean']:.2f} ± {s['target1_cv_rmse_pct']['std']:.2f}% "
        f"(baseline linear {s['baseline_linear_cv_rmse_pct']['mean']:.1f}%)"
    )
    print(
        f"Target 2: largest source right {s['target2_accuracy']['mean']:.1%} ± {s['target2_accuracy']['std']:.1%} "
        f"(baseline {s['baseline_zone_shares_target2_accuracy']['mean']:.1%})"
    )
    print(f"Written: {path}")


def _cmd_evaluate_us_ranking(args: argparse.Namespace) -> None:
    import pandas as pd

    from .evaluation import us_ranking
    from .models import tracking

    base = pd.read_parquet(config.DATA_DIR / "source" / "resstock_hot_sfd.parquet")
    ups = pd.read_parquet(config.DATA_DIR / "processed" / "az_upgrades.parquet")
    with tracking.run("us-ranking", "target 3 on Arizona upgrade simulations", {"folds": us_ranking.FOLDS}) as t:
        res = us_ranking.run(base, ups)
        t.metrics(res)
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = tracking.git_commit()
    path = _write_result("us_ranking", res)
    print(
        f"Target 3: best upgrade in the model's top 3 for {res['target3_top3_hit']:.1%} of {res['homes']:,} homes "
        f"(fixed order {res['fixed_order_top3_hit']:.1%}); top-1 {res['top1_hit']:.1%} "
        f"(fixed order {res['fixed_order_top1_hit']:.1%})"
    )
    print(f"Written: {path}")


def _cmd_evaluate_uae(args: argparse.Namespace) -> None:
    from .evaluation import uae_transfer
    from .models import tracking
    from .sim.testset import results_file

    path_in = results_file(config.DATA_DIR / "uae_testset")
    with tracking.run("uae-transfer", "US model on UAE villas", {"results": str(path_in)}) as t:
        res = uae_transfer.run(path_in)
        t.metrics(res["target1_total"], "t1_")
        t.metrics({"t2_accuracy": res["target2_largest_source"]["accuracy"]})
        t.metrics({k: v for k, v in res["target3"].items() if isinstance(v, float)}, "t3_")
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = tracking.git_commit()
    out = _write_result("uae_transfer", res)
    t1, t2, t3 = res["target1_total"], res["target2_largest_source"], res["target3"]
    print(f"UAE test villas: {res['villas']} villas, {res['runs_scored']} runs")
    print(
        f"Target 1: CV(RMSE) {t1['cv_rmse_pct']:.1f}%, bias (NMBE) {t1['nmbe_pct']:+.1f}%, "
        f"{t1['within_10pct']:.0%} of villas within 10%; villa order Spearman {res['villa_order_spearman']:.2f}"
    )
    print(f"Target 2: largest source right for {t2['accuracy']:.0%}")
    print(
        f"Target 3: best change in top 3 for {t3['target3_top3_hit']:.0%} "
        f"(rule of thumb {t3['rule_of_thumb_top3_hit']:.0%}, random {t3['random_order_top3_expected']:.0%}); "
        f"top-1 {t3['top1_hit']:.0%}"
    )
    print(f"Written: {out}")


def _cmd_findings(args: argparse.Namespace) -> None:
    from .evaluation.findings import findings, top_lines
    from .models import tracking
    from .sim.testset import results_file
    from .uae_model import load_table

    res = findings(load_table(results_file(config.DATA_DIR / "uae_testset")))
    res["git_commit"] = tracking.git_commit()
    out = _write_result("findings", res)
    for line in top_lines(res):
        print(line)
    print(f"Written: {out}")


def _cmd_pack_runs(args: argparse.Namespace) -> None:
    import hashlib

    from .sim.testset import pack_results, read_results

    folder = config.DATA_DIR / ("uae_testset" if args.set == "test" else "uae_trainset")
    out = pack_results(folder)
    n = len(read_results(out))
    sha = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"Packed {n:,} runs into {out} ({out.stat().st_size / 1e6:.1f} MB, sha256 {sha[:16]}…)")


def _cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    from .serve import Model, create_app

    model = Model()  # load now, so a missing model folder fails at start rather than on the first request
    print(f"House Design Lab API on http://{args.host}:{args.port} (docs at /docs; model: {model.folder})")
    uvicorn.run(create_app(model), host=args.host, port=args.port)


def _cmd_evaluate_egypt(args: argparse.Namespace) -> None:
    from .evaluation import egypt_transfer
    from .models import tracking
    from .sim.testset import results_file

    path_in = results_file(config.DATA_DIR / "uae_testset")
    with tracking.run("egypt-transfer", "Egyptian (Cairo) model on UAE villas", {"results": str(path_in)}) as t:
        res = egypt_transfer.run(path_in)
        t.metrics(res["home_check"], "home_")
        t.metrics({k: v for k, v in res["level"].items() if isinstance(v, float)}, "uae_")
        t.metrics({k: v for k, v in res["ranking"].items() if isinstance(v, float)}, "uae_t3_")
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = tracking.git_commit()
    out = _write_result("egypt_transfer", res)
    home, lvl, rk = res["home_check"], res["level"], res["ranking"]
    print(f"Egyptian model on held-out Egyptian runs: CV(RMSE) {home['cv_rmse_pct']:.1f}%, R2 {home['r2']:.3f}")
    print(
        f"On {res['villas']} UAE villas (site energy): CV(RMSE) {lvl['cv_rmse_pct']:.1f}%, "
        f"bias {lvl['nmbe_pct']:+.1f}%, Spearman {lvl['spearman']:.2f}; "
        f"{res['villas_with_inputs_outside_training']:.0%} of villas outside its inputs"
    )
    print(
        f"Best change in its top 3 for {rk['target3_top3_hit']:.0%} "
        f"(rule of thumb {rk['rule_of_thumb_top3_hit']:.0%}); "
        f"{res['change_runs_invisible_to_it']:.0%} of change runs look identical to it"
    )
    print(f"Written: {out}")


def _cmd_train(args: argparse.Namespace) -> None:
    import pandas as pd

    from .models import tracking
    from .models.heat_model import HeatModel

    df = pd.read_parquet(config.DATA_DIR / "processed" / "us_homes.parquet")
    model = HeatModel.for_data(df, seed=0)
    folder = config.ROOT / "models" / "us_heat"
    with tracking.run("us-heat-model", "final model, all US homes", model.params | {"rows": len(df)}) as t:
        model.fit(df)
        model.save(folder)
        print(f"Saved {len(model.models)} models on {len(model.inputs)} inputs to models/us_heat (run {t.run_id})")
        release = _export_and_check(model, df, folder)
        t.metrics({f"parity_max_gap_kwh_{k}": v for k, v in release["parity_max_gap_kwh"].items()})
    if not release["passed"]:
        raise SystemExit(f"Release check failed: ONNX and Python differ by more than {release['limit_kwh']} kWh")


def _export_and_check(model, df, folder: Path) -> dict:
    """Export ONNX files for the browser and API, write golden cases, and check ONNX equals Python."""
    import numpy as np
    import pandas as pd

    from . import transfer, weather
    from .design import defaults
    from .features import ELEMENTS
    from .models.export import export_onnx, onnx_predict, write_json
    from .sim.testset import sample_designs

    elements = [f"heat_{e}" for e in ELEMENTS]
    full = model.models
    model.models = {t: full[t] for t in elements}  # the browser sums the elements; the direct total stays in Python
    export_onnx(model, folder)
    model.models = full
    designs = [defaults()] + [defaults() | {"shape": s} for s in ["long_box", "l", "u", "courtyard"]]
    designs += sample_designs(25, seed=7, minimum_per_zone=0)
    designs = [d for d in designs if weather.available(d["location"])]
    rows = transfer.us_feature_frame(designs)
    clim = {z: weather.climate(z) for z in sorted({d["location"] for d in designs})}
    golden = []
    enc = model.encode(rows)
    for i, design in enumerate(designs):
        expected = {t: float(full[t].predict(enc.iloc[[i]])[0]) for t in elements}
        golden.append({"design": design, "inputs": enc.iloc[i].replace({np.nan: None}).to_dict(), "expected": expected})
    write_json(folder / "golden_cases.json", {"climate": clim, "cases": golden})
    write_json(
        folder / "inputs.json",
        {
            "inputs": model.inputs,
            "categories": model.categories,
            "ranges": model.ranges,
            "uae_defaults": {
                k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in transfer.UAE_DEFAULTS.items()
            },
            "climate": clim,
        },
    )
    check = pd.concat([df, rows], ignore_index=True)
    x = model.encode(check).to_numpy(np.float32)
    onnx_out = onnx_predict(folder, x, elements)
    gaps = {t: float(np.max(np.abs(onnx_out[t] - full[t].predict(model.encode(check))))) for t in elements}
    limit = 1.0
    release = {"rows_checked": int(len(check)), "parity_max_gap_kwh": gaps, "limit_kwh": limit}
    release["passed"] = all(g <= limit for g in gaps.values())
    write_json(folder / "parity.json", release)
    print(
        f"Release check: ONNX vs Python on {len(check):,} rows, largest gap {max(gaps.values()):.4f} kWh "
        f"({'PASS' if release['passed'] else 'FAIL'}, limit {limit} kWh)"
    )
    return release


def _cmd_evaluate_uae_model(args: argparse.Namespace) -> None:
    from .evaluation import uae_model_eval
    from .models import tracking
    from .sim.testset import results_file
    from .uae_model import load_table

    train = load_table(results_file(config.DATA_DIR / "uae_trainset"))
    test_path = results_file(config.DATA_DIR / "uae_testset")
    test = load_table(test_path) if test_path.exists() else None
    with tracking.run("uae-model", "UAE surrogate: validation, learning curve, test", {"tune": args.tune}) as t:
        res, final, final_peak = uae_model_eval.run(train, test, tune_budget=args.tune)
        for part in ("validation", "test"):
            if part in res:
                t.metrics(res[part]["target1_total"], f"{part}_t1_")
                t.metrics({"t2_accuracy": res[part]["target2_largest_source"]["accuracy"]}, f"{part}_")
                t.metrics({k: v for k, v in res[part]["target3"].items() if isinstance(v, float)}, f"{part}_t3_")
            if part in res["peak"]:
                t.metrics({k: v for k, v in res["peak"][part].items() if isinstance(v, float)}, f"{part}_peak_")
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = tracking.git_commit()
    print(f"Written: {_write_result('uae_model', res)}")
    if test is not None:  # every test run with its simulated and predicted heat, for figures and checks
        pred = uae_model_eval.predict(final, test)
        cols = ["run_id", "villa_id", "change_id", "location", "shape", "floors", "floor_area_m2", "heat_total"]
        cols += ["pred_total"] + [f"{p}heat_{e}" for e in uae_model_eval.ELEMENTS for p in ("", "pred_")]
        path = config.RESULTS_DIR / "uae_test_predictions.csv"
        pred[cols].round(2).to_csv(path, index=False, lineterminator="\n")
        print(f"Written: {path}")
    folder = config.ROOT / "models" / "uae_heat"
    final.save(folder)
    final_peak.save(folder / "peak")
    release = _export_uae(final, train, folder, peak=final_peak)
    if not release["passed"]:
        raise SystemExit(f"Release check failed: ONNX and Python differ by more than {release['limit']}")


def _export_uae(model, train, folder: Path, peak=None) -> dict:
    """ONNX files, input encoding and golden cases for the UAE model (and its peak-load model, which uses
    the same inputs); check that ONNX equals Python."""
    import numpy as np
    import pandas as pd

    from . import weather
    from .design import defaults
    from .models.export import export_onnx, onnx_predict, write_json
    from .sim.testset import sample_designs
    from .uae_model import PEAK, design_features

    full = model.models
    model.models = {t: full[t] for t in model.elements}
    export_onnx(model, folder)
    model.models = full
    if peak is not None:
        export_onnx(peak, folder)  # one file: peak_kw_m2.onnx
    designs = [defaults()] + sample_designs(30, seed=11, minimum_per_zone=0, mode="balanced")
    designs = [d for d in designs if weather.available(d["location"])]
    rows = pd.DataFrame([design_features(d) for d in designs])
    enc = model.encode(rows)
    golden = [
        {
            "design": d,
            "inputs": enc.iloc[i].replace({np.nan: None}).to_dict(),
            "expected_per_m2": {t: float(full[t].predict(enc.iloc[[i]])[0]) for t in model.elements},
            "floor_area_m2": float(rows["floor_area_m2"].iloc[i]),
        }
        | ({"expected_peak_kw_m2": float(peak.models[PEAK].predict(enc.iloc[[i]])[0])} if peak is not None else {})
        for i, d in enumerate(designs)
    ]
    write_json(folder / "golden_cases.json", {"cases": golden})
    write_json(
        folder / "inputs.json",
        {
            "inputs": model.inputs,
            "categories": model.categories,
            "ranges": model.ranges,
            "elements": model.elements,
            "per_m2": True,
        }
        | ({"peak": PEAK} if peak is not None else {}),  # fmt: skip
    )
    check = pd.concat([train, rows], ignore_index=True)
    x = model.encode(check)
    got = onnx_predict(folder, x.to_numpy(np.float32), model.elements)
    gaps = {t: float(np.max(np.abs(got[t] - full[t].predict(x)))) for t in model.elements}
    limit = 0.01  # kWh per m2 a year
    release = {"rows_checked": int(len(check)), "parity_max_gap_kwh_per_m2": gaps, "limit": limit}
    release["passed"] = all(g <= limit for g in gaps.values())
    if peak is not None:
        got_peak = onnx_predict(folder, x.to_numpy(np.float32), [PEAK])[PEAK]
        peak_gap = float(np.max(np.abs(got_peak - peak.models[PEAK].predict(x))))
        release |= {"peak_max_gap_kw_per_m2": peak_gap, "peak_limit": 1e-4}  # 0.1 W per m2
        release["passed"] = release["passed"] and peak_gap <= 1e-4
    write_json(folder / "parity.json", release)
    print(
        f"Release check (UAE model): largest gap {max(gaps.values()):.5f} kWh/m2 over {len(check):,} rows "
        f"({'PASS' if release['passed'] else 'FAIL'})"
    )
    return release


def _cmd_web_fixtures(args: argparse.Namespace) -> None:
    """Climate per location and golden cases that the website's TypeScript must reproduce exactly."""
    from . import weather
    from .design import defaults, variants
    from .models.export import write_json
    from .sim import spec
    from .sim.testset import sample_designs
    from .uae_model import design_features

    data = config.ROOT / "web" / "src" / "data"
    data.mkdir(parents=True, exist_ok=True)
    available = [z for z in weather.locations() if weather.available(z)]
    write_json(data / "climate.json", {z: weather.climate(z) for z in available})
    designs = [defaults()]
    designs += [
        d for d in sample_designs(60, seed=21, minimum_per_zone=0, mode="balanced") if d["location"] in available
    ]
    designs += [d for d in sample_designs(60, seed=22, minimum_per_zone=0) if d["location"] in available]
    cases = [
        {
            "design": d,
            "variants": [{"id": c["id"], "design": v} for c, v in variants(d)],
            "geometry": spec.features(d),
            "features": design_features(d),
        }
        for d in designs[:80]
    ]
    write_json(data / "golden.json", {"cases": cases})
    print(f"Wrote web/src/data/climate.json ({len(available)} locations) and golden.json ({len(cases)} designs)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hdl", description="House Design Lab command line.")
    sub = parser.add_subparsers(dest="command", required=True)

    wf = sub.add_parser("web-fixtures", help="Write climate data and golden cases for the website's tests.")
    wf.set_defaults(func=_cmd_web_fixtures)

    um = sub.add_parser("evaluate-uae-model", help="Train and score the UAE heat model; save it to models/uae_heat.")
    um.add_argument("--tune", type=int, default=0, help="tuning trials per method (same budget for each)")
    um.set_defaults(func=_cmd_evaluate_uae_model)

    ev = sub.add_parser("evaluate-us", help="Score targets 1 and 2 on unseen US homes (5 seeds, with baselines).")
    ev.set_defaults(func=_cmd_evaluate_us)
    rk = sub.add_parser("evaluate-us-ranking", help="Score target 3 on the Arizona upgrade simulations (5 folds).")
    rk.set_defaults(func=_cmd_evaluate_us_ranking)
    ua = sub.add_parser("evaluate-uae", help="Score the US model on the UAE villa test set (transfer).")
    ua.set_defaults(func=_cmd_evaluate_uae)
    eg = sub.add_parser("evaluate-egypt", help="Score a model trained on Egyptian (Cairo) runs on the UAE villas.")
    eg.set_defaults(func=_cmd_evaluate_egypt)
    fd = sub.add_parser("findings", help="Which changes matter most: medians over the simulated test villas.")
    fd.set_defaults(func=_cmd_findings)
    pk = sub.add_parser("pack-runs", help="Store a finished simulation set compactly as runs.jsonl.gz.")
    pk.add_argument("--set", choices=["test", "train"], default="test")
    pk.set_defaults(func=_cmd_pack_runs)
    sv = sub.add_parser("serve", help="Serve the UAE heat model as a JSON API (POST /predict, POST /rank).")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.set_defaults(func=_cmd_serve)
    tr = sub.add_parser("train", help="Train the final heat models on all US homes and save them to models/.")
    tr.set_defaults(func=_cmd_train)

    data = sub.add_parser("data", help="Build the model tables with SQL, run the data checks, write the manifest.")
    data.set_defaults(func=_cmd_data)

    sim = sub.add_parser("sim", help="Simulate the UAE villa test or training set in EnergyPlus (resumable).")
    sim.add_argument(
        "--set",
        choices=["test", "train"],
        required=True,
        help="test: 925 villas sampled like the UAE stock, with every change; train: 20,000 villas, pairs for 2,840",
    )
    sim.add_argument(
        "--workers",
        type=int,
        default=max(1, (os.cpu_count() or 2) - 4),
        help="simulations run at the same time (default: CPU threads minus 4)",
    )
    sim.add_argument("--out", type=Path, default=None, help="output folder (default data/uae_testset or uae_trainset)")
    sim.add_argument(
        "--max-villas",
        type=int,
        default=None,
        help="only the first K villas of the same sample (a pilot; results are reused later)",
    )
    sim.add_argument("--retry-failed", action="store_true", help="run failed runs again")
    sim.add_argument(
        "--only-available",
        action="store_true",
        help="run the zones whose weather files are present now; the rest later (the batch resumes)",
    )
    sim.set_defaults(func=_cmd_sim)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
