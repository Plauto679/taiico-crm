import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import PortalAccount
from services import portal_store as store, portales
from services.auth import AccessProfile
from services.authorization import current_access_profile


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "test.db"))
    PortalAccount.__table__.create(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(store, "SessionLocal", sessions)
    monkeypatch.setattr(portales, "SessionLocal", sessions)
    monkeypatch.setattr(store, "KEY_PATH", tmp_path / "test.key")
    monkeypatch.delenv("PORTAL_ENCRYPTION_KEY", raising=False)
    app = FastAPI()
    app.include_router(portales.router)
    user = AccessProfile("test", "admin", (), "", (), {"portales": "operacion"})
    app.dependency_overrides[current_access_profile] = lambda: user
    with TestClient(app) as client:
        yield client, user
    engine.dispose()


body = dict(name="Portal", username="demo", password=" fake secret ", version=0, agents=["Cobranza"])


def test_secret_and_rotation(api):
    client, user = api
    url = "/portales/metlife"
    assert client.put(url, json=body).status_code == 200
    with store.SessionLocal() as db:
        blob = db.get(PortalAccount, "metlife").encrypted
        assert b"demo" not in blob and b"fake secret" not in blob
    assert "fake secret" not in client.get("/portales").text
    assert store.credentials("metlife", "Cobranza") == ("demo", " fake secret ")
    assert not store.enabled("metlife", "Renovaciones")
    assert not store.enabled("metlife-old", "Cobranza")
    assert client.put(url, json=body).status_code == 409
    assert client.put(url, json=dict(body, password="", agents=[], version=1)).is_success
    assert not store.enabled("metlife", "Cobranza")
    assert client.post(url + "/reveal").json()["password"] == body["password"]
    assert client.put(url, json=dict(body, password="changed", version=2)).is_success
    assert store.credentials("metlife", "Cobranza")[1] == "changed"
    assert client.delete(url + "/2").status_code == 409
    assert client.delete(url + "/3").is_success
    assert not store.enabled("metlife", "Cobranza")


def test_permissions(api):
    client, user = api
    url = "/portales/metlife"
    assert client.put(url, json=body).is_success
    user.module_permissions["portales"] = "lectura"
    result = client.post(url + "/reveal")
    assert result.is_success and "no-store" in result.headers["cache-control"]
    assert client.put(url, json=body).status_code == 403
    assert client.delete(url + "/1").status_code == 403
    user.module_permissions.clear()
    assert client.get("/portales").status_code == 403
    assert client.post(url + "/reveal").status_code == 403
    client.app.dependency_overrides[current_access_profile] = lambda: AccessProfile(
        "agent", "agente", (), "", (), {"portales": "operacion"})
    assert client.get("/portales").status_code == 403
    assert client.post(url + "/reveal").status_code == 403


def test_manual_and_missing_key(api):
    client, _ = api
    assert client.put("/portales/new", json=body).status_code == 422
    key = client.put("/portales/new", json=dict(body, agents=[])).json()["id"]
    assert client.post(f"/portales/{key}/reveal").is_success
    store.KEY_PATH.unlink()
    assert client.get("/portales").status_code == 503
    assert not store.KEY_PATH.exists()


def test_revoked_session_is_blocked_before_chrome(api, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from adapters import metlife_gmm_collection as collection
    client, _ = api
    assert client.put("/portales/metlife", json=dict(body, agents=[])).is_success
    chrome = MagicMock()
    monkeypatch.setattr(collection, "ensure_persistent_chrome", chrome)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", MagicMock())
    adapter = collection.MetLifeGmmCollectionAdapter(session_profile_dir=tmp_path)
    result = adapter.check(SimpleNamespace(id="test", policy_number="1", rfc="test"))
    assert result.status == "failed" and "no tiene acceso" in result.error_message
    chrome.assert_not_called()


def test_audit_skips_entire_payload(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    from starlette.requests import Request
    from services import audit_logs
    monkeypatch.setattr(audit_logs, "read_session_token", lambda token: "admin")
    request = Request({"type": "http", "path": "/portales/metlife",
                       "headers": [(b"cookie", f"{audit_logs.COOKIE_NAME}=test".encode()),
                                   (b"content-type", b"application/json")]})
    request.body = AsyncMock()
    assert asyncio.run(audit_logs.capture_request(request)) == ("admin", {})
    request.body.assert_not_called()


def test_web_links(api):
    client, _ = api
    def items():
        return {i['id']: i for i in client.get('/portales').json()['items']}
    for key, url in portales.DEFAULT_URLS.items():
        assert items()[key]['url'] == url
    assert items()['metlife-quote']['url'] == ''
    link = 'https://portal.example.org/login?lang=es'
    response = client.put('/portales/new', json=dict(body, agents=[], url=link))
    key = response.json()['id']
    assert items()[key]['url'] == link
    route = '/portales/' + key
    assert client.put(route, json=dict(body, agents=[], version=1, password='')).is_success
    assert items()[key]['url'] == link
    assert client.put(route, json=dict(body, agents=[], version=2, password='', url='')).is_success
    assert items()[key]['url'] == ''
    assert client.post(route + '/reveal').json()['password'] == body['password']


@pytest.mark.parametrize('url', ['javascript:alert(1)', 'https://user:pass@example.org',
                                 'http://portal.example.org', 'https://', 'https://a b.org'])
def test_invalid_web_link(api, url):
    client, _ = api
    response = client.put('/portales/metlife', json=dict(body, url=url))
    assert response.status_code == 422
    assert url not in response.text
