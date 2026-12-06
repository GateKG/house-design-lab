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
    failed = manifest["n_runs_recorded"] - manifest["n_runs_ok"]
    if failed:
        raise SystemExit(
            f"{failed} runs failed (each record's 'error' field says why, in {out / 'runs.jsonl'}); "
            "fix the cause and run again with --retry-failed"
        )


def _cmd_data(args: argparse.Namespace) -> None:
    import duckdb
    import pandas as pd

    from .data import build, checks, manifest

    paths = build.build()
    us = pd.read_parquet(paths["us_homes"])
    az = pd.read_parquet(paths["az_upgrades"])
    with duckdb.connect() as con:
        row = con.execute(build.ac_upgrade_heat_change_sql(build.SOURCE)).fetchone()
    if row is None:
        raise SystemExit("The AC-upgrade check returned no rows")
    ac_change = row[0]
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


def _us_threads() -> int:
    """CPU threads the US models train with (HDL_THREADS, else all), recorded with their results: LightGBM's
    sums, and so its last digits, can depend on the thread count."""
    from .models.heat_model import PARAMS

    n = int(PARAMS["n_jobs"])
    return n if n > 0 else (os.cpu_count() or 1)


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
    res["git_commit"], res["threads"] = t.git_commit, _us_threads()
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
    res["git_commit"], res["threads"] = t.git_commit, _us_threads()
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
    res["git_commit"] = t.git_commit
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

    commit = tracking.git_commit()  # read before the work, as the tracked commands do
    res = findings(load_table(results_file(config.DATA_DIR / "uae_testset")))
    res["git_commit"] = commit
    out = _write_result("findings", res)
    for line in top_lines(res):
        print(line)
    print(f"Written: {out}")


def _cmd_pack_runs(args: argparse.Namespace) -> None:
    from .models.export import sha256, write_json
    from .sim.testset import pack_results, read_results

    folder = config.DATA_DIR / ("uae_testset" if args.set == "test" else "uae_trainset")
    out = pack_results(folder)
    n = len(read_results(out))
    digest = sha256(out)
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest |= {"packed_file": out.name, "packed_runs": n, "packed_sha256": digest}  # the committed file
    write_json(manifest_path, manifest)
    size = out.stat().st_size / 1e6
    print(f"Packed {n:,} runs into {out} ({size:.1f} MB, sha256 {digest[:16]}...); manifest updated")


def _cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    from .serve import Model, ModelCheckError, create_app

    try:
        model = Model()  # load and check now, so a missing or changed model fails at start, not on the first request
    except ModelCheckError as e:
        raise SystemExit(f"Not serving: {e}") from None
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
    res["git_commit"] = t.git_commit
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
    folder = config.ROOT / "models" / "us_heat"
    if args.from_saved:  # re-export the saved model (its LightGBM text files are not committed)
        if not (folder / "model.json").exists() or not list(folder.glob("*.txt")):
            raise SystemExit("No saved US model in models/us_heat; run `uv run hdl train` without --from-saved.")
        release = _export_us(HeatModel.load(folder), df, folder)
    else:
        model = HeatModel.for_data(df, seed=0)
        with tracking.run("us-heat-model", "final model, all US homes", model.params | {"rows": len(df)}) as t:
            model.fit(df)
            model.save(folder)
            print(f"Saved {len(model.models)} models on {len(model.inputs)} inputs to models/us_heat (run {t.run_id})")
            release = _export_us(model, df, folder)
            t.metrics({f"parity_max_gap_kwh_{k}": v for k, v in release["parity_max_gap_kwh"].items()})
    if not release["passed"]:
        raise SystemExit(f"Release check failed: ONNX and Python differ by more than {release['limit_kwh']} kWh")


def _export_us(model, df, folder: Path) -> dict:
    """ONNX files, input encoding and golden cases for the US model (the Phoenix test); check ONNX equals Python."""
    import numpy as np
    import pandas as pd

    from . import transfer, weather
    from .design import defaults
    from .features import ELEMENTS
    from .models.export import export_onnx, golden_expected, golden_inputs, record_release, release_check, write_json
    from .sim.testset import sample_designs

    targets = [f"heat_{e}" for e in ELEMENTS]  # the elements are summed; the direct total stays in Python
    files = list(export_onnx(model, folder, targets).values())
    designs = [defaults()] + [defaults() | {"shape": s} for s in ["long_box", "l", "u", "courtyard"]]
    designs += sample_designs(25, seed=7, minimum_per_zone=0)
    designs = [d for d in designs if weather.available(d["location"])]
    rows = transfer.us_feature_frame(designs)
    clim = {z: weather.climate(z) for z in sorted({d["location"] for d in designs})}
    cases = [
        {"design": d, "inputs": inputs, "expected": expected}
        for d, inputs, expected in zip(
            designs, golden_inputs(model, rows), golden_expected(model, rows, targets), strict=True
        )
    ]
    write_json(folder / "golden_cases.json", {"climate": clim, "cases": cases})
    used = transfer.UAE_DEFAULTS | transfer.household(1.0)  # "occupants" here is people per m2 of floor
    write_json(
        folder / "inputs.json",
        {
            "inputs": model.inputs,
            "categories": model.categories,
            "ranges": model.ranges,
            "uae_defaults": {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in used.items()},
            "climate": clim,
        },
    )
    check = release_check(model, folder, pd.concat([df, rows], ignore_index=True), targets, limit=1.0)
    release = {
        "rows_checked": check["rows_checked"],
        "parity_max_gap_kwh": check["max_gap"],
        "limit_kwh": check["limit"],
        "passed": check["passed"],
    }
    write_json(folder / "parity.json", release)
    record_release(folder, files)
    gap = max(release["parity_max_gap_kwh"].values())
    print(
        f"Release check: ONNX vs Python on {release['rows_checked']:,} rows, largest gap {gap:.4f} kWh "
        f"({'PASS' if release['passed'] else 'FAIL'}, limit 1.0 kWh)"
    )
    return release


def _uae_table(kind: str):
    from .sim.testset import results_file
    from .uae_model import load_table

    return load_table(results_file(config.DATA_DIR / ("uae_testset" if kind == "test" else "uae_trainset")))


def _packed_sha256(kind: str) -> str:
    from .models.export import sha256

    return sha256(config.DATA_DIR / ("uae_testset" if kind == "test" else "uae_trainset") / "runs.jsonl.gz")


def _cmd_tune_uae_model(args: argparse.Namespace) -> None:
    from .evaluation import uae_model_eval as E
    from .models import tracking
    from .models.export import write_json
    from .uae_model import villa_split

    cfg = E.load_config()
    train_df = _uae_table("train")
    tr, va = villa_split(train_df, cfg["validation"]["share"], cfg["validation"]["seed"])
    methods = ("lightgbm", "hist_gradient_boosting")
    name = "LightGBM and HistGradientBoosting, same budget"
    with tracking.run("uae-model-tuning", name, {"trials": args.trials}) as t:
        res = E.tune(train_df.iloc[tr], train_df.iloc[va], args.trials, cfg["lightgbm"], int(cfg["seed"]))
        t.metrics({f"{m}_best_val_cv_rmse_pct": res[m]["best_val_cv_rmse_pct"] for m in methods})
        res["mlflow_run_id"] = t.run_id
    res |= {"train_runs_sha256": _packed_sha256("train"), "git_commit": t.git_commit}
    out = _write_result("uae_tuning", res)
    cfg["lightgbm"] = res["chosen_params"]
    cfg["tuned_by"] = {"command": f"hdl tune-uae-model --trials {args.trials}", "results": "results/uae_tuning.json"}
    write_json(E.CONFIG_FILE, cfg)
    print(
        f"Validation CV(RMSE) of the yearly heat after {args.trials} trials each: LightGBM "
        f"{res['lightgbm']['best_val_cv_rmse_pct']:.2f}%, HistGradientBoosting "
        f"{res['hist_gradient_boosting']['best_val_cv_rmse_pct']:.2f}%"
    )
    print(f"Written: {out} and {E.CONFIG_FILE} (the settings train-uae-model reads)")


def _cmd_train_uae_model(args: argparse.Namespace) -> None:
    from .design import schema
    from .evaluation import uae_model_eval as E
    from .models import tracking
    from .models.export import sha256

    cfg = E.load_config()
    train_df = _uae_table("train")
    folder = config.ROOT / "models" / "uae_heat"
    with tracking.run("uae-model", "train, validate, export and check the UAE model", cfg["lightgbm"]) as t:
        res, final, final_peak = E.train_and_validate(train_df, cfg)
        val = res["validation"]
        t.metrics(val["target1_total"], "validation_t1_")
        t.metrics({"validation_t2_accuracy": val["target2_largest_source"]["accuracy"]})
        t.metrics({k: v for k, v in val["target3"].items() if isinstance(v, float)}, "validation_t3_")
        t.metrics({k: v for k, v in res["peak"]["validation"].items() if isinstance(v, float)}, "validation_peak_")
        extra = {
            "git_commit": t.git_commit,
            "schema_version": schema()["x-version"],
            "config_sha256": sha256(E.CONFIG_FILE),
            "train_runs_sha256": _packed_sha256("train"),
            "mlflow_run_id": t.run_id,
        }
        res["release"] = E.release(final, final_peak, train_df, folder, extra)
        t.metrics(res["release"]["parity_max_gap_kwh_per_m2"], "parity_gap_")
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = extra["git_commit"]
    print(f"Written: {_write_result('uae_model', res)}; model files in {folder}")
    gap = max(res["release"]["parity_max_gap_kwh_per_m2"].values())
    print(f"Release check: largest gap {gap:.5f} kWh/m2 over {res['release']['rows_checked']:,} rows")
    if not res["release"]["passed"]:
        raise SystemExit(f"Release check failed: ONNX and Python differ by more than {E.PARITY_LIMIT} kWh/m2")


def _cmd_score_uae_model(args: argparse.Namespace) -> None:
    from .evaluation import uae_model_test as S
    from .models import tracking
    from .models.export import sha256

    folder = config.ROOT / "models" / "uae_heat"
    test_df, train_df = _uae_table("test"), _uae_table("train")
    with tracking.run("uae-model-test", "the shipped ONNX files on the test villas", {"model": str(folder)}) as t:
        res, pred = S.score_shipped(folder, test_df, train_df)
        t.metrics(res["test"]["target1_total"], "test_t1_")
        t.metrics({"test_t2_accuracy": res["test"]["target2_largest_source"]["accuracy"]})
        t.metrics({k: v for k, v in res["test"]["target3"].items() if isinstance(v, float)}, "test_t3_")
        t.metrics({k: v for k, v in res["peak"].items() if isinstance(v, float)}, "test_peak_")
        res["mlflow_run_id"] = t.run_id
    res |= {
        "test_runs_sha256": _packed_sha256("test"),
        "test_manifest_sha256": sha256(config.DATA_DIR / "uae_testset" / "manifest.json"),
        "git_commit": t.git_commit,
    }
    print(f"Written: {_write_result('uae_model_test', res)}")
    cols = ["run_id", "villa_id", "change_id", "location", "shape", "floors", "floor_area_m2", "heat_total"]
    cols += ["pred_total"] + [f"{p}heat_{e}" for e in S.ELEMENTS for p in ("", "pred_")]
    path = config.RESULTS_DIR / "uae_test_predictions.csv"
    pred[cols].round(2).to_csv(path, index=False, lineterminator=chr(10))
    t1, t3, ci = res["test"]["target1_total"], res["test"]["target3"], res["test"]["bootstrap"]["ci95"]
    print(
        f"Test villas: CV(RMSE) {t1['cv_rmse_pct']:.2f}% (95% interval {ci['cv_rmse_pct'][0]:.2f}-"
        f"{ci['cv_rmse_pct'][1]:.2f}%), bias {t1['nmbe_pct']:+.2f}%; best change in the top 3 for "
        f"{t3['target3_top3_hit']:.1%}, first for {t3['top1_hit']:.1%}; AC size within half a ton for "
        f"{res['peak']['ac_size_within_half_ton']:.1%}"
    )
    print(f"Written: {path}")


def _cmd_evaluate_unseen_shapes(args: argparse.Namespace) -> None:
    from .evaluation import uae_model_eval as E
    from .models import tracking

    cfg = E.load_config()
    train_df, test_df = _uae_table("train"), _uae_table("test")
    with tracking.run("uae-unseen-shapes", "retrain without one plan shape, score its test villas", {}) as t:
        res = {"shapes": E.unseen_shapes(train_df, test_df, cfg["lightgbm"], int(cfg["seed"]))}
        for shape, s in res["shapes"].items():
            t.metrics({f"{shape}_cv_rmse_pct": s["cv_rmse_pct"], f"{shape}_top3_hit": s["top3_hit"]})
        res["mlflow_run_id"] = t.run_id
    res["git_commit"] = t.git_commit
    print(f"Written: {_write_result('uae_unseen_shapes', res)}")
    for shape, s in res["shapes"].items():
        print(f"{shape}: {s['test_villas']} test villas, CV(RMSE) {s['cv_rmse_pct']:.2f}%, top 3 {s['top3_hit']:.0%}")


def _cmd_web_fixtures(args: argparse.Namespace) -> None:
    """Climate per location and golden cases that the website's TypeScript must reproduce exactly."""
    from . import weather
    from .design import defaults, owner_to_sim, owner_variants, sim_to_owner
    from .models.export import write_json
    from .sim import spec
    from .sim.testset import sample_designs
    from .uae_model import design_features

    data = args.out or config.ROOT / "web" / "src" / "data"
    data.mkdir(parents=True, exist_ok=True)
    available = [z for z in weather.locations() if weather.available(z)]
    write_json(data / "climate.json", {z: weather.climate(z) for z in available})
    # sampled in the simulator's names, written as the owner names them (hdl.design.sim_to_owner)
    designs = [defaults()]
    designs += [
        sim_to_owner(d)
        for d in sample_designs(60, seed=21, minimum_per_zone=0, mode="balanced")
        if d["location"] in available
    ]
    designs += [sim_to_owner(d) for d in sample_designs(60, seed=22, minimum_per_zone=0) if d["location"] in available]
    cases = [
        {
            "design": d,
            "variants": [{"id": c["id"], "design": v} for c, v in owner_variants(d)],
            "geometry": spec.features(owner_to_sim(d)),
            "features": design_features(owner_to_sim(d)),
        }
        for d in designs[:80]
    ]
    write_json(data / "golden.json", {"cases": cases})
    print(f"Wrote {data / 'climate.json'} ({len(available)} locations) and golden.json ({len(cases)} designs)")
    from .serve import Model, model_dir

    if (model_dir() / "inputs.json").exists():  # the API's ranking, which the website's ranking must match
        model = Model()
        ranked = []
        for d in designs[:12]:
            changed = owner_variants(d)
            heats = model.heat([owner_to_sim(x) for x in [d] + [v for _, v in changed]])
            options = [
                {"change": c["id"], "heat_kwh": h["total"]} for (c, _), h in zip(changed, heats[1:], strict=True)
            ]
            options.sort(key=lambda o: o["heat_kwh"])
            ranked.append({"design": d, "heat_kwh": heats[0], "options": options})
        write_json(data / "rank_golden.json", {"model_files_sha256": model.files_sha256, "cases": ranked})
        print(f"Wrote {data / 'rank_golden.json'} (the API's ranking of {len(ranked)} designs)")


def build_parser() -> argparse.ArgumentParser:
    """The `hdl` argument parser: one subcommand per task, each with its own options."""
    parser = argparse.ArgumentParser(prog="hdl", description="House Design Lab command line.")
    sub = parser.add_subparsers(dest="command", required=True)

    wf = sub.add_parser("web-fixtures", help="Write climate data and golden cases for the website's tests.")
    wf.add_argument("--out", type=Path, default=None, help="folder to write to (default web/src/data)")
    wf.set_defaults(func=_cmd_web_fixtures)

    tu = sub.add_parser("tune-uae-model", help="Tune LightGBM and a challenger (same budget); save the settings.")
    tu.add_argument("--trials", type=int, default=40, help="tuning trials per method (default 40)")
    tu.set_defaults(func=_cmd_tune_uae_model)
    tm = sub.add_parser("train-uae-model", help="Train and validate the UAE model, export it, run the release check.")
    tm.set_defaults(func=_cmd_train_uae_model)
    sm = sub.add_parser("score-uae-model", help="Score the shipped UAE model files on the test villas (no training).")
    sm.set_defaults(func=_cmd_score_uae_model)
    us = sub.add_parser("evaluate-unseen-shapes", help="Retrain without each of four plan shapes; score its villas.")
    us.set_defaults(func=_cmd_evaluate_unseen_shapes)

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
    tr = sub.add_parser("train", help="Train the US heat model on all US homes and export it to models/us_heat.")
    tr.add_argument("--from-saved", action="store_true", help="re-export the saved model instead of training it")
    tr.set_defaults(func=_cmd_train)

    data = sub.add_parser("data", help="Build the model tables with SQL, run the data checks, write the manifest.")
    data.set_defaults(func=_cmd_data)

    sim = sub.add_parser("sim", help="Simulate the UAE villa test or training set in EnergyPlus (resumable).")
    sim.add_argument(
        "--set",
        choices=["test", "train"],
        required=True,
        help="test: 925 villas following the UAE stock by region, age, shape and size; train: 20,000 villas",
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
    """Run the `hdl` command named in `argv` (default: the command line)."""
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
