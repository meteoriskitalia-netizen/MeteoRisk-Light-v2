#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - MOBILE P0/P1 + G1/G2/G9 + INDICI ONESTI + FASE NEVE.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = appPath();
const src = fs.readFileSync(HTML_PATH, 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
const mare = fs.readFileSync(path.join(ROOT, 'mare', 'index.html'), 'utf8');
const simple = fs.readFileSync(path.join(ROOT, 'simple', 'index.html'), 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 420) : ''}`);
  if (!cond) failures++;
}

function grabFunction(name) {
  const start = src.indexOf('    function ' + name + '(');
  if (start < 0) return '';
  let i = src.indexOf('{', start), depth = 0, j = i;
  for (; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) { j++; break; } }
  }
  return src.slice(start, j);
}
function grabBlock(begin, end) {
  const i = src.indexOf(begin);
  const j = src.indexOf(end, i);
  return (i >= 0 && j > i) ? src.slice(i + begin.length, j) : '';
}

// ------------------------------------------------------------------ A. RELEASE
console.log('A. RELEASE 1.3.2.36 (BUILD 299)');
{
  const APP_VER = appVersion();
  ok('A1: versione attiva 1.3.2.36 BUILD 299 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.36' && appHtmlName() === 'mri-light-1.3.2.36.html' &&
    src.includes("const APP_VERSION = '1.3.2.36';") &&
    /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.36\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=299\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.36 BUILD=299/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.36', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src));
  ok('A2: sw.js CACHE_NAME mri-1.3.2.36; html 1.3.2.36 presente, 1.3.2.35 rimosso; storico 1.3.2.35 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.35';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.36.html')) && !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.35.html')) &&
    /VERSION=1\.3\.2\.35\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=298/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.35', date: '2026-12-30', changes: \[/.test(src));
  ok('A3: html LF, nessun BOM; mare/simple LF', !src.includes('\r') && !src.startsWith('\ufeff') && !mare.includes('\r') && !simple.includes('\r'));
}

// ------------------------------------------------------------------ B. MOBILE P0/P1
console.log('\nB. MOBILE P0/P1 (statico)');
{
  ok('B1 Mare P0: coast-top/wms-top minmax(0,1fr) (anche media <=860) e method-table-scroll overflow-x auto; tabelle method dentro scroller',
    /\.coast-top,\.wms-top\{grid-template-columns:minmax\(0,1fr\) minmax\(0,1fr\)\}/.test(mare) &&
    /@media \(max-width:860px\)\{\.coast-top,\.wms-top\{grid-template-columns:minmax\(0,1fr\)\}\}/.test(mare) &&
    /\.method-table-scroll\{overflow-x:auto;max-width:100%/.test(mare) &&
    (mare.match(/<div class="method-table-scroll"><table>/g) || []).length === 2);
  ok('B1 Mare P1: touch 44 (button/select/summary/input range/checkbox .chk 44/leaflet zoom 44), dt/.k 11px e contrasto, skip/back 44',
    /button,\.btn,\.back,\.tab,select,summary\{min-height:44px\}/.test(mare) &&
    /\.chk input\{position:absolute;left:0;top:0;width:44px;height:44px/.test(mare) &&
    /\.ev-grid dt\{font-size:11px;color:var\(--muted\)\}/.test(mare) &&
    /\.leaflet-control-zoom a\{width:44px!important;height:44px!important/.test(mare) &&
    /button\.btn-link\{display:inline-flex;align-items:center;padding:0 2px;min-height:44px\}/.test(mare));
  ok('B2 Simple P1: skip-link + <main id="main">, focus-visible, geo-input 44px/16px, select 44px, footer 11px, attribuzione scura',
    /<a class="skip" href="#main">Salta al contenuto<\/a>/.test(simple) &&
    /<main id="main">/.test(simple) && /<\/main>\s*\n\s*<footer class="site-footer">/.test(simple) &&
    /:focus-visible\{outline:2px solid #60a5fa/.test(simple) &&
    /#geo-input\{height:44px;min-height:44px;font-size:16px\}/.test(simple) &&
    /#geo-me\{height:44px;min-height:44px/.test(simple) &&
    /\.controls select\{min-height:44px/.test(simple) &&
    /\.site-footer\{font-size:11px;color:var\(--muted\)\}/.test(simple) &&
    /\.leaflet-control-attribution a\{color:#0b4f6b!important\}/.test(simple));
  ok('B3 Pro P1: ui-fix-1-3-2-28 con touch 44, testo 11, contrasto (footer 94a3b8, model-tag, bg-mod-high scuro), badge stale nascosto su mobile, skip-link + role=main',
    /<style id="ui-fix-1-3-2-28">/.test(src) &&
    /\.toolbar \.tool-btn, \.day-btn,[\s\S]{0,900}\{\s*min-height: 44px; \}/.test(src) &&
    /#help-btn, \.intro-close \{ min-width: 44px; \}/.test(src) &&
    /#app-footer \{ color: #94a3b8 !important; \}/.test(src) &&
    /\.model-tag\.tag-gfs \{ background: #166534 !important; color: #fff !important; \}/.test(src) &&
    /\.bg-mod-high \{ color: #0b1220 !important; \}/.test(src) &&
    /@media \(max-width: 767px\) \{[\s\S]{0,400}#stale-badge \{ display: none !important; \}/.test(src) &&
    /#stale-badge \{ display: none !important; \}[\s\S]{0,1200}\.legend-help > summary \{ width: 44px !important; height: 44px !important; \}/.test(src) &&
    /<a class="skip" href="#main-content">Salta al contenuto<\/a>/.test(src) &&
    /<div class="container" id="main-content" role="main">/.test(src));
  ok('B4 Pro: font 11 su footer/legend/model-tag/ECMWF vs GFS; N/D contrasto; attribuzione Leaflet 44px e colore chiaro',
    /#app-footer \{ font-size: 11px !important; \}/.test(src) &&
    /<span style="font-size:11px; color:#94a3b8;">ECMWF vs GFS<\/span>/.test(src) &&
    /<td style="color:#94a3b8;">N\/D<\/td>/.test(src) &&
    /\.leaflet-control-attribution a \{ color: #7dd3fc !important; display: inline-flex; align-items: center; min-height: 44px;/.test(src));
}

// ------------------------------------------------------------------ C. G1/G9
console.log('\nC. G1/G9 AFFIDABILITA DEL DATO');
{
  // Fix race Pages 2026-12-30: la lista di copia vive nello script canonico
  // scripts/deploy/build_pages_site.sh; i 4 workflow lo invocano nel job
  // serializzato (pages-deploy-2) dopo il checkout di main.
  const wfs = ['deploy-pages.yml', 'radar-engine.yml', 'update-weather-data.yml', 'nowcast-frame.yml'];
  const missing = [];
  const bs = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');
  if (!bs.includes('cp docs/DATA_RELIABILITY_STATUS.json _site/data/latest/data_reliability.json')) missing.push('script:rel');
  if (!bs.includes('cp docs/DATA_SOURCE_STATUS.json _site/data/latest/data_source_status.json')) missing.push('script:src');
  for (const w of wfs) {
    const t = fs.readFileSync(path.join(ROOT, '.github', 'workflows', w), 'utf8');
    if (!t.includes('bash scripts/deploy/build_pages_site.sh')) missing.push(w + ':script');
  }
  ok('C1: 4 workflow di deploy eseguono lo script canonico che copia i JSON affidabilita in _site/data/latest (data_reliability.json + data_source_status.json)', missing.length === 0, JSON.stringify(missing));
  ok('C2: markup sezione #data-reliability-section + #data-reliability-live nel pannello Fonti; lazy load in toggleSourcesPanel; URL data/latest/data_reliability.json',
    /<div class="fl-section" id="data-reliability-section">/.test(src) &&
    /id="data-reliability-live"/.test(src) &&
    /if \(typeof dataRelEnsureLoaded === 'function'\) dataRelEnsureLoaded\(\);/.test(src) &&
    /var DATA_REL_URL = 'data\/latest\/data_reliability\.json';/.test(src) &&
    /var DATA_REL_SCHEMA = 'meteorisk\.data_reliability_status\/1';/.test(src) &&
    /var DATA_REL_STALE_H = 6;/.test(src));
  const block = grabBlock('//#pure# BEGIN dataReliability', '//#pure# END dataReliability');
  const ctx = { console, Math, JSON, String, Number, Date, isFinite, isNaN, Array, Object };
  vm.createContext(ctx);
  vm.runInContext('var DATA_REL_STALE_H = 6;\n' + block, ctx);
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'DATA_RELIABILITY_STATUS.json'), 'utf8'));
  ok('C3: palette affidabilita dedicata (5 livelli blu->viola->grigio, nessun verde) coerente col JSON',
    ctx.DATA_REL_LEVELS['OTTIMA'].color === '#1B4F72' && ctx.DATA_REL_LEVELS['BUONA'].color === '#2E86C1' &&
    ctx.DATA_REL_LEVELS['LIMITATA'].color === '#7FB3D5' && ctx.DATA_REL_LEVELS['INSUFFICIENTE'].color === '#6C3483' &&
    ctx.DATA_REL_LEVELS['NON DISPONIBILE'].color === '#6E6E6E' && doc.palette.green_used === false &&
    !/22c55e|16a34a|green/i.test(JSON.stringify(ctx.DATA_REL_LEVELS)));
  const evalMs = Date.parse(doc.evaluated_at);
  const htmlFresh = ctx.dataRelBuildHtml(doc, evalMs + 3600000);
  const htmlStale = ctx.dataRelBuildHtml(doc, evalMs + 7 * 3600000);
  const rows = (htmlFresh.match(/class="rel-src"/g) || []).length;
  ok('C4: buildHtml: 19 righe sorgente con livello + motivo + ultimo aggiornamento + fonte + limiti + controlli + disclaimer + evaluated_at',
    rows === 19 && doc.sources.length === 19 &&
    htmlFresh.includes('data-source="forecast_openmeteo"') && /Motivo:/.test(htmlFresh) && /Ultimo aggiornamento:/.test(htmlFresh) &&
    /Fonte:/.test(htmlFresh) && /Limiti \(/.test(htmlFresh) && /Controlli QC:/.test(htmlFresh) &&
    htmlFresh.includes(ctx.dataRelEsc(doc.disclaimer).slice(0, 80)) && htmlFresh.includes(doc.evaluated_at) &&
    htmlFresh.includes(doc.summary.sources_total + '</b>'), JSON.stringify({ rows, s: doc.sources.length, disc: htmlFresh.includes(ctx.dataRelEsc(doc.disclaimer).slice(0, 80)) }));
  ok('C5: G9: evaluated_at visibile; fotografia vecchia (>6 h) segnalata solo quando vecchia',
    !htmlFresh.includes('fotografia vecchia') && htmlStale.includes('fotografia vecchia') && /data-stale="1"/.test(htmlStale));
  ok('C6: documento assente -> messaggio onesto senza valori inventati',
    /non disponibile/.test(ctx.dataRelBuildHtml(null, evalMs)) && /Nessun valore mostrato/.test(ctx.dataRelBuildHtml({}, evalMs)));
}

// ------------------------------------------------------------------ D. G2 banner
console.log('\nD. G2 SOGLIE UNIFICATE + METEO NEL BANNER (VM MRIStale)');
{
  const i0 = src.indexOf('const THRESHOLDS_MIN = {');
  const i1 = src.indexOf('async function bootstrapFetch()');
  const mod = src.slice(i0, i1);
  function makeEl(id, attrs = {}) {
    return {
      id, style: {}, hidden: true, textContent: '', innerHTML: '', title: '', attrs: { ...attrs },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
      removeAttribute(k) { delete this.attrs[k]; },
      appendChild() { }, insertBefore() { }
    };
  }
  function mk(nowMs) {
    const els = { 'stale-banner': makeEl('stale-banner'), 'stale-chip': makeEl('stale-chip'), 'nowcast-client-badge': makeEl('nowcast-client-badge', { 'data-state': 'off' }) };
    const body = { children: [], appendChild(el) { this.children.push(el); els[el.id] = el; } };
    const card = { parentNode: { insertBefore() { } } };
    const document = { body, getElementById(id) { return els[id] || null; }, createElement() { return makeEl(''); },
      querySelector(sel) { return sel === '.map-card' ? card : null; }, addEventListener() { } };
    const ctx = { document, window: { nowcastClient: null }, console, Date, Map, Math, isFinite, isNaN, parseFloat, String, Number, JSON, NOW: nowMs, _els: els };
    vm.createContext(ctx);
    vm.runInContext('Date.now = function(){ return NOW; };', ctx);
    vm.runInContext(mod, ctx);
    return ctx;
  }
  {
    const NOW = Date.parse('2026-12-30T12:00:00Z');
    const c = mk(NOW);
    ok('D1: soglia radar unica chip/banner = 45 min (THRESHOLDS_MIN e BANNER_THRESHOLDS_MIN)',
      vm.runInContext('THRESHOLDS_MIN.radar === 45 && BANNER_THRESHOLDS_MIN.radar === 45', c));
    vm.runInContext("track('radar','2026-12-30T11:20:00Z','Radar DPC'); track('nowcast','2026-12-30T11:55:00Z','Nowcast'); track('meteo','2026-12-30T11:55:00Z','Dataset meteo');", c);
    const chip = c._els['stale-chip'];
    ok('D2: radar fermo 40 min (tra 20 e 45) -> banner hidden e chip non oltre soglia (nessun allarme doppio)',
      c._els['stale-banner'].hidden === true && c._els['stale-banner'].textContent === '' && /aggiornato 40 min fa/.test(chip.textContent) && !/ef4444|f59e0b/.test(chip.style.cssText || ''));
  }
  {
    const NOW = Date.parse('2026-12-30T12:00:00Z');
    const c = mk(NOW);
    vm.runInContext("track('radar','2026-12-30T11:55:00Z','Radar DPC'); track('nowcast','2026-12-30T11:55:00Z','Nowcast'); track('meteo','2026-12-29T04:00:00Z','Dataset meteo');", c);
    const b = c._els['stale-banner'];
    ok('D3: solo meteo fermo 32 h -> banner visibile ROSSO con testo meteo e orario UTC',
      b.hidden === false && b.getAttribute('data-level') === 'red' &&
      /^Dataset meteo fermo alle 04:00 UTC \(32 h fa\) \u2014 previsioni non aggiornate\.$/.test(b.textContent), b.textContent);
  }
  {
    const NOW = Date.parse('2026-12-30T12:00:00Z');
    const c = mk(NOW);
    vm.runInContext("track('radar','2026-12-30T11:05:00Z','Radar DPC'); track('nowcast','2026-12-30T11:55:00Z','Nowcast'); track('meteo','2026-12-29T04:00:00Z','Dataset meteo');", c);
    const b = c._els['stale-banner'];
    ok('D4: radar fermo 55 min (ambra) + meteo fermo 32 h (rosso) -> livello rosso e entrambi i testi',
      b.hidden === false && b.getAttribute('data-level') === 'red' &&
      /Dati radar fermi alle 11:05 UTC \(55 min fa\)/.test(b.textContent) && /Dataset meteo fermo alle 04:00 UTC/.test(b.textContent), b.textContent);
  }
  {
    const NOW = Date.parse('2026-12-30T12:00:00Z');
    const c = mk(NOW);
    vm.runInContext("track('radar','2026-12-30T11:50:00Z','Radar DPC'); track('nowcast','2026-12-30T11:55:00Z','Nowcast'); track('meteo','2026-12-30T11:55:00Z','Dataset meteo');", c);
    ok('D5: tutto fresco (radar 10, nowcast 5, meteo 5) -> nessun banner, nessun data-level',
      c._els['stale-banner'].hidden === true && c._els['stale-banner'].textContent === '' && c._els['stale-banner'].getAttribute('data-level') === null);
  }
}

// ------------------------------------------------------------------ E. INDICI ONESTI
console.log('\nE. INDICI ONESTI (etichette, gate, filtri)');
{
  ok('E1: etichette e note in HTML (BRN proxy, livelli fissi, SWEAT senza gate 15 kt, EHI null, Heat Index null <27, MWPI null <600, SHIP differenza, STP non consumato, PWAT ECMWF)',
    src.includes('BRN proxy (shear 10 m-500 hPa, non 0-6 km)') &&
    src.includes('nessun gate 15 kt applicato (dichiarato)') &&
    src.includes('nessun gate sui 15 nodi applicato') &&
    /Gate CAPE&#8805;100 e SRH&#8805;20: sotto soglia il valore &egrave; <b>null \(n\.d\.\)<\/b>, non 0/.test(src) &&
    /Heat Index: sotto 27 &deg;C la formula non &egrave; valida e il valore &egrave; <b>null \(n\.d\.\)<\/b>/.test(src) &&
    /Gate CAPE&#8805;600: sotto soglia MWPI &egrave; <b>null \(n\.d\.\)<\/b>, non 0/.test(src) &&
    src.includes('Differenza dichiarata rispetto a <code>environment.py</code>') &&
    src.includes('STP (variante locale)') && src.includes('NON consumato') &&
    src.includes('Su ECMWF IFS il PWAT fornito coincide con best_match (non indipendente)') &&
    /heights?|livelli sotto il suolo|<b>filtrati<\/b>/.test(src) &&
    /(Deep-layer shear \(in uso: proxy 10 m-500 hPa, NON 0-6 km AGL\)|SRH \(in uso: integrale discreto 10 m-700 hPa, proxy\))/.test(src) &&
    src.includes('pressure_level_below_ground') &&
    src.includes('shear proxy 10 m-500 hPa'));
  ok('E2: fogScoreC definita una sola volta; ensThetaE su Magnus 17.67/243.5 (delega indiciThetaE850); SHIP commento >1.0',
    (src.match(/function fogScoreC\(dpd, windKmh, rh\)/g) || []).length === 1 &&
    /function ensThetaE\(T, RH\) \{[\s\S]{0,600}17\.67 \* T \/ \(243\.5 \+ T\)/.test(src) &&
    /typeof indiciThetaE850 === 'function'/.test(src) &&
    !/SHIP > 0\.8/.test(src) && /SHIP > 1\.0/.test(src));
  // VM: EHI null sotto gate, Heat Index null < 27
  const ctx2 = { Math, isFinite, Number, String, JSON };
  vm.createContext(ctx2);
  vm.runInContext(grabFunction('computeEHI') + '\n' + grabFunction('calcHeatIndex'), ctx2);
  ok('E3: computeEHI null sotto gate (CAPE<100 o SRH<20), valore sopra; calcHeatIndex null sotto 27 C, valore a 30/60',
    ctx2.computeEHI(50, 100) === null && ctx2.computeEHI(500, 10) === null && ctx2.computeEHI(null, 100) === null &&
    Math.abs(ctx2.computeEHI(1500, 150) - 1.5) < 1e-9 &&
    ctx2.calcHeatIndex(20, 60) === null && ctx2.calcHeatIndex(26.9, 60) === null && ctx2.calcHeatIndex(30, 60) > 30);
  // VM: blocco indiciSperimentali (filtro sotto suolo + label BRN)
  const pure = grabBlock('//#pure# BEGIN indiciSperimentali', '//#pure# END indiciSperimentali');
  const ctx3 = { Math, isFinite, isNaN, Number, String, JSON, console };
  vm.createContext(ctx3);
  vm.runInContext(pure, ctx3);
  const baseH = { temperature_2m: [10], dew_point_2m: [8], relative_humidity_2m: [85], windspeed_10m: [10], winddirection_10m: [200],
    temperature_850hPa: [5], dew_point_850hPa: [3], relative_humidity_850hPa: [80], temperature_700hPa: [0], dew_point_700hPa: [-5],
    relative_humidity_700hPa: [60], temperature_500hPa: [-18], wind_speed_850hPa: [30], wind_direction_850hPa: [220],
    wind_speed_500hPa: [50], wind_direction_500hPa: [240], geopotential_height_850hPa: [1500], geopotential_height_700hPa: [3000],
    geopotential_height_500hPa: [5600], cape: [1200], total_column_integrated_water_vapour: [28], precipitation: [0] };
  const rFlat = ctx3.computeIndiciSperimentali(baseH, 0, { model: 'best_match', elevation: 100 });
  const rHigh = ctx3.computeIndiciSperimentali(baseH, 0, { model: 'best_match', elevation: 3200 });
  const rVeryHigh = ctx3.computeIndiciSperimentali(baseH, 0, { model: 'best_match', elevation: 6000 });
  ok('E4: BRN label "BRN proxy (shear 10 m-500 hPa, non 0-6 km)" e valore calcolato a quota 100 m',
    rFlat.by_id.brn.label === 'BRN proxy (shear 10 m-500 hPa, non 0-6 km)' && rFlat.by_id.brn.value > 0 &&
    /NON 0-6 km/.test(rFlat.by_id.brn.thresholds));
  ok('E5: filtro livelli sotto suolo: quota 3200 m esclude 850 e 700 hPa (K/TT/theta-e/lapse null con pressure_level_below_ground; 500 hPa resta e BRN calcola); quota 6000 m -> BRN null con pressure_level_below_ground',
    rHigh.by_id.k_index.value === null && rHigh.by_id.k_index.null_reason === 'pressure_level_below_ground' &&
    rHigh.by_id.total_totals.null_reason === 'pressure_level_below_ground' &&
    rHigh.by_id.theta_e_850.null_reason === 'pressure_level_below_ground' &&
    rHigh.by_id.lapse_850_700.null_reason === 'pressure_level_below_ground' &&
    rHigh.by_id.lapse_700_500.null_reason === 'pressure_level_below_ground' &&
    rHigh.by_id.brn.value > 0 && rHigh.by_id.brn.null_reason === null &&
    rHigh.by_id.pwat.value === 28 &&
    rVeryHigh.by_id.brn.value === null && rVeryHigh.by_id.brn.null_reason === 'pressure_level_below_ground' &&
    /sotto il suolo/.test(ctx3.indiciNullReasonText('pressure_level_below_ground')),
    JSON.stringify({ h: rHigh.by_id.k_index.null_reason, brn: rHigh.by_id.brn.value, vh: rVeryHigh.by_id.brn.null_reason }));
  ok('E6: SWEAT thresholds dichiara nessun gate 15 kt; BRN reference cita 2.147-5.763 m AGL',
    /nessun gate 15 kt applicato/.test(rFlat.by_id.sweat.thresholds) && /2\.147-5\.763 m AGL/.test(rFlat.by_id.brn.reference));
}

// ------------------------------------------------------------------ F. FASE NEVE
console.log('\nF. FASE NEVE / PROFILO VERTICALE (VM snowPhase)');
{
  const block = grabBlock('//#pure# BEGIN snowPhase', '//#pure# END snowPhase');
  const ctx = { Math, isFinite, isNaN, Number, String, JSON, console };
  vm.createContext(ctx);
  vm.runInContext(block, ctx);
  const base = { temperature_2m: [-1], relative_humidity_2m: [95], dew_point_2m: [-1.7], precipitation: [2], snowfall_water_equivalent: [1.6],
    temperature_850hPa: [-3], dew_point_850hPa: [-5], relative_humidity_850hPa: [85],
    temperature_700hPa: [-8], dew_point_700hPa: [-12], relative_humidity_700hPa: [70],
    temperature_500hPa: [-20], geopotential_height_850hPa: [1500], geopotential_height_700hPa: [3000], geopotential_height_500hPa: [5600] };
  const snow = ctx.snowPhaseForHour(base, 0, 200);
  ok('F1: neve con profilo coerente (Tw <= 0.5, nessuno strato caldo, SWE/Precip 0.8) -> snow / profile_consistent / 4 nodi',
    snow.phase === 'snow' && snow.certainty === 'profile_consistent' && snow.nodes.length === 4 &&
    snow.model_phase === 'snow' && Math.abs(snow.snow_fraction - 0.8) < 1e-9 && snow.warm_layers.length === 0);
  const warmH = Object.assign({}, base, { temperature_850hPa: [2], dew_point_850hPa: [1], relative_humidity_850hPa: [90] });
  const warm = ctx.snowPhaseForHour(warmH, 0, 200);
  ok('F2: warm nose (T 850 +2 C sopra superficie <=0) -> uncertain / warm_nose_aloft con strato caldo e summary leggibile',
    warm.phase === 'uncertain' && warm.reason === 'warm_nose_aloft' && warm.warm_layers.length === 1 &&
    warm.warm_layers[0].tmax_c === 2 && /Fase incerta/.test(warm.summary) && /strato caldo/.test(warm.summary));
  const conflict = ctx.snowPhaseForHour(Object.assign({}, base, { snowfall_water_equivalent: [0.2] }), 0, 200);
  ok('F3: conflitto con la fase del modello (SWE/Precip 0.1 -> liquid dove il profilo dice neve) -> uncertain / model_phase_conflict',
    conflict.phase === 'uncertain' && conflict.reason === 'model_phase_conflict' && conflict.model_phase === 'liquid');
  const dry = ctx.snowPhaseForHour(Object.assign({}, base, { precipitation: [0], snowfall_water_equivalent: [0] }), 0, 200);
  ok('F4: nessuna precipitazione -> none / dry', dry.phase === 'none' && dry.reason === 'dry');
  const ecmwf = { temperature_2m: [-1], relative_humidity_2m: [95], dew_point_2m: [-1.7], precipitation: [2], snowfall_water_equivalent: [1.6] };
  const prov = ctx.snowPhaseForHour(ecmwf, 0, 200);
  ok('F5: senza livelli di pressione (ECMWF) -> snow provisional con nota "profilo verticale non disponibile" e 1 nodo',
    prov.phase === 'snow' && prov.certainty === 'provisional' && prov.nodes.length === 1 && /profilo verticale non disponibile/.test(prov.summary));
  const rain = ctx.snowPhaseForHour(Object.assign({}, base, { temperature_2m: [8], dew_point_2m: [6], relative_humidity_2m: [80],
    temperature_850hPa: [4], temperature_700hPa: [0], temperature_500hPa: [-15], snowfall_water_equivalent: [0] }), 0, 200);
  ok('F6: Tw > 1.5 C e modello liquido -> rain / tw_band',
    rain.phase === 'rain' && rain.certainty === 'tw_band');
  ok('F7: markup #tds-snowphase presente nel card 3 giorni e funzione agganciata a renderThreeDaySummary; nota Fonti fase precipitazione presente',
    /<div class="tds-snowphase" id="tds-snowphase" hidden><\/div>/.test(src) &&
    /if \(typeof tdsRenderSnowPhase === 'function'\) tdsRenderSnowPhase\(store\);/.test(src) &&
    /<b>Fase della precipitazione \(neve\/pioggia\)<\/b>/.test(src) &&
    /Gelicidio e neve granulosa non classificati/.test(src));
  const html = ctx.snowPhaseHtml(snow, 14);
  ok('F8: snowPhaseHtml mostra ora di massima precipitazione, fase, tabella nodi (T/Td/Tw) e disclaimer soglie non calibrate',
    /14:00/.test(html) && /Neve/.test(html) && /<table>/.test(html) && /Tw/.test(html) && /non calibrate/.test(html));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
