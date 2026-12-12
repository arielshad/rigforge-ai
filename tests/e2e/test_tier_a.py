"""Tier A end-to-end scenarios (docs/05-e2e-test-plan.md section 3).

Each test drives the real CLI in a subprocess and judges only externally visible results: exit
code, report, manifest, and the exported files as re-imported by ``verify_outputs.py`` in a fresh
Blender process.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tests.e2e.harness import (
    ROOT,
    SECRET,
    assert_common,
    case_input,
    failed_checks,
    rigforge,
    run,
    snapshot,
    verify,
)
from tests.fixtures.generate import NEGATIVES

pytestmark = pytest.mark.e2e
CASSETTES = ROOT / "tests" / "cassettes"


def strip(manifest: dict, *keys: str) -> dict:
    m = json.loads(json.dumps(manifest))
    for st in m["stages"]:
        st.pop("seconds", None)
    for k in keys:
        m.pop(k, None)
    return m


def assert_same(a, b, path="", rel=1e-5, abs_=1e-4):
    """Structural equality with a numeric tolerance (OBJ stores 6 decimals, so bit-equality across
    formats is impossible; determinism for one input is checked exactly in E2E-10)."""
    if isinstance(a, dict) and isinstance(b, dict):
        assert a.keys() == b.keys(), f"{path}: keys {sorted(a)} != {sorted(b)}"
        for k in a:
            assert_same(a[k], b[k], f"{path}/{k}", rel, abs_)
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), f"{path}: length {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            assert_same(x, y, f"{path}/{i}", rel, abs_)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        assert abs(a - b) <= abs_ + rel * max(abs(a), abs(b)), f"{path}: {a} != {b}"
    else:
        assert a == b, f"{path}: {a!r} != {b!r}"


def roles_by_name(manifest: dict) -> dict:
    return {p["name"]: p for p in manifest["parts"]}


# --- E2E-01 ---------------------------------------------------------------------------------
def test_e2e_01_happy_path_easy_car(fixtures, tmp_path):
    case = fixtures("car", "joined")
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--no-vlm")
    assert_common(r, case, before)
    assert {p["tier"] for p in r.manifest["parts"]} == {0}
    assert r.manifest["stages"][3]["attempts"] == 1


# --- E2E-02 ---------------------------------------------------------------------------------
def test_e2e_02_format_matrix(fixtures, tmp_path):
    manifests = {}
    for fmt in ("glb", "fbx", "obj"):
        case = fixtures("car", "joined", fmt=fmt)
        before = snapshot(case)
        r = run(case_input(case), tmp_path / fmt, "--no-vlm")
        assert_common(r, case, before)
        manifests[fmt] = strip(r.manifest, "source")
    assert_same(manifests["glb"], manifests["fbx"])
    assert_same(manifests["glb"], manifests["obj"])


# --- E2E-03 ---------------------------------------------------------------------------------
@pytest.mark.parametrize("seed", range(5))
def test_e2e_03_fused_car(fixtures, tmp_path, seed):
    case = fixtures("car", "fused", seed)
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--no-vlm")
    assert_common(r, case, before)
    wheels = [p for p in r.manifest["parts"] if p["role"] == "wheel"]
    assert len(wheels) == 4 and all(p["tier"] == 1 for p in wheels)
    s3 = r.manifest["stages"][3]
    assert s3["strategy"] == "tier1" and s3["retries"][0]["strategy"] == "tier0"
    closed = next(c for c in r.report["checks"] if c["id"] == "parts_closed")
    assert closed["status"] == "PASS"


# --- E2E-06a --------------------------------------------------------------------------------
@pytest.mark.parametrize("kind,variant,names", [
    ("quad", "fused", ["Rotor_FL", "Rotor_FR", "Rotor_RL", "Rotor_RR"]),
    ("hex", "joined", [f"Rotor_{i:02d}" for i in range(1, 7)]),
])
def test_e2e_06a_drone_blender_side(fixtures, tmp_path, kind, variant, names):
    case = fixtures(kind, variant)
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--no-vlm")
    assert_common(r, case, before)
    asset = r.manifest["asset"]
    assert sorted(p["name"] for p in r.manifest["parts"] if p["role"] == "rotor") == sorted(
        f"{asset}_{n}" for n in names)


# --- E2E-07a --------------------------------------------------------------------------------
def test_e2e_07a_tank_blender_side(fixtures, tmp_path):
    case = fixtures("tank", "fused")
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--no-vlm")
    assert_common(r, case, before)
    bones = {b["name"]: b["parent"] for b in r.manifest["rig"]["bones"]}
    assert bones["Barrel"] == "Turret" and bones["Turret"] == "root"
    barrel = roles_by_name(r.manifest)["Tank_Barrel"]
    assert barrel["joint"]["type"] == "revolute" and barrel["joint"]["limits"] == [-5.0, 20.0]
    assert {"Tank_Track_L", "Tank_Track_R"} <= set(roles_by_name(r.manifest))


# --- E2E-08 ---------------------------------------------------------------------------------
@pytest.mark.parametrize("seed", range(5))
def test_e2e_08_arbitrary_pose_and_scale(fixtures, tmp_path, seed):
    case = fixtures("car", "noisy", seed)
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--no-vlm", "--length-m", "4.5")
    # length within 5%; the verifier's geometry check fails if front/rear were swapped
    assert_common(r, case, before, length_tol=0.05)
    assert r.manifest["frame"]["scale_source"] == "user"


# --- E2E-09 ---------------------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(NEGATIVES))
def test_e2e_09_negative_inputs(negatives, tmp_path, name):
    case = negatives(name)
    expected = json.loads((case / "expected.json").read_text())
    inp = next(p for p in case.iterdir() if p.name != "expected.json")
    before = snapshot(case)
    r = run(inp, tmp_path / "out")
    assert r.code == expected["exit_code"], r.stdout + r.stderr[-2000:]
    rep = r.report
    assert rep["status"] == expected["status"]
    assert rep["failed_gate"] == expected["gate"]
    assert expected["gate"] in rep["message"] and expected["check"] in rep["message"]
    assert (r.out / "report.md").is_file()
    assert not list(r.out.glob("*.fbx")) and not list(r.out.glob("*.glb")), "partial export left behind"
    assert snapshot(case) == before


# --- E2E-10 ---------------------------------------------------------------------------------
def test_e2e_10_resume_and_determinism(fixtures, tmp_path):
    case = fixtures("car", "fused", 1)
    inp = case_input(case)
    a = run(inp, tmp_path / "a", "--no-vlm")
    b = run(inp, tmp_path / "b", "--no-vlm")
    first = run(inp, tmp_path / "c", "--no-vlm", "--to-stage", "S4")
    assert first.code == 0 and first.report["status"] == "INCOMPLETE"
    assert not list((tmp_path / "c").glob("*.fbx"))
    c = run(inp, tmp_path / "c", "--no-vlm", "--from-stage", "S5")
    for r in (a, b, c):
        assert r.code == 0, r.report["message"]
    assert strip(a.manifest) == strip(b.manifest) == strip(c.manifest)
    assert verify(c.out, case)["ok"]


# --- E2E-11 ---------------------------------------------------------------------------------
def _no_secret(out: Path):
    for p in out.rglob("*"):
        if p.is_file():
            assert SECRET.encode() not in p.read_bytes(), f"secret leaked into {p}"


def test_e2e_11a_vlm_replay(fixtures, tmp_path):
    case = fixtures("car", "fused", ambiguous=True)
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--vlm", "replay", "--cassette",
            CASSETTES / "car_ambiguous_heading.json")
    assert not r.report["vlm"].get("misses"), "cassette miss: re-record tests/cassettes (see README there)"
    assert_common(r, case, before)
    assert r.manifest["frame"]["heading"]["decided_by"] == "vlm"
    assert r.report["vlm"]["calls"] == 1
    _no_secret(r.out)


@pytest.mark.parametrize("variant", ["invalid_response", "cap_zero", "no_vlm"])
def test_e2e_11bc_vlm_fallback(fixtures, tmp_path, variant):
    case = fixtures("car", "fused", ambiguous=True)
    args = {
        "invalid_response": ["--vlm", "replay", "--cassette", CASSETTES / "car_ambiguous_heading_invalid.json"],
        "cap_zero": ["--vlm", "replay", "--cassette", CASSETTES / "car_ambiguous_heading.json", "--vlm-cap", "0"],
        "no_vlm": ["--no-vlm"],
    }[variant]
    r = run(case_input(case), tmp_path / "out", *args)
    rep = r.report
    assert r.code == 2 and rep["status"] == "NEEDS_REVIEW", rep["message"]
    assert all(s["status"] in ("PASS", "WARN") for s in r.manifest["stages"])
    assert len(r.manifest["stages"]) == 10, "the run must complete via heuristics"
    warn = next(c for c in rep["checks"] if c["id"] == "heading_confidence")
    assert warn["status"] == "WARN"
    assert r.manifest["frame"]["heading"]["decided_by"] == "heuristic"
    if variant == "cap_zero":
        assert rep["vlm"]["cap_reached"] and rep["vlm"]["calls"] == 0
    if variant == "invalid_response":
        assert any("not valid JSON" in f for f in rep["vlm"]["failures"])
    # The heuristic fallback really is wrong here (the asset arrives turned 180 degrees), which is
    # exactly why it must not be READY. The verifier sees the flip:
    assert not verify(r.out, case)["ok"]
    _no_secret(r.out)


# --- E2E-12 ---------------------------------------------------------------------------------
@pytest.mark.parametrize("doors", [True, False])
def test_e2e_12_optional_parts(fixtures, tmp_path, doors):
    case = fixtures("car", "joined", doors=doors)
    before = snapshot(case)
    r = run(case_input(case), tmp_path / "out", "--no-vlm")
    assert_common(r, case, before)
    names = set(roles_by_name(r.manifest))
    bones = {b["name"] for b in r.manifest["rig"]["bones"]}
    clips = {c["name"] for c in r.manifest["clips"]}
    if doors:
        assert {"Car_Door_L", "Car_Door_R"} <= names and {"Door_L", "Door_R"} <= bones and "Door_Open" in clips
    else:
        assert not any("Door" in n for n in names | bones | clips)


# --- E2E-13 ---------------------------------------------------------------------------------
def test_e2e_13_stage_failure_containment(fixtures, tmp_path):
    case = fixtures("car", "fused", 2)
    out = tmp_path / "out"
    r = run(case_input(case), out, "--no-vlm", env={"RIGFORGE_INJECT_FAULT": "S6"})
    assert r.code == 1
    rep = r.report
    assert rep["status"] == "FAILED" and rep["error"]["stage"] == "S6"
    assert "fault injected" in rep["error"]["traceback"]
    assert "Traceback" in (out / "report.md").read_text()
    for sid in ("S0", "S1", "S2", "S3", "S4", "S5"):
        assert (out / "checkpoints" / f"{sid}.blend").is_file() and (out / "checkpoints" / f"{sid}.json").is_file()
    assert not (out / "checkpoints" / "S6.blend").exists()
    assert not list(out.glob("*.fbx"))
    before = snapshot(case)
    r2 = run(case_input(case), out, "--no-vlm", "--from-stage", "S6")
    assert_common(r2, case, before)


# --- E2E-14 ---------------------------------------------------------------------------------
EVAL_SET = [(k, v) for k in ("car", "truck", "quad", "hex", "tank") for v in ("clean", "joined", "fused", "noisy")]


def test_e2e_14_evaluation_harness(fixtures, tmp_path):
    cases = tmp_path / "cases"
    cases.mkdir()
    for kind, variant in EVAL_SET:
        src = fixtures(kind, variant)
        shutil.copytree(src, cases / src.name)
    src = fixtures("car", "joined", doors=True)
    shutil.copytree(src, cases / src.name)
    p = rigforge("eval", cases, "--out", tmp_path / "eval", "--no-vlm", timeout=900)
    summary = json.loads((tmp_path / "eval" / "summary.json").read_text())
    assert (tmp_path / "eval" / "summary.md").is_file()
    bad = [r["case"] for r in summary["rows"] if not (r["qm1"] and r["qm2"] and r["qm4"] and all(r["qm5"])
                                                     and all(r["qm6"]) and r["qm7"] and r["status_ok"])]
    assert summary["qm9_pass"] and p.returncode == 0, f"failing cases: {bad}\n{p.stdout}{p.stderr[-2000:]}"
    assert summary["cases"] == len(EVAL_SET) + 1


def test_verifier_rejects_a_broken_export(fixtures, tmp_path):
    """A check that cannot fail is not a check: corrupt a passing output and the verifier must notice."""
    case = fixtures("car", "joined")
    r = run(case_input(case), tmp_path / "out", "--no-vlm")
    assert r.code == 0
    # Judge the output against the ground truth of a different car (another seed): pivots and
    # geometry differ, so the verdict must be negative.
    other = fixtures("car", "joined", 3)
    shutil.copy(other / "truth.json", tmp_path / "truth.json")
    shutil.copy(other / "truth_vertices.npy", tmp_path / "truth_vertices.npy")
    verdict = verify(r.out, tmp_path)
    assert not verdict["ok"]
    assert any("geometry_matches_truth" in f for f in failed_checks(verdict))
