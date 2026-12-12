"""S6 Rig: armature with a root bone and one bone per moving part, rigid skinning (FR-20, FR-21).

Bone convention: head at the pivot, bone Y axis (head -> tail) along the joint axis, so the
joint rotation is a rotation about local Y; roll puts local Z on world up where possible, so the
steering rotation of a wheel is a rotation about local Z.
"""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Vector

from rigforge.stages.base import RunContext, check


def armature_name(asset: str) -> str:
    return f"{asset}_Rig"


class Rig:
    id = "S6"
    name = "Rig"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        L = ctx.length
        name = armature_name(ctx.asset)
        data = bpy.data.armatures.new(name)
        arm = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(arm)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="EDIT")
        eb = data.edit_bones
        root = eb.new("root")
        root.head, root.tail = (0, 0, 0), (0, 0, 0.1 * L)
        bones = [{"name": "root", "parent": None, "part": None, "head": [0, 0, 0], "tail": [0, 0, 0.1 * L]}]
        parts = ctx.manifest["parts"]
        byid = {p["id"]: p for p in parts}
        # parents before children
        order = sorted(ctx.moving_parts(), key=lambda p: p["role"] == "barrel")
        for p in order:
            j = p["joint"]
            head = np.array(j["pivot"])
            axis = np.array(j["axis"])
            size = float(np.linalg.norm(np.ptp(np.array(p["bbox"]), axis=0)))
            tail = head + axis * max(0.25 * size, 0.01 * L)
            b = eb.new(p["bone"])
            b.head, b.tail = Vector(head), Vector(tail)
            up = Vector((0, 0, 1)) if abs(axis[2]) < 0.9 else Vector((0, -1, 0))
            b.align_roll(up)
            parent = byid.get(p["parent"]) if p["parent"] else None
            pb = parent["bone"] if parent and parent.get("moving") else "root"
            b.parent = eb[pb]
            bones.append({"name": p["bone"], "parent": pb, "part": p["id"], "head": head.tolist(),
                          "tail": tail.tolist()})
        bpy.ops.object.mode_set(mode="OBJECT")
        for p in parts:
            obj = ctx.part_object(p)
            obj.vertex_groups.clear()
            vg = obj.vertex_groups.new(name=p["bone"])
            vg.add(range(len(obj.data.vertices)), 1.0, "REPLACE")
            obj.parent = arm
            mod = obj.modifiers.new("Armature", "ARMATURE")
            mod.object = arm
        ctx.manifest["rig"] = {"armature": name, "bones": bones}

    def gate(self, ctx: RunContext) -> list[dict]:
        arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
        checks = [check("one_armature", len(arms) == 1, f"{len(arms)} armature(s)")]
        if len(arms) != 1:
            return checks
        arm = arms[0]
        bones = {b.name for b in arm.data.bones}
        want = {"root"} | {p["bone"] for p in ctx.moving_parts()}
        checks.append(check("bone_set", bones == want, "bones = moving parts + root" if bones == want
                            else f"missing {sorted(want - bones)}, extra {sorted(bones - want)}"))
        bad = []
        for p in ctx.manifest["parts"]:
            obj = ctx.part_object(p)
            groups = {g.index: g.name for g in obj.vertex_groups}
            for v in obj.data.vertices:
                ws = [(groups[g.group], g.weight) for g in v.groups if g.weight > 0]
                if len(ws) != 1 or abs(ws[0][1] - 1.0) > 1e-6 or ws[0][0] != p["bone"]:
                    bad.append(p["name"])
                    break
            mods = [m for m in obj.modifiers if m.type == "ARMATURE" and m.object == arm]
            if len(mods) != 1:
                bad.append(p["name"] + " (no armature modifier)")
        checks.append(check("rigid_skinning", not bad, "every vertex weighted 1.0 to its part's bone"
                            if not bad else f"bad weights: {bad}"))
        wrong = [b.name for b in arm.data.bones if b.name.startswith(("Wheel_", "Rotor_", "Turret", "Door_"))
                 and (b.parent is None or b.parent.name != "root")]
        barrel = arm.data.bones.get("Barrel")
        if barrel is not None and (barrel.parent is None or barrel.parent.name != "Turret"):
            wrong.append("Barrel")
        checks.append(check("hierarchy", not wrong, "wheel/rotor/turret bones under root, barrel under turret"
                            if not wrong else f"wrong parents: {wrong}"))
        moved = []
        for p in ctx.moving_parts():
            b = arm.data.bones.get(p["bone"])
            if b is None:
                continue
            head = np.array(arm.matrix_world @ b.head_local)
            if np.abs(head - np.array(p["joint"]["pivot"])).max() > 1e-4 * ctx.length:
                moved.append(p["bone"])
        checks.append(check("bone_heads_at_pivots", not moved, "bone heads at pivots"
                            if not moved else f"misplaced: {moved}"))
        return checks
