"""S7 Physics: UCX_ convex hulls, shape, radius and mass per part (FR-22, FR-23).

The hulls live in a ``Collision`` collection and are exported to ``<Asset>_Collision.fbx``. They
are not part of the skinned mesh: the Unreal Physics Asset is built from the manifest (T-304).
"""

from __future__ import annotations

import bpy
import numpy as np

from rigforge.blender import scene
from rigforge.families import DENSITY
from rigforge.geometry import joints
from rigforge.geometry.mesh import convex_violation
from rigforge.stages.base import RunContext, check


def collision_name(part_name: str, n: int = 0) -> str:
    return f"UCX_{part_name}_{n:02d}"


class Physics:
    id = "S7"
    name = "Physics"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        col = scene.ensure_collection("Collision")
        for p in ctx.manifest["parts"]:
            m = ctx.part_mesh(p)
            hull = scene.convex_hull(collision_name(p["name"]), m.used_vertices(), col)
            vol = scene.volume(scene.to_arrays(hull))
            density = DENSITY.get((ctx.family, p["role"])) or DENSITY.get(p["role"], 500.0)
            phys = {"shape": "convex", "mass_kg": vol * density, "collision": hull.name}
            if p["role"] == "wheel":
                _, r, w = joints.cylinder(m, np.array(p["joint"]["axis"]))
                phys.update(shape="sphere", radius=r, width=w)
            elif p["role"] == "barrel":
                _, ph = joints.joint_for("barrel", m, p["name"], False)
                phys.update(shape="capsule", radius=ph["radius"], length=ph["length"])
            p["physics"] = phys

    def gate(self, ctx: RunContext) -> list[dict]:
        parts = ctx.manifest["parts"]
        missing = [p["name"] for p in parts if not bpy.data.objects.get(p.get("physics", {}).get("collision", ""))]
        checks = [check("collision_present", not missing, f"{len(parts)} collision hulls"
                        if not missing else f"no collision: {missing}")]
        concave = []
        for p in parts:
            obj = bpy.data.objects.get(p.get("physics", {}).get("collision", ""))
            if obj is None:
                continue
            h = scene.to_arrays(obj)
            if convex_violation(h.V, h.F) > 1e-6 * ctx.length:
                concave.append(obj.name)
        checks.append(check("hulls_convex", not concave, "every UCX_ hull is convex"
                            if not concave else f"not convex: {concave}"))
        bad = []
        for p in ctx.parts("wheel"):
            m = ctx.part_mesh(p)
            axis, piv = np.array(p["joint"]["axis"]), np.array(p["joint"]["pivot"])
            d = m.used_vertices() - piv
            visual = float(np.linalg.norm(d - np.outer(d @ axis, axis), axis=1).max())
            r = p["physics"].get("radius", 0.0)
            if abs(r - visual) > 0.05 * visual:
                bad.append(f"{p['name']} {r:.3f} vs {visual:.3f}")
        checks.append(check("wheel_radius", not bad, "wheel radii within 5% of the visual radius"
                            if not bad else "; ".join(bad)))
        nomass = [p["name"] for p in parts if not p.get("physics", {}).get("mass_kg", 0) > 0]
        checks.append(check("mass", not nomass, "every part has a positive mass estimate"
                            if not nomass else f"no mass: {nomass}"))
        return checks
