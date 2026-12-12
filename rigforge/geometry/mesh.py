"""Triangle-mesh arrays and basic measures."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

import numpy as np


@dataclass
class Mesh:
    V: np.ndarray  # (n, 3) float64 vertex positions
    F: np.ndarray  # (m, 3) int64 triangle indices
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.V = np.asarray(self.V, dtype=np.float64).reshape(-1, 3)
        self.F = np.asarray(self.F, dtype=np.int64).reshape(-1, 3)

    @cached_property
    def tri(self) -> np.ndarray:
        return self.V[self.F]  # (m, 3, 3)

    @cached_property
    def cross(self) -> np.ndarray:
        t = self.tri
        return np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])

    @cached_property
    def areas(self) -> np.ndarray:
        return 0.5 * np.linalg.norm(self.cross, axis=1)

    @cached_property
    def normals(self) -> np.ndarray:
        n = np.linalg.norm(self.cross, axis=1, keepdims=True)
        return np.divide(self.cross, n, out=np.zeros_like(self.cross), where=n > 0)

    @cached_property
    def centroids(self) -> np.ndarray:
        return self.tri.mean(axis=1)

    @property
    def area(self) -> float:
        return float(self.areas.sum())

    def surface_covariance(self) -> tuple[np.ndarray, np.ndarray]:
        """Centroid and 3x3 covariance of the surface as a uniform area density.

        Exact per-triangle second moments, so the result does not depend on how the surface is
        triangulated (face-centroid PCA does, and tilts mirror-symmetric assets).
        """
        t, A = self.tri, self.areas
        tot = A.sum()
        mu = (self.centroids * A[:, None]).sum(0) / tot
        s = t.sum(1)
        M = (np.einsum("f,fi,fj->ij", A, s, s) + np.einsum("f,fvi,fvj->ij", A, t, t)) / (12 * tot)
        return mu, M - np.outer(mu, mu)

    def bbox(self) -> np.ndarray:
        if len(self.F):
            used = self.V[np.unique(self.F)]
        else:
            used = self.V
        return np.array([used.min(axis=0), used.max(axis=0)])

    def used_vertices(self) -> np.ndarray:
        return self.V[np.unique(self.F)]

    def submesh(self, face_mask: np.ndarray) -> Mesh:
        F = self.F[face_mask]
        used, inv = np.unique(F, return_inverse=True)
        return Mesh(self.V[used], inv.reshape(-1, 3))

    def transformed(self, M: np.ndarray) -> Mesh:
        V = self.V @ M[:3, :3].T + M[:3, 3]
        return Mesh(V, self.F.copy())


def band_moments(mesh: Mesh, axis: int, lo: float = -np.inf, hi: float = np.inf) -> tuple[float, np.ndarray]:
    """Exact area and area-weighted centroid of the surface between two planes ``lo <= x[axis] <= hi``.

    Triangles crossing a plane are clipped, so the result does not depend on triangulation.
    """
    t = mesh.tri
    x = t[:, :, axis]
    full = (x.min(1) >= lo) & (x.max(1) <= hi)
    A = mesh.areas
    area = float(A[full].sum())
    first = (mesh.centroids[full] * A[full, None]).sum(0)
    part = ~full & (x.max(1) > lo) & (x.min(1) < hi)
    for tri in t[part]:
        poly = list(tri)
        for bound, keep_above in ((lo, True), (hi, False)):
            if not np.isfinite(bound) or not poly:
                continue
            out = []
            for i in range(len(poly)):
                p, q = poly[i], poly[(i + 1) % len(poly)]
                pin = p[axis] >= bound if keep_above else p[axis] <= bound
                qin = q[axis] >= bound if keep_above else q[axis] <= bound
                if pin:
                    out.append(p)
                if pin != qin:
                    s = (bound - p[axis]) / (q[axis] - p[axis])
                    out.append(p + s * (q - p))
            poly = out
        for k in range(1, len(poly) - 1):
            a, b, c = poly[0], poly[k], poly[k + 1]
            ar = 0.5 * np.linalg.norm(np.cross(b - a, c - a))
            area += ar
            first = first + ar * (a + b + c) / 3
    return area, (first / area if area > 0 else np.zeros(3))


def ground_contact(mesh: Mesh, frac: float = 0.02, spacing: float = 0.002) -> np.ndarray:
    """Points on the faces lying within ``frac`` of the height above the lowest point.

    Vertices of contact faces plus points spaced ``spacing * length`` along their edges, so a long
    flat contact (a track bottom with four corner vertices) is covered, not just its corners.
    """
    V = mesh.used_vertices()
    z0, H = V[:, 2].min(), np.ptp(V[:, 2])
    L = float(np.ptp(V[:, :2], axis=0).max()) or 1.0
    near = (mesh.tri[:, :, 2] < z0 + frac * max(H, 1e-12)).all(axis=1)
    pts = [mesh.tri[near].reshape(-1, 3)]
    for a, b in ((0, 1), (1, 2), (2, 0)):
        p, q = mesh.tri[near, a], mesh.tri[near, b]
        n = np.ceil(np.linalg.norm(q - p, axis=1) / (spacing * L)).astype(int)
        for k in np.nonzero(n > 1)[0]:
            t = np.linspace(0, 1, n[k] + 1)[1:-1, None]
            pts.append(p[k] + t * (q[k] - p[k]))
    return np.concatenate(pts) if pts else np.zeros((0, 3))


def edges_of(F: np.ndarray) -> np.ndarray:
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    return np.sort(e, axis=1)


def boundary_edge_count(F: np.ndarray) -> int:
    if len(F) == 0:
        return 0
    _, counts = np.unique(edges_of(F), axis=0, return_counts=True)
    return int((counts == 1).sum())


def isolated_face_fraction(F: np.ndarray) -> float:
    """Fraction of faces that share no edge with any other face (triangle soup indicator)."""
    if len(F) == 0:
        return 0.0
    e = edges_of(F)
    _, inv, counts = np.unique(e, axis=0, return_inverse=True, return_counts=True)
    shared = (counts[inv] > 1).reshape(3, -1).any(axis=0)
    return float(1.0 - shared.mean())


def face_islands(F: np.ndarray, n_verts: int) -> np.ndarray:
    """Label of the connected component (by shared vertices) of every face, numbered 0..k-1."""
    parent = list(range(n_verts))

    def find(a: int) -> int:
        root = a
        while parent[root] != root:
            root = parent[root]
        while parent[a] != root:
            parent[a], a = root, parent[a]
        return root

    for a, b, c in F.tolist():
        ra, rb, rc = find(a), find(b), find(c)
        r = min(ra, rb, rc)
        parent[ra] = parent[rb] = parent[rc] = r
    roots = np.array([find(a) for a in F[:, 0].tolist()], dtype=np.int64)
    _, labels = np.unique(roots, return_inverse=True)
    return labels.reshape(-1)


def sample_points(mesh: Mesh, n: int, seed: int = 0) -> np.ndarray:
    """Area-weighted surface samples, deterministic for a given seed."""
    if len(mesh.F) == 0:
        return np.zeros((0, 3))
    rng = np.random.default_rng(seed)
    p = mesh.areas / mesh.areas.sum()
    idx = rng.choice(len(mesh.F), size=n, p=p)
    r1, r2 = rng.random(n), rng.random(n)
    s = np.sqrt(r1)
    a, b, c = 1 - s, s * (1 - r2), s * r2
    t = mesh.tri[idx]
    return a[:, None] * t[:, 0] + b[:, None] * t[:, 1] + c[:, None] * t[:, 2]


def nn_distance(a: np.ndarray, b: np.ndarray, chunk: int = 1024) -> np.ndarray:
    """For every point of ``a`` the distance to the nearest point of ``b`` (brute force)."""
    out = np.empty(len(a))
    bb = (b**2).sum(1)
    for i in range(0, len(a), chunk):
        x = a[i : i + chunk]
        d2 = (x**2).sum(1)[:, None] + bb[None, :] - 2 * x @ b.T
        out[i : i + chunk] = np.sqrt(np.maximum(d2.min(axis=1), 0))
    return out


def convex_violation(points: np.ndarray, faces: np.ndarray) -> float:
    """Largest distance by which any hull vertex lies outside any face plane (0 for convex)."""
    m = Mesh(points, faces)
    n, c = m.normals, m.centroids
    centre = points.mean(axis=0)
    # orient normals outward
    flip = ((c - centre) * n).sum(1) < 0
    n = np.where(flip[:, None], -n, n)
    d = np.einsum("fk,fvk->fv", n, points[None, :, :] - c[:, None, :])
    return float(max(d.max(), 0.0))
