# tools/swath/projection.py

"""
tools/swath/projection.py

Projected section of the swath profile: channels (a line layer) and points
(knickpoints exported by the Fluvial Toolbox, terraces, samples…) within
the half-width of the profile line, placed on its vertical plane with their
DEM elevation. The geometry is in ``core/indices/section_projection.py``.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from typing import Optional

import numpy as np  # type: ignore
from qgis.core import (QgsCoordinateTransform, QgsProject, QgsPointXY,  # type: ignore
                       QgsVectorLayer, QgsWkbTypes)
from qgis.PyQt.QtCore import QCoreApplication  # type: ignore

from ...core.indices.section_projection import (densify_polyline, local_metric,
                                                project_onto_section)
from ...core.raster import RasterReader

# The channel lines are sampled every DEM cell; a profile across a dense
# network could still yield hundreds of thousands of points, so the chart
# keeps at most this many (evenly thinned) to stay responsive.
MAX_STREAM_POINTS = 60_000


def tr(message):
    return QCoreApplication.translate("RockMorph", message)


def sample_dem(reader: RasterReader, xy: np.ndarray) -> np.ndarray:
    """DEM value at each (x, y) in the DEM CRS (NaN outside or on NoData)."""
    gt = reader.geo_transform
    rows_n, cols_n = reader.shape
    cols = np.floor((xy[:, 0] - gt[0]) / gt[1]).astype(np.int64)
    rows = np.floor((xy[:, 1] - gt[3]) / gt[5]).astype(np.int64)
    inside = (cols >= 0) & (cols < cols_n) & (rows >= 0) & (rows < rows_n)
    values = np.full(xy.shape[0], np.nan)
    values[inside] = reader.array[rows[inside], cols[inside]]
    return values


def _transform(layer: QgsVectorLayer, reader: RasterReader):
    if layer.crs() == reader.crs:
        return None
    return QgsCoordinateTransform(layer.crs(), reader.crs, QgsProject.instance())


def _vertices(geometry, transform) -> list:
    """Vertex lists of every part of a geometry, in the DEM CRS."""
    parts = []
    for part in geometry.constParts():
        points = []
        for vertex in part.vertices():
            pt = QgsPointXY(vertex.x(), vertex.y())
            if transform is not None:
                pt = transform.transform(pt)
            points.append((pt.x(), pt.y()))
        if points:
            parts.append(np.asarray(points, dtype=np.float64))
    return parts


def project_features(reader: RasterReader, data: dict, stream_layer: Optional[QgsVectorLayer],
                     point_layer: Optional[QgsVectorLayer], label_field: Optional[str]) -> dict:
    """
    Channels and points of the given layers projected onto the swath line.

    Parameters
    ----------
    reader       : DEM reader of the swath.
    data         : swath result (``station_x``, ``station_y``, ``distances``,
                   ``width_m``), after any reorientation.
    stream_layer : line layer of channels, or None.
    point_layer  : point layer (knickpoints…), or None.
    label_field  : field of ``point_layer`` used as label, or None (feature id).

    Returns
    -------
    dict with ``projected_streams`` ({distance, z, offset} or None),
    ``projected_points`` ({distance, z, offset, label} or None) and
    ``warnings`` (list of str).
    """
    out = {"projected_streams": None, "projected_points": None, "warnings": []}
    stations = np.column_stack([np.asarray(data["station_x"], dtype=np.float64),
                                np.asarray(data["station_y"], dtype=np.float64)])
    distances = np.asarray(data["distances"], dtype=np.float64)
    if stations.shape[0] < 2:
        return out
    origin = (float(stations[:, 0].mean()), float(stations[:, 1].mean()))
    geographic = reader.is_geographic
    line_m = local_metric(stations, origin, geographic)
    half_width = float(data["width_m"])

    if stream_layer is not None and stream_layer.isValid():
        transform = _transform(stream_layer, reader)
        step = min(reader.pixel_size_x, reader.pixel_size_y)
        chunks = []
        for feature in stream_layer.getFeatures():
            geometry = feature.geometry()
            if geometry is None or geometry.isEmpty():
                continue
            for part in _vertices(geometry, transform):
                if part.shape[0] >= 2:
                    chunks.append(densify_polyline(part, step))
        if chunks:
            xy = np.vstack(chunks)
            kept, along, offset = project_onto_section(local_metric(xy, origin, geographic),
                                                       line_m, distances, half_width)
            z = sample_dem(reader, xy[kept])
            valid = np.isfinite(z)
            along, offset, z = along[valid], offset[valid], z[valid]
            if along.size > MAX_STREAM_POINTS:
                pick = np.linspace(0, along.size - 1, MAX_STREAM_POINTS).astype(np.int64)
                along, offset, z = along[pick], offset[pick], z[pick]
                out["warnings"].append(tr("Projected channels thinned to {0} points.").format(
                    MAX_STREAM_POINTS))
            out["projected_streams"] = {"distance": np.round(along, 1).tolist(),
                                        "z": np.round(z, 2).tolist(),
                                        "offset": np.round(offset, 1).tolist()}

    if point_layer is not None and point_layer.isValid():
        transform = _transform(point_layer, reader)
        field_index = point_layer.fields().indexOf(label_field) if label_field else -1
        xy, labels = [], []
        for feature in point_layer.getFeatures():
            geometry = feature.geometry()
            if geometry is None or geometry.isEmpty():
                continue
            if QgsWkbTypes.geometryType(geometry.wkbType()) != QgsWkbTypes.PointGeometry:
                continue
            label = feature.attribute(field_index) if field_index >= 0 else feature.id()
            for part in _vertices(geometry, transform):
                for x, y in part:
                    xy.append((x, y))
                    labels.append("" if label is None else str(label))
        if xy:
            xy = np.asarray(xy, dtype=np.float64)
            kept, along, offset = project_onto_section(local_metric(xy, origin, geographic),
                                                       line_m, distances, half_width)
            z = sample_dem(reader, xy[kept])
            valid = np.isfinite(z)
            kept, along, offset, z = kept[valid], along[valid], offset[valid], z[valid]
            out["projected_points"] = {"distance": np.round(along, 1).tolist(),
                                       "z": np.round(z, 2).tolist(),
                                       "offset": np.round(offset, 1).tolist(),
                                       "label": [labels[i] for i in kept]}
            if kept.size == 0:
                out["warnings"].append(tr("No point of '{0}' lies within the swath band.").format(
                    point_layer.name()))
    return out
