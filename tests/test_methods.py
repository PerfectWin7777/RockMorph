"""
tests/test_methods.py

Run log (core/run_log.py), Methods paragraph and BibTeX (core/methods.py).

Authors: RockMorph contributors / Tony
"""

import json
import math

import numpy as np
import pytest

from core.methods import (
    REFERENCES, Reference, catalogue_reference, citation_key, methods_text,
    reference_list, to_bibtex,
)
from core.run_log import RunEntry, RunLog, clean_value, entries_from_json

DEM = {"name": "bafia_utm", "source": "/data/bafia_utm.tif", "crs": "EPSG:32632",
       "kind": "raster", "pixel_size": 30.0, "units": "meters"}
BASINS = {"name": "basins", "source": "/data/basins.gpkg", "crs": "EPSG:32632", "kind": "vector"}
RIVERS = {"name": "rivers", "source": "/data/rivers.gpkg", "crs": "EPSG:32632", "kind": "vector"}


def fluvial_entry(**parameters) -> RunEntry:
    values = {"theta_ref": 0.45, "a0": 1.0, "n_knickpoints": 3, "ksn_method": "chi_slope",
              "chi_network": True, "network_threshold_km2": 1.0}
    values.update(parameters)
    return RunEntry("fluvial", inputs={"dem_layer": DEM, "basin_layer": BASINS,
                                       "stream_layer": RIVERS}, parameters=values)


def swath_entry() -> RunEntry:
    return RunEntry("swath", inputs={"dem_layer": DEM, "line_layer": {"name": "W-E", "kind": "vector"},
                                     "stream_layer": RIVERS},
                    parameters={"width_m": 1500.0, "n_stations": 300, "n_transversal": 50,
                                "compute_hyps": True})


# -- run log ---------------------------------------------------------------------------

def test_clean_value_makes_json_safe_values():
    assert clean_value(float("nan")) is None
    assert clean_value((1, 2.5, math.inf)) == [1, 2.5, None]
    assert clean_value(np.float32(0.5)) == 0.5
    assert clean_value(np.int64(7)) == 7
    assert clean_value({"a": {3, 1, 2}}) == {"a": [1, 2, 3]}
    assert clean_value(object).startswith("<class")


def test_recipe_round_trip():
    log = RunLog()
    calls = []
    log.subscribe(lambda: calls.append(1))
    log.add(fluvial_entry())
    log.add(swath_entry())
    text = log.to_json({"rockmorph": "0.3.0", "qgis": "3.34.4"})
    data = json.loads(text)
    assert data["format"] == "rockmorph-recipe"
    assert data["software"] == {"rockmorph": "0.3.0", "qgis": "3.34.4"}
    assert [run["tool"] for run in data["runs"]] == ["fluvial", "swath"]
    assert data["runs"][0]["inputs"]["dem_layer"]["pixel_size"] == 30.0
    back = entries_from_json(text)
    assert back[1].parameters["width_m"] == 1500.0
    assert calls == [1, 1]
    log.clear()
    assert log.entries() == [] and calls == [1, 1, 1]


def test_entries_from_json_rejects_other_files():
    with pytest.raises(ValueError):
        entries_from_json(json.dumps({"runs": []}))


# -- Methods paragraph ---------------------------------------------------------------

def test_methods_paragraph_states_data_parameters_and_citations():
    text = methods_text([fluvial_entry(), swath_entry()], {"rockmorph": "0.3.0", "qgis": "3.34.4"})
    assert text.startswith("All analyses used the digital elevation model “bafia_utm” (30 m, EPSG:32632).")
    assert "θref = 0.45" in text and "A0 = 1 m²" in text
    assert "(Perron and Royden, 2013)" in text
    assert "Up to 3 knickpoints" in text and "Mudd et al. (2014)" in text
    assert "more than 1 km²" in text
    assert "1500 m wide, with 300 stations" in text
    assert "(Pérez-Peña et al., 2017)" in text
    assert "channels “rivers”" in text
    assert text.endswith("RockMorph 0.3.0 (Winter, 2026), a plugin for QGIS 3.34.4.")


def test_identical_runs_are_described_once_and_other_settings_again():
    once = methods_text([fluvial_entry(), fluvial_entry()])
    assert once.count("Longitudinal profiles") == 1
    twice = methods_text([fluvial_entry(), fluvial_entry(theta_ref=0.5)])
    assert twice.count("Longitudinal profiles") == 2


def test_reference_list_follows_citation_order_without_duplicates():
    refs = reference_list([fluvial_entry(), swath_entry(), fluvial_entry()])
    keys = [citation_key(ref, i) for i, ref in enumerate(refs, start=1)]
    assert keys == ["perron2013", "wobus2006", "hack1973", "mudd2014", "flint1974",
                    "montgomery1993", "perezpena2017", "winter2026"]
    assert refs[0].text() == ("Perron, J.T., Royden, L., 2013. An integral approach to bedrock river "
                              "profile analysis. Earth Surface Processes and Landforms 38, 570–576. "
                              "https://doi.org/10.1002/esp.3302")


def test_empty_log_gives_nothing():
    assert methods_text([]) == "" and reference_list([]) == [] and to_bibtex([]) == ""


def test_unknown_tool_gets_a_generic_sentence():
    entry = RunEntry("rose", parameters={"bin_deg": 10, "field": "strike"})
    assert "The Rose Diagram tool was run with bin_deg = 10, field = strike." in methods_text([entry])


def test_morphometry_cites_the_catalogue():
    entry = RunEntry("morphometry", inputs={"dem_layer": DEM, "basin_layer": BASINS},
                     summary={"n_basins": 4, "indices": [{"key": "HI"}, {"key": "Rc"}]})
    text = methods_text([entry])
    assert "Morphometric indices were computed for 4 basins of “basins”" in text
    assert "(Strahler, 1952)" in text and "(Miller, 1953)" in text
    refs = reference_list([entry])
    assert refs[0] is REFERENCES["strahler1952"]          # DOI known: full reference
    assert refs[1].text().endswith("[complete this reference]")
    # Matched by URL (Hack, 1973) and by first author and year (a reprint DOI).
    assert catalogue_reference("Hack (1973)", "https://pubs.usgs.gov/journal/1973/vol1issue4/report.pdf") \
        is REFERENCES["hack1973"]
    assert catalogue_reference("Bull & McFadden (1977)", "doi:10.4324/9780429299230-5") is REFERENCES["bull1977"]
    assert REFERENCES["rockmorph"].text() == ("Winter, T., 2026. RockMorph: a QGIS plugin for quantitative "
                                              "geomorphology. https://github.com/PerfectWin7777/rockmorph")


# -- references and BibTeX ------------------------------------------------------------

def test_catalogue_label_citations():
    ref = catalogue_reference("Chorley, Malm & Pogorzelski (1957)", "doi:10.2475/ajs.255.2.138")
    assert ref.citation() == "Chorley et al., 1957"
    assert ref.doi == "10.2475/ajs.255.2.138"
    assert catalogue_reference("Miller (1953)", "doi:10.1086/626413").citation() == "Miller, 1953"
    # DOIs with brackets or semicolons are kept whole, trailing punctuation is not.
    assert catalogue_reference("Wobus et al. (2006)", "(doi:10.1130/2006.2398(04))") is REFERENCES["wobus2006"]
    assert catalogue_reference("X (1998)", "doi:10.1002/(SICI)1096-9837(199804)23:4<317::AID-ESP845>3.0.CO;2-V.").doi \
        == "10.1002/(SICI)1096-9837(199804)23:4<317::AID-ESP845>3.0.CO;2-V"


def test_bibtex_keys_fields_and_duplicates():
    twin = Reference(("Mudd, S.M.",), "2014", "Another paper", "Journal", doi="10.1/x{y}")
    bib = to_bibtex([REFERENCES["mudd2014"], twin, REFERENCES["wobus2006"],
                     catalogue_reference("Miller (1953)", "doi:10.1086/626413")])
    assert "@article{mudd2014," in bib and "@article{mudd2014b," in bib
    assert "doi = {10.1/x\\{y\\}}" in bib
    assert "pages = {138--152}" in bib
    assert "@incollection{wobus2006," in bib
    assert "editor = {Willett, S.D. and Hovius, N. and Brandon, M.T. and Fisher, D.M.}" in bib
    assert "@misc{miller1953," in bib and "note = {Miller (1953). Reference to complete.}" in bib
    assert "author = {Pérez-Peña" not in bib
    assert citation_key(REFERENCES["perezpena2017"], 1) == "perezpena2017"


def test_iat_sentence_names_each_component_scheme():
    entry = RunEntry("iat", parameters={"fields": ["SL", "Bs"], "min_components": 2,
                                        "schemes": {"SL": "El Hamdouni et al. (2008)", "Bs": None}})
    text = methods_text([entry])
    assert "Iat (El Hamdouni et al., 2008)" in text
    assert "(SL classified after El Hamdouni et al. (2008); Bs taken directly as class score)" in text
    assert "at least 2 valid components per basin" in text


def test_shared_schemes_and_rasters_are_grouped():
    morpho = RunEntry("morphometry", inputs={"dem_layer": DEM}, summary={"indices": [
        {"key": "SL", "classification": "S1"}, {"key": "AF", "classification": "S1"},
        {"key": "HI", "classification": "S1"}, {"key": "Rc", "classification": None}]})
    text = methods_text([morpho])
    assert "classified with the published scheme S1 (SL, AF and HI)." in text
    fac = dict(DEM, name="bafia_fac", source="/data/bafia_fac.tif")
    fluvial = fluvial_entry()
    fluvial.inputs["fac_layer"] = fac
    text = methods_text([fluvial])
    assert text.startswith("All analyses used the digital elevation model “bafia_utm” (30 m, EPSG:32632); "
                           "they also read the flow-accumulation raster “bafia_fac” (30 m, EPSG:32632).")
    assert "In: Doehring, D.O. (Ed.), Geomorphology in Arid Regions." in REFERENCES["bull1977"].text()


def test_monte_carlo_sentence_and_reference():
    plain = methods_text([fluvial_entry()])
    assert "Monte Carlo" not in plain
    entry = fluvial_entry(uncertainty_draws=500, elevation_error_m=2.5, correlation_length_m=120.0,
                          uncertainty_seed=3)
    text = methods_text([entry])
    assert "500 Monte Carlo draws" in text and "2.5 m" in text and "120 m" in text
    assert "(Hunter and Goodchild, 1997)" in text and "seed 3" in text
    assert any("Hunter" in r.text() for r in reference_list([entry]))
    independent = methods_text([fluvial_entry(uncertainty_draws=100, correlation_length_m=0.0)])
    assert "independent from one point to the next" in independent


def test_iat_monte_carlo_sentence():
    base = {"fields": ["SL", "HI"], "min_components": 1,
            "schemes": {"SL": "El Hamdouni et al. (2008) – Iat", "HI": "El Hamdouni et al. (2008) – Iat"}}
    plain = methods_text([RunEntry("iat", parameters=dict(base))])
    assert "Monte Carlo" not in plain
    text = methods_text([RunEntry("iat", parameters=dict(base, uncertainty_draws=1000,
                                                         relative_error=0.1, uncertainty_seed=4))])
    assert "1000 Monte Carlo draws" in text and "10 % of the value" in text
    assert "random seed 4" in text and "probability of each class" in text
