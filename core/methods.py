"""
core/methods.py

Methods paragraph and bibliography written from the run log.

``methods_text(entries)`` turns the runs of a session (core/run_log.py) into
an English "Methods" paragraph that states the data, the tools, every
parameter value that changes the result, and the publications each method
comes from. ``reference_list`` and ``to_bibtex`` give the matching reference
list and BibTeX file, so the citations in a manuscript are those of the
methods actually run, in the order they are first cited.

The paragraph is a draft that states the facts of the runs: an author still
reads it and adapts it to the paper. References known only by the index
catalogue (author string and DOI, no title) are flagged as to complete.

The BibTeX writer follows the one of GSV Studio (Core/Report/Bibliography.py,
same author): citation keys made of the first author's surname and the year in
lower-case ASCII, with b, c... suffixes for duplicates, and braces escaped.

This module is pure Python: no QGIS import.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .run_log import RunEntry


# ---------------------------------------------------------------------------
# References
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Reference:
    """
    One publication.

    authors   : ("Surname, I.", ...); empty for a catalogue entry known only
                by its author string.
    year      : publication year as text ("2013").
    title     : title; empty when unknown.
    container : journal, book or school.
    volume    : volume (and issue) as text.
    pages     : "570–576".
    doi       : bare DOI ("10.1002/esp.3302"), empty when none.
    url       : web address when there is no DOI.
    kind      : BibTeX entry type: article, incollection, phdthesis, misc.
    editors   : editors of a book chapter.
    publisher : publisher of a book chapter.
    label     : author string as written in the catalogue ("Miller (1953)"),
                used when ``authors`` is empty.
    """

    authors: Tuple[str, ...]
    year: str
    title: str = ""
    container: str = ""
    volume: str = ""
    pages: str = ""
    doi: str = ""
    url: str = ""
    kind: str = "article"
    editors: str = ""
    publisher: str = ""
    label: str = ""

    @property
    def complete(self) -> bool:
        """True when the reference has authors and a title."""
        return bool(self.authors and self.title)

    def citation(self) -> str:
        """In-text citation without brackets: "Perron and Royden, 2013"."""
        if not self.authors:
            return _label_citation(self.label) or self.year
        surnames = [author.split(",")[0].strip() for author in self.authors]
        if len(surnames) == 1:
            who = surnames[0]
        elif len(surnames) == 2:
            who = f"{surnames[0]} and {surnames[1]}"
        else:
            who = f"{surnames[0]} et al."
        return f"{who}, {self.year}"

    def text(self) -> str:
        """Full reference in the style of Elsevier journals."""
        if not self.complete:
            where = _link(self.doi, self.url)
            return f"{self.label or self.year}. {where} [complete this reference]".replace(" .", ".").strip()
        parts = [", ".join(self.authors) + f", {self.year}. {self.title}."]
        if self.kind == "incollection":
            several = self.editors.count(".,") > 0
            book = f"In: {self.editors} ({'Eds.' if several else 'Ed.'}), " if self.editors else "In: "
            book += self.container
            if self.publisher:
                book += f". {self.publisher}"
            parts.append(book + (f", pp. {self.pages}." if self.pages else "."))
        elif self.kind == "phdthesis":
            parts.append(f"PhD thesis, {self.container}.")
        elif self.container:
            line = self.container
            if self.volume:
                line += f" {self.volume}"
            if self.pages:
                line += f", {self.pages}"
            parts.append(line + ".")
        where = _link(self.doi, self.url)
        if where:
            parts.append(where)
        return " ".join(parts)


def _link(doi: str, url: str) -> str:
    """https address of a DOI, else the URL, else empty."""
    if doi:
        return f"https://doi.org/{doi}"
    return url


def _ascii_name(text: str) -> str:
    """Lower-case ASCII letters of ``text`` (Pérez-Peña -> perezpena)."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z]", "", plain.lower())


def _label_citation(label: str) -> str:
    """'Chorley, Malm & Pogorzelski (1957)' -> 'Chorley et al., 1957'."""
    match = re.match(r"^\s*(.*?)\s*\((\d{4}[a-z]?)\)", label or "")
    if not match:
        return (label or "").strip()
    who, year = match.group(1), match.group(2)
    names = [name.strip() for name in re.split(r",|&| and ", who) if name.strip()]
    if "et al" in who or len(names) > 2:
        who = f"{names[0].replace(' et al.', '').replace(' et al', '')} et al."
    elif len(names) == 2:
        who = f"{names[0]} and {names[1]}"
    return f"{who}, {year}"


def _doi_of(reference: str) -> str:
    """Bare DOI found in a catalogue reference ("doi:10.1086/626413" ...)."""
    # SICI-style DOIs contain ";" (…2.0.CO;2): only trailing punctuation is cut.
    # A closing bracket is cut only when unmatched, so "2398(04)" stays whole.
    match = re.search(r"10\.\d{4,9}/\S+", reference or "")
    if not match:
        return ""
    doi = match.group(0).rstrip(".,;")
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1].rstrip(".,;")
    return doi


REFERENCES: Dict[str, Reference] = {
    "perron2013": Reference(
        ("Perron, J.T.", "Royden, L."), "2013",
        "An integral approach to bedrock river profile analysis",
        "Earth Surface Processes and Landforms", "38", "570–576", "10.1002/esp.3302"),
    "hunter1997": Reference(
        ("Hunter, G.J.", "Goodchild, M.F."), "1997",
        "Modeling the uncertainty of slope and aspect estimates derived from spatial databases",
        "Geographical Analysis", "29", "35–49", "10.1111/j.1538-4632.1997.tb00944.x"),
    "mudd2014": Reference(
        ("Mudd, S.M.", "Attal, M.", "Milodowski, D.T.", "Grieve, S.W.D.", "Valters, D.A."), "2014",
        "A statistical framework to quantify spatial variation in channel gradients using "
        "the integral method of channel profile analysis",
        "Journal of Geophysical Research: Earth Surface", "119", "138–152", "10.1002/2013JF002981"),
    "wobus2006": Reference(
        ("Wobus, C.", "Whipple, K.X.", "Kirby, E.", "Snyder, N.", "Johnson, J.",
         "Spyropolou, K.", "Crosby, B.", "Sheehan, D."), "2006",
        "Tectonics from topography: procedures, promise, and pitfalls",
        "Tectonics, Climate, and Landscape Evolution. Geological Society of America "
        "Special Paper 398", "", "55–74", "10.1130/2006.2398(04)", kind="incollection",
        editors="Willett, S.D., Hovius, N., Brandon, M.T., Fisher, D.M."),
    "hack1973": Reference(
        ("Hack, J.T.",), "1973", "Stream-profile analysis and stream-gradient index",
        "Journal of Research of the U.S. Geological Survey", "1", "421–429",
        url="https://pubs.usgs.gov/journal/1973/vol1issue4/report.pdf"),
    "flint1974": Reference(
        ("Flint, J.J.",), "1974", "Stream gradient as a function of order, magnitude, and discharge",
        "Water Resources Research", "10", "969–973", "10.1029/WR010i005p00969"),
    "montgomery1993": Reference(
        ("Montgomery, D.R.", "Foufoula-Georgiou, E."), "1993",
        "Channel network source representation using digital elevation models",
        "Water Resources Research", "29", "3925–3934", "10.1029/93WR02463"),
    "perezpena2017": Reference(
        ("Pérez-Peña, J.V.", "Al-Awabdeh, M.", "Azañón, J.M.", "Galve, J.P.",
         "Booth-Rea, G.", "Notti, D."), "2017",
        "SwathProfiler and NProfiler: two new ArcGIS Add-ins for the automatic extraction "
        "of swath and normalized river profiles",
        "Computers & Geosciences", "104", "135–150", "10.1016/j.cageo.2016.08.008"),
    "elhamdouni2008": Reference(
        ("El Hamdouni, R.", "Irigaray, C.", "Fernández, T.", "Chacón, J.", "Keller, E.A."), "2008",
        "Assessment of relative active tectonics, southwest border of the Sierra Nevada "
        "(southern Spain)", "Geomorphology", "96", "150–173", "10.1016/j.geomorph.2007.08.004"),
    "strahler1952": Reference(
        ("Strahler, A.N.",), "1952", "Hypsometric (area-altitude) analysis of erosional topography",
        "Geological Society of America Bulletin", "63", "1117–1142",
        "10.1130/0016-7606(1952)63[1117:HAAOET]2.0.CO;2"),
    "bull1977": Reference(
        ("Bull, W.B.", "McFadden, L.D."), "1977",
        "Tectonic geomorphology north and south of the Garlock fault, California",
        "Geomorphology in Arid Regions", "", "115–138", kind="incollection",
        editors="Doehring, D.O.", publisher="State University of New York at Binghamton"),
    "barnes2014": Reference(
        ("Barnes, R.", "Lehman, C.", "Mulla, D."), "2014",
        "Priority-flood: an optimal depression-filling and watershed-labeling algorithm "
        "for digital elevation models",
        "Computers & Geosciences", "62", "117–127", "10.1016/j.cageo.2013.04.024"),
    "freeman1991": Reference(
        ("Freeman, T.G.",), "1991",
        "Calculating catchment area with divergent flow based on a regular grid",
        "Computers & Geosciences", "17", "413–422", "10.1016/0098-3004(91)90048-I"),
    "tarboton1997": Reference(
        ("Tarboton, D.G.",), "1997",
        "A new method for the determination of flow directions and upslope areas in grid "
        "digital elevation models",
        "Water Resources Research", "33", "309–319", "10.1029/96WR03137"),
    "rockmorph": Reference(
        ("Winter, T.",), "2026", "RockMorph: a QGIS plugin for quantitative geomorphology",
        "", kind="misc", url="https://github.com/PerfectWin7777/rockmorph"),
}

_BY_DOI = {ref.doi.lower(): ref for ref in REFERENCES.values() if ref.doi}
_BY_URL = {ref.url: ref for ref in REFERENCES.values() if ref.url}
_BY_NAME = {(_ascii_name(ref.authors[0].split(",")[0]), ref.year): ref
            for ref in REFERENCES.values() if ref.authors}


def catalogue_reference(authors: str, reference: str) -> Reference:
    """
    Reference of an index of the catalogue (core/indices/catalog.py).

    The catalogue gives an author string and a DOI or URL; when the DOI is one
    of the fully described references above, that one is returned.
    """
    doi = _doi_of(reference)
    if doi and doi.lower() in _BY_DOI:
        return _BY_DOI[doi.lower()]
    if (reference or "").strip() in _BY_URL:
        return _BY_URL[reference.strip()]
    year = re.search(r"(\d{4})", authors or "")
    # Same first author and year as a described reference: the same paper,
    # even when the catalogue points to a reprint (Bull & McFadden, 1977).
    first = re.split(r"[,(&;]| et al", authors or "")[0]
    if year and (_ascii_name(first), year.group(1)) in _BY_NAME:
        return _BY_NAME[(_ascii_name(first), year.group(1))]
    url = "" if doi else (reference or "").strip()
    if url and not url.startswith("http"):
        url = ""
    return Reference((), year.group(1) if year else "", doi=doi, url=url, kind="misc",
                     label=(authors or "").strip())


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _number(value: Any, digits: int = 3) -> str:
    """Short text of a number: 0.45, 1e+06 -> 1000000, 30.0 -> 30."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return "n/a"
    if number == int(number) and abs(number) < 1e9:
        return str(int(number))
    return f"{number:.{digits}g}"


def _name(entry: RunEntry, key: str) -> str:
    """Name of an input layer of a run, in quotes, or empty."""
    record = entry.inputs.get(key) or {}
    name = record.get("name")
    return f"“{name}”" if name else ""


def _cite(*references: Reference) -> str:
    """'(Perron and Royden, 2013; Mudd et al., 2014)'."""
    return "(" + "; ".join(ref.citation() for ref in references) + ")"


def _narrative(ref: Reference) -> str:
    """Citation inside a sentence: 'Mudd et al. (2014)'."""
    who, _, year = ref.citation().rpartition(", ")
    return f"{who} ({year})" if who else year


def _pixel_text(record: Mapping[str, Any]) -> str:
    """'30 m' or '0.000278 degrees'."""
    size = record.get("pixel_size")
    if size is None:
        return ""
    units = str(record.get("units") or "")
    if units.lower().startswith("met"):
        return f"{_number(size)} m"
    return f"{_number(size)} {units}".strip()


def _join(names: Sequence[str]) -> str:
    """'SL', 'SL and AF', 'SL, AF and HI'."""
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"


def _group_by(pairs: Sequence[Tuple[str, Optional[str]]]) -> List[Tuple[Optional[str], List[str]]]:
    """[(name, scheme)] -> [(scheme, [names])] in order of first appearance."""
    groups: Dict[Optional[str], List[str]] = {}
    for name, scheme in pairs:
        groups.setdefault(scheme, []).append(name)
    return list(groups.items())


# ---------------------------------------------------------------------------
# One writer per tool: (sentences, references in order of citation)
# ---------------------------------------------------------------------------

Writer = Callable[[RunEntry], Tuple[str, List[Reference]]]


def _fluvial(entry: RunEntry) -> Tuple[str, List[Reference]]:
    p, R = entry.parameters, REFERENCES
    refs = [R["perron2013"], R["wobus2006"], R["hack1973"], R["mudd2014"]]
    basins, streams = _name(entry, "basin_layer"), _name(entry, "stream_layer")
    text = (f"Longitudinal profiles of the trunk channels were extracted from the drainage network"
            f"{' ' + streams if streams else ''} inside each basin"
            f"{' of ' + basins if basins else ''} and transformed into χ–elevation profiles "
            f"{_cite(R['perron2013'])}, with A0 = {_number(p.get('a0', 1))} m² and a reference "
            f"concavity θref = {_number(p.get('theta_ref', 0.45))}; the concavity that makes each "
            "trunk χ–elevation profile most linear (highest R²) was also searched. ")
    if p.get("ksn_method", "chi_slope") == "chi_slope":
        text += ("The normalised channel steepness index ksn was taken from the least-squares slope "
                 f"of the χ–elevation profile {_cite(R['perron2013'], R['wobus2006'])}. ")
    else:
        text += ("The normalised channel steepness index ksn was taken from the regression of "
                 f"log slope against log drainage area {_cite(R['wobus2006'])}. ")
    text += (f"The stream-length gradient index SL and its normalisation by the graded-river "
             f"gradient K = H / ln L (SLk = SL / K) follow {_narrative(R['hack1973'])}"
             f". Up to {_number(p.get('n_knickpoints', 3))} knickpoints per trunk were placed at the "
             "breaks of a piecewise-linear fit of the χ–elevation profile, following the "
             f"segmentation principle of {_narrative(R['mudd2014'])}")
    smooth = p.get("smooth") or 0
    text += f", on elevations smoothed with a {int(smooth)}-point moving average. " if smooth and int(smooth) > 2 else ". "
    if p.get("chi_network"):
        text += ("Every channel of the network draining more than "
                 f"{_number(p.get('network_threshold_km2', 1.0))} km² was also mapped in χ–elevation "
                 "space with the same θref and A0. ")
    text += ("The slope–area relation S = ks·A^−θ "
             f"{_cite(R['flint1974'])} was fitted along each trunk, and the drainage area at which "
             "this scaling begins was reported as a proposed channel-initiation area "
             f"{_cite(R['montgomery1993'])}.")
    refs += [R["flint1974"], R["montgomery1993"]]
    draws = int(p.get("uncertainty_draws") or 0)
    if draws > 0:
        length = float(p.get("correlation_length_m") or 0.0)
        correlation = (f"correlated along the channel with a correlation length of {_number(length)} m"
                       if length > 0 else "independent from one point to the next")
        text += (f" Uncertainties were estimated with {draws} Monte Carlo draws: each draw added to the "
                 "trunk profile a Gaussian vertical DEM error of standard deviation "
                 f"{_number(p.get('elevation_error_m', 2.0))} m, {correlation} "
                 f"{_cite(R['hunter1997'])}, and repeated the χ–elevation analysis on the same segments; "
                 "the 2.5 and 97.5 percentiles of the draws give 95 % intervals of each segment ksn "
                 "and of the best concavity, and each knickpoint is reported with the share of draws "
                 "that place a break within 4 points of it (half the minimum segment length) and with the 95 % "
                 "interval of the position of the nearest break (random seed "
                 f"{int(p.get('uncertainty_seed') or 0)}).")
        refs.append(R["hunter1997"])
    return text, refs


def _swath(entry: RunEntry) -> Tuple[str, List[Reference]]:
    p, R = entry.parameters, REFERENCES
    line = _name(entry, "line_layer")
    text = (f"A swath profile {_cite(R['perezpena2017'])} was built along the line{' ' + line if line else ''}, "
            f"{_number(p.get('width_m', 1000))} m wide, with {_number(p.get('n_stations', 200))} stations "
            f"and {_number(p.get('n_transversal', 50))} samples per transversal, giving the minimum, "
            "maximum and mean elevation and the local relief at each station")
    smooth = p.get("smooth_window") or 0
    text += f" (moving average over {int(smooth)} stations)" if smooth and int(smooth) > 1 else ""
    text += ". "
    if p.get("compute_hyps", True):
        text += ("The transverse hypsometric index THi and its enhanced form THi* were computed at each "
                 f"station {_cite(R['perezpena2017'])}; the relief weight is set to zero where the "
                 "published weight would turn negative. ")
    projected = [f"{label} {_name(entry, key)}".strip()
                 for key, label in (("stream_layer", "channels"), ("point_layer", "points"))
                 if entry.inputs.get(key)]
    if projected:
        names = " and ".join(projected)
        text += (f"The {names} lying inside the swath were projected orthogonally onto the profile "
                 "line to be read against the topographic envelope. ")
    return text.strip(), [R["perezpena2017"]]


def _hypsometry(entry: RunEntry) -> Tuple[str, List[Reference]]:
    R = REFERENCES
    basins = _name(entry, "basin_layer")
    text = (f"Hypsometric curves and hypsometric integrals {_cite(R['strahler1952'])} were computed "
            f"for each basin{' of ' + basins if basins else ''}, the curves being sampled at "
            f"{_number(entry.parameters.get('n_points', 200))} points.")
    return text, [R["strahler1952"]]


def _ncp(entry: RunEntry) -> Tuple[str, List[Reference]]:
    R = REFERENCES
    text = ("Normalised channel profiles (length and elevation rescaled to 0–1) "
            f"{_cite(R['perezpena2017'])} were computed for the trunk of each basin, "
            f"resampled at {_number(entry.parameters.get('n_points', 200))} points, with their "
            "concavity and maximum distance to the straight line.")
    return text, [R["perezpena2017"]]


def _smf(entry: RunEntry) -> Tuple[str, List[Reference]]:
    R = REFERENCES
    baseline = entry.parameters.get("baseline_method", "endpoints")
    text = (f"The mountain-front sinuosity index Smf {_cite(R['bull1977'])} was measured along the "
            f"digitised fronts {_name(entry, 'scarp_layer')}, the straight length being taken "
            f"with the '{baseline}' baseline.").replace("  ", " ")
    return text, [R["bull1977"]]


def _hydroflow(entry: RunEntry) -> Tuple[str, List[Reference]]:
    p, R = entry.parameters, REFERENCES
    refs = [R["barnes2014"]]
    text = ""
    if p.get("burn_layer") or entry.inputs.get("burn_layer"):
        text += (f"The mapped streams were burned {_number(p.get('burn_depth_m', 10))} m into the DEM. ")
    text += (f"Depressions were filled with the Priority-Flood + ε algorithm {_cite(R['barnes2014'])}, "
             "flow was routed with the D8 scheme and channels were defined where the accumulated "
             f"area exceeds {_number(p.get('threshold', 1000))} cells")
    extras = []
    if p.get("out_mfd"):
        extras.append(f"multiple-flow-direction accumulation {_cite(R['freeman1991'])}")
        refs.append(R["freeman1991"])
    if p.get("out_dinf"):
        extras.append(f"D∞ accumulation {_cite(R['tarboton1997'])}")
        refs.append(R["tarboton1997"])
    text += ("; " + " and ".join(extras) + " were also computed." if extras else ".")
    return text, refs


def _index_info(item: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Name, authors and reference of a catalogue index recorded by its key.

    The recipe stores only the key (and the classification used); the rest is
    read from the catalogue, so a recipe stays small and always cites the
    current catalogue entry. Values stored in the item win.
    """
    from .indices.catalog import INDEX_BY_KEY   # local: the catalogue imports NumPy formulas
    info = dict(item)
    spec = INDEX_BY_KEY.get(str(item.get("key")))
    if spec is not None:
        info.setdefault("name", spec.name)
        info.setdefault("authors", spec.authors)
        info.setdefault("reference", spec.reference)
    return info


def _morphometry(entry: RunEntry) -> Tuple[str, List[Reference]]:
    indices = [_index_info(item) for item in entry.summary.get("indices") or []]
    if not indices:
        return "", []
    refs, cited = [], []
    for item in indices:
        ref = catalogue_reference(item.get("authors", ""), item.get("reference", ""))
        refs.append(ref)
        cited.append(f"{item.get('name') or item.get('key')} {_cite(ref)}")
    n_basins = entry.summary.get("n_basins")
    basins = _name(entry, "basin_layer")
    text = (f"Morphometric indices were computed for {_number(n_basins) + ' ' if n_basins else ''}basins"
            f"{' of ' + basins if basins else ''}: " + "; ".join(cited) + ".")
    groups = [(scheme, names) for scheme, names in
              _group_by([(str(item.get("key")), item.get("classification")) for item in indices]) if scheme]
    if groups:
        text += " Values were classified with the published scheme" + ("s " if len(groups) > 1 else " ")
        text += "; ".join(f"{scheme} ({_join(names)})" for scheme, names in groups) + "."
    return text, refs


def _iat(entry: RunEntry) -> Tuple[str, List[Reference]]:
    p, R = entry.parameters, REFERENCES
    fields = p.get("fields") or []
    schemes = p.get("schemes") or {}
    minimum = int(p.get("min_components") or 1)
    parts = [f"{_join(names)} classified after {scheme}" if scheme
             else f"{_join(names)} taken directly as class score{'s' if len(names) > 1 else ''}"
             for scheme, names in _group_by([(name, schemes.get(name)) for name in fields])]
    text = (f"The index of relative active tectonics Iat {_cite(R['elhamdouni2008'])} was computed as "
            f"the mean of the class scores of the component indices "
            f"({'; '.join(parts) if parts else 'as given in the input table'}), "
            f"requiring at least {_number(minimum)} valid component{'s' if minimum != 1 else ''} "
            "per basin, "
            "and classified into four classes of relative tectonic activity.")
    draws = int(p.get("uncertainty_draws") or 0)
    if draws > 0:
        error = float(p.get("relative_error") or 0.0) * 100.0
        text += (f" To assess how robust each class is, every component value received an "
                 f"independent Gaussian error with a standard deviation of {_number(error)} % "
                 f"of the value (applied to AF before its deviation from 50), was re-classified "
                 f"and the Iat recomputed in {_number(draws)} Monte Carlo draws (random seed "
                 f"{_number(int(p.get('uncertainty_seed') or 0))}); we report the 2.5th–97.5th "
                 "percentile interval of the Iat, the probability of each class and the "
                 "probability that a basin keeps the class obtained from the measured values. "
                 "Components supplied as class scores were kept fixed.")
    return text, [R["elhamdouni2008"]]


TOOL_NAMES = {
    "fluvial": "Fluvial Toolbox", "swath": "Swath Profile", "hypsometry": "Hypsometry",
    "ncp": "Normalized Channel Profiles", "smf": "Mountain-Front Sinuosity",
    "hydroflow": "Hydrological Flow", "watershed": "Watershed Delineation",
    "terrainderivatives": "Terrain Derivatives", "profiles": "Topographic Profiles",
    "rose": "Rose Diagram", "dip": "Three-Point Dip", "morphometry": "Morphometric Indices",
    "iat": "Relative Active Tectonics (Iat)",
}

WRITERS: Dict[str, Writer] = {
    "fluvial": _fluvial, "swath": _swath, "hypsometry": _hypsometry, "ncp": _ncp,
    "smf": _smf, "hydroflow": _hydroflow, "morphometry": _morphometry, "iat": _iat,
}


def _generic(entry: RunEntry) -> Tuple[str, List[Reference]]:
    """Sentence for a tool without a dedicated writer: name and settings."""
    settings = ", ".join(f"{key} = {_number(value) if isinstance(value, (int, float)) else value}"
                         for key, value in sorted(entry.parameters.items())
                         if not isinstance(value, (dict, list)) and value not in (None, ""))
    tool = TOOL_NAMES.get(entry.tool, entry.tool)
    text = f"The {tool} tool was run" + (f" with {settings}." if settings else ".")
    return text, []


# ---------------------------------------------------------------------------
# Paragraph, reference list, BibTeX
# ---------------------------------------------------------------------------

def _distinct(entries: Sequence[RunEntry]) -> List[RunEntry]:
    """
    One entry per (tool, inputs, parameters), the latest one.

    A tool run five times with the same settings is described once; runs with
    other settings each get their own sentence, in order of first run.
    """
    order: List[Tuple[str, str]] = []
    latest: Dict[Tuple[str, str], RunEntry] = {}
    for entry in entries:
        key = (entry.tool, repr(sorted(entry.to_dict()["parameters"].items())) +
               repr(sorted((k, v.get("source")) for k, v in entry.inputs.items())))
        if key not in latest:
            order.append(key)
        latest[key] = entry
    return [latest[key] for key in order]


RASTER_ROLES = {"fac_layer": "flow-accumulation raster", "facc_layer": "flow-accumulation raster",
                "fdir_layer": "flow-direction raster"}


def _data_sentence(entries: Sequence[RunEntry]) -> str:
    """
    Sentence naming the elevation models used (pixel size, CRS) and the
    other rasters by their role (flow accumulation, flow direction...).
    """
    seen, dems, others = set(), [], []
    for entry in entries:
        for key, record in entry.inputs.items():
            if record.get("kind") != "raster" or record.get("source") in seen:
                continue
            seen.add(record.get("source"))
            details = ", ".join(item for item in (_pixel_text(record), record.get("crs") or "") if item)
            label = f"“{record.get('name')}”" + (f" ({details})" if details else "")
            if "dem" in key:
                dems.append(label)
            else:
                others.append(f"the {RASTER_ROLES.get(key, 'raster')} {label}")
    text = ""
    if len(dems) == 1:
        text = f"All analyses used the digital elevation model {dems[0]}"
    elif dems:
        text = f"The analyses used the digital elevation models {_join(dems)}"
    if others:
        text += ("; they also read " if text else "The analyses read ") + _join(others)
    return text + "." if text else ""


def _collect(entries: Sequence[RunEntry]) -> Tuple[List[str], List[Reference]]:
    """Sentences of the distinct runs and their references in citation order."""
    sentences, refs = [], []
    for entry in _distinct(entries):
        writer = WRITERS.get(entry.tool, _generic)
        text, cited = writer(entry)
        if text:
            sentences.append(text)
        for ref in cited:
            if ref not in refs:
                refs.append(ref)
    return sentences, refs


def methods_text(entries: Sequence[RunEntry], versions: Optional[Mapping[str, str]] = None) -> str:
    """
    Methods paragraph for the runs, in English.

    versions: {"rockmorph": "0.3.0", "qgis": "3.34.4"} for the closing
              sentence. Returns an empty string when there is no run.
    """
    if not entries:
        return ""
    sentences, _ = _collect(entries)
    data = _data_sentence(entries)
    versions = dict(versions or {})
    software = "RockMorph"
    if versions.get("rockmorph"):
        software += f" {versions['rockmorph']}"
    closing = f"All computations were made with {software} {_cite(REFERENCES['rockmorph'])}"
    closing += f", a plugin for QGIS {versions['qgis']}." if versions.get("qgis") else ", a QGIS plugin."
    return " ".join(part for part in [data, *sentences, closing] if part)


def reference_list(entries: Sequence[RunEntry]) -> List[Reference]:
    """References cited by ``methods_text``, in order of first citation."""
    if not entries:
        return []
    _, refs = _collect(entries)
    if REFERENCES["rockmorph"] not in refs:
        refs.append(REFERENCES["rockmorph"])
    return refs


def citation_key(ref: Reference, index: int) -> str:
    """First author's surname and the year in ASCII, else ``ref<index>``."""
    if ref.authors:
        surname = ref.authors[0].split(",")[0]
    else:
        surname = re.split(r"[,(&]| et al", ref.label or "")[0]
    stem = _ascii_name(surname)
    return f"{stem}{ref.year}" if stem and ref.year else f"ref{index}"


def _escape(text: str) -> str:
    """BibTeX field text with braces protected."""
    return text.replace("{", "\\{").replace("}", "\\}")


def to_bibtex(references: Sequence[Reference]) -> str:
    """
    BibTeX entries of the references.

    Keys are unique: a second "mudd2014" becomes "mudd2014b". A reference
    known only by its catalogue label is written as @misc with a note.
    """
    blocks, used = [], {}
    for index, ref in enumerate(references, start=1):
        key = citation_key(ref, index)
        count = used.get(key, 0)
        used[key] = count + 1
        if count:
            key += chr(ord("a") + count)
        fields: List[Tuple[str, str]] = []
        if ref.authors:
            fields.append(("author", " and ".join(ref.authors)))
        if ref.title:
            fields.append(("title", "{" + ref.title + "}"))
        if ref.kind == "article" and ref.container:
            fields.append(("journal", ref.container))
        elif ref.kind == "incollection" and ref.container:
            fields.append(("booktitle", ref.container))
            if ref.editors:
                fields.append(("editor", re.sub(r"\.,\s+", ". and ", ref.editors)))
            if ref.publisher:
                fields.append(("publisher", ref.publisher))
        elif ref.kind == "phdthesis" and ref.container:
            fields.append(("school", ref.container))
        if ref.volume:
            fields.append(("volume", ref.volume))
        if ref.pages:
            fields.append(("pages", ref.pages.replace("–", "--")))
        if ref.year:
            fields.append(("year", ref.year))
        if ref.doi:
            fields.append(("doi", ref.doi))
        if ref.url:
            fields.append(("url", ref.url))
        if not ref.complete:
            fields.append(("note", f"{ref.label}. Reference to complete."))
        body = ",\n".join(f"  {name} = {{{_escape(value) if name != 'title' else value}}}"
                          for name, value in fields)
        blocks.append(f"@{ref.kind}{{{key},\n{body}\n}}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")
