#!/bin/sh
# UI-Rundgang mit frischem Testprojekt: Testserver auf Port 8771 starten, Plan importieren,
# scripts/ui_smoke.py ausführen, Server wieder stoppen. Bildschirmfotos landen in $SHOTS.
#   scripts/ui_test.sh [plan.pdf]
#   scripts/ui_test.sh --ingress [plan.pdf]   hinter einem Unterpfad wie beim Ingress von Home Assistant
#   scripts/ui_test.sh --demo [--ingress]     mit dem Beispielhaus statt eines Plans (scripts/ui_demo.py, öffentliche Tests)
# Mehrere Agenten gleichzeitig (AGENTS.md): eigener Port, Datenordner und Fotoordner je Agent, z. B.
#   WS_UI_PORT=8781 WS_UI_DIR=/tmp/ws-ui-a1 WS_UI_SHOTS=/tmp/ws-ui-shots-a1 scripts/ui_test.sh
set -eu
cd "$(dirname "$0")/.."
INGRESS=""
DEMO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --ingress) INGRESS=1; shift ;;
    --demo) DEMO=1; shift ;;
    *) break ;;
  esac
done
PLAN="${1:-data/grundrisse/original/2019-02-19 Haus J.pdf}"
DATA="${WS_UI_DIR:-/tmp/ws-ui}"
SHOTS="${WS_UI_SHOTS:-/tmp/ws-ui-shots}"
PORT="${WS_UI_PORT:-8771}"
case "$DATA" in /tmp/*) ;; *) echo "WS_UI_DIR muss unter /tmp liegen (wird gelöscht)" >&2; exit 1 ;; esac
case "$SHOTS" in /tmp/*) ;; *) echo "WS_UI_SHOTS muss unter /tmp liegen (wird gelöscht)" >&2; exit 1 ;; esac

rm -rf "$DATA" "$SHOTS"
mkdir -p "$DATA"
if [ -z "$DEMO" ]; then
  WIFI_SURVEY_DATA="$DATA" .venv/bin/wifi-survey import-plan "$PLAN" >/dev/null
  # neuester echter Messlauf als Geräteliste (falls vorhanden)
  LATEST=$(ls -1 data/messungen/*.json 2>/dev/null | tail -1 || true)
  [ -n "$LATEST" ] && mkdir -p "$DATA/messungen" && cp "$LATEST" "$DATA/messungen/"
fi
BASE="http://127.0.0.1:$PORT"
export FRITZ_ENV="$DATA/keine-fritzbox.env"   # „Suchen“ nimmt dann den Messlauf: unabhängig vom Heimnetz
if [ -n "$INGRESS" ]; then
  PORT="${WS_UI_PORT:-8772}"
  BASE="http://127.0.0.1:$PORT/api/hassio_ingress/test-token"
  WIFI_SURVEY_DATA="$DATA" .venv/bin/python scripts/ingress_proxy.py "$PORT" >"$DATA/server.log" 2>&1 &
else
  WIFI_SURVEY_DATA="$DATA" .venv/bin/wifi-survey serve --port "$PORT" >"$DATA/server.log" 2>&1 &
fi
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT
for _ in $(seq 1 40); do
  curl -sf "$BASE/api/health" >/dev/null && break
  sleep 0.5
done
if [ -n "$DEMO" ]; then
  WS_UI_DATA="$DATA" .venv/bin/python scripts/ui_demo.py "$BASE" "$SHOTS"
else
  WS_UI_DATA="$DATA" .venv/bin/python scripts/ui_smoke.py "$BASE" "$SHOTS"
fi
