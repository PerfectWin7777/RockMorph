# 07 — Refactoring and index-integration journal

This journal records every decision taken while porting the GSV-Studio
indices, IAT, AHP, composite modeller and machine learning into RockMorph,
and while fixing the bugs of the audit (initial audit of October 2026).
Each decision has an identifier (D-A… architecture, D-S… science, D-U… user
interface) so that it can be **accepted or rejected one by one**. When the
scientific literature and GSV-Studio disagree, both are given, together with
the choice made "for now" and how to switch.

Branch: `ccr-c052972c-gpr3iz`. All values quoted below were produced by the
code on this branch (QGIS 3.44.7, Python 3.12, NumPy 2.x).

---

## 1. What was added

| Tool (menu) | Files | Purpose |
|---|---|---|
| Morphometry & Active Tectonics › **Morphometric Indices** | `tools/morphometry/`, `core/basin_context_builder.py`, `core/indices/` | 60 indices for the user's own basins, with published classifications, tables, maps and charts |
| Synthesis & Statistics › **Relative Active Tectonics (Iat)** | `tools/synthesis/iat_panel.py` | El Hamdouni et al. (2008) Iat from classified indices |
| Synthesis & Statistics › **AHP Weighting** | `tools/synthesis/ahp_panel.py` | Saaty pairwise matrix, weights, CR |
| Synthesis & Statistics › **Composite Index** | `tools/synthesis/composite_panel.py` | GSV-Studio "index modeler", with directions |
| Synthesis & Statistics › **Statistics & Machine Learning** | `tools/synthesis/statistics_panel.py`, `core/indices/ml.py` | PCA, k-means, hierarchical, DBSCAN, t-SNE/UMAP, Isolation Forest, LOF |
| (shared) | `widgets/results_window.py`, `web/morphometry.html`, `web/js/morphometry.js`, `widgets/index_widgets.py` | Results window (table, charts, profiles, diagnostics), catalogue widgets |

Unit tests: `tests/` (40 tests, `python -m pytest tests`).

The GSV-Studio `dev` port of November 2026 (terrain parameters, HAND, MFD/D∞,
stream burning, best θ, χ–z segment lines, three-point dip, 3D draped maps
and probe, AHP sensitivity, main-river profiles) is described in §6d.

---

## 2. Architecture decisions

**D-A1 — A pure index library (`core/indices`).** Every index is an
`IndexSpec`: name, family, formula, unit, authors, DOI, data requirements,
parameters, published classifications and a pure function
`compute(context, params)`. The UI (catalogue tree, info card, parameter
widgets, classification editor) is generated from these specs, so adding an
index means adding one spec. The library imports only NumPy/SciPy and is
tested without QGIS.

**D-A2 — One `BasinContext` per basin.** `core/basin_context_builder.py`
extracts once what the selected indices need (polygon metrics, DEM values,
flow routing, trunk stream, network, AF split, T sections, Vf profiles), and
only what they need (`requires` flags): polygon-only indices run instantly.

**D-A3 — Flow routing inside RockMorph (NumPy), per basin.** Priority-Flood
filling (Barnes et al., 2014), D8, accumulation in topological order, trunk
stream = largest-accumulation donor up to the divide. No FAC raster and no
GRASS are required for the indices. GSV-Studio truncated the channel at
1000 cells (bug P1 of the GSV-Studio inventory); there is no limit
here.

**D-A4 — Thread safety.** QGIS layers are read on the main thread
(`collect_request`), the computation runs in a `QgsTask` (QGIS progress bar,
Cancel button), and the output layers are built back on the main thread.
The synthesis tools work on attribute tables and run on the main thread
(fast).

**D-A5 — Work CRS.** The DEM CRS when it is projected in metres; otherwise
the WGS 84 / UTM zone of the basins, with bilinear reprojection of the DEM
(same rule as GSV-Studio). Tested with a geographic DEM: SL 228 m vs 222 m
with the UTM DEM (resampling difference only).

**D-A6 — No imposed study area.** Each tool asks for its own layers (DEM,
basins, optional network; or any vector layer with numeric fields for the
synthesis tools). Outputs are **new memory layers**: the user's data are
never modified.

**D-A7 — Run is blocked until inputs are complete.** Every tool shows a
plain-language checklist ("Choose a DEM", "Tick at least one index",
"SL: the edited classification is invalid", "CR > 0.10"…). The Run button
stays disabled until the list is empty. Problems specific to one basin (DEM
coverage < 95 %, no channel above the threshold, AF split impossible…) never
block the run: they appear in the *Diagnostics* tab and in a `warnings`
field.

**D-A8 — Qt WebEngine stays the default renderer** (your decision).
`base/webengine.py` is the only place that imports it; when it is missing,
panels show a message instead of charts and everything else works. The
future installer can offer WebEngine as a checkbox.

**D-A9 — Large results window.** The dock is ~420 px wide; tables of 60
columns and correlation matrices need room. Results open in a non-modal
window (can go to a second screen). Clicking a table row selects and zooms
the basin on the map.

---

## 3. Scientific decisions

Format: *GSV-Studio* · *literature* · **choice now** · how to switch.

**D-S1 — SL reach length.** GSV-Studio: 100 m (registry) but 1000 m in the
code. Literature: reaches of fixed length or between contours (Hack, 1973);
recent Iat studies use ~200 m on 30 m DEMs. **200 m**, editable per run
(*Reach length ΔL*). The fluvial tool uses the same 200 m (D-S14).

**D-S2 — SL classes.** GSV-Studio: 100 / 300 under the name "El Hamdouni et
al. (2008)". El Hamdouni et al. (2008): **300 / 500** (class 1 ≥ 500).
**300 / 500 by default**; GSV-Studio's values are selectable as
"GSV-Studio legacy (100 / 300)" to reproduce older results; Seeber &
Gornitz (1983) also available.

**D-S3 — AF classes.** El Hamdouni et al. (2008) classify |AF − 50|
(< 7, 7–15, ≥ 15). GSV-Studio applied the Balla Ateba (2023) thresholds to
AF itself. **|AF − 50|** for both schemes. AF is measured by splitting the
basin polygon along the trunk stream extended beyond its ends (stopping at
the first exit from the basin, otherwise the line could cross itself); if
GEOS cannot split, the right-bank share is counted on DEM cells.

**D-S4 — HI.** Default: elevation–relief ratio (Pike & Wilson, 1971),
classes 0.4 / 0.5 (El Hamdouni et al., 2008). Options: GSV-Studio median
variant, curve integral (Strahler, 1952).

**D-S5 — Vf.** GSV-Studio's cross-profile algorithm is kept (flat-floor
slope threshold, adaptive shoulder for the divides, 10 profiles from 5 % to
95 % of the channel, 500 m wide, median). Two additions, both documented in
the code: (a) the valley bottom is re-centred on the lowest point within
one cell of the D8 channel (D8 runs through cell centres); (b) the floor
width is never below one DEM cell. Without them most mountain profiles gave
Vf = 0 exactly (a floor narrower than the resolution cannot be measured).
Known limit: in wide alluvial valleys a 500 m profile does not reach the
valley sides, giving Vf ≫ 1 (e.g. 19.1 for basin 2120703460); widen
*Profile width* there. Classes 0.5 / 1.0 (El Hamdouni et al., 2008).

**D-S6 — Bs.** Bl and Bw are the sides of the minimum oriented bounding
rectangle. GSV-Studio cited Cannon (1977); the usual citation is
Ramírez-Herrera (1998). Classes 3 / 4 (El Hamdouni et al., 2008).

**D-S7 — T (transverse symmetry).** Midline = principal axis of the basin
cells (GSV-Studio used the polygon vertices, which over-weights densely
digitised parts). Dd measured towards the channel side (Cox, 1994); GSV's
"maximum half-width" is an option. GSV-Studio's T classes overlapped
(−∞–0.1 then 0–0.2): merged into three classes (0.2 / 0.4).

**D-S8 — Horton–Strahler.** Counts are **streams** (consecutive links of the
same order), not links. RB, RL, RA: mean of successive ratios (GSV-Studio)
by default, Horton-law regression as an option. Network: from the DEM with
a channel-initiation area of 1 km² (GSV-Studio default), or from a vector
layer; with a vector layer whose orders start above 1 (e.g. HydroRIVERS
`ORD_STRA`), a warning says the network is truncated.

**D-S9 — Drainage intensity Di.** GSV-Studio: Fs × Dd. Faniran (1968):
Fs / Dd. **Fs × Dd (GSV-Studio) by default** as you asked; Faniran's
definition is an option.

**D-S10 — TRD and Lar.** GSV-Studio's TRD used TR × TD / 10⁶ while its
registry described Hmax − Hmean; Lar mixed units (bug P5). Defaults follow
the definitions (TRD = Hmax − Hmean; Lar = Hack's law in miles); GSV
formulas remain selectable as "legacy".

**D-S11 — TWI, SPI, STI.** Computed with Horn slope and the specific
catchment area a = A / cell width. GSV-Studio used the DEM elevation instead
of the slope (bug P3).

**D-S12 — Erosion indices (De, Ebulk, E) and U, LengthArea, TSI.** Sources
or units are not settled; GSV-Studio's formulas are kept, flagged ⚗
"experimental" in the catalogue and excluded from the tests of §6.

**D-S13 — Iat.** Mean of the class scores of the chosen components,
classes 1.5 / 2.0 / 2.5 (El Hamdouni et al., 2008). A basin with missing
components gets the mean of the available ones (as in the paper);
*Minimum components* can require all. `Iat_n` records how many were used.
Fields named like an index are scored with its default classification;
`*_score` fields are used as scores.

**D-S14 — AHP.** Weights = principal eigenvector (Saaty). GSV-Studio's
column normalisation is an option. RI for n ≤ 10 from Saaty; n = 11–16
from GSV-Studio (published tables differ in the third decimal). Run blocked
when CR > 0.10 unless the user ticks "Accept CR > 0.10".

**D-S15 — Composite index.** Criteria rescaled 0–1 (min–max over the
processed basins). New: a direction per criterion ("↓ low" for Vf, Smf and
class scores) so that 1 always means more active. Methods: mean, weighted
mean, min, max, PC1 (oriented by the sum of loadings, with loadings and
explained variance reported). Results can be split in 4 classes
(quantiles by default, class 1 = highest).

**D-S16 — Statistics & ML.** Fields standardised (z-scores). PCA by SVD
(identical to scikit-learn). k-means: scikit-learn (`random_state=42`, as
GSV-Studio) or SciPy `kmeans2` when scikit-learn is missing. Cluster labels
start at 1. DBSCAN, t-SNE, UMAP, Isolation Forest and LOF need scikit-learn
/ umap-learn; they are listed but disabled with the reason when missing.
Every clustering is also drawn in the PC1–PC2 plane.

**D-S17 — Smf (existing tool).** Classes 1.1 / 1.5 (Bull & McFadden, 1977;
El Hamdouni et al., 2008) instead of 1.4 / 1.8 (no source). NoData
elevations stay missing instead of 0 m.

**D-S18 — Fluvial tool (existing).** See §4 (C1–C8).

---

## 4. Audit fixes applied

| Id | Problem | Fix | Commit |
|---|---|---|---|
| C1 | χ reversed relative to elevation (Z~χ slope −82.9 on a synthetic river) | χ from `chi_coordinate`, all arrays source → outlet; real rivers now give positive Z~χ slopes; chi-plot line z = z_out + ksn·χ | 1e79642 |
| C2 | CSV/GPKG rows mixed two points | consequence of C1: one order for all arrays | 1e79642 |
| C3 | river geometry mirrored; distances in CRS units | geometry source → outlet; metres converted to CRS units before `interpolate`/`curveSubstring` | 1e79642 |
| C4 | "regression" k_sn crashed on the 2nd segment | local variable renamed | 1e79642 |
| C5 | θ slider raised TypeError; NaN → 0 | engine window reused; NaN kept; knickpoint χ updated | 1e79642 |
| C6 | `np.trapz` removed from NumPy 2.x | `trapezoid` alias (`core/utils.py`) | 3d27e15 |
| C7 | knickpoints: up to 2ⁿ−1, nearest to source, O(n²) | global greedy segmentation, O(n) per step, BIC stop, ranked (test: 6000 points < 1 s) | 1e79642 |
| C8 | SL from pixels sampled 3× | one sample per cell; SL by 200 m reaches mapped on the points | 1e79642 |
| C9 | rose R ≈ 0, wrong axial mean | angle doubling (Mardia & Jupp, 2000) on measured segments | 3d27e15 |
| C10 | Smf thresholds, NoData = 0 m | D-S17 | 3d27e15 |
| M1 | no WebEngine → no tool loads | `base/webengine.py` fallbacks | 3d27e15 |
| M2 | `PyQt5` imports | `qgis.PyQt` everywhere (Qt6-ready) | 3d27e15 |
| M3 | absolute registry paths | relative paths, works as `RockMorph-main` | 4e4cae2 |
| M5 | `grass7:` ids, `native:filldepressions` missing, `-a` comments | `core/processing_ids.py`, `native:fillsinkswangliu`, comments | 1e79642 |
| M6 | missing icon, wrong "about", menu left after unload | icon, metadata 0.2.0 with changelog, unload removes the menu | af6920b |
| M12 | swath crashed on empty stations | gap-aware smoothing | 3d27e15 |

Found during the work (not in the audit):

* **`web/js/plotly.min.js` was double-encoded** (UTF-8 saved through
  windows-1252): negative tick labels showed "â'0.5", marker and arrow
  symbols were broken in *all* tools. Replaced by the official 2.27.0 build
  (identical except five bytes lost in the corruption).
* GSV-Studio's `BasinArea` was labelled km² but returned m².

Second pass (all remaining major issues):

| Id | Problem | Fix |
|---|---|---|
| M4 | older tools read project layers from a QThread; no cancel | `ComputeWorker` reopens every layer in the worker thread (`base/thread_safe_layers.py`: same source, CRS, filter, selection; memory layers copied on the main thread); **Cancel** button in every progress bar, effective at the next progress report (tested: stops at 62 % after 0.3 s) |
| M7 | whole raster re-read and decoded by every reader; Int8/Int64/UInt64 crashed; some sources not openable | shared LRU cache of decoded bands (file, band, size, mtime; read-only arrays), GDAL converts every type to Float32, `GPKG:` / `|layername` sources handled; second read of a 2248 × 1848 DEM: 74 ms → 0.2 ms |
| M8 | user outlet ignored for confluence search and appended last; north-edge latitude for pixel area; O(n²) loop guard; single-ring vectoriser; wrong timing in the docstring | subdivision restricted to the area draining to the outlet (test: 11 sub-basins, 75 km², instead of 65 over the raster), outlet sorted with the others, centre latitude, set-based guard, multi-part masks sent to GDAL Polygonize, measured timing documented |
| M9 | snapping tolerance in CRS units (2 m = 2° in geographic CRS); O(n²) graph; recursive weights; NoData flipped segments | tolerance converted to CRS units, end-point grid (O(n)), iterative weights, digitised direction kept when an end has no elevation; same 15 rivers with the network in EPSG:4326 as in UTM |
| M10 | knickpoints never drawn | drawn from the stored river geometry, in the stream CRS, with metres → CRS units |
| M13 | Strahler in O(E²), recursive Horton, 3-decimal nodes (~100 m in degrees) | Kahn topological order (199 reaches in 0.09 s), iterative Horton, ~1 mm node tolerance in both CRS kinds; verified on a synthetic network (orders 1→2→3, Shreve 4) |

Found and fixed on the way:

* GRASS `r.watershed` drainage rasters (written by HydroFlow) contain
  negative codes on the region edges; Watershed rejected them as an
  "unrecognised D8 encoding" (the audit's M5 "to verify" point): accepted.
* HydroFlow wrote the straight start–end chord as `length_m` (and derived
  `slope_mean` from it): now the length along the reach.
* The fluvial tool cached the flow-accumulation LAYER created in a worker
  thread; from the second run of a session every basin failed. It caches
  the file path now.
* QGIS caches ellipsoid parameters in the first thread that asks for them;
  an entry made in a finished worker thread made the next run's distance
  measurements NaN. The worker fills that cache on the main thread first.


---

## 5. Interface decisions

**D-U1 — Four numbered steps in every panel** (1 Data · 2 Indices/Fields ·
3 Settings · 4 Run), each with tooltips that explain the science and cite
the source.

**D-U2 — Presets.** "Iat – El Hamdouni et al. (2008)", Horton–Strahler,
basin shape, relief & hypsometry, active tectonics, channel profile,
hydrological terrain. The Iat tool ticks SL, AF, HI, VF and Bs by itself
when the layer has them.

**D-U3 — Editable thresholds.** Published classifications can be edited in
a table; gaps, overlaps and non-numeric bounds are reported and block the
run. A "Reset" button restores the published values.

**D-U4 — Charts.** One y-axis per plot (the profile view stacks elevation
and SL instead of a dual axis); class colours are an ordinal blue ramp
(class 1 darkest) shared by the map and the viewer; categorical colours in
a fixed order; light and dark themes; PNG (3×) and SVG export.

---

## 6. Tests on real data

**Data** (downloaded for this test, not in the repository):
Copernicus DEM GLO-30 tiles N36/N37 W004 (Sierra Nevada and Granada basin,
Spain — the region of El Hamdouni et al., 2008, and Pérez-Peña et al.,
2010), reprojected to ETRS89 / UTM 30N at 30 m; HydroBASINS level 12
(15 basins, 28–242 km²); HydroRIVERS (199 reaches).

**Results.**

* All 54 non-experimental indices computed for all 15 basins, with both
  the DEM-derived and the HydroRIVERS network; ~1 s per basin with every
  index selected (17 s in total), 11 s for the 5 Iat indices.
* Geographic DEM (EPSG:4326) path: same values within resampling
  differences (24 s, reprojection included).
* Fluvial tool on the same basins: 8 s for 15 rivers with GRASS flow
  accumulation; χ, knickpoints and segment k_sn consistent (§4).
* Synthesis tools on the indices layer: Iat, AHP (CR 0.098), composite PC1
  (56.1 % of variance), PCA, k-means, hierarchical clustering.
* Every tool of the plugin (16) loads in headless QGIS, including from a
  folder named `RockMorph-main`.

Iat obtained (default classifications, El Hamdouni et al., 2008):

| Basin (HYBAS_ID) | Area km² | SL (m) | AF (%) | HI | Vf | Bs | Scores SL/AF/HI/Vf/Bs | Iat | Class |
|---|---|---|---|---|---|---|---|---|---|
| 2120709100 | 121.7 | 222 | 23.2 | 0.336 | 0.98 | 2.19 | 3/1/3/2/3 | 2.40 | 3 |
| 2120709110 | 130.2 | 269 | 72.6 | 0.293 | 1.99 | 1.77 | 3/1/3/3/3 | 2.60 | 4 |
| 2121255500 | 146.4 | 379 | 24.0 | 0.277 | 0.56 | 3.19 | 2/1/3/2/2 | 2.00 | 3 |
| 2120708680 | 237.0 | 712 | 49.1 | 0.376 | 0.49 | 2.33 | 1/3/3/1/3 | 2.20 | 3 |
| 2120708640 | 242.2 | 1041 | 76.8 | 0.557 | 0.24 | 1.50 | 1/1/1/1/3 | 1.40 | 1 |
| 2121255100 | 175.3 | 759 | 76.5 | 0.244 | 0.29 | 2.58 | 1/1/3/1/3 | 1.80 | 2 |
| 2120703460 | 149.0 | 204 | 40.6 | 0.165 | 19.10 | 1.71 | 3/2/3/3/3 | 2.80 | 4 |
| 2120703520 | 148.6 | 241 | 49.3 | 0.321 | 1.86 | 2.32 | 3/3/3/3/3 | 3.00 | 4 |
| 2121255140 | 136.4 | 165 | 52.3 | 0.332 | 0.96 | 1.32 | 3/3/3/2/3 | 2.80 | 4 |
| 2120704060 | 27.8 | 37 | 62.0 | 0.236 | 16.58 | 2.85 | 3/2/3/3/3 | 2.80 | 4 |
| 2120704140 | 127.0 | 670 | 30.7 | 0.261 | 0.63 | 2.41 | 1/1/3/2/3 | 2.00 | 3 |
| 2120704430 | 129.3 | 685 | 27.6 | 0.286 | 0.40 | 2.88 | 1/1/3/1/3 | 1.80 | 2 |
| 2120704320 | 104.0 | 320 | 45.2 | 0.431 | 0.56 | 1.93 | 2/3/2/2/3 | 2.40 | 3 |
| 2120704330 | 190.0 | 564 | 56.4 | 0.439 | 0.30 | 1.46 | 1/3/2/1/3 | 2.00 | 3 |
| 2120704240 | 137.7 | 334 | 40.0 | 0.422 | 0.56 | 1.86 | 2/2/2/2/3 | 2.20 | 3 |

Reading: one basin is in class 1 (2120708640: SL 1041 m, HI 0.56, Vf 0.24),
two in class 2, seven in class 3 and five in class 4. These are test values
on downloaded data, not a validation: El Hamdouni et al. (2008) used other
basin limits and another DEM, so only a study with your own basins can be
compared with them.

Observations that matter for interpretation:

* The trunk-stream profile of 2120709100 has a 3 km flat stretch at 475 m:
  a reservoir surface in the Copernicus DSM, filled by the routing. SL is 0
  there. Use a hydrologically conditioned DEM where reservoirs exist.
* HydroBASINS level-12 units are often inter-basins (a river enters from
  upstream), so Horton ratios computed on them describe partial networks.
* Slope–area k_sn means (~40–65) exceed χ–segment k_sn (~3–20): the pixel
  slope–area estimate is biased upward by DEM noise; χ-based values are the
  robust ones (Perron & Royden, 2013).

---

## 6b. 3D explorer — realistic rendering

**D-3D1 — Two rendering styles.** *Realistic* (default) and *Classic
hillshade* (the former look, kept for figures that must match earlier
exports), selectable on the Lights page.

**D-3D2 — Correct per-pixel normals.** The old shader derived normals from
the height texture with a fixed factor (30 × Z-scale) whatever the cell
size and relief, so the hillshade did not match the displayed geometry.
Normals now use the true texel spacing and the current vertical
exaggeration, in both styles.

**D-3D3 — Cast shadows and sky-view factor, baked on the GPU.** A
full-screen pass writes, for every texel of the height texture, the sun
visibility (ray marched towards the sun through the height field, soft
penumbra) and the sky-view factor (16 azimuths, horizon searched up to ~60
texels; Zakšek et al., 2011). It runs only when the sun, the exaggeration or
the softness change; drawing a frame costs one texture fetch.

**D-3D4 — Light and colour pipeline.** Linear-space lighting (sun + sky
light weighted by the sky-view factor + weak ground bounce), ACES filmic
tone mapping and sRGB output; with the default sun (1.5, 45°) and ambient
(0.3) open ground receives ~25 % of its light from the sky. Distance haze
towards the horizon colour of the sky (adjustable, 0 = off). Exposure
slider.

**D-3D5 — Natural land cover (4th colour mode).** Illustrative colouring
from elevation, TRUE slope (without exaggeration) and aspect: forest below
the tree line, alpine grass / soil above, rock on slopes steeper than the
rock slope (35° by default, ±6° transition), snow above the snow line on
slopes that can hold it, slightly lower on north faces. Lines default to
55 % and 85 % of the relief and can be set in metres; the four colours are
editable. It is a visual aid, not a land-cover map.

**D-3D5b — Brightness calibration.** The first version of the realistic
style was ~2.2× brighter than the classic hillshade on the Sierra Nevada
scene (mean luminance 0.55 vs 0.25 on the terrain). Exposure 100 % is now
calibrated to 0.41 with a colour map (shaded slopes stay readable, where the
classic style crushes them to black) and 0.27 in natural colours; the
Exposure slider (40–250 %) adjusts it.

**D-3D5c — Image export.** The requested resolution was ignored (exports
came out at screen size) and, on high-DPI screens, the picture was cropped;
it is now rendered at dpi / 96 times the view size (≤ 4×, ≤ 8192 px; e.g.
4000 × 2375 px at 300 dpi for a 1280 × 760 view). Each export also started
an extra animation loop, slowing QGIS a little more after every export; the
natural colour mode exports without the elevation colour bar.

**D-3D6 — Data sent to the viewer.** The mesh stays at ≤ 400 cells per
side (interactivity) but a separate height texture of ≤ 1024 cells per side
carries the relief detail for normals, shadows and occlusion. Both grids are
reduced by NaN-aware block means instead of keeping one pixel out of N
(aliasing, audit M11). Raster and vectors share one origin (centre of the
raster extent, metres); the audit's suspected vertical offset of draped
vectors in geographic CRS was not reproduced, but geographic vectors are
now centred like the raster.

**D-3D7 — Bugs fixed on the way.** On WebGL 1 (older GPUs, where QtWebEngine
falls back), one-channel float textures do not exist and the height texture
read as zero: the relief shading was flat. RGBA float is used there. Every
command was logged with its full JSON payload (several MB for a DEM); only
the action name is logged now.

Tested in Chromium (WebGL 2 and forced WebGL 1) on the Sierra Nevada DEM
(1000 × 867 texture, 334 × 289 mesh), and the panel in headless QGIS.

## 6c. Topographic Profiles tool

**D-P1 — Two modes.** "Along the lines" (one profile per line, from a
layer and/or drawn on the map: left click = vertex, right click = finish,
Esc = cancel) and "Serial cross-sections" (perpendicular to each line,
centred, every N m, L m long, numbered from the start of the line; the
local direction is taken over ±spacing/4 so sections follow the trend of
the baseline, not one digitising segment).

**D-P2 — Metric distances, DEM never resampled.** Lines are processed in a
metric work CRS (as in the morphometry tool); points are transformed to the
DEM CRS and elevations read by bilinear interpolation at the DEM cell size
(or a user step). Same profile with a UTM and a geographic DEM: relief
2398 m in both, length 21 061 m.

**D-P3 — Hover both ways.** Chart → map: red point and highlighted line
(2D and 3D views). Map → chart: the mouse within 8 px of a profile line
moves the chart cursor. Crossings with a line/polygon layer (faults,
contacts, rivers; polygon boundaries) are marked; shared boundaries are
reported once.

**D-P4 — Display.** Vertical exaggeration (true scale = 1, axes in km and
m), stacked cross-sections drawn relative to their own low point and
offset by 1.15 × the largest relief (no overlap; hover shows the real
elevation), statistics table (lengths, relief, slopes, ascent/descent),
3D view: profiles over a square terrain area 30 % wider than the profiles.
Exports: chart PNG/SVG/PDF (3D: PNG), CSV of every sample, layer of the
profile lines with their statistics.

**Swath fixes.** (1) The tool silently profiled the FIRST feature of the
line layer: a "Line feature" list now chooses it (default: the feature
selected on the map); a multi-part line, formerly chained into one path
with straight jumps, uses its longest part with a warning. (2) The map
marker interpolated metres along the first feature in DEM CRS units
(degrees for a geographic DEM) and ignored a profile reversed "high to
low": it is now placed between the sampled stations returned by the engine
(test with a geographic DEM and a reversed profile: 2 m from the expected
point). The band drawn on the map is the outline of the transversals
actually sampled.

**Swath 3D block (done).** The sampler keeps every transversal sample
(formerly reduced to statistics) and sends a decimated grid (≤ 300
stations × 120 samples, ~0.6 MB) with the lateral offsets (− = right,
+ = left of the line direction). The "3D block" tab of the Swath shows it as
a Plotly surface (distance × offset × elevation) with the min / mean / max
envelopes on the near wall, a vertical exaggeration field, and a long band
drawn at least 40 % as wide as long (the stretch is written on the chart).
Hovering the surface puts the exact sampled point on the map, offset
included (checked: ±1000 m land 1 km east/west of the line with a
geographic DEM and a reversed profile). The grid follows a "high to low"
reversal (rows reversed, left/right swapped). Export: PNG for the 3D block.

## 6d. Port of the GSV-Studio `dev` branch (Nov. 2026)

GSV-Studio's `dev` branch (91 commits, 29 Oct – 12 Nov 2026) was reviewed
for geomorphology. Everything that fits a QGIS plugin was ported; the parts
QGIS already covers (gridding/kriging, georeferencing, print layouts, LiDAR,
offline tiles, project/undo/preferences shell, Word report, batch API) were
deliberately left out.

| Area | Added | Where | Reference |
|---|---|---|---|
| Surface | Curvatures: profile, plan, mean, Gaussian, kmin, kmax (1/m, convex > 0) | Terrain Derivatives → "Curvature, Insolation & Landforms"; `core/terrain_metrics.py` | Evans (1979); Florinsky (2016) |
| Surface | Yearly relative insolation (1 = flat ground) | same | Kumar et al. (1997) |
| Surface | Swiss hillshade | same | Jenny (2001) |
| Surface | Multi-scale DEV | same | Lindsay et al. (2015) |
| Surface | Valley bottoms (simplified MRVBF) | same | Gallant & Dowling (2003) |
| Surface | 8 landform classes, styled with legend | same | Iwahashi & Pike (2007) |
| Surface | Geomorphons (10 classes), styled with legend | same | Jasiewicz & Stepinski (2013) |
| Drainage | Stream burning of a mapped network | HydroFlow → "Burn rivers"; `core/indices/routing.py` | Hutchinson (1989); Saunders (1999) |
| Drainage | HAND raster | HydroFlow output | Rennó et al. (2008) |
| Drainage | MFD and D∞ accumulation (m²) | HydroFlow outputs | Freeman (1991); Tarboton (1997) |
| Drainage | Reach k_sn = S·A^θ and area on the ordered network, graduated style | HydroFlow streams | Kirby & Whipple (2012) |
| Rivers | Best concavity θ (max χ–z R²) with "Apply" and an "at the search limit" flag | Fluvial Toolbox | Perron & Royden (2013) |
| Rivers | χ–z least-squares line per segment (Mχ, R², n), dotted on the χ-plot | Fluvial Toolbox | Perron & Royden (2013) |
| Geology | Three-point dip (≥ 3 points, RMS), predicted outcrop trace | new tool "Three-Point Dip & Outcrop"; `core/structural.py` | Ragan (2009) |
| 3D | Any layer draped on the relief with its QGIS symbology | 3D Explorer → "Draped map & probe" | — |
| 3D | Hover probe (CRS position, Z, slope) linked to a marker on the QGIS map | same | — |
| Synthesis | AHP weight sensitivity (±10 %, ±20 %, basins changing class) | AHP chart "sensitivity" + summary | Chen, Yu & Khan (2010) |
| Profiles | Main river of selected basins added as profile lines | Topographic Profiles → "Main river" | — |

### Differences from GSV-Studio (both behaviours documented)

* **Segment k_sn with A₀ ≠ 1.** RockMorph's χ-slope segment k_sn ignored the
  reference area; it is now Mχ·A₀^θ (identical for the default A₀ = 1 m²).
* **Best θ search range.** 0.10–0.90 like GSV-Studio's `CONCAVITY_RANGE`, but
  by 0.01 instead of 0.025. On the six Sierra Nevada test basins the optimum
  is at a bound for five of them (strong knickpoints): the panel then says
  "at the search limit, not constrained" instead of presenting the value
  as an estimate. GSV-Studio shows the bound value without warning.
* **HAND streams.** Cells above the HydroFlow initiation threshold, plus the
  burned rivers when a network is given. HAND is measured on the original
  (unburned, unfilled) elevations so burning does not inflate it.
* **MFD/D∞, HAND and reach areas** come from one NumPy Priority-Flood + ε
  conditioning of the (burned) DEM, so they are consistent with each other;
  the GRASS outputs of HydroFlow keep their own fill (Wang & Liu).
* **3D draped map.** GSV-Studio rasterised polygons with their fill colour;
  here QGIS renders the layer itself, so any renderer (categorised geology,
  rule-based, raster, orthophoto) and outlines are kept.
* **Three-point dip.** GSV-Studio measures in its 3D scene; RockMorph picks
  the points on the 2D map (or from a point layer with a Z field) and adds
  the outcrop trace as a line layer that can be draped in the 3D Explorer.

### Tests

* Unit tests (no QGIS): `tests/test_terrain_metrics.py` (analytic dome,
  bowl, cone, slopes), `tests/indices/test_routing.py` (water conservation
  of MFD/D∞, plane draining one row per row, HAND of a V valley, θ = 0.6
  recovered on a steady-state profile), `tests/test_structural.py` (known
  orientations, noisy points, degenerate points, outcrop of a horizontal
  bed) and the AHP sensitivity — 40 passed.
* Headless QGIS on the Copernicus DEM (UTM and WGS84): all new rasters
  written and styled (the 3600² WGS84 DEM takes 40 s for all seven
  parameters); HydroFlow with HydroRIVERS burned (HAND 0–520 m, reach k_sn
  0.4–74); three-point dip in both CRSs (outcrop traces through the
  points); main-river profiles of two basins; 3D drape checked in
  Chromium/WebGL (basin limits follow the ridges) and the probe Z within
  2 m of the DEM; all 18 tools load.

## 6e. Functions for the Bafia article (Dec. 2026)

Functions added for a methods article built on RockMorph (study area: Bafia,
Cameroon). Each item is listed here when it is finished and tested.

### Transverse hypsometric index THi and THi* (swath profiles)

The swath panel already drew the raw HI = (mean − min)/(max − min) of each
transversal, but labelled it "THI". THi is a different quantity: Pérez-Peña
et al. (2017, *Computers & Geosciences* 104, 135–150,
doi:10.1016/j.cageo.2016.08.008) weight HI by the relief of the station so
that low-relief transversals, whose HI is noise, move towards 0.5:

    w   = 0.2 · ln(relief / max relief of the swath) + 1
    THi = (HI − 0.5) · w + 0.5
    THi* : same weight applied to HI* = (HI − 0.2) / 0.6

* `core/indices/profiles.py::transverse_hypsometric_index` computes both
  from the per-station HI and relief (the formula was implemented from the
  paper, not taken from the authors' GPL code).
* `core/sampling.py` returns `thi` and `thi_star` with `hyps`; the engine
  reorients and smooths them like the other profiles.
* The panel has a "Hypsometric index" selector (THi by default, THi*, raw
  HI); the chart label and hover follow the choice, and the THi* axis is no
  longer forced to 0–1 because HI* leaves that range when HI < 0.2 or > 0.8.
* The CSV export wrote the header `hypsomtry` over a column filled under the
  key `hyps`, so the column stayed empty; it now writes `hyps`, `thi` and
  `thi_star` together.

**Departure from the paper.** The published weight becomes negative when the
relief is below max·e⁻⁵ (0.7 % of the highest relief), which would invert the
signal; it is clipped to 0 there (the station reads 0.5) and capped at 1.

**Tests.** `tests/indices/test_swath_hypsometry.py` (full-relief station:
THi = HI; relief = max/e gives w = 0.8; THi* rescale; flat and missing
stations; all-zero relief). Headless QGIS on a synthetic ridge whose relief
grows from 63 m to 487 m with a convex cross-section (HI = 0.742 everywhere):
THi goes from 0.643 (w = 0.59, relief ratio 0.13) to 0.741, THi* reaches
0.901 = (0.742 − 0.2)/0.6 at full relief; the chart and the CSV export were
checked in Qt WebEngine and on the panel.

### Every channel of the basin in the χ–z plot (Fluvial Toolbox)

The chi-plot showed only the main river of the user's vector layer. The
standard check of a concavity θ is to draw *every* channel of the basin:
with the right θ, all tributaries fall on the trunk's χ–z line (Perron &
Royden 2013, *ESPL* 38, 570–576, doi:10.1002/esp.3302; Mudd et al. 2014,
*JGR Earth Surface* 119, 138–152, doi:10.1002/2013JF002981).

* `core/indices/chi_network.py` (pure NumPy, tested without QGIS):
  `extract_channel_network` keeps the D8 cells whose drainage area reaches
  the channel-initiation threshold and that drain to the basin outlet, as a
  tree ordered from the outlet; `network_chi` integrates χ with the
  trapezoid rule (vectorised pointer jumping, no Python loop over cells);
  `network_best_concavity` scans θ = 0.10–0.90 by 0.01 and keeps the θ whose
  single χ–z line through all channel cells has the best R².
* GSV-Studio integrated χ cell by cell with the area of the upstream cell
  (rectangle rule); the trapezoid rule used here is exact for an area that
  varies linearly along a step, and gives the same value on a constant area.
* The Fluvial Toolbox has a "χ network: All channels" option with its own
  threshold (km², default 1). The network moves with the θ slider like the
  main river, the chi view has an "All channels (DEM network)" layer with its
  own style, and the best-θ line also reports the θ of all channels. The
  chart draws the network as one trace of cell → parent segments (WebGL above
  60 000 points).

**Flow routing of a basin (fix, affects every basin tool).** The basin
builder filled the DEM inside the polygon only, seeding Priority-Flood with
every border cell. A border cell lower than the true outlet (a hollow on the
divide, a noisy floodplain cell) then became a second outlet and took the
area draining to it: on Copernicus GLO-30 around Bafia, two of four basins
lost 15 % and 43 % of their area, and their "trunk stream" was a tributary.
`core/indices/flow.py::basin_flow` now fills the whole DEM window, as the
global routing that drew the basin did, routes D8 there and cuts the
receivers at the polygon border (a cell whose water leaves the polygon is an
outlet). The trunk stream, the Strahler network, the asymmetry and the
sections of the basin-indices tool use the same routing.

**Chart fixes found on the way.** `web/fluvial.html` read the dash style of
every line from `style.shape`, but the style rows give `dash`: every line was
drawn solid whatever the user chose. The equilibrium line of the chi view
read a style `equil_chi` that does not exist and stopped the drawing of the
chart; it now falls back to the longitudinal `equil` style.

**Tests.** `tests/indices/test_chi_network.py` (θ = 0 gives the distance to
the outlet; constant area; one trapezoid step; a random steady-state tree
returns θ = 0.55 with R² = 1; V valley: one outlet, parents first, χ and z
grow upstream; a valley draining elsewhere is left out; too high a
threshold). `tests/indices/test_flow.py` (a border pit lower than the outlet
is no longer an outlet; water leaving the polygon makes an outlet). Headless
QGIS on four Bafia basins (Copernicus GLO-30 reprojected to UTM 32N, 30 m,
118–246 km², threshold 1 km²): 2 700–5 200 channel cells per basin in 8 s;
χ of the network's trunk against the χ of the vector main river at the same
distance from the outlet: median difference 0.02–0.05 (χ ≈ 12–18 m at the
head), the largest at junctions where the area jumps; the panel, the θ
slider and the chart (network trace, dash styles, equilibrium line) checked
in Qt WebEngine.

### Slope–area relation and channel-initiation area (Fluvial Toolbox)

The 1 km² threshold of the χ network was an arbitrary choice. The classical
way to read it from the relief is the slope–area plot: hillslope slopes stay
constant or grow with the drainage area, channel slopes fall as
S = ks · A^−θ (Flint 1974, *WRR* 10, 969–973, doi:10.1029/WR010i005p00969),
and the area where the regime changes is a channel-initiation threshold
(Montgomery & Dietrich 1988, *Nature* 336, 232–234, doi:10.1038/336232a0;
Tarboton et al. 1991, *Hydrol. Process.* 5, 81–100,
doi:10.1002/hyp.3360050107).

* `core/indices/slope_area.py` (pure NumPy, tested without QGIS), ported
  from GSV-Studio `Core/Services/SlopeArea.py` and rewritten:
  `interval_slopes` gives every cell the slope of the downstream reach over
  which the filled DEM drops by 1 m (binary lifting, no Python loop over
  cells); `slope_area_analysis` groups cells in 40 logarithmic area classes
  (median, quartiles, classes under 10 cells dropped) and fits one, two or
  three straight pieces in log10 A – log10 S (exhaustive search), keeping the
  lowest BIC among the fits that have a channel piece.
* The channel piece is the last piece with a plausible concavity
  (0.1 ≤ θ ≤ 1.2, Whipple 2004, doi:10.1146/annurev.earth.32.101802.120356)
  spanning at least one decade of area; pieces after it are the trunk tail
  (a few classes of the trunk stream on an alluvial floor or in a gorge).
  The threshold is the break where the channel piece starts; when it starts
  at the smallest resolved area, the slope falls as one power law and no
  threshold is proposed. `fluvial_clear` adds an R² ≥ 0.5 on the channel
  piece; when it is False the plot says so and the break is not offered.
* The builder computes it with the χ network ("All channels" checked). The
  Fluvial Toolbox has a third view, "Slope–area" (log–log medians with
  interquartile bars, each piece of the fit, the proposed break and the
  current network threshold as vertical lines, θ, ks and R² in a note), and a
  "Use slope–area" button next to the threshold, enabled only for a break
  followed by a clear channel law. Two style rows were added (bins, fit).

**Departures from GSV-Studio.** GSV-Studio took the slope to the D8 receiver,
which is zero on most channel cells of a DEM stored to the metre (median
slope 3·10⁻⁷ on the filled Bafia DSM); it fitted two pieces only and always
returned a break, which fell at random in the noise. The vertical interval,
the 3-piece fit (hillslope, colluvial plateau, channel; Montgomery &
Foufoula-Georgiou 1993, *WRR* 29, 3925–3934, doi:10.1029/93WR02463), the
single-line candidate and the trunk-tail rule address this.

**Bafia (Copernicus GLO-30, 30 m).** Two of four basins give one power law
from 900 m² (θ 0.32–0.33, R² 0.94–0.96): no channel head is resolved. One
gives a break at 0.026 km² (θ 0.24, R² 0.82), at about 30 cells, where the
fall of the smallest areas is mostly the divergence of the 30 m grid; one
has no clear fluvial law. The breaks also moved with the drop interval
(1–10 m) and the number of classes during the tests. Copernicus is a surface
model: the forest canopy, and the gallery forest along the channels, blurs
the channel slopes. **The slope–area plot does not give a defensible
threshold for Bafia on this DEM**; a bare-earth model (FABDEM, Copernicus
with forests and buildings removed, free for research) should be tried, and
the article keeps the network threshold as a stated choice otherwise.

**Tests.** `tests/indices/test_slope_area.py` (two regimes: break 10⁵ m²
and θ 0.45 recovered; three regimes with a colluvial plateau: breaks 10⁴ and
10⁶ m², θ 0.5; one power law: no threshold, θ 0.35; a rising trunk tail is
not the channel law; a flat noisy basin is flagged; sparse classes dropped;
too few cells; one-cell and interval slopes on a stepped channel). Headless
QGIS on the four Bafia basins: payload, button rules, view switch, threshold
line and the empty state checked in Qt WebEngine.

### Projected section of channels and points (Swath Profile)

**What.** The swath tool can now project a line layer (the drainage network) and a point layer (knickpoints, samples, faults, villages…) onto the profile line. Each projected vertex is drawn at its along-profile distance and its DEM elevation, inside the swath band, with its signed distance to the line in the hover. Points carry a label taken from a chosen field (or the feature id).

**Method.**
- Lines are densified at the DEM pixel size, then every vertex (and every point) is projected onto the nearest segment of the profile line; the along distance is interpolated on the station distances of the profile, so a projected feature sits exactly on the same x axis as the swath curves, after any reorientation (high-to-low).
- A second pass on the interior vertices of the line keeps points that lie on the outer side of a bend, where no segment covers them by orthogonal projection.
- The offset is signed (left of the line positive); only features with |offset| ≤ half the band width are kept.
- Geographic CRS are handled in a local equirectangular frame (metres), projected CRS by a plain shift.
- At most 60 000 channel vertices are drawn (thinned evenly, with a warning); the chart switches to WebGL markers above 5 000 points.

**Departures from GSV Studio (`Transects.projectOnto`).** Along distances come from the profile stations, not from a fresh chainage; bend vertices are handled; the offset is signed; the network comes from a layer chosen by the user instead of a flow-accumulation threshold, so the network shown is the one used everywhere else in the project.

**Bafia check (Copernicus 30 m, W–E line across the four basins, 1.5 km band).** 378 channel vertices kept, all of them between the band minimum and maximum (within 5 m); 2 of the 12 Fluvial knickpoints fall inside the band and land on the channel trace.

**Tests.** `tests/indices/test_section_projection.py` (7 tests): straight line, station distances offset, outer side of a bend, hairpin nearest segment, empty inputs, local metric (geographic and projected), densification.

### QGIS Processing provider

**What.** A provider *RockMorph* (id `rockmorph`) registers four algorithms in the Processing toolbox, so the computations of the article run in batch, in the graphical modeler and from scripts, with parameters that can be saved and replayed:

- `morphometricindices`: any preset of the catalogue (default *Iat – El Hamdouni et al. 2008*) plus extra index keys, with the published default classification of each index. Unknown keys stop the run with their names.
- `iat`: the Iat from the index fields of any layer. A field named after a catalogue index is scored with its published classes (`default_component_scheme`, now shared with the Iat panel); any other field is read as a class score. Outputs `<field>_iat`, `Iat`, `Iat_class`, `Iat_n`, `Iat_label`. Basin outlines are not checked for validity, since only attributes are read.
- `riverprofiles`: the Fluvial Toolbox for every basin, with the channel network on, written as a line layer (θ best, ksn, SL, SLk, χ max, knickpoint count, slope–area θ, ks, R², proposed initiation area and `sa_clear`) and a point layer of knickpoints placed along the river (distance from the source, CRS units handled as in the panel).
- `swathprofile`: one point per station (DEM CRS) with min, max, mean, quartiles, relief, HI, THi and THi*, and two optional tables for the projected streams and points.

**Departures from the panels.** No chart; the Iat uses the published scores without editing (edit them in the panel when needed); the Fluvial algorithm always computes the channel network so that the slope–area law is in the table.

**Bafia check.** The four algorithms run on Bafia (Copernicus 30 m, 4 basins). Iat values match a hand classification of the indices (e.g. Basin_4: SL 45 → 3, AF 57.3 → 2, HI 0.41 → 2, VF 15.4 → 3, Bs 2.14 → 3, Iat 2.6, class 4). The river table repeats the slope–area results of the panel (Basin_4: θ 0.24, R² 0.82, 0.026 km²).

**Tests.** `tests/qgis/test_processing_provider.py` (needs QGIS): registration, key validation, Iat on three basins whose scores are known (including Iat = 2.0, which falls in class 3, 2 ≤ Iat < 2.5). `tests/indices/test_formulas.py::test_iat_default_component_schemes` checks the default scheme of each component without QGIS.

### Run recipe, Methods paragraph and BibTeX

**What.** Every successful computation is logged (`core/run_log.py`): tool, time, origin (panel or Processing), input layers (name, source without password, CRS, pixel size and units, raster size or feature count) and every setting; output paths, callables and progress plumbing are left out. The capture is made on the main thread when the run starts (`core/run_capture.py`, called by `ComputeWorker`, by the morphometry panel, by the synthesis panels that set `RUN_TOOL` — the Iat for now — and by the Processing algorithms), and the entry is added only when the run succeeds.

`core/methods.py` writes from the log (pure Python, tested without QGIS):

- an English Methods paragraph: one sentence on the data (DEM with pixel size and CRS, other rasters by role), then one or two sentences per distinct run (identical runs are described once) stating the parameter values and citing the method's publications, then the software sentence. Dedicated writers for the Fluvial Toolbox, Swath Profile, Hypsometry, NCP, Smf, HydroFlow, Morphometric indices and Iat; other tools get a generic sentence with their settings;
- the reference list in citation order (Elsevier style) and the BibTeX file. Fully described references are written only for publications already cited in the code; catalogue indices bring their author string and DOI and are matched to a full reference by DOI, URL, or first author and year (Bull & McFadden 1977, whose catalogue DOI is a reprint); otherwise they are flagged *complete this reference* and written as `@misc` with a note. BibTeX keys follow GSV-Studio (`Core/Report/Bibliography.py`): first author's surname and year in lower-case ASCII, `b`, `c`… for duplicates, braces escaped.

The window *Methods, recipe and references…* (plugin menu and tool switcher) follows the log live, copies the text, saves the BibTeX and the JSON recipe (`rockmorph-recipe`, version 1, with RockMorph and QGIS versions), reopens a saved recipe to rewrite its paragraph, and clears the log. The Processing algorithm `rockmorph:exportmethods` writes the same three files, optionally for the last *n* runs only (the runs of a model) and clearing the log afterwards.

**Departures from GSV-Studio.** GSV describes the chain of studios of a project (`Core/Services/Chain.py`); RockMorph has no project file, so the log is per QGIS session and the recipe file is the record. GSV writes every reference as `@misc`; here references with known journal, volume and pages are `@article` / `@incollection`.

**Bafia check.** Morphometric indices, Iat and river profiles through Processing, then a swath through a panel worker: four runs logged, paragraph, references, BibTeX and recipe written; the recipe holds the DEM record (`bafia_utm`, 30 m, EPSG:32632, 1660 × 1480) and the swath settings (1500 m, 300 stations, 50 samples).

**Tests.** `tests/test_methods.py` (13 tests, now 15 with the two Monte Carlo sentences; no QGIS): JSON-safe values, recipe round trip, paragraph content, one sentence per distinct run, citation order, catalogue matching (DOIs with brackets and semicolons), grouping of shared schemes, BibTeX keys, fields and duplicates. `tests/qgis/test_processing_provider.py`: the Iat run is logged with origin *processing* and `exportmethods` writes the three files and clears the log.

### Monte Carlo uncertainty of river profiles

**What.** `core/indices/uncertainty.py` (pure NumPy, ported from GSV-Studio `engine/gsv-profiles/src/uncertainty.rs`). Each draw adds to the raw trunk profile a Gaussian vertical error of σ, correlated along the channel by a first-order autoregressive process (correlation exp(−Δd / L) between points Δd apart, variance σ² everywhere; Hunter & Goodchild 1997, doi:10.1111/j.1538-4632.1997.tb00944.x), applies the same smoothing as the base analysis, and repeats:

- the k_sn of every segment of the base analysis, on the same index bounds (least-squares slope of z on χ × A0^θ, i.e. the chi_slope method whatever the k_sn method chosen);
- the knickpoint search (`segment_breakpoints`, same maximum and minimum segment length);
- the best concavity over θ = 0.10 … 0.90 by 0.01. Since the R² of an OLS line is the squared correlation of χ and z, and χ does not depend on elevation, all draws and all θ come from two matrix products (`concavity_r2`, checked against `best_concavity`).

The 2.5, 50 and 97.5 percentiles give the 95 % intervals. Each base knickpoint gets its *support* (share of draws with a break within half the minimum segment length, 4 points) and the 95 % interval of the position of the nearest break of each draw. One NumPy generator, seeded, draws every error.

**Where.** Fluvial engine (`uncertainty_draws`, `elevation_error_m`, `correlation_length_m`, `uncertainty_seed`; off by default), Fluvial panel (*Uncertainty* row: draws, σ, L), chi-plot (vertical 95 % bar at the middle of each k_sn segment, interval in the label, support and position interval in the knickpoint tooltip, interval of the best θ in the status bar), CSV and GeoPackage exports, `rockmorph:riverprofiles` (four `MC_*` parameters, `theta_lo95` / `theta_hi95`, knickpoint `support`, `pos_lo95`, `pos_hi95`, and a new *ksn segments* line output with `ksn_lo95` / `ksn_hi95`), and one sentence of the Methods paragraph citing Hunter & Goodchild (1997). Moving the θ slider drops the segment intervals and knickpoint supports, which belong to the θ of the computation; the best-θ interval does not depend on θref and stays.

**Departures from GSV-Studio.** GSV also gives a pointwise k_sn band along the channel from its conditioned profile; RockMorph's continuous k_sn is S·A^θ from pixel slopes, whose band would only show pixel noise, so it is left out. GSV draws in parallel with one generator per draw; here one vectorised generator, so the draws are reproducible for a given seed and draw count. The knickpoint position interval is new.

**Bafia check** (Copernicus 30 m, 500 draws, σ = 2 m, L = 90 m, seed 1; 11 s for 4 basins through Processing). Segment k_sn intervals are narrow (e.g. Basin_1: 5.09 [4.82–5.41], 19.89 [19.31–20.42]); best θ 0.19 [0.18–0.19], 0.20 [0.17–0.23], 0.45 [0.44–0.45], 0.30 [0.29–0.31]. Knickpoints differ widely: Basin_3 at 17.3 km is found in 100 % of draws (position 17.24–17.43 km) and at 9.1 km in 88 %, whereas the three knickpoints of Basin_4 are found in 23–36 % of draws only, with positions spread over several kilometres: they should not be interpreted.

**Tests.** `tests/indices/test_uncertainty.py` (11 tests): error spread and lag-1 correlation exp(−Δd / L) of the AR(1) process; quantiles ignoring NaN; vectorised best θ equal to `best_concavity`; without error every draw equals the analytic two-segment profile; with error the interval contains the true k_sn and widens more than twice from σ = 1 to 4 m; same seed, same result; the smoother is applied; a strong break is found with support > 0.9 and a position interval around it. `tests/test_methods.py`: the Monte Carlo sentence and the Hunter & Goodchild reference.

### Monte Carlo uncertainty of the Iat

**What.** `core/indices/iat_uncertainty.py` (pure NumPy, new: neither El Hamdouni et al. 2008 nor GSV-Studio quantify the robustness of an Iat class). Each draw adds to every measured component value v a Gaussian error of standard deviation e·|v| (e relative, 10 % by default, overridable per component), scores the perturbed values with the component classification (vectorised `classify_array`, checked against `Classification.classify`), and recomputes the Iat as the mean of the available scores with the same minimum number of components. The asymmetry factor is perturbed before its |AF − 50| transform, i.e. on the quantity actually measured. Components given as class scores are kept fixed. Per basin: 2.5 / 50 / 97.5 percentiles of the Iat, probability of each final class, probability of the class computed from the measured values (*class stability*), and per component the share of draws whose class score differs from the measured one.

**Why a relative error.** The components have different units and their errors grow with the measured quantity (relief, basin length, valley width). A relative error is one transparent number a reader can check; a DEM-driven recomputation of every index would be heavier and would still need a model of the planimetric errors of basin outlines. The draws are independent between components and basins, whereas indices computed from the same DEM share part of their error; this is stated in the Methods sentence by "independent" and left as a known limit.

**Where.** Iat panel (*Uncertainty*: draws, relative error; new fields and a *class probability by basin* chart with the median Iat and its interval on a second axis), `rockmorph:iat` (`MC_DRAWS`, `RELATIVE_ERROR` in %, `MC_SEED`; fields `Iat_lo95`, `Iat_hi95`, `Iat_p1`…`Iat_p4`, `Iat_stab`, `<field>_flip`), run log and one sentence of the Methods paragraph.

**Bafia check** (Copernicus 30 m, the 4 basins of the morphometry smoke test, 2000 draws, seed 1). With the published El Hamdouni thresholds the four basins are class 4 (Iat 2.6, 2.8, 3.0, 2.6). The class is robust: with a 10 % error the stability is 1.00, 1.00, 1.00 and 0.93; with 20 % it is 0.95, 1.00, 0.99 and 0.80. Basin 4 is the least firm because AF = 57.3 and HI = 0.41 sit next to class bounds (AF changes class in 57 % of draws, HI in 42 % at 10 %). The class 4 therefore does not come from rounding at a threshold: SL (34–112 m) is far below the 300 m bound of class 2, HI below 0.4 for three basins and Bs below 3. Whether thresholds calibrated in the Betic Cordillera (SE Spain) suit a basement area such as Bafia is a question for the paper, not for the code; `rank_classes` already offers relative (quantile) classes.

**Tests.** `tests/indices/test_iat_uncertainty.py` (14 tests): vectorised classification equal to the scalar one for the five Iat components, bounds and NaN included, last finite bound inclusive; zero error gives the deterministic Iat, stability 1 and no flip; basins far from bounds keep their class; one component HI = 0.45 with 10 % error gives class probabilities 1 − Φ(0.05/0.045), Φ(−0.05/0.045) and the rest (40 000 draws, ±0.01); AF = 57 (on the |AF − 50| = 7 bound) flips in half the draws while AF = 50 never does; interval contains the measured Iat and widens with the error; fixed score components and minimum components respected; same seed, same result; bad settings raise. `tests/test_methods.py`: the Iat Monte Carlo sentence.

## 7. Points to decide

1. D-S1/D-S2: SL reach 200 m and 300/500 classes by default (vs GSV 100/300).
2. D-S9: Di = Fs × Dd (GSV-Studio) or Fs / Dd (Faniran).
3. D-S5: the two Vf safeguards (re-centring, one-cell minimum floor).
4. D-S13: Iat with missing components (mean of available vs complete set).
5. D-S12: keep or remove the experimental erosion indices.

---

## Appendix — index catalogue as implemented

Generated from `core/indices/catalog.py` (⚗ = experimental).

### Basin geometry

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| BasinArea | Basin area A | km² | — | — | Computed on the polygon reprojected to the metric work CRS. GSV-Studio labelled this value km² but returned m². |
| BasinPerimeter | Basin perimeter P | km | — | — | P grows with the resolution of a raster-derived outline (stair-steps); compare basins digitised the same way. |
| BasinLength | Basin length Lb | km | — | — | Lb is the long side of the minimum-area oriented bounding rectangle (as in GSV-Studio); Bw is its short side. |
| Rf | Form factor Rf | — | — | Shape classes | — |
| Re | Elongation ratio Re | — | — | Schumm (1956) | — |
| Rc | Circularity ratio Rc | — | — | Miller (1953) | — |
| Lemniscate | Lemniscate ratio k | — | — | Chorley et al. (1957) | — |
| Compactness | Compactness coefficient Kc (Gravelius) | — | — | Gravelius (1914) | — |
| Rfn | Fineness ratio Rfn | — | length=Basin length (GSV-Studio) | Melton (1957) | — |
| Bs | Basin shape index Bs | — | — | El Hamdouni et al. (2008) – Iat | Bl and Bw are the sides of the minimum oriented bounding rectangle. GSV-Studio cited Cannon (1977) for the definition; the usual citation is Ramírez-Herrera (1998). |

### Relief & hypsometry

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| AltitudeMin | Minimum elevation Hmin | m | — | — | — |
| AltitudeMax | Maximum elevation Hmax | m | — | — | — |
| AltitudeMean | Mean elevation Hmean | m | — | — | — |
| AltitudeMedianHm | Median elevation Hm | m | — | — | Exact median; GSV-Studio interpolated it from a 100-bin histogram. |
| TR | Basin relief TR | m | — | — | — |
| TD | Absolute dissection TD | m | — | — | — |
| TRD | Summit relief TRD | m | formula=Hmax − Hmean (definition) | — | — |
| Rra | Relief ratio Rh | — | — | Schumm (1956); Strahler (1958) | — |
| Rr | Relative relief Rr | % | — | Mvondo Ondoa et al. (2016) | GSV-Studio attributed Rr to Pike & Wilson (1971); the TR·100/P form is Melton's (1957). |
| MRN | Melton ruggedness number | — | — | — | — |
| HI | Hypsometric integral HI | — | formula=Elevation-relief ratio (Pike & Wilson 1971) | El Hamdouni et al. (2008) – Iat | — |
| U ⚗ | Relative uplift index U | — | — | Nsangou et al. (2020) | GSV-Studio also offered a 'U El Hamdouni 2008' classification, but El Hamdouni et al. (2008) do not use U; it was dropped. |
| AltitudeSkewness | Elevation skewness | — | — | Statistical convention | Moments of the elevations, not the hypsometric-curve moments of Harlin (1978). |
| AltitudeKurtosis | Elevation kurtosis | — | — | Statistical convention | — |
| SlopeMeanDegree | Mean slope (degrees) | ° | averaging=Mean of slope angles | General slope classes | — |
| SlopeMeanPercent | Mean gradient (%) | % | — | General slope classes | — |

### Drainage network

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| StreamOrderMax | Highest stream order | — | — | — | — |
| TotalStreamLength | Total stream length ΣL | km | — | — | GSV-Studio labelled this value km but returned m. |
| NumStreams | Number of streams ΣNu | — | — | — | Streams are counted as Strahler defines them (a run of constant order), not as vector segments. Used by Fs, Dt and Rb. |
| TotalNumSegments | Number of links | — | — | — | Kept for comparison with GSV-Studio, which used segments where Horton's laws need streams. |
| RB | Bifurcation ratio Rb | — | method=Mean of successive ratios | Strahler (1964) | — |
| RL | Length ratio Rl | — | method=Mean of successive ratios | Horton (1945) | — |
| RA | Area ratio Ra | — | method=Mean of successive ratios | Schumm (1956) | Needs drainage areas: available with the DEM-derived network, or with a vector network when the DEM routing is also computed. |
| Dd | Drainage density Dd | km/km² | — | General classes | Dd depends on the channel-initiation threshold (DEM network) or on the mapping scale (vector network); keep it constant across a study. |
| Fs | Stream frequency Fs | km⁻² | — | General classes | — |
| Dt | Drainage texture Dt | km⁻¹ | — | Smith (1950), per km | — |
| Di | Drainage intensity Di | — | formula=Fs × Dd (GSV-Studio) | Faniran (1968) | — |
| Lg | Length of overland flow Lg | km | — | Horton (1945) | — |
| C | Constant of channel maintenance C | km²/km | — | Schumm (1956) | — |
| Lar | Hack's law ratio | — | formula=Main stream / Hack's law (miles) | Ratio reading | — |
| LengthArea ⚗ | Length-area texture La | km⁻¹ | — | — | Kept from GSV-Studio for continuity; its physical meaning is weak. |
| Hd | Ruggedness number Hd | — | — | Strahler (1958) | — |

### Main channel

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| HSI | Channel sinuosity | — | — | Schumm (1963) | GSV-Studio named this ratio Mueller's hydraulic sinuosity index; Mueller's HSI needs a separate valley length, so the plain sinuosity is reported. |
| TSI ⚗ | Valley / basin length ratio | — | — | — | Mueller's topographic sinuosity index is (VI − 1)/(CI − 1); this ratio is the GSV-Studio quantity and is kept for continuity. |
| MASC | Mean axial slope of the channel | m/m | — | — | — |
| HG | Hydraulic gradient | % | — | — | — |
| Ksn | Normalised steepness ksn | m^(2θ) | theta_ref=0.45, reach_length_m=250.0, statistic=Mean | Relative reading (θref = 0.45) | — |
| Chi | Chi (χ) of the trunk stream | m | theta_ref=0.45, reference_area_m2=1.0, statistic=Chi at source | — | — |

### Active tectonics

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| SL | Stream length-gradient index SL | m | reach_length_m=200.0, statistic=Mean | El Hamdouni et al. (2008) – Iat | — |
| SLK | Normalised SL (SL/K) | — | reach_length_m=200.0, statistic=Mean | Seeber & Gornitz (1983) | — |
| AF | Asymmetry factor AF | % | side=Right bank (looking downstream) | El Hamdouni et al. (2008) – Iat | The basin is split by the trunk stream extended straight beyond its ends. |
| TTSF | Transverse topographic symmetry T | — | sections=10, dd_method=Channel side (Cox 1994) | Cox (1994) | The midline is the principal axis of the basin area (PCA of its cells). |
| TTSF_Azimuth | Direction of channel shift (T vector) | ° | sections=10, dd_method=Channel side (Cox 1994) | — | — |
| VF | Valley floor width-to-height ratio Vf | — | profiles=10, start_fraction=0.05, end_fraction=0.95, profile_width_m=500.0, sampling_m=0.0, smoothing_sigma=1.5, floor_method=Flat-floor slope threshold, max_flat_slope_deg=2.0, basal_slope_threshold_deg=3.0, consistency_points=2, min_height_diff_m=0.5, min_half_width_m=1.0, divide_method=Adaptive shoulder detection, percentile=90.0, shoulder_min_rise_m=5.0, shoulder_slope_factor=0.3, shoulder_min_slope_deg=1.0, statistic=Median | El Hamdouni et al. (2008) – Iat | GSV-Studio read its Vf parameters under the key 'Vf' while the registry key is 'VF', so user settings were ignored; they are honoured here. |

### Hydrological terrain

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| TWI | Topographic wetness index TWI | — | statistic=Mean | — | a = upslope area per unit contour width; tan β floored at 0.001. |
| SPI | Stream power index SPI | m | statistic=Mean | — | — |
| STI | Sediment transport index STI | — | statistic=Mean | — | — |

### Erosion (experimental)

| Key | Index | Unit | Defaults | Default classification | Implementation notes |
|---|---|---|---|---|---|
| De ⚗ | Denudation rate D | — | — | — | Unit of S and of D to be confirmed in the source (doc/07). |
| Ebulk ⚗ | Bulk erosion Ebulk | — | — | — | Not the volume of Brocklehurst & Whipple (2002); kept for comparison only. |
| E ⚗ | Erosion rate E | — | — | — | The relation uses local relief; TR is used as in GSV-Studio. |
