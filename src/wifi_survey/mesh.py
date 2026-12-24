"""Auswertung der Zigbee- und Thread-Netze (Entscheidung 0020): Verbindungen, Wege, Hinweise, Kanäle, Platz für einen Router.

Anders als WLAN sind beide Mesh-Netze: Es zählt nicht das Signal eines Senders, sondern der Weg über mehrere Geräte bis zum
Koordinator (Zigbee) oder zu einem Border Router (Thread).

Güte einer Verbindung, gleiche vier Stufen wie beim WLAN:
- **Thread:** Signal in dBm aus den Nachbartabellen. Stufen nach dem Abstand zum Rauschen, wie ihn Thread selbst in seine
  Link-Qualität 3/2/1 übersetzt; Grenzen an den Nachbartabellen des Testhauses geprüft (24.12.2026, 84 Verbindungen).
- **Zigbee:** LQI von 0 bis 255. Kein dBm und je Funkchip anders berechnet, die Stufen sind deshalb nur eine grobe Einordnung.
Messen beide Seiten, zählt die schlechtere; 0 heißt „kein Wert“ (veralteter Eintrag), solange die andere Seite etwas empfängt.

Der **Weg** ist der günstigste aus den gemeldeten Verbindungen (Kosten je Stufe wie bei Thread: 1, 2, 4). Das Netz selbst kann
gerade einen anderen nehmen. Weiterleiten können nur Router, Koordinator und Border Router.
"""

from __future__ import annotations

import heapq
import json
import os
from pathlib import Path

import numpy as np

from . import evaluate as ev
from .catalog import norm_mac
from .i18n import join, ntr, tr
from .models import Floor, Project

RATINGS = ("gut", "ausreichend", "schwach", "kritisch")
RSSI_LIMITS = (-78, -88, -96)       # dBm (Thread, IEEE 802.15.4)
LQI_LIMITS = (100, 50, 20)          # LQI (Zigbee)
COST = {"gut": 1, "ausreichend": 2, "schwach": 4, "kritisch": 32}
ROOTS = ("coordinator", "border_router")
CRITICAL_LOSS = 3                   # ab so vielen Geräten ohne Ersatzweg gilt ein Router als Engstelle
# Platz für einen zusätzlichen Router: Signal in 1 m Abstand. Annahme wie der Startwert beim WLAN; platzierte Thread-Geräte mit
# gemessenen Verbindungen verschieben ihn (Gewicht der Annahme: P0_N Werte)
P0 = ev.DEFAULT_P0
P0_N = 3
UPLINK_MIN = -75                    # so stark muss der neue Router das Netz empfangen
REACH_MIN = RSSI_LIMITS[0]          # so stark muss er die schwachen Geräte erreichen
CAND_STEP = 5                       # jede fünfte Zelle des Auswertungsrasters (1 m)

CHANNELS = range(11, 27)
PREFERRED = (15, 20, 25)            # Lücken zwischen den WLAN-Kanälen 1, 6 und 11; 26 können nicht alle Geräte
WLAN_HALF_MHZ, MESH_HALF_MHZ = 10, 1
FOREIGN_MIN_DBM = -85               # schwächere fremde WLAN-Netze zählen im Kanalplan nicht


# --- Schnappschuss ---------------------------------------------------------------------------

def path(root: Path) -> Path:
    return root / "netze.json"      # im Projektordner: gehört zu Export und Import


def load(root: Path) -> dict | None:
    try:
        return json.loads(path(root).read_text())
    except (OSError, ValueError):
        return None


def save(root: Path, snapshot: dict) -> None:
    tmp = path(root).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False))
    os.replace(tmp, path(root))


# --- Verbindungen und Wege ---------------------------------------------------------------------

def _stage(v: float, limits) -> str:
    return next((r for r, lim in zip(RATINGS, limits, strict=False) if v >= lim), RATINGS[3])


def rate(tech: str, values: list[dict]) -> tuple[str, dict]:
    """Güte aus den Werten beider Seiten: (Stufe, {"rssi" | "lqi" | "lq": Wert})."""
    if tech == "thread":
        rssi = [v["rssi"] for v in values if v.get("rssi") is not None]
        if rssi:
            return _stage(min(rssi), RSSI_LIMITS), {"rssi": min(rssi)}
        lq = [v["lq"] for v in values if v.get("lq") is not None]
        return (RATINGS[3 - max(0, min(3, min(lq)))], {"lq": min(lq)}) if lq else (RATINGS[3], {})
    lqi = [v["lqi"] for v in values if v.get("lqi")]
    return (_stage(min(lqi), LQI_LIMITS), {"lqi": min(lqi)}) if lqi else (RATINGS[3], {"lqi": 0})


def edges(net: dict) -> dict[tuple[str, str], dict]:
    """Verbindungen ohne Richtung: {(a, b): {"rating", "rssi"/"lqi", "child": Endgerät oder None}}."""
    both: dict[tuple[str, str], list[dict]] = {}
    child: dict[tuple[str, str], str] = {}
    for x in net["links"]:
        a, b = x["a"], x["b"]
        if a == b:
            continue
        key = (min(a, b), max(a, b))
        both.setdefault(key, []).append(x)
        if x.get("parent"):
            child[key] = a
        elif x.get("child"):
            child.setdefault(key, b)
    out = {}
    for key, vals in both.items():
        r, v = rate(net["tech"], vals)
        out[key] = {"rating": r, **v, "child": child.get(key)}
    return out


def _worse(a: str, b: str) -> str:
    return max(a, b, key=RATINGS.index)


def routes(nodes: dict[str, dict], links: dict[tuple[str, str], dict], without: str | None = None) -> dict[str, dict]:
    """Günstigster Weg je Gerät zur Wurzel: {id: {"path": [id … Wurzel], "rating": schlechteste Verbindung, "cost"}}."""
    near: dict[str, list[tuple[str, dict]]] = {}
    for (a, b), e in links.items():
        if without in (a, b) or (e["rating"] == RATINGS[3] and e["child"] is None):
            continue        # kaum hörbare Nachbarn sind kein Weg; ein Endgerät hängt trotzdem an seinem Elternknoten
        near.setdefault(a, []).append((b, e))
        near.setdefault(b, []).append((a, e))
    best: dict[str, dict] = {}
    heap = []
    for i, n in nodes.items():
        if n["role"] in ROOTS and i != without:
            best[i] = {"path": [i], "rating": RATINGS[0], "cost": 0}
            heapq.heappush(heap, (0, i))
    done = set()
    while heap:
        cost, i = heapq.heappop(heap)
        if i in done:
            continue
        done.add(i)
        if nodes[i]["role"] == "end":
            continue        # Endgeräte leiten nicht weiter
        for j, e in near.get(i, []):
            if j not in nodes or j in done:
                continue
            if nodes[j]["role"] == "end" and e["child"] != j and any(x["child"] == j for _, x in near.get(j, [])):
                continue    # sein Elternknoten ist bekannt: nur dieser Weg zählt
            c = cost + COST[e["rating"]]
            if j not in best or c < best[j]["cost"]:
                best[j] = {"path": [j, *best[i]["path"]], "rating": _worse(best[i]["rating"], e["rating"]), "cost": c}
                heapq.heappush(heap, (c, j))
    return best


def bottlenecks(nodes: dict[str, dict], links: dict, way: dict[str, dict]) -> dict[str, list[str]]:
    """Router, ohne die mehrere andere Router keinen Weg mehr haben: {id: [abgehängte Router]}. Endgeräte zählen nicht:
    Fällt ihr Elternknoten aus, suchen sie sich einen anderen, den man hier nicht kennt."""
    relays = [i for i, n in nodes.items() if n["role"] in ("router", "unknown") and i in way]
    out = {}
    for r in relays:
        if not any(r in way[o]["path"][1:] for o in relays if o != r):
            continue
        rest = routes(nodes, links, without=r)
        lost = [o for o in relays if o != r and o not in rest]
        if len(lost) >= CRITICAL_LOSS:
            out[r] = lost
    return out


# --- Platz im Haus -----------------------------------------------------------------------------

def _twin_mac(ieee: str) -> str | None:
    """MAC-Adresse zu einer IEEE-Adresse mit „fffe“ in der Mitte (z. B. Shellys mit Zigbee und WLAN)."""
    return ieee[:6] + ieee[10:] if ieee[6:10] == "fffe" else None


def places(project: Project, net: dict) -> dict[str, tuple[Floor, tuple[float, float]]]:
    """Platzierte Geräte des Netzes: id → (Stockwerk, Platz im Bild). Ein Shelly, der schon als WLAN-Gerät im Plan steht, zählt mit."""
    by_key = {d.key: (f, d.pos) for f in project.floors for d in f.devices}
    by_mac = {norm_mac(k.split(":", 1)[1]): v for k, v in by_key.items() if k.split(":", 1)[0] in ("shelly", "client")}
    out = {}
    for n in net["nodes"]:
        hit = by_key.get(n["key"]) or by_mac.get(_twin_mac(n["id"]) or "-")
        if hit:
            out[n["id"]] = hit
    return out


# --- Kanäle ------------------------------------------------------------------------------------

def mesh_mhz(channel: int) -> int:
    return 2405 + 5 * (channel - 11)


def wlan_mhz(channel: int) -> int:
    return 2407 + 5 * channel


def overlaps(channel: int, wlan_channel: int) -> bool:
    return abs(mesh_mhz(channel) - wlan_mhz(wlan_channel)) < WLAN_HALF_MHZ + MESH_HALF_MHZ


def channel_plan(project: Project, m: dict | None, nets: list[dict]) -> dict:
    """Zigbee- und Thread-Kanäle 11–26 gegen die eigenen WLAN-Kanäle (Messlauf) und fremde Netze (Rundgang mit dem Handy)."""
    own: dict[int, list[str]] = {}
    for ap in (m or {}).get("access_points", []):
        for c in ap.get("cells", []):
            if c.get("band") == "2.4" and isinstance(c.get("channel"), int) and 1 <= c["channel"] <= 13:
                own.setdefault(c["channel"], []).append(ap.get("name") or "?")
    foreign: dict[int, int] = {}       # je WLAN-Kanal: an wie vielen Messpunkten ein fremdes Netz zu hören war
    for f in project.floors:
        for sp in f.survey:
            heard = {o.get("channel") for o in sp.others if o.get("band") == "2.4" and (o.get("rssi") or -999) >= FOREIGN_MIN_DBM}
            for ch in heard:
                if isinstance(ch, int) and 1 <= ch <= 13:
                    foreign[ch] = foreign.get(ch, 0) + 1
    rows = []
    for ch in CHANNELS:
        rows.append({"channel": ch,
                     "own": [{"channel": w, "aps": sorted(set(a))} for w, a in sorted(own.items()) if overlaps(ch, w)],
                     "foreign": max([n for w, n in foreign.items() if overlaps(ch, w)], default=0),
                     "nets": [n["id"] for n in nets if n.get("channel") == ch]})
    return {"rows": rows, "wlan": sorted(own), "known": bool(own), "foreign_known": bool(foreign)}


def free_channels(plan: dict, net_id: str) -> list[int]:
    """Kanäle ohne eigenes WLAN und ohne ein anderes Mesh-Netz, die besten zuerst."""
    ok = [r for r in plan["rows"] if not r["own"] and not [x for x in r["nets"] if x != net_id]]
    return [r["channel"] for r in sorted(ok, key=lambda r: (r["channel"] == 26, r["foreign"], r["channel"] not in PREFERRED, r["channel"]))]


# --- Hinweise ----------------------------------------------------------------------------------

def _findings(net: dict, nodes: dict[str, dict], way: dict, critical: dict, plan: dict) -> list[dict]:
    out = []

    def add(level: str, text: str, ids=()) -> None:
        out.append({"level": level, "text": text, "nodes": list(ids)})

    twice = {n["name"] for n in nodes.values() if sum(o["name"] == n["name"] for o in nodes.values()) > 1}

    def name(i: str) -> str:
        n = nodes[i]
        return f"{n['name']} ({n['area']})" if n["name"] in twice and n["area"] else n["name"]

    def names(ids) -> str:
        return join([name(i) for i in ids], 5)

    root = tr("Koordinator") if net["tech"] == "zigbee" else tr("Border Router")
    if not net["links"]:
        add("info", tr("Für dieses Netz sind keine Verbindungen bekannt, nur Name und Kanal."))
        return out
    if not any(n["role"] in ROOTS for n in nodes.values()):
        add("warn", tr("Kein {root} gefunden. Ohne ihn lassen sich keine Wege berechnen.", root=root))
    off = [i for i, n in nodes.items() if not n["available"]]
    if off:
        add("warn", ntr("{n} Gerät ist nicht erreichbar: {names}. Die Werte stammen vom letzten Kontakt.",
                        "{n} Geräte sind nicht erreichbar: {names}. Die Werte stammen vom letzten Kontakt.", len(off), names=names(off)), off)
    failed = [i for i, n in nodes.items() if n.get("failed")]
    if failed:
        add("warn", ntr("{n} Router hat auf die Abfrage nicht geantwortet: {names}. Ist er vom Strom getrennt (z. B. per Wandschalter)?",
                        "{n} Router haben auf die Abfrage nicht geantwortet: {names}. Sind sie vom Strom getrennt (z. B. per Wandschalter)?",
                        len(failed), names=names(failed)), failed)
    lost = [i for i, n in nodes.items() if i not in way and n["role"] == "router" and i not in off and i not in failed]
    if lost:
        add("warn", ntr("{n} Router ohne brauchbaren Weg zum {root}: {names}.", "{n} Router ohne brauchbaren Weg zum {root}: {names}.",
                        len(lost), root=root, names=names(lost)), lost)
    weak = [i for i, w in way.items() if w["rating"] in RATINGS[2:] and i not in off]
    if weak:
        add("warn", ntr("{n} Gerät mit schwachem Weg: {names}. Ein Router (z. B. Zwischenstecker) auf halber Strecke hilft.",
                        "{n} Geräte mit schwachem Weg: {names}. Ein Router (z. B. Zwischenstecker) auf halber Strecke hilft.",
                        len(weak), names=names(weak)), weak)
    silent = [i for i, n in nodes.items() if i not in way and n["role"] == "end" and i not in off]
    if silent:
        add("info", ntr("{n} Endgerät ohne bekannten Elternknoten: {names}. Kein Router führt es in seiner Nachbartabelle; schlafende "
                        "Geräte fehlen dort manchmal.",
                        "{n} Endgeräte ohne bekannten Elternknoten: {names}. Kein Router führt sie in seiner Nachbartabelle; schlafende "
                        "Geräte fehlen dort manchmal.", len(silent), names=names(silent)), silent)
    for i, gone in sorted(critical.items(), key=lambda x: -len(x[1])):
        add("info", tr("Engstelle: Fällt „{name}“ aus, haben {n} Router keinen anderen brauchbaren Weg ({names}).",
                       name=name(i), n=len(gone), names=names(gone)), [i, *gone])
    if net["tech"] == "thread" and sum(n["role"] == "border_router" for n in nodes.values()) == 1:
        add("info", tr("Nur ein Border Router: Fällt er aus, sind alle Geräte dieses Thread-Netzes offline. Ein zweiter im selben Netz übernimmt dann."))
    row = next((r for r in plan["rows"] if r["channel"] == net.get("channel")), None)
    if row and row["own"]:
        free = free_channels(plan, net["id"])
        text = tr("Kanal {ch} liegt im eigenen WLAN-Kanal {wlan} ({aps}).", ch=row["channel"],
                  wlan=", ".join(str(x["channel"]) for x in row["own"]), aps=join(sorted({a for x in row["own"] for a in x["aps"]})))
        if free:
            text += " " + tr("Frei von eigenem WLAN: {free}. Bei schwachen Verbindungen lohnt ein Wechsel; einzelne Geräte müssen danach "
                             "unter Umständen neu angelernt werden.", free=", ".join(map(str, free[:3])))
        add("warn" if weak else "info", text)
    return out


def network_findings(nets: list[dict]) -> list[dict]:
    """Hinweise über alle Netze hinweg."""
    out = []
    thread = [n for n in nets if n["tech"] == "thread"]
    if len(thread) > 1:
        main = next((n for n in thread if n.get("preferred")), None)
        out.append({"level": "warn", "nodes": [], "text": tr(
            "{n} getrennte Thread-Netze: {names}. Geräte verschiedener Netze leiten nicht füreinander weiter. Border Router lassen sich oft in ein "
            "gemeinsames Netz aufnehmen (Home Assistant: Einstellungen → Geräte & Dienste → Thread).", n=len(thread),
            names=join([n["name"] or "?" for n in thread]))
            + (" " + tr("Bevorzugt in Home Assistant: {name}.", name=main["name"]) if main else "")})
    by_ch: dict[int, list[str]] = {}
    for n in nets:
        if n.get("channel"):
            by_ch.setdefault(n["channel"], []).append(n["name"])
    for ch, names in sorted(by_ch.items()):
        if len(names) > 1:
            out.append({"level": "info", "nodes": [], "text": tr("{names} teilen sich Kanal {ch}. Verschiedene Kanäle entlasten beide.",
                                                                 names=join(names), ch=ch)})
    return out


# --- Auswertung --------------------------------------------------------------------------------

def evaluate(project: Project, snapshot: dict | None, m: dict | None, floor_id: str | None = None) -> dict:
    """Alle Netze für die Oberfläche. Mit floor_id kommt je platziertem Gerät sein Platz in diesem Stockwerkbild dazu (here),
    auch für Geräte anderer, ausgerichteter Stockwerke."""
    nets = (snapshot or {}).get("networks") or []
    plan = channel_plan(project, m, nets)
    b = ev.Building(project)
    shown = next((f for f in b.floors if f.id == floor_id), None)
    out = []
    for net in nets:
        nodes = {n["id"]: dict(n) for n in net["nodes"]}
        for x in net["links"]:          # Nachbarn, die keine Quelle nennt (fremde Border Router, Geräte anderer Systeme)
            for i in (x["a"], x["b"]):
                if i not in nodes:
                    nodes[i] = {"id": i, "key": f"mesh:{i}", "name": tr("Unbekanntes Gerät …{end}", end=i[-4:]), "area": "", "model": "",
                                "role": "unknown", "battery": False, "available": True, "failed": False}
        links = edges(net)
        way = routes(nodes, links)
        for i in [i for i, n in nodes.items() if n["role"] == "unknown" and i not in way]:
            nodes.pop(i)                # alter Eintrag oder zu schwach: sagt nichts
            links = {e: x for e, x in links.items() if i not in e}
        critical = bottlenecks(nodes, links, way)
        where = places(project, {"nodes": list(nodes.values())})
        used = set()
        for w in way.values():
            used |= {(min(p), max(p)) for p in zip(w["path"], w["path"][1:], strict=False)}
        items = []
        for i, n in nodes.items():
            w = way.get(i)
            first = links.get((min(i, w["path"][1]), max(i, w["path"][1]))) if w and len(w["path"]) > 1 else None
            item = {**n, "path": w["path"] if w else [], "rating": w["rating"] if w else None, "critical": len(critical.get(i, [])),
                    "link": {k: first[k] for k in ("rating", "rssi", "lqi", "lq") if k in first} if first else None,
                    "neighbors": sum(1 for e, x in links.items() if i in e and x["rating"] != RATINGS[3]), "floor": None, "floor_id": None}
            if i in where:
                f, pos = where[i]
                item.update(floor=f.name, floor_id=f.id)
                if shown and f.id == shown.id:
                    item["here"], item["level"] = list(pos), 0
                elif shown and f.scale and b.linked(f, shown):
                    item["here"] = [round(float(v), 1) for v in b.to_px(shown, b.to_m(f, [pos]))[0]]
                    item["level"] = f.level - shown.level
            items.append(item)
        order = {None: -1, **{r: 3 - k for k, r in enumerate(RATINGS)}}
        items.sort(key=lambda n: (n["role"] in ROOTS, order[n["rating"]], n["name"].lower()))
        rated = [n["rating"] for n in items if n["role"] not in ROOTS and n["role"] != "unknown"]
        out.append({**{k: net.get(k) for k in ("id", "tech", "name", "channel", "source")}, "preferred": net.get("preferred", False),
                    "nodes": items, "links": [{"a": a, "b": c, "used": (a, c) in used, **{k: v for k, v in e.items() if k != "child"}}
                                              for (a, c), e in links.items()],
                    "stats": {"devices": len(rated), "routers": sum(n["role"] == "router" for n in items),
                              "ends": sum(n["role"] == "end" for n in items), "placed": len(where),
                              **{r: rated.count(r) for r in RATINGS}, "unknown": rated.count(None)},
                    "findings": _findings(net, nodes, way, critical, plan)})
    return {"measured_at": (snapshot or {}).get("timestamp"), "notes": (snapshot or {}).get("notes") or [], "networks": out,
            "findings": network_findings(nets), "channels": plan}


def catalog_items(snapshot: dict | None, known: set[str]) -> list[dict]:
    """Geräte zum Platzieren. known: Schlüssel, die der Katalog schon führt (Shelly mit WLAN und Zigbee: nur einmal)."""
    macs = {norm_mac(k.split(":", 1)[1]) for k in known if k.split(":", 1)[0] in ("shelly", "client")}
    role = {"coordinator": tr("Koordinator"), "border_router": tr("Border Router"), "router": tr("Router"), "end": tr("Endgerät")}
    out, seen = [], set()
    for net in (snapshot or {}).get("networks") or []:
        for n in net["nodes"]:
            if n["key"] in seen or _twin_mac(n["id"]) in macs:
                continue
            seen.add(n["key"])
            tech = "Zigbee" if net["tech"] == "zigbee" else "Thread"
            out.append({"key": n["key"], "kind": "mesh", "label": n["name"][:80], "area": n["area"], "model": n["model"],
                        "detail": ", ".join(x for x in (tech, role.get(n["role"], ""), n["model"]) if x)})
    return sorted(out, key=lambda d: (d["area"] == "", d["area"].lower(), d["label"].lower()))


# --- Vorschlag: Platz für einen Router ------------------------------------------------------------

def _fit_p0(b: ev.Building, net: dict, links: dict, where: dict, k: float, c: float) -> tuple[float, int]:
    """Signal in 1 m Abstand aus gemessenen Verbindungen zwischen platzierten Geräten (nur Thread, LQI taugt dafür nicht)."""
    vals = []
    for (i, j), e in links.items():
        if e.get("rssi") is None or i not in where or j not in where:
            continue
        (fa, pa), (fb, pb) = where[i], where[j]
        if not (fa.scale and fb.scale and b.linked(fa, fb)):
            continue
        d3, wall, n = b.link(fa, b.to_m(fa, [pa])[0], fb, b.to_m(fb, [pb]))
        if d3[0] >= ev.FIT_MIN_D_M:
            vals.append(e["rssi"] - float(ev.predict(0.0, k, c, d3, wall, n)[0]))
    return (P0 * P0_N + sum(vals)) / (P0_N + len(vals)), len(vals)


def suggest_router(project: Project, net: dict, model: dict | None) -> dict:
    """Bester Platz für einen zusätzlichen Router: empfängt das Netz gut und erreicht möglichst viele Geräte mit schwachem Weg.
    model: geeichtes 2,4-GHz-Modell der Auswertung (Wände und Decken dämpfen Zigbee und Thread gleich)."""
    b = ev.Building(project)
    k, c = (model["k"], model["c"]) if model else (ev.PRIOR_K[0], ev.PRIOR_C[0])
    nodes = {n["id"]: n for n in net["nodes"]}
    links = edges(net)
    way = routes(nodes, links)
    where = {i: v for i, v in places(project, net).items() if v[0].scale}
    weak = [i for i, n in nodes.items() if n["role"] not in ROOTS and n["available"] and not n.get("failed")
            and (i not in way or way[i]["rating"] in RATINGS[2:])]
    strong = [i for i, n in nodes.items() if i in way and way[i]["rating"] in RATINGS[:2] and n["role"] != "end" and i in where]
    unplaced = [nodes[i]["name"] for i in weak if i not in where]
    out = {"weak": len(weak), "unplaced": unplaced, "place": None}
    if not weak:
        return {**out, "text": tr("Alle Geräte haben einen brauchbaren Weg. Ein zusätzlicher Router ist nicht nötig.")}
    targets = [i for i in weak if i in where]
    if not targets or not strong:
        return {**out, "text": tr("Für einen Vorschlag müssen die Geräte mit schwachem Weg und die Router in ihrer Nähe auf dem Plan stehen "
                                  "(Stockwerk → Werkzeug „Geräte“ → Zigbee/Thread).")}
    p0, n_fit = _fit_p0(b, net, links, where, k, c)
    best = None
    for f in b.floors:
        try:
            _, _, _, gx, gy = ev.floor_grid(f)
            inside, _ = ev.interior_mask(f, f.scale.px_per_m, gx, gy)
        except ValueError:
            continue
        step = (slice(CAND_STEP // 2, None, CAND_STEP),) * 2
        ok = inside[step]
        cand = np.stack([gx[step][ok], gy[step][ok]], axis=1)
        if not len(cand):
            continue
        cm = b.to_m(f, cand)

        def signal(ids, f=f, cm=cm) -> np.ndarray:
            """Signal zwischen jedem Kandidaten und jedem Gerät (K × N), −999 ohne gemeinsames Gebäudesystem."""
            res = np.full((len(cm), len(ids)), -999.0)
            for g in b.floors:
                sel = [q for q, i in enumerate(ids) if where[i][0].id == g.id]
                if sel and b.linked(f, g):
                    d3, wall, n = b.link_many(f, cm, g, b.to_m(g, [where[ids[q]][1] for q in sel]))
                    res[:, sel] = ev.predict(p0, k, c, d3, wall, n)
            return res

        up, down = signal(strong), signal(targets)
        reach = (down >= REACH_MIN) & (up.max(axis=1) >= UPLINK_MIN)[:, None]
        # möglichst viele Geräte, dann die schwächste der neuen Verbindungen so stark wie möglich
        score = reach.sum(axis=1) * 1000.0 + np.minimum(up.max(axis=1), np.where(reach, down, 0).min(axis=1))
        q = int(np.argmax(np.where(reach.any(axis=1), score, -np.inf)))
        if reach[q].any() and (best is None or score[q] > best["score"]):
            u = int(np.argmax(up[q]))
            best = {"score": float(score[q]), "floor_id": f.id, "floor": f.name, "pos": [round(float(v), 1) for v in cand[q]],
                    "helps": [nodes[targets[j]]["name"] for j in np.nonzero(reach[q])[0]],
                    "uplink": {"name": nodes[strong[u]]["name"], "rssi": round(float(up[q][u]))}}
    if best is None:
        return {**out, "text": tr("Kein einzelner Platz verbindet die schwachen Geräte mit dem übrigen Netz. Zwei Router hintereinander können helfen.")}
    best.pop("score")
    text = tr("{floor}: Ein Router an der markierten Stelle erreicht {helps}. Verbindung zum Netz über „{via}“ (etwa {rssi} dBm).",
              floor=best["floor"], helps=join(best["helps"], 5), via=best["uplink"]["name"], rssi=best["uplink"]["rssi"])
    text += " " + (ntr("Gerechnet mit {n} gemessener Verbindung.", "Gerechnet mit {n} gemessenen Verbindungen.", n_fit) if n_fit
                   else tr("Gerechnet mit einem angenommenen Sendesignal, noch ohne Messwerte; als Richtung gemeint."))
    return {**out, "place": best, "text": text}
