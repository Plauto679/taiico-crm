from types import SimpleNamespace
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from services import corporativo as corp

path = "/seguimiento-corporativo"
meeting = dict(year=2026, title="Anual", kind="Asamblea de accionistas", day=None,
               status="Por programar", agenda="Resultados", minutes="", agreements=[])


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'meetings.db'}")
    corp.CorporateMeeting.__table__.create(engine)
    monkeypatch.setattr(corp, "SessionLocal", sessionmaker(bind=engine))
    app = FastAPI()
    app.include_router(corp.router)
    app.dependency_overrides[corp.current_access_profile] = lambda: SimpleNamespace(
        username=app.state.user, is_central_admin=True)

    @app.middleware("http")
    async def preview(request, call_next):
        request.state.preview = getattr(app.state, "preview", None)
        return await call_next(request)

    app.state.user = "alberto.alfaro@taiico.com"
    yield TestClient(app)
    engine.dispose()


def test_members_and_preview(client):
    for name in ("alberto", "veronica", "pamela"):
        client.app.state.user = f"{name}.alfaro@taiico.com"
        assert client.get(path).status_code == 200
    client.app.state.preview = client.app.state.user
    assert client.get(path).status_code == 403
    client.app.state.preview = None
    client.app.state.user = "otro@taiico.com"
    assert client.get(path).status_code == 403
    assert client.post(path, json=meeting).status_code == 403
    assert client.put(path + "/x", json=dict(meeting, version=1)).status_code == 403


def test_follow_up(client):
    for invalid in [dict(link="javascript:alert(1)"), dict(status="Celebrada")]:
        assert client.post(path, json=meeting | invalid).status_code == 422
    row = client.post(path, json=meeting).json()
    url = path + "/" + row.pop("id")
    row["agreements"] = [dict(task="Revisar", owner="Pamela", due="2027-02-01", done=False)]
    assert client.put(url, json=row).status_code == 200
    assert client.put(url, json=row).status_code == 409
    assert client.get(path).json()[0]["agreements"] == row["agreements"]
