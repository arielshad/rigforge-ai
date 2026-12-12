"""S9 Export: FBX + GLB + collision FBX, then gate G9 re-imports both in a clean scene (FR-30)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import bpy
import numpy as np

from rigforge.blender import io, scene
from rigforge.stages.base import RunContext, check
from rigforge.stages.s8_animate import armature, rest

HELPERS = ("Icosphere",)  # glTF importer bone-shape helper (docs/01-research.md section 2)


def clip_base(name: str) -> str:
    return name.split("|")[-1]


def measure_import(path: Path) -> dict:
    scene.reset()
    io.import_file(path)
    objs = bpy.context.scene.objects
    arms = [o for o in objs if o.type == "ARMATURE"]
    meshes = sorted(o.name for o in objs if o.type == "MESH" and not o.name.startswith(HELPERS))
    out = {"meshes": meshes, "armatures": len(arms), "clips": sorted({clip_base(a.name) for a in bpy.data.actions})}
    if arms:
        a = arms[0]
        out["bones"] = {b.name: list(a.matrix_world @ b.head_local) for b in a.data.bones}
        out["scale"] = list(a.matrix_world.to_scale())
    return out


class Export:
    id = "S9"
    name = "Export"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        arm = armature(ctx)
        rest(arm)
        objs = [arm] + [ctx.part_object(p) for p in ctx.manifest["parts"]]
        out = ctx.out_dir
        fbx, glb, col = out / f"{ctx.asset}.fbx", out / f"{ctx.asset}.glb", out / f"{ctx.asset}_Collision.fbx"
        io.export_fbx(fbx, objs)
        io.export_glb(glb, objs)
        hulls = [o for o in bpy.data.collections["Collision"].objects]
        io.select_only(hulls)
        bpy.ops.export_scene.fbx(filepath=str(col), use_selection=True, axis_forward="-Z", axis_up="Y",
                                 apply_scale_options="FBX_SCALE_NONE", bake_anim=False)
        ctx.manifest["exports"] = {
            "fbx": fbx.name, "glb": glb.name, "collision_fbx": col.name,
            "settings": {"fbx": dict(io.FBX_SETTINGS), "glb": dict(io.GLB_SETTINGS)},
        }

    def gate(self, ctx: RunContext) -> list[dict]:
        ex = ctx.manifest["exports"]
        files = [ctx.out_dir / ex[k] for k in ("fbx", "glb", "collision_fbx")]
        missing = [f.name for f in files if not f.is_file() or f.stat().st_size == 0]
        checks = [check("files_written", not missing, "FBX, GLB and collision FBX written"
                        if not missing else f"missing: {missing}")]
        if missing:
            return checks
        want_meshes = sorted(p["name"] for p in ctx.manifest["parts"])
        want_bones = {b["name"]: b["head"] for b in ctx.manifest["rig"]["bones"]}
        want_clips = sorted(c["name"] for c in ctx.manifest["clips"])
        L = ctx.length
        with tempfile.TemporaryDirectory() as td:
            keep = Path(td) / "pre_g9.blend"
            bpy.ops.wm.save_as_mainfile(filepath=str(keep), copy=True)
            try:
                results = {k: measure_import(ctx.out_dir / ex[k]) for k in ("fbx", "glb")}
            finally:
                bpy.ops.wm.open_mainfile(filepath=str(keep))
        for kind, r in results.items():
            ok = r["meshes"] == want_meshes
            checks.append(check(f"{kind}_part_names", ok, "part names survive re-import" if ok
                                else f"got {r['meshes']}"))
            ok = r["armatures"] == 1 and set(r.get("bones", {})) == set(want_bones)
            checks.append(check(f"{kind}_bone_names", ok, "bone names survive re-import" if ok
                                else f"got {sorted(r.get('bones', {}))}"))
            err = max((np.abs(np.array(r["bones"][b]) - np.array(h)).max()
                       for b, h in want_bones.items() if b in r.get("bones", {})), default=np.inf)
            shown = "below 1e-5 m" if err < 1e-5 else f"{err:.2e} m"  # stable text across formats (NFR-1)
            checks.append(check(f"{kind}_pivots", err <= 1e-3 * L, f"max bone head error {shown}"))
            ok = np.allclose(r.get("scale", [0, 0, 0]), 1.0, atol=1e-4)
            checks.append(check(f"{kind}_scale", ok, f"armature scale {np.round(r.get('scale', []), 4).tolist()}"))
            ok = r["clips"] == want_clips
            checks.append(check(f"{kind}_clips", ok, "clip names survive re-import (normalised)" if ok
                                else f"got {r['clips']}"))
        return checks
