# RigForge AI - Engineering Docs

Planning package for building the RigForge AI MVP. Written December 2026, when the repository
contained grant material only and no code.

| Doc | What it answers |
|-----|-----------------|
| [HANDOVER.md](./HANDOVER.md) | Where does the project stand, and what should happen next? |
| [01-research.md](./01-research.md) | What did we learn before planning, and what in the original architecture has to change? |
| [02-spec.md](./02-spec.md) | What exactly are we building? Requirements, contracts, metrics. |
| [03-task-plan.md](./03-task-plan.md) | In what order, in what size pieces, with what acceptance per task? |
| [04-verification-plan.md](./04-verification-plan.md) | How do we prove each requirement is met? |
| [05-e2e-test-plan.md](./05-e2e-test-plan.md) | Which end-to-end scenarios must pass, and how are they run? |
| [06-definition-of-done.md](./06-definition-of-done.md) | When is a task, a stage, a milestone and the MVP "done"? |
| [research/spike_blender_roundtrip.py](./research/spike_blender_roundtrip.py) | Runnable spike backing the research findings. |

Reading order for a new contributor: HANDOVER -> 01 (sections 1 and 4) -> 02 -> 03.

Relationship to the root documents: `ARCHITECTURE.md` and `MILESTONES.md` remain the grant-facing
description. Where these docs disagree with them, these docs are the engineering source of truth;
the disagreements are listed in [01-research.md, section 4](./01-research.md#4-required-changes-to-the-original-architecture).
