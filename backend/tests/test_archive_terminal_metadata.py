"""An optional topology extension must not invalidate earlier, valid archives."""
import json
import shutil
from app.archive import parquet
from tests.test_archive import archive, database  # shared realistic archive fixtures


def test_layout24_archive_does_not_require_new_terminal_table(archive, tmp_path):
    copy = tmp_path / 'layout24'
    shutil.copytree(archive, copy)
    manifest_path = copy / 'manifest.json'
    manifest_path.chmod(0o600)
    manifest = json.loads(manifest_path.read_text())
    manifest['source']['layout_version'] = 24
    for entry in manifest['files'][:]:
        if entry['table'] == 'element_terminals':
            (copy / entry['path']).unlink()
            manifest['files'].remove(entry)
    manifest_path.write_text(json.dumps(manifest))
    assert parquet.verify_archive(copy) == []
    restored = parquet.import_analysis(copy, tmp_path / 'restored.sqlite3')
    assert restored['path']
