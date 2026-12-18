"""
core/run_capture.py

Turns a QGIS computation into a ``RunEntry`` of the run log (core/run_log.py).

Called on the MAIN thread when a run starts (layers are read only there):
layers become plain records (name, source without password, CRS, pixel
size), callables are dropped and every other setting is kept as a value.
The entry is added to ``RUN_LOG`` only when the run succeeds.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Mapping, Optional

from qgis.core import (  # type: ignore
    Qgis, QgsDataSourceUri, QgsMapLayer, QgsRasterLayer, QgsUnitTypes,
)

from .run_log import RunEntry, clean_value

# Engine class -> tool key of the Methods writers (core/methods.py). Engines
# missing here (3D explorer, digitizer) produce no figure of a paper and are
# not logged.
TOOL_BY_ENGINE = {
    "FluvialEngine": "fluvial", "SwathEngine": "swath", "HypsometryEngine": "hypsometry",
    "NCPEngine": "ncp", "SMFEngine": "smf", "HydroFlowEngine": "hydroflow",
    "WatershedEngine": "watershed", "TerrainDerivativesEngine": "terrainderivatives",
    "ProfilesEngine": "profiles", "RoseEngine": "rose", "DipEngine": "dip",
}

# Arguments that are plumbing, not settings of the method.
SKIPPED_KEYS = {"progress_callback", "is_cancelled", "feedback"}

# Output paths are not part of the method (they change from one run to the next).
_OUTPUT_PATH = re.compile(r"(_path|^path_)")


def layer_record(layer: QgsMapLayer) -> Dict[str, Any]:
    """
    Plain description of a layer.

    The source keeps no password (database connections). For a raster, the
    pixel size is given in the units of its CRS.
    """
    crs = layer.crs()
    record: Dict[str, Any] = {
        "name": layer.name(),
        "source": QgsDataSourceUri.removePassword(layer.source()),
        "provider": layer.providerType(),
        "crs": crs.authid() or crs.description(),
        "kind": "raster" if isinstance(layer, QgsRasterLayer) else "vector",
    }
    if isinstance(layer, QgsRasterLayer):
        record["pixel_size"] = abs(layer.rasterUnitsPerPixelX())
        record["units"] = QgsUnitTypes.toString(crs.mapUnits())
        record["size"] = [layer.width(), layer.height()]
    else:
        record["features"] = layer.featureCount()
    return record


def capture_run(tool: str, params: Mapping[str, Any], origin: str = "panel",
                summary: Optional[Mapping[str, Any]] = None) -> RunEntry:
    """
    Entry of the run log for ``tool`` called with ``params``.

    Layers (alone or in lists) go to ``inputs``; functions, output paths and
    plumbing arguments are dropped; the rest goes to ``parameters``.
    """
    inputs: Dict[str, Dict[str, Any]] = {}
    parameters: Dict[str, Any] = {}
    for key, value in params.items():
        if key in SKIPPED_KEYS or callable(value) or _OUTPUT_PATH.search(key):
            continue
        if isinstance(value, QgsMapLayer):
            inputs[key] = layer_record(value)
        elif isinstance(value, (list, tuple)) and value and all(isinstance(v, QgsMapLayer) for v in value):
            for index, layer in enumerate(value):
                inputs[f"{key}[{index}]"] = layer_record(layer)
        elif value is not None:
            parameters[key] = clean_value(value)
    return RunEntry(tool, inputs=inputs, parameters=parameters,
                    summary=dict(summary or {}), origin=origin)


def capture_engine_run(engine: Any, params: Mapping[str, Any]) -> Optional[RunEntry]:
    """Entry for a panel engine, or None when that engine is not logged."""
    tool = TOOL_BY_ENGINE.get(type(engine).__name__)
    return capture_run(tool, params) if tool else None


def morphometry_summary(request: Any) -> Dict[str, Any]:
    """Number of basins and the indices (key, parameters, scheme) of a request."""
    return {
        "n_basins": len(request.basins),
        "indices": [{"key": selection.key, "params": dict(selection.params),
                     "classification": selection.classification.label
                     if selection.classification is not None else None}
                    for selection in request.selections],
    }


def versions() -> Dict[str, str]:
    """RockMorph version (metadata.txt) and QGIS version."""
    found = {"qgis": Qgis.version().split("-")[0]}
    metadata = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "metadata.txt")
    try:
        with open(metadata, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("version="):
                    found["rockmorph"] = line.split("=", 1)[1].strip()
                    break
    except OSError as error:
        print(f"[RockMorph] Cannot read the plugin version: {error}")
    return found
