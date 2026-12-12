"""S5 Pivot: pivot, axis and joint per moving part (FR-15), and physics measures (FR-23).

Axis sign conventions (positive rotation about the axis is the natural motion):

* wheel  +X        positive spin rolls the vehicle forward (-Y)
* steer  +Z        positive = steer left (toward +X)
* rotor  +Z
* turret +Z
* barrel -X        positive = elevate (muzzle up); for a barrel pointing -Y
* door   -Z (L) / +Z (R), hinge at the front edge; positive = open outward
"""

from __future__ import annotations

import numpy as np

from rigforge.families import BARREL_LIMITS, DOOR_LIMITS, STEER_LIMITS
from rigforge.geometry.fit import circle_fit
from rigforge.geometry.mesh import Mesh
from rigforge.geometry.naming import shape


def _basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ref = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(axis, ref)
    u /= np.linalg.norm(u)
    return u, np.cross(axis, u)


def _snap(v: np.ndarray, tol_deg: float = 2.0) -> np.ndarray:
    """Snap an axis onto a coordinate axis when within ``tol_deg`` (removes fitting noise)."""
    v = v / np.linalg.norm(v)
    k = int(np.argmax(np.abs(v)))
    if np.degrees(np.arccos(min(1.0, abs(v[k])))) < tol_deg:
        out = np.zeros(3)
        out[k] = np.sign(v[k])
        return out
    return v


def cylinder(m: Mesh, axis: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Centre, radius and width of a round part about ``axis`` (rim-vertex circle fit)."""
    V = m.used_vertices()
    u, w = _basis(axis)
    p2 = np.column_stack([V @ u, V @ w])
    c0 = p2.mean(0)
    d = np.linalg.norm(p2 - c0, axis=1)
    rim = d >= 0.9 * d.max()
    c, r = circle_fit(p2[rim])
    along = V @ axis
    mid = (along.max() + along.min()) / 2
    centre = c[0] * u + c[1] * w + mid * axis
    return centre, float(r), float(np.ptp(along))


def joint_for(role: str, m: Mesh, name: str, front_axle: bool) -> tuple[dict, dict]:
    """Return (joint, physics measures) for a moving part."""
    s = shape(m)
    if role == "wheel":
        axis = _snap(s.thin_axis * np.sign(s.thin_axis[0] or 1))
        centre, r, width = cylinder(m, axis)
        joint = {"type": "continuous", "pivot": centre, "axis": axis, "limits": None}
        if front_axle:
            joint["steer"] = {"axis": [0.0, 0.0, 1.0], "limits": list(STEER_LIMITS)}
        return joint, {"shape": "sphere", "radius": r, "width": width}
    if role == "rotor":
        axis = _snap(s.thin_axis * np.sign(s.thin_axis[2] or 1))
        centre, r, width = cylinder(m, axis)
        return {"type": "continuous", "pivot": centre, "axis": axis, "limits": None}, {
            "shape": "convex", "radius": r, "width": width}
    if role == "turret":
        axis = np.array([0.0, 0.0, 1.0])
        centre, r, _ = cylinder(m, axis)
        centre[2] = m.used_vertices()[:, 2].min()
        return {"type": "continuous", "pivot": centre, "axis": axis, "limits": None}, {
            "shape": "convex", "radius": r}
    if role == "barrel":
        d = s.long_axis * (1 if s.long_axis[1] < 0 else -1)  # toward the front
        V = m.used_vertices()
        proj = (V - s.centroid) @ d
        mid = s.centroid + d * (proj.max() + proj.min()) / 2
        perp = (V - mid) - np.outer((V - mid) @ d, d)
        radius = float(np.linalg.norm(perp, axis=1).max())
        pivot = mid + d * (proj.min() - (proj.max() + proj.min()) / 2)
        axis = _snap(np.cross(d, [0.0, 0.0, 1.0]))
        return {"type": "revolute", "pivot": pivot, "axis": axis, "limits": list(BARREL_LIMITS)}, {
            "shape": "capsule", "radius": radius, "length": float(np.ptp(proj))}
    if role == "door":
        lo, hi = s.bbox
        left = s.centroid[0] > 0
        x = hi[0] if left else lo[0]
        pivot = np.array([x, lo[1], (lo[2] + hi[2]) / 2])
        axis = np.array([0.0, 0.0, -1.0 if left else 1.0])
        return {"type": "revolute", "pivot": pivot, "axis": axis, "limits": list(DOOR_LIMITS)}, {
            "shape": "convex"}
    raise ValueError(f"no joint rule for role {role!r} ({name})")
