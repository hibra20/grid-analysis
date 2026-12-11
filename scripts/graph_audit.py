"""Report unused files and functions from the graphify code graph. Read-only: nothing is changed or deleted.

The graph does not resolve every call (modules loaded through sys.path, attribute access across packages), so every
candidate is checked again by a word search over the whole repository, including powerfactory/ and docs/. Only what
neither the graph nor the search finds is reported; review each hit before removing it.

    graphify update .          # refresh the graph first
    python scripts/graph_audit.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRAPH = ROOT / "graphify-out" / "graph.json"
SCOPES = ("backend/app", "frontend/src")
USED = {"calls", "references", "imports", "imports_from", "indirect_call", "inherits", "uses", "dynamic_import", "method"}
SEARCH_DIRS = ("backend", "frontend/src", "scripts", "powerfactory", "docs", "benchmarks", "examples", ".github")
SKIP_DIRS = ("node_modules", "dist", "graphify-out", ".venv", "__pycache__", "target", ".data", "data")
SUFFIXES = ("*.py", "*.ts", "*.tsx", "*.js", "*.md", "*.yml", "*.json", "*.css", "*.html")


def in_scope(path: str | None) -> bool:
    if not path or not path.startswith(SCOPES) or path.endswith(".d.ts"):
        return False
    return "/tests/" not in path and "__tests__" not in path and ".test." not in path


def mentions(word: str, own_file: str) -> int:
    """Lines in the repository that contain `word`, not counting the file that defines it."""
    command = ["grep", "-rwI", *[f"--exclude-dir={d}" for d in SKIP_DIRS], *[f"--include={s}" for s in SUFFIXES], "-e", word]
    found = subprocess.run(command + [d for d in SEARCH_DIRS if (ROOT / d).exists()], cwd=ROOT, capture_output=True, text=True).stdout
    return sum(1 for line in found.splitlines() if not line.startswith(own_file + ":"))


def main() -> int:
    if not GRAPH.exists():
        print("graphify-out/graph.json fehlt. Zuerst: graphify update .", file=sys.stderr)
        return 1
    graph = json.loads(GRAPH.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in graph["nodes"]}
    incoming: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("links") or graph.get("edges") or []:
        if edge["relation"] in USED:
            incoming[edge["target"]].add(edge["source"])

    by_file: dict[str, list[dict]] = defaultdict(list)
    for node in nodes.values():
        by_file[node.get("source_file") or ""].append(node)

    files = []
    for path, members in sorted(by_file.items()):
        if not in_scope(path) or path.endswith(("main.tsx", "__init__.py")):
            continue
        outside = {s for n in members for s in incoming[n["id"]] if nodes.get(s, {}).get("source_file") != path}
        if not outside and not mentions(Path(path).stem, path):
            files.append(path)

    functions = []
    for node in nodes.values():
        path = node.get("source_file")
        label = node["label"]
        if not in_scope(path) or not label.endswith("()") or incoming[node["id"]]:
            continue
        name = label[:-2].lstrip(".")
        if name.startswith("__") or mentions(name, path):
            continue
        source = (ROOT / path).read_text(encoding="utf-8", errors="replace").splitlines()
        line = int((node.get("source_location") or "L0").lstrip("L") or 0)
        # Registered by a decorator (FastAPI routes, exception handlers) or used inside its own file: not unused.
        if any(source[i].lstrip().startswith("@") for i in range(max(0, line - 3), min(len(source), line))):
            continue
        if "\n".join(source).count(name) > 1:
            continue
        functions.append(f"{path}:{(node.get('source_location') or 'L?').lstrip('L')}  {name}")

    print(f"Dateien ohne jeden Verweis ({len(files)}):")
    print("\n".join("  " + f for f in files) or "  keine")
    print(f"\nFunktionen ohne Aufrufer und ohne Erwähnung ({len(functions)}):")
    print("\n".join("  " + f for f in sorted(functions)) or "  keine")
    print("\nNur ein Bericht. Vor dem Löschen jeden Treffer prüfen (dynamische Aufrufe sind nicht sichtbar).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
