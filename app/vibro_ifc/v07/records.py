"""Build the campaign record and the point records (JSON-LD) from the scan points and the laboratory context.

Names: the campaign record is the test name; a point record is <test>_P<three-digit point index>.
Each point record names its campaign with dcat:inSeries (DCAT 3); the campaign lists no members itself.
"""
from __future__ import annotations

import re
from typing import Any

from vibro_ifc.v07.constants import CONTEXT, OBSERVED_PROPERTY, SHA256, UNIT_TRANSFER
from vibro_ifc.v07.reader import ScanPoint

LASER_FRAME = "https://example.org/vibro/frame/laser"
COLUMNS = ["Frequency", "Real X", "Real Y", "Real Z", "Imaginary X", "Imaginary Y", "Imaginary Z"]


THEMES = ['https://terminology.fraunhofer.de/voc/bau#B21270219680_4', 'https://terminology.fraunhofer.de/voc/bau#B12040937034_4', 'https://terminology.fraunhofer.de/voc/bau#B10002657397_4', 'https://terminology.fraunhofer.de/voc/bau#B21447151420_4']   # FINDEX Bau: vibration, structure-borne sound, wall, sound insulation


def _now() -> str:
    import datetime
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(text)).strip("_")


def test_name(ctx: dict[str, Any], points: list[ScanPoint]) -> str:
    if ctx.get("test"):
        return slug(ctx["test"])
    stem = re.sub(r"\.txt$", "", points[0].name, flags=re.I)
    return slug(re.sub(r"_+\d+$", "", stem))


def point_name(test: str, index: int) -> str:
    return f"{test}_P{index:03d}"


def _q(value: float, unit: str, kind: str | None = None, node_id: str | None = None) -> dict:
    node: dict[str, Any] = {"@type": "qudt:QuantityValue", "qudt:value": value, "qudt:hasUnit": {"@id": unit}}
    if kind:
        node["qudt:hasQuantityKind"] = {"@id": kind}
    if node_id:
        node["@id"] = node_id
    return node


def _checksum(node_id: str, value: str) -> dict:
    return {"@id": node_id, "@type": "spdx:Checksum", "spdx:algorithm": {"@id": SHA256}, "spdx:checksumValue": value}


def lab_nodes(ctx: dict[str, Any], test: str, points: list[ScanPoint]) -> tuple[list[dict], dict[str, str]]:
    """The laboratory context as nodes.  Returns (nodes, ids of the activity, sensors, measurement procedure, specimen)."""
    nodes: list[dict] = []
    ids: dict[str, Any] = {}
    act_id = f"ex:activity/{test}"
    act: dict[str, Any] = {"@id": act_id, "@type": ["prov:Activity", "m4i:ProcessingStep"]}
    a = ctx.get("activity") or {}
    if a.get("description"):
        act["dct:description"] = a["description"]
    if a.get("ended"):
        act["prov:endedAtTime"] = {"@value": a["ended"], "@type": "xsd:dateTime"}
    if a.get("responsible"):
        act["prov:wasAssociatedWith"] = [{"@id": f"ex:person/{slug(a['responsible'])}", "@type": "prov:Person", "rdfs:label": a["responsible"]}]
    used, parts = [], []
    sp = ctx.get("specimen")
    if sp:
        sid = f"ex:specimen/{test}"
        spn: dict[str, Any] = {"@id": sid, "@type": "sosa:Sample", "dct:title": sp.get("title") or "Specimen"}
        dims = (("width_m", "bsdd:Length"), ("height_m", "bsdd:Height"), ("thickness_m", "bsdd:Width"))
        for key, prop in dims:
            if sp.get(key) is not None:
                spn[prop] = _q(float(sp[key]), "unit:M", node_id=f"{sid}/{key}")
        layers = [{"@id": f"{sid}/layer/{i}", "@type": "mat:MaterialLayer", "mat:name": l["title"], "mat:position": i + 1,
                   "mat:thickness": round(float(l["thickness_mm"]) / 1000, 6)}   # metres: mat:thickness is a datatype property
                  for i, l in enumerate(sp.get("layers") or []) if l.get("thickness_mm") is not None]
        if layers:   # BIMERR Material Properties ontology: specimen -> layer set -> layers (name, position, thickness)
            spn["mat:hasMaterialLayerSet"] = {"@id": f"{sid}/layers", "@type": "mat:MaterialLayerSet", "mat:hasMaterialLayer": layers}
        if sp.get("area_mass_kg_m2") is not None:
            spn["qudt:quantityValue"] = [_q(float(sp["area_mass_kg_m2"]), "unit:KiloGM-PER-M2", "qk:AreicMass", f"{sid}/areamass")]
        nodes.append(spn)
        used.append({"@id": sid})
        ids["specimen"] = sid
    for i, r in enumerate(ctx.get("rooms") or []):
        rid = f"ex:room/{test}/{i}"
        rn: dict[str, Any] = {"@id": rid, "@type": "sosa:FeatureOfInterest", "dct:title": r["title"]}
        if r.get("volume_m3") is not None:
            rn["qudt:quantityValue"] = [_q(float(r["volume_m3"]), "unit:M3", "qk:Volume", f"{rid}/volume")]
        nodes.append(rn)
        used.append({"@id": rid})
    if ctx.get("excitation"):
        eid = f"ex:excitation/{test}"
        nodes.append({"@id": eid, "@type": "sosa:Actuation", "dct:description": ctx["excitation"]["description"]})
        parts.append({"@id": eid})
    conds = ctx.get("conditions") or {}
    for key, kind, unit in (("temperature_c", "qk:Temperature", "unit:DEG_C"), ("humidity_pct", "qk:RelativeHumidity", "unit:PERCENT_RH"), ("pressure_hpa", "qk:AtmosphericPressure", "unit:HectoPA")):
        if conds.get(key) is not None:
            cid = f"ex:condition/{test}/{key}"
            nodes.append({"@id": cid, "@type": "sosa:Observation", "sosa:observedProperty": {"@id": kind}, "sosa:hasSimpleResult": float(conds[key]), "qudt:hasUnit": {"@id": unit}})
            parts.append({"@id": cid})
    sensors = []
    for i, s in enumerate(ctx.get("sensors") or []):
        sid = f"ex:sensor/{test}/{i}"
        sn = {"@id": sid, "@type": ["sosa:Sensor", "m4i:Tool"], "dct:title": s["title"]}
        if s.get("description"):
            sn["dct:description"] = s["description"]
        nodes.append(sn)
        sensors.append({"@id": sid})
    ids["sensors"] = sensors
    proc = ctx.get("procedure") or {}
    pid = f"ex:procedure/{test}"
    pn: dict[str, Any] = {"@id": pid, "@type": "m4i:Method", "dct:description": proc.get("description") or "not stated"}
    params = list(proc.get("parameters") or [])
    f = points[0].freq
    step = float(round((f[-1] - f[0]) / max(len(f) - 1, 1), 9))
    params = [{"title": "Frequency start", "value": float(f[0]), "unit": "unit:HZ"}, {"title": "Frequency end", "value": float(f[-1]), "unit": "unit:HZ"},
              {"title": "Frequency step", "value": step, "unit": "unit:HZ"}] + params
    pn["m4i:hasParameter"] = []
    for i, prm in enumerate(params):
        prid = f"{pid}/parameter/{i}"
        nodes.append({"@id": prid, "@type": "m4i:NumericalVariable", "dct:title": prm["title"], "m4i:hasNumericalValue": float(prm["value"]), "m4i:hasUnit": {"@id": prm["unit"]}})
        pn["m4i:hasParameter"].append({"@id": prid})
    if proc.get("conformsTo"):
        pn["dct:conformsTo"] = proc["conformsTo"]
    nodes.append(pn)
    ids["procedure"] = pid
    act["m4i:investigates"] = next((u for u in used if "specimen/" in u["@id"]), None)
    act["prov:used"] = [u for u in used if "specimen/" not in u["@id"]]
    if act["m4i:investigates"] is None:
        del act["m4i:investigates"]
    act["dct:hasPart"] = parts
    act["m4i:realizesMethod"] = {"@id": pid}
    nodes.append(act)
    ids["activity"] = act_id
    return nodes, ids


def build(ctx: dict[str, Any], points: list[ScanPoint], *, with_context: bool = True) -> dict[str, Any]:
    """-> {"test", "campaign": doc, "points": {name: doc}, "ids": {...}}"""
    test = test_name(ctx, points)
    camp_id = f"ex:campaign/{test}"
    ids: dict[str, Any] = {"campaign": camp_id, "measurements": {}}
    lab: list[dict] = []
    lab_ids: dict[str, Any] = {}
    if with_context:
        lab, lab_ids = lab_nodes(ctx, test, points)
        ids.update(lab_ids)
    docs: dict[str, dict] = {}
    members = []
    for p in points:
        name = point_name(test, p.index)
        mid = f"ex:measurement/{name}"
        ids["measurements"][p.index] = mid
        members.append({"@id": mid})
        fid = f"ex:file/{slug(p.name)}"
        col_unit = lambda i: ("unit:HZ" if i == 0 else UNIT_TRANSFER)
        meas: dict[str, Any] = {
            "@id": mid, "@type": ["sosa:Observation", "dcat:Dataset"], "dct:identifier": name, "dcat:inSeries": {"@id": camp_id},
            "geo:hasGeometry": {"@id": f"{mid}/geometry", "@type": "geo:Geometry", "geo:asWKT": {"@value": f"<{LASER_FRAME}> POINT Z ({p.x} {p.y} {p.z})", "@type": "geo:wktLiteral"}},
            "sosa:hasResult": {"@id": fid}, "sosa:observedProperty": [{"@id": OBSERVED_PROPERTY}],
        }
        if with_context:
            meas["sosa:madeBySensor"] = ids["sensors"]
            meas["sosa:usedProcedure"] = {"@id": ids["procedure"]}
        datafile = {
            "@id": fid, "@type": "dcat:Distribution", "dcat:downloadURL": {"@id": f"file:{p.name}"}, "spdx:checksum": _checksum(f"{fid}/checksum", p.sha256),
            "dcat:byteSize": p.size,
            "csvw:dialect": {"@id": f"{fid}/dialect", "@type": "csvw:Dialect", "csvw:delimiter": "\t", "csvw:headerRowCount": p.header_rows, "csvw:encoding": "ISO-8859-1"},
            "csvw:tableSchema": {"@id": f"{fid}/schema", "@type": "csvw:Schema",
                                 "csvw:column": [{"@id": f"{fid}/column/{i}", "@type": "csvw:Column", "csvw:name": c, "qudt:hasUnit": {"@id": col_unit(i)}} for i, c in enumerate(COLUMNS)]},
        }
        docs[name] = {"@context": CONTEXT, "@graph": [meas, datafile]}
    camp: dict[str, Any] = {"@id": camp_id, "@type": "dcat:DatasetSeries", "dct:identifier": test,   # members name the campaign with dcat:inSeries (DCAT 3 has no dcat:seriesMember)
                            "dcat:theme": [{"@id": t} for t in (ctx.get("themes") or THEMES)],
                            "dct:modified": {"@value": _now(), "@type": "xsd:dateTime"}}
    for key in ("creator", "temporal", "spatial"):
        if ctx.get(key):
            camp[f"dct:{key}"] = ctx[key]
    if ctx.get("license"):
        camp["dct:license"] = {"@id": ctx["license"]}
    if ctx.get("conformsTo"):
        camp["dct:conformsTo"] = ctx["conformsTo"]
    if ctx.get("references"):
        camp["dct:references"] = [{"@id": f"file:{r}"} for r in ctx["references"]]
    if with_context:
        camp["prov:wasGeneratedBy"] = {"@id": ids["activity"]}
    states = ctx.get("field_states") or {}
    if states:
        camp["ex:fieldState"] = [f"{k}: {v}" for k, v in states.items()]
    campaign = {"@context": CONTEXT, "@graph": [camp] + lab}
    return {"test": test, "campaign": campaign, "points": docs, "ids": ids}
