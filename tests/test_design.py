"""Unit tests: the shared villa schema and the catalogue of single changes."""

import jsonschema
import pytest

from hdl import design as dz


def test_default_design_is_valid():
    assert dz.is_valid(dz.defaults())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("floor_area_m2", 200),
        ("floor_area_m2", 950),
        ("floors", 3),
        ("shape", "triangle"),
        ("front_faces", "up"),
        ("glass_front_pct", 60),
        ("glass_other_pct", 0),
        ("glass_type", "triple"),
        ("air_tightness", "sealed"),
    ],
)
def test_schema_rejects_values_outside_the_options(field, value):
    design = dz.defaults() | {field: value}
    with pytest.raises(jsonschema.ValidationError):
        dz.validate(design)


def test_unknown_fields_are_rejected():
    assert not dz.is_valid(dz.defaults() | {"pool": True})


def test_missing_fields_are_rejected():
    design = dz.defaults()
    del design["roof"]
    assert not dz.is_valid(design)


def test_single_storey_villas_are_capped_at_600_m2():
    single = dz.defaults() | {"floors": 1}
    assert not dz.is_valid(single | {"floor_area_m2": 700})
    assert dz.is_valid(single | {"floor_area_m2": 600})


def test_physical_values_come_from_the_schema():
    phys = dz.physical(dz.defaults() | {"glass_type": "lowe_solar", "walls": "estidama", "air_tightness": "tight"})
    assert phys["glass_u"] == 1.8
    assert phys["glass_shgc"] == 0.30
    assert phys["wall_u"] == 0.32
    assert phys["ach"] == 0.2


def test_rotation_wraps_round_the_compass():
    assert dz.rotate("W", 90) == "N"
    assert dz.rotate("NW", 90) == "NE"
    assert dz.rotate("S", 180) == "N"
    assert dz.rotate("E", 270) == "N"
    with pytest.raises(ValueError):
        dz.rotate("N", 30)


def test_change_ids_are_unique_and_tagged_free_or_paid():
    catalogue = dz.change_catalog()
    ids = [c["id"] for c in catalogue]
    assert len(ids) == len(set(ids))
    assert {c["cost"] for c in catalogue} == {"free", "paid"}


def test_an_older_villa_gets_every_relevant_change():
    ids = [c["id"] for c, _ in dz.variants(dz.defaults())]
    assert "glass_lowe_solar" in ids
    assert "walls_estidama" in ids
    assert "turn_90" in ids
    assert "shape_box" not in ids  # it is already a compact box
    assert len(ids) == 19


def test_each_change_alters_only_what_it_says():
    base = dz.defaults()
    for change, new in dz.variants(base):
        altered = {k for k in base if base[k] != new[k]}
        if "rotate" in change["op"]:
            assert altered == {"front_faces"}
        else:
            assert altered == set(change["op"].get("set", {})) | set(change["op"].get("add", {}))
        assert dz.is_valid(new)
    assert base == dz.defaults()  # the input design is never modified


def test_changes_that_would_break_the_schema_are_skipped():
    design = dz.defaults() | {"glass_front_pct": 15, "glass_other_pct": 10}
    ids = {c["id"] for c, _ in dz.variants(design)}
    assert "front_glass_less" not in ids
    assert "other_glass_less" not in ids


def test_a_fully_upgraded_villa_only_has_design_moves_left():
    upgraded = dz.defaults() | {
        "glass_type": "lowe_solar",
        "walls": "estidama",
        "roof": "estidama",
        "wall_colour": "light",
        "roof_colour": "light",
        "shading": "deep",
        "air_tightness": "tight",
    }
    ids = {c["id"] for c, _ in dz.variants(upgraded)}
    assert ids == {"front_glass_less", "other_glass_less", "turn_90", "turn_180", "turn_270"}
