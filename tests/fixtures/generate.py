"""Procedural fixtures with exact ground truth (T-006). Runs inside ``bpy``; never imports rigforge,
so a pipeline bug cannot leak into its own ground truth.

Every asset is built in the canonical frame (metres, +Z up, front = -Y, left = +X, standing on
Z = 0, bounding box centred on X/Y). Variants:

* ``clean``  - one object per part, deliberately misleading object names (FR-14)
* ``joined`` - one object, every moving part a separate island
* ``fused``  - one object, moving parts boolean-unioned into the body (Tier 1 needed)
* ``noisy``  - ``joined`` with random yaw, unit scale, offset and vertex jitter

Option ``ambiguous`` (cars): the cabin is centred, so there is no geometric front/rear cue, and the
asset is delivered turned 180 degrees, so the "keep the importer's facing" fallback is wrong.

Usage: ``python -m tests.fixtures.generate <out_dir> [--kind car --variant fused --seed 0 --format glb]``
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

# isort: off
import bpy  # bpy must be imported before bmesh
import bmesh
# isort: on
import numpy as np
from mathutils import Matrix

try:
    from tests.fixtures.glb import write_glb
except ImportError:  # run as a script
    from glb import write_glb  # type: ignore

KINDS = ("car", "truck", "quad", "hex", "tank")
VARIANTS = ("clean", "joined", "fused", "noisy")
FAMILY = {"car": "wheeled", "truck": "wheeled", "quad": "rotor", "hex": "rotor", "tank": "tracked"}
ASSET = {"car": "Car", "truck": "Truck", "quad": "Quad", "hex": "Hex", "tank": "Tank"}
CLIPS = {
    "wheeled": ["Wheel_Spin", "Steer_Left", "Steer_Right"],
    "rotor": ["Rotor_Idle", "Rotor_Flight"],
    "tracked": ["Turret_Rotate", "Barrel_Elevate"],
}


# ------------------------------------------------------------------------------------------------
# primitives
def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def box(lo, hi, name="box"):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple((lo + hi) / 2))
    o = bpy.context.object
    o.scale = tuple(hi - lo)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    o.name = name
    return o


def cyl(center, axis, radius, length, verts=32, name="cyl"):
    rot = {"x": (0, math.pi / 2, 0), "y": (math.pi / 2, 0, 0), "z": (0, 0, 0)}[axis]
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=length, vertices=verts, location=tuple(center),
                                        rotation=rot)
    o = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    o.name = name
    return o


def rotated_box(center, size, yaw, name="arm"):
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple(center), rotation=(0, 0, yaw))
    o = bpy.context.object
    o.scale = tuple(size)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    o.name = name
    return o


def union(base, others):
    for o in others:
        m = base.modifiers.new("u", "BOOLEAN")
        m.operation, m.object, m.solver = "UNION", o, "EXACT"
        bpy.context.view_layer.objects.active = base
        bpy.ops.object.modifier_apply(modifier=m.name)
        bpy.data.objects.remove(o)
    return base


def join(objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    return bpy.context.view_layer.objects.active


def triangulate(o):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(o.data)
    bm.free()


def arrays(o):
    me = o.data
    me.calc_loop_triangles()
    V = np.array([o.matrix_world @ v.co for v in me.vertices]).reshape(-1, 3)
    F = np.array([t.vertices[:] for t in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    return V, F


# ------------------------------------------------------------------------------------------------
@dataclass
class Part:
    """A moving or fixed part. ``region`` encloses the whole primitive it is built from, including any
    portion that a boolean union hides inside the body."""

    role: str
    name: str  # without asset prefix
    objs: list
    moving: bool
    region: dict
    joint: dict | None = None
    motion: list = field(default_factory=list)
    parent_bone: str | None = "root"


def cyl_region(center, axis, radius, half):
    return {"type": "cylinder", "center": list(map(float, center)), "axis": list(map(float, axis)),
            "radius": float(radius), "half_length": float(half)}


def box_region(lo, hi):
    return {"type": "box", "min": list(map(float, lo)), "max": list(map(float, hi))}


def build_wheeled(kind, rng, doors=False, ambiguous=False):
    if kind == "car":
        L, W = 4.5, rng.uniform(1.6, 1.85)
        r, ww = rng.uniform(0.30, 0.37), rng.uniform(0.20, 0.27)
        wb = rng.uniform(2.5, 2.9)
        axles = [-wb / 2, wb / 2]
        zb, hc = 0.5 * r, rng.uniform(0.55, 0.7)
        body = [box((-W / 2, -L / 2, zb), (W / 2, L / 2, zb + hc), "chassis")]
        cl = rng.uniform(1.8, 2.2)
        off = 0.0 if ambiguous else rng.uniform(0.25, 0.5)
        body.append(box((-W / 2 + 0.1, off - cl / 2, zb + hc - 0.01), (W / 2 - 0.1, off + cl / 2, zb + hc + 0.5),
                        "cabin"))
        if ambiguous:  # headlights: a low front cue the upper-body heading heuristic does not use
            zl = zb + hc / 2
            for sx in (-1, 1):
                body.append(box((sx * (W / 2 - 0.3) - 0.15, -L / 2 - 0.03, zl - 0.08),
                                (sx * (W / 2 - 0.3) + 0.15, -L / 2 + 0.01, zl + 0.08), "headlight"))
    else:  # truck: 6 wheels, low cab at the front, tall cargo cover at the rear
        L, W, r, ww = 6.5, 2.3, 0.45, 0.3
        axles = [-2.2, 1.0, 2.3]
        zb = 0.3
        body = [box((-W / 2, -L / 2, zb), (W / 2, L / 2, 1.2), "chassis"),
                box((-W / 2 + 0.05, -L / 2, 1.19), (W / 2 - 0.05, -L / 2 + 1.65, 2.4), "cab"),
                box((-W / 2, -L / 2 + 1.85, 1.19), (W / 2, L / 2, 2.9), "cargo")]
    g = 0.05
    xw = W / 2 + g + ww / 2
    parts, wheels = [], []
    for j, y in enumerate(axles):
        pos = "F" if j == 0 else ("R" if j == len(axles) - 1 else f"M{j}")
        for side, sx in (("L", 1), ("R", -1)):
            hub_lo, hub_hi = W / 2 - 0.05, W / 2 + g + 0.03
            body.append(cyl((sx * (hub_lo + hub_hi) / 2, y, r), "x", 0.3 * r, hub_hi - hub_lo, 16, "hub"))
            w = cyl((sx * xw, y, r), "x", r, ww, 32, f"wheel_{pos}{side}")
            joint = {"type": "continuous", "pivot": [sx * xw, y, r], "axis": [1.0, 0.0, 0.0], "limits": None}
            motion = [{"clip": "Wheel_Spin", "frame": 7, "axis": [1.0, 0.0, 0.0], "angle_deg": 90.0}]
            if j == 0:
                motion.append({"clip": "Steer_Left", "frame": 13, "axis": [0.0, 0.0, 1.0], "angle_deg": 35.0})
                motion.append({"clip": "Steer_Right", "frame": 13, "axis": [0.0, 0.0, 1.0], "angle_deg": -35.0})
            wheels.append(Part("wheel", f"Wheel_{pos}{side}", [w], True,
                               cyl_region((sx * xw, y, r), (1, 0, 0), r, ww / 2), joint, motion))
    parts += wheels
    if doors:
        y0 = axles[0] + r + 0.12
        lo_z, hi_z = zb + 0.08, zb + hc - 0.06
        for side, sx in (("L", 1), ("R", -1)):
            x0, x1 = (W / 2, W / 2 + 0.03) if sx > 0 else (-W / 2 - 0.03, -W / 2)
            d = box((x0, y0, lo_z), (x1, y0 + 1.0, hi_z), f"door_{side}")
            hx = x1 if sx > 0 else x0
            axis = [0.0, 0.0, -1.0 if sx > 0 else 1.0]
            parts.append(Part("door", f"Door_{side}", [d], True, box_region((x0, y0, lo_z), (x1, y0 + 1.0, hi_z)),
                              {"type": "revolute", "pivot": [hx, y0, (lo_z + hi_z) / 2], "axis": axis,
                               "limits": [0.0, 70.0]},
                              [{"clip": "Door_Open", "frame": 25, "axis": axis, "angle_deg": 70.0}]))
    return body, parts


def build_rotor(kind, rng):
    n, R, rr = (4, 0.32, 0.14) if kind == "quad" else (6, 0.40, 0.13)
    R *= rng.uniform(0.95, 1.05)
    angles = [math.radians(45 + 90 * k) for k in range(4)] if n == 4 else [math.radians(30 + 60 * k) for k in range(6)]
    body = [box((-0.12, -0.15, 0.18), (0.12, 0.15, 0.26), "frame")]
    parts = []
    zt = 0.274
    for k, a in enumerate(angles):
        x, y = R * math.sin(a), -R * math.cos(a)  # angle from forward (-Y) toward left (+X)
        body.append(rotated_box((x / 2, y / 2, 0.2225), (0.03, R, 0.025), a, "arm"))
        body.append(cyl((x, y, 0.235), "z", 0.025, 0.07, 16, "motor"))
        disc = cyl((x, y, zt - 0.004), "z", rr, 0.008, 32, "rotor")
        if n == 4:
            name = ("F" if y < 0 else "R") + ("L" if x > 0 else "R")
        else:
            name = f"{k + 1:02d}"
        parts.append(Part("rotor", f"Rotor_{name}", [disc], True,
                          cyl_region((x, y, zt - 0.004), (0, 0, 1), rr, 0.004),
                          {"type": "continuous", "pivot": [x, y, zt - 0.004], "axis": [0.0, 0.0, 1.0], "limits": None},
                          [{"clip": "Rotor_Idle", "frame": 7, "axis": [0.0, 0.0, 1.0], "angle_deg": 90.0}]))
    for sx in (-1, 1):
        body.append(box((sx * 0.10 - 0.01, -0.16, 0.0), (sx * 0.10 + 0.01, 0.16, 0.02), "skid"))
        for sy in (-1, 1):
            lx, ly = sx * 0.10, sy * 0.10
            body.append(box((lx - 0.0075, ly - 0.0075, 0.01), (lx + 0.0075, ly + 0.0075, 0.19), "leg"))
    body.append(box((-0.04, -0.17, 0.11), (0.04, -0.09, 0.19), "camera_pod"))
    return body, parts


def build_tracked(rng):
    hw, hl = 1.4, 3.3 * rng.uniform(0.97, 1.03)
    body = [box((-hw, -hl, 0.5), (hw, hl, 1.4), "hull")]
    parts = []
    tl = hl + 0.1
    for side, sx in (("L", 1), ("R", -1)):
        x0, x1 = (1.48, 1.93) if sx > 0 else (-1.93, -1.48)
        t = box((x0, -tl, 0.0), (x1, tl, 1.0), f"track_{side}")
        parts.append(Part("track", f"Track_{side}", [t], False, box_region((x0, -tl, 0.0), (x1, tl, 1.0))))
        for y in (-2.0, 0.0, 2.0):
            cx0, cx1 = (1.35, 1.53) if sx > 0 else (-1.53, -1.35)
            body.append(box((cx0, y - 0.15, 0.55), (cx1, y + 0.15, 0.75), "connector"))
    ty, R = 0.4, 1.2
    tur = cyl((0, ty, 1.65), "z", R, 0.7, 16, "turret")
    parts.append(Part("turret", "Turret", [tur], True, cyl_region((0, ty, 1.65), (0, 0, 1), R, 0.35),
                      {"type": "continuous", "pivot": [0.0, ty, 1.4], "axis": [0.0, 0.0, 1.0], "limits": None},
                      [{"clip": "Turret_Rotate", "frame": 13, "axis": [0.0, 0.0, 1.0], "angle_deg": 90.0}]))
    zb, y_in, y_tip = 1.65, ty - R + 0.15, -4.6 * rng.uniform(0.97, 1.03)
    bar = cyl((0, (y_in + y_tip) / 2, zb), "y", 0.09, y_in - y_tip, 32, "barrel")
    y_piv = ty - R  # where the barrel leaves the turret wall
    parts.append(Part("barrel", "Barrel", [bar], True,
                      cyl_region((0, (y_in + y_tip) / 2, zb), (0, 1, 0), 0.09, (y_in - y_tip) / 2),
                      {"type": "revolute", "pivot": [0.0, y_piv, zb], "axis": [-1.0, 0.0, 0.0], "limits": [-5.0, 20.0]},
                      [{"clip": "Barrel_Elevate", "frame": 25, "axis": [-1.0, 0.0, 0.0], "angle_deg": 20.0}],
                      parent_bone="Turret"))
    return body, parts


# ------------------------------------------------------------------------------------------------
def _shift_region(reg, t):
    reg = dict(reg)
    if reg["type"] == "cylinder":
        reg["center"] = (np.array(reg["center"]) + t).tolist()
    else:
        reg["min"] = (np.array(reg["min"]) + t).tolist()
        reg["max"] = (np.array(reg["max"]) + t).tolist()
    return reg


def _contains(reg, pts):
    if reg["type"] == "cylinder":
        c, a = np.array(reg["center"]), np.array(reg["axis"], float)
        a /= np.linalg.norm(a)
        d = pts - c
        al = d @ a
        rad = np.linalg.norm(d - np.outer(al, a), axis=1)
        return (np.abs(al) <= reg["half_length"] * 1.001 + 1e-6) & (rad <= reg["radius"] * 1.001 + 1e-6)
    return np.all((pts >= np.array(reg["min"]) - 1e-6) & (pts <= np.array(reg["max"]) + 1e-6), axis=1)


def _cap_area(V, F) -> float:
    """Area of the caps that close a part cut out of a fused mesh (the ideal separated part has them)."""
    bm = bmesh.new()
    used, inv = np.unique(F, return_inverse=True)
    vs = [bm.verts.new(V[i]) for i in used]
    for t in inv.reshape(-1, 3):
        bm.faces.new([vs[i] for i in t])
    res = bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    area = sum(f.calc_area() for f in res["faces"])
    bm.free()
    return float(area)


def generate(out_dir: Path, kind: str = "car", variant: str = "joined", seed: int = 0, fmt: str = "glb",
             doors: bool = False, ambiguous: bool = False, case: str | None = None) -> Path:
    """Write ``<out_dir>/<case>/<Asset>.<fmt>`` and ``truth.json``; return the case directory."""
    assert kind in KINDS and variant in VARIANTS
    rng = np.random.default_rng(seed)
    _reset()
    family = FAMILY[kind]
    if family == "wheeled":
        body, parts = build_wheeled(kind, rng, doors=doors, ambiguous=ambiguous)
    elif family == "rotor":
        body, parts = build_rotor(kind, rng)
    else:
        body, parts = build_tracked(rng)
    body_obj = union(body[0], body[1:])
    asset = ASSET[kind]
    own_area = {}  # area of each separate part before joining (exact for non-fused variants)
    for p in parts:
        for o in p.objs:
            triangulate(o)
        v, f = arrays(p.objs[0])  # every part is built from one primitive
        t = v[f]
        own_area[p.name] = float(0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum())

    if variant == "fused":
        movers = [o for p in parts for o in p.objs]
        obj = union(body_obj, movers)
        objs = [obj]
    elif variant == "clean":
        objs = [body_obj] + [o for p in parts for o in p.objs]
    else:
        obj = join([body_obj] + [o for p in parts for o in p.objs])
        objs = [obj]
    for o in objs:
        triangulate(o)

    # recentre: bbox centre on X/Y = 0, lowest point on Z = 0
    allV = np.concatenate([arrays(o)[0] for o in objs])
    lo, hi = allV.min(0), allV.max(0)
    t = -np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
    for o in objs:
        o.data.transform(Matrix.Translation(t))
    for p in parts:
        p.region = _shift_region(p.region, t)
        if p.joint:
            p.joint["pivot"] = (np.array(p.joint["pivot"]) + t).tolist()
    length = float(hi[1] - lo[1])

    # ground-truth part areas measured on the final geometry (fused parts lose hidden faces)
    V, F = (np.concatenate([arrays(o)[0] for o in objs]), None)
    tris, off = [], 0
    for o in objs:
        v, f = arrays(o)
        tris.append(f + off)
        off += len(v)
    F = np.concatenate(tris)
    tri = V[F]
    areas = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    cen = tri.mean(1)
    claimed = np.zeros(len(F), bool)
    truth_parts = []
    for p in parts:
        inside = _contains(p.region, cen) & ~claimed
        claimed |= inside
        area = float(areas[inside].sum() + _cap_area(V, F[inside])) if variant == "fused" else own_area[p.name]
        truth_parts.append({
            "name": f"{asset}_{p.name}", "role": p.role, "moving": p.moving,
            "bone": p.name if p.moving else "root",
            "parent_bone": p.parent_bone if p.moving else None,
            "region": p.region, "area": area, "joint": p.joint, "motion": p.motion,
        })
    truth_parts.insert(0, {"name": f"{asset}_Body", "role": "body", "moving": False, "bone": "root",
                           "parent_bone": None, "region": box_region(lo + t, hi + t),
                           "area": float(areas.sum() - sum(q["area"] for q in truth_parts)), "joint": None,
                           "motion": []})

    canonical_vertices = np.concatenate([arrays(o)[0] for o in objs])
    noise = np.eye(4)
    if ambiguous:  # no front/rear cue AND delivered facing +Y: the heuristic fallback gets it wrong
        noise = np.diag([-1.0, -1.0, 1.0, 1.0])
        for o in objs:
            o.data.transform(Matrix(noise.tolist()))
    if variant == "noisy":
        yaw = rng.uniform(0, 2 * math.pi)
        s = 1.0 / max(hi - lo)
        off3 = rng.uniform(-0.5, 0.5, 3)
        c, sn = math.cos(yaw), math.sin(yaw)
        noise = np.array([[s * c, -s * sn, 0, off3[0]], [s * sn, s * c, 0, off3[1]], [0, 0, s, off3[2]], [0, 0, 0, 1]])
        for o in objs:
            o.data.transform(Matrix(noise.tolist()))
            jitter = rng.normal(0, 2e-5, (len(o.data.vertices), 3))
            for v, j in zip(o.data.vertices, jitter, strict=True):
                v.co += type(v.co)(j)
    if variant == "clean":  # misleading input names: suffixes must come from geometry (FR-14)
        decoys = ["Wheel_FL", "Wheel_RR", "Body", "Rotor_01", "Mesh_001", "Turret", "Door_L"]
        for i, o in enumerate(objs):
            o.name = decoys[(i + 3) % len(decoys)] + f"_{i}"

    case = case or f"{kind}_{variant}_s{seed}" + ("_doors" if doors else "") + ("_ambiguous" if ambiguous else "")
    d = Path(out_dir) / case
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{asset}.{fmt}"
    bpy.ops.object.select_all(action="SELECT")
    if fmt == "glb":
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_materials="NONE")
    elif fmt == "fbx":
        bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True)
    elif fmt == "obj":
        bpy.ops.wm.obj_export(filepath=str(path), export_selected_objects=True, export_materials=False)
    else:
        raise ValueError(fmt)

    clips = list(CLIPS[family]) + (["Door_Open"] if doors else [])
    truth = {
        "schema_version": "0.1",
        "fixture": {"kind": kind, "variant": variant, "seed": seed, "format": fmt,
                    "options": {"doors": doors, "ambiguous": ambiguous}},
        "asset": asset, "family": family, "length_m": length, "noise_matrix": noise.tolist(),
        "parts": truth_parts, "clips": clips,
        "expected": {"status": "NEEDS_REVIEW" if ambiguous else "READY", "exit_code": 2 if ambiguous else 0},
    }
    np.save(d / "truth_vertices.npy", canonical_vertices.astype(np.float64))
    truth["vertices_file"] = "truth_vertices.npy"
    (d / "truth.json").write_text(json.dumps(truth, indent=1))
    return d


# ------------------------------------------------------------------------------------------------
NEGATIVES = {
    # name: (file, expected status, exit code, gate, check id)
    "empty": ("empty.glb", "FAILED", 1, "G0", "readable"),
    "not_mesh": ("notes.obj", "FAILED", 1, "G0", "non_empty"),
    "unsupported": ("model.txt", "FAILED", 1, "G0", "readable"),
    "sphere": ("sphere.glb", "NEEDS_REVIEW", 2, "G1", "family_supported"),
    "chair": ("chair.glb", "NEEDS_REVIEW", 2, "G1", "family_supported"),
    "huge": ("huge.glb", "FAILED", 1, "G0", "triangle_limit"),
    "nan": ("nan.glb", "FAILED", 1, "G0", "finite"),
    "soup": ("soup.glb", "FAILED", 1, "G0", "connected"),
}


def generate_negative(out_dir: Path, name: str) -> Path:
    fname, status, code, gate, cid = NEGATIVES[name]
    d = Path(out_dir) / f"neg_{name}"
    d.mkdir(parents=True, exist_ok=True)
    path = d / fname
    if name == "empty":
        path.write_bytes(b"")
    elif name == "not_mesh":
        path.write_text("# not a mesh\nhello world\n")
    elif name == "unsupported":
        path.write_text("solid nothing\n")
    elif name in ("sphere", "chair"):
        _reset()
        if name == "sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=(0, 0, 0.5))
        else:
            parts = [box((-0.25, -0.25, 0.45), (0.25, 0.25, 0.5), "seat"),
                     box((-0.25, 0.2, 0.5), (0.25, 0.25, 1.0), "back")]
            for sx in (-1, 1):
                for sy in (-1, 1):
                    lx, ly = sx * 0.22, sy * 0.22
                    parts.append(box((lx - 0.02, ly - 0.02, 0), (lx + 0.02, ly + 0.02, 0.45), "leg"))
            join(parts)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", export_materials="NONE")
    elif name == "huge":
        n = 1001  # 1000 x 1000 quads = 2,000,000 triangles
        xs = np.linspace(0, 1, n)
        gx, gy = np.meshgrid(xs, xs)
        V = np.column_stack([gx.ravel(), gy.ravel(), 0.01 * np.sin(gx.ravel() * 20)])
        i = np.arange(n * n).reshape(n, n)
        a, b, c, d2 = i[:-1, :-1].ravel(), i[:-1, 1:].ravel(), i[1:, 1:].ravel(), i[1:, :-1].ravel()
        F = np.concatenate([np.column_stack([a, b, c]), np.column_stack([a, c, d2])])
        write_glb(path, V, F)
    elif name == "nan":
        V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [np.nan, 0, 1], [1, 1, 1]], float)
        write_glb(path, V, np.array([[0, 1, 2], [1, 3, 2], [2, 3, 4]]))
    elif name == "soup":
        rng = np.random.default_rng(0)
        V = rng.uniform(0, 1, (3000, 3))
        write_glb(path, V, np.arange(3000).reshape(-1, 3))
    (d / "expected.json").write_text(json.dumps({"status": status, "exit_code": code, "gate": gate, "check": cid}))
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--kind", choices=KINDS, default="car")
    ap.add_argument("--variant", choices=VARIANTS, default="joined")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--format", choices=["glb", "fbx", "obj"], default="glb")
    ap.add_argument("--doors", action="store_true")
    ap.add_argument("--ambiguous", action="store_true")
    ap.add_argument("--negative", choices=sorted(NEGATIVES))
    a = ap.parse_args(argv)
    if a.negative:
        print(generate_negative(a.out, a.negative))
    else:
        print(generate(a.out, a.kind, a.variant, a.seed, a.format, a.doors, a.ambiguous))


if __name__ == "__main__":
    main()
