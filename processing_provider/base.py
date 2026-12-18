"""
processing_provider/base.py

Shared base of the RockMorph Processing algorithms: names, help text,
progress bridge between an engine callback and the Processing feedback.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import math
import os
from typing import Callable, Optional

from qgis.PyQt.QtCore import QCoreApplication  # type: ignore
from qgis.PyQt.QtGui import QIcon  # type: ignore
from qgis.core import QgsProcessingAlgorithm, QgsProcessingFeedback  # type: ignore

ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icon.png")


def tr(text: str) -> str:
    """Translate ``text`` in the RockMorph Processing context."""
    return QCoreApplication.translate("RockMorphProcessing", text)


def number_or_none(value) -> Optional[float]:
    """Finite float, or None (NULL attribute) for None, NaN and infinities."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class RockMorphAlgorithm(QgsProcessingAlgorithm):
    """
    Base class: subclasses set ``NAME``, ``DISPLAY``, ``GROUP``, ``GROUP_ID``
    and ``HELP`` and implement ``initAlgorithm`` / ``processAlgorithm``.
    """

    NAME = ""
    DISPLAY = ""
    GROUP = ""
    GROUP_ID = ""
    HELP = ""

    def name(self) -> str:
        return self.NAME

    def displayName(self) -> str:
        return tr(self.DISPLAY)

    def group(self) -> str:
        return tr(self.GROUP)

    def groupId(self) -> str:
        return self.GROUP_ID

    def shortHelpString(self) -> str:
        return tr(self.HELP)

    def icon(self) -> QIcon:
        return QIcon(ICON_PATH)

    def createInstance(self):
        return type(self)()

    @staticmethod
    def progress_bridge(feedback: QgsProcessingFeedback,
                        start: float = 0.0, end: float = 100.0) -> Callable[[float, str], None]:
        """
        Engine callback ``(percent, message)`` mapped onto ``[start, end]``
        of the Processing progress bar; messages go to the log.
        """
        def report(percent, message="") -> None:
            feedback.setProgress(start + (end - start) * float(percent) / 100.0)
            if message:
                feedback.setProgressText(str(message))
        return report
