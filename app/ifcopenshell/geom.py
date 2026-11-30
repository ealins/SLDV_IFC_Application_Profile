"""Body geometry of an element in world coordinates (metres), for the browser reader."""
from __future__ import annotations

import math

from ifcopenshell.util.unit import calculate_unit_scale


class settings:
    USE_WORLD_COORDS = "use-world-coords"

    def __init__(self):
        self.values = {}

    def set(self, key, value):
        self.values[key] = value


class _Geometry:
    def __init__(self, verts, faces):
        self.verts, self.faces = verts, faces


class _Shape:
    def __init__(self, el, verts, faces):
        self.guid = el.GlobalId
        self.geometry = _Geometry(verts, faces)


# ---------------------------------------------------------------- small linear algebra (4x4 as nested lists)
def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _apply(m, p):
    return tuple(m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3] for i in range(3))


def _norm(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


I4 = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def _frame(origin, z, x):
    z = _norm(z)
    d = sum(a * b for a, b in zip(x, z))
    x = _norm([a - d * b for a, b in zip(x, z)])
    y = _cross(z, x)
    o = list(origin) + [0.0] * (3 - len(origin))
    return [[x[0], y[0], z[0], o[0]], [x[1], y[1], z[1], o[1]], [x[2], y[2], z[2], o[2]], [0, 0, 0, 1.0]]


def _axis2(p):
    if p is None:
        return I4
    if p.is_a("IfcAxis2Placement2D"):
        loc = list(p.Location.Coordinates) + [0.0]
        rx = list(p.RefDirection.DirectionRatios) + [0.0] if p.RefDirection else [1.0, 0.0, 0.0]
        return _frame(loc, [0, 0, 1.0], rx)
    loc = list(p.Location.Coordinates)
    z = list(p.Axis.DirectionRatios) if p.Axis else [0, 0, 1.0]
    x = list(p.RefDirection.DirectionRatios) if p.RefDirection else ([1.0, 0, 0] if abs(z[0]) < 0.9 else [0, 1.0, 0])
    return _frame(loc, z, x)


def _placement(pl):
    if pl is None:
        return I4
    if pl.is_a("IfcLocalPlacement"):
        return _mul(_placement(pl.PlacementRelTo), _axis2(pl.RelativePlacement))
    raise RuntimeError(f"placement {pl.is_a()} not supported in the browser reader")


def _operator(op):
    o = list(op.LocalOrigin.Coordinates) if op.LocalOrigin else [0, 0, 0]
    x = list(op.Axis1.DirectionRatios) if op.Axis1 else [1.0, 0, 0]
    z = list(op.Axis3.DirectionRatios) if getattr(op, "Axis3", None) else [0, 0, 1.0]
    m = _frame(o + [0.0] * (3 - len(o)), z, x)
    s = op.Scale if op.Scale else 1.0
    for i in range(3):
        for j in range(3):
            m[i][j] *= s
    return m


# ---------------------------------------------------------------- profiles and items
def _profile(pr):
    if pr.is_a("IfcRectangleProfileDef"):
        hx, hy = pr.XDim / 2, pr.YDim / 2
        pts = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    elif pr.is_a("IfcArbitraryClosedProfileDef"):
        c = pr.OuterCurve
        if c.is_a("IfcPolyline"):
            pts = [tuple(p.Coordinates[:2]) for p in c.Points]
        elif c.is_a("IfcIndexedPolyCurve"):
            pts = [tuple(p[:2]) for p in c.Points.CoordList]
        else:
            raise RuntimeError(f"profile curve {c.is_a()} not supported in the browser reader")
        if len(pts) > 1 and all(abs(a - b) < 1e-9 for a, b in zip(pts[0], pts[-1])):
            pts = pts[:-1]
    else:
        raise RuntimeError(f"profile {pr.is_a()} not supported in the browser reader")
    m = _axis2(getattr(pr, "Position", None)) if pr.is_a("IfcRectangleProfileDef") else I4
    return [_apply(m, (x, y, 0.0))[:2] for x, y in pts]


def _triangulate(poly):
    """Ear clipping of a simple polygon (list of 2D points); returns index triples."""
    n = len(poly)
    if n < 3:
        return []
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    idx = list(range(n)) if area > 0 else list(range(n))[::-1]
    tris, guard = [], 0
    while len(idx) > 3 and guard < 10 * n:
        guard += 1
        for k in range(len(idx)):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            pa, pb, pc = poly[a], poly[b], poly[c]
            if (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]) <= 0:
                continue
            inside = False
            for o in idx:
                if o in (a, b, c):
                    continue
                p = poly[o]
                d1 = (pb[0] - pa[0]) * (p[1] - pa[1]) - (pb[1] - pa[1]) * (p[0] - pa[0])
                d2 = (pc[0] - pb[0]) * (p[1] - pb[1]) - (pc[1] - pb[1]) * (p[0] - pb[0])
                d3 = (pa[0] - pc[0]) * (p[1] - pc[1]) - (pa[1] - pc[1]) * (p[0] - pc[0])
                if d1 >= 0 and d2 >= 0 and d3 >= 0:
                    inside = True
                    break
            if not inside:
                tris.append((a, b, c))
                idx.pop(k)
                break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    if not tris:                                   # degenerate: fan
        tris = [(0, i, i + 1) for i in range(1, n - 1)]
    return tris


def _item(it, m, verts, faces):
    """Append the triangles of one representation item, transformed by m (model units)."""
    if it.is_a("IfcExtrudedAreaSolid"):
        poly = _profile(it.SweptArea)
        mm = _mul(m, _axis2(it.Position))
        d = [x * it.Depth for x in it.ExtrudedDirection.DirectionRatios]
        n = len(poly)
        base = len(verts)
        for x, y in poly:
            verts.append(_apply(mm, (x, y, 0.0)))
        for x, y in poly:
            verts.append(_apply(mm, (x + d[0], y + d[1], d[2])))
        for a, b, c in _triangulate(poly):
            faces.append((base + a, base + c, base + b))
            faces.append((base + n + a, base + n + b, base + n + c))
        for i in range(n):
            j = (i + 1) % n
            faces.append((base + i, base + j, base + n + j))
            faces.append((base + i, base + n + j, base + n + i))
    elif it.is_a("IfcFacetedBrep") or it.is_a("IfcClosedShell") or it.is_a("IfcOpenShell") or it.is_a("IfcShellBasedSurfaceModel"):
        shells = [it.Outer] if it.is_a("IfcFacetedBrep") else (list(it.SbsmBoundary) if it.is_a("IfcShellBasedSurfaceModel") else [it])
        for sh in shells:
            for f in sh.CfsFaces:
                for bd in f.Bounds:
                    if not bd.is_a("IfcFaceOuterBound") and len(f.Bounds) > 1:
                        continue
                    loop = bd.Bound
                    if not loop.is_a("IfcPolyLoop"):
                        continue
                    base = len(verts)
                    pts = [_apply(m, tuple(p.Coordinates)) for p in loop.Polygon]
                    verts.extend(pts)
                    faces.extend((base, base + i, base + i + 1) for i in range(1, len(pts) - 1))
    elif it.is_a("IfcTriangulatedFaceSet"):
        base = len(verts)
        verts.extend(_apply(m, tuple(p)) for p in it.Coordinates.CoordList)
        faces.extend(tuple(base + i - 1 for i in t) for t in it.CoordIndex)
    elif it.is_a("IfcPolygonalFaceSet"):
        base = len(verts)
        verts.extend(_apply(m, tuple(p)) for p in it.Coordinates.CoordList)
        for f in it.Faces:
            ci = [base + i - 1 for i in f.CoordIndex]
            faces.extend((ci[0], ci[i], ci[i + 1]) for i in range(1, len(ci) - 1))
    elif it.is_a("IfcMappedItem"):
        src = it.MappingSource
        mm = _mul(_mul(m, _operator(it.MappingTarget)), _axis2(src.MappingOrigin))
        for sub in src.MappedRepresentation.Items:
            _item(sub, mm, verts, faces)
    elif it.is_a("IfcBooleanResult") or it.is_a("IfcBooleanClippingResult"):
        _item(it.FirstOperand, m, verts, faces)          # openings and clippings are not cut
    else:
        raise RuntimeError(f"geometry {it.is_a()} not supported in the browser reader")


def create_shape(settings_, el):
    rep = getattr(el, "Representation", None)
    if rep is None:
        raise RuntimeError(f"{el.is_a()} {el.GlobalId} has no representation")
    reps = list(rep.Representations or [])
    body = [r for r in reps if (r.RepresentationIdentifier or "").lower() == "body"] or \
           [r for r in reps if (r.RepresentationType or "") in ("SweptSolid", "Brep", "Tessellation", "MappedRepresentation", "Clipping", "CSG", "SurfaceModel")]
    if not body:
        raise RuntimeError(f"{el.is_a()} {el.GlobalId} has no body representation")
    m = _placement(el.ObjectPlacement)
    verts, faces = [], []
    for r in body[:1]:
        for it in r.Items:
            _item(it, m, verts, faces)
    if not verts:
        raise RuntimeError(f"{el.is_a()} {el.GlobalId}: empty geometry")
    s = calculate_unit_scale(el._file)
    flat = [c * s for v in verts for c in v]
    return _Shape(el, flat, [i for f in faces for i in f])
