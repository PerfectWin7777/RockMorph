"""
tests/indices/test_slope_area.py

Slope–area relation and the proposed channel-initiation area.

Authors: RockMorph contributors / Tony
"""

import numpy as np

from core.indices.slope_area import interval_slopes, receiver_slopes, slope_area_analysis


def two_regime_cells(break_m2=1.0e5, theta=0.45, n=200_000, noise=0.1, seed=3):
    """
    Cells whose slope grows slowly with area on hillslopes (S = c · A^0.1)
    and falls as S = ks · A^−θ in channels, the two laws meeting at
    ``break_m2``; log-normal noise on the slope.
    """
    rng = np.random.default_rng(seed)
    area = 10.0 ** rng.uniform(3.0, 8.0, n)
    ks = 0.2 * break_m2 ** theta
    c = 0.2 / break_m2 ** 0.1
    slope = np.where(area < break_m2, c * area ** 0.1, ks * area ** -theta)
    slope *= 10.0 ** rng.normal(0.0, noise, n)
    return area, slope, ks


def test_break_and_channel_law_are_recovered():
    area, slope, ks = two_regime_cells()
    result = slope_area_analysis(area, slope)
    assert result is not None
    assert abs(np.log10(result.threshold_m2) - 5.0) < 0.1      # within 26 %
    assert abs(result.concavity - 0.45) < 0.02
    assert abs(np.log10(result.steepness) - np.log10(ks)) < 0.1
    assert len(result.segments) == 2                         # BIC keeps two pieces
    assert abs(result.segments[0]["slope"] - 0.1) < 0.03
    assert result.channel_fit["r2"] > 0.99
    assert result.fluvial_clear
    assert (np.diff(result.bin_area_m2) > 0).all()
    assert (result.bin_slope_q25 <= result.bin_slope).all()
    assert (result.bin_slope <= result.bin_slope_q75).all()


def test_colluvial_plateau_three_regimes():
    """
    Steep fall on the smallest areas (divergent cells of a 30 m DEM), a
    colluvial plateau, then the channel law from 1 km²: the threshold is the
    start of the channel law, not the end of the first fall.
    """
    rng = np.random.default_rng(5)
    area = 10.0 ** rng.uniform(2.95, 8.0, 300_000)
    log_a = np.log10(area)
    plateau = 0.02
    log_s = np.where(log_a < 4.0, np.log10(plateau) - 0.6 * (log_a - 4.0),
                     np.where(log_a < 6.0, np.log10(plateau),
                              np.log10(plateau) - 0.5 * (log_a - 6.0)))
    slope = 10.0 ** (log_s + rng.normal(0.0, 0.1, area.size))
    result = slope_area_analysis(area, slope)
    assert len(result.segments) == 3
    assert abs(np.log10(result.breaks_m2[0]) - 4.0) < 0.15
    assert abs(np.log10(result.threshold_m2) - 6.0) < 0.15
    assert abs(result.concavity - 0.5) < 0.03
    assert result.fluvial_clear


def test_no_fluvial_regime_is_flagged():
    """A flat, noisy basin gives a threshold but says it is unreliable."""
    rng = np.random.default_rng(7)
    area = 10.0 ** rng.uniform(3.0, 8.0, 100_000)
    slope = 0.002 * 10.0 ** rng.normal(0.0, 0.4, area.size)
    result = slope_area_analysis(area, slope)
    assert result is not None
    assert not result.fluvial_clear


def test_single_power_law_gives_no_threshold():
    """
    Slope falling as one power law over the whole range (no hillslope
    regime resolved): the single line wins and no threshold is invented.
    """
    rng = np.random.default_rng(11)
    area = 10.0 ** rng.uniform(3.0, 8.0, 150_000)
    slope = 3.0 * area ** -0.35 * 10.0 ** rng.normal(0.0, 0.1, area.size)
    result = slope_area_analysis(area, slope)
    assert len(result.segments) == 1
    assert result.threshold_m2 is None and result.breaks_m2 == []
    assert abs(result.concavity - 0.35) < 0.02
    assert result.fluvial_clear


def test_rising_trunk_tail_is_not_the_channel_law():
    """
    Channel law from 1e3 to 1e7 m², then a slightly rising tail on the
    largest areas (a few trunk classes on an alluvial floor): the tail must
    not become the channel piece, as it did on a Bafia basin.
    """
    rng = np.random.default_rng(13)
    area = 10.0 ** rng.uniform(3.0, 8.3, 200_000)
    log_a = np.log10(area)
    log_s = np.where(log_a < 7.2, 0.5 - 0.35 * log_a, 0.5 - 0.35 * 7.2 + 0.15 * (log_a - 7.2))
    slope = 10.0 ** (log_s + rng.normal(0.0, 0.1, area.size))
    result = slope_area_analysis(area, slope)
    assert result.channel_fit["slope"] < 0
    assert abs(result.concavity - 0.35) < 0.05


def test_sparse_classes_are_dropped():
    area, slope, _ = two_regime_cells(n=20_000)
    # Three isolated cells at a huge area with a wild slope would pull the
    # channel line if their class were kept.
    area = np.concatenate([area, [5e9, 5.1e9, 5.2e9]])
    slope = np.concatenate([slope, [0.5, 0.5, 0.5]])
    result = slope_area_analysis(area, slope)
    assert result.bin_area_m2.max() < 1e9
    assert result.bin_count.min() >= 10
    assert abs(result.concavity - 0.45) < 0.03


def test_too_few_cells_or_no_area_spread():
    assert slope_area_analysis(np.full(30, 900.0), np.full(30, 0.1)) is None
    assert slope_area_analysis(np.full(5000, 900.0), np.full(5000, 0.1)) is None


def test_receiver_slopes():
    filled = np.array([[10.0, 9.0], [8.0, 7.0]])
    # 0 -> 3 (diagonal), 1 -> 3, 2 -> 3, 3 outlet
    receiver = np.array([3, 3, 3, -1])
    slope = receiver_slopes(filled, receiver, 10.0)
    assert np.isclose(slope[0], 3.0 / (10.0 * np.sqrt(2.0)))
    assert np.isclose(slope[1], 0.2)
    assert np.isclose(slope[2], 0.1)
    assert np.isnan(slope[3])


def test_interval_slopes_on_a_stepped_channel():
    """
    A straight channel of 30 m cells stored to the metre: the surface falls
    1 m every 5 cells. The one-cell slope is 0 on four cells out of five;
    the 1 m interval gives 1 / 150 everywhere it can be measured.
    """
    from core.indices.flow import basin_flow
    n = 40
    dem = np.full((3, n + 2), 1000.0)
    floor = 100.0 + np.floor(np.arange(n)[::-1] / 5.0)    # outlet at the east end
    dem[1, 1:-1] = floor
    dem[1, -1] = floor[-1] - 1.0                          # outside: the river continues
    mask = np.zeros(dem.shape, bool)
    mask[1, 1:-1] = True
    filled, receiver, _ = basin_flow(dem, mask, 30.0)
    slopes = interval_slopes(filled, receiver, mask, 30.0, drop_m=1.0)[mask.ravel()]
    measured = slopes[np.isfinite(slopes)]
    # The fill tilts each flat step by epsilons, so a reach that starts on a
    # step's lowest cell crosses the next step: slopes lie in [1/180, 1/150]
    # and most of them are exactly the step rate.
    assert measured.size >= n - 6
    assert np.all((measured >= 1 / 180 - 1e-9) & (measured <= 1 / 150 + 1e-6))
    assert np.isnan(slopes[-1])                           # the outlet cell
    one_cell = receiver_slopes(filled, receiver, 30.0)[mask.ravel()]
    assert np.nanmedian(one_cell) < 1e-6


def test_interval_equals_one_cell_slope_on_steep_ground():
    """Where one cell drops more than the interval, both slopes agree."""
    from core.indices.flow import basin_flow
    r, c = np.indices((20, 20), dtype=float)
    dem = 500.0 - 3.0 * c                                 # 0.1 m/m eastwards
    mask = np.zeros(dem.shape, bool)
    mask[2:18, 2:18] = True
    filled, receiver, _ = basin_flow(dem, mask, 30.0)
    inside = mask.ravel()
    a = interval_slopes(filled, receiver, mask, 30.0, drop_m=1.0)[inside]
    b = receiver_slopes(filled, receiver, 30.0)[inside]
    ok = np.isfinite(a)
    assert ok.sum() > 200
    assert np.allclose(a[ok], b[ok])
