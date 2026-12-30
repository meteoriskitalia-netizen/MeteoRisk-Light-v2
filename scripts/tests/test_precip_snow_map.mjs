#!/usr/bin/env node
// TEST 1.3.1.15 - MAPPA "PIOGGE PREVISTE" (voce #metric-select precip_snow).
//
// COSA COPRE:
//   A) struttura: option "Piogge previste" nel #metric-select; markup pannello
//      (titolo con id, CSS preset che nasconde i 3 selettori);
//   B) modulo FM reale estratto dall'HTML ed eseguito in vm: costanti del
//      composito __precip_snowlevel, fmRasterVarFor, fmVarLabel,
//      fmContourInterval, legenda dedicata (pioggia + neve + quota neve + fonte);
//   C) comportamento di snowMapActivate / snowMapDeactivate su DOM finto:
//      preset ECMWF/composito/Italia, selettori nascosti, chiusura del pannello
//      riusando toggleForecastMaps, ripristino del preset precedente e uscita
//      con panelAlreadyClosed;
//   D) wiring statico: selectMetric, updateMapColors, renderLegend,
//      productDefs().rischi.off, toggleForecastMaps, fmLoadDomain, fmRebuild.
// LIMITI DICHIARATI: nessun browser/Leaflet reale (verificato a parte via CDP
// sull'app servita). Qui si prova la logica e il wiring, non il rendering.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
  if (!cond) failures++;
}

// ---------- A. STRUTTURA ----------
{
  const m = src.match(/<select id="metric-select"[\s\S]*?<\/select>/);
  ok('A1: #metric-select trovata', !!m);
  const body = m ? m[0] : '';
  ok('A2: option value="precip_snow" con testo "Piogge previste"',
    /<option value="precip_snow">Piogge previste<\/option>/.test(body));
  ok('A3: la voce sta fra Rischio complessivo e Temp. Max',
    /value="risk"[\s\S]*value="precip_snow"[\s\S]*value="tempmax"/.test(body));
  ok('A4: le voci di sviluppo restano nascoste/disabilitate dopo precip_snow',
    /value="fog" data-metric-dev="1" hidden disabled/.test(body) &&
    /value="hail" data-metric-dev="1" hidden disabled/.test(body));
  ok('A5: titolo pannello con id fm-panel-title',
    /<span id="fm-panel-title">/.test(src));
  ok('A6: CSS preset nasconde i selettori .fm-row',
    /#forecast-maps-panel\.fm-snow-preset\s+\.fm-row\s*\{\s*display:\s*none;\s*\}/.test(src));
}

// ---------- B. MODULO FM REALE IN VM ----------
const MARK_START = 'MAPPE PREVISIONALI (Open-Meteo Weather Map Layer)';
const MARK_END = 'Toggle Sviluppo: mostra/nasconde';
const bStart = src.indexOf(MARK_START);
const bEnd = src.indexOf(MARK_END);
if (bStart < 0 || bEnd <= bStart) { console.error('FATAL: marcatori modulo FM'); process.exit(1); }
const lineStart = src.lastIndexOf('\n', bStart) + 1;
const endLineStart = src.lastIndexOf('\n', bEnd) + 1;
const moduleSrc = src.slice(lineStart, endLineStart);

function makeClassList() {
  const set = new Set();
  return {
    add(c) { set.add(c); }, remove(c) { set.delete(c); },
    contains(c) { return set.has(c); }, toggle(c, on) { if (on) set.add(c); else set.delete(c); },
    _set: set,
  };
}
const panel = { classList: makeClassList(), style: {} };
const titleEl = { textContent: '🗺️ Mappe previsionali' };
const hswEl = { style: { display: '' } };
const legendBox = { style: { display: '' } };
const metricSelEl = { value: '' };
const timeControlsEl = { style: { display: '' } };
const fmLegendEl = { innerHTML: '' };
const byId = {
  'forecast-maps-panel': panel,
  'fm-panel-title': titleEl,
  'hour-slider-wrap': hswEl,
  'legend-container': legendBox,
  'metric-select': metricSelEl,
  'fm-legend': fmLegendEl,
};
const ctx = {
  document: {
    getElementById(id) { return byId[id] || null; },
    querySelector(sel) { return sel === '.time-controls' ? timeControlsEl : null; },
    querySelectorAll() { return []; },
  },
  window: { addEventListener() {}, removeEventListener() {} },
  L: undefined,
  isFeatureEnabled() { return true; },
  fetch() { throw new Error('fetch non consentito nei test'); },
  setInterval() { return 0; },
  clearInterval() {},
  setTimeout,
  clearTimeout,
  AbortController: undefined,
  console,
};
try {
  vm.runInNewContext(moduleSrc, ctx, { filename: 'forecastMaps.js' });
} catch (e) {
  console.error('FATAL: eval modulo FM fallito: ' + e.message + '\n' + (e.stack || ''));
  process.exit(1);
}

ok('B1: FM_SYNTH_PRECIP_SNOW = "__precip_snowlevel"', ctx.FM_SYNTH_PRECIP_SNOW === '__precip_snowlevel');
ok('B2: dominio preset ecmwf_ifs025 / regione UI italy',
  ctx.FM_SYNTH_PRECIP_SNOW_DOMAIN === 'ecmwf_ifs025' &&
  ctx.FM_SYNTH_PRECIP_SNOW_REGION === 'italy' &&
  ctx.FM_SYNTH_PRECIP_SNOW_RASTER === 'precipitation');
ok('B3: fmRasterVarFor(composito) == precipitation', ctx.fmRasterVarFor('__precip_snowlevel') === 'precipitation');
ok('B4: fmRasterVarFor(__pressure_geopot) invariato',
  ctx.fmRasterVarFor('__pressure_geopot') === 'geopotential_height_500hPa');
ok('B5: fmVarLabel(composito) == "Piogge previste"', ctx.fmVarLabel('__precip_snowlevel') === 'Piogge previste');
ok('B6: fmContourInterval(composito) == 0 (isolinee cotte nel WebP)',
  ctx.fmContourInterval('__precip_snowlevel') === 0);
ok('B7: palette snow_solid nel client (16 bande)',
  Array.isArray(ctx.FM_SNOWSOLID_BREAKPOINTS) && ctx.FM_SNOWSOLID_BREAKPOINTS.length === 16 &&
  Array.isArray(ctx.FM_SNOWSOLID_COLORS) && ctx.FM_SNOWSOLID_COLORS.length === 16);

// Legenda dedicata
ctx.fmVariable = '__precip_snowlevel';
ctx.fmMeta = null;
ctx.fmUpdateLegend();
const leg0 = fmLegendEl.innerHTML;
ok('B8: legenda composito usa il ramo dedicato (barra pioggia + barra neve)',
  leg0.indexOf('Pioggia') >= 0 && leg0.indexOf('Neve') >= 0 &&
  (leg0.match(/fm-legend-bar/g) || []).length === 2);
ok('B9: legenda dichiara soglia snow_fraction >= 0,5 e SWE > 0',
  /snow_fraction\s*≥\s*0,5/.test(leg0) && /SWE &gt; 0/.test(leg0));
ok('B10: legenda dichiara isolinee quota neve FL-500 ogni 100 m (maggiori ogni 500 m)',
  /zero termico\s*−\s*500 m/.test(leg0) && /ogni 100 m/.test(leg0) && /maggiori ogni 500 m/.test(leg0));
ok('B11: legenda dichiara la stima ±300 m e la fonte ECMWF/Open-Meteo',
  /±300 m/.test(leg0) && /ECMWF IFS 0\.025 via Open-Meteo/.test(leg0));
ok('B12: legenda usa i colori viola/lavanda della snow_solid',
  leg0.indexOf('rgba(221,214,254,1)') >= 0 && leg0.indexOf('rgba(60,8,24,1)') >= 0);
// con passo 3h dai valid_times -> "mm · 3 h"
ctx.fmMeta = { valid_times: ['2026-12-17T12:00:00Z', '2026-12-17T15:00:00Z', '2026-12-17T18:00:00Z'] };
ctx.fmIdx = 0;
ctx.fmUpdateLegend();
ok('B13: legenda pioggia mostra il passo del modello (3 h)',
  /mm\s*·\s*3 h/.test(fmLegendEl.innerHTML), fmLegendEl.innerHTML.slice(0, 120));

// ---------- C. COMPORTAMENTO snowMapActivate / snowMapDeactivate ----------
let toggleCalls = 0;
let closeSim = false;
ctx.toggleForecastMaps = function () {
  toggleCalls++;
  if (panel.classList.contains('active')) {
    panel.classList.remove('active');
    closeSim = true;
  } else {
    panel.classList.add('active');
  }
};
let popDomCalls = 0;
let loadDomCalls = 0;
ctx.fmPopulateDomains = function () { popDomCalls++; };
ctx.fmLoadDomain = function () { loadDomCalls++; };

function resetState() {
  panel.classList.remove('active');
  panel.classList.remove('fm-snow-preset');
  titleEl.textContent = '🗺️ Mappe previsionali';
  hswEl.style.display = '';
  legendBox.style.display = '';
  timeControlsEl.style.display = '';
  ctx.snowMapActive = false;
  ctx.snowMapInternalClose = false;
  ctx.snowMapPrevPreset = null;
  ctx.fmDomain = 'dwd_icon_eu';
  ctx.fmVariable = 'temperature_2m';
  ctx.fmRegion = 'europe';
  ctx.fmRegionUserChosen = true;
  ctx.fmSelectedRunId = '20261217T120000Z';
  ctx.fmRunManual = true;
  ctx.fmOverlayVariable = null;
  ctx.fmLayerKey = 'old';
  ctx.currentMetric = 'precip_snow';
  toggleCalls = 0; closeSim = false; popDomCalls = 0; loadDomCalls = 0;
}

resetState();
ctx.snowMapActivate();
ok('C1: attivazione -> preset ECMWF + GIORNI (default 1.3.2.18) + regione Italia',
  ctx.fmDomain === 'ecmwf_ifs025' && ctx.fmVariable === '__precip_snow_daily' &&
  ctx.snowMode === 'daily' &&
  ctx.fmRegion === 'italy' && ctx.fmRegionUserChosen === true);
ctx.snowModeSet('hourly');
ok('C1b: toggle Orario -> torna al composito __precip_snowlevel',
  ctx.snowMode === 'hourly' && ctx.fmVariable === '__precip_snowlevel' && ctx.snowMapActive === true);
ctx.snowModeSet('daily');
ok('C1c: toggle Giorni -> torna a __precip_snow_daily',
  ctx.snowMode === 'daily' && ctx.fmVariable === '__precip_snow_daily');
ok('C2: attivazione -> snowMapActive true, run manuale azzerata',
  ctx.snowMapActive === true && ctx.fmRunManual === false && ctx.fmSelectedRunId === null);
ok('C3: attivazione -> pannello aperto con toggleForecastMaps (1 chiamata)',
  toggleCalls === 1 && panel.classList.contains('active'), `calls=${toggleCalls}`);
ok('C4: attivazione -> classi fm-snow-preset/fm-snow-daily e titolo "Piogge previste · Giorni (accumulo 24 h)"',
  panel.classList.contains('fm-snow-preset') && panel.classList.contains('fm-snow-daily') &&
  /Piogge previste/.test(titleEl.textContent) && /Giorni \(accumulo 24 h\)/.test(titleEl.textContent));
ok('C5: attivazione -> controlli tempo/legenda rischi nascosti',
  timeControlsEl.style.display === 'none' && hswEl.style.display === 'none' &&
  legendBox.style.display === 'none');
// uscita: il pannello e' attivo -> toggleForecastMaps lo chiude
resetState();
ctx.snowMapActivate();
ok('C6: precondizione attivazione', ctx.snowMapActive === true && panel.classList.contains('active'));
ctx.currentMetric = 'tempmax';
ctx.snowMapDeactivate();
ok('C7: disattivazione -> chiuso il pannello via toggleForecastMaps',
  closeSim === true && !panel.classList.contains('active') && toggleCalls === 2);
ok('C8: disattivazione -> snowMapActive false, preset precedente ripristinato',
  ctx.snowMapActive === false && ctx.fmDomain === 'dwd_icon_eu' &&
  ctx.fmVariable === 'temperature_2m' && ctx.fmRegion === 'europe' &&
  ctx.fmRegionUserChosen === true && ctx.fmSelectedRunId === '20261217T120000Z' &&
  ctx.fmRunManual === true);
ok('C9: disattivazione -> classe e titolo ripristinati',
  !panel.classList.contains('fm-snow-preset') && titleEl.textContent === '🗺️ Mappe previsionali');
ok('C10: disattivazione -> time-controls visibile, hour-slider nascosto per tempmax',
  timeControlsEl.style.display === '' && hswEl.style.display === 'none');
ok('C11: disattivazione -> legend-container ripristinata',
  legendBox.style.display === '');
// panelAlreadyClosed: non richiama toggleForecastMaps
resetState();
ctx.snowMapActive = true;
ctx.snowMapPrevPreset = { domain: 'x', variable: 'y', region: 'z', regionUserChosen: false, selectedRunId: null, runManual: false };
ctx.snowMapDeactivate({ panelAlreadyClosed: true });
ok('C12: panelAlreadyClosed -> nessuna chiamata a toggleForecastMaps',
  toggleCalls === 0 && ctx.snowMapActive === false && ctx.fmDomain === 'x');
// attivazione con pannello gia' attivo: ricarica il dominio senza riaprire
resetState();
panel.classList.add('active');
ctx.snowMapActivate();
ok('C13: pannello gia\' attivo -> niente toggle, ricarica dominio (fmPopulateDomains+fmLoadDomain)',
  toggleCalls === 0 && popDomCalls === 1 && loadDomCalls === 1 &&
  ctx.fmDomain === 'ecmwf_ifs025' && ctx.snowMapActive === true);
// attivazione due volte: non sovrascrive il preset salvato
resetState();
ctx.snowMapActivate();
ctx.fmDomain = 'altro';
ctx.snowMapActivate();
ctx.snowMapDeactivate();
ok('C14: doppia attivazione non perde il preset precedente',
  ctx.fmDomain === 'dwd_icon_eu' && ctx.snowMapActive === false);

// ---------- D. WIRING STATICO ----------
const strip = (s) => s.replace(/\/\/[^\r\n]*/g, '').replace(/\/\*[\s\S]*?\*\//g, '');
function extractFn(source, name) {
  const marker = 'function ' + name + '(';
  const i = source.indexOf(marker);
  if (i < 0) return '';
  const end = source.indexOf('\n    }', i) >= 0 && name !== 'snowMapActivate' && name !== 'snowMapDeactivate' && name !== 'toggleForecastMaps'
    ? source.indexOf('\n    }', i)
    : source.indexOf('\n}', i);
  return source.slice(i, end + 2);
}
const selectMetricSrc = strip(extractFn(src, 'selectMetric'));
ok('D1: selectMetric disattiva snowMapDeactivate per metriche diverse da precip_snow',
  /metric !== 'precip_snow'[\s\S]{0,160}snowMapDeactivate\(\)/.test(selectMetricSrc));
ok('D2: selectMetric chiama snowMapActivate per precip_snow',
  /metric === 'precip_snow'[\s\S]{0,120}snowMapActivate\(\)/.test(selectMetricSrc));
ok('D3: selectMetric nasconde #hour-slider-wrap e .time-controls con precip_snow',
  /metric === 'precip_snow'/.test(selectMetricSrc) &&
  /querySelector\('\.time-controls'\)/.test(selectMetricSrc));
const updateColorsSrc = strip(src.slice(src.indexOf('function updateMapColors()'), src.indexOf('function renderLegend()')));
ok('D4: updateMapColors esce subito quando snowMapActive (prima dei poligoni)',
  /snowMapActive\)\s*\{[\s\S]{0,420}return;/.test(updateColorsSrc) &&
  updateColorsSrc.indexOf('snowMapActive') < updateColorsSrc.indexOf('provinceGeoJsonLayer'));
const renderLegendSrc = strip(extractFn(src, 'renderLegend'));
ok('D5: renderLegend non tocca la legenda con snowMapActive',
  /snowMapActive\)\s*return;/.test(renderLegendSrc));
ok('D5b: updateMapColors con snowMapActive nasconde anche le ZONE DPC (DPCZ.hide)',
  /DPCZ\.hide\(\)/.test(updateColorsSrc));
ok('D5c: snowMapActivate nasconde le ZONE DPC (DPCZ.hide)',
  /DPCZ\.hide\(\)/.test(extractFn(src, 'snowMapActivate')));
{
  const i = src.indexOf("'rischi':");
  const j = src.indexOf("'radar':", i);
  const seg = src.slice(i, j > i ? j : i + 1200);
  ok('D6: productDefs().rischi.off chiama snowMapDeactivate prima di syncProductUI',
    /off:\s*function\s*\(\)\s*\{[\s\S]*snowMapDeactivate\(\)[\s\S]*syncProductUI\(\)/.test(seg));
}
{
  const toggleSrc = strip(src.slice(src.indexOf('function toggleForecastMaps()'), src.indexOf('function toggleForecastMaps()') + 3200));
  ok('D7: toggleForecastMaps chiude la modalita\' snow (snowMapDeactivate) quando il pannello si chiude',
    /snowMapActive[\s\S]{0,120}!\s*snowMapInternalClose[\s\S]{0,200}snowMapDeactivate\(\{\s*panelAlreadyClosed:\s*true\s*\}\)/.test(toggleSrc));
  ok('D8: toggleForecastMaps chiama fmHideRiskOverlays e fmRestoreRiskOverlays (invariati)',
    /fmHideRiskOverlays\(\)/.test(toggleSrc) && /fmRestoreRiskOverlays\(\)/.test(toggleSrc));
}
ok('D9: fmLoadDomain riconosce i compositi (orario e giornaliero) se c\'e\' precipitation',
  /\(fmVariable === FM_SYNTH_PRECIP_SNOW \|\| fmVariable === FM_SYNTH_PRECIP_SNOW_DAILY\) && vars\.indexOf\(FM_SYNTH_PRECIP_SNOW_RASTER\) >= 0/.test(src));
ok('D10: fmRebuild NON usa il fallback .om per i compositi (dichiara l\'assenza)',
  /\(fmVariable === FM_SYNTH_PRECIP_SNOW \|\| fmVariable === FM_SYNTH_PRECIP_SNOW_DAILY\) && !webp/.test(src) &&
  /Piogge previste: WebP composito non disponibile/.test(src));
ok('D11: snowMapApplyPresetUI usa il titolo dinamico dal modello (snowModelTitle, default ECMWF IFS 0.025)',
  /snowMapTitleText\(\)/.test(extractFn(src, 'snowMapApplyPresetUI')) &&
  /Piogge previste[\s\S]{0,200}snowModelTitle\(\)/.test(extractFn(src, 'snowMapTitleText')) &&
  /id: 'ecmwf_ifs025', label: 'ECMWF IFS 0\.025'/.test(src));
ok('D12: snowMapDeactivate ripristina time-controls, hour-slider e legend-container',
  /time-controls/.test(extractFn(src, 'snowMapDeactivate')) &&
  /hour-slider-wrap/.test(extractFn(src, 'snowMapDeactivate')) &&
  /legend-container/.test(extractFn(src, 'snowMapDeactivate')));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
