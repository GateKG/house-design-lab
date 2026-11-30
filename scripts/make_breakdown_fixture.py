"""Write tests/fixtures/breakdown_run.json from one real EnergyPlus run (needs EnergyPlus; see .env.example).

The default villa at 300 m2 (as in tests/test_energyplus.py) is simulated once. Its run-period report rows are
reduced to the ones `hdl.sim.runner.breakdown` reads (the variables in idf.VARS_SURF and idf.VARS_ZONE: key,
variable, environment and value in joules) and saved with the parts of the run's meta data that `breakdown` reads
and the heat by element the run gave, for the cooling design day and for the year. tests/test_breakdown.py then
checks, without EnergyPlus, that `breakdown` still turns those rows into those numbers.

    uv run python scripts/make_breakdown_fixture.py
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from hdl import config
from hdl import design as dz
from hdl.sim import idf, runner
from hdl.sim.spec import to_spec
from hdl.sim.testset import energyplus_version, require_energyplus

OUT = config.ROOT / "tests" / "fixtures" / "breakdown_run.json"


def main() -> None:
    """Run the villa, reduce its report rows, check nothing `breakdown` needs was dropped, and write the fixture."""
    require_energyplus()
    design = dz.defaults() | {"floor_area_m2": 300}
    res = runner.run_case(to_spec(design), name="breakdown_fixture", keep=True)
    folder = Path(res["run_dir"])
    if not res.get("ok"):
        raise SystemExit(f"The EnergyPlus run failed (run folder kept: {folder})")
    meta = json.loads((folder / "meta.json").read_text())
    with closing(sqlite3.connect(str(folder / "eplusout.sql"))) as con:
        envs = runner._env_ids(con)
        report = runner._run_period_vars(con)
    shutil.rmtree(folder, ignore_errors=True)
    rows = report[report["var"].isin(idf.VARS_SURF + idf.VARS_ZONE)][["env", "var", "key", "value"]]
    if rows.duplicated(["env", "var", "key"]).any():
        raise SystemExit("A report variable has more than one row for a key and environment")
    read = {
        "windows": [{k: w[k] for k in ("name", "orient")} for w in meta["windows"]],
        "surfaces": [{k: s[k] for k in ("name", "element", "orient")} for s in meta["surfaces"]],
        "zones": [{"name": z["name"]} for z in meta["zones"]],
    }
    environments = []
    for _, e in envs.iterrows():
        tag = "annual" if e["type"] == runner.WEATHER_FILE_RUN else "dd_dd"  # as runner.parse_sql names them
        recorded = res[f"{tag}_breakdown_kwh"]
        if runner.breakdown(rows, read, int(e["env"])) != recorded:
            raise SystemExit(f"The reduced rows do not give the run's breakdown for {e['name']}")
        environments.append(
            {"env": int(e["env"]), "name": e["name"], "type": int(e["type"]), "breakdown_kwh": recorded}
        )
    report_rows: dict[str, dict[str, dict[str, float]]] = {}
    for r in rows.itertuples(index=False):
        report_rows.setdefault(str(r.env), {}).setdefault(str(r.var), {})[str(r.key)] = float(r.value)
    fixture = {
        "about": "One EnergyPlus run of the default villa at 300 m2, reduced to the run-period report rows that "
        "hdl.sim.runner.breakdown reads (values in J), with the heat by element (kWh) the run gave; written by "
        "scripts/make_breakdown_fixture.py",
        "energyplus": energyplus_version(),
        "design": design,
        "meta": read,
        "environments": environments,
        "report_rows_j": report_rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fixture, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024:.1f} KB, {len(rows)} report rows)")


if __name__ == "__main__":
    main()
