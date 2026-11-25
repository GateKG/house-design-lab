"""Envelope constructions for UAE villas (House Design Lab).

Layer sequences follow the GCC residential archetypes (Akin et al. 2023,
Zenodo DOI 10.5281/zenodo.7907754, CC BY 4.0).
The archetypes give layer names and assembly U-values, not layer properties,
so layer conductivities/densities below are ASSUMED typical values, and one
"structural" layer per assembly is tuned so the assembly U (with ISO 6946
surface resistances) equals the archetype or code target. Insulation (XPS,
k = 0.034 W/mK, assumed) thickness is solved to hit the code U-values
(Estidama PVRS 0.32 / 0.14, Al Sa'fat 0.57 / 0.30, 0.42).
"""

from __future__ import annotations

from dataclasses import dataclass

# ISO 6946 surface resistances (m2K/W)
RSI_WALL, RSE = 0.13, 0.04
RSI_ROOF_UP = 0.10  # heat flow upward (convention used for roof U)


@dataclass
class Mat:
    """One layer of a construction: thickness (m), conductivity, density, specific heat and surface properties."""

    name: str
    thick: float  # m
    k: float  # W/mK
    rho: float  # kg/m3
    cp: float  # J/kgK
    rough: str = "MediumRough"
    sol_abs: float = 0.7
    therm_abs: float = 0.9

    @property
    def r(self) -> float:
        """Thermal resistance of the layer, m2K/W."""
        return self.thick / self.k


def _solve_k(layers, tune_idx, target_u, rsi, rse):
    others = sum(m.r for i, m in enumerate(layers) if i != tune_idx)
    r_needed = 1.0 / target_u - rsi - rse - others
    if r_needed <= 0:
        raise ValueError("target U unreachable")
    layers[tune_idx].k = layers[tune_idx].thick / r_needed
    return layers


def _ins_thickness(layers, target_u, rsi, rse, k_ins=0.034):
    r_now = rsi + rse + sum(m.r for m in layers)
    extra = 1.0 / target_u - r_now
    return max(extra, 0.0) * k_ins


# ------------------------------------------------------------------ walls
def wall_layers(target_u: float = 2.2, ext_abs: float = 0.6):
    """Outside -> inside. Base: 20 mm stucco + 200 mm hollow block + 20 mm plaster (archetype,
    U 2.2). Insulated versions add external XPS behind the stucco (archetype 'Stucco + Insulation
    + 200 mm hollow concrete block + plaster')."""
    base = [
        Mat("Stucco20", 0.02, 0.72, 1856, 840, sol_abs=ext_abs),
        Mat("HollowBlock200", 0.20, 1.0, 1200, 840),  # k tuned to U 2.2
        Mat("Plaster20", 0.02, 0.72, 1860, 840, rough="Smooth", sol_abs=0.5),
    ]
    _solve_k(base, 1, 2.2, RSI_WALL, RSE)
    if target_u >= 2.2 - 1e-9:
        return base
    t = _ins_thickness(base, target_u, RSI_WALL, RSE)
    ins = Mat(f"XPS_wall_{int(round(t * 1000))}mm", t, 0.034, 35, 1400)
    return [base[0], ins, base[1], base[2]]


# ------------------------------------------------------------------ roofs
def roof_layers(target_u: float = 1.3, ext_abs: float = 0.7):
    """Outside -> inside. Archetype 'chipping + 15 mm mortar + 50 mm sand stone + 150 mm lightweight
    concrete + 10 mm plaster' (U 1.29-1.32). Insulated archetype puts insulation above the slab."""
    base = [
        Mat("Chippings20", 0.02, 1.4, 2000, 840, rough="Rough", sol_abs=ext_abs),
        Mat("Mortar15", 0.015, 0.72, 1860, 840),
        Mat("SandScreed50", 0.05, 0.6, 1600, 840),
        Mat("LWConcrete150", 0.15, 0.5, 1200, 840),  # k tuned to U 1.3
        Mat("Plaster10", 0.01, 0.72, 1860, 840, rough="Smooth", sol_abs=0.5),
    ]
    _solve_k(base, 3, 1.3, RSI_ROOF_UP, RSE)
    if target_u >= 1.3 - 1e-9:
        return base
    t = _ins_thickness(base, target_u, RSI_ROOF_UP, RSE)
    ins = Mat(f"XPS_roof_{int(round(t * 1000))}mm", t, 0.034, 35, 1400)
    return base[:3] + [ins] + base[3:]


# ------------------------------------------------------------------ floors
def ground_floor_layers():
    """Top (inside) is LAST in EnergyPlus order (outside -> inside): for a ground floor the
    'outside' is the soil side. Archetype: tiles 10 mm + mortar 10 mm + 200 mm slab on grade."""
    return [
        Mat("Slab200", 0.20, 1.4, 2240, 840),
        Mat("Mortar10", 0.01, 0.72, 1860, 840),
        Mat("Tiles10", 0.01, 1.3, 2300, 840, rough="Smooth", sol_abs=0.6),
    ]


def interior_floor_layers():
    """Ceiling side first (outside of the floor surface faces the zone below):
    plaster 10 + 150 mm RC slab + mortar 10 + tiles 10 (archetype 'tiles + mortar + 150 mm slab')."""
    return [
        Mat("Plaster10", 0.01, 0.72, 1860, 840, rough="Smooth", sol_abs=0.5),
        Mat("Slab150", 0.15, 1.4, 2240, 840),
        Mat("Mortar10", 0.01, 0.72, 1860, 840),
        Mat("Tiles10", 0.01, 1.3, 2300, 840, rough="Smooth", sol_abs=0.6),
    ]


def partition_layers():
    """Archetype internal wall: 15 mm plaster + 150 mm hollow block + 15 mm plaster (U 1.85)."""
    return [
        Mat("Plaster15", 0.015, 0.72, 1860, 840, rough="Smooth", sol_abs=0.5),
        Mat("HollowBlock150", 0.15, 1.0, 1200, 840),
        Mat("Plaster15", 0.015, 0.72, 1860, 840, rough="Smooth", sol_abs=0.5),
    ]


# ------------------------------------------------------------------ glazing
GLAZING = {
    # name: (U W/m2K, SHGC, VT)
    "single_clear": (5.6, 0.80, 0.85),  # idf.BASE_SPEC default; the archetypes list U 5.6 / SHGC 0.37 / VT 0.4
    "double_clear": (2.72, 0.76, 0.80),  # UVic BS2021 dataset double clear
    "safat_silver": (2.1, 0.35, 0.50),  # Al Sa'fat Silver WWR<40%: U 2.1, SC 0.4 -> SHGC ~0.35
    "pvrs_min": (2.2, 0.40, 0.50),  # Estidama PVRS RE-R1: U 2.2, SHGC 0.4
    "double_lowe_solar": (1.8, 0.30, 0.45),  # archetype 2020-22 (AL) U 1.8 / SHGC 0.3; PVRS enhanced 1.9/0.3
    "single_archetype": (5.6, 0.37, 0.40),  # the archetypes' value (likely includes tint/curtains)
}


def idf_material(m: Mat) -> str:
    """The layer as an EnergyPlus `Material` object, in IDF text."""
    return (
        f"Material,{m.name},{m.rough},{m.thick:.4f},{m.k:.5f},{m.rho:.1f},{m.cp:.1f},"
        f"{m.therm_abs},{m.sol_abs},{m.sol_abs};"
    )
