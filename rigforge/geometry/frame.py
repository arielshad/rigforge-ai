"""S2 Orient and scale: canonical frame (metres, +Z up, forward = -Y, on Z = 0, centred on X/Y).

Up is taken from the importer (glTF/OBJ/FBX importers convert Y-up to Blender Z-up); the
remaining unknowns are heading (yaw, including front/rear) and scale.

Heading cues per family, each a signed number whose magnitude relative to ``CUE_THRESHOLD`` is the
confidence. Below the threshold the heading is ambiguous and the stage asks the VLM, or falls
back with a WARN.

* wheeled - the upper body (cabin, cargo box) sits behind the middle: the front is the other end.
* tracked - the gun barrel reaches further forward than the turret reaches backward.
* rotor   - the low-mounted payload (camera pod) is at the front; skids and legs are symmetric.
"""

from __future__ import annotations

import numpy as np

from rigforge.families import LENGTH_PRIOR_M, PLAUSIBLE_SCALE
from rigforge.geometry.classify import horizontal_axes
from rigforge.geometry.mesh import Mesh, band_moments, sample_points

CUE_THRESHOLD = {"wheeled": 0.015, "tracked": 0.05, "rotor": 0.015}


def _bbox_centre_xy(V: np.ndarray) -> np.ndarray:
    return (V[:, :2].min(0) + V[:, :2].max(0)) / 2


def heading_candidates(mesh: Mesh, family: str) -> tuple[np.ndarray, float, float]:
    """Return (front_dir_xy, cue, length) where ``cue >= 0`` supports ``front_dir_xy``.

    For wheeled/tracked the axis comes from the principal axes and the cue picks its sign.
    For rotor the cue vector itself gives the direction.
    """
    V = mesh.used_vertices()
    z0, z1 = V[:, 2].min(), V[:, 2].max()
    H = z1 - z0
    centre = _bbox_centre_xy(V)
    if family == "rotor":
        L = float(np.ptp(V[:, :2] @ horizontal_axes(mesh)[:, 0]))
        area, cen = band_moments(mesh, 2, hi=z0 + 0.5 * H)
        if area <= 0:
            return np.array([0.0, -1.0]), 0.0, L
        d = cen[:2] - centre
        n = float(np.linalg.norm(d))
        if n < 1e-12:
            return np.array([0.0, -1.0]), 0.0, L
        return d / n, n / L, L

    axis = horizontal_axes(mesh)[:, 0]
    along = V[:, :2] @ axis
    L = float(along.max() - along.min())
    mid = (along.max() + along.min()) / 2
    if family == "wheeled":
        area, cen = band_moments(mesh, 2, lo=z0 + 0.75 * H)
        if area <= 0:
            return axis, 0.0, L
        s = float(cen[:2] @ axis - mid)
        cue = -s / L  # upper mass at +axis means the front is at -axis
    elif family == "tracked":
        up = V[:, 2] > z0 + 0.75 * H
        p = V[up, :2] @ axis - mid
        cue = (p.max() - (-p.min())) / L if len(p) else 0.0  # reach toward +axis minus reach toward -axis
    else:
        return axis, 0.0, L
    return (axis if cue >= 0 else -axis), abs(float(cue)), L


def heading_confidence(family: str, cue: float) -> float:
    thr = CUE_THRESHOLD.get(family, 0.02)
    return float(min(1.0, abs(cue) / (2 * thr)))


def rotation_to_front(front_xy: np.ndarray) -> np.ndarray:
    """3x3 rotation about Z mapping the horizontal direction ``front_xy`` onto -Y."""
    f = np.asarray(front_xy, float) / np.linalg.norm(front_xy)
    ang = np.arctan2(f[1], f[0])  # current angle
    target = -np.pi / 2
    t = target - ang
    c, s = np.cos(t), np.sin(t)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def canonical_matrix(mesh: Mesh, R: np.ndarray, family: str, length_m: float | None):
    """Return (4x4 matrix input->canonical, length_m, scale_source)."""
    V = mesh.used_vertices() @ R.T
    lo, hi = V.min(0), V.max(0)
    L0 = float(hi[1] - lo[1])
    prior = LENGTH_PRIOR_M.get(family)
    if length_m:
        s, src = length_m / L0, "user"
    elif prior and PLAUSIBLE_SCALE[0] * prior <= L0 <= PLAUSIBLE_SCALE[1] * prior:
        s, src = 1.0, "input"
    elif prior:
        s, src = prior / L0, "prior"
    else:
        s, src = 1.0, "input"
    t = -np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
    M = np.eye(4)
    M[:3, :3] = s * R
    M[:3, 3] = s * t
    return M, L0 * s, src


def symmetry_error(mesh: Mesh, seed: int = 0, n: int = 20000, cell: float = 0.02) -> float:
    """Fraction of occupied surface voxels whose mirror image across X = 0 is not occupied.

    Voxels are ``cell * length`` wide and a mirror counts as found within one voxel, so the
    measure is insensitive to tessellation and sampling. 0 = perfectly symmetric.
    """
    p = sample_points(mesh, n, seed)
    L = float(np.ptp(mesh.used_vertices()[:, 1])) or 1.0
    h = cell * L
    vox = np.unique(np.floor(p / h).astype(np.int64), axis=0)
    off = 1 << 20

    def key(v):
        return ((v[:, 0] + off) << 42) | ((v[:, 1] + off) << 21) | (v[:, 2] + off)

    keys = key(vox)
    mir = vox.copy()
    mir[:, 0] = -mir[:, 0] - 1
    found = np.zeros(len(vox), dtype=bool)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                found |= np.isin(key(mir + np.array([dx, dy, dz])), keys)
    return float(1.0 - found.mean())
