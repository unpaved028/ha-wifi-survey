import json
import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from wifi_survey import i18n
from wifi_survey.api import create_app
from wifi_survey.store import Store

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / "scripts" / "i18n_check.py"))


def test_catalogs_complete():
    """Jeder Text im Code (Server und Oberfläche) hat eine englische Fassung mit denselben Platzhaltern."""
    assert check["report"]() == []


def test_pick():
    assert i18n.pick("de-DE,de;q=0.9,en;q=0.8") == "de"
    assert i18n.pick("fr-FR, en-GB;q=0.5") == "en"
    assert i18n.pick("fr") is None
    assert i18n.pick("") is None


def test_tr_and_plural(monkeypatch):
    monkeypatch.setattr(i18n, "DEFAULT", "en")
    assert i18n.tr("Raum {n}", n=3) == "Room 3"
    assert i18n.ntr("{n} Plan", "{n} Pläne", 2) == "2 plans"
    assert i18n.join(["A", "B", "C", "D", "E", "F"]) == "A, B, C, D and 2 more"
    assert i18n.dec(2.5) == "2.5"
    token = i18n.set_lang("de")
    try:
        assert i18n.tr("Raum {n}", n=3) == "Raum 3"
        assert i18n.dec(2.5) == "2,5"
    finally:
        i18n._lang.reset(token)
    assert i18n.tr("ein Text ohne Übersetzung") == "ein Text ohne Übersetzung"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "DEFAULT", "en")
    store = Store(tmp_path / "projekt")
    return TestClient(create_app(store))


def test_api_language_per_request(client):
    """Fehler und Beispielhaus in der Sprache der Anfrage: X-WS-Lang vor Accept-Language, sonst Englisch."""
    assert client.get("/api/floors/nix").json()["detail"] == "Floor not found"
    assert client.get("/api/floors/nix", headers={"Accept-Language": "de-DE"}).json()["detail"] == "Stockwerk nicht gefunden"
    r = client.get("/api/floors/nix", headers={"Accept-Language": "de-DE", "X-WS-Lang": "en"})
    assert r.json()["detail"] == "Floor not found"
    names = {m["id"]: m["name"] for m in client.get("/api/materials").json()}
    assert names["beton"] == "Concrete"


def test_demo_in_english(client):
    assert client.post("/api/demo").status_code == 200
    floors = client.get("/api/project").json()["floors"]
    assert [f["name"] for f in floors] == ["Ground floor", "Upper floor"]
    rooms = client.get(f"/api/floors/{floors[0]['id']}/rooms").json()["rooms"]
    assert "Living room" in {r["name"] for r in rooms}
    labels = {d["label"] for f in floors for d in f["devices"]}       # platzierte Geräte auch übersetzt
    assert {"TV", "Printer", "Kitchen speaker"} <= labels and "Fernseher" not in labels, labels
    steps = client.get("/api/progress").json()
    text = json.dumps(steps, ensure_ascii=False)
    assert "Upload plan" in text and "Plan hochladen" not in text
    ev = client.get("/api/evaluation", headers={"X-WS-Lang": "de"}).json()
    ev_en = client.get("/api/evaluation").json()
    assert ev["findings"] != ev_en["findings"] or not ev["findings"]
