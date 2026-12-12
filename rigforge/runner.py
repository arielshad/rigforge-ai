"""Linear stage runner: checkpoints, resume, retries, failure capture, structured log (T-004)."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

import bpy

from rigforge import manifest as mf
from rigforge import report as rp
from rigforge.blender import scene
from rigforge.stages import STAGES
from rigforge.stages.base import RunContext
from rigforge.vlm import DEFAULT_CAP
from rigforge.vlm import make as make_vlm

MAX_RETRIES = 2
FAULT_ENV = "RIGFORGE_INJECT_FAULT"  # test hook: a stage id that raises (E2E-13)
STAGE_IDS = [s.id for s in STAGES]


@dataclass
class Options:
    input: Path
    out: Path
    family: str | None = None
    length_m: float | None = None
    from_stage: str | None = None
    to_stage: str | None = None
    vlm: str = "none"
    cassette: Path | None = None
    vlm_cap: int = DEFAULT_CAP
    seed: int = 0
    max_tris: int = 1_000_000


class ResumeError(Exception):
    pass


def asset_name(path: Path) -> str:
    chunks = [c for c in re.split(r"[^A-Za-z0-9]+", path.stem) if c]
    name = "".join(c[0].upper() + c[1:] for c in chunks)
    if not name or not name[0].isalpha():
        name = "Asset" + name
    return name


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    except OSError:
        return ""
    return h.hexdigest()


class Log:
    def __init__(self, path: Path):
        self.path = path

    def __call__(self, **event) -> None:
        event = {"t": round(time.time(), 3), **event}
        with open(self.path, "a") as f:
            f.write(json.dumps(event, sort_keys=True) + "\n")


def checkpoint_paths(out: Path, stage_id: str) -> tuple[Path, Path]:
    d = out / "checkpoints"
    return d / f"{stage_id}.blend", d / f"{stage_id}.json"


def _save_checkpoint(out: Path, stage_id: str, manifest: dict) -> None:
    blend, js = checkpoint_paths(out, stage_id)
    blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True, compress=False)
    mf.save(manifest, js)


def _load_checkpoint(out: Path, stage_id: str) -> dict:
    blend, js = checkpoint_paths(out, stage_id)
    if not blend.exists() or not js.exists():
        raise ResumeError(f"no checkpoint for {stage_id} in {out / 'checkpoints'}")
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    return mf.load(js)


def export_paths(out: Path, asset: str) -> list[Path]:
    return [out / f"{asset}.fbx", out / f"{asset}.glb", out / f"{asset}_Collision.fbx"]


def _remove(paths: list[Path], keep: Path) -> None:
    for p in paths:
        if p.exists() and p.resolve() != keep.resolve():  # never delete the input
            p.unlink()


def _clean_outputs(out: Path, first_stage: int, asset: str, keep: Path) -> None:
    for sid in STAGE_IDS[first_stage:]:
        _remove(list(checkpoint_paths(out, sid)), keep)
    _remove(export_paths(out, asset) + [out / n for n in ("asset.json", "report.json", "report.md")], keep)


def run(opts: Options) -> dict:
    """Run the pipeline. Always writes report.json/report.md and returns the report."""
    out = Path(opts.out)
    out.mkdir(parents=True, exist_ok=True)
    log = Log(out / "run.log.jsonl")
    i_from = STAGE_IDS.index(opts.from_stage) if opts.from_stage else 0
    i_to = STAGE_IDS.index(opts.to_stage) if opts.to_stage else len(STAGES) - 1
    if i_to < i_from:
        raise ValueError("--to-stage is before --from-stage")
    budget = make_vlm(opts.vlm, opts.cassette, opts.vlm_cap)
    input_path = Path(opts.input)
    asset = asset_name(input_path)

    if i_from > 0:
        manifest = _load_checkpoint(out, STAGE_IDS[i_from - 1])
        if manifest["source"]["sha256"] != sha256(input_path):
            raise ResumeError("input file differs from the one the checkpoint was made from")
        manifest["options"]["vlm"] = opts.vlm
        manifest["options"]["vlm_cap"] = opts.vlm_cap
        manifest["stages"] = [s for s in manifest["stages"] if STAGE_IDS.index(s["id"]) < i_from]
    else:
        scene.reset()
        manifest = mf.new_manifest(
            asset,
            {"path": str(input_path), "sha256": sha256(input_path),
             "format": input_path.suffix.lower().lstrip(".")},
            {"family": opts.family, "length_m": opts.length_m, "seed": opts.seed, "vlm": opts.vlm,
             "vlm_cap": opts.vlm_cap, "max_tris": opts.max_tris},
        )
    _clean_outputs(out, i_from, asset, input_path)
    log(event="run_start", input=str(input_path), from_stage=STAGE_IDS[i_from], to_stage=STAGE_IDS[i_to])

    ctx = RunContext(input_path=input_path, out_dir=out, asset=manifest["asset"], manifest=manifest,
                     vlm=budget, seed=opts.seed)
    error = None
    stop = False
    for i in range(i_from, i_to + 1):
        stage = STAGES[i]
        entry = {"id": stage.id, "name": stage.name, "status": "PASS", "attempts": 0, "seconds": 0.0,
                 "vlm_calls": 0, "checks": []}
        t0 = time.perf_counter()
        calls0 = budget.calls
        retries = []
        before = copy.deepcopy(ctx.manifest)
        for attempt, strategy in enumerate(stage.strategies[: MAX_RETRIES + 1]):
            if attempt > 0:  # restore the pre-stage state, then try the next strategy
                if i > 0:
                    _load_checkpoint(out, STAGE_IDS[i - 1])
                else:
                    scene.reset()
                ctx.manifest = copy.deepcopy(before)
            ctx.attempt, ctx.strategy, ctx.scratch = attempt, strategy, {}
            entry["attempts"] = attempt + 1
            if len(stage.strategies) > 1:
                entry["strategy"] = strategy
            try:
                if os.environ.get(FAULT_ENV) == stage.id:
                    raise RuntimeError(f"fault injected into {stage.id} by {FAULT_ENV}")
                stage.run(ctx)
                checks = stage.gate(ctx)
            except Exception as e:
                error = {"stage": stage.id, "type": type(e).__name__, "message": str(e)[:500],
                         "traceback": traceback.format_exc()}
                checks = []
                break
            fails = [c for c in checks if c["status"] == "FAIL"]
            if fails and attempt + 1 < min(len(stage.strategies), MAX_RETRIES + 1):
                retries.append({"strategy": strategy, "failed_checks": fails})
                log(event="retry", stage=stage.id, strategy=strategy, failed=[c["id"] for c in fails])
                continue
            break
        entry["checks"] = checks
        if retries:
            entry["retries"] = retries
        statuses = {c["status"] for c in checks}
        if error:
            entry["status"] = "ERROR"
        elif "FAIL" in statuses:
            entry["status"] = "FAIL"
        elif any(c.get("blocking") for c in checks):
            entry["status"] = "STOPPED"
        elif "WARN" in statuses:
            entry["status"] = "WARN"
        entry["seconds"] = round(time.perf_counter() - t0, 3)
        entry["vlm_calls"] = budget.calls - calls0
        ctx.manifest["stages"].append(entry)
        log(event="stage_end", stage=stage.id, status=entry["status"], attempts=entry["attempts"],
            strategy=entry.get("strategy"), seconds=entry["seconds"], vlm_calls=entry["vlm_calls"])
        if entry["status"] in ("ERROR", "FAIL", "STOPPED"):
            stop = True
            break
        _save_checkpoint(out, stage.id, ctx.manifest)

    complete = not stop and i_to == len(STAGES) - 1
    if not complete:
        _remove(export_paths(out, asset), input_path)  # never leave a partial export behind
        ctx.manifest.pop("exports", None)
    rep = rp.build(ctx.manifest, input_path=str(input_path), vlm=budget.summary(), error=error,
                   complete=complete)
    ctx.manifest["status"] = rep["status"]
    mf.save(ctx.manifest, out / "asset.json")
    rp.write(rep, out)
    log(event="run_end", status=rep["status"], exit_code=rep["exit_code"])
    return rep
