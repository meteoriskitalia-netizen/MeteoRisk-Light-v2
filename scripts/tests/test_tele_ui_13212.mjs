#!/usr/bin/env node
// TEST 1.3.2.12 (BUILD 275) - UI TELECONNESSIONI.
// Copre (senza rete, fixture sintetiche):
//  - NAM/AO 1000 hPa: etichetta scheda CDAS, nota NAM 10 hPa non disponibile,
//    TELE_LABELS/TELE_FAMILY per ao_daily/ao_monthly/nao_cdas_daily, fallback label;
//  - renderer SVG unico: tick temporali adattivi (giorni/mesi/anni), tick Y,
//    zero line, punto finale e max/min datati, aria-label/desc con i dati;
//  - tooltip data+valore (teleVizTipText/teleVizShow/teleVizPointer/teleVizKey);
//  - finestre 30g/90g/12m/5y/full: filtro punti e selettore che cambia davvero
//    il grafico (nao_cdas_daily, ao_monthly e scheda NAM/AO CDAS una volta inerte);
//  - "ultimo dato" distinto da "file sorgente aggiornato" (TNH/PT parziali);
//  - legenda DJF PNA (rombi gialli + media DJF);
//  - avviso CPC 15/02/2027 da methodology_notice;
//  - selettore a gruppi (optgroup), label/aria, CSS anti-overflow mobile;
//  - caricamento LAZY di ao_cdas.json solo alla scelta della scheda;
//  - immagini di contesto: stagione/data di caricamento/link/onerror.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const HTML_PATH = appPath();
const html = appHtml();
const APP_VER = appVersion();
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' · ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error('FATAL: ' + label); process.exit(1); }
}

// ======================= A) STATICI ========================================
const _vEsc = APP_VER.replace(/\./g, '\\.');
ok('A1: versione 1.3.2.19 BUILD 281 coerente (APP_VERSION, VERSION head, CACHE_NAME, APP_FILE)',
  APP_VER === '1.3.2.19' &&
  html.includes("const APP_VERSION = '1.3.2.19';") &&
  new RegExp('^VERSION=' + _vEsc + '\\nBUILD=282\\nDATE=2026-12-29\\nAPP_FILE=mri-light-' + _vEsc + '\\.html\\n').test(versionTxt) &&
  swSrc.includes("var CACHE_NAME = 'mri-1.3.2.19';") &&
  path.basename(HTML_PATH) === 'mri-light-1.3.2.19.html');

const iPanel = html.indexOf('id="teleconn-panel"');
const iPanelEnd = html.indexOf('id="synwebp-panel"', iPanel);
const panelHtml = iPanel >= 0 ? html.slice(iPanel, iPanelEnd > iPanel ? iPanelEnd : iPanel + 6000) : '';
ok('A2: markup teleconn: label for per indice e finestra, aria-label + aria-describedby, role=group, avviso metodologia',
  /<label class="syn-label" for="tele-index-select">Indice<\/label>/.test(panelHtml) &&
  /<label class="syn-label" for="tele-view-select">Finestra<\/label>/.test(panelHtml) &&
  /id="tele-index-select"[^>]*aria-label="[^"]+"[^>]*aria-describedby="tele-view-note"/.test(panelHtml) &&
  /id="tele-view-select"[^>]*aria-label="[^"]+"[^>]*aria-describedby="tele-view-note"/.test(panelHtml) &&
  /class="syn-viewbar" role="group" aria-label="[^"]+"/.test(panelHtml) &&
  /<div class="syn-notice" id="tele-method-notice" role="note" hidden><\/div>/.test(panelHtml));

ok('A3: opzioni finestra: auto, 30g, 90g, 120g, 12m, 5y, full, ssw (tutte presenti nel markup)',
  ['auto', '30g', '90g', '120g', '12m', '5y', 'full', 'ssw'].every((v) =>
    new RegExp('<option value="' + v + '">').test(panelHtml)));

const cssM = html.match(/\.syn-viewbar \{ max-width: 100%; min-width: 0; \}[\s\S]*?@media \(max-width: 600px\) \{[\s\S]*?\n        \}/);
const cssBlock = cssM ? cssM[0] : '';
ok('A4: CSS anti-overflow mobile: select max-width/min-width 0, .syn-field, media query 600px a colonna, tooltip e notice',
  /\.syn-viewbar select \{ max-width: 100%; min-width: 0;/.test(cssBlock) &&
  /\.syn-field \{ flex: 1 1 100%; \}/.test(cssBlock) &&
  /\.syn-viewbar select \{ flex: 1 1 auto; width: 100%; \}/.test(cssBlock) &&
  /\.syn-chart-wrap \{ position: relative; min-width: 0; max-width: 100%; \}/.test(cssBlock) &&
  /\.syn-chart-tip \{ position: absolute; pointer-events: none; display: none;/.test(cssBlock) &&
  /\.syn-notice \{/.test(cssBlock) &&
  /\.syn-tele-svg \{ touch-action: pan-y; cursor: crosshair; \}/.test(cssBlock));

// Estratto il blocco JS teleconnessioni + AO + swb (dalle funzioni reali).
const JS_START = "    var TELE_URL = 'data/climate/teleconnections.json';";
const JS_END = '    // ================= PANNELLO DELLA ZONA =================';
const i0 = html.indexOf(JS_START);
const i1 = html.indexOf(JS_END, i0);
failFast('blocco JS teleconnessioni non trovato', i0 >= 0 && i1 > i0);
const teleJs = html.slice(i0, i1);

ok('A5: NAM/AO 1000 hPa: scheda CDAS denominata NAM/AO, nessuna frase "NON e il NAM" contraddittoria; nota NAM 10 hPa',
  /name: 'NAM \/ AO 1000 hPa — CPC CDAS \(osservato\)'/.test(teleJs) &&
  /NON e\\' il NAM stratosferico a 10 hPa/.test(teleJs) &&
  !/NON e il NAM \(serve EOF emisferica\)/.test(teleJs) &&
  /ao_daily: \{ name: 'NAM \/ AO 1000 hPa — giornaliera \(GEFS lead 0\)'/.test(teleJs) &&
  /ao_monthly: \{ name: 'NAM \/ AO 1000 hPa — mensile \(CPC\)'/.test(teleJs) &&
  /nao_cdas_daily: \{ name: 'NAO osservata — giornaliera \(CPC CDAS, 500 hPa\)'/.test(teleJs));

ok('A6: vecchio difetto rimosso: nessun slice(-120) in AO, aoEnsureLoaded NON chiamata in toggleTeleconn, lazy in teleRenderPanel',
  !/series\.slice\(-120\)/.test(teleJs) &&
  (() => {
    const m = teleJs.match(/function toggleTeleconn\(\) \{[\s\S]*?\n    \}/);
    return !!m && !/aoEnsureLoaded\(\)/.test(m[0]) && /teleEnsureLoaded\(\)\.then/.test(m[0]);
  })() &&
  /if \(ex\.id === 'ao_cdas_observed'\) [\s\S]{0,220}aoEnsureLoaded\(\)\.then/.test(teleJs));

ok('A7: help aggiornato (NAM/AO 1000 hPa, NAO CDAS, AO mensile, finestre, ultimo dato, 15/02/2027)',
  /NAM \/ AO a 1000 hPa<\/b>: il Northern Annular Mode a 1000 hPa e' l'Arctic Oscillation \(AO\) CPC/.test(html) &&
  /NAO osservata CDAS<\/b>/.test(html) &&
  /30 giorni, 90 giorni, 120 giorni, 12 mesi, 5 anni, Storico completo/.test(html) &&
  /ultimo dato<\/b> e' distinto dal <b>file sorgente aggiornato<\/b>/.test(html) &&
  /15\/02\/2027/.test(html));

// ======================= B) VM: funzioni reali ==============================
const DAY = 86400000;

function makeEl(id, tag) {
  const attrs = {};
  const el = {
    id: id || '', tag: tag || 'div', hidden: false, disabled: false, value: '',
    textContent: '', innerHTML: '', title: '', label: '', style: {}, options: [], children: [],
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
    appendChild(c) {
      if (c && c._fragment) { for (const ch of c.children) el.children.push(ch); return c; }
      el.children.push(c); return c;
    },
    querySelector() { return null; },
  };
  return el;
}
function makeSelect(id, values) {
  const el = makeEl(id, 'select');
  el.options = values.map((v) => ({ value: v, hidden: false, disabled: false }));
  return el;
}
function makeDocument() {
  const els = {
    'tele-index-select': makeSelect('tele-index-select', []),
    'tele-view-select': makeSelect('tele-view-select', ['auto', '30g', '90g', '120g', '12m', '5y', 'full', 'ssw']),
    'tele-view-note': makeEl('tele-view-note', 'span'),
    'tele-grid': makeEl('tele-grid', 'div'),
    'tele-msg': makeEl('tele-msg', 'div'),
    'tele-body': makeEl('tele-body', 'div'),
    'tele-badge': makeEl('tele-badge', 'span'),
    'tele-method-notice': makeEl('tele-method-notice', 'div'),
    'tele-stamp': makeEl('tele-stamp', 'p'),
  };
  const doc = {
    _els: els,
    getElementById(id) { return Object.prototype.hasOwnProperty.call(els, id) ? els[id] : null; },
    createElement(tag) {
      const t = String(tag || 'div').toLowerCase();
      const el = makeEl('', t);
      if (t === 'option') { el.value = ''; el.textContent = ''; }
      return el;
    },
    createDocumentFragment() {
      return { _fragment: true, children: [], appendChild(c) { this.children.push(c); return c; } };
    },
  };
  return doc;
}
function makeSandbox(doc, fetchImpl) {
  const fetches = [];
  const f = fetchImpl || function (url) {
    fetches.push(String(url));
    return new Promise(() => {});
  };
  const sb = { document: doc, console, fetch: f, setTimeout, Date, Math, JSON, Object, Array, Number, String, isFinite, Promise };
  vm.createContext(sb);
  vm.runInNewContext(teleJs, sb, { filename: 'tele_ui_13212.js' });
  sb._fetches = fetches;
  return sb;
}

const IDS24 = ['ao_daily', 'nao_daily', 'nao_monthly', 'ea_monthly', 'wp_monthly', 'epnp_monthly',
  'pna_monthly', 'eawr_monthly', 'scand_monthly', 'tnh_monthly', 'poleur_monthly', 'pt_monthly',
  'nino12_weekly', 'nino3_weekly', 'nino34_weekly', 'nino4_weekly', 'soi_monthly',
  'qbo30_monthly', 'qbo50_monthly', 'amo_monthly', 'pna_daily', 'ssw_events', 'nao_cdas_daily', 'ao_monthly'];

function monthlyVals(n, endY, endM) {
  const out = [];
  for (let i = n - 1; i >= 0; i--) {
    const idx = endY * 12 + (endM - 1) - i;
    const y = Math.floor(idx / 12), m = idx % 12;
    const v = Math.sin(i / 4.3) * 2.2;
    out.push([Date.UTC(y, m, 1), Math.round(v * 1000) / 1000]);
  }
  return out;
}
function dailyVals(n, endY, endM, endD) {
  const end = Date.UTC(endY, endM - 1, endD);
  const out = [];
  for (let i = n - 1; i >= 0; i--) {
    const t = end - i * DAY;
    out.push([t, Math.sin(i / 17) * 1.5]);
  }
  return out;
}

// Fixture NAO CDAS-like: 1500 giorni fino al 25/12/2026.
const naoVals = dailyVals(1500, 2026, 12, 25);
naoVals[naoVals.length - 1][1] = 0.5371;

// Fixture NAM/AO CDAS-like: 1000 giorni fino al 25/12/2026 con max/min/ultimo noti
// (stessi valori misurati nel dato reale: 17/09 +2.9289, 12/11 -1.8957, 25/12 +1.0081).
const aoVals = dailyVals(1000, 2026, 12, 25);
const tEnd = Date.UTC(2026, 11, 25);
function idxForDate(y, m, d) { return Math.round((Date.UTC(y, m - 1, d) - aoVals[0][0]) / DAY); }
aoVals[idxForDate(2026, 9, 17)][1] = 2.9289;
aoVals[idxForDate(2026, 11, 12)][1] = -1.8957;
aoVals[aoVals.length - 1][1] = 1.0081;

const pnaVals = monthlyVals(61, 2026, 11);   // 5y, include DJF

const fixtureSeries = IDS24.map((id) => {
  const s = {
    id, label: id, unit: 'standardized index', baseline: 'baseline test',
    source: 'NOAA CPC', license: 'NOAA public domain', last_modified: 'Sat, 05 Dec 2026 04:31:19 GMT',
    values: monthlyVals(30, 2026, 11),
  };
  if (id === 'nao_cdas_daily') { s.values = naoVals; s.last_modified = 'Sun, 27 Dec 2026 13:55:29 GMT'; }
  if (id === 'ao_monthly') { s.values = monthlyVals(300, 2026, 11); }
  if (id === 'ao_daily') { s.values = dailyVals(120, 2026, 12, 27); }
  if (id === 'nao_daily') { s.values = dailyVals(120, 2026, 12, 27); }
  if (id === 'pna_monthly') { s.values = pnaVals; }
  if (id === 'tnh_monthly') {
    s.values = monthlyVals(230, 2026, 2);
    s.last_valid_date = '2026-02-01';
    s.source_status = 'partial_latest_months_missing_in_source';
    s.source_status_note = 'Ultimo valore valido 2026-02; la fonte riporta -99.90 negli ultimi mesi.';
  }
  if (id === 'pt_monthly') {
    s.values = monthlyVals(154, 2026, 9);
    s.last_valid_date = '2026-09-01';
    s.source_status = 'partial_latest_months_missing_in_source';
    s.source_status_note = 'Ultimo valore valido 2026-09.';
  }
  if (id === 'ssw_events') {
    s.kind = 'events'; s.unit = 'eventi'; s.last_modified = '';
    s.events = [
      { ts: Date.UTC(1958, 0, 30), name: 'JAN 1958', date: '30-Jan-58', reanalysis: 'ERA5' },
      { ts: Date.UTC(1999, 11, 1), name: 'DEC 1999', date: '1-Dec-99', reanalysis: 'ERA-40' },
      { ts: Date.UTC(2026, 2, 4), name: 'MAR 2026', date: '4-Mar-26', reanalysis: 'MERRA2' },
    ];
    s.values = s.events.map((e) => [e.ts, 1]);
  }
  return s;
});
const fixtureData = {
  schema_version: 2,
  generated_at: '2026-12-27T22:57:17Z',
  source: 'NOAA CPC + NOAA NCEI', license: 'NOAA public domain — attribution required',
  methodology_notice: {
    effective_from: '2027-02-15',
    statement: 'NOAA CPC ha annunciato un cambio di metodologia con effetto dal 15/2/2027.',
    requires_reverification: true,
  },
  solar_activity: { implemented: false },
  series: fixtureSeries,
};
const aoFixture = {
  schema_version: 1, kind: 'ao_cdas_observed', generated_at: '2026-12-27T22:56:13Z', status: 'ok',
  source: 'NOAA Climate Prediction Center (CPC)', baseline: '1979-2000', unit: 'standardized index',
  label: 'Arctic Oscillation — indice OSSERVATO CDAS a 1000 mb',
  display_name_nam: 'NAM / AO a 1000 hPa — CPC CDAS (osservato)',
  last_observation_date: '2026-12-25', series: aoVals,
  profile_10hpa: { status: 'STORICO_FINO_2026-03-17', null_reason: 'psl_r1_dailyavgs_stale_since_2026-03-17',
    null_reason_text: 'Profilo 10 hPa storico fino al 17/03/2026: la rianalisi PSL non e aggiornata oltre quella data.', label: 'Profilo 17 livelli' },
  note: 'Il Northern Annular Mode (NAM) a 1000 hPa e l Arctic Oscillation CPC.',
  method: 'Proiezione delle anomalie giornaliere (00Z) di geopotenziale a 1000 mb a nord di 20N.',
  source_url: 'https://ftp.cpc.ncep.noaa.gov/cwlinks/norm.daily.ao.cdas.z1000.19500101_current.csv',
};

// ---------- B1) selettore a gruppi ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  const groups = sb.teleGroupedOptions(fixtureSeries, sb.TELE_EXTRA_VIEWS);
  const labels = groups.map((g) => g.label);
  ok('B1: 5 gruppi optgroup attesi, nessun "Altri" (tutte le 24 serie + 3 extra coperte)',
    labels.join('|') === 'Artico / Atlantico|Pacifico / Nord America|ENSO / SOI|Stratosfera|Osservati CDAS e clima',
    labels.join('|'));
  const flat = groups.flatMap((g) => g.items.map((it) => it.value));
  const uniq = new Set(flat);
  ok('B1b: tutte le 24 serie + 3 extra presenti una sola volta (27 voci)',
    flat.length === 27 && uniq.size === 27 &&
    IDS24.every((id) => uniq.has(id)) &&
    ['ao_cdas_observed', 'itcz_itf_position', 'nam_zonwind_10hpa'].every((id) => uniq.has(id)),
    'n=' + flat.length);
  const gStrat = groups.find((g) => g.label === 'Stratosfera');
  const gOss = groups.find((g) => g.label === 'Osservati CDAS e clima');
  ok('B1c: ssw_events/vento 10 hPa in Stratosfera; NAM/AO CDAS e NAO CDAS in Osservati CDAS e clima',
    gStrat.items.some((it) => it.value === 'ssw_events') && gStrat.items.some((it) => it.value === 'nam_zonwind_10hpa') &&
    gOss.items.some((it) => it.value === 'ao_cdas_observed') && gOss.items.some((it) => it.value === 'nao_cdas_daily'));
  // costruzione reale nel DOM finto
  sb.teleState.data = fixtureData;
  sb.teleEnsureIndexOptions();
  const isel = doc._els['tele-index-select'];
  const ogCount = isel.children.filter((c) => c.tag === 'optgroup').length;
  ok('B1d: teleEnsureIndexOptions crea 5 optgroup + placeholder nel select indice',
    isel.children.length === 1 + 5 && isel.children[0].value === '' && ogCount === 5 && isel.getAttribute('data-tele-built') === '1');
}

// ---------- B2) NAM/AO etichette e famiglie ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  ok('B2: etichette NAM/AO 1000 hPa, NAO CDAS, AO mensile e fallback label',
    sb.teleLabel({ id: 'ao_daily' }).name === 'NAM / AO 1000 hPa — giornaliera (GEFS lead 0)' &&
    sb.teleLabel({ id: 'ao_monthly' }).name === 'NAM / AO 1000 hPa — mensile (CPC)' &&
    sb.teleLabel({ id: 'nao_cdas_daily' }).name === 'NAO osservata — giornaliera (CPC CDAS, 500 hPa)' &&
    /GEFS lead 0/.test(sb.teleLabel({ id: 'nao_daily' }).name) &&
    sb.teleLabel({ id: 'sconosciuta', label: 'Label JSON', baseline: 'B' }).name === 'Label JSON' &&
    /NAM/.test(sb.teleLabel({ id: 'ao_daily' }).meaning));
  ok('B2b: TELE_FAMILY: ao_monthly 5y, nao_cdas_daily 12m, ao_daily 12m; extra AO CDAS 120g (default storico), immagini senza finestra',
    sb.teleFamilyWindow({ id: 'ao_monthly' }) === '5y' &&
    sb.teleFamilyWindow({ id: 'nao_cdas_daily' }) === '12m' &&
    sb.teleFamilyWindow({ id: 'ao_daily' }) === '12m' &&
    sb.teleFamilyWindow({ id: 'ssw_events', kind: 'events' }) === 'ssw' &&
    sb.teleExtraFamilyWindow(sb.TELE_EXTRA_VIEWS[0]) === '120g' &&
    sb.TELE_EXTRA_VIEWS[1].window === false && sb.TELE_EXTRA_VIEWS[2].window === false);
}

// ---------- B3) finestre temporali (filtro puro) ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  const c30 = sb.teleFilterVals(naoVals, '30g').length;
  const c90 = sb.teleFilterVals(naoVals, '90g').length;
  const c120 = sb.teleFilterVals(naoVals, '120g').length;
  const c12 = sb.teleFilterVals(naoVals, '12m').length;
  const c5 = sb.teleFilterVals(naoVals, '5y').length;
  const cFull = sb.teleFilterVals(naoVals, 'full').length;
  ok('B3: finestre su 1500 giorni: 30g=30, 90g=90, 120g=120, 12m=366, 5y/full=1500 (prima/dopo il filtro cambia davvero)',
    c30 === 30 && c90 === 90 && c120 === 120 && c12 === 366 && c5 === 1500 && cFull === 1500,
    JSON.stringify({ c30, c90, c120, c12, c5, cFull }));
  sb.teleIndex = 'ao_cdas_observed';
  sb.teleView = 'auto';
  ok('B3b: vista effettiva per NAM/AO CDAS con teleView=auto -> 120g (120 valori, non "full" inerte)',
    sb.teleEffectiveView(null) === '120g' &&
    sb.teleFilterVals(aoVals, sb.teleEffectiveView(null)).length === 120);
  sb.teleView = '30g';
  ok('B3c: teleView manuale 30g -> 30 punti anche per la scheda AO CDAS',
    sb.teleFilterVals(aoVals, sb.teleEffectiveView(null)).length === 30);
  sb.teleView = 'full';
  ok('B3d: teleView full -> 1000 punti (serie intera)',
    sb.teleFilterVals(aoVals, sb.teleEffectiveView(null)).length === 1000);
}

// ---------- B4) renderer unico: tick, aria, date, max/min, tooltip ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  sb.aoState.data = aoFixture;
  sb.teleSetIndex('ao_cdas_observed');
  ok('B4: teleSetIndex(AO CDAS) imposta finestra 120g (default storico, 120 valori) e non full',
    sb.teleIndex === 'ao_cdas_observed' && sb.teleView === '120g');
  const card = sb.aoCardHtml();
  const model = sb.teleVizCharts['x:ao_cdas'];
  ok('B4b: scheda NAM/AO CDAS usa il renderer SVG unico con 120 punti (120g), data-tele-pts e aria con dati',
    card.includes('NAM / AO 1000 hPa — CPC CDAS (osservato)') &&
    card.includes('data-tele-chart="x:ao_cdas"') && card.includes('data-tele-pts="120"') &&
    model && model.vals.length === 120 && model.kind === 'line' &&
    /<svg class="syn-tele-svg" viewBox="0 0 640 234" role="img" tabindex="0"/.test(card) &&
    /aria-label="[^"]*120 valori: ultimo \+1\.01 σ il 25\/12\/2026; massimo \+2\.93 σ il 17\/09\/2026; minimo -1\.90 σ il 12\/11\/2026/.test(card) &&
    /28\/08–25\/12\/2026/.test(card) &&
    /<desc>/.test(card));
  ok('B4c: max/min/ultimo con date visibili nella scheda (17/09/2026, 12/11/2026, 25/12/2026)',
    card.includes('17/09/2026') && card.includes('12/11/2026') && card.includes('25/12/2026') &&
    card.includes('+2.93 σ') && card.includes('-1.90 σ') && card.includes('+1.01 σ'));
  const ticks = (card.match(/data-tele-tick="1"/g) || []).length;
  ok('B4d: tick X sul grafico (>= 4) e zero line tratteggiata',
    ticks >= 4 && /stroke="#64748b" stroke-width="1" stroke-dasharray="4 3"/.test(card));
  // Tick adattivi per le diverse scale: 30g (gg/mm), 12m (mmm yy), full (yyyy)
  const tk30 = sb.teleTickList(Date.UTC(2026, 10, 25), Date.UTC(2026, 11, 25));
  const tk12 = sb.teleTickList(Date.UTC(2025, 11, 25), Date.UTC(2026, 11, 25));
  const tkFull = sb.teleTickList(Date.UTC(1950, 0, 1), Date.UTC(2026, 11, 25));
  ok('B4e: tick adattivi: 30g -> gg/mm, 12m -> mmm aa, full 77 anni -> anni a 4 cifre',
    tk30.length >= 2 && tk30.length <= 7 && tk30.every((t) => /^\d{2}\/\d{2}$/.test(t.label)) &&
    tk12.length >= 2 && tk12.length <= 7 && tk12.every((t) => /^[a-z]{3} \d{2}$/.test(t.label)) &&
    tkFull.length >= 2 && tkFull.length <= 7 && tkFull.every((t) => /^\d{4}$/.test(t.label)),
    JSON.stringify({ t30: tk30.map((t) => t.label), t12: tk12.map((t) => t.label), tfull: tkFull.map((t) => t.label) }));
  ok('B4f: tooltip data+valore per l\'ultimo punto e per il massimo',
    sb.teleVizTipText(model, model.vals.length - 1) === '25/12/2026 · +1.01 σ' &&
    sb.teleVizTipText(model, model.maxI) === '17/09/2026 · +2.93 σ' &&
    sb.teleVizTipText(model, model.minI) === '12/11/2026 · -1.90 σ',
    sb.teleVizTipText(model, model.maxI));
  const gi = sb.teleVizIndexForX(model, model.geo.L);
  const gf = sb.teleVizIndexForX(model, model.geo.W - model.geo.R);
  const gm = sb.teleVizIndexForX(model, (model.geo.L + model.geo.W - model.geo.R) / 2);
  ok('B4g: teleVizIndexForX: bordo sinistro -> 0, bordo destro -> ultimo, centro -> metà serie',
    gi === 0 && gf === model.vals.length - 1 && Math.abs(gm - Math.round((model.vals.length - 1) / 2)) <= 1,
    JSON.stringify({ gi, gf, gm }));
  // teleVizShow su SVG finto: overlay + tooltip
  const nodes = {
    '[data-tele-hover]': { style: {} },
    '[data-tele-cross]': { setAttribute(k, v) { this[k] = v; } },
    '[data-tele-dot]': { setAttribute(k, v) { this[k] = v; } },
    '[data-tele-label]': { textContent: '', setAttribute(k, v) { this[k] = v; } },
  };
  const tip = { textContent: '', style: { display: '' }, offsetWidth: 100, offsetHeight: 20 };
  const svgEl = {
    _attrs: { 'data-tele-chart': 'x:ao_cdas' },
    getAttribute(k) { return this._attrs[k] !== undefined ? this._attrs[k] : null; },
    setAttribute(k, v) { this._attrs[k] = String(v); },
    removeAttribute(k) { delete this._attrs[k]; },
    querySelector(sel) { return nodes[sel] || null; },
    parentNode: { querySelector(sel) { return sel === '[data-tele-tip]' ? tip : null; } },
    getBoundingClientRect() { return { left: 0, top: 0, width: 640, height: 234 }; },
  };
  sb.teleVizPointer({ clientX: 640 - 14, clientY: 100 }, svgEl);
  ok('B4h: pointer sul bordo destro -> overlay visibile, cross x2 valorizzato, tooltip = ultimo dato',
    nodes['[data-tele-hover]'].style.display === '' && typeof nodes['[data-tele-cross]'].x2 === 'string' &&
    tip.style.display === 'block' && tip.textContent === '25/12/2026 · +1.01 σ' &&
    svgEl._attrs['data-tele-active'] === String(model.vals.length - 1),
    tip.textContent);
  sb.teleVizKey({ key: 'Home', preventDefault() {} }, svgEl);
  const t0 = tip.textContent;
  sb.teleVizKey({ key: 'ArrowRight', preventDefault() {} }, svgEl);
  const t1 = tip.textContent;
  sb.teleVizKey({ key: 'Escape', preventDefault() {} }, svgEl);
  ok('B4i: tastiera: Home -> primo dato, ArrowRight -> secondo, Esc -> overlay nascosto e pin rimosso',
    t0 === sb.teleVizTipText(model, 0) && t1 === sb.teleVizTipText(model, 1) &&
    nodes['[data-tele-hover]'].style.display === 'none' && tip.style.display === 'none' &&
    svgEl._attrs['data-tele-pin'] === undefined, t0 + ' / ' + t1);
  sb.teleVizShow(svgEl, model.maxI);
  const shown = tip.style.display === 'block' && tip.textContent === '17/09/2026 · +2.93 σ';
  sb.teleVizLeave(svgEl);
  ok('B4j: teleVizShow mostra il dato scelto; leave senza pin nasconde l\'overlay',
    shown && tip.style.display === 'none' && svgEl._attrs['data-tele-pin'] === undefined);
}

// ---------- B5) finestre che cambiano il grafico via teleRenderPanel ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  sb.aoState.data = aoFixture;
  sb.teleIndex = 'nao_cdas_daily';
  sb.teleView = 'auto';
  sb.teleRenderPanel();
  const n12 = sb.teleVizCharts['s:nao_cdas_daily'].vals.length;
  const html12 = doc._els['tele-grid'].innerHTML;
  sb.teleSetView('full');
  const nFull = sb.teleVizCharts['s:nao_cdas_daily'].vals.length;
  const htmlFull = doc._els['tele-grid'].innerHTML;
  sb.teleSetView('30g');
  const n30 = sb.teleVizCharts['s:nao_cdas_daily'].vals.length;
  sb.teleSetView('90g');
  const n90 = sb.teleVizCharts['s:nao_cdas_daily'].vals.length;
  ok('B5: selettore finestra su nao_cdas_daily: 12m=366 -> full=1500 -> 30g=30 -> 90g=90; DOM aggiornato (data-tele-pts)',
    n12 === 366 && nFull === 1500 && n30 === 30 && n90 === 90 &&
    html12.includes('data-tele-pts="366"') && htmlFull.includes('data-tele-pts="1500"') &&
    doc._els['tele-view-select'].value === '90g' &&
    doc._els['tele-view-note'].textContent.includes('90 giorni'),
    JSON.stringify({ n12, nFull, n30, n90 }));
  ok('B5b: scheda NAO CDAS etichettata e con ultimo dato datato 25/12/2026 + file sorgente distinto',
    html12.includes('NAO osservata — giornaliera (CPC CDAS, 500 hPa)') &&
    /<b>ultimo dato<\/b> 25\/12\/2026/.test(html12) &&
    /<b>file sorgente aggiornato<\/b> 2026-12-27 13:55Z/.test(html12) &&
    !/ultimo aggiornamento/.test(html12));

  // AO mensile: default 5y (61 mesi su 300), full 300, granularita' mese nei tick/tooltip
  sb.teleSetIndex('ao_monthly');
  ok('B5c: teleSetIndex(ao_monthly) -> finestra default 5y e 61 punti; full -> 300; 12m -> tick mmm aa; tooltip MM/YYYY',
    sb.teleView === '5y' && sb.teleVizCharts['s:ao_monthly'].vals.length === 61 &&
    (() => {
      sb.teleSetView('full');
      const mm = sb.teleVizCharts['s:ao_monthly'];
      const fullOk = mm.vals.length === 300 &&
        mm.geo !== undefined &&
        /^\d{4}$/.test(sb.teleTickList(mm.geo.minX, mm.geo.maxX)[0].label) &&
        /^\d{2}\/\d{4} · [+-]?\d+\.\d\d σ$/.test(sb.teleVizTipText(mm, mm.vals.length - 1));
      sb.teleSetView('12m');
      const m12 = sb.teleVizCharts['s:ao_monthly'];
      const t12 = sb.teleTickList(m12.geo.minX, m12.geo.maxX);
      return fullOk && m12.vals.length === 13 && t12.length >= 2 && t12.length <= 7 &&
        t12.every((t) => /^[a-z]{3} \d{2}$/.test(t.label));
    })());

  // Scheda AO CDAS osservato: 120g (default) -> 12m -> full -> 30g (una volta il selettore era inerte)
  sb.teleSetIndex('ao_cdas_observed');
  sb.teleRenderPanel();
  const ao120 = sb.teleVizCharts['x:ao_cdas'].vals.length;
  sb.teleSetView('12m');
  const ao12m = sb.teleVizCharts['x:ao_cdas'].vals.length;
  sb.teleSetView('full');
  const aoFull = sb.teleVizCharts['x:ao_cdas'].vals.length;
  sb.teleSetView('30g');
  const ao30 = sb.teleVizCharts['x:ao_cdas'].vals.length;
  ok('B5d: scheda NAM/AO CDAS: 120g=120 -> 12m=366 -> full=1000 -> 30g=30 (selettore funzionante, prima 120 fissi)',
    ao120 === 120 && ao12m === 366 && aoFull === 1000 && ao30 === 30,
    JSON.stringify({ ao120, ao12m, aoFull, ao30 }));
  sb.teleSetView('full');
  const aoHtmlFull = doc._els['tele-grid'].innerHTML;
  ok('B5e: scheda NAM/AO CDAS full: 1000 valori, periodo 01/04–25/12/2026 o pluriennale, nota NAM 10 hPa leggibile (non slug)',
    aoHtmlFull.includes('data-tele-pts="1000"') &&
    aoHtmlFull.includes('Profilo 10 hPa storico fino al 17/03/2026') &&
    !aoHtmlFull.includes('psl_r1_dailyavgs_stale_since_2026-03-17') &&
    /NON e' il NAM stratosferico a 10 hPa/.test(aoHtmlFull));
}

// ---------- B6) ultimo dato vs file sorgente (TNH/PT parziali, SSW) ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  const tnh = fixtureSeries.find((s) => s.id === 'tnh_monthly');
  const st = sb.teleStamp(tnh);
  ok('B6: TNH: ultimo dato 01/02/2026, file sorgente 2026-12-05 04:31Z, serie parziale con nota, niente "ultimo aggiornamento"',
    /<b>ultimo dato<\/b> 01\/02\/2026/.test(st) &&
    /<b>file sorgente aggiornato<\/b> 2026-12-05 04:31Z/.test(st) &&
    /serie parziale: Ultimo valore valido 2026-02/.test(st) &&
    !/ultimo aggiornamento/.test(st), st.slice(0, 200));
  const pt = fixtureSeries.find((s) => s.id === 'pt_monthly');
  const stPt = sb.teleStamp(pt);
  ok('B6b: PT: ultimo dato 01/09/2026 e serie parziale',
    /<b>ultimo dato<\/b> 01\/09\/2026/.test(stPt) && /serie parziale/.test(stPt));
  const ssw = fixtureSeries.find((s) => s.id === 'ssw_events');
  const stSsw = sb.teleStamp(ssw);
  ok('B6c: SSW senza last_modified -> "non dichiarato dalla fonte", ultimo dato = 04/03/2026 (dai valori)',
    /<b>ultimo dato<\/b> 04\/03\/2026/.test(stSsw) && /file sorgente aggiornato<\/b> non dichiarato dalla fonte/.test(stSsw));
}

// ---------- B7) PNA: legenda DJF dentro il grafico + rombi gialli ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  sb.teleIndex = 'pna_monthly';
  sb.teleView = '5y';
  sb.teleRenderPanel();
  const h = doc._els['tele-grid'].innerHTML;
  const iLeg = h.indexOf('class="syn-tele-legend"');
  const iRange = h.indexOf('class="syn-tele-range"');
  const iCap = h.indexOf('class="syn-tele-cap"');
  ok('B7: PNA: legenda DJF nel blocco grafico (tra riga Periodo e didascalia), con media DJF e conteggio punti',
    iLeg > iRange && iLeg > 0 && iLeg < iCap &&
    /DJF \(dic-feb\): \d+ punti evidenziati \(rombo giallo\) · media DJF [+-]?\d+\.\d\d σ/.test(h) &&
    /<polygon points="/.test(h) && /fill="#fbbf24"/.test(h));
}

// ---------- B8) avviso metodologia CPC ---- ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  sb.teleIndex = 'qbo30_monthly';
  sb.teleRenderPanel();
  const n = doc._els['tele-method-notice'];
  ok('B8: methodology_notice mostrato in UI (15/02/2027 + statement + richiesta di riverifica)',
    n.hidden === false && /cambio di metodologia dal 15\/02\/2027/.test(n.textContent) &&
    /NOAA CPC ha annunciato un cambio di metodologia/.test(n.textContent) &&
    /riverificare/.test(n.textContent), n.textContent.slice(0, 120));
  const d2 = JSON.parse(JSON.stringify(fixtureData));
  delete d2.methodology_notice;
  sb.teleState.data = d2;
  sb.teleRenderPanel();
  ok('B8b: senza methodology_notice l\'avviso resta nascosto', n.hidden === true && n.textContent === '');
}

// ---------- B9) caricamento lazy di ao_cdas.json ----------
{
  const doc = makeDocument();
  const calls = [];
  let resolveJson;
  const fetchImpl = (url) => {
    calls.push(String(url));
    if (String(url) === 'data/climate/ao_cdas.json') {
      return Promise.resolve({ ok: true, json: () => Promise.resolve(aoFixture) });
    }
    return new Promise(() => {});
  };
  const sb = makeSandbox(doc, fetchImpl);
  sb.teleState.data = fixtureData;
  sb.teleIndex = 'qbo30_monthly';
  sb.teleRenderPanel();
  const before = calls.length;
  ok('B9: all\'apertura/rendering di una serie normale NESSUNA fetch di ao_cdas.json',
    before === 0 && sb.aoState.promise === null);
  sb.teleSetIndex('ao_cdas_observed');
  // teleSetIndex chiama teleRenderPanel -> al primo render avvia aoEnsureLoaded
  await new Promise((r) => setTimeout(r, 10));
  ok('B9b: scegliendo NAM/AO CDAS parte UNA sola fetch di data/climate/ao_cdas.json e il render successivo mostra il grafico',
    calls.filter((u) => u === 'data/climate/ao_cdas.json').length === 1 &&
    sb.aoState.data === aoFixture && !!sb.teleVizCharts['x:ao_cdas'] &&
    doc._els['tele-grid'].innerHTML.includes('data-tele-pts="120"'),
    JSON.stringify({ calls, has: !!sb.teleVizCharts['x:ao_cdas'] }));
}

// ---------- B10) immagini di contesto: stagione, data richiesta, link, onerror, finestra disattivata ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  sb.aoState.data = aoFixture;
  sb.teleIndex = 'itcz_itf_position';
  sb.teleRenderPanel();
  const h = doc._els['tele-grid'].innerHTML;
  ok('B10: ITCZ: didascalia con data di caricamento dichiarata, link fonte, onerror, selettore finestra disattivato',
    h.includes('Posizione ITCZ/ITF') &&
    h.includes('data del frame non esposta dalla fonte') &&
    /immagine richiesta il \d{2}\/\d{2}\/\d{4} \d{2}:\d{2} UTC/.test(h) &&
    h.includes('https://www.cpc.ncep.noaa.gov/products/international/itf/') &&
    h.includes('onerror="teleCtxImgError(this)"') &&
    doc._els['tele-view-select'].disabled === true &&
    /non si applica/.test(doc._els['tele-view-note'].textContent));
  sb.teleSetIndex('nam_zonwind_10hpa');
  const h2 = doc._els['tele-grid'].innerHTML;
  ok('B10b: vento 10 hPa: stagione nell\'URL e nel titolo, nota che NON e il NAM 10 hPa',
    /U_10mb_60N_\d{4}-\d{4}\.png/.test(h2) &&
    /Vento zonale 60&deg;N · 10 hPa — stagione \d{4}-\d{4}/.test(h2) &&
    h2.includes('NON è il NAM stratosferico a 10 hPa'));
  sb.teleSetIndex('qbo30_monthly');
  ok('B10c: tornando a una serie il selettore finestra e riabilitato con la finestra di famiglia (5y)',
    doc._els['tele-view-select'].disabled === false && sb.teleView === '5y');
}

// ---------- B11) teleChart serie standard: aria, tick, range, stamp ----------
{
  const doc = makeDocument();
  const sb = makeSandbox(doc);
  sb.teleState.data = fixtureData;
  sb.teleIndex = 'qbo30_monthly';
  sb.teleView = '5y';
  sb.teleRenderPanel();
  const h = doc._els['tele-grid'].innerHTML;
  const m = sb.teleVizCharts['s:qbo30_monthly'];
  ok('B11: serie standard: SVG unico con tick, aria-label con ultimo/max/min datati, desc, riga Periodo, stamp ultimo dato',
    m && m.vals.length === 30 && // 30 mesi fixture < 5y
    /aria-label="[^"]*valori: ultimo [+-]?\d+\.\d\d σ il \d{2}\/\d{4}; massimo .*; minimo /.test(h) &&
    /data-tele-tick="1"/.test(h) &&
    /<b>Periodo<\/b> \d{2}\/\d{4}–\d{2}\/\d{4}/.test(h) &&
    /<b>ultimo<\/b> [+-]?\d+\.\d\d σ il \d{2}\/\d{4}/.test(h) &&
    /<b>max<\/b> .* il \d{2}\/\d{4}/.test(h) &&
    /<b>file sorgente aggiornato<\/b> 2026-12-05 04:31Z/.test(h));
  // timeline SSW: tick anni, tooltip, aria, range
  sb.teleSetIndex('ssw_events');
  const evHtml = doc._els['tele-grid'].innerHTML;
  const evModel = sb.teleVizCharts['ev:ssw_events'];
  ok('B11b: timeline SSW: tick anni, aria con periodo, range ultimo evento, tooltip evento data+nome',
    evModel && evModel.kind === 'events' && evModel.events.length === 3 &&
    /data-tele-chart="ev:ssw_events"/.test(evHtml) &&
    /data-tele-tick="1"[^>]*>\d{4}</.test(evHtml) &&
    evHtml.includes('<b>ultimo evento</b> 04/03/2026') &&
    sb.teleVizTipText(evModel, 2) === '04/03/2026 · MAR 2026 · MERRA2', sb.teleVizTipText(evModel, 2));
}

console.log('\nRESULT: ' + (failures === 0 ? 'PASS' : 'FAIL') + ' (' + failures + ' errori)');
process.exit(failures === 0 ? 0 : 1);
