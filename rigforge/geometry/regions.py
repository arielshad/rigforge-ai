"""Analytic regions (cylinder, box) and face assignment by centroid. Shared by Tier 1 and metrics."""

from __future__ import annotations

import numpy as np


def contains(region: dict, pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, float)
    t = region["type"]
    if t == "cylinder":
        c = np.asarray(region["center"], float)
        a = np.asarray(region["axis"], float)
        a = a / np.linalg.norm(a)
        d = pts - c
        along = d @ a
        radial = np.linalg.norm(d - along[:, None] * a, axis=1)
        return (np.abs(along) <= region["half_length"]) & (radial <= region["radius"])
    if t == "box":
        lo, hi = np.asarray(region["min"], float), np.asarray(region["max"], float)
        return np.all((pts >= lo) & (pts <= hi), axis=1)
    raise ValueError(f"unknown region type {t}")


def inflate(region: dict, rel: float, absolute: float = 0.0) -> dict:
    r = dict(region)
    if r["type"] == "cylinder":
        r["radius"] = r["radius"] * (1 + rel) + absolute
        r["half_length"] = r["half_length"] * (1 + rel) + absolute
    else:
        lo, hi = np.asarray(r["min"], float), np.asarray(r["max"], float)
        pad = (hi - lo) * rel / 2 + absolute
        r["min"], r["max"] = (lo - pad).tolist(), (hi + pad).tolist()
    return r


def assign(centroids: np.ndarray, regions: list[dict]) -> np.ndarray:
    """Label per face: 0 = not in any region (body), i + 1 = first region i containing it.

    A region may carry ``exclude`` (a list of regions) to carve out space claimed elsewhere.
    """
    labels = np.zeros(len(centroids), dtype=np.int64)
    for i, reg in enumerate(regions):
        m = contains(reg, centroids) & (labels == 0)
        for ex in reg.get("exclude", []):
            m &= ~contains(ex, centroids)
        labels[m] = i + 1
    return labels
