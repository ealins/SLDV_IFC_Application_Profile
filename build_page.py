"""Build index.html from app/: the Streamlit page and its files, run in the browser by stlite (Streamlit on Pyodide).

    python build_page.py

The page is self-contained: the files of app/ are embedded in index.html. Python and the packages are loaded in the
browser from public servers when the page starts.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app"
STLITE = "1.12.2"
# from the Pyodide distribution
PYODIDE_PACKAGES = ["numpy", "pandas", "lxml", "networkx", "narwhals", "pyparsing", "typing-extensions", "packaging"]
# pure-Python packages from PyPI, pinned; python-multipart and itsdangerous are needed by stlite itself
WHEELS = ["plotly==7.1.0", "rdflib==7.6.0", "pyshacl==0.40.2", "owlrl==7.6.2", "prettytable==3.19.0", "wcwidth==0.9.5",
          "html5rdf==1.2.1", "python-docx==1.2.0", "python-multipart==0.0.34", "itsdangerous==2.2.0"]
SUFFIXES = {".py", ".rq", ".ttl", ".csv"}

HEAD = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, shrink-to-fit=no">
<title>VIBRO-IFC Profile v0.7 (NFDI4Ing)</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@stlite/browser@{STLITE}/build/stlite.css">
<style>html,body{{margin:0;background:#08131F}} #boot{{color:#E8F0FA;font:15px system-ui,sans-serif;padding:24px}}</style>
</head>
<body>
<div id="root"><div id="boot">Loading the page in your browser (the first start takes about a minute)…</div></div>
<script type="module">
import {{ mount }} from "https://cdn.jsdelivr.net/npm/@stlite/browser@{STLITE}/build/stlite.js";
const cfg = '''
TAIL = '''

cfg.streamlitConfig = {"theme.base": "dark", "theme.primaryColor": "#62D6C8", "theme.backgroundColor": "#08131F",
  "theme.secondaryBackgroundColor": "#10243A", "theme.textColor": "#E8F0FA", "client.toolbarMode": "minimal"};
mount(cfg, document.getElementById("root"));
</script>
</body>
</html>
'''


def main() -> None:
    files = {p.relative_to(APP).as_posix(): p.read_text(encoding="utf-8")
             for p in sorted(APP.rglob("*")) if p.is_file() and p.suffix in SUFFIXES and "__pycache__" not in p.parts}
    cfg = {"entrypoint": "streamlit_app.py", "requirements": PYODIDE_PACKAGES + WHEELS, "streamlitConfig": {}, "files": files}
    (ROOT / "index.html").write_text(HEAD + json.dumps(cfg, indent=1) + ";" + TAIL, encoding="utf-8")
    print(f"{len(files)} files embedded in index.html")


if __name__ == "__main__":
    main()
