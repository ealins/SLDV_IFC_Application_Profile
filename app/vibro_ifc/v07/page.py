"""Streamlit page: records, optional IFC match and 3D view for profile v0.7."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import streamlit as st

from vibro_ifc.v07 import attributes as attrs, context as ctxmod, manifest as mf, pipeline, viewdata

COLUMNS_HELP = "One Polytec TXT file per scan point. The files are not modified."


def _context_input(form_file, source: str) -> tuple[dict | None, str | None]:
    """Return (context, error).  The JSON box is editable: a change makes the build out of date (consistency check)."""
    if source == "From the lab form (.docx)" and form_file is not None:
        from vibro_ifc import lab_form

        base = ctxmod.from_form(lab_form.read_form(form_file.getvalue()))
    else:
        base = ctxmod.empty_context()
    key = "v07_ctx_" + source + (form_file.name if form_file is not None else "")
    text = st.text_area("Laboratory context (editable JSON)", value=json.dumps(base, indent=2, ensure_ascii=False), height=220, key=key)
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"The context is not valid JSON: {exc}"


def _consistency(state: dict | None, txt: dict, ctx: dict | None, ifc_name, ifc_bytes) -> bool:
    """Compare the inputs with the last build; True when they differ (the results shown are then from the last build)."""
    if not state or ctx is None:
        return False
    res = mf.check(state["result"]["manifest"], txt, ctx, ifc_name, ifc_bytes)
    if res["stale"]:
        st.warning(res["note"])
        st.dataframe(pd.DataFrame(res["rows"]), use_container_width=True, hide_index=True)
    else:
        st.success(res["note"])
    return bool(res["stale"])


def _wall_label(m: dict, hit: bool, ifc_class: str) -> tuple[str, list[float]]:
    v = m["verts"]
    lo, hi = v.min(0), v.max(0)
    ext = (hi - lo).tolist()
    text = (f"<b>{m['name']}</b><br>{ifc_class}<br>GlobalId {m['guid']}<br>Length {ext[0]:.3f} m<br>Breadth (thickness) {ext[1]:.3f} m<br>Height {ext[2]:.3f} m"
            + ("<br><b>locked element</b>" if hit else ""))
    return text, ext


def _box_traces(lo, hi, color: str, width: int, dash: str = "solid", labels: bool = True, ext=None, prefix: str = ""):
    import plotly.graph_objects as go

    c = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    edges = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
    ex, ey, ez = [], [], []
    for a_, b_ in edges:
        ex += [c[a_][0], c[b_][0], None]; ey += [c[a_][1], c[b_][1], None]; ez += [c[a_][2], c[b_][2], None]
    out = [go.Scatter3d(x=ex, y=ey, z=ez, mode="lines", line=dict(color=color, width=width, dash=dash), hoverinfo="skip", showlegend=False)]
    if labels:
        e = ext if ext is not None else [hi[i] - lo[i] for i in range(3)]
        mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
        out.append(go.Scatter3d(x=[mid[0], lo[0], lo[0]], y=[lo[1], mid[1], lo[1]], z=[lo[2], lo[2], mid[2]], mode="text",
                                text=[f"{prefix}Length {e[0]:.2f} m", f"{prefix}Breadth {e[1] * 1000:.0f} mm", f"{prefix}Height {e[2]:.2f} m"],
                                textfont=dict(size=13, color=color), hoverinfo="skip", showlegend=False))
    return out


def _idw(xz: np.ndarray, grid: int = 60, power: float = 2.0, nb: int = 6, cutoff: float = 2.5):
    """Inverse distance weighting on a grid over the face, as in the earlier viewer (and the Blender add-on): k nearest points, weight 1/d^power,
    cells further than cutoff x the median nearest-point spacing from any point are left empty. Geometry only, so it is built once per data set."""
    n = len(xz)
    if n < 3:
        return None
    d = np.linalg.norm(xz[:, None, :] - xz[None, :, :], axis=2)
    np.fill_diagonal(d, np.inf)
    spacing = float(np.median(d.min(axis=1)))
    if not np.isfinite(spacing) or spacing <= 0:
        return None
    pad = cutoff * spacing
    gx = np.linspace(xz[:, 0].min() - pad, xz[:, 0].max() + pad, grid)
    gz = np.linspace(xz[:, 1].min() - pad, xz[:, 1].max() + pad, grid)
    X, Z = np.meshgrid(gx, gz)
    cells = np.c_[X.ravel(), Z.ravel()]
    dc = np.linalg.norm(cells[:, None, :] - xz[None, :, :], axis=2)
    live = dc.min(axis=1) <= pad
    k = min(nb, n)
    idx = np.argsort(dc, axis=1)[:, :k]
    dd = np.take_along_axis(dc, idx, axis=1)
    w = 1.0 / np.maximum(dd, 1e-9) ** power
    w /= w.sum(axis=1, keepdims=True)
    node = -np.ones(len(cells), int)
    node[live] = np.arange(live.sum())
    faces = []
    for r in range(grid - 1):
        for c in range(grid - 1):
            q = [node[r * grid + c], node[r * grid + c + 1], node[(r + 1) * grid + c], node[(r + 1) * grid + c + 1]]
            if min(q) >= 0:
                faces += [[q[0], q[1], q[2]], [q[1], q[3], q[2]]]
    if not faces:
        return None
    return {"xz": cells[live], "idx": idx[live], "w": w[live], "faces": np.array(faces), "spacing": spacing, "cutoff": pad, "cells": int(live.sum())}


def _peaks(freq, y, f_from: float, f_to: float, n: int = 5) -> list[tuple[float, float]]:
    """Strongest local maxima of a spectrum inside the range: (frequency, level)."""
    freq, y = np.asarray(freq, float), np.asarray(y, float)
    m = (freq >= f_from) & (freq <= f_to)
    f, v = freq[m], y[m]
    if len(v) < 3:
        return []
    loc = np.where((v[1:-1] > v[:-2]) & (v[1:-1] >= v[2:]))[0] + 1
    top = sorted(loc, key=lambda i: -v[i])[:n]
    return [(float(f[i]), float(v[i])) for i in top]


def _num_of(text: str) -> float | None:
    import re as _re
    m = _re.search(r"[-+]?\d+(?:[.,]\d+)?", str(text or ""))
    return float(m.group(0).replace(",", ".")) if m else None


def _box_mesh(lo, hi, color, opacity, hover, name):
    import plotly.graph_objects as go
    x = [lo[0], hi[0], hi[0], lo[0], lo[0], hi[0], hi[0], lo[0]]
    y = [lo[1], lo[1], hi[1], hi[1], lo[1], lo[1], hi[1], hi[1]]
    z = [lo[2], lo[2], lo[2], lo[2], hi[2], hi[2], hi[2], hi[2]]
    i = [0, 0, 4, 4, 0, 0, 3, 3, 0, 0, 1, 1]
    j = [1, 2, 5, 6, 1, 5, 2, 6, 3, 7, 2, 6]
    k = [2, 3, 6, 7, 5, 4, 6, 7, 7, 4, 6, 5]
    return go.Mesh3d(x=x, y=y, z=z, i=i, j=j, k=k, color=color, opacity=opacity, flatshading=True, hoverinfo="text", hovertext=hover, name=name, showlegend=False)


def _rows_text(rows: list[dict]) -> str:
    return "<br>".join(f"{r['Attribute']}: {r['Value']}" + (f"  [{r['Level']}]" if r.get("Level") else "") for r in rows)


def _lab_traces(view, lo, hi) -> list:
    """Context of the test around the wall: the receiving room (scanned side) and the sender room, drawn as tinted floors
    with a light outline, and markers for the classes of the record (as in the Overview of the Attributes block); hover
    shows what the record states (attribute, value, level M/R/O). Room depths follow the stated volumes; widths and
    heights are assumed, and the markers stand for record content, not for positions."""
    import plotly.graph_objects as go

    out = []
    note = "<i>Schematic: the record states the volume, not the room shape.</i>"
    w0, w1 = lo[0] - 0.5, hi[0] + 0.5
    height = max(hi[2] - lo[2] + 0.3, 3.0)
    width = w1 - w0
    z0 = lo[2]

    def depth(row, default):
        v = _num_of(row["Value"]) if row else None
        return max(1.5, min(12.0, v / (width * height))) if v else default

    rooms = view.rooms()
    recv = next((r for r in rooms if "receiv" in r["Attribute"].lower() or "empfang" in r["Attribute"].lower()), rooms[1] if len(rooms) > 1 else None)
    send = next((r for r in rooms if r is not recv), None)
    d_r, d_s = depth(recv, 3.5), depth(send, 4.5)
    for label, row, a, b, col in (("Receiving room (scanned side)", recv, (w0, lo[1] - d_r, z0), (w1, lo[1], z0 + height), "#4da3ff"),
                                  ("Sender room", send, (w0, hi[1], z0), (w1, hi[1] + d_s, z0 + height), "#c08cff")):
        hover = (f"<b>{row['Attribute'] if row else label}</b><br>class Room (sosa:FeatureOfInterest)<br>volume: {row['Value'] if row else 'not stated'}"
                 + (f"  [{row['Level']}]" if row and row.get("Level") else "") + f"<br>{label}<br>{note}")
        xs, ys, zs = [], [], []
        for (p0, p1) in (((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0))):
            for c in (p0, p1):
                xs.append(a[0] if c[0] == 0 else b[0]); ys.append(a[1] if c[1] == 0 else b[1]); zs.append(a[2])
            xs.append(None); ys.append(None); zs.append(None)
        out.append(go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", line=dict(color=col, width=1), hoverinfo="skip", showlegend=False, opacity=0.5))
        out.append(go.Mesh3d(x=[a[0], b[0], b[0], a[0]], y=[a[1], a[1], b[1], b[1]], z=[a[2]] * 4, i=[0, 0], j=[1, 2], k=[2, 3],
                             color=col, opacity=0.10, hoverinfo="text", hovertext=hover, name=label, showlegend=False))

    # markers for the classes of the record, like the conditions marker
    ex = view.excitation_conditions()
    exc = [r for r in ex if r["Attribute"].lower().startswith("excitation")]
    cond = [r for r in ex if r not in exc]
    zt = hi[2] + 0.3                      # markers stand in a row above the wall
    mid = lo[1]
    front, back = lo[1] - 0.6, hi[1] + 0.6
    xs_ = np.linspace(lo[0] + 0.3, hi[0] - 0.3, 7)
    marks = [("Campaign record", "dcat:DatasetSeries", view.metadata_record(), (xs_[0], mid, zt), "#e8f0fa"),
             ("Producing activity", "prov:Activity", view.activity(), (xs_[1], mid, zt), "#e8f0fa"),
             ("Procedure", "m4i:Method", view.method(), (xs_[2], mid, zt), "#e8f0fa"),
             ("Specimen", "sosa:Sample", view.specimen(), (xs_[3], mid, zt), "#e8f0fa"),
             ("Sensors", "sosa:Sensor", view.sensors(), (xs_[4], front, zt), "#4da3ff"),
             ("Conditions", "sosa:Observation", cond, (xs_[5], front, zt), "#62D6C8"),
             ("Excitation", "sosa:Actuation", exc, (xs_[6], back, zt), "#ffb347")]
    for name, cls, rows, pos, col in marks:
        if not rows:
            continue
        hover = f"<b>{name}</b><br>class {cls}<br>" + _rows_text(rows[:12]) + (f"<br>… {len(rows) - 12} more in the Attributes block" if len(rows) > 12 else "")
        out.append(go.Scatter3d(x=[pos[0]], y=[pos[1]], z=[pos[2]], mode="markers+text", marker=dict(size=5, color=col, symbol="diamond", line=dict(width=1, color="#08131F")),
                                text=[name], textposition="top center", textfont=dict(color=col, size=10), hoverinfo="text", hovertext=hover, showlegend=False))
    return out

def _figure(result: dict, ifc_bytes: bytes | None, channel: str, f_from: float, f_to: float, frames: int = 120, fixed_scale: bool = False, seconds: float = 20.0, lines: bool = False, display: str = "Measured points", sel: int | None = None, show: str = "all", curve: str | None = None, axis: str = "log", manual: tuple | None = None, open_hz: float | None = None, setting: bool = False):
    """3D scene (walls, points) over a spectrum panel; the sweep over frequency runs in the browser as animation frames."""
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    from vibro_ifc.v07.records import point_name

    points = result["points"]
    match = result["match"]
    test = result["test"]
    fig = make_subplots(rows=2, cols=1, specs=[[{"type": "scene"}], [{"type": "xy"}]], row_heights=[0.74, 0.26], vertical_spacing=0.06)
    chosen = match["chosen"] if match and match["chosen"] else None
    if ifc_bytes is not None:
        meshes = viewdata.wall_meshes(ifc_bytes, match["ifc_class"] if match else "IfcWall")
        if not meshes:                      # no element of the matched class: draw what the model holds so the wall is never invisible
            meshes = viewdata.wall_meshes(ifc_bytes, "IfcElement")
        for m in meshes:
            v, f = m["verts"], m["faces"]
            hit = chosen is not None and m["guid"] == chosen["guid"]
            text, ext = _wall_label(m, hit, match["ifc_class"] if match else "IfcWall")
            fig.add_trace(go.Mesh3d(x=v[:, 0], y=v[:, 1], z=v[:, 2], i=f[:, 0], j=f[:, 1], k=f[:, 2], opacity=0.35 if hit else 0.25, color="#2b6fd6" if hit else "#aeb8c4",
                                    name=m["name"], hoverinfo="text", hovertext=text, showlegend=False, flatshading=True))
            for t in _box_traces(v.min(0), v.max(0), "#4da3ff" if hit else "#8a96a3", 4 if hit else 1, labels=hit, ext=ext):
                fig.add_trace(t)
    if match:
        drawn = ifc_bytes is not None and chosen is not None and any(m["guid"] == chosen["guid"] for m in viewdata.wall_meshes(ifc_bytes, match["ifc_class"]))
        if chosen is not None and not drawn:                       # e.g. an assembly: no mesh of its own, so draw its extent
            lo, hi = chosen["lo"], chosen["hi"]
            for t in _box_traces(lo, hi, "#4da3ff", 4, labels=True, ext=[hi[i] - lo[i] for i in range(3)]):
                fig.add_trace(t)
        elif chosen is None:
            grp = next((c for c in match["candidates"] if c["kind"] == "layer_group" and c["passes"]), None)
            if grp:
                for t in _box_traces(grp["lo"], grp["hi"], "#ffb347", 4, dash="dash", labels=True, ext=[grp["hi"][i] - grp["lo"][i] for i in range(3)], prefix="Layer stack: "):
                    fig.add_trace(t)
    sp = (result["context"].get("specimen") or {})
    if chosen is None and not (match and any(c["kind"] == "layer_group" and c["passes"] for c in match["candidates"])) and all(sp.get(k) for k in ("width_m", "thickness_m", "height_m")):
        # no element locked (or no IFC): outline of the specimen from the lab form, placed at the origin as the registration hypothesis assumes
        for t in _box_traces([0, 0, 0], [sp["width_m"], sp["thickness_m"], sp["height_m"]], "#ffb347", 3, dash="dash", prefix="Specimen (lab form) "):
            fig.add_trace(t)
    if match:
        xyz = pd.DataFrame(match["ifc_xyz"], columns=["x", "y", "z"])
        pos = chosen["position"] if chosen else None
        on = pos["on_face"] if pos else [True] * len(points)
    else:
        from vibro_ifc.v07.matcher import to_ifc
        reg = result["context"].get("registration") or {}
        xyz = pd.DataFrame(to_ifc(points, reg.get("mapping", "x,z,y")), columns=["x", "y", "z"])
        pos, on = None, [True] * len(points)
    freq = points[0].freq
    idx = [int(i) for i in viewdata.sweep_indices(freq, f_from, f_to, frames)]
    kk = None
    if open_hz is not None:
        kk = int(np.argmin(np.abs(np.asarray(freq, float) - open_hz)))
        idx = sorted(set(idx) | {kk})
    curve = curve or ("all" if lines else "selected")
    pos_of = {p.index: n for n, p in enumerate(points)}
    selpos = pos_of.get(sel) if sel is not None else None
    vis = [selpos] if (show == "selected" and selpos is not None) else list(range(len(points)))
    lev = np.array([p.levels_db()[channel] for p in points])          # points x frequencies
    linked = set(result["links"])
    names = [point_name(test, p.index) for p in points]
    view = attrs.View(result, result.get("graph") or __import__("vibro_ifc.v07.evaluate", fromlist=["x"]).graph_of(result))
    extra = [attrs.hover_lines(view, p.index) for p in points]

    noifc = not result["with_ifc"]
    frame_name = "wall" if noifc else "IFC"       # without an IFC the points are in the virtual wall frame

    def hover(k: int) -> list[str]:
        out = []
        for i in vis:
            p = points[i]
            t = (f"<b>{names[i]}</b><br>file {p.name}<br>laser x, y, z = {p.x:.3f}, {p.y:.3f}, {p.z:.3f} m<br>{frame_name} x, y, z = {xyz['x'][i]:.3f}, {xyz['y'][i]:.3f}, {xyz['z'][i]:.3f} m"
                 f"<br>{channel} level at {freq[k]:.0f} Hz: {lev[i, k]:.1f} dB re 1 m/s/N")
            if chosen:
                t += (f"<br>{pos['dist_mm'][i]} mm from the face plane; {'on the face' if on[i] else '<b>not on the face</b>'}"
                      f"<br>link: {'yes, to ' + chosen['guid'] if names[i] in linked else 'none'}")
            elif not noifc:
                t += "<br>link: none (no IFC element locked)"
            out.append(t + "<br>" + "<br>".join(extra[i]))
        return out

    gmin, gmax = float(lev[:, idx].min()), float(lev[:, idx].max())

    def marker(k: int) -> dict:
        lo, hi = manual or ((gmin, gmax) if fixed_scale else (float(lev[:, k].min()), float(lev[:, k].max())))
        base = 6 if display != "IDW estimate" else 4
        return dict(size=[13 if i == selpos else base for i in vis], color=lev[vis, k].tolist(), cmin=lo, cmax=hi, colorscale="Viridis", colorbar=dict(title="dB re 1 m/s/N", len=0.6, y=0.8),
                    line=dict(width=2, color=["#ff9f1c" if i == selpos else ("#000" if on[i] else "#d00") for i in vis]))

    k0 = kk if kk is not None else idx[0]
    sel_pts = [i for i, o in enumerate(on) if o]
    idw = _idw(xyz[["x", "z"]].to_numpy()[sel_pts]) if display != "Measured points" and len(sel_pts) >= 3 else None
    n_idw = None
    if idw is not None:
        plane = float(xyz["y"].to_numpy()[sel_pts].mean()) - 0.004          # just in front of the face, towards the viewer
        est = lambda k: (lev[sel_pts, k][idw["idx"]] * idw["w"]).sum(axis=1)
        lo0, hi0 = manual or ((gmin, gmax) if fixed_scale else (float(est(k0).min()), float(est(k0).max())))
        n_idw = len(fig.data)
        fig.add_trace(go.Mesh3d(x=idw["xz"][:, 0], y=np.full(len(idw["xz"]), plane), z=idw["xz"][:, 1], i=idw["faces"][:, 0], j=idw["faces"][:, 1], k=idw["faces"][:, 2], intensity=est(k0), intensitymode="vertex",
                                colorscale="Viridis", cmin=lo0, cmax=hi0, showscale=False, opacity=0.95, hoverinfo="skip", name="IDW estimate", showlegend=False), row=1, col=1)
    n_pts = len(fig.data)
    fig.add_trace(go.Scatter3d(x=xyz["x"].to_numpy()[vis], y=xyz["y"].to_numpy()[vis], z=xyz["z"].to_numpy()[vis], mode="markers+text", text=[f"P{points[i].index:03d}" for i in vis], textposition="top center", textfont=dict(size=9),
                               hovertext=hover(k0), hoverinfo="text", marker=marker(k0), name="points", showlegend=False), row=1, col=1)
    # spectrum: mean level over the points inside the face; thin lines for each point on request
    sel = [i for i, o in enumerate(on) if o] or list(range(len(points)))
    if curve == "all":
        for i in range(len(points)):
            fig.add_trace(go.Scatter(x=freq, y=lev[i], mode="lines", line=dict(width=0.6, color="rgba(150,150,150,0.5)"), hoverinfo="skip", showlegend=False), row=2, col=1)
    mean = lev[sel].mean(axis=0)
    fig.add_trace(go.Scatter(x=freq, y=mean, mode="lines", line=dict(width=2, color="#4da3ff"), name=f"mean of {len(sel)} point(s) on the face", hovertemplate="%{x:.0f} Hz: %{y:.1f} dB<extra></extra>"), row=2, col=1)
    if selpos is not None and curve != "hidden":
        fig.add_trace(go.Scatter(x=freq, y=lev[selpos], mode="lines", line=dict(width=2, color="#ff9f1c"), name=f"{names[selpos]} (selected)", hovertemplate="%{x:.0f} Hz: %{y:.1f} dB<extra></extra>"), row=2, col=1)
        pk = _peaks(freq, lev[selpos], f_from, f_to)
        if pk:
            fig.add_trace(go.Scatter(x=[a for a, _ in pk], y=[b for _, b in pk], mode="markers", marker=dict(symbol="diamond", size=9, color="#ff9f1c", line=dict(width=1, color="#000")),
                                     name="peaks", hovertemplate="peak %{x:.0f} Hz: %{y:.1f} dB<extra></extra>"), row=2, col=1)
    ylo, yhi = float(lev.min()), float(lev.max())
    n_cur = len(fig.data)
    fig.add_trace(go.Scatter(x=[freq[k0]] * 2, y=[ylo, yhi], mode="lines", line=dict(width=2, color="#ff6b6b"), hoverinfo="skip", showlegend=False), row=2, col=1)
    def frame(k):
        data, tr = [go.Scatter3d(marker=marker(k), hovertext=hover(k)), go.Scatter(x=[freq[k]] * 2, y=[ylo, yhi])], [n_pts, n_cur]
        if idw is not None:
            e = est(k)
            data.append(go.Mesh3d(intensity=e, cmin=manual[0] if manual else (gmin if fixed_scale else float(e.min())), cmax=manual[1] if manual else (gmax if fixed_scale else float(e.max()))))
            tr.append(n_idw)
        return go.Frame(name=f"{freq[k]:.0f}", traces=tr, data=data)

    frames_ = [frame(k) for k in idx]
    fig.frames = frames_
    dur = int(max(10, 1000 * seconds / max(1, len(idx))))
    scene_extra = {}
    if setting:
        if chosen is not None:
            wlo, whi = [float(v) for v in chosen["lo"]], [float(v) for v in chosen["hi"]]
        elif all(sp.get(k) for k in ("width_m", "thickness_m", "height_m")):
            wlo, whi = [0.0, 0.0, 0.0], [sp["width_m"], sp["thickness_m"], sp["height_m"]]
        else:
            arr = xyz.to_numpy()
            wlo, whi = [float(v) for v in arr.min(0)], [float(v) for v in arr.max(0) + [0, 0.2, 0]]
        for t in _lab_traces(view, wlo, whi):
            fig.add_trace(t, row=1, col=1)
        # keep the wall in focus: the rooms are cut at a short distance from it
        rx, ry, rz = [wlo[0] - 0.6, whi[0] + 0.6], [wlo[1] - 1.0, whi[1] + 1.0], [wlo[2] - 0.05, whi[2] + 0.7]
        span = [r[1] - r[0] for r in (rx, ry, rz)]
        scene_extra = dict(xaxis=dict(range=rx), yaxis=dict(range=ry), zaxis=dict(range=rz), aspectmode="manual",
                           aspectratio=dict(x=1.0, y=span[1] / span[0], z=span[2] / span[0]))
    fig.update_layout(
        height=930, margin=dict(l=0, r=0, t=10, b=150), hoverlabel=dict(align="left"), legend=dict(orientation="h", y=0.27),
        scene=dict(aspectmode="data", xaxis_title=("Wall x (m), width" if noifc else "IFC x (m)"), yaxis_title=("Wall y (m), thickness" if noifc else "IFC y (m)"), zaxis_title=("Wall z (m), height" if noifc else "IFC z (m)"), camera=dict(eye=dict(x=0.35, y=-1.6, z=0.45) if setting else dict(x=0.0, y=-2.1, z=0.35), up=dict(x=0, y=0, z=1))),
        xaxis=dict(type=axis, title="Frequency (Hz)", range=[np.log10(max(f_from, 1e-3)), np.log10(max(f_to, 1e-3))] if axis == "log" else [float(f_from), float(f_to)]), yaxis=dict(title=f"{channel} level (dB)"),
        updatemenus=[dict(type="buttons", direction="left", x=0.0, y=-0.13, xanchor="left", yanchor="top", pad=dict(t=6), showactive=False, buttons=[
            dict(label="Play sweep", method="animate", args=[None, dict(frame=dict(duration=dur, redraw=True), transition=dict(duration=0), fromcurrent=True, mode="immediate")]),
            dict(label="Pause", method="animate", args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate", transition=dict(duration=0))])])],
        sliders=[dict(active=idx.index(k0), x=0.18, len=0.8, y=-0.13, yanchor="top", pad=dict(t=6), currentvalue=dict(prefix="Frequency (Hz): "),
                      steps=[dict(label=f"{freq[k]:.0f}", method="animate", args=[[f"{freq[k]:.0f}"], dict(mode="immediate", frame=dict(duration=0, redraw=True), transition=dict(duration=0))]) for k in idx])])
    if scene_extra:
        fig.update_scenes(**scene_extra)
    return fig


def _layers_view(result: dict, ifc_bytes: bytes | None) -> None:
    """Wall build-up: the layers stated in the lab form, and those in the IFC for the locked element, side by side."""
    import plotly.graph_objects as go

    sp = result["context"].get("specimen") or {}
    rows = {"Lab form": sp.get("layers") or []}
    m = result["match"]
    if ifc_bytes is not None and m and m["chosen"]:
        rows["IFC (locked element)"] = viewdata.ifc_layers(ifc_bytes, m["chosen"]["guid"], min(m["chosen"]["extent_m"]) * 1000.0)
    if not any(rows.values()):
        st.caption("No wall layers stated in the lab form." if not result["with_ifc"] else "No wall layers stated (lab form) or modelled (IFC).")
        return
    fig = go.Figure()
    pal = ["#6c8ebf", "#d6b656", "#82b366", "#b85450", "#9673a6", "#8a96a3", "#d79b00"]
    for r, layers in rows.items():
        for j, ly in enumerate(layers):
            fig.add_trace(go.Bar(y=[r], x=[ly["thickness_mm"]], orientation="h", name=ly["title"], marker=dict(color=pal[j % len(pal)], line=dict(width=1, color="#222")),
                                 text=f"{ly['title']}<br>{ly['thickness_mm']:.0f} mm", textposition="inside", insidetextanchor="middle", hovertemplate=f"{ly['title']}: {ly['thickness_mm']:.1f} mm<extra>{r}</extra>", showlegend=False))
    fig.update_layout(barmode="stack", height=60 + 70 * len(rows), margin=dict(l=0, r=0, t=10, b=0), xaxis_title="Thickness (mm), front face to back face")
    st.plotly_chart(fig, use_container_width=True)
    tot = {r: sum(x["thickness_mm"] for x in ly) for r, ly in rows.items() if ly}
    note = "; ".join(f"{r}: {v:.0f} mm in total" for r, v in tot.items())
    if sp.get("thickness_m"):
        note += f"; specimen thickness {sp['thickness_m'] * 1000:.0f} mm"
    st.caption(note + ". Layer order is as listed in the source; it is not checked against which face was scanned.")


def _evaluation_view(result: dict, state: dict) -> None:
    """Three checks of the profile on this build: conformance (SHACL), fitness (competency questions) and change detection."""
    from vibro_ifc.v07 import evaluate as ev

    icon = {"PASS": "✅", "DECLARED": "🟡", "FAIL": "❌", "N/A": "➖"}
    st.caption("The profile is evaluated on its own requirements: records conform to the shapes, answer the competency questions of S1.5, and a change in an input is flagged. "
               "Questions that need an IFC are not applicable when the build has none.")
    conf = ev.conformance(result)
    st.markdown(f"**1. Conformance (SHACL, S3)** {icon[conf['status']]} {conf['detail']}")
    cqs = ev.run_cqs(result)
    n = lambda k: sum(1 for c in cqs if c["Status"] == k)
    st.markdown(f"**2. Fitness (competency questions as SPARQL, S1.5)** {n('PASS')} met, {n('DECLARED')} met with a declared absence, {n('FAIL')} not met, {n('N/A')} not applicable")
    st.dataframe(pd.DataFrame([{**{"": icon[c["Status"]]}, **{k: v for k, v in c.items() if k != "table"}} for c in cqs]), use_container_width=True, hide_index=True)
    pick = st.selectbox("Show the answer of", [c["CQ"] for c in cqs])
    cq = next(c for c in cqs if c["CQ"] == pick)
    with st.expander("SPARQL query and answer", expanded=False):
        st.code(next(q["query"] for q in ev.load_cqs() if q["cq"] == pick), language="sparql")
        st.dataframe(pd.DataFrame(cq["table"]) if cq["table"] else pd.DataFrame([{"answer": "none"}]), use_container_width=True, hide_index=True)
    st.markdown("**3. Change detection (consistency manifest)**")
    if st.button("Run the change scenarios"):
        inp = state["inputs"]
        with st.spinner("Changing one input at a time on copies..."):
            st.session_state["v07_changes"] = ev.change_scenarios(result, inp["txt"], inp["ctx"], inp["ifc_name"], state["ifc_bytes"])
    rows = st.session_state.get("v07_changes")
    if rows:
        st.dataframe(pd.DataFrame([{"": icon.get(r["Status"], ""), **r} for r in rows]), use_container_width=True, hide_index=True)
    import json as _json
    report = {"conformance": conf, "competency_questions": [{k: v for k, v in c.items()} for c in cqs], "change_scenarios": rows or []}
    st.download_button("Download the evaluation report (JSON)", _json.dumps(report, indent=1, default=str), file_name="vibro_v07_evaluation.json", mime="application/json")


def _attribute_explorer(result: dict) -> None:
    """The attributes of the records as plain rows, arranged by the classes of the domain model (S2). Level: M mandatory, R recommended, O optional."""
    st.markdown("**Attributes**")
    c1, c2 = st.columns([1, 2])
    opts = [p.index for p in result["points"]]
    cur = st.session_state.get("v07_pt", opts[0])
    cur = cur if cur in opts else opts[0]
    c1.markdown(f"Point: **P{cur:03d}**")
    c1.caption("Chosen in the point selector above the 3D view.")
    path = c2.selectbox("Class (S2 dependency tree)", attrs.HIERARCHY)
    view = attrs.View(result, result.get("graph") or __import__("vibro_ifc.v07.evaluate", fromlist=["x"]).graph_of(result))
    rows = attrs.rows_for(view, path, cur)
    df = pd.DataFrame(rows)
    cols = [c for c in ("Class", "Attribute", "Vocabulary", "Property", "Value", "Level", "State") if c in df.columns]
    terms = attrs.class_terms(path)
    name = path.rsplit(" > ", 1)[-1]
    info = ([f"Depends on: {attrs.depends_on(path)}"] if attrs.depends_on(path) else []) + ([f"Vocabulary class {terms} selected for {name}"] if terms else [])
    if info:
        c2.markdown("  \n".join(info))
    used = [v for v in dict.fromkeys(df["Vocabulary"]) if v] if "Vocabulary" in df.columns else []
    if used:
        c2.caption("Vocabularies used for the attributes below: " + ", ".join(used) + ". The vocabulary class is the class the profile takes for this S2 class; its attributes can come from other vocabularies, for example the link to the producing activity is a PROV-O property.")
    st.dataframe(df[cols], use_container_width=True, hide_index=True, height=min(60 + 35 * len(df), 520))
    st.caption("Vocabulary and Property name the vocabulary term that carries the attribute, for example PROV-O: prov:wasGeneratedBy. Level is from the description set (S3): M mandatory, R recommended, O optional. State: present, declared absent (a field the record declares absent) or missing.")


@st.cache_data(show_spinner=False)
def _classes(ifc_bytes: bytes) -> dict:
    return viewdata.ifc_classes(ifc_bytes)


def _guide() -> None:
    """A short guide to the level (dB) shown in the 3D view and the spectrum."""
    st.markdown("### How the level in dB is calculated")
    st.markdown("**1. What the file gives.** Each scan point is one file. At every frequency *f* it holds, for the directions X, Y and Z, the real part and the imaginary part of the "
                "frequency response *H*: the velocity divided by the force, in m/s per N (the file header reads \"H1 Geschwindigkeit / Kraft\"). *H* is given by the measurement; nothing is computed to obtain it.")
    st.markdown("**2. Magnitude per direction.** The length of the complex value, for each direction *c* (X, Y or Z):")
    st.latex(r"|H_c(f)| = \sqrt{\mathrm{Re}_c(f)^2 + \mathrm{Im}_c(f)^2}")
    st.markdown("**3. All three directions (NORM).** The three magnitudes are combined like the length of a vector:")
    st.latex(r"|H_{\mathrm{NORM}}(f)| = \sqrt{|H_X(f)|^2 + |H_Y(f)|^2 + |H_Z(f)|^2}")
    st.markdown("**4. Level in decibels.** The magnitude is divided by a reference value and the result is turned into decibels (dB; 1 dB is a tenth of a bel). "
                "The factor is 20 because *H* is an amplitude (velocity per force), not a power:")
    st.latex(r"L_c(f) = 20 \cdot \log_{10}\!\left(\frac{|H_c(f)|}{H_{\mathrm{ref}}}\right)\ \mathrm{dB}\ \ (\mathrm{re}\ H_{\mathrm{ref}} = 1\ \mathrm{m/s/N})")
    st.markdown("*c* is X, Y, Z or NORM. \"re\" means \"relative to\": the level is stated relative to the reference 1 m/s per N, written **dB re 1 m/s/N**. "
                "The decibel has no physical unit, so the reference must always be written with the level.")
    st.markdown("**Reading the number**")
    st.table(pd.DataFrame({"Magnitude |H|": ["1 m/s/N", "0.1 m/s/N", "0.01 m/s/N", "0.001 m/s/N"], "Level": ["0 dB", "-20 dB", "-40 dB", "-60 dB"]}))
    st.markdown("A value ten times smaller is 20 dB lower. The measured values are far below 1 m/s/N, so the levels are negative.")
    st.markdown("**What the plots show**")
    st.markdown("- **Colour of a point in the 3D view:** the level of that point at the chosen frequency, for the selected component (NORM, X, Y or Z).\n"
                "- **Orange curve:** the level of the selected point over all frequencies; diamonds mark its peaks.\n"
                "- **Blue curve:** the mean of the dB values of the points on the face at each frequency. It is a mean of levels, not the level of the mean magnitude.\n"
                "- **Red line:** the frequency shown in the 3D view; it moves with the sweep or the frequency slider.")
    st.caption("Source: the definition of a level in dB (20 lg of an amplitude ratio, with the reference stated) is in the NIST Guide to the SI, section 8.7. "
               "A frequency response function is the ratio of two spectra (Di Maio et al., 2021, pp. 4-5). The reference 1 m/s/N is the choice made in this app.")


def render() -> None:
    st.title("Profile v0.7: records, match and view")
    st.caption("Measurement files and the laboratory context give the campaign record and one record per point. With an IFC, the matcher finds the element, locks its GlobalId and writes the links. "
               "Without an IFC the records are complete on their own. M, R and O are the rule in both cases.")
    with_ifc = st.radio("Mode", ["With IFC (match and link)", "Without IFC (records only)"], horizontal=True) == "With IFC (match and link)"
    txt_files = st.file_uploader("Polytec TXT files (one per scan point)", type=["txt"], accept_multiple_files=True, help=COLUMNS_HELP)
    ifc_file = st.file_uploader("IFC model", type=["ifc"]) if with_ifc else None
    source = st.radio("Context", ["From the lab form (.docx)", "Empty (fill in below)"], horizontal=True)
    form_file = st.file_uploader("Lab form (.docx)", type=["docx"]) if source == "From the lab form (.docx)" else None
    ctx, err = _context_input(form_file, source)
    if err:
        st.error(err)
    if with_ifc and ifc_file is not None and ctx is not None:
        classes = _classes(ifc_file.getvalue())
        if classes:
            want = (ctx.get("specimen") or {}).get("ifc_class")
            pref = next((c for c in ["IfcWall", "IfcWallStandardCase", "IfcCurtainWall", "IfcPlate", "IfcCovering", "IfcSlab", "IfcBuildingElementProxy"] if c in classes), next(iter(classes)))
            names = list(classes)
            default = names.index(want) if want in classes else names.index(pref)
            pick = st.selectbox("IFC element class to match", names, index=default, format_func=lambda c: f"{c} ({classes[c]})",
                                help="The matcher looks for the wall among elements of this class. The lab form or context names a class; if the model has none of it, choose the class the wall is modelled as.")
            if want and want not in classes:
                st.warning(f"The context asks for {want}, but the model has none. Using {pick}.")
            ctx = {**ctx, "specimen": {**(ctx.get("specimen") or {}), "ifc_class": pick}}
        else:
            st.warning("The IFC holds no building element with a shape.")
    use_cm = False
    if with_ifc:
        use_cm = st.checkbox("Use the context match to break a tie", False, help="The geometric gate (size and position) is unchanged. If several elements pass it, the one that agrees with most of the record and context is linked, if it is unique. "
                             "Without this, several passing elements leave the link to a person. The context match is always reported either way.")
        if ctx is not None:
            ctx = {**ctx, "registration": {**(ctx.get("registration") or {}), "use_context_match": use_cm}}
    txt = {f.name: f.getvalue() for f in txt_files}
    ifc_bytes = ifc_file.getvalue() if ifc_file is not None else None
    ifc_name = ifc_file.name if ifc_file is not None else None

    if st.button("Build", type="primary", disabled=not (txt and ctx is not None)):
        with st.spinner("Reading the files, building the records and checking them..."):
            try:
                result = pipeline.run(txt, ctx, ifc_name, ifc_bytes)
            except pipeline.PipelineError as exc:
                st.error(str(exc))
                return
        st.session_state["v07"] = {"result": result, "ifc_bytes": ifc_bytes, "zip": pipeline.to_zip(result), "inputs": {"txt": dict(txt), "ctx": ctx, "ifc_name": ifc_name}}

    state = st.session_state.get("v07")
    stale = _consistency(state, txt, ctx, ifc_name, ifc_bytes)
    if not state:
        return
    result, saved_ifc = state["result"], state["ifc_bytes"]
    built_with = f"IFC {state['inputs']['ifc_name']}" if state["inputs"].get("ifc_name") else "no IFC (virtual wall)"
    if stale:
        st.error(f"The results below are from the last build ({built_with}), not from the inputs above. The checks and the 3D view belong to that build. Press Build to update them.")
    else:
        st.caption(f"Results of the last build: {built_with}.")
    val, match = result["validation"], result["match"]
    fit = val.get("fit")
    frame = val.get("frame")
    a, b, c, d, e, f6 = st.columns(6)
    a.metric("Point records", len(result["points"]))
    b.metric("Violations (M)", val["counts"]["Violation"])
    c.metric("Warnings (R)", val["counts"]["Warning"])
    d.metric("Declared absent", val["counts"]["declared"])
    e.metric("Links", (len(result["links"]) - (1 if "specimen_association" in result["links"] else 0)) if result["with_ifc"] else "n/a (no IFC)")
    if result["with_ifc"]:
        f6.metric("IFC fit", (f"{fit['severity']}: {fit['category']}" if fit else "Belongs"), help="Does the IFC belong to this record? A result of the matcher (outside the profile): Violation when nothing in the model can be the specimen (class, size or position), Warning when a person has to decide.")
    elif frame:
        f6.metric("Frame fit", f"{frame['inside']}/{frame['n_points']} inside" if frame["inside"] is not None else "not testable", help="Are the scan points inside the specimen box of the lab form under the stated axis mapping? A result of the matcher (outside the profile): Warning when too few points fit. It checks the axes only; the corner and a mirror are not determined.")
    if frame:
        (st.success if frame["status"] == "Consistent" else st.warning if frame["status"] == "Inconsistent" else st.info)(f"**Frame fit, {frame['status']}.** {frame['message']}")
    if fit:
        (st.error if fit["severity"] == "Violation" else st.warning)(f"**IFC fit, {fit['severity']} ({fit['category']}).** {fit['message']}" + (" The IFC does not belong to this record; no link is written." if fit["severity"] == "Violation" else ""))
    if result["excluded"]:
        st.warning("Files not used: " + "; ".join(f"{k}: {v}" for k, v in result["excluded"].items()))
    if result["with_ifc"]:
        t1, t2, t3, te, t4, tg = st.tabs(["3D view", "Match", "SHACL (M/R/O)", "Evaluation", "Records", "Guide"])
    else:                                         # a virtual wall has nothing to match: no Match tab
        t1, t3, te, t4, tg = st.tabs(["3D view", "SHACL (M/R/O)", "Evaluation", "Records", "Guide"])
        t2 = None
    with t1:
        f = result["points"][0].freq
        step = float(f[1] - f[0]) if len(f) > 1 else 1.0
        pts = result["points"]
        opts = [p.index for p in pts]
        if st.session_state.get("v07_pt") not in opts:
            st.session_state["v07_pt"] = opts[0]
        cpos = (match["chosen"]["position"]["on_face"] if match and match["chosen"] else None)
        def lab(ix: int) -> str:
            n = opts.index(ix)
            return f"P{ix:03d}  {pts[n].name}" + ("  (outside the face)" if cpos is not None and not cpos[n] else "")
        def step_pt(d: int) -> None:
            st.session_state["v07_pt"] = opts[(opts.index(st.session_state["v07_pt"]) + d) % len(opts)]
        slot = st.container()
        zoom = st.container()
        sel = st.session_state["v07_pt"]
        full = (float(f[0]), float(f[-1]))
        cur = st.session_state.get("v07_rng")
        if cur is None or cur[0] < full[0] or cur[1] > full[1]:
            st.session_state["v07_rng"] = full
        allv = np.array([p.levels_db()[st.session_state.get("v07_ch", "NORM")] for p in pts])
        x1, x2, x3, x4, x5 = st.columns(5)
        def zoom_by(factor: float) -> None:
            lo, hi = st.session_state["v07_rng"]
            mid, half = (lo + hi) / 2, max((hi - lo) / 2 * factor, step)
            new_lo = max(full[0], mid - half)
            new_hi = min(full[1], mid + half)
            new_lo = full[0] + round((new_lo - full[0]) / step) * step
            new_hi = full[0] + round((new_hi - full[0]) / step) * step
            if new_hi - new_lo >= step:
                st.session_state["v07_rng"] = (new_lo, new_hi)
        with zoom:
            z1, z2, z3, z4 = st.columns([8, 1, 1, 1])
            lo_hi = z1.slider("Frequency zoom (Hz): drag the two ends to zoom the spectrum; the sweep plays over this range", full[0], full[1], key="v07_rng", step=step)
            z2.button("Zoom in", on_click=zoom_by, args=(0.5,), help="Halve the frequency range around its centre.")
            z3.button("Zoom out", on_click=zoom_by, args=(2.0,), help="Double the frequency range around its centre.")
            z4.button("Full range", on_click=lambda: st.session_state.update(v07_rng=full), help="Reset the zoom to the whole measured range.")
        with x1.expander("Point", expanded=False):
            st.selectbox("Point", opts, key="v07_pt", format_func=lab)
            st.button("‹ Previous", on_click=step_pt, args=(-1,))
            st.button("Next ›", on_click=step_pt, args=(1,))
            show = "selected" if st.radio("Points shown", ["All points", "Selected only"]) == "Selected only" else "all"
            curve = {"The selected point": "selected", "All points": "all", "Hidden": "hidden"}[st.selectbox("Spectrum curves", ["The selected point", "All points", "Hidden"])]
        with x2.expander("Frequency", expanded=False):
            axis = st.radio("Frequency axis", ["log", "linear"], horizontal=True)
            n_sel = opts.index(sel)
            pk = _peaks(pts[n_sel].freq, allv[n_sel], lo_hi[0], lo_hi[1])
            choice = st.selectbox("Open at", ["Start of the range"] + [f"peak {a:.0f} Hz  ({b:.1f} dB)" for a, b in pk], help="Peaks of the selected point inside the sweep range. The view opens on that frequency; the sweep still plays over the whole range.")
            open_hz = pk[[f"peak {a:.0f} Hz  ({b:.1f} dB)" for a, b in pk].index(choice)][0] if choice != "Start of the range" else None
        with x3.expander("Colour", expanded=False):
            channel = st.selectbox("Component", ["NORM", "X", "Y", "Z"], key="v07_ch")
            scale = st.radio("Colour scale", ["Per frequency", "Fixed", "Manual"])
            fixed = scale == "Fixed"
            manual = None
            allv = np.array([p.levels_db()[channel] for p in pts])
            if scale == "Manual":
                mn = st.number_input("Min dB", value=float(np.floor(allv.min())), step=1.0)
                mx = st.number_input("Max dB", value=float(np.ceil(allv.max())), step=1.0)
                manual = (float(mn), float(mx)) if mx > mn else None
        with x4.expander("Sweep", expanded=False):
            frames = st.number_input("Frames", 10, 400, 120, 10, help="Number of frequencies shown in the sweep, spread evenly over the range.")
            seconds = st.number_input("Duration (s)", 2.0, 120.0, 20.0, 1.0)
        with x5.expander("Display", expanded=False):
            setting = st.checkbox("Test context", True,
                                  help="Receiving room on the scanned side and sender room behind the wall; the record classes (campaign record, producing activity, procedure, specimen, sensors, conditions, excitation) are markers above the wall. Hover for what the record states. "
                                       "The room depths follow the stated volumes; widths and heights are assumed. The markers stand for record content, not for positions.")
            display = st.radio("Display", ["Measured points", "IDW estimate", "Both"], index=2,
                               help="IDW estimate: the surface is interpolated from the measured points (inverse distance, 6 nearest points, power 2) and left empty far from any point. It is an estimate, not measured data.")
        with slot:
            if not result["with_ifc"]:
                st.info("Virtual wall (no IFC). The points are in the wall frame; the dashed box is the specimen outline from the lab form, drawn when the form gives its size. Choose \"With IFC\" above to match and link.")
            elif match and match["status"] == "locked":
                ch = match["chosen"]
                st.success(f"Linked: {len(result['links']) - (1 if 'specimen_association' in result['links'] else 0)} points to {ch['name']} ({ch['class']}, GlobalId {ch['guid']})"
                           + (", chosen by a person" if ch.get("by_person") else ", locked by the matcher") + ". The wall is drawn in blue with its length, breadth and height.")
            elif match and match["status"] == "layers":
                st.warning("The model holds the wall only as separate layer elements, so no single element can be locked. The layer stack fits the specimen (amber outline). Choose the element to link in the Match tab.")
            elif match:
                st.warning("No element is locked, so no link is drawn. The candidates and the reason are in the Match tab.")
            st.plotly_chart(_figure(result, saved_ifc, channel, lo_hi[0], lo_hi[1], int(frames), fixed, float(seconds), False, display, sel, show, curve, axis, manual, open_hz, setting), use_container_width=True,
                            config={"doubleClick": "reset+autosize", "displaylogo": False})
        _attribute_explorer(result)
        _layers_view(result, saved_ifc)
        if not result["with_ifc"]:
            st.caption("Virtual wall (no IFC). Hover a point for its record, position and level. The dashed box is the outline of the specimen from the lab form, placed with a corner at the origin as the frame hypothesis assumes; see the frame check. "
                       "Press Play sweep or drag the frequency slider; colour is the level of |H| (dB re 1 m/s/N) with a viridis scale, and the red line in the spectrum marks the frequency. The spectrum is the mean of the dB values of all points. The registration is a hypothesis and not validated.")
        else:
            st.caption("Hover a point for its record, position, level, distance to the face and link; hover the wall for its GlobalId, length, breadth and height. Press Play sweep or drag the frequency slider; colour is the level of |H| (dB re 1 m/s/N) with a viridis scale, and the red line in the spectrum marks the frequency. The spectrum is the mean of the dB values of the points on the face. Red outline: not on the face within the tolerance. The registration is a hypothesis and not validated.")
    if t2 is not None:
        with t2:
            if not match:
                st.info("Built without an IFC: no match was run and no link was written. The records stand alone.")
            else:
                msg = {"locked": "Exactly one element passes: its GlobalId is locked in the links." if not (match["chosen"] or {}).get("by_person") else "Element chosen by a person: its GlobalId is locked in the links.",
                       "ambiguous": "More than one element passes: no link written; a person chooses.",
                       "layers": "Only a stack of layer elements fits (no assembly or wall element in the model): no link written; a person chooses the element to link.",
                       "none": "No element passes: no link written; a person decides."}[match["status"]]
                (st.success if match["status"] == "locked" else st.warning)(msg)
                st.write(f"Mapping IFC (x, y, z) = laser ({match['mapping']}); position tolerance {match['tolerance_m'] * 1000:.0f} mm; relative dimension tolerance {match['dimension_tolerance']:.0%}; minimum share on the face {match['min_share']:.0%}.")
                st.dataframe(pd.DataFrame([{"Element": c["name"], "GlobalId": c["guid"], "Extent (m)": str(c["extent_m"]), "Dimensions fit": c["dimension_ok"], "Face": c["face"],
                                            "Points on face": f"{c['share']:.0%}", "Passes": c["passes"],
                                            "Context match": f"{c['context_match']['matched']} matched, {c['context_match']['unmatched']} unmatched, {c['context_match']['na']} n/a"} for c in match["candidates"]]), use_container_width=True, hide_index=True)
                labels = {f"{c['name']} ({c['guid'] or 'layer stack'})": c for c in match["candidates"]}
                if not labels:
                    st.warning(f"The model holds no usable {match['ifc_class']}. Choose another element class above (before Build).")
                first = next((k for k, c in labels.items() if match["chosen"] and c["guid"] == match["chosen"]["guid"]), next(iter(labels), None))
                sel = st.selectbox("Context match of", list(labels), index=list(labels).index(first)) if labels else None
                if sel is not None:
                    mark = {"matched": "✅ matched", "unmatched": "❌ unmatched", "n/a": "➖ not available"}
                    st.dataframe(pd.DataFrame([{"Check": x["check"], "Record / context": x["record_context"], "IFC": x["ifc"], "Result": mark[x["result"]], "Note": x["note"]} for x in labels[sel]["context_match"]["checks"]]),
                                 use_container_width=True, hide_index=True)
                st.caption("The context match reports which facts of the record and context agree with the element. It is written into the check result of each link. It never blocks a link unless the optional tie-break is used.")
                if match["skipped"]:
                    st.caption(f"{len(match['skipped'])} element(s) without usable geometry were skipped.")
                grp = next((c for c in match["candidates"] if c["kind"] == "layer_group"), None)
                if grp:
                    st.write("Layer stack: " + "; ".join(f"{x['name']} {x['thickness_mm']} mm" for x in grp["parts"]) + f". Together {grp['extent_m'][1] * 1000:.0f} mm thick.")
                if match["status"] != "locked" and state.get("inputs"):
                    opts = {f"{c['name']} ({c['guid']})": c["guid"] for c in match["candidates"] if c["guid"]} | {f"{x['name']} ({x['guid']})": x["guid"] for c in match["candidates"] if c["kind"] == "layer_group" for x in c["parts"]}
                    pick_el = st.selectbox("Element to link (a person decides)", list(opts))
                    if st.button("Link this element"):
                        inp = state["inputs"]
                        with st.spinner("Linking..."):
                            new = pipeline.run(inp["txt"], inp["ctx"], inp["ifc_name"], state["ifc_bytes"], lock_guid=opts[pick_el])
                        st.session_state["v07"] = {**state, "result": new, "zip": pipeline.to_zip(new)}
                        st.rerun()
    with t3:
        st.caption(f"Checked against: {result['validation'].get('profile', 'NFDI4Ing variant v0.7')}. Flat shapes derived from the NFDI4Ing profile; the file-layout shapes are applied next to it.")
        st.write(f"Shapes checked: {', '.join(val['groups'])}; nodes checked: {val['nodes_checked']}. M missing is a violation, R missing is a warning, O is not reported; a field declared absent or unresolved in the campaign record is shown as declared.")
        st.dataframe(pd.DataFrame(val["results"] or [{"severity": "none"}]), use_container_width=True, hide_index=True)
        if result["with_ifc"]:
            st.write("**IFC fit** (does the IFC belong to this record?). This is a result of the matcher, outside the SHACL shapes: the records stay valid, but no link is written when the model does not fit.")
            st.dataframe(pd.DataFrame([fit] if fit else [{"severity": "none", "category": "Belongs", "message": "Exactly one element passes the gate: class, size and position fit the record."}]), use_container_width=True, hide_index=True)
        if frame:
            st.write("**Frame fit** (are the points consistent with the specimen box of the lab form under the stated axes?). This is a result of the matcher, outside the SHACL shapes: a Warning does not fail a record. A pass says the axes are plausible; the corner and a mirror are not determined and the registration is not validated.")
            st.dataframe(pd.DataFrame([{k: frame[k] for k in ("status", "severity", "inside", "n_points", "mapping", "message")}]), use_container_width=True, hide_index=True)
            if frame["alternatives"]:
                st.caption("Points inside the box for each assignment of the laser axes to (width, thickness, height):")
                st.dataframe(pd.DataFrame(frame["alternatives"]), use_container_width=True, hide_index=True)
    with te:
        _evaluation_view(result, state)
    with t4:
        names = ["campaign"] + [n for n in result["docs"] if n != "campaign"] + [f"link: {n}" for n in result["links"]]
        pick = st.selectbox("Record", names)
        doc = result["docs"].get(pick) or result["links"].get(pick.replace("link: ", ""))
        st.json(doc, expanded=1)
    with tg:
        _guide()
    st.download_button("Download records, links, reports and manifest (zip)", state["zip"], file_name="vibro_v07_build.zip", mime="application/zip")
