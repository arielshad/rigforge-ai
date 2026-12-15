# 03 - Task Plan

**Version:** 0.1 | **Date:** December 2026 | **Implements:** [02-spec.md](./02-spec.md)

Sizes: **S** <= 1 day, **M** 2-4 days, **L** 1-2 weeks (one engineer). Every task is finished only
when it meets the task-level [Definition of Done](./06-definition-of-done.md#1-task).

## Status (15 December 2026)

Implemented on branch `claude/serene-ride-4883au`, for the procedural fixtures only. Real-asset work
(T-102 onward) and everything in Unreal have not started.

| Task | State |
|---|---|
| T-001, T-003, T-004, T-005, T-006, T-007, T-008 | Done. T-007 has no live provider adapter (replay and null only) |
| T-002 | Done: green on Linux, Windows and macOS |
| T-101, T-103-T-111 | Done for fixtures; S1 is heuristic-only (no VLM classification) |
| T-201-T-203 | Done for fixtures: Tier 1 detectors for wheels, rotors, tracks/turret/barrel; cut and cap |
| T-204, T-205 | Not started |
| T-401, T-402 (Blender side only) | Rotor and tracked families pass E2E-06a and E2E-07a |
| T-403 | Doors only (joined); no landing gear or hatch |
| T-502 | Partial: `rigforge eval` computes QM-1..QM-7; no per-role tables or intervals |
| T-504 | E2E-08..E2E-11 and E2E-13 pass |
| T-404 | Done: `blender_addon/` (zip via `tools/build_addon.py`), runs the CLI in a subprocess; E2E-19 passes |
| T-102, T-301-T-308, T-501, T-503, T-505-T-507 | Not started |

## Ordering principle

Build a **thin vertical slice** first (one easy car, all stages, into Unreal), then harden on
fused assets, then widen to drones and tanks. Each phase ends with something demonstrable.

```
P0 Foundations ──> P1 Car slice (Blender) ──> P3 Car slice (Unreal) ──> P4 Drone + Tank ──> P5 Benchmark + release
        └────────> P2 Fused-mesh segmentation ──────────────────────────────┘
        └────────> T-301 Unreal spike (start in P0, it is the biggest unknown)
```

Mapping to `MILESTONES.md`: P0+P1 = M1, P2 = M2, P1/P4 rig and clips = M3, P3+P4 Unreal = M4, P5 = M5.

---

## P0 - Foundations

| ID | Task | Acceptance | Size | Needs |
|---|---|---|---|---|
| T-001 | Package skeleton: `pyproject.toml`, pinned `bpy`, `rigforge` package, `ruff`, `pytest`, pre-commit | `pip install -e .[dev]` and `pytest` succeed on a clean machine | S | - |
| T-002 | CI: lint + unit + stage tests on Linux for every PR; Windows and macOS nightly | Green run on `main`; cached `bpy` wheel; total PR time under 10 min | S | T-001 |
| T-003 | Manifest JSON Schema v0.1 + load/save/validate helpers | Round-trip test; invalid manifests rejected with path to the offending field | S | T-001 |
| T-004 | Runner: stage registry, checkpoints, `--from-stage/--to-stage`, retry policy, structured log | Runs a pipeline of two dummy stages; resume test; retry test; exception -> `FAILED` report | M | T-003 |
| T-005 | Report writer: `report.json` + `report.md`, score, status rules | Schema-validated; snapshot test of the Markdown; `READY` impossible with a `FAIL` | S | T-003 |
| T-006 | Fixture generators: procedural car, quadcopter, tank, each in `clean`, `joined`, `fused`, `noisy` (random pose, unit scale, remeshed) variants, emitting ground-truth labels, pivots, axes | Deterministic by seed; ground truth validates against the annotation schema | M | T-001 |
| T-007 | VLM interface with `NullModel`, `ReplayModel`, record mode, budget cap | Unit tests for cap, schema-invalid response, replay miss | S | T-001 |
| T-008 | CLI `rigforge run` / `rigforge eval` scaffolding | `--help` works; exit codes: 0 `READY`, 2 `NEEDS_REVIEW`, 1 `FAILED` (64 for usage errors) | S | T-004 |

**Phase exit:** a no-op pipeline runs on a fixture in CI and produces a valid report.

## P1 - Car vertical slice, Blender side (easy assets)

| ID | Task | Acceptance | Size | Needs |
|---|---|---|---|---|
| T-101 | S0 Ingest (GLB, FBX, OBJ) + G0 | All three formats of the `clean` car load to one mesh; corrupt file -> exit 1 with message | S | T-004 |
| T-102 | **Mesh population study:** collect 12-15 generated assets (>= 4 per family, >= 2 generators), measure island counts, fusion, scale, orientation, tri counts | Findings appended to `01-research.md` section 3.5 with a table; decision recorded on Tier 1 vs Tier 2 emphasis | M | T-101 |
| T-103 | S1 Analyse: geometry features + heuristic classifier + VLM prompt, renders | QM-1 = 100% on fixtures with `--no-vlm` | M | T-007, T-101 |
| T-104 | S2 Orient and scale: ground plane, symmetry plane, heading, size prior + G2 | QM-2 and QM-7 = 100% on `noisy` fixtures (heading from heuristics on fixtures that have an asymmetric cue) | M | T-103 |
| T-105 | S3 Tier 0 (loose parts, tiny-island merging) + G3 | QM-4 = 100% on `joined` car fixtures; `fused` fixtures fail G3 cleanly | S | T-104 |
| T-106 | S4 Name: role rules for `wheeled`, quadrant suffixes, hierarchy + G4 | QM-6 = 100% on car fixtures incl. a 6-wheel truck | S | T-105 |
| T-107 | S5 Pivot: cylinder/circle fit for wheels, joint records + G5 | QM-5 = 100% on car fixtures; mirrored-pair check works | M | T-106 |
| T-108 | S6 Rig: armature, rigid skinning + G6 | G6 passes; moving a bone in a test moves exactly its part | S | T-107 |
| T-109 | S8 Animate: `Wheel_Spin`, `Steer_Left/Right` + G8 | Loop continuity test; steering only on front wheels | S | T-108 |
| T-110 | S9 Export FBX + GLB + G9 round-trip | Re-import equals manifest; action-name normalisation covered | M | T-109 |
| T-111 | S7 Physics: `UCX_` hulls, wheel sphere, mass + G7 | Hull convexity test; radius within 5% | M | T-108 |

**Phase exit:** E2E-01 and E2E-02 pass in CI.

## P2 - Fused-mesh segmentation

| ID | Task | Acceptance | Size | Needs |
|---|---|---|---|---|
| T-201 | Tier 1 wheel detection: ground-contact clusters, circle/cylinder RANSAC in the side view, symmetry pairing | Detects all wheels on `fused` car fixtures; false positives = 0 on fixtures | L | T-104 |
| T-202 | Cut and cap: split along the fitted primitive boundary, cap both sides, transfer UVs/materials to caps | G3 "closed" check passes; no faces lost (area conservation within 1%) | L | T-201 |
| T-203 | Tier selection and retry wiring in S3; per-part tier in manifest | Tier 0 pass -> Tier 1 not run; Tier 0 fail -> Tier 1; recorded | S | T-202 |
| T-204 | Tier 2 plugin interface + licence review of candidate segmenters + one reference adapter (opt-in) | Interface test with a fake segmenter; written licence table; adapter runs on 3 study assets | L | T-203, Q5 |
| T-205 | VLM arbitration for ambiguous parts (render with part highlighted, ask role) with cassettes | Replay tests; fallback path when cap reached | M | T-203 |

**Phase exit:** E2E-03 passes; QM-4 measured on the study set and recorded.

## P3 - Car vertical slice, Unreal side

| ID | Task | Acceptance | Size | Needs |
|---|---|---|---|---|
| T-301 | **Unreal spike:** pin engine version; import the P1 car FBX via Python headless; determine FBX vs Interchange path and the export settings that satisfy FR-31; document the command line that works | `docs/research/unreal-spike.md` with exact settings, commands, and measured bounds/scale/axes; decision on Q2 | M | spike FBX (can use the research spike output), Q3 |
| T-302 | Freeze export settings from T-301 in S9 + regression test on bone/root transforms | Test fails if any setting changes | S | T-301, T-110 |
| T-303 | U1 import script: Skeletal Mesh, Skeleton, sequences renamed, idempotent re-import | Run twice -> same asset count; names per spec | M | T-301 |
| T-304 | U1 Physics Asset built explicitly from manifest (root body + wheel spheres) | Body count = 1 + wheels; shapes per manifest | M | T-303 |
| T-305 | `BP_Vehicle_Base` template + Wheel BPs + AnimBP + torque curve; per-asset child Blueprint generated from manifest | Blueprint compiles headless; exposes FR-33 parameters | L | T-304 |
| T-306 | U2 validation script -> `ue_report.json` (bounds, scale, axes, bones, sequences, physics bodies) | Catches each of 6 deliberately broken FBX variants | M | T-303 |
| T-307 | Functional drive test + test map generation | Car moves forward > 5 m in 5 s of full throttle, wheels rotate, does not fall through floor | M | T-305 |
| T-308 | Self-hosted runner job `unreal-e2e`, manual and nightly trigger | Job green on `main`; artifacts: both reports + screenshot | M | T-306, Q3 |

**Phase exit:** E2E-04 and E2E-05 pass. First demo-video-capable asset exists.

## P4 - Drone and tank

| ID | Task | Acceptance | Size | Needs |
|---|---|---|---|---|
| T-401 | `rotor` family: rotor disc detection (Tier 1), naming, pivots, rig, clips, hover pawn template | All QMs = 100% on drone fixtures; E2E-06 | L | P2, P3 |
| T-402 | `tracked` family: turret/barrel detection (stacked rotational symmetry, long thin protrusion), parent chain, joint limits, clips, track UV-scroll material, tank Blueprint template | All QMs = 100% on tank fixtures; E2E-07; tank-in-Chaos approach documented | L | P2, P3 |
| T-403 | Optional parts: doors (hinge edge), landing gear, hatch | Present-when-detected logic; fixtures with and without | M | T-401, T-402 |
| T-404 | Blender add-on panel | Installs from zip in the pinned Blender; runs pipeline on the open scene; shows report | M | P1 |

**Phase exit:** E2E-06, E2E-07, E2E-12, E2E-19 pass.

## P5 - Benchmark, hardening, release

| ID | Task | Acceptance | Size | Needs |
|---|---|---|---|---|
| T-501 | Benchmark: 30 assets (10 per family), metadata, annotation tool (Blender script for face labels, pivots, heading) and annotations | `benchmark/assets.yaml` complete; each annotation reviewed once by a second pass | L | T-102, Q4 |
| T-502 | `rigforge eval` full implementation + HTML/Markdown summary with per-role breakdown and confidence intervals | Runs on fixtures in CI; on benchmark on demand | M | T-501 |
| T-503 | Iterate on failures until QM targets met; every fixed failure gets a fixture or regression asset | QM table in the release notes meets section 6 targets, or the gap is stated | L | T-502 |
| T-504 | Failure-injection and robustness suite (E2E-08, E2E-09, E2E-10, E2E-11, E2E-13) | All pass | M | P1 |
| T-505 | Performance pass against NFR-2 | Timing test in nightly CI | S | P4 |
| T-506 | User docs: install, quickstart, troubleshooting, contributing; update root README and ARCHITECTURE to match | A new user completes the quickstart from a clean machine | M | P4 |
| T-507 | Release v0.1.0: add-on zip, Unreal scripts + demo project, example assets, changelog | Release checklist in the DoD satisfied | S | all |

---

## Critical path and first two weeks

Critical path: T-001 -> T-004 -> T-006 -> T-101..T-110 -> T-301 -> T-303..T-307 -> T-503.
T-301 has no code dependency beyond an FBX file and should start in week 1 in parallel.

| Week | Work |
|---|---|
| 1 | T-001, T-002, T-003, T-006 (car only), start T-301 with the research-spike FBX |
| 2 | T-004, T-005, T-007, T-008, T-101, start T-102 |

## Decisions that block tasks

| Decision | Blocks | Owner |
|---|---|---|
| Q2 Unreal version | T-301 onward | project owner |
| Q3 Runner machine | T-308 (T-301 can run on a workstation) | project owner |
| Q4 Benchmark redistribution | T-501 publishing | project owner |
| Q5 Non-commercial plugin policy | T-204 | project owner |
