"""Provider-agnostic vision-language model interface. Spec section 8.3, FR-42, FR-43, NFR-3, NFR-7.

Implementations:

* ``NullModel``   - always unavailable; forces the heuristic path (``--no-vlm``).
* ``ReplayModel`` - answers from a recorded cassette keyed by hash(model id, prompt, images).
  A miss is a failed call and is reported with its key, so the cassette can be recorded.

Every model is used through ``Budget``, which enforces the per-asset call cap, validates each
answer against the caller's JSON schema and turns every failure into ``Unavailable`` so that the
calling stage falls back to its heuristic and reports a WARN.

No implementation reads, logs or stores API keys. A live provider adapter must take its key from
the environment and must not echo it into errors.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Protocol

import jsonschema

DEFAULT_CAP = 12


class Unavailable(Exception):
    """The model could not give a usable answer; the caller must fall back to heuristics."""


class VisionModel(Protocol):
    model_id: str

    def ask(self, images: list[bytes], prompt: str, schema: dict) -> dict: ...


def cassette_key(model_id: str, prompt: str, images: list[bytes]) -> str:
    h = hashlib.sha256()
    h.update(model_id.encode())
    h.update(b"\0")
    h.update(prompt.encode())
    for img in images:
        h.update(b"\0")
        h.update(hashlib.sha256(img).digest())
    return h.hexdigest()


class NullModel:
    model_id = "none"

    def ask(self, images: list[bytes], prompt: str, schema: dict) -> dict:
        raise Unavailable("VLM disabled (--no-vlm)")


class ReplayModel:
    """Replays raw response text recorded in a cassette file.

    Cassette format: ``{"model": "<id>", "entries": {"<key>": {"prompt": "...", "response": "<raw text>"}}}``.
    """

    def __init__(self, cassette: Path):
        self.path = Path(cassette)
        data = json.loads(self.path.read_text())
        self.model_id = data["model"]
        self.entries = data.get("entries", {})
        self.misses: list[dict] = []

    def ask(self, images: list[bytes], prompt: str, schema: dict) -> dict:
        key = cassette_key(self.model_id, prompt, images)
        entry = self.entries.get(key)
        if entry is None:
            self.misses.append({"key": key, "prompt": prompt})
            raise Unavailable(f"replay miss for key {key[:12]}")
        try:
            return json.loads(entry["response"])
        except json.JSONDecodeError as e:
            raise Unavailable(f"response is not valid JSON ({e.msg})") from None


class Budget:
    """Wraps a model with a call cap and response validation. One instance per asset run."""

    def __init__(self, model: VisionModel, cap: int = DEFAULT_CAP, mode: str = "none"):
        self.model = model
        self.cap = cap
        self.mode = mode
        self.calls = 0
        self.cap_reached = False
        self.failures: list[str] = []

    def ask(self, images: list[bytes], prompt: str, schema: dict, purpose: str) -> dict:
        if isinstance(self.model, NullModel):
            raise Unavailable("VLM disabled (--no-vlm)")
        if self.calls >= self.cap:
            self.cap_reached = True
            msg = f"{purpose}: call cap of {self.cap} reached"
            self.failures.append(msg)
            raise Unavailable(msg)
        self.calls += 1
        try:
            answer = self.model.ask(images, prompt, schema)
            jsonschema.validate(answer, schema)
        except Unavailable as e:
            self.failures.append(f"{purpose}: {e}")
            raise
        except jsonschema.ValidationError as e:
            msg = f"{purpose}: response does not match schema ({e.message})"
            self.failures.append(msg)
            raise Unavailable(msg) from None
        except Exception as e:  # provider errors must never crash a stage
            msg = f"{purpose}: provider error {type(e).__name__}"
            self.failures.append(msg)
            raise Unavailable(msg) from None
        return answer

    def summary(self) -> dict:
        out = {
            "mode": self.mode,
            "model": None if isinstance(self.model, NullModel) else self.model.model_id,
            "calls": self.calls,
            "cap": self.cap,
            "cap_reached": self.cap_reached,
            "failures": list(self.failures),
        }
        misses = getattr(self.model, "misses", None)
        if misses:
            out["misses"] = list(misses)
        return out


def make(mode: str, cassette: Path | None, cap: int) -> Budget:
    if mode == "none":
        return Budget(NullModel(), cap, mode)
    if mode == "replay":
        if cassette is None:
            raise ValueError("--vlm replay needs --cassette")
        return Budget(ReplayModel(cassette), cap, mode)
    raise ValueError(f"unsupported VLM mode {mode!r} (only 'none' and 'replay' are implemented)")
