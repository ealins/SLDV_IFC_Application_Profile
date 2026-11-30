"""Namespaces and fixed IRIs of profile v0.7."""
from __future__ import annotations

BASE = "https://example.org/vibro/"            # placeholder namespace for own IRIs and own terms (no w3id.org namespace assigned yet)

CONTEXT = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "dct": "http://purl.org/dc/terms/",
    "dcat": "http://www.w3.org/ns/dcat#",
    "sosa": "http://www.w3.org/ns/sosa/",
    "prov": "http://www.w3.org/ns/prov#",
    "qudt": "http://qudt.org/schema/qudt/",
    "unit": "http://qudt.org/vocab/unit/",
    "qk": "http://qudt.org/vocab/quantitykind/",
    "csvw": "http://www.w3.org/ns/csvw#",
    "spdx": "http://spdx.org/rdf/terms#",
    "m4i": "http://w3id.org/nfdi4ing/metadata4ing#",
    "mat": "http://bimerr.iot.linkeddata.es/def/material-properties#",   # BIMERR Material Properties ontology (indexed in TIB)
    "geo": "http://www.opengis.net/ont/geosparql#",
    "oa": "http://www.w3.org/ns/oa#",
    "schema": "https://schema.org/",
    "bsdd": "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/prop/",
    "ifc": "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/class/",   # bSDD class IRI pattern confirmed (class/IfcWall)
    "ex": BASE,
}

# The tool that writes links (software agent of the registration activity): name, version, home and author.
TOOL_NAME = "vibro_ifc matcher"
TOOL_VERSION = "0.7"
TOOL_URL = "https://github.com/ealins/ifc-acoustic-lifecycle-assesment"   # home of the code; no release or DOI yet
TOOL_AUTHOR = "https://orcid.org/0009-0004-5372-5504"                    # ORCID of the author, who agrees to be named

# Units and quantity kinds. QUDT has no unit M-PER-SEC-N; the coherent SI unit s/kg (same dimension as (m/s)/N) is unit:SEC-PER-KiloGM, checked at qudt.org.
UNIT_TRANSFER = "unit:SEC-PER-KiloGM"
OBSERVED_PROPERTY = "qk:MechanicalMobility"   # velocity per force (the transfer function of the files); QUDT quantity kind, unit s/kg
SHA256 = "spdx:checksumAlgorithm_sha256"

# 22-character IFC GlobalId
GLOBALID_PATTERN = r"^[0-9A-Za-z_$]{22}$"


def expand(curie: str) -> str:
    prefix, _, local = curie.partition(":")
    return CONTEXT[prefix] + local if prefix in CONTEXT and local else curie


def compact(iri: str) -> str:
    for prefix, ns in sorted(CONTEXT.items(), key=lambda kv: -len(kv[1])):
        if iri.startswith(ns):
            return f"{prefix}:{iri[len(ns):]}"
    return iri
