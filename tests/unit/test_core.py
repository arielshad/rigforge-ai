"""L1 unit tests: report rules, VLM interface, manifest schema, naming of assets."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from rigforge import manifest as mf
from rigforge import report, vlm
from rigforge.runner import asset_name

SCHEMA = {"type": "object", "properties": {"front": {"enum": ["left", "right"]}}, "required": ["front"]}


def test_status_rules_exhaustive():
    statuses = ["PASS", "WARN", "FAIL"]
    for combo in itertools.chain.from_iterable(itertools.product(statuses, repeat=n) for n in range(4)):
        checks = [{"status": s} for s in combo]
        for error, complete in itertools.product((False, True), repeat=2):
            st = report.overall_status(checks, error=error, complete=complete)
            if "FAIL" in combo or error:
                assert st == "FAILED"
            elif st == "READY":
                assert complete and set(combo) <= {"PASS"}
            assert report.EXIT_CODES[st] == {"READY": 0, "INCOMPLETE": 0, "FAILED": 1, "NEEDS_REVIEW": 2}[st]


def test_null_model_is_unavailable():
    b = vlm.make("none", None, 12)
    with pytest.raises(vlm.Unavailable):
        b.ask([b"x"], "p", SCHEMA, "t")
    assert b.calls == 0


def _cassette(tmp_path: Path, response: str) -> tuple[Path, list[bytes], str]:
    images, prompt = [b"img1", b"img2"], "Which end?"
    key = vlm.cassette_key("m1", prompt, images)
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"model": "m1", "entries": {key: {"prompt": prompt, "response": response}}}))
    return p, images, prompt


def test_replay_hit_cap_and_misses(tmp_path):
    p, images, prompt = _cassette(tmp_path, '{"front": "left"}')
    b = vlm.make("replay", p, 2)
    assert b.ask(images, prompt, SCHEMA, "t") == {"front": "left"}
    with pytest.raises(vlm.Unavailable):
        b.ask([b"other"], prompt, SCHEMA, "t")  # miss
    with pytest.raises(vlm.Unavailable):
        b.ask(images, prompt, SCHEMA, "t")  # cap of 2 reached
    s = b.summary()
    assert s["calls"] == 2 and s["cap_reached"] and len(s["misses"]) == 1 and len(s["failures"]) == 2


@pytest.mark.parametrize("response,needle", [("not json", "not valid JSON"), ('{"front": "up"}', "schema")])
def test_invalid_responses_are_failed_calls(tmp_path, response, needle):
    p, images, prompt = _cassette(tmp_path, response)
    b = vlm.make("replay", p, 5)
    with pytest.raises(vlm.Unavailable):
        b.ask(images, prompt, SCHEMA, "t")
    assert needle in b.failures[0]


def test_manifest_validation_names_the_field():
    m = mf.new_manifest("Car", {"path": "a", "sha256": "x", "format": "glb"},
                        {"family": None, "length_m": None, "seed": 0, "vlm": "none"})
    mf.validate(m)
    m["parts"] = [{"id": "p0", "object": "p0", "role": "wheel", "name": None, "parent": None, "tier": 7,
                   "decided_by": "geometry", "confidence": 1.0, "faces": 1, "bbox": [[0, 0, 0], [1, 1, 1]]}]
    with pytest.raises(mf.ManifestError, match="parts/0/tier"):
        mf.validate(m)


def test_round_floats_is_stable():
    assert mf.round_floats({"a": [1.0000000001, -0.0000001]}) == {"a": [1.0, 0.0]}


@pytest.mark.parametrize("stem,name", [("car", "Car"), ("my-car_v2", "MyCarV2"), ("3d model", "Asset3dModel"),
                                       ("___", "Asset")])
def test_asset_name(stem, name):
    assert asset_name(Path(f"{stem}.glb")) == name
