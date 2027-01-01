"""Versioned criteria profiles of the dashboard's evaluation: limits, warning bands and tolerances.

Every change is saved as a new, immutable version with its time; nothing is overwritten, so a verdict can always be
traced to the version of the criteria it was formed with, and an earlier version can be made active again. The
profile lives next to the results database (`<database>.criteria.json`): it belongs to the evaluation of that data,
not to a browser. The values are those of the Limits dialog; their meaning is in frontend/src/config/.
"""

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

# Rules version of the evaluation that reads these values (raise when the meaning of a value changes).
# 2: a violation is compared with REF at every time step, with the tolerances of the calculation package.
RULES_VERSION = "2"
DEFAULTS = {
    "warning": 80.0, "overload": 100.0, "clear": 110.0, "severe": 120.0,
    "voltageLower": 0.9, "voltageUpper": 1.1, "voltageMargin": 0.01,
    "thermalReservePp": 5.0, "aggravationPp": 0.1,
}
# Defaults an earlier rules version had. A profile holds every value, also those nobody chose: such a value follows the
# default of today, a value somebody set stays.
EARLIER_DEFAULTS = {"1": {"voltageMargin": 0.02, "aggravationPp": 2.0}}
UNITS = {"warning": "%", "overload": "%", "clear": "%", "severe": "%", "voltageLower": "p.u.", "voltageUpper": "p.u.",
         "voltageMargin": "p.u.", "thermalReservePp": "pp", "aggravationPp": "pp"}
_LOCK = threading.Lock()


def path_for(database):
    return Path(str(database) + ".criteria.json")


def validate(values):
    """The complete values (defaults for missing ones) or ValueError with every problem."""
    found = dict(DEFAULTS)
    problems = []
    for key, value in (values or {}).items():
        if key not in DEFAULTS:
            problems.append("unknown criterion {!r}".format(key))
        elif not isinstance(value, (int, float)) or isinstance(value, bool) or value != value or value < 0:
            problems.append("{} must be a number of at least 0".format(key))
        else:
            found[key] = float(value)
    if not problems:
        if not found["warning"] < found["overload"] < found["clear"] < found["severe"]:
            problems.append("loading limits must rise from warning to strong overload")
        if not found["voltageLower"] < found["voltageUpper"]:
            problems.append("the lower voltage limit must lie below the upper one")
    if problems:
        raise ValueError("; ".join(problems))
    return found


def _read(path):
    if not path.is_file():
        return {"active": 0, "versions": [{"version": 0, "name": "Defaults", "created_at": None,
                                           "rules_version": RULES_VERSION, "values": dict(DEFAULTS)}]}
    return json.loads(path.read_text(encoding="utf-8"))


def _in_force(version):
    """A version as it is evaluated today; the file keeps what was saved."""
    earlier = EARLIER_DEFAULTS.get(version["rules_version"], {})
    return {**version, "values": {key: DEFAULTS[key] if earlier.get(key) == value else value
                                  for key, value in version["values"].items()}}


def _write(path, data):
    # Written to a temporary file and moved into place: a profile is never left half written.
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=1)
    os.replace(temporary, path)


def profile(database):
    """{'active': version, 'current': the active version, 'versions': every version, newest first, 'units'}."""
    data = _read(path_for(database))
    versions = sorted(map(_in_force, data["versions"]), key=lambda v: -v["version"])
    current = next(v for v in versions if v["version"] == data["active"])
    return {"active": data["active"], "current": current, "versions": versions,
            "units": UNITS, "defaults": DEFAULTS}


def save(database, values, name=""):
    """A new version with these values, made active; the previous versions stay unchanged."""
    checked = validate(values)
    path = path_for(database)
    with _LOCK:
        data = _read(path)
        version = max(v["version"] for v in data["versions"]) + 1
        data["versions"].append({"version": version, "name": name.strip() or "Version {}".format(version),
                                 "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "rules_version": RULES_VERSION, "values": checked})
        data["active"] = version
        _write(path, data)
    return profile(database)


def activate(database, version):
    """Make an existing version active again (no new version: its values are unchanged)."""
    path = path_for(database)
    with _LOCK:
        data = _read(path)
        if not any(v["version"] == version for v in data["versions"]):
            raise KeyError(version)
        data["active"] = version
        _write(path, data)
    return profile(database)
