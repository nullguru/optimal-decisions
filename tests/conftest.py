import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "dashboard"))


@pytest.fixture
def temp_store(tmp_path, monkeypatch):
    """Point the JSON store at a temp file so tests never touch data/devices.json."""
    import store
    path = tmp_path / "devices.json"
    monkeypatch.setattr(store, "_STORE_PATH", str(path))
    monkeypatch.setattr(store, "_TMP_PATH", str(path) + ".tmp")
    return path


@pytest.fixture
def client(temp_store):
    import app as app_module
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c
