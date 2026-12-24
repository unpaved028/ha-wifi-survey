// Ansicht „Messen“: Rundgang mit dem Handy. Auf dem Plan antippen, wo man steht, dann „Hier messen“.
// Die Android-App (window.WifiSurveyApp) liefert Signal und WLAN-Scan des Handys; der Server ordnet
// die Werte den Zugangspunkten zu. Im normalen Browser: Messpunkte ansehen, App herunterladen.

import { api } from './api.js';
import { el, Viewport, isTyping } from './viewport.js';
import * as G from './geom.js';
import { locale, num, t } from './i18n.js';
import { section, div, button, makeInteractive, friendlyError } from './plans.js';
import { RATING_COLOR, RATING_LABEL } from './evaluate.js';

const SCAN_WAIT_MS = 8000;   // so lange auf frische Scan-Ergebnisse warten
const TAP_PX = 10;           // weiter bewegt: Verschieben statt Antippen

const parse = (json) => { try { return JSON.parse(json); } catch { return null; } };
const bandOf = (f) => (f >= 2400 && f <= 2500 ? num(2.4) : f >= 4900 && f <= 5900 ? '5' : f >= 5925 && f <= 7125 ? '6' : '?');
const bandLabel = (b) => (b === '2.4' ? num(2.4) : b);
const rating = (v) => (v >= -60 ? 'gut' : v >= -70 ? 'ausreichend' : v >= -80 ? 'schwach' : 'kritisch');

const TEXTS = {
  findableOn: t('Ein'),
  findableOff: t('Aus'),
  findableLast: (status, time) => t('zuletzt: {status}{time}', { status, time: time ? ` (${time})` : '' }),
  noFloors: t('Noch kein Stockwerk angelegt. Lege zuerst unter „Pläne“ ein Stockwerk an.'),
  openPlans: t('Zu den Plänen'),
  demoNotice: t('Im Beispielhaus sind feste Messpunkte hinterlegt. Für eigene Messungen auf der Startseite das Beispielhaus beenden.'),
  openStart: t('Zur Startseite'),
};

export class SurveyView {
  constructor(ctx, floorId) {
    this.ctx = ctx;
    this.floorId = floorId;
    this.app = window.WifiSurveyApp || null;
    this.here = null;
    this.busy = false;
    this.live = null;
    this.aps = [];
    this.selected = null;
    this.last = null;
    this.scanDone = null;
  }

  async mount() {
    const floors = this.ctx.floorsSorted();
    this.floor = floors.find((f) => f.id === this.floorId) || floors.find((f) => f.level === 0) || floors[0];
    this.vp = new Viewport(this.ctx.svg, { onChange: () => this.renderOverlay() });
    this.vp.handler = this;
    this.keyHandler = (e) => { if (!isTyping(e) && (e.key === 'f' || e.key === 'F')) this.vp.fit(); };
    window.addEventListener('keydown', this.keyHandler);
    if (this.floor) {
      const w = this.vp.world;
      this.layer = { image: el('g', {}, w), walls: el('g', {}, w), points: el('g', {}, w), here: el('g', {}, w) };
      el('rect', { x: 0, y: 0, width: this.floor.image_w, height: this.floor.image_h, fill: 'var(--plan-paper)', class: 'plan-paper' }, this.layer.image);
      el('image', { href: api.floorImageUrl(this.floor), x: 0, y: 0, width: this.floor.image_w, height: this.floor.image_h, opacity: 0.5, class: 'plan-img' }, this.layer.image);
      for (const wl of this.floor.walls) {
        el('line', { x1: wl.a[0], y1: wl.a[1], x2: wl.b[0], y2: wl.b[1], stroke: 'var(--wall-map)', 'stroke-width': wl.thickness_px, 'stroke-opacity': 0.5 }, this.layer.walls);
      }
      this.vp.contentBox = { x: 0, y: 0, w: this.floor.image_w, h: this.floor.image_h };
      // Antippen erkennen: Finger kaum bewegt (Verschieben und Zoomen übernimmt der Viewport)
      this.onPointerDown = (e) => { this.tap = e.isPrimary ? { x: e.clientX, y: e.clientY, multi: false } : { ...this.tap, multi: true }; };
      this.onPointerUp = (e) => {
        const tt = this.tap;
        this.tap = null;
        if (!tt || tt.multi || !e.isPrimary || Math.hypot(e.clientX - tt.x, e.clientY - tt.y) > TAP_PX) return;
        if (e.target.closest?.('[data-pt]')) return;
        this.here = this.vp.toWorld(e.clientX, e.clientY);
        this.selected = null;
        this.renderOverlay();
        this.renderPanel();
      };
      this.ctx.svg.addEventListener('pointerdown', this.onPointerDown);
      this.ctx.svg.addEventListener('pointerup', this.onPointerUp);
    }
    this.ctx.hint(this.app ? t('Auf den Plan tippen, wo du stehst, dann „Hier messen“. Zwei Finger: verschieben und zoomen.')
      : t('Messen geht mit der Android-App. Hier im Browser siehst du die Messpunkte.'));
    try {
      this.aps = (await api.surveyAps()).aps;
    } catch {
      this.aps = [];
    }
    if (this.app) {
      this.app.keepAwake?.(true);
      this.onScan = (e) => this.scanDone?.(e.detail);
      this.onPermission = () => this.renderPanel();
      this.onFindable = () => { this.findableBusy = false; this.renderPanel(); };
      window.addEventListener('wifiscan', this.onScan);
      window.addEventListener('wifipermission', this.onPermission);
      window.addEventListener('findable', this.onFindable);
      this.timer = setInterval(() => this.updateLive(), 2000);
      this.updateLive();
    }
    this.renderOverlay();
    this.renderPanel();
    requestAnimationFrame(() => this.vp.fit());
  }

  async unmount() {
    clearInterval(this.timer);
    window.removeEventListener('keydown', this.keyHandler);
    window.removeEventListener('wifiscan', this.onScan);
    window.removeEventListener('wifipermission', this.onPermission);
    window.removeEventListener('findable', this.onFindable);
    this.ctx.svg.removeEventListener('pointerdown', this.onPointerDown);
    this.ctx.svg.removeEventListener('pointerup', this.onPointerUp);
    this.app?.keepAwake?.(false);
    this.vp.destroy();
  }

  // --- Zeichenfläche ----------------------------------------------------------------------

  down(e) {
    const g = e.target.closest?.('[data-pt]');
    if (g) {
      this.selected = g.dataset.pt;
      this.renderOverlay();
      this.renderPanel();
      return true;
    }
    return 'pan';
  }

  hover(e, w) {
    if (!this.floor?.scale) return;
    const ppm = this.floor.scale.px_per_m;
    this.ctx.status(`x ${G.fmt(w[0] / ppm, 2)} m · y ${G.fmt(w[1] / ppm, 2)} m`);
  }

  renderOverlay() {
    if (!this.layer) return;
    this.ctx.status(undefined, `Zoom ${G.fmt(this.vp.s * 100, 0)} %`);
    const px = (n) => this.vp.px(n);
    const { points, here } = this.layer;
    points.replaceChildren();
    here.replaceChildren();
    const lay = G.labelLayout(px, this.vp.visibleBox());
    const labels = [];
    (this.floor.survey || []).forEach((p, i) => {
      const best = this.best(p);
      const r = best ? rating(best.rssi) : '';
      const g = el('g', { transform: `translate(${p.pos[0]} ${p.pos[1]})`, 'data-pt': p.id, style: 'cursor:pointer' }, points);
      if (this.selected === p.id) el('circle', { r: px(15), class: 'device-ring' }, g);
      if (r === 'schwach' || r === 'kritisch') el('circle', { r: px(13.5), class: 'eval-weak-ring' }, g);
      el('rect', { x: -px(8), y: -px(8), width: px(16), height: px(16), transform: 'rotate(45)', fill: best ? RATING_COLOR[r] : 'var(--dev-unmeasured)',
        stroke: 'var(--handle-fill)', 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke' }, g);
      lay.obstacle(p.pos, px(9));
      const sel = this.selected === p.id;
      labels.push({ g, pos: p.pos, force: sel, prio: sel ? 0 : (r === 'schwach' || r === 'kritisch') ? 1 : 2,
        texts: [`${i + 1}${best ? ` ${best.rssi}` : ''}`, best ? `${best.rssi}` : null] });
    });
    // Beschriftungen nur dort, wo Platz ist (geom.labelLayout), wichtige zuerst
    labels.sort((a, b) => a.prio - b.prio);
    for (const l of labels) {
      const res = lay.place(l.pos, l.texts, px(12), px(11), l.force);
      if (!res) continue;
      const tt = el('text', { x: res.x, y: res.y, 'text-anchor': res.anchor, class: 'device-label', 'font-size': px(12) }, l.g);
      tt.textContent = res.text;
    }
    if (this.here) {
      const g = el('g', { transform: `translate(${this.here[0]} ${this.here[1]})` }, here);
      el('circle', { r: px(16), fill: 'var(--ring-fill)', stroke: 'var(--accent)', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }, g);
      el('circle', { r: px(3), fill: 'var(--accent)' }, g);
    }
  }

  best(p) {
    let best = null;
    for (const [key, bands] of Object.entries(p.aps || {})) {
      for (const [band, rssi] of Object.entries(bands)) {
        if (!best || rssi > best.rssi) best = { key, band, rssi };
      }
    }
    return best;
  }

  apLabel(key) {
    return this.aps.find((a) => a.key === key)?.label || key || t('unbekannt');
  }

  apByBssid(bssid) {
    const b = (bssid || '').toLowerCase().replace(/[^0-9a-f]/g, '');
    if (b.length !== 12) return null;
    return this.aps.find((a) => a.bssids.includes(b)) || this.aps.find((a) => a.bssids.some((c) => c.slice(0, 10) === b.slice(0, 10))) || null;
  }

  // --- Messen -----------------------------------------------------------------------------

  updateLive() {
    this.live = parse(this.app.connection());
    if (!this.liveEl) return;
    const c = this.live;
    if (!c || c.rssi <= -127) {
      this.liveEl.textContent = t('Nicht mit einem WLAN verbunden.');
      return;
    }
    const ap = this.apByBssid(c.bssid);
    this.liveEl.textContent = t('Jetzt: {ap} · {frequency} GHz · {rssi} dBm · {link_mbps} Mbit/s', { ap: ap ? ap.label : t('unbekannter Zugangspunkt'), frequency: bandOf(c.frequency), rssi: c.rssi, link_mbps: c.link_mbps });
  }

  async measure(btn) {
    if (!this.here || this.busy || this.ctx.project?.demo) return;
    this.busy = true;
    btn.disabled = true;
    btn.textContent = t('Messe … (WLAN-Scan)');
    const started = Boolean(this.app.startScan());
    let fresh = false;
    if (started) {
      fresh = await new Promise((resolve) => {
        const timeout = setTimeout(() => { this.scanDone = null; resolve(false); }, SCAN_WAIT_MS);
        this.scanDone = (detail) => { clearTimeout(timeout); this.scanDone = null; resolve(Boolean(detail?.updated)); };
      });
    }
    const model = (navigator.userAgent.match(/Android [\d.]+; ([^;)]+)/) || [])[1] || '';
    try {
      const point = await api.addSurveyPoint(this.floor.id, {
        pos: this.here.map((v) => Math.round(v * 10) / 10),
        connection: parse(this.app.connection()),
        scan: parse(this.app.scanResults()) || [],
        device: model.trim().slice(0, 120),
      });
      this.floor.survey = [...(this.floor.survey || []), point];
      this.last = { point, fresh, started };
      this.here = null;
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
    }
    this.busy = false;
    this.renderOverlay();
    this.renderPanel();
  }

  async remove(id) {
    try {
      await api.deleteSurveyPoint(this.floor.id, id);
      this.floor.survey = this.floor.survey.filter((p) => p.id !== id);
      if (this.selected === id) this.selected = null;
      if (this.last?.point.id === id) this.last = null;
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
    }
    this.renderOverlay();
    this.renderPanel();
  }

  // --- Panel ------------------------------------------------------------------------------

  renderPanel() {
    const { ctx } = this;
    const p = ctx.panel;
    const scroll = p.scrollTop;
    p.replaceChildren();
    const head = section(p, t('Messen mit dem Handy'));
    const floors = ctx.floorsSorted();
    if (!floors.length) {
      div(head, 'callout', TEXTS.noFloors);
      button(head, TEXTS.openPlans, () => ctx.navigate('#/plaene')).className = 'primary';
      return;
    }
    if (ctx.project?.demo) {
      const box = div(head, 'callout');
      div(box, 'small', TEXTS.demoNotice);
      const b = button(box, TEXTS.openStart, () => ctx.navigate('#/start'));
      b.style.marginTop = '6px';
    }
    const sel = document.createElement('select');
    for (const f of floors) sel.appendChild(new Option(f.name, f.id, false, f.id === this.floor.id));
    sel.addEventListener('change', () => ctx.navigate(`#/messen/${sel.value}`));
    head.appendChild(sel);

    if (!this.app) {
      div(head, 'callout', t('Zum Messen brauchst du die Android-App. Sie zeigt diese Oberfläche und liefert die WLAN-Werte des Handys: Signal des verbundenen Zugangspunkts und den Scan aller Zugangspunkte auf 2,4 und 5 GHz.'));
      const a = document.createElement('a');
      a.href = 'app/wifi-survey.apk';
      a.textContent = t('Android-App herunterladen');
      a.className = 'button-link';
      head.appendChild(a);
      div(head, 'small muted', t('Bei der Installation „Apps aus unbekannten Quellen“ erlauben. iPhones geben die WLAN-Werte nicht an Apps heraus.'));
      this.renderServerAddress(div(head, 'small'));
    } else {
      this.renderApp(head);
      this.renderOwn(p);
      if (this.app.findable) this.renderFindable(p);
    }
    this.renderPoints(p);
    p.scrollTop = scroll;
  }

  // Eigene Zugangspunkte (ohne FRITZ!Box-Messlauf): Netze aus dem Scan des Handys zuordnen. Gespeichert werden
  // nur die Adressen (BSSID) zugeordneter Netze; Netznamen zeigt nur das Handy an.
  renderOwn(p) {
    const own = this.aps.filter((a) => a.manual);
    if (!own.length) return;
    const s = section(p, t('Eigene Zugangspunkte'));
    div(s, 'small muted', t('Netze aus dem Scan des Handys dem passenden Router oder Repeater zuordnen. Danach zählen Messpunkte auch für ihn. Gespeichert wird nur die Adresse (BSSID) zugeordneter Netze.'));
    for (const a of own) {
      div(s, 'small', `${a.label}${a.floor ? ` (${a.floor})` : ''}: `
        + `${a.bssids.length ? t('{bssids} {a} zugeordnet', { bssids: a.bssids.length, a: a.bssids.length === 1 ? t('Netz') : t('Netze') }) : t('noch kein Netz zugeordnet')}`);
    }
    const norm = (b) => (b || '').toLowerCase().replace(/[^0-9a-f]/g, '');
    const groups = new Map();   // je Gerät (erste fünf Bytes der Adresse)
    for (const r of parse(this.app.scanResults()) || []) {
      const b = norm(r.bssid);
      if (b.length !== 12 || b === '020000000000' || !(r.rssi < 0 && r.rssi > -110)) continue;
      const known = this.apByBssid(b);
      if (known && !known.manual) continue;          // gehört zum Mesh aus dem Messlauf
      const k = b.slice(0, 10);
      const g = groups.get(k) || { bssids: new Set(), ssids: new Set(), bands: new Set(), rssi: -999, owner: null };
      g.bssids.add(b);
      if (r.ssid) g.ssids.add(r.ssid);
      g.bands.add(bandOf(r.frequency));
      g.rssi = Math.max(g.rssi, r.rssi);
      if (known?.manual) g.owner = known.key;
      groups.set(k, g);
    }
    const list = [...groups.values()].sort((x, y) => y.rssi - x.rssi).slice(0, 12);
    if (!list.length) div(s, 'small muted', t('Keine weiteren Netze im letzten Scan.'));
    for (const g of list) {
      const row = div(s, 'own-net');
      div(row, 'small', `${[...g.ssids].join(', ') || t('(ohne Namen)')} · ${[...g.bands].sort().join(' / ')} GHz · ${g.rssi} dBm`);
      const sel = document.createElement('select');
      sel.appendChild(new Option(t('nicht meins'), ''));
      for (const a of own) sel.appendChild(new Option(a.label, a.key, false, a.key === g.owner));
      sel.addEventListener('change', () => this.assign([...g.bssids], g.owner, sel.value || null));
      row.appendChild(sel);
    }
    const b = button(s, t('Neu scannen'), async () => {
      b.disabled = true;
      b.textContent = t('Scanne …');
      if (this.app.startScan()) {
        await new Promise((resolve) => {
          const tt = setTimeout(() => { this.scanDone = null; resolve(); }, SCAN_WAIT_MS);
          this.scanDone = () => { clearTimeout(tt); this.scanDone = null; resolve(); };
        });
      }
      this.renderPanel();
    });
  }

  async assign(bssids, from, to) {
    const prefix = bssids[0].slice(0, 10);
    try {
      if (from && from !== to) {
        const a = this.aps.find((x) => x.key === from);
        await api.putBssids(from, a.bssids.filter((b) => b.slice(0, 10) !== prefix));
      }
      if (to) {
        const a = this.aps.find((x) => x.key === to);
        await api.putBssids(to, [...new Set([...a.bssids, ...bssids])]);
      }
      this.aps = (await api.surveyAps()).aps;
      this.ctx.toast(to ? t('Zugeordnet: {to}', { to: this.apLabel(to) }) : t('Zuordnung entfernt'), 'ok');
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
    }
    this.renderPanel();
  }

  // Adresse, die man in der App einträgt. Hinter dem Ingress von Home Assistant gilt die Adresse der
  // Seite nicht (sie braucht die HA-Anmeldung), sondern nur ein freigegebener Port der HA-App.
  async renderServerAddress(node) {
    let info = {};
    try { info = await api.info(); } catch { /* ältere Server ohne /api/info */ }
    const here = location.href.split('#')[0].replace(/index\.html$/, '').replace(/\/$/, '');
    const url = info.direct_url || (info.ingress ? null : here);
    if (url) {
      node.append(t('Server-Adresse für die App: '));
      const code = document.createElement('code');
      code.textContent = url;
      node.append(code);
      if (info.ha_app) {
        div(node, 'small muted', info.key_required ? t('Beim ersten Öffnen fragt die App nach dem Zugangsschlüssel aus der Konfiguration.')
          : t('Diese Adresse ist im Heimnetz ohne Anmeldung offen. Mit einem Zugangsschlüssel (Home Assistant → App „WiFi Survey“ → Konfiguration) kommt nur hinein, wer ihn kennt.'));
      }
    } else {
      node.className = 'small callout';
      node.textContent = t('Die App braucht eine direkte Adresse im Heimnetz. In Home Assistant bei der App „WiFi Survey“ unter Konfiguration → Netzwerk einen Port eintragen (z. B. 8770); danach steht die Adresse hier.');
    }
  }

  renderApp(s) {
    const perm = parse(this.app.permissions()) || {};
    if (!perm.location || !perm.nearby) {
      div(s, 'callout', t('Android gibt WLAN-Scans nur mit der Berechtigung „Standort“ (und „Geräte in der Nähe“) heraus. Die App nutzt sie nur zum Messen.'));
      button(s, t('Berechtigung erteilen'), () => this.app.requestPermissions()).className = 'primary';
    }
    if (perm.location_enabled === false) {
      div(s, 'callout', t('Der Standort ist ausgeschaltet; ohne ihn liefert Android keine Scan-Ergebnisse.'));
      button(s, t('Standort einschalten'), () => this.app.openLocationSettings());
    }
    if (perm.wifi_enabled === false) div(s, 'callout', t('WLAN ist ausgeschaltet.'));
    this.liveEl = div(s, 'live-status', '');
    this.updateLive();
    div(s, 'small muted', this.here ? t('Position gesetzt. Kurz stehen bleiben, dann messen.') : t('Auf den Plan tippen, wo du gerade stehst.'));
    const b = button(s, t('Hier messen'), () => this.measure(b));
    b.className = 'primary big';
    b.disabled = !this.here || this.busy || Boolean(this.ctx.project?.demo);   // Beispielhaus: Server nimmt keine Messpunkte an
    if (this.last) {
      const { point, fresh, started } = this.last;
      const parts = Object.entries(point.aps).map(([key, bands]) => `${this.apLabel(key)} ${Object.entries(bands)
        .map(([band, v]) => `${bandLabel(band)} GHz ${v}`).join(', ')}`);
      div(s, 'finding', t('Gespeichert: {parts}. Fremde Netze: {point}.', { parts: parts.join(' · ') || t('nur Verbindung'), point: point.others.reduce((n, o) => n + o.count, 0) }));
      if (!started || !fresh) {
        div(s, 'finding warn', t('Android hat den Scan gedrosselt (höchstens 4 Scans in 2 Minuten). Gemessen ist sicher nur der verbundene Zugangspunkt. Abhilfe: Entwickleroptionen → „WLAN-Scan-Drosselung“ ausschalten.'));
      }
    }
    const row = div(s, 'row');
    button(row, t('Server ändern'), () => this.app.changeServer());
    div(row, 'small muted', t('App {app}', { app: this.app.version?.() || '' }));
  }

  // Hintergrundmodus „findbar“ (Entscheidung 0010): Das ruhende Handy meldet einen WLAN-Scan, damit „Suchen“
  // es über alle Zugangspunkte findet statt nur über den einen, an dem es hängt.
  renderFindable(p) {
    const st = parse(this.app.findable()) || {};
    const s = section(p, t('Dieses Handy findbar machen'));
    const at = (ms) => (ms ? new Date(ms).toLocaleString(locale(), { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '');
    const statusBox = div(s, 'findable-status');
    const badge = div(statusBox, `badge ${st.enabled ? 'ok' : ''}`, st.enabled ? TEXTS.findableOn : TEXTS.findableOff);
    badge.setAttribute('aria-label', t('Status: {st}', { st: st.enabled ? TEXTS.findableOn : TEXTS.findableOff }));
    if (st.status) div(statusBox, 'muted', TEXTS.findableLast(st.status, st.status_t ? at(st.status_t) : ''));
    if (st.report_t) div(s, 'small muted', t('Letzte Meldung: {report_t}{st}.', { report_t: at(st.report_t), st: st.report_name ? t(', auf dem Server als „{report_name}“', { report_name: st.report_name }) : '' }));
    if (st.enabled && !st.background_location) {
      div(s, 'callout', t('Android gibt WLAN-Werte im Hintergrund nur mit Standort „Immer zulassen“ heraus. Ohne diese Freigabe kann die App nicht melden.'));
      button(s, t('Standort „Immer zulassen“'), () => this.app.requestBackgroundLocation()).className = 'primary';
    }
    const row = div(s, 'row');
    const toggle = button(row, st.enabled ? t('Ausschalten') : t('Einschalten'), () => this.setFindable(!st.enabled));
    if (!st.enabled) toggle.className = 'primary';
    const now = button(row, this.findableBusy ? t('Melde …') : t('Jetzt melden'), () => {
      this.findableBusy = true;
      this.app.findableNow();
      this.renderPanel();
    });
    now.disabled = !!this.findableBusy;
    now.title = t('Sofort einen Scan melden, ohne auf die Ruhe zu warten (zum Ausprobieren)');
    div(s, 'small muted', t('Im Hintergrund prüft die App etwa alle 15 Minuten, ob das Handy im WLAN des Hauses ruht: Bildschirm aus oder am Ladekabel, dazu zweimal derselbe Zugangspunkt mit fast gleichem Signal. Nur dann meldet sie einen WLAN-Scan, und nur, wenn sich seit der letzten Meldung etwas geändert hat. „Suchen“ findet das Handy damit über alle Zugangspunkte. Kein GPS, kein Bluetooth; gemeldet werden nur die Zugangspunkte des Hauses, der Server behält nur die letzte Meldung.'));
  }

  setFindable(on) {
    if (on && !(parse(this.app.findable()) || {}).background_location) this.app.requestBackgroundLocation();
    this.app.setFindable(on);
    this.renderPanel();
  }

  renderPoints(p) {
    const s = section(p, t('Messpunkte auf {name} ({floor})', { name: this.floor.name, floor: (this.floor.survey || []).length }));
    const pts = this.floor.survey || [];
    if (!pts.length) { div(s, 'small muted', t('Noch keine Messpunkte.')); return; }
    pts.forEach((pt, i) => {
      const best = this.best(pt);
      const r = best ? rating(best.rssi) : '';
      const row = div(s, `ev-device${this.selected === pt.id ? ' selected' : ''}`);
      const top = div(row, 'row');
      const dot = div(top, `device-dot${r ? ` ${r}` : ''}`);
      dot.style.background = r ? RATING_COLOR[r] : 'var(--dev-unmeasured)';
      const tt = div(top, 'title', t('Messpunkt {i}', { i: i + 1 }));
      tt.style.flex = '1';
      div(top, `rssi ${r}`, best ? `${best.rssi} dBm (${RATING_LABEL[r] || r})` : '–');
      const when = new Date(pt.t).toLocaleString(locale(), { dateStyle: 'short', timeStyle: 'short' });
      div(row, 'small muted', t('{best}{aps} Zugangspunkte · {when}', { best: best ? `bester: ${this.apLabel(best.key)}, ${bandLabel(best.band)} GHz · ` : '', aps: Object.keys(pt.aps).length, when }));
      if (this.selected === pt.id) button(row, t('Messpunkt löschen'), () => this.remove(pt.id)).className = 'danger';
      const selectPt = () => {
        this.selected = pt.id;
        this.vp.centerOn(pt.pos, Math.max(this.vp.s, 0.9));
        this.renderOverlay();
        this.renderPanel();
      };
      row.addEventListener('click', selectPt);
      makeInteractive(row, selectPt);
    });
    div(s, 'small muted', t('Die Werte fließen in die Eichung der Auswertung ein (2,4 GHz). 5-GHz-Werte werden gespeichert für die Auswertung je Band.'));
  }
}
