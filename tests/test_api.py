import os
import sys
from pathlib import Path

# Use an in-memory SQLite DB for tests to avoid file permission issues
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

# make repo importable
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
import importlib
import tempfile

# Delay importing app until after DATABASE_URL is set in the test to ensure tables are created


def test_login_and_endpoints_flow(tmp_path, monkeypatch):
    # use a temporary file-backed sqlite DB so tables persist across connections
    db_file = tmp_path / "test_app.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"

    # reload app.db so engine picks up the new DATABASE_URL
    import app.db as db_mod
    importlib.reload(db_mod)

    # import (or reload) the app module so it picks up the reloaded db module
    import app.main as main_mod
    importlib.reload(main_mod)
    # explicitly run startup to create tables (startup handler calls create_all)
    if hasattr(main_mod, "startup"):
        main_mod.startup()

    app = main_mod.app
    client = TestClient(app)

    # ensure any filesystem writes from endpoints (e.g. /track) go to a writable tmp dir
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)

    # login (create user)
    r = client.post("/login", json={"userId": "test_u1", "username": "tester"})
    assert r.status_code == 200
    body = r.json()
    assert "token" in body and body["token"]
    token = body["token"]

    headers = {"Authorization": f"Bearer {token}"}

    # earn
    r = client.post("/earn", json={"amount": 10.5, "reason": "test"}, headers=headers)
    assert r.status_code == 200
    assert "balance" in r.json()

    # post event
    r = client.post("/event", json={"eventType": "chat_message", "payload": {"text": "hi"}, "amount": 0.0}, headers=headers)
    # if validation fails, include body in assertion message for debugging
    assert r.status_code == 200, f"event failed: status={r.status_code}, body={r.text}"

    # balance
    r = client.get("/balance", headers=headers)
    assert r.status_code == 200
    assert "balance" in r.json()

    # events
    r = client.get("/events", headers=headers)
    assert r.status_code == 200
    evs = r.json()
    assert isinstance(evs, list)

    # stats (requires auth in this implementation)
    r = client.get("/stats", headers=headers)
    assert r.status_code == 200

    # track (anonymous)
    r = client.get("/track?character=45&campaign=Campaign_A")
    assert r.status_code == 200
