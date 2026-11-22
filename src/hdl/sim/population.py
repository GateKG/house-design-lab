"""A representative sample of UAE villas: where they are, how old they are, how big and what shape.

- Location: the seven climate zones in proportion to the villas there (UAE stock study by emirate;
  Abu Dhabi emirate split into its three regions by the census count of buildings).
- Age: drawn from the age mix of the zone's emirates (same study). The age sets the typical
  construction: walls, roof, glass and air-tightness of villas built in that period.
- Size and shape: drawn from 64,513 real Abu Dhabi villa outlines (Microsoft building footprints):
  footprint area, and the plan shape from the number of corners.
- Variety: each construction choice is replaced by a random option 30% of the time, and the
  choices the stock data does not describe (glass amount, facing, colours, overhangs) are random,
  so the models learn every option in every climate.
Sources and counts: `data/reference/uae_villa_population.json`, `abu_dhabi_villa_footprints.csv`.
"""

from __future__ import annotations

import json
import random
from functools import lru_cache

import pandas as pd

from .. import config
from .. import design as dz

REFERENCE = config.DATA_DIR / "reference"
RANDOM_SHARE = 0.3
TWO_STOREY_SHARE = 0.85
ABU_DHABI_ZONES = {"abu_dhabi", "al_ain", "al_dhafra"}
ENVELOPE_FIELDS = ("walls", "roof", "glass_type", "air_tightness")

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
    return json.loads((REFERENCE / "uae_villa_population.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def footprints() -> pd.DataFrame:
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
    v = zone_villas()
    total = sum(v.values())
    return {z: n / total for z, n in v.items()}


def age_shares(zone: str) -> dict[str, float]:
    pop = population()
    counts: dict[str, float] = {}
    for emirate in pop["zones"][zone]["emirates"]:
        for period, n in pop["villas_by_emirate_and_age"][emirate].items():
            counts[period] = counts.get(period, 0.0) + n
    total = sum(counts.values())
    return {p: n / total for p, n in counts.items()}


def allocate(n: int, shares: dict[str, float], minimum: int = 0) -> dict[str, int]:
    """Split n into whole numbers in proportion to `shares` (largest remainder), at least `minimum` each."""
    keys = list(shares)
    base = {k: minimum for k in keys}
    rest = n - minimum * len(keys)
    if rest < 0:
        raise ValueError("n is too small for the minimum per group")
    raw = {k: shares[k] * rest for k in keys}
    floor = {k: int(raw[k]) for k in keys}
    left = rest - sum(floor.values())
    for k in sorted(keys, key=lambda k: raw[k] - floor[k], reverse=True)[:left]:
        floor[k] += 1
    return {k: base[k] + floor[k] for k in keys}


def shape_from_outline(n_corners: int, compactness: float) -> str:
    """Plan shape from a real outline: 4 corners is a box (long if stretched), 6 an L, 8 a U, more is complex."""
    if n_corners <= 4:
        return "long_box" if compactness < 0.74 else "box"  # a 1.5:1 rectangle has compactness 0.75
    if n_corners <= 6:
        return "l"
    if n_corners <= 8:
        return "u"
    return "courtyard"  # the most complex plan family the simulator builds


def _weighted(rng: random.Random, shares: dict[str, float]) -> str:
    return rng.choices(list(shares), weights=list(shares.values()), k=1)[0]


def sample_villa(rng: random.Random, zone: str) -> tuple[dz.Design, str]:
    """One villa in a zone; returns the design and its building period."""
    props = dz.schema()["properties"]
    period = _weighted(rng, age_shares(zone))
    fps = footprints()
    while True:
        row = fps.iloc[rng.randrange(len(fps))]
        floors = 1 if period == "pre1970" else (2 if rng.random() < TWO_STOREY_SHARE else 1)
        area = round(float(row.area_m2) * floors / 10.0) * 10.0
        if 250 <= area <= (900 if floors == 2 else 600):
            break
    typical = (TYPICAL_ABU_DHABI if zone in ABU_DHABI_ZONES else {}).get(period, TYPICAL[period])
    design = {
        "location": zone,
        "floor_area_m2": area,
        "floors": floors,
        "shape": shape_from_outline(int(row.n_corners), float(row.compactness)),
        "front_faces": rng.choice(props["front_faces"]["enum"]),
        "glass_front_pct": float(rng.choice(range(10, 51, 5))),
        "glass_other_pct": float(rng.choice(range(5, 36, 5))),
    }
    for field in ENVELOPE_FIELDS:
        design[field] = typical[field] if rng.random() >= RANDOM_SHARE else rng.choice(props[field]["enum"])
    for field in ("wall_colour", "roof_colour", "shading"):
        design[field] = rng.choice(props[field]["enum"])
    return dz.validate({k: design[k] for k in props}), period


def sample(n: int, seed: int, minimum_per_zone: int = 0) -> list[tuple[dz.Design, str]]:
    """n villas spread over the zones in proportion to the villa stock (with an optional minimum each)."""
    rng = random.Random(seed)
    counts = allocate(n, zone_shares(), minimum_per_zone)
    out = []
    for zone in sorted(counts):
        out += [sample_villa(rng, zone) for _ in range(counts[zone])]
    rng.shuffle(out)
    return out
