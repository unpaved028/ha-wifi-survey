"""Zigbee- und Thread-Netze (Entscheidung 0020): Quellen, Wege, Hinweise, Kanäle, Router-Vorschlag, API."""

import base64
import json
import threading
import time

import pytest
from websockets.sync.server import serve

from wifi_survey import catalog, hass, mesh, mesh_sources
from wifi_survey.models import Placement, Project, SurveyPoint

from .test_api import client  # noqa: F401 (Fixture)
from .test_simulate import box_floor

C, R1, R2, E1, E2 = (f"02000000000000{i:02x}" for i in range(1, 6))


def node(i, role, **kw):
    return {"id": i, "key": f"mesh:{i}", "name": kw.pop("name", i[-2:]), "area": "", "model": "", "role": role, "battery": False,
            "available": True, "failed": False, **kw}


def zigbee(links, nodes=None, channel=15):
    return {"id": "zigbee:1", "tech": "zigbee", "name": "Z", "channel": channel, "source": "z2m",
            "nodes": nodes or [node(C, "coordinator"), node(R1, "router"), node(R2, "router"), node(E1, "end")],
            "links": [{"a": a, "b": b, "lqi": q, "child": ch} for a, b, q, ch in links]}


def one(net, project=None, m=None):
    res = mesh.evaluate(project or Project(), {"networks": [net]}, m)
    n = res["networks"][0]
    return n, {x["id"]: x for x in n["nodes"]}


# --- Quellen ---------------------------------------------------------------------------------

def test_z2m_map_directions_and_extras():
    value = {"nodes": [{"ieeeAddr": f"0x{C}", "friendlyName": "Coordinator", "type": "Coordinator"},
                       {"ieeeAddr": f"0x{R1}", "friendlyName": "Lampe", "type": "Router", "failed": ["lqi"]},
                       {"ieeeAddr": f"0x{E1}", "friendlyName": "Sensor", "type": "EndDevice"}],
             "links": [{"sourceIeeeAddr": f"0x{E1}", "targetIeeeAddr": f"0x{R1}", "lqi": 120, "relationship": 1},
                       {"source": {"ieeeAddr": f"0x{R1}"}, "target": {"ieeeAddr": f"0x{C}"}, "linkquality": 80, "relationship": 2}]}
    net = mesh_sources.from_z2m("zigbee2mqtt", {"network": {"channel": 20, "extended_pan_id": "0xdd"}},
                                [{"ieee_address": f"0x{E1}", "power_source": "Battery", "definition": {"vendor": "V", "model": "M"}}], value, {E1: "Bad"})
    by = {n["id"]: n for n in net["nodes"]}
    assert net["channel"] == 20 and by[R1]["failed"] and not by[C]["failed"]
    assert by[E1]["battery"] and by[E1]["area"] == "Bad" and by[E1]["model"] == "V M"
    assert net["links"] == [{"a": R1, "b": E1, "lqi": 120, "child": True}, {"a": C, "b": R1, "lqi": 80, "child": False}]


def test_zha_neighbors():
    dev = [{"ieee": "02:00:00:00:00:00:00:01", "device_type": "Coordinator", "name": "Stick", "neighbors": [
        {"ieee": "02:00:00:00:00:00:00:02", "lqi": "90", "relationship": "Child"}, {"ieee": "02:00:00:00:00:00:00:03", "lqi": None}]},
        {"ieee": "02:00:00:00:00:00:00:02", "device_type": "EndDevice", "user_given_name": "Taster", "device_reg_id": "d", "power_source": "Battery or Unknown"}]
    net = mesh_sources.from_zha(dev, 15, {"d": "Flur"})
    assert net["links"][0] == {"a": C, "b": R1, "lqi": 90, "child": True}
    taster = next(n for n in net["nodes"] if n["name"] == "Taster")
    assert taster["role"] == "end" and taster["battery"] and taster["area"] == "Flur"
    assert mesh_sources.from_zha([], None, {}) is None


def matter(nid, ext, role, table, xpan=0xAB, name="ha-thread", available=True):
    return {"node_id": nid, "available": available, "attributes": {
        "0/40/3": "Sensor", "0/51/0": [{"4": base64.b64encode(bytes.fromhex(ext)).decode(), "7": 4}],
        "0/53/0": 15, "0/53/1": role, "0/53/2": name, "0/53/4": xpan,
        "0/53/7": [{"0": int(o, 16), "5": lq, "6": avg, "7": last, "13": child} for o, lq, avg, last, child in table]}}


def test_thread_networks_merge_sources():
    datasets = [{"extended_pan_id": "00000000000000ab", "network_name": "ha-thread", "channel": 15, "preferred": True}]
    routers = [{"extended_address": C, "extended_pan_id": "00000000000000ab", "network_name": "ha-thread",
                "instance_name": "Home Assistant OpenThread Border Router #EE55", "vendor_name": "Home Assistant", "model_name": "OTBR"},
               {"extended_address": R2, "extended_pan_id": "00000000000000cd", "network_name": "fremd", "instance_name": "Box"}]
    nodes = [matter(7, E1, 2, [(C, 3, -19, -81, False)]),                      # Durchschnitt unbrauchbar
             matter(8, R1, 5, [(C, 3, -70, -72, False), (E2, 2, -83, -84, True)]),
             matter(9, E2, 2, [], xpan=0xEE, available=False),                   # altes Netz gleichen Namens
             {"node_id": 10, "attributes": {"0/40/3": "WLAN-Gerät"}}]
    nets = {n["name"]: n for n in mesh_sources.from_thread(datasets, routers, nodes, {7: {"name": "Fenster", "area": "Bad"}})}
    assert set(nets) == {"ha-thread", "fremd"} and nets["ha-thread"]["preferred"]
    ha = nets["ha-thread"]
    by = {n["id"]: n for n in ha["nodes"]}
    assert by[C]["role"] == "border_router" and by[C]["name"] == "Home Assistant OpenThread Border Router"
    assert by[E1]["name"] == "Fenster" and by[E1]["key"] == "mesh:matter7" and not by[E2]["available"]
    assert [x["rssi"] for x in ha["links"]] == [-81, -70, -83] and ha["links"][0]["parent"] and ha["links"][2]["child"]
    _n, items = one(ha)
    assert items[E1]["rating"] == "ausreichend" and items[E1]["path"] == [E1, C]
    assert items[E2]["path"] == [E2, R1, C]
    two = mesh.evaluate(Project(), {"networks": list(nets.values())}, None)
    assert any("2 " in f["text"] and "fremd" in f["text"] for f in two["findings"])


def test_thread_rssi():
    assert mesh_sources.thread_rssi(-19, -81) == -81 and mesh_sources.thread_rssi(-80, -84) == -80
    assert mesh_sources.thread_rssi(None, -60) == -60 and mesh_sources.thread_rssi(0, 127) is None


# --- Wege und Hinweise ---------------------------------------------------------------------------

def test_route_prefers_good_links_and_end_devices_do_not_relay():
    n, by = one(zigbee([(C, R1, 150, False), (R1, C, 120, False), (C, R2, 30, False), (R1, R2, 130, False), (R2, E1, 60, True)]))
    assert by[R2]["path"] == [R2, R1, C] and by[R2]["rating"] == "gut"            # zwei gute Verbindungen statt einer schwachen
    assert by[E1]["path"] == [E1, R2, R1, C] and by[E1]["rating"] == "ausreichend" and by[E1]["link"]["lqi"] == 60
    assert next(x for x in n["links"] if {x["a"], x["b"]} == {C, R1})["lqi"] == 120   # die schlechtere Seite zählt
    assert not next(x for x in n["links"] if {x["a"], x["b"]} == {C, R2})["used"]
    # R2 nur über das Endgerät E1 erreichbar: kein Weg
    n, by = one(zigbee([(C, E1, 200, True), (R2, E1, 200, False), (C, R1, 200, False)]))
    assert by[R2]["path"] == [] and by[R2]["rating"] is None
    assert any(R2 in f["nodes"] and f["level"] == "warn" for f in n["findings"])


def test_zero_lqi_is_no_value_and_unknown_neighbours_vanish():
    _n, by = one(zigbee([(C, R1, 0, False), (R1, C, 110, False), (R1, "0200000000000099", 0, False)]))
    assert by[R1]["rating"] == "gut" and "0200000000000099" not in by


def test_weak_failed_and_bottleneck_findings():
    extra = [f"02000000000001{i:02x}" for i in range(4)]
    nodes = [node(C, "coordinator"), node(R1, "router", name="Tor"), *[node(i, "router") for i in extra], node(E1, "end", name="Fühler"),
             node(R2, "router", name="Aus", failed=True)]
    links = [(C, R1, 150, False), *[(R1, i, 150, False) for i in extra], (extra[0], E1, 25, True)]
    n, by = one(zigbee(links, nodes))
    text = " ".join(f["text"] for f in n["findings"])
    assert by[E1]["rating"] == "schwach" and "Fühler" in text and "Aus" in text
    assert by[R1]["critical"] == 4 and any(f["nodes"][:1] == [R1] for f in n["findings"])


def test_same_names_get_their_area():
    nodes = [node(C, "coordinator"), node(E1, "end", name="Fenster", area="Bad"), node(E2, "end", name="Fenster", area="Büro")]
    n, _ = one(zigbee([(C, E1, 25, True), (C, E2, 200, True)], nodes))
    assert any("Fenster (Bad)" in f["text"] for f in n["findings"])


# --- Kanäle --------------------------------------------------------------------------------------

@pytest.mark.parametrize("ch", [15, 20, 25, 26])
def test_gaps_between_wlan_1_6_11(ch):
    assert not any(mesh.overlaps(ch, w) for w in (1, 6, 11))


def test_channel_plan_and_hint():
    f = box_floor("eg", 0, [])
    f.survey = [SurveyPoint(id="s", pos=(300, 300), others=[{"band": "2.4", "channel": 1, "rssi": -70}, {"band": "2.4", "channel": 1, "rssi": -72},
                                                              {"band": "2.4", "channel": 11, "rssi": -95}])]
    m = {"access_points": [{"name": "Box", "cells": [{"band": "2.4", "channel": 6}, {"band": "5", "channel": 36}]}]}
    net = zigbee([(C, R1, 150, False)], channel=17)
    res = mesh.evaluate(Project(floors=[f]), {"networks": [net]}, m)
    rows = {r["channel"]: r for r in res["channels"]["rows"]}
    assert rows[17]["own"] == [{"channel": 6, "aps": ["Box"]}] and rows[17]["nets"] == ["zigbee:1"]
    assert not rows[20]["own"] and rows[12]["foreign"] == 1 and rows[22]["foreign"] == 0
    assert mesh.free_channels(res["channels"], "zigbee:1")[:2] == [15, 20]
    assert any("20" in x["text"] and "Box" in x["text"] for x in res["networks"][0]["findings"])


# --- Plan: Plätze und Vorschlag ---------------------------------------------------------------------

def test_places_other_floors_and_shelly_twin():
    ieee = "aabbccfffeddee01"
    shelly = Placement(id="s", key="shelly:aabbccddee01", kind="shelly", label="Shelly", pos=(500, 600))
    coord = Placement(id="c", key=f"mesh:{C}", kind="mesh", label="K", pos=(300, 600))
    project = Project(floors=[box_floor("eg", 0, [coord]), box_floor("og", 1, [shelly], ref="eg")])
    net = zigbee([(C, ieee, 150, False)], [node(C, "coordinator"), node(ieee, "router")])
    res = mesh.evaluate(project, {"networks": [net]}, None, "eg")
    by = {n["id"]: n for n in res["networks"][0]["nodes"]}
    assert by[C]["here"] == [300, 600] and by[C]["level"] == 0
    assert by[ieee]["floor"] == "og" and by[ieee]["level"] == 1 and by[ieee]["here"] == [500, 600]
    keys = [d["key"] for d in mesh.catalog_items({"networks": [net]}, {"shelly:aabbccddee01"})]
    assert keys == [f"mesh:{C}"]


def test_suggest_router_between_network_and_weak_device():
    devs = [Placement(id="c", key=f"mesh:{C}", kind="mesh", label="K", pos=(300, 600)),
            Placement(id="e", key=f"mesh:{E1}", kind="mesh", label="F", pos=(1300, 600))]
    project = Project(floors=[box_floor("eg", 0, devs)])
    net = zigbee([(C, E1, 25, True)], [node(C, "coordinator"), node(E1, "end", name="Fühler"), node(E2, "end", name="Ohne Platz")])
    res = mesh.suggest_router(project, net, None)
    assert res["weak"] == 2 and res["unplaced"] == ["Ohne Platz"]
    assert res["place"]["helps"] == ["Fühler"] and 600 < res["place"]["pos"][0] < 1000        # etwa in der Mitte
    ok = zigbee([(C, E1, 200, True)], net["nodes"][:2])
    assert mesh.suggest_router(project, ok, None)["place"] is None
    assert mesh.suggest_router(Project(), net, None)["place"] is None


# --- API -------------------------------------------------------------------------------------------

def wait(client):  # noqa: F811
    for _ in range(100):
        r = client.get("/api/mesh").json()
        if not r["scan"]["running"]:
            return r
        time.sleep(0.02)
    raise AssertionError("Abfrage läuft noch")


def test_scan_runs_in_background_and_is_exported(client, monkeypatch, tmp_path):  # noqa: F811
    assert client.get("/api/mesh").json()["networks"] == []
    go = threading.Event()

    def fake(progress):
        progress("Schritt")
        go.wait(5)
        return {"version": 1, "timestamp": "2026-12-24T10:00:00+00:00", "networks": [zigbee([(C, R1, 150, False)])], "notes": []}

    monkeypatch.setattr(mesh_sources, "collect", fake)
    assert client.post("/api/mesh/scan").status_code == 202
    assert client.post("/api/mesh/scan").json()["running"]                         # zweiter Aufruf startet nichts Neues
    go.set()
    r = wait(client)
    assert r["measured_at"] and r["networks"][0]["name"] == "Z" and r["scan"]["error"] is None
    assert {d["kind"] for d in client.get("/api/devices/catalog").json()["devices"]} == {"mesh"}
    assert client.post("/api/mesh/zigbee:1/router").json()["weak"] == 2
    assert client.post("/api/mesh/x/router").status_code == 404
    assert (tmp_path / "projekt" / "netze.json").exists()

    def broken(_):
        raise hass.HassError("weg")

    monkeypatch.setattr(mesh_sources, "collect", broken)
    client.post("/api/mesh/scan")
    r = wait(client)
    assert r["scan"]["error"] == "weg" and r["networks"]                          # der letzte Stand bleibt


def test_demo_networks(client):  # noqa: F811
    client.post("/api/demo")
    r = client.get("/api/mesh").json()
    assert [n["tech"] for n in r["networks"]] == ["zigbee", "thread", "thread"]
    assert all(n["stats"]["placed"] == len(n["nodes"]) for n in r["networks"])
    weak = next(n for n in r["networks"] if n["stats"]["schwach"])
    assert client.post(f"/api/mesh/{weak['id']}/router").json()["place"]["helps"]
    assert client.post("/api/mesh/scan").status_code == 409
    client.delete("/api/demo")
    assert client.get("/api/mesh").json()["networks"] == []


# --- Zugang zu Home Assistant -------------------------------------------------------------------------

@pytest.fixture()
def fake_ha(monkeypatch):
    """Kleine HA-Nachbildung: Anmeldung, Register, ein Zigbee2MQTT; Ereignisse kommen vor der Antwort."""
    published = []

    def handler(ws):
        ws.send(json.dumps({"type": "auth_required"}))
        if json.loads(ws.recv())["access_token"] != "tok":
            ws.send(json.dumps({"type": "auth_invalid"}))
            return
        ws.send(json.dumps({"type": "auth_ok"}))
        subs = {}
        for raw in ws:
            m = json.loads(raw)
            i, kind = m["id"], m["type"]

            def event(sub, topic, payload):
                ws.send(json.dumps({"id": sub, "type": "event", "event": {"topic": topic, "payload": json.dumps(payload)}}))

            result = {"config/area_registry/list": [{"area_id": "b", "name": "Bad"}],
                      "config/device_registry/list": [{"id": "d", "name": "x", "area_id": "b", "identifiers": [["mqtt", f"zigbee2mqtt_0x{R1}"]]}],
                      "config_entries/get": [], "mqtt/subscribe": None, "call_service": {}}.get(kind, "?")
            if result == "?":
                ws.send(json.dumps({"id": i, "type": "result", "success": False, "error": {"code": "unknown_command", "message": "Unknown command."}}))
                continue
            if kind == "mqtt/subscribe":
                subs[m["topic"]] = i
                if m["topic"] == "+/bridge/info":
                    event(i, "zigbee2mqtt/bridge/info", {"coordinator": {"type": "x"}, "network": {"channel": 25, "extended_pan_id": "0x1"}})
                elif m["topic"].endswith("/bridge/devices"):
                    event(i, m["topic"], [])
            ws.send(json.dumps({"id": i, "type": "result", "success": True, "result": result}))
            if kind == "call_service":
                published.append(m["service_data"])
                ticket = json.loads(m["service_data"]["payload"])["transaction"]
                event(subs["zigbee2mqtt/bridge/response/networkmap"], "t", {"status": "ok", "transaction": ticket, "data": {"value": {
                    "nodes": [{"ieeeAddr": f"0x{C}", "type": "Coordinator"}, {"ieeeAddr": f"0x{R1}", "type": "Router", "friendlyName": "L"}],
                    "links": [{"sourceIeeeAddr": f"0x{R1}", "targetIeeeAddr": f"0x{C}", "lqi": 99, "relationship": 2}]}}})

    srv = serve(handler, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.socket.getsockname()[1]}"
    monkeypatch.setattr(catalog, "ha_access", lambda: (base, "tok"))
    monkeypatch.setattr(mesh_sources, "DISCOVER_S", 0.3)
    yield published
    srv.shutdown()


def test_collect_over_websocket(fake_ha):
    steps = []
    snap = mesh_sources.collect(steps.append)
    assert len(snap["networks"]) == 1 and snap["networks"][0]["channel"] == 25 and len(steps) == 2 and not snap["notes"]
    assert next(n for n in snap["networks"][0]["nodes"] if n["name"] == "L")["area"] == "Bad"
    assert [p["topic"] for p in fake_ha] == ["zigbee2mqtt/bridge/request/networkmap"]      # sonst nichts gesendet


def test_wrong_token_and_no_access(fake_ha, monkeypatch):
    base = catalog.ha_access()[0]
    monkeypatch.setattr(catalog, "ha_access", lambda: (base, "falsch"))
    with pytest.raises(hass.HassError) as e:
        hass.Hass()
    assert e.value.code == "auth"
    monkeypatch.setattr(catalog, "ha_access", lambda: None)
    with pytest.raises(hass.HassError):
        mesh_sources.collect()
