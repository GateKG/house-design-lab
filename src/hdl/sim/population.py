"""Samples of UAE villas for simulation: a realistic one for testing and a balanced one for training.

Realistic (the test set) follows real data wherever it exists:
- location: the seven climate zones in proportion to the villas there (UAE stock study by emirate;
  Abu Dhabi emirate split by the census count of buildings per region), with a minimum per zone;
- age: drawn from the zone's villa stock by building period, which sets the typical walls, roof, glass
  and air-tightness of that period (kept 70% of the time, otherwise a random option);
- plan shape and footprint: drawn together from 64,530 real Abu Dhabi villa outlines, each classified
  as box, long box, L, T, U, H, Z or complex (simulated as a courtyard);
- floors, upper-floor size and roof rooms: no public counts exist, so a stated assumption
  (`ASSUMED_REALISTIC`); everything else (glass amounts, facing, colours, overhangs, roof shade) is random.

Balanced (the training set) keeps the real locations (with a higher minimum per zone) and the real
footprint sizes, but spreads every design and construction choice evenly, including all eight plan
shapes, 1-3 floors and roof rooms: a surrogate has to answer "what if" questions about upgrades that
are rare in today's stock, so it must see every option in every climate.
Sources and counts: `data/reference/uae_villa_population.json`, `abu_dhabi_villa_footprints.csv`.
"""

from __future__ import annotations

import json
import random
from functools import lru_cache
from typing import Any

import pandas as pd

from .. import config
from .. import design as dz

REFERENCE = config.DATA_DIR / "reference"
RANDOM_SHARE = 0.3
ABU_DHABI_ZONES = {"abu_dhabi", "al_ain", "al_dhafra"}
ENVELOPE_FIELDS = ("walls", "roof", "glass_type", "air_tightness")
DESIGN_FIELDS = ("front_faces", "wall_colour", "roof_colour", "shading", "roof_shade")
GLASS_STEPS = {
    "glass_front_pct": range(10, 51, 5),
    "glass_back_pct": range(5, 51, 5),
    "glass_left_pct": range(5, 36, 5),
    "glass_right_pct": range(5, 36, 5),
}
# No public counts of floors or roof rooms for UAE villas: assumed shares for the realistic sample
ASSUMED_REALISTIC: dict[str, dict[Any, float]] = {
    "floors": {1: 0.15, 2: 0.60, 3: 0.25},
    "upper_floor_pct": {100: 0.50, 80: 0.35, 60: 0.15},
    "roof_room": {"none": 0.65, "yes": 0.35},
}

# Typical construction of villas by building period (UAE archetypes of Akin et al. 2023, mapped to
# the nearest option in the design schema)
TYPICAL = {
    "pre1970": {"walls": "none", "roof": "none", "glass_type": "single_clear", "air_tightness": "leaky"},
    "1970_1990": {"walls": "none", "roof": "none", "glass_type": "single_tinted", "air_tightness": "leaky"},
    "1990_2000": {"walls": "none", "roof": "none", "glass_type": "single_tinted", "air_tightness": "typical"},
    "2000_2014": {"walls": "none", "roof": "none", "glass_type": "estidama_double", "air_tightness": "typical"},
    "2014_2020": {"walls": "safat", "roof": "safat", "glass_type": "safat_silver", "air_tightness": "tight"},
    "2020_2022": {"walls": "safat", "roof": "safat", "glass_type": "safat_silver", "air_tightness": "tight"},
}
TYPICAL_ABU_DHABI = {  # Abu Dhabi's Estidama rules from 2014
    "2014_2020": {"walls": "estidama", "roof": "estidama", "glass_type": "estidama_double", "air_tightness": "tight"},
    "2020_2022": {"walls": "estidama", "roof": "estidama", "glass_type": "lowe_solar", "air_tightness": "tight"},
}


@lru_cache(maxsize=1)
def population() -> dict:
    """The UAE villa stock reference (`data/reference/uae_villa_population.json`), read once."""
    return json.loads((REFERENCE / "uae_villa_population.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def footprints() -> pd.DataFrame:
    """The real Abu Dhabi villa footprints (area and plan shape of each), read once."""
    return pd.read_csv(REFERENCE / "abu_dhabi_villa_footprints.csv")


def zone_villas() -> dict[str, float]:
    """Estimated number of villas in each climate zone."""
    pop = population()
    by_emirate = {e: float(sum(v.values())) for e, v in pop["villas_by_emirate_and_age"].items()}
    regions = pop["abu_dhabi_buildings_by_region_2023"]
    out = {}
    for zone, z in pop["zones"].items():
        if "abu_dhabi_region" in z:
            out[zone] = by_emirate["abu_dhabi"] * regions[z["abu_dhabi_region"]] / sum(regions.values())
        else:
            out[zone] = sum(by_emirate[e] for e in z["emirates"])
    return out


def zone_shares() -> dict[str, float]:
    """Each climate zone's share of the UAE's villas."""
    v = zone_villas()
    total = sum(v.values())
    return {z: n / total for z, n in v.items()}


def age_shares(zone: str) -> dict[str, float]:
    """Share of a zone's villas built in each building period."""
    pop = population()
    counts: dict[str, float] = {}
    for emirate in pop["zones"][zone]["emirates"]:
        for period, n in pop["villas_by_emirate_and_age"][emirate].items():
            counts[period] = counts.get(period, 0.0) + n
    total = sum(counts.values())
    return {p: n / total for p, n in counts.items()}


def plan_shares() -> dict[str, float]:
    """Share of each plan shape among the real Abu Dhabi villa footprints."""
    return {str(k): float(v) for k, v in footprints()["plan"].value_counts(normalize=True).items()}


def allocate(n: int, shares: dict, minimum: int = 0) -> dict:
    """Split n into whole numbers in proportion to `shares` (largest remainder), at least `minimum` each."""
    keys = list(shares)
    rest = n - minimum * len(keys)
    if rest < 0:
        raise ValueError("n is too small for the minimum per group")
    raw = {k: shares[k] * rest for k in keys}
    floor = {k: int(raw[k]) for k in keys}
    left = rest - sum(floor.values())
    for k in sorted(keys, key=lambda k: raw[k] - floor[k], reverse=True)[:left]:
        floor[k] += 1
    return {k: minimum + floor[k] for k in keys}


def _weighted(rng: random.Random, shares: dict):
    return rng.choices(list(shares), weights=list(shares.values()), k=1)[0]


def _balanced(rng: random.Random, options: list, n: int) -> list:
    """n values spread as evenly as possible over the options, in random order."""
    values = [options[i % len(options)] for i in range(n)]
    rng.shuffle(values)
    return values


def _area_fits(design: dict) -> bool:
    upper = 1200 if design["floors"] > 1 else 700
    return 250 <= design["floor_area_m2"] <= upper


def _size_villa(rng: random.Random, design: dict, plan: str | None = None) -> dict:
    """Pick a real footprint (of the given plan if any) and set the floor area it implies."""
    fps = footprints()
    pool = fps[fps["plan"] == plan] if plan is not None else fps
    rr = dz.option_values("roof_room", design["roof_room"])["area_fraction"]  # roof room per m2 of ground
    share = design["upper_floor_pct"] / 100.0
    for _ in range(200):
        footprint = float(pool["area_m2"].iloc[rng.randrange(len(pool))])
        area = round(footprint * (1.0 + share * (design["floors"] - 1) + rr) / 10.0) * 10.0
        candidate = design | {"floor_area_m2": area}
        if _area_fits(candidate):
            return candidate
    raise RuntimeError("no footprint gives a valid floor area for this villa")


def realistic_villa(rng: random.Random, zone: str) -> tuple[dz.Design, str]:
    """One villa like today's stock in a zone; returns the design and its building period."""
    props = dz.schema()["properties"]
    period = _weighted(rng, age_shares(zone))
    row = footprints().iloc[rng.randrange(len(footprints()))]
    floors = 1 if period == "pre1970" else _weighted(rng, ASSUMED_REALISTIC["floors"])
    design = {
        "location": zone,
        "floors": floors,
        "upper_floor_pct": 100 if floors == 1 else _weighted(rng, ASSUMED_REALISTIC["upper_floor_pct"]),
        "roof_room": _weighted(rng, ASSUMED_REALISTIC["roof_room"]),
        "shape": row["plan"],
    }
    design = _size_villa(rng, design, plan=row["plan"])
    for field, steps in GLASS_STEPS.items():
        design[field] = float(rng.choice(steps))
    typical = (TYPICAL_ABU_DHABI if zone in ABU_DHABI_ZONES else {}).get(period, TYPICAL[period])
    for field in ENVELOPE_FIELDS:
        design[field] = typical[field] if rng.random() >= RANDOM_SHARE else rng.choice(props[field]["enum"])
    for field in DESIGN_FIELDS:
        design[field] = rng.choice(props[field]["enum"])
    return dz.validate({k: design[k] for k in props}), period


def balanced_villas(rng: random.Random, zone: str, n: int) -> list[tuple[dz.Design, str]]:
    """n villas in a zone with every design and construction option spread evenly."""
    props = dz.schema()["properties"]
    cols = {f: _balanced(rng, props[f]["enum"], n) for f in ("shape", "floors", "roof_room", *ENVELOPE_FIELDS)}
    cols |= {f: _balanced(rng, props[f]["enum"], n) for f in DESIGN_FIELDS}
    cols |= {f: _balanced(rng, list(steps), n) for f, steps in GLASS_STEPS.items()}
    upper = _balanced(rng, props["upper_floor_pct"]["enum"], n)
    out = []
    for i in range(n):
        design = {f: cols[f][i] for f in cols} | {"location": zone}
        design["upper_floor_pct"] = 100 if design["floors"] == 1 else upper[i]
        for f in GLASS_STEPS:
            design[f] = float(design[f])
        design = _size_villa(rng, design)
        out.append((dz.validate({k: design[k] for k in props}), "balanced"))
    return out


def sample(n: int, seed: int, minimum_per_zone: int = 0, mode: str = "realistic") -> list[tuple[dz.Design, str]]:
    """n villas over the zones in proportion to the villa stock (with a minimum each), shuffled."""
    rng = random.Random(seed)
    counts = allocate(n, zone_shares(), minimum_per_zone)
    out: list[tuple[dz.Design, str]] = []
    for zone in sorted(counts):
        if mode == "realistic":
            out += [realistic_villa(rng, zone) for _ in range(counts[zone])]
        elif mode == "balanced":
            out += balanced_villas(rng, zone, counts[zone])
        else:
            raise ValueError(f"unknown mode {mode!r}")
    rng.shuffle(out)
    return out
