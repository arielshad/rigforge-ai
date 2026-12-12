from __future__ import annotations

import pytest


@pytest.fixture(scope="session")
def fixtures(tmp_path_factory):
    """``fixtures(kind, variant, seed=0, fmt="glb", doors=False, ambiguous=False)`` -> case dir (cached)."""
    from tests.fixtures import generate as gen

    root = tmp_path_factory.mktemp("fixtures")
    cache = {}

    def make(kind, variant, seed=0, fmt="glb", doors=False, ambiguous=False):
        key = (kind, variant, seed, fmt, doors, ambiguous)
        if key not in cache:
            name = f"{kind}_{variant}_s{seed}_{fmt}" + ("_doors" if doors else "") + ("_amb" if ambiguous else "")
            cache[key] = gen.generate(root, kind, variant, seed, fmt, doors=doors, ambiguous=ambiguous, case=name)
        return cache[key]

    return make


@pytest.fixture(scope="session")
def negatives(tmp_path_factory):
    from tests.fixtures import generate as gen

    root = tmp_path_factory.mktemp("negatives")
    cache = {}

    def make(name):
        if name not in cache:
            cache[name] = gen.generate_negative(root, name)
        return cache[name]

    return make
