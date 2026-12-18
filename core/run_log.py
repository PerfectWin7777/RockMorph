"""
core/run_log.py

Run log: the "recipe" of every computation made in a QGIS session.

Each successful run of a RockMorph tool adds one ``RunEntry``: which tool,
when, which input layers (name, source, CRS, pixel size) and which parameter
values. The log is what the Methods paragraph and the BibTeX file are written
from (core/methods.py), and it is saved as JSON so that a figure of a paper
can be traced back to the exact inputs and settings that produced it.

This module is pure Python (no QGIS import): QGIS objects are turned into
plain records by core/run_capture.py before they reach the log.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

RECIPE_FORMAT = "rockmorph-recipe"
RECIPE_VERSION = 1


def now_iso() -> str:
    """Current UTC time, ISO 8601 with seconds (e.g. 2026-12-18T17:40:02Z)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_value(value: Any) -> Any:
    """
    JSON-safe copy of a parameter value.

    Numbers stay numbers (NaN and infinities become None), containers are
    copied recursively, NumPy scalars become Python numbers and anything else
    becomes its text. Functions never reach the log: the capture drops them.
    """
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(key): clean_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = sorted(value, key=str) if isinstance(value, (set, frozenset)) else value
        return [clean_value(item) for item in items]
    item = getattr(value, "item", None)          # NumPy scalar
    if callable(item):
        try:
            return clean_value(item())
        except (TypeError, ValueError):
            pass
    return str(value)


@dataclass
class RunEntry:
    """
    One computation.

    tool       : tool key ("fluvial", "swath", "morphometry", "iat", ...).
    started    : ISO time of the start of the run.
    inputs     : {parameter name: record of the layer}, a record holding
                 name, source, crs, kind ("raster" / "vector") and, for a
                 raster, pixel_size (map units).
    parameters : {parameter name: value} of every other setting.
    summary    : optional facts about the result worth quoting (number of
                 basins, index keys...).
    origin     : "panel" or "processing".
    """

    tool: str
    started: str = field(default_factory=now_iso)
    inputs: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    parameters: Dict[str, Any] = field(default_factory=dict)
    summary: Dict[str, Any] = field(default_factory=dict)
    origin: str = "panel"

    def to_dict(self) -> Dict[str, Any]:
        """Plain dictionary, ready for JSON."""
        return {
            "tool": self.tool,
            "started": self.started,
            "origin": self.origin,
            "inputs": clean_value(self.inputs),
            "parameters": clean_value(self.parameters),
            "summary": clean_value(self.summary),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RunEntry":
        """Entry read back from a saved recipe."""
        return cls(tool=str(data["tool"]), started=str(data.get("started", "")),
                   inputs=dict(data.get("inputs") or {}),
                   parameters=dict(data.get("parameters") or {}),
                   summary=dict(data.get("summary") or {}),
                   origin=str(data.get("origin", "panel")))


class RunLog:
    """
    Thread-safe list of the runs of the session.

    Panels add entries from worker threads and from the main thread, so every
    access holds a lock. The log only grows until the user clears it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: List[RunEntry] = []
        self._listeners: List[Any] = []

    def add(self, entry: RunEntry) -> None:
        """Append a run and tell the listeners (e.g. an open Methods window)."""
        with self._lock:
            self._entries.append(entry)
            listeners = list(self._listeners)
        for listener in listeners:
            listener()

    def entries(self) -> List[RunEntry]:
        """Copy of the runs, oldest first."""
        with self._lock:
            return list(self._entries)

    def clear(self) -> None:
        """Forget every run."""
        with self._lock:
            self._entries.clear()
            listeners = list(self._listeners)
        for listener in listeners:
            listener()

    def subscribe(self, listener) -> None:
        """Call ``listener()`` after every change (add or clear)."""
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def unsubscribe(self, listener) -> None:
        """Stop calling ``listener``."""
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def to_dict(self, versions: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
        """
        The recipe: format tag, software versions, creation time and runs.

        versions: e.g. {"rockmorph": "0.3.0", "qgis": "3.34.4"}.
        """
        return {
            "format": RECIPE_FORMAT,
            "format_version": RECIPE_VERSION,
            "created": now_iso(),
            "software": dict(versions or {}),
            "runs": [entry.to_dict() for entry in self.entries()],
        }

    def to_json(self, versions: Optional[Mapping[str, str]] = None) -> str:
        """The recipe as indented JSON text."""
        return json.dumps(self.to_dict(versions), indent=2, ensure_ascii=False)


def entries_from_json(text: str) -> List[RunEntry]:
    """
    Runs of a saved recipe.

    Raises ValueError when the text is not a RockMorph recipe.
    """
    data = json.loads(text)
    if not isinstance(data, dict) or data.get("format") != RECIPE_FORMAT:
        raise ValueError("Not a RockMorph recipe file.")
    return [RunEntry.from_dict(item) for item in data.get("runs", [])]


# Log of the current QGIS session, shared by every tool.
RUN_LOG = RunLog()
