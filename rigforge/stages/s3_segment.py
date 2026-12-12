"""S3 Segment (FR-10, FR-11). Tier 0 = loose parts; Tier 1 = primitive fit, cut and cap.

The tier is a retry strategy: Tier 0 runs first; if gate G3 fails, the runner restores the S2
checkpoint and retries with Tier 1. Tier 2 (learned segmenter plugin, T-204) is not built yet.
"""

from __future__ import annotations

import bpy
import numpy as np

from rigforge.blender import scene
from rigforge.families import PART_COUNT
from rigforge.geometry import detect, regions
from rigforge.geometry.mesh import Mesh, face_islands
from rigforge.stages.base import RunContext, check

TINY_ISLAND = 0.002  # islands below this share of total area are merged into their nearest part
MIN_PART_AREA = 0.0005


def tier0_labels(m: Mesh) -> np.ndarray:
    lab = face_islands(m.F, len(m.V))
    k = lab.max() + 1
    area = np.bincount(lab, weights=m.areas, minlength=k)
    cen = np.array([(m.centroids[lab == i] * m.areas[lab == i, None]).sum(0) / max(area[i], 1e-30)
                    for i in range(k)])
    big = area >= TINY_ISLAND * area.sum()
    if not big.any():
        return lab
    big_ids = np.nonzero(big)[0]
    remap = np.arange(k)
    for i in np.nonzero(~big)[0]:
        remap[i] = big_ids[np.argmin(np.linalg.norm(cen[big_ids] - cen[i], axis=1))]
    return remap[lab]


def tier1_labels(m: Mesh, family: str, seed: int) -> tuple[np.ndarray, list[str]]:
    regs = detect.DETECTORS[family](m, seed)
    return regions.assign(m.centroids, regs), [r["role"] for r in regs]


class Segment:
    id = "S3"
    name = "Segment"
    strategies = ("tier0", "tier1")

    def run(self, ctx: RunContext) -> None:
        src = ctx.source_object()
        m = scene.to_arrays(src)
        tier = 0 if ctx.strategy == "tier0" else 1
        if tier == 0:
            lab = tier0_labels(m)
        else:
            lab, _ = tier1_labels(m, ctx.family, ctx.seed)
        groups = [np.nonzero(lab == v)[0] for v in np.unique(lab)]
        groups = [g for g in groups if len(g)]
        # deterministic order: largest area first (the body), then by centroid y, x, z
        info = []
        for g in groups:
            a = m.areas[g]
            c = (m.centroids[g] * a[:, None]).sum(0) / a.sum()
            info.append((a.sum(), np.round(c, 4), g))
        body = max(range(len(info)), key=lambda i: info[i][0])
        rest = sorted((i for i in range(len(info)) if i != body),
                      key=lambda i: (info[i][1][1], info[i][1][0], info[i][1][2]))
        parts = []
        for n, i in enumerate([body, *rest]):
            mask = np.zeros(len(m.F), dtype=bool)
            mask[info[i][2]] = True
            sub = m.submesh(mask)
            pid = f"p{n}"
            obj = scene.from_arrays(pid, sub)
            caps = scene.cap_holes(obj) if tier > 0 else 0
            pm = scene.to_arrays(obj)
            parts.append({
                "id": pid, "object": pid, "role": "unassigned", "name": None, "parent": None,
                "tier": tier, "decided_by": "geometry", "confidence": 1.0,
                "faces": int(mask.sum()), "cap_faces": caps, "area": pm.area, "bbox": pm.bbox().tolist(),
            })
        bpy.data.objects.remove(src)
        ctx.manifest["parts"] = parts

    def gate(self, ctx: RunContext) -> list[dict]:
        parts = ctx.manifest["parts"]
        lo, hi = PART_COUNT[ctx.family]
        n = len(parts)
        checks = [check("part_count", lo <= n <= hi, f"{n} parts (expected {lo}-{hi} for {ctx.family})")]
        total = sum(p["faces"] for p in parts)
        src = ctx.manifest["source"]["tris"]
        checks.append(check("faces_partitioned", total == src, f"{total} of {src} faces assigned exactly once"))
        area = sum(p["area"] for p in parts)
        small = [p["id"] for p in parts if p["area"] < MIN_PART_AREA * area]
        checks.append(check("min_part_area", not small, "no part below minimum area" if not small
                            else f"parts below minimum area: {', '.join(small)}"))
        boundary = sum(scene.boundary_edges(ctx.part_object(p)) for p in parts)
        allowed = ctx.manifest["source"].get("boundary_edges", 0)
        checks.append(check("parts_closed", boundary <= allowed,
                            f"{boundary} open edges after capping (input had {allowed})"))
        return checks
