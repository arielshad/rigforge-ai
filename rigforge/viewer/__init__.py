"""Web viewer: an interactive 3D report of a run (``rigforge view``) and the evidence site builder.

The page (``page.html``) and the viewer (``viewer.js``) are shared. three.js r147 (MIT) is vendored
in ``vendor/`` so a single-run report works offline as one HTML file.
"""

from __future__ import annotations

import base64
import json
from importlib import resources
from pathlib import Path

VENDOR = ("three.min.js", "GLTFLoader.js", "OrbitControls.js")
LIB_FILES = [f"vendor/{v}" for v in VENDOR] + ["viewer.js"]


def _text(name: str) -> str:
    return resources.files("rigforge.viewer").joinpath(name).read_text()


def render(data: dict, *, inline_libs: bool, lib_prefix: str = "", embed: bool = True) -> str:
    """The page, with ``data`` embedded (or, with ``embed=False``, fetched from data/evidence.json).

    Libraries are inlined, or referenced as relative files under ``lib_prefix``."""
    if inline_libs:
        libs = "\n".join(f"<script>/* {n} */\n{_text(n)}\n</script>" for n in LIB_FILES)
    else:
        libs = "\n".join(f'<script src="{lib_prefix}{Path(n).name}"></script>' for n in LIB_FILES)
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/") if embed else ""
    return (_text("page.html").replace("__TITLE__", _esc(data.get("meta", {}).get("title", "RigForge")))
            .replace("__DATA__", payload).replace("__LIBS__", libs))


def write_libs(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for n in LIB_FILES:
        (dest / Path(n).name).write_text(_text(n))
    (dest / "THREE-LICENSE").write_text(_text("vendor/THREE-LICENSE"))


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def data_uri(path: Path) -> str:
    return "data:model/gltf-binary;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def case_from_run(out_dir: Path, *, input_glb: Path | None = None, title: str | None = None, note: str = "",
                  verdict: dict | None = None, embed: bool = True, case_id: str = "run") -> dict:
    """Viewer data for one finished run, from its report, manifest and exported GLB."""
    out_dir = Path(out_dir)
    rep = json.loads((out_dir / "report.json").read_text())
    man = json.loads((out_dir / "asset.json").read_text())
    glb = out_dir / man["exports"]["glb"] if man.get("exports", {}).get("glb") else None
    if input_glb is None:
        src = Path(man["source"]["path"])
        input_glb = src if src.suffix.lower() == ".glb" and src.is_file() else None
    parts = [{"name": p["name"], "role": p["role"], "tier": p["tier"], "bone": p.get("bone"),
              "joint": p.get("joint")} for p in man.get("parts", []) if p.get("name")]
    return {
        "id": case_id,
        "title": title or man["asset"],
        "short": title or man["asset"],
        "note": note,
        "status": rep["status"], "exit_code": rep["exit_code"], "score": rep["score"],
        "message": rep["message"],
        "stages": rep["stages"] and [
            {"id": s["id"], "name": s["name"], "status": next(x["status"] for x in man["stages"] if x["id"] == s["id"]),
             "attempts": s["attempts"], "strategy": s.get("strategy", "")} for s in rep["stages"]],
        "parts": parts,
        "clips": [{"name": c["name"], "loop": c["loop"]} for c in man.get("clips", [])],
        "family": man.get("family", {}).get("value"),
        "input": (data_uri(input_glb) if embed else str(input_glb)) if input_glb else None,
        "output": (data_uri(glb) if embed else str(glb)) if glb and glb.is_file() else None,
        "verdict": verdict,
    }


def view(out_dir: Path, html: Path | None = None) -> Path:
    """Write a self-contained, offline HTML report of one run (``rigforge view``)."""
    out_dir = Path(out_dir)
    case = case_from_run(out_dir)
    data = {
        "meta": {"title": f"RigForge run: {case['title']}",
                 "finding": f"{case['title']}: {case['status']}",
                 "lede": case["message"],
                 "provenance": [{"text": f"Run directory: {out_dir.resolve()}"}]},
        "figures": [{"value": f"{case['score']}/100", "label": "score"},
                    {"value": str(len(case["parts"])), "label": "parts"},
                    {"value": str(len(case["clips"])), "label": "animation clips"},
                    {"value": str(case["exit_code"]), "label": "exit code"}],
        "cases": [case],
    }
    html = Path(html) if html else out_dir / "viewer.html"
    html.write_text(render(data, inline_libs=True))
    return html
