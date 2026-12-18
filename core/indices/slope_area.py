"""
core/indices/slope_area.py

Slope–area relation of a basin and the channel-initiation area it implies.

On hillslopes, the local slope stays constant or grows with the drainage
area; in fluvial channels it falls as a power law, ``S = ks · A^−θ`` (Flint,
1974, Water Resources Research 10(5), 969–973, doi:10.1029/WR010i005p00969).
The area where the relation changes regime is a channel-initiation threshold
read from the relief itself, instead of an arbitrary value (Montgomery &
Dietrich, 1988, Nature 336, 232–234, doi:10.1038/336232a0; Tarboton, Bras &
Rodriguez-Iturbe, 1991, Hydrological Processes 5(1), 81–100,
doi:10.1002/hyp.3360050107).

Method (as in GSV-Studio ``Core/Services/SlopeArea.py``, rewritten for
RockMorph):

1. slope of every cell over the downstream reach in which the filled DEM
   drops by a fixed vertical interval (``interval_slopes``; GSV-Studio used
   the drop to the D8 receiver, which is zero on most channel cells of a
   DEM stored to the metre);
2. cells grouped in logarithmic classes of drainage area; each class gives
   its median area, its median slope and the quartiles of the slope;
3. a piecewise line in the log10 A – log10 S plane, every break position
   tried, the one with the smallest total squared error kept. Two pieces
   (hillslope, channel) and three pieces (hillslope, colluvial or
   unchannelled valley, channel; Montgomery & Foufoula-Georgiou, 1993,
   Water Resources Research 29(12), 3925–3934, doi:10.1029/93WR02463) are
   both fitted, with one straight line (no break) as the third candidate,
   and the one with the lower Bayesian information criterion kept among
   the fits that have a channel piece: the last piece whose concavity is
   plausible and that spans a decade of area at least. Pieces after it,
   on the largest areas, are the trunk-stream tail (a few classes on an
   alluvial floor, flat or rising), not the channel law. The threshold is
   the break where the channel piece starts (where the two lines cross,
   or the middle of the two classes around the break when they cross
   elsewhere); θ is minus the slope of the channel piece and ks ten to
   the power of its intercept. When the channel piece starts at the
   smallest resolved area, the slope falls as one power law throughout:
   the DEM shows no channel head and no threshold is proposed.

Departures from GSV-Studio (two pieces only, one-cell slopes, a break
always proposed): the slopes use a vertical interval (see
``interval_slopes``); the three-piece fit, because 30 m DEMs resolve no
hillslope regime and the small areas fall steeply before a colluvial
plateau, so a two-piece fit placed its break at random in the noise of the
channel regime on the Bafia basins; the single-line candidate and the
trunk-tail rule, so that a curve with no regime change gets no invented
threshold; and classes holding fewer than ``MIN_CELLS_PER_BIN`` cells are dropped (the largest
areas hold a handful of trunk-stream cells whose median slope is noise).

Pure NumPy: no QGIS import, so the functions are unit-tested alone.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

import numpy as np  # type: ignore

from .flow import step_lengths
from .profiles import linear_fit

# Logarithmic classes of drainage area (GSV-Studio's SLOPE_AREA_BINS).
SLOPE_AREA_BINS = 40
# A straight line on each side of the break needs at least three classes.
MIN_BINS_PER_SIDE = 3
# Classes with fewer cells are dropped: their median slope is noise.
MIN_CELLS_PER_BIN = 10
# Concavities outside this range are not a fluvial power law (most rivers
# lie between 0.3 and 0.7; Whipple, 2004, Annual Review of Earth and
# Planetary Sciences 32, 151–185, doi:10.1146/annurev.earth.32.101802.120356).
MIN_PLAUSIBLE_THETA = 0.1
MAX_PLAUSIBLE_THETA = 1.2
# Smallest span of the channel piece, in decades of drainage area.
MIN_CHANNEL_DECADES = 1.0
# Below this R² of the channel piece, the proposed area is flagged as unreliable.
MIN_CHANNEL_R2 = 0.5
# Vertical interval of the slopes (m): about the vertical precision of the
# global 30 m DEMs (see interval_slopes).
SLOPE_DROP_M = 1.0


@dataclass
class SlopeAreaResult:
    """
    Slope–area classes of a basin and the two-regime fit.

    bin_area_m2, bin_slope        : median area (m²) and median slope (m/m)
                                    of each kept class.
    bin_slope_q25, bin_slope_q75  : quartiles of the slope in each class.
    bin_count                     : number of cells in each class.
    threshold_m2                  : proposed channel-initiation area (m²),
                                    None when one power law fits best
                                    (no channel head resolved).
    concavity                     : θ of the channel regime (−slope of its
                                    log–log line).
    steepness                     : ks of the channel regime, S = ks · A^−θ
                                    (m^(2θ)).
    segments                      : the pieces of the fit, from the
                                    smallest areas: ``{"slope",
                                    "intercept", "r2", "n", "start_m2",
                                    "end_m2", "role"}`` in the log10 A –
                                    log10 S plane; role is "hillslope"
                                    (before the channel piece),
                                    "channel" or "tail" (trunk-stream
                                    classes after it).
    channel_index                 : index of the channel piece.
    breaks_m2                     : areas where the pieces meet (m²).
    fluvial_clear                 : a piece with a plausible θ spans a
                                    decade of area and its R² reaches
                                    ``MIN_CHANNEL_R2``; False means the
                                    relief shows no clear fluvial power law
                                    (flat or noisy basin) and the proposed
                                    area is not reliable.
    """
    bin_area_m2: np.ndarray
    bin_slope: np.ndarray
    bin_slope_q25: np.ndarray
    bin_slope_q75: np.ndarray
    bin_count: np.ndarray
    threshold_m2: Optional[float]
    concavity: float
    steepness: float
    segments: List[Dict[str, float]] = field(default_factory=list)
    channel_index: int = -1
    breaks_m2: List[float] = field(default_factory=list)
    fluvial_clear: bool = False

    @property
    def channel_fit(self) -> Dict[str, float]:
        """Fit of the channel regime."""
        return self.segments[self.channel_index] if self.segments else {}


def receiver_slopes(filled: np.ndarray, receiver: np.ndarray, cell_size: float) -> np.ndarray:
    """
    Slope (m/m) of every cell towards its D8 receiver.

    Parameters
    ----------
    filled    : 2-D filled elevations (m).
    receiver  : flat int64 D8 receivers, -1 at outlets and outside the basin.
    cell_size : cell size (m).

    Returns
    -------
    Flat float64 array; NaN where the cell has no receiver.
    """
    flat = filled.ravel()
    slope = np.full(flat.size, np.nan)
    has = receiver >= 0
    steps = step_lengths(receiver, filled.shape[1], cell_size)
    slope[has] = (flat[has] - flat[receiver[has]]) / steps[has]
    return slope


def interval_slopes(filled: np.ndarray, receiver: np.ndarray, mask: np.ndarray,
                    cell_size: float, drop_m: float = SLOPE_DROP_M) -> np.ndarray:
    """
    Slope (m/m) of every cell measured over the downstream reach in which
    the filled surface drops by ``drop_m``.

    Parameters
    ----------
    filled    : 2-D filled elevations (m), non-increasing along the flow.
    receiver  : flat int64 D8 receivers, -1 at outlets and outside the basin.
    mask      : 2-D boolean array of the basin cells.
    cell_size : cell size (m).
    drop_m    : vertical interval (m).

    Returns
    -------
    Flat float64 array; NaN outside the mask and where the surface never
    drops by ``drop_m`` before the outlet.

    Why a vertical interval
    -----------------------
    The slope to the D8 receiver is the drop of one cell. On a DEM stored to
    the decimetre or the metre, most channel cells have no drop at all; the
    fill then gives them the epsilon gradient of a flat (3 · 10⁻⁷ for 30 m
    cells), and on Copernicus GLO-30 around Bafia that value became the
    median slope of every area class above 0.02 km², hiding the channel
    regime. Measuring each slope over the reach needed to fall ``drop_m``
    (the constant-drop sampling of channel slopes, e.g. Wobus et al., 2006,
    GSA Special Paper 398, 55–74, doi:10.1130/2006.2398(04)) keeps the
    one-cell slope wherever the ground drops ``drop_m`` within a cell
    (hillslopes) and averages the DEM steps along gentle channels.

    The downstream cell is found for all cells at once by binary lifting
    on the D8 tree (``O(n log L)`` for paths of ``L`` cells).
    """
    rows, cols = filled.shape
    cells = np.flatnonzero(mask.ravel())
    n = cells.size
    slope = np.full(rows * cols, np.nan)
    if n == 0:
        return slope
    # Compressed indices of the basin cells; an outlet points to itself.
    position = np.full(rows * cols, -1, dtype=np.int64)
    position[cells] = np.arange(n)
    target = receiver[cells]
    up = np.where(target >= 0, position[np.maximum(target, 0)], -1)
    up = np.where(up >= 0, up, np.arange(n))
    z = filled.ravel()[cells].astype(np.float64)
    step = step_lengths(receiver, cols, cell_size)[cells]

    # Distance to the outlet, by pointer jumping.
    distance = step.copy()
    jump = up.copy()
    while True:
        moving = jump != jump[jump]
        if not moving.any():
            break
        distance[moving] += distance[jump[moving]]
        jump[moving] = jump[jump[moving]]
    # An outlet's own step is 0, so ``distance`` is the length to the outlet.

    lifts = [up]
    while True:
        last = lifts[-1]
        nxt = last[last]
        if np.array_equal(nxt, last):
            break
        lifts.append(nxt)
    threshold = z - drop_m
    current = np.arange(n)
    for table in reversed(lifts):
        candidate = table[current]
        move = z[candidate] > threshold
        current = np.where(move, candidate, current)
    below = up[current]
    found = (z[below] <= threshold) & (below != current)
    length = distance - distance[below]
    ok = found & (length > 0)
    values = np.full(n, np.nan)
    values[ok] = (z[ok] - z[below[ok]]) / length[ok]
    slope[cells] = values
    return slope


def _segment_fits(x: np.ndarray, y: np.ndarray, splits: Sequence[int]):
    """Line fits of the pieces of (x, y) cut at ``splits``, and their total RSS."""
    bounds = [0, *splits, x.size]
    fits = []
    total = 0.0
    for a, b in zip(bounds[:-1], bounds[1:]):
        fit = linear_fit(x[a:b], y[a:b])
        if fit is None:
            return None, np.inf
        residual = y[a:b] - (fit["slope"] * x[a:b] + fit["intercept"])
        total += float(residual @ residual)
        fits.append(fit)
    return fits, total


def _channel_index(x: np.ndarray, fits: Sequence[Dict[str, float]],
                   bounds: Sequence[int]) -> Optional[int]:
    """
    Index of the channel piece of a piecewise fit: the last piece whose
    concavity is plausible and that spans ``MIN_CHANNEL_DECADES`` of area.
    The pieces after it, on the largest areas, are the trunk-stream tail.
    None when no piece qualifies.
    """
    for k in range(len(fits) - 1, -1, -1):
        theta = -fits[k]["slope"]
        span = x[bounds[k + 1] - 1] - x[bounds[k]]
        if MIN_PLAUSIBLE_THETA <= theta <= MAX_PLAUSIBLE_THETA and span >= MIN_CHANNEL_DECADES:
            return k
    return None


def _best_piecewise(x: np.ndarray, y: np.ndarray, segments: int):
    """
    Exhaustive least-squares piecewise line with ``segments`` pieces (1, 2
    or 3) of at least ``MIN_BINS_PER_SIDE`` classes each.

    Returns ``(fluvial, best)``: the best fit that has a channel piece (see
    ``_channel_index``) and the best fit overall, each ``(rss, splits,
    fits)`` or None.
    """
    m = x.size
    best = None
    fluvial = None
    if segments == 1:
        candidates = iter([()])
    elif segments == 2:
        candidates = ((i,) for i in range(MIN_BINS_PER_SIDE, m - MIN_BINS_PER_SIDE + 1))
    else:
        candidates = ((i, j) for i in range(MIN_BINS_PER_SIDE, m - 2 * MIN_BINS_PER_SIDE + 1)
                      for j in range(i + MIN_BINS_PER_SIDE, m - MIN_BINS_PER_SIDE + 1))
    for splits in candidates:
        fits, rss = _segment_fits(x, y, splits)
        if fits is None:
            continue
        if best is None or rss < best[0]:
            best = (rss, splits, fits)
        if (_channel_index(x, fits, [0, *splits, m]) is not None
                and (fluvial is None or rss < fluvial[0])):
            fluvial = (rss, splits, fits)
    return fluvial, best


def _bic(rss: float, m: int, segments: int) -> float:
    """Bayesian information criterion of a piecewise line (2 parameters per
    piece plus its breaks)."""
    parameters = 3 * segments - 1
    return m * math.log(max(rss, 1e-300) / m) + parameters * math.log(m)


def _crossing(left: Dict[str, float], right: Dict[str, float], low: float, high: float) -> float:
    """
    Where two lines cross, when that point lies in [low, high]; otherwise
    the middle of the two classes around the break.
    """
    if left["slope"] != right["slope"]:
        crossing = (right["intercept"] - left["intercept"]) / (left["slope"] - right["slope"])
        if np.isfinite(crossing) and low <= crossing <= high:
            return float(crossing)
    return (low + high) / 2.0


def slope_area_analysis(area_m2: np.ndarray, slope: np.ndarray,
                        bins: int = SLOPE_AREA_BINS,
                        min_cells: int = MIN_CELLS_PER_BIN) -> Optional[SlopeAreaResult]:
    """
    Binned slope–area relation and the proposed channel-initiation area.

    Parameters
    ----------
    area_m2   : drainage area of each cell (m²).
    slope     : slope of each cell towards its receiver (m/m).
    bins      : number of logarithmic area classes.
    min_cells : classes with fewer cells are dropped.

    Returns
    -------
    SlopeAreaResult, or None when fewer than ``2 · MIN_BINS_PER_SIDE``
    classes remain (basin too small or too flat to place a break).
    """
    area_m2 = np.asarray(area_m2, dtype=np.float64).ravel()
    slope = np.asarray(slope, dtype=np.float64).ravel()
    keep = np.isfinite(area_m2) & np.isfinite(slope) & (area_m2 > 0) & (slope > 0)
    if keep.sum() < min_cells * 2 * MIN_BINS_PER_SIDE:
        return None
    log_area = np.log10(area_m2[keep])
    log_slope = np.log10(slope[keep])
    if np.ptp(log_area) <= 0:
        return None
    edges = np.linspace(log_area.min(), log_area.max(), bins + 1)
    index = np.clip(np.digitize(log_area, edges) - 1, 0, bins - 1)

    centres: List[float] = []
    medians: List[float] = []
    q25: List[float] = []
    q75: List[float] = []
    counts: List[int] = []
    for k in range(bins):
        members = index == k
        n = int(members.sum())
        if n < min_cells:
            continue
        centres.append(float(np.median(log_area[members])))
        low, mid, high = np.percentile(log_slope[members], [25, 50, 75])
        medians.append(float(mid))
        q25.append(float(low))
        q75.append(float(high))
        counts.append(n)
    x = np.asarray(centres)
    y = np.asarray(medians)
    if x.size < 2 * MIN_BINS_PER_SIDE:
        return None

    results = [_best_piecewise(x, y, k) for k in (1, 2, 3) if x.size >= k * MIN_BINS_PER_SIDE]
    candidates = [fluvial for fluvial, _ in results if fluvial is not None]
    if not candidates:
        # No fit has a plausible channel piece: keep the best overall fit
        # so the curve is still drawn, flagged as not fluvial below.
        candidates = [best for _, best in results if best is not None]
    if not candidates:
        return None
    rss, splits, fits = min(candidates, key=lambda c: _bic(c[0], x.size, len(c[2])))
    breaks = [_crossing(fits[k], fits[k + 1], x[split - 1], x[split])
              for k, split in enumerate(splits)]
    bounds = [0, *splits, x.size]
    found = _channel_index(x, fits, bounds)
    channel_index = len(fits) - 1 if found is None else found
    pieces = []
    for k, fit in enumerate(fits):
        piece = dict(fit)
        piece["start_m2"] = float(10.0 ** x[bounds[k]])
        piece["end_m2"] = float(10.0 ** x[bounds[k + 1] - 1])
        piece["role"] = ("channel" if k == channel_index
                         else "tail" if k > channel_index else "hillslope")
        pieces.append(piece)
    channel = fits[channel_index]
    # The threshold is the break where the channel piece starts; a channel
    # piece from the smallest resolved area means no channel head.
    threshold = 10.0 ** breaks[channel_index - 1] if channel_index > 0 else None

    return SlopeAreaResult(
        bin_area_m2=10.0 ** x,
        bin_slope=10.0 ** y,
        bin_slope_q25=10.0 ** np.asarray(q25),
        bin_slope_q75=10.0 ** np.asarray(q75),
        bin_count=np.asarray(counts, dtype=np.int64),
        threshold_m2=None if threshold is None else float(threshold),
        concavity=float(-channel["slope"]),
        steepness=float(10.0 ** channel["intercept"]),
        segments=pieces,
        channel_index=channel_index,
        breaks_m2=[float(10.0 ** b) for b in breaks],
        fluvial_clear=bool(found is not None and channel["r2"] >= MIN_CHANNEL_R2),
    )
