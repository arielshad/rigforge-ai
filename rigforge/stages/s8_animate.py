"""S8 Animate: parametric base clips from joint data (FR-24, FR-25). Spec section 7 clip table."""

from __future__ import annotations

import math

import bpy
import numpy as np
from bpy_extras import anim_utils

from rigforge.families import CLIPS, required_clips
from rigforge.stages.base import RunContext, check

LOCAL_Y, LOCAL_Z = 1, 2  # euler channel indices; rotation_mode 'YXZ' applies Y (joint) first


def clip_plan(ctx: RunContext) -> dict[str, list[tuple[str, int, float]]]:
    """clip name -> [(bone, euler channel, end angle in radians)]."""
    plan: dict[str, list] = {}
    for p in ctx.moving_parts():
        b, role = p["bone"], p["role"]
        if role == "wheel":
            plan.setdefault("Wheel_Spin", []).append((b, LOCAL_Y, 2 * math.pi))
            if "steer" in p["joint"]:
                lo, hi = p["joint"]["steer"]["limits"]
                plan.setdefault("Steer_Left", []).append((b, LOCAL_Z, math.radians(hi)))
                plan.setdefault("Steer_Right", []).append((b, LOCAL_Z, math.radians(lo)))
        elif role == "door":
            plan.setdefault("Door_Open", []).append((b, LOCAL_Y, math.radians(p["joint"]["limits"][1])))
        elif role == "rotor":
            plan.setdefault("Rotor_Idle", []).append((b, LOCAL_Y, 2 * math.pi))
            plan.setdefault("Rotor_Flight", []).append((b, LOCAL_Y, 8 * math.pi))
        elif role == "turret":
            plan.setdefault("Turret_Rotate", []).append((b, LOCAL_Y, 2 * math.pi))
        elif role == "barrel":
            plan.setdefault("Barrel_Elevate", []).append((b, LOCAL_Y, math.radians(p["joint"]["limits"][1])))
    return plan


def armature(ctx: RunContext) -> bpy.types.Object:
    return bpy.data.objects[ctx.manifest["rig"]["armature"]]


def fcurves(action: bpy.types.Action):
    out = []
    for slot in action.slots:
        bag = anim_utils.action_get_channelbag_for_slot(action, slot)
        if bag is not None:
            out.extend(bag.fcurves)
    return out


def pose_at(arm, action, frame: int) -> dict[str, np.ndarray]:
    arm.animation_data.action = action
    if action.slots:
        arm.animation_data.action_slot = action.slots[0]
    bpy.context.scene.frame_set(frame)
    return {pb.name: np.array(pb.matrix) for pb in arm.pose.bones}


def rest(arm) -> None:
    if arm.animation_data:
        arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.rotation_mode = "YXZ"
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
    bpy.context.scene.frame_set(1)


class Animate:
    id = "S8"
    name = "Animate"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        arm = armature(ctx)
        arm.animation_data_create()
        clips = []
        for name, channels in clip_plan(ctx).items():
            end, loop = CLIPS[name]
            act = bpy.data.actions.new(name)
            act.use_fake_user = True
            arm.animation_data.action = act
            rest(arm)
            arm.animation_data.action = act
            for bone, ch, angle in channels:
                pb = arm.pose.bones[bone]
                pb.rotation_mode = "YXZ"
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.keyframe_insert("rotation_euler", index=ch, frame=1)
                e = [0.0, 0.0, 0.0]
                e[ch] = angle
                pb.rotation_euler = e
                pb.keyframe_insert("rotation_euler", index=ch, frame=end)
            for fc in fcurves(act):
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
            act.frame_range = (1, end)
            act.use_frame_range = True
            clips.append({"name": name, "frames": [1, end], "loop": loop,
                          "bones": sorted({b for b, _, _ in channels})})
        rest(arm)
        bpy.context.scene.render.fps = 24
        ctx.manifest["clips"] = clips

    def gate(self, ctx: RunContext) -> list[dict]:
        arm = armature(ctx)
        roles = {p["role"] for p in ctx.manifest["parts"]}
        want = required_clips(ctx.family, roles)
        have = {c["name"] for c in ctx.manifest.get("clips", []) if bpy.data.actions.get(c["name"])}
        missing = [c for c in want if c not in have]
        checks = [check("required_clips", not missing, f"clips: {', '.join(sorted(have))}"
                        if not missing else f"missing clips: {missing}")]
        root_keys, empty, loops = [], [], []
        for c in ctx.manifest.get("clips", []):
            act = bpy.data.actions.get(c["name"])
            if act is None:
                continue
            fcs = fcurves(act)
            if any('pose.bones["root"]' in fc.data_path for fc in fcs):
                root_keys.append(c["name"])
            if not fcs:
                empty.append(c["name"])
            if c["loop"]:
                a, b = pose_at(arm, act, c["frames"][0]), pose_at(arm, act, c["frames"][1])
                if any(np.abs(a[k] - b[k]).max() > 1e-4 for k in a):
                    loops.append(c["name"])
        rest(arm)
        checks.append(check("no_root_keys", not root_keys, "root bone is never keyed"
                            if not root_keys else f"root keyed in {root_keys}"))
        checks.append(check("clips_animate", not empty, "every clip has keys" if not empty else f"empty: {empty}"))
        checks.append(check("loops_close", not loops, "loop clips end in their start pose"
                            if not loops else f"loop discontinuity: {loops}"))
        return checks
