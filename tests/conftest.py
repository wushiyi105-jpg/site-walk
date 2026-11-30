import os
import tempfile
from pathlib import Path

import pytest

DB_FILE = Path(tempfile.mkdtemp()) / "test-site-walk.db"
os.environ["SITE_WALK_DB"] = str(DB_FILE)


@pytest.fixture()
def seeded():
    from site_walk.adapters import db

    db.engine.dispose()
    db.DB_PATH.unlink(missing_ok=True)
    db.init_db()
    db.store.ensure_seed()
    return db.store


@pytest.fixture()
def client(seeded):
    from fastapi.testclient import TestClient

    from site_walk.iface.web import app

    with TestClient(app) as test_client:
        yield test_client
