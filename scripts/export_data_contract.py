"""Regenerate the versioned schema reference from the application's actual DDL and Pydantic model."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.analysis.models import RunBundle
from app.analysis.schema import SCHEMA_VERSION
from app.simulation.gridlens_store import RESULT_SCHEMA_VERSION
from app.simulation.states import STATES_VERSION
from app.simulation.store import LAYOUT_VERSION, ScenarioStore

MARKER = '<!-- GENERATED SCHEMA: scripts/export_data_contract.py -->'


def export(root=ROOT):
    destination = root / 'docs/data-contract'
    destination.mkdir(parents=True, exist_ok=True)
    store = ScenarioStore(':memory:')
    try:
        db = store.db
        ddl = [r[0] + ';' for r in db.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END,name")]
        (destination / 'schema.sql').write_text('-- Generated from ScenarioStore; do not maintain a parallel schema.\n' + '\n\n'.join(ddl)
            + f'\nINSERT OR IGNORE INTO schema_migrations(version) VALUES({SCHEMA_VERSION});\nPRAGMA user_version={LAYOUT_VERSION};\n', encoding='utf-8')
        (destination / 'run-bundle.schema.json').write_text(json.dumps(RunBundle.model_json_schema(), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        versions = {'documentation_version': '1.0.0', 'sqlite_schema_version': SCHEMA_VERSION, 'sqlite_layout_version': LAYOUT_VERSION,
                    'native_result_schema_version': RESULT_SCHEMA_VERSION, 'states_version': STATES_VERSION, 'run_bundle_schema_version': 1}
        (destination / 'versions.json').write_text(json.dumps(versions, indent=2) + '\n', encoding='utf-8')
        lines = [MARKER, '\n## Vollständiges Tabellen- und Spaltenverzeichnis\n',
                 f'Automatisch aus dem laufenden Backend erzeugt: SQLite-Schema **{SCHEMA_VERSION}**, Layout **{LAYOUT_VERSION}**, natives Ergebnisschema **{RESULT_SCHEMA_VERSION}**, Zustandskatalog **{STATES_VERSION}**.\n',
                 'Die Kennzeichnung `NOT NULL` entspricht exakt `PRAGMA table_info`; fachlich erforderliche Kennungen müssen zusätzlich nichtleere Zeichenketten sein. `DEFAULT` bedeutet, dass die SQL-Spalte beim Insert ausgelassen werden kann. Die vollständigen CHECK-Constraints und Indizes stehen in [schema.sql](data-contract/schema.sql).\n']
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            lines += [f'### `{table}`\n', '| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |', '|---|---|---|---|']
            for _, name, kind, required, default, pk in db.execute(f'PRAGMA table_info("{table}")'):
                flags = ('NOT NULL' if required else 'NULL erlaubt') + (f'; PK {pk}' if pk else '')
                value = str(default).replace('|', '\\|') if default is not None else '—'
                lines.append(f'| `{name}` | `{kind}` | {flags} | `{value}` |')
            fks = list(db.execute(f'PRAGMA foreign_key_list("{table}")'))
            if fks:
                lines.append('\nSQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):\n')
                for identifier, _, target, source, column, _, deletion, _ in fks:
                    lines.append(f'- FK {identifier}: `{source}` → `{target}.{column}`; ON DELETE `{deletion}`.')
            lines.append('')
        lines += ['## Vorhandene SQL-Views\n', 'Die View-Definitionen stehen ebenfalls in `schema.sql`. Die Raw-Views zeigen die in SQLite liegenden Werte; Parquet-Werte müssen über `values.query` bzw. den Parquet-Export gelesen werden.\n']
        for (view,) in db.execute("SELECT name FROM sqlite_master WHERE type='view' ORDER BY name"):
            columns = ', '.join(f'`{r[1]}`' for r in db.execute(f'PRAGMA table_info("{view}")'))
            lines.append(f'- **`{view}`**: {columns}')
        target = root / 'docs/BACKEND_DATA_CONTRACT.md'
        prefix = target.read_text(encoding='utf-8').split(MARKER)[0] if target.exists() else '# Backend Data Contract\n\n'
        target.write_text(prefix.rstrip() + '\n\n' + '\n'.join(lines) + '\n', encoding='utf-8')
    finally:
        store.close()


if __name__ == '__main__':
    export()
