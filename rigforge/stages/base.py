"""Stage interface (spec 8.2) and run context."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import bpy

from rigforge.blender import scene
from rigforge.geometry.mesh import Mesh
from rigforge.vlm import Budget


def check(cid: str, ok: bool, message: str, *, warn_only: bool = False, blocking: bool = False) -> dict:
    """A gate check. ``warn_only`` turns a failure into WARN; ``blocking`` stops the run for review."""
    status = "PASS" if ok else ("WARN" if warn_only else "FAIL")
    c = {"id": cid, "status": status, "message": message}
    if blocking and not ok:
        c["blocking"] = True
    return c


@dataclass
class RunContext:
    input_path: Path
    out_dir: Path
    asset: str
    manifest: dict
    vlm: Budget
    seed: int = 0
    attempt: int = 0
    strategy: str = "default"
    scratch: dict = field(default_factory=dict)

    # --- scene access -------------------------------------------------------------------------
    @property
    def options(self) -> dict:
        return self.manifest["options"]

    def source_object(self) -> bpy.types.Object:
        return bpy.data.objects["rf_source"]

    def part_object(self, part: dict) -> bpy.types.Object:
        return bpy.data.objects[part["object"]]

    def part_mesh(self, part: dict) -> Mesh:
        return scene.to_arrays(self.part_object(part))

    def parts(self, role: str | None = None) -> list[dict]:
        ps = self.manifest.get("parts", [])
        return [p for p in ps if role is None or p["role"] == role]

    def moving_parts(self) -> list[dict]:
        return [p for p in self.manifest.get("parts", []) if p.get("moving")]

    @property
    def family(self) -> str:
        return self.manifest["family"]["value"]

    @property
    def length(self) -> float:
        return self.manifest["frame"]["length_m"]


class Stage(Protocol):
    id: str
    name: str
    strategies: tuple[str, ...]

    def run(self, ctx: RunContext) -> None: ...

    def gate(self, ctx: RunContext) -> list[dict]: ...
