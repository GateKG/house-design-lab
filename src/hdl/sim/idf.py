"""Write an EnergyPlus 26.2 IDF for a parametric UAE villa (House Design Lab).

Plain-text IDF generation (no geomeppy): one zone per rectangle per floor, adiabatic partition walls
where rectangles touch, interzone floor/ceiling pairs between storeys, a ground floor on a Kiva slab
foundation and a ZoneHVAC:IdealLoadsAirSystem per zone. The zones are sized on the weather station's
cooling design day, copied from its .ddy file (`ddy_object`), and the run writes the SQLite output that
`runner.parse_sql` reads. Comments name the EnergyPlus field each value fills, as spelled in the
EnergyPlus data dictionary (Energy+.idd).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from . import envelope as env
from . import geometry as geo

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
    people_per_m2=6 / 400.0,  # 6 occupants in 400 m2
    activity_w=120.0,  # heat given off by each person (W)
    lights_w_m2=1.0,
    equip_w_m2=1.5,  # with people: ~4.3 W/m2 (RESNET 301 total gains)
    cool_sp=24.0,
    heat_sp=18.0,
    dehum_rh=60.0,
    internal_mass_ratio=1.0,  # partition-wall area per m2 floor (assumed)
    design_day="ddy",  # the only option: the station's design day, given as `ddy_object`
    outputs="lean",  # the only option: the SQLite variables runner.parse_sql reads
    timestep=6,
    solar_distribution="FullExterior",
    annual=True,
)

# Site:Location of the default weather file (config.WEATHER_EPW): Name, Latitude, Longitude, Time Zone, Elevation (m)
DEFAULT_SITE = ("Abu Dhabi Intl AP 412170", 24.433, 54.651, 4.0, 26.8)

# Windows: each spans the middle 80% of its wall (a 10% margin at each end) and is as tall as the side's glass
# share needs; its head is at 2.7 m (at least 0.3 m below the ceiling) unless that would put the sill below
# 0.1 m. Walls of geometry.MIN_WINDOW_WALL_M or shorter get no window.
WINDOW_WIDTH_SHARE = 0.8
WINDOW_END_MARGIN = 0.1
WINDOW_HEAD_M = 2.7
WINDOW_HEAD_BELOW_CEILING_M = 0.3
MIN_SILL_M = 0.1
OVERHANG_ABOVE_WINDOW_M = 0.05  # Shading:Overhang:Projection, Height above Window or Door
ROOF_SHADE_HEIGHT_M = 2.5  # canopy height above the roof it shades
MIN_EXPOSED_PERIMETER_M = 0.01  # lower limit of Total Exposed Perimeter, for a ground-floor block with no outside wall

# Supply air limits of the ideal air system (Sizing:Zone and ZoneHVAC:IdealLoadsAirSystem)
COOLING_SUPPLY_AIR_C = 13.0
HEATING_SUPPLY_AIR_C = 50.0

# Hourly use profiles in the spec and the Schedule:Compact each becomes
PROFILE_SCHEDULES = {"occ_profile": "OccSch", "light_profile": "LightSch", "equip_profile": "EquipSch"}


def spec_with(**changes) -> dict:
    """A copy of BASE_SPEC with the given keys replaced."""
    s = copy.deepcopy(BASE_SPEC)
    for k, v in changes.items():
        s[k] = copy.deepcopy(v)
    return s


def _fmt(v):
    """One IDF field value: floats to 6 significant digits, anything else as text."""
    if isinstance(v, float):
        return f"{v:.6g}" if abs(v) >= 1e-4 or v == 0 else f"{v:.6e}"
    return str(v)


def obj(name: str, *fields) -> str:
    """One IDF object: its type, then its fields in data-dictionary order."""
    vals = [_fmt(f) for f in fields]
    return name + ",\n    " + ",\n    ".join(vals) + ";\n"


def hourly_schedule(name: str, fractions: list[float]) -> str:
    """Schedule:Compact with the same 24 hourly fractions every day (hours ending 01:00 to 24:00)."""
    if len(fractions) != 24:
        raise ValueError("an hourly profile needs 24 values")
    fields: list[str | float] = ["Fraction", "Through: 12/31", "For: AllDays"]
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


# --------------------------------------------------------------------------- massing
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


def _flat(verts: list[tuple]) -> list[float]:
    """Vertex coordinates in one list (x, y, z of each vertex in turn), rounded to 0.1 mm."""
    return [round(c, 4) for v in verts for c in v]


# --------------------------------------------------------------------------- builder
@dataclass(frozen=True)
class _Zone:
    """One thermal zone: block `block` of the plan on level `level` (0 = ground floor), from z0 to z1 (m)."""

    name: str
    block: int
    level: int
    rect: geo.Rect
    z0: float
    z1: float


def build(spec: dict) -> tuple[str, dict]:
    """Return (idf_text, meta). meta lists the zones, surfaces and windows with element tags for parsing."""
    _check_options(spec)
    levels = massing_levels(spec)
    meta = dict(surfaces=[], windows=[], zones=[], rects=[r.__dict__ for r in levels[0].values()])
    parts = [
        *_site_and_run_control(spec),
        *_schedules(spec),
        *_constructions(spec),
        *_zones(spec, levels, meta),
        # Name, Heating Setpoint Temperature Schedule Name, Cooling Setpoint Temperature Schedule Name
        obj("ThermostatSetpoint:DualSetpoint", "DualSP", "HeatSP", "CoolSP"),
        outputs(),
    ]
    meta.update(_summary(spec, levels))
    return "".join(parts), meta


def _check_options(s: dict) -> None:
    """Refuse a spec the builder cannot write: it needs the station's .ddy design day and writes lean outputs."""
    if s["design_day"] != "ddy":
        raise ValueError(f"unknown design_day {s['design_day']!r}: the model is sized on the station's .ddy day")
    if not s.get("ddy_object"):
        raise ValueError("design_day='ddy' needs the design-day object from the station's .ddy file")
    if s["outputs"] != "lean":
        raise ValueError(f"unknown outputs level {s['outputs']!r}: runner.parse_sql reads the 'lean' outputs")


def _site_and_run_control(s: dict) -> list[str]:
    """Version, simulation and building settings, the site, its cooling design day and the year to run."""
    return [
        "Version,26.2;\n",
        obj(
            "SimulationControl",
            "No",  # Do Zone Sizing Calculation
            "No",  # Do System Sizing Calculation
            "No",  # Do Plant Sizing Calculation
            "Yes",  # Run Simulation for Sizing Periods (the design day: the peak load)
            "Yes" if s["annual"] else "No",  # Run Simulation for Weather File Run Periods (the year)
            "No",  # Do HVAC Sizing Simulation for Sizing Periods
            1,  # Maximum Number of HVAC Sizing Simulation Passes
        ),
        obj(
            "Building",
            "Villa",  # Name
            float(s["north_axis"]),  # North Axis (deg)
            "Suburbs",  # Terrain
            0.04,  # Loads Convergence Tolerance Value (W)
            0.4,  # Temperature Convergence Tolerance Value (deltaC)
            s["solar_distribution"],  # Solar Distribution
            25,  # Maximum Number of Warmup Days
            6,  # Minimum Number of Warmup Days
        ),
        f"Timestep,{s['timestep']};\n",  # Number of Timesteps per Hour
        obj("SurfaceConvectionAlgorithm:Inside", "TARP"),  # Algorithm
        obj("SurfaceConvectionAlgorithm:Outside", "DOE-2"),  # Algorithm
        obj("HeatBalanceAlgorithm", "ConductionTransferFunction"),  # Algorithm
        obj("Site:Location", *s.get("site", DEFAULT_SITE)),  # the villa's weather station
        s["ddy_object"],  # SizingPeriod:DesignDay, copied from the station's .ddy file
        obj(
            "RunPeriod",
            "Annual",  # Name
            1,  # Begin Month
            1,  # Begin Day of Month
            "",  # Begin Year
            12,  # End Month
            31,  # End Day of Month
            "",  # End Year
            "",  # Day of Week for Start Day
            "Yes",  # Use Weather File Holidays and Special Days
            "Yes",  # Use Weather File Daylight Saving Period
            "No",  # Apply Weekend Holiday Rule
            "Yes",  # Use Weather File Rain Indicators
            "Yes",  # Use Weather File Snow Indicators
        ),
    ]


def _schedules(s: dict) -> list[str]:
    """Schedule types, the constant schedules (set points, thermostat type, activity) and the hourly use profiles."""
    out = [
        # ScheduleTypeLimits: Name, Lower Limit Value, Upper Limit Value, Numeric Type
        obj("ScheduleTypeLimits", "Fraction", 0, 1, "Continuous"),
        obj("ScheduleTypeLimits", "Temperature", -60, 200, "Continuous"),
        obj("ScheduleTypeLimits", "AnyNumber"),
        obj("ScheduleTypeLimits", "Control", 0, 4, "Discrete"),
        obj("ScheduleTypeLimits", "Humidity", 0, 100, "Continuous"),
        # Schedule:Constant: Name, Schedule Type Limits Name, Hourly Value
        obj("Schedule:Constant", "AlwaysOn", "Fraction", 1.0),
        obj("Schedule:Constant", "CoolSP", "Temperature", float(s["cool_sp"])),  # cooling set point (C)
        obj("Schedule:Constant", "HeatSP", "Temperature", float(s["heat_sp"])),  # heating set point (C)
        obj("Schedule:Constant", "DualSPType", "Control", 4),  # thermostat control type 4: dual set point
        obj("Schedule:Constant", "Activity", "AnyNumber", float(s["activity_w"])),  # heat from each person (W)
        obj("Schedule:Constant", "DehumRH", "Humidity", float(s["dehum_rh"])),  # dehumidify above this RH (%)
        obj("Schedule:Constant", "HumRH", "Humidity", 0.0),  # humidify below this RH (%): never
    ]
    # hourly use profiles (people, lighting, appliances); without them the gains are constant all day
    out += [hourly_schedule(name, s[key]) for key, name in PROFILE_SCHEDULES.items() if s.get(key)]
    return out


def _use_schedule(s: dict, profile: str) -> str:
    """The schedule a gain follows: its hourly profile when the spec has one, else on all day."""
    return PROFILE_SCHEDULES[profile] if s.get(profile) else "AlwaysOn"


def _constructions(s: dict) -> list[str]:
    """Materials, the glazing, every construction and the Kiva slab foundation under the ground floor."""
    wall = env.wall_layers(s["wall_u"], s["wall_abs"])
    roof = env.roof_layers(s["roof_u"], s["roof_abs"])
    gfl = env.ground_floor_layers()
    ifl = env.interior_floor_layers()
    part = env.partition_layers()
    mats: dict[str, env.Mat] = {}
    for m in wall + roof + gfl + ifl + part:
        mats.setdefault(m.name, m)  # a layer used in several constructions is written once
    g = s["glazing"]
    # a named product from envelope.GLAZING, or explicit {"u", "shgc", "vt"} from the design schema
    u, shgc, vt = (g["u"], g["shgc"], g["vt"]) if isinstance(g, dict) else env.GLAZING[g]
    return [
        *(env.idf_material(m) + "\n" for m in mats.values()),
        # Name, U-Factor (W/m2-K), Solar Heat Gain Coefficient, Visible Transmittance
        obj("WindowMaterial:SimpleGlazingSystem", "Glass", u, shgc, vt),
        # Construction: Name, then its layers from the outside in
        obj("Construction", "ExtWall", *[m.name for m in wall]),
        obj("Construction", "Roof", *[m.name for m in roof]),
        obj("Construction", "GroundFloor", *[m.name for m in gfl]),
        obj("Construction", "IntFloor", *[m.name for m in ifl]),
        obj("Construction", "IntCeiling", *[m.name for m in reversed(ifl)]),  # the same slab, seen from below
        obj("Construction", "Partition", *[m.name for m in part]),
        obj("Construction", "Window", "Glass"),
        obj("Foundation:Kiva", "SlabFoundation", 24.0),  # Name, Initial Indoor Air Temperature (C)
    ]


def _zones(s: dict, levels: list[dict[int, geo.Rect]], meta: dict) -> list[str]:
    """The geometry rules, then every zone of every level, bottom to top."""
    fh = s["floor_h"]
    out = [
        obj(
            "GlobalGeometryRules",
            "UpperLeftCorner",  # Starting Vertex Position
            "Counterclockwise",  # Vertex Entry Direction
            "Relative",  # Coordinate System
            "Relative",  # Daylighting Reference Point Coordinate System
            "Relative",  # Rectangular Surface Coordinate System
        )
    ]
    for fl, level in enumerate(levels):
        order = sorted(level)
        eds = geo.edges([level[i] for i in order])
        above = levels[fl + 1] if fl + 1 < len(levels) else {}
        for pos, ri in enumerate(order):
            z = _Zone(f"Z{ri}F{fl}", ri, fl, level[ri], fl * fh, (fl + 1) * fh)
            out += _zone(z, [e for e in eds if e["rect"] == pos], above.get(ri), s, meta)
    return out


def _zone(z: _Zone, edges: list[dict], up: geo.Rect | None, s: dict, meta: dict) -> list[str]:
    """One zone: its surfaces with windows and shading, partition mass, internal gains and ideal-loads air system.

    `edges` are the zone's wall segments (geometry.edges) and `up` the block of the level above, if any.
    """
    meta["zones"].append(dict(name=z.name, rect=z.block, floor=z.level, area=z.rect.area))
    out = [
        obj(
            "Zone",
            z.name,  # Name
            0,  # Direction of Relative North (deg)
            0,  # X Origin (m)
            0,  # Y Origin (m)
            0,  # Z Origin (m)
            1,  # Type
            1,  # Multiplier
            "autocalculate",  # Ceiling Height
            "autocalculate",  # Volume
            "autocalculate",  # Floor Area
            "",  # Zone Inside Convection Algorithm
            "",  # Zone Outside Convection Algorithm
            "Yes",  # Part of Total Floor Area
        )
    ]
    out += _walls(z, edges, s, meta)
    out += _floor(z, edges, meta)
    out += _ceiling_and_roofs(z, up, s, meta)
    if s["internal_mass_ratio"] > 0:
        # Name, Construction Name, Zone or ZoneList Name, Space or SpaceList Name, Surface Area (m2)
        out.append(
            obj("InternalMass", f"{z.name}_Mass", "Partition", z.name, "", s["internal_mass_ratio"] * z.rect.area)
        )
    out += _internal_gains(z.name, s)
    out += _ideal_loads(z.name)
    return out


def _walls(z: _Zone, edges: list[dict], s: dict, meta: dict) -> list[str]:
    """The zone's walls: outside walls with their windows and overhangs, and adiabatic partitions."""
    fh = s["floor_h"]
    out = []
    for k, e in enumerate(edges):
        (x1, y1), (x2, y2) = e["p1"], e["p2"]
        name = f"{z.name}_W{k}{e['side']}"
        verts = [(x1, y1, z.z1), (x1, y1, z.z0), (x2, y2, z.z0), (x2, y2, z.z1)]
        if not e["exterior"]:
            out.append(_surface(name, "Wall", "Partition", z.name, "Adiabatic", "", "NoSun", "NoWind", verts))
            meta["surfaces"].append(
                dict(name=name, zone=z.name, element="partition", side=e["side"], orient="", area=e["length"] * fh)
            )
            continue
        out.append(_surface(name, "Wall", "ExtWall", z.name, "Outdoors", "", "SunExposed", "WindExposed", verts))
        orient = geo.true_orientation(geo.SIDE_AZ[e["side"]], float(s["north_axis"]))
        meta["surfaces"].append(
            dict(name=name, zone=z.name, element="wall", side=e["side"], orient=orient, area=e["length"] * fh)
        )
        out += _window_and_overhang(name, e, z, orient, s, meta)
    return out


def _window_and_overhang(wall: str, e: dict, z: _Zone, orient: str, s: dict, meta: dict) -> list[str]:
    """The window of an outside wall, sized to its side's glass share, and the window's overhang if any."""
    share, length, fh = s["wwr"][e["side"]], e["length"], s["floor_h"]
    if share <= 0 or length <= geo.MIN_WINDOW_WALL_M:
        return []
    name = wall + "_Win"
    width = WINDOW_WIDTH_SHARE * length
    height = share * fh / WINDOW_WIDTH_SHARE  # window area / wall area = share
    head = min(WINDOW_HEAD_M, fh - WINDOW_HEAD_BELOW_CEILING_M)
    sill = head - height
    if sill < MIN_SILL_M:  # a tall window keeps the lowest sill and rises higher
        sill = MIN_SILL_M
        head = sill + height
    (x1, y1), (x2, y2) = e["p1"], e["p2"]
    a = WINDOW_END_MARGIN * length
    ux, uy = (x2 - x1) / length, (y2 - y1) / length  # unit vector along the wall
    lx, ly = x1 + ux * a, y1 + uy * a
    rx, ry = lx + ux * width, ly + uy * width
    verts = [(lx, ly, z.z0 + head), (lx, ly, z.z0 + sill), (rx, ry, z.z0 + sill), (rx, ry, z.z0 + head)]
    meta["windows"].append(
        dict(name=name, zone=z.name, side=e["side"], orient=orient, area=width * height, height=height)
    )
    out = [_fenestration(name, wall, verts)]
    if s["overhang_frac"] > 0:
        out.append(
            obj(
                "Shading:Overhang:Projection",
                name + "_OH",  # Name
                name,  # Window or Door Name
                OVERHANG_ABOVE_WINDOW_M,  # Height above Window or Door (m)
                90.0,  # Tilt Angle from Window/Door (deg): horizontal
                0.0,  # Left extension from Window/Door Width (m)
                0.0,  # Right extension from Window/Door Width (m)
                float(s["overhang_frac"]),  # Depth as Fraction of Window/Door Height
            )
        )
    return out


def _floor(z: _Zone, edges: list[dict], meta: dict) -> list[str]:
    """The zone's floor: a Kiva slab and its exposed perimeter on the ground, else the ceiling of the zone below."""
    name = f"{z.name}_Floor"
    verts = _floor_verts(z.rect, z.z0)
    if z.level > 0:
        meta["surfaces"].append(dict(name=name, zone=z.name, element="interzone", side="", orient="", area=z.rect.area))
        below = f"Z{z.block}F{z.level - 1}_CeilC"
        return [_surface(name, "Floor", "IntFloor", z.name, "Surface", below, "NoSun", "NoWind", verts)]
    meta["surfaces"].append(dict(name=name, zone=z.name, element="ground_floor", side="", orient="", area=z.rect.area))
    perimeter = sum(e["length"] for e in edges if e["exterior"])
    return [
        _surface(name, "Floor", "GroundFloor", z.name, "Foundation", "SlabFoundation", "NoSun", "NoWind", verts),
        obj(
            "SurfaceProperty:ExposedFoundationPerimeter",
            name,  # Surface Name
            "TotalExposedPerimeter",  # Exposed Perimeter Calculation Method
            max(perimeter, MIN_EXPOSED_PERIMETER_M),  # Total Exposed Perimeter (m)
        ),
    ]


def _ceiling_and_roofs(z: _Zone, up: geo.Rect | None, s: dict, meta: dict) -> list[str]:
    """The zone's top: an inner ceiling under the zone above, the rest roof (each roof part with its canopy, if any)."""
    if up is None:
        covered, exposed = None, [z.rect]
    elif _same(up, z.rect):
        covered, exposed = z.rect, []
    else:
        covered, exposed = up, geo.rect_minus(z.rect, up)
    out = []
    if covered is not None:
        name = f"{z.name}_CeilC"
        above = f"Z{z.block}F{z.level + 1}_Floor"
        verts = _ceiling_verts(covered, z.z1)
        out.append(_surface(name, "Ceiling", "IntCeiling", z.name, "Surface", above, "NoSun", "NoWind", verts))
        meta["surfaces"].append(
            dict(name=name, zone=z.name, element="interzone", side="", orient="", area=covered.area)
        )
    roof_shade = float(s.get("roof_shade", 0.0))
    for k, part in enumerate(exposed):
        name = f"{z.name}_Roof{k}"
        verts = _ceiling_verts(part, z.z1)
        out.append(_surface(name, "Roof", "Roof", z.name, "Outdoors", "", "SunExposed", "WindExposed", verts))
        meta["surfaces"].append(dict(name=name, zone=z.name, element="roof", side="", orient="", area=part.area))
        if roof_shade > 0:
            out.append(_roof_shade(name + "_Shade", part, z.z1 + ROOF_SHADE_HEIGHT_M, roof_shade))
    return out


def _roof_shade(name: str, part: geo.Rect, z: float, cover: float) -> str:
    """A horizontal canopy above a roof, centred, covering the fraction `cover` of its area."""
    f = cover**0.5
    cx, cy = (part.x0 + part.x1) / 2.0, (part.y0 + part.y1) / 2.0
    hx, hy = f * (part.x1 - part.x0) / 2.0, f * (part.y1 - part.y0) / 2.0
    verts = [(cx - hx, cy + hy, z), (cx - hx, cy - hy, z), (cx + hx, cy - hy, z), (cx + hx, cy + hy, z)]
    # Name, Transmittance Schedule Name (opaque), Number of Vertices, then x, y, z of each vertex
    return obj("Shading:Building:Detailed", name, "", 4, *_flat(verts))


def _surface(name, stype, cons, zone, obc, obc_obj, sun, wind, verts):
    """A BuildingSurface:Detailed with its vertices."""
    return obj(
        "BuildingSurface:Detailed",
        name,  # Name
        stype,  # Surface Type
        cons,  # Construction Name
        zone,  # Zone Name
        "",  # Space Name
        obc,  # Outside Boundary Condition
        obc_obj,  # Outside Boundary Condition Object
        sun,  # Sun Exposure
        wind,  # Wind Exposure
        "autocalculate",  # View Factor to Ground
        len(verts),  # Number of Vertices
        *_flat(verts),  # x, y, z of each vertex (m)
    )


def _fenestration(name: str, wall: str, verts: list[tuple]) -> str:
    """A FenestrationSurface:Detailed window in the given wall."""
    return obj(
        "FenestrationSurface:Detailed",
        name,  # Name
        "Window",  # Surface Type
        "Window",  # Construction Name
        wall,  # Building Surface Name
        "",  # Outside Boundary Condition Object
        "autocalculate",  # View Factor to Ground
        "",  # Frame and Divider Name
        1,  # Multiplier
        len(verts),  # Number of Vertices
        *_flat(verts),  # x, y, z of each vertex (m)
    )


def _internal_gains(zn: str, s: dict) -> list[str]:
    """People, lights and appliances (each on its use schedule) and the air leaking in, for one zone."""
    return [
        obj(
            "People",
            f"{zn}_People",  # Name
            zn,  # Zone or ZoneList or Space or SpaceList Name
            _use_schedule(s, "occ_profile"),  # Number of People Schedule Name
            "People/Area",  # Number of People Calculation Method
            "",  # Number of People
            s["people_per_m2"],  # People per Floor Area
            "",  # Floor Area per Person
            0.3,  # Fraction Radiant
            "autocalculate",  # Sensible Heat Fraction
            "Activity",  # Activity Level Schedule Name
        ),
        obj(
            "Lights",
            f"{zn}_Lights",  # Name
            zn,  # Zone or ZoneList or Space or SpaceList Name
            _use_schedule(s, "light_profile"),  # Schedule Name
            "Watts/Area",  # Design Level Calculation Method
            "",  # Lighting Level
            s["lights_w_m2"],  # Watts per Floor Area
            "",  # Watts per Person
            0.0,  # Return Air Fraction
            0.42,  # Fraction Radiant
            0.18,  # Fraction Visible
            1.0,  # Fraction Replaceable
            "Lighting",  # End-Use Subcategory
        ),
        obj(
            "ElectricEquipment",
            f"{zn}_Equip",  # Name
            zn,  # Zone or ZoneList or Space or SpaceList Name
            _use_schedule(s, "equip_profile"),  # Schedule Name
            "Watts/Area",  # Design Level Calculation Method
            "",  # Design Level
            s["equip_w_m2"],  # Watts per Floor Area
            "",  # Watts per Person
            0.0,  # Fraction Latent
            0.3,  # Fraction Radiant
            0.0,  # Fraction Lost
            "Equipment",  # End-Use Subcategory
        ),
        obj(
            "ZoneInfiltration:DesignFlowRate",
            f"{zn}_Inf",  # Name
            zn,  # Zone or ZoneList or Space or SpaceList Name
            "AlwaysOn",  # Schedule Name
            "AirChanges/Hour",  # Design Flow Rate Calculation Method
            "",  # Design Flow Rate
            "",  # Flow Rate per Floor Area
            "",  # Flow Rate per Exterior Surface Area
            float(s["infiltration_ach"]),  # Air Changes per Hour
            1.0,  # Constant Term Coefficient (a steady rate: no temperature or wind terms)
            0.0,  # Temperature Term Coefficient
            0.0,  # Velocity Term Coefficient
            0.0,  # Velocity Squared Term Coefficient
        ),
    ]


def _ideal_loads(zn: str) -> list[str]:
    """Thermostat, humidistat, sizing and the ideal air system that removes exactly the zone's heat and moisture."""
    return [
        # Name, Zone or ZoneList Name, Control Type Schedule Name, Control 1 Object Type, Control 1 Name
        obj("ZoneControl:Thermostat", f"{zn}_Tstat", zn, "DualSPType", "ThermostatSetpoint:DualSetpoint", "DualSP"),
        # Name, Zone Name, Humidifying Setpoint Schedule Name, Dehumidifying Setpoint Schedule Name
        obj("ZoneControl:Humidistat", f"{zn}_Hstat", zn, "HumRH", "DehumRH"),
        obj(
            "Sizing:Zone",
            zn,  # Zone or ZoneList Name
            "SupplyAirTemperature",  # Zone Cooling Design Supply Air Temperature Input Method
            COOLING_SUPPLY_AIR_C,  # Zone Cooling Design Supply Air Temperature (C)
            "",  # Zone Cooling Design Supply Air Temperature Difference
            "SupplyAirTemperature",  # Zone Heating Design Supply Air Temperature Input Method
            HEATING_SUPPLY_AIR_C,  # Zone Heating Design Supply Air Temperature (C)
            "",  # Zone Heating Design Supply Air Temperature Difference
            0.0085,  # Zone Cooling Design Supply Air Humidity Ratio (kg water / kg dry air)
            0.008,  # Zone Heating Design Supply Air Humidity Ratio (kg water / kg dry air)
            "",  # Design Specification Outdoor Air Object Name
            1.0,  # Zone Heating Sizing Factor
            1.0,  # Zone Cooling Sizing Factor
            "DesignDay",  # Cooling Design Air Flow Method
        ),
        # Zone Name, Zone Conditioning Equipment List Name, Zone Air Inlet Node, Zone Air Exhaust Node,
        # Zone Air Node Name, Zone Return Air Node
        obj("ZoneHVAC:EquipmentConnections", zn, f"{zn}_Eq", f"{zn}_Supply", "", f"{zn}_Air", f"{zn}_Return"),
        obj(
            "ZoneHVAC:EquipmentList",
            f"{zn}_Eq",  # Name
            "SequentialLoad",  # Load Distribution Scheme
            "ZoneHVAC:IdealLoadsAirSystem",  # Zone Equipment 1 Object Type
            f"{zn}_Ideal",  # Zone Equipment 1 Name
            1,  # Zone Equipment 1 Cooling Sequence
            1,  # Zone Equipment 1 Heating or No-Load Sequence
            "",  # Zone Equipment 1 Sequential Cooling Fraction Schedule Name
            "",  # Zone Equipment 1 Sequential Heating Fraction Schedule Name
        ),
        obj(
            "ZoneHVAC:IdealLoadsAirSystem",
            f"{zn}_Ideal",  # Name
            "",  # Availability Schedule Name (always available)
            f"{zn}_Supply",  # Zone Supply Air Node Name
            "",  # Zone Exhaust Air Node Name
            "",  # System Inlet Air Node Name
            HEATING_SUPPLY_AIR_C,  # Maximum Heating Supply Air Temperature (C)
            COOLING_SUPPLY_AIR_C,  # Minimum Cooling Supply Air Temperature (C)
            0.0156,  # Maximum Heating Supply Air Humidity Ratio (kg water / kg dry air)
            0.0077,  # Minimum Cooling Supply Air Humidity Ratio (kg water / kg dry air)
            "NoLimit",  # Heating Limit
            "",  # Maximum Heating Air Flow Rate
            "",  # Maximum Sensible Heating Capacity
            "NoLimit",  # Cooling Limit
            "",  # Maximum Cooling Air Flow Rate
            "",  # Maximum Total Cooling Capacity
            "",  # Heating Availability Schedule Name
            "",  # Cooling Availability Schedule Name
            "Humidistat",  # Dehumidification Control Type (meet the zone's humidistat)
            0.7,  # Cooling Sensible Heat Ratio (only used with ConstantSensibleHeatRatio control)
            "None",  # Humidification Control Type
        ),
    ]


def _summary(s: dict, levels: list[dict[int, geo.Rect]]) -> dict:
    """Floor area, the plan of every level, the yearly electricity of lights and appliances, and geometry features."""
    floor_area = sum(r.area for level in levels for r in level.values())
    # share of the day at full power, from the hourly profiles (all day without them)
    light_frac = sum(s["light_profile"]) / 24.0 if s.get("light_profile") else 1.0
    equip_frac = sum(s["equip_profile"]) / 24.0 if s.get("equip_profile") else 1.0
    return dict(
        floor_area_m2=floor_area,
        levels=[{str(i): r.__dict__ for i, r in level.items()} for level in levels],
        # W/m2 x m2 x 8,760 hours a year / 1,000 = kWh a year
        internal_elec_kwh=(s["lights_w_m2"] * light_frac + s["equip_w_m2"] * equip_frac) * floor_area * 8.76,
        features=geo.massing_features(levels, s["floor_h"], s["wwr"], float(s["north_axis"])),
    )


# --------------------------------------------------------------------------- outputs
# Output:Variable names that runner.breakdown reads, reported for the run period (the year) and the design day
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
# Hourly cooling rates, for the peak load (runner.parse_sql), and the one summary report written
TOTAL_COOLING_RATE = "Zone Ideal Loads Zone Total Cooling Rate"
SENSIBLE_COOLING_RATE = "Zone Ideal Loads Zone Sensible Cooling Rate"
SUMMARY_REPORT = "SensibleHeatGainSummary"
# OutputControl:Files fields in data-dictionary order, each "Output <name>"
OUTPUT_FILES = (
    "CSV", "MTR", "ESO", "EIO", "Tabular", "SQLite", "JSON", "AUDIT", "Space Sizing", "Zone Sizing",
    "System Sizing", "DXF", "BND", "RDD", "MDD", "MTD", "END", "SHD", "DFS", "GLHE", "DelightIn",
    "DelightELdmp", "DelightDFdmp", "EDD", "DBG", "PerfLog", "SLN", "SCI", "WRL", "Screen", "ExtShd",
    "Tarcog", "Plant Component Sizing",
)  # fmt: skip
# Only the SQLite database the runner reads and the .end status line are written (the .err file always is)
FILES_WRITTEN = ("SQLite", "END")


def outputs() -> str:
    """The SQLite output: heat-flow variables for the year and the design day, and hourly cooling for the peak."""
    out = [
        obj("Output:SQLite", "SimpleAndTabular"),  # Option Type
        obj("OutputControl:Table:Style", "HTML"),  # Column Separator
        obj("Output:Table:SummaryReports", SUMMARY_REPORT),  # Report 1 Name
        obj("OutputControl:Files", *("Yes" if f in FILES_WRITTEN else "No" for f in OUTPUT_FILES)),
    ]
    # Output:Variable: Key Value, Variable Name, Reporting Frequency
    out += [obj("Output:Variable", "*", v, "RunPeriod") for v in VARS_SURF + VARS_ZONE]
    # the peak load needs a sub-daily cooling rate
    out.append(obj("Output:Variable", "*", TOTAL_COOLING_RATE, "Hourly"))
    out.append(obj("Output:Variable", "*", SENSIBLE_COOLING_RATE, "Hourly"))
    out.append(obj("Output:Variable", "*", "Zone Mean Air Temperature", "RunPeriod"))
    out.append(obj("Output:Variable", "*", "Zone Air Relative Humidity", "RunPeriod"))
    return "".join(out)
