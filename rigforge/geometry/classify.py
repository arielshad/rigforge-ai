"""S1 Analyse: pose-independent geometric features and the heuristic family classifier.

Features are measured in a yaw-normalised frame: Z is taken as up (importers convert Y-up formats),
and the horizontal axes are the principal axes of the area-weighted surface in the XY plane.

Rules (documented thresholds; tuned on procedural fixtures only, see docs/01-research.md 3.5):

* rotor   - nearly square footprint (W/L >= 0.7) and flat (H/L <= 0.5)
* tracked - elongated, low, and the ground contact runs along most of the length (tracks)
* wheeled - elongated, low, ground contact at a few separate points (wheels)
* unknown - anything else (chairs, spheres, soup)
"""

from __future__ import annotations

import numpy as np

from rigforge.geometry.cluster import single_linkage, thin
from rigforge.geometry.mesh import Mesh, ground_contact

CONFIDENCE_THRESHOLD = 0.6


def horizontal_axes(mesh: Mesh) -> np.ndarray:
    """2x2 matrix whose columns are the major and minor horizontal principal axes."""
    _, C = mesh.surface_covariance()
    vals, vecs = np.linalg.eigh(C[:2, :2])
    return vecs[:, np.argsort(vals)[::-1]]


def features(mesh: Mesh) -> dict:
    V = mesh.used_vertices()
    zmin, zmax = V[:, 2].min(), V[:, 2].max()
    H = float(zmax - zmin)
    ax = horizontal_axes(mesh)
    proj = V[:, :2] @ ax
    ext = proj.max(0) - proj.min(0)
    L, W = float(ext[0]), float(ext[1])
    if L <= 0:
        return {"L": 0.0, "W": 0.0, "H": H, "w_l": 0.0, "h_l": 0.0, "coverage": 0.0, "contacts": 0}
    contact = ground_contact(mesh)
    along = contact[:, :2] @ ax[:, 0]
    bins = np.floor((along - proj[:, 0].min()) / L * 100).clip(0, 99).astype(int)
    coverage = len(np.unique(bins)) / 100.0
    pts = thin(contact[:, :2], 0.01 * L)
    contacts = int(single_linkage(pts, 0.05 * L).max() + 1) if len(pts) else 0
    return {
        "L": L,
        "W": W,
        "H": H,
        "w_l": W / L,
        "h_l": H / L,
        "coverage": float(coverage),
        "contacts": contacts,
    }


def _margin(value: float, threshold: float, scale: float, above: bool) -> float:
    m = (value - threshold) if above else (threshold - value)
    return float(np.clip(m / scale, 0.0, 1.0))


def classify(f: dict) -> tuple[str, float]:
    """Return (family, confidence in [0, 1])."""
    if f["L"] <= 0:
        return "unknown", 0.0
    wl, hl, cov = f["w_l"], f["h_l"], f["coverage"]
    if wl >= 0.7 and hl <= 0.5:
        m = min(_margin(wl, 0.7, 0.1, True), _margin(hl, 0.5, 0.1, False))
        return "rotor", 0.5 + 0.5 * m
    if wl < 0.7 and hl <= 0.65:
        shape = min(_margin(wl, 0.7, 0.1, False), _margin(hl, 0.65, 0.1, False))
        if cov >= 0.45:
            return "tracked", 0.5 + 0.5 * min(shape, _margin(cov, 0.45, 0.15, True))
        if cov <= 0.3 and f["contacts"] >= 3:
            return "wheeled", 0.5 + 0.5 * min(shape, _margin(cov, 0.3, 0.1, False))
    return "unknown", 0.0
