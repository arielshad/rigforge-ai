# 04 - Verification Plan

**Version:** 0.1 | **Date:** December 2026 | **Verifies:** [02-spec.md](./02-spec.md)

How we know each requirement is met, where each check runs, and what blocks a merge or a release.

---

## 1. Principles

1. **Ground truth by construction.** Procedural fixtures know their own part labels, pivots, axes,
   heading and size, so correctness is asserted exactly, not eyeballed.
2. **Assert outcomes, not settings.** Never trust that an export or import option took effect:
   measure the resulting object (bounds, bone transforms, body count).
3. **Everything that can run without Unreal runs on every PR.** Unreal is a slower, separate gate.
4. **No live model calls in CI.** VLM responses are replayed; live calls are a manual, budgeted job.
5. **Every bug becomes a test** before it is fixed (fixture variant or regression asset).
6. **A check that cannot fail is not a check.** Each validator is exercised against a deliberately
   broken input (section 6).

## 2. Test levels

| Level | What | Tooling | Runs | Budget |
|---|---|---|---|---|
| L0 Static | Lint, format, type check, schema validity of committed JSON | ruff, mypy, jsonschema | every PR | < 1 min |
| L1 Unit | Pure geometry and rules: fitting, symmetry, clustering, naming, metrics, score, runner logic | pytest, NumPy only (no `bpy`) | every PR | < 1 min |
| L2 Stage | One stage on a fixture inside `bpy`, asserting its output and its gate | pytest + `bpy` | every PR | < 5 min |
| L3 Blender E2E | Full S0-S9 on fixtures, round-trip re-import, report content | pytest + `bpy`, `ReplayModel`/`NullModel` | every PR | < 5 min |
| L4 Evaluation | `rigforge eval` on fixtures (PR) and benchmark (nightly/on demand) | pytest + eval harness | PR / nightly | 10-60 min |
| L5 Unreal | U1 + U2 + functional tests in the pinned editor | `UnrealEditor-Cmd`, Unreal automation | nightly + before release, self-hosted | < 30 min |
| L6 Manual | Visual review, add-on UX, demo walk-through, live-VLM smoke | checklist in section 9 | before release | 1-2 h |

## 3. Environments

| Env | Definition |
|---|---|
| CI-hosted | GitHub-hosted Linux runner, Python pinned, `bpy` pinned, no GPU, no network beyond package install. Windows and macOS nightly for L1-L3. |
| CI-unreal | Self-hosted machine with the pinned Unreal version and a GPU. Runs L5 only, on `main` nightly and on a manual trigger for release candidates. |
| Local | Same commands as CI: `pytest -m "not unreal"`, `pytest -m unreal`. |

Pinned versions (Python, `bpy`, Unreal, VLM model id used for recordings) live in one file and are
printed at the top of every report.

## 4. Test data

| Set | Content | Ground truth | Stored |
|---|---|---|---|
| Fixtures | Generated: car (4- and 6-wheel), quadcopter, hexacopter, tank; variants `clean`, `joined`, `fused`, `noisy`; seeds 0-4 | Exact, emitted by the generator | Code only; generated at test time |
| Negative fixtures | Empty file, non-mesh file, single sphere, chair, 2M-triangle mesh, NaN vertices, non-manifold soup | Expected status and error | Code + tiny files |
| Regression assets | Small real or reduced meshes that once failed | Annotated | Git (each < 1 MB) |
| Study set | 12-15 generated assets from T-102 | Partial | Outside git, fetch script |
| Benchmark | 30 generated assets, 10 per family, mix of easy and fused | Annotated face labels, pivots, axes, heading, length | Outside git; metadata and annotations in git |
| VLM cassettes | Recorded responses keyed by hash(images, prompt, model id) | - | Git |

Benchmark rules: assets are frozen once annotated; they are **never** used to tune thresholds by
hand without also running the fixtures; 10 of the 30 are held out and only evaluated at release
candidates, to keep the reported numbers honest.

## 5. Requirement traceability

| Requirement | Verified by | Level |
|---|---|---|
| FR-01, FR-02 | Format matrix test; input hash unchanged after run; negative fixtures | L2, L3 |
| FR-03 | Classifier tests on fixtures + chair/sphere negatives; `--family` override test | L2, L4 (QM-1) |
| FR-04, FR-05 | `noisy` fixtures: recovered frame vs ground truth | L2, L4 (QM-2, QM-7) |
| FR-10, FR-11 | `joined` vs `fused` fixtures; closedness and area-conservation asserts; tier recorded | L2, L4 (QM-4) |
| FR-12 | Fake-segmenter plugin test | L1 |
| FR-13, FR-14, FR-16 | Naming regex, uniqueness, quadrant tests with misleading input names; unknown-part merge test | L1, L2 (QM-6) |
| FR-15 | Pivot/axis error vs ground truth | L2, L4 (QM-5) |
| FR-20, FR-21 | G6 asserts; "rotate bone moves only its part" test | L2 |
| FR-22, FR-23 | Convexity test; wheel radius comparison; manifest fields present | L2 |
| FR-24, FR-25 | Clip presence, loop continuity, rest-pose export comparison | L2, L3 |
| FR-30 | Round-trip re-import for FBX and GLB | L3 |
| FR-31 | U2 measured bounds, root scale, forward/up axes | L5 |
| FR-32, FR-35 | U2 asset inventory; import twice and compare inventory | L5 |
| FR-33, FR-34 | Blueprint variable reflection; functional drive/hover/aim tests on the generated map | L5 |
| FR-40, FR-41 | CLI tests incl. resume from each stage producing identical final manifest | L3 |
| FR-42 | Whole L3 suite runs with `NullModel` and network disabled | L3 |
| FR-43 | Cap test, invalid-response test, replay-miss test | L1 |
| FR-44, FR-45 | Report schema validation on passing and failing runs; status-rule property test | L1, L3 |
| FR-46 | Add-on registers/unregisters headless; manual UI checklist | L2, L6 |
| FR-47 | Eval on fixtures equals hand-computed metrics for a constructed prediction | L1, L4 |
| NFR-1 | Run twice, compare manifests with timings stripped | L3 |
| NFR-2 | Timed run on a 200k-triangle fixture, nightly | L4 |
| NFR-3 | Call counter asserted in report | L3 |
| NFR-4 | OS matrix nightly | L1-L3 |
| NFR-5 | Socket-blocking pytest plugin enabled for L1-L3 | L1-L3 |
| NFR-6 | Licence check of dependencies in CI; `assets.yaml` completeness test | L0 |
| NFR-7 | Test that scans outputs and logs for the dummy key value | L3 |
| NFR-8 | Log line schema test | L3 |

## 6. Verifying the verifiers

Each gate and each Unreal validator has a mutation test: take a passing asset, break one thing,
assert that exactly the intended check fails.

| Mutation | Must be caught by |
|---|---|
| Delete one wheel part | G3 / G4 |
| Rename a part to `Mesh_001` | G4 |
| Move a wheel pivot by 20% of its diameter | G5 |
| Tilt a wheel axis 15 degrees | G5 |
| Blend a vertex across two bones | G6 |
| Reparent a wheel bone under another wheel | G6 |
| Make a `UCX_` hull concave | G7 |
| Drop the last key of a loop clip | G8 |
| Export at 0.01 scale | G9 (Blender) and U2 scale check |
| Rotate export 90 degrees about Z | U2 forward-axis check |
| Remove the wheel physics bodies | U2 physics check, drive test |

The metric code (QM-3..QM-5) is verified against small hand-computed cases, including the edge
cases: over-segmentation, under-segmentation, swapped left/right, mirrored axis sign (an axis
and its negation are the same for `continuous` joints, different for limited ones).

## 7. Evaluation protocol

1. `rigforge eval benchmark/ --no-vlm` -> heuristic baseline.
2. `rigforge eval benchmark/ --vlm replay` -> with recorded VLM decisions.
3. Output: per-family table of QM-1..QM-7, per-role part-match rates, list of failed assets with
   the first failing gate, and 90% Wilson intervals (n = 10 per family is small; report the
   interval next to every percentage).
4. A change that lowers any QM on fixtures is blocked. A change that lowers a benchmark QM by more
   than one asset needs an explicit note in the PR.
5. Results of each release candidate are committed under `benchmark/results/<version>.md`.

## 8. CI gates

| Event | Must pass |
|---|---|
| Pull request | L0, L1, L2, L3, L4 on fixtures |
| Merge to `main` (nightly) | Above on three OSes + L4 on benchmark (replay) + L5 |
| Release candidate | All of the above + held-out benchmark + L6 checklist + live-VLM smoke |

Flaky-test policy: a test that fails intermittently is fixed or deleted within one week; it is
never retried into green. Quarantining, skipping or loosening a tolerance requires a linked issue
and reviewer sign-off.

## 9. Manual verification checklist (L6)

- [ ] One asset per family opened in Blender: parts selectable, names sensible, pivots visibly centred, each clip plays.
- [ ] Same assets opened in the Unreal demo map: drive the car, hover the drone, aim the turret, using only Blueprint parameters.
- [ ] Add-on: install from zip, run on a fresh file, read the report, uninstall.
- [ ] Live VLM smoke on 3 assets; spend recorded and under cap; cassettes re-recorded if prompts changed.
- [ ] Reports for one `READY`, one `NEEDS_REVIEW`, one `FAILED` run read by someone who did not write the code: can they tell what to do next?
- [ ] Quickstart followed on a clean machine.

## 10. Known verification gaps

| Gap | Why | Compensation |
|---|---|---|
| Visual quality of caps and seams is not asserted | No cheap metric | Manual check; area/closedness asserts catch gross errors |
| Unreal not exercised per PR | Infrastructure | Blender-side G9 mirrors every Unreal invariant that can be checked without Unreal |
| Benchmark annotations are single-annotator | Team size | Second-pass review; fixtures carry the exactness burden |
| Live VLM behaviour drifts between model versions | External | Model id pinned in cassettes; smoke test at each release |
