"""S5 Pivot: joint per moving part (FR-15)."""

from __future__ import annotations

import numpy as np

from rigforge.geometry import joints
from rigforge.stages.base import RunContext, check

PAIRS = [("_Wheel_FL", "_Wheel_FR"), ("_Wheel_RL", "_Wheel_RR"), ("_Door_L", "_Door_R"),
         ("_Rotor_FL", "_Rotor_FR"), ("_Rotor_RL", "_Rotor_RR")] + [
    (f"_Wheel_M{i}L", f"_Wheel_M{i}R") for i in range(1, 6)]


# Expected joint direction per role in the canonical frame (sign-agnostic); tolerance in degrees.
AXIS_RULE = {"wheel": np.array([1.0, 0, 0]), "rotor": np.array([0, 0, 1.0]), "turret": np.array([0, 0, 1.0]),
             "door": np.array([0, 0, 1.0]), "barrel": np.array([1.0, 0, 0])}
AXIS_TOL_DEG = 5.0


class Pivot:
    id = "S5"
    name = "Pivot"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        for p in ctx.moving_parts():
            front = p["role"] == "wheel" and "_Wheel_F" in p["name"]
            joint, _ = joints.joint_for(p["role"], ctx.part_mesh(p), p["name"], front)
            p["joint"] = {k: (np.asarray(v).tolist() if isinstance(v, np.ndarray) else v)
                          for k, v in joint.items()}

    def gate(self, ctx: RunContext) -> list[dict]:
        L = ctx.length
        moving = ctx.moving_parts()
        missing = [p["name"] for p in moving if "joint" not in p]
        checks = [check("joints_present", not missing, f"{len(moving)} moving parts have joints"
                        if not missing else f"no joint: {missing}")]
        outside = []
        for p in moving:
            if "joint" not in p:
                continue
            lo, hi = np.array(p["bbox"])
            pad = 0.1 * (hi - lo) / 2 + 1e-6 * L
            piv = np.array(p["joint"]["pivot"])
            if np.any(piv < lo - pad) or np.any(piv > hi + pad):
                outside.append(p["name"])
            ax = np.array(p["joint"]["axis"])
            if abs(np.linalg.norm(ax) - 1) > 1e-3:
                outside.append(p["name"] + " (axis not unit)")
        checks.append(check("pivot_in_part", not outside, "every pivot lies within its part"
                            if not outside else f"pivot outside part: {outside}"))
        tilted = []
        for p in moving:
            if "joint" not in p:
                continue
            want = AXIS_RULE.get(p["role"])
            if want is None:
                continue
            ax = np.array(p["joint"]["axis"], float)
            err = np.degrees(np.arccos(min(1.0, abs(float(ax @ want)) / np.linalg.norm(ax))))
            if err > AXIS_TOL_DEG:
                tilted.append(f"{p['name']} {err:.1f} deg")
        checks.append(check("axis_plausible", not tilted, f"joint axes within {AXIS_TOL_DEG} deg of their "
                            "family direction" if not tilted else "tilted: " + "; ".join(tilted)))
        byname = {p["name"]: p for p in moving}
        bad = []
        for a, b in PAIRS:
            pa, pb = byname.get(ctx.asset + a), byname.get(ctx.asset + b)
            if pa and pb and "joint" in pa and "joint" in pb:
                qa, qb = np.array(pa["joint"]["pivot"]), np.array(pb["joint"]["pivot"])
                err = np.abs(qa * np.array([-1, 1, 1]) - qb).max()
                if err > 0.01 * L:
                    bad.append(f"{a[1:]}/{b[1:]} off by {err:.3f} m")
        checks.append(check("pivots_mirrored", not bad, "paired pivots mirror across X = 0"
                            if not bad else "; ".join(bad)))
        return checks
