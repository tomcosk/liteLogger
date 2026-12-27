import importlib

import pytest
from fastapi.testclient import TestClient


def _reload_app():
    import auth
    import db
    import main

    importlib.reload(auth)
    importlib.reload(db)
    importlib.reload(main)
    return main.app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LITELOGGER_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.delenv("LITELOGGER_TOKEN", raising=False)
    return TestClient(_reload_app())


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    monkeypatch.setenv("LITELOGGER_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("LITELOGGER_TOKEN", "secret123")
    return TestClient(_reload_app())


def test_health_always_open(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_log_and_search_roundtrip(client):
    resp = client.post("/log", json={"entry": "hello", "env": "prod", "app": "api", "type": "INFO"})
    assert resp.status_code == 200

    resp = client.get("/logs", params={"type": "INFO"})
    assert resp.status_code == 200
    logs = resp.json()["logs"]
    assert len(logs) == 1
    assert (logs[0]["entry"], logs[0]["env"], logs[0]["app"]) == ("hello", "prod", "api")


def test_search_filters_by_env_and_app(client):
    client.post("/log", json={"entry": "a", "env": "prod", "app": "api", "type": "INFO"})
    client.post("/log", json={"entry": "b", "env": "staging", "app": "websocket", "type": "INFO"})

    resp = client.get("/logs", params={"type": "INFO", "env": "prod"})
    assert [row["entry"] for row in resp.json()["logs"]] == ["a"]

    resp = client.get("/logs", params={"type": "INFO", "app": "websocket"})
    assert [row["entry"] for row in resp.json()["logs"]] == ["b"]


def test_search_entry_wildcard(client):
    client.post("/log", json={"entry": "timeout on request", "env": "prod", "type": "ERROR"})
    client.post("/log", json={"entry": "ok", "env": "prod", "type": "ERROR"})

    resp = client.get("/logs", params={"type": "ERROR", "entry": "timeout*"})
    assert [row["entry"] for row in resp.json()["logs"]] == ["timeout on request"]


def test_search_rejects_invalid_type(client):
    resp = client.get("/logs", params={"type": "NOT_A_LEVEL"})
    assert resp.status_code == 422


def test_log_rejects_invalid_type(client):
    resp = client.post("/log", json={"entry": "x", "env": "x", "type": "NOT_A_LEVEL"})
    assert resp.status_code == 422


def test_log_rejects_oversized_field(client):
    resp = client.post("/log", json={"entry": "x" * 5000, "env": "x", "type": "INFO"})
    assert resp.status_code == 422


def test_logs_respects_limit(client):
    for i in range(5):
        client.post("/log", json={"entry": str(i), "env": "x", "type": "INFO"})

    resp = client.get("/logs", params={"type": "INFO", "limit": 2})
    assert len(resp.json()["logs"]) == 2


def test_log_rejects_missing_required_fields(client):
    resp = client.post("/log", json={})
    assert resp.status_code == 422

    resp = client.post("/log", json={"entry": "x"})
    assert resp.status_code == 422

    resp = client.post("/log", json={"env": "prod"})
    assert resp.status_code == 422


def test_log_defaults_missing_app(client):
    resp = client.post("/log", json={"entry": "x", "env": "prod"})
    assert resp.status_code == 200

    resp = client.get("/logs", params={"type": "INFO"})
    logs = resp.json()["logs"]
    assert (logs[0]["entry"], logs[0]["env"], logs[0]["app"]) == ("x", "prod", "")


def test_without_token_set_endpoints_are_open(client):
    resp = client.post("/log", json={"entry": "x", "env": "x", "type": "INFO"})
    assert resp.status_code == 200

    resp = client.get("/logs")
    assert resp.status_code == 200


def test_with_token_set_log_requires_it(auth_client):
    resp = auth_client.post("/log", json={"entry": "x", "env": "x", "type": "INFO"})
    assert resp.status_code == 401

    resp = auth_client.post(
        "/log",
        json={"entry": "x", "env": "x", "type": "INFO"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert resp.status_code == 401

    resp = auth_client.post(
        "/log",
        json={"entry": "x", "env": "x", "type": "INFO"},
        headers={"Authorization": "Bearer secret123"},
    )
    assert resp.status_code == 200


def test_with_token_set_logs_requires_it(auth_client):
    resp = auth_client.get("/logs")
    assert resp.status_code == 401

    resp = auth_client.get("/logs", headers={"Authorization": "Bearer secret123"})
    assert resp.status_code == 200


def test_with_token_set_health_stays_open(auth_client):
    resp = auth_client.get("/health")
    assert resp.status_code == 200


def test_with_token_set_mcp_requires_it(auth_client):
    with auth_client as c:
        resp = c.post("/mcp", json={}, follow_redirects=True)
        assert resp.status_code == 401

        resp = c.post(
            "/mcp",
            json={},
            headers={"Authorization": "Bearer secret123"},
            follow_redirects=True,
        )
        assert resp.status_code != 401
