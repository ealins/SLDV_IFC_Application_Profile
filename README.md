# VIBRO-IFC: SLDV–IFC application profile, browser checker

A web page that checks metadata records for scanning laser Doppler vibrometer (SLDV) measurements against the application profile, with an optional link to an element of an IFC building model.

**Open the page:** https://ealins.github.io/ifc-acoustic-lifecycle-assesment/

The first start takes about a minute: the page loads Python and its packages from public servers (cdn.jsdelivr.net, pypi.org). Files chosen on the page are read in the browser and are not uploaded.

| Path | Content |
|---|---|
| `index.html` | The page, self-contained (stlite: Streamlit running in the browser) |
| `app/` | Source of the page: `streamlit_app.py`, `vibro_ifc/` (records, shapes, links, competency questions), `ifcopenshell/` (small stand-in IFC reader for the browser), `profile/v0.7/` (SHACL shapes and competency questions) |
| `examples/` | A record with invented values, with and without a link, and a minimal IFC model of an invented wall |

The profile is written as SHACL shapes in the style of the NFDI4Ing metadata profiles. Each property has a level: M (mandatory, a missing value is a violation), R (recommended, a warning) or O (optional, information).

License: CC BY 4.0 (see `LICENSE`).
