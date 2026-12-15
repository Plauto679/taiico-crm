from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import main
from services import auth, authorization, impersonation as view, home_widgets
from services.session_auth import COOKIE_NAME, create_session_token

TARGET = "test.agent@example.org"
HEADERS = {"X-Requested-With": "TAIICO"}
START = "/suplantacion/iniciar"
STOP = "/suplantacion/salir"
DATA = {"username": TARGET, "password": "test-pass"}


@pytest.fixture()
def setup(monkeypatch):
    monkeypatch.setenv("AUTH_SESSION_SECRET", "isolated-test")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    def profile(name, role):
        return auth.AccessProfile(name, role, tuple(auth.PROMOTORIAS), "", (),
                                  {"accesos": "operacion" if role == "admin" else "ninguno"})
    profiles = {view.OWNER: profile(view.OWNER, "admin"), TARGET: profile(TARGET, "agente"),
                "other": profile("other", "admin")}
    monkeypatch.setattr(auth, "registered_user", profiles.__contains__)
    monkeypatch.setattr(auth, "get_access_profile", profiles.__getitem__)
    monkeypatch.setattr(authorization, "get_access_profile", profiles.__getitem__)
    monkeypatch.setattr(auth, "list_access_profiles", profiles.values)
    monkeypatch.setattr(auth, "verify_credentials", lambda u, p: u == view.OWNER and p == DATA["password"])
    logs = Mock()
    monkeypatch.setattr(main.audit_logs, "record_event", logs)
    client = TestClient(main.app)
    client.cookies.set(COOKIE_NAME, create_session_token(view.OWNER), domain="testserver.local", path="/")
    return client, profiles, logs


def test_readonly_view_and_return(setup):
    c, profiles, logs = setup
    assert "suplantacion" in home_widgets.allowed_widgets(profiles[view.OWNER])
    assert "suplantacion" not in home_widgets.allowed_widgets(profiles["other"])
    assert {u["username"] for u in c.get("/suplantacion").json()} == {TARGET, "other"}
    response = c.post(START, json=DATA, headers=HEADERS)
    assert response.status_code == 200
    assert "Max-Age=900" in response.headers["set-cookie"]
    assert logs.call_args.args[1] == view.OWNER
    assert DATA["password"] not in str(logs.call_args.args[2])
    session = c.get("/session").json()
    assert session["username"] == session["preview"] == TARGET
    assert session["module_permissions"]["suplantacion"] == "ninguno"
    assert c.get("/suplantacion").status_code == 403
    assert c.get("/accesos/users").status_code == 403
    for path in (START, "/password/change", "/portales/reveal", "/home-widgets/layout"):
        assert c.post(path, json=DATA, headers=HEADERS).status_code == 403
    refresh = c.post("/session/refresh")
    assert refresh.json()["preview"] == TARGET and "set-cookie" not in refresh.headers
    assert c.post(STOP, headers=HEADERS).status_code == 200
    assert logs.call_args.args[1:3] == (view.OWNER, {"username": TARGET})
    assert c.get("/session").json()["username"] == view.OWNER
    assert c.post(STOP, headers=HEADERS).status_code == 403


def test_owner_only_and_revalidation(setup):
    c, profiles, _ = setup
    assert c.post(START, json=DATA).status_code == 403
    for name in (view.OWNER, "missing"):
        assert c.post(START, json=dict(DATA, username=name), headers=HEADERS).status_code == 400
    assert c.post(START, json=dict(DATA, password="bad"), headers=HEADERS).status_code == 403
    assert c.post(START, json=DATA, headers=HEADERS).is_success
    profiles.pop(view.OWNER)
    assert c.get("/session").status_code == c.post(STOP, headers=HEADERS).status_code == 401
    c.cookies.clear()
    assert c.get("/suplantacion").status_code == 401
    c.cookies.set(COOKIE_NAME, create_session_token("other"))
    assert c.get("/suplantacion").status_code == 403
    assert c.post(START, json=DATA, headers=HEADERS).status_code == 403
    assert c.post(STOP, headers=HEADERS).status_code == 403
