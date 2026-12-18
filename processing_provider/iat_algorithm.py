"""
processing_provider/iat_algorithm.py

"Relative active tectonics index (Iat)": El Hamdouni et al. (2008) from the
index fields of a basin layer, each scored with its published classes.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np  # type: ignore
from qgis.PyQt.QtCore import QVariant  # type: ignore
from qgis.core import (  # type: ignore
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingFeatureSource,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
)

from ..core.indices.iat_uncertainty import iat_uncertainty
from ..core.indices.multicriteria import (
    IAT_CLASSIFICATION,
    IAT_COMPONENTS,
    class_scores,
    default_component_scheme,
    relative_active_tectonics,
)
from ..core.run_capture import capture_run
from ..core.run_log import RUN_LOG
from .base import RockMorphAlgorithm, number_or_none, tr


class IatAlgorithm(RockMorphAlgorithm):
    """Batch version of the Iat tool, with the published default scores."""

    NAME = "iat"
    DISPLAY = "Relative active tectonics index (Iat)"
    GROUP = "Tectonic geomorphology"
    GROUP_ID = "tectonic"
    HELP = ("Iat of El Hamdouni et al. (2008, doi:10.1016/j.geomorph.2007.08.004): mean of the "
            "class scores of the component indices (1 = most active), classified in four "
            "classes (1: Iat < 1.5, very high; 2: 1.5–2; 3: 2–2.5; 4: ≥ 2.5, low). Fields named "
            "after a catalogue index (SL, AF, HI, VF, Bs…) are scored with its published "
            "classes; any other field is taken as a class score already. The output keeps the "
            "input fields and adds <field>_iat, Iat, Iat_class, Iat_n (components used) and "
            "Iat_label. With Monte Carlo draws > 0, every component value receives a Gaussian "
            "error of the given relative size, is re-scored and the Iat recomputed; the output "
            "then also holds Iat_lo95 and Iat_hi95 (95 % interval of the score), Iat_p1 to "
            "Iat_p4 (probability of each class), Iat_stab (probability of the class computed "
            "from the measured values) and <field>_flip (share of draws where the component "
            "changes class). Components already given as class scores are kept fixed.")

    INPUT = "INPUT"
    FIELDS = "FIELDS"
    MIN_COMPONENTS = "MIN_COMPONENTS"
    MC_DRAWS = "MC_DRAWS"
    RELATIVE_ERROR = "RELATIVE_ERROR"
    MC_SEED = "MC_SEED"
    OUTPUT = "OUTPUT"

    def initAlgorithm(self, config=None) -> None:
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.INPUT, tr("Basins with index fields"), [QgsProcessing.TypeVector]))
        self.addParameter(QgsProcessingParameterField(
            self.FIELDS, tr("Component index fields"), defaultValue=list(IAT_COMPONENTS),
            parentLayerParameterName=self.INPUT, type=QgsProcessingParameterField.Numeric,
            allowMultiple=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.MIN_COMPONENTS, tr("Minimum number of scored components"),
            QgsProcessingParameterNumber.Integer, defaultValue=1, minValue=1))
        self.addParameter(QgsProcessingParameterNumber(
            self.MC_DRAWS, tr("Monte Carlo draws for the uncertainty (0 = off)"),
            QgsProcessingParameterNumber.Integer, defaultValue=0, minValue=0, maxValue=100000))
        self.addParameter(QgsProcessingParameterNumber(
            self.RELATIVE_ERROR, tr("Relative error of the component values (%)"),
            QgsProcessingParameterNumber.Double, defaultValue=10.0, minValue=0.0, maxValue=100.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.MC_SEED, tr("Random seed"), QgsProcessingParameterNumber.Integer,
            defaultValue=0, minValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, tr("Iat")))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))
        names = self.parameterAsStrings(parameters, self.FIELDS, context)
        missing = [n for n in names if source.fields().indexOf(n) < 0]
        if missing:
            raise QgsProcessingException(tr("Field(s) not in the layer: {0}.").format(", ".join(missing)))
        if not names:
            raise QgsProcessingException(tr("Choose at least one component field."))
        minimum = self.parameterAsInt(parameters, self.MIN_COMPONENTS, context)
        if minimum > len(names):
            raise QgsProcessingException(tr("The minimum number of components exceeds the "
                                            "number of fields."))

        # The Iat reads attributes only: an invalid basin outline (common in
        # digitised basins) must not stop it, so the geometry check is off.
        features = list(source.getFeatures(QgsFeatureRequest(),
                                           QgsProcessingFeatureSource.FlagSkipGeometryValidityChecks))
        draws = self.parameterAsInt(parameters, self.MC_DRAWS, context)
        relative_error = self.parameterAsDouble(parameters, self.RELATIVE_ERROR, context) / 100.0
        seed = self.parameterAsInt(parameters, self.MC_SEED, context)

        scores: Dict[str, np.ndarray] = {}
        schemes: Dict[str, object] = {}
        raw: Dict[str, list] = {}
        scheme_objects: Dict[str, object] = {}
        for name in names:
            values = [number_or_none(f[name]) for f in features]
            raw[name] = values
            scheme = default_component_scheme(name)
            scheme_objects[name] = scheme
            schemes[name] = scheme.label if scheme is not None else None
            if scheme is None:
                feedback.pushInfo(tr("{0}: values used as class scores.").format(name))
                scores[name] = np.array([np.nan if v is None else v for v in values], dtype=float)
            else:
                feedback.pushInfo(tr("{0}: scored with '{1}'.").format(name, scheme.label))
                scores[name] = class_scores(values, scheme)
        result = relative_active_tectonics(scores, IAT_CLASSIFICATION, minimum)
        spread = None
        if draws > 0:
            spread = iat_uncertainty(raw, scheme_objects, relative_error=relative_error,
                                     draws=draws, final=IAT_CLASSIFICATION,
                                     min_components=minimum, seed=seed)

        fields = QgsFields(source.fields())
        added: List[QgsField] = [QgsField(f"{n}_iat", QVariant.Double) for n in names]
        added += [QgsField("Iat", QVariant.Double), QgsField("Iat_class", QVariant.Int),
                  QgsField("Iat_n", QVariant.Int), QgsField("Iat_label", QVariant.String)]
        if spread is not None:
            added += [QgsField("Iat_lo95", QVariant.Double), QgsField("Iat_hi95", QVariant.Double)]
            added += [QgsField(f"Iat_p{k}", QVariant.Double) for k in spread.class_numbers]
            added += [QgsField("Iat_stab", QVariant.Double)]
            added += [QgsField(f"{n}_flip", QVariant.Double) for n in names]
        for field in added:
            fields.append(field)
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                             source.wkbType(), source.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        for row, feature in enumerate(features):
            if feedback.isCanceled():
                break
            out = QgsFeature(fields)
            out.setGeometry(feature.geometry())
            attributes = list(feature.attributes())
            attributes += [number_or_none(scores[n][row]) for n in names]
            score = number_or_none(result.score[row])
            attributes += [score, None if score is None else int(result.class_number[row]),
                           int(result.n_used[row]), result.class_label[row]]
            if spread is not None:
                attributes += [number_or_none(spread.score_low[row]),
                               number_or_none(spread.score_high[row])]
                attributes += [number_or_none(p) for p in spread.class_probability[row]]
                attributes += [number_or_none(spread.class_stability[row])]
                attributes += [number_or_none(spread.component_flip[n][row]) for n in names]
            out.setAttributes(attributes)
            sink.addFeature(out, QgsFeatureSink.FastInsert)
            feedback.setProgress(100.0 * (row + 1) / max(1, len(features)))
        input_layer = self.parameterAsVectorLayer(parameters, self.INPUT, context)
        RUN_LOG.add(capture_run("iat", {
            "input_layer": input_layer, "fields": names, "schemes": schemes,
            "min_components": minimum, "final_classification": IAT_CLASSIFICATION.label,
            "uncertainty_draws": draws, "relative_error": relative_error, "uncertainty_seed": seed},
            origin="processing", summary={"n_basins": len(features)}))
        return {self.OUTPUT: dest_id}
