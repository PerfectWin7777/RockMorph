"""Monte Carlo uncertainty of the Iat (core/indices/iat_uncertainty.py)."""

import math

import numpy as np
import pytest

from core.indices.iat_uncertainty import classify_array, iat_uncertainty
from core.indices.multicriteria import (
    IAT_CLASSIFICATION, class_scores, default_component_scheme, relative_active_tectonics,
)
from core.indices.spec import Classification, rules

INF = float("inf")
SCHEMES = {k: default_component_scheme(k) for k in ("SL", "AF", "HI", "VF", "Bs")}


def phi(x):
    """Standard normal cumulative distribution."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


# ---------------------------------------------------------------------------
# Vectorised classification
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["SL", "AF", "HI", "VF", "Bs"])
def test_classify_array_matches_scalar_classification(key):
    rng = np.random.default_rng(3)
    scheme = SCHEMES[key]
    bounds = [r.lower for r in scheme.rules if math.isfinite(r.lower)]
    values = list(rng.uniform(-5, 1200, 300)) + bounds + [b + 50.0 for b in bounds] + [math.nan]
    expected = class_scores(values, scheme)
    got = classify_array(np.array(values), scheme)
    np.testing.assert_array_equal(np.isnan(got), np.isnan(expected))
    np.testing.assert_array_equal(got[~np.isnan(got)], expected[~np.isnan(expected)])


def test_classify_array_last_finite_bound_is_inclusive():
    scheme = Classification("t", "t", "a", "r", rules((0.0, 1.0, "a", 1), (1.0, 2.0, "b", 2)))
    got = classify_array(np.array([[-0.1, 0.0, 1.0], [2.0, 2.1, math.nan]]), scheme)
    expected = np.array([[math.nan, 1, 2], [2, math.nan, math.nan]])
    np.testing.assert_array_equal(np.isnan(got), np.isnan(expected))
    assert got[0, 1] == 1 and got[0, 2] == 2 and got[1, 0] == 2


# ---------------------------------------------------------------------------
# Monte Carlo
# ---------------------------------------------------------------------------

def basins():
    """Three basins: very active, borderline and quiet."""
    return {
        "SL": [900.0, 500.0, 120.0],
        "AF": [75.0, 57.0, 51.0],
        "HI": [0.62, 0.45, 0.30],
        "VF": [0.2, 1.0, 2.5],
        "Bs": [5.0, 3.5, 1.5],
    }


def test_zero_error_reproduces_the_deterministic_iat():
    values = basins()
    result = iat_uncertainty(values, SCHEMES, relative_error=0.0, draws=50)
    scores = {k: class_scores(v, SCHEMES[k]) for k, v in values.items()}
    reference = relative_active_tectonics(scores)
    np.testing.assert_allclose(result.score_low, reference.score)
    np.testing.assert_allclose(result.score_high, reference.score)
    np.testing.assert_array_equal(result.reference_class, reference.class_number)
    np.testing.assert_allclose(result.class_stability, 1.0)
    for flips in result.component_flip.values():
        np.testing.assert_allclose(flips, 0.0)
    np.testing.assert_allclose(result.class_probability.sum(axis=1), 1.0)


def test_basins_far_from_bounds_keep_their_class():
    result = iat_uncertainty(basins(), SCHEMES, relative_error=0.05, draws=2000)
    assert result.reference_class[0] == 1 and result.reference_class[2] == 4
    assert result.class_stability[0] == 1.0
    assert result.class_stability[2] == 1.0


def test_class_probabilities_match_the_normal_distribution():
    # One component, HI = 0.45 with a 10 % error (σ = 0.045): the class score
    # is 1 above 0.5, 3 below 0.4 and 2 in between, so the Iat class is
    # 1, 4 or 3 with probabilities 1 − Φ(0.05/0.045), Φ(−0.05/0.045) and
    # the rest.
    result = iat_uncertainty({"HI": [0.45]}, {"HI": SCHEMES["HI"]}, relative_error=0.10,
                             draws=40000, seed=11)
    tail = 1.0 - phi(0.05 / 0.045)
    probability = dict(zip(result.class_numbers, result.class_probability[0]))
    assert probability[1] == pytest.approx(tail, abs=0.01)
    assert probability[4] == pytest.approx(tail, abs=0.01)
    assert probability[3] == pytest.approx(1.0 - 2.0 * tail, abs=0.01)
    assert probability[2] == 0.0
    assert result.reference_class[0] == 3
    assert result.class_stability[0] == pytest.approx(1.0 - 2.0 * tail, abs=0.01)
    assert result.component_flip["HI"][0] == pytest.approx(2.0 * tail, abs=0.01)


def test_asymmetry_error_is_applied_before_the_deviation_from_50():
    # AF = 57 sits on the 7-point bound of |AF − 50|: half the draws fall on
    # each side. AF = 50 is perfectly symmetric and stays in class 3.
    result = iat_uncertainty({"AF": [57.0, 50.0]}, {"AF": SCHEMES["AF"]},
                             relative_error=0.02, draws=20000, seed=5)
    assert result.component_flip["AF"][0] == pytest.approx(0.5, abs=0.02)
    assert result.component_flip["AF"][1] == 0.0


def test_interval_contains_reference_and_widens_with_error():
    values = basins()
    narrow = iat_uncertainty(values, SCHEMES, relative_error=0.05, draws=3000, seed=2)
    wide = iat_uncertainty(values, SCHEMES, relative_error=0.30, draws=3000, seed=2)
    reference = relative_active_tectonics({k: class_scores(v, SCHEMES[k]) for k, v in values.items()})
    assert np.all(narrow.score_low <= reference.score + 1e-12)
    assert np.all(narrow.score_high >= reference.score - 1e-12)
    assert (wide.score_high - wide.score_low)[1] > (narrow.score_high - narrow.score_low)[1]
    assert wide.class_stability[1] < narrow.class_stability[1]


def test_score_components_are_fixed_and_missing_values_respected():
    values = {"SL": [900.0, None], "SL_score": [3.0, 2.0]}
    schemes = {"SL": SCHEMES["SL"], "SL_score": None}
    result = iat_uncertainty(values, schemes, relative_error=0.5, draws=500)
    assert np.isnan(result.component_flip["SL"][1])
    np.testing.assert_allclose(result.component_flip["SL_score"], 0.0)
    # Basin 2 has only the fixed score 2: its Iat is exactly 2 in every draw.
    assert result.score_low[1] == result.score_high[1] == 2.0
    strict = iat_uncertainty(values, schemes, draws=10, min_components=2)
    assert np.isnan(strict.score_median[1]) and np.all(np.isnan(strict.class_probability[1]))
    assert np.isnan(strict.reference_class[1]) and np.isnan(strict.class_stability[1])


def test_same_seed_same_result_and_per_component_errors():
    values = basins()
    a = iat_uncertainty(values, SCHEMES, draws=300, seed=7)
    b = iat_uncertainty(values, SCHEMES, draws=300, seed=7)
    np.testing.assert_array_equal(a.class_probability, b.class_probability)
    only_hi = iat_uncertainty(values, SCHEMES, relative_error=0.0, errors={"HI": 0.2}, draws=300)
    assert only_hi.relative_errors["HI"] == 0.2 and only_hi.relative_errors["SL"] == 0.0
    np.testing.assert_allclose(only_hi.component_flip["SL"], 0.0)
    assert only_hi.component_flip["HI"][1] > 0.0


def test_bad_settings_raise():
    with pytest.raises(ValueError):
        iat_uncertainty({}, {})
    with pytest.raises(ValueError):
        iat_uncertainty({"SL": [1.0]}, {})
    with pytest.raises(ValueError):
        iat_uncertainty({"SL": [1.0], "HI": [0.4, 0.5]}, {"SL": None, "HI": None})
    with pytest.raises(ValueError):
        iat_uncertainty({"SL": [1.0]}, {"SL": None}, draws=0)
    with pytest.raises(ValueError):
        iat_uncertainty({"SL": [1.0]}, {"SL": None}, relative_error=-0.1)
