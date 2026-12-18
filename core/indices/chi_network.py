"""
core/indices/chi_network.py

Every channel of a basin in the χ–z plane.

The χ transform ``χ(x) = ∫ (A0 / A(x'))^θ dx'``, integrated upstream from the
basin outlet, turns a steady-state river profile ``z = z_outlet + ksn · χ``
into a straight line. When the reference concavity θ is right, all the
tributaries of a basin in steady state fall on the SAME line as the trunk
stream; the θ that makes the whole network most collinear is therefore an
estimate of the basin concavity, and a tributary that leaves the common line
points to a knickpoint, a lithological contrast or a capture (Perron &
Royden, 2013, Earth Surface Processes and Landforms 38(6), 570–576,
doi:10.1002/esp.3302; Mudd et al., 2014, JGR Earth Surface 119(2), 138–152,
doi:10.1002/2013JF002981).

The network is the D8 tree of the cells whose drainage area reaches a
channel-initiation threshold, restricted to the cells that drain to the
basin outlet (the cell of largest accumulation). χ uses the trapezoid rule
along each D8 step, like ``profiles.chi_coordinate`` for the trunk stream,
so the trunk stream of the network and the profile of the main river agree.
GSV-Studio (``Core/Services/Rivers.chiNetwork``) weights a step by its
upstream cell only; the difference is half a cell of integrand per step.

Pure NumPy: no QGIS import, so the functions are unit-tested alone.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

import numpy as np  # type: ignore

from .profiles import linear_fit

# Candidate θ of the collinearity search: GSV-Studio's CONCAVITY_RANGE
# (0.10–0.90), scanned by 0.01 as ``profiles.best_concavity`` does.
THETA_SCAN = np.round(np.arange(0.10, 0.901, 0.01), 2)


@dataclass
class ChannelNetwork:
    """
    Channel cells of one basin, ordered from the outlet upstream.

    parent      : index, in these arrays, of the cell each cell drains to
                  (-1 for the outlet); a parent always comes before its child.
    step_m      : length of the D8 step to the parent (m; 0 at the outlet).
    area_m2     : drainage area of each cell (m²).
    elevation_m : elevation of each cell (m, depression-filled DEM).
    x, y        : cell centres in the work CRS (empty when not given).
    """

    parent: np.ndarray
    step_m: np.ndarray
    area_m2: np.ndarray
    elevation_m: np.ndarray
    x: np.ndarray
    y: np.ndarray

    @property
    def size(self) -> int:
        """Number of channel cells."""
        return int(self.parent.size)


def extract_channel_network(filled: np.ndarray, receiver: np.ndarray,
                            accumulation: np.ndarray, mask: np.ndarray,
                            cell_size: float, threshold_m2: float,
                            geotransform: Optional[Sequence[float]] = None
                            ) -> Optional[ChannelNetwork]:
    """
    Channel network of a basin from its D8 routing.

    Parameters
    ----------
    filled       : 2-D depression-filled elevations (m).
    receiver     : flat D8 receivers (``flow.d8_receivers``), -1 at outlets.
    accumulation : 2-D accumulation in cells, each cell counting itself
                   (``flow.flow_accumulation``).
    mask         : 2-D boolean mask of the basin cells.
    cell_size    : cell side (m), square cells.
    threshold_m2 : drainage area at which a channel starts (m²).
    geotransform : GDAL geotransform of the window, to return cell centres.

    Returns
    -------
    ``ChannelNetwork`` or None when no cell of the basin reaches the
    threshold. Cells that drain out of the basin through another border
    cell than the main outlet are left out, so χ has a single origin.
    """
    rows, cols = mask.shape
    flat_mask = mask.ravel()
    flat_acc = np.where(flat_mask, accumulation.ravel(), 0.0)
    cell_area = cell_size * cell_size
    stream = flat_mask & (flat_acc * cell_area >= threshold_m2)
    if not stream.any():
        return None
    outlet = int(np.argmax(flat_acc))

    # In D8 a cell drains strictly more than each of its donors, so sorting
    # by decreasing accumulation puts every receiver before its donors.
    cells = np.nonzero(stream)[0]
    cells = cells[np.argsort(-flat_acc[cells], kind="stable")]
    rank = np.full(flat_acc.size, -1, dtype=np.int64)
    rank[cells] = np.arange(cells.size)
    downstream = receiver[cells]
    parent = np.where(downstream >= 0, rank[np.maximum(downstream, 0)], -1)

    # Keep the cells whose path reaches the main outlet (parents first).
    connected = np.zeros(cells.size, dtype=bool)
    for k in range(cells.size):
        if cells[k] == outlet:
            connected[k] = True
        elif parent[k] >= 0:
            connected[k] = connected[parent[k]]
    keep = np.nonzero(connected)[0]
    new_index = np.full(cells.size, -1, dtype=np.int64)
    new_index[keep] = np.arange(keep.size)
    cells = cells[keep]
    parent = np.where(cells == outlet, -1, new_index[parent[keep]])

    row, col = np.divmod(cells, cols)
    step = np.zeros(cells.size, dtype=np.float64)
    linked = parent >= 0
    parent_cells = cells[parent[linked]]
    diagonal = (row[linked] != parent_cells // cols) & (col[linked] != parent_cells % cols)
    step[linked] = cell_size * np.where(diagonal, math.sqrt(2.0), 1.0)

    if geotransform is not None:
        x0, dx, _, y0, _, dy = geotransform
        xs = x0 + (col + 0.5) * dx
        ys = y0 + (row + 0.5) * dy
    else:
        xs = ys = np.empty(0)
    return ChannelNetwork(
        parent=parent.astype(np.int64),
        step_m=step,
        area_m2=flat_acc[cells] * cell_area,
        elevation_m=filled.ravel()[cells].astype(np.float64),
        x=np.asarray(xs, dtype=np.float64),
        y=np.asarray(ys, dtype=np.float64),
    )


def network_chi(parent: np.ndarray, step_m: np.ndarray, area_m2: np.ndarray,
                theta: float, reference_area: float = 1.0) -> np.ndarray:
    """
    χ (m) of every network cell, 0 at the outlet.

    Each D8 step adds ``step · ((A0/A_cell)^θ + (A0/A_parent)^θ) / 2``; the
    sums along the paths to the outlet are taken by pointer jumping, so the
    cost is O(n log depth) with vectorised steps.

    Parameters
    ----------
    parent, step_m, area_m2 : arrays of a ``ChannelNetwork`` (or plain lists).
    theta                   : reference concavity θ (dimensionless).
    reference_area          : A0 (m²).
    """
    parent = np.asarray(parent, dtype=np.int64)
    step = np.asarray(step_m, dtype=np.float64)
    area = np.asarray(area_m2, dtype=np.float64)
    weight = (reference_area / np.maximum(area, 1e-12)) ** theta
    linked = parent >= 0
    total = np.zeros(parent.size, dtype=np.float64)
    total[linked] = step[linked] * 0.5 * (weight[linked] + weight[parent[linked]])
    jump = parent.copy()
    while np.any(jump >= 0):
        active = jump >= 0
        total[active] += total[jump[active]]
        jump[active] = jump[jump[active]]
    return total


def network_best_concavity(network: ChannelNetwork, reference_area: float = 1.0,
                           thetas: Optional[np.ndarray] = None) -> Dict[str, object]:
    """
    θ that makes all the channels of the basin most collinear in χ–z.

    The criterion is the R² of one least-squares line through every channel
    cell (Perron & Royden, 2013): a steady-state network with uniform
    erodibility gives R² = 1 at its true concavity.

    Returns the same dictionary as ``profiles.best_concavity``:
    ``{"theta", "r2", "scan": [[θ, R²], ...], "at_bound"}``.
    """
    if thetas is None:
        thetas = THETA_SCAN
    scan: List[List[float]] = []
    best_theta, best_r2 = None, -np.inf
    if network is not None and network.size >= 3:
        for theta in thetas:
            chi = network_chi(network.parent, network.step_m, network.area_m2,
                              float(theta), reference_area)
            fit = linear_fit(chi, network.elevation_m)
            if fit is None:
                continue
            scan.append([float(theta), round(fit["r2"], 5)])
            if fit["r2"] > best_r2:
                best_theta, best_r2 = float(theta), fit["r2"]
    at_bound = best_theta is not None and best_theta in (float(thetas[0]), float(thetas[-1]))
    return {"theta": best_theta, "r2": float(best_r2) if best_theta is not None else None,
            "scan": scan, "at_bound": bool(at_bound)}
