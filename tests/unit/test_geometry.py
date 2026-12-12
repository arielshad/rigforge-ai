"""L1 unit tests: pure geometry, no bpy."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rigforge.geometry import classify, fit, frame, naming, regions
from rigforge.geometry.mesh import Mesh, band_moments, boundary_edge_count, face_islands, isolated_face_fraction


def box_mesh(lo, hi) -> Mesh:
    lo, hi = np.array(lo, float), np.array(hi, float)
    c = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    V = lo + c * (hi - lo)
    F = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
         [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
    return Mesh(V, F)


def merge(*meshes: Mesh) -> Mesh:
    V, F, off = [], [], 0
    for m in meshes:
        V.append(m.V)
        F.append(m.F + off)
        off += len(m.V)
    return Mesh(np.concatenate(V), np.concatenate(F))


def test_circle_fit_exact():
    t = np.linspace(0, 2 * np.pi, 17)[:-1]
    c, r = fit.circle_fit(np.column_stack([3 + 2 * np.cos(t), -1 + 2 * np.sin(t)]))
    assert np.allclose(c, [3, -1]) and math.isclose(r, 2)


def test_ransac_circle_ignores_outliers():
    t = np.linspace(0, 2 * np.pi, 40)[:-1]
    pts = np.column_stack([np.cos(t), np.sin(t)])
    pts = np.concatenate([pts, np.random.default_rng(0).uniform(-0.5, 0.5, (15, 2))])
    c, r, inl = fit.ransac_circle(pts, tol=1e-3, seed=0)
    assert np.allclose(c, 0, atol=1e-6) and math.isclose(r, 1, rel_tol=1e-6) and inl.sum() == 39


def test_face_islands_and_boundaries():
    m = merge(box_mesh((0, 0, 0), (1, 1, 1)), box_mesh((2, 0, 0), (3, 1, 1)))
    lab = face_islands(m.F, len(m.V))
    assert len(set(lab)) == 2 and len(set(lab[:12])) == 1
    assert boundary_edge_count(m.F) == 0
    assert boundary_edge_count(m.F[:-1]) == 3
    assert isolated_face_fraction(np.arange(30).reshape(-1, 3)) == 1.0


def test_band_moments_exact_and_triangulation_independent():
    m = box_mesh((0, 0, 0), (2, 1, 4))
    area, cen = band_moments(m, 2, hi=1.0)
    # below z = 1: bottom face (2) + four side strips of height 1 (2*2*1 + 2*1*1 = 6)
    assert math.isclose(area, 8.0) and np.allclose(cen[:2], [1, 0.5])
    total, c2 = band_moments(m, 2)
    assert math.isclose(total, m.area) and np.allclose(c2, [1, 0.5, 2])


def test_surface_covariance_is_triangulation_independent():
    a = box_mesh((-2, -1, 0), (2, 1, 1))
    b = Mesh(a.V, a.F[:, ::-1])  # same surface, flipped winding
    assert np.allclose(a.surface_covariance()[1], b.surface_covariance()[1])
    ax = classify.horizontal_axes(a)
    assert abs(ax[0, 0]) == pytest.approx(1.0)


def test_symmetry_error_detects_asymmetry():
    sym = merge(box_mesh((-1, -2, 0), (1, 2, 1)), box_mesh((-0.2, -0.5, 1), (0.2, 0.5, 1.5)))
    asym = merge(box_mesh((-1, -2, 0), (1, 2, 1)), box_mesh((0.4, -0.5, 1), (0.9, 0.5, 2.0)))
    assert frame.symmetry_error(sym) < 0.01 < 0.05 < frame.symmetry_error(asym)


def test_rotation_to_front():
    for ang in np.linspace(0, 2 * np.pi, 9):
        f = np.array([np.cos(ang), np.sin(ang)])
        R = frame.rotation_to_front(f)
        assert np.allclose(R[:2, :2] @ f, [0, -1], atol=1e-12)


@pytest.mark.parametrize("feat,family", [
    ({"L": 4.5, "W": 2.0, "H": 1.4, "w_l": 0.44, "h_l": 0.31, "coverage": 0.04, "contacts": 4}, "wheeled"),
    ({"L": 8.0, "W": 3.8, "H": 2.0, "w_l": 0.47, "h_l": 0.25, "coverage": 0.86, "contacts": 2}, "tracked"),
    ({"L": 0.7, "W": 0.7, "H": 0.27, "w_l": 1.0, "h_l": 0.38, "coverage": 0.1, "contacts": 4}, "rotor"),
    ({"L": 1.0, "W": 1.0, "H": 1.0, "w_l": 1.0, "h_l": 1.0, "coverage": 0.01, "contacts": 1}, "unknown"),
    ({"L": 0.5, "W": 0.5, "H": 1.0, "w_l": 1.0, "h_l": 2.0, "coverage": 0.1, "contacts": 4}, "unknown"),
])
def test_classifier_rules(feat, family):
    got, conf = classify.classify(feat)
    assert got == family and (conf >= classify.CONFIDENCE_THRESHOLD) == (family != "unknown")


def test_naming_regex():
    ok = ["Car_Body", "Car_Wheel_FL", "Truck_Wheel_M1R", "Quad_Rotor_RR", "Hex_Rotor_06", "Tank_Barrel"]
    bad = ["Car_Mesh_001", "car_Body", "Car_Wheel_L", "Car_Wheel_FX", "Car Body"]
    assert all(naming.NAME_RE.match(n) for n in ok)
    assert not any(naming.NAME_RE.match(n) for n in bad)


def test_rotor_numbering_starts_front_and_goes_left():
    parts, roles = [], []
    for k in range(6):
        a = math.radians(30 + 60 * k)
        x, y = 0.4 * math.sin(a), -0.4 * math.cos(a)
        parts.append(box_mesh((x - 0.1, y - 0.1, 0.9), (x + 0.1, y + 0.1, 0.91)))
        roles.append("rotor")
    names, _ = naming.names("Hex", "rotor", parts, roles)
    assert names == [f"Hex_Rotor_{k + 1:02d}" for k in range(6)]


def test_left_is_positive_x():
    wheels = [box_mesh((sx - 0.1, sy - 0.3, 0), (sx + 0.1, sy + 0.3, 0.6)) for sx, sy in
              ((1, -1.5), (-1, -1.5), (1, 1.5), (-1, 1.5))]
    names, _ = naming.names("Car", "wheeled", wheels, ["wheel"] * 4)
    assert names == ["Car_Wheel_FL", "Car_Wheel_FR", "Car_Wheel_RL", "Car_Wheel_RR"]


def test_region_assignment_first_match_wins():
    pts = np.array([[0, 0, 0], [0.5, 0, 0], [5, 5, 5]], float)
    regs = [{"type": "cylinder", "center": [0, 0, 0], "axis": [1, 0, 0], "radius": 0.2, "half_length": 0.1},
            {"type": "box", "min": [-1, -1, -1], "max": [1, 1, 1]}]
    assert regions.assign(pts, regs).tolist() == [1, 2, 0]
