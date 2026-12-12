"""S3 Tier 1: detect moving parts on fused geometry by primitive fitting, in the canonical frame.

Each detector returns a list of regions (see ``regions.py``) with a ``role``. Faces are assigned
to the first region containing their centroid; the rest stay with the body. The cut follows
existing mesh edges (fused meshes from boolean unions carry the junction loops), and the holes
left on both sides are capped afterwards (``rigforge.blender.scene.cap_holes``).

Assumptions, valid for the procedural fixtures and to be measured on real assets (T-102):

* wheeled - wheels are cylinders with axles along X, standing on Z = 0, outboard of the body.
* rotor   - rotors are thin horizontal discs at the top of the asset.
* tracked - tracks are boxes along the sides touching the ground; the turret is a vertical
  cylinder on the hull top; the barrel is everything above the hull outside the turret.
"""

from __future__ import annotations

import numpy as np

from rigforge.geometry.cluster import single_linkage, thin
from rigforge.geometry.fit import circle_fit, ransac_circle
from rigforge.geometry.mesh import Mesh, face_islands, ground_contact
from rigforge.geometry.regions import contains


def _dims(V):
    lo, hi = V.min(0), V.max(0)
    return lo, hi, float(hi[2] - lo[2]), float(hi[1] - lo[1])


def _contact_clusters(mesh, L):
    pts = thin(ground_contact(mesh), 0.002 * L)
    if not len(pts):
        return []
    lab = single_linkage(pts[:, :2], 0.05 * L)
    return [pts[lab == k] for k in range(lab.max() + 1)]


def detect_wheels(mesh: Mesh, seed: int = 0) -> list[dict]:
    V = mesh.used_vertices()
    _, _, H, L = _dims(V)
    regions = []
    for cl in _contact_clusters(mesh, L):
        if len(cl) < 2:
            continue
        x0, x1 = cl[:, 0].min(), cl[:, 0].max()
        y0 = float(cl[:, 1].mean())
        if x1 - x0 < 0.005 * L:
            continue
        sel = (
            (V[:, 0] >= x0 - 1e-4 * L)
            & (V[:, 0] <= x1 + 1e-4 * L)
            & (np.abs(V[:, 1] - y0) < 0.2 * L)
            & (V[:, 2] < 0.6 * H)
        )
        pts = V[sel][:, 1:3]
        pts = thin(pts, 0.001 * L)

        def accept(c, r, y0=y0):
            return 0.02 * L < r < 0.3 * L and abs(c[1] - r) < 0.08 * r and abs(c[0] - y0) < 0.5 * r

        fit = ransac_circle(pts, tol=0.004 * L, seed=seed, accept=accept)
        if fit is None:
            continue
        c, r, _ = fit
        regions.append({
            "role": "wheel",
            "type": "cylinder",
            "center": [float((x0 + x1) / 2), float(c[0]), float(c[1])],
            "axis": [1.0, 0.0, 0.0],
            "radius": float(r * 1.02 + 0.001 * L),
            "half_length": float((x1 - x0) / 2 + 0.002 * L),
        })
    return regions


def detect_rotors(mesh: Mesh, seed: int = 0) -> list[dict]:
    V = mesh.used_vertices()
    lo, hi, H, _ = _dims(V)
    L = float(max(hi[0] - lo[0], hi[1] - lo[1]))
    n, c = mesh.normals, mesh.centroids
    top = (n[:, 2] > 0.98) & (c[:, 2] > hi[2] - 0.02 * H)
    if not top.any():
        return []
    Ft = mesh.F[top]
    lab = face_islands(Ft, len(mesh.V))  # each rotor's top cap is one connected patch
    regions = []
    for k in range(lab.max() + 1):
        pts = mesh.V[np.unique(Ft[lab == k])]
        if len(pts) < 6:
            continue
        cen, r = circle_fit(pts[:, :2])
        zt = float(pts[:, 2].max())
        down = (n[:, 2] < -0.98) & (np.linalg.norm(c[:, :2] - cen, axis=1) < r) & (c[:, 2] < zt) & (
            c[:, 2] > zt - 0.5 * r
        )
        if not down.any():
            continue
        zb = float(c[down, 2].max())
        regions.append({
            "role": "rotor",
            "type": "cylinder",
            "center": [float(cen[0]), float(cen[1]), (zt + zb) / 2],
            "axis": [0.0, 0.0, 1.0],
            "radius": float(r * 1.02 + 0.001 * L),
            "half_length": float((zt - zb) / 2 + 0.002 * H),
        })
    return regions


def detect_tracked(mesh: Mesh, seed: int = 0) -> list[dict]:
    V = mesh.used_vertices()
    lo, hi, H, L = _dims(V)
    d = 0.002 * L
    regions: list[dict] = []
    for cl in _contact_clusters(mesh, L):
        if np.ptp(cl[:, 1]) < 0.4 * L:
            continue
        x0, x1 = cl[:, 0].min(), cl[:, 0].max()
        inx = (V[:, 0] >= x0 - 1e-4 * L) & (V[:, 0] <= x1 + 1e-4 * L)
        tv = V[inx]
        regions.append({
            "role": "track",
            "type": "box",
            "min": [float(x0 - d), float(tv[:, 1].min() - d), float(-d)],
            "max": [float(x1 + d), float(tv[:, 1].max() + d), float(tv[:, 2].max() + d)],
        })
    n, c, a = mesh.normals, mesh.centroids, mesh.areas
    up = n[:, 2] > 0.98
    for reg in regions:
        up &= ~contains(reg, c)
    if not up.any():
        return regions
    levels = np.round(c[up, 2] / (0.005 * L)).astype(np.int64)
    uniq, inv = np.unique(levels, return_inverse=True)
    area = np.bincount(inv, weights=a[up])
    top_level = uniq.max()
    roof = up.copy()
    roof[up] = levels == top_level
    if len(uniq) < 2:
        return regions
    below = uniq < top_level
    z_hull = float(c[up][levels == uniq[below][np.argmax(area[below])], 2].mean())
    rv = mesh.V[np.unique(mesh.F[roof])]
    cen, R = circle_fit(rv[:, :2])
    z0, z1 = z_hull + d, float(hi[2]) + d  # turret spans the hull top to the roof
    turret = {
        "role": "turret",
        "type": "cylinder",
        "center": [float(cen[0]), float(cen[1]), (z0 + z1) / 2],
        "axis": [0.0, 0.0, 1.0],
        "radius": float(R * 1.01 + d),
        "half_length": (z1 - z0) / 2,
    }
    big = 10 * L
    barrel = {
        "role": "barrel",
        "type": "box",
        "min": [-big, -big, float(z_hull + d)],
        "max": [big, big, big],
    }
    return regions + [turret, barrel]


DETECTORS = {"wheeled": detect_wheels, "rotor": detect_rotors, "tracked": detect_tracked}
