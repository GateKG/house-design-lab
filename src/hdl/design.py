"""The villa design: one JSON schema shared by the simulator, the models, the API and the website.

A design is a plain dict that validates against `schema/design.schema.json`. The single changes
an owner can make live in `schema/changes.json`; `variants()` applies every change that fits a
design. The website implements the same rules in TypeScript, and a contract test checks that
both give the same variants.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from typing import Any

import jsonschema

from .config import SCHEMA_DIR

Design = dict[str, Any]

ORIENTATIONS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
FRONT_AZIMUTH = {o: 45.0 * i for i, o in enumerate(ORIENTATIONS)}


@lru_cache(maxsize=1)
def schema() -> dict:
    """The design schema (`schema/design.schema.json`), read once."""
    return json.loads((SCHEMA_DIR / "design.schema.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def change_catalog() -> tuple[dict, ...]:
    """The single changes an owner can make (`schema/changes.json`), in catalogue order, read once."""
    data = json.loads((SCHEMA_DIR / "changes.json").read_text(encoding="utf-8"))
    return tuple(data["changes"])


def defaults() -> Design:
    """The default design (an older villa, so there is plenty to improve)."""
    return {name: prop["default"] for name, prop in schema()["properties"].items()}


def is_valid(design: Design) -> bool:
    """True if the design fits the schema."""
    return jsonschema.Draft202012Validator(schema()).is_valid(design)


def validate(design: Design) -> Design:
    """Raise `jsonschema.ValidationError` if the design breaks the schema; return it unchanged otherwise."""
    jsonschema.Draft202012Validator(schema()).validate(design)
    return design


def option_values(field: str, option: str) -> dict:
    """What the schema stores for one option of a field (its `x-values`), such as a glass type's U and SHGC."""
    return schema()["properties"][field]["x-values"][option]


def physical(design: Design) -> dict[str, float]:
    """Resolve the categorical choices into the physical quantities the simulator and models use."""
    glass = option_values("glass_type", design["glass_type"])
    return {
        "glass_u": glass["u"],
        "glass_shgc": glass["shgc"],
        "glass_vt": glass["vt"],
        "wall_u": option_values("walls", design["walls"])["u"],
        "roof_u": option_values("roof", design["roof"])["u"],
        "wall_absorptance": option_values("wall_colour", design["wall_colour"])["solar_absorptance"],
        "roof_absorptance": option_values("roof_colour", design["roof_colour"])["solar_absorptance"],
        "overhang_fraction": option_values("shading", design["shading"])["overhang_fraction"],
        "ach": option_values("air_tightness", design["air_tightness"])["ach"],
    }


def rotate(front: str, degrees: int) -> str:
    """Turn the house clockwise by a multiple of 45 degrees."""
    if degrees % 45:
        raise ValueError("rotation must be a multiple of 45 degrees")
    return ORIENTATIONS[(ORIENTATIONS.index(front) + degrees // 45) % len(ORIENTATIONS)]


def _condition_holds(value: Any, test: dict) -> bool:
    for op, arg in test.items():
        if op == "in" and value not in arg:
            return False
        if op == "not_in" and value in arg:
            return False
        if op == "gte" and not value >= arg:
            return False
        if op == "lte" and not value <= arg:
            return False
        if op not in {"in", "not_in", "gte", "lte"}:
            raise ValueError(f"unknown condition {op!r}")
    return True


def is_applicable(design: Design, change: dict) -> bool:
    """True if the design meets every condition in the change's `when` (a change with none always applies)."""
    return all(_condition_holds(design[field], test) for field, test in change.get("when", {}).items())


def apply_change(design: Design, change: dict) -> Design:
    """Return a new design with the change applied (the input is not modified)."""
    new = copy.deepcopy(design)
    op = change["op"]
    for field, value in op.get("set", {}).items():
        new[field] = value
    for field, delta in op.get("add", {}).items():
        new[field] = new[field] + delta
    if "rotate" in op:
        new["front_faces"] = rotate(new["front_faces"], int(op["rotate"]))
    return new


def variants(design: Design) -> list[tuple[dict, Design]]:
    """Every single change that fits this design, with the changed design. Order follows the catalogue."""
    out = []
    for change in change_catalog():
        if not is_applicable(design, change):
            continue
        new = apply_change(design, change)
        if new != design and is_valid(new):
            out.append((change, new))
    return out


# ---- the owner's names for a T, U or H --------------------------------------------------------------------------
# The simulator's front is the plan's west side. For a T, U or H the owner's front is the plan's north side (the T's
# long bar, the U's open side, the top of the H; `front: "N"` in the schema's x-geometry): the same simulated villa,
# turned a quarter turn, with its four glass sides named from the owner's front. The schema's ranges are the
# simulator's, so the API checks and prices a design in the simulator's names. The website does the same (toSim in
# web/src/domain/design.ts). The simulator, the training data and the test set use the simulator's names throughout.

SIM_FIELD = {
    "glass_front_pct": "glass_left_pct",
    "glass_back_pct": "glass_right_pct",
    "glass_left_pct": "glass_back_pct",
    "glass_right_pct": "glass_front_pct",
}
OWNER_FIELD = {sim: owner for owner, sim in SIM_FIELD.items()}


def front_is_north(shape: Any) -> bool:
    """True if the owner's front of this shape is the plan's north side rather than the simulator's west side."""
    return schema()["x-geometry"]["shapes"].get(shape, {}).get("front") == "N"


def owner_to_sim(design: Design) -> Design:
    """The owner's design in the simulator's names: the plan turned so its west side is the front."""
    if not front_is_north(design.get("shape")):
        return design
    sim = dict(design)
    if "front_faces" in design:
        sim["front_faces"] = rotate(design["front_faces"], -90)
    for name in SIM_FIELD.values():
        sim.pop(name, None)
    for owner, name in SIM_FIELD.items():
        if owner in design:
            sim[name] = design[owner]
    return sim


def sim_to_owner(sim: Design) -> Design:
    """The inverse of `owner_to_sim`: a design in the simulator's names as the owner names it."""
    if not front_is_north(sim.get("shape")):
        return sim
    design = dict(sim)
    if "front_faces" in sim:
        design["front_faces"] = rotate(sim["front_faces"], 90)
    for owner in OWNER_FIELD.values():
        design.pop(owner, None)
    for name, owner in OWNER_FIELD.items():
        if name in sim:
            design[owner] = sim[name]
    return design


def owner_validate(design: Design) -> Design:
    """`validate` for an owner's design; an error names the owner's field. Returns the design unchanged."""
    try:
        validate(owner_to_sim(design))
    except jsonschema.ValidationError as e:
        if front_is_north(design.get("shape")) and e.relative_path and e.relative_path[0] in OWNER_FIELD:
            e.relative_path[0] = OWNER_FIELD[e.relative_path[0]]
        raise
    return design


def owner_variants(design: Design) -> list[tuple[dict, Design]]:
    """`variants` for an owner's design: every single change that fits, each checked in the simulator's names."""
    out = []
    for change in change_catalog():
        if not is_applicable(design, change):
            continue
        new = apply_change(design, change)
        if new != design and is_valid(owner_to_sim(new)):
            out.append((change, new))
    return out
