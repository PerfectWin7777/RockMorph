<p align="center">
  <img src="icon.png" width="96" alt="RockMorph icon">
</p>

<h1 align="center">RockMorph</h1>

<p align="center">
  <b>A complete geomorphology workstation inside QGIS — from the DEM to the publication figure.</b><br>
  Terrain analysis · hydrology · river profiles · active tectonics · structural geology · 3D
</p>

<p align="center">
  <a href="https://github.com/PerfectWin7777/RockMorph/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/PerfectWin7777/RockMorph/actions/workflows/tests.yml/badge.svg"></a>
  <a href="https://github.com/PerfectWin7777/RockMorph/releases"><img alt="Release" src="https://img.shields.io/github/v/release/PerfectWin7777/RockMorph?include_prereleases&sort=semver&color=2a78d6"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/PerfectWin7777/RockMorph?color=blue"></a>
  <img alt="QGIS" src="https://img.shields.io/badge/QGIS-%E2%89%A5%203.36-589632?logo=qgis&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%2B-3776ab?logo=python&logoColor=white">
  <img alt="Status" src="https://img.shields.io/badge/status-experimental-orange">
  <br>
  <a href="https://github.com/PerfectWin7777/RockMorph/commits"><img alt="Last commit" src="https://img.shields.io/github/last-commit/PerfectWin7777/RockMorph"></a>
  <a href="https://github.com/PerfectWin7777/RockMorph/commits"><img alt="Commit activity" src="https://img.shields.io/github/commit-activity/m/PerfectWin7777/RockMorph"></a>
  <a href="https://github.com/PerfectWin7777/RockMorph/issues"><img alt="Issues" src="https://img.shields.io/github/issues/PerfectWin7777/RockMorph"></a>
  <a href="https://github.com/PerfectWin7777/RockMorph/pulls"><img alt="Pull requests" src="https://img.shields.io/github/issues-pr/PerfectWin7777/RockMorph"></a>
  <a href="https://github.com/PerfectWin7777/RockMorph/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/PerfectWin7777/RockMorph?style=social"></a>
  <img alt="Code size" src="https://img.shields.io/github/languages/code-size/PerfectWin7777/RockMorph">
  <img alt="Top language" src="https://img.shields.io/github/languages/top/PerfectWin7777/RockMorph">
</p>

<p align="center">
  <img src="docs/images/explorer3d_drape.png" width="100%" alt="RockMorph 3D Explorer in QGIS: Sierra Nevada with drainage basins draped on the relief">
  <br><sub>3D Explorer inside QGIS — Sierra Nevada (Spain), Copernicus DEM 30 m, HydroBASINS level-12 basins draped with their QGIS style.</sub>
</p>

---

RockMorph gathers in one dock everything a geomorphologist does with a DEM: derive the land surface,
extract and order the drainage network, analyse river profiles in χ space, compute and classify the
published morphometric indices of every basin, combine them into an index of relative active
tectonics, cut profiles and swaths, measure structural planes, and look at it all in 3D.
Every result is a **QGIS layer** or an **interactive chart** (Plotly), exportable to PNG, SVG,
CSV or GeoPackage. Every method cites its source.

All figures below are **real screenshots of QGIS 3.44** running RockMorph on open data:
the Copernicus GLO-30 DEM of the Sierra Nevada (Spain), HydroBASINS and HydroRIVERS.

## Contents

- [Tools](#tools)
- [Gallery](#gallery)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Methods and references](#methods-and-references)
- [Quality and tests](#quality-and-tests)
- [Project layout](#project-layout)
- [Contributing](#contributing)
- [License](#license)
- [Author](#author)

## Tools

| Family | Tool | What it gives you |
|---|---|---|
| **Topography** | **Terrain Derivatives** | Slope, aspect, hillshade (standard, multidirectional, Igor), TPI, TRI, positive/negative openness, sky-view factor, sky illumination, local dominance; **curvatures** (profile, plan, mean, Gaussian, kmin, kmax), **yearly relative insolation**, **Swiss hillshade**, **multi-scale DEV**, **valley bottoms (MRVBF)**, **Iwahashi & Pike landforms**, **geomorphons** |
| | **Topographic Profiles** | Profiles along lines or drawn on the map, **serial cross-sections** (stacked), crossings with faults or contacts, main river of a basin, 2D ↔ map hover link, 3D view |
| | **Swath Profile** | Min / max / mean / quartiles envelope and local relief along an axis, **transverse hypsometric index THi and THi\***, **projected section** of channels and points, 3D swath block linked to the map |
| | **Hypsometric Curve** | Hypsometric curve and integral per basin |
| | **Watershed Subdivision** | Basins from outlets, sub-basins by stream order, polygon tracing |
| **Fluvial** | **HydroFlow Routing** | Sink filling, **stream burning** of a mapped network, ordered network (Strahler, Horton, Shreve), **HAND**, **MFD** and **D∞** accumulation, **k<sub>sn</sub> of every reach** |
| | **Fluvial Toolbox** | Longitudinal profile, SL and SL/K, **χ-plot**, knickpoints (BIC segmentation), k<sub>sn</sub> continuous and per segment, **χ–z line per segment**, **best concavity θ**, **every channel of the basin in χ–z**, **slope–area law and channel-initiation area**, **Monte Carlo 95 % intervals** (k<sub>sn</sub>, θ, knickpoints), Hack equilibrium profile |
| | **Normalized Channel Profile** | Normalised profiles, concavity and comparison between rivers |
| | **Mountain-Front Sinuosity** | S<sub>mf</sub> with automatic front detection and Iat classes |
| **Morphometry** | **Morphometric Indices** | **60 published indices** (shape, relief, hypsometry, Horton–Strahler, SL, k<sub>sn</sub>, χ, AF, T, V<sub>f</sub>, TWI…) with their classifications, units and references; results window with table, maps and charts |
| **Synthesis** | **Relative Active Tectonics (Iat)** | El Hamdouni et al. (2008) from classified indices, class map and component chart, **95 % interval and probability of each class** per basin |
| | **AHP Weighting** | Saaty pairwise matrix, consistency ratio, **weight sensitivity** (±10 %, ±20 %) |
| | **Composite Index** | Mean, weighted mean, min, max or first principal component of rescaled indices |
| | **Statistics & Machine Learning** | PCA, k-means, hierarchical clustering, DBSCAN, t-SNE / UMAP, Isolation Forest, LOF |
| **Structural** | **Three-Point Dip & Outcrop** | Dip / dip direction of a bed or fault from ≥ 3 points, RMS fit, **predicted outcrop trace** |
| | **Rose Diagram** | Strike and dip-direction rose diagrams, axial statistics |
| | **Geological Digitizer** | Topological tools to digitise geological maps |
| **Reproducibility** | **Methods, recipe and references** | Methods paragraph, references, BibTeX and JSON recipe written from the runs of the session; Processing algorithms for scripts and models |
| **3D** | **3D Explorer** | Realistic terrain (cast shadows, sky light, haze), natural land cover, **any layer draped with its QGIS style**, draped vectors, **hover probe linked to the map**, PNG / STL / HTML export |

## Gallery

### Land-surface parameters — geomorphons over a Swiss hillshade
<img src="docs/images/terrain_geomorphons.png" width="100%" alt="Geomorphons over Swiss hillshade in QGIS">

Ten landform elements (Jasiewicz & Stepinski, 2013) computed on the 2 245 × 1 842 DEM and styled
with their legend, over a Swiss-style relief shading (Jenny, 2001). Curvatures, insolation, DEV,
valley bottoms and Iwahashi–Pike classes come from the same group.

### χ-plot with knickpoints and χ–z segment lines
<img src="docs/images/fluvial_chi.png" width="100%" alt="Fluvial Toolbox chi-plot in QGIS">

Main river of each HydroBASINS basin, χ–elevation profile with BIC knickpoints (red dots, also on
the map), k<sub>sn</sub> per segment and the least-squares χ–z line of each segment (dotted). The
best concavity is searched automatically and flagged when it is not constrained.

### HAND and reach steepness of the whole network
<img src="docs/images/hydroflow_hand_ksn.png" width="100%" alt="HydroFlow HAND and ksn network in QGIS">

HydroRIVERS burned into the DEM, ordered network (Strahler 5, 708 reaches) coloured by reach
k<sub>sn</sub>, over the Height Above the Nearest Drainage (blue = low ground close to the channels).

### Serial cross-sections
<img src="docs/images/profiles_sections.png" width="100%" alt="Topographic Profiles serial sections in QGIS">

Eleven sections every 3 km across the range, stacked; hovering a section moves a marker on the map
and the other way round.

### Swath profile
<img src="docs/images/swath_profile.png" width="100%" alt="Swath profile in QGIS">

55 km swath, 5 km wide: maximum, mean and minimum elevation and local relief.

### Relative active tectonics (Iat)
<img src="docs/images/iat_map.png" width="100%" alt="Iat class map in QGIS">
<img src="docs/images/iat_window.png" width="100%" alt="Iat results window">

Iat of El Hamdouni et al. (2008) from SL, AF, HI, V<sub>f</sub> and B<sub>s</sub>: class map and the
contribution of each index per basin. With *Uncertainty* on, each basin also gets the 95 % interval
of its Iat and the probability of each class (see below).

### Three-point dip and predicted outcrop
<img src="docs/images/dip_outcrop.png" width="100%" alt="Three-point dip tool in QGIS">

Three points picked on the map give the plane (dip / dip direction); its intersection with the
topography is traced as the predicted outcrop (red dashed lines).

## Installation

**Requirements**

- QGIS ≥ 3.36 with Qt WebEngine (included in the official Windows and macOS installers;
  on Linux install `python3-pyqt5.qtwebengine` or your distribution's equivalent).
- NumPy and SciPy (shipped with QGIS).
- Optional: the GRASS provider (stream extraction in HydroFlow, automatic flow accumulation),
  `scikit-learn` and `umap-learn` for the extra machine-learning methods.

**From a release** — download `RockMorph.zip` from the
[releases page](https://github.com/PerfectWin7777/RockMorph/releases), then
*Plugins › Manage and Install Plugins › Install from ZIP*.

**From GitHub**

```bash
git clone https://github.com/PerfectWin7777/RockMorph.git
```

Then make the folder visible to QGIS — either copy it, or link it so that `git pull` updates the plugin:

| System | Plugin folder |
|---|---|
| Windows | `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\RockMorph` |
| macOS | `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/RockMorph` |
| Linux | `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/RockMorph` |

```bat
:: Windows (cmd), link instead of copy
mklink /J "%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\RockMorph" "C:\path\to\RockMorph"
```

Restart QGIS, enable **RockMorph** in *Plugins › Manage and Install Plugins › Installed*, and click
**Open RockMorph** in the toolbar.

## Quick start

1. Load a projected DEM (UTM is ideal; geographic DEMs are handled with metric conversions).
2. *Topography › Terrain Derivatives*: tick the parameters you need and compute.
3. *Fluvial › HydroFlow Routing*: extract the ordered network (optionally burn a mapped river
   network) and HAND.
4. *Fluvial › Fluvial Toolbox*: choose basins and the network, inspect the χ-plot of each basin.
5. *Morphometry › Morphometric Indices*: pick a preset (e.g. *Iat – El Hamdouni et al. 2008*),
   compute, then open *Synthesis › Iat* on the result layer.
6. *3D › 3D Explorer*: render the DEM, drape a geological map, hover to probe.

Each tool has a **?** button that opens its help page.

### Batch processing and the graphical modeler

The main computations are also algorithms of the **Processing toolbox** (provider *RockMorph*),
so they run in batch, inside a graphical model or from the Python console:

| Algorithm id | What it writes |
|---|---|
| `rockmorph:morphometricindices` | basins with the chosen indices, their class and score |
| `rockmorph:iat` | Iat of El Hamdouni et al. (2008) from the index fields, with each component score, and optionally its 95 % interval and class probabilities |
| `rockmorph:riverprofiles` | main river per basin (θ, ksn, SL, slope–area law), its knickpoints and ksn segments, with optional Monte Carlo 95 % intervals |
| `rockmorph:swathprofile` | one point per station (min, max, mean, quartiles, relief, HI, THi, THi*) and the projected streams and points |
| `rockmorph:exportmethods` | the Methods paragraph, references, BibTeX and JSON recipe of the runs of the session |

```python
import processing
indices = processing.run("rockmorph:morphometricindices", {
    "DEM": "dem.tif", "BASINS": "basins.gpkg", "PRESET": 0, "OUTPUT": "indices.gpkg"})
processing.run("rockmorph:iat", {"INPUT": indices["OUTPUT"], "OUTPUT": "iat.gpkg"})
```

### Uncertainty of river profiles (Monte Carlo)

In the Fluvial Toolbox (*Uncertainty* row) and in `rockmorph:riverprofiles` (`MC_DRAWS` > 0), every
draw adds to the trunk profile a Gaussian vertical DEM error of σ, correlated along the channel
over a length L (Hunter & Goodchild, 1997), and repeats the χ–elevation analysis. RockMorph then
reports the **95 % interval of every segment ksn** (error bars on the χ-plot, `ksn_lo95` /
`ksn_hi95`), of the **best concavity**, and for every knickpoint the **share of draws that find it**
and the 95 % interval of its position. A fixed seed makes the intervals reproducible. Set σ from
the published accuracy of your DEM.

### Uncertainty of the Iat (Monte Carlo)

A basin whose indices sit near a class bound can change Iat class with a small measurement error.
In the Iat tool (*Uncertainty* row) and in `rockmorph:iat` (`MC_DRAWS` > 0), every draw adds to each
measured component a Gaussian error of a given **relative** size (10 % by default; AF is perturbed
before |AF − 50|), re-scores it with its classification and recomputes the Iat. Each basin gets
`Iat_lo95` / `Iat_hi95`, the **probability of each class** (`Iat_p1` … `Iat_p4`), its **class
stability** (`Iat_stab`, probability of the class obtained from the measured values) and, per
component, the share of draws in which it changes class (`<field>_flip`), which tells which index
makes a class fragile. A chart stacks the class probabilities of every basin. Components supplied
as class scores are kept fixed.

### Methods paragraph, recipe and BibTeX for a paper

Every successful run of a tool (panel or Processing) is logged with its input layers (name,
source, CRS, pixel size) and every parameter value. **Plugins ▸ RockMorph ▸ Methods, recipe and
references…** turns the runs of the session into:

- a **Methods paragraph** in English that states the data, the settings and the publication of each
  method, e.g. *“… transformed into χ–elevation profiles (Perron and Royden, 2013), with A0 = 1 m²
  and a reference concavity θref = 0.45 …”*;
- the **reference list** in citation order and a **BibTeX** file;
- a **JSON recipe** of every run, so a figure can be traced back to its exact inputs and settings,
  and its paragraph rewritten later (*Open recipe…*).

The paragraph is a draft to read and adapt. References known only by the index catalogue (author
and DOI) are marked *complete this reference*.

## Methods and references

Every index and algorithm documents its source in the code and in the tool tooltips. The main ones:

- **Land surface** — Evans (1979); Florinsky (2016); Yokoyama et al. (2002); Zakšek et al. (2011);
  Kumar et al. (1997); Jenny (2001); Lindsay et al. (2015); Gallant & Dowling (2003);
  Iwahashi & Pike (2007); Jasiewicz & Stepinski (2013).
- **Hydrology** — Barnes et al. (2014) Priority-Flood; Wang & Liu (2006); O'Callaghan & Mark (1984);
  Freeman (1991); Tarboton (1997); Rennó et al. (2008); Strahler (1952); Shreve (1966).
- **Rivers** — Hack (1973); Perron & Royden (2013); Kirby & Whipple (2001, 2012); Wobus et al. (2006);
  Hunter & Goodchild (1997) for the correlated DEM error of the Monte Carlo draws.
- **Tectonic geomorphology** — Bull & McFadden (1977); Cox (1994); El Hamdouni et al. (2008);
  Saaty (1980); Pérez-Peña et al. (2010).
- **Structural geology** — Ragan (2009).

The implementation journal [`doc/07_journal_refactorisation.md`](doc/07_journal_refactorisation.md)
records every scientific choice, every difference with the literature or with GSV-Studio, and the
tests on real data.

## Quality and tests

- Pure-NumPy libraries (`core/indices`, `core/terrain_metrics.py`, `core/structural.py`) with
  **unit tests on analytic surfaces** — run `python -m pytest tests` (no QGIS needed).
- Long computations run in background threads with progress and **Cancel**; layers are read
  thread-safely.
- QGIS tests (`tests/qgis`, skipped without QGIS) check the Processing algorithms against
  hand-computed Iat values.
- Monte Carlo modules are checked against analytic results (no-error draws equal the reference,
  class probabilities equal those of the normal distribution) and are reproducible with a seed.
- Checked on real data in projected and geographic CRS (Copernicus DEM, HydroBASINS, HydroRIVERS).
- Continuous integration: every push and pull request runs the tests (Python 3.9 and 3.12) and
  checks `metadata.txt`; a `v*` tag builds `RockMorph.zip` and attaches it to a GitHub release.

## Contributing

Work happens in pull requests: one branch per change, tests green, then merge into `main`.
Bug reports and ideas go to the [issue tracker](https://github.com/PerfectWin7777/RockMorph/issues).

## Project layout

```
base/      shared panel, engine, worker thread, tool registry
core/      raster I/O, hydrology, sampling, pure index and terrain libraries
tools/     one folder per tool: engine.py (computation) + panel.py (interface)
processing_provider/  the same engines as Processing algorithms (batch, modeler)
core/run_log.py, core/methods.py  run log, Methods paragraph, references and BibTeX
core/indices/uncertainty.py       Monte Carlo uncertainty of river profiles
core/indices/iat_uncertainty.py   Monte Carlo uncertainty of the Iat (interval, class probabilities)
web/       chart and 3D pages (Plotly, three.js)
widgets/   reusable widgets (results window, output selectors, colour ramps)
docs/      help pages opened by the ? button
doc/       implementation journal
tests/     unit tests (pytest)
```

## License

RockMorph is free software, released under the **GNU General Public License, version 2 or (at your
option) any later version** — the license of QGIS itself. See [LICENSE](LICENSE).

## Author

**Tony Winter**

- Professional: [wintertony7777@gmail.com](mailto:wintertony7777@gmail.com)
- Personal: [wintertony410@gmail.com](mailto:wintertony410@gmail.com)

Issues and suggestions are welcome on the
[issue tracker](https://github.com/PerfectWin7777/RockMorph/issues).
