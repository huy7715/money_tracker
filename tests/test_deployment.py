"""Exercise PythonAnywhere settings, contribution scheduling and restorable backups."""
import gzip
import os
import runpy
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))


def main(folder):
    db = folder / "test.db"
    os.environ.update(MONEY_TRACKER_DB_PATH=str(db), APP_PASSWORD="test-only",
                      APP_SECRET_KEY="x" * 40, DISABLE_REALTIME="1")
    app = runpy.run_path(str(ROOT / "deploy/pythonanywhere_wsgi.py"))["application"]
    from money_tracker.web import app as web
    from money_tracker.backend.backup import daily_backup

    client = app.test_client()
    client.environ_base["wsgi.url_scheme"] = "https"
    assert client.get("/api/backup").status_code == 401
    login = client.post("/login", data={"password": "test-only"}, base_url="https://localhost")
    assert "Secure" in login.headers["Set-Cookie"]
    page = client.get("/", base_url="https://localhost")
    assert page.status_code == 200 and b"socket.io.min.js" not in page.data
    assert b"nearby-food" not in page.data and b"contribution-source" in page.data
    assert client.post("/api/nearby-food").status_code == 404
    print("PASS  Cloud login, realtime disabled and food feature removed")

    store = web.manager.storage
    web.local_day = lambda: "2030-01-01"
    source = store.add_asset("Bank for saving", "Bank", 250000)
    fund = dict(name="Monthly fund", type="Cumulative", amount=50000,
                auto_contribution=100000, contribution_source_id=source, end_date="2030-04-30")
    result = client.post("/api/assets", json=fund)
    assert result.status_code == 200, result.data
    target = result.get_json()["id"]
    assert not store.process_contributions("2030-01-02")
    assert store.process_contributions("2030-02-01")
    assert not store.process_contributions("2030-02-02")
    assert store.get_asset_by_id(source)["amount"] == 150000
    assert store.get_asset_by_id(target)["amount"] == 150000
    assert len(store.get_transactions()) == 2
    url = f"/api/assets/{target}"
    assert client.put(url, json=dict(fund, amount=150000)).status_code == 200
    assert not store.process_contributions("2030-02-03")
    assert client.put(url, json=dict(fund, contribution_source_id=target)).status_code == 400
    assert store.process_contributions("2030-03-01")
    assert not store.process_contributions("2030-04-01")
    store.update_asset_balance(source, 300000)
    assert not store.process_contributions("2030-05-01")
    assert store.get_asset_by_id(target)["amount"] == 250000
    print("PASS  Monthly contributions, edits, insufficient funds and expiry")

    for day in ("2030-01-01", "2030-01-02", "2030-01-03"):
        archive = daily_backup(db, day)
    assert len(list(archive.parent.glob("*.db.gz"))) == 2
    response = client.get("/api/backup")
    assert response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
    for content in (response.data, gzip.decompress(archive.read_bytes())):
        restored = folder / "restored.db"
        restored.write_bytes(content)
        with closing(sqlite3.connect(restored)) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 4
    print("PASS  Two daily backups retained, downloaded and compressed copies restored")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
