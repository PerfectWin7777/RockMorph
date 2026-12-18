"""
core/indices/profiles.py

One-dimensional analyses of channel and valley profiles.

These functions turn arrays extracted by the context builder into the
quantities behind the profile-based indices:

* ``sl_reaches``          Hack's (1973) stream length-gradient index, reach by reach;
* ``ksn_reaches``         normalised channel steepness (Wobus et al., 2006);
* ``chi_coordinate``      chi transform (Perron & Royden, 2013);
* ``analyze_cross_profile`` valley floor width and divide heights for the
  Vf ratio (Bull & McFadden, 1977), ported from GSV-Studio;
* ``bilinear_sample``     raster sampling at arbitrary points;
* ``transverse_hypsometric_index`` THi and THi* of swath profiles
  (Pérez-Peña et al., 2017).

All profiles follow the context convention: ordered SOURCE -> OUTLET, with
``distance`` measured from the source.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import math
from typing import Dict, List, Mapping, Optional, Tuple

import numpy as np  # type: ignore

try:
    from scipy.ndimage import gaussian_filter1d  # type: ignore
except ImportError:  # SciPy ships with QGIS; keep a pure-NumPy fallback anyway.
    gaussian_filter1d = None


# ---------------------------------------------------------------------------
# Raster sampling
# ---------------------------------------------------------------------------

def bilinear_sample(grid: np.ndarray, geotransform: Tuple[float, ...],
                    xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """
    Bilinear interpolation of ``grid`` at map coordinates (xs, ys).

    The GDAL geotransform maps pixel *corners*; cell values belong to pixel
    *centres*, hence the 0.5 shift before interpolating. (GSV-Studio
    interpolated from corners, a half-pixel offset.) Points whose four
    surrounding centres are not all valid return NaN.
    """
    x0, dx, _, y0, _, dy = geotransform
    col = (np.asarray(xs, dtype=np.float64) - x0) / dx - 0.5
    row = (np.asarray(ys, dtype=np.float64) - y0) / dy - 0.5
    rows, cols = grid.shape
    c0 = np.floor(col).astype(np.int64)
    r0 = np.floor(row).astype(np.int64)
    inside = (c0 >= 0) & (r0 >= 0) & (c0 + 1 < cols) & (r0 + 1 < rows)
    result = np.full(col.shape, np.nan)
    if not np.any(inside):
        return result
    c0i, r0i = c0[inside], r0[inside]
    fx, fy = col[inside] - c0i, row[inside] - r0i
    z00 = grid[r0i, c0i]
    z01 = grid[r0i, c0i + 1]
    z10 = grid[r0i + 1, c0i]
    z11 = grid[r0i + 1, c0i + 1]
    value = (z00 * (1 - fx) * (1 - fy) + z01 * fx * (1 - fy)
             + z10 * (1 - fx) * fy + z11 * fx * fy)
    result[inside] = value  # NaN corners propagate to NaN automatically
    return result


def resample_profile(distance: np.ndarray, values: np.ndarray,
                     step: float) -> Tuple[np.ndarray, np.ndarray]:
    """Linear resampling of a profile at a regular ``step`` (metres)."""
    if distance.size < 2 or step <= 0:
        return distance.copy(), values.copy()
    regular = np.arange(0.0, float(distance[-1]) + 1e-9, step)
    if regular[-1] < distance[-1]:
        regular = np.append(regular, distance[-1])
    return regular, np.interp(regular, distance, values)


# ---------------------------------------------------------------------------
# Stream length-gradient index (Hack, 1973)
# ---------------------------------------------------------------------------

def sl_reaches(distance: np.ndarray, elevation: np.ndarray,
               reach_length: float) -> List[Dict[str, float]]:
    """
    SL index of consecutive reaches of length ``reach_length``.

    For a reach between distances d1 and d2 from the source (d2 > d1),
    ``SL = (H(d1) - H(d2)) / (d2 - d1) * L`` where L is the distance from the
    source to the reach midpoint (Hack, 1973). Elevations at reach ends are
    linearly interpolated on the profile.

    Reaches that rise downstream (DEM artefacts) are reported with SL = 0
    rather than a negative value, following GSV-Studio: a negative stream
    power has no physical meaning and would bias basin averages downwards.

    Why reaches and not pixels: RockMorph's fluvial tool sampled the profile
    every 0.3 pixel, so most consecutive points shared a pixel and the local
    gradient alternated between 0 and spikes. Hack defined SL over finite
    reaches, which is what this function does.
    """
    reaches: List[Dict[str, float]] = []
    if distance.size < 2 or reach_length <= 0:
        return reaches
    total = float(distance[-1])
    start = 0.0
    while start < total - 1e-9:
        end = min(start + reach_length, total)
        length = end - start
        if length < reach_length * 0.25 and reaches:
            break  # a last fragment shorter than a quarter reach is noise
        z_start = float(np.interp(start, distance, elevation))
        z_end = float(np.interp(end, distance, elevation))
        drop = max(z_start - z_end, 0.0)
        midpoint = start + length / 2.0
        gradient = drop / length if length > 0 else 0.0
        reaches.append({
            "start_m": start, "end_m": end, "mid_m": midpoint,
            "gradient": gradient, "sl": gradient * midpoint,
        })
        start = end
    return reaches


# ---------------------------------------------------------------------------
# Channel steepness and chi
# ---------------------------------------------------------------------------

def ksn_reaches(distance: np.ndarray, elevation: np.ndarray, area: np.ndarray,
                theta: float, reach_length: float,
                reference_area: float = 1.0) -> List[Dict[str, float]]:
    """
    Normalised steepness ``ksn = S * (A / A0)^theta`` on consecutive reaches.

    S is the mean gradient of the reach, A the geometric mean of the drainage
    areas at the reach ends (the log-midpoint used in slope-area analysis).
    Flat or rising reaches are *excluded* (GSV-Studio forced them to
    S = 1e-5, which biases ksn statistics towards zero).
    """
    out: List[Dict[str, float]] = []
    if distance.size < 2 or reach_length <= 0:
        return out
    total = float(distance[-1])
    start = 0.0
    while start < total - 1e-9:
        end = min(start + reach_length, total)
        length = end - start
        if length < reach_length * 0.25 and out:
            break
        z1 = float(np.interp(start, distance, elevation))
        z2 = float(np.interp(end, distance, elevation))
        a1 = float(np.interp(start, distance, area))
        a2 = float(np.interp(end, distance, area))
        slope = (z1 - z2) / length if length > 0 else 0.0
        if slope > 0 and a1 > 0 and a2 > 0:
            mean_area = math.sqrt(a1 * a2)
            out.append({
                "mid_m": start + length / 2.0, "slope": slope,
                "area_m2": mean_area,
                "ksn": slope * (mean_area / reference_area) ** theta,
            })
        start = end
    return out


def chi_coordinate(distance: np.ndarray, area: np.ndarray, theta: float,
                   reference_area: float = 1.0) -> np.ndarray:
    """
    Chi transform ``chi(x) = ∫ (A0 / A)^theta dx`` integrated from the outlet.

    Returned in the SAME order as the inputs (source -> outlet), so chi[i]
    pairs with elevation[i]; chi is 0 at the outlet and maximal at the source.
    (RockMorph's fluvial engine returned chi reversed relative to elevation;
    this function is the corrected form.)
    """
    if distance.size < 2:
        return np.zeros_like(distance, dtype=np.float64)
    reversed_distance = distance[-1] - distance[::-1]       # 0 at the outlet
    integrand = (reference_area / np.maximum(area[::-1], 1e-12)) ** theta
    chi_from_outlet = np.concatenate((
        [0.0],
        np.cumsum(0.5 * (integrand[1:] + integrand[:-1]) * np.diff(reversed_distance)),
    ))
    return chi_from_outlet[::-1]



def linear_fit(x: np.ndarray, y: np.ndarray) -> Optional[Dict[str, float]]:
    """
    Least-squares line ``y = slope · x + intercept`` with its R².

    NaNs are ignored. Returns None with fewer than three finite pairs or when
    ``x`` has no spread. R² is 1 − RSS/TSS (1 for a perfect line; 1 too when
    ``y`` is constant and the line fits it exactly).
    """
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3 or np.ptp(x[ok]) <= 1e-12:
        return None
    slope, intercept = np.polyfit(x[ok], y[ok], 1)
    residual = y[ok] - (slope * x[ok] + intercept)
    total = float(np.sum((y[ok] - y[ok].mean()) ** 2))
    rss = float(np.sum(residual ** 2))
    r2 = 1.0 - rss / total if total > 0 else (1.0 if rss < 1e-12 else 0.0)
    return {"slope": float(slope), "intercept": float(intercept), "r2": float(r2), "n": int(ok.sum())}


def best_concavity(distance: np.ndarray, area: np.ndarray, elevation: np.ndarray,
                   reference_area: float = 1.0, thetas: Optional[np.ndarray] = None) -> Dict[str, object]:
    """
    Concavity θ that makes the χ–z profile the most linear.

    For a channel in steady state, ``z = z_outlet + ksn · χ`` is a straight
    line only with the right reference concavity, so the θ that maximises
    the R² of the χ–z regression is the best estimate for that channel
    (Perron & Royden, 2013, sec. 4; same criterion as GSV-Studio's
    Rivers studio). Knickpoints lower the R² for every θ, so the estimate is
    most meaningful on profiles without strong transient breaks.

    Parameters
    ----------
    distance, area, elevation : aligned arrays ordered source → outlet.
    reference_area             : A0 of the χ integral (m²).
    thetas                     : candidate θ (default 0.10 … 0.90 by 0.01,
                                 the range of GSV-Studio's CONCAVITY_RANGE).

    Returns
    -------
    {"theta": best θ or None, "r2": its R², "scan": [[θ, R²], ...],
     "at_bound": True when the best θ is the first or last candidate — the
     R² keeps rising beyond the range, so θ is not constrained by this
     profile (typical of transient profiles with strong knickpoints).}
    """
    if thetas is None:
        thetas = np.round(np.arange(0.10, 0.901, 0.01), 2)
    distance = np.asarray(distance, dtype=np.float64)
    area = np.asarray(area, dtype=np.float64)
    elevation = np.asarray(elevation, dtype=np.float64)
    ok = np.isfinite(distance) & np.isfinite(area) & (area > 0) & np.isfinite(elevation)
    scan: List[List[float]] = []
    best_theta, best_r2 = None, -np.inf
    if ok.sum() >= 3:
        d, a, z = distance[ok], area[ok], elevation[ok]
        for theta in thetas:
            fit = linear_fit(chi_coordinate(d, a, float(theta), reference_area), z)
            if fit is None:
                continue
            scan.append([float(theta), round(fit["r2"], 5)])
            if fit["r2"] > best_r2:
                best_theta, best_r2 = float(theta), fit["r2"]
    at_bound = best_theta is not None and best_theta in (float(thetas[0]), float(thetas[-1]))
    return {"theta": best_theta, "r2": float(best_r2) if best_theta is not None else None,
            "scan": scan, "at_bound": bool(at_bound)}

# ---------------------------------------------------------------------------
# Valley cross-profile analysis (Vf)
# ---------------------------------------------------------------------------

def _smooth(values: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian smoothing (SciPy when present, NumPy convolution otherwise)."""
    if sigma <= 0.1 or values.size < max(5, int(3 * sigma)):
        return values.astype(np.float64)
    if gaussian_filter1d is not None:
        return gaussian_filter1d(values.astype(np.float64), sigma=sigma, mode="mirror")
    radius = int(math.ceil(3 * sigma))
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(values.astype(np.float64), radius, mode="reflect")
    return np.convolve(padded, kernel, mode="valid")


def _floor_limit_flat_slope(slope: np.ndarray, elevation: np.ndarray, start: int,
                            direction: int, channel_z: float,
                            params: Mapping[str, float]) -> int:
    """
    Valley-floor limit on one side: walk away from the channel while the
    terrain is flatter than ``max_flat_slope_deg``. The floor ends once
    ``consistency_points`` consecutive steeper points are met AND the terrain
    stands at least ``min_height_diff_m`` above the channel (GSV-Studio
    "maximum slope on flat floor" method).
    """
    max_flat = math.tan(math.radians(params["max_flat_slope_deg"]))
    need = max(1, int(params["consistency_points"]))
    min_rise = params["min_height_diff_m"]
    index = start
    last_flat = start
    steep_run = 0
    while 0 < index < slope.size - 1:
        nxt = index + direction
        if abs(slope[nxt]) <= max_flat:
            last_flat = nxt
            steep_run = 0
        else:
            steep_run += 1
            if steep_run >= need and abs(elevation[nxt] - channel_z) >= min_rise:
                return last_flat
        index = nxt
    return last_flat


def _floor_limit_footslope(slope: np.ndarray, elevation: np.ndarray,
                           distance: np.ndarray, start: int, direction: int,
                           params: Mapping[str, float]) -> int:
    """
    Valley-floor limit on one side by scoring candidate foot-of-slope points
    (GSV-Studio "foot of slope search"): +1 for a run of steep points above
    an adaptive threshold, +1 for a change of curvature sign, +0.5 for a
    height contrast with the channel. The first point scoring 2 wins.
    """
    basal = math.tan(math.radians(params["basal_slope_threshold_deg"]))
    need = max(1, int(params["consistency_points"]))
    min_rise = params["min_height_diff_m"]
    spacing = float(np.mean(np.diff(distance))) if distance.size > 1 else 1.0
    curvature = np.gradient(slope, spacing)
    magnitude = np.abs(slope)
    threshold = max(basal, float(magnitude.mean() + 0.5 * magnitude.std()))
    channel_z = elevation[start]
    best, best_score, steep_run = start, 0.0, 0
    for step in range(1, max(2, slope.size // 3)):
        index = start + step * direction
        if not 0 < index < slope.size - 1:
            break
        steep_run = steep_run + 1 if magnitude[index] > threshold else 0
        score = 0.0
        if steep_run >= need:
            score += 1.0
        if curvature[index - 1] * curvature[index + 1] < 0:
            score += 1.0
        if abs(elevation[index] - channel_z) > min_rise:
            score += 0.5
        if score > best_score:
            best, best_score = index, score
            if score >= 2.0:
                break
    # Enforce a minimum half-width so a single-pixel floor is not reported.
    min_half = params["min_half_width_m"]
    if abs(distance[best] - distance[start]) < min_half:
        for step in range(1, slope.size):
            index = start + step * direction
            if not 0 <= index < slope.size:
                break
            if abs(distance[index] - distance[start]) >= min_half:
                return index
    return best


def _divide_height(elevation: np.ndarray, side: np.ndarray, channel_z: float,
                   params: Mapping[str, float], toward_outside: bool) -> float:
    """
    Elevation of the valley divide (Eld or Erd) on one side.

    "percentile": a high percentile of the side elevations (robust to single
    high pixels). "shoulder": first break to gentle slope after a minimum rise
    above the channel, else the side maximum (GSV-Studio adaptive shoulder).
    """
    if side.size == 0:
        return float("nan")
    values = elevation[side]
    if params["divide_method"] == "percentile":
        return float(np.percentile(values, params["percentile"]))
    gradient = np.gradient(elevation)
    magnitude = np.abs(gradient[side])
    threshold = max(math.tan(math.radians(params["shoulder_min_slope_deg"])),
                    float(magnitude.std()) * params["shoulder_slope_factor"])
    ordered = side if toward_outside else side[::-1]
    candidates = [i for i in ordered
                  if elevation[i] - channel_z >= params["shoulder_min_rise_m"]
                  and abs(gradient[i]) < threshold]
    if candidates:
        return float(elevation[candidates[-1]])
    return float(values.max())


def analyze_cross_profile(distance: np.ndarray, elevation: np.ndarray,
                          channel_at: float,
                          params: Mapping[str, float]) -> Optional[Dict[str, float]]:
    """
    Measure valley-floor width (Vfw), channel elevation (Esc) and the two
    divide elevations (Eld, Erd) on one cross-profile.

    ``params`` keys: smoothing_sigma, floor_method ("flat_slope" |
    "footslope"), max_flat_slope_deg, basal_slope_threshold_deg,
    consistency_points, min_height_diff_m, min_half_width_m, divide_method
    ("percentile" | "shoulder"), percentile, shoulder_min_rise_m,
    shoulder_slope_factor, shoulder_min_slope_deg; optional channel_search_m
    (re-centring radius) and min_floor_width_m (resolution floor of Vfw).

    Returns a dict with vfw_m, esc_m, eld_m, erd_m, eh_mean_m and vf, or None
    when the profile is unusable (too short, flat, or both sides lower than
    the channel). Vf = Vfw / mean(Eld - Esc, Erd - Esc), which equals Bull &
    McFadden's 2·Vfw / [(Eld - Esc) + (Erd - Esc)].
    """
    valid = np.isfinite(elevation)
    if valid.sum() < 5:
        return None
    distance = distance[valid]
    smooth = _smooth(elevation[valid], params["smoothing_sigma"])
    spacing = float(np.mean(np.diff(distance))) if distance.size > 1 else 1.0
    slope = np.gradient(smooth, spacing)
    # The D8 trunk stream runs through cell centres, so the true valley
    # bottom may lie up to one cell away from ``channel_at``: re-centre on the
    # lowest smoothed point within ``channel_search_m``.
    search = float(params.get("channel_search_m", 0.0))
    near = np.nonzero(np.abs(distance - channel_at) <= search)[0]
    if near.size:
        centre = int(near[np.argmin(smooth[near])])
    else:
        centre = int(np.argmin(np.abs(distance - channel_at)))
    esc = float(smooth[centre])

    if params["floor_method"] == "footslope":
        left = _floor_limit_footslope(slope, smooth, distance, centre, -1, params)
        right = _floor_limit_footslope(slope, smooth, distance, centre, +1, params)
    else:
        left = _floor_limit_flat_slope(slope, smooth, centre, -1, esc, params)
        right = _floor_limit_flat_slope(slope, smooth, centre, +1, esc, params)
    left, right = min(left, right), max(left, right)
    # A floor narrower than the DEM resolution cannot be measured: report the
    # resolution itself instead of 0 (a spurious "perfect V").
    vfw = max(float(distance[right] - distance[left]),
              float(params.get("min_floor_width_m", 0.0)))

    left_side = np.arange(0, left)
    right_side = np.arange(right + 1, smooth.size)
    eld = _divide_height(smooth, left_side, esc, params, toward_outside=False)
    erd = _divide_height(smooth, right_side, esc, params, toward_outside=True)

    heights = [h - esc for h in (eld, erd) if math.isfinite(h) and h - esc > 0.01]
    if not heights:
        return None
    eh_mean = float(np.mean(heights))
    return {
        "vfw_m": vfw, "esc_m": esc, "eld_m": eld, "erd_m": erd,
        "eh_mean_m": eh_mean, "vf": vfw / eh_mean,
    }


# ---------------------------------------------------------------------------
# Piecewise-linear segmentation (knickpoints on chi-plots)
# ---------------------------------------------------------------------------

def _split_rss(x: np.ndarray, y: np.ndarray, min_points: int):
    """
    Residual sums of squares of the best two-line fit for every split.

    For a split at position j the left line is fitted on x[:j] and the right
    line on x[j:]. All splits are evaluated at once from cumulative sums
    (Σx, Σy, Σx², Σxy, Σy²), i.e. in O(n) instead of the O(n²) cost of one
    least-squares fit per candidate. Returns (positions, rss) or None when
    the segment is too short to hold two fits of ``min_points`` points.
    """
    n = x.size
    if n < 2 * min_points:
        return None
    cumulative = [np.concatenate(([0.0], np.cumsum(v)))
                  for v in (np.ones(n), x, y, x * x, x * y, y * y)]
    totals = [c[-1] for c in cumulative]
    positions = np.arange(min_points, n - min_points + 1)

    def rss(count, sx, sy, sxx, sxy, syy):
        with np.errstate(invalid="ignore", divide="ignore"):
            vx = sxx - sx * sx / count
            cxy = sxy - sx * sy / count
            vy = syy - sy * sy / count
            value = vy - np.where(vx > 1e-12, cxy * cxy / vx, 0.0)
        return np.maximum(value, 0.0)

    left = rss(*(c[positions] for c in cumulative))
    right = rss(*(t - c[positions] for t, c in zip(totals, cumulative)))
    return positions, left + right


def _line_rss(x: np.ndarray, y: np.ndarray) -> float:
    """RSS of one least-squares line (0 for fewer than 3 points)."""
    if x.size < 3:
        return 0.0
    coefficients = np.polyfit(x, y, 1)
    return float(np.sum((y - np.polyval(coefficients, x)) ** 2))


def segment_breakpoints(x: np.ndarray, y: np.ndarray, max_breaks: int,
                        min_points: int = 8) -> List[Dict[str, float]]:
    """
    Knickpoints as breaks of a piecewise-linear fit of y(x) (e.g. Z vs chi).

    Global greedy search: at each step the single split, among ALL current
    segments, that reduces the residual sum of squares the most is added,
    and only if it lowers the Bayesian information criterion
        BIC = n·ln(RSS/n) + p·ln(n),  p = 3k + 2 for k breaks
    (two line parameters per segment plus one position per break). The
    search stops at ``max_breaks`` or when BIC no longer improves, so a
    straight profile gets no knickpoint.

    This replaces RockMorph's former recursive split, which could return up
    to 2^k − 1 breaks, kept the breaks nearest the source rather than the
    strongest, and cost O(n²) per level (audit C7).

    Returns one dict per break, in increasing position:
    {"index": first point of the downstream segment, "gain": RSS reduction,
     "rank": 1 for the strongest break}.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = x.size
    if n < 2 * min_points or max_breaks < 1:
        return []
    segments = [(0, n)]
    rss_of = {(0, n): _line_rss(x, y)}
    total_rss = rss_of[(0, n)]

    def bic(rss_value: float, breaks: int) -> float:
        return n * math.log(max(rss_value, 1e-12) / n) + (3 * breaks + 2) * math.log(n)

    breaks: List[Dict[str, float]] = []
    current_bic = bic(total_rss, 0)
    while len(breaks) < max_breaks:
        best = None
        for start, stop in segments:
            found = _split_rss(x[start:stop], y[start:stop], min_points)
            if found is None:
                continue
            positions, rss_values = found
            k = int(np.argmin(rss_values))
            gain = rss_of[(start, stop)] - float(rss_values[k])
            if best is None or gain > best[0]:
                best = (gain, start, stop, start + int(positions[k]))
        if best is None or best[0] <= 0:
            break
        gain, start, stop, split = best
        new_rss = total_rss - gain
        new_bic = bic(new_rss, len(breaks) + 1)
        if new_bic >= current_bic:
            break
        segments.remove((start, stop))
        segments += [(start, split), (split, stop)]
        rss_of[(start, split)] = _line_rss(x[start:split], y[start:split])
        rss_of[(split, stop)] = _line_rss(x[split:stop], y[split:stop])
        total_rss, current_bic = new_rss, new_bic
        breaks.append({"index": split, "gain": gain})
    for rank, item in enumerate(sorted(breaks, key=lambda b: -b["gain"]), start=1):
        item["rank"] = rank
    return sorted(breaks, key=lambda b: b["index"])


# ---------------------------------------------------------------------------
# Swath profiles: transverse hypsometry
# ---------------------------------------------------------------------------

# Coefficient of the relief weight of Pérez-Peña et al. (2017). With it the
# weight 0.2 * ln(relief / max relief) + 1 falls to zero for a relief of
# max * e^-5 (0.7 % of the highest relief of the swath).
THI_WEIGHT_SLOPE = 0.2
# Rescaling of the enhanced index THi*: hypsometric integrals of real
# transversals mostly lie in [0.2, 0.8], which is stretched to [0, 1].
THI_STAR_OFFSET = 0.2
THI_STAR_SPAN = 0.6


def transverse_hypsometric_index(hypsometry, relief, enhanced: bool = False) -> np.ndarray:
    """Transverse hypsometric index THi (or THi*) of each swath station.

    Pérez-Peña, J. V., Al-Awabdeh, M., Azañón, J. M., Galve, J. P.,
    Booth-Rea, G., Notti, D. (2017). SwathProfiler and NProfiler: two new
    ArcGIS add-ins for the automatic extraction of swath and normalized
    river profiles. Computers & Geosciences 104, 135-150.
    doi:10.1016/j.cageo.2016.08.008

    For each transversal, HI = (mean - min) / (max - min) is weighted by its
    relief so that stations of low relief, whose HI is noise, move towards
    0.5 (no signal)::

        w   = 0.2 * ln(relief / max relief of the swath) + 1
        THi = (HI - 0.5) * w + 0.5

    THi* applies the same weight to the rescaled HI* = (HI - 0.2) / 0.6.
    Values above 0.5 mark convex transversals (preserved, uplifted
    surfaces), values below 0.5 concave ones (incised relief).

    The published weight turns negative below max * e^-5, which would flip
    the sign of the signal; it is clipped to zero there (the station reads
    0.5). This is the only departure from the published equation.

    Parameters
    ----------
    hypsometry : sequence of float or None
        HI of each station (dimensionless, 0-1); None or NaN = no data.
    relief : sequence of float or None
        max - min of each transversal (metres; any unit, only ratios count).
    enhanced : bool
        True for THi*, False for THi.

    Returns
    -------
    numpy.ndarray of float, NaN where HI or relief is missing, and
    everywhere when the swath has no positive relief.
    """
    hi = np.array([np.nan if v is None else float(v) for v in hypsometry], dtype=float)
    rel = np.array([np.nan if v is None else float(v) for v in relief], dtype=float)
    if hi.shape != rel.shape:
        raise ValueError("hypsometry and relief must have the same length")
    positive = np.isfinite(rel) & (rel > 0.0)
    if not positive.any():
        return np.full(hi.shape, np.nan)
    max_relief = float(np.max(rel[positive]))
    if enhanced:
        hi = (hi - THI_STAR_OFFSET) / THI_STAR_SPAN
    weight = np.zeros_like(rel)
    with np.errstate(divide="ignore", invalid="ignore"):
        weight[positive] = THI_WEIGHT_SLOPE * np.log(rel[positive] / max_relief) + 1.0
    weight = np.clip(weight, 0.0, 1.0)
    weight[~np.isfinite(rel)] = np.nan
    return (hi - 0.5) * weight + 0.5
