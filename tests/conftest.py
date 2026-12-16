from pathlib import Path

import pytest

from otterlight.runner import load_config, replay_getter, run_one
from otterlight.store import SnapshotStore

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def config():
    return load_config()


@pytest.fixture
def store(tmp_path):
    return SnapshotStore(tmp_path / "snapshots")


@pytest.fixture
def replay(config, store):
    """Run a source on the 'before' fixtures, then the 'after' ones. Returns the second run."""
    def _run(source: str):
        run_one(source, config, store, replay_getter(FIXTURES / "before" / source),
                "2026-01-01T00:00:00Z")
        return run_one(source, config, store, replay_getter(FIXTURES / "after" / source),
                       "2026-12-15T00:00:00Z")
    return _run


def by_id(changes):
    return {c.item_id: c for c in changes}
