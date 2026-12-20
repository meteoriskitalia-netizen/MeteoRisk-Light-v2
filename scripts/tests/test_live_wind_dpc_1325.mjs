#!/usr/bin/env node
// TEST 1.3.2.5 (BUILD 268) - PANNELLO LIVE: VENTO FORTE (previsione, STIMA) e
// CRITICITA' DPC (ufficiale) + ALLAGAMENTI dichiarati.
// A) markup, etichette, CSS, soglie condivise, versione;
// B) blocco //#livewindprev1325# eseguito in sandbox vm (dati punti sintetici):
//    soglie >25/40/60/80, classi, Tutto il giorno (Max) vs ora, giorno, 0 eventi
//    esplicito, dati assenti -> non disponibile, marker/lista top20, click centra;
// C) renderLiveBox (box Criticita' DPC nel LIVE): conteggi per tipo e livello,
//    zone colpite, giorno non coperto -> non disponibile, cambio giorno, disclaimer;
// D) wiring: selectDay/selectHour/applyHourSelection/refreshLivePanel/close/open.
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
  if (cond) console.log('  [PASS] ' + name);
  else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail !== undefined ? ' -- ' + JSON.stringify(detail) : ''));
  }
}
const EM = '\u2014';

// ---------- A. markup / etichette / fonte ----------
check('A1: toggle #live-toggle-windprev con handler e spento di default',
  /id="live-toggle-windprev"[^>]*class="sc-toggle"[^>]*onclick="toggleLiveWindPrev\(\)"/.test(html) &&
  /id="live-toggle-windprev"[^>]*title="STIMA \u2014 raffiche previste \(best_match\), non osservato/.test(html));
check('A2: box Vento forte con etichetta STIMA esatta e non osservato',
  html.includes('id="live-windprev-title">Vento forte (stima) ' + EM + ' STIMA ' + EM + ' raffiche previste (best_match), non osservato</div>'));
check('A3: scala Vento forte con 4 classi >25-40 / >40-60 / >60-80 / >80 (Lieve/Moderato/Forte/Estremo)',
  /id="live-windprev-scale"[\s\S]{0,1600}&gt;25\u201340 km\/h \(Lieve\)[\s\S]{0,500}&gt;40\u201360 km\/h \(Moderato\)[\s\S]{0,500}&gt;60\u201380 km\/h \(Forte\)[\s\S]{0,500}&gt;80 km\/h \(Estremo\)/.test(html));
check('A4: nota Vento forte cita STIMA, best_match, WIND_GUST_LEVEL_THRESHOLDS, centraline osservate separate e non osservato',
  /id="live-windprev-note"[\s\S]{0,1800}STIMA \u2014 raffiche previste \(best_match\), non osservato[\s\S]{0,900}WIND_GUST_LEVEL_THRESHOLDS[\s\S]{0,700}osservata[\s\S]{0,300}separato[\s\S]{0,120}NON viene unita/.test(html));
check('A5: box DPC sempre visibile nel LIVE (nessun display:none), dentro #live-panel prima di live-stations-box',
  (function () {
    const iLive = html.indexOf('id="live-panel"');
    const iDpc = html.indexOf('id="live-dpc-box"');
    const iSt = html.indexOf('id="live-stations-box"');
    if (!(iLive > 0 && iDpc > iLive && iSt > iDpc)) return false;
    const tag = html.slice(html.lastIndexOf('<div', iDpc), html.indexOf('>', iDpc) + 1);
    return !/display\s*:\s*none/.test(tag);
  })());
check('A6: box DPC con frase esatta "Bollettino ufficiale DPC — non è una stima MeteoRisk." e disclaimer allagamenti',
  html.includes('Bollettino ufficiale DPC ' + EM + ' non \u00e8 una stima MeteoRisk.') &&
  /id="live-dpc-allag">Allagamenti: nessun dato osservato n\u00e9 layer \u00aballagamenti\u00bb \u2014 unico riferimento: Criticit\u00e0 DPC idrogeologica \(ufficiale\), non una stima MeteoRisk\./.test(html));
check('A7: dettaglio DPC chiuso di default (#live-dpc-body hidden), toggle e pulsante zone con handler',
  /id="live-dpc-toggle"[^>]*onclick="hydroLiveTogglePanel\(event\)"/.test(html) &&
  /id="live-dpc-body"[^>]*hidden/.test(html) &&
  /id="live-dpc-zones-btn"[^>]*onclick="hydroLiveToggleZones\(\)"/.test(html));
check('A8: blocco //#livewindprev1325# presente una volta',
  (html.match(/\/\/#livewindprev1325# BEGIN/g) || []).length === 1 &&
  (html.match(/\/\/#livewindprev1325# END/g) || []).length === 1);
check('A9: soglie condivise definite una volta e usate da riskLevelWindValue',
  (html.match(/var WIND_GUST_LEVEL_THRESHOLDS = \[25, 40, 60, 80\];/g) || []).length === 1 &&
  /function riskLevelWindValue\(gusts\)[\s\S]{0,400}WIND_GUST_LEVEL_THRESHOLDS\[3\]/.test(html) &&
  /function windPrevLevel\(gust\) \{\n        if \(typeof riskLevelWindValue === 'function'\) return riskLevelWindValue\(gust\);/.test(html));
check('A10: DPC nel LIVE usa HYDRO_RISKS separati e nessuna somma (nessun totale unico)',
  /var HYDRO_RISKS = \[\n        \{ key: 'hydrogeological', short: 'Idrogeol\.', enc: 'righe diagonali' \},\n        \{ key: 'hydraulic',\s+short: 'Idraulico', enc: 'riempimento pieno' \},\n        \{ key: 'thunderstorm',\s+short: 'Temporali', enc: 'puntini' \}\n    \];/.test(html) &&
  /conteggi per rischio, nessuna somma/.test(html));
check('A11: eventi LIVE esistenti Grandine (stima) e Pioggia intensa (stima) ancora presenti',
  /id="live-toggle-hailest"/.test(html) && /id="live-toggle-rainest"/.test(html) &&
  /id="live-hailest-box"/.test(html) && /id="live-rainest-box"/.test(html));
check('A12: versione APP_VERSION 1.3.2.5, VERSION BUILD=268 APP_FILE, sw CACHE_NAME coerenti',
  html.includes("const APP_VERSION = '" + appVersion() + "';") &&
  appVersion() === '1.3.2.5' &&
  /^VERSION=1\.3\.2\.5$/m.test(versionTxt) && /^BUILD=268$/m.test(versionTxt) &&
  /^APP_FILE=mri-light-1\.3\.2\.5\.html$/m.test(versionTxt) &&
  swSrc.includes("var CACHE_NAME = 'mri-1.3.2.5';"));
check('A13: changelog 1.3.2.5 con vento forte, DPC ufficiale e allagamenti',
  /\{ version: '1\.3\.2\.5'[\s\S]{0,4200}VENTO FORTE \(previsione, STIMA\)[\s\S]{0,4200}CRITICITA' DPC \(bollettino ufficiale\)[\s\S]{0,800}ALLAGAMENTI/.test(html));

// ---------- B. sandbox blocco vento forte ----------
const i0 = html.indexOf('//#livewindprev1325# BEGIN');
const i1 = html.indexOf('//#livewindprev1325# END');
if (i0 < 0 || i1 < 0) throw new Error('blocco //#livewindprev1325# assente');
const windBlock = html.slice(i0, i1);
const thDecl = html.match(/var WIND_GUST_LEVEL_THRESHOLDS = \[[^\]]*\];/)[0];
const rlwMatch = html.match(/function riskLevelWindValue\(gusts\) \{[\s\S]*?\n    \}/);
if (!rlwMatch) throw new Error('riskLevelWindValue non trovata');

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
      const e = { target: { closest: (sel) => (sel === '.sc-windprev-row' ? row : null) } };
      for (const fn of (this.listeners.click || [])) fn(e);
    }
  };
}
function makeRow(posAttr, pos) {
  const attrs = {}; attrs[posAttr] = pos;
  return { getAttribute(n) { return Object.prototype.hasOwnProperty.call(attrs, n) ? attrs[n] : null; } };
}
function arr72(fill, over) {
  const a = new Array(72).fill(fill);
  if (over) for (const [k, v] of Object.entries(over)) a[Number(k)] = v;
  return a;
}
function makeWindSandbox() {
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
  const points = [
    { index: 0, lat: 45.5, lon: 9.2, sigla: 'MI', provinceIdx: 0, is_virtual: false },
    { index: 1, lat: 45.0, lon: 9.8, sigla: 'BG', provinceIdx: 1, is_virtual: false },
    { index: 2, lat: 44.0, lon: 10.0, sigla: 'BO', provinceIdx: 2, is_virtual: false },
    { index: 3, lat: 43.0, lon: 11.0, sigla: 'FI', provinceIdx: 3, is_virtual: false },
    { index: 4, lat: 42.0, lon: 12.0, sigla: 'RM', provinceIdx: 4, is_virtual: false },
    { index: 999, lat: 41.0, lon: 13.0, sigla: 'VT', provinceIdx: 5, is_virtual: true },
  ];
  const store = {
    best_match: {
      0: { hourly: { windgusts_10m: arr72(10, { 12: 100, 29: 90 }) } },
      1: { hourly: { windgusts_10m: arr72(5, { 0: 45 }) } },
      2: { hourly: { windgusts_10m: arr72(22) } },
      3: { hourly: { windgusts_10m: new Array(72).fill(null) } },
      4: { hourly: { windgusts_10m: arr72(5, { 12: 30, 51: 70 }) } },
      999: { hourly: { windgusts_10m: arr72(200) } },
    }
  };
  const regions = [
    { prov: 'Milano', sigla: 'MI' }, { prov: 'Bergamo', sigla: 'BG' },
    { prov: 'Bologna', sigla: 'BO' }, { prov: 'Firenze', sigla: 'FI' },
    { prov: 'Roma', sigla: 'RM' }, { prov: 'Viterbo', sigla: 'VT' },
  ];
  const sandbox = {
    console, Date, Math, Number, String, Array, Object, JSON, Promise,
    isFinite, parseFloat, parseInt,
    document: { getElementById: (id) => el(id) },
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
    currentDay: 0, currentHour: 'all',
    datasetState: { day0: '2026-12-20', generatedAt: '2026-12-20T01:25:00Z' },
    provinceSamplePoints: points,
    rawPointStores: store,
    regionsData: regions,
    __els: els, __layers: layers, __mapCalls: mapCalls, __points: points, __store: store,
    __setZoom(z) { zoom = z; },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(thDecl + '\n' + rlwMatch[0] + '\n' + windBlock, sandbox);
  return sandbox;
}

const tests = [];
function t(name, fn) { tests.push([name, fn]); }

t('B1: soglie condivise: riskLevelWindValue e windPrevLevel >25/40/60/80 (stretti)', (sb) => {
  const pairs = [[25, 0], [25.01, 1], [40, 1], [40.01, 2], [60, 2], [60.01, 3], [80, 3], [80.01, 4]];
  return pairs.every(([v, lvl]) => sb.riskLevelWindValue(v) === lvl && sb.windPrevLevel(v) === lvl) &&
    sb.windPrevLevel(null) === 0 && sb.windPrevThresholds().join(',') === '25,40,60,80';
});

t('B2: windPrevEventsFromPoints: Tutto il giorno (Max) per punto, classi e conteggi', (sb) => {
  const pts = sb.windPrevPointsData();
  const r = sb.windPrevEventsFromPoints(pts.points, 0, 'all');
  return pts.storeLoaded === true && pts.points.length === 5 && // virtuale 999 escluso
    r.available === true && r.total === 5 && r.withData === 4 && r.missing === 1 &&
    r.events.length === 3 && r.counts.above25 === 3 && r.counts.above40 === 2 &&
    r.counts.above60 === 1 && r.counts.above80 === 1 &&
    r.counts.l1 === 1 && r.counts.l2 === 1 && r.counts.l3 === 0 && r.counts.l4 === 1 &&
    r.maxGust === 100 && r.events[0].gust === 100 && r.events[0].level === 4 &&
    r.events[0].event_id === 'WP-01' && r.events[0].rank === 1 &&
    r.events[0].prov === 'Milano' && r.events[0].sigla === 'MI' &&
    r.events[1].gust === 45 && r.events[1].level === 2 &&
    r.events[2].gust === 30 && r.events[2].level === 1;
});

t('B3: selezione ora singola e giorno diverso', (sb) => {
  const pts = sb.windPrevPointsData();
  const h12 = sb.windPrevEventsFromPoints(pts.points, 0, '12');
  const d1 = sb.windPrevEventsFromPoints(pts.points, 1, 'all');
  const d2 = sb.windPrevEventsFromPoints(pts.points, 2, 'all');
  const d1h5 = sb.windPrevEventsFromPoints(pts.points, 1, 5);
  return h12.events.length === 2 && h12.events[0].gust === 100 && h12.events[1].gust === 30 &&
    h12.counts.above40 === 1 && h12.counts.l1 === 1 && h12.counts.l4 === 1 &&
    d1.events.length === 1 && d1.events[0].gust === 90 && d1.events[0].level === 4 &&
    d2.events.length === 1 && d2.events[0].gust === 70 && d2.events[0].level === 3 &&
    d2.counts.above80 === 0 && d1h5.events.length === 1 && d1h5.events[0].hour === 5;
});

t('B4: windPrevRefresh: etichetta, status, meta, lista top20 e marker con colori/raggi', (sb) => {
  sb.windPrevActive = true;
  const lr = sb.windPrevRefresh();
  const mk = sb.__layers.markers[0];
  const list = sb.__els['live-windprev-list'].innerHTML;
  const st = sb.__els['live-windprev-status'].innerText;
  const meta = sb.__els['live-windprev-meta'].innerText;
  return lr && lr.ok === true && lr.eventCount === 3 && lr.layerCount === 3 &&
    sb.__layers.markers.length === 3 && mk.opts.fillColor === '#ef4444' && mk.opts.radius === 11 &&
    mk.popup.includes('STIMA \u2014 raffiche previste (best_match), non osservato') &&
    mk.popup.includes('100,0 km/h') && mk.popup.includes('Milano (MI)') &&
    mk.tooltip.includes('STIMA \u2014 raffiche previste (best_match), non osservato') &&
    list.includes('sc-windprev-row') && list.includes('data-wp-pos="9.2,45.5"') && list.includes('100,0 km/h') &&
    st.includes('3 punti con raffica >25 km/h su 5 punti reali (4 con dato, 1 senza dato)') &&
    st.includes('>40: 2') && st.includes('>60: 1') && st.includes('>80: 1') && st.includes('max 100,0 km/h') &&
    st.includes('20/12 \u00b7 Tutto il giorno (Max)') && st.includes('STIMA \u2014 raffiche previste (best_match), non osservato') &&
    meta.includes('WIND_GUST_LEVEL_THRESHOLDS') && meta.includes('primi 20') &&
    sb.__els['live-windprev-box'].style.display === '';
});

t('B5: 0 eventi -> testo zero esplicito con conteggi, nessun marker', (sb) => {
  const saved = sb.__store.best_match;
  sb.__store.best_match = {};
  for (const k of [0, 1, 2, 3, 4]) sb.__store.best_match[k] = { hourly: { windgusts_10m: arr72(10) } };
  sb.windPrevActive = true;
  const lr = sb.windPrevRefresh();
  const st = sb.__els['live-windprev-status'].innerText;
  const res = lr && lr.ok === true && lr.available === true && lr.eventCount === 0 && lr.layerCount === 0 &&
    sb.__layers.markers.length === 0 && sb.__els['live-windprev-list'].innerHTML === '' &&
    st.includes('Nessun punto con raffica >25 km/h nella selezione (20/12 \u00b7 Tutto il giorno (Max))') &&
    st.includes('0 punti su 5') && st.includes('5 con dato, 0 senza dato') && st.includes('max 10,0 km/h') &&
    st.includes('STIMA \u2014 raffiche previste (best_match), non osservato');
  sb.__store.best_match = saved;
  return res;
});

t('B6: dati punti non caricati -> non disponibile (non zero falso), nessun marker', (sb) => {
  const saved = sb.__store.best_match;
  sb.__store.best_match = {};
  sb.windPrevActive = true;
  const lr = sb.windPrevRefresh();
  const st = sb.__els['live-windprev-status'].innerText;
  const ok = lr && lr.ok === false && lr.available === false &&
    lr.null_reason === 'dati_best_match_non_caricati' && lr.eventCount === 0 && lr.layerCount === 0 &&
    sb.__layers.markers.length === 0 && sb.__els['live-windprev-list'].innerHTML === '' &&
    st.includes('non disponibile') && st.includes('non significa 0 eventi') &&
    st.includes('STIMA \u2014 raffiche previste (best_match), non osservato');
  sb.__store.best_match = saved;
  return ok;
});

t('B7: lista top 20 + marker per tutti i 25 eventi', (sb) => {
  const store = {};
  const pts = [];
  const regions = [];
  for (let i = 0; i < 25; i++) {
    pts.push({ index: i, lat: 40 + i * 0.1, lon: 9 + i * 0.1, sigla: 'AA', provinceIdx: i, is_virtual: false });
    store[i] = { hourly: { windgusts_10m: arr72(100 - i) } };
    regions.push({ prov: 'Prov' + i, sigla: 'AA' });
  }
  sb.provinceSamplePoints.length = 0;
  for (const p of pts) sb.provinceSamplePoints.push(p);
  sb.regionsData.length = 0;
  for (const r of regions) sb.regionsData.push(r);
  sb.__store.best_match = store;
  sb.windPrevActive = true;
  const lr = sb.windPrevRefresh();
  const list = sb.__els['live-windprev-list'].innerHTML;
  const rows = (list.match(/sc-windprev-row/g) || []).length;
  return lr && lr.eventCount === 25 && lr.layerCount === 25 && sb.__layers.markers.length === 25 &&
    rows === 20 && list.includes('primi 20 di 25') && list.includes('altri 5 sono marker sulla mappa');
});

t('B8: click riga lista e click marker centrano la mappa (setView sotto z9, panTo da z9)', (sb) => {
  sb.windPrevActive = true;
  sb.windPrevRefresh();
  const listBox = sb.__els['live-windprev-list'];
  sb.__setZoom(7);
  listBox.fireClick(makeRow('data-wp-pos', '9.2,45.5'));
  const c1 = sb.__mapCalls.setView[sb.__mapCalls.setView.length - 1];
  sb.__setZoom(9);
  sb.__layers.markers[0].handlers.click();
  const c2 = sb.__mapCalls.panTo[sb.__mapCalls.panTo.length - 1];
  return listBox.getAttribute('data-click-bound') === '1' && (listBox.listeners.click || []).length === 1 &&
    c1 && c1.z === 9 && c1.ll[0] === 45.5 && c1.ll[1] === 9.2 &&
    c2 && c2[0] === 45.5 && c2[1] === 9.2;
});

t('B9: windPrevRefreshForSelection segue currentDay/currentHour (selezione e conteggi cambiano)', (sb) => {
  sb.windPrevActive = true;
  sb.currentDay = 0; sb.currentHour = 'all';
  const r0 = sb.windPrevRefreshForSelection();
  sb.currentDay = 1; sb.currentHour = 'all';
  const r1 = sb.windPrevRefreshForSelection();
  sb.currentHour = '5';
  const r2 = sb.windPrevRefreshForSelection();
  sb.currentDay = 2; sb.currentHour = 'all';
  const r3 = sb.windPrevRefreshForSelection();
  const ok = r0.eventCount === 3 && r1.eventCount === 1 && r1.selection.label === '21/12 \u00b7 Tutto il giorno (Max)' &&
    r2.eventCount === 1 && r2.selection.label === '21/12 \u00b7 Ore 05:00' && r2.selection.hour === 5 &&
    r3.eventCount === 1 && r3.maxGust === 70 && r3.selection.label === '22/12 \u00b7 Tutto il giorno (Max)' &&
    sb.__els['live-windprev-status'].innerText.includes('22/12 \u00b7 Tutto il giorno (Max)');
  sb.currentDay = 0; sb.currentHour = 'all';
  return ok;
});

t('B10: toggleLiveWindPrev accende/spegne, pulisce layer e stato; spento non disegna', (sb) => {
  sb.currentDay = 0; sb.currentHour = 'all';
  sb.toggleLiveWindPrev();
  const on = sb.liveShowWindPrev === true && sb.windPrevActive === true &&
    sb.__els['live-toggle-windprev'].classList.contains('on') &&
    sb.__els['live-windprev-box'].style.display === '' &&
    sb.windPrevLayer !== null && sb.__layers.markers.length === 3;
  sb.toggleLiveWindPrev();
  const off = sb.liveShowWindPrev === false && sb.windPrevActive === false &&
    !sb.__els['live-toggle-windprev'].classList.contains('on') &&
    sb.__els['live-windprev-box'].style.display === 'none' &&
    sb.windPrevLayer === null && sb.windPrevLastRender === null &&
    sb.__els['live-windprev-status'].innerText === 'Layer spento.' &&
    sb.__els['live-windprev-list'].innerHTML === '';
  const none = sb.windPrevRefreshForSelection() === null;
  return on && off && none;
});

// ---------- C. renderLiveBox (box Criticita' DPC del LIVE) ----------
const iLiveChunk = html.indexOf('    function liveShortRiskName(key)');
const iRenderPanel = html.indexOf('    function renderPanel()', iLiveChunk);
if (!(iLiveChunk > 0 && iRenderPanel > iLiveChunk)) throw new Error('chunk renderLiveBox non trovato');
const liveChunk = html.slice(iLiveChunk, iRenderPanel);
const iLvl = html.indexOf('    function levelCountLabel');
const iRisks = html.indexOf('    function riskTableHtml');
const logicSrc = html.slice(iLvl, iRisks);

function makeDpcApi() {
  const HYDRO_RISKS = [
    { key: 'hydrogeological', short: 'Idrogeol.', enc: 'righe diagonali' },
    { key: 'hydraulic', short: 'Idraulico', enc: 'riempimento pieno' },
    { key: 'thunderstorm', short: 'Temporali', enc: 'puntini' }
  ];
  const CODES = ['none', 'yellow', 'orange', 'red'];
  const HYDRO_LABELS = { none: 'Nessuna', yellow: 'Gialla', orange: 'Arancione', red: 'Rossa', unknown: 'Non definita' };
  const HYDRO_COLORS = { none: '#90c985', yellow: '#f8f865', orange: '#f0bf01', red: '#fd6767', unknown: '#94a3b8' };
  function countsFor(zones, key) {
    const c = { none: 0, yellow: 0, orange: 0, red: 0, unknown: 0 };
    for (const z of zones) {
      const code = (z.levels && z.levels[key]) || 'unknown';
      c[code] = (c[code] || 0) + 1;
    }
    return c;
  }
  const els = {};
  function byId(id) {
    if (!els[id]) els[id] = { textContent: '', innerHTML: '', className: '' };
    return els[id];
  }
  function esc(v) { return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  const st = { loaded: false, loading: true, error: null, doc: null, on: false };
  const zonesByDate = {
    '2026-12-20': [
      { name: 'Zona A', levels: { hydrogeological: 'orange', hydraulic: 'none', thunderstorm: 'yellow' } },
      { name: 'Zona B', levels: { hydrogeological: 'yellow', hydraulic: 'orange', thunderstorm: 'none' } },
      { name: 'Zona C', levels: { hydrogeological: 'none', hydraulic: 'yellow', thunderstorm: 'yellow' } },
    ]
  };
  const days = [{
    valid_date: '2026-12-20', kind: 'today', n_zones: 3, source: { index_label: 'Bollettino 20/12' }
  }];
  let curDate = '2026-12-20';
  function targetDate() { return curDate; }
  function dayEntry() { return st.doc ? (days.find(d => d.valid_date === curDate) || null) : null; }
  function dayZones() { return zonesByDate[curDate] || []; }
  function shortDate(iso) { const p = String(iso || '').split('-'); return p.length === 3 ? (p[2] + '/' + p[1]) : iso; }
  function itDate(iso) { const p = String(iso || '').split('-'); return p.length === 3 ? (p[2] + '/' + p[1] + '/' + p[0]) : iso; }
  const factory = new Function(
    'HYDRO_RISKS', 'CODES', 'HYDRO_LABELS', 'HYDRO_COLORS', 'countsFor', 'esc', 'byId',
    'targetDate', 'dayEntry', 'dayZones', 'shortDate', 'itDate', 'st',
    logicSrc + liveChunk + '; return { renderLiveBox: renderLiveBox, liveCountsFullText: liveCountsFullText, liveShortRiskName: liveShortRiskName, liveFullRiskName: liveFullRiskName };'
  );
  const api = factory(HYDRO_RISKS, CODES, HYDRO_LABELS, HYDRO_COLORS, countsFor, esc, byId,
    targetDate, dayEntry, dayZones, shortDate, itDate, st);
  return { api, els, st, days, setDate(d) { curDate = d; } };
}

t('C1: renderLiveBox caricamento/errore -> non disponibile dichiarato (mai zero falso)', (sb) => {
  const d = makeDpcApi();
  d.api.renderLiveBox();
  const loading = d.els['live-dpc-counts'].textContent === 'caricamento\u2026' &&
    d.els['live-dpc-status'].textContent.includes('Caricamento bollettino DPC');
  d.st.loading = false; d.st.error = 'HTTP 500';
  d.api.renderLiveBox();
  const err = d.els['live-dpc-counts'].textContent === 'non disponibile' &&
    d.els['live-dpc-status'].textContent.includes('Bollettino DPC non disponibile: HTTP 500');
  return loading && err;
});

t('C2: renderLiveBox conteggi per tipo e livello (nessuna somma), zone colpite, status, allagamenti, disclaimer', (sb) => {
  const d = makeDpcApi();
  d.st.loaded = true; d.st.loading = false; d.st.error = null; d.st.on = false;
  d.st.doc = { generated_at: '2026-12-20T00:00:00Z', stale: false, stale_reason: null, zones: [1, 2, 3], days: d.days };
  d.api.renderLiveBox();
  const counts = d.els['live-dpc-counts'].innerHTML;
  const detail = d.els['live-dpc-detail'].innerHTML;
  const status = d.els['live-dpc-status'].textContent;
  const allag = d.els['live-dpc-allag'].textContent;
  const btn = d.els['live-dpc-zones-btn'].textContent;
  return counts.includes('<b>Idrogeol.</b>') && counts.includes('1A') && counts.includes('1G') &&
    counts.includes('<b>Idraulico</b>') && counts.includes('<b>Temporali</b>') && counts.includes('2G') &&
    detail.includes('Rischio idrogeologico') && detail.includes('1 arancione, 1 gialla') &&
    detail.includes('Rischio idraulico') && detail.includes('Rischio temporali') &&
    detail.includes('2 gialle') &&
    detail.includes('Zona A') && detail.includes('Zona B') && detail.includes('Zona C') &&
    detail.includes('nessuna criticit\u00e0 per questo rischio') === false &&
    status.includes('Valido per il 20/12/2026') && status.includes('3 zone (3 con almeno una criticit\u00e0') &&
    status.includes('nessuna somma') &&
    allag.includes('nessun dato osservato') && allag.includes('layer \u00aballagamenti\u00bb') &&
    allag.includes('Criticit\u00e0 DPC idrogeologica') && allag.includes('non una stima MeteoRisk') &&
    d.els['live-dpc-date'].textContent === '20/12' &&
    d.els['live-dpc-bulletin'].textContent === 'Bollettino: Bollettino 20/12.' &&
    btn === 'Mostra zone DPC in mappa';
});

t('C3: cambio giorno (selectDay -> hydroRefreshForDay -> renderLiveBox): giorno non coperto = non disponibile, poi ritorna', (sb) => {
  const d = makeDpcApi();
  d.st.loaded = true; d.st.loading = false; d.st.error = null;
  d.st.doc = { generated_at: '2026-12-20T00:00:00Z', stale: false, zones: [1, 2, 3], days: d.days };
  d.setDate('2026-12-20'); d.api.renderLiveBox();
  const before = d.els['live-dpc-counts'].innerHTML;
  d.setDate('2026-12-21'); d.api.renderLiveBox();
  const gone = d.els['live-dpc-counts'].textContent === 'non disponibile' &&
    d.els['live-dpc-status'].textContent.includes('Non disponibile per il 21/12/2026') &&
    d.els['live-dpc-detail'].innerHTML === '' && d.els['live-dpc-date'].textContent === '21/12';
  d.setDate('2026-12-20'); d.api.renderLiveBox();
  const back = d.els['live-dpc-counts'].innerHTML === before && before.includes('1A');
  return before.length > 0 && gone && back;
});

t('C4: stale dichiarato, pulsante zone sincronizzato con st.on, rischio a zero = "nessuna"', (sb) => {
  const d = makeDpcApi();
  d.st.loaded = true; d.st.loading = false; d.st.error = null; d.st.on = true;
  d.st.doc = { generated_at: '2026-12-20T00:00:00Z', stale: true, stale_reason: 'Bollettino vecchio', zones: [1, 2, 3], days: d.days };
  d.api.renderLiveBox();
  const staleOk = d.els['live-dpc-status'].textContent.includes('ATTENZIONE: Bollettino vecchio') &&
    d.els['live-dpc-status'].className.includes('hydro-bad') &&
    d.els['live-dpc-zones-btn'].textContent === 'Nascondi zone DPC dalla mappa';
  const z = [{ name: 'Z', levels: { hydrogeological: 'none', hydraulic: 'none', thunderstorm: 'none' } }];
  return staleOk && d.api.liveCountsFullText({
    none: 1, yellow: 0, orange: 0, red: 0
  }) === 'nessuna' && Array.isArray(z);
});

// ---------- D. wiring nel sorgente ----------
check('D1: selectDay, selectHour e applyHourSelection richiamano windPrevRefreshForSelection',
  /window\.hydroRefreshForDay\(\);\n\s*\/\/ 1\.3\.2\.5 - vento forte \(previsione\): segue il giorno selezionato\.\n\s*if \(typeof windPrevRefreshForSelection === 'function'\) windPrevRefreshForSelection\(\);/.test(html) &&
  /function selectHour\(hourVal\) \{[\s\S]{0,500}windPrevRefreshForSelection\(\);/.test(html) &&
  /function applyHourSelection\(value\) \{[\s\S]{0,500}windPrevRefreshForSelection\(\);/.test(html));
check('D2: refreshLivePanel aggiorna il vento forte; la chiusura del LIVE spegne vento e DPC box; l\'apertura attiva il box DPC',
  /if \(liveShowWindPrev\) windPrevRefresh\(\);/.test(html) &&
  /if \(typeof liveShowWindPrev !== 'undefined'\) liveShowWindPrev = false;[\s\S]{0,500}windPrevSetActive\(false\);[\s\S]{0,300}window\.hydroLiveBoxSetActive\(false\)/.test(html) &&
  /if \(livePanelEl\) livePanelEl\.classList\.add\('active'\);\n\s*\/\/ 1\.3\.2\.5[\s\S]{0,400}window\.hydroLiveBoxSetActive\(true\);/.test(html));
check('D3: hydroRefreshForDay aggiorna renderLiveBox e carica se il box LIVE e\' attivo; load/toggleHydroLayer aggiornano il box',
  /window\.hydroLiveBoxSetActive = function \(on\) \{[\s\S]{0,300}liveBoxActive = !!on;[\s\S]{0,200}renderLiveBox\(\);[\s\S]{0,200}if \(liveBoxActive && !st\.loaded && !st\.loading\) load\(\);/.test(html) &&
  /window\.hydroRefreshForDay = function \(\) \{\n\s*renderLiveBox\(\);\n\s*if \(liveBoxActive && !st\.loaded && !st\.loading\) load\(\);\n\s*if \(!st\.on\) return;/.test(html) &&
  /st\.loading = true; st\.error = null;\n\s*renderPanel\(\); renderLiveBox\(\);/.test(html) &&
  /renderPanel\(\); draw\(\); renderLiveBox\(\);/.test(html) &&
  /window\.hydroLiveToggleZones = function \(\) \{\n\s*if \(typeof window\.toggleHydroLayer === 'function'\) window\.toggleHydroLayer\(!st\.on\);/.test(html));
check('D4: nessun nuovo endpoint di rete per vento/DPC (vento da memoria, DPC stesso HYDRO_URL)',
  (html.match(/var HYDRO_URL = 'https:\/\/raw\.githubusercontent\.com\/meteoriskitalia-netizen\/MeteoRisk-Light-v2\/main\/data\/hydro\/criticality\.json';/g) || []).length === 1 &&
  /function windPrevPointsData\(\)[\s\S]{0,1600}rawPointStores\[WINDPREV_MODEL\][\s\S]{0,1600}return \{ points: list, storeLoaded: true \};/.test(html) &&
  !/fetch\(|HYDRO_URL/.test(html.slice(html.indexOf('//#livewindprev1325# BEGIN'), html.indexOf('//#livewindprev1325# END'))));

// esegui i test sandbox
for (const [name, fn] of tests) {
  if (name.startsWith('B')) {
    const sb = makeWindSandbox();
    let r;
    try { r = fn(sb); } catch (e) { r = false; console.log('    ERR', e && e.stack || e); }
    check(name, r === true);
  } else {
    let r;
    try { r = fn({}); } catch (e) { r = false; console.log('    ERR', e && e.stack || e); }
    check(name, r === true);
  }
}

console.log('\nRESULT: ' + (failures === 0 ? 'PASS' : 'FAIL') + ' (' + failures + ' errori)');
process.exit(failures === 0 ? 0 : 1);
