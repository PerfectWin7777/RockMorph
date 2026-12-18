"""
core/indices/section_projection.py

Projected section: features near a profile line brought onto its vertical
plane.

A swath profile summarises the relief of a band; the channels that cross or
follow the band, and the knickpoints of a river, are what the reader needs to
interpret its steps and plateaus. Each point within the half-width of the
line is placed at the distance along the line of its foot on the nearest
segment, keeping its own elevation and its signed offset from the line. This
is the "projected section" of GSV-Studio (``Core/Services/Transects.py``,
``projectOnto``), rewritten for RockMorph:

* the distance along the line is the distance of the sampled stations,
  interpolated on the segment of the foot, so it matches the swath axis even
  for a geographic DEM (stations measured on the ellipsoid) or a profile
  reversed high-to-low;
* a point beyond the ends of the two segments around a bend (outer side of
  a bend) is placed at the vertex when it lies within the half-width of it;
  GSV-Studio dropped it, which left gaps on the outside of every bend;
* the offset is signed (left of the direction of travel positive).

Pure NumPy: no QGIS import, so the functions are unit-tested alone.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import math
from typing import Tuple

import numpy as np  # type: ignore

# Mean radius of the Earth (m), for the local metric frame of a geographic
# DEM; an equirectangular frame around the line is exact to about 0.1 % over
# the few tens of kilometres of a swath.
EARTH_RADIUS_M = 6_371_008.8


def local_metric(xy: np.ndarray, origin: Tuple[float, float], geographic: bool) -> np.ndarray:
    """
    Coordinates in metres in a local frame centred on ``origin``.

    Parameters
    ----------
    xy         : (n, 2) coordinates in the DEM CRS.
    origin     : (x, y) of the frame centre in the DEM CRS.
    geographic : True when the CRS is in degrees (equirectangular frame at
                 the latitude of the origin); False for a projected CRS,
                 whose units are taken as metres.

    Returns
    -------
    (n, 2) array in metres.
    """
    xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
    shifted = xy - np.asarray(origin, dtype=np.float64)
    if not geographic:
        return shifted
    scale = math.radians(1.0) * EARTH_RADIUS_M
    return np.column_stack([shifted[:, 0] * scale * math.cos(math.radians(origin[1])),
                            shifted[:, 1] * scale])


def project_onto_section(points: np.ndarray, line: np.ndarray, line_distance_m: np.ndarray,
                         half_width_m: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Projects points onto a profile line.

    Parameters
    ----------
    points          : (n, 2) point coordinates in metres (same frame as
                      ``line``).
    line            : (m, 2) vertices of the line in metres (the swath
                      stations), m ≥ 2.
    line_distance_m : (m,) distance of each vertex from the start of the
                      profile (m), increasing.
    half_width_m    : points farther than this from the line are dropped (m).

    Returns
    -------
    (kept, along_m, offset_m): indices of the kept points, their distance
    along the profile (m) and their signed distance to the line (m, left of
    the direction of travel positive), sorted by ``kept``.
    """
    points = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    line = np.asarray(line, dtype=np.float64).reshape(-1, 2)
    dist = np.asarray(line_distance_m, dtype=np.float64).ravel()
    n = points.shape[0]
    best = np.full(n, np.inf)
    along = np.zeros(n)
    side = np.zeros(n)
    if n == 0 or line.shape[0] < 2:
        return np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0)

    for k in range(line.shape[0] - 1):
        vector = line[k + 1] - line[k]
        length2 = float(vector @ vector)
        if length2 == 0.0:
            continue
        relative = points - line[k]
        t = (relative @ vector) / length2
        inside = (t >= 0.0) & (t <= 1.0)
        foot = line[k] + np.clip(t, 0.0, 1.0)[:, None] * vector
        offset = np.hypot(*(points - foot).T)
        closer = inside & (offset < best)
        best[closer] = offset[closer]
        along[closer] = dist[k] + t[closer] * (dist[k + 1] - dist[k])
        cross = vector[0] * relative[:, 1] - vector[1] * relative[:, 0]
        side[closer] = np.sign(cross[closer])

    # Outer side of a bend: the foot falls beyond both segments; the nearest
    # interior vertex is the foot.
    for k in range(1, line.shape[0] - 1):
        offset = np.hypot(*(points - line[k]).T)
        closer = offset < best
        if not closer.any():
            continue
        best[closer] = offset[closer]
        along[closer] = dist[k]
        bisector = (line[k + 1] - line[k - 1])
        relative = points[closer] - line[k]
        side[closer] = np.sign(bisector[0] * relative[:, 1] - bisector[1] * relative[:, 0])

    kept = np.nonzero(best <= half_width_m)[0]
    return kept, along[kept], best[kept] * np.where(side[kept] == 0, 1.0, side[kept])


def densify_polyline(vertices: np.ndarray, step: float) -> np.ndarray:
    """
    Points every ``step`` along a polyline, vertices included.

    Parameters
    ----------
    vertices : (m, 2) polyline in any planar units.
    step     : spacing in the same units (> 0).

    Returns
    -------
    (k, 2) array, the first and last vertices included.
    """
    vertices = np.asarray(vertices, dtype=np.float64).reshape(-1, 2)
    if vertices.shape[0] < 2 or step <= 0:
        return vertices.copy()
    out = [vertices[:1]]
    for a, b in zip(vertices[:-1], vertices[1:]):
        length = float(np.hypot(*(b - a)))
        count = max(1, int(math.ceil(length / step)))
        t = np.arange(1, count + 1) / count
        out.append(a + t[:, None] * (b - a))
    return np.vstack(out)
