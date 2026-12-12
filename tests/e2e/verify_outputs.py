"""Independent Tier A verifier (docs/05-e2e-test-plan.md section 1).

Reads ONLY the exported files (``<Asset>.fbx``, ``<Asset>.glb``, ``<Asset>_Collision.fbx``) and the
ground truth. It deliberately does not import ``rigforge``, so a pipeline bug cannot hide itself:
every measurement is made on the re-imported objects, in a fresh Blender process.

Run: ``python tests/e2e/verify_outputs.py <out_dir> <truth.json> [--length-tol 0.005]``
Prints a JSON verdict; exit code 0 when every check passes.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np

HELPERS = ("Icosphere",)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def load(path: Path):
    reset()
    if path.suffix == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    else:
        bpy.ops.import_scene.gltf(filepath=str(path))
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    meshes = {o.name: o for o in bpy.context.scene.objects if o.type == "MESH" and not o.name.startswith(HELPERS)}
    return arms, meshes


def world_mesh(obj, evaluated=True):
    """Triangles of an object in world space, after modifiers (armature deformation) if evaluated."""
    dg = bpy.context.evaluated_depsgraph_get()
    src = obj.evaluated_get(dg) if evaluated else obj
    me = src.to_mesh()
    me.calc_loop_triangles()
    V = np.array([v.co[:] for v in me.vertices]).reshape(-1, 3)
    F = np.array([t.vertices[:] for t in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    M = np.array(obj.matrix_world)
    V = V @ M[:3, :3].T + M[:3, 3]
    src.to_mesh_clear()
    return V, F


def tri_areas_centroids(V, F):
    t = V[F]
    a = 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    return a, t.mean(1)


def in_region(reg, pts, pad):
    if reg["type"] == "cylinder":
        c, ax = np.array(reg["center"]), np.array(reg["axis"], float)
        ax /= np.linalg.norm(ax)
        d = pts - c
        al = d @ ax
        rad = np.linalg.norm(d - np.outer(al, ax), axis=1)
        return (np.abs(al) <= reg["half_length"] * 1.02 + pad) & (rad <= reg["radius"] * 1.02 + pad)
    return np.all((pts >= np.array(reg["min"]) - pad) & (pts <= np.array(reg["max"]) + pad), axis=1)


def region_diag(reg):
    if reg["type"] == "cylinder":
        return math.hypot(2 * reg["radius"], 2 * reg["half_length"]) * math.sqrt(1.5)
    return float(np.linalg.norm(np.array(reg["max"]) - np.array(reg["min"])))


def norm_clip(name):
    return name.split("|")[-1]


def set_action(arm, action):
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = action
    if action is not None and action.slots:
        arm.animation_data.action_slot = action.slots[0]


def rest_pose(arm):
    set_action(arm, None)
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()


def rotvec(R):
    """Axis * angle (degrees) of a 3x3 rotation."""
    ang = math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2)))
    if ang < 1e-9:
        return np.zeros(3), 0.0
    axis = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / (2 * math.sin(ang))
    return axis / np.linalg.norm(axis), math.degrees(ang)


class Verdict:
    def __init__(self):
        self.checks = []

    def add(self, cid, ok, detail=""):
        self.checks.append({"id": cid, "ok": bool(ok), "detail": str(detail)})

    @property
    def ok(self):
        return all(c["ok"] for c in self.checks)


def verify_rig(path: Path, truth: dict, length_tol: float, truth_vertices=None, geometry_tol: float = 0.002) -> Verdict:
    v = Verdict()
    arms, meshes = load(path)
    L = truth["length_m"]
    v.add("one_armature", len(arms) == 1, f"{len(arms)} armatures")
    if len(arms) != 1:
        return v
    arm = arms[0]
    M = np.array(arm.matrix_world)
    v.add("armature_identity", np.allclose(M, np.eye(4), atol=1e-4), np.round(M, 4).tolist())
    parts = truth["parts"]
    want = sorted(p["name"] for p in parts)
    v.add("part_names", sorted(meshes) == want, f"got {sorted(meshes)}, want {want}")
    want_bones = {"root": None} | {p["bone"]: p["parent_bone"] for p in parts if p["moving"]}
    got_bones = {b.name: (b.parent.name if b.parent else None) for b in arm.data.bones}
    v.add("bones", got_bones == want_bones, f"got {got_bones}, want {want_bones}")
    clips = sorted({norm_clip(a.name) for a in bpy.data.actions})
    v.add("clips", clips == sorted(truth["clips"]), f"got {clips}, want {sorted(truth['clips'])}")
    actions = {norm_clip(a.name): a for a in bpy.data.actions}

    # every mesh is skinned to the armature, each vertex to exactly one bone with weight 1
    for name, obj in meshes.items():
        groups = {g.index: g.name for g in obj.vertex_groups}
        bad = sum(1 for vx in obj.data.vertices
                  if len([g for g in vx.groups if g.weight > 1e-6]) != 1
                  or abs(sum(g.weight for g in vx.groups) - 1) > 1e-4)
        p = next((q for q in parts if q["name"] == name), None)
        bones = {groups[g.group] for vx in obj.data.vertices for g in vx.groups if g.weight > 1e-6}
        ok = bad == 0 and p is not None and bones == {p["bone"]}
        v.add(f"skin:{name}", ok, f"{bad} badly weighted vertices; bones {sorted(bones)}")

    # rest pose = un-posed asset (FR-25), frame, size
    rest_pose(arm)
    rest = {n: world_mesh(o) for n, o in meshes.items()}
    raw = {n: world_mesh(o, evaluated=False) for n, o in meshes.items()}
    drift = max((np.abs(rest[n][0] - raw[n][0]).max() for n in meshes), default=0.0)
    v.add("rest_pose", drift <= 1e-5 * L, f"rest deformation {drift:.2e} m")
    if not rest:
        return v
    allV = np.concatenate([r[0] for r in rest.values()])
    lo, hi = allV.min(0), allV.max(0)
    v.add("grounded", abs(lo[2]) <= 1e-3 * L, f"min z {lo[2]:.5f}")
    v.add("centred_x", abs(lo[0] + hi[0]) / 2 <= 1e-3 * L, f"x centre {(lo[0] + hi[0]) / 2:.5f}")
    length = hi[1] - lo[1]
    v.add("length", abs(length - L) <= length_tol * L, f"{length:.4f} m vs {L:.4f} m (tol {length_tol:.1%})")
    if truth_vertices is not None:
        # The output surface must be the input surface in the canonical frame: catches front/rear
        # flips, mirroring, wrong scale or offset, and lost or invented geometry.
        from scipy.spatial import cKDTree

        out_v = allV
        d1 = cKDTree(out_v).query(truth_vertices)[0].max()
        d2 = cKDTree(truth_vertices).query(out_v)[0].max()
        tol = geometry_tol * L
        v.add("geometry_matches_truth", max(d1, d2) <= tol,
              f"Hausdorff distance (vertices) {max(d1, d2):.4f} m (tol {tol:.4f})")

    # segmentation (IoU), pivots and motion for each ground-truth moving part
    bones = {b.name: b for b in arm.data.bones}
    for p in parts:
        if p["name"] not in meshes:
            continue
        Vp, Fp = rest[p["name"]]
        a, c = tri_areas_centroids(Vp, Fp)
        I = min(a[in_region(p["region"], c, 2e-3 * L)].sum(), p["area"]) if p["moving"] else None
        if p["moving"]:
            iou = I / (a.sum() + p["area"] - I)
            v.add(f"iou:{p['name']}", iou >= 0.75, f"IoU {iou:.3f}")
        if not p["moving"]:
            continue
        b = bones.get(p["bone"])
        if b is None:
            v.add(f"pivot:{p['name']}", False, "no bone")
            continue
        head = np.array(b.head_local)
        err = float(np.linalg.norm(head - np.array(p["joint"]["pivot"])))
        tol = 0.05 * region_diag(p["region"])
        v.add(f"pivot:{p['name']}", err <= tol, f"error {err:.4f} m (tol {tol:.4f})")
        for mo in p["motion"]:
            act = actions.get(mo["clip"])
            cid = f"motion:{p['name']}:{mo['clip']}"
            if act is None:
                v.add(cid, False, "clip missing")
                continue
            rest_pose(arm)
            set_action(arm, act)
            bpy.context.scene.frame_set(mo["frame"])
            bpy.context.view_layer.update()
            pb = arm.pose.bones[p["bone"]]
            R = np.array(pb.matrix)[:3, :3] @ np.array(b.matrix_local)[:3, :3].T
            axis, ang = rotvec(R)
            want_axis = np.array(mo["axis"], float)
            if mo["angle_deg"] < 0:
                want_axis, want_ang = -want_axis, -mo["angle_deg"]
            else:
                want_ang = mo["angle_deg"]
            ax_err = math.degrees(math.acos(max(-1.0, min(1.0, float(axis @ want_axis))))) if ang > 0 else 180.0
            moved = world_mesh(meshes[p["name"]])[0]
            disp = float(np.abs(moved - Vp).max())
            driven = {q["bone"] for q in parts if any(m["clip"] == mo["clip"] for m in q["motion"])}
            others = [q["name"] for q in parts if q["name"] in meshes and q["bone"] not in driven
                      and q.get("parent_bone") not in driven]
            still = max((np.abs(world_mesh(meshes[n])[0] - rest[n][0]).max() for n in others), default=0.0)
            ok = ax_err <= 5 and abs(ang - want_ang) <= 2 and disp > 1e-3 * L and still <= 1e-5 * L
            v.add(cid, ok, f"axis error {ax_err:.2f} deg, angle {ang:.1f} vs {want_ang:.1f}, part moved "
                  f"{disp:.3f} m, others moved {still:.2e} m")
    rest_pose(arm)
    return v


def verify_collision(path: Path, truth: dict) -> Verdict:
    v = Verdict()
    _, meshes = load(path)
    want = sorted(f"UCX_{p['name']}_00" for p in truth["parts"])
    v.add("collision_names", sorted(meshes) == want, f"got {sorted(meshes)}")
    L = truth["length_m"]
    for name, obj in meshes.items():
        Vh, Fh = world_mesh(obj, evaluated=False)
        t = Vh[Fh]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        c = t.mean(1)
        n *= np.sign(((c - Vh.mean(0)) * n).sum(1))[:, None]
        worst = float(np.einsum("fk,fvk->fv", n, Vh[None] - c[:, None]).max())
        v.add(f"convex:{name}", worst <= 1e-5 * L, f"max outside distance {worst:.2e} m")
    return v


def verify(out_dir: Path, truth: dict, length_tol: float = 0.005, truth_dir: Path | None = None,
           geometry_tol: float = 0.002) -> dict:
    asset = truth["asset"]
    res = {}
    tv = None
    if truth_dir is not None and truth.get("vertices_file"):
        tv = np.load(truth_dir / truth["vertices_file"])
    for kind, f in (("fbx", f"{asset}.fbx"), ("glb", f"{asset}.glb")):
        p = out_dir / f
        res[kind] = verify_rig(p, truth, length_tol, tv, geometry_tol).checks if p.is_file() else [
            {"id": "exists", "ok": False, "detail": f"{f} missing"}]
    p = out_dir / f"{asset}_Collision.fbx"
    res["collision"] = verify_collision(p, truth).checks if p.is_file() else [
        {"id": "exists", "ok": False, "detail": "collision file missing"}]
    res["ok"] = all(c["ok"] for k in ("fbx", "glb", "collision") for c in res[k])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("truth", type=Path)
    ap.add_argument("--length-tol", type=float, default=0.005)
    ap.add_argument("--geometry-tol", type=float, default=0.002, help="Hausdorff tolerance, fraction of length")
    a = ap.parse_args(argv)
    res = verify(a.out, json.loads(a.truth.read_text()), a.length_tol, a.truth.parent, a.geometry_tol)
    print("VERDICT " + json.dumps(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
