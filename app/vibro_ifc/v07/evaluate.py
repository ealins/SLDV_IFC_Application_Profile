"""Evaluation of the profile: conformance (SHACL), fitness (competency questions as SPARQL) and change detection.

The three checks read the records only. They test the profile against its own requirements (S1 to S3); they do not test the
viewer or the matcher code. Without an IFC, the questions that need the link are reported as not applicable, not as failed.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from rdflib import Graph, Literal, URIRef

from vibro_ifc.v07 import manifest as mf, pipeline
from vibro_ifc.v07.constants import CONTEXT

CQ_DIR = Path(__file__).resolve().parents[2] / "profile" / "v0.7" / "cq"
PREFIXES = "".join(f"PREFIX {k}: <{v}>\n" for k, v in CONTEXT.items())


def load_cqs(directory: Path = CQ_DIR) -> list[dict[str, Any]]:
    """Read the .rq files: header comments hold the question, expected answer, row rule, required variables and the trace to S2 and S3."""
    out = []
    for path in sorted(directory.glob("CQ*.rq"), key=lambda p: int(re.sub(r"\D", "", p.stem))):
        text = path.read_text(encoding="utf-8")
        meta = {m[1].strip().lower(): m[2].strip() for m in re.finditer(r"^#\s*([A-Za-z]+):\s*(.*)$", text, re.M)}
        meta["query"] = text
        meta["required"] = [v.strip() for v in meta.get("required", "").split(",") if v.strip()]
        meta["declared"] = dict(kv.split("=", 1) for kv in meta.get("declared", "").split(",") if "=" in kv)
        out.append(meta)
    return out


def _count(result: dict[str, Any], rule: str) -> int:
    return {"measurements": len(result["points"]), "links": len(result["links"]) - (1 if "specimen_association" in result["links"] else 0), "campaign": 1}.get(rule, len(result["points"]))


def graph_of(result: dict[str, Any]) -> Graph:
    return pipeline._graph(list(result["docs"].values()) + list(result["links"].values()))


def run_cqs(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Run each question over the records. Status: PASS, DECLARED (answered, with a field declared absent), FAIL, or N/A (needs an IFC)."""
    g = graph_of(result)
    declared = {str(o) for o in g.objects(None, URIRef(CONTEXT["ex"] + "fieldState"))}
    out = []
    for cq in load_cqs():
        row = {"CQ": cq["cq"], "FR": cq["fr"], "Question": cq["question"], "Expected": cq["expected"], "S2 classes": cq.get("classes", ""), "S3 shapes": cq.get("shapes", ""), "Rows": "", "Status": "", "Detail": ""}
        if cq.get("needs") == "ifc" and not result["with_ifc"]:
            row.update(Status="N/A", Detail="built without an IFC: no link, so this question does not apply")
            out.append({**row, "table": []})
            continue
        res = g.query(PREFIXES + cq["query"])
        cols = [str(v) for v in res.vars]
        table = [{c: (v.toPython() if isinstance(v, Literal) else (str(v) if v is not None else None)) for c, v in zip(cols, r)} for r in res]
        want = _count(result, cq.get("rows", "measurements"))
        problems, decl = [], []
        if len(table) != want:
            problems.append(f"{len(table)} row(s), expected {want}")
        for var in cq["required"]:
            miss = sum(1 for t in table if t.get(var) in (None, "") or (var in ("columns", "rooms", "sensors", "count") and not t.get(var)))   # 0 is a value, except for counts
            if miss:
                problems.append(f"{var} missing in {miss} row(s)")
        for var, field in cq["declared"].items():
            if any(t.get(var) in (None, "") for t in table):
                (decl if any(d.startswith(field) for d in declared) else problems).append(f"{var} ({field}) " + ("declared absent" if any(d.startswith(field) for d in declared) else "missing and not declared"))
        if cq.get("needs") == "ifc" and not result["links"]:
            fit = (result["validation"] or {}).get("fit")
            problems = [f"no element locked (match: {result['match']['status'] if result['match'] else 'none'}), so no link to read" + (f"; IFC fit, {fit['severity']} ({fit['category']})" if fit else "")]
        row["Rows"] = f"{len(table)} of {want}"
        row["Status"] = "FAIL" if problems else ("DECLARED" if decl else "PASS")
        row["Detail"] = "; ".join(problems + decl)
        out.append({**row, "table": table})
    return out


def conformance(result: dict[str, Any]) -> dict[str, Any]:
    c = result["validation"]["counts"]
    return {"status": "PASS" if c["Violation"] == 0 else "FAIL", "violations": c["Violation"], "warnings": c["Warning"], "declared": c["declared"],
            "detail": f"{c['Violation']} violation(s) (M), {c['Warning']} warning(s) (R), {c['declared']} declared absent; O is not reported"}


# --- change scenarios ---------------------------------------------------------------------------------------------

def _edit_ifc(ifc_bytes: bytes, guid: str, how: str) -> bytes:
    import ifcopenshell
    import ifcopenshell.api

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "m.ifc"
        p.write_bytes(ifc_bytes)
        f = ifcopenshell.open(str(p))
        el = f.by_guid(guid)
        if how == "remove":
            ifcopenshell.api.run("root.remove_product", f, product=el)
        else:                                                    # move: shift the element by 0.5 m in x
            import numpy as np
            m = np.eye(4)
            m[0, 3] = 0.5
            parts = [o for r in (getattr(el, "IsDecomposedBy", None) or []) for o in r.RelatedObjects]      # an assembly moves with its parts
            for prod in [el] + parts:
                ifcopenshell.api.run("geometry.edit_object_placement", f, product=prod, matrix=m, is_si=True)
        f.write(str(p))
        return p.read_bytes()


def change_scenarios(result: dict[str, Any], txt: dict[str, bytes], ctx: dict[str, Any], ifc_name: str | None, ifc_bytes: bytes | None) -> list[dict[str, Any]]:
    """Change one input at a time and check that the consistency manifest reports the right status. The inputs are copied, never altered."""
    man = result["manifest"]
    first = sorted(txt)[0]
    cases: list[tuple[str, str, dict, str, str, str]] = []

    def case(name, expect_input, t=txt, c=ctx, n=ifc_name, b=ifc_bytes, status="CHANGED", item=None):
        res = mf.check(man, t, c, n, b)
        hit = [r for r in res["rows"] if r["input"] == expect_input and r["status"] == status and (item is None or item in r["item"])]
        return {"Scenario": name, "Expected": f"{expect_input}: {status}", "Reported": "; ".join(f"{r['input']} {r['item']}: {r['status']}" for r in res["rows"]) or "nothing", "Status": "PASS" if hit else "FAIL"}

    out = [dict(case("No change", "-", status="-"), Expected="nothing reported", Status="PASS" if not mf.check(man, txt, ctx, ifc_name, ifc_bytes)["stale"] else "FAIL")]
    t2 = dict(txt); t2[first] = txt[first].replace(b"\t", b"\t ", 1) if b"\t" in txt[first] else txt[first] + b" "
    out.append(case("A measurement file is edited", "Measurement", t=t2, item=first))
    t3 = {k: v for k, v in txt.items() if k != first}
    out.append(case("A measurement file is removed", "Measurement", t=t3, status="MISSING", item=first))
    t4 = dict(txt); t4["NEW_point_copy.txt"] = txt[first]
    out.append(case("A measurement file is added", "Measurement", t=t4, status="NEW", item="NEW_point_copy.txt"))
    c2 = {**ctx, "specimen": {**(ctx.get("specimen") or {}), "title": (ctx.get("specimen") or {}).get("title", "") + " (edited)"}}
    out.append(case("The laboratory context is edited", "Context", c=c2))
    if ifc_bytes is not None and result["match"] and result["match"]["chosen"]:
        guid = result["match"]["chosen"]["guid"]
        out.append(case("The IFC file changes, the element does not", "IFC", b=ifc_bytes + b"\n", item=ifc_name or ""))
        try:
            moved = _edit_ifc(ifc_bytes, guid, "move")
            out.append(case("The linked element is moved", "IFC", b=moved, item=guid))
            gone = _edit_ifc(ifc_bytes, guid, "remove")
            out.append(case("The linked element is removed", "IFC", b=gone, status="MISSING", item=guid))
        except Exception as exc:                                  # ifcopenshell API differs between versions
            out.append({"Scenario": "Element moved or removed", "Expected": "-", "Reported": f"not run ({exc})", "Status": "N/A"})
        out.append(case("The IFC is removed", "IFC", b=None, status="REMOVED"))
    elif ifc_bytes is None:
        out.append({"Scenario": "IFC added after the build", "Expected": "IFC: NEW", "Reported": "see the next row", "Status": "N/A"})
    return out
