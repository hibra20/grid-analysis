"""The PowerFactory runtime is cut into gridlens_parts/: one namespace, every part checked and shipped."""

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'powerfactory'))
sys.path.insert(0, str(ROOT / 'scripts'))

import gridlens_runtime as gl
from release_policy import PRODUCT_FILES

PARTS = ROOT / 'powerfactory/gridlens_parts'


def part_texts():
    return [(PARTS / (name + '.py')).read_text(encoding='utf-8') for name in gl.PARTS]


def test_every_part_is_loaded_and_shipped():
    on_disk = {path.stem for path in PARTS.glob('*.py')}
    assert on_disk == set(gl.PARTS) and len(gl.PARTS) == len(on_disk)
    shipped = {name for name in PRODUCT_FILES if name.startswith('powerfactory/gridlens_parts/')}
    assert shipped == {'powerfactory/gridlens_parts/{}.py'.format(name) for name in gl.PARTS}


def test_no_file_grows_back_into_one_large_file():
    for name, text in zip(gl.PARTS, part_texts()):
        assert len(text.splitlines()) <= 1800, name


def test_each_part_parses_alone_and_no_name_is_defined_twice():
    defined = []
    for text in part_texts():
        tree = ast.parse(text)
        defined += [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
    assert sorted({name for name in defined if defined.count(name) > 1}) == []


def test_the_joined_parts_use_no_undefined_name():
    """Ruff cannot see names of another part, so it checks the runtime as the one module Python builds from them."""
    source = 'PUBLISHER_VERSION = None\n' + ''.join(part_texts())
    result = subprocess.run(
        [sys.executable, '-m', 'ruff', 'check', '--no-cache', '--isolated', '--select', 'E9,F63,F7,F82',
         '--stdin-filename', 'gridlens_joined.py', '-'],
        input=source, capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stdout


def test_the_runtime_still_offers_its_names_from_one_module():
    for name in ('execute_outage_assessment', 'CaseManagerDialog', 'RunLogger', 'RestoreJournal', 'run_n1_sweep',
                 'keep_copy', 'evaluate_runs', 'publish_report', 'PUBLISHER_VERSION'):
        assert hasattr(gl, name), name
    assert Path(gl.keep_copy.__code__.co_filename).parent == PARTS
