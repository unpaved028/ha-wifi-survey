// Ansicht „Auswertung“: Messwerte je Gerät, berechnete Ausleuchtung über alle Stockwerke, Hinweise.

import { api } from './api.js';
import { el, Viewport, isTyping } from './viewport.js';
import * as G from './geom.js';
import { section, div, button, makeInteractive, friendlyError } from './plans.js';
import { slider } from './floor.js';
import { locale, num, t, tn } from './i18n.js';

export const RATING_COLOR = { gut: '#1a9850', ausreichend: '#91cf60', schwach: '#fdae61', kritisch: '#d73027' };
export const RATING_LABEL = { gut: t('gut'), ausreichend: t('ausreichend'), schwach: t('schwach'), kritisch: t('kritisch') };
// Anteile der Hausfläche als gestapelter Balken: gut, ausreichend, schwach, darunter (Werte kumuliert)
function coverageBar(parent, c) {
  const parts = [['gut', c.gut], ['ausreichend', c.ausreichend - c.gut], ['schwach', c.schwach - c.ausreichend], ['kritisch', 100 - c.schwach]];
  const bar = div(parent, 'cov-bar');
  bar.setAttribute('role', 'img');
  bar.setAttribute('aria-label', t('Hausfläche: {gut} % gut, {ok} % mindestens ausreichend, {weak} % mindestens schwach',
    { gut: c.gut, ok: c.ausreichend, weak: c.schwach }));
  for (const [k, v] of parts) {
    if (v <= 0) continue;
    const seg = div(bar, `cov-seg ${k}`);
    seg.style.width = `${v}%`;
    seg.style.background = RATING_COLOR[k];
    seg.title = `${RATING_LABEL[k]}: ${Math.round(v)} %`;
  }
}
const SIM_KEY = 'ws-sim';   // Simulation bleibt beim Wechsel des Stockwerks erhalten (sessionStorage)

const TEXTS = {
  simScoreLabel: t('Versorgungswert (Haus)'),
  simBeforeAfter: (before, after, diff) => t('{before} → {after} von 100{diff}', { before, after, diff: diff ? ` (${diff})` : '' }),
  openPlans: t('Zu den Plänen'),
  noFloors: t('Noch kein Stockwerk angelegt. Lege zuerst unter „Pläne“ ein Stockwerk an.'),
  openFloor: (name) => t('„{name}“ öffnen', { name }),
  placeApHere: t('Zugangspunkt auf diesem Stockwerk platzieren'),
  noMeasuredDevs: t('Noch keine gemessenen Geräte auf diesem Stockwerk platziert.'),
};

function staggerApLabel(placed, pos, baseTy, dir, px) {
  let ty = baseTy;
  const step = dir * px(15);
  const wBox = px(180);
  const hBox = px(14);
  while (placed.some(([ox, oy]) => Math.abs(pos[0] - ox) < wBox && Math.abs((pos[1] + ty) - oy) < hBox)) {
    ty += step;
  }
  placed.push([pos[0], pos[1] + ty]);
  return ty;
}

function loadSim() {
  const empty = { active: false, moved: {}, off: [], added: [], movable: null, add: 0 };
  try {
    return { ...empty, ...JSON.parse(sessionStorage.getItem(SIM_KEY) || '{}') };
  } catch {
    return empty;
  }
}

export class EvaluationView {
  constructor(ctx, floorId) {
    this.ctx = ctx;
    this.floorId = floorId;
    this.ev = null;
    this.error = null;
    this.mapKey = 'best';
    this.band = ['5', '6'].includes(sessionStorage.getItem('ws-band')) ? sessionStorage.getItem('ws-band') : '2.4';   // Karte und Abdeckung je Band
    this.heatOpacity = 0.75;
    this.selected = null;
    this.overview = null;
    this.sim = loadSim();
    this.simResult = null;
    this.simBusy = false;
    this.lastRec = null;
    this.drag = null;
  }

  async mount() {
    const floors = this.ctx.floorsSorted();
    this.floor = floors.find((f) => f.id === this.floorId) || floors.find((f) => f.scale && f.devices?.length) || floors[0];
    this.vp = new Viewport(this.ctx.svg, { onChange: () => this.renderOverlay() });
    this.vp.handler = this;
    this.keyHandler = (e) => { if (!isTyping(e) && (e.key === 'f' || e.key === 'F')) this.vp.fit(); };
    window.addEventListener('keydown', this.keyHandler);
    if (!this.floor) {
      this.renderPanel();
      return;
    }
    const w = this.vp.world;
    this.layer = { image: el('g', {}, w), heat: el('g', {}, w), walls: el('g', {}, w), area: el('g', {}, w), links: el('g', {}, w), devices: el('g', {}, w) };
    el('rect', { x: 0, y: 0, width: this.floor.image_w, height: this.floor.image_h, fill: 'var(--plan-paper)', class: 'plan-paper' }, this.layer.image);
    el('image', { href: api.floorImageUrl(this.floor), x: 0, y: 0, width: this.floor.image_w, height: this.floor.image_h, opacity: 0.45, class: 'plan-img' }, this.layer.image);
    this.vp.contentBox = { x: 0, y: 0, w: this.floor.image_w, h: this.floor.image_h };
    this.ctx.hint(t('Farben: berechnetes Signal aller Zugangspunkte im Haus, auch durch die Decken (grün stark, rot schwach). Gestrichelt: gezählte Hausfläche. Punkte: Geräte, eingefärbt nach ihrem gemessenen Signal; orangener Ring = hängt an einem schwächeren Zugangspunkt als möglich.'));
    await this.load();
    requestAnimationFrame(() => this.fitToGrid());
  }

  async unmount() {
    window.removeEventListener('keydown', this.keyHandler);
    this.vp.destroy();
  }

  async load() {
    try {
      this.ev = await api.evaluation(this.floor.id);
      this.error = null;
      this.checkMapKey();
    } catch (e) {
      this.ev = null;
      this.error = e.message;
    }
    this.renderStage();
    this.renderPanel();
    if (this.ev) {
      this.loadOverview();
      if (this.sim.active) this.runSim();
    }
  }

  async loadOverview() {
    try {
      this.overview = await api.evaluationOverview();
    } catch {
      this.overview = null;
    }
    this.renderPanel();
  }

  // Band der Karte und der Simulation (Paket A1): 5 und 6 GHz nur, wenn es dafür Karten gibt
  shownBand() {
    return this.band !== '2.4' && this.ev?.[`maps${this.band}`]?.length ? this.band : '2.4';
  }

  bandMaps() {
    return this.ev?.[`maps${this.bandKey()}`] || [];
  }

  // Endung der Felder je Band: maps, maps5, maps6
  bandKey() {
    return this.shownBand() === '2.4' ? '' : this.shownBand();
  }

  bandName() {
    return num(this.shownBand());
  }

  checkMapKey() {
    const maps = this.bandMaps();
    if (!maps.includes(this.mapKey)) this.mapKey = maps.includes('best') ? 'best' : maps[0];
  }

  setBand(band) {
    this.band = band;
    sessionStorage.setItem('ws-band', band);
    this.checkMapKey();
    if (this.sim.active) { this.runSim(); return; }   // Simulation im neuen Band durchrechnen
    this.renderStage();
    this.renderPanel();
  }

  bandButtons(parent) {
    const bands = div(parent, 'row');
    for (const [b, label] of [['2.4', t('2,4 GHz')], ['5', '5 GHz'], ['6', '6 GHz']]) {
      if (b !== '2.4' && !this.ev?.[`maps${b}`]?.length) continue;
      const btn = button(bands, label, () => this.setBand(b));
      const active = this.shownBand() === b;
      if (active) btn.classList.add('active');
      btn.setAttribute('aria-pressed', String(active));
    }
  }

  fitToGrid() {
    if (!this.ev) { this.vp.fit(); return; }
    const g = this.ev.grid;
    this.vp.fit({ x: g.x, y: g.y, w: g.cols * g.cell_px, h: g.rows * g.cell_px });
  }

  // --- Zeichenfläche ----------------------------------------------------------------------

  renderStage() {
    if (!this.layer) return;
    const { heat, walls, area } = this.layer;
    heat.replaceChildren();
    walls.replaceChildren();
    area.replaceChildren();
    for (const poly of this.ev?.area?.outline || []) {
      el('polygon', { points: poly.map((q) => q.join(',')).join(' '), fill: 'none', stroke: 'var(--outline-eval)', 'stroke-width': 2.5,
        'stroke-dasharray': '10 6', 'vector-effect': 'non-scaling-stroke', opacity: 0.85 }, area);
    }
    for (const w of this.floor.walls) {
      el('line', { x1: w.a[0], y1: w.a[1], x2: w.b[0], y2: w.b[1], stroke: 'var(--wall-map)', 'stroke-width': w.thickness_px, 'stroke-opacity': 0.55, 'stroke-linecap': 'butt' }, walls);
    }
    if (this.ev && this.mapKey) {
      const g = this.ev.grid;
      const simMap = this.simulating() ? this.simResult.floor.map : null;
      el('image', {
        href: simMap || api.heatmapUrl(this.floor.id, this.mapKey, this.ev.measured_at, this.shownBand()),
        x: g.x, y: g.y, width: g.cols * g.cell_px, height: g.rows * g.cell_px,
        preserveAspectRatio: 'none', opacity: this.heatOpacity, class: 'heat',
      }, heat);
    }
    this.renderOverlay();
  }

  renderOverlay() {
    if (!this.layer) return;
    this.ctx.status(undefined, `Zoom ${G.fmt(this.vp.s * 100, 0)} %`);
    const { links, devices } = this.layer;
    links.replaceChildren();
    devices.replaceChildren();
    if (!this.ev) return;
    const px = (n) => this.vp.px(n);
    // Beschriftungen nur dort, wo Platz ist: erst alle Marker, dann Texte nach Wichtigkeit
    const lay = G.labelLayout(px, this.vp.visibleBox());
    const labels = [];
    const isWeak = (r) => r === 'schwach' || r === 'kritisch';
    if (!this.simulating()) this.drawAps(links, devices, px, lay);
    for (const d of this.ev.devices) {
      const c = d.connected;
      const g = el('g', { transform: `translate(${d.pos[0]} ${d.pos[1]})`, 'data-eval': d.key, style: 'cursor:pointer' }, devices);
      if (d.sticky) el('circle', { r: px(13), fill: 'none', stroke: 'var(--warn)', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }, g);
      if (this.selected === d.key) el('circle', { r: px(16), class: 'device-ring' }, g);
      if (c && isWeak(c.rating)) {
        el('circle', { r: px(11.5), class: 'eval-weak-ring' }, g);
      }
      el('circle', { r: px(8), fill: c ? RATING_COLOR[c.rating] : 'var(--dev-unmeasured)', stroke: 'var(--handle-fill)', 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke' }, g);
      lay.obstacle(d.pos, px(9));
      const sel = this.selected === d.key;
      labels.push({ g, pos: d.pos, fs: px(12), gap: px(11), force: sel, prio: sel ? 0 : c && isWeak(c.rating) ? 1 : 2,
        texts: [`${d.label}${c ? ` ${c.rssi}` : ''}`, c ? `${c.rssi}` : null] });
    }
    for (const s of this.ev.survey || []) {   // Messpunkte vom Rundgang mit dem Handy (Rauten)
      const g = el('g', { transform: `translate(${s.pos[0]} ${s.pos[1]})` }, devices);
      if (s.best && isWeak(s.best.rating)) {
        el('circle', { r: px(11.5), class: 'eval-weak-ring' }, g);
      }
      el('rect', { x: -px(6), y: -px(6), width: px(12), height: px(12), transform: 'rotate(45)', fill: s.best ? RATING_COLOR[s.best.rating] : 'var(--dev-unmeasured)',
        stroke: 'var(--handle-fill)', 'stroke-width': 1.5, 'vector-effect': 'non-scaling-stroke' }, g);
      lay.obstacle(s.pos, px(7));
      if (s.best) {
        labels.push({ g, pos: s.pos, fs: px(11), gap: px(8), prio: isWeak(s.best.rating) ? 1 : 3,
          texts: [`M${s.n} ${s.best.rssi}`, `${s.best.rssi}`] });
      }
    }
    labels.sort((a, b) => a.prio - b.prio);
    for (const l of labels) {
      const r = lay.place(l.pos, l.texts, l.fs, l.gap, l.force);
      if (!r) continue;
      const tt = el('text', { x: r.x, y: r.y, 'text-anchor': r.anchor, class: 'device-label', 'font-size': l.fs }, l.g);
      tt.textContent = r.text;
    }
    if (this.simulating()) this.drawSimAps(devices, px);   // obenauf, damit sie sich ziehen lassen
  }

  drawAps(links, devices, px, lay = null) {
    const apPos = Object.fromEntries(this.ev.aps.map((a) => [a.key, a.pos]));
    // Zugangspunkte anderer Stockwerke nur, wenn ein Gerät hier daran hängt oder die Karte ihn zeigt
    const wanted = new Set(this.ev.devices.map((d) => d.connected?.ap).filter(Boolean));
    if (this.mapKey !== 'best') wanted.add(this.mapKey);
    for (const d of this.ev.devices) {
      const c = d.connected;
      if (c && apPos[c.ap]) {
        el('line', { x1: d.pos[0], y1: d.pos[1], x2: apPos[c.ap][0], y2: apPos[c.ap][1], stroke: RATING_COLOR[c.rating] || 'var(--wall-fallback)',
          'stroke-width': 2, 'stroke-dasharray': '6 4', 'vector-effect': 'non-scaling-stroke', opacity: 0.9 }, links);
      }
    }
    const placed = [];
    for (const a of this.ev.aps) {
      if (!a.same_floor && !wanted.has(a.key)) continue;
      const g = el('g', { transform: `translate(${a.pos[0]} ${a.pos[1]})` }, devices);
      if (a.same_floor) {
        el('circle', { r: px(11), fill: 'var(--dev-ap)', stroke: 'var(--handle-fill)', 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke' }, g);
        el('circle', { r: px(4), fill: 'var(--handle-fill)' }, g);
      } else {
        el('circle', { r: px(11), fill: 'var(--handle-fill)', 'fill-opacity': 0.8, stroke: 'var(--dev-ap)', 'stroke-width': 2, 'stroke-dasharray': '4 3', 'vector-effect': 'non-scaling-stroke' }, g);
        el('circle', { r: px(4), fill: 'var(--dev-ap)' }, g);
      }
      // Zugangspunkte darüber: Beschriftung oben, darunter: unten; bei Überlappung vertikal staffeln
      const ty = staggerApLabel(placed, a.pos, a.same_floor ? px(4) : a.above ? px(-11) : px(17), a.above ? -1 : 1, px);
      const tt = el('text', { x: px(14), y: ty, class: 'device-label', 'font-size': px(13) }, g);
      tt.textContent = a.same_floor ? a.label : `${a.label} ${a.above ? '↑' : '↓'} ${a.floor}`;
      if (lay) {
        lay.obstacle(a.pos, px(12));
        lay.text(a.pos[0] + px(14), a.pos[1] + ty, tt.textContent, px(13));
      }
    }
  }

  down(e, w) {
    if (this.simulating()) {   // Zugangspunkt dieses Stockwerks ziehen
      const ap = e.target.closest?.('[data-ap]');
      const a = ap && this.simResult.floor.aps.find((x) => x.key === ap.dataset.ap);
      if (a && a.same_floor && !a.off) {
        this.drag = { key: a.key, start: w, from: [...a.pos], g: ap, pos: null };
        return true;
      }
    }
    const g = e.target.closest?.('[data-eval]');
    if (g) {
      this.selected = g.dataset.eval;
      this.renderOverlay();
      this.renderPanel();
      document.getElementById(`ev-${this.selected}`)?.scrollIntoView({ block: 'nearest' });
      return true;
    }
    return 'pan';
  }

  move(e, w) {
    const d = this.drag;
    if (!d) return;
    d.pos = [d.from[0] + w[0] - d.start[0], d.from[1] + w[1] - d.start[1]];
    d.g.setAttribute('transform', `translate(${d.pos[0]} ${d.pos[1]})`);
  }

  up() {
    const d = this.drag;
    this.drag = null;
    if (!d?.pos) return;
    const pos = d.pos.map((v) => Math.round(v * 10) / 10);
    if (d.key.startsWith('neu:')) {
      const n = this.sim.added.find((x) => `neu:${x.id}` === d.key);
      if (n) Object.assign(n, { pos, floor_id: this.floor.id });
    } else {
      this.sim.moved[d.key] = { floor_id: this.floor.id, pos };
    }
    this.saveSim();
    this.runSim();
  }

  cancel() {
    this.drag = null;
    this.renderOverlay();
  }

  hover(e, w) {
    if (!this.floor?.scale) return;
    const ppm = this.floor.scale.px_per_m;
    this.ctx.status(`x ${G.fmt(w[0] / ppm, 2)} m · y ${G.fmt(w[1] / ppm, 2)} m`);
  }

  // --- Panel ------------------------------------------------------------------------------

  renderPanel() {
    const { ctx } = this;
    const p = ctx.panel;
    const scroll = p.scrollTop;
    p.replaceChildren();
    const floors = ctx.floorsSorted();
    const head = section(p, t('Auswertung'));
    if (!floors.length) {
      div(head, 'callout', TEXTS.noFloors);
      button(head, TEXTS.openPlans, () => ctx.navigate('#/plaene')).className = 'primary';
      return;
    }
    const sel = document.createElement('select');
    for (const f of floors) sel.appendChild(new Option(`${f.name}${f.scale ? '' : t(' (ohne Maßstab)')}`, f.id, false, f.id === this.floor.id));
    sel.addEventListener('change', () => ctx.navigate(`#/auswertung/${sel.value}`));
    head.appendChild(sel);

    if (this.error) {
      const msg = friendlyError(this.error);
      const hs = section(p, t('Hinweis'));
      const needsScale = /maßstab|scale/i.test(msg);
      div(hs, 'callout', needsScale
        ? t('{msg} Stockwerk öffnen und mit dem Werkzeug „Maßstab“ kalibrieren.', { msg }) : msg);
      if (needsScale || /wände|walls|geräte|devices/i.test(msg)) {
        button(hs, TEXTS.openFloor(this.floor.name), () => ctx.navigate(`#/stockwerk/${this.floor.id}`)).className = 'primary';
      }
      p.scrollTop = scroll;
      return;
    }
    if (!this.ev) return;
    const ev = this.ev;

    // Ergebnis zuerst: auf dem Handy ist der Platz unter der Karte knapp
    const c = ev[`coverage${this.bandKey()}`];
    const shares = ev[`shares${this.bandKey()}`];
    if (c && ev.maps.length && !this.simulating()) {
      const res = section(p, t('Ergebnis'));
      div(res, 'small', t('Hausfläche {flaeche_m2} m²{hull}, alle Zugangspunkte im Haus, {bandName} GHz:', { flaeche_m2: G.fmt(c.flaeche_m2, 0), hull: { hull: t(' (geschätzt)'), outline: t(' (eigener Umriss)') }[ev.area?.source] || '', bandName: this.bandName() }));
      coverageBar(res, c);
      const kv = document.createElement('dl');
      kv.className = 'kv';
      for (const [label, limit] of [['gut', '≥ −60 dBm'], ['ausreichend', '≥ −70 dBm'], ['schwach', '≥ −80 dBm']]) {
        const dt = document.createElement('dt');
        dt.textContent = `${label === 'gut' ? RATING_LABEL[label] : t('mind. {label}', { label: RATING_LABEL[label] })} (${limit})`;
        const dd = document.createElement('dd');
        dd.textContent = `${c[label]} %`;
        kv.append(dt, dd);
      }
      res.appendChild(kv);
      if (shares?.length) {
        div(res, 'small', t('Am stärksten: ') + shares.map((x) => `${x.label}${x.floor !== ev.floor ? ` (${x.floor})` : ''} ${x.share} %`).join(', '));
      }
    }
    const map = section(p, t('Karte'));
    if (!ev.maps.length) {
      const box = div(map, 'callout');
      div(box, '', t('Kein Zugangspunkt erreicht dieses Stockwerk. Router oder Repeater mit dem Werkzeug „Geräte“ (G) platzieren (aus dem Messlauf oder als eigenes Gerät) und die Stockwerke ausrichten.'));
      const b = button(box, TEXTS.placeApHere, () => ctx.navigate(`#/stockwerk/${this.floor.id}`));
      b.className = 'primary';
      b.style.marginTop = '6px';
    } else {
      if (this.simulating()) {
        if (ev.maps5?.length || ev.maps6?.length) this.bandButtons(map);
        div(map, 'small', this.shownBand() !== '2.4'
          ? t('Die Karte zeigt die Simulation bei {bandName} GHz: beste Versorgung aller Zugangspunkte mit {bandName2} GHz.', { bandName: this.bandName(), bandName2: this.bandName() })
          : t('Die Karte zeigt die Simulation: beste Versorgung aller Zugangspunkte.'));
      } else {
        if (ev.maps5?.length || ev.maps6?.length) this.bandButtons(map);
        const maps = this.bandMaps();
        const ms = document.createElement('select');
        if (maps.includes('best')) ms.appendChild(new Option(t('Beste Versorgung (alle Zugangspunkte)'), 'best', false, this.mapKey === 'best'));
        for (const a of ev.aps) {
          if (maps.includes(a.key)) ms.appendChild(new Option(a.same_floor ? a.label : `${a.label} (${a.floor})`, a.key, false, this.mapKey === a.key));
        }
        ms.addEventListener('change', () => { this.mapKey = ms.value; this.renderStage(); });
        map.appendChild(ms);
      }
      slider(map, t('Deckkraft der Karte'), this.heatOpacity, (v) => {
        this.heatOpacity = v;
        this.layer.heat.querySelector('image')?.setAttribute('opacity', v);
      });
      this.renderLegend(map, ev.legend);
    }

    this.renderHouse(p);

    const devs = section(p, t('Geräte (gemessen)'));
    const sorted = [...ev.devices].sort((x, y) => (x.connected?.rssi ?? 0) - (y.connected?.rssi ?? 0));
    if (!sorted.length) div(devs, 'small muted', TEXTS.noMeasuredDevs);
    const weak = sorted.filter((d) => d.connected && (d.connected.rating === 'schwach' || d.connected.rating === 'kritisch')).length;
    if (sorted.length) {
      div(devs, weak ? 'finding warn' : 'small muted', weak
        ? tn('{n} Gerät mit schwachem Signal (oben in der Liste)', '{n} Geräte mit schwachem Signal (oben in der Liste)', weak)
        : t('Alle gemessenen Geräte mindestens ausreichend versorgt.'));
    }
    for (const d of sorted) {
      const c = d.connected;
      const row = div(devs, `ev-device${this.selected === d.key ? ' selected' : ''}`);
      row.id = `ev-${d.key}`;
      const top = div(row, 'row');
      const dot = div(top, `device-dot${c ? ` ${c.rating}` : ''}`);
      dot.style.background = c ? RATING_COLOR[c.rating] : 'var(--dev-unmeasured)';
      const tt = div(top, 'title', d.label);
      tt.style.flex = '1';
      div(top, `rssi ${c?.rating || ''}`, c ? `${c.rssi} dBm (${RATING_LABEL[c.rating] || c.rating})` : '–');
      const sub = c ? t('an {ap_name}{c}{c2}', { ap_name: c.ap_name, c: c.ap_floor && c.ap_floor !== this.floor.name ? ` (${c.ap_floor})` : '', c2: c.band ? `, ${num(c.band)} GHz` : '' })
        : t('keine Messwerte im letzten Messlauf');
      const best = d.best ? t(' · bester anderer: {ap_name} {rssi} dBm', { ap_name: d.best.ap_name, rssi: d.best.rssi }) : '';
      div(row, 'small muted', sub + best);
      const selectDev = () => {
        this.selected = d.key;
        this.vp.centerOn(d.pos, Math.max(this.vp.s, 0.9));
        this.renderPanel();
      };
      row.addEventListener('click', selectDev);
      makeInteractive(row, selectDev);
    }

    const hints = section(p, t('Hinweise'));
    if (!ev.findings.length) div(hints, 'small muted', t('Keine Auffälligkeiten.'));
    for (const f of ev.findings) div(hints, `finding ${f.level}`, f.text);

    this.renderSim(p);
    this.renderRecommend(p);

    const meas = section(p, t('Messlauf'));
    if (this.ev?.measured_at) {
      const when = new Date(this.ev.measured_at).toLocaleString(locale(), { dateStyle: 'short', timeStyle: 'short' });
      div(meas, 'small', t('Messwerte vom {when}', { when }));
    } else if (this.ev) {
      div(meas, 'small', t('Noch kein Messlauf: Planung mit Startwerten.'));
    }
    const mb = button(meas, t('Neu messen'), () => this.measure(mb));
    div(meas, 'small muted', t('Fragt FRITZ!Box und alle Shellys ab, inklusive WLAN-Scan. Dauert etwa eine Minute.'));

    this.renderModel(p, ev.model);
    p.scrollTop = scroll;
  }

  // --- Simulation -------------------------------------------------------------------------

  simulating() {
    return Boolean(this.sim.active && this.simResult?.floor);
  }

  saveSim() {
    sessionStorage.setItem(SIM_KEY, JSON.stringify(this.sim));
  }

  async runSim() {
    this.simBusy = true;
    this.renderPanel();
    try {
      this.simResult = await api.simulate({ floor_id: this.floor.id, moved: this.sim.moved, off: this.sim.off, added: this.sim.added, band: this.shownBand() });
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
    }
    this.simBusy = false;
    this.renderStage();
    this.renderPanel();
  }

  drawSimAps(layer, px) {
    const placed = [];
    for (const a of this.simResult.floor.aps) {
      const color = a.off ? 'var(--dev-unmeasured)' : a.new ? 'var(--scale-color)' : 'var(--dev-ap)';
      const faint = a.same_floor ? 1 : 0.55;   // andere Stockwerke blasser
      if (a.orig) {   // alter Platz, gestrichelt verbunden
        el('line', { x1: a.orig[0], y1: a.orig[1], x2: a.pos[0], y2: a.pos[1], stroke: color, 'stroke-width': 2, 'stroke-dasharray': '6 4', 'vector-effect': 'non-scaling-stroke', opacity: faint }, layer);
        el('circle', { cx: a.orig[0], cy: a.orig[1], r: px(7), fill: 'var(--handle-fill)', 'fill-opacity': 0.6, stroke: color, 'stroke-width': 1.5, 'stroke-dasharray': '3 3', 'vector-effect': 'non-scaling-stroke', opacity: faint }, layer);
      }
      const drag = a.same_floor && !a.off;
      const g = el('g', { transform: `translate(${a.pos[0]} ${a.pos[1]})`, 'data-ap': a.key, style: drag ? 'cursor:grab' : '', opacity: faint }, layer);
      if (a.same_floor) {
        el('circle', { r: px(12), fill: color, stroke: 'var(--handle-fill)', 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke' }, g);
        el('circle', { r: px(4), fill: 'var(--handle-fill)' }, g);
      } else {
        el('circle', { r: px(11), fill: 'var(--handle-fill)', 'fill-opacity': 0.8, stroke: color, 'stroke-width': 2, 'stroke-dasharray': '4 3', 'vector-effect': 'non-scaling-stroke' }, g);
        el('circle', { r: px(4), fill: color }, g);
      }
      if (a.off) {
        const r = px(9);
        el('path', { d: `M${-r} ${-r}L${r} ${r}M${r} ${-r}L${-r} ${r}`, stroke: 'var(--danger)', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }, g);
      }
      const ty = staggerApLabel(placed, a.pos, a.same_floor ? px(4) : a.above ? px(-11) : px(17), a.above ? -1 : 1, px);
      const tt = el('text', { x: px(15), y: ty, class: 'device-label', 'font-size': px(13) }, g);
      const where = a.same_floor ? '' : ` ${a.above ? '↑' : '↓'} ${a.floor}`;
      const state = a.off ? t(' (aus)') : a.new ? t(' (neu)') : a.moved ? t(' ({moved_m} m verschoben)', { moved_m: G.fmt(a.moved_m, 1) }) : '';
      tt.textContent = a.label + where + state;
    }
  }

  renderSim(p) {
    const s = section(p, t('Simulation'));
    if (!this.sim.active) {
      div(s, 'small muted', t('Zugangspunkte virtuell verschieben, abschalten oder ergänzen und sehen, wie sich die Versorgung im ganzen Haus ändert. Die echten Plätze bleiben unverändert.'));
      button(s, t('Simulation starten'), () => { this.sim.active = true; this.saveSim(); this.runSim(); }).className = 'primary';
      return;
    }
    div(s, 'small', t('Zugangspunkte in der Karte ziehen (blau: vorhanden, violett: neu). Die echten Plätze bleiben unverändert.'));
    if (this.simBusy) div(s, 'small muted', t('Rechne …'));
    const r = this.simResult;
    if (r) {
      const sc = div(s, 'sim-score');
      const dlt = r.score.after - r.score.before;
      const diff = Math.abs(dlt) >= 0.05 ? `${dlt > 0 ? '+' : '−'}${G.fmt(Math.abs(dlt), 1)}` : '';
      div(sc, '', TEXTS.simScoreLabel);
      const val = document.createElement('strong');
      val.textContent = TEXTS.simBeforeAfter(G.fmt(r.score.before, 1), G.fmt(r.score.after, 1), diff);
      sc.appendChild(val);
      const tbl = document.createElement('table');
      tbl.className = 'mini tight';
      tbl.innerHTML = `<tr><th>${t('Stockwerk')}</th><th class="num">${t('gut')}</th><th class="num">${t('mind. ausr.')}</th></tr>`;
      for (const f of r.floors) {
        if (!f.before || !f.after) continue;
        const tr = document.createElement('tr');
        if (f.id === this.floor.id) tr.className = 'current';
        tr.innerHTML = `<td></td><td class="num">${f.before.gut} → <b>${f.after.gut}</b> %</td>`
          + `<td class="num">${f.before.ausreichend} → <b>${f.after.ausreichend}</b> %</td>`;
        tr.firstChild.textContent = f.name;
        tbl.appendChild(tr);
      }
      s.appendChild(tbl);
      div(s, 'small', t('Geräte unter −70 dBm: {before} → {after}', { before: r.weak_devices.before, after: r.weak_devices.after }));
      for (const u of r.uplinks) {
        const basis = { measured: t(' (gemessen)'), calibrated: t(' (Modell, abgeglichen an den gemessenen Funkstrecken)') }[u.basis] || '';
        div(s, `finding${u.ok ? '' : ' warn'}`, t('{label}: Die FRITZ!Box kommt dort mit {rssi} dBm an{basis}, ', { label: u.label, rssi: u.rssi, basis })
          + (u.ok ? t('das reicht für die WLAN-Anbindung.') : t('zu schwach für die WLAN-Anbindung; besser per LAN anbinden.')));
      }
      for (const w of r.warnings) div(s, 'finding warn', w);
      if (this.lastRec?.kept?.length) div(s, 'small muted', t('Laut Empfehlung bleiben, wo sie sind: {kept}.', { kept: this.lastRec.kept.join(', ') }));
      if (r.devices.length) {
        const det = document.createElement('details');
        det.className = 'more';
        det.open = r.devices.length <= 8;
        const sum = document.createElement('summary');
        sum.textContent = t('Geräte mit Änderung ({devices})', { devices: r.devices.length });
        det.appendChild(sum);
        const dt = document.createElement('table');
        dt.className = 'mini tight';
        dt.innerHTML = `<tr><th>${t('Gerät')}</th><th class="num">${t('vorher')}</th><th class="num">${t('nachher')}</th></tr>`;
        for (const d of r.devices) {
          const tr = document.createElement('tr');
          tr.innerHTML = `<td><div></div><div class="muted"></div></td><td class="num">${d.before}</td><td class="num"><b>${d.after ?? '–'}</b></td>`;
          tr.querySelector('div').textContent = d.label + (d.floor !== this.floor.name ? ` (${d.floor})` : '');
          tr.querySelector('div.muted').textContent = d.after_ap && d.after_ap !== d.before_ap ? `${d.before_ap} → ${d.after_ap}` : (d.after_ap || d.before_ap || '');
          dt.appendChild(tr);
        }
        det.appendChild(dt);
        div(det, 'small muted', t('Bestes erwartetes Signal in dBm. Gemessene Werte werden um die berechnete Änderung verschoben.'));
        s.appendChild(det);
      }
    }
    for (const a of this.ev.model.aps) {
      const row = div(s, 'sim-ap-row');
      const name = div(row, 'small', a.label);
      name.style.flex = '1';
      const off = this.sim.off.includes(a.key);
      const mv = this.sim.moved[a.key];
      div(name, 'muted', `${a.floor}${off ? t(' · aus') : mv ? t(' · verschoben') : ''}`);
      if (mv) button(row, t('zurück'), () => { delete this.sim.moved[a.key]; this.saveSim(); this.runSim(); });
      button(row, off ? t('an') : t('aus'), () => {
        this.sim.off = off ? this.sim.off.filter((k) => k !== a.key) : [...this.sim.off, a.key];
        this.saveSim();
        this.runSim();
      });
    }
    for (const n of this.sim.added) {
      const row = div(s, 'sim-ap-row');
      const name = div(row, 'small', n.label);
      name.style.flex = '1';
      const fl = this.ctx.floorsSorted().find((f) => f.id === n.floor_id);
      div(name, 'muted', t('{fl} · neu', { fl: fl?.name || '' }));
      button(row, t('entfernen'), () => { this.sim.added = this.sim.added.filter((x) => x !== n); this.saveSim(); this.runSim(); });
    }
    const act = div(s, 'row');
    const add = button(act, t('Repeater hinzufügen'), () => this.addRepeater());
    add.disabled = this.sim.added.length >= 5;
    button(act, t('Zurücksetzen'), () => {
      Object.assign(this.sim, { moved: {}, off: [], added: [] });
      this.lastRec = null;
      this.saveSim();
      this.runSim();
    });
    button(act, t('Beenden'), () => { this.sim.active = false; this.saveSim(); this.renderStage(); this.renderPanel(); });
  }

  renderRecommend(p) {
    const rs = section(p, t('Empfehlung'));
    div(rs, 'small muted', t('Sucht für die angehakten Zugangspunkte den besten Platz auf ihrem Stockwerk: möglichst viel Hausfläche und alle Geräte mit mindestens −60 dBm. Repeater mit WLAN-Anbindung nur dort, wo die FRITZ!Box mit mindestens −65 dBm ankommt. Steckdosen und Netzwerkdosen kennt die App nicht.'));
    const movable = new Set(this.movableKeys());
    for (const a of this.ev.model.aps) {
      const lab = document.createElement('label');
      lab.className = 'check-row';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = movable.has(a.key);
      cb.addEventListener('change', () => {
        const set = new Set(this.movableKeys());
        if (cb.checked) set.add(a.key); else set.delete(a.key);
        this.sim.movable = [...set];
        this.saveSim();
      });
      const note = a.role === 'master' ? t(' (hängt am Internetanschluss)') : a.uplink === 'LAN' ? t(' (per LAN: braucht am neuen Platz eine Netzwerkdose)') : '';
      const txt = document.createElement('span');
      txt.textContent = `${a.label}${note}`;
      lab.append(cb, txt);
      rs.appendChild(lab);
    }
    const addRow = div(rs, 'row');
    div(addRow, 'small', t('Zusätzliche Repeater vorschlagen:'));
    const sel = document.createElement('select');
    for (const n of [0, 1, 2]) sel.appendChild(new Option(String(n), String(n), false, (this.sim.add || 0) === n));
    sel.addEventListener('change', () => { this.sim.add = Number(sel.value); this.saveSim(); });
    addRow.appendChild(sel);
    const rb = button(rs, t('Empfehlung berechnen'), () => this.recommend(rb));
    rb.className = 'primary';
  }

  movableKeys() {
    return this.sim.movable ?? this.ev.model.aps.filter((a) => a.role === 'slave').map((a) => a.key);
  }

  async recommend(btn) {
    btn.disabled = true;
    btn.textContent = t('Rechne … (bis etwa 30 s)');
    try {
      const rec = await api.recommend({ movable: this.movableKeys(), add: this.sim.add || 0, band: this.shownBand() });
      Object.assign(this.sim, { active: true, moved: rec.moved, added: rec.added, off: [] });
      this.lastRec = rec;
      this.saveSim();
      const n = Object.keys(rec.moved).length + rec.added.length;
      this.ctx.toast(n ? tn('Empfehlung: {n} Änderung, Versorgungswert {before} → {after}', 'Empfehlung: {n} Änderungen, Versorgungswert {before} → {after}', n,
        { before: G.fmt(rec.score.before, 1), after: G.fmt(rec.score.after, 1) })
        : t('Keine deutlich bessere Aufstellung gefunden.'), 'ok');
      await this.runSim();
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
      btn.disabled = false;
      btn.textContent = t('Empfehlung berechnen');
    }
  }

  addRepeater() {
    const r = this.ctx.svg.getBoundingClientRect();
    const pos = this.vp.toWorld(r.left + r.width / 2, r.top + r.height / 2).map((v) => Math.round(v * 10) / 10);
    const n = this.sim.added.length + 1;
    this.sim.added.push({ id: `n${Date.now() % 1000000}`, label: n > 1 ? t('Neuer Repeater {n}', { n }) : t('Neuer Repeater'), floor_id: this.floor.id, pos });
    this.saveSim();
    this.runSim();
  }

  renderHouse(p) {
    const s = section(p, t('Haus'));
    const ov = this.overview;
    if (!ov) { div(s, 'small muted', t('Wird berechnet …')); return; }
    const tbl = document.createElement('table');
    tbl.className = 'mini';
    tbl.innerHTML = `<tr><th>${t('Stockwerk')}</th><th class="num">${t('gut')}</th><th class="num">${t('mind. ausr.')}</th><th class="num">${t('Fläche')}</th></tr>`;
    for (const f0 of ov.floors) {
      const f = { ...f0, coverage: f0[`coverage${this.bandKey()}`] };
      const tr = document.createElement('tr');
      tr.className = `link${f.id === this.floor.id ? ' current' : ''}`;
      const name = document.createElement('td');
      name.textContent = f.name;
      tr.appendChild(name);
      if (f.error || !f.coverage) {
        const td = document.createElement('td');
        td.colSpan = 3;
        td.className = 'muted';
        td.textContent = f.error || t('keine Hausfläche erkannt');
        tr.appendChild(td);
      } else {
        for (const v of [`${f.coverage.gut} %`, `${f.coverage.ausreichend} %`, `${G.fmt(f.coverage.flaeche_m2, 0)} m²`]) {
          const td = document.createElement('td');
          td.className = 'num';
          td.textContent = v;
          tr.appendChild(td);
        }
      }
      const openFloor = () => this.ctx.navigate(`#/auswertung/${f.id}`);
      if (f.id === this.floor.id) tr.setAttribute('aria-current', 'true');
      tr.addEventListener('click', openFloor);
      makeInteractive(tr, openFloor, null);
      tbl.appendChild(tr);
    }
    s.appendChild(tbl);
    div(s, 'small muted', t('Anteil der Hausfläche auf {bandName} GHz: gut ≥ −60 dBm, ausreichend ≥ −70 dBm. Berechnet aus allen Zugangspunkten im Haus. Das Band wählt man unter „Karte“.', { bandName: this.bandName() }));
  }

  renderModel(p, mdl) {
    const s = section(p, t('Modell (alle Stockwerke)'));
    const k = t('Wandfaktor {k}{mdl}', { k: G.fmt(mdl.k, 2), mdl: mdl.k_at_bound ? t(' (an der Grenze)') : '' });
    const c = t('Decke {c} dB{mdl}', { c: G.fmt(mdl.c, 0), mdl: mdl.n_ceilings ? '' : t(' (Startwert)') });
    div(s, 'small', mdl.n
      ? t('Geeicht an {n} Messpunkten, davon {n_ceilings} über Stockwerke hinweg: {k}, {c}, mittlere Abweichung {rmse} dB.', { n: mdl.n, n_ceilings: mdl.n_ceilings, k, c, rmse: G.fmt(mdl.rmse, 1) })
      : t('Noch keine Messpunkte, die Karte rechnet mit Startwerten ({k}, {c}).', { k, c }));
    if (mdl.up_db !== undefined) {
      const sign = (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${G.fmt(Math.abs(v), 1)}`;
      div(s, 'small muted', t('Sicht der FRITZ!Box (Signal am Zugangspunkt): {up_db} dB gegenüber der Sicht der Geräte ({n_up} Messpunkte). 5 GHz: {band5_db} dB gegenüber 2,4 GHz ({n5} Messpunkte){mdl}.', { up_db: sign(mdl.up_db), n_up: mdl.n_up, band5_db: sign(mdl.band5_db), n5: mdl.n5, mdl: mdl.n_found ? `. Fundorte aus der Suche: ${mdl.n_found}` : '' }));
      const b5 = mdl.band5;
      if (b5?.n) {
        div(s, 'small muted', t('5 GHz mit eigenem Modell aus {n} Messwerten: Wandfaktor {k}, Decke {c} dB, mittlere Abweichung {rmse} dB.', { n: b5.n, k: G.fmt(b5.k, 2), c: G.fmt(b5.c, 0), rmse: G.fmt(b5.rmse, 1) }));
      }
    }
    if (mdl.uplinks?.length) this.renderUplinks(s, mdl.uplinks);
    const aps = document.createElement('table');
    aps.className = 'mini tight';
    aps.innerHTML = `<tr><th>${t('Zugangspunkt')}</th><th class="num">${t('Signal in 1 m')}</th><th class="num">${t('Mess­punkte')}</th></tr>`;
    for (const a of mdl.aps) {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td><div></div><div class="muted"></div></td><td class="num">${G.fmt(a.p0, 0)} dBm</td><td class="num">${a.n}</td>`;
      tr.querySelector('div').textContent = a.label;
      tr.querySelector('div.muted').textContent = a.floor;
      aps.appendChild(tr);
    }
    s.appendChild(aps);
    if (mdl.samples.length) {
      const det = document.createElement('details');
      det.className = 'more';
      const sum = document.createElement('summary');
      sum.textContent = t('Messpunkte auf diesem Stockwerk ({samples})', { samples: mdl.samples.length });
      det.appendChild(sum);
      // je Zugangspunkt eine kleine Tabelle, damit sie in die Seitenleiste passt
      const byAp = new Map();
      for (const smp of mdl.samples) {
        if (!byAp.has(smp.ap)) byAp.set(smp.ap, []);
        byAp.get(smp.ap).push(smp);
      }
      for (const rows of byAp.values()) {
        div(det, 'small', `${rows[0].ap_label} (${rows[0].ap_floor})`).style.fontWeight = '600';
        const tbl = document.createElement('table');
        tbl.className = 'mini tight';
        tbl.innerHTML = `<tr><th>${t('Gerät')}</th><th class="num">m</th><th class="num">${t('Decken')}</th><th class="num">${t('gem.')}</th><th class="num">${t('Modell')}</th></tr>`;
        for (const smp of rows) {
          const tr = document.createElement('tr');
          if (!smp.used) tr.className = 'muted';
          tr.innerHTML = `<td></td><td class="num">${G.fmt(smp.distance_m, 1)}</td><td class="num">${smp.ceilings || '–'}</td>`
            + `<td class="num">${smp.measured}</td><td class="num">${G.fmt(smp.predicted, 0)}</td>`;
          tr.children[0].textContent = smp.label + (smp.used ? '' : ' *') + (smp.floor !== this.floor.name ? ` (${smp.floor})` : '');
          tbl.appendChild(tr);
        }
        det.appendChild(tbl);
      }
      div(det, 'small muted', t('m: Abstand im Raum; gem.: gemessen, Modell: berechnet (dBm).'));
      if (mdl.samples.some((x) => !x.used)) div(det, 'small muted', t('* näher als 1 m am Zugangspunkt, nicht zum Eichen verwendet.'));
      s.appendChild(det);
    }
    div(s, 'small muted', t('Signal = Wert in 1 m − 20·log10(Abstand) − Wandfaktor × Wandverluste − Dämpfung je Decke. Wandverluste: Startwerte je Material und Dicke. Geschosshöhe {floor_height_m} m angenommen. Die Karten zeigen die Sicht der Geräte auf dem gewählten Band.', { floor_height_m: G.fmt(mdl.floor_height_m, 1) }));
  }

  // Anbindung der Repeater per WLAN (Mesh-Liste): Signal je Band und Einschätzung von FRITZ!OS
  renderUplinks(s, uplinks) {
    const pos = { ok: t('in Ordnung'), too_close: t('zu nah'), too_far: t('zu weit weg') };
    const tbl = document.createElement('table');
    tbl.className = 'mini tight';
    tbl.innerHTML = `<tr><th>${t('Repeater (WLAN)')}</th><th class="num">${t('2,4 GHz')}</th><th class="num">${t('5 GHz')}</th></tr>`;
    for (const u of uplinks) {
      const tr = document.createElement('tr');
      const cell = (b) => {
        const v = u.bands[b];
        if (!v) return '–';
        const p = u.position?.[b];
        return `${v.down ?? '?'} / ${v.up ?? '?'} dBm${p ? `<div class="muted">${pos[p] || p}</div>` : ''}`;
      };
      tr.innerHTML = `<td><div></div><div class="muted"></div></td><td class="num">${cell('2.4')}</td><td class="num">${cell('5')}</td>`;
      tr.querySelector('div').textContent = u.label;
      tr.querySelector('div.muted').textContent = t('an {master_label}', { master_label: u.master_label });
      tbl.appendChild(tr);
    }
    s.appendChild(tbl);
    div(s, 'small muted', t('Funkstrecke laut FRITZ!Box: Signal am Repeater / an der FRITZ!Box, darunter die Einschätzung von FRITZ!OS zum Platz.'));
  }

  renderLegend(parent, legend) {
    const stops = [...legend].sort((a, b) => a.dbm - b.dbm);
    const min = stops[0].dbm;
    const max = stops[stops.length - 1].dbm;
    const grad = stops.map((s) => `rgb(${s.rgb.join(',')}) ${((s.dbm - min) / (max - min)) * 100}%`).join(', ');
    const bar = div(parent, 'legend-bar');
    bar.style.background = `linear-gradient(to right, ${grad})`;
    const ticks = div(parent, 'legend-ticks');
    for (const s of stops) {
      const tt = document.createElement('span');
      tt.textContent = s.dbm;
      tt.style.left = `${((s.dbm - min) / (max - min)) * 100}%`;
      ticks.appendChild(tt);
    }
    div(parent, 'small muted', t('dBm – je näher an 0, desto stärker. Ab etwa −70 dBm wird es knapp, unter −80 dBm brechen Verbindungen ab.'));
  }

  async measure(btn) {
    btn.disabled = true;
    btn.textContent = t('Messe … (ca. 1 Minute)');
    try {
      const res = await api.measure();
      this.ctx.toast(t('Messlauf fertig: {shellys} Shellys, {scanned} mit Scan, {clients} WLAN-Geräte', { shellys: res.shellys, scanned: res.scanned, clients: res.clients }), 'ok');
      await this.load();
    } catch (e) {
      this.ctx.toast(friendlyError(e), 'error');
      btn.disabled = false;
      btn.textContent = t('Neu messen');
    }
  }
}
