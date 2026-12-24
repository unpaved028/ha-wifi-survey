// Mehrsprachigkeit der Oberfläche (Entscheidung 0016, Paket A18).
//
// Texte stehen im Code auf Deutsch und laufen durch t(): t('Plan hochladen'), mit Platzhaltern
// t('{n} Wände', { n: 3 }), Einzahl/Mehrzahl tn('{n} Wand', '{n} Wände', n). Der deutsche Text ist der
// Schlüssel; die Übersetzungen stehen in i18n/<sprache>.json. Fehlt eine, bleibt der deutsche Text.
// scripts/i18n_check.py (und der Test dazu) findet Texte ohne Übersetzung; dafür den Text als
// einfaches Literal in '…' oder "…" schreiben, nicht zusammengesetzt und nicht als `…${x}…`.
//
// Sprache: Wahl des Nutzers (Menü oben rechts, localStorage „ws-lang“), sonst „automatisch“: die
// Sprache des Profils in Home Assistant (Ingress, gleicher Ursprung), sonst die des Browsers, sonst
// Englisch. Der Server bekommt sie mit jeder Anfrage (Kopf X-WS-Lang, siehe api.js).
//
// Das Modul lädt das Wörterbuch beim Import (await auf oberster Ebene). Alle Module, die t() importieren,
// laufen erst danach; t() geht deshalb auch in Konstanten auf oberster Ebene (z. B. TEXTS in start.js).

export const LANGS = { de: 'Deutsch', en: 'English' };
const SOURCE = 'de';
const DEFAULT = 'en';
const KEY = 'ws-lang';

let current = DEFAULT;
let catalog = {};

function pick(value) {
  const code = String(value || '').toLowerCase().split(/[-_]/)[0];
  return code in LANGS ? code : null;
}

/** Sprache aus Home Assistant (Profil des Nutzers), wenn die App per Ingress läuft. */
function haLanguage() {
  try {
    if (window.parent && window.parent !== window) {
      const ha = window.parent.document?.querySelector('home-assistant');
      return ha?.hass?.locale?.language || ha?.hass?.language || null;
    }
  } catch { /* anderer Ursprung */ }
  return null;
}

/** „auto“, „de“ oder „en“: die Wahl im Menü. */
export function langPref() {
  const v = localStorage.getItem(KEY);
  return v in LANGS ? v : 'auto';
}

export function detectLang() {
  const pref = langPref();
  if (pref !== 'auto') return pref;
  for (const cand of [haLanguage(), ...(navigator.languages || [navigator.language])]) {
    const code = pick(cand);
    if (code) return code;
  }
  return DEFAULT;
}

/** Sprache wählen („auto“, „de“, „en“) und die Oberfläche neu laden. */
export function setLangPref(pref) {
  if (pref === 'auto') localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, pref);
  location.reload();
}

/** Gebietsschema für Datum und Zahlen (Englisch: das des Browsers, sonst britisch). */
export function locale() {
  if (current === 'de') return 'de-DE';
  return (navigator.languages || [navigator.language]).find((l) => pick(l) === current) || 'en-GB';
}

export function lang() {
  return current;
}

/** Sprache bestimmen und Wörterbuch laden; läuft einmal beim Laden dieses Moduls (siehe unten). */
async function loadI18n() {
  current = detectLang();
  document.documentElement.lang = current;
  if (current === SOURCE) return;
  try {
    const res = await fetch(`i18n/${current}.json`);
    if (res.ok) catalog = await res.json();
  } catch { /* ohne Wörterbuch: deutsche Texte */ }
}

function fill(text, params) {
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (m, k) => (k in params ? String(params[k]) : m));
}

/** Text in der Sprache der Oberfläche; {name} wird aus params ersetzt. */
export function t(msg, params) {
  const text = current === SOURCE ? msg : catalog[msg] || msg;
  return fill(text, params);
}

/** Einzahl oder Mehrzahl nach n; {n} im Text ist die Zahl. */
export function tn(one, many, n, params) {
  return t(n === 1 ? one : many, { n, ...params });
}

/** Zahl mit dem Dezimalzeichen der Sprache, z. B. num(2.5, 1) → „2,5“ bzw. „2.5“. */
export function num(value, digits) {
  const opts = digits === undefined ? {} : { minimumFractionDigits: digits, maximumFractionDigits: digits };
  return Number(value).toLocaleString(current === 'de' ? 'de-DE' : 'en-US', { useGrouping: false, ...opts });
}

await loadI18n();
