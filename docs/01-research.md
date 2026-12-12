# 01 - Research Findings

**Date:** December 2026 | **Status:** input to the spec

Confidence labels used below:
**[verified]** = reproduced in this repo's spike. **[sourced]** = from a cited document, not reproduced.
**[to verify]** = believed true, must be confirmed by the named task before anything depends on it.

---

## 1. Summary

1. **The whole Blender half of the pipeline is testable headless in ordinary CI.** `bpy` installs
   from PyPI and a segment -> name -> pivot -> rig -> animate -> export -> re-import loop runs in about
   1.5 s on a synthetic car. This is the foundation of the verification plan.
2. **Mesh-island separation does not solve the stated problem.** It works only when parts are
   already disconnected. On fused geometry (the case the README leads with) it returns one island.
   Fused assets need a geometric cut or a learned part segmenter, plus hole capping.
3. **The "empties" rig proposed for the MVP cannot drive an Unreal vehicle.** Chaos Vehicles need a
   Skeletal Mesh and a Physics Asset. The rig has to be an armature with one bone per moving part
   and rigid (100% single-bone) skinning.
4. **Unreal-side automation is the highest-uncertainty area** and cannot run on hosted CI. It needs
   a pinned engine version, a self-hosted runner, and an early spike.
5. **The success criteria are not yet measurable.** "Correct component separation on 70% of assets"
   has no definition of "correct" and no ground truth. The spec defines both.
6. **Left/right and front/rear naming depends on knowing which way the asset faces**, which
   generated meshes do not tell us. Orientation detection is a first-class stage, not a detail.

---

## 2. Spike: headless Blender round-trip [verified]

Script: [research/spike_blender_roundtrip.py](./research/spike_blender_roundtrip.py).
Environment: Linux x86_64, Python 3.13, `bpy==5.3.1` from PyPI (install size about 1 GB).

| Observation | Result | Consequence |
|---|---|---|
| `pip install bpy` and `import bpy` with no display | Works | Stage tests run on GitHub-hosted runners; no Blender install step. |
| Islands, body + 4 wheels **joined** into one object | 5 | Tier-0 segmentation (loose parts) is enough for "easy" assets. |
| Islands, same parts **boolean-fused** | 1 | Tier-0 fails on fused assets. Higher tiers are mandatory. |
| Bounding-box heuristic naming (roundness + quadrant) | `Body`, `Wheel_FL/FR/RL/RR` correct | Heuristics are viable as a deterministic baseline and as VLM fallback. |
| FBX export -> import: mesh names | Preserved | |
| FBX export -> import: bone head positions | Equal to wheel centres, armature scale 1.0 | Pivots survive when carried by bones. |
| FBX export -> import: action name | `Wheel_Spin` became `Car_Rig\|Car_Rig\|Wheel_Spin` | Clip-name checks must normalise names; the Unreal import step must rename sequences. |
| glTF export -> import: action name | Preserved | |
| glTF export -> import: object list | Extra `Icosphere` (importer's bone-shape helper) | Round-trip checks filter helper objects. |
| Wall time for the full script | about 1.5 s | Synthetic-fixture tests are cheap; run them on every commit. |

Not covered by the spike: real generated meshes, fused-part cutting, anything in Unreal.

---

## 3. Findings by area

### 3.1 Part segmentation of fused meshes

- Native-3D part segmenters have moved past the 2D-SAM-lifting approach. P3-SAM (Tencent
  Hunyuan) is trained on about 3.7M part-annotated meshes; PartField (NVIDIA) is a fast feed-forward
  feature field clustered into parts; PartSAM reports 69.5 mIoU on PartObjaverse-Tiny against
  51.5 for PartField and 53.5 for SAMPart3D, evaluated on Hunyuan3D-generated meshes. **[sourced]**
  These numbers are the authors' own; no independent comparison was found.
- Around 50-70 mIoU on generic objects means a learned segmenter alone will not reach the 70%
  per-asset target, because one bad wheel fails the asset. It must be combined with
  family-specific geometric priors (wheels are cylinders on a common ground plane, rotors are
  thin discs on vertical shafts).
- Clustering-based methods are reported to miss interior structure. **[sourced]** After a wheel is
  cut out, both the wheel and the body have open holes that must be capped.
- Part-aware *generators* (OmniPart, CubePart, PAct, DreamArt) and joint geometry+skeleton
  generators (Rigel3D, AniGen) are appearing. **[sourced]** They reduce the fused-mesh problem for
  newly generated assets but not for existing ones, and none targets Unreal vehicle setup.
  Strategic implication: RigForge's durable value is the **mechanical semantics, Unreal setup and
  validation** layers. Segmentation should sit behind an interface so it can be swapped.
- Licences and weight availability of each segmenter **[to verify]** in T-204. Several research
  releases are non-commercial, which conflicts with shipping under MIT.

### 3.2 Unreal vehicle requirements

- A Chaos vehicle needs: Skeletal Mesh, Physics Asset, Animation Blueprint, Vehicle Blueprint,
  Wheel Blueprint(s), torque Float Curve. The mesh should face +X. The Physics Asset "cannot be
  overlooked or skipped". **[sourced]**
- Community reports (anecdotal, UE 5.3-5.4): wheel bones that are not direct children of the root
  misbehave; auto-generated physics bodies on every bone cause problems, body + wheels is enough;
  wheel bodies should be spheres; transforms must be applied before export. **[sourced]**
- Consequence: flat skeleton `root -> {wheel bones}` for the vehicle; suspension travel is handled
  by the Chaos wheel, not by extra bones.
- Tanks: Chaos wheeled vehicle does not model tracks. MVP tank = wheeled-vehicle approximation
  with hidden road wheels + UV-scrolled track material, turret/barrel driven by AnimBP. **[to verify]** in T-402.
- Drones: no vehicle component required; a physics-less pawn with scripted hover and rotor spin
  is sufficient for the MVP demo.

### 3.3 Unreal import automation and headless execution

- Standard invocation is `UnrealEditor-Cmd <project> -run=pythonscript -script=<file>`. **[sourced]**
- Reports of Interchange crashing in commandlet mode, and of `FbxImportUI` physics-asset options
  having no effect in 5.6. **[sourced]** FBX-via-Interchange has been behind a feature flag whose
  default changed across 5.x versions.
- Consequences: pin one engine version; decide legacy-FBX vs Interchange by experiment (T-301);
  never rely on an import option taking effect: assert the resulting asset; create the
  Physics Asset explicitly rather than through the import option.
- Unreal cannot be installed on GitHub-hosted runners in practice (size, licence). Unreal checks
  run on a self-hosted machine and are a gate for milestones, not for every PR.

### 3.4 Blender / FBX conventions

- `ARCHITECTURE.md` specifies "Scale: 100x" and "-Z Forward, Y Up" as export settings. These are
  two of several interacting knobs (scene unit scale, FBX unit scale, apply-scalings mode, axis
  conversion, Unreal import rotation). Wrong combinations produce the well-known 100x armature
  scale and 90-degree-rotated root. The correct combination is determined empirically in T-301
  and then frozen behind a round-trip test: **1 m in Blender = 100 uu in Unreal, root scale
  1.0, asset forward = +X, up = +Z.**
- Blender 4.x in the stack table is outdated; `bpy` 5.3.x is current on PyPI. **[verified]**

### 3.5 Characteristics of generated meshes (design inputs) [to verify in T-102]

- Usually a single object, unit-normalised (no real-world scale), Y-up glTF, arbitrary heading.
- Often one connected shell, or hundreds of tiny islands that are not semantic parts.
- Triangle soup with no sharp-edge or material boundaries at part seams; baked single texture.
- Interior geometry is missing: no wheel wells, no axle, no surface behind a door.
- Thin parts (propeller blades, barrels) are frequently broken or merged.

T-102 measures how often each of these holds on the benchmark set; the numbers decide how much
effort goes into each segmentation tier.

### 3.6 Agent / VLM layer

- The pipeline is linear with per-stage retries. A graph framework adds dependency weight without
  adding capability here. A small custom runner over a typed manifest is sufficient; revisit only
  if branching/parallel plans appear.
- VLM calls are the only non-deterministic, paid, network-dependent part. They must be behind one
  interface with (a) record/replay for tests, (b) a per-asset budget cap, (c) a deterministic
  heuristic fallback so the pipeline runs with no API key.
- `ARCHITECTURE.md` names GPT-4V, which is retired. The spec is provider-agnostic.

### 3.7 Project situation

- `HANDOFF.md` gives 7-11 December 2026 as the MegaGrants notice window. The repo records no
  outcome. The plan therefore has no dependency on the $100k infrastructure budget: tiers 0-1
  and the heuristic fallback need no paid compute; the learned tier and large-scale evaluation
  are the parts that scale with funding.

---

## 4. Required changes to the original architecture

| # | `ARCHITECTURE.md` says | Change | Why |
|---|---|---|---|
| C1 | MVP rig = Empty objects (Option C) | Armature, one bone per moving part, rigid skinning | 3.2; Unreal needs a Skeletal Mesh |
| C2 | Segmentation = island detection + heuristics + VLM | Three tiers behind one interface: loose parts, geometric primitive fit + cut + cap, learned segmenter | Section 2, 3.1 |
| C3 | Validation is Agent 9, input = imported Unreal asset | Validation gate after **every** stage, plus final Blender-side and Unreal-side reports | Failures must be caught where they occur and in CI without Unreal |
| C4 | Agents pass models to each other | Stages pass a versioned `asset.json` manifest + `.blend` checkpoint | Resumable, diffable, testable |
| C5 | LangGraph or custom | Custom linear runner | 3.6 |
| C6 | FBX "Scale 100x, -Z Forward, Y Up" | Settings chosen by experiment, frozen by test against a stated invariant | 3.4 |
| C7 | (absent) | New Orientation and Scale stage before segmentation | Summary point 6, 3.5 |
| C8 | 9 agents built milestone by milestone | Vertical slice first: car end-to-end at low quality, then widen | De-risks Unreal early; yields a demo early |
| C9 | GPT-4V, Blender 4.x | Provider-agnostic VLM interface; Blender 5.x via `bpy` | 3.4, 3.6 |
| C10 | Success = "correct" on 70% | Operational metric definitions and annotated ground truth | Summary point 5 |

---

## 5. Open questions for the project owner

| # | Question | Default assumed by the plan |
|---|---|---|
| Q1 | Grant outcome, and therefore budget for learned segmentation and VLM calls? | Unfunded lane: tiers 0-1 + heuristics, VLM optional |
| Q2 | Target Unreal version? | Latest 5.x release available at T-301, then pinned |
| Q3 | Is a Windows or Linux machine with a GPU available as a self-hosted runner? | One developer workstation, run on demand |
| Q4 | May benchmark assets from commercial generators be redistributed? | No; store prompts + generator + licence, redistribute only assets whose terms allow it |
| Q5 | Is a non-commercial segmenter acceptable as an optional, separately installed plugin? | Yes as opt-in, never bundled |

---

## Sources

- [P3-SAM: Native 3D Part Segmentation](https://arxiv.org/html/2509.06784v4)
- [PartSAM: A Scalable Promptable Part Segmentation Model Trained on Native 3D Data](https://arxiv.org/html/2509.21965v3)
- [PartField (arXiv 2504.11451)](https://arxiv.org/pdf/2504.11451v1)
- [Hunyuan3D Studio: End-to-End AI Pipeline for Game-Ready 3D Asset Generation](https://arxiv.org/pdf/2509.12815)
- [OmniPart: Part-Aware 3D Generation](https://arxiv.org/html/2507.06165v1)
- [PAct (arXiv 2602.14965)](https://arxiv.org/abs/2602.14965), [Rigel3D (arXiv 2605.13129)](https://arxiv.org/abs/2605.13129), [AniGen (arXiv 2604.08746)](https://arxiv.org/html/2604.08746v2), [CubePart (arXiv 2605.28763)](https://arxiv.org/html/2605.28763v1), [DreamArt (arXiv 2507.05763)](https://arxiv.org/html/2507.05763v1)
- [Epic: How to Set Up Vehicles in Unreal Engine](https://dev.epicgames.com/documentation/en-us/unreal-engine/how-to-set-up-vehicles-in-unreal-engine)
- [Epic: Vehicle Art Setup](https://dev.epicgames.com/documentation/en-us/unreal-engine/vehicle-art-setup-in-unreal-engine)
- [Epic: Importing Assets Using Interchange](https://dev.epicgames.com/documentation/en-us/unreal-engine/importing-assets-using-interchange-in-unreal-engine)
- [Forum: Interchange with Python in an Unreal commandlet](https://forums.unrealengine.com/t/interchange-with-python-in-an-unreal-commandlet/724404)
- [Forum: 5.6 FbxImportUI physics_asset setting has no effect](https://forums.unrealengine.com/t/5-6-bug-fbximportui-settings-physics-asset-configuration-appears-to-have-no-effect/2678237)
- [Forum: Chaos vehicle acting odd on one skeletal mesh](https://forums.unrealengine.com/t/chaos-vehicle-is-acting-odd-on-one-particular-skeletal-mesh/629713)
- [Forum: Chaos vehicle wheels have no collision](https://forums.unrealengine.com/t/chaos-vehicles-wheels-have-no-collision-fall-through-the-floor/1294708)
- [Forum: Issue with Chaos vehicle simulating a tank](https://forums.unrealengine.com/t/issue-with-chaos-vehicle-simulating-a-tank/1847707)
