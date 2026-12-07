"""Mehrsprachigkeit der Texte des Servers (Entscheidung 0016, Paket A18).

Die Texte stehen im Code auf Deutsch und laufen durch ``tr()`` (Mehrzahl: ``ntr()``). Der deutsche Text ist zugleich der Schlüssel
(wie bei gettext), die Übersetzungen stehen in ``locale/<sprache>.json``. Fehlt eine Übersetzung, bleibt der
deutsche Text; ``tests/test_i18n.py`` prüft, dass jeder Text eine englische Fassung hat.

Platzhalter wie in ``str.format``: ``tr("{n} Wände", n=3)``. Die Sprache gilt je Anfrage: Die Oberfläche
schickt sie im Kopf ``X-WS-Lang``, sonst zählt ``Accept-Language``, sonst Englisch.
"""

from __future__ import annotations

import json
from contextvars import ContextVar
from functools import cache
from pathlib import Path

LANGS = ("en", "de")
SOURCE = "de"          # Sprache der Texte im Code
DEFAULT = "en"         # ohne Angabe
LOCALE_DIR = Path(__file__).parent / "locale"

_lang: ContextVar[str | None] = ContextVar("ws_lang", default=None)


@cache
def catalog(lang: str) -> dict[str, str]:
    path = LOCALE_DIR / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def lang() -> str:
    return _lang.get() or DEFAULT


def set_lang(value: str | None):
    """Setzt die Sprache für den laufenden Kontext (ohne bekannte Angabe: DEFAULT); gibt das Token zum
    Zurücksetzen zurück."""
    return _lang.set(pick(value))


def pick(value: str | None) -> str | None:
    """Wählt aus einer Angabe wie ``de-DE`` oder ``fr;q=0.9, de;q=0.8`` die erste bekannte Sprache."""
    for part in (value or "").split(","):
        code = part.split(";")[0].strip().lower().split("-")[0].split("_")[0]
        if code in LANGS:
            return code
    return None


def tr(msg: str, /, **params) -> str:
    """Übersetzt einen deutschen Text in die Sprache der Anfrage und setzt die Platzhalter ein."""
    current = lang()
    text = msg if current == SOURCE else catalog(current).get(msg, msg)
    return text.format(**params) if params else text


def N_(msg: str, /) -> str:
    """Markiert einen Text für die Übersetzung, ohne ihn schon zu übersetzen (Tabellen, Konstanten).
    Übersetzt wird später mit ``tr(text)``."""
    return msg


def dec(value) -> str:
    """Zahl als Text mit dem Dezimalzeichen der Sprache (Deutsch: Komma)."""
    text = str(value)
    return text.replace(".", ",") if lang() == "de" else text


def ntr(one: str, many: str, count: int, /, **params) -> str:
    """Einzahl oder Mehrzahl nach ``count``; ``{n}`` im Text ist die Zahl."""
    return tr(one if count == 1 else many, n=count, **params)


def join(names: list[str], limit: int = 4) -> str:
    """„A, B, C, D und 2 weitere“ in der Sprache der Anfrage."""
    head = ", ".join(names[:limit])
    rest = len(names) - limit
    return head + (tr(" und {n} weitere", n=rest) if rest > 0 else "")


class LangMiddleware:
    """Setzt die Sprache je Anfrage aus ``X-WS-Lang`` oder ``Accept-Language`` (reine ASGI-Schicht,
    damit der Wert in den Endpunkten und deren Threads ankommt)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        chosen = headers.get(b"x-ws-lang") or headers.get(b"accept-language") or b""
        token = set_lang(chosen.decode("latin-1"))
        try:
            await self.app(scope, receive, send)
        finally:
            _lang.reset(token)
