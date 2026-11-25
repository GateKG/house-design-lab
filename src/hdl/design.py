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
