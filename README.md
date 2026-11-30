# VIBRO-IFC: SLDV–IFC application profile checker

A web page that builds and checks metadata records for measurements of a scanning laser Doppler vibrometer (SLDV), and, if an IFC building model is supplied, links the measurements to the building element they belong to.

**Open the page:** https://ealins.github.io/ifc-acoustic-lifecycle-assesment/

It runs in the browser (Streamlit on Pyodide, via stlite). The first start takes about a minute, because Python and its packages are loaded from public servers (cdn.jsdelivr.net, pypi.org). Chrome or Edge is recommended. Files chosen on the page are read in the browser and are not uploaded.

## What it is

An SLDV test produces one text file per scan point. The file holds numbers but says little about the test, the specimen or the unit of each column. This repository holds a metadata application profile for such data: a set of rules (SHACL shapes) that state which properties a record must or may have, and the page that applies them. The profile follows the style of the NFDI4Ing metadata profiles and reuses terms from DCAT, DCMI Terms, SOSA/SSN, PROV-O, Metadata4Ing, QUDT, Web Annotation, GeoSPARQL, SPDX and CSVW.

IFC (Industry Foundation Classes) is the open file format for building models. The link between a measurement and an IFC element is stored in a record of its own. The measurement files and the IFC model are never changed.

## What it does

| Step | What happens |
|---|---|
| Input | Polytec TXT files (one per scan point); optionally an IFC model; the laboratory context, read from the laboratory's Word form (.docx) or typed in as JSON |
| Build | Writes a campaign record for the test, one measurement record per scan point (file name, SHA-256 digest, quantity, unit, position, sensors, method, laboratory context) and, with an IFC model, one link per measurement |
| Match (with IFC) | Proposes the IFC element that fits the record (class, dimensions, positions) and checks the scan points against it. The element is linked only when exactly one candidate passes; otherwise nothing is linked and a person decides. The link stores the element's GlobalId and class, the digest of the model file, an element fingerprint, and the registration values and tolerances |
| Check | SHACL validation per record. Each property has a level: M (mandatory, a missing value is a violation), R (recommended, a warning) or O (optional, information). A recommended field can be declared absent, so a known gap raises no warning |
| Evaluate | Runs eight competency questions as SPARQL queries on the records (CQ1 to CQ8); questions that need a link are reported as not applicable without an IFC model. A change test alters one input at a time on copies and shows whether the digests and the fingerprint detect it |
| View | 3D view of the scan points with the level of the frequency response, the matched element and the specimen outline |
| Guide | A short guide at the end of the tabs: how the level in dB is calculated from the frequency response, with the formulas and how to read the plots |
| Output | A zip with the records, links, reports and manifest; the evaluation report as JSON |

Limits:
- The page uses a small reader for IFC2X3 and IFC4 models. It cannot edit a model.
- The profile was developed and checked on one wall, one instrument export, one laboratory form and three IFC versions of the wall. Use with other laboratories, instruments or building elements is not tested.
- The profile namespace is a placeholder (`https://example.org/vibro/`) until a persistent one is set up.

## Repository

| Path | Content |
|---|---|
| `index.html` | The page, self-contained; built from `app/` by `build_page.py` |
| `build_page.py` | Rebuilds `index.html` from `app/` (`python build_page.py`) |
| `app/` | Source of the page: `streamlit_app.py`, `vibro_ifc/` (reading files, records, shapes, matching, links, evaluation, view), `ifcopenshell/` (small stand-in IFC reader for the browser) |
| `app/profile/v0.7/` | The profile: `shapes_nfdi4ing.ttl` (14 named shapes, the master), `shapes_flat_validation.ttl` (derived set used to report each missing field once, at its own level), `cq/` (CQ1 to CQ8 as SPARQL), `property_levels.csv` (each property with its level and group) |
| `examples/` | A record with invented values, with and without a link, and a minimal IFC model of an invented wall |

## Citation and license

Ealin Sapkota, Hochschule für Technik Stuttgart; see `CITATION.cff`. License: CC BY 4.0 (see `LICENSE`).
