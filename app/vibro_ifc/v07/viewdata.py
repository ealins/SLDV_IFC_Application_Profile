"""Geometry for the browser view: wall meshes from the IFC (read only) and the points in the model frame."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import numpy as np


_ALIVE = []


def _keep(shape):
    """ifcopenshell 0.8 frees a temporary shape's geometry buffer; holding the shape keeps verts and faces valid (0.9 does not need this)."""
    _ALIVE.append(shape)
    if len(_ALIVE) > 64:
        del _ALIVE[:-64]
    return shape



def wall_meshes(ifc_bytes: bytes, ifc_class: str = "IfcWall", limit: int = 80) -> list[dict[str, Any]]:
    """Triangulated meshes of the elements of one class, in world coordinates."""
    import ifcopenshell
    import ifcopenshell.geom

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "model.ifc"
        path.write_bytes(ifc_bytes)
        ifc = ifcopenshell.open(str(path))
        settings = ifcopenshell.geom.settings()
        settings.set(settings.USE_WORLD_COORDS, True)
        out = []
        for el in ifc.by_type(ifc_class)[:limit]:
            try:
                geo = _keep(ifcopenshell.geom.create_shape(settings, el)).geometry
            except Exception:
                continue
            v = np.array(geo.verts).reshape(-1, 3)
            f = np.array(geo.faces).reshape(-1, 3)
            if len(v) == 0 or len(f) == 0:                  # element without a drawable shape
                continue
            out.append({"guid": el.GlobalId, "name": el.Name or el.GlobalId, "verts": v, "faces": f})
        return out


def ifc_classes(ifc_bytes: bytes) -> dict[str, int]:
    """Classes of the building elements that carry a shape in the model, with their counts (most frequent first)."""
    import ifcopenshell

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "model.ifc"
        path.write_bytes(ifc_bytes)
        ifc = ifcopenshell.open(str(path))
        out: dict[str, int] = {}
        for el in ifc.by_type("IfcElement"):
            if getattr(el, "Representation", None) is not None:
                out[el.is_a()] = out.get(el.is_a(), 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def level_at(points, channel: str, freq_hz: float) -> list[float]:
    f = points[0].freq
    i = int(np.argmin(np.abs(f - freq_hz)))
    return [float(p.levels_db()[channel][i]) for p in points]


def ifc_layers(ifc_bytes: bytes, guid: str, expect_mm: float | None = None) -> list[dict[str, Any]]:
    """Material layers (name, thickness in mm) of one element from the IFC, outermost first; empty if none are modelled."""
    import ifcopenshell
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.unit as uu

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "model.ifc"
        path.write_bytes(ifc_bytes)
        ifc = ifcopenshell.open(str(path))
        try:
            mat = ue.get_material(ifc.by_guid(guid))
            if mat is None:
                return []
            if mat.is_a("IfcMaterialLayerSetUsage"):
                mat = mat.ForLayerSet
            if not mat.is_a("IfcMaterialLayerSet"):
                return []
            from vibro_ifc.v07.matcher import layer_scale
            f = layer_scale([float(ly.LayerThickness) for ly in mat.MaterialLayers], uu.calculate_unit_scale(ifc), expect_mm)
            return [{"title": (ly.Material.Name if ly.Material else (ly.Name or "layer")), "thickness_mm": float(ly.LayerThickness) * f} for ly in mat.MaterialLayers]
        except Exception:
            return []


def sweep_indices(freq, f_from: float, f_to: float, frames: int) -> list[int]:
    """Row indices of at most `frames` frequencies from f_from to f_to (inclusive), spread evenly over the file's own axis."""
    i0, i1 = sorted((int(np.argmin(np.abs(freq - f_from))), int(np.argmin(np.abs(freq - f_to)))))
    n = max(1, min(int(frames), i1 - i0 + 1))
    return sorted({int(round(v)) for v in np.linspace(i0, i1, n)})
