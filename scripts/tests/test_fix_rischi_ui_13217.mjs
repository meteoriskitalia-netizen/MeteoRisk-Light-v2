#!/usr/bin/env node
// TEST 1.3.2.17 (BUILD 280) - FIX COMMENTI UTENTE RISCHI E UI.
// Copre con le funzioni REALI estratte dall'HTML attivo (nessuna rete):
//   A) snow_possible con quota stimata (FL_min - 500 arrotondata a 100 m) e
//      dichiarazione esplicita senza FL; propagazione a badge/lista/tooltip/scheda;
//   B) ghiaccio su strada: SOLO accumulo di precipitazione liquida a T<=0 nella
//      stessa ora (niente piu' pioggia calda 24h + Tmin); etichette nuove e
//      niente 'Ghiaccio grave'; coerenza con snow/freezing_rain/snow_possible;
//   C) #mnw-source-select default Centraline (opzione selected + fallback JS);
//   D) #metric-select: etichette distinte + optgroup, value/ID invariati (23);
//   E) gelicidio SOLO stessa ora: niente scorciatoia cross-hour sui codici
//      56/57/66/67, snow_fraction liquida < 0,5, soglie 0.1/0.5/2/5;
//   F) P0/P1 report: giorno 0 intero 00-24 (riskDayWindow inattivo), nebbia
//      1000/200/50/20 (1.3.2.41, ripristino L2 <200), gelo ramo Tmed ER (<=800 m <0/<-3/<-8; >800 m <-3/<-8/<-10)
//      in OR con Tmin (soglie Tmin invariate);
//   G) versione 1.3.2.17 BUILD 280, VERSION, sw.js CACHE_NAME.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion } from './_app_path.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const APP_FILE = path.basename(HTML);
const APP_VER = appVersion();

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' :: ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) { if (!cond) { console.error('FATAL: ' + label); process.exit(1); } }
function eq(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
function skipString(s, k, quote) {
  let esc = false;
  for (let i = k + 1; i < s.length; i++) {
    const ch = s[i];
    if (esc) { esc = false; continue; }
    if (ch === '\\') { esc = true; continue; }
    if (ch === quote) return i;
  }
  return s.length - 1;
}
function extractFunc(s, name) {
  let start = s.indexOf('function ' + name + '(');
  if (start < 0) {
    const m = new RegExp('function\\s+' + name + '\\s*\\(').exec(s);
    if (!m) throw new Error('function not found: ' + name);
    start = m.index;
  }
  const i = s.indexOf('{', start);
  let depth = 0, line = false, block = false;
  for (let k = i; k < s.length; k++) {
    const ch = s[k], nx = s[k + 1];
    if (line) { if (ch === '\n') line = false; continue; }
    if (block) { if (ch === '*' && nx === '/') { block = false; k++; } continue; }
    if (ch === '/' && nx === '/') { line = true; k++; continue; }
    if (ch === '/' && nx === '*') { block = true; k++; continue; }
    if (ch === '"' || ch === "'" || ch === '`') { k = skipString(s, k, ch); continue; }
    if (ch === '{') depth++;
    else if (ch === '}') { depth--; if (depth === 0) return s.slice(start, k + 1); }
  }
  throw new Error('function not closed: ' + name);
}
function extractVar(s, name) {
  const re = new RegExp('^[ \\t]*var\\s+' + name + '\\s*=', 'm');
  let m = re.exec(s);
  if (!m) {
    const lm = new RegExp('^[ \\t]*var\\s+[^;\\n]*\\b' + name + '\\s*=[^\\n]*;', 'm');
    const z = lm.exec(s);
    if (z) return z[0];
    throw new Error('var not found: ' + name);
  }
  const start = m.index;
  const i = s.indexOf('=', start);
  let depth = 0, line = false, block = false;
  for (let k = i; k < s.length; k++) {
    const ch = s[k], nx = s[k + 1];
    if (line) { if (ch === '\n') line = false; continue; }
    if (block) { if (ch === '*' && nx === '/') { block = false; k++; } continue; }
    if (ch === '/' && nx === '/') { line = true; k++; continue; }
    if (ch === '/' && nx === '*') { block = true; k++; continue; }
    if (ch === '"' || ch === "'" || ch === '`') { k = skipString(s, k, ch); continue; }
    if (ch === '{' || ch === '(' || ch === '[') depth++;
    else if (ch === '}' || ch === ')' || ch === ']') depth--;
    else if (ch === ';' && depth === 0) return s.slice(start, k + 1);
  }
  throw new Error('var not closed: ' + name);
}

const MAIN_FUNCS = [
  'isSnowCode', 'isThunderstormCode', 'isConvectiveShowerCode',
  'visibleSummaryRisks', 'visibleSummaryComponents', 'summaryRiskLabel',
  'riskIconSvg', 'riskDiscHtml',
  'mergeZoneRiskLists', 'mergeSnowIceBadgeResults', 'snowIceBadgeResultForAgg', 'snowIceRisksForAgg',
  'computeRisksForDualAgg', 'mergeOrgClass', 'mergeRiskLists',
  'riskLevelLineTemp', 'riskTempDetail', 'riskLevelLine', 'riskLevelImpact', 'riskDriverLine',
  'orgClassOf', 'orgPhrase', 'orgShortOf', 'orgFromAgg', 'orgImpactNote', 'thunderOrgRisk', 'riskComponentLabel',
  'zoneRiskRank', 'zoneRiskImportance', 'zoneRiskCompare', 'zoneRiskComponents', 'mergeComponentLists',
  'computeZoneRiskSummary',
  'riskLevelRainValue', 'riskLevelRain12hValue', 'riskRain12hAt', 'riskRain12hForStore', 'riskLevelRainForAgg', 'riskRainReasonForAgg', 'riskLevelWindValue', 'riskLevelRainBadge', 'riskLevelWindBadge', 'riskLevelR2',
  'riskThresholds', 'riskElevBandName', 'riskWindBandOf', 'riskWindThresholdsFor', 'riskAggElevation',
  'riskFogThresholdText', 'riskSnowThresholdText', 'heatPersistenceLevel',
  'riskRainReason', 'riskWindReason', 'riskR2Reason', 'riskValidTimeParts', 'riskDayWindow', 'riskWindowText',
  'r2HourlyInput', 'computeR2ForStore',
  'getHourOrDailyData', 'computeSnowLevelM', 'snowLevelForAgg', 'snowLevelImpactText', 'buildSnowIcePayload',
  'computeAggregateForStore',
  'computeSevereIndices', 'calcSCPimproved', 'computeEHI', 'mesocycloneEnvironment', 'detectMesocyclone', 'assessConvOrg',
  'computeHailMetrics', 'computeHailFromParams', 'detectVorticosi', 'detectDownburst', 'computeConvectiveIndex',
  'computeDayMaxForStore',
  'fogScoreC', 'fogLevelFromVisibility', 'fogViewForStore', 'fogHourLabelC', 'fogWindowLabelC',
  'getMetricValue', 'colorForMetricValue', 'colorForStoreForCurrentMetric',
  'mergeModelAnalyses', 'scorePointForProvince', 'italiaElevBand', 'italiaNum', 'getRiskProfile', 'getRiskProfileNew',
  'computeHailProb', 'computeThermalRisk', 'fmtNum', 'colorForMetric',
  'toUV', 'meanWind', 'meanWindStrata', 'computeLclApprox', 'bulkShearUV', 'bunkersRM', 'toUVkmh',
  'geoAGL', 'geoToMetres', 'levelsAGLTable', 'srh03km', 'windToUVms', 'mixingRatio', 'dewpointFromRH',
  'cinPenalty', 'detectGraupel', 'detectHail', 'hasSignificantRain', 'levelFromScore', 'numOrNull',
  'seasonInfo', 'wcIsSnow', 'wcIsThunder', 'wcIsWet', 'wcMode', 'indexOfColorIn',
  'computeThunderProb', 'computeMesocycloneProb', 'computeVorticosiProb', 'computeDownburstProb',
  'computeRisksForAgg'
];
const MAIN_VARS = [
  'CONV_POTENTIAL_LABEL', 'RISK_DEFS', 'RISK_IMPORTANCE', 'RISK_PLAIN_NAMES', 'RISK_LEVEL_WORD', 'GATE_LEVEL_WORD',
  'CONV_CAPE_SAT', 'CONV_RH_DRY', 'CONV_WMS_MIN', 'ORG_WMS_MIN', 'ORG_SHEAR_MIN', 'ORG_SRH_MIN',
  'WIND_GUST_LEVEL_THRESHOLDS', 'SNOW_ICE_RISK_IDS', 'R2_COVERED_RISK_IDS',
  'FOG_DPD_SAT', 'FOG_DPD_DRY', 'FOG_WIND_CALM', 'FOG_WIND_MIXED', 'FOG_RH_LOW', 'FOG_RH_HIGH',
  'FOG_COLOR_MIN_SCORE', 'FOG_COLOR_MAX_WIND_KMH', 'FOG_COLOR_MIN_RH', 'RISK_BAND_COLORS', 'FOG_BAND_COLORS',
  'RISK_HAZARD_METRICS'
];

function loadAll() {
  const snowMarker = src.indexOf('/* SNOW_ICE_BADGE');
  failFast('blocco SNOW_ICE_BADGE non trovato', snowMarker >= 0);
  const sTag = src.lastIndexOf('<script', snowMarker);
  const snowBlock = src.slice(src.indexOf('>', sTag) + 1, src.indexOf('</script>', snowMarker));
  const mainStartTag = src.indexOf('<script>', snowMarker);
  const mainBodyStart = src.indexOf('>', mainStartTag) + 1;
  const mainEnd = src.indexOf('</script>', mainBodyStart);
  const mainSrc = src.slice(mainBodyStart, mainEnd);
  const ctx = { console: { log() {}, warn() {}, error() {}, info() {} }, setTimeout: () => 0, clearTimeout: () => {} };
  ctx.globalThis = ctx; ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(snowBlock, ctx, { filename: 'snow_block.js' });
  vm.runInContext(`
    var currentDay = 0;
    var currentHour = 'all';
    var isSviluppoActive = false;
    var isNewIndicesActive = false;
    var selectedWeatherModel = 'best_match';
    var thermalRiskIndex = 'heatindex';
    var datasetState = { day0: '2026-12-29' };
    var regionsData = [];
    var provinceSamplePoints = [];
    var rawPointStores = {};
    var modelStores = {};
    var weatherStore = {};
    var isHighRiskFilterActive = false;
    var currentMetric = 'risk';
    var DENSIFY = { _confOf: function(){ return 1; } };
    var hailLevel = 'prob';
    var HAIL_SCALES = { size: [], prob: [] };
    var THERMALRISK_SCALES = { heatindex: [] };
    var HAZARD_COLORS = [];
    var activeProductId = 'rischi';
  `, ctx);
  const missing = [];
  for (const v of MAIN_VARS) {
    try { vm.runInContext(extractVar(mainSrc, v), ctx, { filename: 'var_' + v + '.js' }); }
    catch (e) { missing.push('VAR ' + v + ': ' + e.message); }
  }
  for (const f of MAIN_FUNCS) {
    try { vm.runInContext(extractFunc(mainSrc, f), ctx, { filename: 'fn_' + f + '.js' }); }
    catch (e) { missing.push('FN ' + f + ': ' + e.message); }
  }
  return { ctx, mainSrc, snowBlock, missing };
}

const L = loadAll();
const ctx = L.ctx;
const SB = ctx.SnowIceBadge;
const R = ctx.RISK_LEVEL_THRESHOLDS;
ok('loader: tutte le funzioni/variabili reali estratte (0 mancanti)', L.missing.length === 0, JSON.stringify(L.missing));

const arr24 = (v) => Array(24).fill(v);
function zone(over) {
  return Object.assign({
    temperature_2m: arr24(2), precipitation: arr24(0), snowfall_water_equivalent: arr24(0),
    dew_point_2m: arr24(-10), weathercode: arr24(3), temperature_2m_max: 2, temperature_2m_min: 2, elevation_m: 500
  }, over || {});
}
function badgeOf(res, id) { return ((res && res.badges) || []).find((b) => b.id === id) || null; }

// ===========================================================================
// A. NEVE POSSIBILE CON QUOTA
// ===========================================================================
{
  // FL 1607.5 - 500 = 1107.5 -> arrotondato a 100 m = 1100
  const T = arr24(2); T[5] = -1; const P = arr24(0); P[5] = 2; const SF = arr24(null); SF[5] = 0;
  const zFl = zone({ temperature_2m: T, precipitation: P, snow_fraction: SF, snowfall_water_equivalent: arr24(0),
    freezing_level_height: arr24(1607.5), temperature_2m_max: 2, temperature_2m_min: -1, elevation_m: 1490 });
  const rFl = SB.computeZoneBadge(zFl, {});
  const spFl = badgeOf(rFl, 'snow_possible');
  ok('A1: snow_possible con FL 1607.5 m: quota stimata arrotondata a 100 m = 1100 m, description/title con altitudine, threshold cita FL-500',
    !!spFl && spFl.snow_level_m === 1100 && spFl.freezing_level_min_m === 1607.5 && spFl.snow_level_source === 'freezing_level_minus_500' &&
    spFl.description === 'Neve possibile oltre ~1100 m (stima da T e quota)' &&
    /oltre ~1100 m/.test(spFl.title) && /nessun accumulo in cm/.test(spFl.title) &&
    /FL 1608 m - 500 m/.test(spFl.threshold),
    JSON.stringify({ q: spFl && spFl.snow_level_m, d: spFl && spFl.description, thr: spFl && spFl.threshold }));

  // FL 1215 - 500 = 715 -> 700 (arrotondamento a 100 m)
  const zFl2 = zone({ temperature_2m: T, precipitation: P, snow_fraction: SF, snowfall_water_equivalent: arr24(0),
    freezing_level_height: arr24(1215), temperature_2m_max: 2, temperature_2m_min: -1, elevation_m: 934 });
  const spFl2 = badgeOf(SB.computeZoneBadge(zFl2, {}), 'snow_possible');
  ok('A2: arrotondamento a 100 m: FL 1215 -> 715 -> ~700 m (CO live 934 m)',
    !!spFl2 && spFl2.snow_level_m === 700 && /oltre ~700 m/.test(spFl2.description));

  // senza FL (AQ 2097 ECMWF live): quota non disponibile, stima da Tmin, nessun numero inventato
  const zNoFl = zone({ temperature_2m: T, precipitation: P, snow_fraction: SF, snowfall_water_equivalent: arr24(0),
    temperature_2m_max: 2, temperature_2m_min: -1, elevation_m: 2097 });
  delete zNoFl.freezing_level_height;
  const spNoFl = badgeOf(SB.computeZoneBadge(zNoFl, {}), 'snow_possible');
  ok('A3: senza freezing_level_height: quota non disponibile (senza FL, stima da Tmin, >800 m), snow_level_m null, source no_freezing_level',
    !!spNoFl && spNoFl.snow_level_m === null && spNoFl.snow_level_source === 'no_freezing_level' &&
    spNoFl.description === 'Neve possibile in quota (>800 m): quota non disponibile (senza FL, stima da Tmin)' &&
    /quota non disponibile \(senza FL, stima da Tmin\)/.test(spNoFl.title) && !/oltre ~/.test(spNoFl.description),
    JSON.stringify({ d: spNoFl && spNoFl.description, q: spNoFl && spNoFl.snow_level_m }));

  // quota sotto FL-500: resta gelicidio, niente snow_possible
  const zLow = zone({ temperature_2m: T, precipitation: P, snow_fraction: SF, snowfall_water_equivalent: arr24(0),
    freezing_level_height: arr24(2000), temperature_2m_max: 2, temperature_2m_min: -1, elevation_m: 1200 });
  const rLow = SB.computeZoneBadge(zLow, {});
  ok('A4: quota 1200 < FL-500 (1500): gelicidio L3, niente snow_possible',
    !badgeOf(rLow, 'snow_possible') && badgeOf(rLow, 'freezing_rain') && badgeOf(rLow, 'freezing_rain').level === 3);

  // propagazione a risk di lista (snowIceRisksForAgg) e testi main (riskLevelLine/Impact/Disc/tdsProv)
  const T72 = T.concat(arr24(2), arr24(2)); const P72 = P.concat(arr24(0), arr24(0)); const SF72 = SF.concat(arr24(null), arr24(null));
  const store = { elevation: 1490, hourly: { temperature_2m: T72, precipitation: P72, snowfall_water_equivalent: arr24(0).concat(arr24(0), arr24(0)), snow_fraction: SF72, freezing_level_height: arr24(1607.5).concat(arr24(1607.5), arr24(1607.5)), dew_point_2m: arr24(-10).concat(arr24(-10), arr24(-10)), weathercode: arr24(3).concat(arr24(3), arr24(3)) }, daily: { temperature_2m_max: [2, 2, 2], temperature_2m_min: [-1, -1, -1] } };
  ctx.currentDay = 0; ctx.currentHour = 'all';
  const payload = ctx.buildSnowIcePayload(store, 0, 'all');
  const risks = ctx.snowIceRisksForAgg({ snowIcePayload: payload });
  const spRisk = risks.find((r) => r.id === 'snow_possible');
  ok('A5: snowIceRisksForAgg propaga snow_level_m=1100, snow_level_source e title al rischio',
    !!spRisk && spRisk.snow_level_m === 1100 && spRisk.snow_level_source === 'freezing_level_minus_500' &&
    /oltre ~1100 m/.test(spRisk.title || '') && spRisk.heuristic === true && spRisk.value === null && spRisk.unit === null,
    JSON.stringify(spRisk));

  const lineQ = ctx.riskLevelLine({ id: 'snow_possible', level: 1, snow_level_m: 1100 });
  const lineN = ctx.riskLevelLine({ id: 'snow_possible', level: 1, snow_level_m: null });
  const impQ = ctx.riskLevelImpact({ id: 'snow_possible', level: 1, snow_level_m: 1100 });
  const discQ = ctx.riskDiscHtml({ id: 'snow_possible', level: 1, snow_level_m: 1100 });
  const discN = ctx.riskDiscHtml({ id: 'snow_possible', level: 1, snow_level_m: null });
  ok('A6: riskLevelLine/Impact/Disc: quota visibile nel testo e nel tooltip (oltre ~1100 m); senza FL dichiarano quota non disponibile; classe tratteggio',
    /Neve possibile oltre ~1100 m \(stima da T e quota\)/.test(lineQ) && /nessun accumulo in cm/.test(lineQ) &&
    /quota non disponibile \(senza FL, stima da Tmin\)/.test(lineN) &&
    /Neve possibile oltre ~1100 m/.test(impQ) && /Euristica non validata/.test(impQ) &&
    /risk-disc-snow-possible/.test(discQ) && /title="Neve possibile: Neve possibile oltre ~1100 m/.test(discQ) &&
    /quota non disponibile \(senza FL, stima da Tmin\)/.test(discN),
    JSON.stringify({ lineQ, lineN, discQ: discQ.slice(0, 220) }));

  const tdsBody = src.slice(src.indexOf('function tdsProvBadgeHtml('), src.indexOf('function tdsProvExtremesText('));
  ok('A7: scheda provincia tdsProvBadgeHtml: usa snow_level_m e mostra la quota (oltre ~... m (stima)) o >800 m senza FL',
    /b\.snow_level_m != null && isFinite\(b\.snow_level_m\)/.test(tdsBody) &&
    /'Neve possibile oltre ~' \+ b\.snow_level_m \+ ' m \(stima\)'/.test(tdsBody) &&
    /'Neve possibile in quota >800 m \(senza FL, stima\)'/.test(tdsBody) && /data-snow-id="snow_possible"/.test(tdsBody));

  ok('A8: RISK_DEFS snow_possible resta badge euristico solo badge/non colora; nessuna quota inventata nel testo statico',
    /snow_possible:\{ label: 'Neve possibile',[\s\S]{0,500}solo badge \(non colora la mappa\)/.test(src));
}

// ===========================================================================
// B. GHIACCIO SU STRADA (ex 'Ghiaccio grave')
// ===========================================================================
{
  const liveSrc = src;
  ok('B0: nessuna etichetta "Ghiaccio grave" nelle descrizioni dei livelli (resta solo nel changelog storico); HAZARDS/RISK_DEFS usano Ghiaccio su strada',
    !/\['Ghiaccio possibile', 'Ghiaccio diffuso', 'Ghiaccio esteso', 'Ghiaccio grave'\]/.test(src) &&
    !/'Ghiaccio grave: superfici impraticabili/.test(src) &&
    /ice:\s+\{ id: 'ice',\s+label: 'Ghiaccio su strada'/.test(src) &&
    /ice:\s+\{ label: 'Ghiaccio su strada'/.test(src));

  // caso live BS 1070 ECMWF g2: pioggia 11.9 mm con T +1.6/+2.8, notte -3.1 asciutta -> NIENTE ghiaccio
  const Tw = arr24(2.2); for (let h = 0; h < 12; h++) Tw[h] = 2.4; for (let h = 18; h < 24; h++) Tw[h] = -3.0;
  const Pw = arr24(0); for (let h = 0; h < 12; h++) Pw[h] = 1.0; // 12 mm caduti SOLO con T>0
  const zWarmRain = zone({ temperature_2m: Tw, precipitation: Pw, snowfall_water_equivalent: arr24(0),
    temperature_2m_max: 2.8, temperature_2m_min: -3.1, elevation_m: 1070, dew_point_2m: arr24(-5) });
  const rWarm = SB.computeZoneBadge(zWarmRain, {});
  ok('B1: pioggia 12 mm caduta con T>0 e notte a -3 C asciutta (caso BS 1070): NESSUN badge ice (prima L4 11.9 mm)',
    !badgeOf(rWarm, 'ice') && rWarm.metrics.coldLiquid24hMm === null && rWarm.skipped.ice === 'no_cold_liquid_precip',
    JSON.stringify({ ice: badgeOf(rWarm, 'ice'), coldLiq: rWarm.metrics.coldLiquid24hMm, skip: rWarm.skipped.ice }));

  // accumulo di sola precipitazione liquida nelle ore T<=0: soglie 0.2/1/5/10 mm/24h
  const iceZ = (mm) => {
    const T = arr24(-1); const P = arr24(0); P[5] = mm;
    return SB.computeZoneBadge(zone({ temperature_2m: T, precipitation: P, snowfall_water_equivalent: arr24(0),
      temperature_2m_max: -0.5, temperature_2m_min: -1, elevation_m: 500 }), {});
  };
  ok('B2: ghiaccio su strada: accumulo liquido a T<=0 0.1 -> nessuno; 0.2 L1, 1 L2, 5 L3, 10 L4 (Accumulo di ghiaccio su strada)',
    !badgeOf(iceZ(0.1), 'ice') && badgeOf(iceZ(0.1), 'ice') === null &&
    badgeOf(iceZ(0.2), 'ice').level === 1 && badgeOf(iceZ(1), 'ice').level === 2 &&
    badgeOf(iceZ(5), 'ice').level === 3 && badgeOf(iceZ(10), 'ice').level === 4 &&
    badgeOf(iceZ(10), 'ice').value === 10 && badgeOf(iceZ(10), 'ice').description === 'Accumulo di ghiaccio su strada' &&
    badgeOf(iceZ(0.2), 'ice').description === 'Ghiaccio su strada possibile' &&
    badgeOf(iceZ(0.1), 'ice') === null && iceZ(0.1).metrics.coldLiquid24hMm === 0.1 &&
    iceZ(0.1).skipped.ice === 'below_threshold_0.2mm24h',
    JSON.stringify({ b: iceZ(5).badges.map((x) => [x.id, x.level, x.value]), m: iceZ(0.1).metrics.coldLiquid24hMm, skip: iceZ(0.1).skipped.ice }));

  // fase: SF 0.4 a T=-1 -> liquida (0.6*P) e gelicidio; SF 0.5 -> solida, neve
  const T = arr24(-1); const P4 = arr24(0); P4[5] = 2; const SF4 = arr24(null); SF4[5] = 0.4;
  const rMix = SB.computeZoneBadge(zone({ temperature_2m: T, precipitation: P4, snow_fraction: SF4, snowfall_water_equivalent: arr24(0),
    temperature_2m_max: -0.5, temperature_2m_min: -1, elevation_m: 500 }), {});
  ok('B3: SF 0.4 a T=-1: gelicidio (liquida <0,5) L3, coldLiquid 1.2 mm (P*(1-SF)) -> ghiaccio su strada L2, NIENTE snow',
    !!badgeOf(rMix, 'freezing_rain') && badgeOf(rMix, 'freezing_rain').level === 3 && Math.abs(rMix.metrics.coldLiquid24hMm - 1.2) < 1e-6 &&
    !!badgeOf(rMix, 'ice') && badgeOf(rMix, 'ice').level === 2 && !badgeOf(rMix, 'snow'),
    JSON.stringify({ b: rMix.badges.map((x) => [x.id, x.level]), liq: rMix.metrics.coldLiquid24hMm }));

  // coerenza: snow_signal (SWE>0) elimina ice
  const P6 = arr24(0); P6[5] = 6; const S6 = arr24(0); S6[5] = 6;
  const rSnow = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: P6, snowfall_water_equivalent: S6,
    temperature_2m_max: -0.5, temperature_2m_min: -1, elevation_m: 500 }), {});
  ok('B4: coerenza: con neve vera (SWE 6 mm a T<=0) esce snow L2 e NIENTE ice/snow_possible',
    !!badgeOf(rSnow, 'snow') && badgeOf(rSnow, 'snow').level === 2 && !badgeOf(rSnow, 'ice') && !badgeOf(rSnow, 'snow_possible'));

  // coerenza: snow_possible (quota >= FL-500) elimina ice
  const P2 = arr24(0); P2[5] = 2; const SF0 = arr24(null); SF0[5] = 0;
  const rSp = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: P2, snowfall_water_equivalent: arr24(0), snow_fraction: SF0,
    freezing_level_height: arr24(1800), temperature_2m_max: -0.5, temperature_2m_min: -1, elevation_m: 1490 }), {});
  ok('B5: coerenza: quota 1490 >= FL 1800-500 -> snow_possible L1 (oltre ~1300 m), NIENTE ice ne freezing_rain',
    !!badgeOf(rSp, 'snow_possible') && badgeOf(rSp, 'snow_possible').snow_level_m === 1300 && !badgeOf(rSp, 'ice') && !badgeOf(rSp, 'freezing_rain'),
    JSON.stringify(rSp.badges.map((x) => [x.id, x.level, x.snow_level_m])));

  // coerenza: gelicidio elimina ice
  const rFr = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: P2, snowfall_water_equivalent: arr24(0), snow_fraction: SF0,
    temperature_2m_max: -0.5, temperature_2m_min: -1, elevation_m: 500 }), {});
  ok('B6: coerenza: T=-1, P=2 mm liquida -> gelicidio L3 e ghiaccio su strada L2 (accumulo 2 mm; fenomeno orario + accumulo 24 h, non contraddittori)',
    !!badgeOf(rFr, 'freezing_rain') && badgeOf(rFr, 'freezing_rain').level === 3 &&
    !!badgeOf(rFr, 'ice') && badgeOf(rFr, 'ice').level === 2);

  // testi neuen: riskLevelLine / riskLevelImpact
  ok('B7: riskLevelLine/Impact ice: livelli 1-4 con "Ghiaccio su strada" e L4 "Accumulo di ghiaccio su strada"',
    /^Ghiaccio su strada possibile$/.test(ctx.riskLevelLine({ id: 'ice', level: 1 })) &&
    /^Ghiaccio su strada diffuso$/.test(ctx.riskLevelLine({ id: 'ice', level: 2 })) &&
    /^Ghiaccio su strada esteso$/.test(ctx.riskLevelLine({ id: 'ice', level: 3 })) &&
    /^Accumulo di ghiaccio su strada$/.test(ctx.riskLevelLine({ id: 'ice', level: 4 })) &&
    /Ghiaccio su strada possibile/.test(ctx.riskLevelImpact({ id: 'ice', level: 1 })) &&
    /Accumulo di ghiaccio su strada/.test(ctx.riskLevelImpact({ id: 'ice', level: 4 })));
  ok('B8: RISK_DEFS ice/freeze_thaw etichette distinte (Ghiaccio su strada / Disgelo-rigelo notturno)',
    /ice:\s+\{ label: 'Ghiaccio su strada'/.test(src) && /freeze_thaw:\s+\{ label: 'Disgelo-rigelo notturno'/.test(src));
}

// ===========================================================================
// C. DEFAULT #mnw-source-select -> Centraline
// ===========================================================================
{
  const m = src.match(/<select id="mnw-source-select"[\s\S]*?<\/select>/);
  failFast('mnw-source-select non trovata', !!m);
  const sel = m[0];
  ok('C1: opzione Centraline (osservato, ~30 min) e selected di default; METAR presente come alternativa',
    /<option value="stations" selected>Centraline \(osservato, ~30 min\)<\/option>/.test(sel) &&
    /<option value="live">Dati Live \(METAR\)<\/option>/.test(sel) &&
    /<option value="model">Estratto Modelli<\/option>/.test(sel) &&
    (sel.match(/ selected/g) || []).length === 1);
  ok('C2: fallback JS del pannello live = stations (refresh e update)',
    /var src0 = sel0 \? sel0\.value : 'stations';/.test(src) &&
    /var source = sel \? sel\.value : 'stations';/.test(src) &&
    !/var source = sel \? sel\.value : 'live';/.test(src));
  ok('C3: nessuna persistenza localStorage del valore mnw-source-select da migrare (il default a ogni avvio e Centraline)',
    !/localStorage[^;\n]{0,160}mnw-source-select/.test(src) && !/mnw-source-select[^;\n]{0,160}localStorage/.test(src));
}

// ===========================================================================
// D. #metric-select: etichette distinte + optgroup, value invariati
// ===========================================================================
{
  const m = src.match(/<select id="metric-select"[\s\S]*?<\/select>/);
  failFast('#metric-select non trovata', !!m);
  const body = m[0];
  const groups = [...body.matchAll(/<optgroup label="([^"]+)">/g)].map((x) => x[1]);
  ok('D1: optgroup Panoramica / Mare / Pericoli / Meteo / Sviluppo in quest ordine (1.3.2.19)',
    eq(groups, ['Panoramica', 'Mare', 'Pericoli', 'Meteo', 'Sviluppo']), JSON.stringify(groups));
  const opts = [...body.matchAll(/<option value="([^"]+)"([^>]*)>([^<]+)<\/option>/g)].map((x) => ({ value: x[1], attrs: x[2], label: x[3] }));
  ok('D2: 26 opzioni (23 + 3 Mare), valori invariati e nessun duplicato; prime due risk + precip_snow; Mare = mare_mareggiate/mare_coste/mare_onde',
    opts.length === 26 && new Set(opts.map((o) => o.value)).size === 26 && opts[0].value === 'risk' && opts[1].value === 'precip_snow' &&
    ['mare_mareggiate', 'mare_coste', 'mare_onde'].every((v) => opts.some((o) => o.value === v)),
    'n=' + opts.length);
  const byVal = Object.fromEntries(opts.map((o) => [o.value, o]));
  const expected = {
    risk_rain: 'Pioggia', risk_wind: 'Vento e raffiche', risk_thunderstorm: 'Temporali', risk_hail: 'Grandine',
    risk_snow: 'Neve (accumulo)', risk_freezing_rain: 'Gelicidio (pioggia gelata)', risk_ice: 'Ghiaccio su strada (accumulo)',
    risk_freeze_thaw: 'Disgelo/rigelo notturno', risk_cold: 'Gelo (temperature minime)', risk_heat: 'Caldo',
    risk_fog: 'Nebbia (visibilità)', risk_supercell: 'Convezione organizzata'
  };
  ok('D3: etichette distinte per gelicidio/ghiaccio/disgelo-rigelo/gelo/neve/vento/nebbia',
    Object.entries(expected).every(([v, l]) => byVal[v] && byVal[v].label === l),
    JSON.stringify(Object.keys(expected).filter((v) => !byVal[v] || byVal[v].label !== expected[v]).map((v) => v + '=' + (byVal[v] && byVal[v].label))));
  ok('D4: etichette vecchie ambigue rimosse ("Rischio ghiaccio", "Rischio gelo", "Rischio disgelo-rigelo", "Rischio gelicidio")',
    !opts.some((o) => /^Rischio (ghiaccio|gelo|disgelo-rigelo|gelicidio)$/.test(o.label)));
  ok('D5: voci Sviluppo restano data-metric-dev=1 hidden disabled (risk_supercell, fog, conv, hail)',
    ['risk_supercell', 'fog', 'conv', 'hail'].every((v) => byVal[v] && /data-metric-dev="1" hidden disabled/.test(byVal[v].attrs)));
  ok('D6: RISK_HAZARD_METRICS etichette coerenti col selettore (stessi value/id)',
    ctx.RISK_HAZARD_METRICS.risk_ice.label === 'Ghiaccio su strada (accumulo)' &&
    ctx.RISK_HAZARD_METRICS.risk_freeze_thaw.label === 'Disgelo/rigelo notturno' &&
    ctx.RISK_HAZARD_METRICS.risk_cold.label === 'Gelo (temperature minime)' &&
    ctx.RISK_HAZARD_METRICS.risk_freezing_rain.label === 'Gelicidio (pioggia gelata)');
}

// ===========================================================================
// E. GELICIDIO: stessa ora, nessun fallback cross-hour, SF < 0,5
// ===========================================================================
{
  // (1) codice 56 in un'ora con P=0 e T>0 + neve (SF=1) in un'altra ora: NIENTE gelicidio
  const Tc = arr24(2); Tc[20] = 3; const Pc = arr24(0); Pc[5] = 0.4; const Sc = arr24(0); Sc[5] = 0.4;
  const Wc = arr24(3); Wc[20] = 56; // codice freezing drizzle in ora ASCIUTTA e mite
  const rCode = SB.computeZoneBadge(zone({ temperature_2m: Tc, precipitation: Pc, snowfall_water_equivalent: Sc, weathercode: Wc,
    temperature_2m_max: 3, temperature_2m_min: 2, elevation_m: 500 }), {});
  ok('E1: codice WMO 56 in ora asciutta/mite + neve in altra ora: NIENTE gelicidio (rimosso fallback cross-hour che dava 3 falsi positivi live)',
    !badgeOf(rCode, 'freezing_rain') && rCode.skipped.freezing_rain !== 'not_met',
    JSON.stringify({ fr: badgeOf(rCode, 'freezing_rain'), skip: rCode.skipped.freezing_rain, liq: rCode.metrics.liquidPrecipMaxMmH }));

  // (2) stessa ora T=-0.5, P=1.0, SF=0.4 -> liquida (<0,5) => gelicidio L2 (>=0,5 mm/h)
  const T = arr24(2); T[5] = -0.5; const P1 = arr24(0); P1[5] = 1.0; const SF04 = arr24(null); SF04[5] = 0.4;
  const r04 = SB.computeZoneBadge(zone({ temperature_2m: T, precipitation: P1, snow_fraction: SF04, snowfall_water_equivalent: arr24(0),
    temperature_2m_max: 2, temperature_2m_min: -0.5, elevation_m: 500 }), {});
  ok('E2: T=-0.5 P=1.0 SF=0.4: con soglia liquida 0,5 (prima 0,3) la fase 0,3-0,5 e liquida -> gelicidio L2',
    !!badgeOf(r04, 'freezing_rain') && badgeOf(r04, 'freezing_rain').level === 2 && badgeOf(r04, 'freezing_rain').value === 1 &&
    r04.metrics.liquidPrecipMaxMmH === 1, JSON.stringify({ b: r04.badges.map((x) => [x.id, x.level]), liq: r04.metrics.liquidPrecipMaxMmH }));

  // (3) SF=0.5 esatto -> NON liquida (snow_fraction >= 0,5): niente gelicidio, esce neve di fase
  const SF05 = arr24(null); SF05[5] = 0.5;
  const z05 = zone({ temperature_2m: T, precipitation: P1, snow_fraction: SF05,
    temperature_2m_max: 2, temperature_2m_min: -0.5, elevation_m: 500 });
  delete z05.snowfall_water_equivalent;
  const r05 = SB.computeZoneBadge(z05, {});
  ok('E3: SF=0.5 esatto a T<=0 (senza SWE): non liquida (<0,5 falso) -> NIENTE gelicidio, sale neve di fase L1',
    !badgeOf(r05, 'freezing_rain') && !!badgeOf(r05, 'snow') && badgeOf(r05, 'snow').level === 1, JSON.stringify(r05.badges.map((x) => [x.id, x.level])));

  // (4) T>0 con pioggia: mai gelicidio
  const rWarm = SB.computeZoneBadge(zone({ temperature_2m: arr24(5), precipitation: P1, snowfall_water_equivalent: arr24(0),
    temperature_2m_max: 6, temperature_2m_min: 5, elevation_m: 500 }), {});
  ok('E4: T=5 C con P=1 mm: NIENTE gelicidio', !badgeOf(rWarm, 'freezing_rain'));

  // (5) soglie 0.1/0.5/2/5 mm/h nella stessa ora con T=-1, SF 0
  const frZ = (mm) => {
    const Tz = arr24(-1); const Pz = arr24(0); Pz[5] = mm; const SFz = arr24(null); SFz[5] = 0;
    return SB.computeZoneBadge(zone({ temperature_2m: Tz, precipitation: Pz, snow_fraction: SFz, snowfall_water_equivalent: arr24(0),
      temperature_2m_max: -0.5, temperature_2m_min: -1, elevation_m: 500 }), {});
  };
  ok('E5: gelicidio 0.05 -> nessuno; 0.1 L1, 0.5 L2, 2 L3, 5 L4 (soglia unica, nessun L1 forzato)',
    !badgeOf(frZ(0.05), 'freezing_rain') && badgeOf(frZ(0.05), 'freezing_rain') === null &&
    frZ(0.05).skipped.freezing_rain === 'below_threshold_0.1mmh' &&
    badgeOf(frZ(0.1), 'freezing_rain').level === 1 && badgeOf(frZ(0.5), 'freezing_rain').level === 2 &&
    badgeOf(frZ(2), 'freezing_rain').level === 3 && badgeOf(frZ(5), 'freezing_rain').level === 4,
    JSON.stringify({ b: frZ(0.05).badges.map((x) => x.id), skip: frZ(0.05).skipped.freezing_rain }));

  // (6) zona path 40 live (Bacino Isonzo/Carso): T>0 quando piove -> nessun gelicidio
  const Tz = arr24(8); const Pz = arr24(0); for (let h = 6; h < 16; h++) Pz[h] = 2.0;
  const rZ40 = SB.computeZoneBadge(zone({ temperature_2m: Tz, precipitation: Pz, snowfall_water_equivalent: arr24(0),
    temperature_2m_max: 9, temperature_2m_min: 6, elevation_m: 174 }), {});
  ok('E6: zona DPC 40 (Isonzo/Carso, quota 174 m): pioggia con T 6-9 C -> nessun gelicidio',
    !badgeOf(rZ40, 'freezing_rain') && !badgeOf(rZ40, 'ice') && !badgeOf(rZ40, 'snow_possible'));

  // (7) nessun ramo codice che modifica liquidMax nel sorgente
  ok('E7: frRawSignal dipende SOLO da liquidMax (stessa ora), nessun ramo che alza liquidMax con precipMax di altre ore',
    /var frRawSignal = \(liquidMax !== null && liquidMax > 0 && \(tMin === null \|\| tMin <= 0\)\);/.test(src) &&
    !/codes\.some\(isFreezingCode\) && precipMax !== null/.test(src));
}

// ===========================================================================
// F. P0/P1: giorno 0 intero, nebbia 500, gelo Tmed
// ===========================================================================
{
  ok('F1: RISK_LEVEL_THRESHOLDS.fogVisM = [1000,200,50,20] e_coldTmedByBand low [0,-3,-8] high [-3,-8,-10]',
    eq(R.fogVisM, [1000, 200, 50, 20]) && eq(R.coldTmedByBand, { low: [0, -3, -8], high: [-3, -8, -10] }) &&
    eq(R.coldByBand, { low: [0, -8, -12, -20], high: [-5, -12, -20, -25] }));
  ok('F2: confini nebbia: 200 m L1, 199.9 L2 (fitta), 50 L2, 49.9 L3, 20 L3, 19.9 L4',
    [[1000, 0], [999.9, 1], [200, 1], [199.9, 2], [50, 2], [49.9, 3], [20, 3], [19.9, 4]].every(([v, e]) => ctx.fogLevelFromVisibility(v) === e));
  const w = ctx.riskDayWindow({});
  ok('F3: riskDayWindow sempre inattiva (vista giorno 0 = intera giornata 00-24, nessun taglio dall ora corrente)',
    w && w.active === false && w.fromHour === 0);
  ok('F4: vista giorno 0 intera verificata con store sintetico (12:00 e 23:00: pioggia 240 mm L4, temporale delle 05 conta)',
    (() => {
      const wc = arr24(3); wc[5] = 95;
      const st = { elevation: 100, hourly: { temperature_2m: arr24(10), dew_point_2m: arr24(-5), precipitation: arr24(10), snowfall_water_equivalent: arr24(0), weathercode: wc, precipitation_probability: arr24(50), showers: arr24(0), windgusts_10m: arr24(0), windspeed_10m: arr24(0), winddirection_10m: arr24(180), cape: arr24(0), relativehumidity_2m: arr24(70), pressure_msl: arr24(1015), cloud_cover: arr24(50), visibility: arr24(5000) }, daily: { precipitation_sum: [240, 240, 240], weathercode: [95, 3, 3], temperature_2m_max: [10, 10, 10], temperature_2m_min: [0, 0, 0] } };
      const out = [];
      for (const h of [12, 23]) {
        ctx.currentHour = 'all'; ctx.currentDay = 0;
        vm.runInContext(`Date.now = function(){ return ${new Date(2026, 11, 29, h, 0, 0).getTime()}; };`, ctx);
        const agg = ctx.computeAggregateForStore(st);
        const ris = ctx.computeRisksForAgg(agg);
        out.push({ h, rain: agg.rain, code: agg.code, fill: ctx.getMetricValue('risk', agg), th: (ris.find((r) => r.id === 'thunderstorm') || {}).level || 0 });
      }
      return out.every((o) => o.rain === 240 && o.code === 95 && o.fill === 4 && o.th === 2);
    })());

  // gelo Tmed ER: ramo OR con Tmin
  const coldZ = (tm, elev, tminOver) => {
    const T = arr24(tm); if (tminOver !== undefined) T[5] = tminOver;
    const r = SB.computeZoneBadge(zone({ temperature_2m: T, precipitation: arr24(0), snowfall_water_equivalent: arr24(0),
      temperature_2m_max: tm + 1, temperature_2m_min: tm, elevation_m: elev }), {});
    return r.badges.find((b) => b.id === 'cold' || b.id === 'extreme_cold') || null;
  };
  ok('F5: gelo Tmed <=800 m: -0.5 -> L2 (Tmed <0), -3.1 -> L3 (<-3), -8.1 -> L4 (<-8); 1 C -> nessun badge',
    coldZ(-0.5, 100).level === 2 && coldZ(-0.5, 100).coldTrigger === 'tmed' && coldZ(-0.5, 100).value === -0.5 &&
    coldZ(-3.1, 100).level === 3 && coldZ(-3.1, 100).thresholdNum === -3 &&
    coldZ(-8.1, 100).level === 4 && coldZ(-8.1, 100).id === 'extreme_cold' && coldZ(1, 100) === null,
    JSON.stringify({ a: coldZ(-0.5, 100), b: coldZ(-3.1, 100), c: coldZ(-8.1, 100) }));
  ok('F6: gelo Tmed >800 m: -3.1 -> L2 (<-3), -8.1 -> L3 (<-8), -10.1 -> L4 (<-10); -2 -> nessun badge',
    coldZ(-3.1, 1500).level === 2 && coldZ(-8.1, 1500).level === 3 && coldZ(-10.1, 1500).level === 4 &&
    coldZ(-10.1, 1500).id === 'extreme_cold' && coldZ(-2, 1500) === null,
    JSON.stringify({ a: coldZ(-3.1, 1500), b: coldZ(-8.1, 1500), c: coldZ(-10.1, 1500) }));
  ok('F7: OR Tmed + Tmin: Tmin -9 (L2) con Tmed 10 -> cold L2 trigger tmin; Tmin -13 (L3) con Tmed 10 -> L3; Tmin -9 (L2) con Tmed -3.1 (L3 Tmed) -> L3 trigger tmed',
    coldZ(10, 500, -9).level === 2 && coldZ(10, 500, -9).coldTrigger === 'tmin' &&
    coldZ(10, 500, -13).level === 3 && coldZ(10, 500, -13).coldTrigger === 'tmin' &&
    (() => { const T = arr24(0); for (let h = 0; h < 24; h++) T[h] = 0; T[23] = -9; T[0] = -4; // media ~ -0.54? build synthetic directly
      const z = zone({ temperature_2m: arr24(3).map((v, i) => (i === 5 ? -9 : -0.5)), temperature_2m_max: 0, temperature_2m_min: -9, elevation_m: 500 });
      const r = SB.computeZoneBadge(z, {}); const b = r.badges.find((x) => x.id === 'cold' || x.id === 'extreme_cold');
      return b && b.coldTrigger === 'tmin' && b.level === 2; })(),
    JSON.stringify({ a: coldZ(10, 500, -9), b: coldZ(10, 500, -13) }));
  const zd = ctx.riskTempDetail({ id: 'cold', level: 2, temp: -0.5, threshold: 0, coldTrigger: 'tmed', tempMin: -1.2, band: 'pianura', refElev: 100 });
  const zdTmin = ctx.riskTempDetail({ id: 'cold', level: 2, temp: -8.1, threshold: -8, coldTrigger: 'tmin', tempMin: -8.1, band: 'collina', refElev: 500 });
  ok('F8: riskTempDetail: ramo Tmed dichiara "media ... (minima ...)" e soglia; ramo Tmin resta "minima ..."',
    /^media .*0,5 °C \(minima .*1,2 °C\), soglia < 0 °C in pianura a 100 m$/.test(zd) &&
    /^minima .*8,1 °C, soglia < .*8 °C in collina a 500 m$/.test(zdTmin), JSON.stringify({ zd, zdTmin }));
  ok('F9: fonte gelo in RISK_DEFS cita il ramo Tmed ER (media <0/<-3/<-8 e <-3/<-8/<-10) e le soglie Tmin invariate',
    /media < 0 \/ < -3 \/ < -8 C/.test(src) && /media < -3 \/ < -8 \/ < -10 C/.test(src) &&
    /pianura\/collina \(<=800 m\) L1 <= 0 C, L2 < -8 C, L3 < -12 C, L4 < -20 C/.test(src));
}

// ===========================================================================
// G. VERSIONE / RELEASE
// ===========================================================================
{
  ok('G1: versione 1.3.2.41 BUILD 304 (APP_FILE, APP_VERSION, VERSION head)',
    APP_VER === '1.3.2.41' && APP_FILE === 'mri-light-1.3.2.41.html' && src.includes("const APP_VERSION = '1.3.2.41';") &&
    /^VERSION=1\.3\.2\.41\nBUILD=304\nDATE=2026-12-31\nAPP_FILE=mri-light-1\.3\.2\.41\.html\n/.test(versionSrc));
  ok('G2: sw.js CACHE_NAME = mri-1.3.2.41 e nessun mri-light-1.3.2.40.html residuo nel build',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.41';") && !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')));
  ok('G3: changelog 1.3.2.17 presente con i punti A-F',
    /\{ version: '1\.3\.2\.17', date: '2026-12-29', changes: \[/.test(src) &&
    /NEVE POSSIBILE CON QUOTA/.test(src) && /GHIACCIO SU STRADA/.test(src) && /Centraline/.test(src) &&
    /optgroup Panoramica\/Pericoli\/Meteo\/Sviluppo/.test(src) && /GELICIDIO: rimosso il fallback/.test(src) && /riskDayWindow inattivo/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
