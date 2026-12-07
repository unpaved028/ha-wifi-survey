"""Testserver hinter einem Unterpfad wie beim Ingress von Home Assistant.

Der Supervisor reicht Anfragen an /api/hassio_ingress/<token>/... ohne diesen Präfix an die App
weiter und setzt den Kopf X-Ingress-Path. Alles außerhalb des Präfixes beantwortet hier 404, damit
absolute Pfade in der Oberfläche im UI-Test auffallen.
    WIFI_SURVEY_DATA=/tmp/ws-ui .venv/bin/python scripts/ingress_proxy.py 8772
"""

from __future__ import annotations

import sys

import uvicorn

from wifi_survey.api import create_app

PREFIX = "/api/hassio_ingress/test-token"
inner = create_app()


async def app(scope, receive, send):
    if scope["type"] == "http":
        path = scope["path"]
        if path != PREFIX and not path.startswith(PREFIX + "/"):
            await send({"type": "http.response.start", "status": 404, "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"ausserhalb des Ingress-Pfads"})
            return
        rest = path[len(PREFIX):] or "/"
        scope = {**scope, "path": rest, "raw_path": rest.encode(),
                 "headers": [*scope["headers"], (b"x-ingress-path", PREFIX.encode())]}
    await inner(scope, receive, send)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8772, log_level="warning")
