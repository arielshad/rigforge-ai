"""Per-family constants: priors, part-count ranges, required roles, clips. Spec section 7."""

from __future__ import annotations

FAMILIES = ("wheeled", "rotor", "tracked")

# Overall length (forward extent, metres) used when the input has no plausible real-world scale.
LENGTH_PRIOR_M = {"wheeled": 4.5, "rotor": 0.75, "tracked": 8.0}
# An input length within [lo, hi] x prior is taken to be in metres already.
PLAUSIBLE_SCALE = (0.5, 2.0)

PART_COUNT = {"wheeled": (3, 16), "rotor": (4, 14), "tracked": (3, 10)}

REQUIRED_ROLES = {
    "wheeled": {"body": 1, "wheel": 2},
    "rotor": {"body": 1, "rotor": 3},
    "tracked": {"body": 1, "turret": 1, "barrel": 1},
}

MOVING_ROLES = {"wheel", "rotor", "turret", "barrel", "door", "hatch", "landing_gear"}

# Density priors (kg per cubic metre of collision hull) for the mass estimate (FR-23).
DENSITY = {
    ("wheeled", "body"): 150.0,
    ("rotor", "body"): 400.0,
    ("tracked", "body"): 1500.0,
    "wheel": 200.0,
    "rotor": 300.0,
    "turret": 2500.0,
    "barrel": 3000.0,
    "track": 1500.0,
    "door": 100.0,
}

FPS = 24
# name -> (last frame, loops)
CLIPS = {
    "Wheel_Spin": (25, True),
    "Steer_Left": (13, False),
    "Steer_Right": (13, False),
    "Door_Open": (25, False),
    "Rotor_Idle": (25, True),
    "Rotor_Flight": (25, True),
    "Turret_Rotate": (49, True),
    "Barrel_Elevate": (25, False),
}


def required_clips(family: str, roles: set[str]) -> list[str]:
    if family == "wheeled":
        clips = ["Wheel_Spin", "Steer_Left", "Steer_Right"]
        if "door" in roles:
            clips.append("Door_Open")
    elif family == "rotor":
        clips = ["Rotor_Idle", "Rotor_Flight"]
    elif family == "tracked":
        clips = ["Turret_Rotate", "Barrel_Elevate"]
    else:
        clips = []
    return clips


# Joint defaults (spec section 7), degrees.
STEER_LIMITS = (-35.0, 35.0)
BARREL_LIMITS = (-5.0, 20.0)
DOOR_LIMITS = (0.0, 70.0)
