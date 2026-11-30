"""A small, pure-Python stand-in for the parts of IfcOpenShell that the v0.7 page uses, for the browser (Pyodide),
where IfcOpenShell itself is not available.

Reads IFC2X3 and IFC4 STEP files: entities and their attributes, inverse relations, units, materials and layers,
property sets, placements, and the body geometry of extrusions, faceted B-reps, tessellated face sets and mapped
items. A boolean result is read as its first operand (openings are not cut). Coordinates are returned in metres.
"""
from __future__ import annotations

import re
from typing import Any

from ifcopenshell import schema as _schema

version = "browser-reader"


class entity_instance:
    __slots__ = ("id", "_type", "_args", "_file")

    def __init__(self, id_: int, type_: str, args: list, file: "file"):
        self.id, self._type, self._args, self._file = id_, type_, args, file

    def is_a(self, name: str | None = None):
        if name is None:
            return _schema.camel(self._type)
        return _schema.is_subtype(self._type, name.upper())

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        inv = _schema.INVERSE.get(name)
        if inv:
            return self._file._inverse(self, name)
        attrs = _schema.attributes(self._type, self._file.schema)
        if name in attrs:
            i = attrs.index(name)
            return self._file._value(self._args[i]) if i < len(self._args) else None
        raise AttributeError(f"{_schema.camel(self._type)} has no attribute {name}")

    def __getitem__(self, i: int):
        return self._file._value(self._args[i])

    def __len__(self):
        return len(self._args)

    def __eq__(self, other):
        return isinstance(other, entity_instance) and other.id == self.id and other._file is self._file

    def __hash__(self):
        return hash(self.id)

    def __repr__(self):
        return f"#{self.id}={_schema.camel(self._type)}(...)"


class _Ref(int):
    pass


class _Typed:
    __slots__ = ("type", "value")

    def __init__(self, type_, value):
        self.type, self.value = type_, value


_ENT = re.compile(r"#(\d+)\s*=\s*([A-Za-z0-9_]+)\s*\(", re.S)


def _decode(s: str) -> str:
    s = s.replace("''", "'")

    def x2(m):
        h = m.group(1)
        return "".join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h), 4))
    s = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", x2, s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("latin-1"), s)
    s = re.sub(r"\\S\\(.)", lambda m: chr(ord(m.group(1)) + 128), s)
    return s


def _parse_args(text: str, pos: int):
    """Parse a parenthesised argument list starting after '('; return (list, position after ')')."""
    out, n = [], len(text)
    while pos < n:
        c = text[pos]
        if c in " \t\r\n,":
            pos += 1
        elif c == ")":
            return out, pos + 1
        elif c == "(":
            v, pos = _parse_args(text, pos + 1)
            out.append(v)
        elif c == "'":
            j = pos + 1
            while True:
                j = text.index("'", j)
                if j + 1 < n and text[j + 1] == "'":
                    j += 2
                    continue
                break
            out.append(_decode(text[pos + 1:j]))
            pos = j + 1
        elif c == "#":
            m = re.compile(r"#(\d+)").match(text, pos)
            out.append(_Ref(int(m.group(1))))
            pos = m.end()
        elif c == "$" or c == "*":
            out.append(None)
            pos += 1
        elif c == ".":
            j = text.index(".", pos + 1)
            v = text[pos + 1:j]
            out.append(True if v == "T" else False if v == "F" else None if v == "U" else v)
            pos = j + 1
        elif c.isalpha():
            m = re.compile(r"[A-Za-z0-9_]+").match(text, pos)
            name = m.group(0).upper()
            pos = m.end()
            while text[pos] in " \t\r\n":
                pos += 1
            inner, pos = _parse_args(text, pos + 1)
            out.append(_Typed(name, inner[0] if len(inner) == 1 else inner))
        else:
            m = re.compile(r"[-+0-9.eE]+").match(text, pos)
            tok = m.group(0)
            out.append(float(tok) if any(ch in tok for ch in ".eE") else int(tok))
            pos = m.end()
    return out, pos


class file:
    def __init__(self, text: str):
        m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", text)
        self.schema_identifier = (m.group(1) if m else "IFC4")
        self.schema = "IFC2X3" if self.schema_identifier.upper().startswith("IFC2X3") else "IFC4"
        self._raw: dict[int, tuple[str, list]] = {}
        data = text[text.find("DATA;"):]
        for em in _ENT.finditer(data):
            args, _ = _parse_args(data, em.end())
            self._raw[int(em.group(1))] = (em.group(2).upper(), args)
        self._cache: dict[int, entity_instance] = {}
        self._inv: dict[str, dict[int, list]] | None = None

    # ---- access
    def by_id(self, i: int) -> entity_instance:
        e = self._cache.get(i)
        if e is None:
            t, a = self._raw[i]
            e = self._cache[i] = entity_instance(i, t, a, self)
        return e

    def _value(self, v: Any):
        if isinstance(v, _Ref):
            return self.by_id(v) if v in self._raw else None
        if isinstance(v, list):
            return tuple(self._value(x) for x in v)
        if isinstance(v, _Typed):
            return v.value
        return v

    def by_type(self, name: str, include_subtypes: bool = True) -> list[entity_instance]:
        up = name.upper()
        return [self.by_id(i) for i, (t, _) in self._raw.items() if (t == up or (include_subtypes and _schema.is_subtype(t, up)))]

    def by_guid(self, guid: str) -> entity_instance:
        for i, (t, a) in self._raw.items():
            if a and a[0] == guid and isinstance(a[0], str) and _schema.is_subtype(t, "IFCROOT"):
                return self.by_id(i)
        raise RuntimeError(f"Instance #{guid} not found")

    def __iter__(self):
        return (self.by_id(i) for i in self._raw)

    # ---- inverse relations
    def _inverse(self, el: entity_instance, name: str):
        if self._inv is None:
            self._inv = {k: {} for k in _schema.INVERSE}
            for i, (t, a) in self._raw.items():
                for inv, (rel, forward, many) in _schema.INVERSE.items():
                    if not _schema.is_subtype(t, rel):
                        continue
                    attrs = _schema.attributes(t, self.schema)
                    if forward not in attrs:
                        continue
                    v = a[attrs.index(forward)] if attrs.index(forward) < len(a) else None
                    targets = v if isinstance(v, list) else [v]
                    for r in targets:
                        if isinstance(r, _Ref):
                            self._inv[inv].setdefault(int(r), []).append(i)
        return tuple(self.by_id(i) for i in self._inv[name].get(el.id, []))


def open(path: str) -> file:  # noqa: A001  (same name as IfcOpenShell)
    import builtins
    with builtins.open(path, "rb") as fh:
        raw = fh.read()
    return file(raw.decode("utf-8", errors="replace"))
