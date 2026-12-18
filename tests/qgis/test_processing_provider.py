"""
tests/qgis/test_processing_provider.py

The RockMorph Processing provider: registration and the Iat algorithm on a
layer whose class scores are known (El Hamdouni et al., 2008). Skipped when
QGIS is not installed.

Authors: RockMorph contributors / Tony
"""

import importlib
import os
import sys

import pytest

qgis_core = pytest.importorskip("qgis.core")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGE = os.path.basename(REPO_ROOT)


@pytest.fixture(scope="module")
def registry():
    """QGIS application with the RockMorph provider registered."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    parent = os.path.dirname(REPO_ROOT)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    app = qgis_core.QgsApplication([], False)
    app.initQgis()
    provider_module = importlib.import_module(f"{PACKAGE}.processing_provider.provider")
    provider = provider_module.RockMorphProvider()
    qgis_core.QgsApplication.processingRegistry().addProvider(provider)
    yield qgis_core.QgsApplication.processingRegistry()
    qgis_core.QgsApplication.processingRegistry().removeProvider(provider)


def test_algorithms_are_registered(registry):
    ids = {a.id() for a in registry.providerById("rockmorph").algorithms()}
    assert ids == {"rockmorph:morphometricindices", "rockmorph:iat",
                   "rockmorph:riverprofiles", "rockmorph:swathprofile",
                   "rockmorph:exportmethods"}


def test_selected_keys_validates_index_keys(registry):
    module = importlib.import_module(f"{PACKAGE}.processing_provider.morphometry_algorithm")
    keys = module.selected_keys("Iat – El Hamdouni et al. (2008)", "Rf; HI")
    assert keys == ["SL", "AF", "HI", "VF", "Bs", "Rf"]
    with pytest.raises(qgis_core.QgsProcessingException):
        module.selected_keys("Iat – El Hamdouni et al. (2008)", "NotAnIndex")


def test_iat_on_known_scores(registry, tmp_path):
    """
    Basin a: SL 600 (1), AF 70 (|AF−50| = 20 → 1), HI 0.6 (1), VF 0.3 (1),
    Bs 5 (1) → Iat 1, class 1. Basin b: all class 3 → Iat 3, class 4.
    Basin c: only SL and HI set → mean of two scores (2 and 2) = 2.0, which
    falls in class 3 (2 ≤ Iat < 2.5).
    """
    QVariant = importlib.import_module("qgis.PyQt.QtCore").QVariant
    layer = qgis_core.QgsVectorLayer("Point?crs=EPSG:32632", "basins", "memory")
    names = ("label", "SL", "AF", "HI", "VF", "Bs")
    layer.dataProvider().addAttributes(
        [qgis_core.QgsField("label", QVariant.String)]
        + [qgis_core.QgsField(n, QVariant.Double) for n in names[1:]])
    layer.updateFields()
    rows = (("a", 600, 70, 0.6, 0.3, 5), ("b", 100, 52, 0.2, 2.0, 1.5),
            ("c", 400, None, 0.45, None, None))
    for i, row in enumerate(rows):
        feature = qgis_core.QgsFeature(layer.fields())
        feature.setGeometry(qgis_core.QgsGeometry.fromPointXY(qgis_core.QgsPointXY(i, i)))
        feature.setAttributes(list(row))
        layer.dataProvider().addFeatures([feature])

    algorithm = registry.createAlgorithmById("rockmorph:iat")
    context = qgis_core.QgsProcessingContext()
    feedback = qgis_core.QgsProcessingFeedback()
    results, ok = algorithm.run({"INPUT": layer, "OUTPUT": "memory:"}, context, feedback)
    assert ok
    output = context.takeResultLayer(results["OUTPUT"])
    got = {f["label"]: (f["Iat"], f["Iat_class"], f["Iat_n"]) for f in output.getFeatures()}
    assert got["a"] == (pytest.approx(1.0), 1, 5)
    assert got["b"] == (pytest.approx(3.0), 4, 5)
    assert got["c"] == (pytest.approx(2.0), 3, 2)

    # The run is logged and documented by the export algorithm.
    run_log = importlib.import_module(f"{PACKAGE}.core.run_log").RUN_LOG
    entry = run_log.entries()[-1]
    assert (entry.tool, entry.origin) == ("iat", "processing")
    assert entry.inputs["input_layer"]["name"] == "basins"
    assert entry.parameters["schemes"]["SL"] and entry.summary == {"n_basins": 3}
    export = registry.createAlgorithmById("rockmorph:exportmethods")
    paths = {key: str(tmp_path / name) for key, name in
             (("OUTPUT_TEXT", "methods.txt"), ("OUTPUT_BIBTEX", "refs.bib"), ("OUTPUT_RECIPE", "recipe.json"))}
    results, ok = export.run({"LAST_RUNS": 1, "CLEAR": True, **paths}, context, feedback)
    assert ok and set(results) == set(paths)
    text = open(paths["OUTPUT_TEXT"], encoding="utf-8").read()
    assert "Iat (El Hamdouni et al., 2008)" in text and "at least 1 valid component per basin" in text
    assert "@article{elhamdouni2008," in open(paths["OUTPUT_BIBTEX"], encoding="utf-8").read()
    recipe = open(paths["OUTPUT_RECIPE"], encoding="utf-8").read()
    assert '"tool": "iat"' in recipe and '"origin": "processing"' in recipe
    assert run_log.entries() == []
