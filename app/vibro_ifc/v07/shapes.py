"""Validation of v0.7 records against the NFDI4Ing variant of the profile.

Master: profile/v0.7/shapes_nfdi4ing.ttl (NFDI4Ing-style SHACL, named shapes).  Checks use the flat shapes derived from it,
profile/v0.7/shapes_flat_validation.ttl (one result per field at its own level; the file-layout shapes and the reused SPDX
Checksum constraints are included).  The table profile/v0.7/property_levels.csv lists each property with its level and its group
(core, lab, association; only the groups whose nodes are present are checked); the levels are also shown in the attribute tables.
M = mandatory (Violation), R = recommended (Warning), O = optional (Info). An R row may be declared absent or unresolved in the
campaign record (ex:fieldState); such a result is reported as declared and is not a warning (FR-7)."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from rdflib import Graph, Namespace, RDF, URIRef

from vibro_ifc.v07.constants import compact, expand

SH = Namespace("http://www.w3.org/ns/shacl#")
TABLE = Path(__file__).resolve().parents[2] / "profile" / "v0.7" / "property_levels.csv"
FLAT = Path(__file__).resolve().parents[2] / "profile" / "v0.7" / "shapes_flat_validation.ttl"
PROFILE = "NFDI4Ing variant v0.7 (shapes_nfdi4ing.ttl)"
_FLAT_CACHE: list[Graph] = []


def read_table(path: Path = TABLE) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------------- roles

def _types(g: Graph, node) -> set[str]:
    return {compact(str(t)) for t in g.objects(node, RDF.type)}


def infer_roles(data: Graph) -> dict[Any, str]:
    """Map each node of a record graph to the shape that describes it."""
    roles: dict[Any, str] = {}
    for node in set(data.subjects()):
        if not isinstance(node, URIRef):
            continue
        t = _types(data, node)
        if "dcat:DatasetSeries" in t:
            roles[node] = "Campaign"
        elif "dcat:Dataset" in t:
            roles[node] = "Measurement"
        elif "dcat:Distribution" in t:
            roles[node] = "DataFile"
        elif "sosa:Sample" in t:
            roles[node] = "Specimen"
        elif "sosa:FeatureOfInterest" in t:
            roles[node] = "Room"
        elif "sosa:Actuation" in t:
            roles[node] = "Excitation"
        elif "sosa:Observation" in t:
            roles[node] = "Condition"
        elif "sosa:Sensor" in t:
            roles[node] = "Sensor"
        elif "prov:SoftwareAgent" in t:
            roles[node] = "SoftwareAgent"
        elif "m4i:Method" in t:
            roles[node] = "Procedure"
        elif "m4i:NumericalVariable" in t:
            roles[node] = "Parameter"
        elif "oa:Annotation" in t:
            roles[node] = "Link"
        elif "oa:State" in t:
            roles[node] = "State"
        elif "oa:SpecificResource" in t:
            roles[node] = "Target"
        elif "csvw:Dialect" in t:
            roles[node] = "Dialect"
        elif "csvw:Schema" in t:
            roles[node] = "Schema"
        elif "spdx:Checksum" in t:
            roles[node] = "Checksum"
        elif "geo:Geometry" in t:
            roles[node] = "Geometry"
        elif "qudt:QuantityValue" in t:
            roles[node] = "QuantityOfKind" if (node, URIRef(expand("qudt:hasQuantityKind")), None) in data else "Quantity"
    P = lambda c: URIRef(expand(c))
    for camp in [n for n, r in roles.items() if r == "Campaign"]:
        for act in data.objects(camp, P("prov:wasGeneratedBy")):
            if isinstance(act, URIRef):
                roles[act] = "Activity"
    for lnk in [n for n, r in roles.items() if r == "Link"]:
        for act in data.objects(lnk, P("prov:wasGeneratedBy")):
            if isinstance(act, URIRef):
                roles[act] = "RegistrationActivity"
    for s, _, o in data.triples((None, P("csvw:column"), None)):
        if isinstance(o, URIRef):
            roles[o] = "Column"
    for s, _, o in data.triples((None, P("mat:hasMaterialLayerSet"), None)):
        if isinstance(o, URIRef):
            roles[o] = "MaterialLayerSet"
    for s, _, o in data.triples((None, P("mat:hasMaterialLayer"), None)):
        if isinstance(o, URIRef):
            roles[o] = "MaterialLayer"
    for s, _, o in data.triples((None, P("oa:hasSource"), None)):
        if isinstance(o, URIRef):
            roles[o] = "BuildingElement"
            for m in data.objects(o, P("dct:isPartOf")):
                if isinstance(m, URIRef):
                    roles[m] = "BuildingModel"
    return roles


# ---------------------------------------------------------------------------------- validation

def declared_states(data: Graph) -> dict[str, str]:
    """Field states the campaign record declares (ex:fieldState 'dct:license: absent'); the record is the source."""
    out: dict[str, str] = {}
    for o in data.objects(None, URIRef(expand("ex:fieldState"))):
        path, _, state = str(o).partition(": ")
        if state:
            out[path.strip()] = state.strip()
    return out


def _flat_shapes(groups: set[str]) -> Graph:
    """The flat shapes of the NFDI4Ing variant without the property shapes of groups the record does not have.  The group of a
    property shape is looked up in the table by its message 'Shape: prefix:property (L)'."""
    import re
    if not _FLAT_CACHE:
        _FLAT_CACHE.append(Graph().parse(FLAT, format="turtle"))
    group = {(r["shapeID"], r["propertyID"]): r["group"] for r in read_table()}
    g = Graph()
    g += _FLAT_CACHE[0]
    for node, ps in list(g.subject_objects(SH.property)):
        m = re.match(r"(\w+): (\S+) \(", str(g.value(ps, SH.message) or ""))
        if m and group.get((m[1], m[2]), "core") not in groups:
            g.remove((node, SH.property, ps))
    return g


def validate(data: Graph, field_states: dict[str, str] | None = None) -> dict[str, Any]:
    """Validate a merged record graph; return counts and one row per result.  Declared states are read from the record."""
    from pyshacl import validate as shacl_validate

    roles = infer_roles(data)
    present = set(roles.values())
    groups = {"core"}
    if present & {"Activity", "Specimen", "Room", "Excitation", "Condition", "Sensor", "Procedure", "Parameter"}:
        groups.add("lab")
    if present & {"Link", "BuildingElement"}:
        groups.add("association")
    shapes = _flat_shapes(groups)
    _, rgraph, _ = shacl_validate(data, shacl_graph=shapes, inference="none", abort_on_first=False, allow_warnings=True, advanced=True)
    states = declared_states(data)
    rows = []
    for res in rgraph.objects(None, SH.result):
        sev = rgraph.value(res, SH.resultSeverity)
        path = rgraph.value(res, SH.resultPath)
        shape_name = str(rgraph.value(res, SH.sourceShape) or "")
        msg = str(rgraph.value(res, SH.resultMessage) or "")
        pcur = compact(str(path)) if path is not None else ""
        declared = (pcur in states and str(sev).endswith("Warning")
                    and compact(str(rgraph.value(res, SH.sourceConstraintComponent) or "")).endswith("MinCountConstraintComponent"))   # only R can be declared absent
        rows.append({"severity": str(sev).rsplit("#", 1)[-1], "focus": compact(str(rgraph.value(res, SH.focusNode))), "role": roles.get(rgraph.value(res, SH.focusNode), ""),
                     "path": pcur, "message": msg, "declared": bool(declared), "state": states.get(pcur, "")})
    counts = {"Violation": 0, "Warning": 0, "Info": 0, "declared": 0}
    for r in rows:
        if r["declared"]:
            counts["declared"] += 1
        else:
            counts[r["severity"]] = counts.get(r["severity"], 0) + 1
    return {"conforms": counts["Violation"] == 0, "counts": counts, "results": rows, "groups": sorted(groups), "nodes_checked": len(roles), "profile": PROFILE}
