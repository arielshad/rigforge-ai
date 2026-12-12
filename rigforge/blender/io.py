"""Import and export. Export settings are frozen here (to be confirmed against Unreal by T-301)."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import bpy
import numpy as np

SUPPORTED = {".glb": "glb", ".gltf": "glb", ".fbx": "fbx", ".obj": "obj"}

# Frozen export settings. T-301 decides the Unreal import path and may change these; a
# regression test (tests/stage/test_export_settings.py, T-302) must accompany any change.
FBX_SETTINGS = {
    "use_selection": True,
    "add_leaf_bones": False,
    "bake_anim": True,
    "bake_anim_use_all_actions": True,
    "bake_anim_use_nla_strips": False,
    "bake_anim_force_startend_keying": True,
    "apply_scale_options": "FBX_SCALE_NONE",
    "axis_forward": "-Z",
    "axis_up": "Y",
    "mesh_smooth_type": "FACE",
}
GLB_SETTINGS = {
    "use_selection": True,
    "export_format": "GLB",
    "export_animation_mode": "ACTIONS",
    "export_force_sampling": True,
}


class ImportFailed(Exception):
    pass


def count_non_finite(path: Path) -> int:
    """Vertices with NaN/inf coordinates in the raw file (GLB and OBJ; 0 for other formats).

    Blender's importers silently replace NaN with 0, which distorts the asset without a trace,
    so S0 scans the raw positions before importing.
    """
    kind = SUPPORTED.get(path.suffix.lower())
    try:
        if kind == "obj":
            bad = 0
            with open(path, errors="replace") as f:
                for line in f:
                    if line.startswith("v "):
                        try:
                            vals = [float(x) for x in line.split()[1:4]]
                        except ValueError:
                            continue
                        bad += not all(math.isfinite(v) for v in vals)
            return bad
        if kind == "glb" and path.suffix.lower() == ".glb":
            return _glb_non_finite(path.read_bytes())
    except (OSError, ValueError, KeyError, struct.error, IndexError):
        return 0  # unreadable files are reported by the importer
    return 0


def _glb_non_finite(data: bytes) -> int:
    magic, _, _ = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        return 0
    off, js, binary = 12, None, b""
    while off + 8 <= len(data):
        n, typ = struct.unpack_from("<II", data, off)
        chunk = data[off + 8 : off + 8 + n]
        if typ == 0x4E4F534A:
            js = json.loads(chunk)
        elif typ == 0x004E4942:
            binary = chunk
        off += 8 + n
    if js is None:
        return 0
    accessors = {prim["attributes"]["POSITION"] for m in js.get("meshes", []) for prim in m.get("primitives", [])
                 if "POSITION" in prim.get("attributes", {})}
    bad = 0
    for i in accessors:
        acc = js["accessors"][i]
        if acc.get("componentType") != 5126 or "bufferView" not in acc:
            continue
        bv = js["bufferViews"][acc["bufferView"]]
        if bv.get("buffer", 0) != 0:
            continue
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride", 12)
        cnt = acc["count"]
        raw = np.frombuffer(binary, dtype="<f4", count=(cnt - 1) * stride // 4 + 3, offset=start)
        pos = np.lib.stride_tricks.as_strided(raw, shape=(cnt, 3), strides=(stride, 4))
        bad += int((~np.isfinite(pos)).any(axis=1).sum())
    return bad


def import_file(path: Path) -> None:
    kind = SUPPORTED.get(path.suffix.lower())
    if kind is None:
        raise ImportFailed(f"unsupported format '{path.suffix}' (supported: GLB, FBX, OBJ)")
    if not path.is_file():
        raise ImportFailed(f"file not found: {path}")
    try:
        if kind == "glb":
            res = bpy.ops.import_scene.gltf(filepath=str(path))
        elif kind == "fbx":
            res = bpy.ops.import_scene.fbx(filepath=str(path))
        else:
            res = bpy.ops.wm.obj_import(filepath=str(path))
    except RuntimeError as e:
        msg = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        raise ImportFailed(f"could not read {path.name}: {msg}") from None
    if "FINISHED" not in res:
        raise ImportFailed(f"importer did not finish for {path.name}: {res}")


def select_only(objs) -> None:
    for o in bpy.context.scene.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def export_fbx(path: Path, objs) -> None:
    select_only(objs)
    bpy.ops.export_scene.fbx(filepath=str(path), **FBX_SETTINGS)


def export_glb(path: Path, objs) -> None:
    select_only(objs)
    bpy.ops.export_scene.gltf(filepath=str(path), **GLB_SETTINGS)
