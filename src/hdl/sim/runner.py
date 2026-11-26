"""Run EnergyPlus on a villa spec and parse the SQLite output (House Design Lab)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import pandas as pd

from .. import config
from ..constants import KW_PER_TON
from . import idf as vi

J_TO_KWH = 1.0 / 3.6e6
COP = 3.4  # Estidama PVRS minimum seasonal COP
WEATHER_FILE_RUN = 3  # EnvironmentPeriods.EnvironmentType of the weather-file year (a design day is 1)
RUN_TIMEOUT_S = 3600  # a run takes about 10 s and 99% finish within 35 s; one still going after an hour is stuck


def run_case(spec: dict, name: str | None = None, keep: bool = False, high_priority: bool = False) -> dict:
    """Build the IDF, run EnergyPlus in its own folder (removed after a good run unless `keep`) and parse it."""
    name = name or uuid.uuid4().hex[:10]
    d = config.runs_dir() / name
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True, exist_ok=True)
    idf, meta = vi.build(spec)
    (d / "in.idf").write_text(idf)
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    epw = spec.get("epw", config.WEATHER_EPW)  # the villa's own weather station
    cmd = [str(config.energyplus_exe()), "-w", str(epw), "-d", str(d), str(d / "in.idf")]
    # Windows: below-normal priority by default so the laptop stays usable during long batches
    flags = 0
    if os.name == "nt":
        flags = 0x00000080 if high_priority else 0x00004000  # HIGH / BELOW_NORMAL_PRIORITY_CLASS
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=RUN_TIMEOUT_S)
    except subprocess.TimeoutExpired as ex:  # subprocess.run has already stopped EnergyPlus
        raise RuntimeError(f"EnergyPlus did not finish within {RUN_TIMEOUT_S} s (run folder kept: {d})") from ex
    wall = time.perf_counter() - t0
    res = dict(name=name, wall_s=wall, returncode=p.returncode, run_dir=str(d))
    err = d / "eplusout.err"
    res.update(parse_err(err))
    sql = d / "eplusout.sql"
    if p.returncode == 0 and sql.exists() and res["severe"] == 0:
        try:
            res.update(parse_sql(sql, meta))
            res["ok"] = True
        except Exception as ex:  # noqa: BLE001
            res["ok"] = False
            res["parse_error"] = repr(ex)
    else:
        res["ok"] = False
        res["stdout_tail"] = p.stdout[-2000:]
    res["features"] = meta["features"]
    res["floor_area_m2"] = meta["floor_area_m2"]
    if not keep and res.get("ok"):
        shutil.rmtree(d, ignore_errors=True)
    return res


def parse_err(path: Path) -> dict:
    """Severe errors, warnings and whether the run ended in a fatal error, from EnergyPlus's .err file."""
    if not path.exists():
        return dict(severe=-1, warnings=-1, fatal=True)
    txt = path.read_text(errors="replace")
    severe = sum(1 for line in txt.splitlines() if line.strip().startswith("** Severe"))
    fatal = "**  Fatal" in txt or "** Fatal" in txt
    warn = sum(1 for line in txt.splitlines() if line.strip().startswith("** Warning"))
    return dict(severe=severe, warnings=warn, fatal=fatal)


def _env_ids(con) -> pd.DataFrame:
    """The simulated environments (the cooling design day and the weather-file year): index, name and type."""
    return pd.read_sql(
        "SELECT EnvironmentPeriodIndex AS env, EnvironmentName AS name, EnvironmentType AS type "
        "FROM EnvironmentPeriods",
        con,
    )


def _vars(con, freq_like: str) -> pd.DataFrame:
    """Every value reported at the frequencies matching `freq_like` (an SQL LIKE pattern), warm-up days left out."""
    q = """
    SELECT d.KeyValue AS key, d.Name AS var, d.Units AS units, t.EnvironmentPeriodIndex AS env,
           t.Month AS month, t.Day AS day, t.Hour AS hour, t.Minute AS minute, r.Value AS value
    FROM ReportData r
    JOIN ReportDataDictionary d ON r.ReportDataDictionaryIndex = d.ReportDataDictionaryIndex
    JOIN Time t ON r.TimeIndex = t.TimeIndex
    WHERE d.ReportingFrequency LIKE ? AND (t.WarmupFlag IS NULL OR t.WarmupFlag = 0)
    """
    return pd.read_sql(q, con, params=(freq_like,))


def _run_period_vars(con) -> pd.DataFrame:
    """Values summed over each whole environment: the "Run Period" frequency, else any named like "%Period%"."""
    rp = _vars(con, "Run Period")
    return _vars(con, "%Period%") if rp.empty else rp


def breakdown(rp: pd.DataFrame, meta: dict, env_id: int) -> dict:
    """Heat flows into the zones (kWh, + = heat gain to the conditioned space) by element."""
    x = rp[rp.env == env_id]
    piv = x.pivot_table(index="key", columns="var", values="value", aggfunc="sum").fillna(0.0) * J_TO_KWH
    piv.index = piv.index.str.upper()
    out = {}
    col = lambda c: piv[c] if c in piv.columns else pd.Series(0.0, index=piv.index)  # noqa: E731
    wgain, wloss = col("Surface Window Heat Gain Energy"), col("Surface Window Heat Loss Energy")
    wsol = col("Surface Window Transmitted Solar Radiation Energy")
    cond = col("Surface Inside Face Conduction Heat Transfer Energy")
    for o in "NESW":
        names = [w["name"].upper() for w in meta["windows"] if w["orient"] == o]
        out[f"windows_{o}"] = float(sum(wgain.get(n, 0) - wloss.get(n, 0) for n in names))
        out[f"window_solar_{o}"] = float(sum(wsol.get(n, 0) for n in names))
    for o in "NESW":
        names = [sf["name"].upper() for sf in meta["surfaces"] if sf["element"] == "wall" and sf["orient"] == o]
        out[f"walls_{o}"] = float(sum(cond.get(n, 0) for n in names))
    for el in ("roof", "ground_floor", "interzone", "partition"):
        names = [sf["name"].upper() for sf in meta["surfaces"] if sf["element"] == el]
        out[el] = float(sum(cond.get(n, 0) for n in names))
    mass = [z["name"].upper() + "_MASS" for z in meta["zones"]]
    out["internal_mass"] = float(sum(cond.get(n, 0) for n in mass))
    zones = [z["name"].upper() for z in meta["zones"]]
    ideal = [z + "_IDEAL" for z in zones]
    zsum = lambda c, keys: float(sum(col(c).get(k, 0) for k in keys))  # noqa: E731
    out["infiltration_sensible"] = zsum("Zone Infiltration Sensible Heat Gain Energy", zones) - zsum(
        "Zone Infiltration Sensible Heat Loss Energy", zones
    )
    out["infiltration_latent"] = zsum("Zone Infiltration Latent Heat Gain Energy", zones) - zsum(
        "Zone Infiltration Latent Heat Loss Energy", zones
    )
    out["internal_total"] = zsum("Zone Total Internal Total Heating Energy", zones)
    out["internal_latent"] = zsum("Zone Total Internal Latent Gain Energy", zones)
    out["cooling_total"] = zsum("Zone Ideal Loads Zone Total Cooling Energy", ideal)
    out["cooling_sensible"] = zsum("Zone Ideal Loads Zone Sensible Cooling Energy", ideal)
    out["cooling_latent"] = zsum("Zone Ideal Loads Zone Latent Cooling Energy", ideal)
    out["heating_total"] = zsum("Zone Ideal Loads Zone Total Heating Energy", ideal)
    out["heating_sensible"] = zsum("Zone Ideal Loads Zone Sensible Heating Energy", ideal)
    # sensible closure: cooling_sens - heating_sens ~= sum of sensible gains
    sens_sum = (
        sum(out[f"windows_{o}"] for o in "NESW")
        + sum(out[f"walls_{o}"] for o in "NESW")
        + out["roof"]
        + out["ground_floor"]
        + out["interzone"]
        + out["partition"]
        + out["internal_mass"]
        + out["infiltration_sensible"]
        + out["internal_total"]
        - out["internal_latent"]
    )
    out["sensible_gain_sum"] = sens_sum
    out["sensible_closure_err"] = sens_sum - (out["cooling_sensible"] - out["heating_sensible"])
    return out


def parse_sql(sql: Path, meta: dict) -> dict:
    """Heat flows by element, the peak cooling load and the yearly totals of one run, from its SQLite output."""
    with closing(sqlite3.connect(str(sql))) as con:
        env = _env_ids(con)
        rp = _run_period_vars(con)
        hr = _vars(con, "Hourly")
        res: dict[str, Any] = {"environments": env.to_dict("records")}
        for _, e in env.iterrows():
            tag = "annual" if e["type"] == WEATHER_FILE_RUN else "dd_dd"  # the year, or the cooling design day
            res[f"{tag}_breakdown_kwh"] = breakdown(rp, meta, int(e["env"]))
            res.update(_peak(hr[hr.env == e["env"]], tag, meta["floor_area_m2"]))
        if "annual_breakdown_kwh" in res:
            res.update(_annual_totals(res["annual_breakdown_kwh"], meta))
        res["tables"] = tabular(con)
    return res


def _peak(hr: pd.DataFrame, tag: str, floor_area: float) -> dict:
    """Peak cooling in one environment from its hourly rates: the villa's highest load (kW, tons), its hour and
    sensible part, and the sum of the zones' own peaks. Empty when no hourly cooling rate was reported."""
    total = hr[hr["var"] == vi.TOTAL_COOLING_RATE]
    if total.empty:
        return {}
    by_hour = total.groupby(["month", "day", "hour"])["value"].sum()
    sensible = hr[hr["var"] == vi.SENSIBLE_COOLING_RATE].groupby(["month", "day", "hour"])["value"].sum()
    when = cast(tuple[int, int, int], by_hour.idxmax())  # (month, day, hour)
    peak_kw = float(by_hour.max() / 1000.0)
    tons = peak_kw / KW_PER_TON
    return {
        f"{tag}_peak_kw": peak_kw,
        f"{tag}_peak_sensible_kw_at_peak": float(sensible.get(when, float("nan")) / 1000.0),
        f"{tag}_peak_time": list(map(int, when)),
        f"{tag}_peak_tons": tons,
        f"{tag}_m2_per_ton": floor_area / tons if tons > 0 else None,
        f"{tag}_sum_zone_peaks_kw": float(total.groupby("key")["value"].max().sum() / 1000.0),  # not coincident
    }


def _annual_totals(a: dict, meta: dict) -> dict:
    """Yearly cooling and heating heat, and the electricity of the air conditioner (at COP), lights and appliances."""
    fa = meta["floor_area_m2"]
    internal = meta["internal_elec_kwh"]  # lights and appliances over the year, following their hourly use profiles
    cool_elec = a["cooling_total"] / COP
    return {
        "annual_cooling_kwh_th": a["cooling_total"],
        "annual_cooling_kwh_th_per_m2": a["cooling_total"] / fa,
        "annual_heating_kwh_th": a["heating_total"],
        "internal_elec_kwh": internal,
        "cooling_elec_kwh_cop34": cool_elec,
        "eui_kwh_m2": (cool_elec + internal) / fa,
        "cooling_share_of_elec": cool_elec / (cool_elec + internal),
    }


def tabular(con) -> dict:
    """The summary report the model asks for (idf.SUMMARY_REPORT), if present, as a list of rows."""
    try:
        df = pd.read_sql(
            "SELECT ReportForString AS rfor, TableName AS tbl, RowName AS row, ColumnName AS col, "
            "Units AS units, Value AS value FROM TabularDataWithStrings WHERE ReportName=?",
            con,
            params=(vi.SUMMARY_REPORT,),
        )
    except Exception:  # noqa: BLE001
        return {}
    return {vi.SUMMARY_REPORT: df.to_dict("records")} if not df.empty else {}
