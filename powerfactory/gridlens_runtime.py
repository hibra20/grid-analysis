"""GridLens assessment and report publication for DIgSILENT PowerFactory 2026.

Run this file as a ComPython in an active study case with a configured
ComStatsim and result variables. As a child of an IntReport it publishes
the report tables; a standalone run builds the tables without publishing.
PDF rendering is handled by PowerFactory.

The runtime uses Python's standard library, PowerFactory's Python module
and PyQt6 or PyQt5 for the optional case manager (QT_BINDING). No repository
modules are required, only the folder gridlens_parts/ next to this file. This file is the PyQt variant of main.py;
everything outside the case-manager window is identical.
Configuration defaults are defined below and can be overridden in the case
manager or the saved case configuration.

Calculation, state restoration, result evaluation and report publication
run sequentially on the PowerFactory thread. Kept ElmRes copies support
subsequent evaluation without recalculation.

The code is kept in gridlens_parts/, one file per subject. The parts run in the order of PARTS inside this one module,
so every name stays shared as in the single file they were cut from: joined in that order they are that file again.
A new part is added to PARTS and to scripts/release_policy.py.
"""

import __future__
from pathlib import Path as _Path

PUBLISHER_VERSION = '8.2.0'
PARTS = (
    'configuration',
    'powerfactory_access',
    'settings',
    'n1_native',
    'reporting',
    'evaluation',
    'report_tables',
    'diagnostics',
    'planning',
    'case_editor',
    'qt_toolkit',
    'case_window',
    'qds',
    'contingency',
    'request',
    'orchestration',
)


def _load():
    folder = _Path(__file__).resolve().parent / 'gridlens_parts'
    for name in PARTS:
        path = folder / (name + '.py')
        exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec',
                     flags=__future__.annotations.compiler_flag, dont_inherit=True), globals())


_load()
del _load
