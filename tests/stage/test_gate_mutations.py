"""Verifying the verifiers (docs/04-verification-plan.md section 6): break one thing in a passing
asset and assert that the intended gate check fails. Runs in-process with bpy (level L2)."""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import bpy
import numpy as np
import pytest

from rigforge import runner
from rigforge.manifest import load
from rigforge.stages import STAGES
from rigforge.stages.base import RunContext
from rigforge.vlm import make


@pytest.fixture(scope="module")
def passing_run(tmp_path_factory):
    from tests.fixtures.generate import generate

    root = tmp_path_factory.mktemp("mut")
    case = generate(root, "car", "joined", 0, case="car")
    out = root / "out"
    rep = runner.run(runner.Options(input=case / "Car.glb", out=out))
    assert rep["status"] == "READY", rep["message"]
    return case / "Car.glb", out


def context(passing_run, stage_id: str, tmp_path: Path) -> RunContext:
    """Scene and manifest as they were right after ``stage_id`` ran (from its checkpoint)."""
    inp, out = passing_run
    work = tmp_path / "out"
    shutil.copytree(out, work)
    bpy.ops.wm.open_mainfile(filepath=str(work / "checkpoints" / f"{stage_id}.blend"))
    manifest = load(work / "checkpoints" / f"{stage_id}.json")
    return RunContext(input_path=inp, out_dir=work, asset=manifest["asset"], manifest=manifest,
                      vlm=make("none", None, 12))


def gate(stage_id: str, ctx: RunContext) -> dict[str, str]:
    stage = next(s for s in STAGES if s.id == stage_id)
    return {c["id"]: c["status"] for c in stage.gate(ctx)}


def part(ctx, name):
    return next(p for p in ctx.manifest["parts"] if p["name"] == f"{ctx.asset}_{name}")


def test_unmutated_gates_pass(passing_run, tmp_path):
    for sid in ("S3", "S4", "S5", "S6", "S7", "S8"):
        res = gate(sid, context(passing_run, sid, tmp_path / sid))
        assert set(res.values()) == {"PASS"}, (sid, res)


def test_delete_one_wheel(passing_run, tmp_path):
    ctx = context(passing_run, "S4", tmp_path)
    p = part(ctx, "Wheel_FL")
    bpy.data.objects.remove(ctx.part_object(p))
    ctx.manifest["parts"].remove(p)
    assert gate("S4", ctx)["left_right_balanced"] == "FAIL"


def test_rename_part_to_generic_name(passing_run, tmp_path):
    ctx = context(passing_run, "S4", tmp_path)
    p = part(ctx, "Wheel_RR")
    ctx.part_object(p).name = "Mesh_001"
    p["name"] = p["object"] = "Mesh_001"
    assert gate("S4", ctx)["names_valid"] == "FAIL"


def test_move_wheel_pivot(passing_run, tmp_path):
    ctx = context(passing_run, "S5", tmp_path)
    p = part(ctx, "Wheel_FL")
    lo, hi = np.array(p["bbox"])
    p["joint"]["pivot"][1] += 0.2 * (hi[2] - lo[2])
    assert gate("S5", ctx)["pivots_mirrored"] == "FAIL"


def test_tilt_wheel_axis(passing_run, tmp_path):
    ctx = context(passing_run, "S5", tmp_path)
    p = part(ctx, "Wheel_RL")
    a = math.radians(15)
    p["joint"]["axis"] = [math.cos(a), 0.0, math.sin(a)]
    assert gate("S5", ctx)["axis_plausible"] == "FAIL"


def test_blend_vertex_across_two_bones(passing_run, tmp_path):
    ctx = context(passing_run, "S6", tmp_path)
    obj = ctx.part_object(part(ctx, "Wheel_FR"))
    g = obj.vertex_groups.new(name="root")
    g.add([0], 0.5, "REPLACE")
    obj.vertex_groups["Wheel_FR"].add([0], 0.5, "REPLACE")
    assert gate("S6", ctx)["rigid_skinning"] == "FAIL"


def test_reparent_wheel_bone(passing_run, tmp_path):
    ctx = context(passing_run, "S6", tmp_path)
    arm = bpy.data.objects[ctx.manifest["rig"]["armature"]]
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    arm.data.edit_bones["Wheel_RL"].parent = arm.data.edit_bones["Wheel_FL"]
    bpy.ops.object.mode_set(mode="OBJECT")
    assert gate("S6", ctx)["hierarchy"] == "FAIL"


def test_concave_collision_hull(passing_run, tmp_path):
    ctx = context(passing_run, "S7", tmp_path)
    hull = bpy.data.objects[part(ctx, "Body")["physics"]["collision"]]
    V = np.array([v.co[:] for v in hull.data.vertices])
    i = int(np.argmax(V[:, 2]))
    hull.data.vertices[i].co.z -= 0.5  # push a top vertex inward: a dent
    assert gate("S7", ctx)["hulls_convex"] == "FAIL"


def test_drop_last_key_of_loop_clip(passing_run, tmp_path):
    from rigforge.stages.s8_animate import fcurves

    ctx = context(passing_run, "S8", tmp_path)
    act = bpy.data.actions["Wheel_Spin"]
    for fc in fcurves(act):
        fc.keyframe_points.remove(fc.keyframe_points[-1])
        fc.keyframe_points.insert(25, math.pi)  # half a turn instead of a full one
    assert gate("S8", ctx)["loops_close"] == "FAIL"


def test_export_at_wrong_scale(passing_run, tmp_path):
    ctx = context(passing_run, "S8", tmp_path)
    from rigforge.stages.s9_export import Export

    arm = bpy.data.objects[ctx.manifest["rig"]["armature"]]
    arm.scale = (0.01, 0.01, 0.01)
    Export().run(ctx)
    res = gate("S9", ctx)
    assert res["fbx_scale"] == "FAIL" and res["fbx_pivots"] == "FAIL"


def test_report_never_ready_with_fail(passing_run, tmp_path):
    from rigforge import report

    _, out = passing_run
    man = json.loads((out / "asset.json").read_text())
    man["stages"][7]["checks"][0]["status"] = "FAIL"
    rep = report.build(man, input_path="x", vlm=make("none", None, 1).summary(), error=None, complete=True)
    assert rep["status"] == "FAILED" and rep["exit_code"] == 1
