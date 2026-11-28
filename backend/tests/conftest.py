"""Shared pytest fixtures and import-path setup.

Simulation data and queued jobs use temporary SQLite databases in tests.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make `import app.*` and the bundled PowerFactory runtime work when pytest is invoked from the backend dir.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "powerfactory"))


@pytest.fixture(autouse=True)
def local_test_transport(monkeypatch):
    """Exercise the same loopback host and peer used by the desktop launcher."""
    from fastapi.testclient import TestClient

    original = TestClient.__init__

    def initialize(self, *args, **kwargs):
        kwargs.setdefault("base_url", "http://127.0.0.1")
        kwargs.setdefault("client", ("127.0.0.1", 50000))
        original(self, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", initialize)


@pytest.fixture(autouse=True)
def _clear_analytics_cache():
    """The analytics LRU is module-level; isolate tests so a hit from one
    doesn't shadow a different FakeRepo wired up by the next."""
    from app.core.cache import analytics_cache

    analytics_cache.clear()
    yield
    analytics_cache.clear()


@pytest.fixture(scope="session")
def ieee39_example(tmp_path_factory):
    """The IEEE 39-bus example with one analysis (base load), built once for every test that needs it."""
    from tests import ieee39
    path = tmp_path_factory.mktemp("ieee39") / "ieee39.sqlite3"
    ieee39.build(path, runs=(1.0,))
    return path
