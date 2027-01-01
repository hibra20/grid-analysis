"""Network maps: SVG files exported from the operator's Figma map, matched to the elements of an analysis.

A map is shown from its SVG alone. Its objects are assigned to PowerFactory elements only by the optional
`<name>.mapping.csv` next to the SVG (docs/FIGMA-ZUORDNUNG.md); legacy layer names and links of earlier imports are
template suggestions, never applied. Maps generated from CGMES (cgmes_map.py) are assigned by mRID; a CSV line still wins.
"""

import csv
import io
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from bisect import bisect_left
from uuid import uuid4
from pathlib import Path
from time import perf_counter

from app.analysis import metadata
from app.core.cache import TTLCache
from app.simulation import across, settings, states, timepoint
from app.simulation.store import database_revision
from app.simulation.values import samples_at
from app.simulation import columnar, values as raw_values

MAX_BYTES = 80 * 1024 * 1024
# The optional assignment file next to `<name>.svg`.
MAPPING_SUFFIX = ".mapping.csv"
ELEMENTS_GROUP = "elements"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,120}$")
_FIGMA_ID = re.compile(r"_(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", re.IGNORECASE)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_REPEATED = re.compile(r"^(.*)_(\d+)$")
# Unmatched elements listed by name; the rest only counted.
LIST_LIMIT = 200
# A match depends on the map file and the elements of the analysis; both change rarely.
_MATCH_CACHE = TTLCache(max_entries=16, ttl_seconds=3600)


def folder():
    """Where the maps of the open results database lie."""
    configured = os.getenv("OA_MAP_DIR")
    return Path(configured) if configured else Path(settings.ANALYSIS_DB_PATH).resolve().parent / "maps"


def key(text):
    """Comparable form of a layer id or element name: lower case, every run of other characters one underscore."""
    return _NON_ALNUM.sub("_", text.lower()).strip("_") if text else ""


def available():
    """The SVG maps of the folder, by name."""
    path = folder()
    if not path.is_dir():
        return []
    return [{"name": file.stem, "bytes": file.stat().st_size}
            for file in sorted(path.glob("*.svg")) if file.is_file() and _NAME.match(file.stem)]


def _file(name):
    if not _NAME.match(name or ""):
        return None
    base = folder().resolve()
    file = (base / f"{name}.svg").resolve()
    return file if file.parent == base and file.is_file() else None


def _stat(file):
    stat = file.stat()
    return str(file), stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size


def file_revision(name):
    file = _file(name)
    if file is None:
        return None
    revision = _stat(file)
    if revision[-1] > MAX_BYTES:
        raise ValueError(f"The map {name} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    return revision


def mapping_file(name):
    """The optional mapping CSV of a map: `<name>.mapping.csv` in the map folder; None when there is none."""
    if not _NAME.match(name or ""):
        return None
    base = folder().resolve()
    file = (base / f"{name}{MAPPING_SUFFIX}").resolve()
    return file if file.parent == base and file.is_file() else None


def cgmes_file(name):
    """The mRIDs beside a map generated from CGMES; None for every other map."""
    from app.simulation.cgmes_map import SUFFIX
    file = _file(name)
    beside = file and file.with_name(file.stem + SUFFIX)
    return beside if beside and beside.is_file() else None


def match_revision(db, name, analysis):
    """What a match depends on: the SVG, its optional mapping CSV (added, changed or removed at any time), the
    stored links and the analysis. Checked on every request, so a new CSV needs no restart."""
    file = file_revision(name)
    if file is None:
        return None
    beside = tuple(found and _stat(found) for found in (mapping_file(name), cgmes_file(name)))
    if db is None:  # no results database: the drawing and the files beside it alone
        return file, beside, None, None
    return file, beside, database_revision(db), across.resolve_analysis(db, analysis)


def read(name):
    """The SVG text of one map; None when there is no such map. Raises ValueError for an unusable file."""
    file = _file(name)
    if file is None:
        return None
    if file.stat().st_size > MAX_BYTES:
        raise ValueError(f"The map {name} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    return file.read_text(encoding="utf-8")


def parse(svg):
    """The root of an SVG text. Figma writes no DTD; refusing one rules out entity expansion and external entities."""
    if re.search(r"<!(DOCTYPE|ENTITY)", svg, re.IGNORECASE):
        raise ValueError("The map declares a DOCTYPE or entities; export it from Figma again.")
    try:
        return ET.fromstring(svg)
    except ET.ParseError as error:
        raise ValueError(f"The map is not valid SVG: {error}") from None


def scan_layers(svg):
    """(objects, duplicated): nested UUID objects in drawing order plus the named objects of legacy maps, and the
    UUIDs that occur more than once. A drawing without either is a valid map with no objects to assign."""
    root = parse(svg)
    uuids = []
    seen = set()
    duplicated = []
    groups = {}
    pending = [root]
    while pending:
        node = pending.pop()
        if node.tag.rsplit("}", 1)[-1] in {"defs", "mask", "clipPath", "symbol", "pattern"}:
            continue
        layer = node.get("id", "")
        if _FIGMA_ID.fullmatch(layer):
            if layer in seen:
                if layer not in duplicated:
                    duplicated.append(layer)
            else:
                seen.add(layer)
                uuids.append(layer)
        elif layer and key(layer) in (ELEMENTS_GROUP, "generators"):
            groups.setdefault(key(layer), node)
        pending.extend(reversed(node))

    legacy = []
    for name in (ELEMENTS_GROUP, "generators"):
        for node in groups.get(name, ()):
            layer = node.get("id")
            if layer and (not uuids or not any(part.get("id") in seen for part in node.iter())):
                legacy.append(layer)
    return legacy + uuids, duplicated


def element_layers(svg):
    """The assignable objects of a map (see scan_layers); a UUID used twice is refused."""
    layers, duplicated = scan_layers(svg)
    if duplicated:
        raise ValueError(f"Doppelte Figma-ID im SVG: {duplicated[0]}")
    return layers


def _elements(db, analysis):
    if db is None or analysis is None or analysis == across.UNASSIGNED:
        return []
    return db.execute("SELECT element_id, name, class_name, grid, path, nominal_kv, mrid FROM elements "
                      "WHERE assessment_id = ?", (analysis,)).fetchall()


# -- Mapping CSV -----------------------------------------------------------------------------------------------
#
# One format for the optional `<map>.mapping.csv` in the map folder and for the import in the dashboard:
# UTF-8 (with or without BOM), comma or semicolon, a header with figma_id and element_id (any order and case,
# further columns ignored). Blank lines are skipped; a line without element_id makes no statement.
#
# Only the mapping CSV assigns (user decision 2026-11-22): a map object is assigned when a valid line of
# `<map>.mapping.csv` names it. A line is valid when its Figma ID is an object of the drawing (used once), its
# element_id an element of the analysis, and no other line gives the same Figma ID another element_id. Invalid lines
# are reported and apply nothing; nothing is guessed. Several Figma objects may name the same element. Links stored
# in map_element_links by earlier dashboard imports and the PowerFactory names of legacy layers are only offered as
# suggestions in the downloadable template, never applied.

ISSUE_KINDS = ("malformed", "unknown_figma", "unknown_element", "conflicting", "duplicate")


def mapping_lines(content):
    """(line number, figma_id, element_id) per non-blank line; figma_id None for a line too short to hold both.
    Raises ValueError for a file without the two columns or not readable as CSV."""
    text = content.lstrip("\ufeff")
    first = text.split("\n", 1)[0]
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=";" if ";" in first else ",", strict=True)
    try:
        header = [cell.strip().lower() for cell in next(reader, [])]
        if "figma_id" not in header or "element_id" not in header:
            raise ValueError("Erwartete CSV-Spalten: figma_id,element_id")
        source, target = header.index("figma_id"), header.index("element_id")
        rows = []
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(row) <= max(source, target):
                rows.append((reader.line_num, None, None))
            else:
                rows.append((reader.line_num, row[source].strip(), row[target].strip()))
        return rows
    except csv.Error as error:
        raise ValueError(f"CSV nicht lesbar (Zeile {reader.line_num}): {error}") from None


def check_mapping(lines, layers, targets):
    """Sort mapping lines into what may be applied ({figma_id: element_id}) and every problem.

    `layers` are the assignable objects of the drawing, `targets` the element ids of the analysis, or None when
    no analysis is open: then nothing can be verified and nothing is applied (`unverified` counts the lines).
    """
    issues = {kind: [] for kind in ISSUE_KINDS}
    empty = 0
    by_layer = {}
    for line, layer, target in lines:
        if layer is None or (not layer and target):
            issues["malformed"].append({"line": line})
        elif not layer:
            continue
        elif layer not in layers:
            issues["unknown_figma"].append({"line": line, "figma_id": layer})
        elif not target:
            empty += 1
        elif targets is not None and target not in targets:
            issues["unknown_element"].append({"line": line, "figma_id": layer, "element_id": target})
        else:
            by_layer.setdefault(layer, []).append((line, target))
    applied = {}
    for layer, entries in by_layer.items():
        distinct = sorted({target for _line, target in entries})
        lines_of = [line for line, _target in entries]
        if len(distinct) > 1:
            issues["conflicting"].append({"figma_id": layer, "lines": lines_of, "element_ids": distinct})
            continue
        if len(entries) > 1:
            issues["duplicate"].append({"figma_id": layer, "lines": lines_of, "element_id": distinct[0]})
        applied[layer] = distinct[0]
    unverified = len(applied) if targets is None else 0
    return ({} if targets is None else applied), empty, issues, unverified


def _describe(issues):
    """German summary of the problems of an import (empty when there are none)."""
    texts = {
        "malformed": lambda i: f"Zeile {i['line']}: zu wenige Spalten oder Figma-ID fehlt",
        "unknown_figma": lambda i: f"Zeile {i['line']}: unbekannte Figma-ID {i['figma_id']}",
        "unknown_element": lambda i: f"Zeile {i['line']}: unbekannte element_id {i['element_id']} für {i['figma_id']}",
        "conflicting": lambda i: f"Zeilen {', '.join(map(str, i['lines']))}: widersprüchliche Ziele für {i['figma_id']}",
        "duplicate": lambda i: f"Zeilen {', '.join(map(str, i['lines']))}: doppelte Figma-ID {i['figma_id']}",
    }
    found = [texts[kind](item) for kind in ISSUE_KINDS for item in issues[kind]]
    if not found:
        return ""
    shown = "; ".join(found[:10])
    return f"{len(found)} Fehler: {shown}" + (f" … (+{len(found) - 10})" if len(found) > 10 else "")


def _targets(db, analysis):
    if db is None or analysis is None or analysis == across.UNASSIGNED:
        return None
    return {r[0] for r in db.execute("SELECT element_id FROM elements WHERE assessment_id=?", (analysis,))}


def _file_mapping(name, layers, targets):
    """The map's mapping CSV, checked: (report, {figma_id: element_id} to apply)."""
    file = mapping_file(name)
    report = {"file": f"{name}{MAPPING_SUFFIX}", "state": "absent", "error": None, "lines": 0, "empty": 0,
              "applied": 0, "unverified": 0, "issues": {kind: [] for kind in ISSUE_KINDS}}
    if file is None:
        return report, {}
    try:
        lines = mapping_lines(file.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        report.update(state="invalid", error="Die Datei ist nicht UTF-8-kodiert.")
        return report, {}
    except (OSError, ValueError) as error:
        report.update(state="invalid", error=str(error))
        return report, {}
    applied, empty, issues, unverified = check_mapping(lines, layers, targets)
    report.update(state="read", lines=len(lines), empty=empty, applied=len(applied), unverified=unverified, issues=issues)
    return report, applied


def _by_mrid(name, layers, elements):
    """Assign a map generated from CGMES by mRID: (report, {layer: element_id}); (None, {}) for every other map.

    Only an mRID that exactly one element of the analysis carries assigns; nothing is guessed from names."""
    from app.simulation import cgmes_map
    file = cgmes_file(name)
    if file is None:
        return None, {}
    drawn = {layer: ids for layer, ids in cgmes_map.read_links(file).items() if layer in layers}
    holders = {}
    for row in elements:
        if row[6]:
            holders.setdefault(cgmes_map.plain_id(row[6]), []).append(row[0])
    found, ambiguous = {}, set()
    for layer, ids in drawn.items():
        for identifier in ids:
            holding = holders.get(identifier, ())
            if len(holding) == 1:
                found[layer] = holding[0]
                break
            if holding:
                ambiguous.add(identifier)
    return {"objects": len(drawn), "linked": len(found), "ambiguous": len(ambiguous),
            "elements_without_mrid": sum(not row[6] for row in elements)}, found


def match(db, name, analysis=None, *, revision=None):
    """Which layer of the map shows which element of the analysis, and what is left over on either side (cached).

    `elements` lists the matched elements once ([id, name, grid, nominal kV, class]); `layers` gives every matched
    layer the index of its element there, the order in which `values` sends its numbers. `mapping` reports the
    mapping CSV and the stored links. None when the map does not exist. Raises ValueError for a file that is not
    usable SVG.
    """
    revision = revision or match_revision(db, name, analysis)
    if revision is None:
        return None
    return _MATCH_CACHE.get_or_compute(revision, lambda: _match(db, name, revision[-1]))


def _match(db, name, analysis):
    svg = read(name)
    if svg is None:
        raise FileNotFoundError(name)
    found, duplicated = scan_layers(svg)
    # A UUID drawn twice cannot say which drawing is meant: it stays visible but is never assigned.
    layers = [layer for layer in found if layer not in set(duplicated)]
    elements = _elements(db, analysis)
    by_id = {r[0]: r for r in elements}
    targets = _targets(db, analysis)
    file_report, assigned = _file_mapping(name, set(layers), targets)
    cgmes_report, by_mrid = _by_mrid(name, set(layers), elements)
    matched = {**by_mrid, **assigned}
    stored = 0 if db is None else db.execute("SELECT COUNT(*) FROM map_element_links WHERE map_id=?", (name,)).fetchone()[0]
    unmatched = [layer for layer in layers if layer not in matched]
    shown = set(matched.values())
    missing_rows = sorted((r for r in elements if r[0] not in shown), key=lambda r: (r[3] or "", r[1]))
    missing = [{"element_id": r[0], "name": r[1], "class_name": r[2], "grid": r[3]}
               for r in missing_rows[:LIST_LIMIT]]
    ordered = [layer for layer in layers if layer in matched]  # drawing order
    order = list(dict.fromkeys(matched[layer] for layer in ordered))
    index = {element_id: i for i, element_id in enumerate(order)}
    return {
        "map": name,
        "analysis": analysis,
        "uuid_layers": sum(1 for layer in layers if _FIGMA_ID.fullmatch(layer)),
        "elements": [[e, by_id[e][1], by_id[e][3], by_id[e][5], by_id[e][2]] for e in order],
        "layers": {layer: index[matched[layer]] for layer in ordered},
        "counts": {"layers": len(layers), "matched": len(matched), "elements": len(elements),
                   "elements_without_layer": len(missing_rows)},
        "unmatched_layers": unmatched,
        "duplicate_layers": duplicated,
        "elements_without_layer": missing,
        "mapping": {
            # False without an open analysis: element ids cannot be checked, so nothing is assigned.
            "verifiable": targets is not None,
            "database": db is not None,
            "file": file_report,
            # Only for a map generated from CGMES: how many drawn objects found their element by mRID.
            "cgmes": cgmes_report,
            # Links of earlier dashboard imports: no longer applied, offered in the template.
            "stored": stored,
        },
    }


def name_suggestions(layers, elements):
    """Legacy layers (PowerFactory names under Elements/Generators) whose name, "grid name" or path names exactly one
    element: {layer: element_id}. Only a suggestion for the template; never applied by itself."""
    by_key, ambiguous = {}, object()
    for row in elements:
        for candidate in (key(row[1]), key(f"{row[3]} {row[1]}"), key(row[4])):
            if candidate and by_key.setdefault(candidate, row[0]) != row[0]:
                by_key[candidate] = ambiguous
    suggestions = {}
    for layer in layers:
        if _FIGMA_ID.fullmatch(layer):
            continue
        found = by_key.get(key(layer))
        if found is None and (stem := _REPEATED.match(layer)):
            found = by_key.get(key(stem.group(1)))  # a repeated layer name: Figma appended _2, _3 …
        if found is not None and found is not ambiguous:
            suggestions[layer] = found
    return suggestions


def mapping_rows(db, name, analysis, *, catalogue=False):
    svg = read(name)
    if svg is None:
        raise FileNotFoundError(name)
    if catalogue:
        yield ("element_id", "name", "grid", "class_name", "path")
        yield from db.execute("SELECT element_id,name,grid,class_name,path FROM elements "
                              "WHERE assessment_id=? ORDER BY grid,name,element_id", (analysis,))
        return
    # The template: every assignable object. Filled with the assignment in force (the CSV); otherwise, as a suggestion
    # to review, the link of an earlier dashboard import or the matching PowerFactory name of a legacy layer.
    found, duplicated = scan_layers(svg)
    layers = [layer for layer in found if layer not in set(duplicated)]
    result = match(db, name, analysis)
    in_force = {layer: result["elements"][i][0] for layer, i in result["layers"].items()}
    targets = _targets(db, analysis) or set()
    stored = {layer: target for layer, target in db.execute(
        "SELECT figma_id, element_id FROM map_element_links WHERE map_id=?", (name,)) if target in targets}
    named = name_suggestions(layers, _elements(db, analysis))
    yield ("figma_id", "element_id")
    for layer in layers:
        yield layer, in_force.get(layer) or stored.get(layer) or named.get(layer, "")


def write_mapping(name, links, directory=None):
    """Write `<name>.mapping.csv` ({figma_id: element_id}) atomically into the map folder (or `directory`): a reader
    sees the old file or the new one."""
    if not _NAME.match(name or ""):
        raise ValueError("Invalid map name.")
    target = Path(directory or folder()).resolve() / f"{name}{MAPPING_SUFFIX}"
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("figma_id", "element_id"))
    writer.writerows(links.items())
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    temporary.write_text(output.getvalue(), encoding="utf-8", newline="")
    os.replace(temporary, target)


def write_name_mapping(db, svg_path, analysis=None):
    """For generated example and demo maps, whose layer names are the PowerFactory names by construction: write
    `<map>.mapping.csv` beside the SVG from those names (analysis default: the newest). Returns the number of links."""
    svg_path = Path(svg_path)
    links = name_suggestions(element_layers(svg_path.read_text(encoding="utf-8")),
                             _elements(db, across.resolve_analysis(db, analysis)))
    write_mapping(svg_path.stem, links, svg_path.parent)
    return len(links)


def import_mapping(db, name, analysis, content):
    """Merge the assignments of an uploaded CSV into `<name>.mapping.csv`, all or nothing: any problem in the upload or
    in the existing file rejects the import and leaves the file as it was. A line without element_id keeps the
    current assignment of its object."""
    svg = read(name)
    if svg is None:
        raise FileNotFoundError(name)
    found, duplicated = scan_layers(svg)
    layers = set(found) - set(duplicated)
    targets = _targets(db, analysis)
    if targets is None:
        raise ValueError("Keine Analyse gewählt: element_ids lassen sich nicht prüfen.")
    rows, _empty, issues, _unverified = check_mapping(mapping_lines(content), layers, targets)
    problems = _describe(issues)
    if problems:
        raise ValueError(f"Import verworfen, Zuordnungsdatei unverändert. {problems}")
    if not rows:
        raise ValueError("Die CSV enthält keine Zuordnungen.")
    current, existing = _file_mapping(name, layers, targets)
    if current["state"] == "invalid" or _describe(current["issues"]):
        raise ValueError(f"Import verworfen: die vorhandene {current['file']} enthält Fehler und wird nicht "
                         "überschrieben. Bitte zuerst die Datei korrigieren (Zuordnungsprobleme über der Karte).")
    merged = {**existing, **rows}
    write_mapping(name, {layer: merged[layer] for layer in found if layer in merged})
    return len(rows)


_LAYOUT_CACHE = TTLCache(max_entries=16, ttl_seconds=3600)
_REFERENCE_IDS = TTLCache(max_entries=16, ttl_seconds=3600)
_NUMERIC_BLOCKS = TTLCache(max_entries=32, ttl_seconds=900, max_bytes=64*1024*1024,
                         size_of=lambda table: table.nbytes)
_PLAN_MASKS = TTLCache(max_entries=64, ttl_seconds=900, max_bytes=8*1024*1024,
                      size_of=lambda result: 256+sum(128+mask.nbytes for _a,_b,mask in result[0]))
_CLOCKS = TTLCache(max_entries=32, ttl_seconds=900)
METRICS = ("loading", "voltage", "active_power")
MAX_BLOCK_CELLS = 1_200_000


@dataclass
class MapLayout:
    match: dict
    token: str
    metrics: list
    lower: list
    upper: list
    series_ids: list


def _layout(store, matched, run_id):
    """Choose the displayed series and its limits once, in map order."""
    def compute():
        by_element = {}
        # Two reads instead of a LEFT JOIN: SQLite builds the whole view element_limits for one (analysis/metadata.py).
        limits = metadata.limits(store.db, run_id)
        for series, element, metric in store.db.execute(
            "SELECT id, element_id, metric_id FROM analysis_series WHERE run_id=? AND metric_id IN (?,?,?)",
            (run_id, *METRICS),
        ):
            priority = METRICS.index(metric)
            if element not in by_element or priority < by_element[element][0]:
                lower, upper = limits.get((element, metric), (None, None))
                by_element[element] = (priority, series, lower, upper)
        rows = [by_element.get(element[0], (None, None, None, None)) for element in matched["elements"]]
        return MapLayout(matched, uuid4().hex, [r[0] for r in rows], [r[2] for r in rows],
                         [r[3] for r in rows], [r[1] for r in rows])

    # The layout holds a reference to its match so its identity cannot be recycled.
    return _LAYOUT_CACHE.get_or_compute((store.path, id(matched), run_id), compute)


def _sample_column(db, run_id, t, series_ids):
    samples = samples_at(db, run_id, t, [sid for sid in series_ids if sid is not None])
    return [round(value, 4) if (value := samples.get(sid)) is not None else None for sid in series_ids]


def _reference_column(db, run_id, t, layout):
    if run_id is None:
        return [None] * len(layout.series_ids)

    def resolve_ids():
        series = {(element, metric): sid for element, metric, sid in db.execute(
            "SELECT element_id,metric_id,id FROM analysis_series WHERE run_id=? AND metric_id IN (?,?,?)",
            (run_id, *METRICS))}
        return [series.get((element[0], METRICS[metric])) if metric is not None else None
                for element, metric in zip(layout.match["elements"], layout.metrics)]

    ids = _REFERENCE_IDS.get_or_compute((layout.token, run_id), resolve_ids)
    return _sample_column(db, run_id, t, ids)


class NoTimeSeries(LookupError):
    """The scenario exists but has no QDS OUTAGE run (n-1 only): there are no map values at any time."""


def values(store, name, scenario_id, t, *, display=False, known_layout=None):
    """All values by default. The renderer requests scenario samples and reuses a matching layout."""
    row, runs = timepoint._scenario(store, scenario_id)
    if row is None:
        if store.db.execute("SELECT 1 FROM scenarios WHERE id=?", (scenario_id,)).fetchone() is not None:
            raise NoTimeSeries(scenario_id)
        return None
    matched = match(store.db, name, row["analysis_id"])
    if matched is None:
        return None
    _ids, chosen, windows, _equipment = across._outage_context(store, row)
    off = across.off_windows(chosen)
    off_now = {r[0] for r in _elements(store.db, row["analysis_id"]) if across.is_off(off, r[1], r[4], t)}
    in_window = any(start <= t <= end for start, end in windows)
    layout = _layout(store, matched, runs["OUTAGE"])
    result = {"scenario_id": scenario_id, "t": t, "in_window": in_window, "states_version": states.STATES_VERSION,
              "v": _sample_column(store.db, runs["OUTAGE"], t, layout.series_ids),
              "off": [i for i, e in enumerate(matched["elements"]) if e[0] in off_now]}
    if not display or known_layout != layout.token:
        result.update(m=layout.metrics, lo=layout.lower, up=layout.upper)
    if display:
        result["layout"] = layout.token
    else:
        result["r"] = _reference_column(store.db, runs.get("REF"), t, layout)
    return result


def block(store, name, scenario_id, t, *, steps=12, known_layout=None):
    """Exact native values in bounded study-time blocks, in the match's element order.

    A compact numeric key aligns Arrow columns; no Python object is allocated per numeric cell.
    Planned switching is a separate flag, never evidence of the actual electrical state.
    """
    import pyarrow as pa
    import pyarrow.compute as pc
    from app.simulation.chart_data import run_clock

    started = perf_counter()
    phases = {'metadata': 0.0, 'query': 0.0, 'mapping': 0.0, 'serialization': 0.0}
    if not 1 <= steps <= 24:
        raise ValueError('A map block must contain between 1 and 24 study times.')
    scenario, runs = timepoint._scenario(store, scenario_id)
    if scenario is None:
        if store.db.execute('SELECT 1 FROM scenarios WHERE id=?', (scenario_id,)).fetchone():
            raise NoTimeSeries(scenario_id)
        return None
    matched = match(store.db, name, scenario['analysis_id'])
    if matched is None:
        return None
    revision = database_revision(store.db)
    run = runs['OUTAGE']
    layout = _layout(store, matched, run)
    file = raw_values.file_of(store.db, store.path, run)
    identity = _stat(file) if file else None
    size = len(layout.series_ids)
    if size > MAX_BLOCK_CELLS:
        raise ValueError('This map exceeds the block cell limit.')
    steps = min(steps, max(1, MAX_BLOCK_CELLS // max(1, size)))
    clock = _CLOCKS.get_or_compute((revision, identity, run), lambda: [row[1] for row in run_clock(store, run)[0]])
    position = bisect_left(clock, t)
    if position < len(clock) and clock[position] == t:
        start = position // steps * steps
        stamps = clock[start:start+steps]
        next_t = clock[start+steps] if start+steps < len(clock) else None
    else:
        stamps, next_t = [t], None  # arbitrary jumps never silently snap to a calculated hour
    key = (revision, identity, layout.token, tuple(stamps))

    phases['metadata'] = (perf_counter()-started)*1000
    def read():
        began = perf_counter()
        source = raw_values.numeric_block(store.db, run, stamps, layout.series_ids)
        phases['query'] = (perf_counter()-began)*1000
        began = perf_counter()
        ids = pc.unique(pa.array([sid for sid in layout.series_ids if sid is not None], pa.int64()))
        time_ids = pa.array(stamps, pa.int64())
        source_keys = pc.add(pc.multiply(pc.index_in(source['series_id'], value_set=ids), len(stamps)),
                             pc.index_in(source['t'], value_set=time_ids))
        mapped = pc.multiply(pc.index_in(pa.array(layout.series_ids, pa.int64()), value_set=ids), len(stamps))
        lookup = pa.concat_arrays([pc.add(mapped,index) for index in range(len(stamps))])
        indices = pc.index_in(lookup, value_set=source_keys)
        column = pc.take(source['value'],indices).combine_chunks()
        status = pc.fill_null(pc.if_else(pc.is_finite(column),0,1),1)
        status = pc.if_else(pc.is_null(lookup),2,status)
        if len(stamps)==1 and stamps[0] not in clock:
            status = pa.repeat(pa.scalar(3,pa.int64()),size)
        result = pa.table({'v':column,'q':pc.cast(status,pa.uint8())})
        phases['mapping'] = (perf_counter()-began)*1000
        return result

    values = _NUMERIC_BLOCKS.get_or_compute(key, read)
    state_started = perf_counter()
    def planning_masks():
        _ids, chosen, _windows, _equipment = across._outage_context(store, scenario)
        # Local PowerFactory paths identify equipment only within this analysis.
        # Repeated names never reconcile assets or assign switching flags.
        by_path = {}
        for element_id,path in store.db.execute('SELECT element_id,path FROM elements WHERE assessment_id=?',(scenario['analysis_id'],)):
            by_path.setdefault(path,[]).append(element_id)
        plans, unresolved = [], 0
        for outage in chosen:
            paths = outage.get('equipment_paths') or []
            ids = {by_path[path][0] for path in paths if len(by_path.get(path,[]))==1}
            a,b = outage.get('start'),outage.get('end')
            if not paths or len(ids)!=len(set(paths)) or a is None or b is None:
                unresolved += 1
            if a is not None and b is not None:
                plans.append((a,b,pa.array([int(element[0] in ids) for element in matched['elements']],pa.uint8())))
        return plans, unresolved

    plans, unresolved = _PLAN_MASKS.get_or_compute((revision,scenario_id,layout.token),planning_masks)
    zeros = pa.repeat(pa.scalar(0, pa.uint8()), size)
    planned_columns = []
    for stamp in stamps:
        flags = zeros
        for a,b,mask in plans:
            if a <= stamp <= b:
                flags = pc.bit_wise_or(flags,mask)
        planned_columns.append(flags)
    buffers = {'t': pa.array(stamps, pa.int64()), 'v': values['v'], 'q': values['q'],
               'planned': pa.concat_arrays(planned_columns)}
    meta = dict(kind='map_block', layout=layout.token, scenario_id=scenario_id, analysis=scenario['analysis_id'],
                run_id=run, elements=size, steps=len(stamps), next_t=next_t, states_version=states.STATES_VERSION,
                order='time,element', time_unit='epoch_seconds_utc',
                quality=list(states.MAP_QUALITY), quality_version=states.MAP_QUALITY_VERSION,
                planned_state='planned_switching_only', planned_coverage='partial' if unresolved else 'complete',
                unresolved_planned_outages=unresolved, terminal_side=None, electrical_state='unknown_in_legacy_results')
    if known_layout != layout.token:
        units = dict(store.db.execute('SELECT id,unit FROM analysis_metrics WHERE run_id=?', (run,)))
        meta['metrics'] = [dict(id=metric, quantity=metric, unit=units.get(metric)) for metric in METRICS]
        meta['sides'] = []  # historical series have no verified terminal-side dimension
        buffers.update(m=pa.array(layout.metrics, pa.int32()), lo=pa.array(layout.lower, pa.float64()),
                       up=pa.array(layout.upper, pa.float64()))
    phases['state_flags'] = (perf_counter()-state_started)*1000
    began = perf_counter()
    body = columnar.encode(meta, buffers)
    phases['serialization'] = (perf_counter()-began)*1000
    return body, {**meta, 'timings': phases}
