"""The database documentation describes exactly the schema the application creates."""

import sys
from pathlib import Path

from app.analysis import metadata
from app.simulation.store import LAYOUT_VERSION, ScenarioStore

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import export_variable_docs


def test_every_table_and_column_of_the_schema_is_described():
    data = export_variable_docs.graph()
    store = ScenarioStore(':memory:')
    try:
        live = {name: [row[1] for row in store.db.execute(f'PRAGMA table_info("{name}")')]
                for (name,) in store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
                + [(name,) for name in metadata.LOGICAL]}  # read by name like tables
    finally:
        store.close()
    documented = {name: [c[0] for c in table['columns']] for name, table in data['tables'].items() if not table.get('file')}
    assert documented == live, 'update docs/database-graph.html'
    for name, table in data['tables'].items():
        assert all(len(table['cols_de'].get(c[0], '')) > 3 for c in table['columns']), name
    shown = [name for _lane, names in data['lanes'] for name in names]
    assert sorted(shown) == sorted(data['tables'])
    assert f'layout {LAYOUT_VERSION})' in (ROOT / 'docs/database-graph.html').read_text(encoding='utf-8')


def test_the_variable_document_is_current():
    written = (ROOT / 'docs/DATABASE_VARIABLES.md').read_text(encoding='utf-8')
    assert written == export_variable_docs.render(export_variable_docs.graph()), 'run scripts/export_variable_docs.py'
