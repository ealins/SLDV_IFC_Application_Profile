"""Consistency between what was built and what the inputs are now.

The build writes a manifest of digests: every TXT file, the context, the IFC file and the locked elements.
check() compares the current inputs with it and reports what is out of date and which records it affects.
This is reported beside the M/R/O result and never changes a level: M, R and O remain the rule of the profile.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from vibro_ifc.builder import ldv_validity as V


def digest_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def digest_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def build_manifest(txt_files: dict[str, bytes], ctx: dict[str, Any], ifc_name: str | None, ifc_bytes: bytes | None, docs: dict[str, Any], elements: dict[str, str]) -> dict[str, Any]:
    return {
        "built_at": datetime.datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "mode": "with_ifc" if ifc_bytes is not None else "without_ifc",
        "txt": {n: digest_bytes(b) for n, b in txt_files.items()},
        "context": digest_json(ctx),
        "ifc": {"name": ifc_name, "sha256": digest_bytes(ifc_bytes)} if ifc_bytes is not None else None,
        "elements": elements,                      # locked GlobalId -> element fingerprint
        "records": {name: digest_json(doc) for name, doc in docs.items()},
    }


def check(manifest: dict[str, Any] | None, txt_files: dict[str, bytes], ctx: dict[str, Any], ifc_name: str | None, ifc_bytes: bytes | None) -> dict[str, Any]:
    """Compare the current inputs with the last build.  -> {"stale": bool, "rows": [{input, item, status, effect}]}"""
    rows: list[dict[str, str]] = []
    if not manifest:
        return {"stale": False, "rows": [], "note": "nothing built yet"}
    add = lambda inp, item, status, effect="": rows.append({"input": inp, "item": item, "status": status, "effect": effect})
    built = manifest["txt"]
    for name, sha in built.items():
        if name not in txt_files:
            add("Measurement", name, "MISSING", "point record and its links point to a file that is no longer there")
        elif digest_bytes(txt_files[name]) != sha:
            add("Measurement", name, "CHANGED", "point record (checksum, frequency axis) and the links of this point are out of date")
    for name in txt_files:
        if name not in built:
            add("Measurement", name, "NEW", "no point record yet; rebuilding adds one that names the campaign with dcat:inSeries")
    if digest_json(ctx) != manifest["context"]:
        add("Context", "laboratory context", "CHANGED", "campaign record and the laboratory nodes are out of date")
    old = manifest.get("ifc")
    if old is None and ifc_bytes is not None:
        add("IFC", ifc_name or "model", "NEW", "no links yet; rebuilding with the IFC matches the element and writes the links")
    elif old is not None and ifc_bytes is None:
        add("IFC", old["name"], "REMOVED", "the links can no longer be verified against the model")
    elif old is not None and ifc_bytes is not None and digest_bytes(ifc_bytes) != old["sha256"]:
        effect = "model digest in the links differs; the element is checked below"
        add("IFC", ifc_name or old["name"], "CHANGED", effect)
        if manifest.get("elements") and V.have_ifcopenshell():
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "model.ifc"
                path.write_bytes(ifc_bytes)
                state = V.check_elements(str(path), manifest["elements"])
            for guid, st in state.items():
                add("IFC", f"element {guid}", st.upper() if st != "ok" else "UNCHANGED",
                    {"ok": "the element is unchanged: the link still holds; only the stored model state is old",
                     "CHANGED": "the element changed after linking: re-run the match and confirm (alternative flow 4a)",
                     "MISSING": "the GlobalId is not in the model any more: the links are broken",
                     "unchecked": "the geometry could not be checked"}[st])
    stale = any(r["status"] in ("MISSING", "CHANGED", "NEW", "REMOVED") for r in rows)
    return {"stale": stale, "rows": rows, "note": "inputs match the last build" if not stale else "inputs differ from the last build: rebuild to bring the records up to date"}
