# 02 - MVP Specification

**Version:** 0.1 | **Date:** December 2026 | **Depends on:** [01-research.md](./01-research.md)

---

## 1. Goal

Given one AI-generated 3D model of a car, drone or tank, produce without manual editing:

1. a segmented, named, pivot-corrected, rigged and animated asset (FBX + glTF),
2. an imported Unreal asset with a controllable Blueprint,
3. a readiness report stating what passed, what failed and why.

## 2. Scope

**In (MVP):** families `wheeled`, `rotor`, `tracked`; inputs GLB, FBX, OBJ; a CLI; a Blender add-on
panel wrapping the same pipeline; Unreal import scripts and a demo project; a benchmark of 30
annotated assets with an evaluation harness.

**Out (MVP):** USD input; characters or any deforming (non-rigid) parts; LOD generation beyond
LOD0; retexturing or UV repair; bone-driven tracks; helicopter blade pitch; aircraft control
surfaces; multi-asset batch UI; hosted service.

## 3. Definitions

| Term | Meaning |
|---|---|
| Part | A set of faces that moves as one rigid body |
| Role | Semantic type of a part: `body`, `wheel`, `rotor`, `turret`, `barrel`, `track`, `door`, `landing_gear`, `hatch`, `other` |
| Joint | How a part moves relative to its parent: `fixed`, `revolute` (limited), `continuous`, `prismatic` |
| Canonical frame | Blender scene in metres, +Z up, asset forward = -Y, standing on Z = 0, bounding box centred on X = 0 and Y = 0. The asset's own left is +X (Blender's `.L` convention for an asset facing -Y) |
| Manifest | `asset.json`, the single record of everything the pipeline knows about the asset |
| Fixture | A procedurally generated test asset with exact ground truth |
| Benchmark | The 30 real generated assets with human-annotated ground truth |

## 4. Pipeline

Ten Blender-side stages (S0-S9) and two Unreal-side stages (U1, U2). Each reads the manifest and a `.blend` checkpoint and writes new ones. Stage numbers
are stable identifiers; the names map to the nine agents of `ARCHITECTURE.md` plus S2.

| Stage | Name | Produces | Deterministic core | VLM use |
|---|---|---|---|---|
| S0 | Ingest | Single cleaned mesh, mesh statistics | Import, merge by distance, remove degenerate faces | none |
| S1 | Analyse | `family`, confidence | Geometry statistics, aspect ratios | Classify from 4 renders |
| S2 | Orient and scale | Canonical frame, real-world size | Ground plane, symmetry plane, family size prior | Front/rear disambiguation |
| S3 | Segment | Part face-sets, cut and capped | Tier 0 loose parts; Tier 1 primitive fit + cut + cap; Tier 2 plugin | Ambiguity arbitration |
| S4 | Name | Roles, names, hierarchy | Role from geometry + position; name from role + quadrant | Role for unclassified parts |
| S5 | Pivot | Origin + axis + joint per moving part | Fitted primitive axis/centre; hinge edge | none |
| S6 | Rig | Armature, rigid skinning | Template skeleton per family | none |
| S7 | Physics | Collision meshes, mass, joint limits, wheel radius | Primitive/convex fit, density priors | none |
| S8 | Animate | Base clips | Parametric keyframes from joint data | none |
| S9 | Export | FBX, GLB, final manifest, Blender-side report | Frozen export settings | none |
| U1 | Unreal import | Skeletal Mesh, Physics Asset, sequences, Blueprint, test map | Unreal Python | none |
| U2 | Unreal validate | Unreal-side report | Unreal Python + functional test | none |

A **gate** runs after every stage (section 8). A failing gate triggers the stage's retry policy
(section 9) and otherwise stops the run with a report.

## 5. Functional requirements

Priority: **M** must (MVP), **S** should, **C** could.

### Ingest, analyse, orient

| ID | Requirement | Pri |
|---|---|---|
| FR-01 | Load GLB, FBX and OBJ; reject unsupported or unreadable files with a clear error and non-zero exit. | M |
| FR-02 | Never modify the input file. All outputs go under `--out`. | M |
| FR-03 | Classify family as `wheeled`, `rotor`, `tracked` or `unknown` with a confidence in [0,1]. `unknown` or confidence below threshold stops the run with status `NEEDS_REVIEW` unless `--family` is given. | M |
| FR-04 | Transform the asset to the canonical frame. Record the applied transform in the manifest. | M |
| FR-05 | Scale to real-world size using a family prior (overall length), overridable by `--length-m`. | M |

### Segment, name, pivot

| ID | Requirement | Pri |
|---|---|---|
| FR-10 | Segment into parts using the lowest tier that passes the S3 gate; record the tier used per part. | M |
| FR-11 | Tier 1 detects wheels and rotors by primitive fitting on fused geometry, cuts them out and caps holes on both sides so every part is a closed (manifold-or-capped) mesh. | M |
| FR-12 | Tier 2 is a plugin interface (`segment(mesh) -> face labels`); no segmenter is bundled unless its licence is MIT-compatible. | S |
| FR-13 | Assign every part a role and a unique name `<Asset>_<Role>_<Position>` per the naming table in section 7. | M |
| FR-14 | Left/right and front/rear suffixes are derived from the canonical frame, never from input object names. | M |
| FR-15 | For every moving part, compute pivot position, axis and joint type with limits. | M |
| FR-16 | Parts that cannot be confidently assigned a role are merged into `body` and listed in the report, rather than exported as unnamed objects. | M |

### Rig, physics, animate

| ID | Requirement | Pri |
|---|---|---|
| FR-20 | Build an armature with a `root` bone and one bone per moving part, head at the pivot. Wheel bones are direct children of `root`. | M |
| FR-21 | Every vertex is weighted 1.0 to exactly one bone. | M |
| FR-22 | Generate simplified collision for body and each moving part (sphere for wheels, capsule for barrels, convex otherwise). | M |
| FR-23 | Record wheel radius/width, mass estimate and joint limits in the manifest. | M |
| FR-24 | Generate base clips per family (table in section 7), each loopable where marked. | M |
| FR-25 | Rest pose equals frame 0 of no clip being applied: exporting with no animation yields the un-posed asset. | M |

### Export and Unreal

| ID | Requirement | Pri |
|---|---|---|
| FR-30 | Export FBX and GLB that re-import into Blender with the same part names, bone names, pivots (tolerance in section 6) and clip set. | M |
| FR-31 | In Unreal, 1 m = 100 uu, root scale = 1.0, forward = +X, up = +Z, lowest point at Z = 0. | M |
| FR-32 | U1 creates Skeletal Mesh, Skeleton, Physics Asset (bodies only on root and collision-bearing bones), one Anim Sequence per clip with clean names, and a Blueprint from the family template. | M |
| FR-33 | Blueprint exposes: wheeled `Throttle`, `Steering`, `DoorOpen`; rotor `RotorSpeed`, `GearDeployed`; tracked `Throttle`, `Steering`, `TurretYaw`, `BarrelPitch`. | M |
| FR-34 | U1 creates or updates a test map containing the asset, a floor and a camera. | S |
| FR-35 | U1 is idempotent: re-running on the same asset replaces assets rather than duplicating them. | M |

### Orchestration, reporting, interfaces

| ID | Requirement | Pri |
|---|---|---|
| FR-40 | CLI: `rigforge run <input> --out <dir> [--family] [--length-m] [--from-stage Sx] [--to-stage Sx] [--no-vlm] [--seed]`. | M |
| FR-41 | Runs are resumable from any completed stage's checkpoint. | M |
| FR-42 | The pipeline completes with `--no-vlm` and no network access, using heuristic fallbacks. | M |
| FR-43 | VLM access goes through one provider-agnostic interface with a per-asset call and cost cap; exceeding the cap falls back to heuristics and is reported. | M |
| FR-44 | Produce `report.json` (schema-validated) and `report.md` for every run, including failed runs. | M |
| FR-45 | Report contains per-check status `PASS`/`WARN`/`FAIL`, a 0-100 score, the tier and source (heuristic/VLM) of each decision, and overall status `READY`, `NEEDS_REVIEW` or `FAILED` (`INCOMPLETE` when `--to-stage` stopped a run whose gates all passed; exit code 0). | M |
| FR-46 | Blender add-on exposes "Run pipeline", "Run stage" and the report, calling the same library as the CLI. | S |
| FR-47 | `rigforge eval <benchmark-dir>` computes the metrics of section 6 over a set of assets and writes a summary table. | M |

## 6. Quality metrics and targets

Measured by `rigforge eval` against ground truth (fixtures: exact; benchmark: annotated).

| ID | Metric | Definition | MVP target |
|---|---|---|---|
| QM-1 | Family accuracy | Predicted family = annotated family | >= 90% of benchmark |
| QM-2 | Orientation correct | Up within 5 deg and forward within 15 deg of annotation, front/rear not swapped | >= 80% |
| QM-3 | Part match | A ground-truth moving part is matched if a predicted part has face-area IoU >= 0.75 with it | reported per role |
| QM-4 | **Asset segmentation correct** | Every ground-truth moving part is matched and no extra moving part is predicted | >= 70% cars, >= 70% drones, >= 60% tanks |
| QM-5 | **Pivot correct** | Position error <= 5% of the part's bounding-box diagonal and axis error <= 5 deg, over matched moving parts | >= 70% of matched parts |
| QM-6 | Naming correct | Role and position suffix equal annotation, over matched parts | >= 90% |
| QM-7 | Scale | Overall length within 5% of annotated length when `--length-m` is given; within 25% from the prior alone | 100% / >= 80% |
| QM-8 | No-touch import | Asset passes U2 with zero manual edits | >= 10 benchmark assets, >= 1 per family |
| QM-9 | Fixture pass rate | All of QM-1..QM-7 on procedural fixtures | 100% |

QM-4, QM-5 and QM-8 are the grant's "measurable success criteria" made operational.

## 7. Conventions

**Names** (`<Asset>` is the sanitised input file stem):

| Family | Parts | Bones |
|---|---|---|
| wheeled | `_Body`, `_Wheel_FL/FR/RL/RR` (extra axles `_Wheel_M1L` ...), `_Door_L/R` | `root`, `Wheel_FL` ..., `Door_L` ... |
| rotor | `_Body`, `_Rotor_FL/FR/RL/RR` (or `_Rotor_01..N` when not a quad), `_Gear_L/R/N` | `root`, `Rotor_*`, `Gear_*` |
| tracked | `_Body`, `_Turret`, `_Barrel`, `_Track_L/R`, `_Hatch` | `root`, `Turret`, `Barrel` (child of `Turret`), `Hatch` |

Collision meshes: `UCX_<PartName>_<nn>`.

**Clips:**

| Family | Clips (L = loops) |
|---|---|
| wheeled | `Wheel_Spin` (L), `Steer_Left`, `Steer_Right`, `Door_Open` (if doors) |
| rotor | `Rotor_Idle` (L), `Rotor_Flight` (L), `Gear_Retract` (if gear) |
| tracked | `Turret_Rotate` (L), `Barrel_Elevate`, `Hatch_Open` (if hatch); track motion is a material UV scroll parameter, not a clip |

**Joint defaults:** wheel `continuous` about the axle; steering `revolute` +/-35 deg about Z; rotor
`continuous` about the shaft; turret `continuous` about Z; barrel `revolute` -5..+20 deg; door
`revolute` 0..70 deg about the hinge edge.

## 8. Data contracts

### 8.1 Manifest (`asset.json`), abridged

```json
{
  "schema_version": "0.1",
  "source": {"path": "in/car.glb", "sha256": "...", "tris": 148220},
  "family": {"value": "wheeled", "confidence": 0.94, "decided_by": "vlm"},
  "frame": {"matrix": [[...]], "length_m": 4.5, "scale_source": "prior"},
  "parts": [{
    "id": "p3", "role": "wheel", "name": "Car_Wheel_FL", "parent": "p0",
    "tier": 1, "decided_by": "heuristic", "confidence": 0.88,
    "faces": 4210, "bbox": [[...],[...]],
    "joint": {"type": "continuous", "pivot": [-0.85,-1.4,0.35], "axis": [1,0,0], "limits": null},
    "physics": {"shape": "sphere", "radius": 0.35, "width": 0.25, "mass_kg": 18}
  }],
  "rig": {"bones": [{"name": "Wheel_FL", "parent": "root", "part": "p3"}]},
  "clips": [{"name": "Wheel_Spin", "frames": [1, 25], "loop": true}],
  "exports": {"fbx": "out/Car.fbx", "glb": "out/Car.glb"},
  "stages": [{"id": "S3", "status": "PASS", "attempts": 1, "seconds": 2.1, "vlm_calls": 0}],
  "status": "READY"
}
```

The JSON Schema lives in `rigforge/schema/` and is versioned. A manifest must validate after every stage.

### 8.2 Stage interface

```python
class Stage(Protocol):
    id: str
    def run(self, ctx: RunContext) -> StageResult: ...      # mutates scene + manifest
    def gate(self, ctx: RunContext) -> list[CheckResult]: ... # read-only checks
```

Geometry logic that does not need `bpy` (fitting, clustering, naming rules, metrics) lives in pure
functions over NumPy arrays so that it is unit-testable without Blender.

### 8.3 VLM interface

```python
class VisionModel(Protocol):
    def ask(self, images: list[bytes], prompt: str, schema: dict) -> dict: ...
```

Implementations: one live provider adapter, `ReplayModel` (reads recorded responses keyed by a
hash of images + prompt), `NullModel` (always raises `Unavailable`, forcing the heuristic path).
Responses must validate against `schema`; an invalid response counts as a failed call.

### 8.4 Stage gates

| Gate | Checks (all M) |
|---|---|
| G0 | Mesh non-empty; finite coordinates; triangle count within limit |
| G1 | Family in the supported set; confidence >= threshold or `--family` given |
| G2 | Lowest vertex at Z = 0 within tolerance; length matches target; symmetry score above threshold |
| G3 | Part count within the family's expected range; every face in exactly one part; no part below minimum area; parts closed after capping |
| G4 | Names unique and match the naming regex; required roles for the family present; left/right counts balanced |
| G5 | Every moving part has pivot, axis, joint; pivot inside the part's bounding box (inflated 10%); paired parts' pivots mirror across X within tolerance; joint axis within 5 deg of its role's direction (wheel X, rotor/turret/door Z, barrel X) |
| G6 | One armature; bone set equals moving-part set + `root`; every vertex weight = 1.0 on one bone; wheel bones parented to `root` |
| G7 | Collision exists for body and each moving part; each `UCX_` hull is convex; wheel radius within 5% of the visual radius |
| G8 | Required clips present; loop clips start and end in equivalent poses; no keys on `root` |
| G9 | Files written; Blender re-import equals manifest (names, bones, pivots, clips) |

## 9. Failure handling

| Situation | Behaviour |
|---|---|
| Gate fails, stage has an untried higher tier or alternative strategy | Retry with it (max 2 retries per stage) |
| Gate fails, no alternatives | Stop; status `FAILED`; report names the gate and checks |
| VLM unavailable, invalid response, or cap reached | Heuristic fallback; `WARN` in report |
| Low confidence decision that still passes its gate | Continue; status at best `NEEDS_REVIEW` |
| Unhandled exception | Caught by the runner; checkpoint of the last good stage kept; status `FAILED`; traceback in `report.json` |

The pipeline never reports `READY` for an asset with a `FAIL` check.

## 10. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | **Determinism:** same input, seed, config and replayed VLM responses give a byte-identical manifest apart from timings. |
| NFR-2 | **Performance:** S0-S9 on a 200k-triangle asset in under 5 minutes on a 4-core CPU without GPU, excluding live VLM latency and Tier 2. |
| NFR-3 | **Cost:** default cap of 12 VLM calls per asset; cap and spend recorded in the report. |
| NFR-4 | **Portability:** Blender-side code runs on Linux, Windows and macOS with the pinned `bpy`; Unreal scripts on Windows and Linux editors of the pinned version. |
| NFR-5 | **Offline:** no network access is required except by the live VLM adapter. |
| NFR-6 | **Licensing:** all bundled code and models MIT-compatible; every benchmark asset has a recorded generator, prompt and licence. |
| NFR-7 | **Privacy/secrets:** API keys only via environment; never written to manifests, reports or logs. |
| NFR-8 | **Observability:** structured per-stage log (JSON lines) with timings, tier, attempts, VLM calls. |

## 11. Repository layout (target)

```
rigforge/            Python package: runner, stages, geometry (pure), vlm, schema, report, cli
blender_addon/       Thin UI wrapper importing rigforge
unreal/              Import + validation scripts, Blueprint templates, RigForgeDemo.uproject
tests/               unit/, stage/, e2e/, fixtures/ (generators), cassettes/ (VLM replays)
benchmark/           assets.yaml (metadata), annotations/, fetch script; binaries not in git
docs/                This folder
```

## 12. Assumptions and risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Tier 1 cannot separate wheels on most real assets | Medium | High | T-102 measures the mesh population first; Tier 2 plugin; target is 70%, not 100% |
| Unreal headless automation unstable on the pinned version | Medium | High | T-301 spike before any Unreal feature work; fall back to in-editor script execution |
| Front/rear detection unreliable | High | Medium | VLM arbitration; wrong heading only swaps F/R names, which G4 cannot see, so QM-2 tracks it explicitly |
| Segmenter licences incompatible | Medium | Medium | Plugin interface, opt-in install |
| Benchmark too small to be meaningful | Medium | Medium | Fixtures give exact coverage; benchmark gives realism; report confidence intervals |
| Scope creep to three families at once | High | High | Vertical slice order in the task plan is binding |
