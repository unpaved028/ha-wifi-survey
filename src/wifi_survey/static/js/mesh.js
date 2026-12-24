// Ansicht „Zigbee/Thread“: Netze aus Home Assistant, Verbindungen und Wege auf dem Plan, Hinweise, Kanäle,
// Platz für einen zusätzlichen Router (GET api/mesh, Entscheidung 0020).

import { api } from './api.js';
import { el, Viewport, isTyping } from './viewport.js';
import * as G from './geom.js';
import { section, div, button, makeInteractive, friendlyError } from './plans.js';
import { RATING_COLOR, RATING_LABEL } from './evaluate.js';
import { locale, t, tn } from './i18n.js';

const NET_KEY = 'ws-mesh-net';
const ALL_KEY = 'ws-mesh-all';
const POLL_MS = 3000;
const ROLE_LABEL = {
  coordinator: t('Koordinator'), border_router: t('Border Router'), router: t('Router'), end: t('Endgerät'), unknown: t('unbekannt'),
};
const TECH_LABEL = { zigbee: 'Zigbee', thread: 'Thread' };
const RATINGS = ['gut', 'ausreichend', 'schwach', 'kritisch'];
const DASH = { gut: null, ausreichend: null, schwach: '9 5', kritisch: '3 5' };   // schwache Verbindungen auch ohne Farbe erkennbar

const isRoot = (n) => n.role === 'coordinator' || n.role === 'border_router';
const isWeak = (r) => r === 'schwach' || r === 'kritisch';

export class MeshView {
  constructor(ctx, floorId) {
    this.ctx = ctx;
    this.floorId = floorId;
    this.data = null;
    this.error = null;
    this.selected = null;
    this.showAll = sessionStorage.getItem(ALL_KEY) === '1';
    this.suggestion = null;
    try {       // Vorschlag vom anderen Stockwerk mitnehmen („Stelle zeigen“)
      this.suggestion = JSON.parse(sessionStorage.getItem('ws-mesh-suggest') || 'null');
      sessionStorage.removeItem('ws-mesh-suggest');
    } catch { /* unlesbar: ohne Vorschlag weiter */ }
  }

  async mount() {
    const floors = this.ctx.floorsSorted();
    this.floor = floors.find((f) => f.id === this.floorId) || floors.find((f) => f.scale) || floors[0] || null;
    this.vp = new Viewport(this.ctx.svg, { onChange: () => this.renderOverlay() });
    this.vp.handler = this;
    this.keyHandler = (e) => { if (!isTyping(e) && (e.key === 'f' || e.key === 'F')) this.vp.fit(); };
    window.addEventListener('keydown', this.keyHandler);
    if (this.floor) {
      const w = this.vp.world;
      const f = this.floor;
      this.layer = { image: el('g', {}, w), walls: el('g', {}, w), links: el('g', {}, w), nodes: el('g', {}, w) };
      el('rect', { x: 0, y: 0, width: f.image_w, height: f.image_h, fill: 'var(--plan-paper)', class: 'plan-paper' }, this.layer.image);
      el('image', { href: api.floorImageUrl(f), x: 0, y: 0, width: f.image_w, height: f.image_h, opacity: 0.3, class: 'plan-img' }, this.layer.image);
      for (const x of f.walls) {
        el('line', { x1: x.a[0], y1: x.a[1], x2: x.b[0], y2: x.b[1], stroke: 'var(--wall-map)', 'stroke-width': x.thickness_px, 'stroke-opacity': 0.35 }, this.layer.walls);
      }
      this.vp.contentBox = { x: 0, y: 0, w: f.image_w, h: f.image_h };
      requestAnimationFrame(() => this.vp.fit());
    }
    this.renderPanel();
    await this.load();
  }

  async unmount() {
    this.gone = true;
    clearTimeout(this.timer);
    window.removeEventListener('keydown', this.keyHandler);
    this.vp.destroy();
  }

  async load() {
    try {
      this.data = await api.mesh(this.floor?.id);
      this.error = null;
    } catch (e) {
      this.error = friendlyError(e);
    }
    if (this.gone) return;
    this.renderHint();
    this.renderPanel();
    this.renderOverlay();
    clearTimeout(this.timer);
    if (this.data?.scan.running) this.timer = setTimeout(() => this.load(), POLL_MS);
  }

  get net() {
    const nets = this.data?.networks || [];
    const wanted = sessionStorage.getItem(NET_KEY);
    return nets.find((n) => n.id === wanted) || nets.find((n) => n.links.length) || nets[0] || null;
  }

  renderHint() {
    const net = this.net;
    if (!net || !this.floor) { this.ctx.hint(''); return; }
    this.ctx.hint(net.nodes.some((n) => n.here)
      ? t('Linien: Wege der Geräte zum Koordinator oder Border Router, gefärbt nach der Güte der Verbindung (gestrichelt: schwach). Ein Klick auf ein Gerät zeigt seinen Weg.')
      : t('Noch kein Gerät dieses Netzes auf dem Plan: im Stockwerk mit dem Werkzeug „Geräte“ (G) unter „Zigbee/Thread“ platzieren. Die Liste links zeigt alle Geräte auch ohne Platz.'));
  }

  select(id) {
    this.selected = this.selected === id ? null : id;
    this.renderPanel();
    this.renderOverlay();
    if (this.selected) document.getElementById(`mesh-${this.selected}`)?.scrollIntoView({ block: 'nearest' });
  }

  // --- Zeichenfläche ----------------------------------------------------------------------

  renderOverlay() {
    if (!this.layer) return;
    this.ctx.status(undefined, `Zoom ${G.fmt(this.vp.s * 100, 0)} %`);
    const { links, nodes } = this.layer;
    links.replaceChildren();
    nodes.replaceChildren();
    const net = this.net;
    if (!net) return;
    const px = (n) => this.vp.px(n);
    const byId = new Map(net.nodes.filter((n) => n.here).map((n) => [n.id, n]));
    const sel = byId.get(this.selected) ? this.selected : null;
    const path = sel ? byId.get(sel).path : [];
    const onPath = (e) => path.some((id, i) => i && ((e.a === id && e.b === path[i - 1]) || (e.b === id && e.a === path[i - 1])));
    for (const e of net.links) {
      const a = byId.get(e.a);
      const b = byId.get(e.b);
      if (!a || !b) continue;
      const lit = onPath(e);
      if (!e.used && !lit && !(this.showAll && e.rating !== 'kritisch') && !(sel && (e.a === sel || e.b === sel) && e.rating !== 'kritisch')) continue;
      const far = a.level !== 0 && b.level !== 0;
      el('line', { x1: a.here[0], y1: a.here[1], x2: b.here[0], y2: b.here[1], stroke: RATING_COLOR[e.rating], 'stroke-width': lit ? 5 : e.used ? 3 : 1.5,
        'stroke-dasharray': DASH[e.rating], 'vector-effect': 'non-scaling-stroke', opacity: sel && !lit ? 0.3 : far ? 0.35 : e.used ? 0.95 : 0.55 }, links);
    }
    const lay = G.labelLayout(px, this.vp.visibleBox());
    const labels = [];
    for (const n of byId.values()) {
      const g = el('g', { transform: `translate(${n.here[0]} ${n.here[1]})`, 'data-mesh': n.id, style: 'cursor:pointer', opacity: n.level ? 0.6 : 1 }, nodes);
      if (this.selected === n.id) el('circle', { r: px(17), class: 'device-ring' }, g);
      if (isWeak(n.rating)) el('circle', { r: px(13), class: 'eval-weak-ring' }, g);
      const color = isRoot(n) ? 'var(--dev-mesh)' : n.rating ? RATING_COLOR[n.rating] : 'var(--dev-unmeasured)';
      const attrs = { fill: color, stroke: 'var(--handle-fill)', 'stroke-width': 2, 'stroke-dasharray': n.level ? '3 2' : null, 'vector-effect': 'non-scaling-stroke' };
      if (isRoot(n)) {
        el('polygon', { points: G.pointsAttr([0, 1, 2, 3, 4, 5].map((i) => G.rotate([0, -px(12)], i * 60))), ...attrs }, g);
        el('circle', { r: px(3.5), fill: 'var(--handle-fill)' }, g);
      } else if (n.role === 'router') {
        el('rect', { x: -px(8), y: -px(8), width: px(16), height: px(16), rx: px(3), ...attrs }, g);
      } else {
        el('circle', { r: px(7), ...attrs }, g);
      }
      lay.obstacle(n.here, px(10));
      const floor = n.level ? ` ${n.level > 0 ? '↑' : '↓'}` : '';
      const s = this.selected === n.id;
      labels.push({ g, pos: n.here, force: s, prio: s ? 0 : isRoot(n) ? 1 : isWeak(n.rating) ? 2 : n.level ? 4 : 3, texts: [`${n.name}${floor}`] });
    }
    labels.sort((a, b) => a.prio - b.prio);
    for (const l of labels) {
      const r = lay.place(l.pos, l.texts, px(12), px(12), l.force);
      if (!r) continue;
      const label = el('text', { x: r.x, y: r.y, 'text-anchor': r.anchor, class: 'device-label', 'font-size': px(12) }, l.g);
      label.textContent = r.text;
    }
    const place = this.suggestion?.net === net.id ? this.suggestion.res.place : null;
    if (place && place.floor_id === this.floor.id) {
      const g = el('g', { transform: `translate(${place.pos[0]} ${place.pos[1]})`, id: 'mesh-suggestion' }, nodes);
      el('circle', { r: px(18), class: 'device-ring' }, g);
      el('path', { d: `M${-px(9)} 0H${px(9)}M0 ${-px(9)}V${px(9)}`, stroke: 'var(--accent)', 'stroke-width': 4, 'vector-effect': 'non-scaling-stroke' }, g);
      const label = el('text', { x: px(22), y: px(4), class: 'device-label', 'font-size': px(13) }, g);
      label.textContent = t('Neuer Router');
    }
  }

  down(e) {
    const g = e.target.closest?.('[data-mesh]');
    if (g) {
      this.select(g.dataset.mesh);
      return true;
    }
    return 'pan';
  }

  // --- Panel ------------------------------------------------------------------------------

  renderPanel() {
    const { ctx } = this;
    const p = ctx.panel;
    const scroll = p.scrollTop;
    p.replaceChildren();
    const head = section(p, t('Zigbee und Thread'));
    const floors = ctx.floorsSorted();
    if (floors.length && this.floor) {
      const sel = document.createElement('select');
      sel.setAttribute('aria-label', t('Stockwerk'));
      for (const f of floors) sel.appendChild(new Option(f.name, f.id, false, f.id === this.floor.id));
      sel.addEventListener('change', () => ctx.navigate(`#/netze/${sel.value}`));
      head.appendChild(sel);
    }
    if (this.error) { div(head, 'callout', this.error); return; }
    if (!this.data) { div(head, 'small muted', t('Lade …')); return; }
    const { networks } = this.data;
    if (networks.length) {
      const row = div(head, 'row');
      row.style.flexWrap = 'wrap';
      for (const n of networks) {
        const b = button(row, `${n.name || TECH_LABEL[n.tech]} · ${TECH_LABEL[n.tech]}`, () => {
          sessionStorage.setItem(NET_KEY, n.id);
          this.selected = null;
          this.renderHint();
          this.renderPanel();
          this.renderOverlay();
        });
        b.dataset.net = n.id;
        const active = n.id === this.net.id;
        if (active) b.classList.add('active');
        b.setAttribute('aria-pressed', String(active));
      }
    }
    this.renderScan(networks.length ? null : head);
    if (this.net) {
      this.renderResult(p, this.net);
      this.renderFindings(p, this.net);
      this.renderNodes(p, this.net);
      if (this.net.links.length) this.renderSuggest(p, this.net);
      this.renderChannels(p);
      this.renderScan(section(p, t('Abfrage')));
    }
    p.scrollTop = scroll;
  }

  renderScan(parent) {
    if (!parent) return;
    const { scan, measured_at: at, notes, demo, ha } = this.data;
    if (demo) {
      div(parent, 'small muted', t('Beispielhaus: Die Netze sind fest hinterlegt.'));
      return;
    }
    if (at) {
      div(parent, 'small', t('Stand vom {when}', { when: new Date(at).toLocaleString(locale(), { dateStyle: 'short', timeStyle: 'short' }) }));
    } else {
      div(parent, 'small', t('Die App liest Zigbee-Netze aus Zigbee2MQTT oder ZHA und Thread-Netze aus Home Assistant: Wer hängt an wem, wie gut ist der Weg, welche Kanäle stören sich?'));
    }
    if (scan.error) div(parent, 'finding error', scan.error);
    for (const n of notes) div(parent, 'finding info', n);
    if (at && !this.data.networks.length && !scan.running) div(parent, 'finding info', t('Keine Zigbee- oder Thread-Netze gefunden.'));
    if (!ha) div(parent, 'callout', t('Kein Zugang zu Home Assistant. Die App braucht ihn, um die Netze zu lesen.'));
    const b = button(parent, scan.running ? t('Abfrage läuft …') : t('Netze abfragen'), () => this.scan());
    b.id = 'mesh-scan';
    b.disabled = scan.running || !ha;
    if (!at) b.classList.add('primary');
    const status = div(parent, 'small muted', scan.running ? scan.step
      : t('Zigbee2MQTT fragt dabei jeden Router nach seinen Nachbarn. Das dauert ein paar Minuten, Geräte können solange etwas träger reagieren.'));
    status.setAttribute('aria-live', 'polite');
  }

  async scan() {
    try {
      this.data.scan = await api.meshScan();
      this.renderPanel();
      this.timer = setTimeout(() => this.load(), POLL_MS);
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
    }
  }

  renderResult(p, net) {
    const s = section(p, t('Ergebnis'));
    const st = net.stats;
    div(s, 'small', [net.channel ? t('Kanal {ch}', { ch: net.channel }) : null, st.routers === 1 ? t('1 Router') : t('{n} Router', { n: st.routers }), tn('{n} Endgerät', '{n} Endgeräte', st.ends),
      t('{n} auf dem Plan', { n: st.placed })].filter(Boolean).join(' · '));
    if (!st.devices || !net.links.length) return;
    const bar = div(s, 'cov-bar');
    bar.setAttribute('role', 'img');
    const parts = RATINGS.filter((r) => st[r]).map((r) => `${st[r]} ${RATING_LABEL[r]}`);
    if (st.unknown) parts.push(t('{n} ohne bekannten Weg', { n: st.unknown }));
    bar.setAttribute('aria-label', parts.join(', '));
    for (const r of [...RATINGS, 'unknown']) {
      if (!st[r]) continue;
      const seg = div(bar, 'cov-seg');
      seg.style.width = `${(st[r] / st.devices) * 100}%`;
      seg.style.background = RATING_COLOR[r] || 'var(--dev-unmeasured)';
    }
    div(s, 'small', t('Weg je Gerät: {parts}', { parts: parts.join(', ') }));
  }

  renderFindings(p, net) {
    const s = section(p, t('Hinweise'));
    const all = [...net.findings, ...this.data.findings];
    if (!all.length) div(s, 'small muted', t('Keine Auffälligkeiten.'));
    for (const f of all) div(s, `finding ${f.level}`, f.text);
  }

  strength(link) {
    if (!link) return '–';
    if (link.rssi !== undefined) return `${link.rssi} dBm`;
    return link.lqi !== undefined ? `LQI ${link.lqi}` : t('Güte {lq} von 3', { lq: link.lq });
  }

  renderNodes(p, net) {
    const s = section(p, t('Geräte'));
    const names = new Map(net.nodes.map((n) => [n.id, n.name]));
    const list = div(s, 'list device-list');
    for (const n of net.nodes) {
      const row = div(list, `ev-device${this.selected === n.id ? ' selected' : ''}`);
      row.id = `mesh-${n.id}`;
      const top = div(row, 'row');
      const dot = div(top, `device-dot ${isRoot(n) ? 'kind-mesh' : n.rating || ''}`);
      if (!isRoot(n)) dot.style.background = RATING_COLOR[n.rating] || 'var(--dev-unmeasured)';
      div(top, 'title', n.name).style.flex = '1';
      if (!n.available) div(top, 'badge warn', t('nicht erreichbar'));
      else if (!isRoot(n)) div(top, `rssi ${n.rating || ''}`, n.rating ? RATING_LABEL[n.rating] : t('kein Weg'));
      div(row, 'small muted', [ROLE_LABEL[n.role], n.area, n.floor && n.floor_id !== this.floor?.id ? n.floor : null, n.floor ? null : t('nicht auf dem Plan')].filter(Boolean).join(' · '));
      if (n.path.length > 1) {
        const via = n.path.slice(1).map((id) => names.get(id)).join(' → ');
        div(row, 'small', this.selected === n.id ? t('{value} · Weg: {via}', { value: this.strength(n.link), via })
          : t('{value} an {name}', { value: this.strength(n.link), name: names.get(n.path[1]) }));
      }
      const pick = () => {
        this.select(n.id);
        if (this.selected && n.here && !n.level) this.vp.centerOn(n.here);
      };
      row.addEventListener('click', pick);
      makeInteractive(row, pick);
    }
    if (net.nodes.some((n) => n.here)) {
      if (!net.links.length) return;
      const label = document.createElement('label');
      label.className = 'check-row';
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = this.showAll;
      box.addEventListener('change', () => {
        this.showAll = box.checked;
        sessionStorage.setItem(ALL_KEY, box.checked ? '1' : '0');
        this.renderOverlay();
      });
      label.append(box, t('Alle Verbindungen zeigen'));
      s.appendChild(label);
    } else if (this.floor) {
      button(s, t('Geräte platzieren'), () => this.ctx.navigate(`#/stockwerk/${this.floor.id}`));
    }
    div(s, 'small muted', net.tech === 'thread'
      ? t('Signal in dBm aus den Nachbartabellen der Matter-Geräte. Der Weg ist aus den Verbindungen berechnet; das Netz kann gerade einen anderen nehmen.')
      : t('LQI (0–255) ist kein dBm und je Funkchip anders berechnet, die Einordnung ist deshalb grob. Der Weg ist aus den Verbindungen berechnet; das Netz kann gerade einen anderen nehmen.'));
  }

  renderSuggest(p, net) {
    const s = section(p, t('Zusätzlicher Router'));
    const mine = this.suggestion?.net === net.id ? this.suggestion.res : null;
    if (mine) {
      div(s, mine.place ? 'callout' : 'finding info', mine.text);
      if (mine.unplaced.length && mine.place) {
        div(s, 'small muted', tn('{n} Gerät mit schwachem Weg steht nicht auf dem Plan und zählt nicht mit.', '{n} Geräte mit schwachem Weg stehen nicht auf dem Plan und zählen nicht mit.', mine.unplaced.length));
      }
      if (mine.place && mine.place.floor_id !== this.floor?.id) {
        button(s, t('Stelle zeigen'), () => {
          sessionStorage.setItem('ws-mesh-suggest', JSON.stringify(this.suggestion));
          this.ctx.navigate(`#/netze/${mine.place.floor_id}`);
        });
      }
    } else {
      div(s, 'small muted', t('Sucht den besten Platz für einen Router (z. B. Zwischenstecker), der schwache Geräte erreicht. Rechnet mit Wänden und Decken wie die WLAN-Karte.'));
    }
    const b = button(s, t('Platz berechnen'), async () => {
      b.disabled = true;
      b.textContent = t('Rechne …');
      try {
        this.suggestion = { net: net.id, res: await api.meshRouter(net.id) };
      } catch (e) {
        this.ctx.toast(friendlyError(e), 'error');
      }
      if (this.gone) return;
      this.renderPanel();
      this.renderOverlay();
    });
    b.id = 'mesh-suggest';
  }

  renderChannels(p) {
    const s = section(p, t('Kanäle bei 2,4 GHz'));
    const { rows, wlan, known, foreign_known: foreign } = this.data.channels;
    const names = new Map(this.data.networks.map((n) => [n.id, n.name || TECH_LABEL[n.tech]]));
    div(s, 'small', known ? t('Eigenes WLAN auf Kanal {ch}. Zigbee und Thread nutzen dasselbe Band mit eigenen Kanälen 11 bis 26.', { ch: wlan.join(', ') })
      : t('Ohne Messlauf sind die eigenen WLAN-Kanäle nicht bekannt.'));
    const table = document.createElement('table');
    table.className = 'mini tight';
    const hr = table.createTHead().insertRow();
    for (const [h, cls] of [[t('Kanal'), 'num'], [t('eigenes WLAN'), ''], ...(foreign ? [[t('fremdes WLAN'), 'num']] : []), [t('belegt von'), '']]) {
      const th = document.createElement('th');
      th.textContent = h;
      th.className = cls;
      hr.appendChild(th);
    }
    const body = table.createTBody();
    for (const r of rows) {
      const tr = body.insertRow();
      if (r.nets.length) tr.className = 'current';
      const cell = (text, cls = '') => { const c = tr.insertCell(); c.textContent = text; c.className = cls; };
      cell(r.channel, 'num');
      cell(r.own.length ? t('stört: Kanal {ch}', { ch: r.own.map((x) => x.channel).join(', ') }) : known ? t('frei') : '?');
      if (foreign) cell(r.foreign ? tn('{n} Messpunkt', '{n} Messpunkte', r.foreign) : t('frei'), 'num');
      cell(r.nets.map((id) => names.get(id)).join(', '));
    }
    s.appendChild(table);
    div(s, 'small muted', t('15, 20 und 25 liegen in den Lücken der WLAN-Kanäle 1, 6 und 11. Kanal 26 können nicht alle Geräte.'));
  }
}
