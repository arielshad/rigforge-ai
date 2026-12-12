"""``rigforge eval``: run the pipeline on a set of cases and score QM-1..QM-7 (FR-47, spec section 6).

A case is a directory holding ``truth.json`` and one input file. Metrics are computed from the
final manifest and the part meshes in the final scene (the independent check of exported files
lives in ``tests/e2e/verify_outputs.py``).

Not yet implemented (T-502): per-role breakdown tables, Wilson intervals, HTML output.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from rigforge import manifest as mf
from rigforge import runner
from rigforge.blender import scene
from rigforge.geometry import regions
from rigforge.geometry.fit import angle_deg

QM_IDS = ["QM-1", "QM-2", "QM-3", "QM-4", "QM-5", "QM-6", "QM-7"]


def region_diag(reg: dict) -> float:
    if reg["type"] == "cylinder":
        return math.hypot(2 * reg["radius"], 2 * reg["half_length"]) * math.sqrt(1.5)
    return float(np.linalg.norm(np.array(reg["max"]) - np.array(reg["min"])))


def iou(part_mesh, truth_part: dict, length: float) -> float:
    reg = regions.inflate(truth_part["region"], 0.02, 2e-3 * length)
    a = part_mesh.areas
    inside = float(a[regions.contains(reg, part_mesh.centroids)].sum())
    inter = min(inside, truth_part["area"])
    return inter / (a.sum() + truth_part["area"] - inter)


def score_case(manifest: dict, truth: dict) -> dict:
    """Metrics for one finished run. Part meshes are read from the current scene."""
    res: dict = {"family": manifest.get("family", {}).get("value"), "status": manifest["status"]}
    res["qm1"] = res["family"] == truth["family"]
    frame = manifest.get("frame")
    if frame:
        C = np.array(frame["matrix"]) @ np.array(truth["noise_matrix"])
        R = C[:3, :3] / np.cbrt(abs(np.linalg.det(C[:3, :3])))
        up = angle_deg(R @ [0, 0, 1], [0, 0, 1])
        fwd = angle_deg(R @ [0, -1, 0], [0, -1, 0])
        res["qm2"] = up <= 5 and fwd <= 15
        res["orientation_error_deg"] = {"up": up, "forward": fwd}
        tol = 0.05 if frame["scale_source"] == "user" else 0.25
        res["qm7"] = abs(frame["length_m"] - truth["length_m"]) <= tol * truth["length_m"]
    else:
        res["qm2"] = res["qm7"] = False
    parts = manifest.get("parts", []) if manifest["stages"] and len(manifest["stages"]) >= 5 else []
    meshes = {}
    for p in parts:
        try:
            meshes[p["id"]] = scene.to_arrays(scene.bpy.data.objects[p["object"]])
        except KeyError:
            pass
    gt_moving = [t for t in truth["parts"] if t["moving"]]
    matches, pivots, names = [], [], []
    for t in gt_moving:
        best, best_p = 0.0, None
        for p in parts:
            if p["id"] in meshes:
                v = iou(meshes[p["id"]], t, truth["length_m"])
                if v > best:
                    best, best_p = v, p
        matched = best >= 0.75
        matches.append({"part": t["name"], "iou": best, "matched": matched})
        if matched:
            names.append(best_p.get("name") == t["name"])
            j = best_p.get("joint")
            if j:
                err = float(np.linalg.norm(np.array(j["pivot"]) - np.array(t["joint"]["pivot"])))
                ax = angle_deg(j["axis"], t["joint"]["axis"], signed=t["joint"]["type"] != "continuous")
                pivots.append(err <= 0.05 * region_diag(t["region"]) and ax <= 5)
            else:
                pivots.append(False)
    n_pred_moving = sum(1 for p in parts if p.get("moving"))
    res["qm3"] = matches
    res["qm4"] = all(m["matched"] for m in matches) and n_pred_moving == len(gt_moving)
    res["qm5"] = pivots
    res["qm6"] = names
    return res


def _rate(values: list[bool]) -> float | None:
    return None if not values else sum(values) / len(values)


def run(cases_dir: Path, out_dir: Path) -> dict:
    cases_dir, out_dir = Path(cases_dir), Path(out_dir)
    rows = []
    for case in sorted(d for d in cases_dir.iterdir() if (d / "truth.json").is_file()):
        truth = mf.load(case / "truth.json", schema="truth")
        inp = next(p for p in sorted(case.iterdir()) if p.suffix.lower() in (".glb", ".fbx", ".obj", ".gltf"))
        user_len = truth["length_m"] if truth.get("fixture", {}).get("variant") == "noisy" else None
        rep = runner.run(runner.Options(input=inp, out=out_dir / case.name, length_m=user_len))
        manifest = mf.load(out_dir / case.name / "asset.json")
        row = {"case": case.name, "expected": truth["expected"]["status"], **score_case(manifest, truth)}
        row["status_ok"] = rep["status"] == truth["expected"]["status"]
        rows.append(row)
    flat3 = [m["matched"] for r in rows for m in r["qm3"]]
    summary = {
        "cases": len(rows),
        "QM-1": _rate([r["qm1"] for r in rows]),
        "QM-2": _rate([r["qm2"] for r in rows]),
        "QM-3": _rate(flat3),
        "QM-4": _rate([r["qm4"] for r in rows]),
        "QM-5": _rate([x for r in rows for x in r["qm5"]]),
        "QM-6": _rate([x for r in rows for x in r["qm6"]]),
        "QM-7": _rate([r["qm7"] for r in rows]),
        "status_as_expected": _rate([r["status_ok"] for r in rows]),
        "rows": rows,
    }
    summary["qm9_pass"] = bool(rows) and all(summary[q] in (None, 1.0) for q in QM_IDS)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(mf.round_floats(summary), indent=1))
    (out_dir / "summary.md").write_text(to_markdown(summary))
    return summary


def to_markdown(s: dict) -> str:
    fmt = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    lines = ["# RigForge evaluation", "", f"{s['cases']} cases. QM-9 (all of QM-1..QM-7 at 100%): "
             f"**{'PASS' if s['qm9_pass'] else 'FAIL'}**", "", "| Metric | Value |", "|---|---|"]
    lines += [f"| {q} | {fmt(s[q])} |" for q in QM_IDS]
    lines += [f"| status as expected | {fmt(s['status_as_expected'])} |", "", "## Cases", "",
              "| Case | Status | Family | QM-2 | QM-4 | QM-5 | QM-6 | QM-7 |", "|---|---|---|---|---|---|---|---|"]
    for r in s["rows"]:
        lines.append(f"| {r['case']} | {r['status']} | {r['family']} | {r['qm2']} | {r['qm4']} | "
                     f"{sum(r['qm5'])}/{len(r['qm5'])} | {sum(r['qm6'])}/{len(r['qm6'])} | {r['qm7']} |")
    return "\n".join(lines) + "\n"


def summary_line(s: dict) -> str:
    parts = ", ".join(f"{q} {'n/a' if s[q] is None else f'{s[q]:.0%}'}" for q in QM_IDS)
    return f"{s['cases']} cases: {parts}; QM-9 {'PASS' if s['qm9_pass'] else 'FAIL'}"
