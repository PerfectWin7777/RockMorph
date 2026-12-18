"""
core/indices/uncertainty.py

Monte Carlo uncertainty of a river profile analysis.

Each draw adds to the sampled profile a vertical DEM error that is Gaussian,
of standard deviation σ, and correlated along the channel as a first-order
autoregressive process: two points Δd apart have correlation exp(−Δd / L).
The analysis is then run again on the noisy profile:

* k_sn of every segment: least-squares slope of z on χ, times A0^θ
  (Perron & Royden, 2013), on fixed index bounds so that the draws are
  comparable;
* knickpoints: ``segment_breakpoints`` on the χ–z plot, as in the fluvial
  engine;
* best concavity: the θ that makes χ–z the most linear (Perron & Royden,
  2013), computed for every draw and every θ at once.

χ depends only on distance and drainage area, not on elevation, so it is
computed once. The 2.5 %, 50 % and 97.5 % quantiles of the draws give
95 % intervals. One generator, seeded, draws every error: the same settings
and seed give the same result.

Correlated DEM error follows the practice of DEM uncertainty studies
(Hunter, G. J. & Goodchild, M. F., 1997. Modeling the uncertainty of slope
and aspect estimates derived from spatial databases. Geographical Analysis
29(1), 35–49. doi:10.1111/j.1538-4632.1997.tb00944.x).

Ported from GSV-Studio (engine/gsv-profiles/src/uncertainty.rs, same author).

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np  # type: ignore

from .profiles import chi_coordinate, segment_breakpoints

#: Quantiles of the 95 % interval and of the median.
QUANTILES = (2.5, 50.0, 97.5)

#: Candidate concavities of the best-θ search (same grid as ``best_concavity``).
DEFAULT_THETAS = np.round(np.arange(0.10, 0.901, 0.01), 2)


def correlated_error(distance: np.ndarray, sigma: float, correlation_length: float,
                     draws: int, rng: np.random.Generator) -> np.ndarray:
    """
    Vertical DEM error along a channel, for ``draws`` draws.

    First-order autoregressive process along ``distance``:
    ``e[i] = ρ·e[i−1] + √(1 − ρ²)·σ·N(0, 1)`` with ``ρ = exp(−Δd / L)``, so
    every point keeps variance σ² and two points Δd apart have correlation
    exp(−Δd / L). ``L = 0`` gives independent errors.

    Parameters
    ----------
    distance           : distance along the channel (m), ordered.
    sigma              : standard deviation of the vertical error (m), ≥ 0.
    correlation_length : correlation length L (m), ≥ 0.
    draws              : number of draws.
    rng                : NumPy generator (seeded by the caller).

    Returns
    -------
    Array (draws, n) of errors in metres.
    """
    distance = np.asarray(distance, dtype=np.float64)
    n = distance.size
    error = np.zeros((draws, n))
    if sigma <= 0.0 or n == 0 or draws <= 0:
        return error
    shocks = rng.standard_normal((draws, n))
    if correlation_length > 0.0:
        rho = np.exp(-np.abs(np.diff(distance)) / correlation_length)
    else:
        rho = np.zeros(max(n - 1, 0))
    error[:, 0] = sigma * shocks[:, 0]
    innovation = np.sqrt(1.0 - rho ** 2) * sigma
    for i in range(1, n):
        error[:, i] = rho[i - 1] * error[:, i - 1] + innovation[i - 1] * shocks[:, i]
    return error


def interval(values: np.ndarray) -> Tuple[float, float, float]:
    """
    2.5 %, 50 % and 97.5 % quantiles of the finite values (NaN if none).

    Quantiles use linear interpolation between order statistics (NumPy's
    default), like GSV-Studio.
    """
    values = np.asarray(values, dtype=np.float64)
    values = values[np.isfinite(values)]
    if values.size == 0:
        return (float("nan"),) * 3
    low, median, high = np.percentile(values, QUANTILES)
    return float(low), float(median), float(high)


def _interval_dict(values: np.ndarray) -> Dict[str, float]:
    low, median, high = interval(values)
    return {"low": low, "median": median, "high": high}


def concavity_r2(distance: np.ndarray, area: np.ndarray, elevations: np.ndarray,
                 thetas: np.ndarray, reference_area: float = 1.0) -> np.ndarray:
    """
    R² of the χ–z regression for every draw and every candidate θ.

    For an ordinary least-squares line, R² equals the squared correlation of
    χ and z, so all draws and all θ are computed with two matrix products.
    The result matches ``profiles.best_concavity`` draw by draw (Perron &
    Royden, 2013, sec. 4).

    Parameters
    ----------
    distance, area : aligned arrays (n,), source → outlet.
    elevations     : array (draws, n).
    thetas         : candidate concavities (t,).
    reference_area : A0 of the χ integral (m²).

    Returns
    -------
    Array (draws, t); NaN where χ or z has no spread.
    """
    chi = np.vstack([chi_coordinate(distance, area, float(t), reference_area) for t in thetas])
    chi_c = chi - chi.mean(axis=1, keepdims=True)
    z_c = elevations - elevations.mean(axis=1, keepdims=True)
    covariance = z_c @ chi_c.T
    variance = np.outer(np.sum(z_c ** 2, axis=1), np.sum(chi_c ** 2, axis=1))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(variance > 0.0, covariance ** 2 / variance, np.nan)


def _segment_slopes(chi: np.ndarray, elevations: np.ndarray, start: int, end: int) -> np.ndarray:
    """Least-squares slope of z on χ over [start, end], for every draw."""
    x = chi[start:end + 1]
    y = elevations[:, start:end + 1]
    x_c = x - x.mean()
    spread = float(np.sum(x_c ** 2))
    if x.size < 3 or spread <= 1e-12:
        return np.full(elevations.shape[0], np.nan)
    return (y - y.mean(axis=1, keepdims=True)) @ x_c / spread


def river_uncertainty(distance: np.ndarray, elevation: np.ndarray, area: np.ndarray, *,
                      theta_ref: float = 0.45, a0: float = 1.0,
                      segments: Optional[Sequence[Tuple[int, int]]] = None,
                      reference_knickpoints: Sequence[int] = (),
                      max_knickpoints: int = 3, min_segment_points: int = 8,
                      draws: int = 500, elevation_error: float = 1.0,
                      correlation_length: float = 0.0,
                      thetas: Optional[np.ndarray] = None,
                      support_window: Optional[int] = None,
                      smoother: Optional[Callable[[np.ndarray], np.ndarray]] = None,
                      seed: int = 0) -> Dict[str, object]:
    """
    Monte Carlo intervals of a river profile analysis under DEM error.

    Parameters
    ----------
    distance, elevation, area : aligned arrays ordered source → outlet:
        distance from the source (m), elevation (m), drainage area (m²).
    theta_ref, a0       : reference concavity and A0 (m²) of χ and k_sn.
    segments            : index bounds (start, end) of the segments whose
                          k_sn is wanted; default the whole channel.
    reference_knickpoints : indices of the knickpoints of the base analysis.
    max_knickpoints, min_segment_points : settings of the knickpoint search
                          (``segment_breakpoints``), as in the fluvial engine.
    draws               : number of draws (> 0).
    elevation_error     : σ of the vertical DEM error (m), ≥ 0.
    correlation_length  : L of the error along the channel (m), ≥ 0.
    thetas              : candidate θ of the best concavity (default 0.10 … 0.90).
    support_window      : a reference knickpoint is supported by a draw that
                          finds one within this many points (default
                          ``min_segment_points // 2``).
    smoother            : optional function applied to each noisy profile
                          (the same smoothing as the base analysis).
    seed                : seed of the generator.

    Returns
    -------
    {"draws", "elevation_error", "correlation_length", "seed", "theta_ref", "a0",
     "segment_ksn": [{"start", "end", "low", "median", "high"}, ...],
     "knickpoint_frequency": share of draws with a knickpoint at each point,
     "knickpoint_support": share of draws that find each reference knickpoint,
     "knickpoint_position": per reference knickpoint, {"low", "median", "high"}
         distance (m) of the nearest break of each draw,
     "support_window": int,
     "theta_best": {"low", "median", "high"}, "theta_best_draws": [...]}

    Raises
    ------
    ValueError when the arrays differ in length, ``draws`` < 1 or a setting
    is negative.
    """
    distance = np.asarray(distance, dtype=np.float64)
    elevation = np.asarray(elevation, dtype=np.float64)
    area = np.asarray(area, dtype=np.float64)
    n = elevation.size
    if distance.size != n or area.size != n:
        raise ValueError("distance, elevation and area must have the same length")
    if draws < 1:
        raise ValueError("draws must be at least 1")
    if elevation_error < 0.0 or correlation_length < 0.0:
        raise ValueError("elevation error and correlation length must be ≥ 0")
    if thetas is None:
        thetas = DEFAULT_THETAS
    thetas = np.asarray(thetas, dtype=np.float64)
    if segments is None:
        segments = [(0, n - 1)]
    if support_window is None:
        support_window = max(min_segment_points // 2, 1)

    rng = np.random.default_rng(seed)
    noisy = elevation[None, :] + correlated_error(distance, elevation_error,
                                                  correlation_length, draws, rng)
    if smoother is not None:
        noisy = np.vstack([np.asarray(smoother(row), dtype=np.float64) for row in noisy])

    chi = chi_coordinate(distance, area, theta_ref, a0)
    scale = a0 ** theta_ref

    segment_ksn: List[Dict[str, float]] = []
    for start, end in segments:
        start, end = int(max(start, 0)), int(min(end, n - 1))
        slopes = np.abs(_segment_slopes(chi, noisy, start, end)) * scale
        segment_ksn.append({"start": start, "end": end, **_interval_dict(slopes)})

    finite = np.isfinite(chi)
    found: List[np.ndarray] = []
    frequency = np.zeros(n)
    for row in noisy:
        ok = finite & np.isfinite(row)
        index = np.flatnonzero(ok)
        breaks = segment_breakpoints(chi[ok], row[ok], int(max_knickpoints), int(min_segment_points))
        positions = np.array([index[b["index"]] for b in breaks], dtype=int)
        found.append(positions)
        frequency[positions] += 1.0
    frequency /= draws
    support = [
        float(np.mean([np.any(np.abs(p - int(r)) <= support_window) for p in found]))
        for r in reference_knickpoints
    ]
    # Where each reference knickpoint falls in the draws: distance of the
    # nearest break of every draw that has one, so a break found everywhere
    # but at a wandering position reads as such (low support, wide interval).
    position = []
    for r in reference_knickpoints:
        nearest = [distance[p[np.argmin(np.abs(p - int(r)))]] for p in found if p.size]
        position.append(_interval_dict(np.array(nearest, dtype=np.float64)))

    ok = np.isfinite(distance) & np.isfinite(area) & (area > 0) & np.all(np.isfinite(noisy), axis=0)
    theta_draws = np.full(draws, np.nan)
    if ok.sum() >= 3 and thetas.size:
        r2 = concavity_r2(distance[ok], area[ok], noisy[:, ok], thetas, a0)
        has_fit = np.any(np.isfinite(r2), axis=1)
        best = np.argmax(np.where(np.isfinite(r2), r2, -np.inf), axis=1)
        theta_draws = np.where(has_fit, thetas[best], np.nan)

    return {
        "draws": int(draws),
        "elevation_error": float(elevation_error),
        "correlation_length": float(correlation_length),
        "seed": int(seed),
        "theta_ref": float(theta_ref),
        "a0": float(a0),
        "segment_ksn": segment_ksn,
        "knickpoint_frequency": [float(v) for v in frequency],
        "knickpoint_support": support,
        "knickpoint_position": position,
        "support_window": int(support_window),
        "theta_best": _interval_dict(theta_draws),
        "theta_best_draws": [None if not np.isfinite(t) else float(t) for t in theta_draws],
    }
