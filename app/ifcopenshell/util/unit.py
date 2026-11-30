"""Length unit of the model (metres per model unit)."""
from __future__ import annotations

PREFIX = {"EXA": 1e18, "PETA": 1e15, "TERA": 1e12, "GIGA": 1e9, "MEGA": 1e6, "KILO": 1e3, "HECTO": 1e2, "DECA": 1e1, "DECI": 1e-1, "CENTI": 1e-2,
          "MILLI": 1e-3, "MICRO": 1e-6, "NANO": 1e-9}


def _scale(u):
    if u.is_a("IfcSIUnit"):
        return PREFIX.get(u.Prefix, 1.0) if u.Prefix else 1.0
    if u.is_a("IfcConversionBasedUnit"):
        f = u.ConversionFactor
        return float(f.ValueComponent) * _scale(f.UnitComponent)
    return 1.0


def calculate_unit_scale(ifc, unit_type: str = "LENGTHUNIT") -> float:
    cache = getattr(ifc, "_unit_scale", None)
    if cache is not None:
        return cache
    s = 1.0
    for p in ifc.by_type("IfcProject"):
        ua = p.UnitsInContext
        for u in (ua.Units if ua else []):
            if getattr(u, "UnitType", None) == unit_type:
                s = _scale(u)
    ifc._unit_scale = s
    return s
