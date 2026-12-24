"""UI-Rundgang mit dem Beispielhaus (Entscheidung 0015): braucht keinen eigenen Plan und kein Heimnetz.

Läuft in den öffentlichen Tests (Paket A20). Startet bei einem leeren Projekt, lädt das Beispielhaus über die Startseite
und geht Auswertung, Simulation mit Empfehlung, Editor mit Räumen, Messen mit nachgebildeter App-Brücke, Suchen mit
Fundort, Ausrichten, Zigbee/Thread, Export und Import, englische Oberfläche und „Beispiel beenden“ durch. Konsolenfehler lassen den Lauf scheitern.

Aufruf über scripts/ui_test.sh --demo [--ingress], von Hand:
    WIFI_SURVEY_DATA=/tmp/ws-ui .venv/bin/wifi-survey serve --port 8771 &
    .venv/bin/python scripts/ui_demo.py http://127.0.0.1:8771 /tmp/ws-ui-shots

Chromium: WS_UI_CHROMIUM (Pfad, oder „playwright“ für dessen eigenes), sonst /usr/bin/chromium, sonst das von Playwright
(`uv run playwright install chromium`).
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8771"
INGRESS = "/api/hassio_ingress/" in BASE
SHOTS = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/ws-ui-shots")
_CHROMIUM = os.environ.get("WS_UI_CHROMIUM") or ("/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
CHROMIUM = None if _CHROMIUM == "playwright" else _CHROMIUM     # „playwright“: dessen eigenes Chromium (GitHub Actions)


def bridge(connection: dict, scan: list[dict]) -> str:
    """Nachgebildete Brücke der Android-App (window.WifiSurveyApp, Entscheidung 0007) mit festen Werten."""
    return f"""
window.WifiSurveyApp = {{
  version: () => 'test',
  permissions: () => JSON.stringify({{location: true, nearby: true, location_enabled: true, wifi_enabled: true}}),
  requestPermissions() {{}}, openLocationSettings() {{}}, changeServer() {{}}, keepAwake() {{}},
  connection: () => JSON.stringify({json.dumps(connection)}),
  startScan() {{
    setTimeout(() => window.dispatchEvent(new CustomEvent('wifiscan', {{detail: {{updated: true}}}})), 300);
    return true;
  }},
  scanResults: () => JSON.stringify({json.dumps(scan)}),
  findable: () => JSON.stringify({{enabled: false, scheduled: false, background_location: false, status: '', status_t: 0,
                                  report_t: 0, report_name: '', period_min: 15}}),
  setFindable() {{}}, requestBackgroundLocation() {{}}, findableNow() {{}},
}};
"""


def api(path, method="GET", body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def screen(page, world):
    """Weltkoordinaten der aktuellen Ansicht -> Seitenkoordinaten für Mausklicks."""
    return page.evaluate("""([x, y]) => {
        const vp = window.wifiSurvey.view.vp; const r = vp.svg.getBoundingClientRect();
        const [sx, sy] = vp.toScreen([x, y]); return [sx + r.left, sy + r.top]; }""", list(world))


def wait_heat(page, band="2.4"):
    page.wait_for_function("""(band) => { const i = document.querySelector('#canvas image.heat');
        return i && i.getBoundingClientRect().width > 50 && (i.getAttribute('href') || '').includes('band=' + band); }""",
                           arg=band, timeout=60000)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors = []
    pr = api("/api/project")
    assert not pr["floors"] and not pr["plans"], "Der Rundgang mit dem Beispielhaus braucht ein leeres Projekt"
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1400, "height": 900}, locale="de-DE")
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))

        # 1. Start: leeres Projekt, zwei Wege; Beispielhaus laden führt in die Auswertung
        page.goto(BASE + "/#/start")
        page.wait_for_selector(".start-choice.demo-box button")
        page.screenshot(path=SHOTS / "d00-start-leer.png")
        page.click(".start-choice.demo-box button")
        page.wait_for_url("**/#/auswertung**", timeout=60000)
        pr = api("/api/project")
        assert pr["demo"] and len(pr["floors"]) == 2, pr["floors"]
        eg, og = sorted(pr["floors"], key=lambda f: f["level"])
        assert all(f["walls"] and f["scale"] and f["survey"] for f in (eg, og))
        assert eg["name"] == "Erdgeschoss", eg["name"]            # beim Laden in der Sprache der Oberfläche
        fid = eg["id"]

        # 2. Auswertung: Karte 2,4 und 5 GHz
        page.goto(BASE + f"/#/auswertung/{fid}")
        page.wait_for_selector("text=Modell (alle Stockwerke)", timeout=60000)
        wait_heat(page, "2.4")
        page.wait_for_timeout(1000)
        page.screenshot(path=SHOTS / "d01-auswertung.png")
        page.click("#panel button:has-text('5 GHz')")
        wait_heat(page, "5")
        page.wait_for_timeout(1000)
        page.screenshot(path=SHOTS / "d02-auswertung-5ghz.png")
        page.click("#panel button:has-text('2,4 GHz')")
        wait_heat(page, "2.4")
        ev = api(f"/api/floors/{fid}/evaluation")
        assert {a["key"] for a in ev["aps"]} >= {"ap:020000000001"}, ev["aps"]

        # 3. Simulation: Router ziehen, Repeater ergänzen, Empfehlung rechnen, beenden
        page.click("button:has-text('Simulation starten')")
        page.wait_for_selector("text=Versorgungswert", timeout=30000)
        box = page.locator("#canvas g[data-ap] circle").first.bounding_box()
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 80, cy - 60, steps=5)
        page.mouse.up()
        page.wait_for_selector("#canvas text:has-text('m verschoben')", timeout=30000)
        page.click("button:has-text('Repeater hinzufügen')")
        page.wait_for_selector("#canvas text:has-text('(neu)')", timeout=30000)
        page.click("button:has-text('Empfehlung berechnen')")
        page.wait_for_selector("button:has-text('Empfehlung berechnen'):not([disabled])", timeout=120000)
        page.wait_for_timeout(1000)
        page.screenshot(path=SHOTS / "d03-simulation.png")
        page.click("button:has-text('Beenden')")
        page.wait_for_selector("button:has-text('Simulation starten')")
        assert api(f"/api/floors/{fid}")["devices"] == next(f for f in pr["floors"] if f["id"] == fid)["devices"], \
            "Die Simulation darf das Projekt nicht ändern"

        # 4. Editor: Wände und Räume mit den Namen des Beispiels
        page.goto(BASE + f"/#/stockwerk/{fid}")
        page.wait_for_selector("text=Automatische Erkennung")
        page.wait_for_function(f"() => window.wifiSurvey.view.walls.length === {len(eg['walls'])}")
        page.screenshot(path=SHOTS / "d04-editor.png")
        page.click("#panel .toolbar button:has-text('Räume')")
        page.wait_for_selector("#panel .room-row input", timeout=30000)
        names = {r["name"] for r in api(f"/api/floors/{fid}/rooms")["rooms"]}
        assert {"Wohnen", "Küche", "Flur", "WC", "Abstellraum"} <= names, names
        page.wait_for_function("() => [...document.querySelectorAll('#canvas text.room-label')].some((t) => t.textContent === 'Küche')",
                               timeout=15000)
        page.screenshot(path=SHOTS / "d05-raeume.png")
        page.keyboard.press("v")

        # 5. Messen: im Browser Hinweis auf die App; mit nachgebildeter Brücke erkennt die Ansicht die FRITZ!Box des
        # Beispiels, messen geht im Beispielhaus aber nicht (der Server lehnt Messpunkte ab, der Knopf bleibt aus)
        page.goto(BASE + f"/#/messen/{fid}")
        page.wait_for_selector("text=Android-App herunterladen")
        box24, box5, rep24 = "02:00:00:00:01:01", "02:00:00:00:01:02", "02:00:00:00:01:03"   # Funkzellen im Beispiel
        phone = browser.new_context(viewport={"width": 412, "height": 860}, has_touch=True, locale="de-DE")
        phone.add_init_script(bridge({"bssid": box24.lower(), "ssid": "Beispiel", "rssi": -52, "frequency": 2437, "link_mbps": 144},
                                     [{"bssid": box5.upper(), "ssid": "Beispiel", "rssi": -61, "frequency": 5180, "age_ms": 200},
                                      {"bssid": rep24.upper(), "ssid": "Beispiel", "rssi": -74, "frequency": 2437, "age_ms": 200},
                                      {"bssid": "12:34:56:78:9A:BC", "ssid": "Nachbar", "rssi": -85, "frequency": 2412, "age_ms": 200}]))
        mp = phone.new_page()
        mp.on("console", lambda m: m.type == "error" and errors.append(m.text))
        mp.on("pageerror", lambda e: errors.append(str(e)))
        mp.goto(BASE + f"/#/messen/{fid}")
        mp.wait_for_selector("text=Jetzt: FRITZ!Box", timeout=15000)
        mp.wait_for_selector("text=Im Beispielhaus sind feste Messpunkte hinterlegt")
        n_survey = len(api(f"/api/floors/{fid}")["survey"])
        box = mp.locator("#canvas").bounding_box()
        mp.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.4)
        mp.wait_for_selector("text=Position gesetzt")
        assert mp.locator("button:has-text('Hier messen')").is_disabled(), "Im Beispielhaus nimmt der Server keine Messpunkte an"
        assert len(api(f"/api/floors/{fid}")["survey"]) == n_survey
        mp.screenshot(path=SHOTS / "d06-messen-handy.png")
        phone.close()

        # 6. Suchen: ein nicht platziertes Gerät des Beispiels, Räume der Reihe nach, 3D, Fundort melden
        devs = api("/api/locate/devices")["devices"]
        dev = next(d for d in devs if d["placed"] is None and d["ap"] == "ap:020000000001")
        page.goto(BASE + f"/#/suchen/{fid}")
        item = f".device-item[data-dev='{dev['key']}']"
        page.wait_for_selector(item, timeout=30000)
        page.click(item)
        page.wait_for_selector("text=Wahrscheinlicher Bereich", timeout=60000)
        page.wait_for_selector("ol.room-rank li", timeout=30000)
        page.wait_for_selector("#scene3d .floor3d img.overlay3d", timeout=30000)
        page.wait_for_timeout(1000)
        page.screenshot(path=SHOTS / "d07-suchen.png")
        page.click("button:has-text('Gefunden – Fundort antippen')")
        page.wait_for_selector("text=Tippe auf die Stelle")
        page.click(f"#panel table.mini tr.link:has-text('{eg['name']}')")
        page.wait_for_timeout(800)
        page.mouse.click(*screen(page, (300, 200)))
        page.click("button:has-text('Fundort speichern')")
        page.wait_for_selector("text=fließt in die Eichung ein", timeout=30000)
        found = api(f"/api/floors/{fid}")["found"]
        assert len(found) == 1 and found[0]["device"] == dev["key"], found
        assert found[0]["room_rank"] is None or found[0]["room_rank"] >= 1, found
        page.screenshot(path=SHOTS / "d08-fundort.png")

        # 6b. Ausrichten: zwei Punktpaare setzen und speichern, danach die alte Lage wiederherstellen
        page.goto(BASE + "/#/ausrichten")
        page.wait_for_selector("text=Punktpaare")
        page.wait_for_timeout(800)
        cur_id = page.evaluate("() => window.wifiSurvey.view.cur.id")
        old = api(f"/api/floors/{cur_id}")["transform"]
        page.click("button:has-text('Punktpaare')")
        for pt in ((2.0, 2.0), (3.0, 2.5), (8.0, 7.0), (9.0, 7.5)):     # Stockwerk, Bezug, Stockwerk, Bezug
            page.mouse.click(*screen(page, pt))
        page.wait_for_function("() => document.querySelector('#savestate').textContent === 'Gespeichert'", timeout=15000)
        new = api(f"/api/floors/{cur_id}")["transform"]
        assert abs(new["dx_m"] - old["dx_m"] - 1) < 0.1 and abs(new["dy_m"] - old["dy_m"] - 0.5) < 0.1, (old, new)
        page.goto(BASE + "/#/start")
        api(f"/api/floors/{cur_id}", "PATCH", {"transform": old})

        # 6c. Zigbee/Thread: Netze auf dem Plan, Gerät mit Weg wählen, Platz für einen Router, zweites Stockwerk
        page.goto(BASE + f"/#/netze/{fid}")
        page.wait_for_selector("#canvas g[data-mesh]", timeout=30000)
        nets = api(f"/api/mesh?floor={fid}")["networks"]
        weak = next(n for n in nets if n["stats"]["schwach"] + n["stats"]["kritisch"])
        for n in nets:
            page.click(f"#panel button[data-net='{n['id']}']")
            page.wait_for_function("(k) => document.querySelectorAll('#panel .ev-device').length === k", arg=len(n["nodes"]), timeout=10000)
            page.screenshot(path=SHOTS / f"d11-netz-{n['tech']}-{n['channel']}.png")
        page.click(f"#panel button[data-net='{weak['id']}']")
        node = next(n for n in weak["nodes"] if n["rating"] in ("schwach", "kritisch"))
        page.click(f"[id='mesh-{node['id']}']")
        page.wait_for_selector(f"[id='mesh-{node['id']}'].selected:has-text('Weg:')")
        page.click("#mesh-suggest")
        page.wait_for_selector("#panel .callout:has-text('Router')", timeout=60000)
        place = api(f"/api/mesh/{weak['id']}/router", "POST")["place"]
        if place["floor_id"] != fid:
            page.click("button:has-text('Stelle zeigen')")
        page.wait_for_selector("#mesh-suggestion", timeout=15000)
        page.wait_for_timeout(800)
        page.screenshot(path=SHOTS / "d12-netz-router.png")
        page.set_viewport_size({"width": 412, "height": 860})
        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / "d13-netz-handy-dunkel.png")
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 1400, "height": 900})
        page.evaluate("() => sessionStorage.clear()")

        # 7. Export und Import über die Oberfläche
        with urllib.request.urlopen(BASE + "/api/project/export") as r:
            (SHOTS / "beispiel-export.zip").write_bytes(r.read())
        before = api("/api/project")
        page.goto(BASE + "/#/plaene")
        page.wait_for_selector("text=Importieren")
        page.once("dialog", lambda d: d.accept())
        page.set_input_files("#panel input[type=file][accept^='.zip']", str(SHOTS / "beispiel-export.zip"))
        page.wait_for_selector("text=Importiert:", timeout=30000)
        after = api("/api/project")
        assert after["demo"] and [f["id"] for f in after["floors"]] == [f["id"] for f in before["floors"]]
        assert after["floors"][0]["walls"] == before["floors"][0]["walls"]

        # 8. Englisch: Browser auf Englisch, Texte des Servers englisch; Handy und Tablet
        en = browser.new_context(viewport={"width": 1400, "height": 900}, locale="en-US")
        ep = en.new_page()
        ep.on("console", lambda m: m.type == "error" and errors.append(m.text))
        ep.on("pageerror", lambda e: errors.append(str(e)))
        ep.goto(BASE + "/#/start")
        ep.wait_for_selector("#startpage .step[data-step='scale']")
        assert ep.evaluate("document.documentElement.lang") == "en"
        assert ep.locator("#startpage", has_text="Set scale").count() == 1
        ep.screenshot(path=SHOTS / "d09-start-en.png")
        ep.set_viewport_size({"width": 412, "height": 860})
        ep.goto(BASE + f"/#/auswertung/{og['id']}")
        wait_heat(ep, "2.4")
        ep.wait_for_timeout(800)
        ep.screenshot(path=SHOTS / "d10-auswertung-mobil.png")
        en.close()

        # 9. Beispiel beenden: Projekt wieder leer, Startseite bietet beide Wege an
        page.goto(BASE + "/#/start")
        page.wait_for_selector(".callout.demo-box button")
        page.once("dialog", lambda d: d.accept())
        page.click(".callout.demo-box button")
        page.wait_for_selector(".start-choice.demo-box button", timeout=30000)
        pr = api("/api/project")
        assert not pr["demo"] and not pr["floors"] and not pr["plans"], pr
        if os.environ.get("WS_UI_DATA"):
            left = list((Path(os.environ["WS_UI_DATA"]) / "messungen").glob("*.json"))
            assert not left, left
        browser.close()

    if errors:
        print("Konsolenfehler:", *errors, sep="\n  ")
        sys.exit(1)
    print("UI-Rundgang mit dem Beispielhaus ok")


if __name__ == "__main__":
    t0 = time.time()
    main()
    print(f"{time.time() - t0:.1f} s")
