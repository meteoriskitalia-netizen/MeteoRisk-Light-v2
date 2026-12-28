#!/usr/bin/env node
// TEST 1.3.2.5 (aggiornato alla 1.3.2.6) - PANNELLO LIVE: CRITICITA' DPC (ufficiale) +
// ALLAGAMENTI dichiarati. La parte Vento forte (previsione, STIMA) della 1.3.2.5 e'
// stata sostituita nella 1.3.2.6 da «Raffiche forti (centraline)» OSSERVATE, testata in
// scripts/tests/test_live_wind_obs_1326.mjs (questo file resta sul box DPC e sul wiring).
// A) markup/etichette/CSS/rischi separati/versione;
// C) renderLiveBox (box Criticita' DPC nel LIVE): conteggi per tipo e livello,
//    zone colpite, giorno non coperto -> non disponibile, cambio giorno, disclaimer;
// D) wiring: selectDay/selectHour/refreshLivePanel/close/open.
'use strict';

import fs from 'node:fs';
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
check('A1: box DPC sempre visibile nel LIVE (nessun display:none), dentro #live-panel prima di live-stations-box',
  (function () {
    const iLive = html.indexOf('id="live-panel"');
    const iDpc = html.indexOf('id="live-dpc-box"');
    const iSt = html.indexOf('id="live-stations-box"');
    if (!(iLive > 0 && iDpc > iLive && iSt > iDpc)) return false;
    const tag = html.slice(html.lastIndexOf('<div', iDpc), html.indexOf('>', iDpc) + 1);
    return !/display\s*:\s*none/.test(tag);
  })());
check('A2: box DPC con frase esatta "Bollettino ufficiale DPC — non è una stima MeteoRisk." e disclaimer allagamenti',
  html.includes('Bollettino ufficiale DPC ' + EM + ' non \u00e8 una stima MeteoRisk.') &&
  /id="live-dpc-allag">Allagamenti: nessun dato osservato n\u00e9 layer \u00aballagamenti\u00bb \u2014 unico riferimento: Criticit\u00e0 DPC idrogeologica \(ufficiale\), non una stima MeteoRisk\./.test(html));
check('A3: dettaglio DPC chiuso di default (#live-dpc-body hidden), toggle e pulsante zone con handler',
  /id="live-dpc-toggle"[^>]*onclick="hydroLiveTogglePanel\(event\)"/.test(html) &&
  /id="live-dpc-body"[^>]*hidden/.test(html) &&
  /id="live-dpc-zones-btn"[^>]*onclick="hydroLiveToggleZones\(\)"/.test(html));
check('A4: CSS box DPC compatto presente una volta e classe live-dpc-box usata nel markup',
  (html.match(/\/\* 1\.3\.2\.5 - box Criticita' DPC compatto nel pannello LIVE \*\//g) || []).length === 1 &&
  (html.match(/class="live-legend" id="live-dpc-box"/g) || []).length === 1);
check('A5: WIND_GUST_LEVEL_THRESHOLDS (25/40/60/80, scala LIVE uniforme) definita una volta e separata dalle soglie UNIFORMI 40/60/80/100 di riskLevelWindValue (windByBand identico nelle 3 fasce, 1.3.2.16)',
  (html.match(/var WIND_GUST_LEVEL_THRESHOLDS = \[25, 40, 60, 80\];/g) || []).length === 1 &&
  /function riskLevelWindValue\(gusts, elev\)[\s\S]{0,400}riskWindThresholdsFor\(elev\)/.test(html) &&
  /windByBand: \{\s*pianura: \[40, 60, 80, 100\],\s*collina: \[40, 60, 80, 100\],\s*montagna: \[40, 60, 80, 100\]\s*\}/.test(html) &&
  /function windPrevLevel\(gustKmh\) \{\s*\/\/ 1\.3\.2\.9[\s\S]{0,300}var t = windPrevThresholds\(\);/.test(html));
check('A6: DPC nel LIVE usa HYDRO_RISKS separati e nessuna somma (nessun totale unico)',
  /var HYDRO_RISKS = \[\n        \{ key: 'hydrogeological', short: 'Idrogeol\.', enc: 'righe diagonali' \},\n        \{ key: 'hydraulic',\s+short: 'Idraulico', enc: 'riempimento pieno' \},\n        \{ key: 'thunderstorm',\s+short: 'Temporali', enc: 'puntini' \}\n    \];/.test(html) &&
  /conteggi per rischio, nessuna somma/.test(html));
check('A7: eventi LIVE Grandine (stima) e Pioggia intensa (radar DPC) presenti',
  /id="live-toggle-hailest"/.test(html) && /id="live-toggle-rainest"/.test(html) &&
  /id="live-hailest-box"/.test(html) && /id="live-rainest-box"/.test(html) &&
  /id="live-toggle-windprev"[\s\S]{0,1200}?>Raffiche forti \(centraline\)<\/button>/.test(html));
check('A8: versione APP_VERSION, VERSION (BUILD/APP_FILE) e sw.js CACHE_NAME coerenti',
  html.includes("const APP_VERSION = '" + appVersion() + "';") &&
  new RegExp('^VERSION=' + appVersion().replace(/\./g, '\\.') + '$', 'm').test(versionTxt) &&
  /^BUILD=\d+$/m.test(versionTxt) &&
  new RegExp('^APP_FILE=mri-light-' + appVersion().replace(/\./g, '\\.') + '\\.html$', 'm').test(versionTxt) &&
  swSrc.includes("var CACHE_NAME = 'mri-" + appVersion() + "';"));
check('A9: changelog storico 1.3.2.5 ancora presente (DPC ufficiale e allagamenti) e nuova 1.3.2.6',
  /\{ version: '1\.3\.2\.5', date: '2026-12-20', changes: \[[\s\S]{0,4500}CRITICITA' DPC \(bollettino ufficiale\)[\s\S]{0,900}ALLAGAMENTI/.test(html) &&
  /\{ version: '1\.3\.2\.6', date: '2026-12-20', changes: \[/.test(html));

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

const tests = [];
function t(name, fn) { tests.push([name, fn]); }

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

for (const [name, fn] of tests) {
  let r;
  try { r = fn({}); } catch (e) { r = false; console.log('    ERR', e && e.stack || e); }
  check(name, r === true);
}

// ---------- D. wiring nel sorgente ----------
check('D1: selectDay/selectHour/applyHourSelection NON richiamano piu\' un refresh vento (osservato, non legato a giorno/ora)',
  !/windPrevRefreshForSelection/.test(html) &&
  !/windPrev/.test(html.slice(html.indexOf('function selectDay('), html.indexOf('function selectDay(') + 3500)) &&
  !/windPrev/.test(html.slice(html.indexOf('function selectHour('), html.indexOf('function selectHour(') + 700)) &&
  !/windPrev/.test(html.slice(html.indexOf('function applyHourSelection('), html.indexOf('function applyHourSelection(') + 700)));
check('D2: refreshLivePanel aggiorna le centraline/raffiche via stationsLiveRefreshTick; la chiusura del LIVE spegne le raffiche e il box DPC; l\'apertura attiva il box DPC',
  /if \(typeof stationsLiveRefreshTick === 'function'\) stationsLiveRefreshTick\(\);/.test(html) &&
  /if \(typeof liveShowWindPrev !== 'undefined'\) liveShowWindPrev = false;[\s\S]{0,500}windPrevSetActive\(false\);[\s\S]{0,300}window\.hydroLiveBoxSetActive\(false\)/.test(html) &&
  /if \(livePanelEl\) livePanelEl\.classList\.add\('active'\);\n\s*\/\/ 1\.3\.2\.5[\s\S]{0,400}window\.hydroLiveBoxSetActive\(true\);/.test(html));
check('D3: hydroRefreshForDay aggiorna renderLiveBox e carica se il box LIVE e\' attivo; load/toggleHydroLayer aggiornano il box',
  /window\.hydroLiveBoxSetActive = function \(on\) \{[\s\S]{0,300}liveBoxActive = !!on;[\s\S]{0,200}renderLiveBox\(\);[\s\S]{0,200}if \(liveBoxActive && !st\.loaded && !st\.loading\) load\(\);/.test(html) &&
  /window\.hydroRefreshForDay = function \(\) \{\n\s*renderLiveBox\(\);\n\s*if \(liveBoxActive && !st\.loaded && !st\.loading\) load\(\);\n\s*if \(!st\.on\) return;/.test(html) &&
  /st\.loading = true; st\.error = null;\n\s*renderPanel\(\); renderLiveBox\(\);/.test(html) &&
  /renderPanel\(\); draw\(\); renderLiveBox\(\);/.test(html) &&
  /window\.hydroLiveToggleZones = function \(\) \{\n\s*if \(typeof window\.toggleHydroLayer === 'function'\) window\.toggleHydroLayer\(!st\.on\);/.test(html));
check('D4: il layer Raffiche forti usa stationsLoad (nessun endpoint punti/previsione, nessun rawPointStores nel blocco)',
  (function () {
    const a = html.indexOf('//#livewindobs1326# BEGIN');
    const b = html.indexOf('//#livewindobs1326# END');
    if (!(a > 0 && b > a)) return false;
    const blk = html.slice(a, b);
    return /await stationsLoad\(false\)/.test(blk) && !/rawPointStores|best_match|windgusts_10m|fetch\s*\(/.test(blk);
  })());

console.log('\nRESULT: ' + (failures === 0 ? 'PASS' : 'FAIL') + ' (' + failures + ' errori)');
process.exit(failures === 0 ? 0 : 1);
