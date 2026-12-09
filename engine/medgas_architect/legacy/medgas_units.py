"""Drawing-unit rule shared by the routing engine, the calculation engine and the closed loop.

A DXF stores numbers without a reliable unit. The engineer declares the unit the drawing was made
in (mm, cm or m); the code then checks that declaration against the drawing itself and stops at
once when they disagree. Without a declaration each engine still estimates the unit, and the same
checks run on the estimate.

Sources: the declaration is project input (the application's unit list). The plausibility limits
below are working assumptions about buildings, not project data; they only reject values that
are physically absurd, they never choose between plausible units.
"""
import math
import re

DECLARABLE = {"mm": 0.001, "cm": 0.01, "m": 1.0}
STANDARD_FACTORS = (0.001, 0.01, 0.0254, 0.1, 0.3048, 1.0)
DOOR_WIDTH_M = (0.5, 2.0)        # clear width of a door leaf drawn as a swing
FLOOR_EXTENT_M = (5.0, 1000.0)   # longest side of one floor plan; assumption: no floor plate is under 5 m or over 1 km
DIMENSION_REL_TOL = 0.02


class UnitError(ValueError):
    """The declared or estimated unit contradicts the drawing; the message says what to supply."""


def unit_to_m(name):
    """Metres per drawing unit for a declared unit name."""
    key = str(name).strip().lower()
    aliases = {"millimetre": "mm", "millimeter": "mm", "centimetre": "cm", "centimeter": "cm", "metre": "m", "meter": "m"}
    key = aliases.get(key, key)
    if key not in DECLARABLE:
        raise UnitError(f"unknown drawing unit {name!r}; choose one of {sorted(DECLARABLE)}")
    return DECLARABLE[key]


def unit_name(factor):
    return next((name for name, value in DECLARABLE.items() if math.isclose(value, factor, rel_tol=1e-9)), None)


def door_check(median_width_units, factor):
    """(ok, detail) for a median door-swing width measured on door layers or door blocks."""
    width = median_width_units * factor
    ok = DOOR_WIDTH_M[0] < width < DOOR_WIDTH_M[1]
    return ok, f"door median {median_width_units:.4g} units = {width:.3g} m (expected {DOOR_WIDTH_M[0]} to {DOOR_WIDTH_M[1]} m)"


def floor_extent_check(width_units, height_units, factor):
    """(ok, detail) for the extent of one floor plan or sheet."""
    longest = max(abs(width_units), abs(height_units)) * factor
    ok = FLOOR_EXTENT_M[0] <= longest <= FLOOR_EXTENT_M[1]
    return ok, (f"floor extent {abs(width_units) * factor:.4g} by {abs(height_units) * factor:.4g} m at {factor:g} m per unit "
                f"(expected a longest side between {FLOOR_EXTENT_M[0]:g} and {FLOOR_EXTENT_M[1]:g} m)")


def require_floor_extent(width_units, height_units, factor, where=""):
    ok, detail = floor_extent_check(width_units, height_units, factor)
    if not ok:
        raise UnitError(f"{where + ': ' if where else ''}{detail}. The drawing unit is wrong or the floor scope is not one "
                        f"floor: declare the unit (--unit mm, cm or m) or correct the scope.")
    return detail


_NUMBER = re.compile(r"\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\s*", re.I)


def dimension_witness(doc, limit=400):
    """Metres per unit from dimensions whose text was typed by the drafter with its unit, e.g. '6.00 m' over a
    6000-unit line. Returns (factor, detail) or None. A dimension that shows its measured value says nothing
    about the unit, so only typed texts that state mm, cm or m are used."""
    ratios = []
    for dim in doc.modelspace().query("DIMENSION"):
        text = dim.dxf.get("text", "") or ""
        hit = _NUMBER.fullmatch(text)
        if not hit or not hit.group(2):
            continue
        try:
            measured = float(dim.get_measurement())
        except Exception:
            continue
        stated = float(hit.group(1).replace(",", ".")) * DECLARABLE[hit.group(2).lower()]
        if measured > 0 and stated > 0:
            ratios.append(stated / measured)
        if len(ratios) >= limit:
            break
    if len(ratios) < 3:
        return None
    ratios.sort()
    median = ratios[len(ratios) // 2]
    best = min(STANDARD_FACTORS, key=lambda f: abs(math.log(median / f)))
    if abs(median / best - 1) > DIMENSION_REL_TOL:
        return None
    return best, f"typed dimensions: median {median:.4g} m per unit over {len(ratios)} dimensions -> factor {best}"
