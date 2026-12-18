# tools/fluvial/panel.py

"""
tools/fluvial/panel.py

FluvialPanel — UI panel for the Fluvial Geomorphology tool.

Layout
------
  Input group     : DEM + basin + stream + FAC (optional)
  Parameters      : theta_ref slider + A0 + n_points + snap + sl_window + n_knick
  Compute button  + progress bar
  View toggle     : [Longitudinal] [Chi-plot]
  Layer checkboxes: context-sensitive per view
  Basin tree      : label / SLk max / chi max / ksn mean / ksn max / N knickpoints
  WebEngineView   : fluvial.html
  Export group    : PNG / JPG / SVG / PDF / CSV / JSON

Authors: RockMorph contributors / Tony
"""

import json
import re
import copy
import math
from sqlite3 import connect
import numpy as np # type: ignore

from qgis.PyQt.QtWidgets import (  # type: ignore
    QVBoxLayout, QHBoxLayout, QFormLayout,
    QPushButton, QSpinBox, QDoubleSpinBox,
    QComboBox, QLabel,
    QTreeWidget, QTreeWidgetItem,
    QSizePolicy, QAbstractItemView,
    QButtonGroup, QRadioButton,
    QMenu, QApplication, QFileDialog,
    QCheckBox, QSlider, QWidget, QFrame,
    QMessageBox
)
from qgis.PyQt.QtCore import Qt, QCoreApplication, pyqtSignal    # type: ignore
from qgis.PyQt.QtGui import QColor  # type: ignore
from qgis.gui import QgsMapLayerComboBox, QgsRubberBand, QgsColorButton, QgsCollapsibleGroupBox  # type: ignore
from qgis.core import (  # type: ignore
    QgsMapLayerProxyModel, QgsWkbTypes,
    QgsCoordinateTransform, QgsProject,
    QgsVectorLayer, QgsFeature, QgsGeometry,
    QgsPointXY, QgsField, QgsFields,
    QgsWkbTypes as WkbTypes,
)
from qgis.PyQt.QtCore import QVariant  # type: ignore

from ...base.base_panel import BasePanel, ComputeWorker
from ...core.exporter import RockMorphExporter
from ...widgets.export_group import RockMorphExportGroup
from .style_manager import FluvialStyleWidget
from .chi_network import refresh_payload_chi
from .engine import MIN_SEGMENT_PTS, FluvialEngine


def tr(message):
    return QCoreApplication.translate("RockMorph", message)


def _natural_sort_key(s: str):
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r'(\d+)', s)
    ]


# class FluvialStyleWidget(QgsCollapsibleGroupBox):
#     """
#     Dedicated widget to manage Plotly styles.
#     Uses QgsColorButton for native QGIS integration.
#     """
#     styleChanged = pyqtSignal()

#     def __init__(self, parent=None):
#         super().__init__(tr("Advanced Graph Styling"), parent)
#         # self.setCheckable(True)
#         # self.setChecked(False)
        
#         self.main_layout = QVBoxLayout(self)
#         self.main_layout.setSpacing(8)

#         self.chk_x_grid = QCheckBox("X Grid")
#         self.chk_x_grid.setChecked(True)
#         self.chk_x_grid.stateChanged.connect(self.styleChanged.emit)
#         self.chk_y_grid = QCheckBox("Y Grid")
#         self.chk_y_grid.stateChanged.connect(self.styleChanged.emit)
#         self.chk_y_grid.setChecked(True)

#         layout_grid = QHBoxLayout()
#         layout_grid.addWidget(self.chk_x_grid)
#         layout_grid.addWidget(self.chk_y_grid)

#         # Styles for line shapes in Plotly: solid, dash, dot, dashdot
#         self.LINE_STYLES = {
#             tr("Solid"): "solid",
#             tr("Dashed"): "dash",
#             tr("Dotted"): "dot",
#             tr("Dash-Dot"): "dashdot"
#         }

#         # --- Dictionnaries for storing widgets ---
#         self.widgets = {}

#         # 1. Group: Base Curves (Z, Equil, Chi)
#         self._add_section(tr("Terrain Curves"))
#         self._add_row("z_profile", tr("Elevation (Z)"), "#1a5276", 2.0, "solid")
#         self._add_row("equil", tr("Equilibrium"), "#d35400", 1.5, "dash")
#         self._add_row("chi_curve", tr("Chi Curve"), "#148f77", 2.0, "solid")

#         # 2. Group: Geomorphic Index
#         self._add_section(tr("Geomorphic Indices"))
#         self._add_row("sl_index", tr("SL Index"), "#1e8449", 1.0, "solid")
#         self._add_row("ksn_profile", tr("kₛₙ Profile"), "#884ea0", 1.0, "solid")
#         self._add_row("ksn_seg", tr("kₛₙ Segments"), "#c0392b", 3.0, "solid")

#         # 3. Group: Markers & Points
#         self._add_section(tr("Markers"))
#         self._add_row("knickpoint", tr("Knickpoints"), "#e74c3c", 10.0, None) # None car c'est un point

#         self._add_section(tr("Layout"))
#         self.main_layout.addLayout(layout_grid)

#         self.widgets["layout"] = {
#             "x_grid": self.chk_x_grid,
#             "y_grid": self.chk_y_grid,

#         }


#     def _add_section(self, title):
#         lbl = QLabel(f"<b>{title}</b>")
#         lbl.setStyleSheet("color: #555; margin-top: 5px;")
#         self.main_layout.addWidget(lbl)

#     def _add_row(self, key, label_text, default_color, default_width, default_shape):
#         row_layout = QHBoxLayout()
        
#         # name trace
#         lbl = QLabel(label_text)
#         row_layout.addWidget(lbl)

#         # 1. Color (QgsColorButton)
#         btn_color = QgsColorButton()
#         btn_color.setAllowOpacity(True)
#         btn_color.setColor(QColor(default_color))
#         btn_color.setContext("RockMorph")
#         btn_color.colorChanged.connect(self.styleChanged.emit)
#         row_layout.addWidget(btn_color)

#         # 2. Width (SpinBox)
#         spn_width = QDoubleSpinBox()
#         spn_width.setRange(0.5, 20.0)
#         spn_width.setValue(default_width)
#         # spn_width.setFixedWidth(55)
#         spn_width.valueChanged.connect(self.styleChanged.emit)
#         row_layout.addWidget(spn_width)

#         # 3. shape (ComboBox) — only for lines, not for knickpoints
#         cmb_shape = None
#         if default_shape:
#             cmb_shape = QComboBox()
#             for text, value in self.LINE_STYLES.items():
#                 cmb_shape.addItem(text, value)
#             cmb_shape.setCurrentText(list(self.LINE_STYLES.keys())[list(self.LINE_STYLES.values()).index(default_shape)])
#             cmb_shape.currentIndexChanged.connect(self.styleChanged.emit)
#             # cmb_shape.setFixedWidth(85)
#             row_layout.addWidget(cmb_shape)
       
        

#         self.widgets[key] = {
#             "color": btn_color,
#             "width": spn_width,
#             "shape": cmb_shape,

#         }
        
#         self.main_layout.addLayout(row_layout)

#     def get_style_config(self) -> dict:
#         config = {}
#         for key, w in self.widgets.items():
#             if key == "layout":
#                 continue
                
#             config[key] = {
#                 "color": w["color"].color().name(),
#                 "opacity": w["color"].color().alphaF(),
#                 "width": w["width"].value(),
#                 # shape is only relevant for line traces, not for knickpoints (markers)
#                 "shape": w["shape"].currentData() if w["shape"] else "solid"
#             }
            
#         l = self.widgets["layout"]
#         config["layout"] = {
#             "x_grid": l["x_grid"].isChecked(),
#             "y_grid": l["y_grid"].isChecked()
#         }
#         return config

# ---------------------------------------------------------------------------
# FluvialPanel
# ---------------------------------------------------------------------------

class FluvialPanel(BasePanel):
    """UI panel for the Fluvial Geomorphology tool."""

    def __init__(self, iface, parent=None):
        self._engine       = FluvialEngine()
        self._exporter     = RockMorphExporter(iface)
        self._results      = []
        self._worker       = None
        self._active_index = 0
        self._view_mode    = "longitudinal"   # "longitudinal" | "chi" | "slope_area"
        self._rubber_bands = []               # QgsRubberBand knickpoint markers
        super().__init__(iface, parent)

    # ------------------------------------------------------------------
    # BasePanel hooks
    # ------------------------------------------------------------------

    def _html_file(self) -> str:
        return "fluvial.html"

    def _build_ui(self):
        root = QVBoxLayout(self._inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # ── Input ─────────────────────────────────────────────────────
        input_group  = QgsCollapsibleGroupBox(tr("Input"))
        input_layout = QFormLayout(input_group)

        self.dem_combo = QgsMapLayerComboBox()
        self.dem_combo.setFilters(QgsMapLayerProxyModel.RasterLayer)
        input_layout.addRow(tr("DEM layer:"), self.dem_combo)

        self.basin_combo = QgsMapLayerComboBox()
        self.basin_combo.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.basin_combo.layerChanged.connect(self._on_basin_layer_changed)
        input_layout.addRow(tr("Basin layer:"), self.basin_combo)

        self.stream_combo = QgsMapLayerComboBox()
        self.stream_combo.setFilters(QgsMapLayerProxyModel.LineLayer)
        input_layout.addRow(tr("Stream network:"), self.stream_combo)

        # FAC — optional, with auto label
        fac_row    = QWidget()
        fac_layout = QHBoxLayout(fac_row)
        fac_layout.setContentsMargins(0, 0, 0, 0)
        fac_layout.setSpacing(4)

        self.fac_combo = QgsMapLayerComboBox()
        self.fac_combo.setFilters(QgsMapLayerProxyModel.RasterLayer)
        self.fac_combo.setAllowEmptyLayer(True)
        self.fac_combo.setCurrentIndex(0)  # empty = auto
        self.fac_combo.setToolTip(tr(
            "<b>Flow Accumulation (FAC):</b><br>"
            "Raster representing the upstream drainage area (pixel count).<br><br>"
            "• <b>Auto:</b> If left empty, RockMorph will compute it automatically via GRASS r.watershed.<br>"
            "• <b>User-defined:</b> Providing a pre-conditioned FAC raster (e.g., from Whitebox or SAGA) "
            "is recommended for professional research."
        ))

        self._fac_auto_label = QLabel(tr("auto"))
        self._fac_auto_label.setStyleSheet(
            "color: #2980b9; font-size: 13px; font-style: italic;"
        )
        self.fac_combo.layerChanged.connect(self._on_fac_changed)

        fac_layout.addWidget(self.fac_combo, stretch=1)
        fac_layout.addWidget(self._fac_auto_label)
        input_layout.addRow(tr("FAC raster:"), fac_row)

        self.label_combo = QComboBox()
        self.label_combo.setToolTip(tr("Field used as basin label."))
        input_layout.addRow(tr("Label field:"), self.label_combo)

        self._on_basin_layer_changed(self.basin_combo.currentLayer())
        root.addWidget(input_group)

        # ── Parameters ────────────────────────────────────────────────
        param_group  = QgsCollapsibleGroupBox(tr("Parameters"))
        param_layout = QFormLayout(param_group)

        # theta_ref slider — live recompute of chi/ksn
        theta_row    = QWidget()
        theta_layout = QHBoxLayout(theta_row)
        theta_layout.setContentsMargins(0, 0, 0, 0)
        theta_layout.setSpacing(6)

        self.theta_slider = QSlider(Qt.Horizontal)
        self.theta_slider.setRange(10, 90)     # 0.10 → 0.90
        self.theta_slider.setValue(45)         # default 0.45
        self.theta_slider.setTickInterval(5)
        self.theta_slider.setToolTip(tr(
            "<b>Reference Concavity Index (θref):</b><br>"
            "The m/n ratio used to linearize the river profile (Chi-plot).<br><br>"
            "• <b>Standard value:</b> 0.45 (Whipple, 2004).<br>"
            "• <b>Live Update:</b> Moving this slider instantly recomputes the Chi-coordinates "
            "and ksn values for all basins, allowing for sensitivity analysis."
        ))
        self._theta_label = QLabel("0.45")
        self._theta_label.setFixedWidth(32)
        self._theta_label.setStyleSheet("font-weight: bold; color: #2d6a9f;")
        self.theta_slider.valueChanged.connect(self._on_theta_changed)

        theta_layout.addWidget(self.theta_slider, stretch=1)
        theta_layout.addWidget(self._theta_label)
        param_layout.addRow(tr("θ ref (m/n):"), theta_row)

        # Best concavity of the active basin (max R² of the χ–z line)
        best_row = QWidget()
        best_layout = QHBoxLayout(best_row)
        best_layout.setContentsMargins(0, 0, 0, 0)
        best_layout.setSpacing(6)
        self.best_theta_label = QLabel("—")
        self.best_theta_label.setToolTip(tr(
            "<b>Best concavity (Perron & Royden, 2013):</b><br>"
            "θ between 0.10 and 0.90 for which the χ–z profile of the active basin "
            "is the most linear (highest R²). Knickpoints lower the R² for every θ, "
            "so trust it most on profiles without strong breaks.<br>"
            "With <i>All channels</i>, the second value is the θ that puts every "
            "channel of the basin on one χ–z line."))
        self.apply_best_theta_btn = QPushButton(tr("Apply"))
        self.apply_best_theta_btn.setEnabled(False)
        self.apply_best_theta_btn.setToolTip(tr("Set θ ref to the best concavity of the active basin."))
        self.apply_best_theta_btn.clicked.connect(self._apply_best_theta)
        best_layout.addWidget(self.best_theta_label, stretch=1)
        best_layout.addWidget(self.apply_best_theta_btn)
        param_layout.addRow(tr("Best θ (χ–z):"), best_row)

        self.a0_spin = QDoubleSpinBox()
        self.a0_spin.setRange(0.1, 1e6)
        self.a0_spin.setValue(1.0)
        self.a0_spin.setDecimals(1)
        self.a0_spin.setSuffix(" m²")
        self.a0_spin.setToolTip(tr(
            "<b>Reference Drainage Area (A₀):</b><br>"
            "A scaling constant used in the Chi-transformation formula.<br><br>"
            "Standard practice is to set this to 1.0 m² to maintain a normalized "
            "dimensionless Chi-axis."
        ))
        param_layout.addRow(tr("A₀ reference:"), self.a0_spin)

        # Every channel of the basin in χ–z: D8 network of the DEM inside the
        # basin polygon (Perron & Royden, 2013; GSV-Studio Rivers studio).
        network_row = QWidget()
        network_layout = QHBoxLayout(network_row)
        network_layout.setContentsMargins(0, 0, 0, 0)
        network_layout.setSpacing(6)
        self.network_check = QCheckBox(tr("All channels"))
        self.network_check.setToolTip(tr(
            "<b>All channels in χ–z:</b><br>"
            "Extracts every channel of each basin from the DEM (D8 cells draining "
            "at least the given area) and draws them behind the main river on the "
            "chi-plot. In steady state with the right θ, tributaries fall on the "
            "trunk-stream line; a tributary above or below it points to a "
            "knickpoint, a lithological contrast or a capture."))
        self.network_threshold_spin = QDoubleSpinBox()
        self.network_threshold_spin.setRange(0.01, 1000.0)
        self.network_threshold_spin.setDecimals(2)
        self.network_threshold_spin.setValue(1.0)
        self.network_threshold_spin.setSuffix(" km²")
        self.network_threshold_spin.setToolTip(tr(
            "Channel-initiation drainage area of the DEM network."))
        self.network_threshold_spin.setEnabled(False)
        self.network_check.toggled.connect(self.network_threshold_spin.setEnabled)
        # Redraw so the slope–area plot shows the current threshold line.
        self.network_threshold_spin.valueChanged.connect(self._on_threshold_changed)
        # The slope–area break of the active basin, offered as the threshold;
        # the user decides, because the break is unreliable on noisy DEMs.
        self.apply_slope_area_btn = QPushButton(tr("Use slope–area"))
        self.apply_slope_area_btn.setToolTip(tr(
            "Sets the threshold to the channel-initiation area proposed by the "
            "slope–area plot of the active basin (compute with 'All channels' first)."))
        self.apply_slope_area_btn.setEnabled(False)
        self.apply_slope_area_btn.clicked.connect(self._apply_slope_area_threshold)
        network_layout.addWidget(self.network_check)
        network_layout.addWidget(self.network_threshold_spin, stretch=1)
        network_layout.addWidget(self.apply_slope_area_btn)
        param_layout.addRow(tr("χ network:"), network_row)

        # --- ksn Method Selection ---
        self.ksn_method_combo = QComboBox()
        # "chi_slope" is the default and recommended method for more stable ksn segmentation, especially on noisy DEMs. 
        self.ksn_method_combo.addItem(tr("Integral (Chi-Slope) - Recommended"), "chi_slope")
        self.ksn_method_combo.addItem(tr("Regression (Log S vs Log A)"), "regression")

        # rich explanation to user 
        self.ksn_method_combo.setToolTip(tr(
            "<b>Choose the calculation strategy for segments:</b><br><br>"
            "<b>1. Integral (Chi-Slope):</b> Most stable. Calculates ksn from the elevation "
            "difference over the Chi range. Best for noisy DEMs or 'staircase' profiles.<br><br>"
            "<b>2. Regression (Log S vs Log A):</b> Traditional method. Fits a line to "
            "slope/area data. Allows calculating real concavity (θ) but very sensitive to DEM noise."
        ))

        param_layout.addRow(tr("k_sn Method:"), self.ksn_method_combo)

        self.snap_spin = QDoubleSpinBox()
        self.snap_spin.setRange(0.1, 100.0)
        self.snap_spin.setValue(2.0)
        self.snap_spin.setDecimals(1)
        self.snap_spin.setSuffix(" m")
        self.snap_spin.setToolTip(tr(
            "<b>Snap Tolerance:</b><br>"
            "Maximum distance used to connect disconnected stream segments into a "
            "topologically continuous network. Increase this value if your stream "
            "layer has digitization gaps or small connectivity offsets."
        ))
        param_layout.addRow(tr("Snap tolerance:"), self.snap_spin)

        self.n_knick_spin = QSpinBox()
        self.n_knick_spin.setRange(0, 5)
        self.n_knick_spin.setValue(3)
        self.n_knick_spin.setToolTip(
            tr("Maximum number of knickpoints to detect per river.")
        )
        param_layout.addRow(tr("Max knickpoints:"), self.n_knick_spin)

        self.smooth_spin = QSpinBox()
        self.smooth_spin.setRange(0, 30)
        self.smooth_spin.setValue(0)
        self.smooth_spin.setSuffix(" pts")
        self.smooth_spin.setToolTip(tr(
            "<b>Elevation Profile Smoothing:</b><br>"
            "Applies a Savitzky-Golay or Hanning filter to the elevation data.<br><br>"
            "• <b>Purpose:</b> Removes the 'staircase' effect caused by discrete DEM pixels.<br>"
            "• <b>Impact:</b> Improves the precision of local slope calculation and "
            "stabilizes knickpoint detection.<br>"
            "• <b>0:</b> Uses raw native pixels (Best for SL-index spikes)."
        ))
        param_layout.addRow(tr("Smoothing:"), self.smooth_spin)

        # Monte Carlo uncertainty under DEM error (GSV-Studio Rivers studio):
        # draws, σ of the vertical error and its correlation length.
        mc_row = QWidget()
        mc_layout = QHBoxLayout(mc_row)
        mc_layout.setContentsMargins(0, 0, 0, 0)
        mc_layout.setSpacing(6)
        self.mc_draws_spin = QSpinBox()
        self.mc_draws_spin.setRange(0, 5000)
        self.mc_draws_spin.setSingleStep(100)
        self.mc_draws_spin.setValue(0)
        self.mc_draws_spin.setSpecialValueText(tr("off"))
        self.mc_draws_spin.setSuffix(tr(" draws"))
        self.mc_draws_spin.setToolTip(tr(
            "<b>Monte Carlo uncertainty:</b><br>"
            "Each draw adds a Gaussian vertical error to the river profile, "
            "correlated along the channel, and repeats the χ–z analysis. Gives "
            "the 95 % interval of every segment k_sn and of the best θ, and the "
            "share of draws that find each knickpoint. 0 = off; 500 draws is a "
            "good start."))
        self.mc_sigma_spin = QDoubleSpinBox()
        self.mc_sigma_spin.setRange(0.0, 50.0)
        self.mc_sigma_spin.setDecimals(1)
        self.mc_sigma_spin.setValue(2.0)
        self.mc_sigma_spin.setPrefix("σ ")
        self.mc_sigma_spin.setSuffix(" m")
        self.mc_sigma_spin.setToolTip(tr(
            "Standard deviation of the vertical DEM error (m). Set it from the "
            "accuracy published for your DEM."))
        self.mc_length_spin = QDoubleSpinBox()
        self.mc_length_spin.setRange(0.0, 10000.0)
        self.mc_length_spin.setDecimals(0)
        self.mc_length_spin.setValue(0.0)
        self.mc_length_spin.setPrefix("L ")
        self.mc_length_spin.setSuffix(" m")
        self.mc_length_spin.setToolTip(tr(
            "Correlation length of the error along the channel (m): two points "
            "Δd apart have correlation exp(−Δd / L). 0 = independent errors."))
        for spin in (self.mc_sigma_spin, self.mc_length_spin):
            spin.setEnabled(False)
        self.mc_draws_spin.valueChanged.connect(
            lambda n: [w.setEnabled(n > 0) for w in (self.mc_sigma_spin, self.mc_length_spin)])
        mc_layout.addWidget(self.mc_draws_spin, stretch=1)
        mc_layout.addWidget(self.mc_sigma_spin, stretch=1)
        mc_layout.addWidget(self.mc_length_spin, stretch=1)
        param_layout.addRow(tr("Uncertainty:"), mc_row)

        root.addWidget(param_group)

        # ── Compute ───────────────────────────────────────────────────
        self.compute_btn = QPushButton(tr("Compute all basins"))
        self.compute_btn.setFixedHeight(36)
        self.compute_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d6a9f; color: white;
                border-radius: 4px; font-weight: bold;
            }
            QPushButton:hover   { background-color: #3a7fc1; }
            QPushButton:pressed { background-color: #1f4f7a; }
            QPushButton:disabled{ background-color: #aaa; }
        """)
        self.compute_btn.clicked.connect(self._on_compute)
        root.addWidget(self.compute_btn)
        root.addWidget(self._progress_container)

        # ── View toggle ───────────────────────────────────────────────
        # ── Display & Layers Group ────────────────────────────────────
        display_group = QgsCollapsibleGroupBox(tr("Display && Layers"))
        display_layout = QVBoxLayout(display_group)
        display_layout.setSpacing(10)

        # 1. View Toggle (Top of the group)
        view_toggle_layout = QHBoxLayout()
        self.btn_longitudinal = QRadioButton(tr("Longitudinal"))
        self.btn_chi          = QRadioButton(tr("Chi-plot"))
        self.btn_slope_area   = QRadioButton(tr("Slope–area"))
        self.btn_slope_area.setToolTip(tr(
            "Log–log plot of local channel slope against drainage area for every "
            "cell of the basin (binned medians with quartiles), with the "
            "piecewise fit and the proposed channel-initiation area."))
        self.btn_longitudinal.setChecked(True)
        
        self._view_btn_group = QButtonGroup()
        self._view_btn_group.addButton(self.btn_longitudinal, 0)
        self._view_btn_group.addButton(self.btn_chi,          1)
        self._view_btn_group.addButton(self.btn_slope_area,   2)
        
        view_toggle_layout.addWidget(self.btn_longitudinal)
        view_toggle_layout.addWidget(self.btn_chi)
        view_toggle_layout.addWidget(self.btn_slope_area)
        display_layout.addLayout(view_toggle_layout)

        # Small horizontal separator line
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        display_layout.addWidget(line)

        # 2. Longitudinal Specific Layers
        self._long_group = QWidget() # On utilise un QWidget simple pour grouper
        lg = QVBoxLayout(self._long_group)
        lg.setContentsMargins(0, 0, 0, 0)

        self.chk_equil = QCheckBox(tr("Equilibrium profile (Hack)"))
        self.chk_equil.setChecked(True)
        lg.addWidget(self.chk_equil)

        # SL / SLk selection sub-layout
        sl_box = QgsCollapsibleGroupBox(tr("SL Index Display"))
        sl_layout = QVBoxLayout(sl_box)
        
        self.chk_sl_invert = QCheckBox(tr("Invert Y2 axis"))
        self.chk_sl_invert.setChecked(True)
        self.btn_sl_none = QRadioButton(tr("Hide SL"))
        self.btn_sl_raw  = QRadioButton(tr("Show SL (raw)"))
        self.btn_slk     = QRadioButton(tr("Show SLk (normalized)"))
        self.btn_sl_raw.setChecked(True)

        self._sl_btn_group = QButtonGroup()
        self._sl_btn_group.addButton(self.btn_sl_none, 0)
        self._sl_btn_group.addButton(self.btn_sl_raw,  1)
        self._sl_btn_group.addButton(self.btn_slk,     2)

        sl_layout.addWidget(self.chk_sl_invert)
        sl_layout.addWidget(self.btn_sl_none)
        sl_layout.addWidget(self.btn_sl_raw)
        sl_layout.addWidget(self.btn_slk)
        lg.addWidget(sl_box)

        self.chk_knick_long = QCheckBox(tr("Show Knickpoints"))
        self.chk_knick_long.setChecked(True)
        lg.addWidget(self.chk_knick_long)

        display_layout.addWidget(self._long_group)

        # 3. Chi-plot Specific Layers
        self._chi_group = QWidget()
        cg = QVBoxLayout(self._chi_group)
        cg.setContentsMargins(0, 0, 0, 0)

        self.chk_ksn_profile = QCheckBox(tr("k_sn profile (continuous)"))
        self.chk_ksn_segs    = QCheckBox(tr("k_sn segments (bars)"))
        self.chk_equil_chi   = QCheckBox(tr("Equilibrium line (mean k_sn)"))
        self.chk_knick_chi   = QCheckBox(tr("Knickpoints"))
        self.chk_network_chi = QCheckBox(tr("All channels (DEM network)"))
        
        for chk in (self.chk_ksn_profile, self.chk_ksn_segs,
                    self.chk_equil_chi, self.chk_knick_chi, self.chk_network_chi):
            cg.addWidget(chk)
            if chk != self.chk_equil_chi:
               chk.setChecked(True)

        display_layout.addWidget(self._chi_group)
        self._chi_group.setVisible(False) # Hidden by default

        root.addWidget(display_group)

        # --- Connections ---
        self.btn_longitudinal.toggled.connect(self._on_view_toggled)
        self.btn_slope_area.toggled.connect(self._on_view_toggled)
        # Connect all checkboxes/radios to a single refresh slot
        for chk in (self.chk_equil, self.chk_knick_long, self.chk_sl_invert,
                    self.btn_sl_none, self.btn_sl_raw, self.btn_slk,
                    self.chk_ksn_profile, self.chk_ksn_segs,
                    self.chk_equil_chi, self.chk_knick_chi, self.chk_network_chi):
            if isinstance(chk, QCheckBox):
                chk.stateChanged.connect(self._on_layer_toggled)
            else:
                chk.toggled.connect(self._on_layer_toggled)
        
        self.style_manager = FluvialStyleWidget()
        root.addWidget(self.style_manager)

        self.style_manager.styleChanged.connect(self._send_to_plot)

        # ── Basin tree ────────────────────────────────────────────────
        results_group  = QgsCollapsibleGroupBox(tr("Results"))
        results_layout = QVBoxLayout(results_group)

        self.basin_tree = QTreeWidget()
        self.basin_tree.setHeaderLabels([
            tr("Basin"), 
            tr("Length (km)"), 
            tr("SLk max"), 
            tr("χ max"),
            tr("ksn mean"), 
            tr("ksn max"), 
            tr("θ local"),     
            tr("Knickpts"),
            tr("N points"),
        ])
        self.basin_tree.setFixedHeight(160)
        self.basin_tree.setSortingEnabled(True)
        self.basin_tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.basin_tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.basin_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.basin_tree.customContextMenuRequested.connect(
            self._on_tree_context_menu
        )
        results_layout.addWidget(self.basin_tree)

        # Navigation ◄ ►
        nav_layout = QHBoxLayout()
        self.prev_btn = QPushButton("◄")
        self.prev_btn.setFixedWidth(40)
        self.prev_btn.clicked.connect(self._on_prev)
        self.prev_btn.setEnabled(False)

        self.nav_label = QLabel("—")
        self.nav_label.setAlignment(Qt.AlignCenter)
        self.nav_label.setStyleSheet("color: #666; font-size: 11px;")

        self.next_btn = QPushButton("►")
        self.next_btn.setFixedWidth(40)
        self.next_btn.clicked.connect(self._on_next)
        self.next_btn.setEnabled(False)

        nav_layout.addWidget(self.prev_btn)
        nav_layout.addWidget(self.nav_label, stretch=1)
        nav_layout.addWidget(self.next_btn)
        results_layout.addLayout(nav_layout)

        # Stats bar
        stats_layout = QHBoxLayout()
        self.stat_n_label    = QLabel("—")
        self.stat_slk_label  = QLabel("—")
        self.stat_ksn_label  = QLabel("—")
        self.stat_knk_label  = QLabel("—")
        for lbl, widget in [
            ("n:",        self.stat_n_label),
            ("SLk mean:", self.stat_slk_label),
            ("ksn mean:", self.stat_ksn_label),
            ("knick:",    self.stat_knk_label),
        ]:
            stats_layout.addWidget(QLabel(tr(lbl)))
            stats_layout.addWidget(widget)
            stats_layout.addStretch(1)
        results_layout.addLayout(stats_layout)

        root.addWidget(results_group)

        # ── WebEngineView ──────────────────────────────────────────────
        self.webview.setMinimumHeight(420)
        self.webview.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Expanding
        )
        root.addWidget(self.webview)

        # ── Export ────────────────────────────────────────────────────
        export_group = QgsCollapsibleGroupBox(tr("Export"))
        export_layout = QVBoxLayout(export_group)

        self.export_widget = RockMorphExportGroup(
            formats=["png", "jpg", "svg", "pdf", "csv", "json", "gpkg"],
            parent=self
        )
        self.export_widget.exportRequested.connect(self._on_export)
        export_layout.addWidget(self.export_widget)
        root.addWidget(export_group)

        # ── Warnings ──────────────────────────────────────────────────
        self.warning_label = QLabel("")
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet("color: #c0392b; font-size: 10px;")
        self.warning_label.setVisible(False)
        root.addWidget(self.warning_label)

    # ------------------------------------------------------------------
    # FAC combo — show/hide auto label
    # ------------------------------------------------------------------

    def _on_fac_changed(self, layer):
        is_auto = (layer is None or not layer.isValid())
        self._fac_auto_label.setVisible(is_auto)

    # ------------------------------------------------------------------
    # Basin layer changed — repopulate label combo
    # ------------------------------------------------------------------

    def _on_basin_layer_changed(self, layer):
        self.label_combo.clear()
        self.label_combo.addItem(tr("Auto-detect"), None)
        if layer is None:
            return
        for field in layer.fields():
            self.label_combo.addItem(field.name(), field.name())

    # ------------------------------------------------------------------
    # Theta slider — live update if results already computed
    # ------------------------------------------------------------------

    def _on_theta_changed(self, value: int):
        theta = value / 100.0
        self._theta_label.setText(f"{theta:.2f}")
        # If results exist — recompute chi/ksn in place (lightweight)
        # Full recompute is too slow for live update; we recalculate
        # only chi and ksn from the cached profile arrays.
        if self._results:
            self._recompute_chi_ksn(theta)
            self._show_active()

    def _recompute_chi_ksn(self, theta_ref: float):
        """
        Lightweight recompute of chi and ksn from cached arrays.
        Does NOT re-run GRASS or MainRiverExtractor.
        Called when user moves the theta slider.
        """

        a0 = self.a0_spin.value()
        ksn_method = self.ksn_method_combo.currentData()

        for r in self._results:
            # Lists may hold None (JSON nulls): dtype=float turns them into NaN.
            dist  = np.array(r["distances_m"], dtype=float)
            area  = np.array(r["area_m2"], dtype=float)
            slope = np.array(r["slope_local"], dtype=float)
            elev  = np.array(r["elevations"], dtype=float)

            # χ in the same source → outlet order as every other array.
            chi = self._engine._compute_chi(dist, area, theta_ref, a0)
            r["chi"]     = self._engine._sanitize_list(chi)
            r["chi_max"] = round(float(np.nanmax(chi)), 4)

            # Same window as the full computation (stored by the engine);
            # window_size=None made the former code raise TypeError (audit C5).
            ksn_prof, th_local = self._engine._compute_ksn_loglog_V3(
                slope, area, theta_ref, int(r.get("ksn_window", MIN_SEGMENT_PTS))
            )
            # Missing k_sn stays missing (it was replaced by 0, which biased
            # the curves and the mean).
            r["ksn_profile"] = self._engine._sanitize_list(ksn_prof)
            finite = np.isfinite(ksn_prof)
            r["ksn_mean"]    = round(float(np.nanmean(ksn_prof)), 2) if finite.any() else 0
            r["ksn_max"]     = round(float(np.nanmax(ksn_prof)),  2) if finite.any() else 0
            r["theta_local"] = round(float(np.nanmean(th_local)), 4) if np.isfinite(th_local).any() else 0
            r["theta_ref"]   = theta_ref

            # Knickpoints keep their position; their χ follows the new θ.
            # Their Monte Carlo support and the segment intervals belong to
            # the θ of the computation, so they are dropped (the new segments
            # carry none); the best-θ interval does not depend on θ ref.
            knickpoints = r.get("knickpoints", [])
            for kp in knickpoints:
                kp["chi"] = round(float(chi[kp["idx"]]), 4)
                for key in ("support", "dist_lo95", "dist_hi95"):
                    kp.pop(key, None)
            r["ksn_segments"] = self._engine._compute_ksn_segments(
                chi, elev, slope, area, theta_ref, knickpoints, ksn_method, a0
            )
            if r.get("chi_network"):
                refresh_payload_chi(r["chi_network"], theta_ref, a0)

        self._refresh_tree()
        self._update_stats()

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------

    def _on_compute(self):
        dem_layer    = self.dem_combo.currentLayer()
        basin_layer  = self.basin_combo.currentLayer()
        stream_layer = self.stream_combo.currentLayer()

        if not self._engine.validate(
            dem_layer    = dem_layer,
            basin_layer  = basin_layer,
            stream_layer = stream_layer,
        ):
            self.show_error(tr(
                "Please select a valid DEM, a polygon basin layer, "
                "and a line stream network."
            ))
            return

        fac_layer = self.fac_combo.currentLayer()

        params = {
            "dem_layer":     dem_layer,
            "basin_layer":   basin_layer,
            "stream_layer":  stream_layer,
            "fac_layer":     fac_layer if (fac_layer and fac_layer.isValid()) else None,
            "label_field":   self.label_combo.currentData(),
            "snap_dist_m":   self.snap_spin.value(),
            "theta_ref":     self.theta_slider.value() / 100.0,
            "a0":            self.a0_spin.value(),
            "n_knickpoints": self.n_knick_spin.value(),
            "smooth":        self.smooth_spin.value(),
            "ksn_method":    self.ksn_method_combo.currentData(),
            "chi_network":   self.network_check.isChecked(),
            "network_threshold_km2": self.network_threshold_spin.value(),
            "uncertainty_draws":     self.mc_draws_spin.value(),
            "elevation_error_m":     self.mc_sigma_spin.value(),
            "correlation_length_m":  self.mc_length_spin.value(),
            "uncertainty_seed":      0,
        }

        self.compute_btn.setEnabled(False)
        self.compute_btn.setText(tr("Computing…"))
        self.set_loading_state(True, tr("Starting computation..."))

        self._worker = ComputeWorker(self._engine, params)
        self._worker.progress.connect(self.update_progress)
        self._worker.finished.connect(self._on_compute_finished)
        self._worker.error.connect(self._on_compute_error)
        self._worker.start()

    def _on_compute_finished(self, result: dict):
        self.compute_btn.setEnabled(True)
        self.compute_btn.setText(tr("Compute all basins"))
        self.set_loading_state(False)

        self._results = result.get("results", [])
        warnings      = result.get("warnings", [])
        skipped       = result.get("skipped",  [])
        fac_auto      = result.get("fac_auto", False)

        if not self._results:
            self.show_error(tr("No valid basins found."))
            return

        # Resolve dist_m in knickpoints (idx → actual distance)
        for r in self._results:
            dist_arr = r["distances_m"]
            for kp in r.get("knickpoints", []):
                idx = kp.get("idx", 0)
                kp["dist_m"] = round(dist_arr[idx], 1) \
                    if idx < len(dist_arr) else 0.0

        if fac_auto:
            warnings.insert(0, tr(
                "Flow accumulation computed automatically via GRASS."
            ))

        if warnings:
            self.warning_label.setText("\n".join(warnings[:5]))
            self.warning_label.setVisible(True)
        else:
            self.warning_label.setVisible(False)

        self._results = sorted(
            self._results,
            key=lambda r: _natural_sort_key(r["label"])
        )

        self._active_index = 0
        self._clear_rubber_bands()
        self._refresh_tree()
        self._update_stats()
        self._update_nav_buttons()
        self._show_active()

        msg = tr(f"{len(self._results)} basins computed.")
        if skipped:
            msg += tr(f" {len(skipped)} skipped.")
        self.show_info(msg)

    def _on_compute_error(self, message: str):
        self.compute_btn.setEnabled(True)
        self.compute_btn.setText(tr("Compute all basins"))
        self.set_loading_state(False)
        self.show_error(message)

    # ------------------------------------------------------------------
    # View toggle
    # ------------------------------------------------------------------

    def _on_view_toggled(self, checked: bool):
        if self.btn_longitudinal.isChecked():
            self._view_mode = "longitudinal"
        elif self.btn_slope_area.isChecked():
            self._view_mode = "slope_area"
        else:
            self._view_mode = "chi"
        self._long_group.setVisible(self._view_mode == "longitudinal")
        self._chi_group.setVisible(self._view_mode == "chi")
        if self._results:
            self._send_to_plot()

    def _on_threshold_changed(self, value: float):
        if self._results and self._view_mode == "slope_area":
            self._send_to_plot()

    def _on_layer_toggled(self):
        if self._results:
            self._send_to_plot()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _on_prev(self):
        if self._active_index > 0:
            self._active_index -= 1
            self._show_active()

    def _on_next(self):
        if self._active_index < len(self._results) - 1:
            self._active_index += 1
            self._show_active()

    def _show_active(self):
        if not self._results:
            return
        self.basin_tree.blockSignals(True)
        self.basin_tree.clearSelection()
        item = self.basin_tree.topLevelItem(self._active_index)
        if item:
            item.setSelected(True)
            self.basin_tree.scrollToItem(item)
        self.basin_tree.blockSignals(False)
        self._update_nav_buttons()
        self._send_to_plot(
            single_fid=self._results[self._active_index]["fid"]
        )
        # Draw knickpoints on map canvas
        self._draw_knickpoints(self._results[self._active_index])
        self._update_best_theta()
        self._update_slope_area_button()

    def _update_best_theta(self):
        """Shows the best concavity of the active basin next to the θ slider."""
        result = self._results[self._active_index] if self._results else {}
        theta = result.get("theta_best")
        if theta is None:
            self.best_theta_label.setText("—")
            self.apply_best_theta_btn.setEnabled(False)
            return
        text = f"{theta:.2f}  (R² {result.get('theta_best_r2', 0):.3f})"
        if result.get("theta_best_at_bound"):
            text += tr("  — at the search limit, not constrained")
        network = result.get("chi_network") or {}
        if network.get("theta_best") is not None:
            text += tr("  · all channels {0:.2f} (R² {1:.3f})").format(
                network["theta_best"], network.get("theta_best_r2") or 0.0)
            if network.get("theta_best_at_bound"):
                text += tr(", at the limit")
        self.best_theta_label.setText(text)
        self.apply_best_theta_btn.setEnabled(abs(theta - self.theta_slider.value() / 100.0) > 1e-6)

    def _update_slope_area_button(self):
        """Enables the slope–area threshold button when the active basin has a break."""
        result = self._results[self._active_index] if self._results else {}
        slope_area = result.get("slope_area") or {}
        threshold = slope_area.get("threshold_km2")
        clear = bool(slope_area.get("fluvial_clear"))
        # Only a break followed by a clear channel law is offered: a break in
        # noise would silently set a meaningless network threshold.
        self.apply_slope_area_btn.setEnabled(threshold is not None and clear)
        if not slope_area:
            self.apply_slope_area_btn.setToolTip(tr(
                "No slope–area data for the active basin: check 'All channels' and compute."))
        elif not clear:
            self.apply_slope_area_btn.setToolTip(tr(
                "<b>Unclear fluvial regime</b> in the active basin: no piece of the "
                "slope–area fit has a plausible concavity with a good R², so no "
                "channel head can be read. A canopy-filled DSM (SRTM, Copernicus) "
                "often does this; prefer a bare-earth DEM."))
        elif threshold is None:
            self.apply_slope_area_btn.setToolTip(tr(
                "The slope falls as one power law from the smallest resolved area "
                "(θ {0:.2f}): the DEM shows no channel head, so no threshold is "
                "proposed. Keep a stated threshold.").format(slope_area.get("concavity") or 0.0))
        else:
            self.apply_slope_area_btn.setToolTip(tr(
                "Proposed channel-initiation area: {0:.3g} km² (θ {1:.2f}).").format(
                threshold, slope_area.get("concavity") or 0.0))

    def _apply_slope_area_threshold(self):
        """Copies the active basin's slope–area break into the network threshold."""
        if not self._results:
            return
        slope_area = self._results[self._active_index].get("slope_area") or {}
        threshold = slope_area.get("threshold_km2")
        if threshold is None or not slope_area.get("fluvial_clear"):
            return
        low = self.network_threshold_spin.minimum()
        self.network_threshold_spin.setValue(max(low, float(threshold)))

    def _apply_best_theta(self):
        """Moves the θ slider to the active basin's best concavity (live recompute)."""
        if not self._results:
            return
        theta = self._results[self._active_index].get("theta_best")
        if theta is not None:
            self.theta_slider.setValue(int(round(theta * 100)))

    def _update_nav_buttons(self):
        total = len(self._results)
        idx   = self._active_index
        self.prev_btn.setEnabled(idx > 0)
        self.next_btn.setEnabled(idx < total - 1)
        self.nav_label.setText(
            f"{idx + 1} / {total}" if total > 1 else ""
        )

    # ------------------------------------------------------------------
    # Tree
    # ------------------------------------------------------------------

    def _refresh_tree(self):
        self.basin_tree.clear()
        for r in self._results:
            item = QTreeWidgetItem(self.basin_tree)
            item.setText(0, r["label"])
            item.setText(1, f"{r['length_km']:.3f}")        
            item.setText(2, f"{r['slk_max']:.3f}")
            item.setText(3, f"{r['chi_max']:.3f}")
            item.setText(4, f"{r['ksn_mean']:.3f}")
            item.setText(5, f"{r['ksn_max']:.3f}")
            item.setText(6, f"{r['theta_local']:.3f}")      
            item.setText(7, str(len(r.get("knickpoints", []))))
            item.setText(8, f"Points:     {r['n_points']}")

            item.setData(0, Qt.UserRole, r["fid"])
        for col in range(9):
            self.basin_tree.resizeColumnToContents(col)

    def _on_selection_changed(self):
        selected = self.basin_tree.selectedItems()
        if not selected:
            return
        idx = self.basin_tree.indexOfTopLevelItem(selected[0])
        if idx >= 0:
            self._active_index = idx
            self._update_nav_buttons()
        fids = [item.data(0, Qt.UserRole) for item in selected]
        self._send_to_plot(
            single_fid     = fids[0] if len(fids) == 1 else None,
            highlight_fids = fids,
        )
        if len(fids) == 1:
            r = self._find_result(fids[0])
            if r:
                self._draw_knickpoints(r)

    def _on_tree_context_menu(self, pos):
        item = self.basin_tree.itemAt(pos)
        if item is None:
            return
        fid = item.data(0, Qt.UserRole)
        if fid is None:
            return

        menu            = QMenu(self)
        zoom_action     = menu.addAction(tr("Zoom to Basin"))
        select_action   = menu.addAction(tr("Select on Map"))
        menu.addSeparator()
        copy_action     = menu.addAction(tr("Copy Stats to Clipboard"))
        export_action   = menu.addAction(tr("Export This Profile (CSV)…"))
        knick_action    = menu.addAction(tr("Export Knickpoints (CSV)…"))

        chosen = menu.exec_(
            self.basin_tree.viewport().mapToGlobal(pos)
        )
        if chosen == zoom_action:    self._zoom_to_basin(fid)
        elif chosen == select_action:  self._select_on_map(fid)
        elif chosen == copy_action:    self._copy_basin_stats(fid)
        elif chosen == export_action:  self._export_basin_profile(fid)
        elif chosen == knick_action:   self._export_knickpoints(fid)

    # ------------------------------------------------------------------
    # Stats bar
    # ------------------------------------------------------------------

    def _update_stats(self):
        if not self._results:
            return
        n     = len(self._results)
        slks  = [r["slk_max"]  for r in self._results]
        ksns  = [r["ksn_mean"] for r in self._results]
        knks  = [len(r.get("knickpoints", [])) for r in self._results]
        self.stat_n_label.setText(str(n))
        self.stat_slk_label.setText(f"{sum(slks)/n:.3f}")
        self.stat_ksn_label.setText(f"{sum(ksns)/n:.1f}")
        self.stat_knk_label.setText(f"{sum(knks)/n:.1f}")

    # ------------------------------------------------------------------
    # Plot communication
    # ------------------------------------------------------------------

    def _send_to_plot(
        self,
        single_fid:     int  = None,
        highlight_fids: list = None,
    ):
        if not self._results:
            return

        # Both views — show active basin only
        # highlight_fids used for multi-selection emphasis
        if single_fid is not None:
            display = [r for r in self._results if r["fid"] == single_fid]
        else:
            display = [self._results[self._active_index]]

        if self.btn_sl_none.isChecked():
            sl_mode = "none"
        elif self.btn_sl_raw.isChecked():
            sl_mode = "sl"
        else:
            sl_mode = "slk"

        # create a clean copy of display without geometry for JSON serialization
        clean_display = []
        for r in display:
            r_clean = r.copy()
            if "geom" in r_clean:
                del r_clean["geom"] # delete geometry to reduce payload size
            # The chart only needs χ, z and the tree of the DEM network; the
            # areas and steps stay in Python for the θ slider.
            # The plot needs the Monte Carlo summary, not every draw.
            if r_clean.get("uncertainty"):
                r_clean["uncertainty"] = {key: value for key, value in r_clean["uncertainty"].items()
                                          if key not in ("theta_best_draws", "knickpoint_frequency")}
            network = r_clean.pop("chi_network", None)
            if (network and network.get("n_cells") and self._view_mode == "chi"
                    and self.chk_network_chi.isChecked()):
                r_clean["chi_network"] = {key: network[key] for key in ("chi", "z", "parent")}
            if self._view_mode != "slope_area":
                r_clean.pop("slope_area", None)
            clean_display.append(r_clean)

        payload = {
            "view_mode":       self._view_mode,
            "network_threshold_km2": self.network_threshold_spin.value(),
            "results":         clean_display,
            "highlight_fids":  highlight_fids or [],

            # Layer toggles — longitudinal
            "show_equil":      self.chk_equil.isChecked(),
            "sl_mode":   sl_mode,
            "invert_sl": self.chk_sl_invert.isChecked(),
            "show_knick_long": self.chk_knick_long.isChecked(),

            # Layer toggles — chi
            "show_ksn_profile": self.chk_ksn_profile.isChecked(),
            "show_ksn_segs":    self.chk_ksn_segs.isChecked(),
            "show_equil_chi":   self.chk_equil_chi.isChecked(),
            "show_knick_chi":   self.chk_knick_chi.isChecked(),
            "show_network_chi": self.chk_network_chi.isChecked(),

            "style":           self.style_manager.get_style_config(),
        }

        self._last_data = payload
        js = f"updatePlot({json.dumps(json.dumps(payload))})"
        self.run_js(js)

    # ------------------------------------------------------------------
    # Knickpoint rubber bands on map canvas
    # ------------------------------------------------------------------

    def _clear_rubber_bands(self):
        for rb in self._rubber_bands:
            rb.reset()
        self._rubber_bands.clear()

    def _draw_knickpoints(self, result: dict):
        """Draw knickpoint markers on the QGIS map canvas."""
        self._clear_rubber_bands()

        knickpoints = result.get("knickpoints", [])
        if not knickpoints:
            return

        # The main river geometry is kept in the result, in the CRS of the
        # stream layer and oriented source -> outlet (audit M10: the former
        # lookup always returned None, so no marker was ever drawn).
        river_geom = result.get("geom")
        stream_layer = self.stream_combo.currentLayer()
        if river_geom is None or river_geom.isEmpty() or stream_layer is None:
            return

        canvas     = self.iface.mapCanvas()
        canvas_crs = canvas.mapSettings().destinationCrs()
        # Knickpoints lie on the river: transform from the STREAM CRS (the
        # former code used the basin CRS).
        transform = None
        if stream_layer.crs() != canvas_crs:
            transform = QgsCoordinateTransform(stream_layer.crs(), canvas_crs, QgsProject.instance())
        to_crs = self._distance_to_crs_units(result)

        for kp in knickpoints:
            pt = river_geom.interpolate(to_crs(kp.get("dist_m", 0.0)))
            if pt.isEmpty():
                continue
            pt_xy = pt.asPoint()
            if transform:
                pt_xy = transform.transform(pt_xy)

            rb = QgsRubberBand(canvas, WkbTypes.PointGeometry)
            rb.setColor(QColor(231, 76, 60))    # red
            rb.setIconSize(10 if kp.get("rank", 1) == 1 else 8)
            rb.setIcon(QgsRubberBand.ICON_CIRCLE)
            rb.addPoint(pt_xy)
            self._rubber_bands.append(rb)

        canvas.refresh()

    # ------------------------------------------------------------------
    # Context menu helpers
    # ------------------------------------------------------------------

    def _zoom_to_basin(self, fid: int):
        layer = self.basin_combo.currentLayer()
        if not layer:
            return
        feature = layer.getFeature(fid)
        if not feature.isValid():
            return
        canvas = self.iface.mapCanvas()
        extent = feature.geometry().boundingBox()
        extent.scale(1.1)
        basin_crs  = layer.crs()
        canvas_crs = canvas.mapSettings().destinationCrs()
        if basin_crs != canvas_crs:
            t = QgsCoordinateTransform(
                basin_crs, canvas_crs, QgsProject.instance()
            )
            extent = t.transformBoundingBox(extent)
        canvas.setExtent(extent)
        canvas.refresh()

    def _select_on_map(self, fid: int):
        layer = self.basin_combo.currentLayer()
        if not layer:
            return
        layer.selectByIds([fid])

    def _copy_basin_stats(self, fid: int):
        r = self._find_result(fid)
        if not r:
            return
        n_knick = len(r.get("knickpoints", []))
        text = (
            f"Basin: {r['label']}\n"
            f"---------------------------\n"
            f"SLk max:    {r['slk_max']:.4f}\n"
            f"χ max:      {r['chi_max']:.4f}\n"
            f"k_sn mean:  {r['ksn_mean']:.2f}\n"
            f"k_sn max:   {r['ksn_max']:.2f}\n"
            f"θ local:    {r['theta_local']:.4f}\n"
            f"θ ref:      {r['theta_ref']:.2f}\n"
            f"Knickpts:   {n_knick}\n"
            f"Length:     {r['length_km']:.3f} km\n"
            f"Points:     {r['n_points']}"
        )
        QApplication.clipboard().setText(text)
        self.show_info(tr(f"Stats for '{r['label']}' copied."))

    def _export_basin_profile(self, fid: int):
        r = self._find_result(fid)
        if not r:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export Profile"),
            f"fluvial_{r['label']}.csv",
            "CSV Files (*.csv)"
        )
        if not path:
            return
        rows = [
            {
                "dist_m":  self.safe_round(d, 1),
                "elev_m":  self.safe_round(e, 2),
                "area_m2": self.safe_round(a, 1),
                "slope":   self.safe_round(s, 6),
                "sl":      self.safe_round(sl, 2),
                "slk":     self.safe_round(slk, 4),
                "chi":     self.safe_round(c, 4),
                "ksn":     self.safe_round(k, 2),
            }
            for d, e, a, s, sl, slk, c, k in zip(
                r["distances_m"], r["elevations"], r["area_m2"],
                r["slope_local"], r["sl"], r["slk"],
                r["chi"], r["ksn_profile"],
            )
        ]
        headers = ["dist_m", "elev_m", "area_m2", "slope",
                   "sl", "slk", "chi", "ksn"]
        self._exporter.save_csv(rows, headers, path)

    def _export_knickpoints(self, fid: int):
        r = self._find_result(fid)
        if not r:
            return
        knickpoints = r.get("knickpoints", [])
        if not knickpoints:
            self.show_error(tr("No knickpoints for this basin."))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export Knickpoints"),
            f"knickpoints_{r['label']}.csv",
            "CSV Files (*.csv)"
        )
        if not path:
            return
        rows = [
            {
                "basin":   r["label"],
                "chi":     kp["chi"],
                "dist_m":  kp["dist_m"],
                "elev_m":  kp["elev_m"],
                "support": kp.get("support"),
                "dist_lo95": kp.get("dist_lo95"),
                "dist_hi95": kp.get("dist_hi95"),
            }
            for kp in knickpoints
        ]
        self._exporter.save_csv(rows, ["basin", "chi", "dist_m", "elev_m", "support",
                                       "dist_lo95", "dist_hi95"], path)

    # ------------------------------------------------------------------
    # BasePanel abstract methods
    # ------------------------------------------------------------------

    def _on_result(self, data: dict):
        pass  # panel drives plot directly

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _on_export(self, fmt: str):
        fmt_lower = fmt.lower()
        if fmt_lower == "gpkg":
            if self._last_data is None:
                self.show_error(tr("No data — run Compute first."))
                return
            self._on_export_geopackage()
            return
    
        if fmt_lower == "csv":
            if not self._results:
                self.show_error(tr("No data — run Compute first."))
                return
            self._exporter.export_csv(
                self._build_csv_rows(),
                self._csv_headers(),
                parent=self,
            )
            return
        
        if fmt_lower == "json":
            if self._last_data is None:
                self.show_error(tr("No data — run Compute first."))
                return
            self._exporter.export_json(self._last_data, parent=self)
            return
        ok, path, dpi = self._exporter.prepare_image_export(
            fmt_lower, parent=self
        )
        if not ok:
            return
        self._pending_export_path = path
        self._pending_export_dpi  = dpi
        self.run_js(
            f"exportViaSvg('{self.div_id}')"
        )

    def _csv_headers(self) -> list:
        return ["label", "fid", "sl_index max", "slk_index (normalized) max", "chi_max",
                "ksn_mean", "ksn_max", "theta_local",
                "theta_ref", "theta_best", "theta_best_lo95", "theta_best_hi95",
                "n_knickpoints", "length_km"]

    def _build_csv_rows(self) -> list:
        return [
            {
                "label":         r["label"],
                "fid":           r["fid"],
                "sl_index max":  r["sl_max"],
                "slk_index (normalized) max": r["slk_max"],
                "chi_max":       r["chi_max"],
                "ksn_mean":      r["ksn_mean"],
                "ksn_max":       r["ksn_max"],
                "theta_local":   r["theta_local"],
                "theta_ref":     r["theta_ref"],
                "theta_best":    r.get("theta_best"),
                "theta_best_lo95": (r.get("uncertainty") or {}).get("theta_best_low"),
                "theta_best_hi95": (r.get("uncertainty") or {}).get("theta_best_high"),
                "n_knickpoints": len(r.get("knickpoints", [])),
                "length_km":     r["length_km"],
            }
            for r in self._results
        ]
    


    @staticmethod
    def _distance_to_crs_units(result: dict):
        """
        Function converting a distance from the source (metres, as in
        ``distances_m``) into a length along ``result["geom"]`` in the units
        of its CRS. QgsGeometry.interpolate/curveSubstring work in CRS units,
        so metres were read as degrees in a geographic CRS (audit C3). The
        conversion is proportional: the fraction of the profile length is the
        fraction of the geometry length.
        """
        distances = [d for d in result["distances_m"] if d is not None]
        total_m = float(distances[-1]) if distances else 0.0
        total_crs = result["geom"].length()
        factor = total_crs / total_m if total_m > 0 else 1.0
        return lambda distance_m: float(distance_m) * factor

    def _on_export_geopackage(self):
        if not self._results:
            self.show_error(tr("No data to export. Compute first."))
            return

        # 1. Demander le chemin
        path = self._exporter._ask_path("gpkg", self)
        if not path: return

        crs = self.dem_combo.currentLayer().crs()
        layers_dict = {}

        # ---------------------------------------------------------
        # Layer 1: MAIN RIVERS (Single blocks)
        # ---------------------------------------------------------
        f_main = QgsFields()
        f_main.append(QgsField("basin", QVariant.String))
        f_main.append(QgsField("length_km", QVariant.Double))
        f_main.append(QgsField("ksn_mean", QVariant.Double))
        f_main.append(QgsField("chi_max", QVariant.Double)) 
        f_main.append(QgsField("n_knickpoints", QVariant.Int))
        
        feats_main = []
        for r in self._results:
            feat = QgsFeature(f_main)
            feat.setGeometry(r["geom"]) 
            feat.setAttributes([r["label"], r["length_km"], r["ksn_mean"], r["chi_max"], len(r["knickpoints"])])
            feats_main.append(feat)
        layers_dict["main_rivers"] = {"fields": f_main, "features": feats_main, "crs": crs, "geom_type": QgsWkbTypes.LineString}

        # ---------------------------------------------------------
        # Layer 2: KSN SEGMENTS (Sliced lines for mapping)
        # ---------------------------------------------------------
        f_reach = QgsFields()
        f_reach.append(QgsField("basin", QVariant.String))
        f_reach.append(QgsField("ksn", QVariant.Double))
        f_reach.append(QgsField("ksn_lo95", QVariant.Double))
        f_reach.append(QgsField("ksn_hi95", QVariant.Double))
        f_reach.append(QgsField("theta_local", QVariant.Double))
        f_reach.append(QgsField("Elevation_drop_m", QVariant.Double))
        f_reach.append(QgsField("Elevation_start_m", QVariant.Double)) 
        f_reach.append(QgsField("length_m", QVariant.Double))   


        feats_reach = []
        for r in self._results:
            geom = r["geom"]
            dists = r["distances_m"]
            to_crs = self._distance_to_crs_units(r)
            for seg in r["ksn_segments"]:
                # Cut the river between the two segment ends (metres along
                # the profile, converted to the units of the geometry CRS).
                d_start = dists[seg["idx_start"]]
                d_end   = dists[seg["idx_end"]]
                sub_geom = QgsGeometry(geom.constGet().curveSubstring(to_crs(d_start), to_crs(d_end)))
                
                feat = QgsFeature(f_reach)
                feat.setGeometry(sub_geom)
                z_start = r["elevations"][seg["idx_start"]]
                z_drop  = abs(z_start - r["elevations"][seg["idx_end"]])
                length_m = abs(d_end - d_start)
                feat.setAttributes([r["label"], seg["ksn"], seg.get("ksn_low"), seg.get("ksn_high"),
                                    seg["theta_local"], z_drop, z_start, length_m])
                feats_reach.append(feat)
        layers_dict["ksn_segments"] = {"fields": f_reach, "features": feats_reach, "crs": crs, "geom_type": QgsWkbTypes.LineString}

        # ---------------------------------------------------------
        # Layer 3: KNICKPOINTS (Points)
        # ---------------------------------------------------------
        f_knk = QgsFields()
        f_knk.append(QgsField("basin", QVariant.String))
        f_knk.append(QgsField("Elevation_m", QVariant.Double))
        f_knk.append(QgsField("distance_m", QVariant.Double))
        f_knk.append(QgsField("chi", QVariant.Double))
        f_knk.append(QgsField("support", QVariant.Double))
        f_knk.append(QgsField("dist_lo95", QVariant.Double))
        f_knk.append(QgsField("dist_hi95", QVariant.Double))

        feats_knk = []
        for r in self._results:
            geom = r["geom"]
            to_crs = self._distance_to_crs_units(r)
            for kp in r["knickpoints"]:
                # Position along the river from the distance to the source.
                pt_geom = geom.interpolate(to_crs(kp["dist_m"]))
                feat = QgsFeature(f_knk)
                feat.setGeometry(pt_geom)
                feat.setAttributes([r["label"], kp["elev_m"], kp["dist_m"], kp["chi"], kp.get("support"),
                                    kp.get("dist_lo95"), kp.get("dist_hi95")])
                feats_knk.append(feat)
        layers_dict["knickpoints"] = {"fields": f_knk, "features": feats_knk, "crs": crs, "geom_type": QgsWkbTypes.Point}

        # ---------------------------------------------------------
        # Layer 4: PROFILE POINTS (Raw data points)
        # ---------------------------------------------------------
        f_pts = QgsFields()
        f_pts.append(QgsField("basin", QVariant.String))
        f_pts.append(QgsField("distance_m", QVariant.Double))
        f_pts.append(QgsField("Elevation_m", QVariant.Double))
        f_pts.append(QgsField("chi", QVariant.Double))     
        f_pts.append(QgsField("ksn", QVariant.Double))
        f_pts.append(QgsField("sl_index", QVariant.Double))
        f_pts.append(QgsField("slk_index", QVariant.Double))

        feats_pts = []
        for r in self._results:
            geom = r["geom"]
            to_crs = self._distance_to_crs_units(r)
            for i in range(len(r["distances_m"])):
                pt_geom = geom.interpolate(to_crs(r["distances_m"][i]))
                feat = QgsFeature(f_pts)
                feat.setGeometry(pt_geom)
                feat.setAttributes([r["label"], r["distances_m"][i], r["elevations"][i], 
                                 r["chi"][i], r["ksn_profile"][i], r["sl"][i], r["slk"][i]])
                feats_pts.append(feat)
        layers_dict["profile_points"] = {"fields": f_pts, "features": feats_pts, "crs": crs, "geom_type": QgsWkbTypes.Point}

        # --- EXECUTE EXPORT ---
        success = self._exporter.save_geopackage(path, layers_dict)
        
        if success:
            res = QMessageBox.question(self, tr("Export Successful"), 
                                     tr("Would you like to add the exported layers to your map?"),
                                     QMessageBox.Yes | QMessageBox.No)
            if res == QMessageBox.Yes:
                self._load_gpkg_to_canvas(path, layers_dict.keys())

    def _load_gpkg_to_canvas(self, path, layer_names):
        """Loads the specific tables from the GPKG into QGIS."""
        for name in layer_names:
            # Format source: path_to_gpkg|layername=table_name
            uri = f"{path}|layername={name}"
            sub_layer = QgsVectorLayer(uri, f"RM_{name}", "ogr")
            if sub_layer.isValid():
                QgsProject.instance().addMapLayer(sub_layer)


    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _find_result(self, fid: int) -> dict | None:
        for r in self._results:
            if r["fid"] == fid:
                return r
        return None
    
    def safe_round(self, val, ndigits=2):
        if val is None:
            return None
        try:
            return round(val, ndigits)
        except Exception:
            return None

    def cleanup(self):
        """Called on plugin unload."""
        self._clear_rubber_bands()