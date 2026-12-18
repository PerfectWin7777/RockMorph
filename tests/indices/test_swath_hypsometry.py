"""
tests/indices/test_swath_hypsometry.py

Unit tests of the transverse hypsometric indices of swath profiles
(core/indices/profiles.py): THi and its enhanced form THi* (Pérez-Peña et
al., 2017). Reference values are worked out by hand from the published
equations.

Authors: RockMorph contributors / Tony
"""

import math

import numpy as np

from core.indices.profiles import transverse_hypsometric_index


def test_full_relief_station_keeps_its_hypsometry():
    # At the station of maximum relief the weight is 1: THi = HI.
    thi = transverse_hypsometric_index([0.8, 0.3], [400.0, 400.0])
    assert np.allclose(thi, [0.8, 0.3])


def test_relief_weight_pulls_towards_half():
    # Relief = max / e gives the weight 0.2 * ln(1/e) + 1 = 0.8.
    relief = [1000.0, 1000.0 / math.e]
    thi = transverse_hypsometric_index([0.5, 0.8], relief)
    assert math.isclose(thi[1], (0.8 - 0.5) * 0.8 + 0.5, rel_tol=1e-12)


def test_enhanced_index_rescales_hypsometry_first():
    # THi*: HI* = (HI - 0.2) / 0.6, then the same relief weight.
    relief = [1000.0, 1000.0 / math.e]
    star = transverse_hypsometric_index([0.8, 0.8], relief, enhanced=True)
    assert math.isclose(star[0], 1.0, rel_tol=1e-12)
    assert math.isclose(star[1], (1.0 - 0.5) * 0.8 + 0.5, rel_tol=1e-12)


def test_flat_and_missing_stations():
    # A weight that would turn negative (relief below max * e^-5) is
    # clipped to zero: the station reads 0.5, i.e. no signal. Missing
    # values (None or NaN) stay missing.
    relief = [1000.0, 1000.0 * math.exp(-10), 0.0, None, 500.0]
    hi = [0.9, 0.9, 0.9, 0.7, float("nan")]
    thi = transverse_hypsometric_index(hi, relief)
    assert math.isclose(thi[1], 0.5)
    assert math.isclose(thi[2], 0.5)
    assert np.isnan(thi[3]) and np.isnan(thi[4])


def test_no_relief_at_all_gives_missing_values():
    thi = transverse_hypsometric_index([0.5, 0.5], [0.0, 0.0])
    assert np.all(np.isnan(thi))
