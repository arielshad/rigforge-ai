"""Tier B (Unreal) scenarios E2E-04/05/06/07/15/16/17 (docs/05-e2e-test-plan.md).

Not implemented: they depend on task T-301 (Unreal spike: pinned engine version, import path and
export settings) and on U1/U2, none of which exist yet. Running with ``--ue-root`` fails loudly
rather than reporting a false green.
"""

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.unreal]


@pytest.mark.parametrize("scenario", ["E2E-04", "E2E-05", "E2E-06", "E2E-07", "E2E-15", "E2E-16", "E2E-17"])
def test_tier_b_not_implemented(scenario):
    pytest.fail(f"{scenario}: Unreal stages U1/U2 are not implemented yet (blocked on T-301)")
