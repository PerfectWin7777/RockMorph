"""
processing_provider/morphometry_algorithm.py

"Morphometric indices of basins": the indices of the catalogue for every
basin of a polygon layer, with their published default classification.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from typing import List

from qgis.core import (  # type: ignore
    QgsFeatureSink,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterString,
    QgsProcessingParameterVectorLayer,
)

from ..core.indices import INDEX_BY_KEY, PRESETS, SPECS
from ..tools.morphometry.engine import (
    IndexSelection,
    build_result_layer,
    collect_request,
    run_morphometry,
)
from ..core.run_capture import capture_run, morphometry_summary
from ..core.run_log import RUN_LOG
from .base import RockMorphAlgorithm, tr

ALL_INDICES = "All indices (non-experimental)"


def selected_keys(preset: str, extra: str) -> List[str]:
    """
    Index keys of ``preset`` plus the comma-separated ``extra`` keys, in
    order and without duplicates. Raises QgsProcessingException on an
    unknown key, naming it.
    """
    if preset == ALL_INDICES:
        keys = [spec.key for spec in SPECS if not spec.experimental]
    else:
        keys = list(PRESETS.get(preset, ()))
    for key in (k.strip() for k in (extra or "").replace(";", ",").split(",")):
        if key and key not in keys:
            keys.append(key)
    unknown = [k for k in keys if k not in INDEX_BY_KEY]
    if unknown:
        raise QgsProcessingException(tr("Unknown index key(s): {0}.").format(", ".join(unknown)))
    if not keys:
        raise QgsProcessingException(tr("Choose a preset or type at least one index key."))
    return keys


class MorphometricIndicesAlgorithm(RockMorphAlgorithm):
    """Batch version of the Morphometric Indices tool."""

    NAME = "morphometricindices"
    DISPLAY = "Morphometric indices of basins"
    GROUP = "Tectonic geomorphology"
    GROUP_ID = "tectonic"
    HELP = ("Computes morphometric indices for every basin of a polygon layer "
            "(geometry, relief and hypsometry, drainage network, main channel, active "
            "tectonics), each with its published default classification. The output "
            "fields are named after the index keys (plus <key>_class and <key>_score), "
            "so the result feeds the 'Relative active tectonics index (Iat)' algorithm "
            "directly. Index keys are those of the Morphometric Indices tool (e.g. SL, AF, "
            "HI, VF, Bs, Rf, Dd).")

    DEM = "DEM"
    BASINS = "BASINS"
    ID_FIELD = "ID_FIELD"
    LABEL_FIELD = "LABEL_FIELD"
    PRESET = "PRESET"
    EXTRA = "EXTRA_INDICES"
    STREAMS = "STREAMS"
    ORDER_FIELD = "ORDER_FIELD"
    THRESHOLD = "CHANNEL_THRESHOLD_KM2"
    OUTPUT = "OUTPUT"

    def _presets(self) -> List[str]:
        return list(PRESETS) + [ALL_INDICES]

    def initAlgorithm(self, config=None) -> None:
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, tr("DEM")))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.BASINS, tr("Basins"), [QgsProcessing.TypeVectorPolygon]))
        self.addParameter(QgsProcessingParameterField(
            self.ID_FIELD, tr("Basin id field"), parentLayerParameterName=self.BASINS, optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.LABEL_FIELD, tr("Basin label field"), parentLayerParameterName=self.BASINS,
            optional=True))
        self.addParameter(QgsProcessingParameterEnum(
            self.PRESET, tr("Index set"), options=self._presets(), defaultValue=0))
        self.addParameter(QgsProcessingParameterString(
            self.EXTRA, tr("Additional index keys (comma-separated)"), optional=True))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.STREAMS, tr("Stream network (optional, otherwise derived from the DEM)"),
            [QgsProcessing.TypeVectorLine], optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.ORDER_FIELD, tr("Stream order field"), parentLayerParameterName=self.STREAMS,
            optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.THRESHOLD, tr("Channel initiation area (km²)"),
            QgsProcessingParameterNumber.Double, defaultValue=1.0, minValue=0.0001))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, tr("Morphometric indices"), QgsProcessing.TypeVectorPolygon))

    def processAlgorithm(self, parameters, context, feedback):
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        basins = self.parameterAsVectorLayer(parameters, self.BASINS, context)
        if dem is None or basins is None:
            raise QgsProcessingException(tr("A DEM and a basin layer are required."))
        preset = self._presets()[self.parameterAsEnum(parameters, self.PRESET, context)]
        keys = selected_keys(preset, self.parameterAsString(parameters, self.EXTRA, context))
        selections = [IndexSelection(key, {}, INDEX_BY_KEY[key].classification()) for key in keys]

        request = collect_request(
            dem, basins,
            self.parameterAsString(parameters, self.ID_FIELD, context),
            self.parameterAsString(parameters, self.LABEL_FIELD, context),
            False, selections,
            stream_layer=self.parameterAsVectorLayer(parameters, self.STREAMS, context),
            order_field=self.parameterAsString(parameters, self.ORDER_FIELD, context),
            channel_threshold_km2=self.parameterAsDouble(parameters, self.THRESHOLD, context))
        if not request.basins:
            raise QgsProcessingException(tr("The basin layer has no polygon."))
        feedback.pushInfo(tr("{0} indices for {1} basin(s).").format(len(keys), len(request.basins)))

        result = run_morphometry(request, self.progress_bridge(feedback), feedback.isCanceled)
        layer = build_result_layer(result, "morphometry")
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT, context, layer.fields(),
                                             layer.wkbType(), layer.crs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))
        for feature in layer.getFeatures():
            sink.addFeature(feature, QgsFeatureSink.FastInsert)
        for basin in result.rows:
            for message in basin.warnings:
                feedback.pushWarning(f"{basin.label}: {message}")
        RUN_LOG.add(capture_run("morphometry", {
            "dem_layer": dem, "basin_layer": basins,
            "stream_layer": self.parameterAsVectorLayer(parameters, self.STREAMS, context),
            "channel_threshold_km2": request.channel_threshold_km2},
            origin="processing", summary=morphometry_summary(request)))
        return {self.OUTPUT: dest_id}
