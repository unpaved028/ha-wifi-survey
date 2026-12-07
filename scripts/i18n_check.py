"""Prüft die Übersetzungen (Paket A18): Jeder Text im Code hat eine Fassung in jeder Sprache, keine verwaisten.

Server: Aufrufe ``tr("…")``, ``ntr("…", "…", n)`` und ``N_("…")`` in ``src/wifi_survey/*.py``, Wörterbuch
``src/wifi_survey/locale/<sprache>.json``.
Oberfläche: Aufrufe ``t('…')`` / ``t("…")`` / ``tn('…', '…', n)`` in ``static/js/*.js``, Wörterbuch
``static/i18n/<sprache>.json``.

Aufruf:
    uv run python scripts/i18n_check.py            # Bericht, Rückgabewert 1 bei Lücken
    uv run python scripts/i18n_check.py --add      # fehlende Schlüssel mit leerem Wert eintragen (zum Übersetzen)
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "wifi_survey"
LANGS = ("en",)   # Deutsch steht im Code

PY_ONE = {"tr", "N_"}
PY_TWO = {"ntr"}
# JS: t('…'), t("…"), tn('…', '…', …); Text ohne Zeilenumbruch, Anführungszeichen mit \ geschützt
_JS_STR = r"""('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")"""
JS_ONE = re.compile(r"(?<![\w.$])t\(\s*" + _JS_STR)
JS_TWO = re.compile(r"(?<![\w.$])tn\(\s*" + _JS_STR + r"\s*,\s*" + _JS_STR)


def py_messages(files=None) -> dict[str, list[str]]:
    """Text -> Fundstellen (Datei:Zeile) in den Python-Modulen."""
    out: dict[str, list[str]] = {}
    for path in files or sorted(PKG.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            n = 1 if node.func.id in PY_ONE else 2 if node.func.id in PY_TWO else 0
            for arg in node.args[:n]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    out.setdefault(arg.value, []).append(f"{path.name}:{node.lineno}")
    return out


def _unquote(lit: str) -> str:
    return json.loads('"' + lit[1:-1].replace('"', '\\"').replace("\\'", "'") + '"') if lit[0] == "'" else json.loads(lit)


def js_messages(files=None) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in files or sorted(p for p in (PKG / "static" / "js").glob("*.js") if p.name != "i18n.js"):
        text = path.read_text(encoding="utf-8")
        for rx in (JS_ONE, JS_TWO):
            for m in rx.finditer(text):
                if "//" in text[text.rfind("\n", 0, m.start()) + 1:m.start()]:
                    continue   # in einem Kommentar
                line = text.count("\n", 0, m.start()) + 1
                for lit in m.groups():
                    out.setdefault(_unquote(lit), []).append(f"{path.name}:{line}")
    return out


def catalogs() -> list[tuple[str, dict[str, list[str]], Path]]:
    return [("server", py_messages(), PKG / "locale"), ("oberfläche", js_messages(), PKG / "static" / "i18n")]


def report(add: bool = False) -> list[str]:
    problems = []
    for part, msgs, folder in catalogs():
        for lang in LANGS:
            path = folder / f"{lang}.json"
            cat = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            missing = [k for k in msgs if not cat.get(k)]
            stale = [k for k in cat if k not in msgs]
            fields = re.compile(r"\{(\w+)")
            broken = [k for k in msgs if cat.get(k) and set(fields.findall(k)) != set(fields.findall(cat[k]))]
            problems += [f"{part}/{lang}: fehlt: {k!r} ({', '.join(msgs[k][:2])})" for k in missing]
            problems += [f"{part}/{lang}: verwaist: {k!r}" for k in stale]
            problems += [f"{part}/{lang}: Platzhalter passen nicht: {k!r}" for k in broken]
            if add and (missing or stale):
                new = {k: cat.get(k, "") for k in msgs}
                folder.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return problems


if __name__ == "__main__":
    found = report(add="--add" in sys.argv)
    print("\n".join(found) or "Übersetzungen vollständig")
    sys.exit(1 if found else 0)
