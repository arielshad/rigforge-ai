"""Primitive fitting: circles, principal axes."""

from __future__ import annotations

import numpy as np


def circle_fit(p: np.ndarray) -> tuple[np.ndarray, float]:
    """Algebraic (Kasa) least-squares circle through 2D points. Returns (centre, radius)."""
    p = np.asarray(p, dtype=float)
    A = np.column_stack([2 * p[:, 0], 2 * p[:, 1], np.ones(len(p))])
    b = (p**2).sum(1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = sol[:2]
    r = float(np.sqrt(max(sol[2] + c @ c, 0.0)))
    return c, r


def circle_from_3(p: np.ndarray) -> tuple[np.ndarray, float] | None:
    (ax, ay), (bx, by), (cx, cy) = p
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    c = np.array([ux, uy])
    return c, float(np.linalg.norm(p[0] - c))


def ransac_circle(p: np.ndarray, tol: float, seed: int, accept=None, iters: int = 400):
    """Robust circle fit. ``accept(c, r)`` can reject implausible candidates.

    Returns (centre, radius, inlier_mask) or None.
    """
    p = np.asarray(p, dtype=float)
    if len(p) < 3:
        return None
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(iters):
        idx = rng.choice(len(p), 3, replace=False)
        cr = circle_from_3(p[idx])
        if cr is None:
            continue
        c, r = cr
        if accept is not None and not accept(c, r):
            continue
        inl = np.abs(np.linalg.norm(p - c, axis=1) - r) < tol
        n = int(inl.sum())
        if best is None or n > best[0]:
            best = (n, c, r, inl)
    if best is None or best[0] < 6:
        return None
    _, c, r, inl = best
    c, r = circle_fit(p[inl])
    if accept is not None and not accept(c, r):
        return None
    inl = np.abs(np.linalg.norm(p - c, axis=1) - r) < tol
    return c, r, inl


def principal_axes(points: np.ndarray, weights: np.ndarray | None = None):
    """Eigen-decomposition of the (weighted) covariance; columns sorted by decreasing variance."""
    w = np.ones(len(points)) if weights is None else np.asarray(weights, float)
    mu = (points * w[:, None]).sum(0) / w.sum()
    X = points - mu
    C = (X * w[:, None]).T @ X / w.sum()
    vals, vecs = np.linalg.eigh(C)
    order = np.argsort(vals)[::-1]
    return mu, vals[order], vecs[:, order]


def extents_along(points: np.ndarray, axes: np.ndarray) -> np.ndarray:
    proj = points @ axes
    return proj.max(0) - proj.min(0)


def angle_deg(a, b, signed: bool = True) -> float:
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    d = float(np.clip(a @ b, -1, 1))
    if not signed:
        d = abs(d)
    return float(np.degrees(np.arccos(d)))
