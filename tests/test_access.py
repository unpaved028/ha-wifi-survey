"""Zugangsschlüssel für den direkten Port (Entscheidung 0021)."""

import pytest
from fastapi.testclient import TestClient

from wifi_survey import access
from wifi_survey.api import create_app
from wifi_survey.store import Store


@pytest.fixture()
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "WRONG_KEY_DELAY_S", 0)

    def _make(key, ip="192.168.178.50"):
        monkeypatch.setenv("WIFI_SURVEY_KEY", key)
        return TestClient(create_app(Store(tmp_path / "projekt")), client=(ip, 50000), follow_redirects=False)

    return _make


def test_without_key_everything_stays_open(make):
    c = make("")
    assert c.get("/api/project").status_code == 200 and c.get("/").status_code == 200
    info = c.get("/api/info").json()
    assert info["key_required"] is False and info["authorized"] is True


def test_key_protects_all_but_open_paths(make):
    c = make("geheim-1")
    for path in ("/api/project", "/api/project/export", "/api/docs", "/api/openapi.json", "/js/app.js", "/api/mesh", "//api/project", "/index.html"):
        assert c.get(path).status_code == 401, path
    assert c.post("/api/demo").status_code == 401 and c.delete("/api/findable/report").status_code == 401
    assert c.get("/api/health").status_code == 200
    info = c.get("/api/info").json()
    assert info["key_required"] is True and info["authorized"] is False
    assert c.get("/app/wifi-survey.apk").status_code in (200, 404)
    # Kopf vom Ingress allein genügt nicht: den kann jeder senden
    assert c.get("/api/project", headers={"X-Ingress-Path": "/x", "X-Forwarded-For": access.INGRESS_IP}).status_code == 401


def test_bearer(make):
    c = make("geheim-ü")
    ok = {"Authorization": "Bearer geheim-ü".encode()}
    assert c.get("/api/project", headers=ok).status_code == 200
    assert c.get("/api/info", headers=ok).json()["authorized"] is True
    assert c.get("/api/project", headers={"Authorization": "Bearer falsch"}).status_code == 401


def test_form_sets_cookie(make):
    c = make("geheim-1")
    page = c.get("/", headers={"Accept-Language": "en"})
    assert page.status_code == 401 and "Access key" in page.text and page.headers["cache-control"] == "no-store"
    wrong = c.post("/", data={"key": "falsch"})
    assert wrong.status_code == 401 and "set-cookie" not in wrong.headers and 'role="alert"' in wrong.text
    good = c.post("/", data={"key": "geheim-1"})
    assert good.status_code == 303 and "HttpOnly" in good.headers["set-cookie"] and "geheim-1" not in good.headers["set-cookie"]
    assert c.get("/").status_code == 200 and c.get("/api/project").status_code == 200       # Cookie gilt
    c2 = make("neuer")                                                                       # Schlüssel geändert: alter Cookie ungültig
    c2.cookies = c.cookies
    assert c2.get("/api/project").status_code == 401


def test_ingress_needs_no_key_only_inside_the_app(make, monkeypatch):
    c = make("geheim-1", ip=access.INGRESS_IP)
    assert c.get("/api/project").status_code == 401            # außerhalb der HA-App hat die Adresse keine Bedeutung
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    assert c.get("/api/project").status_code == 200


def test_key_from_app_options(monkeypatch):
    monkeypatch.setenv("WIFI_SURVEY_KEY", "")
    monkeypatch.setattr(access, "app_options", lambda: {"access_key": " abc "})
    assert access.configured_key() == "abc"
