# tools/fluvial/chi_network.py

"""
Every channel of each basin in the χ–z plane, for the Fluvial Toolbox.

The main river of the toolbox comes from the user's vector network; the
network drawn here is the D8 channel tree of the DEM inside each basin
polygon (cells whose drainage area reaches the channel-initiation
threshold). Both use the same θ and A0, so the main river sits on the
network's trunk stream when the vector river and the DEM agree.

The pure computations live in ``core/indices/chi_network.py``; this module
only reads the layers, reprojects them to a metric CRS when needed and
packs the result for the chart (JSON-friendly lists).

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import os
from typing import Callable, Dict, Iterable, Optional

import numpy as np  # type: ignore
from qgis.core import (  # type: ignore
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsGeometry, QgsProject,
)

from ...core.basin_context_builder import (
    BasinContextBuilder, BasinFeature, BuildOptions, choose_work_crs, prepare_work_dem,
)
from ...core.indices.chi_network import ChannelNetwork, network_best_concavity, network_chi
from ...core.indices.slope_area import SlopeAreaResult

# Decimals kept in the chart payload: χ to the millimetre is far below the
# DEM precision, elevations to the centimetre.
CHI_DECIMALS = 3
ELEVATION_DECIMALS = 2


def compute_chi_networks(dem_layer, basin_layer, fids: Iterable[int], threshold_m2: float,
                         theta: float, reference_area: float,
                         progress: Optional[Callable[[str], None]] = None) -> Dict[int, dict]:
    """
    Channel network of each basin, ready for the χ–z chart.

    Parameters
    ----------
    dem_layer      : QgsRasterLayer of elevations.
    basin_layer    : polygon QgsVectorLayer of the basins.
    fids           : feature ids of the basins to process.
    threshold_m2   : channel-initiation drainage area (m²).
    theta          : reference concavity θ of χ.
    reference_area : A0 of χ (m²).
    progress       : optional callback receiving a status message.

    Returns
    -------
    ``{fid: payload}`` where payload is ``network_payload(...)`` plus
    ``"warnings"`` and ``"slope_area"`` (``slope_area_payload``, computed in
    the same pass over the DEM); basins without any channel above the
    threshold get a payload with ``"n_cells": 0``.

    Raises
    ------
    RuntimeError when the DEM cannot be read or reprojected.
    """
    project = QgsProject.instance()
    wanted = set(int(fid) for fid in fids)
    to_wgs84 = QgsCoordinateTransform(basin_layer.crs(),
                                      QgsCoordinateReferenceSystem("EPSG:4326"), project)
    centre = to_wgs84.transformBoundingBox(basin_layer.extent()).center()
    work_crs = choose_work_crs(dem_layer.crs(), (centre.x(), centre.y()))
    to_work = QgsCoordinateTransform(basin_layer.crs(), work_crs, project)

    basins = []
    for feature in basin_layer.getFeatures():
        if feature.id() not in wanted:
            continue
        geometry = QgsGeometry(feature.geometry())
        if geometry.isEmpty():
            continue
        geometry.transform(to_work)
        basins.append(BasinFeature(feature.id(), str(feature.id()), geometry))

    options = BuildOptions(requirements={"chi_network", "slope_area"},
                           channel_threshold_m2=threshold_m2)
    source = dem_layer.source().split("|")[0]
    dem_path, temporary = prepare_work_dem(source, dem_layer.crs(), work_crs)
    results: Dict[int, dict] = {}
    try:
        with BasinContextBuilder(dem_path, options) as builder:
            for basin in basins:
                if progress:
                    progress(f"χ network of basin {basin.basin_id}")
                context = builder.build(basin)
                payload = network_payload(context.chi_network, theta, reference_area)
                payload["threshold_km2"] = threshold_m2 / 1.0e6
                payload["slope_area"] = slope_area_payload(context.slope_area)
                payload["warnings"] = list(context.warnings)
                results[int(basin.basin_id)] = payload
    finally:
        if temporary:
            try:
                os.remove(dem_path)
            except OSError:
                pass
    return results


def network_payload(network: Optional[ChannelNetwork], theta: float,
                    reference_area: float) -> dict:
    """
    JSON-friendly description of a channel network and its χ for ``theta``.

    The tree (parent, step, area, elevation) is kept so that the θ slider of
    the panel can recompute χ without reading the DEM again
    (``refresh_payload_chi``).
    """
    if network is None or network.size == 0:
        return {"n_cells": 0}
    best = network_best_concavity(network, reference_area)
    payload = {
        "n_cells": network.size,
        "parent": network.parent.tolist(),
        "step_m": np.round(network.step_m, 3).tolist(),
        "area_m2": np.round(network.area_m2, 1).tolist(),
        "z": np.round(network.elevation_m, ELEVATION_DECIMALS).tolist(),
        "theta_best": best["theta"],
        "theta_best_r2": round(best["r2"], 4) if best["r2"] is not None else None,
        "theta_best_at_bound": best["at_bound"],
        "theta_scan": best["scan"],
    }
    refresh_payload_chi(payload, theta, reference_area)
    return payload


def refresh_payload_chi(payload: dict, theta: float, reference_area: float) -> None:
    """Recompute ``payload["chi"]`` (in place) for a new θ or A0."""
    if not payload.get("n_cells"):
        return
    chi = network_chi(payload["parent"], payload["step_m"], payload["area_m2"],
                      theta, reference_area)
    payload["chi"] = np.round(chi, CHI_DECIMALS).tolist()
    payload["theta_ref"] = theta


def slope_area_payload(result: Optional[SlopeAreaResult]) -> Optional[dict]:
    """
    JSON-friendly slope–area classes and the proposed channel-initiation
    area of a basin (``threshold_km2`` None when one power law fits from the
    smallest area), or None when the basin has too few classes.
    """
    if result is None:
        return None

    def piece(line: dict) -> dict:
        return {"slope": round(line["slope"], 4), "intercept": round(line["intercept"], 4),
                "r2": round(line["r2"], 4), "n": int(line["n"]),
                "start_m2": float(f"{line['start_m2']:.4g}"),
                "end_m2": float(f"{line['end_m2']:.4g}"), "role": line["role"]}

    return {
        "area_m2": [float(f"{a:.4g}") for a in result.bin_area_m2],
        "slope": [float(f"{v:.4g}") for v in result.bin_slope],
        "slope_q25": [float(f"{v:.4g}") for v in result.bin_slope_q25],
        "slope_q75": [float(f"{v:.4g}") for v in result.bin_slope_q75],
        "count": result.bin_count.tolist(),
        "threshold_km2": (None if result.threshold_m2 is None
                          else float(f"{result.threshold_m2 / 1.0e6:.4g}")),
        "concavity": round(result.concavity, 3),
        "steepness": float(f"{result.steepness:.4g}"),
        "segments": [piece(line) for line in result.segments],
        "breaks_km2": [round(b / 1.0e6, 4) for b in result.breaks_m2],
        "fluvial_clear": result.fluvial_clear,
    }
