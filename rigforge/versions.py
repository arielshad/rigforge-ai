"""Pinned versions, printed at the top of every report (docs/04-verification-plan.md section 3)."""

from __future__ import annotations

import platform
import sys

import rigforge

PINNED = {
    "python": "3.13",
    "bpy": "5.3.1",
    # Q2 in docs/HANDOVER.md is open; Unreal is pinned by task T-301.
    "unreal": None,
    # No live VLM adapter exists yet; recorded cassettes name their own model id.
    "vlm_model": None,
}


def runtime_versions() -> dict:
    try:
        import bpy

        bpy_version = bpy.app.version_string
    except Exception:  # pragma: no cover - bpy is a hard dependency
        bpy_version = None
    return {
        "rigforge": rigforge.__version__,
        "python": platform.python_version(),
        "bpy": bpy_version,
        "platform": sys.platform,
        "pinned": PINNED,
    }
