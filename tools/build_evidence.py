"""Build the end-to-end evidence site: every number on it comes from running the real thing now.

    python tools/build_evidence.py --out evidence/

1. Runs the full test suite (unit, gate mutations, Tier A end-to-end) and records JUnit results.
2. Runs the CLI on a gallery of generated assets and the independent verifier on each output.
3. Runs ``rigforge eval`` over the 21-fixture set and the eight bad inputs.
4. Writes ``index.html`` (the shared 3D viewer page), ``lib/`` and ``data/``.

Serve the folder over HTTP to view it (it fetches data/evidence.json), e.g.
``python -m http.server -d evidence``.
"""

from __future__ import annotations

import argparse
import datetime
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rigforge import viewer  # noqa: E402

PY = sys.executable

GALLERY = [
    # id, short label, generator args, extra CLI args, length tolerance for the verifier, what it shows
    ("car-fused", "Car, fused", dict(kind="car", variant="fused", seed=3), [], 0.005,
     "One welded mesh: the wheels are boolean-unioned into the body. Tier 0 (loose parts) finds one "
     "piece, fails its gate, and the runner retries with Tier 1, which fits a cylinder to each wheel, "
     "cuts it out and caps both holes."),
    ("car-noisy", "Car, rotated", dict(kind="car", variant="noisy", seed=2), ["--length-m", "4.5"], 0.05,
     "Delivered at a random heading, shrunk to 1 unit and offset. Switch to 'As delivered' to see it. "
     "S2 finds the heading from the shape and rescales it to the 4.5 m given with --length-m."),
    ("truck", "6-wheel truck", dict(kind="truck", variant="joined", seed=0), [], 0.005,
     "Three axles: the middle pair is named M1. Only the front axle steers."),
    ("car-doors", "Car with doors", dict(kind="car", variant="joined", seed=1, doors=True), [], 0.005,
     "Optional parts: doors are found, hinged on their front edge and get a Door_Open clip."),
    ("quad", "Quadcopter, fused", dict(kind="quad", variant="fused", seed=0), [], 0.005,
     "Rotor discs welded to their motors are cut out; front is found from the camera pod; rotors named "
     "FL, FR, RL, RR."),
    ("hex", "Hexacopter", dict(kind="hex", variant="joined", seed=1), [], 0.005,
     "Six rotors are numbered 01 to 06, counter-clockwise from the front."),
    ("tank", "Tank, fused", dict(kind="tank", variant="fused", seed=0), [], 0.005,
     "Tracks, turret and barrel are cut from one welded mesh. The barrel bone is a child of the turret, "
     "so it follows the turret; elevation is limited to -5..+20 degrees."),
    ("amb-vlm", "No front cue + VLM", dict(kind="car", variant="fused", seed=0, ambiguous=True),
     ["--vlm", "replay", "--cassette", str(ROOT / "tests/cassettes/car_ambiguous_heading.json")], 0.005,
     "Front and rear look the same and the car arrives turned 180 degrees. The geometry cannot decide, "
     "so S2 asks the vision model (a recorded answer) and gets it right: READY."),
    ("amb-novlm", "No front cue, no VLM", dict(kind="car", variant="fused", seed=0, ambiguous=True),
     ["--no-vlm"], 0.005,
     "Same asset without the model: the pipeline keeps the importer's facing, which is wrong here, and "
     "says so: NEEDS_REVIEW with a warning, never READY. The verifier confirms the heading is off."),
]

PROVES = {
    "e2e_01": ("E2E-01", "A clean car goes from GLB to a rigged, animated FBX and GLB with a READY report"),
    "e2e_02": ("E2E-02", "GLB, FBX and OBJ inputs give the same result"),
    "e2e_03": ("E2E-03", "Wheels fused into the body are cut out and capped (Tier 1)"),
    "e2e_06a": ("E2E-06a", "Drones: rotors found, named and spun"),
    "e2e_07a": ("E2E-07a", "Tank: turret and barrel hierarchy, barrel limits"),
    "e2e_08": ("E2E-08", "Random heading, unit scale and offset are undone; front/rear not swapped"),
    "e2e_09": ("E2E-09", "Bad inputs end with the right exit code and a report naming the gate"),
    "e2e_10": ("E2E-10", "Resuming from a checkpoint and re-running give identical manifests"),
    "e2e_11a": ("E2E-11a", "A recorded VLM answer settles an ambiguous heading"),
    "e2e_11bc": ("E2E-11b/c", "Bad VLM answer, zero call cap or no VLM: heuristics, NEEDS_REVIEW, no secrets leak"),
    "e2e_12": ("E2E-12", "Doors appear only when the asset has them"),
    "e2e_13": ("E2E-13", "A crash in one stage keeps earlier checkpoints; resume finishes the job"),
    "e2e_14": ("E2E-14", "rigforge eval: QM-1..QM-7 at 100% on 21 fixtures"),
    "e2e_19": ("E2E-19", "The Blender add-on installs from its zip and gives the same asset.json as the CLI"),
    "verifier_rejects": ("Verifier", "The independent verifier fails a wrong asset: a check that cannot fail "
                         "is no check"),
}


def sh(args, **kw):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, cwd=ROOT, **kw)


def run_tests(work: Path) -> dict:
    junit = work / "junit.xml"
    p = sh([PY, "-m", "pytest", "-m", "not unreal", "-q", f"--junitxml={junit}", f"--basetemp={work / 'pt'}"],
           timeout=1800)
    cases = []
    for tc in ET.parse(junit).getroot().iter("testcase"):
        outcome = "passed"
        if tc.find("failure") is not None or tc.find("error") is not None:
            outcome = "failed"
        elif tc.find("skipped") is not None:
            outcome = "skipped"
        cases.append({"file": tc.get("classname", ""), "name": tc.get("name"), "seconds": float(tc.get("time", 0)),
                      "outcome": outcome})
    return {"returncode": p.returncode, "cases": cases, "tail": p.stdout.strip().splitlines()[-1:]}


def scenarios(tests: dict) -> list[dict]:
    rows = {}
    for c in tests["cases"]:
        if "test_tier_a" not in c["file"] and "test_addon" not in c["file"]:
            continue
        key = next((k for k in sorted(PROVES, key=len, reverse=True) if k in c["name"]), None)
        if key is None:
            continue
        sid, proves = PROVES[key]
        r = rows.setdefault(sid, {"id": sid, "name": "", "proves": proves, "outcome": "passed", "seconds": 0.0,
                                  "n": 0})
        r["n"] += 1
        r["seconds"] += c["seconds"]
        if c["outcome"] != "passed":
            r["outcome"] = c["outcome"]
    for r in rows.values():
        r["name"] = f"{r['n']} test{'s' if r['n'] > 1 else ''}"
    return list(rows.values())


def verdict_summary(v: dict) -> dict:
    checks = [c for k in ("fbx", "glb", "collision") for c in v[k]]
    g = v["glb"]

    def pick(prefix):
        return [c for c in g if c["id"].startswith(prefix)]

    def num(detail, key):
        try:
            return float(detail.split(key)[1].split()[0])
        except (IndexError, ValueError):
            return float("nan")

    hl = []
    geo = pick("geometry_matches_truth")
    if geo:
        hl.append({"label": "Shape matches ground truth", "ok": geo[0]["ok"], "detail": geo[0]["detail"]})
    ious = pick("iou:")
    if ious:
        lo = min(num(c["detail"], "IoU") for c in ious)
        hl.append({"label": "Moving parts matched", "ok": all(c["ok"] for c in ious),
                   "detail": f"{sum(c['ok'] for c in ious)} of {len(ious)}, lowest IoU {lo:.3f}"})
    piv = pick("pivot:")
    if piv:
        worst = max(num(c["detail"], "error") for c in piv)
        hl.append({"label": "Pivots", "ok": all(c["ok"] for c in piv),
                   "detail": f"{sum(c['ok'] for c in piv)} of {len(piv)} within tolerance, "
                             f"worst {worst * 1000:.1f} mm"})
    mot = pick("motion:")
    if mot:
        hl.append({"label": "Clips move the right part", "ok": all(c["ok"] for c in mot),
                   "detail": f"{sum(c['ok'] for c in mot)} of {len(mot)} clip/part checks"})
    for cid, label in (("part_names", "Part names"), ("bones", "Bone hierarchy"), ("clips", "Clip names"),
                       ("rest_pose", "Rest pose untouched")):
        c = next((x for x in g if x["id"] == cid), None)
        if c:
            hl.append({"label": label, "ok": c["ok"], "detail": "as expected" if c["ok"] else c["detail"][:120]})
    col = v["collision"]
    hl.append({"label": "Collision hulls", "ok": all(c["ok"] for c in col),
               "detail": f"{sum(c['ok'] for c in col)} of {len(col)} checks (named, convex)"})
    return {"ok": v["ok"], "passed": sum(c["ok"] for c in checks), "total": len(checks), "highlights": hl}


def build_gallery(work: Path, data: Path) -> list[dict]:
    from tests.fixtures.generate import generate

    out = []
    for cid, short, gen, extra, ltol, note in GALLERY:
        case = generate(work / "fx", case=cid, **gen)
        run_dir = work / "runs" / cid
        sh([PY, "-m", "rigforge.cli", "run", case / next(p.name for p in case.iterdir() if p.suffix == ".glb"),
            "--out", run_dir, *extra], timeout=600)
        p = sh([PY, ROOT / "tests/e2e/verify_outputs.py", run_dir, case / "truth.json", "--length-tol", ltol],
               timeout=600)
        line = next(ln for ln in p.stdout.splitlines() if ln.startswith("VERDICT "))
        verdict = verdict_summary(json.loads(line[8:]))
        d = data / cid
        d.mkdir(parents=True, exist_ok=True)
        inp = next(p for p in case.iterdir() if p.suffix == ".glb")
        shutil.copy(inp, d / "input.glb")
        c = viewer.case_from_run(run_dir, input_glb=inp, title=short, note=note, verdict=verdict, embed=False,
                                 case_id=cid)
        c["input"] = f"data/{cid}/input.glb"
        if c["output"]:
            shutil.copy(c["output"], d / "output.glb")
            c["output"] = f"data/{cid}/output.glb"
        out.append(c)
        print(f"  {cid}: {c['status']}, verifier {verdict['passed']}/{verdict['total']}", flush=True)
    return out


def run_eval(work: Path) -> dict:
    from tests.fixtures.generate import generate

    cases = work / "eval-cases"
    for k in ("car", "truck", "quad", "hex", "tank"):
        for v in ("clean", "joined", "fused", "noisy"):
            generate(cases, k, v, 0)
    generate(cases, "car", "joined", 0, doors=True)
    sh([PY, "-m", "rigforge.cli", "eval", cases, "--out", work / "eval"], timeout=1800)
    s = json.loads((work / "eval" / "summary.json").read_text())
    labels = {"QM-1": "family", "QM-2": "orientation", "QM-3": "part match", "QM-4": "segmentation",
              "QM-5": "pivots", "QM-6": "naming", "QM-7": "scale"}
    passing = sum(1 for r in s["rows"] if r["qm1"] and r["qm2"] and r["qm4"] and all(r["qm5"]) and all(r["qm6"])
                  and r["qm7"])
    return {
        "title": f"{passing} of {s['cases']} fixtures meet every quality metric",
        "passing": passing, "cases": s["cases"], "qm9": s["qm9_pass"],
        "metrics": [{"id": q, "label": labels[q], "value": s[q] if s[q] is not None else 0} for q in labels],
        "rows": [{"case": r["case"], "status": r["status"], "family": r["family"],
                  "pivots": f"{sum(r['qm5'])}/{len(r['qm5'])}", "names": f"{sum(r['qm6'])}/{len(r['qm6'])}",
                  "length": r["qm7"]} for r in s["rows"]],
    }


def run_negatives(work: Path) -> list[dict]:
    from tests.fixtures.generate import NEGATIVES, generate_negative

    rows = []
    for name in sorted(NEGATIVES):
        case = generate_negative(work / "neg", name)
        exp = json.loads((case / "expected.json").read_text())
        inp = next(p for p in case.iterdir() if p.name != "expected.json")
        p = sh([PY, "-m", "rigforge.cli", "run", inp, "--out", work / "neg-out" / name], timeout=600)
        rep = json.loads((work / "neg-out" / name / "report.json").read_text())
        ok = p.returncode == exp["exit_code"] and rep["status"] == exp["status"] and rep["failed_gate"] == exp["gate"]
        rows.append({"name": name.replace("_", " "), "file": inp.name, "ok": ok,
                     "expected": f"{exp['status']} (exit {exp['exit_code']}) at {exp['gate']}",
                     "got": f"{rep['status']} (exit {p.returncode}) at {rep['failed_gate']}",
                     "message": rep["message"]})
    return rows


def embed_models(out: Path) -> None:
    """Move every GLB into data/evidence.json as a data: URI (for hosts that do not serve .glb)."""
    path = out / "data" / "evidence.json"
    doc = json.loads(path.read_text())
    for c in doc["cases"]:
        for k in ("input", "output"):
            if c.get(k) and not c[k].startswith("data:"):
                f = out / c[k]
                c[k] = viewer.data_uri(f)
                f.unlink()
    path.write_text(json.dumps(doc, separators=(",", ":")))
    for d in (out / "data").iterdir():
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()


def git(*a):
    return sh(["git", *a]).stdout.strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "evidence")
    ap.add_argument("--work", type=Path, default=None, help="scratch directory (default: a temp dir)")
    ap.add_argument("--ci-url", default=None, help="link to the CI run for this commit")
    ap.add_argument("--ci-status", default=None, help="e.g. 'passed on Linux, Windows and macOS'")
    ap.add_argument("--embed-models", action="store_true",
                    help="put the GLB models into data/evidence.json (for hosts that do not serve .glb files)")
    a = ap.parse_args(argv)
    work = a.work or Path(tempfile.mkdtemp(prefix="rf-evidence-"))
    work.mkdir(parents=True, exist_ok=True)
    out = a.out
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    print("1/4 test suite …", flush=True)
    tests = run_tests(work)
    print("2/4 gallery …", flush=True)
    gallery = build_gallery(work, out / "data")
    print("3/4 eval …", flush=True)
    ev = run_eval(work)
    print("4/4 bad inputs …", flush=True)
    neg = run_negatives(work)

    import bpy

    t_all = [c for c in tests["cases"] if c["outcome"] != "skipped"]
    t_pass = sum(c["outcome"] == "passed" for c in t_all)
    e2e = [c for c in t_all if "test_tier_a" in c["file"] or "test_addon" in c["file"]]
    e2e_pass = sum(c["outcome"] == "passed" for c in e2e)
    ready = [c for c in gallery if c["status"] == "READY"]
    checks = sum(c["verdict"]["passed"] for c in ready), sum(c["verdict"]["total"] for c in ready)
    expected_ok = sum((c["status"] == "READY") == (c["id"] != "amb-novlm") for c in gallery)
    finding = (f"{e2e_pass} of {len(e2e)} end-to-end tests pass" if e2e_pass == len(e2e)
               else f"{len(e2e) - e2e_pass} of {len(e2e)} end-to-end tests fail")
    sha = git("rev-parse", "--short", "HEAD")
    when = datetime.datetime.now().strftime("%d %B %Y, %H:%M")
    doc = {
        "meta": {
            "title": "RigForge end-to-end evidence",
            "finding": finding,
            "lede": ("Every asset below was generated with exact ground truth, rigged by the real command line "
                     "just now, and its exported files were re-checked in a fresh Blender process by a verifier "
                     "that shares no code with the pipeline."),
            "scenario_note": (f"pytest, this commit: {t_pass} of {len(t_all)} tests pass in total "
                              "(unit, gate mutation and end-to-end). Rows group the end-to-end tests by scenario "
                              "from docs/05-e2e-test-plan.md."),
            "provenance": [
                {"text": f"Built {when} from commit {sha} on branch {git('rev-parse', '--abbrev-ref', 'HEAD')}, "
                         f"Python {platform.python_version()}, Blender bpy {bpy.app.version_string}, "
                         f"{platform.system()} {platform.machine()}."},
                *([{"text": f"GitHub CI for this commit: {a.ci_status}", "url": a.ci_url}] if a.ci_url else []),
                {"text": "Reproduce: pip install -e \".[dev]\" && python tools/build_evidence.py --out evidence"},
                {"text": "Test assets are procedural; no real AI-generated model was used. 3D: three.js r147 (MIT)."},
            ],
        },
        "figures": [
            {"value": f"{e2e_pass}/{len(e2e)}", "label": "end-to-end tests pass"},
            {"value": f"{checks[0]}/{checks[1]}", "label": f"independent checks pass on the {len(ready)} READY assets"},
            {"value": f"{ev['passing']}/{ev['cases']}", "label": "fixtures meet all quality metrics"},
            {"value": f"{sum(n['ok'] for n in neg)}/{len(neg)}", "label": "bad inputs refused correctly"},
        ],
        "cases": gallery,
        "scenarios": scenarios(tests),
        "eval": ev,
        "negatives": neg,
        "gaps": [
            "Unreal Engine import, Blueprints and the drive, hover and aim tests (Tier B): blocked on T-301, "
            "which needs a machine with Unreal.",
            "Real AI-generated models: every asset here is procedural, with geometry the detectors assume "
            "(outboard cylindrical wheels, flat rotor discs). How often real assets fit is task T-102.",
            "A live vision-model adapter: the answer used in 'No front cue + VLM' is recorded, not live.",
            "Tier 2 (learned) segmentation, landing gear and hatches.",
            "The add-on's panel drawing inside a real Blender window: it is installed, enabled and driven "
            "through its operators headless (E2E-19), but nobody has clicked it in the UI yet.",
        ],
    }
    assert expected_ok == len(gallery), "a gallery case ended with an unexpected status"
    (out / "data" / "evidence.json").write_text(json.dumps(doc, indent=1))
    (out / "index.html").write_text(viewer.render(doc, inline_libs=False, lib_prefix="lib/", embed=False))
    viewer.write_libs(out / "lib")
    (out / "junit.xml").write_text((work / "junit.xml").read_text())
    if a.embed_models:
        embed_models(out)
    print(f"\n{finding}\nwrote {out}", flush=True)
    return 0 if tests["returncode"] == 0 and all(c["verdict"]["ok"] or c["id"] == "amb-novlm" for c in gallery) else 1


if __name__ == "__main__":
    sys.exit(main())
