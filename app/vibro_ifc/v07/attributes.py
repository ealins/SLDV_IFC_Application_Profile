"""The attributes of the records as plain rows, arranged by the classes of the domain model (S2).

Each row is: attribute, value, level (M, R or O from the description set) and state (present, declared absent, missing).
Nothing here is JSON: values are read from the record graph and written the way a person reads them.
"""
from __future__ import annotations

from typing import Any

from rdflib import BNode, Graph, Literal, URIRef

from vibro_ifc.v07 import shapes
from vibro_ifc.v07.constants import BASE, expand
from vibro_ifc.v07.records import point_name

UNITS = {"M": "m", "MilliM": "mm", "KiloGM-PER-M2": "kg/m²", "M3": "m³", "DEG_C": "°C", "PERCENT_RH": "% rh", "HectoPA": "hPa", "HZ": "Hz", "UNITLESS": "", "SEC-PER-KiloGM": "s/kg"}

VOCABULARY = {"dct": "DCMI Terms", "dcat": "DCAT", "sosa": "SOSA", "prov": "PROV-O", "m4i": "Metadata4Ing", "qudt": "QUDT", "oa": "Web Annotation", "geo": "GeoSPARQL",
              "spdx": "SPDX", "csvw": "CSVW", "schema": "schema.org", "bsdd": "bSDD (IFC)", "ifc": "bSDD (IFC)", "mat": "BIMERR materials", "rdf": "RDF", "rdfs": "RDFS", "ex": "Own term (profile)"}

# The class term of each node of the domain model and the vocabulary it comes from.
CLASS_TERM = {
    "Campaign record": "dcat:DatasetSeries",
    "Campaign record > Producing activity (test)": "prov:Activity",
    "Campaign record > Producing activity (test) > Specimen": "sosa:Sample",
    "Campaign record > Producing activity (test) > Room": "sosa:FeatureOfInterest",
    "Campaign record > Producing activity (test) > Excitation": "sosa:Actuation",
    "Campaign record > Producing activity (test) > Condition": "sosa:Observation",
    "Campaign record > Producing activity (test) > Agent": "prov:Person",
    "Measurement (selected point)": "dcat:Dataset",
    "Measurement (selected point) > Observed property": "qudt:QuantityKind",
    "Measurement (selected point) > Data file": "dcat:Distribution",
    "Measurement (selected point) > Sensor": "sosa:Sensor",
    "Measurement (selected point) > Procedure": "m4i:Method",
    "Measurement (selected point) > Procedure > Parameter": "m4i:NumericalVariable",
    "Link (selected point)": "oa:Annotation",
    "Link (selected point) > Building element": "oa:SpecificResource",
    "Link (selected point) > Building element > Building model": "oa:State",
    "Link (selected point) > Producing activity (registration)": "prov:Activity, m4i:ProcessingStep",
    "Link (selected point) > Producing activity (registration) > Agent": "prov:SoftwareAgent",
    "Link (selected point) > Producing activity (registration) > Procedure (registration)": "m4i:Method",
    "Link (selected point) > Producing activity (registration) > Procedure (registration) > Parameter (registration)": "m4i:NumericalVariable",
}

# How each class hangs in the S2 tree: what it depends on and the property that connects them (S2, relationships table).
RELATION = {
    "Campaign record > Producing activity (test)": ("Campaign record", "prov:wasGeneratedBy"),
    "Campaign record > Producing activity (test) > Specimen": ("Producing activity (test)", "m4i:investigates"),
    "Campaign record > Producing activity (test) > Room": ("Producing activity (test)", "prov:used"),
    "Campaign record > Producing activity (test) > Excitation": ("Producing activity (test)", "dct:hasPart"),
    "Campaign record > Producing activity (test) > Condition": ("Producing activity (test)", "dct:hasPart"),
    "Campaign record > Producing activity (test) > Agent": ("Producing activity (test)", "prov:wasAssociatedWith"),
    "Measurement (selected point)": ("Campaign record", "^dcat:inSeries"),
    "Measurement (selected point) > Observed property": ("Measurement", "sosa:observedProperty"),
    "Measurement (selected point) > Data file": ("Measurement", "sosa:hasResult"),
    "Measurement (selected point) > Sensor": ("Measurement", "sosa:madeBySensor"),
    "Measurement (selected point) > Procedure": ("Measurement", "sosa:usedProcedure"),
    "Measurement (selected point) > Procedure > Parameter": ("Procedure", "m4i:hasParameter"),
    "Link (selected point)": ("Measurement", "oa:hasBody"),
    "Link (selected point) > Building element": ("Link", "oa:hasTarget, oa:hasSource"),
    "Link (selected point) > Building element > Building model": ("Building element", "dct:isPartOf"),
    "Link (selected point) > Producing activity (registration)": ("Link", "prov:wasGeneratedBy"),
    "Link (selected point) > Producing activity (registration) > Agent": ("Producing activity (registration)", "prov:wasAssociatedWith"),
    "Link (selected point) > Producing activity (registration) > Procedure (registration)": ("Producing activity (registration)", "m4i:realizesMethod"),
    "Link (selected point) > Producing activity (registration) > Procedure (registration) > Parameter (registration)": ("Procedure (registration)", "m4i:hasParameter"),
}


def depends_on(path: str) -> str:
    """'Producing activity (test), by prov:used (PROV-O)': what the class hangs under and the property that connects them."""
    if path not in RELATION:
        return ""
    parent, prop = RELATION[path]
    return f"{parent}, by {', '.join(f'{t.strip()} ({vocabulary_of(t.strip())})' for t in prop.split(','))}"



def vocabulary_of(term: str) -> str:
    """Vocabulary name of a prefixed term such as prov:wasGeneratedBy."""
    return VOCABULARY.get(term.lstrip("^").partition(":")[0], "")


def _prop_cell(prop: str) -> str:
    return prop[1:] + " (inverse)" if prop.startswith("^") else prop


def class_terms(path: str) -> str:
    """The class terms of a node of the domain model, each with its vocabulary: 'prov:Activity (PROV-O)'."""
    groups: dict[str, list[str]] = {}
    for t in (x for x in CLASS_TERM.get(path, "").split(", ") if x):
        groups.setdefault(vocabulary_of(t), []).append(t)
    return "; ".join(f"{', '.join(ts)} ({v})" for v, ts in groups.items())


# The tree of S2 (Figure 1): the campaign record with its test, the measurement with what it depends on, the link with what it depends on.
HIERARCHY = [
    "Overview",
    "Campaign record",
    "Campaign record > Producing activity (test)",
    "Campaign record > Producing activity (test) > Specimen",
    "Campaign record > Producing activity (test) > Room",
    "Campaign record > Producing activity (test) > Excitation",
    "Campaign record > Producing activity (test) > Condition",
    "Campaign record > Producing activity (test) > Agent",
    "Measurement (selected point)",
    "Measurement (selected point) > Observed property",
    "Measurement (selected point) > Data file",
    "Measurement (selected point) > Sensor",
    "Measurement (selected point) > Procedure",
    "Measurement (selected point) > Procedure > Parameter",
    "Link (selected point)",
    "Link (selected point) > Building element",
    "Link (selected point) > Building element > Building model",
    "Link (selected point) > Producing activity (registration)",
    "Link (selected point) > Producing activity (registration) > Agent",
    "Link (selected point) > Producing activity (registration) > Procedure (registration)",
    "Link (selected point) > Producing activity (registration) > Procedure (registration) > Parameter (registration)",
]


def _levels() -> dict[tuple[str, str], str]:
    return {(r["shapeID"], r["propertyID"]): r["level"] for r in shapes.read_table()}


class View:
    def __init__(self, result: dict[str, Any], graph: Graph):
        self.r, self.g, self.lv = result, graph, _levels()
        self.test = result["test"]
        self.camp = URIRef(BASE + "campaign/" + self.test)
        states = {}
        for o in graph.objects(self.camp, URIRef(expand("ex:fieldState"))):
            k, _, v = str(o).rpartition(": ")
            states[k] = v
        self.states = states

    # -- reading helpers
    def one(self, n, p):
        return self.g.value(n, URIRef(expand(p))) if n is not None else None

    def many(self, n, p):
        return list(self.g.objects(n, URIRef(expand(p)))) if n is not None else []

    def text(self, n, p):
        x = self.one(n, p)
        return None if x is None else (x.toPython() if isinstance(x, Literal) else str(x))

    def qty(self, n) -> str | None:
        """A quantity node or a plain number with its unit: '4.13 m'."""
        if n is None:
            return None
        val = self.one(n, "qudt:value") if self.one(n, "qudt:value") is not None else self.one(n, "sosa:hasSimpleResult")
        if val is None:
            val = self.one(n, "m4i:hasNumericalValue")
        unit = self.one(n, "qudt:hasUnit") if self.one(n, "qudt:hasUnit") is not None else self.one(n, "m4i:hasUnit")
        u = UNITS.get(str(unit).rsplit("/", 1)[-1], str(unit).rsplit("/", 1)[-1]) if unit is not None else ""
        return None if val is None else f"{val.toPython():g} {u}".strip()

    def label(self, n) -> str | None:
        for p in ("rdfs:label", "dct:title", "dct:identifier"):
            t = self.text(n, p)
            if t:
                return t
        return None

    def sha(self, n) -> str | None:
        c = self.one(n, "spdx:checksum")
        return self.text(c, "spdx:checksumValue") if c is not None else None

    def row(self, attr, value, shape, prop):
        level = self.lv.get((shape, prop), "")
        voc = {"Vocabulary": vocabulary_of(prop), "Property": _prop_cell(prop)}
        if prop in self.states and shape == "Campaign":
            return {"Attribute": attr, **voc, "Value": "-", "Level": level, "State": f"declared {self.states[prop]}"}
        if value in (None, "", []):
            return {"Attribute": attr, **voc, "Value": "-", "Level": level, "State": "missing" if level in ("M", "R") else "not stated"}
        return {"Attribute": attr, **voc, "Value": value if isinstance(value, str) else str(value), "Level": level, "State": "present"}

    # -- the point nodes
    def point(self, index: int):
        mid = self.r["ids"]["measurements"].get(index)
        return URIRef(expand(mid)) if mid else None

    def link(self, index: int):
        name = point_name(self.test, index)
        return URIRef(BASE + "link/" + name) if name in self.r["links"] else None

    # -- sections (each returns rows)
    def metadata_record(self):
        c = self.camp
        act = self.one(c, "prov:wasGeneratedBy")
        return [self.row("Test (campaign name)", self.text(c, "dct:identifier"), "Campaign", "dct:identifier"),
                self.row("Creator", self.text(c, "dct:creator"), "Campaign", "dct:creator"),
                self.row("Date", self.text(c, "dct:temporal"), "Campaign", "dct:temporal"),
                self.row("Place", self.text(c, "dct:spatial"), "Campaign", "dct:spatial"),
                self.row("Standard", ", ".join(str(x) for x in self.many(c, "dct:conformsTo")), "Campaign", "dct:conformsTo"),
                self.row("Licence", self.text(c, "dct:license"), "Campaign", "dct:license"),
                self.row("Points in the record", str(len(list(self.g.subjects(URIRef(expand("dcat:inSeries")), c)))), "Campaign", "^dcat:inSeries"),
                self.row("Last changed", self.text(c, "dct:modified"), "Campaign", "dct:modified"),
                self.row("Declared field states", "; ".join(f"{k}: {v}" for k, v in self.states.items()), "Campaign", "ex:fieldState"),
                self.row("Produced by", self.label(act) or (self.text(act, "dct:description") or "")[:80] or None, "Campaign", "prov:wasGeneratedBy")]

    def activity(self):
        a = self.one(self.camp, "prov:wasGeneratedBy")
        meth = self.one(a, "m4i:realizesMethod")
        return [self.row("Description", self.text(a, "dct:description"), "Activity", "dct:description"),
                self.row("End time", self.text(a, "prov:endedAtTime"), "Activity", "prov:endedAtTime"),
                self.row("Method", self.text(meth, "dct:description"), "Activity", "m4i:realizesMethod"),
                self.row("Investigates", self.label(self.one(a, "m4i:investigates")), "Activity", "m4i:investigates"),
                self.row("Used", ", ".join(filter(None, (self.label(u) for u in self.many(a, "prov:used")))), "Activity", "prov:used")]

    def _activity(self):
        return self.one(self.camp, "prov:wasGeneratedBy")

    def specimen(self):
        a = self._activity()
        sp = next((u for u in self.many(a, "m4i:investigates") + self.many(a, "prov:used") if (u, None, URIRef(expand("sosa:Sample"))) in self.g), None)
        rows = [{"Attribute": "Title", "Vocabulary": "DCMI Terms", "Property": "dct:title", "Value": self.label(sp) or "-", "Level": "", "State": "present" if sp else "missing"},
                self.row("Length (width)", self.qty(self.one(sp, "bsdd:Length")), "Specimen", "bsdd:Length"),
                self.row("Height", self.qty(self.one(sp, "bsdd:Height")), "Specimen", "bsdd:Height"),
                self.row("Breadth (thickness)", self.qty(self.one(sp, "bsdd:Width")), "Specimen", "bsdd:Width")]
        mass = next((self.qty(q) for q in self.many(sp, "qudt:quantityValue") if "AreicMass" in str(self.one(q, "qudt:hasQuantityKind"))), None)
        rows.append(self.row("Area mass", mass, "Specimen", "qudt:quantityValue"))
        lset = self.one(sp, "mat:hasMaterialLayerSet")
        layers = sorted(self.many(lset, "mat:hasMaterialLayer") if lset is not None else [], key=lambda l: int(self.one(l, "mat:position") or 0))
        rows.append(self.row("Layers (front to back)", " | ".join(f"{self.one(l, 'mat:name')} {float(self.one(l, 'mat:thickness')) * 1000:g} mm" for l in layers), "Specimen", "mat:hasMaterialLayerSet"))
        el = self.one(sp, "sosa:isSampleOf")
        rows.append(self.row("Sample of (IFC element)", self.text(el, "dct:identifier"), "Specimen", "sosa:isSampleOf"))
        return rows

    def rooms(self):
        a = self._activity()
        rooms = [u for u in self.many(a, "prov:used") if (u, None, URIRef(expand("sosa:FeatureOfInterest"))) in self.g]
        return [{"Attribute": self.label(r) or "Room", "Vocabulary": "QUDT", "Property": "qudt:quantityValue", "Value": self.qty(self.one(r, "qudt:quantityValue")) or "-", "Level": self.lv.get(("Room", "qudt:quantityValue"), ""), "State": "present"} for r in sorted(rooms, key=str)] \
            or [self.row("Rooms", None, "Room", "dct:title")]

    def excitation_conditions(self):
        a = self._activity()
        parts = self.many(a, "dct:hasPart")
        exc = next((p for p in parts if (p, None, URIRef(expand("sosa:Actuation"))) in self.g), None)
        rows = [self.row("Excitation", self.text(exc, "dct:description"), "Excitation", "dct:description")]
        for p in sorted(parts, key=str):
            prop = self.one(p, "sosa:observedProperty")
            if prop is not None and (p, None, URIRef(expand("sosa:Observation"))) in self.g:
                rows.append(self.row({"Temperature": "Temperature", "RelativeHumidity": "Relative humidity", "AtmosphericPressure": "Air pressure"}.get(str(prop).rsplit("/", 1)[-1], str(prop).rsplit("/", 1)[-1]),
                                     self.qty(p), "Condition", "sosa:hasSimpleResult"))
        return rows

    def agent(self):
        """The person responsible for the test (S2: Producing activity (test) carried out by Agent)."""
        a = self._activity()
        ps = sorted(self.many(a, "prov:wasAssociatedWith"), key=str)
        return [self.row("Person responsible", self.label(p), "Activity", "prov:wasAssociatedWith") for p in ps] or [self.row("Person responsible", None, "Activity", "prov:wasAssociatedWith")]

    def excitation(self):
        return [r for r in self.excitation_conditions() if r["Attribute"].lower().startswith("excitation")]

    def condition(self):
        exc = self.excitation()
        return [r for r in self.excitation_conditions() if r not in exc] or [self.row("Conditions", None, "Condition", "sosa:hasSimpleResult")]

    def observed_property(self, index):
        m = self.point(index)
        prop = self.one(m, "sosa:observedProperty")
        pt = next(p for p in self.r["points"] if p.index == index)
        return [self.row("Observed property", str(prop).rsplit("/", 1)[-1] if prop is not None else None, "VibrationMeasurement", "sosa:observedProperty"),
                self.row("Quantity", "mechanical mobility (velocity per force), m/s/N", "VibrationMeasurement", "sosa:observedProperty"),
                self.row("Frequency range", f"{pt.freq[0]:g} to {pt.freq[-1]:g} Hz, step {pt.freq[1] - pt.freq[0]:g} Hz, {len(pt.freq)} lines", "VibrationMeasurement", "sosa:observedProperty")]

    def parameter(self, proc=None):
        proc = proc or next(iter(self.g.objects(None, URIRef(expand("sosa:usedProcedure")))), None)
        return [self.row(self.label(p) or "Parameter", self.qty(p), "Parameter", "m4i:hasNumericalValue") for p in sorted(self.many(proc, "m4i:hasParameter"), key=str)] \
            or [self.row("Parameters", None, "Parameter", "m4i:hasNumericalValue")]

    def registration_activity(self, index):
        l = self.link(index)
        if l is None:
            return self.link_rows(index)[:1]
        act = self.one(l, "prov:wasGeneratedBy")
        return [self.row("End time", self.text(act, "prov:endedAtTime"), "Activity", "prov:endedAtTime"),
                self.row("Realizes (procedure)", self.text(self.one(act, "m4i:realizesMethod"), "dct:description") and "see Procedure", "Activity", "m4i:realizesMethod")]

    def registration_procedure(self, index):
        l = self.link(index)
        if l is None:
            return self.link_rows(index)[:1]
        meth = self.one(self.one(l, "prov:wasGeneratedBy"), "m4i:realizesMethod")
        return [self.row("Description", self.text(meth, "dct:description"), "Procedure", "dct:description")]

    def registration_parameter(self, index):
        l = self.link(index)
        if l is None:
            return self.link_rows(index)[:1]
        meth = self.one(self.one(l, "prov:wasGeneratedBy"), "m4i:realizesMethod")
        return [self.row(self.label(p) or "Parameter", self.qty(p), "Parameter", "m4i:hasNumericalValue") for p in sorted(self.many(meth, "m4i:hasParameter"), key=str)] \
            or [self.row("Parameters", None, "Parameter", "m4i:hasNumericalValue")]

    def registration_agent(self, index):
        l = self.link(index)
        if l is None:
            return self.link_rows(index)[:1]
        act = self.one(l, "prov:wasGeneratedBy")
        out = []
        for ag in sorted(self.many(act, "prov:wasAssociatedWith"), key=str):
            out += [self.row("Software agent", self.label(ag), "Activity", "prov:wasAssociatedWith"),
                    self.row("Version", self.text(ag, "schema:softwareVersion"), "Activity", "schema:softwareVersion"),
                    self.row("Address", self.text(ag, "schema:url"), "Activity", "schema:url"),
                    self.row("Author", self.text(ag, "dct:creator"), "Activity", "dct:creator")]
        return out or [self.row("Agent", None, "Activity", "prov:wasAssociatedWith")]

    def sensors(self):
        ss = sorted(set(self.g.objects(None, URIRef(expand("sosa:madeBySensor")))), key=str)
        return [{"Attribute": self.label(s) or "Sensor", "Vocabulary": "DCMI Terms", "Property": "dct:description", "Value": self.text(s, "dct:description") or "-", "Level": self.lv.get(("Sensor", "dct:title"), ""), "State": "present"} for s in ss] or [self.row("Sensors", None, "Sensor", "dct:title")]

    def method(self, proc=None):
        proc = proc or next(iter(self.g.objects(None, URIRef(expand("sosa:usedProcedure")))), None)
        rows = [self.row("Description", self.text(proc, "dct:description"), "Procedure", "dct:description"),
                self.row("Standard", ", ".join(str(x) for x in self.many(proc, "dct:conformsTo")), "Procedure", "dct:conformsTo")]
        for p in sorted(self.many(proc, "m4i:hasParameter"), key=str):
            rows.append(self.row(self.label(p) or "Parameter", self.qty(p), "Parameter", "m4i:hasNumericalValue"))
        return rows

    def measurement(self, index):
        m = self.point(index)
        geom = self.one(m, "geo:hasGeometry")
        wkt = self.text(geom, "geo:asWKT")
        pos = None
        if wkt and "POINT" in wkt:
            nums = wkt.split("(")[-1].rstrip(")").split()
            pos = "x, y, z = " + ", ".join(f"{float(v):.3f}" for v in nums) + " m (laser frame)"
        prop = self.one(m, "sosa:observedProperty")
        return [self.row("Record", self.text(m, "dct:identifier"), "VibrationMeasurement", "dct:identifier"),
                self.row("Part of", self.text(self.one(m, "dcat:inSeries"), "dct:identifier"), "VibrationMeasurement", "dcat:inSeries"),
                self.row("Observed property", str(prop).rsplit("/", 1)[-1] if prop is not None else None, "VibrationMeasurement", "sosa:observedProperty"),
                self.row("Position", pos, "Geometry", "geo:asWKT"),
                self.row("Sensors", str(len(self.many(m, "sosa:madeBySensor"))), "VibrationMeasurement", "sosa:madeBySensor"),
                self.row("Method", self.text(self.one(m, "sosa:usedProcedure"), "dct:description"), "VibrationMeasurement", "sosa:usedProcedure")]

    def data_file(self, index):
        m = self.point(index)
        d = self.one(m, "sosa:hasResult")
        dia = self.one(d, "csvw:dialect")
        cols = sorted(self.many(self.one(d, "csvw:tableSchema"), "csvw:column"), key=str)
        pt = next(p for p in self.r["points"] if p.index == index)
        return [self.row("File", self.text(d, "dcat:downloadURL"), "DataFile", "dcat:downloadURL"),
                self.row("SHA-256", self.sha(d), "Checksum", "spdx:checksumValue"),
                self.row("Size", f"{self.text(d, 'dcat:byteSize')} bytes" if self.text(d, "dcat:byteSize") else None, "DataFile", "dcat:byteSize"),
                self.row("Delimiter", "tab" if self.text(dia, "csvw:delimiter") == "\t" else self.text(dia, "csvw:delimiter"), "Dialect", "csvw:delimiter"),
                self.row("Header rows", self.text(dia, "csvw:headerRowCount"), "Dialect", "csvw:headerRowCount"),
                self.row("Encoding", self.text(dia, "csvw:encoding"), "Dialect", "csvw:encoding"),
                self.row("Columns", " | ".join(f"{self.text(c, 'csvw:name')} [{UNITS.get(str(self.one(c, 'qudt:hasUnit')).rsplit('/', 1)[-1], '')}]" for c in cols), "DataFile", "csvw:column"),
                self.row("Frequency range", f"{pt.freq[0]:g} to {pt.freq[-1]:g} Hz, step {pt.freq[1] - pt.freq[0]:g} Hz, {len(pt.freq)} lines", "VibrationMeasurement", "sosa:observedProperty")]

    def link_rows(self, index):
        l = self.link(index)
        if l is None:
            m = self.r.get("match")
            if not self.r.get("with_ifc") or not m:
                why = "none: built without an IFC"
            else:
                pos = (m.get("chosen") or {}).get("position") or {}
                n = next((i for i, p in enumerate(self.r["points"]) if p.index == index), None)
                why = {"ambiguous": "none: several elements pass, a person chooses (Match tab)",
                       "layers": "none: only a stack of layer elements fits, a person chooses (Match tab)",
                       "none": "none: no element passes the size and position check (Match tab)"}.get(m["status"], "none")
                if m["status"] == "locked" and n is not None and pos.get("on_face") and not pos["on_face"][n]:
                    why = "none: this point is not on the face of the locked element"
            return [{"Attribute": "Link", "Vocabulary": "Web Annotation", "Property": "oa:Annotation", "Value": why, "Level": "O", "State": "not stated"}]
        m = self.one(l, "oa:hasBody")
        el = self.one(self.one(l, "oa:hasTarget"), "oa:hasSource")
        check = [f"{self.label(v)}: {self.qty(v)}" for v in sorted(self.many(l, "ex:checkResult"), key=str)] + [self.text(l, "dct:description") or ""]
        rows = [self.row("Link", str(l).rsplit("/", 1)[-1], "Link", "oa:Annotation"),
                self.row("From (measurement)", point_name(self.test, index), "Link", "oa:hasBody"),
                self.row("To (IFC GlobalId)", self.text(el, "dct:identifier"), "BuildingElement", "dct:identifier")]
        for i, c in enumerate(check):
            rows.append(self.row("Check result" if i == 0 else "", c, "Link", "ex:checkResult"))
        return rows

    def building_element(self, index):
        l = self.link(index)
        if l is None:
            return self.link_rows(index)[:1]
        el = self.one(self.one(l, "oa:hasTarget"), "oa:hasSource")
        return [self.row("Element class", str(next(self.g.objects(el, URIRef(expand("rdf:type"))), "")).rsplit("/", 1)[-1], "BuildingElement", "rdf:type"),
                self.row("GlobalId", self.text(el, "dct:identifier"), "BuildingElement", "dct:identifier"),
                self.row("Part of (model file)", self.text(self.one(el, "dct:isPartOf"), "dcat:downloadURL"), "BuildingElement", "dct:isPartOf")]

    def building_model(self, index):
        l = self.link(index)
        if l is None:
            return self.link_rows(index)[:1]
        tg = self.one(l, "oa:hasTarget")
        el = self.one(tg, "oa:hasSource")
        model = self.one(el, "dct:isPartOf")
        st = self.one(tg, "oa:hasState")
        fp = self.one(st, "ex:elementFingerprint")
        return [self.row("Model file", self.text(model, "dcat:downloadURL"), "BuildingModel", "dcat:downloadURL"),
                self.row("Model state at registration (SHA-256)", self.sha(st), "State", "spdx:checksum"),
                self.row("Element fingerprint (SHA-256)", self.text(fp, "spdx:checksumValue"), "State", "ex:elementFingerprint")]

    def overview(self, index):
        out = []
        for title, rows in (("Campaign record", self.metadata_record()[:5]), ("Specimen", self.specimen()[:5]), ("Measurement", self.measurement(index)[:4]),
                            ("Data file", self.data_file(index)[:2] + self.data_file(index)[-1:]), ("Link", self.link_rows(index)[:1] + self.link_rows(index)[4:5])):
            out += [{**r, "Class": title} for r in rows]
        return out


def rows_for(view: View, path: str, index: int) -> list[dict[str, str]]:
    A = "Campaign record > Producing activity (test)"
    M = "Measurement (selected point)"
    L = "Link (selected point)"
    R = L + " > Producing activity (registration)"
    table = {
        "Campaign record": view.metadata_record,
        A: view.activity,
        A + " > Specimen": view.specimen,
        A + " > Room": view.rooms,
        A + " > Excitation": view.excitation,
        A + " > Condition": view.condition,
        A + " > Agent": view.agent,
        M + " > Sensor": view.sensors,
        M + " > Procedure": view.method,
        M + " > Procedure > Parameter": view.parameter,
    }
    point = {
        "Overview": view.overview,
        M: view.measurement,
        M + " > Observed property": view.observed_property,
        M + " > Data file": view.data_file,
        L: view.link_rows,
        L + " > Building element": view.building_element,
        L + " > Building element > Building model": view.building_model,
        R: view.registration_activity,
        R + " > Agent": view.registration_agent,
        R + " > Procedure (registration)": view.registration_procedure,
        R + " > Procedure (registration) > Parameter (registration)": view.registration_parameter,
    }
    return table[path]() if path in table else point[path](index)


def hover_lines(view: View, index: int) -> list[str]:
    """Essential attributes for the hover text of one point."""
    m = view.point(index)
    d = view.one(m, "sosa:hasResult")
    sha = view.sha(d) or ""
    prop = view.one(m, "sosa:observedProperty")
    sp = next((u for u in view.many(view._activity(), "m4i:investigates") + view.many(view._activity(), "prov:used") if (u, None, URIRef(expand("sosa:Sample"))) in view.g), None)
    lines = [f"observed: {str(prop).rsplit('/', 1)[-1] if prop is not None else '-'}", f"file {view.text(d, 'dcat:downloadURL') or '-'}; SHA-256 {sha[:12]}...",
             f"specimen: {view.label(sp) or '-'}"]
    l = view.link(index)
    if l is not None:
        cm = (view.text(l, "dct:description") or "")
        tail = next((c for c in cm.split("; ") if c.startswith("context match")), "")
        lines.append("link: " + (tail[:90] or "yes"))
    return lines
