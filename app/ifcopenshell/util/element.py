"""Material of an element (directly or through its type), for the browser reader."""
from __future__ import annotations


def get_material(el, should_skip_usage: bool = False, should_inherit: bool = True):
    for rel in getattr(el, "HasAssociations", ()) or ():
        if rel.is_a("IfcRelAssociatesMaterial"):
            mat = rel.RelatingMaterial
            if should_skip_usage and mat is not None and mat.is_a("IfcMaterialLayerSetUsage"):
                return mat.ForLayerSet
            return mat
    if should_inherit:
        f = el._file
        for rel in f.by_type("IfcRelDefinesByType"):
            if any(o.id == el.id for o in rel[4] or ()):
                t = rel[5]
                if t is not None:
                    return get_material(t, should_skip_usage, False)
    return None


def get_psets(el, psets_only: bool = False, qtos_only: bool = False):
    out = {}
    for rel in getattr(el, "IsDefinedBy", ()) or ():
        if not rel.is_a("IfcRelDefinesByProperties"):
            continue
        d = rel.RelatingPropertyDefinition
        if d is None or not d.is_a("IfcPropertySet"):
            continue
        out[d.Name] = {p.Name: p.NominalValue for p in (d.HasProperties or ()) if p.is_a("IfcPropertySingleValue")}
    return out
