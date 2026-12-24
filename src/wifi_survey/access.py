"""Zugangsschlüssel für den direkten Port (Entscheidung 0021).

Ohne Schlüssel bleibt alles offen wie bisher. Mit Schlüssel braucht jede Anfrage den Kopf ``Authorization: Bearer <Schlüssel>``
(Integration, Skripte) oder den Cookie, den die Eingabeseite setzt (Browser, Android-App). Ausgenommen ist nur der Ingress von
Home Assistant, der schon angemeldet ist; erkannt an der festen Adresse des Supervisors, nicht an einem Kopf, den jeder senden kann.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import os
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

from .config import app_options, in_ha_app
from .i18n import tr

COOKIE = "ws_key"
COOKIE_MAX_AGE = 400 * 24 * 3600          # länger nehmen Browser nicht an
INGRESS_IP = "172.30.32.2"                # von hier kommt der Ingress (Entwicklerdoku von Home Assistant)
OPEN_PATHS = {"/api/health", "/api/info", "/app/wifi-survey.apk"}
WRONG_KEY_DELAY_S = 1.0                   # bremst Durchprobieren
MAX_FORM = 2000


def configured_key() -> str:
    """Schlüssel aus der App-Konfiguration in Home Assistant bzw. WIFI_SURVEY_KEY; leer = kein Schutz."""
    return str(app_options().get("access_key") or os.environ.get("WIFI_SURVEY_KEY") or "").strip()


def cookie_value(key: str) -> str:
    return hashlib.sha256(f"wifi-survey:{key}".encode()).hexdigest()


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def allowed(scope, key: str) -> bool:
    if not key:
        return True
    if in_ha_app() and (scope.get("client") or ("",))[0] == INGRESS_IP:
        return True
    headers = dict(scope.get("headers") or [])
    auth = headers.get(b"authorization", b"")
    if auth[:7].lower() == b"bearer " and hmac.compare_digest(auth[7:].strip(), key.encode()):      # Kopf in UTF-8, wie aiohttp ihn sendet
        return True
    try:
        got = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1")).get(COOKIE)
    except CookieError:
        return False
    return got is not None and _same(got.value, cookie_value(key))


def _page(wrong: bool) -> bytes:
    e = html.escape
    note = f'<p role="alert"><b>{e(tr("Der Schlüssel stimmt nicht."))}</b></p>' if wrong else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>WiFi Survey</title><style>:root{{color-scheme:light dark}}body{{font:16px system-ui,sans-serif;max-width:26rem;margin:12vh auto;padding:0 1rem}}
input,button{{font:inherit;width:100%;box-sizing:border-box;padding:.7rem;margin-top:.6rem}}</style></head><body><h1>WiFi Survey</h1>
<p>{e(tr("Zugangsschlüssel eingeben. Er steht in Home Assistant in der Konfiguration der App „WiFi Survey“."))}</p>{note}
<form method="post"><input type="password" name="key" autocomplete="current-password" autofocus required aria-label="{e(tr("Zugangsschlüssel"))}">
<button>{e(tr("Öffnen"))}</button></form></body></html>""".encode()


class AccessMiddleware:
    def __init__(self, app, key: str):
        self.app = app
        self.key = key

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in OPEN_PATHS or allowed(scope, self.key):
            return await self.app(scope, receive, send)
        path = scope["path"]
        wrong = False
        if path in ("/", "/index.html"):
            if scope["method"] == "POST":
                body = b""
                while len(body) <= MAX_FORM:
                    m = await receive()
                    body += m.get("body", b"")
                    if not m.get("more_body"):
                        break
                given = parse_qs(body[:MAX_FORM].decode("utf-8", "replace")).get("key", [""])[0].strip()
                if _same(given, self.key):
                    cookie = f"{COOKIE}={cookie_value(self.key)}; Path=/; Max-Age={COOKIE_MAX_AGE}; HttpOnly; SameSite=Strict"
                    return await self._answer(send, 303, b"", "text/plain", [(b"location", b"./"), (b"set-cookie", cookie.encode())])
                wrong = True
                await asyncio.sleep(WRONG_KEY_DELAY_S)
            return await self._answer(send, 401, _page(wrong), "text/html; charset=utf-8")
        if b"authorization" in dict(scope.get("headers") or []):
            await asyncio.sleep(WRONG_KEY_DELAY_S)
        detail = json.dumps({"detail": tr("Zugangsschlüssel fehlt oder ist falsch")}, ensure_ascii=False).encode()
        await self._answer(send, 401, detail, "application/json")

    @staticmethod
    async def _answer(send, status: int, body: bytes, kind: str, extra=()):
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", kind.encode()), (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store"), *extra]})
        await send({"type": "http.response.body", "body": body})
