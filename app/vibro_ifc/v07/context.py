"""The laboratory context of a test (specimen, rooms, excitation, conditions, sensors, method, registration).

Facts come from the lab form or from a context file.  The example context holds the facts of the
CLT10-4-3 test as the lab form states them; it must not be used for another test.
"""
from __future__ import annotations

import copy
import re
from typing import Any

REGISTRATION_DEFAULT = {"mapping": "x,z,y", "face": "front", "tolerance_m": 0.05, "dimension_tolerance": 0.1, "min_share": 0.9}


def empty_context() -> dict[str, Any]:
    return {"test": None, "license": None, "creator": None, "temporal": None, "spatial": None, "conformsTo": [], "references": [],
            "activity": {"description": None, "ended": None, "responsible": None}, "specimen": None, "rooms": [], "excitation": None, "conditions": {},
            "sensors": [], "procedure": {"description": None, "conformsTo": [], "parameters": []},
            "registration": dict(REGISTRATION_DEFAULT), "field_states": {}}


def example_context() -> dict[str, Any]:
    ctx = empty_context()
    ctx.update({
        "creator": "Peter Perivoitos", "temporal": "2024/2025", "spatial": "ZFB HfT Stuttgart", "conformsTo": ["DIN EN ISO 10140-1"],
        "activity": {"description": "Test rig Wandpruefstand; own survey (Eigene Messung)", "ended": None, "responsible": "Peter Perivoitos"},
        "specimen": {"title": "CLT wall CLT10-4-3", "ifc_class": "IfcWall", "width_m": 4.13, "height_m": 2.75, "thickness_m": 0.416, "area_mass_kg_m2": 87.865,
                     "layers": [{"title": "Plaster", "thickness_mm": 6}, {"title": "Insulation", "thickness_mm": 240}, {"title": "CLT", "thickness_mm": 100},
                                {"title": "Plank", "thickness_mm": 40}, {"title": "Plank", "thickness_mm": 30}]},
        "rooms": [{"title": "Sender room (Senderaum)", "volume_m3": 74.2}, {"title": "Receiving room (Empfangsraum)", "volume_m3": 54.6}],
        "excitation": {"description": "Airborne excitation by loudspeaker with pink noise (lab form); the file names say 'Shaker', so the type is unresolved"},
        "conditions": {"temperature_c": 20.2, "humidity_pct": 27.3, "pressure_hpa": 974.6},
        "sensors": [{"title": "3D scanning laser Doppler vibrometer", "description": "Polytec export, signal 'Vib 3D'"},
                    {"title": "Force reference (Ref1)", "description": "Reference channel of the exported transfer function"},
                    {"title": "Nor 850 system", "description": "Measuring system named in the lab form"}],
        "procedure": {"description": "FFT transfer function, velocity per force, H1 estimator, reference channel Ref1 (signal header of the export). Averages, window and phase convention are not stated in the lab form.",
                      "conformsTo": ["DIN EN ISO 10140-1"], "parameters": []},
        "field_states": {"dct:license": "absent", "prov:endedAtTime": "absent"},
    })
    return ctx


def _num(text: Any) -> float | None:
    try:
        return float(str(text).replace(",", "."))
    except ValueError:
        return None


def from_form(facts: dict[str, dict[str, Any]], base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fill a context from the facts read out of the lab form (vibro_ifc.lab_form.read_form)."""
    ctx = copy.deepcopy(base) if base else empty_context()
    val = lambda k: (facts.get(k) or {}).get("value")
    if val("year"):
        ctx["temporal"] = str(val("year"))
    if val("location"):
        ctx["spatial"] = val("location")
    if val("responsible"):
        ctx["creator"] = val("responsible")
        ctx["activity"]["responsible"] = val("responsible")
    desc = "; ".join(x for x in (val("test_rig") and f"Test rig {val('test_rig')}", val("source") and f"source {val('source')}", val("data_origin") and f"origin {val('data_origin')}") if x)
    if desc:
        ctx["activity"]["description"] = desc
    ws = val("wall_size")
    if isinstance(ws, dict):
        ctx["specimen"] = ctx.get("specimen") or {"title": "Specimen", "ifc_class": "IfcWall", "layers": []}
        ctx["specimen"].update({"width_m": ws.get("width_m"), "height_m": ws.get("height_m"), "thickness_m": (ws["depth_mm"] / 1000 if ws.get("depth_mm") else None)})
    layers = val("layers")
    if layers and ctx.get("specimen") is not None:
        found = re.findall(r"(\d+(?:[.,]\d+)?)\s*mm\s*([^,;+]+)", str(layers))
        if found:
            ctx["specimen"]["layers"] = [{"title": name.strip(), "thickness_mm": _num(mm)} for mm, name in found]
    mass = _num(re.sub(r"[^\d.,]", "", str(val("area_mass") or "")))
    if mass is not None and ctx.get("specimen") is not None:
        ctx["specimen"]["area_mass_kg_m2"] = mass
    rooms = re.findall(r"(Senderaum|Empfangsraum):\s*([\d.,]+)", str(val("room_volumes") or ""))
    if rooms:
        ctx["rooms"] = [{"title": name, "volume_m3": _num(v)} for name, v in rooms]
    cond = {k: val(k) for k in ("temperature", "humidity", "pressure") if val(k) is not None}
    if cond:
        ctx["conditions"] = {"temperature_c": cond.get("temperature"), "humidity_pct": cond.get("humidity"), "pressure_hpa": cond.get("pressure")}
    if val("excitation"):
        ctx["excitation"] = {"description": str(val("excitation"))}
    if val("sketch"):
        ctx["references"] = [str(val("sketch"))]
    ctx["field_states"].setdefault("dct:license", "absent")
    ctx["field_states"].setdefault("prov:endedAtTime", "absent")
    return ctx
