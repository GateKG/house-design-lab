"""Constants shared by the data build, the models, the evaluation and the API (one definition each)."""

from __future__ import annotations

import math

KW_PER_TON = 3.517  # one ton of refrigeration, in kW

# sin/cos of an orientation are rounded to this many decimals, so that cos(90 deg) is exactly 0 instead of
# 6e-17: the browser and ONNX models compare in single precision, and such noise flips splits at zero.
ORIENT_DECIMALS = 9


def ac_tons(peak_kw: float) -> float:
    """Air-conditioner size for a peak cooling load: tons of refrigeration, rounded up to the next half ton
    (the step in which split and package units are sold)."""
    return math.ceil(peak_kw / KW_PER_TON * 2) / 2
