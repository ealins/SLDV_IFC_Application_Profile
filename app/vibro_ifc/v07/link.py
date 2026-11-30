"""Links from measurements to the matched IFC element, written outside the measurement records.

A link holds the locked GlobalId, the state of the element at link time (digest of the model file and element fingerprint),
the position of the point in the IFC frame, the registration as numbers with its tolerances, and the check values.  The IFC is not modified.
"""
from __future__ import annotations

import datetime
import hashlib
from pathlib import Path
from typing import Any

from vibro_ifc.v07.constants import CONTEXT, SHA256, TOOL_AUTHOR, TOOL_NAME, TOOL_URL, TOOL_VERSION
from vibro_ifc.v07.records import point_name, slug


def _cs(node_id: str, value: str) -> dict:
    return {"@id": node_id, "@type": "spdx:Checksum", "spdx:algorithm": {"@id": SHA256}, "spdx:checksumValue": value}


def _var(node_id: str, title: str, value: float, unit: str) -> dict:
    """A named value with a unit (m4i:NumericalVariable); m4i:hasNumericalValue takes a decimal, double or float."""
    return {"@id": node_id, "@type": "m4i:NumericalVariable", "dct:title": title, "m4i:hasNumericalValue": float(value), "m4i:hasUnit": {"@id": unit}}


AXIS = {"x": 0, "y": 1, "z": 2}
FACE = {"front": 1.0, "back": 2.0}


def registration_parameters(proc_id: str, result: dict[str, Any]) -> list[dict]:
    """The registration as numbers: IFC = R * laser + t, with the nine entries of R, the three of t (m), the face checked and the tolerances."""
    order = [AXIS[a.strip().lower()] for a in result["mapping"].split(",")]
    t = list(result.get("translation") or [0.0, 0.0, 0.0])
    out = []
    for i in range(3):
        for j in range(3):
            out.append((f"Rotation r{i + 1}{j + 1}", 1.0 if order[i] == j else 0.0, "unit:UNITLESS"))
    out += [(f"Translation {a}", t[k], "unit:M") for k, a in enumerate("xyz")]
    out += [("Face checked (1 front, minimum y; 2 back, maximum y)", FACE[result["chosen"]["face"]], "unit:UNITLESS"),
            ("Tolerance of the position check", result["tolerance_m"], "unit:M"),
            ("Relative tolerance of the dimension check", result["dimension_tolerance"], "unit:UNITLESS"),
            ("Minimum share of points on the face", result["min_share"], "unit:UNITLESS")]
    return [_var(f"{proc_id}/parameter/{k}", title, v, u) for k, (title, v, u) in enumerate(out)]


def build(result: dict[str, Any], ifc_name: str, ifc_bytes: bytes, ctx: dict[str, Any], points, ids: dict[str, Any], test: str) -> dict[str, dict]:
    chosen = result["chosen"]
    guid = chosen["guid"]
    model_id = f"ex:model/{slug(Path(ifc_name).stem)}"
    model_frame = f"{CONTEXT['ex']}frame/model/{slug(Path(ifc_name).stem)}"
    model_sha = hashlib.sha256(ifc_bytes).hexdigest()
    el_id = f"ex:ifc/{guid}"
    element = {"@id": el_id, "@type": f"ifc:{chosen['class']}", "dct:identifier": guid, "dct:isPartOf": {"@id": model_id}}
    model = {"@id": model_id, "@type": "prov:Entity", "dcat:downloadURL": {"@id": f"file:{ifc_name}"}}
    now = datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()
    proc_id = f"ex:procedure/{test}/registration"
    p_nodes = registration_parameters(proc_id, result)
    proc = {"@id": proc_id, "@type": "m4i:Method", "m4i:hasParameter": [{"@id": n["@id"]} for n in p_nodes],
            "dct:description": ("Registration of the laser frame to the IFC frame (IFC = R laser + t) and check of the points against one face of the element; "
                                "the numbers are the parameters of this method. The registration is a hypothesis of the tool, not a surveyed registration.")}
    act_id = f"ex:activity/{test}/registration"
    act = {"@id": act_id, "@type": ["prov:Activity", "m4i:ProcessingStep"], "prov:endedAtTime": {"@value": now, "@type": "xsd:dateTime"}, "m4i:realizesMethod": {"@id": proc_id},
           "prov:wasAssociatedWith": [{"@id": "ex:agent/vibro_ifc_matcher", "@type": ["prov:SoftwareAgent", "schema:SoftwareApplication"], "rdfs:label": TOOL_NAME,
                                  "schema:softwareVersion": TOOL_VERSION, "schema:url": {"@id": TOOL_URL}, "dct:creator": {"@id": TOOL_AUTHOR}}]}
    n_pass = sum(1 for c in result["candidates"] if c["passes"])
    docs: dict[str, dict] = {}
    pos = chosen["position"]
    on = pos["on_face"]
    xyz = result["ifc_xyz"]
    for i, p in enumerate(points):
        if not on[i]:
            continue
        name = point_name(test, p.index)
        lid = f"ex:link/{name}"
        checks = [_var(f"{lid}/check/0", "Distance from the face plane", pos["dist_mm"][i] / 1000.0, "unit:M"),
                  _var(f"{lid}/check/1", "Distance beyond the element outline", pos["overshoot_mm"][i] / 1000.0, "unit:M"),
                  _var(f"{lid}/check/2", "Points of the record on the face", sum(on), "unit:UNITLESS"),
                  _var(f"{lid}/check/3", "Points of the record checked", len(on), "unit:UNITLESS"),
                  _var(f"{lid}/check/4", "Candidate elements passing", n_pass, "unit:UNITLESS")]
        who = "element chosen by a person" if chosen.get("by_person") else (
            "chosen as the best context match among several" if chosen.get("by_context") else "the only candidate that passed")
        x, y, z = (float(v) for v in xyz[i])
        state = {"@id": f"{lid}/state", "@type": "oa:State", "spdx:checksum": _cs(f"{lid}/state/checksum", model_sha),
                 "ex:elementFingerprint": _cs(f"{lid}/state/fingerprint", chosen["fingerprint"])}
        target = {"@id": f"{lid}/target", "@type": "oa:SpecificResource", "oa:hasSource": {"@id": el_id}, "oa:hasState": state}
        link = {"@id": lid, "@type": "oa:Annotation", "oa:hasBody": {"@id": ids["measurements"][p.index]}, "oa:hasTarget": target,
                "geo:hasGeometry": {"@id": f"{lid}/geometry", "@type": "geo:Geometry",
                                    "geo:asWKT": {"@value": f"<{model_frame}> POINT Z ({x:.6f} {y:.6f} {z:.6f})", "@type": "geo:wktLiteral"}},
                "ex:checkResult": [{"@id": c["@id"]} for c in checks],
                "dct:description": f"{who}; {chosen['context_match']['summary']}",
                "prov:wasGeneratedBy": {"@id": act_id}}
        docs[name] = {"@context": CONTEXT, "@graph": [link, element, model, act, proc] + p_nodes + checks}
    if ids.get("specimen"):
        docs["specimen_association"] = {"@context": CONTEXT, "@graph": [{"@id": ids["specimen"], "sosa:isSampleOf": {"@id": el_id}}, element, model]}
    return docs
