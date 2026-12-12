"""S4 Name: roles from geometry and position, names from role and quadrant (FR-13, FR-14, FR-16).

Position suffixes come from the canonical frame only (front = -Y, left = +X, matching Blender's
``.L`` = +X convention for assets facing -Y), never from input object names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from rigforge.geometry.fit import principal_axes
from rigforge.geometry.mesh import Mesh, sample_points

NAME_RE = re.compile(
    r"^[A-Z][A-Za-z0-9]*_(Body|Wheel_(F|R|M[0-9]+)(L|R)|Door_(L|R)|Rotor_(FL|FR|RL|RR|[0-9]{2})"
    r"|Gear_(L|R|N)|Turret|Barrel|Track_(L|R)|Hatch)$"
)


@dataclass
class Shape:
    centroid: np.ndarray
    bbox: np.ndarray  # (2, 3)
    ext: np.ndarray  # extents along principal axes, descending
    axes: np.ndarray  # columns = principal axes, descending variance
    area: float

    @property
    def thin_axis(self) -> np.ndarray:
        return self.axes[:, 2]

    @property
    def long_axis(self) -> np.ndarray:
        return self.axes[:, 0]


def shape(m: Mesh) -> Shape:
    p = sample_points(m, 3000, seed=0)
    mu, _, axes = principal_axes(p)
    V = m.used_vertices()
    proj = (V - mu) @ axes
    ext = proj.max(0) - proj.min(0)
    order = np.argsort(ext)[::-1]
    c = (m.centroids * m.areas[:, None]).sum(0) / m.areas.sum()
    return Shape(c, m.bbox(), ext[order], axes[:, order], m.area)


def _round(s: Shape, tol: float = 0.12) -> bool:
    return abs(s.ext[0] - s.ext[1]) / s.ext[0] < tol


def roles(parts: list[Mesh], family: str) -> list[tuple[str, float]]:
    """Role and confidence per part. The largest part is the body."""
    shapes = [shape(p) for p in parts]
    allv = np.concatenate([p.used_vertices() for p in parts])
    lo, hi = allv.min(0), allv.max(0)
    H, W, L = hi[2] - lo[2], hi[0] - lo[0], hi[1] - lo[1]
    body = int(np.argmax([s.area for s in shapes]))
    out = []
    for i, s in enumerate(shapes):
        if i == body:
            out.append(("body", 1.0))
            continue
        a, b, c = s.ext[2], s.ext[1], s.ext[0]
        on_ground = s.bbox[0, 2] < lo[2] + 0.03 * H
        role = "other"
        if family == "wheeled":
            if _round(s) and a < 0.85 * b and on_ground and abs(s.thin_axis[0]) > 0.9:
                role = "wheel"
            elif a < 0.15 * b and abs(s.thin_axis[0]) > 0.9 and not on_ground:
                role = "door"
        elif family == "rotor":
            if _round(s) and a < 0.2 * b and abs(s.thin_axis[2]) > 0.9 and s.centroid[2] > lo[2] + 0.6 * H:
                role = "rotor"
        elif family == "tracked":
            xy = s.bbox[1, :2] - s.bbox[0, :2]
            if c > 4 * b and s.centroid[2] > lo[2] + 0.5 * H:
                role = "barrel"
            elif on_ground and xy[1] > 0.5 * L and abs(s.centroid[0]) > 0.25 * W:
                role = "track"
            elif s.centroid[2] > lo[2] + 0.55 * H and abs(xy[0] - xy[1]) / max(xy) < 0.15:
                role = "turret"
        out.append((role, 1.0 if role != "other" else 0.0))
    return out


def names(asset: str, family: str, parts: list[Mesh], part_roles: list[str]) -> tuple[list[str | None], list[str]]:
    """Return (name per part, issues). Parts with role 'other' get None (merged into the body)."""
    cen = [shape(p).centroid for p in parts]
    out: list[str | None] = [None] * len(parts)
    issues: list[str] = []
    side = lambda x: "L" if x > 0 else "R"  # noqa: E731
    for i, r in enumerate(part_roles):
        if r == "body":
            out[i] = f"{asset}_Body"
        elif r in ("door", "track"):
            out[i] = f"{asset}_{r.capitalize()}_{side(cen[i][0])}"
        elif r in ("turret", "barrel"):
            out[i] = f"{asset}_{r.capitalize()}"
    wheels = [i for i, r in enumerate(part_roles) if r == "wheel"]
    if wheels:
        ys = np.array([[cen[i][1]] for i in wheels])
        radius = np.mean([np.ptp(parts[i].used_vertices()[:, 2]) / 2 for i in wheels])
        from rigforge.geometry.cluster import single_linkage

        lab = single_linkage(ys, 0.5 * radius)
        axle_y = [ys[lab == k].mean() for k in range(lab.max() + 1)]
        order = np.argsort(axle_y)  # front (-Y) first
        rank = {int(k): j for j, k in enumerate(order)}
        n_axles = len(order)
        for w, k in zip(wheels, lab, strict=True):
            j = rank[int(k)]
            pos = "F" if j == 0 else ("R" if j == n_axles - 1 else f"M{j}")
            if n_axles == 1:
                issues.append("only one axle found")
            out[w] = f"{asset}_Wheel_{pos}{side(cen[w][0])}"
    rotors = [i for i, r in enumerate(part_roles) if r == "rotor"]
    if rotors:
        quads = {(cen[i][1] < 0, cen[i][0] > 0) for i in rotors}
        if len(rotors) == 4 and len(quads) == 4:
            for i in rotors:
                fr = "F" if cen[i][1] < 0 else "R"
                out[i] = f"{asset}_Rotor_{fr}{side(cen[i][0])}"
        else:
            # 01..N counter-clockwise seen from above, starting at the front (-Y) toward the left (+X)
            ang = [np.arctan2(cen[i][0], -cen[i][1]) % (2 * np.pi) for i in rotors]
            ang = [a if a < 2 * np.pi - 1e-3 else 0.0 for a in ang]
            for k, j in enumerate(np.argsort(ang, kind="stable")):
                out[rotors[j]] = f"{asset}_Rotor_{k + 1:02d}"
    return out, issues


def bone_name(asset: str, part_name: str) -> str:
    return part_name[len(asset) + 1 :]


def parent_role(family: str, role: str) -> str | None:
    if role == "body":
        return None
    if role == "barrel":
        return "turret"
    return "body"
