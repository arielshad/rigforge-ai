"""E2E-19: the same car processed through the Blender add-on gives the same asset.json as the CLI.

The add-on is packaged as a zip, installed and enabled the way a user does (Preferences > Install
from Disk), into an isolated user directory, then driven through its operators in a fresh process.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from tests.e2e.harness import ROOT, case_input, run
from tools.build_addon import build

pytestmark = pytest.mark.e2e


def strip(m: dict) -> dict:
    for s in m["stages"]:
        s.pop("seconds", None)
    return m


def test_e2e_19_addon_matches_cli(fixtures, tmp_path):
    case = fixtures("car", "fused", 4)
    glb = case_input(case)
    cli = run(glb, tmp_path / "cli", "--no-vlm")
    assert cli.code == 0

    zip_path = build(tmp_path / "dist")
    env = dict(os.environ, BLENDER_USER_SCRIPTS=str(tmp_path / "user"), BLENDER_USER_CONFIG=str(tmp_path / "cfg"))
    cmd = f'"{sys.executable}" -m rigforge.cli'  # quoted, as a user would for a path with spaces
    p = subprocess.run([sys.executable, str(ROOT / "tests/e2e/addon_driver.py"), str(zip_path), str(glb),
                        str(tmp_path / "addon_file"), str(tmp_path / "addon_sel"), cmd],
                       capture_output=True, text=True, env=env, cwd=ROOT, timeout=600)
    line = next((ln for ln in p.stdout.splitlines() if ln.startswith("ADDON ")), None)
    assert line, p.stdout[-3000:] + p.stderr[-3000:]
    r = json.loads(line[6:])

    assert r["install"] == ["FINISHED"] and r["enable"] == ["FINISHED"]
    assert r["file_run"] == ["FINISHED"] and r["file_status"] == "READY", r["file_message"]
    # identical manifest to the CLI's for the same file
    a = strip(json.loads((tmp_path / "cli" / "asset.json").read_text()))
    b = strip(json.loads((tmp_path / "addon_file" / "asset.json").read_text()))
    assert a == b
    # the rigged result was imported into the scene, and the report opened
    assert {"Car_Rig", "Car_Body", "Car_Wheel_FL", "Car_Wheel_FR", "Car_Wheel_RL", "Car_Wheel_RR"} <= set(
        r["imported"])
    assert r["report_text"]
    assert (tmp_path / "addon_file" / "viewer.html").is_file()
    # the selection path works too, and one stage can be re-run from its checkpoint
    assert r["sel_run"] == ["FINISHED"] and r["sel_status"] == "READY"
    sel = json.loads((tmp_path / "addon_sel" / "asset.json").read_text())
    assert sorted(x["name"] for x in sel["parts"]) == sorted(x["name"] for x in a["parts"])
    assert r["stage_run"] == ["FINISHED"] and r["stage_status"] == "INCOMPLETE"
