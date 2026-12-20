#!/usr/bin/env node
// 1.3.1.22 (BUILD 260) - EVENTI LIVE C+D:
//  C) «Grandine (stima)» — da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo:
//     soglia MESH >= 19,05 mm, dato convective_structures.json, lista+marker,
//     click centra la mappa, 0 eventi -> testo esplicito;
//  D) «Pioggia intensa (radar DPC)» — OSSERVATO dal radar DPC (SRI), intensità istantanea:
//     soglia SRI >= 30 mm/h da rain_intense.json, lista+marker, click centra,
//     0 eventi -> testo esplicito;
//  E) due toggle separati nel pannello LIVE, spenti alla chiusura, refresh 5 min;
//  F) etichette/leggenda/handler + guard lessicale typeof map (no window.map).
// Il blocco //#liveevents13122# viene eseguito in sandbox vm con DOM/L/fetch finti.
'use strict';

import fs from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { appPath, appVersion } from './_app_path.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, '..', '..');
const html = fs.readFileSync(appPath(), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail !== undefined ? ' -- ' + JSON.stringify(detail) : ''));
  }
}

// ---------- A. presenza markup/label/toggle ----------
check('A1: toggle live-toggle-hailest con handler',
  /id="live-toggle-hailest"[^>]*onclick="toggleLiveHailEst\(\)"/.test(html));
check('A2: toggle live-toggle-rainest con handler',
  /id="live-toggle-rainest"[^>]*onclick="toggleLiveRainEst\(\)"/.test(html));
check('A3: box Grandine con titolo da radar DPC (CAPPI), stima MESH non segnalazione al suolo',
  /id="live-hailest-title">Grandine \(stima\) — da radar DPC \(CAPPI\) — stima MESH \(Witt 1998\), non segnalazione al suolo</.test(html));
check('A4: box Pioggia intensa (radar DPC) con titolo OSSERVATO dal radar DPC (SRI), intensità istantanea',
  /id="live-rainest-title">Pioggia intensa \(radar DPC\) — OSSERVATO dal radar DPC \(SRI\) — intensità istantanea</.test(html));
check('A5: nota Grandine cita radar DPC (CAPPI), soglia 19,05 mm, SCELTA INGEGNERISTICA, Witt e non segnalazione al suolo',
  /id="live-hailest-note"[\s\S]{0,1400}da radar DPC \(CAPPI\) — stima MESH \(Witt 1998\), non segnalazione al suolo[\s\S]{0,500}19,05 mm[\s\S]{0,500}SCELTA INGEGNERISTICA[\s\S]{0,900}non una grandine segnalata al suolo/.test(html));
check('A6: nota Pioggia intensa cita OSSERVATO dal radar DPC (SRI), soglia 30 mm/h, SCELTA INGEGNERISTICA, rampa SRI e osservazione istantanea (non previsione/alluvione al suolo)',
  /id="live-rainest-note"[\s\S]{0,1400}OSSERVATO dal radar DPC \(SRI\) — intensità istantanea[\s\S]{0,400}30 mm\/h[\s\S]{0,400}SCELTA INGEGNERISTICA[\s\S]{0,600}rampa SRI[\s\S]{0,500}osservazione istantanea del radar DPC[\s\S]{0,300}non una segnalazione di alluvione al suolo/.test(html));
check('A7: legenda Grandine con 3 classi di colore (19,05–31,75 / 31,75–50,8 / ≥ 50,8)',
  /id="live-hailest-scale"[\s\S]{0,1200}19,05–31,75 mm[\s\S]{0,500}31,75–50,8 mm[\s\S]{0,500}≥ 50,8 mm/.test(html));
check('A8: legenda Pioggia intensa con 2 classi (30–100 / ≥ 100 mm/h)',
  /id="live-rainest-scale"[\s\S]{0,900}30–100 mm\/h[\s\S]{0,400}≥ 100 mm\/h/.test(html));
check('A9: chiusura pannello LIVE spegne entrambi i layer',
  /if \(typeof snowMetarSetActive === 'function'\) snowMetarSetActive\(false\);[\s\S]{0,900}liveShowHailEst = false;[\s\S]{0,300}hailEstSetActive\(false\);[\s\S]{0,300}liveShowRainEst = false;[\s\S]{0,300}rainEstSetActive\(false\);/.test(html));
check('A10: refreshLivePanel aggiorna i due layer',
  /if \(liveShowSnowMetar\) snowMetarRefresh\(\);[\s\S]{0,300}if \(liveShowHailEst\) hailEstRefresh\(\);[\s\S]{0,200}if \(liveShowRainEst\) rainEstRefresh\(\);/.test(html));
check('A11: blocco //#liveevents13122# presente una volta',
  (html.match(/\/\/#liveevents13122# BEGIN/g) || []).length === 1 &&
  (html.match(/\/\/#liveevents13122# END/g) || []).length === 1);
check('A12: versione app e CACHE_NAME coerenti',
  html.includes("const APP_VERSION = '" + appVersion() + "';") &&
  swSrc.includes("var CACHE_NAME = 'mri-" + appVersion() + "';"));
check('A13: changelog 1.3.1.22 con Grandine (stima) e Pioggia intensa (stima)',
  /\{ version: '1\.3\.1\.22'[\s\S]{0,2600}EVENTI LIVE C — GRANDINE \(stima\)[\s\S]{0,2600}EVENTI LIVE D — PIOGGIA INTENSA \(stima\)/.test(html));

// ---------- B. estrazione blocco e sandbox ----------
const i0 = html.indexOf('//#liveevents13122# BEGIN');
const i1 = html.indexOf('//#liveevents13122# END');
if (i0 < 0 || i1 < 0) throw new Error('blocco //#liveevents13122# assente');
const block = html.slice(i0, i1);

function makeBox(id) {
  const attrs = {};
  const listeners = {};
  return {
    id, innerText: '', innerHTML: '', style: {}, attrs, listeners,
    classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attrs, n) ? this.attrs[n] : null; },
    setAttribute(n, v) { this.attrs[n] = String(v); },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
    contains() { return true; },
    fireClick(row) {
      const e = { target: { closest: (sel) => (sel === '.sc-hailest-row' || sel === '.sc-rainest-row' ? row : null) } };
      for (const fn of (this.listeners.click || [])) fn(e);
    }
  };
}
function makeRow(posAttr, pos) {
  const attrs = {}; attrs[posAttr] = pos;
  return { getAttribute(n) { return Object.prototype.hasOwnProperty.call(attrs, n) ? attrs[n] : null; } };
}

function makeSandbox(fetchImpl) {
  const els = {};
  function el(id) {
    if (!els[id]) els[id] = makeBox(id);
    return els[id];
  }
  const layers = { markers: [], groups: [], removed: [] };
  let zoom = 7;
  const mapCalls = { setView: [], panTo: [] };
  const mapMock = {
    getZoom() { return zoom; },
    setView(ll, z) { mapCalls.setView.push({ ll: ll.slice(), z }); zoom = z; },
    panTo(ll) { mapCalls.panTo.push(ll.slice()); },
    hasLayer() { return true; },
    removeLayer(l) { layers.removed.push(l); },
    options: { crs: { unproject: (p) => p } },
  };
  const sandbox = {
    console, Date, Math, Number, String, Array, Object, JSON, Promise,
    isFinite, parseFloat, parseInt,
    document: { getElementById: (id) => el(id) },
    fetch: fetchImpl || (async () => ({ ok: false, status: 404 })),
    map: mapMock,
    L: {
      circleMarker(ll, opts) {
        const m = {
          ll, opts, popup: null, tooltip: null, handlers: {},
          bindPopup(h) { this.popup = h; return this; },
          bindTooltip(h) { this.tooltip = h; return this; },
          on(ev, fn) { this.handlers[ev] = fn; return this; },
        };
        layers.markers.push(m);
        return m;
      },
      layerGroup(arr) {
        return { _arr: arr, addTo() { layers.groups.push(this); return this; }, getLayers() { return this._arr; } };
      },
    },
    __els: els, __layers: layers, __mapCalls: mapCalls,
    __setZoom(z) { zoom = z; },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  // 1.3.2.7 - helper aria-pressed usato dai toggle LIVE.
  const setToggleMatch = html.match(/function mriSetToggleButton\(btn, on\) \{[\s\S]*?\n    \}/);
  if (!setToggleMatch) throw new Error('mriSetToggleButton non trovata');
  vm.runInContext(setToggleMatch[0] + '\n' + block, sandbox);
  return sandbox;
}

// ---------- C. payload di riferimento ----------
const hailPayload = {
  radar_timestamp: '2026-12-18T11:10:00Z', generated_at: '2026-12-18T11:15:00Z',
  structures: [
    { structure_id: 'CS-...-cel243', track_type: 'cell', track_id: 243, status: 'active', on_latest_frame: true,
      position: [7.63559, 42.68815], soi: 72, hail: { mesh_mm: { value: 25.4, null_reason: null } } },
    { structure_id: 'CS-...-sto184', track_type: 'storm_object', track_id: 184, status: 'dead', on_latest_frame: false,
      position: [7.92677, 42.1624], soi: 66, hail: { mesh_mm: { value: 12.7, null_reason: null } } },
    { structure_id: 'CS-...-sto209', track_type: 'storm_object', track_id: 209, status: 'active', on_latest_frame: true,
      position: [7.93383, 40.7558], soi: 68,
      hail: { mesh_mm: { value: null, null_reason: 'thermal_levels_missing' } } },
  ],
};
const hailZero = {
  radar_timestamp: '2026-12-18T11:10:00Z',
  structures: [
    { structure_id: 'a', track_type: 'cell', track_id: 1, position: [8.0, 42.0], hail: { mesh_mm: { value: 0.0, null_reason: null } } },
    { structure_id: 'b', track_type: 'storm_object', track_id: 2, position: [8.1, 42.1], hail: { mesh_mm: { value: 0.0, null_reason: null } } },
    { structure_id: 'c', track_type: 'storm_object', track_id: 3, position: [8.2, 42.2], hail: { mesh_mm: { value: null, null_reason: 'thermal_levels_missing' } } },
  ],
};
const rainPayload = {
  schema: 'meteorisk.rain_intense/1', available: true, null_reason: null,
  generated_at: '2026-12-18T11:15:00Z', radar_timestamp: '2026-12-18T11:10:00Z',
  threshold_mmh: 30.0, label: 'STIMA — da radar SRI, non osservato',
  coverage: { valid_pixels: 945255, pixels_ge_threshold: 42, sri_max_mmh: 42.38 },
  count: 2,
  events: [
    { event_id: 'RI-01', rank: 1, centroid: [10.56003, 43.77557], max_mmh: 42.38, mean_mmh: 38.52, area_km2: 19.0, pixels: 19 },
    { event_id: 'RI-02', rank: 2, centroid: [11.47846, 45.94191], max_mmh: 39.22, mean_mmh: 36.84, area_km2: 7.0, pixels: 7 },
  ],
};
const rainZero = Object.assign({}, rainPayload, {
  count: 0, events: [],
  coverage: { valid_pixels: 945255, pixels_ge_threshold: 0, sri_max_mmh: 12.5 },
});
const rainUnavailable = {
  schema: 'meteorisk.rain_intense/1', available: false,
  null_reason: 'sri_stale_for_frame:skew_s=300', events: [], count: 0,
  threshold_mmh: 30.0, coverage: { valid_pixels: 0, pixels_ge_threshold: 0, sri_max_mmh: null },
};

const tests = [];
function t(name, fn) { tests.push([name, fn]); }

t('C1: hailEstEventsFromPayload filtra MESH >= 19,05 e conta total/withMesh/missing', (sb) => {
  const r = sb.hailEstEventsFromPayload(hailPayload);
  return r.total === 3 && r.withMesh === 2 && r.missing === 1 && r.maxMesh === 25.4 &&
    r.events.length === 1 && r.events[0].mesh_mm === 25.4 &&
    r.events[0].name === 'Cella #243' && r.events[0].event_id === 'HL-01' &&
    r.events[0].position[0] === 7.63559 && r.events[0].position[1] === 42.68815 &&
    r.missingReasons.thermal_levels_missing === 1 &&
    r.thresholdMm === 19.05;
});
t('C2: hailEstStatusText 0 eventi -> testo esplicito con soglia, conteggi e STIMA', (sb) => {
  const s = sb.hailEstStatusText(hailZero);
  return s.includes('Nessuna struttura con MESH ≥ soglia (19,05 mm) in questo slot') &&
    s.includes('3 strutture') && s.includes('2 con MESH calcolabile') &&
    s.includes('max 0,00 mm') && s.includes('1 senza MESH (thermal_levels_missing: 1)') &&
    s.includes('slot 11:10Z') && s.includes('da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo');
});
t('C3: hailEstStatusText con eventi -> N strutture e etichetta STIMA', (sb) => {
  const s = sb.hailEstStatusText(hailPayload);
  return s.includes('1 struttura con MESH ≥ 19,05 mm in questo slot') &&
    s.includes('2 con MESH calcolabile su 3') && s.includes('da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo');
});
t('C4: hailEstStatusText payload assente -> non disponibile dichiarato', (sb) => {
  return sb.hailEstStatusText(null).includes('non disponibile');
});
t('C5: hailEstRefresh con 1 evento crea marker, popup, tooltip, riga e lastRender', async (sb) => {
  sb.hailEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => hailPayload });
  await sb.hailEstRefresh();
  const lr = sb.hailEstLastRender;
  const mk = sb.__layers.markers[0];
  return lr && lr.ok === true && lr.eventCount === 1 && lr.layerCount === 1 &&
    lr.structureCount === 3 && lr.withMesh === 2 && lr.missing === 1 &&
    sb.__layers.markers.length === 1 &&
    mk.opts.fillColor === '#7dd3fc' && mk.opts.radius === 9 &&
    mk.popup.includes('da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo') &&
    mk.popup.includes('diametro massimo ATTESO stimato dal radar (MESH), non segnalazione al suolo') &&
    mk.popup.includes('25,40 mm') && mk.popup.includes('Cella #243') &&
    mk.tooltip.includes('da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo') &&
    mk.tooltip.includes('MESH 25,40 mm') &&
    sb.__els['live-hailest-list'].innerHTML.includes('sc-hailest-row') &&
    sb.__els['live-hailest-list'].innerHTML.includes('data-he-pos="7.63559,42.68815"') &&
    sb.__els['live-hailest-list'].innerHTML.includes('da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo') &&
    !mk.popup.includes('non osservato') && !mk.tooltip.includes('non osservato');
    sb.__els['live-hailest-status'].innerText.includes('Nessuna struttura') === false &&
    sb.__els['live-hailest-meta'].innerText.includes('Witt et al. 1998') &&
    sb.__els['live-hailest-meta'].innerText.includes('SCELTA INGEGNERISTICA');
});
t('C6: hailEstRefresh con 0 eventi -> nessun marker MA testo esplicito', async (sb) => {
  sb.hailEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => hailZero });
  await sb.hailEstRefresh();
  return sb.hailEstLastRender.ok === true && sb.hailEstLastRender.eventCount === 0 &&
    sb.hailEstLastRender.layerCount === 0 && sb.__layers.markers.length === 0 &&
    sb.__els['live-hailest-status'].innerText.includes('Nessuna struttura con MESH ≥ soglia (19,05 mm) in questo slot') &&
    sb.__els['live-hailest-list'].innerHTML === '';
});
t('C7: hailEstRefresh fetch fallito -> non disponibile, nessun marker', async (sb) => {
  sb.hailEstActive = true;
  sb.fetch = async () => ({ ok: false, status: 500 });
  await sb.hailEstRefresh();
  return sb.hailEstLastRender.ok === false && sb.__layers.markers.length === 0 &&
    sb.__els['live-hailest-status'].innerText.includes('HTTP 500');
});
t('D1: rainEstEventsFromPayload legge eventi e soglia dal payload', (sb) => {
  const r = sb.rainEstEventsFromPayload(rainPayload);
  return r.available === true && r.count === 2 && r.threshold === 30 &&
    r.events[0].event_id === 'RI-01' && r.events[0].centroid[0] === 10.56003 &&
    r.events[0].max_mmh === 42.38 && r.events[0].area_km2 === 19 &&
    r.coverage.sri_max_mmh === 42.38;
});
t('D2: rainEstStatusText 0 eventi -> testo esplicito con max SRI e soglia', (sb) => {
  const s = sb.rainEstStatusText(rainZero);
  return s.includes('Nessuna area con SRI ≥ soglia (30,0 mm/h) in questo slot') &&
    s.includes('max SRI 12,50 mm/h su 945255 pixel validi') && s.includes('slot 11:10Z') &&
    s.includes('SCELTA INGEGNERISTICA') && s.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea') &&
    !s.includes('STIMA') && !s.includes('non osservato');
});
t('D3: rainEstStatusText con eventi -> conteggio e etichetta', (sb) => {
  const s = sb.rainEstStatusText(rainPayload);
  return s.includes('2 aree con SRI ≥ 30,0 mm/h in questo slot') &&
    s.includes('max 42,38 mm/h') && s.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea');
});
t('D4: rainEstStatusText unavailable -> motivo dichiarato', (sb) => {
  const s = sb.rainEstStatusText(rainUnavailable);
  return s.includes('non disponibile') && s.includes('sri_stale_for_frame:skew_s=300') &&
    s.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea');
});
t('D5: rainEstRefresh con 2 eventi crea 2 marker, righe e lastRender', async (sb) => {
  sb.rainEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => rainPayload });
  await sb.rainEstRefresh();
  const lr = sb.rainEstLastRender;
  return lr && lr.ok === true && lr.available === true && lr.eventCount === 2 &&
    lr.layerCount === 2 && sb.__layers.markers.length === 2 &&
    sb.__layers.markers[0].opts.fillColor === '#f97316' &&
    sb.__layers.markers[0].popup.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea') &&
    sb.__layers.markers[0].popup.includes('42,38 mm/h') &&
    sb.__layers.markers[0].popup.includes('19,00 km²') &&
    sb.__layers.markers[0].popup.includes('SRI istantaneo osservato dal radar DPC') &&
    !sb.__layers.markers[0].popup.includes('STIMA') &&
    sb.__layers.markers[0].tooltip.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea') &&
    sb.__layers.markers[0].tooltip.includes('Pioggia intensa (radar DPC)') &&
    sb.__els['live-rainest-list'].innerHTML.includes('sc-rainest-row') &&
    sb.__els['live-rainest-list'].innerHTML.includes('data-re-pos="10.56003,43.77557"') &&
    sb.__els['live-rainest-list'].innerHTML.includes('<b>Pioggia intensa (radar DPC)</b>') &&
    sb.__els['live-rainest-list'].innerHTML.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea') &&
    sb.__els['live-rainest-meta'].innerText.includes('SCELTA INGEGNERISTICA') &&
    sb.__els['live-rainest-meta'].innerText.includes('osservata dal radar DPC (SRI)') &&
    sb.__els['live-rainest-status'].innerText.includes('2 aree con SRI');
});
t('D6: rainEstRefresh con 0 eventi -> nessun marker MA testo esplicito', async (sb) => {
  sb.rainEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => rainZero });
  await sb.rainEstRefresh();
  return sb.rainEstLastRender.ok === true && sb.rainEstLastRender.eventCount === 0 &&
    sb.rainEstLastRender.layerCount === 0 && sb.__layers.markers.length === 0 &&
    sb.__els['live-rainest-status'].innerText.includes('Nessuna area con SRI ≥ soglia (30,0 mm/h) in questo slot');
});
t('D7: rainEstRefresh unavailable -> nessun marker e motivo', async (sb) => {
  sb.rainEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => rainUnavailable });
  await sb.rainEstRefresh();
  return sb.rainEstLastRender.ok === true && sb.rainEstLastRender.available === false &&
    sb.rainEstLastRender.eventCount === 0 && sb.__layers.markers.length === 0 &&
    sb.__els['live-rainest-status'].innerText.includes('sri_stale_for_frame');
});
t('D8: rainEstRefresh fetch fallito -> HTTP 503 dichiarato, nessun marker', async (sb) => {
  sb.rainEstActive = true;
  sb.fetch = async () => ({ ok: false, status: 503 });
  await sb.rainEstRefresh();
  return sb.rainEstLastRender.ok === false && sb.__layers.markers.length === 0 &&
    sb.__els['live-rainest-status'].innerText.includes('HTTP 503');
});
t('E1: liveEvCenterOn usa setView sotto z9 e panTo da z9 (guard typeof map)', (sb) => {
  sb.__setZoom(7);
  const ok1 = sb.liveEvCenterOn([10.56, 43.77]);
  const c1 = sb.__mapCalls.setView[0];
  sb.__setZoom(9);
  const ok2 = sb.liveEvCenterOn([11.47, 45.94]);
  const c2 = sb.__mapCalls.panTo[0];
  return ok1 === true && c1.z === 9 && c1.ll[0] === 43.77 && c1.ll[1] === 10.56 &&
    ok2 === true && c2[0] === 45.94 && c2[1] === 11.47 &&
    sb.liveEvCenterOn(null) === false && sb.liveEvCenterOn([NaN, 2]) === false;
});
t('E2: click su riga Grandine centra la mappa (handler idempotente)', async (sb) => {
  sb.hailEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => hailPayload });
  await sb.hailEstRefresh();
  const box = sb.__els['live-hailest-list'];
  sb.__setZoom(7);
  box.fireClick(makeRow('data-he-pos', '7.63559,42.68815'));
  const c = sb.__mapCalls.setView[sb.__mapCalls.setView.length - 1];
  return box.getAttribute('data-click-bound') === '1' && (box.listeners.click || []).length === 1 &&
    c && c.z === 9 && c.ll[0] === 42.68815 && c.ll[1] === 7.63559;
});
t('E3: click su riga Pioggia intensa centra la mappa su coordinate valide', async (sb) => {
  sb.rainEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => rainPayload });
  await sb.rainEstRefresh();
  const box = sb.__els['live-rainest-list'];
  sb.__setZoom(9);
  box.fireClick(makeRow('data-re-pos', '10.56003,43.77557'));
  const c = sb.__mapCalls.panTo[sb.__mapCalls.panTo.length - 1];
  return box.getAttribute('data-click-bound') === '1' && (box.listeners.click || []).length === 1 &&
    c && c[0] === 43.77557 && c[1] === 10.56003;
});
t('E4: marker Grandine e Pioggia con click centrano (mk.on click)', async (sb) => {
  sb.hailEstActive = true;
  sb.rainEstActive = true;
  sb.fetch = async (url) => ({ ok: true, json: async () => (String(url).includes('rain') ? rainPayload : hailPayload) });
  await sb.hailEstRefresh();
  await sb.rainEstRefresh();
  const hm = sb.__layers.markers[0];
  const rm = sb.__layers.markers[1];
  sb.__setZoom(7);
  hm.handlers.click();
  const c1 = sb.__mapCalls.setView[sb.__mapCalls.setView.length - 1];
  sb.__setZoom(9);
  rm.handlers.click();
  const c2 = sb.__mapCalls.panTo[sb.__mapCalls.panTo.length - 1];
  return c1.ll[0] === 42.68815 && c1.ll[1] === 7.63559 &&
    c2[0] === 43.77557 && c2[1] === 10.56003;
});
t('E5: toggle e SetActive accendono/spegnono e puliscono layer e stato', async (sb) => {
  sb.fetch = async (url) => ({ ok: true, json: async () => (String(url).includes('rain') ? rainPayload : hailPayload) });
  sb.toggleLiveHailEst();
  await new Promise((r) => setTimeout(r, 0));
  const on1 = sb.liveShowHailEst === true && sb.hailEstActive === true &&
    sb.__els['live-toggle-hailest'].classList.contains('on') &&
    sb.__els['live-hailest-box'].style.display === '';
  sb.toggleLiveHailEst();
  const off1 = sb.liveShowHailEst === false && sb.hailEstActive === false &&
    !sb.__els['live-toggle-hailest'].classList.contains('on') &&
    sb.__els['live-hailest-box'].style.display === 'none' &&
    sb.hailEstLayer === null && sb.hailEstLastRender === null &&
    sb.__els['live-hailest-status'].innerText === 'Layer spento.';
  sb.toggleLiveRainEst();
  await new Promise((r) => setTimeout(r, 0));
  const on2 = sb.liveShowRainEst === true && sb.rainEstActive === true &&
    sb.__els['live-toggle-rainest'].classList.contains('on') &&
    sb.__els['live-rainest-box'].style.display === '' &&
    sb.rainEstLayer !== null;
  sb.toggleLiveRainEst();
  const off2 = sb.liveShowRainEst === false && sb.rainEstActive === false &&
    sb.__els['live-rainest-box'].style.display === 'none' &&
    sb.rainEstLayer === null && sb.rainEstLastRender === null;
  return on1 && off1 && on2 && off2;
});
t('E6: guard lessicale typeof map (nessun window.map) e colori classi', (sb) => {
  return /typeof map !== 'undefined'/.test(block) && !/window\.map/.test(block) &&
    sb.hailEstColor(19.05) === '#7dd3fc' && sb.hailEstColor(31.75) === '#f59e0b' &&
    sb.hailEstColor(50.8) === '#ef4444' && sb.rainEstColor(30) === '#f97316' &&
    sb.rainEstColor(100) === '#ef4444';
});

let passed = 0;
for (const [name, fn] of tests) {
  const sb = makeSandbox();
  let ok = false, err = null;
  try { ok = !!(await fn(sb)); } catch (e) { err = e; }
  check(name, ok, err ? String(err && err.stack || err) : undefined);
  if (ok) passed += 1;
}
console.log(`\nRESULT: ${passed}/${tests.length} PASS ` + (failures === 0 ? '- TUTTI OK' : `- ${failures} FAIL`));
process.exit(failures === 0 ? 0 : 1);
