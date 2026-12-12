"""Readiness report: report.json (schema-validated) and report.md. Spec FR-44, FR-45.

Status rules (the pipeline never reports READY with a FAIL check):

* FAILED       - any FAIL check, or an unhandled error.
* NEEDS_REVIEW - no FAIL, but at least one WARN (low confidence, heuristic fallback, merged parts,
                 or a stop because the family is unknown).
* INCOMPLETE   - every gate run so far passed, but the run was stopped early by --to-stage.
* READY        - all ten stages ran and every check passed.
"""

from __future__ import annotations

from pathlib import Path

from rigforge import manifest as mf
from rigforge.versions import runtime_versions

EXIT_CODES = {"READY": 0, "INCOMPLETE": 0, "FAILED": 1, "NEEDS_REVIEW": 2}


def overall_status(checks: list[dict], *, error: bool, complete: bool) -> str:
    statuses = {c["status"] for c in checks}
    if error or "FAIL" in statuses:
        return "FAILED"
    if "WARN" in statuses:
        return "NEEDS_REVIEW"
    if not complete:
        return "INCOMPLETE"
    return "READY"


def score(checks: list[dict], status: str) -> int:
    fails = sum(c["status"] == "FAIL" for c in checks)
    warns = sum(c["status"] == "WARN" for c in checks)
    s = 100 - 30 * fails - 10 * warns
    if status == "FAILED":
        s = min(s, 40)
    elif status == "NEEDS_REVIEW":
        s = min(s, 89)
    return max(0, min(100, s))


def flat_checks(manifest: dict) -> list[dict]:
    out = []
    for st in manifest.get("stages", []):
        gate = "G" + st["id"][1:]
        for c in st.get("checks", []):
            item = {"stage": st["id"], "gate": gate, "id": c["id"], "status": c["status"],
                    "message": c["message"]}
            if c.get("blocking"):
                item["blocking"] = True
            out.append(item)
    return out


def decisions(manifest: dict) -> list[dict]:
    out = []
    fam = manifest.get("family")
    if fam:
        out.append({"what": "family", "value": fam["value"], "decided_by": fam["decided_by"],
                    "confidence": fam["confidence"], "tier": None})
    frame = manifest.get("frame")
    if frame:
        h = frame["heading"]
        out.append({"what": "heading", "value": "front=-Y", "decided_by": h["decided_by"],
                    "confidence": h["confidence"], "tier": None})
        out.append({"what": "scale", "value": frame["length_m"], "decided_by": frame["scale_source"],
                    "confidence": None, "tier": None})
    for p in manifest.get("parts", []):
        out.append({"what": f"part {p['id']}", "value": p.get("name") or p["role"],
                    "decided_by": p["decided_by"], "confidence": p["confidence"], "tier": p["tier"]})
    return out


def build(manifest: dict, *, input_path: str, vlm: dict, error: dict | None, complete: bool,
          message: str = "") -> dict:
    checks = flat_checks(manifest)
    status = overall_status(checks, error=error is not None, complete=complete)
    failed_gate = None
    if error is None:
        for c in checks:
            if c["status"] == "FAIL" or c.get("blocking"):
                failed_gate = c["gate"]
                break
    if not message:
        message = _message(status, checks, failed_gate, error)
    outputs = dict(manifest.get("exports", {}))
    outputs.pop("settings", None)
    rep = {
        "schema_version": mf.SCHEMA_VERSION,
        "asset": manifest.get("asset"),
        "input": input_path,
        "status": status,
        "exit_code": EXIT_CODES[status],
        "score": score(checks, status),
        "message": message,
        "versions": runtime_versions(),
        "stages": [
            {k: st[k] for k in ("id", "name", "status", "attempts", "seconds", "strategy") if k in st}
            for st in manifest.get("stages", [])
        ],
        "checks": checks,
        "decisions": decisions(manifest),
        "merged_into_body": manifest.get("merged_into_body", []),
        "vlm": vlm,
        "outputs": outputs,
        "failed_gate": failed_gate,
        "error": error,
    }
    return rep


def _message(status: str, checks: list[dict], failed_gate: str | None, error: dict | None) -> str:
    if error is not None:
        return f"Stage {error['stage']} raised {error['type']}: {error['message']}"
    if status == "FAILED":
        bad = [c for c in checks if c["status"] == "FAIL"]
        c = bad[0]
        return f"Stopped at gate {c['gate']} ({c['stage']}): {c['id']}: {c['message']}"
    if status == "NEEDS_REVIEW":
        blocking = [c for c in checks if c.get("blocking")]
        if blocking:
            c = blocking[0]
            return f"Stopped for review at gate {c['gate']} ({c['stage']}): {c['id']}: {c['message']}"
        warns = [c for c in checks if c["status"] == "WARN"]
        return "Completed with warnings: " + "; ".join(f"{c['gate']} {c['id']}" for c in warns)
    if status == "INCOMPLETE":
        return "Stopped early as requested (--to-stage); every gate run so far passed."
    return "All gates passed."


def write(report: dict, out_dir: Path) -> None:
    mf.save(report, out_dir / "report.json", schema="report")
    (out_dir / "report.md").write_text(to_markdown(report))


def to_markdown(rep: dict) -> str:
    lines = [
        f"# RigForge report: {rep['asset'] or '(unnamed)'}",
        "",
        f"**Status: {rep['status']}** (score {rep['score']}/100, exit code {rep['exit_code']})",
        "",
        rep["message"],
        "",
        f"Input: `{rep['input']}`",
        "",
    ]
    v = rep["versions"]
    lines += [f"Versions: rigforge {v.get('rigforge')}, Python {v.get('python')}, bpy {v.get('bpy')}", ""]
    if rep["error"]:
        lines += ["## Error", "", f"`{rep['error']['type']}` in stage {rep['error']['stage']}:", "",
                  "```", rep["error"]["traceback"].rstrip(), "```", ""]
    lines += ["## Stages", "", "| Stage | Name | Status | Attempts | Strategy | Seconds |",
              "|---|---|---|---|---|---|"]
    for st in rep["stages"]:
        lines.append(f"| {st['id']} | {st.get('name', '')} | {st['status']} | {st['attempts']} | "
                     f"{st.get('strategy', '')} | {st['seconds']:.2f} |")
    lines += ["", "## Checks", "", "| Gate | Check | Status | Detail |", "|---|---|---|---|"]
    for c in rep["checks"]:
        lines.append(f"| {c['gate']} | {c['id']} | {c['status']} | {c['message']} |")
    lines += ["", "## Decisions", "", "| What | Value | Decided by | Confidence | Tier |", "|---|---|---|---|---|"]
    for d in rep["decisions"]:
        conf = "" if d["confidence"] is None else f"{d['confidence']:.2f}"
        tier = "" if d.get("tier") is None else str(d["tier"])
        lines.append(f"| {d['what']} | {d['value']} | {d['decided_by']} | {conf} | {tier} |")
    if rep["merged_into_body"]:
        lines += ["", "Parts merged into the body (role could not be assigned): "
                  + ", ".join(rep["merged_into_body"])]
    vlm = rep["vlm"]
    lines += ["", "## VLM", "", f"Mode `{vlm['mode']}`, {vlm['calls']} of {vlm['cap']} calls used"
              + (" (cap reached)" if vlm["cap_reached"] else "") + "."]
    for f in vlm["failures"]:
        lines.append(f"- fallback: {f}")
    if rep.get("outputs"):
        lines += ["", "## Outputs", ""] + [f"- {k}: `{v}`" for k, v in rep["outputs"].items()]
    return "\n".join(lines) + "\n"
