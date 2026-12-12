"""Manifest (asset.json): load, save, validate. Spec section 8.1."""

from __future__ import annotations

import copy
import functools
import json
from importlib import resources
from pathlib import Path
from typing import Any

import jsonschema

SCHEMA_VERSION = "0.1"
FLOAT_DIGITS = 5


class ManifestError(ValueError):
    """Raised when a manifest does not validate. The message names the offending field."""


@functools.cache
def load_schema(name: str) -> dict:
    text = resources.files("rigforge.schema").joinpath(f"{name}.schema.json").read_text()
    return json.loads(text)


def _validator(name: str) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(load_schema(name))


def validate(doc: dict, schema: str = "manifest") -> None:
    errors = sorted(_validator(schema).iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        e = errors[0]
        path = "/".join(str(p) for p in e.absolute_path) or "<root>"
        raise ManifestError(f"{schema} invalid at '{path}': {e.message}")


def round_floats(obj: Any, digits: int = FLOAT_DIGITS) -> Any:
    """Round every float so that manifests are stable across formats and platforms (NFR-1)."""
    if isinstance(obj, float):
        r = round(obj, digits)
        return 0.0 if r == 0 else r  # no "-0.0"
    if isinstance(obj, dict):
        return {k: round_floats(v, digits) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_floats(v, digits) for v in obj]
    if hasattr(obj, "tolist"):  # numpy scalars and arrays
        return round_floats(obj.tolist(), digits)
    return obj


def new_manifest(asset: str, source: dict, options: dict) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "asset": asset,
        "source": source,
        "options": options,
        "stages": [],
        "status": "RUNNING",
    }


def save(doc: dict, path: Path, schema: str = "manifest") -> None:
    doc = round_floats(doc)
    validate(doc, schema)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n")
    tmp.replace(path)


def load(path: Path, schema: str = "manifest") -> dict:
    doc = json.loads(Path(path).read_text())
    validate(doc, schema)
    return doc


def strip_timings(doc: dict) -> dict:
    """Copy of a manifest without wall-clock fields, for determinism comparisons (NFR-1)."""
    out = copy.deepcopy(doc)
    for st in out.get("stages", []):
        st.pop("seconds", None)
    return out
