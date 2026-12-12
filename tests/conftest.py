"""Shared pytest options and helpers.

Tier B (Unreal) tests are marked ``unreal`` and deselected unless ``--ue-root`` is given.
"""

from __future__ import annotations

import pytest


def pytest_addoption(parser):
    parser.addoption("--ue-root", default=None, help="Unreal Engine install root (enables Tier B tests)")
    parser.addoption("--ue-project", default="unreal/RigForgeDemo/RigForgeDemo.uproject")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--ue-root"):
        return
    skip = pytest.mark.skip(reason="Tier B needs --ue-root (self-hosted Unreal runner)")
    for item in items:
        if "unreal" in item.keywords:
            item.add_marker(skip)
