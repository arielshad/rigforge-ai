"""Helpers for Tier A scenarios: fixtures on demand, CLI runs, the independent verifier, P1-P5."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
VERIFIER = ROOT / "tests" / "e2e" / "verify_outputs.py"
SCHEMA = ROOT / "rigforge" / "schema"
SECRET = "rf-test-secret-6f1c0d9a2b"  # planted in the environment; must never appear in outputs (NFR-7)


def schema(name: str) -> dict:
    return json.loads((SCHEMA / f"{name}.schema.json").read_text())


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def snapshot(d: Path) -> dict[str, str]:
    return {str(p.relative_to(d)): sha256(p) for p in sorted(d.rglob("*")) if p.is_file()}


@dataclass
class Run:
    code: int
    out: Path
    stdout: str
    stderr: str

    @property
    def report(self) -> dict:
        return json.loads((self.out / "report.json").read_text())

    @property
    def manifest(self) -> dict:
        return json.loads((self.out / "asset.json").read_text())


def rigforge(*args, env: dict | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    e.update({"RIGFORGE_VLM_API_KEY": SECRET, "ANTHROPIC_API_KEY": SECRET, "OPENAI_API_KEY": SECRET})
    e.update(env or {})
    return subprocess.run([sys.executable, "-m", "rigforge.cli", *map(str, args)], capture_output=True, text=True,
                          env=e, cwd=ROOT, timeout=timeout)


def run(input_path: Path, out: Path, *args, env: dict | None = None) -> Run:
    p = rigforge("run", input_path, "--out", out, *args, env=env)
    return Run(p.returncode, out, p.stdout, p.stderr)


def verify(out: Path, case: Path, length_tol: float = 0.005) -> dict:
    p = subprocess.run([sys.executable, str(VERIFIER), str(out), str(case / "truth.json"),
                        "--length-tol", str(length_tol)], capture_output=True, text=True, cwd=ROOT, timeout=300)
    line = next((ln for ln in p.stdout.splitlines() if ln.startswith("VERDICT ")), None)
    assert line, f"verifier produced no verdict:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}"
    return json.loads(line[len("VERDICT "):])


def failed_checks(verdict: dict) -> list[str]:
    return [f"{k}:{c['id']}: {c['detail']}" for k in ("fbx", "glb", "collision") for c in verdict[k] if not c["ok"]]


def case_input(case: Path) -> Path:
    return next(p for p in sorted(case.iterdir()) if p.suffix in (".glb", ".fbx", ".obj"))


def assert_common(r: Run, case: Path, before: dict[str, str], length_tol: float = 0.005,
                  status: str = "READY") -> dict:
    """P1-P5 of docs/05-e2e-test-plan.md section 2. Returns the verifier verdict."""
    rep, man = r.report, r.manifest
    # P1 exit code, status, schema, no FAIL
    jsonschema.validate(rep, schema("report"))
    assert rep["status"] == status, f"{rep['status']}: {rep['message']}\n{r.stdout}\n{r.stderr[-3000:]}"
    assert r.code == {"READY": 0, "NEEDS_REVIEW": 2}[status]
    assert not [c for c in rep["checks"] if c["status"] == "FAIL"]
    # P2 manifest schema, every stage PASS
    jsonschema.validate(man, schema("manifest"))
    if status == "READY":
        assert [s["status"] for s in man["stages"]] == ["PASS"] * 10, man["stages"]
    # P3 + P4: exported files re-imported in a fresh process and judged against ground truth
    verdict = verify(r.out, case, length_tol)
    assert verdict["ok"], "independent verifier failed:\n" + "\n".join(failed_checks(verdict))
    # P5 input untouched, nothing written next to it
    assert snapshot(case) == before, "files in the input directory changed"
    return verdict
