"""Read Polytec TXT exports (one file per scan point).  Files are never modified."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import numpy as np

HEADER = re.compile(r"Point Index:\t(\d+)\t\[x = ([-\d.eE+]+)\ty = ([-\d.eE+]+)\tz = ([-\d.eE+]+)\]")
NCOL = 7        # frequency, real X/Y/Z, imaginary X/Y/Z


@dataclass
class ScanPoint:
    name: str
    index: int
    x: float
    y: float
    z: float
    data: np.ndarray = field(repr=False)
    header_rows: int = 0
    sha256: str = ""
    size: int = 0

    @property
    def freq(self) -> np.ndarray:
        return self.data[:, 0]

    def levels_db(self) -> dict[str, np.ndarray]:
        """Level of |H| in dB re 1 m/s/N per component and the norm over X, Y, Z."""
        h = {c: self.data[:, i] + 1j * self.data[:, i + 3] for c, i in (("X", 1), ("Y", 2), ("Z", 3))}
        h["NORM"] = np.sqrt(sum(abs(v) ** 2 for v in h.values()))
        return {c: 20 * np.log10(np.maximum(abs(v), 1e-30)) for c, v in h.items()}


def read_point(name: str, raw: bytes) -> ScanPoint:
    """Parse one TXT export; raise ValueError with the reason if it cannot be read."""
    lines = raw.decode("latin-1").splitlines()
    m = HEADER.search("\n".join(lines[:6]))
    if not m:
        raise ValueError("no 'Point Index ... [x = .. y = .. z = ..]' header line")
    n0 = next((k for k, ln in enumerate(lines) if len(ln.split("\t")) >= NCOL and re.fullmatch(r"[-+\d.eE]+", ln.split("\t")[0].strip() or "x")), None)
    if n0 is None:
        raise ValueError("no numeric data rows found")
    try:
        a = np.array([[float(c) for c in ln.split("\t")] for ln in lines[n0:] if ln.strip()])
    except ValueError as exc:
        raise ValueError(f"non-numeric cell in the data rows ({exc})") from exc
    if a.ndim != 2 or a.shape[1] != NCOL:
        raise ValueError(f"expected {NCOL} columns, found {a.shape[1:] or 'ragged rows'}")
    if not np.isfinite(a).all():
        raise ValueError("NaN or inf in the data")
    return ScanPoint(name=name, index=int(m[1]), x=float(m[2]), y=float(m[3]), z=float(m[4]), data=a, header_rows=n0,
                     sha256=hashlib.sha256(raw).hexdigest(), size=len(raw))


def read_points(files: dict[str, bytes]) -> tuple[list[ScanPoint], dict[str, str]]:
    """Read all files; unreadable files, repeated point indices and a differing frequency axis are excluded with the reason."""
    points: list[ScanPoint] = []
    excluded: dict[str, str] = {}
    seen: dict[int, str] = {}
    for name in sorted(files):
        try:
            p = read_point(name, files[name])
        except ValueError as exc:
            excluded[name] = str(exc)
            continue
        if p.index in seen:
            excluded[name] = f"point index {p.index} already read from {seen[p.index]}"
            continue
        seen[p.index] = name
        points.append(p)
    if points:
        f0 = points[0].freq
        keep = []
        for p in points:
            if len(p.freq) != len(f0) or not np.allclose(p.freq, f0):
                excluded[p.name] = "frequency axis differs from the first file's"
            else:
                keep.append(p)
        points = keep
    return sorted(points, key=lambda p: p.index), excluded
