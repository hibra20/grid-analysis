"""No program names a folder of one particular computer: a place is configured, chosen, or follows from this project."""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from release_policy import admitted

PLACES = r'(?:[A-Za-z]:[\\/]\w|/(?:Users|home|opt|usr/local|Applications|private)/)'
WHOLE, INSIDE = re.compile('^' + PLACES), re.compile(r"""(?:^|[\s"'=(:`])""" + PLACES)


def python_paths(text):
    return [(node.lineno, node.value) for node in ast.walk(ast.parse(text))
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and WHOLE.match(node.value)]


def script_paths(text):
    # The help text of a PowerShell script (<# ... #>) shows examples.
    text = re.sub(r'<#.*?#>', lambda found: '\n' * found.group().count('\n'), text, flags=re.S)
    return [(number, line.strip()) for number, line in enumerate(text.splitlines(), 1)
            if not line.lstrip().lower().startswith(('#', 'rem ', '//', '*')) and INSIDE.search(line)]


def test_no_shipped_program_names_a_folder_of_one_computer():
    readers = dict.fromkeys(('.sh', '.ps1', '.cmd', '.ts', '.tsx', '.js', '.mjs'), script_paths) | {'.py': python_paths}
    found, looked_at = [], 0
    for folder in ('backend/app', 'powerfactory', 'scripts', 'frontend/src'):
        for path in sorted((ROOT / folder).rglob('*')):
            name = path.relative_to(ROOT).as_posix()
            if path.suffix in readers and path.is_file() and admitted(name):
                looked_at += 1
                found += ['{}:{} {}'.format(name, line, text)
                          for line, text in readers[path.suffix](path.read_text(encoding='utf-8'))]
    assert looked_at > 100 and not found, '\n'.join(found)
