"""Single-linkage clustering of small point sets."""

from __future__ import annotations

import numpy as np


def single_linkage(points: np.ndarray, dist: float, max_points: int = 4000) -> np.ndarray:
    """Cluster labels (0..k-1, ordered by first appearance after a lexicographic sort)."""
    p = np.asarray(points, float)
    n = len(p)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    if n > max_points:
        raise ValueError(f"too many points for single_linkage ({n})")
    order = np.lexsort(p.T[::-1])
    p = p[order]
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    d2 = ((p[:, None, :] - p[None, :, :]) ** 2).sum(-1)
    ii, jj = np.nonzero(np.triu(d2 <= dist * dist, 1))
    for i, j in zip(ii.tolist(), jj.tolist(), strict=True):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    roots = np.array([find(i) for i in range(n)])
    _, lab = np.unique(roots, return_inverse=True)
    out = np.empty(n, dtype=np.int64)
    out[order] = lab
    return out


def thin(points: np.ndarray, cell: float) -> np.ndarray:
    """Keep one point per grid cell (deterministic), to bound clustering cost."""
    if len(points) == 0:
        return points
    keys = np.floor(points / cell).astype(np.int64)
    _, idx = np.unique(keys, axis=0, return_index=True)
    return points[np.sort(idx)]
