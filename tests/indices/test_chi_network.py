"""Every channel of a basin in χ–z (core/indices/chi_network.py)."""

import math

import numpy as np
import pytest

from core.indices.chi_network import (
    extract_channel_network, network_best_concavity, network_chi,
)
from core.indices.flow import d8_receivers, flow_accumulation, priority_flood_fill


def _random_tree(n, seed=3):
    """Random channel tree ordered outlet-first, with D8-like steps and areas."""
    rng = np.random.default_rng(seed)
    parent = np.full(n, -1, dtype=np.int64)
    for k in range(1, n):
        parent[k] = rng.integers(0, k)
    step = np.where(parent >= 0, rng.choice([30.0, 30.0 * math.sqrt(2.0)], n), 0.0)
    area = np.full(n, 1.0e5)  # each cell's own hillslope contribution
    for k in range(n - 1, 0, -1):
        area[parent[k]] += area[k]
    return parent, step, area


def test_theta_zero_gives_distance_to_outlet():
    # Y network: outlet 0, trunk 0<-1<-2, tributary 1<-3.
    parent = np.array([-1, 0, 1, 1])
    step = np.array([0.0, 30.0, 30.0, 30.0 * math.sqrt(2.0)])
    area = np.array([4e6, 3e6, 1e6, 1e6])
    chi = network_chi(parent, step, area, theta=0.0)
    assert chi == pytest.approx([0.0, 30.0, 60.0, 30.0 + 30.0 * math.sqrt(2.0)])


def test_constant_area_gives_scaled_distance():
    parent = np.array([-1, 0, 1, 2])
    step = np.array([0.0, 10.0, 10.0, 10.0])
    area = np.full(4, 1.0e4)
    # (A0/A)^θ = (1/1e4)^0.5 = 0.01 on every cell.
    chi = network_chi(parent, step, area, theta=0.5, reference_area=1.0)
    assert chi == pytest.approx([0.0, 0.1, 0.2, 0.3])


def test_trapezoid_step_between_two_areas():
    parent = np.array([-1, 0])
    step = np.array([0.0, 100.0])
    area = np.array([4.0, 1.0])
    # 100 * ((1/1)^0.5 + (1/4)^0.5) / 2 = 75
    assert network_chi(parent, step, area, 0.5)[1] == pytest.approx(75.0)


def test_steady_state_network_recovers_its_concavity():
    parent, step, area = _random_tree(400)
    from core.indices.chi_network import ChannelNetwork
    chi = network_chi(parent, step, area, theta=0.55)
    network = ChannelNetwork(parent, step, area, 120.0 + 80.0 * chi, np.empty(0), np.empty(0))
    best = network_best_concavity(network)
    assert best["theta"] == pytest.approx(0.55)
    assert best["r2"] == pytest.approx(1.0)
    assert not best["at_bound"]


def test_extraction_on_a_v_valley_draining_south():
    # 41 x 21 cells: a valley along the central column, sloping to row 40.
    rows, cols, cell = 41, 21, 30.0
    r, c = np.indices((rows, cols))
    dem = 500.0 - 5.0 * r + 3.0 * np.abs(c - 10)
    mask = np.ones((rows, cols), dtype=bool)
    filled = priority_flood_fill(dem, mask)
    receiver = d8_receivers(filled, mask, cell)
    acc = flow_accumulation(filled, receiver, mask)
    network = extract_channel_network(filled, receiver, acc, mask, cell, threshold_m2=20 * cell * cell,
                                      geotransform=(0.0, cell, 0.0, rows * cell, 0.0, -cell))
    assert network is not None
    # One outlet, parents first, every step one cell long, elevations rising upstream.
    assert np.count_nonzero(network.parent < 0) == 1 and network.parent[0] == -1
    linked = network.parent >= 0
    assert np.all(network.parent[linked] < np.nonzero(linked)[0])
    assert np.all(network.elevation_m[linked] > network.elevation_m[network.parent[linked]])
    chi = network_chi(network.parent, network.step_m, network.area_m2, 0.45)
    assert chi[0] == 0.0 and np.all(chi[linked] > chi[network.parent[linked]])
    # The outlet is the lowest cell of the valley axis.
    assert network.x[0] == pytest.approx(10.5 * cell) and network.y[0] == pytest.approx(0.5 * cell)


def test_cells_draining_elsewhere_are_dropped():
    # Two separate valleys: the bigger one holds the outlet, the other is left out.
    rows, cols, cell = 30, 21, 30.0
    r, c = np.indices((rows, cols))
    dem = 500.0 - 5.0 * r + 3.0 * np.minimum(np.abs(c - 4), np.abs(c - 15))
    dem[:, 10] = 900.0  # divide between the two valleys
    mask = np.ones((rows, cols), dtype=bool)
    mask[:12, :10] = False  # the west valley is shorter
    filled = priority_flood_fill(dem, mask)
    receiver = d8_receivers(filled, mask, cell)
    acc = flow_accumulation(filled, receiver, mask)
    network = extract_channel_network(filled, receiver, acc, mask, cell, threshold_m2=5 * cell * cell,
                                      geotransform=(0.0, cell, 0.0, rows * cell, 0.0, -cell))
    assert network is not None
    assert np.all(network.x > 10 * cell)


def test_no_channel_above_threshold():
    dem = np.add.outer(np.arange(5.0), np.arange(5.0))
    mask = np.ones_like(dem, dtype=bool)
    filled = priority_flood_fill(dem, mask)
    receiver = d8_receivers(filled, mask, 30.0)
    acc = flow_accumulation(filled, receiver, mask)
    assert extract_channel_network(filled, receiver, acc, mask, 30.0, threshold_m2=1e9) is None
