# 06 - Definition of Done

**Version:** 0.1 | **Date:** December 2026

Four levels. Each level includes the ones above it. "Done" means every box is ticked or an
exception is written in the PR / release notes with a linked issue. An item that is skipped
silently makes the work not done.

---

## 1. Task

A task from [03-task-plan.md](./03-task-plan.md) is done when:

- [ ] Its acceptance criterion in the task table is met and demonstrated by an automated test (or, for study/spike tasks, by a committed written result with the commands used).
- [ ] New logic has unit tests; geometry logic is tested without `bpy` where possible.
- [ ] Behaviour visible to the pipeline is covered by a fixture-based stage or E2E test.
- [ ] Each new validator/gate check has a mutation test showing it can fail.
- [ ] CI is green: L0-L4 on fixtures. No test skipped, quarantined or loosened to get there.
- [ ] No fixture QM regressed; benchmark QM changes, if measured, are stated in the PR.
- [ ] Manifest or report schema changes are versioned, with the schema, examples and spec section 8 updated in the same PR.
- [ ] Failure paths produce a report and a non-zero exit, not a traceback on stdout alone.
- [ ] No secrets, no benchmark binaries, no files over 1 MB added to git.
- [ ] Docs touched by the change are updated (spec, task plan status, user docs).
- [ ] Reviewed and merged to `main`.

## 2. Pipeline stage (S0-S9, U1, U2)

A stage is done for a family when:

- [ ] Implements the `Stage` interface; reads and writes only the manifest and scene.
- [ ] Its gate (spec 8.4) is implemented, runs after the stage, and every check has a mutation test.
- [ ] 100% of that family's fixtures pass the stage's metrics, on all variants the stage is responsible for.
- [ ] Runs with `--no-vlm`; any VLM use has a cassette, a schema, a fallback and counts against the cap.
- [ ] Deterministic: two runs give identical manifest output.
- [ ] Resumable: `--from-stage` this stage reproduces the same result as a full run.
- [ ] Records `decided_by`, `tier`, `confidence`, attempts and timing in the manifest.
- [ ] Failure modes observed on real assets are listed in the stage's docstring or docs, each with a regression test or a tracked issue.

## 3. Phase / milestone

| Phase | Done when |
|---|---|
| P0 Foundations | No-op pipeline runs on a fixture in CI and writes a valid report; fixture generators produce car ground truth |
| P1 Car slice, Blender | E2E-01, E2E-02 pass in CI; T-102 study written up |
| P2 Fused segmentation | E2E-03 passes; QM-4 on the study set measured and recorded, with the tier decision |
| P3 Car slice, Unreal | E2E-04, E2E-05, E2E-15, E2E-16 pass on the self-hosted runner; export settings frozen by test |
| P4 Drone and tank | E2E-06, E2E-07, E2E-12, E2E-19 pass; add-on installs and runs |
| P5 Release | Section 4 below |

Additionally, for every phase:

- [ ] All its tasks meet section 1.
- [ ] A short demo (clip or screenshots + reports) is attached to the milestone issue.
- [ ] Open questions that the phase depended on (Q1-Q5) are answered in `01-research.md`.
- [ ] `MILESTONES.md` status column updated.

## 4. MVP release (v0.1.0)

**Function**

- [ ] All **M** requirements in the spec are implemented and traced to a passing test in the traceability table.
- [ ] All Tier A E2E scenarios pass on Linux, Windows and macOS.
- [ ] All Tier B E2E scenarios pass on the pinned Unreal version, twice consecutively from a clean project.
- [ ] E2E-18 walk-through completed for car, drone and tank with zero manual mesh, hierarchy, pivot or scale edits.

**Quality (measured on the 30-asset benchmark, including the held-out 10)**

- [ ] QM-4 segmentation: >= 70% cars, >= 70% drones, >= 60% tanks.
- [ ] QM-5 pivots: >= 70% of matched moving parts.
- [ ] QM-8 no-touch Unreal import: >= 10 assets, >= 1 per family.
- [ ] QM-1, QM-2, QM-6, QM-7 at spec targets.
- [ ] QM-9: 100% on fixtures.
- [ ] Zero known S1 defects (false `READY`). Zero open S2 defects.
- [ ] Results table with confidence intervals committed under `benchmark/results/0.1.0.md`.

If a quality target is missed, the release may still ship as an alpha **only** if the measured
numbers are published as they are, next to the targets, in the README and release notes.

**Non-functional**

- [ ] NFR-1..NFR-8 verified per the traceability table.
- [ ] Dependency and model licences are MIT-compatible; licence table committed.
- [ ] Every benchmark asset has generator, prompt and licence recorded; only redistributable assets are published.

**Deliverables**

- [ ] Tagged release with: Python package, Blender add-on zip, Unreal scripts and demo project, 3 example processed assets with their reports.
- [ ] User docs: install, quickstart, CLI reference, report reference, troubleshooting, contributing.
- [ ] Root `README.md` and `ARCHITECTURE.md` updated to match what was built (rig type, stage list, validation gates).
- [ ] Changelog and known-limitations list.
- [ ] Quickstart verified on a clean machine by someone other than the author.

## 5. What "done" explicitly does not mean

- "Works on the demo asset." Demo assets are in the benchmark and count once.
- "Passes with the live VLM." It must pass with replay, and complete without any VLM.
- "The import script ran without errors." The imported asset must be measured.
- "Tests are green" after a tolerance was widened or a test was skipped to make them so.
