"""Pipeline: measurement files + context (+ optional IFC) -> records, match, links, SHACL report, manifest.

Without an IFC the result is the campaign record and the point records only.  With an IFC the matcher finds
the element, locks its GlobalId, and the links are written beside the records.
"""
from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from rdflib import Graph

from vibro_ifc.v07 import link as linkmod, manifest as mf, matcher, records, shapes
from vibro_ifc.v07.reader import read_points


class PipelineError(Exception):
    """A reason the user can act on."""


def _graph(docs: list[dict]) -> Graph:
    g = Graph()
    for d in docs:
        g.parse(data=json.dumps(d), format="json-ld")
    return g


def run(txt_files: dict[str, bytes], ctx: dict[str, Any], ifc_name: str | None = None, ifc_bytes: bytes | None = None, *, with_context: bool = True, lock_guid: str | None = None) -> dict[str, Any]:
    if not txt_files:
        raise PipelineError("Add at least one TXT measurement file.")
    points, excluded = read_points(txt_files)
    if not points:
        raise PipelineError(f"None of the files could be read: {excluded}")
    built = records.build(ctx, points, with_context=with_context)
    docs: dict[str, dict] = {"campaign": built["campaign"], **{n: d for n, d in built["points"].items()}}
    match: dict[str, Any] | None = None
    link_docs: dict[str, dict] = {}
    ifc = None
    if ifc_bytes is not None:
        try:
            import ifcopenshell
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "model.ifc"
                path.write_bytes(ifc_bytes)
                ifc = ifcopenshell.open(str(path))
                match = matcher.match(ifc, points, ctx, lock_guid)
        except Exception as exc:
            raise PipelineError(f"The IFC could not be processed ({exc}).") from exc
        if match["status"] == "locked":
            link_docs = linkmod.build(match, ifc_name or "model.ifc", ifc_bytes, ctx, points, built["ids"], built["test"])
    graph = _graph(list(docs.values()) + list(link_docs.values()))
    validation = shapes.validate(graph, ctx.get("field_states"))
    # virtual wall only: without an IFC, do the points fit the lab-form box under the stated axes?  With an IFC the position check of the match
    # (points on the face of the element) is the test, and the lab-form box is not the wall shown in the view.  (matcher result, outside the shapes)
    validation["frame"] = matcher.frame_check(points, ctx) if ifc_bytes is None else None
    validation["fit"] = matcher.fit_check(match, ctx)         # does the IFC belong to the record? (matcher result, outside the shapes)
    elements = {match["chosen"]["guid"]: match["chosen"]["fingerprint"]} if match and match["chosen"] else {}
    all_docs = {**docs, **{f"link:{n}": d for n, d in link_docs.items()}}
    manifest = mf.build_manifest(txt_files, ctx, ifc_name, ifc_bytes, all_docs, elements)
    return {"test": built["test"], "points": points, "excluded": excluded, "docs": docs, "links": link_docs, "match": match, "validation": validation,
            "manifest": manifest, "ids": built["ids"], "with_ifc": ifc_bytes is not None, "with_context": with_context, "context": ctx, "graph": graph}


def to_zip(result: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("campaign.jsonld", json.dumps(result["docs"]["campaign"], indent=2, ensure_ascii=False))
        for name, doc in result["docs"].items():
            if name != "campaign":
                z.writestr(f"points/{name}.jsonld", json.dumps(doc, indent=2, ensure_ascii=False))
        for name, doc in result["links"].items():
            z.writestr(f"links/{name}.jsonld", json.dumps(doc, indent=2, ensure_ascii=False))
        if result["match"]:
            m = {k: v for k, v in result["match"].items() if k != "ifc_xyz"}
            z.writestr("match_report.json", json.dumps(m, indent=2, default=str))
        z.writestr("validation_report.json", json.dumps(result["validation"], indent=2))
        z.writestr("build_manifest.json", json.dumps(result["manifest"], indent=2))
    return buf.getvalue()
