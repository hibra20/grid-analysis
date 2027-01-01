from __future__ import annotations

import copy
import re
import statistics
from collections import Counter

from ..excel import PlanError, _open
from ..openpyxl_fixes import stored_rows
from . import own_tables
from .names import norm_key, number, split_station

_COLUMNS = {
    "id": ("ELEMENT ID", "ELEMENT-ID", "ELEMENTID", "mRID"),
    "tso": ("TSO",),
    "type": ("ELEMENT-TYPE", "ELEMENT TYPE"),
    "name": ("LONG-NAME", "LONG NAME", "NAME"),
    "kv": ("VOLTAGE-LEVEL", "VOLTAGE LEVEL", "highVoltageLimit"),
    "station_1": ("Station 1",),
    "station_2": ("Station 2",),
    "parent": ("Multipod",),
    "virtual": ("Map Multipod",),
    "lat": ("Latitude",),
    "lon": ("Longitude",),
    "spec": ("Specific_RegisteredResource", "UCTE", "UCTE CODE", "UCTE CODES", "UCTE-CODE", "UCTE NODES"),
    "start": ("startLifetime", "START-DATE", "VALID FROM", "startLifetime_DateAndOrTime.date"),
    "end": ("endLifetime", "END-DATE", "VALID TO", "endLifetime_DateAndOrTime.date"),
}
SHOWN = {key: names[0] for key, names in _COLUMNS.items()} | {"spec": "UCTE codes"}
_PAIR = re.compile(r"[A-Z][A-Za-z0-9_\- *+.]{7}\s[A-Z][A-Za-z0-9_\- *+.]{6,7}")
LINES = ("LINE", "TIE", "DCL")
_VOLTAGE = re.compile(r"voltage|spannung|\bkv\b", re.IGNORECASE)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _usable(memory):
    """(places, stations of the lines), without entries that are damaged."""
    def entries(key, fits):
        found = memory.get(key) if isinstance(memory, dict) else None
        return {k: v for k, v in found.items() if isinstance(v, list) and len(v) == 2 and fits(k, v)} if isinstance(found, dict) else {}

    def place(key, value):
        lat, lon = map(number, value)
        return re.fullmatch(r".+\|\d*", key) and None not in (lat, lon) and abs(lat) <= 90 and abs(lon) <= 180
    return entries("coords", place), entries("line_stations", lambda _, v: all(isinstance(s, str) and s for s in v))


def _by_content(headers, rows, taken):
    best, share = None, 0.0
    for column in range(len(headers)):
        if column in taken:
            continue
        values = [v for row in rows if column < len(row) and isinstance(v := row[column], str) and v.strip()]
        if len(values) < 1:
            continue
        hits = sum(bool(_PAIR.match(v.strip())) for v in values) / len(values)
        if hits > share:
            best, share = column, hits
    return best if share >= 0.3 else None


def _voltage_column(headers, rows, taken):
    """A column whose title speaks of a voltage and that holds mostly plain voltages in kV."""
    for column, header in enumerate(headers):
        if column not in taken and _VOLTAGE.search(header):
            values = [v for row in rows if column < len(row) and _text(v := row[column])]
            if values and sum(1 <= (number(v) or 0) <= 1500 for v in values) >= len(values) / 2:
                return column
    return None


def sheets_of(content):
    """The rows of every sheet, with the numbers Excel shows."""
    book = _open(content)
    try:
        found = {}
        for sheet in book.worksheets:
            sheet.reset_dimensions()
            found[sheet.title] = list(stored_rows(sheet))
        return found
    except PlanError:
        raise
    except Exception as error:
        raise PlanError(f"The workbook cannot be read completely: {type(error).__name__}: {error}") from error
    finally:
        book.close()


class ElementList:
    """The equipment list from Excel. Every column but ELEMENT ID may be missing."""

    def __init__(self):
        self.files, self.created, self.columns, self.missing = [], "", [], []
        self.elements, self.line_stations, self.coords = [], {}, {}
        self.element_coords, self.stations, self.virtual, self.parent_of = {}, {}, set(), {}
        self.swapped, self.duplicates, self.without_id = False, Counter(), 0
        self._ids, self.recalled, self.impossible = set(), set(), []
        self.sides, self.levels, self.codes, self.joints = {}, [], {}, set()  # only from an export of GridHorizon

    def only(self, tsos):
        """The list with the rows of these operators; positions of stations stay known."""
        wanted, found = {t.upper() for t in tsos}, copy.copy(self)
        found.elements = [e for e in self.elements if e["tso"].upper() in wanted]
        found.levels = [level for level in self.levels if level[2].upper() in wanted]
        return found

    @property
    def station_keys(self):
        return set(self.stations)

    def coord(self, name, kv):
        key = norm_key(name)
        return self.coords.get((key, kv)) or self.coords.get((key, None))

    def add_coord(self, name, kv, lat, lon):
        key = norm_key(name)
        self.coords[key, kv] = (lat, lon)
        self.coords.setdefault((key, None), (lat, lon))

    def known_names(self):
        names = set(self.stations)
        for pair in self.line_stations.values():
            names |= {norm_key(re.sub(r"\s*_\d+$", "", s)) for s in pair}
        return names

    def add(self, name, content):
        """True if the workbook has a sheet with the column ELEMENT ID, or is an export of GridHorizon."""
        return self.add_sheets(name, sheets_of(content))

    def add_sheets(self, name, sheets, notes=None):
        if self._own(sheets, [] if notes is None else notes) or any([self._sheet(rows) for rows in sheets.values()]):
            self.files.append(name)
            return True
        return False

    def _own(self, sheets, notes):
        found = own_tables.read(sheets, notes)
        if found is None:
            return False
        elements, stations, joints = found
        self.columns, self.joints = ["the tables of a GridHorizon export"], self.joints | {norm_key(j) for j in joints}
        at = {field: n for n, field in enumerate(("id", "tso", "type", "name", "kv", "station_1", "station_2", "lat", "lon"))}
        rows = [(s["id"] or f"station {key}", s["tso"], "SUB", s["name"], max(s["levels"], default=None), "", "", *(s["place"] or (None, None)))
                for key, s in ((norm_key(s["name"]), s) for s in stations) if s["id"] or s["code"] or s["levels"]]
        for e in elements:
            ends = [f"{name} _{kv:g}" if kv else name for name, kv in e["ends"][:2]] if e["type"] in ("LINE", "TIE", "DCL") else []
            rows.append((e["id"], e["tso"], e["type"], e["name"], e["kv"], *(ends if len(ends) == 2 else ("", "")), None, None))
        before = len(self.elements)
        self._rows(rows, at)
        more = {e["id"]: e for e in elements}
        for e in self.elements[before:]:
            e["own"], own = True, more.get(e["id"])
            if own is not None:
                e.update({k: own[k] for k in ("code", "values", "device", "to") if own.get(k)})
                if e["type"] == "TRA":
                    self.sides[e["id"]] = own["ends"]
        for s in stations:
            key = norm_key(s["name"])
            if s["code"]:
                self.codes.setdefault(("U", key), s["code"])
            for kv, code in s["levels"].items():
                self.levels.append((s["name"], kv, s["tso"] or "?"))
                if code:
                    self.codes.setdefault(("S", key, int(round(kv))), code)
        return True

    def _sheet(self, sheet):
        above, headers, rows = [], None, []
        wanted = {norm_key(n) for n in _COLUMNS["id"][:3]}
        for number_, values in sheet:
            if headers is None:
                cells = [_text(v) for v in values]
                if any(norm_key(c) in wanted for c in cells):
                    headers = cells
                elif number_ > 60:
                    return False
                else:
                    above += [c for c in cells if c]
            elif any(v not in (None, "") for v in values):
                rows.append(values)
        if headers is None:
            return False
        for at, text in enumerate(above):
            if text == "DATE-TIME-CREATED":
                self.created = next(iter(above[at + 2:at + 3] or above[at + 1:at + 2]), "")
        keys = [norm_key(h) for h in headers]
        at = {}
        for field, names in _COLUMNS.items():
            found = next((keys.index(norm_key(n)) for n in names if norm_key(n) in keys), None)
            if found is not None:
                at[field] = found
        if "spec" not in at:
            found = _by_content(headers, rows, set(at.values()))
            if found is not None:
                at["spec"] = found
        if "kv" not in at:
            found = _voltage_column(headers, rows, set(at.values()))
            if found is not None:
                at["kv"] = found
        self.columns = [headers[c] for c in at.values()]
        self.missing = [SHOWN[f] for f in ("tso", "type", "name", "kv", "station_1", "station_2", "spec",
                                           "lat", "lon", "parent") if f not in at]
        self._rows(rows, at)
        return True

    def _rows(self, rows, at):
        def cell(row, field):
            column = at.get(field)
            return row[column] if column is not None and column < len(row) else None

        sub = [(number(cell(r, "lat")), number(cell(r, "lon"))) for r in rows
               if _text(cell(r, "type")).upper() == "SUB"]
        both = [p for p in sub if None not in p]
        self.swapped = bool(both) and statistics.median(a for a, _ in both) < statistics.median(b for _, b in both) \
            and abs(statistics.median(b for _, b in both)) <= 90
        for row in rows:
            identifier = _text(cell(row, "id"))
            if not identifier:
                self.without_id += 1
                continue
            kind, name, kv = _text(cell(row, "type")).upper(), _text(cell(row, "name")), number(cell(row, "kv"))
            tso, parent = _text(cell(row, "tso")) or "?", _text(cell(row, "parent"))
            ends = _text(cell(row, "station_1")), _text(cell(row, "station_2"))
            if not kv and kind in ("LINE", "TIE") and all(ends):
                said = {split_station(end)[1] for end in ends}
                kv = said.pop() if len(said) == 1 else None  # both stations name the same voltage
            lat, lon = number(cell(row, "lat")), number(cell(row, "lon"))
            place = None
            if lat is not None and lon is not None:
                place = (lon, lat) if self.swapped else (lat, lon)
                if abs(place[0]) > 90 or abs(place[1]) > 180:
                    place = None
                    self.impossible.append(name or identifier)
            if identifier in self._ids:
                self.duplicates[identifier] += 1
                continue
            self._ids.add(identifier)
            spec = _text(cell(row, "spec")).replace("N/A", "").replace("\n", ";").strip(";")
            if all(ends):
                self.line_stations[identifier] = ends
            if parent:
                self.parent_of[identifier] = parent
            if kind == "SUB":
                key = norm_key(name)
                self.stations.setdefault(key, name)
                if place:
                    self.add_coord(name, int(kv) if kv else None, *place)
                if _text(cell(row, "virtual")):
                    self.virtual.add(key)
            elif place:
                self.element_coords[identifier] = place
            self.elements.append({
                "id": identifier, "name": name or identifier, "type": kind, "kv": kv or None, "tso": tso, "spec": spec,
                "parents": [parent] if parent else [], "start": _text(cell(row, "start")), "end": _text(cell(row, "end")),
            })

    def adopt(self, objects):
        """A station an export only names as the end of a line is meant to be that of the CGMES files, whatever it is called there."""
        from .reconcile import display_names

        called = {}
        for i, name in display_names(objects).items():
            for text in {norm_key(t) for t in (name, objects[i].get("IdentifiedObject.name"), objects[i].get("IdentifiedObject.description")) if t}:
                called.setdefault(text, set()).add(name)

        def full(end):
            name, kv = split_station(end)
            key = norm_key(name)
            there = called.get(key, ()) if key not in self.stations and key not in self.joints else ()
            name = next(iter(there)) if len(there) == 1 else name
            return name if kv is None else f"{name} _{kv:g}"

        for e in self.elements:
            if e.get("own") and e["id"] in self.line_stations:
                self.line_stations[e["id"]] = tuple(map(full, self.line_stations[e["id"]]))

    def remember(self, memory):
        """Fills gaps from earlier lists and returns what is known now; the newer list always wins."""
        fresh, coords = {key for key, _ in self.coords}, {}
        places, pairs = _usable(memory)
        for text, place in places.items():
            key, _, kv = text.rpartition("|")
            if key not in fresh:
                self.coords[key, int(kv) if kv else None] = tuple(place)
                self.recalled.add(key)
                coords[text] = place
        coords |= {f"{key}|{kv or ''}": list(place) for (key, kv), place in self.coords.items()}
        for identifier, pair in pairs.items():
            if identifier in self._ids:
                self.line_stations.setdefault(identifier, tuple(pair))
        return {"coords": coords, "line_stations": {**pairs, **{k: list(v) for k, v in self.line_stations.items()}}}
