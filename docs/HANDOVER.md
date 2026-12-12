# Engineering Handover

**Date:** 12 December 2026
**Covers:** the planning session that produced `docs/`. For grant strategy and framing, see the
root [HANDOFF.md](../HANDOFF.md) (May 2026), which this document does not replace.

---

## 1. State of the project

| Area | State |
|---|---|
| Grant material (root `*.md`) | Complete as of May 2026; not touched in this session |
| Engineering plan (`docs/`) | Complete, version 0.1 |
| Code | **None.** No package, no tests, no CI, no Unreal project |
| Research spike | One script, runs, Blender side only |
| Grant outcome | **Unknown.** The notice window (7-11 Dec 2026) has passed; nothing is recorded in the repo |

## 2. What was done in this session

1. Read all root documents.
2. Researched part segmentation, Unreal vehicle requirements and Unreal import automation (sources in [01-research.md](./01-research.md)).
3. Ran a headless Blender spike on a synthetic car: segment, name, pivot, rig, animate, export FBX and GLB, re-import.
4. Wrote the spec, task plan, verification plan, end-to-end test plan and definition of done.

## 3. What is verified and what is not

**Verified by running it** (`research/spike_blender_roundtrip.py`, `bpy` 5.3.1, Python 3.13, Linux):

- `bpy` installs from PyPI and runs with no display, so Blender-side tests can run in hosted CI.
- Loose-part separation finds 5 parts on a joined car and 1 on a boolean-fused car.
- Bounding-box heuristics name body and four wheels correctly on that synthetic car.
- Bone pivots, mesh names and armature scale survive FBX and GLB round-trips inside Blender.
- FBX round-trip mangles the action name; GLB re-import adds a helper `Icosphere` object.

**Not verified** (taken from documentation and forum reports, or assumed):

- Everything on the Unreal side: import path, export axis and scale settings, headless execution, Physics Asset creation, Chaos vehicle behaviour, the tank approach.
- Behaviour on real AI-generated meshes. The spike used procedural geometry only.
- Cutting and capping fused parts. Not attempted.
- Licences and availability of the learned segmenters named in the research.
- The quality targets (70% / 70% / 60%) being reachable.

## 4. Decisions made, and why

These depart from `ARCHITECTURE.md`. Full table: [01-research.md section 4](./01-research.md#4-required-changes-to-the-original-architecture).

| Decision | Reason |
|---|---|
| Armature with one bone per part and rigid skinning, not empties | Unreal vehicles need a Skeletal Mesh and Physics Asset |
| Three segmentation tiers behind one interface | Loose-part separation fails on fused meshes |
| A gate after every stage, not one validation agent at the end | Catch failures where they happen, and without Unreal |
| Stages exchange a versioned `asset.json` manifest plus a `.blend` checkpoint | Resumable and testable |
| New orientation-and-scale stage | Left/right and front/rear naming depends on heading |
| Custom linear runner, not a graph framework | The pipeline is linear |
| Build one car end-to-end first, then widen | Reaches the Unreal unknowns early |
| "Correct" defined numerically against ground truth | The grant's success criteria were not measurable |
| A false `READY` is the worst defect class | A wrong asset reported as good is worse than a refusal |

The root `README.md`, `ARCHITECTURE.md` and `MILESTONES.md` still describe the original design.
Updating them is task T-506; until then `docs/` is the engineering source of truth.

## 5. Open questions for the project owner

Unanswered at handover. The plan proceeds on the default in the right-hand column.

| # | Question | Default | Blocks |
|---|---|---|---|
| Q1 | Was the MegaGrant awarded? | No: no paid compute required | Scale of T-204, T-501 |
| Q2 | Which Unreal version? | Latest 5.x at T-301, then pinned | T-301 onward |
| Q3 | Is a machine with Unreal and a GPU available for tests? | One workstation, on demand | T-308 |
| Q4 | May benchmark assets from commercial generators be redistributed? | No | Publishing in T-501 |
| Q5 | Is a non-commercial segmenter acceptable as an opt-in plugin? | Yes, never bundled | T-204 |

## 6. What to do next

In order. Task details and acceptance criteria are in [03-task-plan.md](./03-task-plan.md).

1. Answer Q1-Q3, or accept the defaults.
2. **T-001, T-002:** package skeleton and CI.
3. **T-003, T-006:** manifest schema and the procedural car fixture generator with ground truth.
4. **T-301, in parallel from week 1:** the Unreal spike. It needs only an FBX, which the research
   spike already produces. It is the largest unknown and decides the export settings.
5. **T-004, T-005, T-007, T-008, T-101:** runner, report, VLM interface, CLI, ingest.
6. **T-102:** collect 12-15 real generated assets and measure them. This decides how much effort
   goes into the geometric tier versus the learned tier.

Phase P0 is finished when a no-op pipeline runs on a fixture in CI and writes a valid report.

## 7. Risks to watch

| Risk | First signal |
|---|---|
| Unreal headless automation is unstable on the chosen version | T-301 cannot produce a repeatable import |
| Geometric wheel detection fails on most real assets | T-102 shows wheels are rarely clean cylinders |
| Front/rear detection is unreliable | QM-2 below target on `noisy` fixtures or the study set |
| Three families attempted at once | Drone or tank work starting before E2E-05 passes |

## 8. How to reproduce the spike

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install bpy==5.3.1 numpy
cd docs/research && python spike_blender_roundtrip.py
```

It prints a `RESULT` JSON block and writes `car.fbx` and `car.glb` in the current directory
(not tracked). The FBX is a suitable first input for T-301.

## 9. Where things are

| Need | Location |
|---|---|
| Why the design changed | [01-research.md](./01-research.md) |
| What to build | [02-spec.md](./02-spec.md) |
| Task list | [03-task-plan.md](./03-task-plan.md) |
| How it is tested | [04-verification-plan.md](./04-verification-plan.md), [05-e2e-test-plan.md](./05-e2e-test-plan.md) |
| When it is finished | [06-definition-of-done.md](./06-definition-of-done.md) |
| Grant text, budget, demo script | repository root |

---

## 10. Update, 12 December 2026: Tier A implemented

A second session implemented the Blender side of the pipeline and the Tier A end-to-end suite.
Details: [05-e2e-test-plan.md section 8](./05-e2e-test-plan.md#8-implementation-status) and the
status table in [03-task-plan.md](./03-task-plan.md).

* `rigforge` package: runner (checkpoints, resume, retries, fault capture, JSON-lines log), stages
  S0-S9 with gates G0-G9, Tier 0 and Tier 1 segmentation, report and manifest schemas, VLM interface
  (null and replay), CLI `run` / `eval`.
* 71 tests: 27 unit, 11 gate mutations, 33 Tier A end-to-end. About 2 minutes on 4 CPU cores.
* Decisions taken while building, recorded in the spec: left = +X in the canonical frame (the
  research spike labelled -X as left, which is wrong for an asset facing -Y); `INCOMPLETE` status
  for `--to-stage` runs; exit code 64 for usage errors (argparse's default 2 collides with
  `NEEDS_REVIEW`); a G5 axis check; hulls built with Qhull (SciPy) because bmesh's hull left
  concavities of about 4e-4 of the length.
* Still open: everything in Unreal (start with T-301), real generated assets (T-102), the add-on,
  a live VLM adapter, Tier 2 segmentation.
