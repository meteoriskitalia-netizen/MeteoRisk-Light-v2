#!/usr/bin/env node
// TEST 1.3.2.19 (BUILD 282) - DOMINIO MARE NELLA MAPPA DEI RISCHI.
// Release attiva verificata: 1.3.2.40 (BUILD 303); lo storico 1.3.2.19 resta.
//
// COSA COPRE:
//   A) statico: optgroup "Mare" in #metric-select (3 sezioni-azione, non dev),
//      pannello #mare-panel, link Mare RIMOSSO dal footer Pro, link "Pagina Mare
//      completa" (mare/) nel pannello, CSS responsive/overflow, nessuna WMS nel
//      client, nessun fetch di marine.json, wiring selectMetric/renderLegend/
//      updateMapColors/updateRiskBadges/restyleBorderOverlay;
//   B) modulo reale estratto dall'HTML ed eseguito in vm con DOM/Leaflet/fetch
//      finti e DATI REALI di data/latest/marine_*.json:
//      - lazy load (0 fetch al boot; solo il dataset della voce aperta);
//      - Mareggiate: 42 marker/righe, colori per livello, popup, focus riga;
//      - Bollettino coste: 64 marker/righe, colori Douglas, popup, dettaglio
//        7 giorni (daily 7 righe + h72 25 valori), selezione punto;
//      - Mappa onde: 3 layer, overlay L.imageOverlay con bounds e pane,
//        slider/etichette Roma+UTC, cambio layer (Hs/T01/WL), legenda dedicata,
//        nessuna richiesta WMS, nessun preload massivo, errore immagine;
//      - legenda compatta mare (chip + details "?"), per tutti i modi/layer;
//      - fallback manifest/points/summary (HTTP errore e manifest malformato)
//        e retry con Aggiorna; race di attivazione/disattivazione;
//      - uscita: marker/overlay rimossi, pannello nascosto, stato null.
//   C) dati reali: schema, 42 eventi con lat/lon, 64 punti, 265 passi, 3 layer.
//   D) release: 1.3.2.19 BUILD 282, sw.js CACHE_NAME, file 1.3.2.19 presente,
//      1.3.2.18 rimosso.
// LIMITI DICHIARATI: DOM/Leaflet finti in vm per la logica; il rendering reale
// (mappa, popup, slider, mobile 390x844) e' verificato con Edge headless/CDP
// (tools/verify_ui.py -> evidence/ui_verify_local.json e ui_verify_live.json).
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const src = fs.readFileSync(appPath(), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
const D = {
  summary: JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'latest', 'marine_summary.json'), 'utf8')),
  points: JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'latest', 'marine_points.json'), 'utf8')),
  layers: JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'latest', 'marine_layers.json'), 'utf8')),
};

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 500) : ''}`);
  if (!cond) failures++;
}
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms));

// ---------- A. STATICO ----------
console.log('A. STATICO');
let selHtml = '';
{
  const m = src.match(/<select id="metric-select"[\s\S]*?<\/select>/);
  selHtml = m ? m[0] : '';
  ok('A1: optgroup "Mare" presente in #metric-select con 3 sezioni-azione', !!m &&
    /<optgroup label="Mare">[\s\S]*?<option value="mare_mareggiate">Mareggiate<\/option>[\s\S]*?<option value="mare_coste">Bollettino coste<\/option>[\s\S]*?<option value="mare_onde">Mappa onde<\/option>[\s\S]*?<\/optgroup>/.test(selHtml));
  ok('A2: le 3 voci Mare NON sono di sviluppo (nessun data-metric-dev/hidden/disabled)',
    !/option value="mare_[^"]+"[^>]*(data-metric-dev|hidden|disabled)/.test(selHtml));
  ok('A3: optgroup esistenti conservati (Panoramica, Pericoli, Meteo, Sviluppo) + Mare',
    ['Panoramica', 'Mare', 'Pericoli', 'Meteo', 'Sviluppo'].every((g) => selHtml.includes(`<optgroup label="${g}">`)));
  const footerBlock = (src.match(/footer\.innerHTML = 'MeteoRisk[\s\S]{0,1200}document\.body\.appendChild\(footer\)/) || [''])[0];
  ok('A4: link Mare ripristinato nel footer Pro (1.3.2.41: <a href="mare/">Mare</a> sempre visibile)',
    footerBlock.length > 0 && /<a href="mare\/"[^>]*>Mare<\/a>/.test(footerBlock) && footerBlock.includes('pagina Mare completa'));
  ok('A5: pannello #mare-panel presente dentro .map-card con header, Aggiorna e link "Pagina Mare completa" (mare/)',
    /<div id="mare-panel" class="mare-panel" hidden/.test(src) &&
    /id="mare-refresh-btn"[^>]*onclick="mareReloadActive\(\)"/.test(src) &&
    /<a class="mare-link" href="mare\/" title="Apri la pagina Mare completa/.test(src) &&
    src.indexOf('id="mare-panel"') > src.indexOf('id="forecast-maps-panel"') &&
    src.indexOf('id="mare-panel"') < src.indexOf('id="legend-container"'));
  ok('A6: contenitori pannello (meta, status, controls, body, foot) e status aria-live',
    ['mare-meta', 'mare-status', 'mare-controls', 'mare-body', 'mare-foot'].every((id) => src.includes(`id="${id}"`)) &&
    /id="mare-status" class="mare-status" role="status" aria-live="polite"/.test(src));
  ok('A7: CSS dedicato con pannello responsive, liste/tabelle scroll interno, mobile 600px',
    /\.mare-panel\s*\{[^}]*min-width:\s*0[^}]*max-width:\s*100%/.test(src) &&
    /\.mare-list\s*\{[^}]*max-height:\s*260px;\s*overflow:\s*auto/.test(src) &&
    /\.mare-table-wrap\s*\{[^}]*overflow:\s*auto/.test(src) &&
    /@media \(max-width: 600px\)\s*\{[\s\S]*?\.mare-metrics\s*\{\s*grid-template-columns:\s*repeat\(2/.test(src));
  ok('A8: wiring selectMetric: riconosce isMareMetric, deattiva uscendo, nasconde i controlli temporali, attiva mareMetricActivate',
    /function selectMetric\(metric\)[\s\S]{0,400}isMareMetric\(metric\)/.test(src) &&
    /function selectMetric\(metric\)[\s\S]{0,4500}mareMetricDeactivate\(\)/.test(src) &&
    /function selectMetric\(metric\)[\s\S]{0,4500}metric === 'precip_snow' \|\| _isMare/.test(src) &&
    /function selectMetric\(metric\)[\s\S]{0,5500}mareMetricActivate\(metric\)/.test(src));
  ok('A9: updateMapColors/renderLegend/updateRiskBadges/restyleBorderOverlay hanno il ramo Mare (fill/badge/bordi nascosti e legenda dedicata)',
    /function updateMapColors\(\)[\s\S]{0,2200}mareMetricActive[\s\S]{0,2000}clearRiskBadges/.test(src) &&
    /function renderLegend\(\)[\s\S]{0,2200}mareMetricActive[\s\S]{0,600}renderMareLegend/.test(src) &&
    /function updateRiskBadges\(\)[\s\S]{0,800}mareMetricActive/.test(src) &&
    /function restyleBorderOverlay\(\)[\s\S]{0,350}mareMetricActive/.test(src) &&
    /map-corner-switches/.test(src.slice(src.indexOf('function updateMapColors()'), src.indexOf('function renderLegend()'))) &&
    /mareMetricActive/.test(src.slice(src.indexOf('function updateMapColors()'), src.indexOf('function renderLegend()'))));
  ok('A10: uscita dal prodotto rischi chiude la sezione Mare (productDefs rischi.off)',
    /'rischi':\s*\{[\s\S]{0,1500}mareMetricDeactivate/.test(src));
  const modStart = src.indexOf('    // ================= 1.3.2.19 - DOMINIO MARE NELLA MAPPA DEI RISCHI');
  const modEnd = src.indexOf('    function updateMapColors() {', modStart);
  ok('A11: modulo mare presente e estraibile', modStart > 0 && modEnd > modStart);
  const mod = src.slice(modStart, modEnd);
  ok('A12: nessuna richiesta WMS/tileLayer nel modulo mare e nessun URL marine.json completo',
    !/tileLayer\.wms|L\.tileLayer|maps\.mistralportal\.it\/wms|\/wms\?/i.test(mod) &&
    !/['"]data\/latest\/marine\.json['"]/.test(mod) &&
    /summary:\s*'data\/latest\/marine_summary\.json'/.test(mod) &&
    /points:\s*'data\/latest\/marine_points\.json'/.test(mod) &&
    /layers:\s*'data\/latest\/marine_layers\.json'/.test(mod));
  ok('A13: nessun preload massivo/Image() nel modulo mare; un solo L.imageOverlay',
    !/new Image\(|\.src\s*=|preloadNext|preloadAll|preloadImages/i.test(mod) && (mod.match(/L\.imageOverlay\(/g) || []).length === 1);
  ok('A14: disclaimer "stime da modello ... non bollettino di allerta" e attribuzione CC BY 4.0 presenti',
    mod.includes('non \\u00e8 un bollettino di allerta') && /CC BY 4\.0/.test(mod) && /MeteoHub/.test(mod) && /datum/i.test(mod));
  ok('A15b: popup mare con fondo scuro dedicato (.mare-popup) leggibile anche su mobile', /\.mare-popup \.leaflet-popup-content-wrapper\s*\{[^}]*background:\s*#0f172a/.test(src) && /\.mare-popup \.leaflet-popup-close-button\s*\{[^}]*color:\s*#94a3b8/.test(src));
  ok('A15: testi accessibili (label for, aria-label, title) su select layer/punto e slider',
    /<label for="mare-layer-select">Layer<\/label>/.test(mod) &&
    /<label for="mare-time-slider">Passo<\/label>/.test(mod) &&
    /<label for="mare-point-select">Punto offshore<\/label>/.test(mod) &&
    /aria-label="Scegli il layer mare"/.test(mod) && /aria-label="Scorri i passi del layer mare"/.test(mod));
}
const modStart = src.indexOf('    // ================= 1.3.2.19 - DOMINIO MARE NELLA MAPPA DEI RISCHI');
const modEnd = src.indexOf('    function updateMapColors() {', modStart);
const MODULE = src.slice(modStart, modEnd);

// ---------- B. RUNTIME IN VM CON DATI REALI ----------
console.log('\nB. RUNTIME (modulo reale in vm, DOM/Leaflet/fetch finti)');
function makeEl(id) {
  const s = new Set();
  return {
    id, hidden: id === 'mare-panel', textContent: '', _html: '', className: '', style: {}, _attrs: {},
    get innerHTML() { return this._html; }, set innerHTML(v) { this._html = String(v); },
    classList: {
      add(c) { s.add(c); }, remove(c) { s.delete(c); }, contains(c) { return s.has(c); },
      toggle(c, on) { if (on === undefined) { if (s.has(c)) s.delete(c); else s.add(c); } else if (on) s.add(c); else s.delete(c); },
    },
    setAttribute(k, v) { this._attrs[k] = String(v); }, getAttribute(k) { return this._attrs[k] || null; },
  };
}
function makeEnv(opts = {}) {
  const els = {};
  const domEventRows = [];
  const domPointRows = [];
  const document = {
    getElementById(id) { if (!els[id]) els[id] = makeEl(id); return els[id]; },
    querySelectorAll(sel) {
      if (sel === '#mare-body .mare-ev[data-mare-event]') return domEventRows;
      if (sel === '#mare-point-table tr[data-mare-point]') return domPointRows;
      return [];
    },
  };
  const panes = {};
  const overlays = [], markers = [], groups = [];
  const map = {
    _zoom: 6, _view: null, _groups: [], _overlays: [], layersRemoved: 0, popupsClosed: 0,
    getPane(n) { return panes[n] || null; },
    createPane(n) { panes[n] = { style: {} }; return panes[n]; },
    removeLayer(l) { this.layersRemoved++; let i = this._groups.indexOf(l); if (i >= 0) this._groups.splice(i, 1); i = this._overlays.indexOf(l); if (i >= 0) this._overlays.splice(i, 1); },
    closePopup() { this.popupsClosed++; },
    setView(c, z) { this._view = { c, z }; },
    getZoom() { return this._zoom; },
  };
  const L = {
    layerGroup() {
      const g = { layers: [], addTo(m) { m._groups.push(this); return this; }, addLayer(x) { this.layers.push(x); return this; } };
      groups.push(g); return g;
    },
    circleMarker(latlng, options) {
      const mk = {
        latlng, options: Object.assign({}, options), popupHtml: null, _h: {}, opened: false, styleHistory: [],
        addTo(g) { g.layers.push(this); this._group = g; return this; },
        bindPopup(h, o) { this.popupHtml = h; this.popupOptions = o || {}; return this; },
        on(ev, fn) { this._h[ev] = fn; return this; },
        setStyle(st) { Object.assign(this.options, st); this.styleHistory.push(Object.assign({}, st)); return this; },
        getLatLng() { return { lat: this.latlng[0], lng: this.latlng[1] }; },
        openPopup() { this.opened = true; return this; },
      };
      markers.push(mk); return mk;
    },
    imageOverlay(url, bounds, options) {
      const ov = {
        url, bounds, options: options || {}, _h: {}, loads: 0,
        addTo(m) { m._overlays.push(this); return this; },
        setUrl(u) { this.url = u; return this; },
        setBounds(b) { this.bounds = b; return this; },
        on(ev, fn) { this._h[ev] = fn; return this; },
        getElement() { return { complete: true, naturalWidth: 1024, naturalHeight: 1212 }; },
        fire(ev) { if (this._h[ev]) this._h[ev](); },
      };
      overlays.push(ov); return ov;
    },
  };
  const fetchCalls = [];
  const data = Object.assign({
    'data/latest/marine_summary.json': D.summary,
    'data/latest/marine_points.json': D.points,
    'data/latest/marine_layers.json': D.layers,
  }, opts.fetchData || {});
  let fetchMode = opts.fetchMode || 'ok';
  const fetchMock = (url, init) => {
    fetchCalls.push({ url, init });
    if (opts.fetchImpl) return opts.fetchImpl(url, init, fetchCalls.length);
    if (fetchMode === 'reject') return Promise.reject(new Error('rete simulata'));
    if (fetchMode === 'http500') return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
    const d = data[url];
    if (d === undefined) return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(d) });
  };
  const ctx = {
    console: { log() {}, warn() {}, error() {}, info() {} }, setTimeout, clearTimeout, Intl, Promise,
    document, fetch: fetchMock, L, map, window: { innerWidth: opts.innerWidth || 1440, addEventListener() {} },
    renderLegend() { if (ctx.mareMetricActive && typeof ctx.renderMareLegend === 'function') ctx.renderMareLegend(); },
    selectMetric(m) { ctx.mareMetricActivate(m); },
    __env: { els, domEventRows, domPointRows, panes, overlays, markers, groups, map, fetchCalls, setFetchMode(m) { fetchMode = m; }, get fetchMode() { return fetchMode; } },
  };
  ctx.globalThis = ctx; ctx.mareMetricActive = null;
  vm.createContext(ctx);
  vm.runInContext(MODULE, ctx, { filename: 'mare_module_13219.js' });
  return ctx;
}

// --- B0. lazy load: 0 fetch al boot; solo il dataset della voce aperta ---
{
  const c = makeEnv();
  ok('B0a: dopo il caricamento del modulo (senza attivazione) 0 fetch mare', c.__env.fetchCalls.length === 0);
  const s = await c.mareLoadDataset('mare_mareggiate');
  ok('B0b: Mareggiate carica SOLO marine_summary.json', c.__env.fetchCalls.length === 1 && c.__env.fetchCalls[0].url === 'data/latest/marine_summary.json' && s === D.summary);
  const p = await c.mareLoadDataset('mare_coste');
  ok('B0c: Bollettino coste carica SOLO marine_points.json (una volta, poi cache)', c.__env.fetchCalls.length === 2 && c.__env.fetchCalls[1].url === 'data/latest/marine_points.json' && p === D.points);
  await c.mareLoadDataset('mare_coste');
  ok('B0d: seconda apertura Bollettino coste = 0 nuove richieste (cache in memoria)', c.__env.fetchCalls.length === 2);
  const l = await c.mareLoadDataset('mare_onde');
  ok('B0e: Mappa onde carica SOLO marine_layers.json; mai marine.json completo, mai WMS', c.__env.fetchCalls.length === 3 && c.__env.fetchCalls[2].url === 'data/latest/marine_layers.json' && l === D.layers &&
    !c.__env.fetchCalls.some((x) => x.url.includes('marine.json') || x.url.includes('/wms')));
  ok('B0f: fetch con cache no-cache per i manifest/JSON mare', c.__env.fetchCalls.every((x) => x.init && x.init.cache === 'no-cache'));
}

// --- B1. Mareggiate ---
{
  const c = makeEnv();
  const evs = D.summary.events;
  c.mareMetricActive = 'mare_mareggiate';
  c.mareState.summary = D.summary;
  c.mareRenderMareggiate(D.summary);
  const body = c.__env.els['mare-body'].innerHTML;
  const rows = (body.match(/data-mare-event="/g) || []).length;
  const mks = c.mareState.eventMarkers.filter(Boolean);
  ok('B1a: Mareggiate disegna 1 marker e 1 riga per ogni evento reale', mks.length === evs.length && rows === evs.length && evs.length > 0, `markers=${mks.length} rows=${rows} events=${evs.length}`);
  ok('B1b: marker colorati per livello (mareggiata #facc15, forte #fb923c, estremo #ef4444)',
    mks.every((mk, i) => mk.options.fillColor === (evs[i].level === 'forte' ? '#fb923c' : evs[i].level === 'estremo' ? '#ef4444' : '#facc15')) &&
    mks.every((mk) => mk.options.pane === 'mareMarkerPane' && mk.popupHtml && mk.popupHtml.includes('data-mare-popup="event"') && mk.popupOptions && mk.popupOptions.className === 'mare-popup'));
  ok('B1c: popup evento con orari Europe/Rome, durata, picco Hs, classe Douglas, direzione/periodo, SL, link punto',
    mks.every((mk, i) => {
      const e = evs[i];
      const zone = e.zone_name || (D.summary.zones.find((z) => z.id === e.zone) || {}).name || e.zone;
      return mk.popupHtml.includes(e.point) && mk.popupHtml.includes(zone) && mk.popupHtml.includes('Europe/Rome') &&
        mk.popupHtml.includes(String(e.hours) + ' h') && mk.popupHtml.includes(e.peak_hs.toFixed(2).replace('.', ',') + ' m') &&
        mk.popupHtml.includes('Direzione / periodo') && mk.popupHtml.includes('Livello mare al picco') &&
        mk.popupHtml.includes('mareOpenPointFromEvent(' + e.point_id + ')');
    }));
  ok('B1d: meta e corpo mostrano conteggi coerenti con i dati reali (nessun numero inventato)',
    c.mareSummaryCountsText(D.summary, Date.now()).includes(String(evs.length) + ' episodi') &&
    body.includes(c.mareEsc(c.mareSummaryCountsText(D.summary, Date.now()))) &&
    c.__env.els['mare-meta'].textContent.includes('fonte marine_summary.json') &&
    c.__env.els['mare-meta'].textContent.includes('Europe/Rome'));
  c.mareFocusEvent(0);
  ok('B1e: click riga/marker (mareFocusEvent) centra la mappa, apre il popup e marca la riga',
    c.__env.map._view && c.__env.map._view.z >= 7 && mks[0].opened === true && c.mareState.selectedEvent === 0);
  ok('B1f: riga HTML ha data-mare-event, onclick mareFocusEvent, livello e colori leggibili',
    /data-mare-event="0"[^>]*onclick="mareFocusEvent\(0\)"/.test(body) && /data-level="(mareggiata|forte|estremo)"/.test(body));
  c.mareMetricDeactivate();
  ok('B1g: deattivazione rimuove marker/popup, nasconde il pannello e azzera lo stato attivo',
    c.mareMetricActive === null && c.__env.els['mare-panel'].hidden === true && c.mareState.eventMarkers.length === 0 &&
    c.mareState.markerLayer === null && c.__env.map._groups.length === 0);
}

// --- B2. Bollettino coste ---
{
  const c = makeEnv();
  const pts = D.points.points;
  c.mareMetricActive = 'mare_coste';
  c.mareState.points = D.points;
  c.mareRenderCoste(D.points);
  const body = c.__env.els['mare-body'].innerHTML;
  const rows = (body.match(/data-mare-point="/g) || []).length;
  const mks = Object.keys(c.mareState.pointMarkers).map((k) => c.mareState.pointMarkers[k]);
  ok('B2a: Bollettino coste disegna 64 marker e 64 righe (punti reali)', pts.length === 64 && mks.length === 64 && rows === 64, `markers=${mks.length} rows=${rows}`);
  ok('B2b: marker colorati per classe Douglas della Hs (stessi colori della legenda)',
    pts.every((p) => {
      const mk = c.mareState.pointMarkers[p.id]; const idx = c.mareDouglasIndex(p.now.hs);
      return mk && mk.options.fillColor === (idx === null ? '#64748b' : c.MARE_DOUGLAS[idx].color) && mk.options.pane === 'mareMarkerPane';
    }));
  ok('B2c: popup punto con nome, zona, Hs, classe Douglas, periodo, direzione, swell, SST',
    pts.every((p) => {
      const mk = c.mareState.pointMarkers[p.id];
      return mk && mk.popupOptions && mk.popupOptions.className === 'mare-popup' && mk.popupHtml.includes('data-mare-popup="point"') && mk.popupHtml.includes(c.mareEsc(p.name)) &&
        mk.popupHtml.includes(c.mareZoneName(D.points, p.zone)) && mk.popupHtml.includes('Hs ora:') &&
        mk.popupHtml.includes('Classe Douglas:') && mk.popupHtml.includes('Periodo:') &&
        mk.popupHtml.includes('Direzione:') && mk.popupHtml.includes('Swell:') && mk.popupHtml.includes('SST:');
    }), pts.filter((p) => { const mk = c.mareState.pointMarkers[p.id]; return !mk || !mk.popupHtml || !(mk.popupHtml.includes(c.mareEsc(p.name)) && mk.popupHtml.includes(c.mareZoneName(D.points, p.zone)) && mk.popupHtml.includes('Classe Douglas:') && mk.popupHtml.includes('SST:')); }).slice(0,2).map((p) => p.id + ':' + String(c.mareState.pointMarkers[p.id] && c.mareState.pointMarkers[p.id].popupHtml).slice(0,200)).join(' || '));
  ok('B2d: controlli con select punto per zona (placeholder + 64 opzioni) e tabella con intestazioni richieste',
    c.__env.els['mare-controls'].innerHTML.includes('id="mare-point-select"') &&
    (c.__env.els['mare-controls'].innerHTML.match(/<option value="\d+"/g) || []).length === 64 &&
    (c.__env.els['mare-controls'].innerHTML.match(/<optgroup label="/g) || []).length === D.points.zones.length &&
    body.includes('id="mare-point-table"') && body.includes('Localit&agrave;') && body.includes('Douglas') && body.includes('Swell'));
  // seleziona il punto reale La Spezia offshore (id 4) e verifica il dettaglio
  const p4 = pts.find((p) => p.id === 4) || pts[0];
  c.mareSelectPoint(p4.id, true);
  const det = c.__env.els['mare-point-detail'].innerHTML;
  const dailyRows = (det.match(/<tr data-day="/g) || []).length;
  const h72Rows = (det.match(/<table class="mare-table" id="mare-h72-table"[\s\S]*?<tbody>([\s\S]*?)<\/tbody>/) || ['', ''])[1].split('<tr>').length - 1;
  ok('B2e: click punto/riga seleziona il marker, centra la mappa e apre il popup',
    c.mareState.selectedPointId === p4.id && c.mareState.pointMarkers[p4.id].opened === true &&
    c.__env.map._view && c.__env.map._view.z >= 7 && c.mareState.pointMarkers[p4.id].options.radius === 9 &&
    c.mareState.pointMarkers[p4.id].options.color === '#f8fafc');
  ok('B2f: dettaglio con 8 metriche, picco 7 giorni, tabella daily (7 righe reali) e h72 (25 valori)',
    det.includes(p4.name) && (det.match(/class="mare-metric"/g) || []).length === 8 &&
    det.includes('Picco 7 giorni:') && dailyRows === 7 && p4.daily.length === 7 &&
    h72Rows === 25 && p4.h72.hs.length === 25 && det.includes('Prossime 72 h'));
  ok('B2g: valori del dettaglio coerenti col dato reale (Hs ora, swell, SST, prima e ultima riga daily)',
    det.includes(c.mareHs(p4.now.hs)) && det.includes(c.mareHs(p4.now.swh)) &&
    det.includes(c.mareNum(p4.now.sst, 1) + ' \u00b0C') && det.includes(c.mareFmtDayLabel(p4.daily[0][0])) &&
    det.includes(c.mareHs(p4.daily[6][1])));
  const p10 = pts[10];
  c.mareSelectPoint(p10.id, false);
  ok('B2h: secondo punto aggiorna il dettaglio e sposta la selezione (un solo marker selezionato)',
    c.__env.els['mare-point-detail'].innerHTML.includes(p10.name) &&
    c.mareState.selectedPointId === p10.id && c.mareState.pointMarkers[p10.id].options.radius === 9 &&
    c.mareState.pointMarkers[p4.id].options.radius === 6 && c.mareState.pointMarkers[p4.id].options.color === '#0b1220');
  c.mareMetricDeactivate();
  ok('B2i: deattivazione Bollettino coste pulisce marker/pannello',
    c.mareMetricActive === null && Object.keys(c.mareState.pointMarkers).length === 0 && c.__env.els['mare-panel'].hidden === true);
}

// --- B3. Mappa onde ---
{
  const c = makeEnv();
  const man = D.layers;
  c.mareMetricActive = 'mare_onde';
  c.mareState.layers = man;
  c.mareRenderOnde(man);
  const ov = c.mareState.overlay;
  const lHs = man.layers.find((l) => l.id === 'ww3_hs');
  ok('B3a: Mappa onde costruisce 3 opzioni layer e UN solo overlay (nessuna WMS, nessun marker)',
    (c.__env.els['mare-controls'].innerHTML.match(/<option value="(ww3_hs|ww3_t01|shyfem_ecmwf_wl)"/g) || []).length === 3 &&
    c.__env.overlays.length === 1 && ov && c.__env.map._overlays.length === 1 && c.__env.markers.length === 0 &&
    !c.__env.fetchCalls.some((x) => x.url.includes('/wms')));
  ok('B3b: overlay L.imageOverlay su pane mareLayerPane z 430, bounds dal manifest, opacity 0.72, attribuzione CC BY 4.0',
    ov && ov.options.pane === 'mareLayerPane' && ov.options.opacity === 0.72 && ov.options.interactive === false &&
    JSON.stringify(ov.bounds) === JSON.stringify(man.leaflet_bounds) &&
    c.__env.panes.mareLayerPane.style.zIndex === 430 && /CC BY 4\.0/.test(ov.options.attribution));
  const idxNow = c.marePickDefaultStep(lHs.steps, Date.now());
  const minIdxNow = c.mareFirstUsefulStep(lHs.steps, Date.now());
  const expIdx = Math.max(idxNow, minIdxNow);
  ok('B3c (1.3.2.41): slider.min = primo passo utile (>= now-5min), valore iniziale = passo piu\' vicino a adesso (mai < min), etichetta Roma + UTC',
    c.__env.els['mare-time-slider'].min === String(minIdxNow) && minIdxNow >= 0 && minIdxNow < lHs.steps.length &&
    c.__env.els['mare-time-slider'].max === String(lHs.steps.length - 1) &&
    c.mareState.stepIdx === expIdx && c.__env.els['mare-time-slider'].value === String(expIdx) &&
    c.__env.els['mare-time-label'].textContent.includes('Europe/Rome') && c.__env.els['mare-time-label'].textContent.includes('UTC') &&
    ov.url.startsWith(lHs.steps[expIdx].f + '?v=' + man.input_hash.slice(0, 8)));
  ok('B3c2 (1.3.2.41): prev disabilitato quando il passo iniziale coincide con minIdx (stepIdx <= minIdx)',
    c.__env.els['mare-prev-btn'].disabled === (c.mareState.stepIdx <= minIdxNow));
  ok('B3d: legenda dedicata Mappa onde Hs (9 chip Douglas + details "?"), layer e info',
    c.__env.els['legend-container'].classList.contains('legend-compact-mode') &&
    c.__env.els['legend-container'].innerHTML.includes('data-legend-kind="mare"') &&
    c.__env.els['legend-container'].innerHTML.includes('data-legend-layer="ww3_hs"') &&
    (c.__env.els['legend-container'].innerHTML.match(/class="legend-chip"/g) || []).length === 9 &&
    c.__env.els['legend-container'].innerHTML.includes('<details class="legend-help">') &&
    c.__env.els['mare-layer-info'].textContent.includes(String(lHs.steps.length) + ' passi orari') &&
    c.__env.els['mare-layer-info'].textContent.includes('~2-4 giorni'));
  const before = ov.url;
  c.mareStepBy(1);
  ok('B3e: pulsante passo successivo aggiorna slider, etichetta e URL overlay al passo esatto',
    c.mareState.stepIdx === Math.min(lHs.steps.length - 1, expIdx + 1) && ov.url.startsWith(lHs.steps[c.mareState.stepIdx].f) &&
    ov.url !== before && c.__env.els['mare-time-slider'].value === String(c.mareState.stepIdx));
  const beforeInput = ov.url;
  c.mareOnStepInput('0');
  ok('B3f (1.3.2.41): slider input sotto il minimo -> clamp a minIdx; etichetta/slider coerenti e debounce (nessuna raffica)',
    c.mareState.stepIdx === minIdxNow && c.__env.els['mare-time-slider'].value === String(minIdxNow) &&
    c.__env.els['mare-time-label'].textContent === c.mareStepLabel(lHs.steps[minIdxNow].t) &&
    c.mareState.stepTimer !== null && ov.url === beforeInput,
    'idx=' + c.mareState.stepIdx + ' min=' + minIdxNow + ' timer=' + !!c.mareState.stepTimer + ' label=' + c.__env.els['mare-time-label'].textContent);
  await tick(180);
  ok('B3g (1.3.2.41): dopo il debounce l\'overlay punta a minIdx (=passo utile piu\' vecchio) e prev e\' disabilitato',
    ov.url.startsWith(lHs.steps[minIdxNow].f + '?v=') && c.__env.els['mare-prev-btn'].disabled === true);
  // cambio layer T01
  c.mareLayerChanged('ww3_t01');
  const lT01 = man.layers.find((l) => l.id === 'ww3_t01');
  ok('B3h: cambio layer T01: slider 96 passi, overlay su ww3_t01, legenda 6 classi periodo',
    c.mareState.layerId === 'ww3_t01' && c.__env.els['mare-time-slider'].max === String(lT01.steps.length - 1) &&
    ov.url.startsWith(lT01.steps[c.mareState.stepIdx].f) &&
    (c.__env.els['legend-container'].innerHTML.match(/class="legend-chip"/g) || []).length === 6 &&
    c.__env.els['legend-container'].innerHTML.includes('data-legend-layer="ww3_t01"') &&
    c.__env.els['legend-container'].innerHTML.includes('&lt; 3 s'));
  // cambio layer WL
  c.mareLayerChanged('shyfem_ecmwf_wl');
  const lWl = man.layers.find((l) => l.id === 'shyfem_ecmwf_wl');
  ok('B3i: cambio layer SHYFEM: slider 73 passi, legenda 7 classi livello mare, nota datum non dichiarato',
    c.mareState.layerId === 'shyfem_ecmwf_wl' && c.__env.els['mare-time-slider'].max === String(lWl.steps.length - 1) &&
    ov.url.startsWith(lWl.steps[c.mareState.stepIdx].f) &&
    (c.__env.els['legend-container'].innerHTML.match(/class="legend-chip"/g) || []).length === 7 &&
    c.__env.els['legend-container'].innerHTML.includes('data-legend-layer="shyfem_ecmwf_wl"') &&
    c.__env.els['mare-layer-note'].textContent.includes('Datum non dichiarato'));
  // errore immagine -> fallback dichiarato; load -> ok
  ov.fire('error');
  ok('B3j: errore immagine overlay -> messaggio fallback esplicito (nessuna eccezione)',
    c.__env.els['mare-status'].className.includes('err') && c.__env.els['mare-status'].textContent.includes('Immagine del layer non disponibile') &&
    c.__env.els['mare-status'].textContent.includes('Europe/Rome'));
  ov.fire('load');
  ok('B3k: caricamento immagine -> stato ok con nome layer', c.__env.els['mare-status'].className.includes('ok') && c.__env.els['mare-status'].textContent.includes('Layer caricato'));
  ok('B3l: nessun preload massivo: una sola immagine/overlay e nessuna richiesta immagine dal modulo (solo URL overlay)',
    c.__env.overlays.length === 1 && c.__env.fetchCalls.length === 0 && !/new Image\(/.test(MODULE));
  c.mareMetricDeactivate();
  ok('B3m: deattivazione Mappa onde rimuove overlay/pannello e azzera stato',
    c.mareMetricActive === null && c.mareState.overlay === null && c.__env.map._overlays.length === 0 && c.__env.els['mare-panel'].hidden === true);
}

// --- B3S. 1.3.2.41 - slider Mare: min = primo passo utile (casi sintetici) ---
{
  const c = makeEnv();
  const now = Date.now();   // istante reale: le funzioni usano Date.now() internamente
  const iso = (deltaMin) => new Date(now + deltaMin * 60000).toISOString().slice(0, 19) + 'Z';
  const mk = (deltaMin, i) => ({ t: iso(deltaMin), f: 'data/mare/layers/ww3_hs/s' + i + '.webp' });
  const steps = [mk(-180, 0), mk(-90, 1), mk(-30, 2), mk(-10, 3), mk(-4, 4), mk(60, 5), mk(120, 6)];
  ok('B3S1 (1.3.2.41): mareFirstUsefulStep = primo indice con t >= now-5min (4); tutti vecchi -> ultimo; vuoto -> -1',
    c.mareFirstUsefulStep(steps, now) === 4 &&
    c.mareFirstUsefulStep([mk(-60, 0), mk(-10, 1), mk(-4, 2), mk(30, 3)], now) === 2 &&
    c.mareFirstUsefulStep([mk(-60, 0), mk(-10, 1)], now) === 1 &&
    c.mareFirstUsefulStep([], now) === -1 && c.mareFirstUsefulStep(null, now) === -1);

  const man1 = {
    schema: 'meteorisk.marine_layers/1', generated_at: iso(-4), input_hash: 'abc12345',
    attribution: 'CC BY 4.0', leaflet_bounds: [[35.0, 6.0], [47.0, 19.5]],
    layers: [{ id: 'ww3_hs', label: 'Hs', model: 'WW3', unit: 'm', steps }],
  };
  c.mareMetricActive = 'mare_onde';
  c.mareState.layers = man1;
  c.mareState.stepByLayer = { ww3_hs: 0 };   // passo salvato vecchio (< min)
  c.mareApplyLayer(man1, 'ww3_hs', false);
  const sl = c.__env.els['mare-time-slider'];
  ok('B3S2 (1.3.2.41): passo salvato < minIdx clampato a minIdx; slider.min = minIdx, max = ultimo, value = minIdx',
    c.mareState.stepIdx === 4 && sl.min === '4' && sl.max === '6' && sl.value === '4',
    JSON.stringify({ idx: c.mareState.stepIdx, min: sl.min, max: sl.max, value: sl.value }));
  ok('B3S3 (1.3.2.41): prev disabilitato a stepIdx == minIdx, next abilitato',
    c.__env.els['mare-prev-btn'].disabled === true && c.__env.els['mare-next-btn'].disabled === false);
  c.mareStepBy(-1);
  ok('B3S4 (1.3.2.41): mareStepBy(-1) al minimo non scende sotto minIdx (resta 4)',
    c.mareState.stepIdx === 4 && sl.value === '4' && c.__env.els['mare-prev-btn'].disabled === true);
  c.mareStepBy(1);
  ok('B3S5 (1.3.2.41): mareStepBy(+1) va a minIdx+1 (5) e riabilita prev',
    c.mareState.stepIdx === 5 && sl.value === '5' && c.__env.els['mare-prev-btn'].disabled === false);
  c.mareOnStepInput('0');
  ok('B3S6 (1.3.2.41): mareOnStepInput(0) clampato a minIdx (stepIdx 4, slider 4, etichetta = passo 4)',
    c.mareState.stepIdx === 4 && sl.value === '4' &&
    c.__env.els['mare-time-label'].textContent === c.mareStepLabel(steps[4].t));
  if (c.mareState.stepTimer) { clearTimeout(c.mareState.stepTimer); c.mareState.stepTimer = null; }
  const info = c.mareLayerInfoText(man1.layers[0], man1, now);
  ok('B3S7 (1.3.2.41): mareLayerInfoText parte da steps[minIdx] (now-5min), non da steps[0]',
    info.includes(c.mareFmtFull(c.mareParseMs(steps[4].t))) &&
    !info.includes(c.mareFmtFull(c.mareParseMs(steps[0].t))) &&
    info.includes(String(steps.length) + ' passi orari'));
  const oldSteps = [mk(-300, 0), mk(-240, 1), mk(-180, 2)];
  const manOld = Object.assign({}, man1, { layers: [Object.assign({}, man1.layers[0], { steps: oldSteps })] });
  c.mareState.layers = manOld;
  c.mareApplyLayer(manOld, 'ww3_hs', true);
  ok('B3S8 (1.3.2.41): manifest vecchio in cache (tutti i passi < now-5min) -> min = ultimo passo, prev/next disabilitati, nessun crash',
    c.mareState.stepIdx === 2 && sl.min === '2' && sl.max === '2' && sl.value === '2' &&
    c.__env.els['mare-prev-btn'].disabled === true && c.__env.els['mare-next-btn'].disabled === true,
    JSON.stringify({ idx: c.mareState.stepIdx, min: sl.min, max: sl.max, prev: c.__env.els['mare-prev-btn'].disabled, next: c.__env.els['mare-next-btn'].disabled }));
}

// --- B4. Legenda compatta dedicata (spec pura) ---
{
  const c = makeEnv();
  const sM = c.mareLegendSpec('mare_mareggiate', 'ww3_hs');
  const sC = c.mareLegendSpec('mare_coste', 'ww3_hs');
  const sHs = c.mareLegendSpec('mare_onde', 'ww3_hs');
  const sT = c.mareLegendSpec('mare_onde', 'ww3_t01');
  const sW = c.mareLegendSpec('mare_onde', 'shyfem_ecmwf_wl');
  ok('B4a: Mareggiate = 3 livelli episodio + 9 classi Douglas; Bollettino coste = 9 classi Douglas',
    sM.items.length === 12 && sM.items[0][0] === '#facc15' && sM.items[1][0] === '#fb923c' && sM.items[2][0] === '#ef4444' &&
    sC.items.length === 9 && sC.items[0][0] === '#e0f2fe' && sC.items[8][0] === '#a855f7' && sC.items[8][1].includes('tempestoso'));
  ok('B4b: Mappa onde: Hs 9 chip Douglas, T01 6 classi, WL 7 classi (colori e etichette come /mare/)',
    sHs.items.length === 9 && sT.items.length === 6 && sT.items[0][1] === '< 3 s' && sT.items[5][1] === '> 11 s' &&
    sW.items.length === 7 && sW.items[0][1] === '< -0,4 m' && sW.items[6][0] === '#005a32');
  ok('B4c: ogni legenda porta disclaimer, note e limiti (MeteoHub CC BY 4.0, datum SHYFEM, orizzonte ~2-4 giorni)',
    [sM, sC, sHs, sT, sW].every((s) => s.help.join(' ').includes('bollettino di allerta')) &&
    sHs.help.join(' ').includes('CC BY 4.0') && sHs.help.join(' ').includes('non sostituisce quella ufficiale') &&
    sW.help.join(' ').includes('Datum non dichiarato') && sHs.help.join(' ').includes('2-4 giorni'));
  c.mareMetricActive = 'mare_onde'; c.mareState.layerId = 'ww3_t01';
  c.renderMareLegend();
  const lg = c.__env.els['legend-container'];
  ok('B4d: renderMareLegend produce legenda compatta 1.3.2.16 (chip + details "?" + aria + sr-only), coerente col layer attivo',
    lg.classList.contains('legend-compact-mode') && lg.getAttribute('role') === 'region' &&
    /^Legenda: Mare - Mappa onde/.test(lg.getAttribute('aria-label')) &&
    lg.getAttribute('aria-describedby') === 'legend-desc' &&
    /data-legend-kind="mare"/.test(lg.innerHTML) && /data-legend-layer="ww3_t01"/.test(lg.innerHTML) &&
    /<span id="legend-desc" class="legend-sr">/.test(lg.innerHTML) &&
    /<details class="legend-help"><summary aria-label="Dettagli e soglie della legenda" title="Dettagli e soglie">\?<\/summary>/.test(lg.innerHTML) &&
    (lg.innerHTML.match(/class="legend-chip"/g) || []).length === 6,
    JSON.stringify({cls:lg.classList.contains('legend-compact-mode'), role:lg.getAttribute('role'), aria:lg.getAttribute('aria-label'), desc:lg.getAttribute('aria-describedby'), html:lg.innerHTML.slice(0,350)}));
}

// --- B5. Attivazione asincrona, fallback e retry ---
{
  const c = makeEnv();
  c.mareMetricActivate('mare_mareggiate');
  ok('B5a: attivazione mostra subito pannello, titolo, meta caricamento e legenda dedicata (prima del fetch)',
    c.mareMetricActive === 'mare_mareggiate' && c.__env.els['mare-panel'].hidden === false &&
    c.__env.els['mare-title'].textContent === 'Mare \u2014 Mareggiate' && c.__env.els['mare-meta'].textContent.includes('Caricamento') &&
    c.__env.els['legend-container'].innerHTML.includes('data-legend-kind="mare"'));
  await tick(10);
  ok('B5b: fetch riuscito -> 42 righe e 42 marker, status vuoto',
    (c.__env.els['mare-body'].innerHTML.match(/data-mare-event="/g) || []).length === D.summary.events.length &&
    c.mareState.eventMarkers.filter(Boolean).length === D.summary.events.length && c.__env.els['mare-status'].textContent === '');
  c.mareMetricDeactivate();
}
{
  // fallback manifest onde: HTTP 500 -> messaggio esplicito; poi Aggiorna con fetch ok -> overlay
  const c = makeEnv();
  c.__env.setFetchMode('http500');
  c.mareMetricActivate('mare_onde');
  await tick(10);
  ok('B5c: manifest onde HTTP 500 -> fallback dichiarato "manifest marine_layers.json non caricato", nessun overlay',
    c.mareMetricActive === 'mare_onde' && c.__env.els['mare-status'].className.includes('err') &&
    c.__env.els['mare-status'].textContent.includes('Mappa onde non disponibile') &&
    c.__env.els['mare-status'].textContent.includes('HTTP 500') && c.__env.els['mare-status'].textContent.includes('non caricato') &&
    c.__env.els['mare-body'].innerHTML.includes('Sezione Mare non disponibile') &&
    c.__env.els['mare-body'].innerHTML.includes('href="mare/"') &&
    c.mareState.overlay === null && c.__env.overlays.length === 0);
  c.__env.setFetchMode('ok');
  c.mareReloadActive();
  await tick(20);
  ok('B5d: Aggiorna dopo errore riprova il fetch e ripristina layer, slider e overlay',
    c.mareState.overlay !== null && c.__env.overlays.length === 1 && c.__env.els['mare-status'].textContent === '' &&
    c.__env.els['mare-controls'].innerHTML.includes('id="mare-layer-select"') &&
    c.mareState.layers && c.mareState.layers.schema === 'meteorisk.marine_layers/1');
  c.mareMetricDeactivate();
}
{
  // manifest malformato (senza layers) e summary/points in errore
  const c = makeEnv({ fetchData: { 'data/latest/marine_layers.json': { schema: 'meteorisk.marine_layers/1', layers: [] } } });
  c.mareMetricActivate('mare_onde');
  await tick(10);
  ok('B5e: manifest malformato (layers vuoto) -> fallback con errore "senza layer", nessuna eccezione',
    c.__env.els['mare-status'].className.includes('err') && c.__env.els['mare-status'].textContent.includes('senza layer') &&
    c.mareState.overlay === null);
  c.mareMetricDeactivate();
}
{
  const c = makeEnv();
  c.__env.setFetchMode('reject');
  c.mareMetricActivate('mare_coste');
  await tick(10);
  ok('B5f: Bollettino coste con errore rete -> fallback "Dati mare non disponibili" + link pagina Mare, nessun marker',
    c.__env.els['mare-status'].className.includes('err') && c.__env.els['mare-status'].textContent.includes('Dati mare non disponibili') &&
    c.__env.els['mare-body'].innerHTML.includes('Sezione Mare non disponibile') && c.__env.markers.length === 0 &&
    c.__env.els['mare-foot'].innerHTML.includes('bollettino di allerta'));
  c.__env.setFetchMode('ok');
  c.mareMetricActivate('mare_coste');
  await tick(20);
  ok('B5g: riattivando dopo errore il fetch viene ritentato (promise fallita non cacheata) e i 64 marker compaiono',
    c.__env.markers.length === 64 && Object.keys(c.mareState.pointMarkers).length === 64 && c.mareState.points === D.points);
  c.mareMetricDeactivate();
}
{
  // race: attivo mareggiate con fetch lento, poi esco subito; la risposta tardiva non deve disegnare nulla
  let release;
  const c = makeEnv({ fetchImpl: (url) => new Promise((res) => { release = () => res({ ok: true, status: 200, json: () => Promise.resolve(D.summary) }); }) });
  c.mareMetricActivate('mare_mareggiate');
  c.mareMetricDeactivate();
  release();
  await tick(20);
  ok('B5h: risposta tardiva dopo la deattivazione ignorata (nessun marker, pannello nascosto, stato null)',
    c.mareMetricActive === null && c.__env.els['mare-panel'].hidden === true && c.__env.markers.length === 0 &&
    c.mareState.eventMarkers.length === 0);
}
{
  // Da Mareggiate al Bollettino coste del punto via popup (mareOpenPointFromEvent) e view Italia all'ingresso
  const c = makeEnv();
  c.mareMetricActivate('mare_mareggiate');
  await tick(10);
  const view1 = c.__env.map._view;
  c.mareOpenPointFromEvent(4);
  ok('B5i: ingresso in Mare da vista rischi -> mappa riportata sull\'Italia (zoom 6 desktop)',
    view1 && view1.z === 6 && Math.abs(view1.c[0] - 42.3) < 0.01);
  await tick(20);
  ok('B5j: link popup evento -> Bollettino coste con punto selezionato (dettaglio 7 giorni del punto giusto)',
    c.mareMetricActive === 'mare_coste' && c.mareState.points === D.points && c.mareState.selectedPointId === 4 &&
    c.__env.els['mare-point-detail'].innerHTML.includes('La Spezia offshore') &&
    c.__env.els['mare-point-detail'].hidden === false);
  c.mareMetricDeactivate();
}

// --- B6. Dati reali (schema e numeri) ---
console.log('\nC. DATI REALI');
{
  const ev = D.summary.events || [];
  const pts = D.points.points || [];
  const ls = D.layers.layers || [];
  const steps = ls.reduce((a, l) => a + (l.steps || []).length, 0);
  ok('C1: marine_summary.json: schema, eventi tutti con lat/lon e zona risolvibile da zones[]', D.summary.schema === 'meteorisk.marine_summary/1' &&
    ev.length > 0 && ev.every((e) => typeof e.lat === 'number' && typeof e.lon === 'number' &&
      (e.zone_name || (D.summary.zones.find((z) => z.id === e.zone) || {}).name) && e.level && typeof e.peak_hs === 'number'));
  ok('C2: marine_points.json: schema, 64 punti, 12 zone, now + daily 7 + h72 25 valori', D.points.schema === 'meteorisk.marine_points/1' &&
    pts.length === 64 && D.points.point_count === 64 && (D.points.zones || []).length === 12 &&
    pts.every((p) => p.now && p.now.hs !== undefined && (p.daily || []).length === 7 && p.h72 && p.h72.hs.length === 25));
  // 1.3.2.41 - il workflow marine filtra i passi (t >= now - keep_past_minutes, default 60):
  // niente piu' 96+96+73=265 fissi; si verificano i 3 layer con gli stessi passi
  // e il primo passo non piu' vecchio di generated_at - 60 min.
  const genMs = Date.parse(D.layers.generated_at);
  const firstOk = ls.length === 3 && ls.every((l) => {
    const t0 = Date.parse(l.steps[0].t);
    return isFinite(t0) && isFinite(genMs) && t0 >= genMs - 60 * 60000;
  });
  const sameCounts = ls.length === 3 && ls.every((l) => (l.steps || []).length > 0) &&
    ls.every((l) => l.steps.length === ls[0].steps.length);
  ok('C3 (1.3.2.41): marine_layers.json: schema, 3 layer (ww3_hs, ww3_t01, shyfem_ecmwf_wl), stessi passi filtrati dal workflow (primo >= generated_at - 60 min), bounds e CC BY 4.0',
    D.layers.schema === 'meteorisk.marine_layers/1' &&
    ls.length === 3 && ls.map((l) => l.id).join(',') === 'ww3_hs,ww3_t01,shyfem_ecmwf_wl' &&
    sameCounts && firstOk && steps === ls[0].steps.length * 3 &&
    Array.isArray(D.layers.leaflet_bounds) && /CC BY 4\.0/.test(D.layers.attribution) &&
    ls.every((l) => l.steps.every((s) => /^data\/mare\/layers\//.test(s.f) && s.f.endsWith('.webp'))));
  console.log(`  [INFO] numeri reali: ${ev.length} eventi, ${pts.length} punti, ${ls.length} layer / ${steps} passi`);
}

// --- D. Release ---
console.log('\nD. RELEASE ATTIVA 1.3.2.41 (BUILD 304; storico 1.3.2.40 verificato)');
{
  const APP_VER = appVersion(), APP_FILE = appHtmlName();
  ok('D1: versione attiva 1.3.2.41 BUILD 304 (APP_VERSION, APP_FILE, VERSION head, changelog); storico 1.3.2.40 conservato', APP_VER === '1.3.2.41' && APP_FILE === 'mri-light-1.3.2.41.html' &&
    src.includes("const APP_VERSION = '1.3.2.41';") && src.includes("const APP_RELEASE_DATE = '2026-12-31';") &&
    /^VERSION=1\.3\.2\.41\nBUILD=304\nDATE=2026-12-31\nAPP_FILE=mri-light-1\.3\.2\.41\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.41\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=304\nRELEASE_TYPE=release\nDATE=2026-12-31\nNOTE=Release 1\.3\.2\.41 BUILD=304/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.41', date: '2026-12-31', changes: \[/.test(src) &&
    /\{ version: '1\.3\.2\.40', date: '2026-12-30', changes: \[/.test(src) && /DOMINIO MARE NELLA MAPPA DEI RISCHI/.test(src));
  ok('D2: sw.js CACHE_NAME mri-1.3.2.41, html 1.3.2.41 presente, 1.3.2.40 rimosso, storico 1.3.2.40 conservato', swSrc.includes("var CACHE_NAME = 'mri-1.3.2.41';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')) && fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.41.html')) &&
    /VERSION=1\.3\.2\.40\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=303/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.40', date: '2026-12-30', changes: \[/.test(src));
  ok('D3: mare/index.html e simple/index.html non modificati dalla release (nessun link mare/ introdotto in simple)', !/href="mare\/"/.test(fs.readFileSync(path.join(ROOT, 'simple', 'index.html'), 'utf8')));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
