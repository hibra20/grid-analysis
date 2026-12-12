"""Validate the source contract and rebuild the standalone semantic system drawing."""
from pathlib import Path
import json
import re
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = Path(__file__).resolve().parent / 'systemanatomie'
model = json.loads((DIRECTORY / 'model.json').read_text(encoding='utf-8'))
nodes = []
def visit(node):
    nodes.append(node)
    for child in node.get('children', []):
        visit(child)
for root in model['roots']:
    visit(root)
for node in nodes:
    for reference in node['source'].split(' | '):
        source = reference.split(' · ')[0].split(':')[0]
        if source and not (ROOT / source).exists():
            raise SystemExit('Missing source: '+source)
with sqlite3.connect(':memory:') as database:
    database.executescript((ROOT / 'docs/data-contract/schema.sql').read_text())
    tables = [r[0] for r in database.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    actual = {name+'.'+column[1] for name in tables for column in database.execute(f'PRAGMA table_info("{name}")')}
modeled = {a for node in nodes if node['id'].startswith('table-') for a in node.get('aliases', [])}
if actual != modeled:
    raise SystemExit('The SQL contract changed. Review semantic fields before rebuilding: '+str(sorted(actual ^ modeled)))
registry = (ROOT / 'frontend/src/components/charts/chartTemplates.ts').read_text()
actual_templates = set(re.findall(r"entry\('([^']+)'", registry))
modeled_templates = {a for node in nodes if node['id'].startswith('template-') for a in node.get('aliases', [])}
if actual_templates != modeled_templates:
    raise SystemExit('The active chart registry changed; update the semantic model.')
subprocess.run([sys.executable, str(DIRECTORY / 'scripts/render_anatomy.py'), str(DIRECTORY / 'model.json'),
                '--output', str(ROOT / 'docs/PowerFactory_im_Alltag_2027_Verstaendliche_Auswertungen.html')], check=True)
