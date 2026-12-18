# tools/swath/engine.py

"""


SwathEngine — orchestrates RasterReader + SwathSampler
to produce a clean data dict for the Swath panel.
Inherits BaseEngine.
"""

from qgis.core import QgsRasterLayer, QgsVectorLayer # type: ignore
from qgis.PyQt.QtCore import QCoreApplication # type: ignore

from ...base.base_engine import BaseEngine
from ...core.raster import RasterReader
from ...core.sampling import SwathSampler
from ...core.utils import smooth_with_gaps, reorient_profile_high_to_low
from .projection import project_features
import math
import numpy as np # type: ignore

# Transverse indices the secondary panel can show (key of the data dict ->
# axis label).
HYPS_INDEX_LABELS = {"hyps": "HI", "thi": "THi", "thi_star": "THi*"}


def tr(message):
    return QCoreApplication.translate("RockMorph", message)


"""
NOTE SWATH LOGIC :
The Swath Profile transforms a 1D line into a 2D analytical "ribbon".
1.Extraction: We convert the vector line into a metric coordinate sequence.
2.Discretization: We divide the line into N equidistant stations.
3.Perpendicularity: At each station, we compute the local tangent and rotate it by 90° to create a transversal cross-section.
4.Half-Width: We extend this transversal by half-width to the left and half-width to the right (Total width = 2 * half-width).
5.Sampling: We extract DEM elevations at M points along this transversal.
6.Aggregation: For each station, we reduce the M elevation values into statistical metrics (Min, Max, Mean, etc.).

See SwathSampler (core/sampling.py) for the core logic.

"""


class SwathEngine(BaseEngine):
    """
    Computes a swath profile from a DEM and a line vector layer.

    compute() parameters
    --------------------
    dem_layer      : QgsRasterLayer  — input DEM
    line_layer     : QgsVectorLayer  — profile line
    n_stations     : int             — sample points along line (50-500)
    width_m        : float           — swath half-width in metres
    n_transversal  : int             — sample points per transversal (20-100)
    compute_q      : bool            — compute Q1/Q3 envelopes
    compute_relief : bool            — compute local relief profile
    compute_hyps   : bool            — compute transversal hypsometry
    stream_layer   : QgsVectorLayer  — optional channels projected on the section
    point_layer    : QgsVectorLayer  — optional points (knickpoints…) projected
    point_label_field : str          — optional label field of point_layer

    Returns
    -------
    dict with keys:
        distances       : list[float]
        mean            : list[float]
        min             : list[float]
        max             : list[float]
        q1              : list[float] | None
        q3              : list[float] | None
        relief          : list[float] | None
        hyps            : list[float] | None
        projected_streams : {distance, z, offset} | None
        projected_points  : {distance, z, offset, label} | None
        total_length_m  : float
        width_m         : float
        n_stations      : int
        dem_name        : str
        line_name       : str
        crs_is_geographic : bool
    """

    def validate(self, **kwargs) -> bool:
        dem  = kwargs.get("dem_layer")
        line = kwargs.get("line_layer")

        if dem is None or not isinstance(dem, QgsRasterLayer):
            return False
        if not dem.isValid():
            return False
        if line is None or not isinstance(line, QgsVectorLayer):
            return False
        if not line.isValid():
            return False
        if line.featureCount() == 0:
            return False

        return True

    def compute(self, **kwargs) -> dict:
        """
        Full swath pipeline:
        1. Open DEM via RasterReader
        2. Run SwathSampler
        3. Return enriched data dict
        """
        dem_layer         = kwargs["dem_layer"]
        line_layer        = kwargs["line_layer"]
        n_stations        = kwargs.get("n_stations",     200)
        width_m           = kwargs.get("width_m",        1000.0)
        n_transversal     = kwargs.get("n_transversal",  50)
        force_high_to_low = kwargs.get("force_high_to_low", False)
        smooth_win        = kwargs.get("smooth_window", 0)
        compute_q         = kwargs.get("compute_q",      False)
        compute_relief    = kwargs.get("compute_relief", True)
        compute_hyps      = kwargs.get("compute_hyps",   True)
        progress_callback = kwargs.get("progress_callback")

        # Step 1 — Open DEM
        try:
            if progress_callback:
               progress_callback(10, tr("Reading DEM..."))
            reader = RasterReader(dem_layer)
        except Exception as e:
            raise RuntimeError(tr(f"Failed to open DEM: {e}"))
        
        if progress_callback:
            progress_callback(30, tr("Sampling stations..."))
        # Step 2 — Run sampler
        sampler = SwathSampler(
            reader        = reader,
            line_layer    = line_layer,
            n_stations    = n_stations,
            width_m       = width_m,
            n_transversal = n_transversal,
            compute_q     = compute_q,
            compute_relief= compute_relief,
            compute_hyps  = compute_hyps,
            progress_callback = progress_callback,
            feature_id    = kwargs.get("feature_id"),
        
        )

        try:
            data = sampler.sample()

            if progress_callback:
                progress_callback(90, tr("Finalizing results..."))

            # --- NEW: Reorientation logic ---
            if force_high_to_low:
                # The 3D grid and the band sides follow the reversal: rows
                # in reverse order and, since the direction of travel is
                # reversed, left and right swap (offsets change sign).
                valid_mean = [v for v in data["mean"] if v is not None]
                if len(valid_mean) > 1 and valid_mean[0] < valid_mean[-1]:
                    total = data["total_length_m"]
                    if data.get("grid_z"):
                        data["grid_z"] = [list(reversed(row)) for row in reversed(data["grid_z"])]
                        data["grid_distance"] = [round(total - d, 2) for d in reversed(data["grid_distance"])]
                    data["band_left"], data["band_right"] = (list(reversed(data["band_right"])),
                                                             list(reversed(data["band_left"])))
                # We package profiles for the utility
                profiles_to_flip = {
                    "mean": data["mean"], "min": data["min"], "max": data["max"],
                    "q1": data.get("q1"), "q3": data.get("q3"),
                    "relief": data.get("relief"), "hyps": data.get("hyps"),
                    "thi": data.get("thi"), "thi_star": data.get("thi_star"),
                    # Station positions follow the reversed profile, so the
                    # map marker stays on the right side of the line.
                    "station_x": data.get("station_x"), "station_y": data.get("station_y"),
                }
                new_dist, new_profs = reorient_profile_high_to_low(data["distances"], profiles_to_flip)
                
                # Update data dict
                data["distances"] = new_dist
                data.update(new_profs)
            # --------------------------------

            
            if smooth_win >= 3:
                # apply smoothing to all profiles that exist in the data dict
                keys_to_smooth = ["mean", "min", "max", "q1", "q3", "relief", "hyps", "thi", "thi_star"]
                
                for key in keys_to_smooth:
                    if data.get(key) is not None:
                        # Stations without data (None) stay gaps; each valid
                        # stretch is smoothed separately.
                        data[key] = smooth_with_gaps(data[key], smooth_win)

            # Auto tick intervals
            total_m   = data["total_length_m"]
            x_dtick   = self._nice_interval(total_m / 8)

            valid_mean = [v for v in data["mean"] if v is not None]
            if valid_mean:
                elev_range = max(valid_mean) - min(valid_mean)
                y_dtick    = self._nice_interval(elev_range / 6)
            else:
                y_dtick = 100

            data["x_dtick"] = x_dtick
            data["y_dtick"] = y_dtick

        except Exception as e:
            raise RuntimeError(tr(f"Swath sampling failed: {e}"))

        # Projected section: channels and points within the band, placed on
        # the plane of the profile (after the reorientation, so they follow
        # the distance axis the chart shows).
        stream_layer = kwargs.get("stream_layer")
        point_layer = kwargs.get("point_layer")
        if stream_layer is not None or point_layer is not None:
            if progress_callback:
                progress_callback(95, tr("Projecting channels and points..."))
            projected = project_features(reader, data, stream_layer, point_layer,
                                         kwargs.get("point_label_field"))
            data["projected_streams"] = projected["projected_streams"]
            data["projected_points"] = projected["projected_points"]
            data.setdefault("warnings", []).extend(projected["warnings"])

        # The secondary panel shows one transverse index: the raw HI of each
        # transversal, THi or THi* (Pérez-Peña et al., 2017).
        hyps_index = kwargs.get("hyps_index", "thi")
        if hyps_index not in HYPS_INDEX_LABELS:
            hyps_index = "thi"
        data["hyps_index"] = hyps_index
        data["hyps_label"] = HYPS_INDEX_LABELS[hyps_index]
        data["hyps_display"] = data.get(hyps_index)

        # Step 3 — Enrich with metadata
        data["dem_name"]           = dem_layer.name()
        data["line_name"]          = line_layer.name()
        data["crs_is_geographic"]  = reader.is_geographic
        data["crs_name"]           = reader.crs.authid()

        return data
    
    @staticmethod
    def _nice_interval(value: float) -> float:
        """
        Round value to a 'nice' number for axis ticks.
        e.g. 23456 → 5000, 187 → 50, 4500 → 1000
        """
       
        if value <= 0:
            return 1.0
        magnitude = 10 ** math.floor(math.log10(value))
        normalized = value / magnitude
        if normalized < 1.5:
            nice = 1
        elif normalized < 3:
            nice = 2
        elif normalized < 7:
            nice = 5
        else:
            nice = 10
        return nice * magnitude
