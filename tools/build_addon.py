"""Package the Blender add-on: ``python tools/build_addon.py`` -> dist/rigforge_addon-<version>.zip.

Install in Blender with Preferences > Add-ons > Install from Disk, then set the rigforge command
in the add-on's preferences if it is not on PATH.
"""

from __future__ import annotations

import ast
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "blender_addon" / "rigforge_addon"


def version() -> str:
    tree = ast.parse((SRC / "__init__.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "bl_info":
            return ".".join(map(str, ast.literal_eval(node.value)["version"]))
    raise SystemExit("bl_info not found")


def build(dest: Path = ROOT / "dist") -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"rigforge_addon-{version()}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(SRC.rglob("*.py")):
            z.write(f, Path("rigforge_addon") / f.relative_to(SRC))
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"))
