# base/base_panel.py

from abc import ABCMeta, abstractmethod
import inspect
import os
import re

from qgis.PyQt.QtGui import QDesktopServices  # type: ignore
from .webengine import QWebChannel, QWebEngineSettings, QWebEngineView
from qgis.PyQt.QtWidgets import (QWidget,QFrame,# type: ignore
    QVBoxLayout,QHBoxLayout,QScrollArea,QProgressBar,QLabel,QToolButton
    ) 
from qgis.PyQt.QtCore import (  # type: ignore
    Qt, QUrl, QObject, QThread, pyqtSignal, pyqtSlot, QCoreApplication
)
from qgis.PyQt import sip # type: ignore

from ..core.exporter import RockMorphExporter
from .thread_safe_layers import open_value, snapshot_value
from ..core.run_capture import capture_engine_run
from ..core.run_log import RUN_LOG
from qgis.core import QgsEllipsoidUtils, QgsProject  # type: ignore

# Resolve metaclass conflict between QWidget (sip) and ABC
class QWidgetABCMeta(sip.wrappertype, ABCMeta):
    pass


def tr(message):
    return QCoreApplication.translate("RockMorph", message)


# ---------------------------------------------------------------------------
# Generic bridge — shared by all panels
# ---------------------------------------------------------------------------

class _BaseBridge(QObject):
    """
    QObject exposed to JavaScript via QWebChannel.
    Generic — works for every panel. No subclassing needed.
    """

    def __init__(self, panel, parent=None):
        super().__init__(parent)
        self._panel = panel

    @pyqtSlot(str)
    def receive_export(self, data_url: str):
        self._panel._save_export(data_url)
    
    @pyqtSlot(float)
    def on_plot_hover(self, distance):
        """Receives distance from JS when user hovers over the plot."""
        if hasattr(self._panel, "_on_plot_hover"):
            self._panel._on_plot_hover(distance)

    @pyqtSlot()
    def on_plot_leave(self):
        """Hides the map marker when mouse leaves the plot area."""
        if hasattr(self._panel, "_on_plot_leave"):
            self._panel._on_plot_leave()
    
    @pyqtSlot(int, float)
    def on_profile_hover(self, profile_index, distance):
        """Hover on one of several profiles: (profile index, distance in m)."""
        if hasattr(self._panel, "_on_profile_hover"):
            self._panel._on_profile_hover(profile_index, distance)

    @pyqtSlot(float, float)
    def on_swath_point(self, distance, offset):
        """Hover on the 3D swath block: (distance along the line, lateral offset), metres."""
        if hasattr(self._panel, "_on_swath_point"):
            self._panel._on_swath_point(distance, offset)

    @pyqtSlot(float, float)
    def on_probe_point(self, x, y):
        """Hover on a 3D terrain: map coordinates (layer CRS) under the pointer."""
        if hasattr(self._panel, "_on_probe_point"):
            self._panel._on_probe_point(x, y)

    @pyqtSlot()
    def on_probe_leave(self):
        """The pointer left the 3D terrain."""
        if hasattr(self._panel, "_on_probe_leave"):
            self._panel._on_probe_leave()

    @pyqtSlot(int)
    def receive_click_id(self, fid: int):
        # Pass clicked feature ID to panel's click handler, if it exists
        if hasattr(self._panel, "_on_plot_click"):
            self._panel._on_plot_click(fid)

    




# ---------------------------------------------------------------------------
# Background worker — keeps UI responsive during long compute
# ---------------------------------------------------------------------------

def _accepts_keyword(function, name: str) -> bool:
    """True when ``function`` takes ``name`` or arbitrary keyword arguments."""
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.kind == p.VAR_KEYWORD or p.name == name for p in parameters)


class CancelledByUser(BaseException):
    """
    Raised inside a computation when the user pressed Cancel.

    Derived from BaseException on purpose: engines wrap each basin in
    ``except Exception`` to skip bad inputs, and a cancellation must not be
    mistaken for one bad basin and swallowed.
    """


class ComputeWorker(QThread):
    """
    Runs Engine.compute() in a background thread.
    Emits finished(result_dict) or error(message) and progress(value, message).

    Thread safety (audit M4): every QGIS layer found in ``params`` (also in
    lists) is replaced by a private copy opened IN the worker thread
    (base/thread_safe_layers.py), so the computation never reads the layers
    the main thread is drawing or editing.

    Cancellation: ``cancel()`` sets a flag; the next call the engine makes to
    its ``progress_callback`` raises ``CancelledByUser`` and the worker emits
    ``error`` with a "cancelled" message. Engines report progress at least
    once per basin / feature / processing step, so no engine had to change.
    ``is_cancelled`` is also passed in ``params`` for engines that want to
    check it themselves.
    """
    finished = pyqtSignal(dict)
    error    = pyqtSignal(str)
    progress = pyqtSignal(int, str)

    def __init__(self, engine, params: dict):
        super().__init__()
        self._engine = engine
        # The run log entry (layers, settings) is read now, on the main
        # thread, and added to the log only if the run succeeds.
        self._run_entry = capture_engine_run(engine, params)
        # Snapshots are taken now, on the main thread.
        self._params = {key: snapshot_value(value) for key, value in params.items()}
        self._cancelled = False
        # QGIS caches ellipsoid parameters in the thread that first asks for
        # them; a cache entry made in a worker thread becomes invalid when
        # that thread ends, and the NEXT run's QgsDistanceArea measurements
        # returned NaN (second fluvial run of a session failed on every
        # basin). Filling the cache here, on the main thread, avoids it.
        QgsEllipsoidUtils.ellipsoidParameters("WGS84")
        project_ellipsoid = QgsProject.instance().ellipsoid()
        if project_ellipsoid and project_ellipsoid.upper() != "NONE":
            QgsEllipsoidUtils.ellipsoidParameters(project_ellipsoid)

    def cancel(self) -> None:
        """Ask the computation to stop at its next progress report."""
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self):
        try:
            params = {key: open_value(value) for key, value in self._params.items()}

            def report(value, message=""):
                if self._cancelled:
                    raise CancelledByUser()
                self.progress.emit(int(value), str(message or ""))

            # The engine doesn't need to know about Qt: it calls
            # progress_callback(int, str) and may poll is_cancelled().
            params["progress_callback"] = report
            if _accepts_keyword(self._engine.compute, "is_cancelled"):
                params["is_cancelled"] = self.is_cancelled

            result = self._engine.compute(**params)
            if self._cancelled:
                raise CancelledByUser()
            if self._run_entry is not None:
                RUN_LOG.add(self._run_entry)
            self.finished.emit(result)
        except CancelledByUser:
            self.error.emit(tr("Computation cancelled."))
        except Exception as e:
            # Catch any crash to prevent QGIS from closing abruptly
            import traceback
            traceback.print_exc()
            self.error.emit(str(e))



class BasePanel(QWidget, metaclass=QWidgetABCMeta):
    """
    Abstract base class for all RockMorph tool panels.
    Each panel owns its UI, calls its engine, and renders results.

    Subclasses must implement:
        _html_file()       → filename only, e.g. "rose.html"
        _build_ui()        → build all Qt widgets into self._inner
        _on_compute()      → read UI → call engine → call _on_result()
        _on_result(data)   → send data dict to webview

    Subclasses inherit for free:
        self.webview       → QWebEngineView, ready to use
        _setup_webchannel()
        _load_html()
        _save_export()
        _on_export()
        show_error() / show_info()

    Subclasses may override:
        _csv_headers()     → list of column names
        _build_csv_rows()  → list of row dicts
        cleanup()          → called on unload (rubber bands, signals, etc.)

    """

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self._exporter = RockMorphExporter(iface)
        self.iface = iface

        self._worker : ComputeWorker | None = None
    
        self._last_data: dict | None = None
        self._pending_export_path: str = ""
        self._pending_export_dpi  = 300
        self.div_id = 'plot-main'  # div ID for plotly export

        # Root layout with scroll
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # Inner widget — this is what subclasses build into
        self._inner = QWidget()
        scroll.setWidget(self._inner)
        root.addWidget(scroll)


        # --- FEEDBACK SYSTEM (Progress Bar + Label) ---
        # We create it here so it's ready for subclasses
        self._progress_container = QFrame()
        self._progress_container.setVisible(False) # Hidden by default
        prog_layout = QVBoxLayout(self._progress_container)
        prog_layout.setContentsMargins(0, 5, 0, 5)
        prog_layout.setSpacing(2)

        self._progress_label = QLabel(tr("Initializing..."))
        self._progress_label.setStyleSheet("color: #2d6a9f; font-weight: bold; font-size: 11px;")
        
        self._progress_bar = QProgressBar()
        self._progress_bar.setFixedHeight(12)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #bbb;
                border-radius: 6px;
                background-color: #eee;
            }
            QProgressBar::chunk {
                background-color: #3498db;
                border-radius: 5px;
            }
        """)

        prog_layout.addWidget(self._progress_label)
        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(0, 0, 0, 0)
        bar_row.addWidget(self._progress_bar, 1)
        # Stops the running computation at its next progress report.
        self._cancel_btn = QToolButton()
        self._cancel_btn.setText(tr("Cancel"))
        self._cancel_btn.setToolTip(tr("Stop the computation."))
        self._cancel_btn.clicked.connect(self._cancel_running_workers)
        bar_row.addWidget(self._cancel_btn)
        prog_layout.addLayout(bar_row)



        # WebEngineView — created here so subclasses can use it in _build_ui
        self.webview = QWebEngineView()
        self._setup_webchannel()
    
        self._build_ui()
        self._load_html()
    
     # ------------------------------------------------------------------
    # Feedback Control Methods (The "Pro" Way)
    # ------------------------------------------------------------------

    def _cancel_running_workers(self) -> None:
        """Cancel every ComputeWorker of this panel that is still running."""
        for name in ("_worker", "_vector_worker"):
            worker = getattr(self, name, None)
            if isinstance(worker, ComputeWorker) and worker.isRunning():
                worker.cancel()
        self._progress_label.setText(tr("Cancelling…"))

    def set_loading_state(self, loading: bool, message: str = "", total: int = 0):
        """
        Global toggle for the loading UI.
        
        :param loading: True to show progress, False to hide.
        :param message: The text to display.
        :param total: If > 0, sets the progress bar range. If 0, stays in 'busy' mode.
        """
        if loading:
            self._progress_label.setText(message)
            if total > 0:
                self._progress_bar.setRange(0, total)
                self._progress_bar.setValue(0)
            else:
                self._progress_bar.setRange(0, 0) # Indeterminate mode
            
            self._progress_container.show()
            
            # Optionally disable the compute button if the subclass has one
            if hasattr(self, 'compute_btn'):
                self.compute_btn.setEnabled(False)
        else:
            self._progress_container.hide()
            if hasattr(self, 'compute_btn'):
                self.compute_btn.setEnabled(True)

    def update_progress(self, value: int, message: str = None):
        """Update the progress bar value and optionally the message."""
        self._progress_bar.setValue(value)
        if message:
            self._progress_label.setText(message)


    # ------------------------------------------------------------------
    # Hooks — subclasses must implement these
    # ------------------------------------------------------------------

    @abstractmethod
    def _html_file(self) -> str:
        """
        Return the HTML filename for this tool.
        Example: return "rose.html"
        The file must live in the plugin's web/ directory.
        """
        pass

    @abstractmethod
    def _build_ui(self) -> None:
        """Build all Qt widgets for this tool."""
        pass

    @abstractmethod
    def _on_compute(self) -> None:
        """
        Triggered by the Compute button.
        Reads UI inputs → calls engine → passes result to _on_result().
        """
        pass

    @abstractmethod
    def _on_result(self, data: dict) -> None:
        """
        Receives the engine output dict.
        Updates the webview or any other display widget.
        """
        pass
    
    # ------------------------------------------------------------------
    # WebChannel — shared, never overridden
    # ------------------------------------------------------------------

    def _setup_webchannel(self) -> None:
        """
        Configure QWebEngineView settings and attach QWebChannel.
        Called once from __init__, before _build_ui.
        """
        settings = self.webview.settings()
        settings.setAttribute(
            QWebEngineSettings.LocalContentCanAccessFileUrls, True
        )
        settings.setAttribute(
            QWebEngineSettings.LocalContentCanAccessRemoteUrls, True
        )
        settings.setAttribute(
            QWebEngineSettings.AllowRunningInsecureContent, True
        )
        settings.setAttribute(
            QWebEngineSettings.JavascriptEnabled, True
        )
        # Every local page and script is UTF-8 (plotly.min.js holds characters
        # such as the minus sign U+2212): declare it instead of relying on a
        # locale-dependent default.
        settings.setDefaultTextEncoding("utf-8")

        self._bridge  = _BaseBridge(self)
        self._channel = QWebChannel()
        self._channel.registerObject("bridge", self._bridge)
        self.webview.page().setWebChannel(self._channel)

    # ------------------------------------------------------------------
    # HTML loading — shared, never overridden
    # ------------------------------------------------------------------

    def _web_dir(self) -> str:
        """
        Absolute path to the plugin's web/ directory.
        Works regardless of nesting depth because we anchor on this file.
        """
        return os.path.join(
            os.path.dirname(  # base/
            os.path.dirname(  # rockmorph/
                __file__
            )),
            "web"
        )

    def _load_html(self) -> None:
        """
        Resolve JS paths to absolute file:/// URIs and load the HTML.
        Subclass only needs to provide _html_file().
        """
        web_dir   = self._web_dir()
        html_path = os.path.join(web_dir, self._html_file())
        js_dir    = os.path.join(web_dir, "js").replace("\\", "/")

        with open(html_path, "r", encoding="utf-8") as f:
            html_content = f.read()

        # Patch every relative "js/…" script to an absolute file:/// path
        # (setHtml does not resolve relative scripts reliably on Windows).
        html_content = re.sub(r'src="js/([^"]+)"',
                              lambda m: f'src="file:///{js_dir}/{m.group(1)}"', html_content)

        # Write patched HTML to a temp file next to the original
        # so that relative resources (images, etc.) still resolve
        # temp_path = os.path.join(web_dir, f"_temp_{self._html_file()}")
        # with open(temp_path, "w", encoding="utf-8") as f:
        #     f.write(html)

        # self.webview.load(QUrl.fromLocalFile(html_path))
        # JavaScript sent before the page has loaded is queued (run_js):
        # a computation finishing first used to call functions that did not
        # exist yet, leaving the chart empty.
        self._page_ready = False
        self._js_queue = []
        try:
            self.webview.loadFinished.disconnect(self._on_page_loaded)
        except TypeError:
            pass
        self.webview.loadFinished.connect(self._on_page_loaded)
        self.webview.setHtml(html_content, QUrl.fromLocalFile(html_path))

    def _on_page_loaded(self, ok: bool) -> None:
        """Marks the chart page ready and runs the JavaScript queued meanwhile."""
        self._page_ready = True
        queued, self._js_queue = self._js_queue, []
        for script, callback in queued:
            self.run_js(script, callback)

    def run_js(self, script: str, callback=None) -> None:
        """runJavaScript on the chart page, deferred until the page has loaded."""
        if not getattr(self, "_page_ready", True):
            self._js_queue.append((script, callback))
            return
        if callback is None:
            self.webview.page().runJavaScript(script)
        else:
            self.webview.page().runJavaScript(script, callback)


    def _csv_headers(self) -> list:
        """
        Override in subclass to define CSV column names.
        Required if the tool supports CSV export.
        """
        return []

    def _build_csv_rows(self) -> list:
        """
        Override in subclass to build CSV row dicts.
        Required if the tool supports CSV export.
        """
        return []

    def show_error(self, message: str) -> None:
        """Push a warning message to the QGIS message bar."""
        self.iface.messageBar().pushWarning("RockMorph", message)

    def show_info(self, message: str) -> None:
        """Push an info message to the QGIS message bar."""
        self.iface.messageBar().pushInfo("RockMorph", message)

    def _save_export(self, svg_data_url: str) -> None:
        """Called by JS bridge after Plotly.toImage()."""
        # The resolution chosen in the export dialog was ignored (always 300).
        self._exporter.save_image(svg_data_url, self._pending_export_path, self._pending_export_dpi)

    
    # ── Help / Documentation Trigger ─────────────────────────────────────

    def _open_help(self, page_name: str) -> None:
        """
        Opens the target tool's local HTML documentation in the default system web browser.
        Points directly to the plugin's root 'docs/' directory.
        """
        plugin_root = os.path.dirname(os.path.dirname(__file__))
        doc_path = os.path.join(plugin_root, "docs", f"{page_name}.html")
        
        if os.path.exists(doc_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(doc_path))
        else:
            self.show_error(tr(f"Help documentation not found: docs/{page_name}.html"))
