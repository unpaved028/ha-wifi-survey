"""Zigbee- und Thread-Netze aus Home Assistant lesen (Entscheidung 0020).

Quellen, alle über die Schnittstellen von HA (hass.py):
- **Zigbee2MQTT:** Netzkarte über MQTT (``<topic>/bridge/request/networkmap``), auch mehrere Instanzen. Zigbee2MQTT fragt dafür
  jeden Router nach seinen Nachbarn, das dauert je nach Netz ein bis mehrere Minuten.
- **ZHA:** Geräte mit Nachbarn (``zha/devices``), aus dem letzten Scan von ZHA.
- **Thread:** bekannte Netze (``thread/list_datasets``) und Border Router (``thread/discover_routers``); Verbindungen aus den
  Nachbartabellen der Matter-Geräte (Cluster 53, Diagnose der Matter-Integration).

Ergebnis ist eine einheitliche Aufnahme (Schnappschuss) ohne Schlüssel und Zugangsdaten:
{"version", "timestamp", "networks": [{"id", "tech", "name", "channel", "source", "nodes", "links"}], "notes"}
- node: id (IEEE- bzw. erweiterte Adresse, 16 Hex-Zeichen), key (Schlüssel zum Platzieren), name, area, model, role
  (coordinator, border_router, router, end, unknown), battery, available, failed
- link: a misst b: lqi (Zigbee, 0–255) oder rssi (Thread, dBm) und lq (Thread, 0–3); child: b hängt als Endgerät an a
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime

from .hass import Hass, HassError
from .i18n import N_, tr

SNAPSHOT_VERSION = 1
MAP_TIMEOUT_S = 900         # Netzkarte von Zigbee2MQTT: große Netze brauchen mehrere Minuten
DISCOVER_S = 4              # so lange auf Border Router und Zigbee2MQTT-Instanzen warten
RSSI_RANGE = (-120, -10)
Z2M_ROLES = {"Coordinator": "coordinator", "Router": "router", "EndDevice": "end"}
# Matter, Cluster 53 (Thread Network Diagnostics): RoutingRole
THREAD_ROLES = {2: "end", 3: "end", 4: "end", 5: "router", 6: "router"}


def hex16(v) -> str:
    """Adresse als 16 Hex-Zeichen, aus Zahl, „0x…“ oder „aa:bb:…“."""
    if isinstance(v, int):
        return f"{v & 0xFFFFFFFFFFFFFFFF:016x}"
    return re.sub(r"[^0-9a-f]", "", str(v or "").lower().removeprefix("0x")).zfill(16)


def _registry(ha: Hass) -> list[dict]:
    """Geräte in HA mit Namen, Bereich und Kennungen."""
    areas = {a["area_id"]: a["name"] for a in ha.call("config/area_registry/list") or []}
    return [{"id": d.get("id"), "name": d.get("name_by_user") or d.get("name") or "", "area": areas.get(d.get("area_id"), ""),
             "identifiers": [[str(x) for x in i] for i in d.get("identifiers") or []]}
            for d in ha.call("config/device_registry/list") or []]


# --- Zigbee2MQTT ---------------------------------------------------------------------------

def from_z2m(topic: str, info: dict, devices: list[dict], value: dict, areas: dict[str, str]) -> dict:
    """Ein Netz aus der Netzkarte (``type: raw``) und der Geräteliste von Zigbee2MQTT."""
    extra = {hex16(d.get("ieee_address")): d for d in devices}
    net = info.get("network") or {}
    nodes = []
    for n in value.get("nodes") or []:
        ieee = hex16(n.get("ieeeAddr"))
        d = extra.get(ieee, {})
        definition = d.get("definition") or n.get("definition") or {}
        role = Z2M_ROLES.get(n.get("type"), "unknown")
        nodes.append({"id": ieee, "key": f"mesh:{ieee}", "name": n.get("friendlyName") or ieee, "area": areas.get(ieee, ""),
                      "model": " ".join(x for x in (definition.get("vendor"), definition.get("model")) if x) or n.get("modelID") or "",
                      "role": role, "battery": d.get("power_source") == "Battery", "available": True,
                      "failed": "lqi" in (n.get("failed") or [])})
    links = []
    for x in value.get("links") or []:
        # target hat source in seiner Nachbartabelle; relationship: 0 = Elternknoten, 1 = Kind, 2 = Geschwister
        a, b = hex16(x.get("targetIeeeAddr") or (x.get("target") or {}).get("ieeeAddr")), hex16(x.get("sourceIeeeAddr") or (x.get("source") or {}).get("ieeeAddr"))
        links.append({"a": a, "b": b, "lqi": int(x.get("lqi") or x.get("linkquality") or 0), "child": x.get("relationship") == 1})
    return {"id": f"zigbee:{hex16(net.get('extended_pan_id') or topic)}", "tech": "zigbee",
            "name": "Zigbee2MQTT" if topic == "zigbee2mqtt" else f"Zigbee2MQTT ({topic})",
            "channel": net.get("channel"), "source": "z2m", "nodes": nodes, "links": links}


def _payload(event: dict):
    try:
        return json.loads(event.get("payload") or "null")
    except ValueError:
        return None


def z2m_networks(ha: Hass, registry: list[dict], notes: list[str], progress: Callable[[str], None]) -> list[dict]:
    try:
        sub = ha.subscribe("mqtt/subscribe", topic="+/bridge/info")
    except HassError:
        return []       # ohne MQTT in HA gibt es kein Zigbee2MQTT
    found: dict[str, dict] = {}
    for e in ha.events(sub, DISCOVER_S):
        p = _payload(e)
        if isinstance(p, dict) and p.get("coordinator"):
            found[str(e.get("topic", "")).removesuffix("/bridge/info")] = p
    areas = {}
    for d in registry:
        for i in d["identifiers"]:
            if len(i) == 2 and i[0] == "mqtt" and (m := re.search(r"0x([0-9a-fA-F]{16})$", i[1])):
                areas[m.group(1).lower()] = d["area"]
    out = []
    for topic, info in sorted(found.items()):
        progress(tr("Zigbee2MQTT fragt alle Router nach ihren Nachbarn. Das kann einige Minuten dauern."))
        sub = ha.subscribe("mqtt/subscribe", topic=f"{topic}/bridge/devices")
        devices = next((p for e in ha.events(sub, DISCOVER_S) if isinstance(p := _payload(e), list)), [])
        sub = ha.subscribe("mqtt/subscribe", topic=f"{topic}/bridge/response/networkmap")
        ticket = secrets.token_hex(6)
        ha.call("call_service", domain="mqtt", service="publish", service_data={
            "topic": f"{topic}/bridge/request/networkmap",
            "payload": json.dumps({"type": "raw", "routes": False, "transaction": ticket})})
        answer = next((p for e in ha.events(sub, MAP_TIMEOUT_S) if isinstance(p := _payload(e), dict)
                       and p.get("transaction", ticket) == ticket), None)
        if not answer or answer.get("status") != "ok":
            notes.append(tr("{name}: keine Netzkarte erhalten ({error}).", name=topic, error=(answer or {}).get("error") or tr("keine Antwort")))
            continue
        out.append(from_z2m(topic, info, devices, (answer.get("data") or {}).get("value") or {}, areas))
    return out


# --- ZHA -----------------------------------------------------------------------------------

def from_zha(devices: list[dict], channel: int | None, areas: dict[str, str]) -> dict | None:
    """Ein Netz aus ``zha/devices``: je Gerät die Nachbarn aus dem letzten Scan von ZHA."""
    nodes, links = [], []
    for d in devices:
        ieee = hex16(d.get("ieee"))
        role = Z2M_ROLES.get(d.get("device_type"), "unknown")
        nodes.append({"id": ieee, "key": f"mesh:{ieee}", "name": d.get("user_given_name") or d.get("name") or ieee,
                      "area": areas.get(d.get("device_reg_id") or "", ""),
                      "model": " ".join(x for x in (d.get("manufacturer"), d.get("model")) if x),
                      "role": role, "battery": "battery" in str(d.get("power_source") or "").lower(),
                      "available": bool(d.get("available", True)), "failed": False})
        for n in d.get("neighbors") or []:
            try:
                lqi = int(n.get("lqi") or 0)
            except (TypeError, ValueError):
                continue
            links.append({"a": ieee, "b": hex16(n.get("ieee")), "lqi": lqi, "child": str(n.get("relationship")).lower() == "child"})
    if not nodes:
        return None
    root = next((n["id"] for n in nodes if n["role"] == "coordinator"), "zha")
    return {"id": f"zigbee:{root}", "tech": "zigbee", "name": "ZHA", "channel": channel, "source": "zha", "nodes": nodes, "links": links}


def zha_networks(ha: Hass, registry: list[dict], notes: list[str]) -> list[dict]:
    try:
        devices = ha.call("zha/devices")
    except HassError:
        return []       # ZHA nicht eingerichtet
    channel = None
    try:
        # Die Antwort enthält auch den Netzschlüssel: nur den Kanal übernehmen
        channel = (((ha.call("zha/network/settings") or {}).get("settings") or {}).get("network_info") or {}).get("channel")
    except HassError:
        pass
    net = from_zha(devices or [], channel, {d["id"]: d["area"] for d in registry})
    if net and not net["links"]:
        notes.append(tr("ZHA: noch keine Nachbarn bekannt. In Home Assistant unter Zigbee → Visualisierung die Topologie aktualisieren."))
    return [net] if net else []


# --- Thread --------------------------------------------------------------------------------

def thread_rssi(avg, last) -> int | None:
    """Signal einer Verbindung in dBm. Manche Batteriegeräte melden als Durchschnitt Unsinn (z. B. −19 dBm bei zuletzt −81):
    Weicht er stark ab, zählt der letzte Wert."""
    ok = [v for v in (avg, last) if isinstance(v, int) and RSSI_RANGE[0] <= v <= RSSI_RANGE[1]]
    if len(ok) == 2:
        return ok[1] if abs(ok[0] - ok[1]) > 15 else ok[0]
    return ok[0] if ok else None


def _own_address(attrs: dict) -> str | None:
    """Erweiterte Adresse des Geräts im Thread-Netz (General Diagnostics, NetworkInterfaces mit Typ 4 = Thread)."""
    for i in attrs.get("0/51/0") or []:
        if isinstance(i, dict) and i.get("7") == 4 and i.get("4"):
            try:
                raw = base64.b64decode(i["4"])
            except ValueError:
                continue
            if len(raw) == 8:
                return raw.hex()
    return None


def from_thread(datasets: list[dict], routers: list[dict], matter: list[dict], devices: dict[int, dict]) -> list[dict]:
    """Thread-Netze: bekannte Netze, gefundene Border Router und Matter-Geräte, zusammengeführt über die erweiterte PAN-ID.
    devices: Matter-Knotennummer → Gerät in HA (Name, Bereich)."""
    nets: dict[str, dict] = {}

    def net(xpan, name=None, channel=None) -> dict:
        x = hex16(xpan)
        n = nets.setdefault(x, {"id": f"thread:{x}", "tech": "thread", "name": "", "channel": None, "source": "matter",
                                "preferred": False, "nodes": [], "links": []})
        n["name"] = n["name"] or name or ""
        n["channel"] = n["channel"] or channel
        return n

    for d in datasets:
        n = net(d.get("extended_pan_id"), d.get("network_name"), d.get("channel"))
        n["preferred"] = n["preferred"] or bool(d.get("preferred"))
    for r in routers:
        ext = r.get("extended_address")
        if not ext or not r.get("extended_pan_id"):
            continue
        i = hex16(ext)
        n = net(r["extended_pan_id"], r.get("network_name"))
        if any(x["id"] == i for x in n["nodes"]):
            continue
        name = re.sub(r"\s*#[0-9A-Fa-f]{4}$", "", r.get("instance_name") or "") or r.get("model_name") or "Border Router"
        n["nodes"].append({"id": i, "key": f"mesh:{i}", "name": name, "area": "",
                           "model": " ".join(x for x in (r.get("vendor_name"), r.get("model_name")) if x), "role": "border_router",
                           "battery": False, "available": True, "failed": False})
    for m in matter:
        a = m.get("attributes") or {}
        ext, xpan = _own_address(a), a.get("0/53/4")
        if not ext or not xpan:
            continue        # Matter über WLAN oder Ethernet
        n = net(xpan, a.get("0/53/2"), a.get("0/53/0"))
        nid = int(m.get("node_id") or 0)
        dev = devices.get(nid, {})
        have = next((x for x in n["nodes"] if x["id"] == ext), None)
        node = {"id": ext, "key": f"mesh:matter{nid}", "name": dev.get("name") or a.get("0/40/5") or a.get("0/40/3") or f"Matter {nid}",
                "area": dev.get("area") or "", "model": " ".join(x for x in (a.get("0/40/1"), a.get("0/40/3")) if x),
                "role": THREAD_ROLES.get(a.get("0/53/1"), "unknown"), "battery": "0/47/12" in a or a.get("0/53/1") == 2,
                "available": bool(m.get("available", True)), "failed": False}
        if have:
            have.update({k: v for k, v in node.items() if k in ("name", "area", "key") and v})   # Border Router, der auch Matter spricht
        else:
            n["nodes"].append(node)
        sleepy = a.get("0/53/1") in (2, 3, 4)
        for t in a.get("0/53/7") or []:
            other = hex16(t.get("0"))
            rssi = thread_rssi(t.get("6"), t.get("7"))
            link = {"a": ext, "b": other, "rssi": rssi, "lq": t.get("5"), "child": bool(t.get("13"))}
            if sleepy:      # das Endgerät nennt seinen Elternknoten: Richtung wie „Elternknoten hat Kind“
                link["parent"] = True
            n["links"].append(link)
    # Ein nicht erreichbares Gerät nennt sein Netz vom letzten Kontakt. Hieß es wie ein heutiges Netz und kennt es sonst niemand,
    # wurde das Netz inzwischen neu angelegt: kein zweites Netz daraus machen
    live = {k for k, n in nets.items() if any(x["available"] or x["role"] == "border_router" for x in n["nodes"])
            or any(hex16(d.get("extended_pan_id")) == k for d in datasets)}
    for k in [k for k in nets if k not in live]:
        same = next((nets[j] for j in live if nets[j]["name"] == nets[k]["name"]), None)
        if same:
            same["nodes"] += nets.pop(k)["nodes"]
    return [n for n in nets.values() if n["nodes"] or n["name"]]


def _matter_nodes(ha: Hass) -> list[dict]:
    out = []
    for e in ha.call("config_entries/get", domain="matter") or []:
        if e.get("state") != "loaded":
            continue
        data = (ha.get(f"/api/diagnostics/config_entry/{e['entry_id']}") or {}).get("data") or {}
        nodes = (data.get("server") or {}).get("nodes") or []
        out += list(nodes.values()) if isinstance(nodes, dict) else nodes
    return out


def thread_networks(ha: Hass, registry: list[dict], notes: list[str]) -> list[dict]:
    try:
        datasets = (ha.call("thread/list_datasets") or {}).get("datasets") or []
        sub = ha.subscribe("thread/discover_routers")
        routers = [e.get("data") or {} for e in ha.events(sub, DISCOVER_S) if e.get("type") == "router_discovered"]
    except HassError:
        datasets, routers = [], []       # Thread-Integration nicht eingerichtet
    try:
        matter = _matter_nodes(ha)
    except HassError as e:
        matter = []
        notes.append(tr("Matter: Diagnose nicht lesbar ({error}).", error=e))
    devices = {}
    for d in registry:
        for i in d["identifiers"]:
            if len(i) == 2 and i[0] == "matter" and (m := re.match(r"deviceid_[0-9A-Fa-f]+-([0-9A-Fa-f]+)-", i[1])):
                devices[int(m.group(1), 16)] = d
    return from_thread(datasets, routers, matter, devices)


# -------------------------------------------------------------------------------------------

STEP_START = N_("Home Assistant wird nach Zigbee- und Thread-Netzen gefragt.")


def collect(progress: Callable[[str], None] = lambda _: None) -> dict:
    """Alle Netze einmal aufnehmen."""
    notes: list[str] = []
    progress(tr(STEP_START))
    t0 = time.monotonic()
    with Hass() as ha:
        registry = _registry(ha)
        nets = thread_networks(ha, registry, notes)
        nets += zha_networks(ha, registry, notes)
        nets += z2m_networks(ha, registry, notes, progress)
    nets.sort(key=lambda n: (n["tech"] != "zigbee", n["name"]))
    return {"version": SNAPSHOT_VERSION, "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
            "duration_s": round(time.monotonic() - t0), "networks": nets, "notes": notes}
