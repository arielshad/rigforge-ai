"""Deterministic silhouette renders (pure NumPy, no GPU) used as VLM inputs.

Low resolution on purpose: inputs to a front/rear question, and stable bytes for cassette keys.
"""

from __future__ import annotations

import struct
import zlib

import numpy as np

from rigforge.geometry.mesh import Mesh, sample_points


def _png_gray(img: np.ndarray) -> bytes:
    h, w = img.shape
    raw = b"".join(b"\x00" + img[r].astype(np.uint8).tobytes() for r in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def silhouette(points: np.ndarray, u: int, v: int, size: int = 96) -> bytes:
    """Orthographic silhouette of points onto coordinates (u -> right, v -> up)."""
    p = points[:, [u, v]]
    lo, hi = p.min(0), p.max(0)
    span = float((hi - lo).max()) or 1.0
    q = ((p - lo) / span * (size - 1)).round().astype(int)
    img = np.zeros((size, size), dtype=np.uint8)
    img[size - 1 - q[:, 1], q[:, 0]] = 255
    return _png_gray(img)


def views(mesh: Mesh) -> list[bytes]:
    """[side view (Y right, Z up), top view (Y right, X up)] of a mesh in a candidate frame."""
    p = np.round(sample_points(mesh, 20000, seed=0), 4)
    return [silhouette(p, 1, 2), silhouette(p, 1, 0)]
