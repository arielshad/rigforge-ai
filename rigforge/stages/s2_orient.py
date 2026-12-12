"""S2 Orient and scale (FR-04, FR-05). See ``rigforge.geometry.frame`` for the cues."""

from __future__ import annotations

import numpy as np

from rigforge.blender import scene
from rigforge.geometry import frame, render
from rigforge.geometry.mesh import Mesh
from rigforge.stages.base import RunContext, check
from rigforge.vlm import Unavailable

HEADING_PROMPT = (
    "The two images are silhouettes of one {family} vehicle: first seen from its side, then from "
    "above. In both images the vehicle's length runs from left to right. Which end is the FRONT of "
    'the vehicle? Answer with JSON only: {{"front": "left"}} or {{"front": "right"}}.'
)
HEADING_SCHEMA = {
    "type": "object",
    "properties": {"front": {"enum": ["left", "right"]}},
    "required": ["front"],
}
SYMMETRY_WARN, SYMMETRY_FAIL = 0.10, 0.25


class Orient:
    id = "S2"
    name = "Orient and scale"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        obj = ctx.source_object()
        m = scene.to_arrays(obj)
        fam = ctx.family
        front, cue, _ = frame.heading_candidates(m, fam)
        conf = frame.heading_confidence(fam, cue)
        decided = "heuristic"
        if conf < 0.5:
            # Ambiguous: ask the VLM; otherwise keep the importer's facing (-Y) and warn.
            if front @ np.array([0.0, -1.0]) < 0:
                front = -front
            R = frame.rotation_to_front(front)
            try:
                images = render.views(Mesh(m.V @ R.T, m.F))
                ans = ctx.vlm.ask(images, HEADING_PROMPT.format(family=fam), HEADING_SCHEMA, "S2 heading")
                if ans["front"] == "right":
                    front = -front
                decided, conf = "vlm", 0.9
            except Unavailable:
                pass
        R = frame.rotation_to_front(front)
        M, length, src = frame.canonical_matrix(m, R, fam, ctx.options.get("length_m"))
        V = m.V @ M[:3, :3].T + M[:3, 3]
        scene.set_vertices(obj, V)
        sym = frame.symmetry_error(Mesh(V, m.F), seed=ctx.seed)
        ctx.manifest["frame"] = {
            "matrix": M.tolist(),
            "length_m": length,
            "scale_source": src,
            "heading": {"decided_by": decided, "confidence": conf, "cue": cue},
            "symmetry_error": sym,
        }

    def gate(self, ctx: RunContext) -> list[dict]:
        fr = ctx.manifest["frame"]
        V = scene.to_arrays(ctx.source_object()).V
        L = fr["length_m"]
        zmin = float(V[:, 2].min())
        checks = [check("grounded", abs(zmin) <= 1e-5 * L, f"lowest point at z = {zmin:.6f} m")]
        measured = float(np.ptp(V[:, 1]))
        target = ctx.options.get("length_m") or L
        checks.append(check("length", abs(measured - target) <= 0.005 * target,
                            f"length {measured:.4f} m, target {target:.4f} m ({fr['scale_source']})"))
        centred = abs(V[:, 0].min() + V[:, 0].max()) <= 1e-4 * L
        checks.append(check("centred", centred, "bounding box centred on X = 0"))
        sym = fr["symmetry_error"]
        if sym > SYMMETRY_FAIL:
            checks.append(check("symmetry", False, f"left/right mismatch {sym:.1%} (> {SYMMETRY_FAIL:.0%})"))
        else:
            checks.append(check("symmetry", sym <= SYMMETRY_WARN, f"left/right mismatch {sym:.1%}",
                                warn_only=True))
        h = fr["heading"]
        checks.append(check("heading_confidence", h["confidence"] >= 0.5,
                            f"front/rear decided by {h['decided_by']} with confidence {h['confidence']:.2f}"
                            + ("" if h["confidence"] >= 0.5 else "; front/rear may be swapped"),
                            warn_only=True))
        return checks
