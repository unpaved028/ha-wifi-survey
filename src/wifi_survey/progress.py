"""Geführter Ablauf (Ansicht „Start“): Stand des Projekts je Schritt, vom Plan bis zur Auswertung.

Jeder Schritt: {id, title, status ("done", "todo", "optional"), detail, link, action}. Die Reihenfolge folgt dem
Produktziel: Plan hochladen → Stockwerke → Maßstab → Wände erkennen und prüfen → ausrichten → Zugangspunkte und
Geräte platzieren → Hausfläche prüfen → messen → Auswertung.
"""

from __future__ import annotations

from . import evaluate as ev
from .catalog import norm_mac
from .i18n import join, ntr, tr
from .models import Project

UNSURE = 0.75   # wie im Editor: automatisch erkannte Wände unter dieser Sicherheit gelten als unsicher


def _names(floors) -> str:
    return join([f.name for f in floors])


def _date(iso: str) -> str:
    return tr("{d}.{m}.{y}", d=iso[8:10], m=iso[5:7], y=iso[:4])


def steps(project: Project, m: dict | None) -> list[dict]:
    floors = sorted(project.floors, key=lambda f: (f.level, f.name))
    out = []

    def add(sid, title, status, detail, link=None, action=None):
        out.append({"id": sid, "title": title, "status": status, "detail": detail, "link": link, "action": action})

    def open_floor(f):
        return tr("{floor} öffnen", floor=f.name)

    n_pages = sum(len(p.pages) for p in project.plans)
    add("plan", tr("Plan hochladen"), "done" if project.plans else "todo",
        tr("{plans}, {pages}.", plans=ntr("{n} Plan", "{n} Pläne", len(project.plans)),
           pages=ntr("{n} Seite", "{n} Seiten", n_pages)) if project.plans
        else tr("Grundriss als PDF oder Bild hochladen (Scan, Foto, Export aus einem Zeichenprogramm)."),
        "#/plaene", tr("Pläne öffnen"))
    add("floors", tr("Stockwerke anlegen"), "done" if floors else "todo",
        tr("{floors}: {names}.", floors=ntr("{n} Stockwerk", "{n} Stockwerke", len(floors)), names=_names(floors))
        if floors else tr("Auf der Planseite je Stockwerk einen Ausschnitt ziehen (Taste C) und benennen."),
        "#/plaene", tr("Pläne öffnen"))
    if not floors:
        return out

    missing = [f for f in floors if not f.scale]
    add("scale", tr("Maßstab setzen"), "todo" if missing else "done",
        tr("Ohne Maßstab: {names}. Werkzeug „Maßstab“ (M): zwei Punkte einer Bemaßung anklicken, Länge eingeben.",
           names=_names(missing)) if missing else tr("Alle Stockwerke haben einen Maßstab."),
        f"#/stockwerk/{missing[0].id}" if missing else None, open_floor(missing[0]) if missing else None)

    no_walls = [f for f in floors if not f.walls]
    unsure = [(f, sum(1 for w in f.walls if w.source == "auto" and w.confidence is not None and w.confidence < UNSURE))
              for f in floors]
    worst = max(unsure, key=lambda x: x[1])
    n_walls = sum(len(f.walls) for f in floors)
    if no_walls:
        add("walls", tr("Wände erkennen und prüfen"), "todo",
            tr("Ohne Wände: {names}. Im Stockwerk „Wände erkennen“ drücken, dann korrigieren.", names=_names(no_walls)),
            f"#/stockwerk/{no_walls[0].id}", open_floor(no_walls[0]))
    else:
        n_unsure = sum(n for _, n in unsure)
        add("walls", tr("Wände erkennen und prüfen"), "todo" if n_unsure else "done",
            tr("{n} Wände, davon {unsure} unsicher (orange; Taste N springt zur nächsten).", n=n_walls, unsure=n_unsure)
            if n_unsure else
            tr("{n} Wände, keine unsicheren mehr. Material und Dicke prüfen (z. B. „Außenwände“ auswählen).", n=n_walls),
            f"#/stockwerk/{worst[0].id}" if n_unsure else None, open_floor(worst[0]) if n_unsure else None)

    scaled = [f for f in floors if f.scale]
    if len(floors) > 1:
        groups = ev._groups(scaled)
        loose = len(set(groups.values())) > 1 or len(scaled) < len(floors)
        add("align", tr("Stockwerke ausrichten"), "todo" if loose else "done",
            tr("Stockwerke übereinanderlegen (Punktpaare), damit Signale durch die Decken zählen.")
            if loose else tr("Alle Stockwerke liegen in einem gemeinsamen System."),
            "#/ausrichten", tr("Ausrichten öffnen"))

    placed = {d.key: f for f in floors for d in f.devices}
    aps = [k for f in floors for d in f.devices if d.kind == "ap" for k in [d.key]]
    measured_aps = [f"ap:{norm_mac(a.get('mac'))}" for a in (m or {}).get("access_points", [])]
    unplaced = [k for k in measured_aps if k not in placed]
    names = {f"ap:{norm_mac(a.get('mac'))}": a.get("name") for a in (m or {}).get("access_points", [])}
    first = scaled[0] if scaled else floors[0]
    if not aps:
        detail = tr("Router und Repeater mit dem Werkzeug „Geräte“ (G) auf den Plan setzen: aus dem Messlauf der "
                    "FRITZ!Box oder als eigene Geräte.")
        status = "todo"
    elif unplaced:
        detail = tr("{n} platziert, noch nicht: {names}.", n=len(aps), names=", ".join(names.get(k) or k for k in unplaced))
        status = "todo"
    else:
        detail = ntr("{n} Zugangspunkt platziert.", "{n} Zugangspunkte platziert.", len(aps))
        status = "done"
    add("aps", tr("Router und Repeater platzieren"), status, detail, f"#/stockwerk/{first.id}", tr("Geräte setzen"))

    n_dev = sum(1 for f in floors for d in f.devices if d.kind not in ("ap", "mesh"))
    n_meas = len((m or {}).get("shellys", [])) + len((m or {}).get("clients", []))
    if n_dev:
        detail = (tr("{n} Geräte platziert, im Messlauf {measured} WLAN-Geräte.", n=n_dev, measured=n_meas) if n_meas
                  else tr("{n} Geräte platziert.", n=n_dev))
        detail += " " + tr("Platzierte Geräte mit Messwerten eichen das Modell und bekommen Hinweise.")
    else:
        detail = tr("Optional: Shellys, Fernseher, Kameras … platzieren. Mit Messwerten eichen sie das Modell.")
    add("devices", tr("Geräte platzieren"), "done" if n_dev else "optional", detail,
        f"#/stockwerk/{first.id}", tr("Geräte setzen"))

    guessed = []
    for f in scaled:
        try:
            if ev.floor_area(f)["source"] == "hull":
                guessed.append(f)
        except ValueError:
            pass
    add("area", tr("Hausfläche prüfen"), "todo" if guessed else "done",
        tr("Geschätzt (Außenwände fehlen): {names}. Werkzeug „Hausfläche“ (H): Vorschlag übernehmen oder Umriss zeichnen.",
           names=_names(guessed)) if guessed else tr("Die Hausfläche folgt den Außenwänden oder einem eigenen Umriss."),
        f"#/stockwerk/{guessed[0].id}" if guessed else None, open_floor(guessed[0]) if guessed else None)

    n_survey = sum(len(f.survey) for f in floors)
    n_found = sum(len(f.found) for f in floors)
    without = [f for f in scaled if not f.survey]
    when = (m or {}).get("timestamp")
    parts = []
    if when:
        parts.append(tr("Messlauf vom {date}", date=_date(when)))
    parts.append(tr("{n} Messpunkte vom Handy, {found} Fundorte", n=n_survey, found=n_found) if n_found
                 else tr("{n} Messpunkte vom Handy", n=n_survey))
    if without and n_survey:
        parts.append(tr("ohne Messpunkte: {names}", names=_names(without)))
    add("measure", tr("Messen"), "done" if n_survey and not without else "optional",
        "; ".join(parts) + ". " + tr("Messpunkte eichen das Modell; mit der Android-App in der Ansicht „Messen“."),
        f"#/messen/{(without or scaled or floors)[0].id}", tr("Messen öffnen"))

    add("evaluate", tr("Auswertung ansehen"), "optional",
        tr("Karte je Stockwerk und Band, Abdeckung, Hinweise, Simulation und Empfehlung für bessere Plätze."),
        "#/auswertung", tr("Auswertung öffnen"))
    return out
