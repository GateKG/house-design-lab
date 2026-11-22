"""Write an EnergyPlus 26.2 IDF for a parametric UAE villa (House Design Lab).

Plain-text IDF generation (no geomeppy): one zone per rectangle per floor,
adiabatic partition walls where rectangles touch, interzone floor/ceiling
pairs between storeys, ZoneHVAC:IdealLoadsAirSystem per zone.
"""

from __future__ import annotations

import copy

from . import envelope as env
from . import geometry as geo

# EPW header GROUND TEMPERATURES, 0.5 m depth (undisturbed soil), Jan..Dec
GROUND_05M = [22.08, 21.40, 22.61, 24.50, 29.46, 33.28, 35.86, 36.65, 35.31, 32.34, 28.37, 24.69]

BASE_SPEC = dict(
    family="box",
    shape_kw=dict(aspect=1.5, long_axis="x"),
    footprint_m2=200.0,
    n_floors=2,
    floor_h=3.6,
    north_axis=0.0,
    wwr=dict(N=0.2, E=0.2, S=0.2, W=0.4),  # building-relative sides; front (W) 40 %
    glazing="single_clear",
    wall_u=2.2,
    roof_u=1.3,
    wall_abs=0.6,
    roof_abs=0.7,
    overhang_frac=0.0,  # overhang depth as fraction of window height (all windows)
    infiltration_ach=0.5,
    people_per_m2=6 / 400.0,
    activity_w=120.0,  # 6 occupants in 400 m2, 24/7
    lights_w_m2=1.0,
    equip_w_m2=1.5,  # with people: ~4.3 W/m2 (RESNET 301 total gains)
    cool_sp=24.0,
    heat_sp=18.0,
    dehum_rh=60.0,
    internal_mass_ratio=1.0,  # partition-wall area per m2 floor (assumed)
    ground="kiva",  # "kiva" | "stat05" | "adiabatic24"
    design_day="clm",  # "clm" (46.1/29.4) | "ashrae04" (45.2/23.0) | "both"
    outputs="full",  # "full" | "lean"
    timestep=6,
    solar_distribution="FullExterior",
    annual=True,
)


def spec_with(**changes) -> dict:
    s = copy.deepcopy(BASE_SPEC)
    for k, v in changes.items():
        s[k] = copy.deepcopy(v)
    return s


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.6g}" if abs(v) >= 1e-4 or v == 0 else f"{v:.6e}"
    return str(v)


def obj(name: str, *fields) -> str:
    vals = [_fmt(f) for f in fields]
    return name + ",\n    " + ",\n    ".join(vals) + ";\n"


def hourly_schedule(name: str, fractions: list[float]) -> str:
    """Schedule:Compact with the same 24 hourly fractions every day (hours ending 01:00 to 24:00)."""
    if len(fractions) != 24:
        raise ValueError("an hourly profile needs 24 values")
    fields = ["Fraction", "Through: 12/31", "For: AllDays"]
    for hour, value in enumerate(fractions, start=1):
        fields += [f"Until: {hour:02d}:00", float(value)]
    return obj("Schedule:Compact", name, *fields)


def ddy_cooling_design_day(ddy_text: str, label: str = "Ann Clg .4% Condns DB=>MWB") -> str:
    """The station's 0.4% cooling design day, copied from its .ddy file as one IDF object."""
    lines = ddy_text.splitlines()
    for i, line in enumerate(lines):
        if label in line:
            start = max(j for j in range(i + 1) if lines[j].strip().startswith("SizingPeriod:DesignDay"))
            end = next(j for j in range(i, len(lines)) if lines[j].split("!")[0].rstrip().endswith(";"))
            return "\n".join(lines[start : end + 1]) + "\n"
    raise ValueError(f"design day {label!r} not found")


# --------------------------------------------------------------------------- design days
def design_day_objs(which: str, ddy_object: str | None = None) -> list[str]:
    if which == "ddy":
        if not ddy_object:
            raise ValueError("design_day='ddy' needs the design-day object from the station's .ddy file")
        return [ddy_object]
    out = []
    if which in ("clm", "both"):
        # Abu Dhabi DoE Cooling Load Manual (Jul 2026) design condition 46.1 C DB / 29.4 C WB.
        # Month, daily range, WB range, wind and clear-sky taus from the TMYx DDY 0.4% DB=>MWB day.
        out.append(
            obj(
                "SizingPeriod:DesignDay",
                "AbuDhabi CLM 46.1DB 29.4WB",
                8,
                21,
                "SummerDesignDay",
                46.1,
                13.4,
                "DefaultMultipliers",
                "",
                "Wetbulb",
                29.4,
                "",
                "",
                "",
                7.2,
                101003.0,
                4.2,
                300.0,
                "No",
                "No",
                "No",
                "ASHRAETau2017",
                "",
                "",
                0.774,
                1.423,
            )
        )
    if which in ("ashrae04", "both"):
        out.append(
            obj(
                "SizingPeriod:DesignDay",
                "AbuDhabi ASHRAE 0.4pct 45.2DB 23.0MCWB",
                8,
                21,
                "SummerDesignDay",
                45.2,
                13.4,
                "DefaultMultipliers",
                "",
                "Wetbulb",
                23.0,
                "",
                "",
                "",
                7.2,
                101003.0,
                4.2,
                300.0,
                "No",
                "No",
                "No",
                "ASHRAETau2017",
                "",
                "",
                0.774,
                1.423,
            )
        )
    return out


# --------------------------------------------------------------------------- massing
ROOF_SHADE_HEIGHT_M = 2.5  # canopy height above the roof it shades


def massing_levels(s: dict) -> list[dict[int, geo.Rect]]:
    """The plan of every level, bottom to top, as {block index: rectangle}.

    Level 0 is the ground floor. Floors above it share one plan, which may be smaller than the ground
    floor (`upper_share`). An optional room on the roof (`roof_room_m2`) adds a small top level.
    """
    if s.get("levels"):
        return s["levels"]
    ground = geo.make_shape(s["family"], s["footprint_m2"], **s.get("shape_kw", {}))
    levels = [dict(enumerate(ground))]
    if s["n_floors"] > 1:
        upper, _ = geo.upper_floor(ground, float(s.get("upper_share", 1.0)))
        levels += [dict(enumerate(upper)) for _ in range(s["n_floors"] - 1)]
    if float(s.get("roof_room_m2", 0.0)) > 0:
        top_keys = sorted(levels[-1])
        k, room = geo.roof_room([levels[-1][i] for i in top_keys], float(s["roof_room_m2"]))
        levels.append({top_keys[k]: room})
    return levels


def _floor_verts(r: geo.Rect, z: float) -> list[tuple]:
    return [(r.x1, r.y1, z), (r.x1, r.y0, z), (r.x0, r.y0, z), (r.x0, r.y1, z)]


def _ceiling_verts(r: geo.Rect, z: float) -> list[tuple]:
    return [(r.x0, r.y1, z), (r.x0, r.y0, z), (r.x1, r.y0, z), (r.x1, r.y1, z)]


def _same(a: geo.Rect, b: geo.Rect, tol: float = 1e-6) -> bool:
    return all(abs(p - q) < tol for p, q in zip((a.x0, a.y0, a.x1, a.y1), (b.x0, b.y0, b.x1, b.y1), strict=True))


def _roof_shade(name: str, part: geo.Rect, z: float, cover: float) -> str:
    """A horizontal canopy above a roof, centred, covering the fraction `cover` of its area."""
    f = cover**0.5
    cx, cy = (part.x0 + part.x1) / 2.0, (part.y0 + part.y1) / 2.0
    hx, hy = f * (part.x1 - part.x0) / 2.0, f * (part.y1 - part.y0) / 2.0
    verts = [(cx - hx, cy + hy, z), (cx - hx, cy - hy, z), (cx + hx, cy - hy, z), (cx + hx, cy + hy, z)]
    flat = [round(c, 4) for v in verts for c in v]
    return obj("Shading:Building:Detailed", name, "", 4, *flat)


# --------------------------------------------------------------------------- builder
def build(spec: dict) -> tuple[str, dict]:
    """Return (idf_text, meta). meta lists surfaces with element tags for parsing."""
    s = spec
    fh = s["floor_h"]
    na = float(s["north_axis"])
    lines: list[str] = []
    A = lines.append

    A("Version,26.2;\n")
    A(
        obj(
            "SimulationControl",
            "Yes" if s["outputs"] == "full" else "No",
            "No",
            "No",
            "Yes",
            "Yes" if s["annual"] else "No",
            "No",
            1,
        )
    )
    A(obj("Building", "Villa", na, "Suburbs", 0.04, 0.4, s["solar_distribution"], 25, 6))
    A(f"Timestep,{s['timestep']};\n")
    A(obj("SurfaceConvectionAlgorithm:Inside", "TARP"))
    A(obj("SurfaceConvectionAlgorithm:Outside", "DOE-2"))
    A(obj("HeatBalanceAlgorithm", "ConductionTransferFunction"))
    # site and design day of the villa's weather station (defaults: Abu Dhabi International Airport)
    A(obj("Site:Location", *s.get("site", ("Abu Dhabi Intl AP 412170", 24.433, 54.651, 4.0, 26.8))))
    lines.extend(design_day_objs(s["design_day"], s.get("ddy_object")))
    A(obj("RunPeriod", "Annual", 1, 1, "", 12, 31, "", "", "Yes", "Yes", "No", "Yes", "Yes"))
    if s["ground"] == "stat05":
        A(obj("Site:GroundTemperature:BuildingSurface", *GROUND_05M))
    elif s["ground"] == "adiabatic24":
        A(obj("Site:GroundTemperature:BuildingSurface", *([float(s["cool_sp"])] * 12)))

    # schedules
    A(obj("ScheduleTypeLimits", "Fraction", 0, 1, "Continuous"))
    A(obj("ScheduleTypeLimits", "Temperature", -60, 200, "Continuous"))
    A(obj("ScheduleTypeLimits", "AnyNumber"))
    A(obj("ScheduleTypeLimits", "Control", 0, 4, "Discrete"))
    A(obj("ScheduleTypeLimits", "Humidity", 0, 100, "Continuous"))
    A(obj("Schedule:Constant", "AlwaysOn", "Fraction", 1.0))
    A(obj("Schedule:Constant", "CoolSP", "Temperature", float(s["cool_sp"])))
    A(obj("Schedule:Constant", "HeatSP", "Temperature", float(s["heat_sp"])))
    A(obj("Schedule:Constant", "DualSPType", "Control", 4))
    A(obj("Schedule:Constant", "Activity", "AnyNumber", float(s["activity_w"])))
    A(obj("Schedule:Constant", "DehumRH", "Humidity", float(s["dehum_rh"])))
    A(obj("Schedule:Constant", "HumRH", "Humidity", 0.0))
    # hourly use profiles (people, lighting, appliances); without them the gains are constant all day
    for key, name in (("occ_profile", "OccSch"), ("light_profile", "LightSch"), ("equip_profile", "EquipSch")):
        if s.get(key):
            A(hourly_schedule(name, s[key]))

    # materials & constructions
    wall = env.wall_layers(s["wall_u"], s["wall_abs"])
    roof = env.roof_layers(s["roof_u"], s["roof_abs"])
    gfl = env.ground_floor_layers()
    ifl = env.interior_floor_layers()
    part = env.partition_layers()
    mats = {}
    for m in wall + roof + gfl + ifl + part:
        mats.setdefault(m.name, m)
    for m in mats.values():
        A(env.idf_material(m) + "\n")
    g = s["glazing"]
    # a named product from envelope.GLAZING, or explicit {"u", "shgc", "vt"} from the design schema
    u, shgc, vt = (g["u"], g["shgc"], g["vt"]) if isinstance(g, dict) else env.GLAZING[g]
    A(obj("WindowMaterial:SimpleGlazingSystem", "Glass", u, shgc, vt))
    A(obj("Construction", "ExtWall", *[m.name for m in wall]))
    A(obj("Construction", "Roof", *[m.name for m in roof]))
    A(obj("Construction", "GroundFloor", *[m.name for m in gfl]))
    A(obj("Construction", "IntFloor", *[m.name for m in ifl]))
    A(obj("Construction", "IntCeiling", *[m.name for m in reversed(ifl)]))
    A(obj("Construction", "Partition", *[m.name for m in part]))
    A(obj("Construction", "Window", "Glass"))

    if s["ground"] == "kiva":
        A(obj("Foundation:Kiva", "SlabFoundation", 24.0))

    A(obj("GlobalGeometryRules", "UpperLeftCorner", "Counterclockwise", "Relative", "Relative", "Relative"))

    levels = massing_levels(s)
    meta = dict(surfaces=[], windows=[], zones=[], rects=[r.__dict__ for r in levels[0].values()])
    roof_shade = float(s.get("roof_shade", 0.0))

    for fl, level in enumerate(levels):
        z0, z1 = fl * fh, (fl + 1) * fh
        order = sorted(level)
        eds = geo.edges([level[i] for i in order])
        above = levels[fl + 1] if fl + 1 < len(levels) else {}
        for pos, ri in enumerate(order):
            r = level[ri]
            zn = f"Z{ri}F{fl}"
            meta["zones"].append(dict(name=zn, rect=ri, floor=fl, area=r.area))
            A(obj("Zone", zn, 0, 0, 0, 0, 1, 1, "autocalculate", "autocalculate", "autocalculate", "", "", "Yes"))
            # walls
            for k, e in enumerate([e for e in eds if e["rect"] == pos]):
                (x1, y1), (x2, y2) = e["p1"], e["p2"]
                sn = f"{zn}_W{k}{e['side']}"
                verts = [(x1, y1, z1), (x1, y1, z0), (x2, y2, z0), (x2, y2, z1)]
                if e["exterior"]:
                    A(_surface(sn, "Wall", "ExtWall", zn, "Outdoors", "", "SunExposed", "WindExposed", verts))
                    orient = geo.true_orientation(geo.SIDE_AZ[e["side"]], na)
                    meta["surfaces"].append(
                        dict(name=sn, zone=zn, element="wall", side=e["side"], orient=orient, area=e["length"] * fh)
                    )
                    w = s["wwr"][e["side"]]
                    if w > 0 and e["length"] > 0.6:
                        wn = sn + "_Win"
                        width = 0.8 * e["length"]
                        height = w * fh / 0.8
                        head = min(2.7, fh - 0.3)
                        sill = head - height
                        if sill < 0.1:
                            sill = 0.1
                            head = sill + height
                        a = 0.1 * e["length"]
                        ux, uy = (x2 - x1) / e["length"], (y2 - y1) / e["length"]
                        lx, ly = x1 + ux * a, y1 + uy * a
                        rx, ry = lx + ux * width, ly + uy * width
                        wv = [(lx, ly, z0 + head), (lx, ly, z0 + sill), (rx, ry, z0 + sill), (rx, ry, z0 + head)]
                        A(_window(wn, "Window", sn, wv))
                        meta["windows"].append(
                            dict(name=wn, zone=zn, side=e["side"], orient=orient, area=width * height, height=height)
                        )
                        if s["overhang_frac"] > 0:
                            A(
                                obj(
                                    "Shading:Overhang:Projection",
                                    wn + "_OH",
                                    wn,
                                    0.05,
                                    90.0,
                                    0.0,
                                    0.0,
                                    float(s["overhang_frac"]),
                                )
                            )
                else:
                    A(_surface(sn, "Wall", "Partition", zn, "Adiabatic", "", "NoSun", "NoWind", verts))
                    meta["surfaces"].append(
                        dict(name=sn, zone=zn, element="partition", side=e["side"], orient="", area=e["length"] * fh)
                    )
            # floor
            fverts = _floor_verts(r, z0)
            fname = f"{zn}_Floor"
            if fl == 0:
                if s["ground"] == "kiva":
                    A(
                        _surface(
                            fname, "Floor", "GroundFloor", zn, "Foundation", "SlabFoundation", "NoSun", "NoWind", fverts
                        )
                    )
                    exp_p = sum(e["length"] for e in eds if e["rect"] == pos and e["exterior"])
                    A(
                        obj(
                            "SurfaceProperty:ExposedFoundationPerimeter",
                            fname,
                            "TotalExposedPerimeter",
                            max(exp_p, 0.01),
                        )
                    )
                else:
                    A(_surface(fname, "Floor", "GroundFloor", zn, "Ground", "", "NoSun", "NoWind", fverts))
                meta["surfaces"].append(
                    dict(name=fname, zone=zn, element="ground_floor", side="", orient="", area=r.area)
                )
            else:
                A(
                    _surface(
                        fname, "Floor", "IntFloor", zn, "Surface", f"Z{ri}F{fl - 1}_CeilC", "NoSun", "NoWind", fverts
                    )
                )
                meta["surfaces"].append(dict(name=fname, zone=zn, element="interzone", side="", orient="", area=r.area))
            # ceiling: the part under the zone above (if any) is an inner ceiling, the rest is roof
            up = above.get(ri)
            if up is None:
                covered, exposed = None, [r]
            elif _same(up, r):
                covered, exposed = r, []
            else:
                covered, exposed = up, geo.rect_minus(r, up)
            if covered is not None:
                cname = f"{zn}_CeilC"
                A(
                    _surface(
                        cname,
                        "Ceiling",
                        "IntCeiling",
                        zn,
                        "Surface",
                        f"Z{ri}F{fl + 1}_Floor",
                        "NoSun",
                        "NoWind",
                        _ceiling_verts(covered, z1),
                    )
                )
                meta["surfaces"].append(
                    dict(name=cname, zone=zn, element="interzone", side="", orient="", area=covered.area)
                )
            for k, part in enumerate(exposed):
                rn = f"{zn}_Roof{k}"
                A(
                    _surface(
                        rn, "Roof", "Roof", zn, "Outdoors", "", "SunExposed", "WindExposed", _ceiling_verts(part, z1)
                    )
                )
                meta["surfaces"].append(dict(name=rn, zone=zn, element="roof", side="", orient="", area=part.area))
                if roof_shade > 0:
                    A(_roof_shade(rn + "_Shade", part, z1 + ROOF_SHADE_HEIGHT_M, roof_shade))
            if s["internal_mass_ratio"] > 0:
                A(obj("InternalMass", f"{zn}_Mass", "Partition", zn, "", s["internal_mass_ratio"] * r.area))
            # gains
            A(
                obj(
                    "People",
                    f"{zn}_People",
                    zn,
                    "OccSch" if s.get("occ_profile") else "AlwaysOn",
                    "People/Area",
                    "",
                    s["people_per_m2"],
                    "",
                    0.3,
                    "autocalculate",
                    "Activity",
                )
            )
            A(
                obj(
                    "Lights",
                    f"{zn}_Lights",
                    zn,
                    "LightSch" if s.get("light_profile") else "AlwaysOn",
                    "Watts/Area",
                    "",
                    s["lights_w_m2"],
                    "",
                    0.0,
                    0.42,
                    0.18,
                    1.0,
                    "Lighting",
                )
            )
            A(
                obj(
                    "ElectricEquipment",
                    f"{zn}_Equip",
                    zn,
                    "EquipSch" if s.get("equip_profile") else "AlwaysOn",
                    "Watts/Area",
                    "",
                    s["equip_w_m2"],
                    "",
                    0.0,
                    0.3,
                    0.0,
                    "Equipment",
                )
            )
            A(
                obj(
                    "ZoneInfiltration:DesignFlowRate",
                    f"{zn}_Inf",
                    zn,
                    "AlwaysOn",
                    "AirChanges/Hour",
                    "",
                    "",
                    "",
                    float(s["infiltration_ach"]),
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                )
            )
            # controls + HVAC
            A(
                obj(
                    "ZoneControl:Thermostat",
                    f"{zn}_Tstat",
                    zn,
                    "DualSPType",
                    "ThermostatSetpoint:DualSetpoint",
                    "DualSP",
                )
            )
            A(obj("ZoneControl:Humidistat", f"{zn}_Hstat", zn, "HumRH", "DehumRH"))
            A(
                obj(
                    "Sizing:Zone",
                    zn,
                    "SupplyAirTemperature",
                    13.0,
                    "",
                    "SupplyAirTemperature",
                    50.0,
                    "",
                    0.0085,
                    0.008,
                    "",
                    1.0,
                    1.0,
                    "DesignDay",
                )
            )
            A(obj("ZoneHVAC:EquipmentConnections", zn, f"{zn}_Eq", f"{zn}_Supply", "", f"{zn}_Air", f"{zn}_Return"))
            A(
                obj(
                    "ZoneHVAC:EquipmentList",
                    f"{zn}_Eq",
                    "SequentialLoad",
                    "ZoneHVAC:IdealLoadsAirSystem",
                    f"{zn}_Ideal",
                    1,
                    1,
                    "",
                    "",
                )
            )
            A(
                obj(
                    "ZoneHVAC:IdealLoadsAirSystem",
                    f"{zn}_Ideal",
                    "",
                    f"{zn}_Supply",
                    "",
                    "",
                    50.0,
                    13.0,
                    0.0156,
                    0.0077,
                    "NoLimit",
                    "",
                    "",
                    "NoLimit",
                    "",
                    "",
                    "",
                    "",
                    "Humidistat",
                    0.7,
                    "None",
                )
            )
    A(obj("ThermostatSetpoint:DualSetpoint", "DualSP", "HeatSP", "CoolSP"))

    A(outputs(s["outputs"]))
    meta["floor_area_m2"] = sum(r.area for level in levels for r in level.values())
    meta["levels"] = [{str(i): r.__dict__ for i, r in level.items()} for level in levels]
    light_frac = sum(s["light_profile"]) / 24.0 if s.get("light_profile") else 1.0
    equip_frac = sum(s["equip_profile"]) / 24.0 if s.get("equip_profile") else 1.0
    meta["internal_elec_kwh"] = (
        (s["lights_w_m2"] * light_frac + s["equip_w_m2"] * equip_frac) * meta["floor_area_m2"] * 8.76
    )
    meta["features"] = geo.massing_features(levels, fh, s["wwr"], na)
    return "".join(lines), meta


def _surface(name, stype, cons, zone, obc, obc_obj, sun, wind, verts):
    flat = []
    for v in verts:
        flat.extend([round(c, 4) for c in v])
    return obj(
        "BuildingSurface:Detailed",
        name,
        stype,
        cons,
        zone,
        "",
        obc,
        obc_obj,
        sun,
        wind,
        "autocalculate",
        len(verts),
        *flat,
    )


def _window(name, stype, host, verts):
    flat = []
    for v in verts:
        flat.extend([round(c, 4) for c in v])
    return obj(
        "FenestrationSurface:Detailed", name, stype, "Window", host, "", "autocalculate", "", 1, len(verts), *flat
    )


VARS_SURF = [
    "Surface Window Heat Gain Energy",
    "Surface Window Heat Loss Energy",
    "Surface Window Transmitted Solar Radiation Energy",
    "Surface Inside Face Conduction Heat Transfer Energy",
]
VARS_ZONE = [
    "Zone Infiltration Sensible Heat Gain Energy",
    "Zone Infiltration Sensible Heat Loss Energy",
    "Zone Infiltration Latent Heat Gain Energy",
    "Zone Infiltration Latent Heat Loss Energy",
    "Zone Total Internal Total Heating Energy",
    "Zone Total Internal Latent Gain Energy",
    "Zone Ideal Loads Zone Total Cooling Energy",
    "Zone Ideal Loads Zone Sensible Cooling Energy",
    "Zone Ideal Loads Zone Latent Cooling Energy",
    "Zone Ideal Loads Zone Total Heating Energy",
    "Zone Ideal Loads Zone Sensible Heating Energy",
]


def outputs(level: str) -> str:
    out = []
    out.append(obj("Output:SQLite", "SimpleAndTabular"))
    out.append(obj("OutputControl:Table:Style", "HTML"))
    if level == "full":
        out.append(obj("Output:Table:SummaryReports", "AllSummaryAndSizingPeriod"))
        freqs = ["RunPeriod", "Hourly"]
        out.append(
            obj("Output:Variable", "*", "Surface Outside Face Incident Solar Radiation Rate per Area", "RunPeriod")
        )
    else:
        out.append(obj("Output:Table:SummaryReports", "SensibleHeatGainSummary"))
        freqs = ["RunPeriod"]
        # only SQLite + err: skip the text files EnergyPlus writes by default
        out.append(
            obj(
                "OutputControl:Files",
                "No",
                "No",
                "No",
                "No",
                "No",
                "Yes",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "Yes",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
                "No",
            )
        )
    for f in freqs:
        for v in VARS_SURF + VARS_ZONE:
            out.append(obj("Output:Variable", "*", v, f))
    # peak load always needs a sub-daily cooling rate
    out.append(obj("Output:Variable", "*", "Zone Ideal Loads Zone Total Cooling Rate", "Hourly"))
    out.append(obj("Output:Variable", "*", "Zone Ideal Loads Zone Sensible Cooling Rate", "Hourly"))
    out.append(obj("Output:Variable", "*", "Zone Mean Air Temperature", "RunPeriod"))
    out.append(obj("Output:Variable", "*", "Zone Air Relative Humidity", "RunPeriod"))
    if level == "full":
        out.append(obj("Output:Variable", "Environment", "Site Outdoor Air Drybulb Temperature", "Hourly"))
    return "".join(out)
