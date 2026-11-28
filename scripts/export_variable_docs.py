"""Write docs/DATABASE_VARIABLES.md from the descriptions in docs/database-graph.html (the one source of them).

    python scripts/export_variable_docs.py
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def graph(root=ROOT):
    """The data of the database graph: tables with columns and German descriptions, variables, lanes."""
    text = (root / 'docs/database-graph.html').read_text(encoding='utf-8')
    return json.loads(text.split('const D = ', 1)[1].split(';\n', 1)[0])


def cell(text):
    return str(text).replace('|', '\\|')


def render(data):
    lines = ['# Datenbank: alle Tabellen und Variablen', '',
             'Erzeugt aus [database-graph.html](database-graph.html) mit `scripts/export_variable_docs.py`; dort auch die',
             'Beziehungen als Graph und eine Suche. Beschreibungen in der HTML-Datei ändern und neu erzeugen.', '',
             '## Begriffe', '', '| Begriff | Bedeutung |', '|---|---|']
    lines += [f'| {cell(term)} | {cell(meaning)} |' for term, meaning in data['german']['terms']]
    lines += ['', '## Messgrößen', '',
              '| Messgröße | Kennung | Einheit | PowerFactory-Variable | Betriebsmittel | Standardmäßig aufgezeichnet | Genutzt von |',
              '|---|---|---|---|---|---|---|']
    lines += ['| ' + ' | '.join(cell(value) for value in row) + ' |' for row in data['variables']]
    for number, (_title, names) in enumerate(data['lanes']):
        lines += ['', '## ' + data['german']['lanes'][number]]
        for name in names:
            table = data['tables'][name]
            row, purpose = table['de']
            lines += ['', f'### `{table["title"]}`', '', f'Eine Zeile ist {row}. {purpose}', '',
                      '| Spalte | Typ | Schlüssel | Bedeutung |', '|---|---|---|---|']
            for column, kind, key in table['columns']:
                role = 'Primärschlüssel' if key == 'pk' else 'Verweis' if key in ('fk', 'ref') else ''
                lines.append(f'| `{column}` | {kind.lower()} | {role} | {cell(table["cols_de"][column])} |')
    return '\n'.join(lines) + '\n'


def main():
    (ROOT / 'docs/DATABASE_VARIABLES.md').write_text(render(graph()), encoding='utf-8')
    print('written docs/DATABASE_VARIABLES.md')


if __name__ == '__main__':
    main()
