# VLM cassettes

Recorded (here: hand-written) VLM answers replayed by `ReplayModel` (`rigforge/vlm.py`). No test
calls a live model.

An entry is keyed by `sha256(model id, prompt, rendered images)`. If the S2 prompt, the silhouette
renderer (`rigforge/geometry/render.py`) or the fixture geometry changes, the key changes and the
replay misses. E2E-11a then fails with "cassette miss", and `report.json` lists the new key under
`vlm.misses`.

To re-record `car_ambiguous_heading*.json`:

1. Generate the fixture: `python -m tests.fixtures.generate /tmp/fx --kind car --variant fused --ambiguous`
2. Run with an empty cassette (`{"model": "hand-written-fixture", "entries": {}}`) and `--vlm replay`.
3. Copy `vlm.misses[0].key` and `prompt` from the report into both cassettes. The correct answer for
   this fixture is `{"front": "right"}`: it is delivered turned 180 degrees.

| File | Purpose |
|---|---|
| `car_ambiguous_heading.json` | valid answer: E2E-11a, heading decided by the VLM |
| `car_ambiguous_heading_invalid.json` | malformed answer: E2E-11b, heuristic fallback with WARN |
