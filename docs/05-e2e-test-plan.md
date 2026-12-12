# 05 - End-to-End Test Plan

**Version:** 0.1 | **Date:** December 2026 | **Part of:** [04-verification-plan.md](./04-verification-plan.md) (levels L3 and L5)

An end-to-end test starts from an input file and a CLI command and judges only externally visible
results: exit code, output files, reports, and behaviour in Unreal.

---

## 1. Tiers

| Tier | Path covered | Where | When |
|---|---|---|---|
| **A** | `rigforge run` S0-S9, then independent re-import of the outputs in a fresh Blender process | CI-hosted | every PR |
| **B** | Tier A outputs -> U1 import -> U2 validation -> functional test in headless Unreal | CI-unreal | nightly, release |
| **C** | Human walk-through of the demo script | workstation | release |

Tier A assertions are made by a **separate verifier** (`tests/e2e/verify_outputs.py`) that reads
only the exported FBX/GLB and the ground truth. It does not import pipeline code, so a pipeline
bug cannot hide itself.

## 2. Common pass conditions

Unless a scenario says otherwise, a passing run means:

- **P1** exit code 0, `report.json` status `READY`, schema-valid, no `FAIL` checks.
- **P2** `asset.json` schema-valid; every stage `PASS`.
- **P3** FBX and GLB exist; re-imported part names, bone names and clip names equal the expected set.
- **P4** every ground-truth moving part matched (IoU >= 0.75); pivot and axis within QM-5 tolerance.
- **P5** input file hash unchanged; nothing written outside `--out`.
- **P6** (Tier B) `ue_report.json` status `READY`: length within 2% of manifest in uu, root scale 1.0, forward +X, up +Z, min Z = 0 +/- 1 uu, bone/sequence/physics-body inventory as expected.

## 3. Scenarios

### Tier A

| ID | Scenario | Input | Command additions | Expected |
|---|---|---|---|---|
| E2E-01 | Happy path, easy car | car `joined`, seed 0, GLB | `--no-vlm` | P1-P5; all parts tier 0 |
| E2E-02 | Format matrix | same car as GLB, FBX, OBJ | `--no-vlm` | P1-P5 for each; manifests equal apart from `source` |
| E2E-03 | Fused car | car `fused`, seeds 0-4 | `--no-vlm` | P1-P5; wheels tier 1; parts closed |
| E2E-06a | Drone, Blender side | quadcopter `fused` + hexacopter `joined` | `--no-vlm` | P1-P5; rotor naming `FL..RR` for quad, `01..06` for hex |
| E2E-07a | Tank, Blender side | tank `fused` | `--no-vlm` | P1-P5; `Barrel` bone child of `Turret`; barrel limits in manifest |
| E2E-08 | Arbitrary pose and scale | car `noisy` (random rotation, unit scale, remeshed) seeds 0-4 | `--no-vlm --length-m 4.5` | P1-P5; length within 5%; F/R not swapped |
| E2E-09 | Negative inputs | each negative fixture | - | Exit 1 (or 2 for chair/sphere -> `NEEDS_REVIEW`); report written; message names the gate; no partial FBX left in `--out` |
| E2E-10 | Resume and determinism | car `fused` | run to S4, then `--from-stage S5`; and a second full run | Final manifest identical in all three (timings stripped) |
| E2E-11 | VLM paths | car `fused` with heading ambiguity | (a) replay cassette (b) replay returning invalid JSON (c) cap = 0 | (a) P1-P5, `decided_by: vlm` (b),(c) completes via heuristics with `WARN`, status at best `NEEDS_REVIEW`; no key material in outputs |
| E2E-12 | Optional parts | car with and without doors | `--no-vlm` | With: `Door_L/R` parts, bones, `Door_Open` clip. Without: none of them, still `READY` |
| E2E-13 | Stage failure containment | car `fused` with a fault injected into S6 | - | Exit 1; S0-S5 checkpoints intact; report has traceback; `--from-stage S6` without the fault succeeds |
| E2E-14 | Evaluation harness | all fixtures | `rigforge eval` | QM-9: 100% on QM-1..QM-7; summary file written |

### Tier B

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| E2E-04 | Car import | U1 + U2 on E2E-01 and E2E-03 outputs | P6; Physics Asset = 1 body + 1 sphere per wheel; sequences named exactly `Wheel_Spin`, `Steer_Left`, `Steer_Right` |
| E2E-05 | Car drives | Functional test on generated map: spawn BP, settle 1 s, `Throttle = 1` for 5 s, then `Steering = 1` for 2 s | Stays above floor; forward displacement > 5 m along +X; each wheel bone rotated > 360 deg; yaw changes during steering phase; no error-level log lines |
| E2E-06 | Drone hovers | U1 + U2 on E2E-06a; functional test: `RotorSpeed = 1` for 3 s | P6; every rotor bone's rotation advances each sampled frame; pawn holds altitude +/- 20 uu |
| E2E-07 | Tank aims | U1 + U2 on E2E-07a; set `TurretYaw = 90`, `BarrelPitch = 15` | P6; turret bone yaw = 90 +/- 1 deg with body unchanged; barrel pitch = 15 +/- 1 and follows turret; request of 60 deg pitch clamps to the manifest limit |
| E2E-15 | Idempotent re-import | Run U1 twice on E2E-01 output | Identical asset inventory; no `_1` duplicates; Blueprint still compiles |
| E2E-16 | Broken export is rejected | U1 + U2 on FBX exported at wrong scale / wrong axis | `ue_report.json` status `FAILED` naming the scale / axis check |
| E2E-17 | Real asset smoke | Full Tier A + B on 3 benchmark assets (one per family) with replayed VLM | P1-P6 on at least 2 of 3; the third, if failing, fails with a report, not a crash |

### Tier C

| ID | Scenario | Expected |
|---|---|---|
| E2E-18 | Demo walk-through following `DEMO_SCRIPT.md` segments 2-4 with one asset per family, from raw file to motion in Unreal, timing each step | Completed with no manual mesh, hierarchy, pivot or scale edits; any manual step taken is written down and becomes an issue |
| E2E-19 | Add-on path | Same car processed through the Blender add-on UI gives the same `asset.json` as the CLI |

## 4. Execution

```bash
# Tier A (every PR)
pytest tests/e2e -m "e2e and not unreal"

# Tier B (self-hosted)
pytest tests/e2e -m unreal --ue-root "$UE_ROOT" --ue-project unreal/RigForgeDemo/RigForgeDemo.uproject
```

Tier B drives the editor with the command line fixed by task T-301 (expected form:
`UnrealEditor-Cmd <uproject> -run=pythonscript -script=<file> -unattended -nosplash -stdout`,
functional tests via the automation command). Each Unreal invocation has a hard timeout; a hang
is a failure. The job uploads `report.json`, `ue_report.json`, the editor log and one screenshot
of the test map per asset.

## 5. Entry and exit criteria

**Entry (Tier A):** L0-L2 green on the commit. **Entry (Tier B):** Tier A green; T-301 complete.

**Exit for a release:**

- All Tier A scenarios pass on Linux, Windows and macOS.
- All Tier B scenarios pass on the pinned Unreal version, twice in a row from a clean project (no cached derived data from a previous run influencing the result).
- E2E-18 completed for all three families.
- No open defect of severity S1 or S2 (below).

## 6. Defect severity

| Sev | Meaning | Example |
|---|---|---|
| S1 | Wrong result reported as `READY`, or data loss | Swapped L/R wheels with a passing report; input file modified |
| S2 | Crash or hang without a report; an MVP scenario fails | Unreal import hangs; fused car fails |
| S3 | Correct refusal that should have succeeded; poor message | Easy asset ends `NEEDS_REVIEW` |
| S4 | Cosmetic | Report formatting |

S1 is the class the whole plan is organised to prevent: a false `READY` is worse than a failure.

## 7. Scenario to requirement coverage

| Scenario | Requirements |
|---|---|
| E2E-01, 02 | FR-01, 02, 10, 13-15, 20-25, 30, 40, 42, 44, 45 |
| E2E-03 | FR-10, 11 |
| E2E-04, 05 | FR-31-34, QM-8 |
| E2E-06, 07 | FR-24, 31-33 for rotor and tracked |
| E2E-08 | FR-04, 05, 14 |
| E2E-09, 13 | FR-01, 03, 44, 45, section 9 of the spec |
| E2E-10 | FR-41, NFR-1 |
| E2E-11 | FR-42, 43, NFR-3, NFR-7 |
| E2E-12 | FR-16, 24 |
| E2E-14 | FR-47, QM-9 |
| E2E-15, 16 | FR-35, verification principle 2 |
| E2E-17, 18 | QM-4, 5, 8 on real data |
| E2E-19 | FR-46 |
