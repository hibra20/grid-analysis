"""Folder listing of this PC for the "Open SQLite" file browser.

A browser page never learns a file's full path, so the local dashboard server lists the folders. It only reads names,
sizes and dates, and the route is offered only where switching the database is allowed (local sessions).
"""

import os
import stat
import string
from pathlib import Path

DATABASE_SUFFIXES = {".sqlite3", ".sqlite", ".db", ".db3"}
_HIDDEN_ATTRIBUTES = 0x2 | 0x4  # Windows: hidden, system


def _hidden(name, info):
    return name.startswith(".") or bool(getattr(info, "st_file_attributes", 0) & _HIDDEN_ATTRIBUTES)


def drives():
    """Drives (Windows) or the file system root and mounted volumes (macOS, Linux)."""
    if os.name == "nt":
        listed = getattr(os, "listdrives", None)  # Python 3.12+
        found = listed() if listed else [f"{letter}:\\" for letter in string.ascii_uppercase
                                         if os.path.exists(f"{letter}:\\")]
        return [{"label": drive.rstrip("\\"), "path": drive, "kind": "drive"} for drive in found]
    result = [{"label": "Computer", "path": "/", "kind": "drive"}]
    for pattern in ("Volumes/*", "media/*/*", "run/media/*/*", "mnt/*"):
        try:
            mounted = sorted(p for p in Path("/").glob(pattern) if p.is_dir() and not p.is_symlink())
        except OSError:
            continue
        result += [{"label": p.name, "path": str(p), "kind": "drive"} for p in mounted]
    return result


def places(current):
    home = Path.home()
    candidates = [("Current database folder", Path(current).expanduser().parent), ("Home", home),
                  ("Desktop", home / "Desktop"), ("Documents", home / "Documents"), ("Downloads", home / "Downloads")]
    return [{"label": label, "path": str(path), "kind": "place"} for label, path in candidates if os.path.isdir(path)]


def _start(current):
    folder = Path(current).expanduser().parent
    return folder if folder.is_dir() else Path.home()


def listing(path=None, *, current="", all_files=False, hidden=False):
    """The folders and database files of one folder. `path` may name a file: its folder is listed, the file selected.

    Without a path: the folder of the open database. Raises ValueError (not absolute), FileNotFoundError,
    PermissionError or OSError (e.g. a drive without a medium).
    """
    text = (path or "").strip()
    target = Path(text).expanduser() if text else _start(current or ".")
    if not target.is_absolute():
        raise ValueError("Enter a complete path, for example " + str(Path.home()) + ".")
    target = Path(os.path.normpath(target))
    selected = None
    if not stat.S_ISDIR(target.stat().st_mode):
        selected, target = str(target), target.parent
    entries = []
    with os.scandir(target) as found:
        for item in found:
            try:
                info = item.stat()
                folder = item.is_dir()
            except OSError:  # a broken link, or an entry removed while listing
                continue
            if not hidden and _hidden(item.name, info) and item.path != selected:
                continue
            if not folder and not all_files and Path(item.name).suffix.lower() not in DATABASE_SUFFIXES \
                    and item.path != selected:
                continue
            entries.append({"name": item.name, "path": item.path, "kind": "folder" if folder else "file",
                            "size": None if folder else info.st_size, "modified": int(info.st_mtime)})
    entries.sort(key=lambda entry: (entry["kind"] != "folder", entry["name"].casefold(), entry["name"]))
    chain = [*reversed(target.parents), target]
    return {
        "path": str(target),
        "parent": None if target.parent == target else str(target.parent),
        "selected": selected,
        "crumbs": [{"name": part.name or str(part), "path": str(part)} for part in chain],
        "places": places(current) + drives() if current else drives(),
        "entries": entries,
    }
