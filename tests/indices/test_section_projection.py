"""
tests/indices/test_section_projection.py

Projected section: points near a profile line placed on its vertical plane.

Authors: RockMorph contributors / Tony
"""

import math

import numpy as np

from core.indices.section_projection import (densify_polyline, local_metric,
                                             project_onto_section)


def straight_line(length=1000.0, stations=11):
    xs = np.linspace(0.0, length, stations)
    return np.column_stack([xs, np.zeros_like(xs)]), xs.copy()


def test_points_on_a_straight_line():
    line, dist = straight_line()
    points = np.array([[250.0, 30.0], [600.0, -80.0], [900.0, 200.0], [1200.0, 0.0]])
    kept, along, offset = project_onto_section(points, line, dist, half_width_m=100.0)
    assert kept.tolist() == [0, 1]                   # 200 m away and beyond the end dropped
    assert np.allclose(along, [250.0, 600.0])
    assert np.allclose(offset, [30.0, -80.0])         # left of travel positive


def test_distance_follows_the_station_distances():
    """Ellipsoidal or reversed station distances are what the swath axis shows."""
    line, _ = straight_line()
    dist = np.linspace(5000.0, 6000.0, 11)            # profile starting at 5 km
    kept, along, _ = project_onto_section(np.array([[350.0, 10.0]]), line, dist, 50.0)
    assert np.allclose(along, [5350.0])


def test_outer_side_of_a_bend_is_kept():
    """
    Right-angle bend at (1000, 0): a point at (1030, -30) lies beyond both
    segments; GSV-Studio dropped it, here it sits at the vertex.
    """
    line = np.array([[0.0, 0.0], [1000.0, 0.0], [1000.0, 1000.0]])
    dist = np.array([0.0, 1000.0, 2000.0])
    kept, along, offset = project_onto_section(np.array([[1030.0, -30.0]]), line, dist, 100.0)
    assert kept.tolist() == [0]
    assert along[0] == 1000.0
    assert math.isclose(abs(offset[0]), math.hypot(30.0, 30.0))
    assert offset[0] < 0                              # outside of a left turn is on the right


def test_nearest_segment_wins():
    """A point near two parallel legs of a hairpin takes the nearer one."""
    line = np.array([[0.0, 0.0], [1000.0, 0.0], [1000.0, 100.0], [0.0, 100.0]])
    dist = np.array([0.0, 1000.0, 1100.0, 2100.0])
    kept, along, offset = project_onto_section(np.array([[400.0, 70.0]]), line, dist, 60.0)
    assert np.allclose(along, [1100.0 + 600.0])
    assert np.allclose(np.abs(offset), [30.0])


def test_empty_inputs():
    line, dist = straight_line()
    kept, along, offset = project_onto_section(np.zeros((0, 2)), line, dist, 10.0)
    assert kept.size == along.size == offset.size == 0


def test_local_metric_geographic():
    """One degree of latitude ≈ 111.2 km; one degree of longitude shrinks with cos φ."""
    xy = np.array([[11.0, 5.0], [11.0, 6.0], [12.0, 5.0]])
    m = local_metric(xy, (11.0, 5.0), geographic=True)
    assert np.allclose(m[0], [0.0, 0.0])
    assert abs(m[1, 1] - 111_195.0) < 5.0
    assert abs(m[2, 0] - 111_195.0 * math.cos(math.radians(5.0))) < 5.0
    projected = local_metric(xy, (11.0, 5.0), geographic=False)
    assert np.allclose(projected[1], [0.0, 1.0])


def test_densify_polyline():
    pts = densify_polyline(np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 25.0]]), 30.0)
    assert np.allclose(pts[0], [0.0, 0.0]) and np.allclose(pts[-1], [100.0, 25.0])
    steps = np.hypot(*np.diff(pts, axis=0).T)
    assert steps.max() <= 30.0 + 1e-9
    assert any(np.allclose(p, [100.0, 0.0]) for p in pts)   # vertices kept
