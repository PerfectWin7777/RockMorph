"""
processing_provider/fluvial_algorithm.py

"River profiles: chi, ksn, knickpoints and slope–area": the Fluvial Toolbox
for every basin, written as a line layer (one main river per basin), a
point layer of knickpoints and a line layer of k_sn segments, with optional
Monte Carlo intervals under DEM error.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from typing import List, Optional

from qgis.PyQt.QtCore import QVariant  # type: ignore
from qgis.core import (  # type: ignore
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes,
)

from ..tools.fluvial.engine import A0_DEFAULT, THETA_REF_DEFAULT, FluvialEngine
from ..core.run_capture import capture_run
from ..core.run_log import RUN_LOG
from .base import RockMorphAlgorithm, number_or_none, tr

KSN_METHODS = (("chi_slope", "Integral (chi–elevation slope)"),
               ("regression", "Regression (log S vs log A)"))

RIVER_COLUMNS = (
    ("length_km", "length_km"), ("theta_best", "theta_best"), ("theta_r2", "theta_best_r2"),
    ("theta_lo95", "theta_best_low"), ("theta_hi95", "theta_best_high"),
    ("ksn_mean", "ksn_mean"), ("ksn_max", "ksn_max"), ("sl_max", "sl_max"),
    ("slk_max", "slk_max"), ("chi_max", "chi_max"),
)
SLOPE_AREA_COLUMNS = ("sa_theta", "sa_ks", "sa_r2", "sa_thr_km2")


def channel_segment(slope_area: Optional[dict]) -> Optional[dict]:
    """The slope–area piece whose role is 'channel', or None."""
    if not slope_area:
        return None
    return next((s for s in slope_area.get("segments", []) if s.get("role") == "channel"), None)


def slope_area_values(slope_area: Optional[dict]) -> List[Optional[float]]:
    """θ, ks and R² of the channel piece and the proposed initiation area (km²)."""
    channel = channel_segment(slope_area)
    if not slope_area or channel is None:
        return [None, None, None, None]
    return [number_or_none(slope_area.get("concavity")), number_or_none(slope_area.get("steepness")),
            number_or_none(channel.get("r2")), number_or_none(slope_area.get("threshold_km2"))]


def river_uncertainty_values(result: dict) -> dict:
    """Best-θ interval of a river as flat keys (None without Monte Carlo)."""
    mc = result.get("uncertainty") or {}
    return {"theta_best_low": mc.get("theta_best_low"),
            "theta_best_high": mc.get("theta_best_high")}


class ChiProfilesAlgorithm(RockMorphAlgorithm):
    """Batch version of the Fluvial Toolbox."""

    NAME = "riverprofiles"
    DISPLAY = "River profiles: chi, ksn, knickpoints and slope–area"
    GROUP = "Rivers"
    GROUP_ID = "rivers"
    HELP = ("For every basin, extracts the main river from the stream layer, samples the DEM and "
            "the flow accumulation along it, and computes the chi coordinate (Perron & Royden, "
            "2013), the normalised steepness ksn, the best concavity, the SL and SLk indices "
            "and the knickpoints (BIC). The slope–area relation of the whole basin (Flint, 1974) "
            "gives the channel concavity, steepness, fit R² and a proposed channel-initiation "
            "area; 'sa_clear' is 1 when the channel law is clear (R² ≥ 0.5). Flow accumulation "
            "is computed with GRASS when no raster is given. With Monte Carlo draws > 0, every "
            "draw adds a Gaussian vertical DEM error of σ, correlated along the channel over L "
            "(Hunter & Goodchild, 1997), and repeats the χ–z analysis: 95 % intervals of each "
            "segment ksn (ksn_lo95, ksn_hi95) and of the best θ, the share of draws that "
            "find each knickpoint ('support') and the 95 % interval of its position "
            "(pos_lo95, pos_hi95, metres from the source).")

    DEM = "DEM"
    BASINS = "BASINS"
    STREAMS = "STREAMS"
    FAC = "FAC"
    LABEL_FIELD = "LABEL_FIELD"
    THETA = "THETA_REF"
    A0 = "A0"
    KNICKPOINTS = "N_KNICKPOINTS"
    KSN_METHOD = "KSN_METHOD"
    NETWORK_THRESHOLD = "NETWORK_THRESHOLD_KM2"
    DRAWS = "MC_DRAWS"
    SIGMA = "MC_ELEVATION_ERROR"
    CORRELATION = "MC_CORRELATION_LENGTH"
    SEED = "MC_SEED"
    OUTPUT = "OUTPUT"
    OUTPUT_KNICKPOINTS = "OUTPUT_KNICKPOINTS"
    OUTPUT_SEGMENTS = "OUTPUT_SEGMENTS"

    def initAlgorithm(self, config=None) -> None:
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, tr("DEM")))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.BASINS, tr("Basins"), [QgsProcessing.TypeVectorPolygon]))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.STREAMS, tr("Stream network"), [QgsProcessing.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterRasterLayer(
            self.FAC, tr("Flow accumulation (optional, cells)"), optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.LABEL_FIELD, tr("Basin label field"), parentLayerParameterName=self.BASINS,
            optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.THETA, tr("Reference concavity θref"), QgsProcessingParameterNumber.Double,
            defaultValue=THETA_REF_DEFAULT, minValue=0.05, maxValue=1.5))
        self.addParameter(QgsProcessingParameterNumber(
            self.A0, tr("Reference area A0 (m²)"), QgsProcessingParameterNumber.Double,
            defaultValue=A0_DEFAULT, minValue=1e-6))
        self.addParameter(QgsProcessingParameterNumber(
            self.KNICKPOINTS, tr("Maximum knickpoints per river"),
            QgsProcessingParameterNumber.Integer, defaultValue=3, minValue=0, maxValue=20))
        self.addParameter(QgsProcessingParameterEnum(
            self.KSN_METHOD, tr("ksn method"), options=[label for _, label in KSN_METHODS],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            self.NETWORK_THRESHOLD, tr("Channel network threshold for slope–area (km²)"),
            QgsProcessingParameterNumber.Double, defaultValue=1.0, minValue=0.0001))
        self.addParameter(QgsProcessingParameterNumber(
            self.DRAWS, tr("Monte Carlo draws (0 = no uncertainty)"),
            QgsProcessingParameterNumber.Integer, defaultValue=0, minValue=0, maxValue=20000))
        self.addParameter(QgsProcessingParameterNumber(
            self.SIGMA, tr("DEM vertical error σ (m)"), QgsProcessingParameterNumber.Double,
            defaultValue=2.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.CORRELATION, tr("Error correlation length along the channel (m)"),
            QgsProcessingParameterNumber.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.SEED, tr("Random seed"), QgsProcessingParameterNumber.Integer,
            defaultValue=0, minValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, tr("Main rivers"), QgsProcessing.TypeVectorLine))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_KNICKPOINTS, tr("Knickpoints"), QgsProcessing.TypeVectorPoint))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_SEGMENTS, tr("ksn segments"), QgsProcessing.TypeVectorLine,
            optional=True, createByDefault=True))

    def processAlgorithm(self, parameters, context, feedback):
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        basins = self.parameterAsVectorLayer(parameters, self.BASINS, context)
        streams = self.parameterAsVectorLayer(parameters, self.STREAMS, context)
        if dem is None or basins is None or streams is None:
            raise QgsProcessingException(tr("A DEM, a basin layer and a stream layer are required."))
        settings = dict(
            dem_layer=dem, basin_layer=basins, stream_layer=streams,
            fac_layer=self.parameterAsRasterLayer(parameters, self.FAC, context),
            label_field=self.parameterAsString(parameters, self.LABEL_FIELD, context) or None,
            theta_ref=self.parameterAsDouble(parameters, self.THETA, context),
            a0=self.parameterAsDouble(parameters, self.A0, context),
            n_knickpoints=self.parameterAsInt(parameters, self.KNICKPOINTS, context),
            ksn_method=KSN_METHODS[self.parameterAsEnum(parameters, self.KSN_METHOD, context)][0],
            chi_network=True,
            network_threshold_km2=self.parameterAsDouble(parameters, self.NETWORK_THRESHOLD, context),
            uncertainty_draws=self.parameterAsInt(parameters, self.DRAWS, context),
            elevation_error_m=self.parameterAsDouble(parameters, self.SIGMA, context),
            correlation_length_m=self.parameterAsDouble(parameters, self.CORRELATION, context),
            uncertainty_seed=self.parameterAsInt(parameters, self.SEED, context))
        output = FluvialEngine().compute(progress_callback=self.progress_bridge(feedback, 0.0, 95.0),
                                         **settings)
        for message in output.get("warnings", []):
            feedback.pushWarning(str(message))
        results = output.get("results", [])
        if not results:
            raise QgsProcessingException(tr("No river could be analysed; see the warnings above."))
        RUN_LOG.add(capture_run("fluvial", settings, origin="processing",
                                summary={"n_basins": len(results)}))
        outputs = {
            self.OUTPUT: self._write_rivers(parameters, context, results, streams.crs()),
            self.OUTPUT_KNICKPOINTS: self._write_knickpoints(parameters, context, results,
                                                             streams.crs()),
        }
        segments = self._write_segments(parameters, context, results, streams.crs())
        if segments is not None:
            outputs[self.OUTPUT_SEGMENTS] = segments
        return outputs

    def _write_rivers(self, parameters, context, results, crs):
        fields = QgsFields()
        fields.append(QgsField("basin", QVariant.String))
        fields.append(QgsField("basin_fid", QVariant.Int))
        for name, _ in RIVER_COLUMNS:
            fields.append(QgsField(name, QVariant.Double))
        fields.append(QgsField("n_knick", QVariant.Int))
        for name in SLOPE_AREA_COLUMNS:
            fields.append(QgsField(name, QVariant.Double))
        fields.append(QgsField("sa_clear", QVariant.Int))
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                             QgsWkbTypes.LineString, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))
        for r in results:
            feature = QgsFeature(fields)
            feature.setGeometry(r["geom"])
            slope_area = r.get("slope_area")
            clear = None if not slope_area else int(bool(slope_area.get("fluvial_clear")))
            values = dict(r)
            values.update(river_uncertainty_values(r))
            feature.setAttributes(
                [str(r["label"]), int(r["fid"])]
                + [number_or_none(values.get(key)) for _, key in RIVER_COLUMNS]
                + [len(r.get("knickpoints", []))]
                + slope_area_values(slope_area) + [clear])
            sink.addFeature(feature, QgsFeatureSink.FastInsert)
        return dest_id

    def _write_knickpoints(self, parameters, context, results, crs):
        """Knickpoints on the river: distances from the source, in metres."""
        fields = QgsFields()
        for name, kind in (("basin", QVariant.String), ("rank", QVariant.Int),
                           ("chi", QVariant.Double), ("dist_m", QVariant.Double),
                           ("elev_m", QVariant.Double), ("rss_gain", QVariant.Double),
                           ("support", QVariant.Double), ("pos_lo95", QVariant.Double),
                           ("pos_hi95", QVariant.Double)):
            fields.append(QgsField(name, kind))
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT_KNICKPOINTS, context, fields,
                                             QgsWkbTypes.Point, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT_KNICKPOINTS))
        for r in results:
            distances = r["distances_m"]
            geometry = r["geom"]
            total_m = float(distances[-1]) if len(distances) else 0.0
            # interpolate() works in CRS units: the fraction of the profile
            # length is the fraction of the geometry length (geographic CRS).
            factor = geometry.length() / total_m if total_m > 0 else 1.0
            for kp in r.get("knickpoints", []):
                index = int(kp.get("idx", 0))
                distance = float(distances[index]) if index < len(distances) else 0.0
                feature = QgsFeature(fields)
                feature.setGeometry(geometry.interpolate(distance * factor))
                feature.setAttributes([str(r["label"]), kp.get("rank"), number_or_none(kp.get("chi")),
                                       round(distance, 1), number_or_none(kp.get("elev_m")),
                                       number_or_none(kp.get("rss_gain")),
                                       number_or_none(kp.get("support")),
                                       number_or_none(kp.get("dist_lo95")),
                                       number_or_none(kp.get("dist_hi95"))])
                sink.addFeature(feature, QgsFeatureSink.FastInsert)
        return dest_id

    def _write_segments(self, parameters, context, results, crs):
        """k_sn segments between knickpoints, cut out of each main river."""
        fields = QgsFields()
        for name, kind in (("basin", QVariant.String), ("segment", QVariant.Int),
                           ("ksn", QVariant.Double), ("ksn_lo95", QVariant.Double),
                           ("ksn_hi95", QVariant.Double), ("m_chi", QVariant.Double),
                           ("r2", QVariant.Double), ("start_m", QVariant.Double),
                           ("end_m", QVariant.Double)):
            fields.append(QgsField(name, kind))
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT_SEGMENTS, context, fields,
                                             QgsWkbTypes.LineString, crs)
        if sink is None:
            return None
        for r in results:
            distances = r["distances_m"]
            geometry = r["geom"]
            total_m = float(distances[-1]) if len(distances) else 0.0
            factor = geometry.length() / total_m if total_m > 0 else 1.0
            for number, seg in enumerate(r.get("ksn_segments", []), start=1):
                start = float(distances[seg["idx_start"]])
                end = float(distances[seg["idx_end"]])
                feature = QgsFeature(fields)
                feature.setGeometry(QgsGeometry(
                    geometry.constGet().curveSubstring(start * factor, end * factor)))
                feature.setAttributes([
                    str(r["label"]), number, number_or_none(seg.get("ksn")),
                    number_or_none(seg.get("ksn_low")), number_or_none(seg.get("ksn_high")),
                    number_or_none(seg.get("m_chi")), number_or_none(seg.get("r2")),
                    round(start, 1), round(end, 1)])
                sink.addFeature(feature, QgsFeatureSink.FastInsert)
        return dest_id
