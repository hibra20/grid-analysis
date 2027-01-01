"""Read-only check of a CGMES data set: what is in it, and whether a network map can be made from it,
on a geographic map ("geo") or freely arranged ("graph").

A data set is several files, called profiles (EQ, TP, SSH, SV, GL, DL …), as XML or in ZIP
archives. Deliveries differ in what they contain. So the check looks at the objects, not at the
file names or the header: a GL file without a position for the stations does not help a map.

Written for CGMES 2.4.15 (CIM 16) and 3.0 (CIM 100). See docs/CGMES.md.
"""

from __future__ import annotations

import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, BinaryIO, Iterable, Optional

from defusedxml.ElementTree import iterparse

from .excel import PlanError
from .model import Issue
from .progress import log, step

VIEWS = ("geo", "graph")
_VIEW_NAMES = {"geo": "Geographic map", "graph": "Free arrangement"}

_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
_PROFILE = re.compile(r"/CIM/([A-Za-z]+?)(?:-EU)?/\d")
_PROFILES = {
    "EquipmentCore": "EQ", "CoreEquipment": "EQ", "EquipmentOperation": "EQ", "Operation": "EQ",
    "EquipmentShortCircuit": "EQ", "ShortCircuit": "EQ",
    "EquipmentBoundary": "EQ_BD", "EquipmentBoundaryOperation": "EQ_BD", "TopologyBoundary": "TP_BD",
    "Topology": "TP", "SteadyStateHypothesis": "SSH", "StateVariables": "SV",
    "GeographicalLocation": "GL", "DiagramLayout": "DL", "Dynamics": "DY",
}
_ARCHIVES = 3  # archives inside archives; a real delivery has one or two levels
_WGS84 = re.compile(r"(EPSG:[\d.]*:4326|CRS84)$", re.IGNORECASE)
# what is described by its own entry: two entries with one id are two versions of the same thing
_DESCRIBED = {"Substation", "VoltageLevel", "ACLineSegment", "PowerTransformer"}


@dataclass
class File:
    name: str
    kind: str = "unknown"  # cgmes, excel, unknown
    profiles: list[str] = field(default_factory=list)
    version: Optional[str] = None
    detail: str = ""
    state: str = "passed"


@dataclass
class Thing:
    kind: str
    name: str
    file: str
    facts: dict[str, str] = field(default_factory=dict)  # see _FACTS


@dataclass
class DataSet:
    files: list[File] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)  # they concern every view
    things: dict[str, Thing] = field(default_factory=dict)
    links: dict[str, dict[str, str]] = field(default_factory=lambda: defaultdict(dict))  # attribute → from → to
    models: dict[str, str] = field(default_factory=dict)  # model id → file
    depends: list[tuple[str, str]] = field(default_factory=list)
    crs: dict[str, str] = field(default_factory=dict)
    points: Counter = field(default_factory=Counter)  # location → positions
    unusable: Counter = field(default_factory=Counter)  # location → positions that are no longitude and latitude
    excel: list[str] = field(default_factory=list)
    lists: Optional[Any] = None  # the equipment list of the generator, if one is wanted
    objects: Optional[dict[str, dict[str, str]]] = None  # everything the generator reads, if it is wanted
    authorities: dict[str, str] = field(default_factory=dict)  # file → who issued it
    scenarios: dict[str, str] = field(default_factory=dict)
    refers: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # file → objects it adds to or names

    def of(self, kind: str) -> list[str]:
        return [i for i, thing in self.things.items() if thing.kind == kind]

    def problem(self, severity: str, file: str, message: str, **more) -> None:
        self.issues.append(Issue(severity=severity, sheet=file, message=message, **more))


# the references that are followed; everything else in the files is left alone
_LINKS = {
    "Terminal.ConductingEquipment", "Terminal.ConnectivityNode", "Terminal.TopologicalNode",
    "ConnectivityNode.ConnectivityNodeContainer", "TopologicalNode.ConnectivityNodeContainer",
    "VoltageLevel.Substation", "VoltageLevel.BaseVoltage", "Bay.VoltageLevel",
    "ConductingEquipment.BaseVoltage", "Location.PowerSystemResources", "Location.CoordinateSystem",
    "Equipment.EquipmentContainer", "Substation.Region", "PowerTransformerEnd.PowerTransformer", "TransformerEnd.BaseVoltage",
    "OperationalLimitSet.Equipment", "OperationalLimitSet.Terminal", "OperationalLimit.OperationalLimitSet",
    "OperationalLimit.OperationalLimitType", "OperationalLimitType.limitType", "OperationalLimitType.kind",
}
# the values that are kept, for the master data
_FACTS = {
    "IdentifiedObject.shortName", "IdentifiedObject.energyIdentCodeEic", "IdentifiedObject.description",
    "BaseVoltage.nominalVoltage", "Conductor.length", "Switch.normalOpen", "ACDCTerminal.sequenceNumber",
    "PowerTransformerEnd.ratedU", "PowerTransformerEnd.ratedS", "TransformerEnd.endNumber",
    "CurrentLimit.value", "CurrentLimit.normalValue", "ApparentPowerLimit.value", "ApparentPowerLimit.normalValue",
    "OperationalLimitType.acceptableDuration",
}
# what a network is generated from
_GENERATED = {
    "BaseVoltage", "Substation", "VoltageLevel", "Bay", "Line", "ConnectivityNode", "TopologicalNode", "Terminal",
    "ACLineSegment", "SeriesCompensator", "EquivalentBranch", "DanglingLine", "PowerTransformer", "PowerTransformerEnd",
    "Location", "PositionPoint", "SynchronousMachine", "AsynchronousMachine", "EnergyConsumer", "ConformLoad",
    "NonConformLoad", "StationSupply", "LinearShuntCompensator", "NonlinearShuntCompensator",
    "NonlinearShuntCompensatorPoint", "StaticVarCompensator", "EquivalentInjection", "ExternalNetworkInjection",
    "PowerElectronicsConnection", "EnergySource", "GeneratingUnit", "ThermalGeneratingUnit", "HydroGeneratingUnit",
    "NuclearGeneratingUnit", "WindGeneratingUnit", "SolarGeneratingUnit", "CsConverter", "VsConverter",
    "DCLineSegment", "DCLine", "DCTerminal", "ACDCConverterDCTerminal", "DCNode", "DCTopologicalNode",
    "DCSwitch", "DCBreaker", "DCDisconnector", "DCBusbar", "DCSeriesDevice", "DCChopper", "DCConverterUnit",
    "BusbarSection", "SvVoltage", "PowerElectronicsWindUnit", "PhotoVoltaicUnit", "BatteryUnit",
}


_REFERS = 20_000  # enough of a file to see whether it belongs to the others


def _id(text: str) -> str:
    """The same object is "_x" where it is described and "#_x" or "urn:uuid:x" elsewhere."""
    return text.strip().removeprefix("#").removeprefix("urn:uuid:").removeprefix("_")


def _local(tag: str) -> str:
    return tag.rpartition("}")[2]


def _degrees(text: Optional[str], limit: int) -> bool:
    try:
        return abs(float(text or "")) <= limit
    except ValueError:
        return False


# --- reading -----------------------------------------------------------------------------------

def _header(data: DataSet, file: File, element) -> None:
    model = _id(element.get(f"{_RDF}about") or element.get(f"{_RDF}ID") or "")
    if model in data.models:
        data.problem("warning", file.name, "This model is already in the data set.", found=data.models[model],
                     fix="Remove one of the two files.")
    data.models[model] = file.name
    for child in element:
        name = _local(child.tag)
        if name == "Model.profile":
            uri = (child.text or "").strip()
            match = _PROFILE.search(uri)
            code = _PROFILES.get(match[1]) if match else None
            if code is None:
                data.problem("warning", file.name, "The header names a profile this program does not know.", found=uri)
            elif code not in file.profiles:
                file.profiles.append(code)
        elif name == "Model.modelingAuthoritySet":
            data.authorities[file.name] = (child.text or "").strip()
        elif name == "Model.scenarioTime":
            data.scenarios[file.name] = (child.text or "").strip()
        elif name == "Model.DependentOn":
            data.depends.append((file.name, _id(child.get(f"{_RDF}resource") or "")))


def _object(data: DataSet, file: File, element) -> None:
    kind = _local(element.tag)
    described = element.get(f"{_RDF}ID")
    identifier = _id(described or element.get(f"{_RDF}about") or "")
    values, refers = {}, data.refers[file.name]
    if described is None and len(refers) < _REFERS:
        refers.add(identifier)
    for child in element:
        name = _local(child.tag)
        target = child.get(f"{_RDF}resource")
        if target is not None and len(refers) < _REFERS:
            refers.add(_id(target))
        if target is None:
            values[name] = (child.text or "").strip()
        elif name in _LINKS:
            data.links[name][identifier] = _id(target)
        elif name == "PositionPoint.Location":
            values[name] = _id(target)
    if data.objects is not None and kind in _GENERATED:
        kept = data.objects.setdefault(identifier, {"_cls": kind, "_file": file.name})
        if described is not None:
            kept["_cls"], kept["_file"] = kind, file.name
        for child in element:
            target = child.get(f"{_RDF}resource")
            kept[_local(child.tag)] = _id(target) if target is not None else (child.text or "").strip()
    if kind == "PositionPoint":
        location = values.get("PositionPoint.Location", "")
        data.points[location] += 1
        if not (_degrees(values.get("PositionPoint.xPosition"), 180)
                and _degrees(values.get("PositionPoint.yPosition"), 90)):
            data.unusable[location] += 1
        return
    if kind == "CoordinateSystem":
        data.crs[identifier] = values.get("CoordinateSystem.crsUrn", "")
    if described is None:
        return  # adds to an object that another file describes
    before = data.things.get(identifier)
    if before and kind in _DESCRIBED:
        data.problem("warning", file.name, f"{kind} “{before.name or identifier}” is described twice.",
                     found=before.file if before.file != file.name else identifier,
                     fix="Load only one version of each EQ file.")
    data.things[identifier] = Thing(kind, values.get("IdentifiedObject.name", ""), file.name,
                                    {k: v for k, v in values.items() if k in _FACTS})


def _xml(data: DataSet, file: File, stream: BinaryIO) -> None:
    root, depth, objects = None, 0, 0
    try:
        for event, element in iterparse(stream, events=("start", "end")):
            if event == "start":
                if root is None:
                    root = element
                    if element.tag != f"{_RDF}RDF":
                        break
                depth += 1
                continue
            depth -= 1
            if depth != 1:
                continue
            name = _local(element.tag)
            if name == "FullModel":
                file.kind = "cgmes"
                _header(data, file, element)
            elif name == "DifferenceModel":
                file.kind, file.state = "cgmes", "failed"
                file.detail = "Difference model: only the changes to another model"
                data.problem("error", file.name, "This file holds only the changes to another model.",
                             found="dm:DifferenceModel", expected="md:FullModel",
                             fix="Export the complete model and add that file.")
                return
            else:
                if file.version is None:
                    version = re.search(r"cim(\d+)#", element.tag, re.IGNORECASE)
                    file.version = {"16": "CGMES 2.4.15", "100": "CGMES 3.0"}.get(
                        version[1], f"CIM {version[1]}") if version else None
                objects += 1
                if objects % 100_000 == 0:
                    log(f"{objects:,} objects so far")
                _object(data, file, element)
            root.clear()  # large files are read without ever holding them as a whole
    except Exception as error:
        file.state, file.detail = "failed", "Not readable"
        data.problem("error", file.name, "The file cannot be read as XML to its end.", found=str(error),
                     expected="a CGMES file (RDF/XML)", fix="Export or copy the file again.")
        return
    if root is None or root.tag != f"{_RDF}RDF":
        file.state, file.detail = "failed", "Not a CGMES file"
        data.problem("error", file.name, "This is an XML file, but not a CGMES file.",
                     found=f"<{_local(root.tag)}>" if root is not None else "an empty file",
                     expected="<rdf:RDF>", fix="Add the CGMES files, as XML or ZIP.")
        return
    if file.kind != "cgmes":
        file.kind, file.state = "cgmes", "warning"
        data.problem("warning", file.name, "The file has no header (md:FullModel). Its profile is unknown; "
                     "its content is used all the same.")
    file.detail = f"{objects:,} objects"


def _workbook(data: DataSet, file: File, content: bytes) -> None:
    file.kind = "excel"
    from .generator.element_list import sheets_of

    try:
        sheets = sheets_of(content)
    except PlanError as error:
        file.state, file.detail = "failed", "Not readable"
        data.issues += [i.model_copy(update={"sheet": file.name}) for i in error.issues] or [
            Issue(severity="error", sheet=file.name, message=str(error))]
        return
    file.detail = " · ".join(f"{name}: {_filled(rows):,} rows" for name, rows in sheets.items())
    data.excel.append(file.name)
    if data.lists is not None:
        notes: list = []
        data.lists.add_sheets(file.name, sheets, notes)
        for message, fix in notes:
            data.problem("warning", file.name, message, fix=fix)


def _filled(rows) -> int:
    return sum(number > 1 and any(v is not None and str(v).strip() for v in values) for number, values in rows)


def _told(file: File) -> None:
    log(" · ".join(filter(None, (" ".join(file.profiles), file.version, file.detail))), "warning" if file.state == "failed" else "")


def _read(data: DataSet, name: str, stream: BinaryIO, level: int = 0) -> None:
    start = stream.read(8)
    stream.seek(0)
    if start.startswith(b"PK"):
        try:
            with zipfile.ZipFile(stream) as archive:
                members = [m for m in archive.infolist() if not m.is_dir()
                           and not m.filename.startswith("__MACOSX/") and not m.filename.endswith(".DS_Store")]
                if any(m.filename == "[Content_Types].xml" for m in members):
                    file = File(name)
                    data.files.append(file)
                    stream.seek(0)
                    log(f"Reading {name.rsplit(' › ', 1)[-1]}")
                    _workbook(data, file, stream.read())
                    return _told(file)
                if level == _ARCHIVES:
                    raise ValueError(f"more than {_ARCHIVES} archives inside each other")
                if not members:
                    raise ValueError("the archive is empty")
                log(f"Opening {name}: {_count(len(members), 'file')}")
                for member in members:
                    with archive.open(member) as inner:
                        _read(data, f"{name} › {member.filename}", inner, level + 1)
        except Exception as error:
            data.files.append(File(name, state="failed", detail="Not readable"))
            log(f"{name}: the archive cannot be read ({error})", "warning")
            data.problem("error", name, "The archive cannot be read.", found=str(error),
                         fix="Pack it again without a password, or add the files one by one.")
        return
    file = File(name)
    data.files.append(file)
    log(f"Reading {name.rsplit(' › ', 1)[-1]}")
    if start.startswith(b"\xd0\xcf\x11\xe0") or name.lower().endswith((".xlsx", ".xls")):
        _workbook(data, file, stream.read())  # it says what is wrong with it
    else:
        _xml(data, file, stream)
    _told(file)


# --- what the views need -----------------------------------------------------------------------

@dataclass
class Requirement:
    """``state``: passed, partial, missing, or waiting while there are no files."""

    key: str
    label: str
    need: str  # required, optional
    purpose: str
    source: str
    state: str = "waiting"
    detail: str = ""
    fix: Optional[str] = None
    issues: list[Issue] = field(default_factory=list)

    def set(self, state: str, detail: str, fix: Optional[str] = None) -> None:
        self.state, self.detail, self.fix = state, detail, fix


def _requirements(view: str) -> list[Requirement]:
    geo = view == "geo"
    return [r for r in (
        Requirement("equipment", "Stations and lines", "required", "The nodes and edges of the network", "EQ or Excel"),
        Requirement("connections", "Connections", "required", "Which line ends at which station",
                    "EQ, EQ + TP or Excel"),
        geo and Requirement("positions", "Station positions", "required", "Where a station stands on the map", "GL or Excel"),
        geo and Requirement("crs", "Coordinate system", "required", "Longitude and latitude (WGS 84)", "GL or Excel"),
        Requirement("voltages", "Voltage levels", "optional", "Colours and filters by voltage", "EQ + EQ_BD or Excel"),
        geo and Requirement("routes", "Line routes", "optional", "Real routes; otherwise estimated, around other stations", "GL"),
        Requirement("excel", "Equipment list", "optional", "Names, operators and coordinates from Excel", "XLSX"),
    ) if r]


def _count(number: int, one: str, many: Optional[str] = None) -> str:
    return f"{number:,} {one if number == 1 else many or one + 's'}"


def _plural(numbers: Iterable[tuple[int, str]]) -> str:
    return " · ".join(_count(n, one) for n, one in numbers)


class Network:
    """The questions the views ask, answered once for the data set."""

    def __init__(self, data: DataSet) -> None:
        self.data = data
        self.stations, self.lines = data.of("Substation"), data.of("ACLineSegment")
        self.transformers, self.levels = data.of("PowerTransformer"), data.of("VoltageLevel")
        self.located = {data.links["Location.PowerSystemResources"].get(location): location
                        for location in data.points if location}
        self.ends: dict[str, list[str]] = defaultdict(list)
        for terminal, equipment in data.links["Terminal.ConductingEquipment"].items():
            self.ends[equipment].append(terminal)

    def node(self, terminal: str) -> tuple[Optional[str], bool]:
        """The node of a line end, and whether the data set describes it."""
        nodes = [node for name in ("ConnectivityNode", "TopologicalNode")
                 if (node := self.data.links[f"Terminal.{name}"].get(terminal))]
        known = next((node for node in nodes if node in self.data.things), None)
        return known or (nodes[0] if nodes else None), known is not None

    def place(self, container: Optional[str]) -> tuple[Optional[str], Optional[str]]:
        """The voltage level and the station a container stands for: a bay, a voltage level or a station."""
        links, things = self.data.links, self.data.things
        level = links["Bay.VoltageLevel"].get(container, container)
        station = links["VoltageLevel.Substation"].get(level)
        if station is None:
            thing = things.get(container)
            return None, container if thing and thing.kind == "Substation" else None
        return level, station if station in things else None

    def level_voltage(self, level: Optional[str]) -> tuple[Optional[float], bool]:
        """(kV, whether it was read from a text) of a voltage level. Without the boundary set the
        nominal voltage is often missing, but the names tell it."""
        from .generator.names import voltage_in

        things, links = self.data.things, self.data.links
        base = links["VoltageLevel.BaseVoltage"].get(level or "")
        if (thing := things.get(base or "")) is not None:
            try:
                return float(thing.facts["BaseVoltage.nominalVoltage"]), False
            except (KeyError, ValueError):
                if found := voltage_in(thing.name)[0]:
                    return found, True
        if base in self._learned:
            return self._learned[base], True
        thing = things.get(level or "")
        if thing is None:
            return None, False
        texts = [thing.name, *(thing.facts.get(f"IdentifiedObject.{k}", "") for k in ("shortName", "description"))]
        found = max((voltage_in(text) for text in texts), key=lambda v: v[1])[0]
        if not found and (number := re.fullmatch(r"\D*(\d{2,3}(?:\.\d+)?)\D*", thing.name)):
            found = float(number[1])
        return found, bool(found)

    @cached_property
    def _learned(self) -> dict[str, float]:
        """Base voltages that are missing, from the windings of the transformers that use them."""
        rated = defaultdict(Counter)
        for end, base in self.data.links["TransformerEnd.BaseVoltage"].items():
            if base not in self.data.things and end in self.data.things:
                try:
                    rated[base][float(self.data.things[end].facts["PowerTransformerEnd.ratedU"])] += 1
                except (KeyError, ValueError):
                    pass
        return {base: values.most_common(1)[0][0] for base, values in rated.items()}

    def around(self, node: Optional[str]) -> tuple[Optional[str], Optional[str]]:
        """The voltage level and the station a node belongs to."""
        links = self.data.links
        return self.place(links["ConnectivityNode.ConnectivityNodeContainer"].get(node)
                          or links["TopologicalNode.ConnectivityNodeContainer"].get(node))

    def station(self, node: Optional[str]) -> Optional[str]:
        return self.around(node)[1]

    def _about(self, identifier: str, message: str, **more) -> Issue:
        thing = self.data.things[identifier]
        return Issue(severity="warning", sheet=thing.file, message=f"{thing.name or 'Without a name'}: {message}",
                     reference=identifier, found=more.pop("found", identifier), **more)

    def equipment(self, r: Requirement) -> None:
        counts = _plural(((len(self.stations), "station"), (len(self.lines), "line"),
                          (len(self.transformers), "transformer")))
        if self.stations and (self.lines or self.transformers):
            r.set("passed", counts)
        else:
            r.set("missing", counts, "Add the equipment profile (EQ).")

    def connections(self, r: Requirement) -> None:
        if not self.lines:
            if self.transformers and self.stations:
                return r.set("passed", "No lines in the data set, so there is nothing to connect")
            return r.set("missing", "No lines to connect", "Add the equipment profile (EQ).")
        reach, open_ended, outside = 0, [], []
        for line in self.lines:
            nodes = [self.node(terminal) for terminal in self.ends[line]]
            reach += any(known and self.station(node) for node, known in nodes)
            if sum(node is not None for node, _ in nodes) < 2:
                open_ended.append(line)
            elif not all(known for _, known in nodes):
                outside.append(line)
        if not reach:
            return r.set("missing", f"None of the {_count(len(self.lines), 'line')} can be connected to a station",
                         "Add the topology profile (TP), or export EQ with connectivity nodes (Operation).")
        r.issues += [self._about(line, "fewer than two ends are connected to a node.",
                                 fix="Add the TP profile or correct the terminals of the line.") for line in open_ended]
        r.issues += [self._about(line, "one end leads to a node that is not in the data set.",
                                 fix="Add the boundary set (EQ_BD, TP_BD) or the neighbouring network.")
                     for line in outside]
        incomplete = len(open_ended) + len(outside)
        if incomplete:
            r.set("partial", f"{len(self.lines) - incomplete:,} of {_count(len(self.lines), 'line')} connected at both ends",
                  "Add the boundary set (EQ_BD, TP_BD)." if outside else "Add the topology profile (TP).")
        else:
            r.set("passed", f"{_count(len(self.lines), 'line')} connected at both ends")

    def _routed(self, line: str) -> bool:
        location = self.located.get(line)
        return self.data.points[location] > 1 and not self.data.unusable[location]

    def positions(self, r: Requirement) -> None:
        from .generator.names import norm_key

        listed = {key for key, _ in self.data.lists.coords} if self.data.lists else set()
        own = {s for s in self.stations if s in self.located and not self.data.unusable[self.located[s]]
               or listed and norm_key(self.data.things[s].name) in listed}
        # deliveries with line routes only exist: such a station belongs at the ends of its lines
        by_line = {self.station(node) for line in self.lines if self._routed(line)
                   for node, known in map(self.node, self.ends[line]) if known} - own - {None}
        rest = [s for s in self.stations if s not in own and s not in by_line]
        detail = f"{len(own):,} of {_count(len(self.stations), 'station')} with a position"
        if by_line:
            detail += f" · {len(by_line):,} can be placed at the ends of their lines"
        if not own and not by_line:
            fix = ("Correct the coordinates in the GL file." if any(s in self.located for s in rest) else
                   "The GL file has no position for these stations. Export it with the stations." if self.data.points
                   else "Add the geographical profile (GL).")
            return r.set("missing", detail, fix + " The free arrangement works without positions.")
        for station in rest:
            broken = station in self.located
            r.issues.append(self._about(
                station, "the position is not a longitude and latitude." if broken else "the station has no position.",
                fix="Correct the coordinates in the GL file." if broken else "Add its position to the GL file."))
        if rest or by_line:
            r.set("partial", detail, f"{_count(len(rest), 'station')} cannot be put on the map. Complete the GL file."
                  if rest else "These places are approximate. Add the stations to the GL file for exact ones.")
        else:
            r.set("passed", detail)

    def crs(self, r: Requirement) -> None:
        if not self.data.points:
            if self.data.lists and self.data.lists.coords:
                return r.set("passed", "Latitude and longitude from Excel")
            return r.set("missing", "No positions, so no coordinate system", "Add the geographical profile (GL).")
        used = {self.data.links["Location.CoordinateSystem"].get(location) for location in self.data.points}
        names = {self.data.crs.get(system, "") if system else "" for system in used}
        foreign = sorted(name for name in names if name and not _WGS84.search(name))
        if foreign:
            r.set("missing", "Not WGS 84: " + ", ".join(foreign), "Export the GL file in WGS 84 (EPSG:4326).")
        elif "" in names:
            r.set("partial", "Not stated for all positions; WGS 84 is assumed",
                  "State the coordinate system in the GL file (CoordinateSystem.crsUrn).")
        else:
            r.set("passed", "WGS 84 (EPSG:4326)")

    def voltages(self, r: Requirement) -> None:
        known = {v: self.level_voltage(v) for v in self.levels}
        read, without = sum(text for _, text in known.values()), [v for v, (kv, _) in known.items() if not kv]
        detail = f"{len(self.levels) - len(without) - read:,} of {_count(len(self.levels), 'voltage level')} with a nominal voltage"
        if read:
            detail += f" · {read:,} read from names or rated values"
        if not self.levels or len(without) == len(self.levels):
            return r.set("missing", detail, "The nominal voltages are often in the boundary set (EQ_BD). Add it.")
        r.issues += [self._about(v, "the nominal voltage is not in the data set.",
                                 fix="Add the boundary set (EQ_BD).") for v in without]
        r.set("partial" if without or read else "passed", detail,
              "Add the boundary set (EQ_BD)." if without else "Add the boundary set (EQ_BD) for the exact values." if read else None)

    def routes(self, r: Requirement) -> None:
        routed = sum(map(self._routed, self.lines))
        detail = f"{routed:,} of {_count(len(self.lines), 'line')} with a route"
        r.set("missing" if not routed else "partial" if routed < len(self.lines) else "passed", detail)

    def excel(self, r: Requirement) -> None:
        listed = self.data.lists
        if not self.data.excel:
            r.set("missing", "Not added")
        elif not listed.files:
            r.set("partial", "No sheet with the column ELEMENT ID and no export of GridHorizon, so the list is not used",
                  "Name the column with the mRID of the equipment “ELEMENT ID”, or use the master data exported here as it is.")
        else:
            detail = f"{_count(len(listed.elements), 'element')} · columns: {', '.join(listed.columns)}"
            r.set("passed", detail + (f" · without {', '.join(listed.missing)}" if listed.missing else ""))


class Listed:
    """The same questions, answered from the equipment list in Excel."""

    def __init__(self, data: DataSet) -> None:
        from .generator.graph import GraphBuilder

        self.data, self.list = data, data.lists
        self.graph = GraphBuilder(self.list).build()
        self.stations = [n for n in self.graph.nodes.values() if n["kind"] == "Station"]
        self.missing = [row for row in self.graph.report_rows if row[4] == "MISSING"]
        self.lines = {l["mRID"] for l in self.graph.links if l["kind"] in ("Line", "Tie line") and l["mRID"]}

    def equipment(self, r: Requirement) -> None:
        kinds = Counter(e["type"] for e in self.list.elements)
        counts = _plural(((len({n["station"] for n in self.stations}), "station"),
                          (kinds["LINE"] + kinds["TIE"] + kinds["DCL"], "line"), (kinds["TRA"], "transformer")))
        if self.stations:
            r.set("passed", counts)
        else:
            r.set("missing", counts, "The list needs lines or transformers with their stations.")

    def connections(self, r: Requirement) -> None:
        lines = [row for row in self.missing if row[2] != "TRA"]
        total = len(self.lines) + len(lines)
        r.issues += [Issue(severity="warning", sheet=self.list.files[0], reference=row[0], found=row[0],
                           message=f"{row[3]}: the stations it connects cannot be told, so it is not drawn.",
                           fix="Fill in Station 1 and Station 2, or the UCTE code.") for row in self.missing]
        detail = f"{len(self.lines):,} of {_count(total, 'line')} connected at both ends"
        r.set("missing" if not self.lines else "partial" if lines else "passed", detail,
              "Fill in Station 1 and Station 2, or the UCTE code." if lines or not self.lines else None)

    def positions(self, r: Requirement) -> None:
        names = {n["station"] for n in self.stations}
        placed = {n["station"] for n in self.stations if "lat" in n}
        detail = f"{len(placed):,} of {_count(len(names), 'station')} with a position"
        if not placed:
            return r.set("missing", detail, "Add Latitude and Longitude to the SUB rows. The free arrangement works without positions.")
        r.set("partial" if len(placed) < len(names) else "passed", detail,
              "Stations without a position are placed near their neighbours and marked as estimated." if len(placed) < len(names) else None)

    def crs(self, r: Requirement) -> None:
        there = any("lat" in n for n in self.stations)
        r.set("passed" if there else "missing", "Latitude and longitude" + (" (the columns were swapped)" if self.list.swapped else "")
              if there else "No positions, so no coordinate system")

    def voltages(self, r: Requirement) -> None:
        with_kv = sum(e["kv"] is not None for e in self.list.elements)
        detail = f"{with_kv:,} of {_count(len(self.list.elements), 'element')} with a voltage"
        r.set("missing" if not with_kv else "partial" if with_kv < len(self.list.elements) else "passed", detail)


_BETTER = {"passed": 0, "partial": 1, "missing": 2, "waiting": 3}


def _together(r: Requirement, other: Requirement) -> None:
    """Both sources describe the network: what one of them lacks the other may have."""
    first, second = sorted((r, other), key=lambda x: _BETTER[x.state])
    r.set(first.state, f"CGMES: {r.detail} · Excel: {other.detail}", first.fix)
    r.issues += other.issues


def general(data: DataSet) -> None:
    """What is wrong with the delivery itself, whatever it is used for."""
    missing = defaultdict(list)
    for file, model in data.depends:
        if model not in data.models:
            missing[model].append(file)
    for model, files in missing.items():
        data.problem("warning", files[0], "The file builds on another model that is not in the data set.", found=model,
                     fix="Add the file with this model id"
                         + (f"; {_count(len(files), 'file')} build on it." if len(files) > 1 else "."))
    main = {f.name for f in data.files if {"EQ", "EQ_BD", "TP_BD"} & set(f.profiles)}
    for file in data.files if main else ():
        if file.kind == "cgmes" and file.profiles and file.name not in main and file.state != "failed" and data.refers[file.name] \
                and not any(i in data.things and data.things[i].file != file.name for i in data.refers[file.name]):
            data.problem("warning", file.name, "The file matches no equipment profile (EQ) of the data set, so it is not used.",
                         found=" · ".join(file.profiles), fix="Add the EQ file it belongs to, or remove it.")
    versions = sorted({f.version for f in data.files if f.version})
    if len(versions) > 1:
        data.problem("warning", "Data set", "The files come from different CGMES versions.", found=", ".join(versions),
                     fix="Use files from the same export.")


def read(files: Iterable[tuple[str, BinaryIO]], *, complete: bool = False) -> DataSet:
    """``complete`` also keeps what the generator needs."""
    from .generator.element_list import ElementList

    data = DataSet(lists=ElementList(), objects={} if complete else None)
    for name, stream in files:
        _read(data, name, stream)
    if complete:
        data.lists.adopt(data.objects)
    return data


def wgs84(data: DataSet) -> bool:
    return all(not name or _WGS84.search(name) for name in data.crs.values())


def check(files: Iterable[tuple[str, BinaryIO]]) -> dict:
    """The report on the files for every view, so that changing the view needs no new check."""
    step("files")
    data = read(files, complete=True)
    step("delivery")
    general(data)
    log(f"{_count(len(data.files), 'file')}, {_count(len(data.models), 'model')}, {_count(len(data.things), 'object')} looked at")
    for issue in data.issues:
        log(f"{issue.sheet}: {issue.message}", "warning")
    step("needs")
    answers = Network(data)
    listed = Listed(data) if data.lists.elements else None
    grid = any(f.kind == "cgmes" for f in data.files)
    views = {}
    for view in VIEWS:
        requirements, issues = _requirements(view), list(data.issues)
        for r in requirements if data.files else ():
            if r.key == "excel":
                answers.excel(r)
            elif grid or listed:
                given = [source for source in (grid and answers, listed) if hasattr(source, r.key)]
                getattr(given[0], r.key)(r) if given else r.set("missing", "Not in the list")
                if len(given) == 2:
                    other = Requirement(r.key, r.label, r.need, r.purpose, r.source)
                    getattr(listed, r.key)(other)
                    _together(r, other)
            if r.state == "missing" and r.need == "required":
                issues.insert(0, Issue(severity="error", sheet=r.label, message=f"{r.detail}.", expected=r.source, fix=r.fix))
            issues += r.issues
        errors = sum(i.severity == "error" for i in issues)
        for r in requirements if data.files else ():
            log(f"{_VIEW_NAMES[view]} · {r.label}: {r.detail or r.state}", "warning" if r.state == "missing" and r.need == "required" else "")
        views[view] = {
            "valid": bool(grid or listed) and not errors, "errors": errors, "warnings": len(issues) - errors,
            "requirements": [{k: getattr(r, k) for k in ("key", "label", "need", "purpose", "source", "state", "detail", "fix")}
                             for r in requirements],
            "issues": [i.model_dump() for i in issues],
        }
    step("forecast")
    return {"files": [vars(f) for f in data.files], "complete": bool(grid or listed), "views": views,
            "operators": _operators(data), **_forecast(data)}


def _operators(data: DataSet) -> list[dict]:
    """The operators of the equipment list, and which of them a CGMES model covers as well."""
    if not data.lists.elements:
        return []
    from .generator.cgmes_network import models
    from .generator.names import same_id

    by_id = {same_id(e["id"]): e["tso"] for e in data.lists.elements}
    covered = set()
    for model in models(data) if data.objects else ():
        votes = Counter(by_id[k] for i in model.own if (k := same_id(i)) in by_id)
        covered.add((votes.most_common(1)[0][0] if votes else model.label).upper())
    own = {e["tso"] for e in data.lists.elements if e.get("own")}  # who edits an export and adds it wants its rows, whatever CGMES covers
    return [{"tso": tso, "elements": count, "cgmes": tso.upper() in covered, "own": tso in own}
            for tso, count in sorted(Counter(e["tso"] for e in data.lists.elements).items())]


def _forecast(data: DataSet) -> dict:
    from .generator import Options
    from .generator.forecast import builders, forecast, voltages

    if not data.things and not data.lists.elements or any(i.severity == "error" for i in data.issues):
        return {"voltages": [], "forecast": []}
    made = builders(data, Options(), wgs84(data))
    levels = voltages(data, made[1])
    if levels:
        log("Voltage levels: " + ", ".join(f"{v['kv']:g} kV" for v in levels))
    rows = forecast(data, Options(), wgs84(data), made)
    for row in rows:
        log(f"{row['label']}: {row['made']:,} on the map" + (f", {row['missing']:,} missing" if row["missing"] else ""))
    return {"voltages": levels, "forecast": rows}
