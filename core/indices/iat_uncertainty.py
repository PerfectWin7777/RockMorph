"""
core/indices/iat_uncertainty.py

Uncertainty of the relative active tectonics index (Iat) by Monte Carlo.

The Iat of El Hamdouni et al. (2008) bins each component index into classes
and averages the class scores. A value that sits close to a class bound can
change class with a small measurement error, and so can the Iat class of the
basin. Neither the original paper nor GSV-Studio quantify this; here every
component value is perturbed, re-classified and the Iat recomputed, draw after
draw, which gives:

* a 95 % interval of the Iat score of each basin;
* the probability of each Iat class (how often the basin lands in it);
* the probability that the basin keeps the class computed from the measured
  values (its *class stability*);
* for each component, the share of draws in which its class score differs
  from the measured one, which tells which index drives the instability.

Error model
-----------
Each component value ``v`` receives an independent Gaussian error of
standard deviation ``e·|v|`` where ``e`` is a relative error (10 % by default,
editable per component). A relative error is used because the components
have different units (SL in metres, AF in percent, HI, Vf and Bs
dimensionless) and their errors grow with the quantity measured (a longer
basin, a higher relief). The asymmetry factor is classified on |AF − 50|, so
its error is applied to AF itself, before that transform, as the user
measured it. Components whose values are already class scores are not
perturbed. The draws are independent between components and basins: errors
of indices derived from the same DEM are in reality partly correlated, which
this simple model does not try to represent (see doc/07).

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence

import numpy as np  # type: ignore

from .multicriteria import IAT_CLASSIFICATION, class_scores, relative_active_tectonics
from .spec import VALUE_TRANSFORMS, Classification

QUANTILES = (2.5, 50.0, 97.5)
"""Percentiles reported for the Iat score (95 % interval and median)."""


def classify_array(values: np.ndarray, classification: Classification) -> np.ndarray:
    """
    Class score of every element of ``values`` (any shape), NaN where none.

    Vectorised twin of ``Classification.classify``: same optional transform,
    same rule order, lower bound inclusive and upper bound exclusive except
    for a finite upper bound of the last rule, which is inclusive.
    """
    values = np.asarray(values, dtype=float)
    if classification.transform:
        transform = np.vectorize(VALUE_TRANSFORMS[classification.transform], otypes=[float])
        work = transform(values) if values.size else values
    else:
        work = values
    out = np.full(values.shape, np.nan)
    assigned = ~np.isfinite(work)
    rules = classification.rules
    for position, rule in enumerate(rules):
        is_last = position == len(rules) - 1
        with np.errstate(invalid="ignore"):
            above = work >= rule.lower
            if is_last and np.isfinite(rule.upper):
                below = work <= rule.upper
            else:
                below = work < rule.upper
        hit = above & below & ~assigned
        if rule.score is not None:
            out[hit] = float(rule.score)
        assigned |= hit
    return out


@dataclass
class IatUncertainty:
    """
    Monte Carlo summary of the Iat, one entry per basin.

    score_low, score_median, score_high : percentiles 2.5, 50 and 97.5 of
        the Iat score over the draws (NaN when the basin has no Iat).
    class_numbers   : Iat class numbers, in the order of the final rules.
    class_probability: array (basins, classes): share of the draws that put
        the basin in each class (rows sum to 1 for basins with an Iat).
    reference_class : class from the measured values (NaN when none).
    class_stability : probability of the reference class.
    component_flip  : {component: share of draws whose class score differs
        from the measured one} (NaN where the measured score is missing).
    draws, relative_errors, seed : settings, returned for the run record.
    """

    score_low: np.ndarray
    score_median: np.ndarray
    score_high: np.ndarray
    class_numbers: List[int]
    class_probability: np.ndarray
    reference_class: np.ndarray
    class_stability: np.ndarray
    component_flip: Dict[str, np.ndarray]
    draws: int
    relative_errors: Dict[str, float] = field(default_factory=dict)
    seed: int = 0


def iat_uncertainty(values: Mapping[str, Sequence[Optional[float]]],
                    schemes: Mapping[str, Optional[Classification]],
                    *, relative_error: float = 0.10,
                    errors: Optional[Mapping[str, float]] = None,
                    draws: int = 1000,
                    final: Classification = IAT_CLASSIFICATION,
                    min_components: int = 1,
                    seed: int = 0) -> IatUncertainty:
    """
    Propagate a relative error on the component values to the Iat.

    Parameters
    ----------
    values         : {component: measured value per basin}; None or NaN for
                     a missing value.
    schemes        : {component: scored classification}, or None when the
                     values are already class scores (they are then kept
                     fixed, without error).
    relative_error : default relative standard deviation of every component
                     (0.10 = 10 % of the value).
    errors         : per-component overrides of ``relative_error``.
    draws          : number of Monte Carlo draws (≥ 1).
    final          : classification of the Iat score.
    min_components : basins with fewer scored components get no Iat, as in
                     ``relative_active_tectonics``.
    seed           : seed of the random generator (same seed, same result).

    Raises
    ------
    ValueError when no component is given, the columns differ in length, a
    scheme is missing for a component, draws < 1 or an error is negative.
    """
    names = list(values)
    if not names:
        raise ValueError("At least one component index is required.")
    missing = [n for n in names if n not in schemes]
    if missing:
        raise ValueError(f"No scheme given for: {', '.join(missing)}.")
    if draws < 1:
        raise ValueError("draws must be at least 1.")
    overrides = dict(errors or {})
    sigma = {n: float(overrides.get(n, relative_error)) for n in names}
    if any(s < 0 for s in sigma.values()):
        raise ValueError("Relative errors must be non-negative.")
    columns = {n: np.array([np.nan if v is None else float(v) for v in values[n]], dtype=float)
               for n in names}
    sizes = {c.size for c in columns.values()}
    if len(sizes) != 1:
        raise ValueError("All components must have one value per basin.")
    n_basins = sizes.pop()

    # Reference: the measured values, scored exactly as the Iat tool does.
    reference_scores = {}
    for n in names:
        scheme = schemes[n]
        reference_scores[n] = (class_scores(columns[n].tolist(), scheme) if scheme is not None
                               else np.where(np.isfinite(columns[n]), columns[n], np.nan))
    reference = relative_active_tectonics(reference_scores, final, min_components)

    rng = np.random.default_rng(seed)
    drawn_scores = {}
    component_flip = {}
    for n in names:
        scheme = schemes[n]
        base = columns[n]
        if scheme is None:
            drawn = np.broadcast_to(reference_scores[n], (draws, n_basins))
        else:
            noise = rng.standard_normal((draws, n_basins))
            perturbed = base[None, :] + noise * sigma[n] * np.abs(base)[None, :]
            drawn = classify_array(perturbed, scheme)
        drawn_scores[n] = drawn
        with np.errstate(invalid="ignore"):
            changed = (drawn != reference_scores[n][None, :]).mean(axis=0)
        component_flip[n] = np.where(np.isfinite(reference_scores[n]), changed, np.nan)

    stack = np.stack([drawn_scores[n] for n in names])            # (components, draws, basins)
    n_used = np.isfinite(stack).sum(axis=0)
    with np.errstate(invalid="ignore"):
        totals = np.nansum(stack, axis=0)
        score = np.where(n_used >= max(1, min_components), totals / np.maximum(n_used, 1), np.nan)
    classes = classify_array(score, final)                          # (draws, basins)

    has_iat = np.isfinite(reference.score)
    numbers = [int(r.score) for r in final.rules]
    probability = np.full((n_basins, len(numbers)), np.nan)
    for k, number in enumerate(numbers):
        probability[:, k] = np.where(has_iat, (classes == number).mean(axis=0), np.nan)

    low = np.full(n_basins, np.nan)
    median = np.full(n_basins, np.nan)
    high = np.full(n_basins, np.nan)
    if has_iat.any():
        p = np.nanpercentile(score[:, has_iat], QUANTILES, axis=0)
        low[has_iat], median[has_iat], high[has_iat] = p
    stability = np.full(n_basins, np.nan)
    for i in np.flatnonzero(has_iat & np.isfinite(reference.class_number)):
        stability[i] = probability[i, numbers.index(int(reference.class_number[i]))]
    return IatUncertainty(low, median, high, numbers, probability,
                          reference.class_number.copy(), stability, component_flip,
                          int(draws), sigma, int(seed))
