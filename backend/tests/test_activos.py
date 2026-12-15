import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import CompanyAsset
from services import activos
from services.auth import AccessProfile
from services.authorization import current_access_profile


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "test.db"))
    CompanyAsset.__table__.create(engine)
    monkeypatch.setattr(activos, "SessionLocal", sessionmaker(bind=engine))
    app = FastAPI()
    app.include_router(activos.router)
    user = AccessProfile("test", "admin", (), "", (), {"activos": "operacion"})
    app.dependency_overrides[current_access_profile] = lambda: user
    with TestClient(app) as client:
        yield client, user
    engine.dispose()


item = dict(code="tel-1", category="Teléfono", name="Samsung", serial="abc")


def test_history(api):
    client, _ = api
    asset = client.post("/activos", json=item).json()
    path = "/activos/" + asset["id"]
    url = path + "/movimientos"
    assert client.post(url, json=dict(holder=None, version=1)).status_code == 409
    assert client.post(url, json=dict(holder=" ", version=1)).status_code == 422
    assert client.post(url, json=dict(holder="Ana", version=1)).status_code == 200
    assert client.post(url, json=dict(holder="Luis", version=1)).status_code == 409
    assert client.post(url, json=dict(holder=" ana ", version=2)).status_code == 409
    assert client.post(url, json=dict(holder="Luis", version=2)).status_code == 200
    assert client.put(path, json={**item, "name": "Samsung Galaxy", "version": 3}).status_code == 200
    assert client.post(url, json=dict(holder=None, version=4, note="Con cable")).status_code == 200
    history = client.get("/activos").json()["items"][0]["history"]
    assert [event["holder"] for event in history] == ["Ana", "Luis", None]
    assert history[-1]["by"] == "test" and history[-1]["note"] == "Con cable"


def test_duplicates_and_permissions(api):
    client, user = api
    assert client.post("/activos", json=item).status_code == 201
    assert client.post("/activos", json={**item, "code": " TEL-1 ", "serial": ""}).status_code == 409
    assert client.post("/activos", json={**item, "code": "otro", "serial": "ABC"}).status_code == 409
    user.module_permissions["activos"] = "lectura"
    assert client.get("/activos").json()["edit"] is False
    assert client.post("/activos", json=item).status_code == 403
    user.module_permissions.clear()
    assert client.get("/activos").status_code == 403
