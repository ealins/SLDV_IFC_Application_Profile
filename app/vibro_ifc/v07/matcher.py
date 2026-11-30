"""Find the IFC element that fits a record and its context, and verify it by the positions.

Candidate generation (class and dimensions from the context), then verification (the points mapped into the
IFC frame must lie on the face of the element within the tolerance).  The element is locked only when exactly
one candidate passes; with none or several, nothing is linked and a person decides.  The matcher is a tool,
not part of the profile; the profile holds its input (record, context) and its output (the link).
"""
from __future__ import annotations

import itertools
from typing import Any

import numpy as np

from vibro_ifc.builder import ldv_validity as V
from vibro_ifc.v07.reader import ScanPoint

AXIS = {"x": 0, "y": 1, "z": 2}


def to_ifc(points: list[ScanPoint], mapping: str, translation: list[float] | None = None) -> np.ndarray:
    """Laser (x, y, z) -> IFC.  mapping 'x,z,y' means IFC x = laser x, IFC y = laser z, IFC z = laser y."""
    order = [AXIS[a.strip().lower()] for a in mapping.split(",")]
    laser = np.array([[p.x, p.y, p.z] for p in points], float)
    return laser[:, order] + np.array(translation or [0.0, 0.0, 0.0])


def element_boxes(ifc, ifc_class: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    settings = V.geom_settings()
    boxes, skipped = [], {}
    for el in ifc.by_type(ifc_class):
        try:
            info = V.element_info(ifc, el.GlobalId, settings)
        except Exception as exc:                      # no geometry, or the geometry could not be built
            skipped[el.GlobalId] = f"{type(exc).__name__}: {exc}"[:120]
            continue
        dec = getattr(el, "Decomposes", None) or []
        has_parent = bool(dec)
        parent = dec[0].RelatingObject.GlobalId if dec else None
        n_parts = sum(len(r.RelatedObjects) for r in (getattr(el, "IsDecomposedBy", None) or []))
        boxes.append({"guid": el.GlobalId, "name": el.Name or el.GlobalId, "class": el.is_a(), "lo": info["lo"], "hi": info["hi"], "fingerprint": info["fingerprint"],
                      "kind": "assembly" if n_parts else "element", "parts": n_parts, "has_parent": has_parent, "parent": parent})
    return boxes, skipped


def layer_groups(boxes: list[dict[str, Any]], gap: float = 0.005, align: float = 0.005) -> list[dict[str, Any]]:
    """Parentless elements that are stacked layers of one wall: same length and height, touching along the thickness.
    A model can hold a wall only as separate layer elements; then no single element stands for the wall."""
    free = sorted((b for b in boxes if not b["has_parent"] and b["kind"] == "element"), key=lambda b: float(b["lo"][1]))
    groups: list[list[dict[str, Any]]] = []
    for b in free:
        for g in groups:
            ref = g[0]
            if (abs(b["lo"][0] - ref["lo"][0]) <= align and abs(b["hi"][0] - ref["hi"][0]) <= align and abs(b["lo"][2] - ref["lo"][2]) <= align and abs(b["hi"][2] - ref["hi"][2]) <= align
                    and b["lo"][1] <= max(x["hi"][1] for x in g) + gap and b["hi"][1] >= min(x["lo"][1] for x in g) - gap):
                g.append(b); break
        else:
            groups.append([b])
    out = []
    for g in groups:
        if len(g) < 2:
            continue
        lo = np.min([x["lo"] for x in g], axis=0); hi = np.max([x["hi"] for x in g], axis=0)
        out.append({"guid": None, "name": f"{len(g)} stacked layer elements, no parent element", "class": g[0]["class"], "lo": lo, "hi": hi, "fingerprint": None, "kind": "layer_group",
                    "parts": [{"guid": x["guid"], "name": x["name"], "thickness_mm": round(float(x["hi"][1] - x["lo"][1]) * 1000, 1)} for x in sorted(g, key=lambda x: float(x["lo"][1]))]})
    return out


def check_position(box: dict[str, Any], xyz: np.ndarray, face: str, tol: float) -> dict[str, Any]:
    lo, hi = box["lo"], box["hi"]
    y_face = lo[1] if face == "front" else hi[1]
    dist = np.abs(xyz[:, 1] - y_face)
    over = np.maximum.reduce([lo[0] - xyz[:, 0], xyz[:, 0] - hi[0], lo[2] - xyz[:, 2], xyz[:, 2] - hi[2], np.zeros(len(xyz))])
    on = (dist <= tol) & (over <= tol)
    return {"face": face, "on_face": on.tolist(), "dist_mm": (dist * 1000).round(1).tolist(), "overshoot_mm": (over * 1000).round(1).tolist(), "share": float(on.mean()) if len(on) else 0.0}


def layer_scale(raw: list[float], declared_scale: float, expect_mm: float | None) -> float:
    """Factor from the stored layer thicknesses to mm. The model's length unit is used, unless the values only make sense as metres
    (open issue 4: a model can declare millimetres and write layer thicknesses in metres); the sum is compared with the element's thickness."""
    declared = declared_scale * 1000.0
    if not expect_mm or not raw:
        return declared
    return min((declared, 1000.0), key=lambda f: abs(sum(raw) * f - expect_mm))


def _merge_thin(seq: list[float], thin: float = 10.0) -> list[float]:
    """Adjacent layers thinner than `thin` mm (plasters) count as one, since models split them differently."""
    out: list[float] = []
    for t in seq:
        if out and t < thin and out[-1] < thin:
            out[-1] += t
        else:
            out.append(t)
    return out


def _ifc_layers_mm(ifc, cand: dict[str, Any], boxes: list[dict[str, Any]]) -> list[float] | None:
    """Layer thicknesses (mm) of a candidate, in model order: its layer set, or its parts stacked along the thickness."""
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.unit as uu

    if cand["kind"] == "layer_group":
        return [p["thickness_mm"] for p in cand["parts"]]
    if cand["kind"] == "assembly":
        kids = sorted((b for b in boxes if b.get("parent") == cand["guid"]), key=lambda b: float(b["lo"][1]))
        return [round(float(b["hi"][1] - b["lo"][1]) * 1000, 1) for b in kids] or None
    try:
        mat = ue.get_material(ifc.by_guid(cand["guid"]))
        if mat is not None and mat.is_a("IfcMaterialLayerSetUsage"):
            mat = mat.ForLayerSet
        if mat is not None and mat.is_a("IfcMaterialLayerSet"):
            raw = [float(ly.LayerThickness) for ly in mat.MaterialLayers]
            f = layer_scale(raw, uu.calculate_unit_scale(ifc), min(cand["extent_m"]) * 1000.0)
            return [v * f for v in raw]
    except Exception:
        pass
    return None


def context_match(ifc, cand: dict[str, Any], ctx: dict[str, Any], boxes: list[dict[str, Any]], dtol: float) -> dict[str, Any]:
    """What of the record and context agrees with the element, and what does not. A report; the gate stays size and position."""
    sp = ctx.get("specimen") or {}
    rows: list[dict[str, Any]] = []

    def add(check, rec, ifcv, result, note=""):
        rows.append({"check": check, "record_context": rec, "ifc": ifcv, "result": result, "note": note})

    want_cls = sp.get("ifc_class")
    add("Element class", want_cls or "not stated", cand["class"], "n/a" if not want_cls else ("matched" if cand["class"] == want_cls else "unmatched"))
    wants = {k: sp.get(v) for k, v in (("Length (width)", "width_m"), ("Breadth (thickness)", "thickness_m"), ("Height", "height_m"))}
    if all(v is not None for v in wants.values()):
        lab = sorted(wants.items(), key=lambda kv: kv[1])
        for (name, w), e in zip(lab, sorted(cand["extent_m"])):
            ok = abs(e - w) <= dtol * w
            add(name, f"{w:.3f} m", f"{e:.3f} m", "matched" if ok else "unmatched", "" if ok else f"differs by {abs(e - w) * 1000:.0f} mm ({abs(e - w) / w:.0%}); tolerance {dtol:.0%}")
    layers = [l["thickness_mm"] for l in sp.get("layers") or []]
    got = _ifc_layers_mm(ifc, cand, boxes)
    if not layers:
        add("Layers", "not stated", "-", "n/a")
    elif got is None:
        add("Layers", "/".join(f"{t:g}" for t in layers) + " mm", "no layers in the model for this element", "n/a")
    else:
        a, b = _merge_thin(layers), _merge_thin(got)
        fit = lambda x, y: len(x) == len(y) and all(abs(p - q) <= max(2.0, 0.1 * p) for p, q in zip(x, y))
        ok = fit(a, b) or fit(a, b[::-1])
        add("Layers", "/".join(f"{t:g}" for t in layers) + " mm", "/".join(f"{t:g}" for t in got) + " mm", "matched" if ok else "unmatched",
            "thin layers (< 10 mm) counted as one; either direction" if ok else f"{len(a)} against {len(b)} layer(s) after merging thin ones")
    mass = sp.get("area_mass_kg_m2")
    add("Area mass", f"{mass} kg/m²" if mass else "not stated", "not held by the model", "n/a")
    pos = cand["position"]
    add("Points on the face", f"{len(pos['on_face'])} points", f"{sum(pos['on_face'])} on the {cand['face']} face within tolerance", "matched" if pos["share"] >= 0.9 else "unmatched")
    n = lambda r: sum(1 for x in rows if x["result"] == r)
    return {"checks": rows, "matched": n("matched"), "unmatched": n("unmatched"), "na": n("n/a"),
            "summary": f"context match: {n('matched')} matched ({', '.join(x['check'].lower() for x in rows if x['result'] == 'matched')})"
                       + (f"; {n('unmatched')} unmatched ({'; '.join(x['check'].lower() + ' ' + x['record_context'] + ' against ' + x['ifc'] for x in rows if x['result'] == 'unmatched')})" if n("unmatched") else "")
                       + (f"; {n('n/a')} not available ({', '.join(x['check'].lower() for x in rows if x['result'] == 'n/a')})" if n("n/a") else "")}


def match(ifc, points: list[ScanPoint], ctx: dict[str, Any], lock_guid: str | None = None) -> dict[str, Any]:
    reg = ctx.get("registration") or {}
    tol = float(reg.get("tolerance_m", 0.05)); dtol = float(reg.get("dimension_tolerance", 0.1)); min_share = float(reg.get("min_share", 0.9))
    sp = ctx.get("specimen") or {}
    ifc_class = sp.get("ifc_class") or "IfcWall"
    xyz = to_ifc(points, reg.get("mapping", "x,z,y"), reg.get("translation"))
    faces = ["front", "back"] if reg.get("face", "front") == "auto" else [reg.get("face", "front")]
    want = [sp.get(k) for k in ("width_m", "thickness_m", "height_m")]
    boxes, skipped = element_boxes(ifc, ifc_class)
    cands = []
    for b in boxes + layer_groups(boxes):
        ext = (b["hi"] - b["lo"]).tolist()
        if all(w is not None for w in want):
            diff = (np.sort(ext) - np.sort(want)).tolist()
            dim_ok = bool(all(abs(d) <= dtol * w for d, w in zip(diff, np.sort(want))))       # relative: each extent within dtol of the specimen's
        else:
            diff, dim_ok = None, True                 # no dimensions in the context: not a criterion
        pos = max((check_position(b, xyz, f, tol) for f in faces), key=lambda r: r["share"])
        cands.append({"guid": b["guid"], "name": b["name"], "class": b["class"], "extent_m": [round(v, 4) for v in ext], "dimension_diff_m": None if diff is None else [round(d, 4) for d in diff],
                      "dimension_ok": dim_ok, "face": pos["face"], "share": pos["share"], "position": pos, "passes": bool(dim_ok and pos["share"] >= min_share), "fingerprint": b["fingerprint"], "kind": b["kind"], "parts": b["parts"],
                      "lo": b["lo"].tolist(), "hi": b["hi"].tolist()})
        cands[-1]["context_match"] = context_match(ifc, cands[-1], ctx, boxes, dtol)
    cands.sort(key=lambda c: (not c["passes"], c["kind"] == "layer_group", -c["share"]))
    single = [c for c in cands if c["passes"] and c["kind"] != "layer_group"]
    groups = [c for c in cands if c["passes"] and c["kind"] == "layer_group"]
    chosen, by_person = None, False
    if lock_guid:
        chosen = next((c for c in cands if c["guid"] == lock_guid), None)
        by_person = chosen is not None
        status = "locked" if chosen else "none"
    elif len(single) == 1:
        chosen, status = single[0], "locked"
    elif single:
        status = "ambiguous"
        if reg.get("use_context_match"):                      # optional: the element that agrees with most of the context wins if it is unique
            best = max(c["context_match"]["matched"] - c["context_match"]["unmatched"] for c in single)
            top = [c for c in single if c["context_match"]["matched"] - c["context_match"]["unmatched"] == best]
            if len(top) == 1:
                chosen, status = top[0], "locked"
                chosen["by_context"] = True
    else:
        status = "layers" if groups else "none"           # only a stack of layer elements fits: no single element stands for the wall
    if chosen is not None:
        chosen["by_person"] = by_person
        chosen.setdefault("by_context", False)
    return {"status": status, "chosen": chosen, "candidates": cands, "skipped": skipped, "tolerance_m": tol, "dimension_tolerance": dtol,
            "min_share": min_share, "mapping": reg.get("mapping", "x,z,y"), "translation": list(reg.get("translation") or [0.0, 0.0, 0.0]), "ifc_class": ifc_class, "ifc_xyz": xyz.tolist()}


def fit_check(m: dict[str, Any] | None, ctx: dict[str, Any]) -> dict[str, Any] | None:
    """Does the IFC belong to the record?  A result of the matcher (a tool outside the profile), not of the SHACL shapes.

    Violation: nothing in the model can be the specimen of this record (category: class, size or position).
    Warning: something fits, but a person has to decide (several elements, or only a stack of layers), or a person chose an element that fails the gate.
    None: no IFC, or exactly one element passes."""
    if m is None:
        return None
    cands = [c for c in m["candidates"] if c["kind"] != "layer_group"]
    sp = ctx.get("specimen") or {}
    want = [sp.get(k) for k in ("width_m", "thickness_m", "height_m")]
    ws = ", ".join(f"{v:.3f}" for v in sorted(w for w in want if w is not None))
    pct = lambda v: f"{v:.0%}"
    st, ch = m["status"], m["chosen"]
    if st == "locked" and ch and ch.get("by_person") and not ch["passes"]:
        return {"severity": "Warning", "category": "Chosen by a person, fails the gate",
                "message": f"{ch['name']} was chosen by a person, but it does not pass the gate: " + _why(ch, m, ws, pct)}
    if st == "locked":
        return None
    if st == "ambiguous":
        n = sum(1 for c in cands if c["passes"])
        return {"severity": "Warning", "category": "Several elements fit", "message": f"{n} elements pass the gate; a person chooses. No link is written."}
    if st == "layers":
        return {"severity": "Warning", "category": "Only a stack of layers fits", "message": "No single element passes; only a stack of layer elements fits. A person chooses. No link is written."}
    # st == "none": the model does not belong to this record
    if not cands:
        return {"severity": "Violation", "category": "Class",
                "message": f"The model holds no element of class {m['ifc_class']} with a shape, so it cannot be the model of this record."}
    ok_dim = [c for c in cands if c["dimension_ok"]]
    if not ok_dim:
        near = min(cands, key=lambda c: sum(abs(a - b) for a, b in zip(sorted(c["extent_m"]), sorted(w for w in want if w is not None))) if ws else 0)
        return {"severity": "Violation", "category": "Size",
                "message": f"No {m['ifc_class']} has the size of the specimen ({ws} m, tolerance {m['dimension_tolerance']:.0%}). The closest is {near['name']} with {', '.join(f'{v:.3f}' for v in sorted(near['extent_m']))} m."}
    best = max(ok_dim, key=lambda c: c["share"])
    return {"severity": "Violation", "category": "Position",
            "message": f"{best['name']} has the size of the specimen, but only {pct(best['share'])} of the points lie on its {best['face']} face within {m['tolerance_m'] * 1000:.0f} mm (needed {pct(m['min_share'])}). The measured points and the model do not coincide under the stated registration."}


def _why(c: dict[str, Any], m: dict[str, Any], ws: str, pct) -> str:
    out = []
    if not c["dimension_ok"]:
        out.append(f"size {', '.join(f'{v:.3f}' for v in sorted(c['extent_m']))} m against {ws} m")
    if c["share"] < m["min_share"]:
        out.append(f"{pct(c['share'])} of the points on the face (needed {pct(m['min_share'])})")
    return "; ".join(out)


def frame_check(points: list[ScanPoint], ctx: dict[str, Any]) -> dict[str, Any]:
    """Frame fit: are the scan points consistent with the specimen box of the laboratory form under the stated axis mapping?

    Hypothesis: the box (width, thickness, height) has a corner at the origin of the mapped frame, x = width, y = thickness, z = height.
    This is a plausibility check by the matcher (outside the SHACL shapes), like fit_check.  It can reject an axis assignment; it cannot
    decide the corner or a mirror, because a flipped box holds the same points.  A pass is not a validation of the registration.
    Consistent: at least min_share of the points lie inside the box within the tolerance.  Inconsistent: fewer (Warning).
    Not testable: the form gives no size (Info)."""
    sp = ctx.get("specimen") or {}
    reg = ctx.get("registration") or {}
    mapping = reg.get("mapping", "x,z,y")
    tol = float(reg.get("tolerance_m", 0.05))
    min_share = float(reg.get("min_share", 0.9))
    dims = [sp.get(k) for k in ("width_m", "thickness_m", "height_m")]
    base = {"rule": "frame fit", "mapping": mapping, "tolerance_m": tol, "min_share": min_share, "n_points": len(points), "box_m": [None if v is None else float(v) for v in dims]}
    if not points or any(v is None for v in dims):
        return {**base, "status": "Not testable", "severity": "Info", "inside": None, "share": None, "alternatives": [],
                "message": "The laboratory form gives no width, thickness and height of the specimen, so the axes cannot be checked."}
    box = np.array(dims, float)

    def inside(m: str) -> int:
        xyz = to_ifc(points, m, reg.get("translation"))
        return int(np.all((xyz >= -tol) & (xyz <= box + tol), axis=1).sum())

    n_all = len(points)
    n = inside(mapping)
    alts = sorted(({"mapping": ",".join(p), "inside": inside(",".join(p))} for p in itertools.permutations("xyz")), key=lambda a: (-a["inside"], a["mapping"]))
    share = n / n_all
    size = f"{box[0]:.2f} x {box[1]:.3f} x {box[2]:.2f} m"
    caveat = " The corner of the origin and a mirror of the box are not determined, and the registration is not validated."
    if share >= min_share:
        msg = f"{n} of {n_all} points lie inside the specimen box ({size}, from the form) under the axis mapping {mapping}, within {tol * 1000:.0f} mm. The axis assignment is plausible." + caveat
        return {**base, "status": "Consistent", "severity": "none", "inside": n, "share": share, "alternatives": alts, "message": msg}
    best = alts[0]
    better = f" The assignment {best['mapping']} fits better ({best['inside']} of {n_all})." if best["inside"] > n else ""
    msg = f"Only {n} of {n_all} points lie inside the specimen box ({size}, from the form) under the axis mapping {mapping}, within {tol * 1000:.0f} mm (needed {min_share:.0%}).{better} The scan frame, the mapping or the size in the form is wrong or differs from the assumption."
    return {**base, "status": "Inconsistent", "severity": "Warning", "inside": n, "share": share, "alternatives": alts, "message": msg}
