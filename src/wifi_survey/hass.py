"""WebSocket- und HTTP-Zugang zu Home Assistant (für die Zigbee- und Thread-Netze, Entscheidung 0020).

Als HA-App über den Supervisor, sonst mit Adresse und Token aus ``catalog.HASS_ENV``. MQTT läuft über HA
(``mqtt/subscribe``, Aktion ``mqtt.publish``): Die App braucht dafür weder eine eigene Anmeldung am Broker noch dessen Zugangsdaten.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Self

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from . import catalog
from .i18n import tr


class HassError(Exception):
    """Home Assistant ist nicht erreichbar oder lehnt einen Befehl ab (code laut HA, z. B. „unknown_command“)."""

    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


class Hass:
    def __init__(self, timeout: float = 20.0):
        access = catalog.ha_access()
        if access is None:
            raise HassError(tr("kein Zugang zu Home Assistant"), "no_access")
        self.base, self.token = access
        self.timeout = timeout
        url = self.base.replace("http", "ws", 1) + ("/websocket" if self.base == catalog.SUPERVISOR_CORE else "/api/websocket")
        self.n = 0
        self.queue: list[dict] = []        # Ereignisse, die beim Warten auf eine Antwort eintrafen
        try:
            self.ws = connect(url, max_size=None, open_timeout=timeout, proxy=None, legacy=True)
            self._recv(timeout)
            self.ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            if self._recv(timeout).get("type") != "auth_ok":
                self.ws.close()
                raise HassError(tr("Anmeldung an Home Assistant fehlgeschlagen"), "auth")
        except (OSError, WebSocketException) as e:
            raise HassError(tr("Home Assistant nicht erreichbar: {error}", error=e), "connect") from e

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_) -> None:
        self.ws.close()

    def _recv(self, timeout: float) -> dict:
        try:
            return json.loads(self.ws.recv(timeout=timeout))
        except TimeoutError as e:
            raise HassError(tr("Home Assistant antwortet nicht"), "timeout") from e
        except WebSocketException as e:
            raise HassError(tr("Home Assistant nicht erreichbar: {error}", error=e), "connect") from e

    def call(self, kind: str, **params):
        """Befehl senden und auf das Ergebnis warten."""
        self.n += 1
        me = self.n
        self.ws.send(json.dumps({"id": me, "type": kind, **params}))
        end = time.monotonic() + self.timeout
        while True:
            m = self._recv(max(0.1, end - time.monotonic()))
            if m.get("type") == "event":
                self.queue.append(m)
            elif m.get("id") == me and m.get("type") == "result":
                if not m.get("success"):
                    err = m.get("error") or {}
                    raise HassError(str(err.get("message") or kind), str(err.get("code") or ""))
                return m.get("result")

    def subscribe(self, kind: str, **params) -> int:
        """Abonnieren; liefert die Nummer für events()."""
        self.call(kind, **params)
        return self.n

    def events(self, sub: int, timeout: float) -> Iterator[dict]:
        """Ereignisse eines Abonnements, bis timeout Sekunden um sind."""
        end = time.monotonic() + timeout
        while True:
            hit = next((m for m in self.queue if m.get("id") == sub), None)
            if hit is not None:
                self.queue.remove(hit)
                yield hit.get("event") or {}
                continue
            left = end - time.monotonic()
            if left <= 0:
                return
            try:
                m = self._recv(left)
            except HassError as e:
                if e.code == "timeout":
                    return
                raise
            if m.get("type") == "event":
                self.queue.append(m)

    def get(self, path: str):
        """JSON über die HTTP-API."""
        req = urllib.request.Request(self.base + path, headers={"Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout * 2) as r:
                return json.loads(r.read())
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise HassError(tr("Home Assistant nicht erreichbar: {error}", error=e), "http") from e
