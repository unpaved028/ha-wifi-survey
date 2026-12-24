"""Endpunkte für die Zigbee- und Thread-Netze (Entscheidung 0020), eingehängt von api.create_app."""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException

from . import catalog as catalog_io
from . import evaluate as evaluate_io
from . import mesh, mesh_sources
from .hass import HassError
from .i18n import tr
from .store import Store

log = logging.getLogger(__name__)


def register(app: FastAPI, store: Store) -> None:
    state: dict = {"running": False, "step": "", "error": None, "started": None}
    lock = threading.Lock()

    def measurement() -> dict | None:
        return catalog_io.latest_measurement(store.root.parent / "messungen")

    @app.get("/api/mesh")
    def mesh_networks(floor: str | None = None) -> dict:
        """Zigbee- und Thread-Netze aus der letzten Abfrage: Geräte mit Weg, Verbindungen, Hinweise, Kanalplan."""
        project = store.load()
        res = mesh.evaluate(project, mesh.load(store.root), measurement(), floor)
        return {**res, "demo": project.demo, "scan": dict(state), "ha": catalog_io.ha_access() is not None}

    @app.post("/api/mesh/scan", status_code=202)
    def mesh_scan() -> dict:
        """Netze neu abfragen. Läuft im Hintergrund (Zigbee2MQTT braucht Minuten); Stand über GET /api/mesh."""
        if store.load().demo:
            raise HTTPException(409, tr("Im Beispielhaus sind die Netze fest hinterlegt. Erst das Beispiel beenden (Ansicht „Start“)."))
        with lock:
            if state["running"]:
                return dict(state)
            state.update(running=True, step="", error=None, started=datetime.now(UTC).isoformat(timespec="seconds"))

        def run() -> None:
            try:
                t0 = time.monotonic()
                snap = mesh_sources.collect(lambda s: state.update(step=s))
                if store.load().demo:
                    return      # inzwischen wurde das Beispielhaus geladen: dessen Netze nicht überschreiben
                mesh.save(store.root, snap)
                log.info("Mesh-Netze abgefragt: %s in %.0f s", len(snap["networks"]), time.monotonic() - t0)
            except HassError as e:
                state["error"] = str(e)
            except Exception as e:      # der Hintergrundlauf darf nicht still hängen bleiben
                log.exception("Abfrage der Mesh-Netze fehlgeschlagen")
                state["error"] = tr("Abfrage fehlgeschlagen: {error}", error=e)
            finally:
                state.update(running=False, step="")

        ctx = contextvars.copy_context()        # Sprache der Anfrage für die Texte des Laufs
        threading.Thread(target=ctx.run, args=(run,), daemon=True, name="mesh-scan").start()
        return dict(state)

    @app.post("/api/mesh/{net_id}/router")
    def mesh_router(net_id: str) -> dict:
        """Platz für einen zusätzlichen Router in diesem Netz."""
        net = next((n for n in (mesh.load(store.root) or {}).get("networks", []) if n["id"] == net_id), None)
        if net is None:
            raise HTTPException(404, tr("Netz nicht gefunden"))
        project = store.load()
        try:
            model = evaluate_io.evaluate_building(project, measurement())["model"]
        except ValueError:
            model = None
        return mesh.suggest_router(project, net, model)
