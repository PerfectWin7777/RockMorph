"""
processing_provider/methods_algorithm.py

Processing algorithm writing the Methods paragraph, the references, the
BibTeX file and the JSON recipe of the runs logged in this QGIS session
(core/run_log.py, core/methods.py). Placed at the end of a graphical model,
it documents the runs of the model itself.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from qgis.core import (  # type: ignore
    QgsProcessingException, QgsProcessingParameterBoolean,
    QgsProcessingParameterFileDestination, QgsProcessingParameterNumber,
)

from ..core.methods import methods_text, reference_list, to_bibtex
from ..core.run_capture import versions
from ..core.run_log import RUN_LOG, RunLog
from .base import RockMorphAlgorithm, tr


class ExportMethodsAlgorithm(RockMorphAlgorithm):
    """Methods paragraph, references, BibTeX and recipe of the logged runs."""

    NAME = "exportmethods"
    DISPLAY = "Export Methods paragraph, references and recipe"
    GROUP = "Reporting"
    GROUP_ID = "reporting"
    HELP = ("Writes, for the RockMorph runs of this QGIS session (panels and Processing), a "
            "Methods paragraph in English stating the data, every parameter value and the "
            "publications of each method, with its reference list; a BibTeX file; and a JSON "
            "recipe holding the inputs and settings of every run. LAST_RUNS keeps only the last "
            "runs (0 = all), e.g. those of a model. The paragraph is a draft to read and adapt.")

    OUTPUT_TEXT = "OUTPUT_TEXT"
    OUTPUT_BIBTEX = "OUTPUT_BIBTEX"
    OUTPUT_RECIPE = "OUTPUT_RECIPE"
    LAST_RUNS = "LAST_RUNS"
    CLEAR = "CLEAR"

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterNumber(
            self.LAST_RUNS, tr("Only the last runs (0 = all)"), QgsProcessingParameterNumber.Integer,
            defaultValue=0, minValue=0))
        self.addParameter(QgsProcessingParameterBoolean(
            self.CLEAR, tr("Clear the run log afterwards"), defaultValue=False))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.OUTPUT_TEXT, tr("Methods and references (text)"), tr("Text files (*.txt *.md)")))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.OUTPUT_BIBTEX, tr("BibTeX"), tr("BibTeX (*.bib)"), optional=True,
            createByDefault=False))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.OUTPUT_RECIPE, tr("Recipe (JSON)"), tr("JSON (*.json)"), optional=True,
            createByDefault=False))

    def processAlgorithm(self, parameters, context, feedback):
        entries = RUN_LOG.entries()
        last = self.parameterAsInt(parameters, self.LAST_RUNS, context)
        if last:
            entries = entries[-last:]
        if not entries:
            raise QgsProcessingException(tr("No RockMorph run has been logged in this session yet."))
        info = versions()
        refs = reference_list(entries)
        text = methods_text(entries, info) + "\n\nReferences\n\n" + "\n\n".join(r.text() for r in refs) + "\n"
        results = {}
        outputs = [(self.OUTPUT_TEXT, text), (self.OUTPUT_BIBTEX, to_bibtex(refs))]
        recipe = RunLog()
        for entry in entries:
            recipe.add(entry)
        outputs.append((self.OUTPUT_RECIPE, recipe.to_json(info)))
        for key, content in outputs:
            path = self.parameterAsFileOutput(parameters, key, context)
            if not path:
                continue
            try:
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(content)
            except OSError as error:
                raise QgsProcessingException(tr("Cannot write {0}: {1}").format(path, error))
            results[key] = path
        feedback.pushInfo(tr("{0} run(s) described, {1} reference(s).").format(len(entries), len(refs)))
        if self.parameterAsBool(parameters, self.CLEAR, context):
            RUN_LOG.clear()
        return results
