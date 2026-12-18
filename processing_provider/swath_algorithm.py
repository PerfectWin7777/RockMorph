"""
processing_provider/swath_algorithm.py

"Swath profile": statistics of a band along a line (min, max, mean,
quartiles, local relief, THi and THi*), one point per station, and the
optional projected section of a stream and a point layer.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from qgis.PyQt.QtCore import QVariant  # type: ignore
from qgis.core import (  # type: ignore
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes,
)

from ..tools.swath.engine import SwathEngine
from ..core.run_capture import capture_run
from ..core.run_log import RUN_LOG
from .base import RockMorphAlgorithm, number_or_none, tr

STATION_COLUMNS = ("min", "max", "mean", "q1", "q3", "relief", "hyps", "thi", "thi_star")


class SwathProfileAlgorithm(RockMorphAlgorithm):
    """Batch version of the Swath Profile tool."""

    NAME = "swathprofile"
    DISPLAY = "Swath profile"
    GROUP = "Profiles"
    GROUP_ID = "profiles"
    HELP = ("Samples the DEM across a band of the given width along the first line of the "
            "layer and writes one point per station with its distance along the line and the "
            "band statistics: minimum, maximum, mean, first and third quartiles, local relief "
            "(max − min), the hypsometric index of the cross-section and the transverse "
            "hypsometric indices THi and THi*. Optionally, a stream layer and a point layer "
            "(knickpoints, samples) are projected onto the line inside the band: each vertex "
            "gets its distance along the profile, its DEM elevation and its signed offset to "
            "the line (left positive).")

    DEM = "DEM"
    LINE = "LINE"
    WIDTH = "WIDTH_M"
    STATIONS = "N_STATIONS"
    TRANSVERSAL = "N_TRANSVERSAL"
    HIGH_TO_LOW = "HIGH_TO_LOW"
    STREAMS = "STREAMS"
    POINTS = "POINTS"
    LABEL_FIELD = "POINT_LABEL_FIELD"
    OUTPUT = "OUTPUT"
    OUTPUT_STREAMS = "OUTPUT_STREAMS"
    OUTPUT_POINTS = "OUTPUT_POINTS"

    def initAlgorithm(self, config=None) -> None:
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, tr("DEM")))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.LINE, tr("Profile line (first feature)"), [QgsProcessing.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterNumber(
            self.WIDTH, tr("Band width (m)"), QgsProcessingParameterNumber.Double,
            defaultValue=1000.0, minValue=1.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.STATIONS, tr("Number of stations along the line"),
            QgsProcessingParameterNumber.Integer, defaultValue=200, minValue=2))
        self.addParameter(QgsProcessingParameterNumber(
            self.TRANSVERSAL, tr("Samples across the band"),
            QgsProcessingParameterNumber.Integer, defaultValue=50, minValue=3))
        self.addParameter(QgsProcessingParameterBoolean(
            self.HIGH_TO_LOW, tr("Orient the profile from high to low"), defaultValue=False))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.STREAMS, tr("Streams to project (optional)"), [QgsProcessing.TypeVectorLine],
            optional=True))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.POINTS, tr("Points to project (optional)"), [QgsProcessing.TypeVectorPoint],
            optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.LABEL_FIELD, tr("Point label field"), parentLayerParameterName=self.POINTS,
            optional=True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, tr("Swath stations"), QgsProcessing.TypeVectorPoint))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_STREAMS, tr("Projected streams"), QgsProcessing.TypeVector,
            optional=True, createByDefault=False))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_POINTS, tr("Projected points"), QgsProcessing.TypeVector,
            optional=True, createByDefault=False))

    def processAlgorithm(self, parameters, context, feedback):
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        line = self.parameterAsVectorLayer(parameters, self.LINE, context)
        if dem is None or line is None or line.featureCount() == 0:
            raise QgsProcessingException(tr("A DEM and a line layer with one line are required."))
        settings = dict(
            dem_layer=dem, line_layer=line,
            width_m=self.parameterAsDouble(parameters, self.WIDTH, context),
            n_stations=self.parameterAsInt(parameters, self.STATIONS, context),
            n_transversal=self.parameterAsInt(parameters, self.TRANSVERSAL, context),
            force_high_to_low=self.parameterAsBool(parameters, self.HIGH_TO_LOW, context),
            compute_q=True, compute_relief=True, compute_hyps=True,
            stream_layer=self.parameterAsVectorLayer(parameters, self.STREAMS, context),
            point_layer=self.parameterAsVectorLayer(parameters, self.POINTS, context),
            point_label_field=self.parameterAsString(parameters, self.LABEL_FIELD, context) or None)
        data = SwathEngine().compute(progress_callback=self.progress_bridge(feedback, 0.0, 90.0), **settings)
        for message in data.get("warnings", []):
            feedback.pushWarning(str(message))
        RUN_LOG.add(capture_run("swath", settings, origin="processing"))

        results = {self.OUTPUT: self._write_stations(parameters, context, data, dem.crs())}
        projected = (
            (self.OUTPUT_STREAMS, data.get("projected_streams"), ("distance", "z", "offset")),
            (self.OUTPUT_POINTS, data.get("projected_points"), ("label", "distance", "z", "offset")),
        )
        for key, table, columns in projected:
            if parameters.get(key) is None or not table:
                continue
            results[key] = self._write_table(parameters, context, key, table, columns)
        feedback.setProgress(100.0)
        return results

    def _write_stations(self, parameters, context, data, crs):
        """One point per station (DEM CRS) with its distance and statistics."""
        fields = QgsFields()
        fields.append(QgsField("distance_m", QVariant.Double))
        present = [c for c in STATION_COLUMNS if data.get(c)]
        for column in present:
            fields.append(QgsField(column, QVariant.Double))
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                             QgsWkbTypes.Point, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))
        xs, ys = data.get("station_x") or [], data.get("station_y") or []
        for i, distance in enumerate(data["distances"]):
            feature = QgsFeature(fields)
            if i < len(xs) and xs[i] is not None and ys[i] is not None:
                feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(xs[i], ys[i])))
            feature.setAttributes([number_or_none(distance)]
                                  + [number_or_none(data[c][i]) for c in present])
            sink.addFeature(feature, QgsFeatureSink.FastInsert)
        return dest_id

    def _write_table(self, parameters, context, key, table, columns):
        """A table without geometry: one row per projected vertex or point."""
        fields = QgsFields()
        for column in columns:
            fields.append(QgsField(column, QVariant.String if column == "label" else QVariant.Double))
        sink, dest_id = self.parameterAsSink(parameters, key, context, fields, QgsWkbTypes.NoGeometry)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, key))
        for i in range(len(table["distance"])):
            feature = QgsFeature(fields)
            feature.setAttributes([str(table[c][i]) if c == "label" else number_or_none(table[c][i])
                                   for c in columns])
            sink.addFeature(feature, QgsFeatureSink.FastInsert)
        return dest_id
