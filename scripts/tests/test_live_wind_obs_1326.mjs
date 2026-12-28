#!/usr/bin/env node
// TEST 1.3.2.6 (BUILD 269) - RAFFICHE FORTI (CENTRALINE, OSSERVATO) + testi radar.
// A) markup/etichette/versione/changelog + assenza di codice previsionale dal layer vento;
// B) blocco //#livewindobs1326# in sandbox vm (dati centraline sintetici):
//    soglie condivise >25/40/60/80, m/s -> km/h, filtro 90 min (STATIONS_MAX_OBS_AGE_MIN),
//    conteggi valide/osservate/senza raffica/oltre 25, marker+lista top20, timestamp/eta',
//    zero esplicito, nessun dato, non disponibile, click centra, toggle/chiusura, nessun fetch;
// C) diciture radar: Pioggia intensa OSSERVATO dal radar DPC (SRI), Grandine da radar DPC (CAPPI)
//    stima MESH non segnalazione al suolo (niente stima/non osservato dove non compete).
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
const versionTxt = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail !== undefined ? ' -- ' + JSON.stringify(detail) : ''));
  }
}
const EM = '\u2014';

// ---------- A. markup / etichette / versione ----------
check('A1: toggle #live-toggle-windprev «Raffiche forti (centraline)» con handler, OSSERVATO, senza best_match/STIMA',
  /id="live-toggle-windprev"[^>]*class="sc-toggle"[^>]*onclick="toggleLiveWindPrev\(\)"/.test(html) &&
  />Raffiche forti \(centraline\)<\/button>/.test(html) &&
  /id="live-toggle-windprev"[^>]*title="OSSERVATO \u2014 raffiche dalle centraline \(osservazione al suolo\)/.test(html) &&
  !/id="live-toggle-windprev"[^>]*title="[^"]*(best_match|STIMA)/.test(html));
check('A2: box Raffiche forti con titolo OSSERVATO statico esatto',
  html.includes('id="live-windprev-title">Raffiche forti (centraline) ' + EM + ' OSSERVATO ' + EM + ' raffiche dalle centraline (osservazione al suolo)</div>'));
check('A3: scala 4 classi >25-40 / >40-60 / >60-80 / >80 (Lieve/Moderato/Forte/Estremo), stessi colori',
  /id="live-windprev-scale"[\s\S]{0,1800}&gt;25\u201340 km\/h \(Lieve\)[\s\S]{0,600}&gt;40\u201360 km\/h \(Moderato\)[\s\S]{0,600}&gt;60\u201380 km\/h \(Forte\)[\s\S]{0,600}&gt;80 km\/h \(Estremo\)/.test(html) &&
  /id="live-windprev-scale"[\s\S]{0,1400}#a3e635[\s\S]{0,500}#eab308[\s\S]{0,500}#f97316[\s\S]{0,500}#ef4444/.test(html));
check('A4: nota Raffiche forti dichiara OSSERVATO, centraline, wind_gust_10m, 90 min, soglie condivise, copertura parziale e nessuna previsione',
  /id="live-windprev-note"[\s\S]{0,1800}OSSERVATO \u2014 raffiche dalle centraline \(osservazione al suolo\)[\s\S]{0,900}wind_gust_10m[\s\S]{0,700}data\/stations\/latest\.json[\s\S]{0,700}90 minuti[\s\S]{0,700}STATIONS_MAX_OBS_AGE_MIN[\s\S]{0,700}WIND_GUST_LEVEL_THRESHOLDS[\s\S]{0,600}Nessuna previsione[\s\S]{0,400}best_match[\s\S]{0,700}parziale[\s\S]{0,200}0 stazioni oltre soglia/.test(html));
check('A5: credit Raffiche forti: centraline MeteoHub / Agenzia ItaliaMeteo (CC BY 4.0) e data/stations/index.json (fallback latest.json)',
  /id="live-windprev-credit"[\s\S]{0,300}MeteoHub \/ Agenzia ItaliaMeteo \(CC BY 4\.0\)[\s\S]{0,200}data\/stations\/index\.json \(fallback latest\.json\)[\s\S]{0,200}osservazione al suolo/.test(html));
check('A6: blocco //#livewindobs1326# presente una volta; blocco e funzioni previsionali rimossi',
  (html.match(/\/\/#livewindobs1326# BEGIN/g) || []).length === 1 &&
  (html.match(/\/\/#livewindobs1326# END/g) || []).length === 1 &&
  !html.includes('livewindprev1325') &&
  !html.includes('windPrevEventsFromPoints') &&
  !html.includes('windPrevPointsData') &&
  !html.includes('windPrevRefreshForSelection') &&
  !html.includes('WINDPREV_MODEL ='));
check('A7: wiring: refreshLivePanel aggiorna le centraline/raffiche via stationsLiveRefreshTick; chiusura LIVE spegne il layer; niente refresh su giorno/ora',
  /if \(typeof stationsLiveRefreshTick === 'function'\) stationsLiveRefreshTick\(\);/.test(html) &&
  /if \(typeof liveShowWindPrev !== 'undefined'\) liveShowWindPrev = false;[\s\S]{0,300}windPrevSetActive\(false\);/.test(html) &&
  !/windPrevRefreshForSelection/.test(html) &&
  !/windPrev/.test(html.slice(html.indexOf('function selectDay('), html.indexOf('function selectDay(') + 3500)) &&
  !/windPrev/.test(html.slice(html.indexOf('function selectHour('), html.indexOf('function selectHour(') + 700)) &&
  !/windPrev/.test(html.slice(html.indexOf('function applyHourSelection('), html.indexOf('function applyHourSelection(') + 700)));

const i0 = html.indexOf('//#livewindobs1326# BEGIN');
const i1 = html.indexOf('//#livewindobs1326# END');
if (i0 < 0 || i1 < 0) throw new Error('blocco //#livewindobs1326# assente');
const windBlock = html.slice(i0, i1);
check('A8: blocco vento usa stationsLoad(false)/stationsData, zero riferimenti a previsione e zero fetch diretto',
  /await stationsLoad\(false\)/.test(windBlock) &&
  /typeof stationsData === 'undefined'/.test(windBlock) &&
  /windPrevEventsFromStations/.test(windBlock) &&
  !/best_match|windgusts_10m|rawPointStores|provinceSamplePoints|fetch\s*\(/.test(windBlock));

check('A9: Pioggia intensa (radar DPC) — OSSERVATO dal radar DPC (SRI), senza stima/non osservato',
  html.includes('id="live-rainest-title">Pioggia intensa (radar DPC) ' + EM + ' OSSERVATO dal radar DPC (SRI) ' + EM + ' intensità istantanea</div>') &&
  html.includes("var RAINEST_LABEL = 'OSSERVATO dal radar DPC (SRI) \u2014 intensità istantanea';") &&
  /id="live-toggle-rainest"[^>]*title="OSSERVATO dal radar DPC \(SRI\) \u2014 intensità istantanea:/.test(html) &&
  />Pioggia intensa \(radar DPC\)<\/button>/.test(html) &&
  /id="live-rainest-note"[\s\S]{0,700}OSSERVATO dal radar DPC \(SRI\) \u2014 intensità istantanea[\s\S]{0,300}SCELTA INGEGNERISTICA[\s\S]{0,300}osservazione istantanea del radar DPC[\s\S]{0,200}non una previsione/.test(html));
check('A10: Grandine — da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo',
  html.includes('id="live-hailest-title">Grandine (stima) ' + EM + ' da radar DPC (CAPPI) ' + EM + ' stima MESH (Witt 1998), non segnalazione al suolo</div>') &&
  html.includes("var HAILEST_LABEL = 'da radar DPC (CAPPI) \u2014 stima MESH (Witt 1998), non segnalazione al suolo';") &&
  /id="live-hailest-note"[\s\S]{0,900}da radar DPC \(CAPPI\) \u2014 stima MESH \(Witt 1998\), non segnalazione al suolo[\s\S]{0,600}19,05 mm[\s\S]{0,300}SCELTA INGEGNERISTICA[\s\S]{0,500}non una grandine segnalata al suolo/.test(html));
check('A11: versione APP_VERSION coerente con VERSION/APP_FILE/BUILD e sw.js CACHE_NAME',
  html.includes("const APP_VERSION = '" + appVersion() + "';") &&
  new RegExp('^VERSION=' + appVersion().replace(/\./g, '\\.') + '$', 'm').test(versionTxt) &&
  new RegExp('^APP_FILE=mri-light-' + appVersion().replace(/\./g, '\\.') + '\\.html$', 'm').test(versionTxt) &&
  /^BUILD=\d+$/m.test(versionTxt) &&
  swSrc.includes("var CACHE_NAME = 'mri-" + appVersion() + "';"));
check('A12: changelog 1.3.2.6 presente (raffiche centraline osservate, pioggia radar, grandine)',
  /\{ version: '1\.3\.2\.6', date: '2026-12-20', changes: \[[\s\S]{0,4500}RAFFICHE FORTI \(CENTRALINE, OSSERVATO\)[\s\S]{0,4500}PIOGGIA INTENSA[\s\S]{0,900}GRANDINE[\s\S]{0,600}non segnalazione al suolo/.test(html));

// ---------- B. sandbox vm del blocco Raffiche forti ----------
const thDecl = html.match(/var WIND_GUST_LEVEL_THRESHOLDS = \[[^\]]*\];/)[0];
const rlwMatch = html.match(/function riskLevelWindValue\(gusts, elev\) \{[\s\S]*?\n    \}/);
if (!rlwMatch) throw new Error('riskLevelWindValue non trovata');
// 1.3.2.16 - helper della tabella unica usati da riskLevelWindValue (soglie uniformi 40/60/80/100)
const thFns = ['riskThresholds', 'riskElevBandName', 'riskWindBandOf', 'riskWindThresholdsFor'].map((name) => {
  const m = html.match(new RegExp('function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}'));
  if (!m) throw new Error(name + ' non trovata');
  return m[0];
}).join('\n');
const windTableDecl = 'var RISK_LEVEL_THRESHOLDS = { windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] } };';
// 1.3.2.7 - helper aria-pressed usato dai toggle LIVE.
const setToggleMatch = html.match(/function mriSetToggleButton\(btn, on\) \{[\s\S]*?\n    \}/);
if (!setToggleMatch) throw new Error('mriSetToggleButton non trovata');

function makeBox(id) {
  const attrs = {};
  const listeners = {};
  return {
    id, innerText: '', innerHTML: '', textContent: '', style: {}, attrs, listeners,
    classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attrs, n) ? this.attrs[n] : null; },
    setAttribute(n, v) { this.attrs[n] = String(v); },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
    contains() { return true; },
    fireClick(row) {
      const e = { target: { closest: (sel) => (sel === '.sc-windprev-row' ? row : null) } };
      for (const fn of (this.listeners.click || [])) fn(e);
    }
  };
}
function makeRow(posAttr, pos) {
  const attrs = {}; attrs[posAttr] = pos;
  return { getAttribute(n) { return Object.prototype.hasOwnProperty.call(attrs, n) ? attrs[n] : null; } };
}
function makeWindSandbox(opts) {
  opts = opts || {};
  const els = {};
  function el(id) { if (!els[id]) els[id] = makeBox(id); return els[id]; }
  const layers = { markers: [], groups: [], removed: [] };
  let zoom = 7;
  const mapCalls = { setView: [], panTo: [] };
  const mapMock = {
    getZoom() { return zoom; },
    setView(ll, z) { mapCalls.setView.push({ ll: ll.slice(), z }); zoom = z; },
    panTo(ll) { mapCalls.panTo.push(ll.slice()); },
    hasLayer() { return true; },
    removeLayer(l) { layers.removed.push(l); },
  };
  const calls = { stationsLoad: [], fetch: 0 };
  const sandbox = {
    console, Date, Math, Number, String, Array, Object, JSON, Promise,
    isFinite, parseFloat, parseInt,
    document: { getElementById: (id) => el(id) },
    map: mapMock,
    L: {
      circleMarker(ll, o) {
        const m = {
          ll, opts: o, popup: null, tooltip: null, handlers: {},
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
    STATIONS_MAX_OBS_AGE_MIN: 90,
    stationsData: opts.data === undefined ? null : opts.data,
    stationsError: opts.error === undefined ? null : opts.error,
    stationsLoading: opts.loading === undefined ? null : opts.loading,
    stationsLoad: async function(force) {
      calls.stationsLoad.push(force);
      if (opts.loadThrow) throw new Error(opts.loadThrow);
      if (opts.loadError) { sandbox.stationsError = opts.loadError; sandbox.stationsData = null; return null; }
      if (opts.loadReturns !== undefined) sandbox.stationsData = opts.loadReturns;
      return sandbox.stationsData;
    },
    fetch: function() { calls.fetch += 1; return Promise.reject(new Error('fetch non consentito nel layer vento')); },
    __els: els, __layers: layers, __mapCalls: mapCalls, __calls: calls,
    __setZoom(z) { zoom = z; },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(windTableDecl + '\n' + thFns + '\n' + thDecl + '\n' + rlwMatch[0] + '\n' + setToggleMatch[0] + '\n' + windBlock, sandbox);
  return sandbox;
}
const NOW = Date.now();
const MIN = 60000;
function baseStations(now) {
  return [
    { id: 's1', name: 'Pennabilli', network: 'dpcn-marche', lat: 43.81972, lon: 12.27417, time: now - 10 * MIN, gust: 36.6 },
    { id: 's2', name: 'Rest', network: 'arpafvg', lat: 46.35195, lon: 12.80256, time: now - 20 * MIN, gust: 15.0 },
    { id: 's3', name: 'Forca Canapine', network: 'dpcn-umbria', lat: 42.75, lon: 13.19444, time: now - 30 * MIN, gust: 10.0 },
    { id: 's4', name: 'Soglia 25', network: 'test', lat: 44.0, lon: 10.0, time: now - 35 * MIN, gust: 7.0 },
    { id: 's5', name: 'Sotto soglia', network: 'test', lat: 44.5, lon: 10.5, time: now - 40 * MIN, gust: 6.94 },
    { id: 's6', name: 'Senza raffica', network: 'test', lat: 45.0, lon: 11.0, time: now - 5 * MIN, gust: null },
    { id: 's7', name: 'Vecchia', network: 'test', lat: 45.5, lon: 11.5, time: now - 91 * MIN, gust: 20.0 },
    { id: 's8', name: 'Quasi 90', network: 'test', lat: 45.8, lon: 12.0, time: now - 89 * MIN, gust: 12.5 },
  ];
}
function baseData(now) {
  return { stations: baseStations(now), meta: { generatedAt: now - 8 * MIN } };
}

const tests = [];
function t(name, fn) { tests.push([name, fn]); }

t('B1: 1.3.2.16 - layer LIVE >25/40/60/80 (windPrevLevel) separato da riskLevelWindValue UNIFORME >40/60/80/100 per ogni quota (117->4, 97.2->3, 70->2, 45->1)', (sb) => {
  const live = [[25, 0], [25.01, 1], [40, 1], [40.01, 2], [60, 2], [60.01, 3], [80, 3], [80.01, 4]];
  const unit = [[40, 0], [40.01, 1], [60, 1], [60.01, 2], [80, 2], [80.01, 3], [100, 3], [100.01, 4]];
  return live.every(([v, lvl]) => sb.windPrevLevel(v) === lvl) &&
    unit.every(([v, lvl]) => [null, 100, 500, 1500].every((el) => sb.riskLevelWindValue(v, el) === lvl)) &&
    sb.riskLevelWindValue(117, 2295) === 4 && sb.riskLevelWindValue(97.2, 2295) === 3 &&
    sb.riskLevelWindValue(70, 500) === 2 && sb.riskLevelWindValue(45, 100) === 1 &&
    sb.windPrevLevel(null) === 0 && sb.windPrevThresholds().join(',') === '25,40,60,80' &&
    sb.windPrevMaxAgeMin() === 90;
});

t('B2: windPrevEventsFromStations: m/s -> km/h, filtro 90 min, conteggi valide/osservate/senza raffica/oltre 25, classi, ordine e rank', (sb) => {
  const r = sb.windPrevEventsFromStations(baseStations(NOW), NOW, 90);
  return r.available === true && r.total === 8 && r.fresh === 7 && r.stale === 1 && r.withGust === 6 && r.missing === 1 &&
    r.coveragePct === 85.7 && Math.abs(r.maxGust - 131.76) < 1e-9 && r.latestObs === NOW - 10 * MIN &&
    r.counts.above25 === 5 && r.counts.above40 === 3 && r.counts.above60 === 1 && r.counts.above80 === 1 &&
    r.counts.l1 === 2 && r.counts.l2 === 2 && r.counts.l3 === 0 && r.counts.l4 === 1 &&
    r.events.length === 5 &&
    r.events[0].id === 's1' && r.events[0].name === 'Pennabilli' && r.events[0].network === 'dpcn-marche' &&
    r.events[0].gust_ms === 36.6 && Math.abs(r.events[0].gust - 131.76) < 1e-9 &&
    r.events[0].level === 4 && r.events[0].levelWord === 'Estremo' && r.events[0].rank === 1 &&
    r.events[0].event_id === 'WG-01' && r.events[0].ageMin === 10 &&
    r.events[1].id === 's2' && Math.abs(r.events[1].gust - 54) < 1e-9 && r.events[1].level === 2 &&
    r.events[2].id === 's8' && Math.abs(r.events[2].gust - 45) < 1e-9 && r.events[2].level === 2 &&
    r.events[3].id === 's3' && Math.abs(r.events[3].gust - 36) < 1e-9 && r.events[3].level === 1 &&
    r.events[4].id === 's4' && Math.abs(r.events[4].gust - 25.2) < 1e-9 && r.events[4].level === 1 &&
    !r.events.some(e => e.id === 's5' || e.id === 's6' || e.id === 's7');
});

t('B2b: confini esatti: 90 min incluso, 90.01 escluso, 25 km/h esatto non evento, 25.01 km/h evento; pareggio ordina per eta\' poi id', (sb) => {
  const st = [
    { id: 'a', name: 'A', lat: 44, lon: 10, time: NOW - 90 * MIN, gust: 25 / 3.6 },
    { id: 'b', name: 'B', lat: 44.1, lon: 10.1, time: NOW - 90.01 * MIN, gust: 30 },
    { id: 'c', name: 'C', lat: 44.2, lon: 10.2, time: NOW - 20 * MIN, gust: 25.01 / 3.6 },
    { id: 'd', name: 'D', lat: 44.3, lon: 10.3, time: NOW - 20 * MIN, gust: 25.01 / 3.6 },
    { id: 'e', name: 'E', lat: 44.4, lon: 10.4, time: NOW - 25 * MIN, gust: 25.02 / 3.6 },
  ];
  const r = sb.windPrevEventsFromStations(st, NOW, 90);
  return r.total === 5 && r.fresh === 4 && r.stale === 1 && r.withGust === 4 && r.missing === 0 &&
    r.events.length === 3 && r.counts.above25 === 3 &&
    r.events.map(e => e.id).join(',') === 'e,c,d' &&
    r.events[2].id === 'd' && r.events[2].event_id === 'WG-03';
});

t('B3: windPrevStatusText con eventi: conteggi, soglie, max, ultima lettura/eta\', etichetta OSSERVATO', (sb) => {
  const r = sb.windPrevEventsFromStations(baseStations(NOW), NOW, 90);
  const s = sb.windPrevStatusText(r);
  return s.includes('5 stazioni con raffica >25 km/h tra le 7 valide (\u2264 90 min) su 8') &&
    s.includes('6 osservate con raffica') && s.includes('1 senza raffica') && s.includes('1 oltre 90 min') &&
    s.includes('copertura raffica 85,7% delle valide') &&
    s.includes('>40: 3') && s.includes('>60: 1') && s.includes('>80: 1') &&
    s.includes('max 131,8 km/h') && s.includes('ultima lettura ') && s.includes('10 min fa') &&
    s.includes('OSSERVATO \u2014 raffiche dalle centraline (osservazione al suolo)') &&
    !/STIMA|best_match|previst/.test(s);
});

t('B4: 0 stazioni oltre soglia -> testo zero esplicito con conteggi (valide/osservate/oltre 25: 0) e max', (sb) => {
  const st = [
    { id: 'z1', name: 'Z1', lat: 44, lon: 10, time: NOW - 10 * MIN, gust: 5.0 },
    { id: 'z2', name: 'Z2', lat: 44.1, lon: 10.1, time: NOW - 20 * MIN, gust: 6.0 },
    { id: 'z3', name: 'Z3', lat: 44.2, lon: 10.2, time: NOW - 30 * MIN, gust: 6.9 },
    { id: 'z4', name: 'Z4', lat: 44.3, lon: 10.3, time: NOW - 15 * MIN, gust: null },
  ];
  const r = sb.windPrevEventsFromStations(st, NOW, 90);
  const s = sb.windPrevStatusText(r);
  return r.fresh === 4 && r.withGust === 3 && r.missing === 1 && r.events.length === 0 &&
    r.counts.above25 === 0 && r.coveragePct === 75 &&
    s.includes('Nessuna stazione con raffica >25 km/h tra le 4 valide (\u2264 90 min) su 4') &&
    s.includes('3 osservate con raffica') && s.includes('1 senza raffica') &&
    s.includes('(oltre 25: 0') && s.includes('max 24,8 km/h') &&
    s.includes('ultima lettura ') && s.includes('OSSERVATO \u2014 raffiche dalle centraline');
});

t('B5: nessuna stazione con raffica osservata -> "Nessun dato di raffica osservata" (non uno zero falso)', (sb) => {
  const st = [
    { id: 'n1', name: 'N1', lat: 44, lon: 10, time: NOW - 10 * MIN, gust: null },
    { id: 'n2', name: 'N2', lat: 44.1, lon: 10.1, time: NOW - 20 * MIN, gust: null },
  ];
  const r = sb.windPrevEventsFromStations(st, NOW, 90);
  const s = sb.windPrevStatusText(r);
  return r.available === true && r.withGust === 0 && r.missing === 2 && r.fresh === 2 &&
    s.includes('Nessun dato di raffica osservata nelle centraline') &&
    s.includes('2 valide (\u2264 90 min) su 2') && s.includes('0 osservate con raffica') &&
    s.includes('2 senza raffica') && s.includes('nessuna lettura di raffica') &&
    sb.windPrevTitleText(r).includes('ultima lettura: nessun dato di raffica');
});

t('B6: dati assenti -> non disponibile / nessun dato (con motivo, mai zero falso); titolo e stato coerenti', (sb) => {
  const r = sb.windPrevEventsFromStations(null, NOW, 90);
  const s = sb.windPrevStatusText(r);
  const sErr = sb.windPrevStatusText({ available: false, null_reason: 'HTTP 404 index.json' });
  const sNull = sb.windPrevStatusText(null);
  return r.available === false && r.null_reason === 'dati_centraline_non_caricati' &&
    s.includes('non disponibile: nessun dato') && s.includes('dati centraline non caricati') &&
    s.includes('non significa 0 stazioni oltre soglia') &&
    sb.windPrevTitleText(r).includes('ultima lettura: nessun dato') &&
    sErr.includes('non disponibile: nessun dato (HTTP 404 index.json') &&
    sNull.includes('non disponibile: nessun dato') &&
    s.includes('OSSERVATO \u2014 raffiche dalle centraline (osservazione al suolo)');
});

t('B7: windPrevRefresh con dati: titolo con ultima lettura/eta\', stato, meta, lista top e marker (colori/raggi/popup/tooltip)', async (sb) => {
  sb.windPrevActive = true;
  await sb.windPrevRefresh();
  const lr = sb.windPrevLastRender;
  const mk = sb.__layers.markers[0];
  const list = sb.__els['live-windprev-list'].innerHTML;
  const title = sb.__els['live-windprev-title'].innerText;
  const st = sb.__els['live-windprev-status'].innerText;
  const meta = sb.__els['live-windprev-meta'].innerText;
  return lr && lr.ok === true && lr.available === true && lr.eventCount === 5 && lr.layerCount === 5 &&
    lr.total === 8 && lr.fresh === 7 && lr.stale === 1 && lr.withGust === 6 && lr.missing === 1 &&
    lr.coveragePct === 85.7 && Math.abs(lr.maxGust - 131.76) < 1e-9 && lr.latestObs === NOW - 10 * MIN &&
    lr.maxAgeMin === 90 && lr.thresholds.join(',') === '25,40,60,80' &&
    lr.counts.above25 === 5 && lr.counts.above40 === 3 && lr.counts.above60 === 1 && lr.counts.above80 === 1 &&
    lr.label === 'OSSERVATO \u2014 raffiche dalle centraline (osservazione al suolo)' &&
    sb.__calls.stationsLoad.length === 1 && sb.__calls.stationsLoad[0] === false && sb.__calls.fetch === 0 &&
    title.includes('Raffiche forti (centraline) \u2014 OSSERVATO \u2014 raffiche dalle centraline (ultima lettura ') &&
    title.includes('10 min fa') && /ultima lettura \d\d:\d\dZ/.test(title) &&
    sb.__els['live-windprev-box'].style.display === '' &&
    st.includes('5 stazioni con raffica >25 km/h') && st.includes('max 131,8 km/h') &&
    st.includes('OSSERVATO \u2014 raffiche dalle centraline') &&
    meta.includes('STATIONS_MAX_OBS_AGE_MIN') && meta.includes('wind_gust_10m') &&
    meta.includes('85,7%') && meta.includes('WIND_GUST_LEVEL_THRESHOLDS') &&
    meta.includes('primi 20') && meta.includes('Ultima lettura') && meta.includes('file generato') &&
    sb.__layers.markers.length === 5 &&
    mk.ll[0] === 43.81972 && mk.ll[1] === 12.27417 &&
    mk.opts.fillColor === '#ef4444' && mk.opts.radius === 11 &&
    sb.__layers.markers[1].opts.fillColor === '#eab308' && sb.__layers.markers[1].opts.radius === 7 &&
    sb.__layers.markers[3].opts.fillColor === '#a3e635' && sb.__layers.markers[3].opts.radius === 6 &&
    mk.popup.includes('raffica osservata <b>131,8 km/h</b> (36,6 m/s)') &&
    mk.popup.includes('Pennabilli (dpcn-marche)') &&
    mk.popup.includes('Estremo (>80, L4)') && mk.popup.includes('lettura ') &&
    mk.popup.includes('Centralina al suolo: wind_gust_10m osservato') &&
    mk.popup.includes('Nessuna previsione') &&
    mk.tooltip.includes('Raffiche forti (centraline) \u00b7 raffica 131,8 km/h \u00b7 Pennabilli (dpcn-marche)') &&
    mk.tooltip.includes('OSSERVATO \u2014 raffiche dalle centraline') &&
    list.includes('sc-windprev-row') && list.includes('data-wp-pos="12.27417,43.81972"') &&
    list.includes('<b>Raffiche forti (centraline)</b> \u00b7 #1 Pennabilli (dpcn-marche) \u00b7 raffica <b>131,8 km/h</b> \u00b7 Estremo (L4)') &&
    list.includes('lettura ') && list.includes('OSSERVATO \u2014 raffiche dalle centraline');
});

t('B8: lista top 20 + marker per tutte le 25 stazioni oltre soglia', async (sb) => {
  const st = [];
  for (let i = 0; i < 25; i++) {
    st.push({ id: 'k' + i, name: 'Stazione ' + i, network: 'rete', lat: 40 + i * 0.1, lon: 9 + i * 0.1, time: NOW - (i + 1) * MIN, gust: (100 - i) / 3.6 });
  }
  sb.stationsData = { stations: st, meta: { generatedAt: NOW - 2 * MIN } };
  sb.windPrevActive = true;
  await sb.windPrevRefresh();
  const list = sb.__els['live-windprev-list'].innerHTML;
  const rows = (list.match(/sc-windprev-row/g) || []).length;
  return sb.windPrevLastRender.eventCount === 25 && sb.windPrevLastRender.layerCount === 25 &&
    sb.__layers.markers.length === 25 && rows === 20 &&
    list.includes('primi 20 di 25 stazioni: le altre 5 sono marker sulla mappa');
});

t('B9: click su riga lista e su marker centra la mappa (setView sotto z9, panTo da z9)', async (sb) => {
  sb.windPrevActive = true;
  await sb.windPrevRefresh();
  const listBox = sb.__els['live-windprev-list'];
  sb.__setZoom(7);
  listBox.fireClick(makeRow('data-wp-pos', '12.27417,43.81972'));
  const c1 = sb.__mapCalls.setView[sb.__mapCalls.setView.length - 1];
  sb.__setZoom(9);
  sb.__layers.markers[0].handlers.click();
  const c2 = sb.__mapCalls.panTo[sb.__mapCalls.panTo.length - 1];
  return listBox.getAttribute('data-click-bound') === '1' && (listBox.listeners.click || []).length === 1 &&
    c1 && c1.z === 9 && c1.ll[0] === 43.81972 && c1.ll[1] === 12.27417 &&
    c2 && c2[0] === 43.81972 && c2[1] === 12.27417;
});

t('B10: toggleLiveWindPrev accende/spegne, pulisce layer/stato/titolo; spento non disegna e non chiama stationsLoad', async (sb) => {
  sb.toggleLiveWindPrev();
  await new Promise(r => setTimeout(r, 5));
  const on = sb.liveShowWindPrev === true && sb.windPrevActive === true &&
    sb.__els['live-toggle-windprev'].classList.contains('on') &&
    sb.__els['live-windprev-box'].style.display === '' &&
    sb.windPrevLayer !== null && sb.__layers.markers.length === 5 &&
    sb.windPrevLastRender && sb.windPrevLastRender.eventCount === 5;
  const callsAfterOn = sb.__calls.stationsLoad.length;
  sb.toggleLiveWindPrev();
  const off = sb.liveShowWindPrev === false && sb.windPrevActive === false &&
    !sb.__els['live-toggle-windprev'].classList.contains('on') &&
    sb.__els['live-windprev-box'].style.display === 'none' &&
    sb.windPrevLayer === null && sb.windPrevLastRender === null &&
    sb.__els['live-windprev-status'].innerText === 'Layer spento.' &&
    sb.__els['live-windprev-list'].innerHTML === '' &&
    sb.__els['live-windprev-meta'].innerText === '' &&
    sb.__els['live-windprev-title'].innerText.includes('osservazione al suolo');
  const none = (await sb.windPrevRefresh()) === null && sb.__calls.stationsLoad.length === callsAfterOn;
  return on && off && none;
});

t('B11: refresh con centraline assenti o errore di caricamento -> non disponibile, nessun marker, motivo nel titolo/stato', async (sb) => {
  sb.windPrevActive = true;
  sb.stationsData = null;
  sb.stationsError = 'HTTP 404 index.json';
  await sb.windPrevRefresh();
  const lr1 = sb.windPrevLastRender;
  const st1 = sb.__els['live-windprev-status'].innerText;
  const ti1 = sb.__els['live-windprev-title'].innerText;
  const st2 = sb.__els['live-windprev-list'].innerHTML;
  return lr1 && lr1.ok === false && lr1.available === false && lr1.eventCount === 0 && lr1.layerCount === 0 &&
    sb.__layers.markers.length === 0 && st2 === '' && sb.__els['live-windprev-meta'].innerText === '' &&
    st1.includes('non disponibile: nessun dato') && st1.includes('HTTP 404 index.json') &&
    ti1.includes('ultima lettura: nessun dato') && sb.__calls.fetch === 0;
});

t('B12: escape HTML di nome/rete nelle righe e nei popup', async (sb) => {
  sb.stationsData = { stations: [{ id: 'x', name: 'Cella <img src=x> & "Q"', network: 'r\'e', lat: 44, lon: 10, time: NOW - 10 * MIN, gust: 20 }], meta: { generatedAt: NOW - MIN } };
  sb.windPrevActive = true;
  await sb.windPrevRefresh();
  const list = sb.__els['live-windprev-list'].innerHTML;
  const popup = sb.__layers.markers[0].popup;
  return list.includes('Cella &lt;img src=x&gt; &amp; &quot;Q&quot; (r&#39;e)') &&
    !list.includes('<img src=x>') &&
    popup.includes('Cella &lt;img src=x&gt; &amp; &quot;Q&quot;');
});

// esegui i test sandbox
for (const [name, fn] of tests) {
  const sb = makeWindSandbox({ data: baseData(NOW) });
  let ok = false, err = null;
  try { ok = !!(await fn(sb)); } catch (e) { err = e; }
  check(name, ok, err ? String(err && err.stack || err) : undefined);
}

// ---------- C. testo radar nel blocco eventi LIVE (nessuna occorrenza di stima/non osservato) ----------
const j0 = html.indexOf('//#liveevents13122# BEGIN');
const j1 = html.indexOf('//#liveevents13122# END');
const evBlock = html.slice(j0, j1);
check('C1: blocco eventi LIVE senza «STIMA»/«non osservato»; pioggia e grandine citano il radar DPC come fonte',
  !evBlock.includes('non osservato') && !/\bSTIMA\b/.test(evBlock) &&
  evBlock.includes("var RAINEST_LABEL = 'OSSERVATO dal radar DPC (SRI) \u2014 intensità istantanea';") &&
  evBlock.includes('<b>Pioggia intensa (radar DPC)</b>') &&
  evBlock.includes("var HAILEST_LABEL = 'da radar DPC (CAPPI) \u2014 stima MESH (Witt 1998), non segnalazione al suolo';") &&
  !evBlock.includes('Pioggia intensa (stima)') &&
  !evBlock.includes('stimata dal radar'));
check('C2: nota e popup pioggia dichiarano osservazione radar, non previsione/accumulo/alluvione al suolo',
  html.includes('È un\'osservazione istantanea del radar DPC: non una previsione, non un accumulo nel tempo e non una segnalazione di alluvione al suolo') &&
  evBlock.includes('non una previsione, non un accumulo nel tempo e non una segnalazione di alluvione al suolo') &&
  evBlock.includes('<b>Pioggia intensa (radar DPC)</b>') &&
  evBlock.includes('Pioggia intensa (radar DPC) \u00b7 area #'));
check('C3: grandine dichiara radar DPC (CAPPI), stima MESH e non segnalazione al suolo (non osservazione al suolo)',
  evBlock.includes('diametro massimo ATTESO stimato dal radar (MESH), non segnalazione al suolo') &&
  evBlock.includes('da 10 CAPPI DPC (osservazione radar) + zero termico Open-Meteo') &&
  !/grandine osservata|non osservato/.test(evBlock));

console.log('\nRESULT: ' + (failures === 0 ? 'PASS' : 'FAIL') + ' (' + failures + ' errori)');
process.exit(failures === 0 ? 0 : 1);
