"""Monte Carlo uncertainty of a river profile analysis (core/indices/uncertainty.py)."""

import math

import numpy as np
import pytest

from core.indices.profiles import best_concavity, chi_coordinate, segment_breakpoints
from core.indices.uncertainty import (
    concavity_r2, correlated_error, interval, river_uncertainty,
)

A0 = 1.0e6


def synthetic(points, break_at, upper, lower, theta, spacing=30.0):
    """
    Profile ordered source → outlet whose χ–z plot is two straight lines.

    Area grows downstream; with χ built from ``theta`` and ``A0`` the profile
    has χ–z slope ``upper`` upstream of ``break_at`` and ``lower`` below, so
    the true segment k_sn are ``upper · A0^θ`` and ``lower · A0^θ``.
    """
    distance = np.arange(points) * spacing
    area = 1.0e5 + 4.0e4 * np.arange(points)
    chi = chi_coordinate(distance, area, theta, A0)
    z = np.zeros(points)
    for i in range(points - 2, -1, -1):
        steepness = upper if i < break_at else lower
        z[i] = z[i + 1] + steepness * (chi[i] - chi[i + 1])
    return distance, z, area


# ---------------------------------------------------------------------------
# Correlated DEM error
# ---------------------------------------------------------------------------

def test_no_error_gives_zeros():
    rng = np.random.default_rng(1)
    error = correlated_error(np.arange(10) * 30.0, 0.0, 100.0, 4, rng)
    assert error.shape == (4, 10)
    assert np.all(error == 0.0)


def test_uncorrelated_error_has_the_requested_spread():
    rng = np.random.default_rng(2)
    error = correlated_error(np.arange(2000) * 30.0, 3.0, 0.0, 50, rng)
    assert error.std() == pytest.approx(3.0, rel=0.02)
    lag = np.corrcoef(error[:, :-1].ravel(), error[:, 1:].ravel())[0, 1]
    assert abs(lag) < 0.01


def test_correlated_error_follows_the_exponential_correlation():
    # AR(1) along the channel: corr(e_i, e_i+1) = exp(−Δd / L), variance kept.
    rng = np.random.default_rng(3)
    spacing, length = 30.0, 120.0
    error = correlated_error(np.arange(2000) * spacing, 2.0, length, 50, rng)
    assert error.std() == pytest.approx(2.0, rel=0.03)
    lag = np.corrcoef(error[:, :-1].ravel(), error[:, 1:].ravel())[0, 1]
    assert lag == pytest.approx(math.exp(-spacing / length), abs=0.01)


def test_interval_ignores_nan():
    low, median, high = interval(np.array([np.nan, 1.0, 2.0, 3.0, np.nan]))
    assert median == 2.0 and low == pytest.approx(1.05) and high == pytest.approx(2.95)
    assert all(math.isnan(v) for v in interval(np.array([np.nan])))


# ---------------------------------------------------------------------------
# Best concavity, vectorised over draws
# ---------------------------------------------------------------------------

def test_vectorised_concavity_matches_best_concavity():
    distance, z, area = synthetic(250, 120, 0.12, 0.05, 0.5)
    noisy = z + np.random.default_rng(4).normal(0.0, 2.0, z.size)
    thetas = np.round(np.arange(0.10, 0.901, 0.01), 2)
    r2 = concavity_r2(distance, area, noisy[None, :], thetas, A0)
    reference = best_concavity(distance, area, noisy, A0, thetas)
    assert thetas[int(np.argmax(r2[0]))] == pytest.approx(reference["theta"])
    assert r2[0].max() == pytest.approx(reference["r2"], abs=1e-9)


# ---------------------------------------------------------------------------
# Monte Carlo of the whole analysis
# ---------------------------------------------------------------------------

def test_without_error_every_draw_is_the_reference_analysis():
    distance, z, area = synthetic(300, 150, 0.12, 0.03, 0.45)
    chi = chi_coordinate(distance, area, 0.45, A0)
    reference = [b["index"] for b in segment_breakpoints(chi, z, 3, 8)]
    assert reference
    result = river_uncertainty(
        distance, z, area, theta_ref=0.45, a0=A0, segments=[(0, 150), (150, 299)],
        reference_knickpoints=reference, draws=20, elevation_error=0.0,
        correlation_length=0.0, thetas=np.round(np.arange(0.30, 0.601, 0.05), 2), seed=7,
    )
    scale = A0 ** 0.45
    upper, lower = result["segment_ksn"]
    for segment, truth in ((upper, 0.12 * scale), (lower, 0.03 * scale)):
        assert segment["low"] == pytest.approx(truth, rel=1e-6)
        assert segment["high"] == pytest.approx(truth, rel=1e-6)
    assert result["knickpoint_support"] == [1.0] * len(reference)
    for index, position in zip(reference, result["knickpoint_position"]):
        assert position["low"] == position["high"] == distance[index]
    # every draw is the same profile, so every draw finds the same best θ
    assert result["theta_best"]["low"] == pytest.approx(result["theta_best"]["high"])


def test_error_gives_an_interval_that_contains_the_truth_and_widens():
    distance, z, area = synthetic(400, 0, 0.10, 0.10, 0.45)
    truth = 0.10 * A0 ** 0.45

    def width(sigma):
        result = river_uncertainty(
            distance, z, area, theta_ref=0.45, a0=A0, segments=[(0, 399)], draws=300,
            elevation_error=sigma, correlation_length=200.0, seed=11,
        )
        segment = result["segment_ksn"][0]
        assert segment["low"] <= truth <= segment["high"], (sigma, segment)
        return segment["high"] - segment["low"]

    narrow, wide = width(1.0), width(4.0)
    assert narrow > 0.0 and wide > 2.0 * narrow


def test_same_seed_same_result_other_seed_other_result():
    distance, z, area = synthetic(200, 100, 0.12, 0.04, 0.45)
    run = lambda seed: river_uncertainty(
        distance, z, area, theta_ref=0.45, a0=A0, segments=[(0, 199)], draws=50,
        elevation_error=2.0, correlation_length=90.0, seed=seed,
    )
    assert run(5)["segment_ksn"] == run(5)["segment_ksn"]
    assert run(5)["segment_ksn"] != run(6)["segment_ksn"]


def test_smoother_is_applied_to_every_draw():
    # A smoother that discards the noise makes every draw identical.
    distance, z, area = synthetic(200, 100, 0.12, 0.04, 0.45)
    result = river_uncertainty(
        distance, z, area, theta_ref=0.45, a0=A0, segments=[(0, 199)], draws=30,
        elevation_error=5.0, correlation_length=60.0, seed=1, smoother=lambda _noisy: z,
    )
    segment = result["segment_ksn"][0]
    assert segment["low"] == pytest.approx(segment["high"], rel=1e-12)


def test_knickpoint_frequency_peaks_at_a_strong_break():
    distance, z, area = synthetic(300, 150, 0.20, 0.03, 0.45)
    chi = chi_coordinate(distance, area, 0.45, A0)
    reference = [b["index"] for b in segment_breakpoints(chi, z, 1, 8)]
    result = river_uncertainty(
        distance, z, area, theta_ref=0.45, a0=A0, max_knickpoints=1,
        reference_knickpoints=reference, draws=100, elevation_error=1.0,
        correlation_length=60.0, seed=3,
    )
    frequency = np.array(result["knickpoint_frequency"])
    assert frequency.size == 300
    assert abs(int(np.argmax(frequency)) - reference[0]) <= result["support_window"]
    assert result["knickpoint_support"][0] > 0.9
    position = result["knickpoint_position"][0]
    assert position["low"] <= distance[reference[0]] <= position["high"]


def test_settings_are_returned_and_bad_input_is_refused():
    distance, z, area = synthetic(50, 25, 0.1, 0.05, 0.45)
    result = river_uncertainty(distance, z, area, draws=10, elevation_error=1.0,
                               correlation_length=30.0, seed=9)
    assert result["draws"] == 10 and result["elevation_error"] == 1.0
    assert result["correlation_length"] == 30.0 and result["seed"] == 9
    with pytest.raises(ValueError):
        river_uncertainty(distance, z[:-1], area, draws=10)
    with pytest.raises(ValueError):
        river_uncertainty(distance, z, area, draws=10, elevation_error=-1.0)
