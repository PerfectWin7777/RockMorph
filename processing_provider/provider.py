"""
processing_provider/provider.py

The "RockMorph" provider of the Processing toolbox.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from qgis.PyQt.QtGui import QIcon  # type: ignore
from qgis.core import QgsProcessingProvider  # type: ignore

from .base import ICON_PATH
from .fluvial_algorithm import ChiProfilesAlgorithm
from .iat_algorithm import IatAlgorithm
from .methods_algorithm import ExportMethodsAlgorithm
from .morphometry_algorithm import MorphometricIndicesAlgorithm
from .swath_algorithm import SwathProfileAlgorithm


class RockMorphProvider(QgsProcessingProvider):
    """Registers every RockMorph algorithm under the id ``rockmorph``."""

    def id(self) -> str:
        return "rockmorph"

    def name(self) -> str:
        return "RockMorph"

    def longName(self) -> str:
        return "RockMorph — quantitative geomorphology"

    def icon(self) -> QIcon:
        return QIcon(ICON_PATH)

    def loadAlgorithms(self) -> None:
        for algorithm in (MorphometricIndicesAlgorithm(), IatAlgorithm(),
                          ChiProfilesAlgorithm(), SwathProfileAlgorithm(),
                          ExportMethodsAlgorithm()):
            self.addAlgorithm(algorithm)
