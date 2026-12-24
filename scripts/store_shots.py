"""Bilder für README und Store (Paket A21): Beispielhaus, Oberfläche auf Englisch, Darstellung „Hell“.

Startet einen eigenen Server mit leerem Datenordner unter /tmp und legt die Bilder nach docs/bilder/ (oder in den Ordner
aus dem ersten Argument). Findet dabei auch deutsche Resttexte in der englischen Oberfläche und bricht dann ab.

    .venv/bin/python scripts/store_shots.py [ordner]        # Port: WS_UI_PORT (Standard 8795)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "bilder"
PORT = os.environ.get("WS_UI_PORT", "8795")
BASE = f"http://127.0.0.1:{PORT}"
sys.argv = [sys.argv[0], BASE]      # ui_demo liest die Adresse aus den Argumenten

sys.path.insert(0, str(ROOT / "scripts"))
from playwright.sync_api import sync_playwright
from ui_demo import CHROMIUM, api, wait_heat

# Wörter, die in der englischen Oberfläche nicht vorkommen dürfen
GERMAN = re.compile(r"[äöüßÄÖÜ„]|\d,\d (?:GHz|m|dB)\b|\b(?:und|oder|nicht|der|die|das|mit|kein|keine|Stockwerk|Wand|Karte|gut|schwach|Messlauf)\b")


def check_language(page, where: str, found: list[str]) -> None:
    texts = page.evaluate("""() => {
        const out = [document.body.innerText];
        for (const e of document.querySelectorAll('[title],[aria-label],[placeholder]'))
          out.push(e.title || '', e.getAttribute('aria-label') || '', e.placeholder || '');
        for (const e of document.querySelectorAll('svg text')) out.push(e.textContent);
        return out; }""")
    for line in "\n".join(texts).splitlines():
        # „Deutsch“ steht als Wahl im Menü, sonst ist jeder Treffer ein vergessener Text
        if GERMAN.search(line):
            found.append(f"{where}: {line.strip()[:120]}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = Path(tempfile.mkdtemp(prefix="ws-shots-", dir="/tmp"))
    env = {**os.environ, "WIFI_SURVEY_DATA": str(data), "FRITZ_ENV": str(data / "keine-fritzbox.env")}
    server = subprocess.Popen([str(ROOT / ".venv/bin/wifi-survey"), "serve", "--port", PORT], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    german: list[str] = []
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(BASE + "/api/health").read()
                break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox"])
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, locale="en-US",
                                      color_scheme="light")
            page = ctx.new_page()

            def shot(name: str) -> None:
                page.wait_for_timeout(900)
                check_language(page, name, german)
                page.evaluate("() => { const h = document.querySelector('#hint'); if (h && !h.hidden) h.click(); }")   # freier Blick auf die Karte
                raw = cv2.imdecode(np.frombuffer(page.screenshot(), np.uint8), cv2.IMREAD_COLOR)
                cv2.imwrite(str(OUT / f"{name}.webp"), raw, [cv2.IMWRITE_WEBP_QUALITY, 82])

            page.goto(BASE + "/#/start")
            page.wait_for_selector(".start-choice.demo-box button")
            check_language(page, "start-leer", german)
            page.click(".start-choice.demo-box button")
            page.wait_for_url("**/#/auswertung**", timeout=60000)
            eg, og = sorted(api("/api/project")["floors"], key=lambda f: f["level"])

            page.goto(BASE + "/#/start")
            page.wait_for_selector("#startpage .step")
            shot("app-start")
            page.goto(BASE + f"/#/auswertung/{eg['id']}")
            wait_heat(page, "2.4")
            shot("app-coverage-24ghz")
            page.goto(BASE + f"/#/auswertung/{og['id']}")
            wait_heat(page, "2.4")
            page.click("#panel button:has-text('5 GHz')")
            wait_heat(page, "5")
            shot("app-coverage-5ghz")
            page.click("#panel button:has-text('2.4 GHz')")
            page.goto(BASE + f"/#/auswertung/{eg['id']}")
            wait_heat(page, "2.4")
            page.click("button:has-text('Start simulation')")
            page.wait_for_selector("button:has-text('Add repeater')", timeout=30000)
            page.click("button:has-text('Add repeater')")
            page.wait_for_selector("#canvas text:has-text('(new)')", timeout=30000)
            page.wait_for_selector("text=Devices below", timeout=60000)
            page.locator("#panel h2:has-text('Simulation'), #panel h3:has-text('Simulation')").first.evaluate("(e) => e.scrollIntoView()")
            shot("app-simulation")
            page.click("#panel button:has-text('End')")
            page.goto(BASE + f"/#/stockwerk/{eg['id']}")
            page.wait_for_selector("text=Automatic detection")
            check_language(page, "editor", german)
            for key in ("m", "g", "h", "w", "t"):
                page.keyboard.press(key)
                page.wait_for_timeout(500)
                check_language(page, f"editor-{key}", german)
            page.keyboard.press("r")
            page.wait_for_selector("#panel .room-row input", timeout=30000)
            shot("app-editor-rooms")
            page.goto(BASE + "/#/plaene")
            page.wait_for_selector("text=Export")
            check_language(page, "plaene", german)
            page.goto(BASE + "/#/ausrichten")
            page.wait_for_selector("text=Point pairs")
            check_language(page, "ausrichten", german)
            page.goto(BASE + f"/#/messen/{eg['id']}")
            page.wait_for_selector("text=Download Android app")
            check_language(page, "messen", german)
            devs = api("/api/locate/devices")["devices"]
            dev = next(d for d in devs if d["placed"] is None and d["ap"] == "ap:020000000001")
            page.goto(BASE + f"/#/suchen/{eg['id']}")
            page.wait_for_selector(f".device-item[data-dev='{dev['key']}']", timeout=30000)
            page.click(f".device-item[data-dev='{dev['key']}']")
            page.wait_for_selector("ol.room-rank li", timeout=60000)
            page.wait_for_selector("#scene3d .floor3d img.overlay3d", timeout=30000)
            shot("app-locate")
            net = next(n for n in api("/api/mesh")["networks"] if n["stats"]["schwach"])
            page.goto(BASE + f"/#/netze/{eg['id']}")
            page.wait_for_selector("#canvas g[data-mesh]", timeout=30000)
            check_language(page, "netze", german)
            page.click(f"#panel button[data-net='{net['id']}']")
            page.click("#mesh-suggest")
            page.wait_for_selector("#panel .callout:has-text('router')", timeout=60000)
            if page.locator("button:has-text('Show spot'), button:has-text('Show place')").count():
                page.locator("button:has-text('Show spot'), button:has-text('Show place')").first.click()
            page.wait_for_selector("#mesh-suggestion", timeout=15000)
            page.evaluate("() => { document.querySelector('#panel').scrollTop = 0; }")
            shot("app-mesh")
            page.set_viewport_size({"width": 412, "height": 860})
            page.goto(BASE + f"/#/auswertung/{eg['id']}")
            wait_heat(page, "2.4")
            shot("app-phone")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=20)
        shutil.rmtree(data, ignore_errors=True)
    if german:
        print("Deutsche Texte in der englischen Oberfläche:", *dict.fromkeys(german), sep="\n  ")
        sys.exit(1)
    print("Bilder:", *sorted(f.name for f in OUT.glob("*.webp")))


if __name__ == "__main__":
    main()
