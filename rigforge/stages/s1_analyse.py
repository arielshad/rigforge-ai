"""S1 Analyse: asset family and confidence (FR-03). Heuristic only; VLM classification is T-103."""

from __future__ import annotations

from rigforge.blender import scene
from rigforge.families import FAMILIES
from rigforge.geometry.classify import CONFIDENCE_THRESHOLD, classify, features
from rigforge.stages.base import RunContext, check


class Analyse:
    id = "S1"
    name = "Analyse"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        m = scene.to_arrays(ctx.source_object())
        f = features(m)
        fam, conf = classify(f)
        decided = "heuristic"
        if ctx.options.get("family"):
            fam, conf, decided = ctx.options["family"], 1.0, "user"
        ctx.manifest["family"] = {"value": fam, "confidence": conf, "decided_by": decided,
                                  "features": {k: round(float(v), 4) for k, v in f.items()}}

    def gate(self, ctx: RunContext) -> list[dict]:
        fam = ctx.manifest["family"]
        ok = fam["value"] in FAMILIES
        checks = [check("family_supported", ok, f"family '{fam['value']}'"
                        + ("" if ok else "; give --family to override"), warn_only=True, blocking=True)]
        if ok:
            conf_ok = fam["confidence"] >= CONFIDENCE_THRESHOLD
            checks.append(check("family_confidence", conf_ok,
                                f"confidence {fam['confidence']:.2f} (threshold {CONFIDENCE_THRESHOLD})",
                                warn_only=True, blocking=True))
        return checks
