# plugin.py

from qgis.PyQt.QtWidgets import QAction # type: ignore
from qgis.PyQt.QtCore import Qt, QCoreApplication # type: ignore
from .ui.main_dock import RockMorphDock


def tr(message):
    return QCoreApplication.translate("RockMorph", message)


class RockMorphPlugin:

    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.provider = None

    def initProcessing(self):
        """Register the RockMorph algorithms in the Processing toolbox."""
        from qgis.core import QgsApplication  # type: ignore
        from .processing_provider.provider import RockMorphProvider
        self.provider = RockMorphProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        self.initProcessing()
        self.action = QAction(tr("Open RockMorph"), self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)
        if self.provider is not None:
            from qgis.core import QgsApplication  # type: ignore
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        if self.dock:
           # Cleanup all panels before removing dock
            for panel in self.dock._panels.values():
                if hasattr(panel, 'cleanup'):
                    print(f"Cleaning up panel: {type(panel).__name__}")
                    panel.cleanup()
            # Remove the RockMorph entry of the Plugins menu as well: it
            # pointed to a deleted dock after a plugin reload (audit M6).
            self.dock.unload()
            self.iface.removeDockWidget(self.dock)
            self.dock = None
        # Free the decoded rasters kept between runs (core/raster.py).
        from .core.raster import clear_raster_cache
        clear_raster_cache()

    def run(self):
        if self.dock is None:
            self.dock = RockMorphDock(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.dock.show()