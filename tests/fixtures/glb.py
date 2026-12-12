"""Minimal GLB writer (positions + triangle indices) for negative fixtures that Blender cannot
author, e.g. NaN coordinates. Pure Python, no bpy."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np


def write_glb(path: Path, V: np.ndarray, F: np.ndarray) -> None:
    V = np.asarray(V, dtype="<f4")
    F = np.asarray(F, dtype="<u4")
    pos, idx = V.tobytes(), F.tobytes()
    pad = lambda b, c=b"\0": b + c * (-len(b) % 4)  # noqa: E731
    finite = V[np.isfinite(V).all(axis=1)] if np.isfinite(V).any() else np.zeros((1, 3), "<f4")
    gltf = {
        "asset": {"version": "2.0", "generator": "rigforge-tests"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "Mesh"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "buffers": [{"byteLength": len(pad(pos)) + len(idx)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos), "target": 34962},
            {"buffer": 0, "byteOffset": len(pad(pos)), "byteLength": len(idx), "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(V), "type": "VEC3",
             "min": finite.min(0).tolist(), "max": finite.max(0).tolist()},
            {"bufferView": 1, "componentType": 5125, "count": F.size, "type": "SCALAR"},
        ],
    }
    js = pad(json.dumps(gltf).encode(), b" ")
    binary = pad(pos) + idx
    body = (struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binary), 0x004E4942) + binary)
    Path(path).write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)
