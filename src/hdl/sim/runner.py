"""Run EnergyPlus on a villa spec and parse the SQLite output (House Design Lab)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path

import pandas as pd

from .. import config
from . import idf as vi

J_TO_KWH = 1.0 / 3.6e6
KW_PER_TON = 3.517
COP = 3.4  # Estidama PVRS minimum seasonal COP (note 04 [32])


def run_case(spec: dict, name: str | None = None, keep: bool = False, high_priority: bool = False) -> dict:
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
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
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
    if not path.exists():
        return dict(severe=-1, warnings=-1, fatal=True)
    txt = path.read_text(errors="replace")
    severe = sum(1 for line in txt.splitlines() if line.strip().startswith("** Severe"))
    fatal = "**  Fatal" in txt or "** Fatal" in txt
    warn = sum(1 for line in txt.splitlines() if line.strip().startswith("** Warning"))
    return dict(severe=severe, warnings=warn, fatal=fatal)


def _env_ids(con):
    env = pd.read_sql(
        "SELECT EnvironmentPeriodIndex AS env, EnvironmentName AS name, EnvironmentType AS type "
        "FROM EnvironmentPeriods",
        con,
    )
    return env


def _vars(con, freq_like: str):
    q = f"""
    SELECT d.KeyValue AS key, d.Name AS var, d.Units AS units, t.EnvironmentPeriodIndex AS env,
           t.Month AS month, t.Day AS day, t.Hour AS hour, t.Minute AS minute, r.Value AS value
    FROM ReportData r
    JOIN ReportDataDictionary d ON r.ReportDataDictionaryIndex = d.ReportDataDictionaryIndex
    JOIN Time t ON r.TimeIndex = t.TimeIndex
    WHERE d.ReportingFrequency LIKE '{freq_like}' AND (t.WarmupFlag IS NULL OR t.WarmupFlag = 0)
    """
    return pd.read_sql(q, con)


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


VARS_ALL = vi.VARS_SURF + vi.VARS_ZONE


def parse_sql(sql: Path, meta: dict) -> dict:
    con = sqlite3.connect(str(sql))
    env = _env_ids(con)
    rp = _vars(con, "Run Period")
    if rp.empty:
        rp = _vars(con, "%Period%")
    hr = _vars(con, "Hourly")
    res = {"environments": env.to_dict("records")}
    fa = meta["floor_area_m2"]
    for _, e in env.iterrows():
        tag = "annual" if e["type"] == 3 else ("dd_" + _dd_tag(e["name"]))
        bd = breakdown(rp, meta, int(e["env"]))
        res[f"{tag}_breakdown_kwh"] = bd
        h = hr[(hr.env == e["env"]) & (hr["var"] == "Zone Ideal Loads Zone Total Cooling Rate")]
        hs = hr[(hr.env == e["env"]) & (hr["var"] == "Zone Ideal Loads Zone Sensible Cooling Rate")]
        if not h.empty:
            tot = h.groupby(["month", "day", "hour"])["value"].sum()
            sen = hs.groupby(["month", "day", "hour"])["value"].sum()
            idx = tot.idxmax()
            res[f"{tag}_peak_kw"] = float(tot.max() / 1000.0)
            res[f"{tag}_peak_sensible_kw_at_peak"] = float(sen.get(idx, float("nan")) / 1000.0)
            res[f"{tag}_peak_time"] = list(map(int, idx))
            res[f"{tag}_peak_tons"] = res[f"{tag}_peak_kw"] / KW_PER_TON
            res[f"{tag}_m2_per_ton"] = fa / res[f"{tag}_peak_tons"] if res[f"{tag}_peak_tons"] > 0 else None
            # sum of zone peaks (non-coincident) for reference
            res[f"{tag}_sum_zone_peaks_kw"] = float(h.groupby("key")["value"].max().sum() / 1000.0)
    if "annual_breakdown_kwh" in res:
        a = res["annual_breakdown_kwh"]
        res["annual_cooling_kwh_th"] = a["cooling_total"]
        res["annual_cooling_kwh_th_per_m2"] = a["cooling_total"] / fa
        res["annual_heating_kwh_th"] = a["heating_total"]
        internal_elec_kwh = meta["internal_elec_kwh"]  # constant 24/7 lights + equipment
        res["internal_elec_kwh"] = internal_elec_kwh
        cool_elec = a["cooling_total"] / COP
        res["cooling_elec_kwh_cop34"] = cool_elec
        if internal_elec_kwh is not None:
            res["eui_kwh_m2"] = (cool_elec + internal_elec_kwh) / fa
            res["cooling_share_of_elec"] = cool_elec / (cool_elec + internal_elec_kwh)
    # incident solar per facade (full outputs only): mean W/m2 over the run period -> kWh/m2/yr
    inc = rp[rp["var"] == "Surface Outside Face Incident Solar Radiation Rate per Area"]
    if not inc.empty:
        ann_env = [int(e["env"]) for _, e in env.iterrows() if e["type"] == 3]
        if ann_env:
            x = inc[inc.env == ann_env[0]].set_index(inc[inc.env == ann_env[0]]["key"].str.upper())["value"]
            per = {}
            for o in "NESW":
                ws = [
                    (sf["name"].upper(), sf["area"])
                    for sf in meta["surfaces"]
                    if sf["element"] == "wall" and sf["orient"] == o
                ]
                a = sum(w for _, w in ws)
                if a > 0:
                    per[o] = float(sum(x.get(n, 0.0) * w for n, w in ws) / a * 8.76)
            roofs = [sf["name"].upper() for sf in meta["surfaces"] if sf["element"] == "roof"]
            per["roof"] = float(sum(x.get(n, 0.0) for n in roofs) / max(len(roofs), 1) * 8.76)
            res["incident_solar_kwh_m2_yr"] = per
    # hourly element breakdown at the coincident peak hour of each design day (full outputs only)
    hrv = hr[hr["var"].isin(VARS_ALL)]
    if not hrv.empty:
        for _, e in env.iterrows():
            if e["type"] != 1:
                continue
            tag = "dd_" + _dd_tag(e["name"])
            if f"{tag}_peak_time" not in res:
                continue
            mo, dy, hh = res[f"{tag}_peak_time"]
            sub = hrv[(hrv.env == e["env"]) & (hrv.month == mo) & (hrv.day == dy) & (hrv.hour == hh)]
            res[f"{tag}_peak_hour_breakdown_kw"] = breakdown(sub, meta, int(e["env"]))
            # full 24 h profile of each element on the design day
            prof = {}
            for h in range(1, 25):
                sub = hrv[(hrv.env == e["env"]) & (hrv.hour == h)]
                prof[h] = breakdown(sub, meta, int(e["env"]))
            res[f"{tag}_hourly_breakdown_kw"] = prof
    res["tables"] = tabular(con)
    con.close()
    return res


def _dd_tag(name: str) -> str:
    n = name.upper()
    if "CLM" in n:
        return "clm"
    if "ASHRAE" in n or "0.4" in n:
        return "ashrae04"
    return "dd"


def tabular(con) -> dict:
    """Pull the summary tables we care about (if present) as list-of-rows."""
    out = {}
    want = [
        ("SensibleHeatGainSummary", None),
        ("Zone Component Load Summary", None),
        ("Facility Component Load Summary", None),
        ("HVACSizingSummary", None),
    ]
    for rep, _ in want:
        try:
            df = pd.read_sql(
                "SELECT ReportForString AS rfor, TableName AS tbl, RowName AS row, ColumnName AS col, "
                "Units AS units, Value AS value FROM TabularDataWithStrings WHERE ReportName=?",
                con,
                params=(rep,),
            )
        except Exception:  # noqa: BLE001
            continue
        if not df.empty:
            out[rep] = df.to_dict("records")
    return out
