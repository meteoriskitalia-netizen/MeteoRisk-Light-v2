#!/usr/bin/env node
// TEST 1.3.2.9 (BUILD 272) - REVISIONE DELLE SOGLIE DEI RISCHI E COERENZA.
// Misura sul file attivo (APP_FILE di VERSION) con le funzioni REALI estratte:
//   A) tabella unica RISK_LEVEL_THRESHOLDS (nel modulo SnowIceBadge 3.2.0,
//      globale per l'app): valori attesi, nessuna vecchia soglia sparsa;
//   B) confini: pioggia 24h 20/50/90/130, 12h 20/45/80/110 e 1h 10/25/40/50; vento
//      uniforme 40/60/80/100; nebbia 1000/200/50/20 (1.3.2.41);
//   C) neve 24h per fascia 2/5/15/30 e 5/15/30/50 con gate per ora T<=0;
//      gelo per fascia; disgelo-rigelo 2/6/12/18; ghiaccio/gelicidio senza L1
//      forzato; snow_possible senza FL solo >800 m; caldo 35/38/39/40 + persistenza;
//   D) regole fill: massimo dei livelli >=2, L1 solo badge, esclusi info /
//      snow_possible / supercell OFF / vorticosi; temporali L3 solo organizzati
//      e niente L4 pubblico; coerenza badge<->fill;
//   E) finestra giorno 0 su badge e fill (12:00 / 18:00 / 23:00) con store sintetico;
//   F) dati mancanti = null/grigio (mai 0/verde), merge dual null-safe, shear null;
//   G) pannello/tooltip sui valori del punto che genera il livello (pointMax / driver);
//   H) legenda/tooltip/guida: regola vento per quota, nebbia 200/50/20, L1 non colora;
//   I) versione 1.3.2.9 BUILD 272, sw.js CACHE_NAME, changelog.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const APP_FILE = path.basename(HTML);
const APP_VER = APP_FILE.replace(/^mri-light-/, '').replace(/\.html$/, '');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' · ' + detail : ''}`);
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
    // dichiarazione multipla sulla stessa riga (es. var A = 1, B = 2;): esegue la riga intera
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
  'computeRisksForAgg', 'isRiskHazardMetric', 'riskHazardLevel'
];
const MAIN_VARS = [
  'CONV_POTENTIAL_LABEL', 'RISK_DEFS', 'RISK_IMPORTANCE', 'RISK_PLAIN_NAMES', 'RISK_LEVEL_WORD', 'GATE_LEVEL_WORD', 'RISK_HAZARD_METRICS',
  'CONV_CAPE_SAT', 'CONV_RH_DRY', 'CONV_WMS_MIN', 'ORG_WMS_MIN', 'ORG_SHEAR_MIN', 'ORG_SRH_MIN',
  'WIND_GUST_LEVEL_THRESHOLDS', 'SNOW_ICE_RISK_IDS', 'R2_COVERED_RISK_IDS',
  'FOG_DPD_SAT', 'FOG_DPD_DRY', 'FOG_WIND_CALM', 'FOG_WIND_MIXED', 'FOG_RH_LOW', 'FOG_RH_HIGH',
  'FOG_COLOR_MIN_SCORE', 'FOG_COLOR_MAX_WIND_KMH', 'FOG_COLOR_MIN_RH', 'RISK_BAND_COLORS', 'FOG_BAND_COLORS'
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
    var datasetState = { day0: '2026-12-27' };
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
const mainSrc = L.mainSrc;
const R = ctx.RISK_LEVEL_THRESHOLDS;
const SB = ctx.SnowIceBadge;
ok('loader: tutte le funzioni/variabili reali estratte (0 mancanti)', L.missing.length === 0, JSON.stringify(L.missing));
ok('RISK_LEVEL_THRESHOLDS globale esposta dal modulo SnowIceBadge (stessa tabella del modulo)', !!R && SB.RISK_THRESHOLDS === R && SB.THRESHOLDS && SB.THRESHOLDS.snow);

const setNow = (ms) => vm.runInContext('Date.now = function(){ return ' + ms + '; };', ctx);
const day0 = '2026-12-27';
vm.runInContext("var datasetState = { day0: '2026-12-27' };", ctx);
const [Y, M, D] = day0.split('-').map(Number);
const at = (hh, mm) => new Date(Y, M - 1, D, hh, mm || 0, 0).getTime();
const arr = (v, n = 72) => new Array(n).fill(v);
function mkStore(over) {
  over = over || {};
  const H = over.hourly || {}, Da = over.daily || {};
  return {
    elevation: over.elevation != null ? over.elevation : 100,
    hourly: Object.assign({
      temperature_2m: arr(2), dew_point_2m: arr(-5), precipitation: arr(0), snowfall_water_equivalent: arr(0),
      snowfall: arr(0), snow_depth: arr(0), weathercode: arr(3), precipitation_probability: arr(50), showers: arr(0),
      windgusts_10m: arr(45), windspeed_10m: arr(10), winddirection_10m: arr(180), cape: arr(0),
      relativehumidity_2m: arr(70), pressure_msl: arr(1015), cloud_cover: arr(50), visibility: arr(5000),
      freezing_level_height: arr(1500), dew_point_850hPa: arr(-20), dew_point_700hPa: arr(-30),
      relative_humidity_850hPa: arr(60), relative_humidity_700hPa: arr(50),
      lifted_index: arr(0), convective_inhibition: arr(0), k_index: arr(0)
    }, H),
    daily: Object.assign({
      precipitation_sum: [0, 0, 0], weathercode: [3, 3, 3], temperature_2m_max: [10, 10, 10], temperature_2m_min: [0, 0, 0]
    }, Da)
  };
}
function aggOf(o) {
  return Object.assign({ prob: 0, rain: 0, showers: 0, wind: 0, gusts: 0, code: 3, cape: 0,
    severeIndices: {}, hailMetrics: {}, hailSizeMetrics: null, tempMaxRef: null, tempMax: null, tempMinRef: null,
    tempMin: null, tempRefBand: null, fog: null, scLevel: 0, rh850: null, rh700: null, elevation: 100,
    dataMissing: false, heatPersistLevel: 0, r2Level: null, r2Reason: null }, o);
}
function lv(list, id) { const r = list.find((x) => x.id === id && !x.info); return r ? (r.level || 0) : 0; }
function riskOf(list, id) { return list.find((x) => x.id === id && !x.info) || null; }

// ===========================================================================
// A. TABELLA UNICA
// ===========================================================================
{
  const exp = {
    rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
    windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] },
    windBandsM: { pianuraMax: 300, collinaMax: 800 },
    fogVisM: [1000, 200, 50, 20],
    snowByBand: { low: [2, 5, 15, 30], high: [5, 15, 30, 50], veryhigh: [10, 30, 50, 70] }, snowBandSplitM: 800, snowBandSplitHighM: 1200,
    coldByBand: { low: [0, -8, -12, -20], high: [-5, -12, -20, -25] }, coldBandSplitM: 800,
    coldTmedByBand: { low: [0, -3, -8], high: [-3, -8, -10] },
    heatC: [35, 38, 39, 40], heatPersistThresholds: [37, 38, 39], heatPersistDays: 2,
    freezeThawH: [2, 6, 12, 18], iceMm24h: [0.2, 1, 5, 10], freezingRainMmH: [0.1, 0.5, 2, 5],
    thunderstorm: { organizedWms: 800, organizedSrh: 80, organizedCape: 150, organizedScp: 1, publicCap: 3 },
    convIndices: { kMin: 30, ttMin: 50, sweatMin: 250, minInstabilityCount: 2, pwatMinMm: 25, thetaEMinK: 330, lapse850_700MinCkm: 5.5, lapse700_500MinCkm: 6, possibleThunderLevel: 2 },
    fillMinLevel: 2
  };
  ok('A1: RISK_LEVEL_THRESHOLDS = tabella attesa (pioggia 24h/1h, vento UNIFORME 40/60/80/100 per ogni quota, nebbia 1000/200/50/20, gelo Tmed ER, neve 24h per fascia, gelo per fascia, caldo + persistenza, disgelo 2/6/12/18, ghiaccio, gelicidio, temporali, indici convettivi, fillMinLevel 2)',
    eq(R, exp), JSON.stringify(R).slice(0, 200));
  ok('A2: tabella definita UNA volta (var RISK_THRESHOLDS nel modulo SnowIceBadge) e nessuna vecchia tabella/array sparso nel sorgente',
    (src.match(/var RISK_THRESHOLDS = \{/g) || []).length === 1 &&
    !/RAIN_LEVEL_THRESHOLDS/.test(src) && !/levelsCm6h/.test(src) && !/FOG_VIS_L1/.test(src) &&
    !/\[1, 15, 45, 90\]/.test(src) && !/levelsC: \[0, -5, -10, -15\]/.test(src) && !/refreezeHours: \[2, 4, 8, 12\]/.test(src) &&
    !/WIND_GUST_LEVEL_THRESHOLDS\[/.test(src));
  ok('A3: le funzioni di livello leggono SOLO la tabella (riskLevelRainValue->riskThresholds; riskLevelWindValue->riskWindThresholdsFor; fog->riskThresholds().fogVisM; snow->RISK_THRESHOLDS.snowByBand; cold->RISK_THRESHOLDS.coldByBand; heat->heatC)',
    /function riskLevelRainValue\(rain, hourly\)[\s\S]{0,220}var levels = hourly \? riskThresholds\(\)\.rainHourly : riskThresholds\(\)\.rainDaily;/.test(mainSrc) &&
    /function riskLevelWindValue\(gusts, elev\)[\s\S]{0,160}riskWindThresholdsFor\(elev\)/.test(mainSrc) &&
    /function fogLevelFromVisibility\(vis\)[\s\S]{0,260}riskThresholds\(\)\.fogVisM/.test(mainSrc) &&
    /function snowLevel24h\(cm24, elevM\)[\s\S]{0,200}RISK_THRESHOLDS\.snowByBand/.test(src) &&
    /function coldLevelFor\(t, elevM\)[\s\S]{0,260}RISK_THRESHOLDS\.coldByBand/.test(src) &&
    /var _HT = riskThresholds\(\);/.test(mainSrc) && /heatTemp >= _HT\.heatC\[3\]/.test(mainSrc));
  ok('A4: WIND_GUST_LEVEL_THRESHOLDS = [25,40,60,80] resta UNA volta ma SOLO per i layer LIVE osservativi (windPrevThresholds/windPrevEventsFromStations), non per badge/fill rischi',
    (src.match(/var WIND_GUST_LEVEL_THRESHOLDS = \[25, 40, 60, 80\];/g) || []).length === 1 &&
    /function windPrevThresholds\(\)[\s\S]{0,260}WIND_GUST_LEVEL_THRESHOLDS/.test(src) &&
    /function windPrevLevel\(gustKmh\) \{[\s\S]{0,300}var t = windPrevThresholds\(\);/.test(src) &&
    !/riskLevelWindValue[\s\S]{0,300}WIND_GUST_LEVEL_THRESHOLDS/.test(src));
}

// ===========================================================================
// B. CONFINI DELLE SOGLIE (funzioni reali)
// ===========================================================================
{
  const rv = [[19.99, 0], [20, 0], [20.01, 1], [50, 1], [50.01, 2], [90, 2], [90.01, 3], [130, 3], [130.01, 4]];
  ok('B1: pioggia 24 h >20/50/90/130 mm (stretti)', rv.every(([v, e]) => ctx.riskLevelRainValue(v) === e));
  const rh = [[9.99, 0], [10, 0], [10.01, 1], [25, 1], [25.01, 2], [40, 2], [40.01, 3], [50, 3], [50.01, 4]];
  ok('B2: pioggia 1 h >10/25/40/50 mm/h (L4 50, finestra separata)', rh.every(([v, e]) => ctx.riskLevelRainValue(v, true) === e));
  const r12 = [[19.99, 0], [20, 0], [20.01, 1], [45, 1], [45.01, 2], [80, 2], [80.01, 3], [110, 3], [110.01, 4]];
  ok('B2b: pioggia 12 h >20/45/80/110 mm (stretti)', r12.every(([v, e]) => ctx.riskLevelRain12hValue(v) === e));
  ok('B2c: finestra 12 h: massimo scorrevole di 12 ore consecutive dentro il giorno; dato incompleto -> null',
    ctx.riskRain12hForStore({ hourly: { precipitation: arr(1) } }, 0, 'all') === 12 &&
    ctx.riskRain12hForStore({ hourly: { precipitation: arr(0) } }, 0, 'all') === 0 &&
    ctx.riskRain12hForStore({ hourly: { precipitation: arr(null) } }, 0, 'all') === null &&
    (() => { const p = arr(0); p[14] = 30; p[15] = 20; return ctx.riskRain12hForStore({ hourly: { precipitation: p } }, 0, 'all') === 50; })() &&
    ctx.riskRain12hForStore({ hourly: { precipitation: arr(1) } }, 0, 10) === null &&
    ctx.riskRain12hForStore({ hourly: { precipitation: arr(1) } }, 0, 11) === 12);
  ok('B3: fasce altimetriche descrittive (<300 pianura, 300-800 collina, >800 montagna; quota mancante -> pianura) ma soglie vento UNIFORMI 40/60/80/100 per ogni quota (1.3.2.16)',
    ctx.riskWindBandOf(299.9) === 'pianura' && ctx.riskWindBandOf(300) === 'collina' && ctx.riskWindBandOf(800) === 'collina' &&
    ctx.riskWindBandOf(800.1) === 'montagna' && ctx.riskWindBandOf(null) === 'pianura' &&
    eq(ctx.riskWindThresholdsFor(100), [40, 60, 80, 100]) && eq(ctx.riskWindThresholdsFor(500), [40, 60, 80, 100]) &&
    eq(ctx.riskWindThresholdsFor(1200), [40, 60, 80, 100]) && eq(ctx.riskWindThresholdsFor(null), [40, 60, 80, 100]));
  ok('B4: raffiche >40/60/80/100 km/h UNIFORMI per ogni quota (stretti) e casi del report: 117->L4, 97.2->L3, 70->L2, 45->L1',
    [[40, 0], [40.01, 1], [60, 1], [60.01, 2], [80, 2], [80.01, 3], [100, 3], [100.01, 4]].every(([v, e]) => [null, 100, 500, 1500].every((el) => ctx.riskLevelWindValue(v, el) === e)) &&
    ctx.riskLevelWindValue(117, 2295) === 4 && ctx.riskLevelWindValue(97.2, 2295) === 3 &&
    ctx.riskLevelWindValue(70, 500) === 2 && ctx.riskLevelWindValue(45, 100) === 1 &&
    ctx.riskLevelWindValue(117, 100) === 4 && ctx.riskLevelWindValue(97.2, 500) === 3);
  ok('B5: nebbia <1000 (L1) / <200 (L2, 1.3.2.41) / <50 (L3) / <20 (L4) m',
    [[1200, 0], [1000, 0], [999.9, 1], [200, 1], [199.9, 2], [50, 2], [49.9, 3], [20, 3], [19.9, 4], [0, 4]].every(([v, e]) => ctx.fogLevelFromVisibility(v) === e));
  ok('B6: prob>60% da sola = badge informativo (non L1, non fill); solo accumulo genera L1 pioggia',
    ctx.riskLevelRainBadge({ prob: 61, rain: 0 }) === 0 && ctx.riskLevelRainBadge({ rain: 20.01 }) === 1 &&
    ctx.riskLevelRainBadge({ rain: 0.5, showers: 0.5, prob: 80 }) === 0);
  ok('B7: ragioni con unita\' (mm/24h, mm/h) e vento SENZA fascia altimetrica (soglie uniformi: 60 km/h a ogni quota)',
    ctx.riskRainReason({}, 2, false) === 'pioggia oltre 50 mm/24h' && ctx.riskRainReason({}, 2, true) === 'pioggia oltre 25 mm/h' &&
    ctx.riskWindReason(2, 100) === 'raffiche oltre 60 km/h' &&
    ctx.riskWindReason(2, 500) === 'raffiche oltre 60 km/h' &&
    ctx.riskWindReason(2, 1500) === 'raffiche oltre 60 km/h' &&
    ctx.riskWindReason(4, 2295) === 'raffiche oltre 100 km/h' && ctx.riskWindReason(3, 2295) === 'raffiche oltre 80 km/h');
  ok('B8: badge pioggia combina 24h/1h con la finestra 12h (45.1 mm/12h -> L2; 5 mm/24h + 50 mm/12h -> L2; 111 mm/12h -> L4)',
    ctx.riskLevelRainBadge({ rain: 5, rain12h: 45.1 }) === 2 && ctx.riskLevelRainBadge({ rain: 5, rain12h: 50 }) === 2 &&
    ctx.riskLevelRainBadge({ rain: 5, rain12h: 111 }) === 4 && ctx.riskLevelRainBadge({ rain: 5, rain12h: 10 }) === 0 &&
    ctx.riskR2Reason({ rain: 5, rain12h: 50 }) === 'pioggia oltre 45 mm/12h');
  ok('B9: riskLevelR2 usa la pioggia 12h (5 mm/24h + 50 mm/12h -> 2) e resta 0 con dati 12h null',
    ctx.riskLevelR2({ rain: 5, rain12h: 50 }) === 2 && ctx.riskLevelR2({ rain: 5, rain12h: 50 }, true) === 2 &&
    ctx.riskLevelR2({ rain: 5, rain12h: null }) === 0);
}

// ===========================================================================
// C. SNOW_ICE_BADGE 3.2.0: neve 24h per fascia + gate per ora, gelo per fascia,
//    disgelo 2/6/12/18, niente L1 forzati, snow_possible senza FL >800 m
// ===========================================================================
{
  const arr24 = (v) => Array(24).fill(v);
  function zone(over) {
    return Object.assign({
      temperature_2m: arr24(2), precipitation: arr24(0), snowfall_water_equivalent: arr24(0),
      dew_point_2m: arr24(-40), weathercode: arr24(3), temperature_2m_max: 2, temperature_2m_min: 2, elevation_m: 500
    }, over);
  }
  function badgeOf(res, id) { return (res.badges || []).find((b) => b.id === id) || null; }
  ok('C0: modulo 3.2.0, tabella neve 24h 2/5/15/30 (<=800 m), 5/15/30/50 (800-1200 m) e 10/30/50/70 (>1200 m), gelo 0/-8/-12/-20 e -5/-12/-20/-25, disgelo 2/6/12/18',
    SB.VERSION === '3.2.0' && eq(SB.THRESHOLDS.snow.levelsCm24hLow, [2, 5, 15, 30]) && eq(SB.THRESHOLDS.snow.levelsCm24hHigh, [5, 15, 30, 50]) &&
    eq(SB.THRESHOLDS.snow.levelsCm24hVeryHigh, [10, 30, 50, 70]) && SB.THRESHOLDS.snow.bandSplitHighM === 1200 &&
    eq(SB.THRESHOLDS.cold.levelsC, [0, -8, -12, -20]) && eq(SB.THRESHOLDS.cold.levelsCMontagna, [-5, -12, -20, -25]) &&
    eq(SB.THRESHOLDS.freeze_thaw.refreezeHours, [2, 6, 12, 18]));
  // neve: SWE in ore T<=0
  const P3 = arr24(0); P3[5] = 3; const S3 = arr24(0); S3[5] = 3;
  const low3 = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: P3, snowfall_water_equivalent: S3, temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 500 }), {});
  const high3 = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: P3, snowfall_water_equivalent: S3, temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 1500 }), {});
  ok('C1: neve 3 mm/24h a quota 500 m (<=800) -> L1; a 1500 m (>1200, alta montagna) -> nessun badge (sotto 10)',
    badgeOf(low3, 'snow') && badgeOf(low3, 'snow').level === 1 && badgeOf(low3, 'snow').value === 3 && low3.metrics.snowBand === 'low' &&
    !badgeOf(high3, 'snow') && high3.skipped.snow === 'below_threshold' && high3.metrics.snowBand === 'veryhigh');
  const cfg = [[2, 1], [5, 2], [15, 3], [30, 4]];
  let snowOk = true;
  for (const [mm, lvl] of cfg) {
    const p = arr24(0); p[5] = mm; const s = arr24(0); s[5] = mm;
    const r = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: p, snowfall_water_equivalent: s, temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 500 }), {});
    if (!badgeOf(r, 'snow') || badgeOf(r, 'snow').level !== lvl) snowOk = false;
  }
  ok('C2: neve 24h pianura/collina: 2/5/15/30 -> L1/L2/L3/L4', snowOk);
  const cfgH = [[5, 1], [15, 2], [30, 3], [50, 4]];
  let snowHOk = true;
  for (const [mm, lvl] of cfgH) {
    const p = arr24(0); p[5] = mm; const s = arr24(0); s[5] = mm;
    const r = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: p, snowfall_water_equivalent: s, temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 1000 }), {});
    if (!badgeOf(r, 'snow') || badgeOf(r, 'snow').level !== lvl || r.metrics.snowBand !== 'high') snowHOk = false;
  }
  ok('C3: neve 24h montagna 800-1200 m: 5/15/30/50 -> L1/L2/L3/L4', snowHOk);
  const cfgVH = [[10, 1], [30, 2], [50, 3], [70, 4]];
  let snowVHOk = true;
  for (const [mm, lvl] of cfgVH) {
    const p = arr24(0); p[5] = mm; const s = arr24(0); s[5] = mm;
    const r = SB.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: p, snowfall_water_equivalent: s, temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 1500 }), {});
    if (!badgeOf(r, 'snow') || badgeOf(r, 'snow').level !== lvl || r.metrics.snowBand !== 'veryhigh') snowVHOk = false;
  }
  ok('C3b: neve 24h alta montagna >1200 m: 10/30/50/70 -> L1/L2/L3/L4 (fascia ER)', snowVHOk);
  // gate PER ORA: SWE 3 mm in ora calda (T=3) -> nessun accumulo; 2 mm freddi + 2 mm caldi = 2 (non 4)
  const Tw = arr24(3); const Pw = arr24(0); Pw[5] = 3; const Sw = arr24(0); Sw[5] = 3;
  const warm = SB.computeZoneBadge(zone({ temperature_2m: Tw, precipitation: Pw, snowfall_water_equivalent: Sw, temperature_2m_max: 4, temperature_2m_min: 3 }), {});
  ok('C4: gate per ora: SWE 3 mm in ora con T=3 (>0) NON conta -> nessun badge snow, skipped snow_only_in_warm_hours',
    !badgeOf(warm, 'snow') && warm.metrics.swe24hColdMm === null && warm.skipped.snow === 'snow_only_in_warm_hours', JSON.stringify(warm.skipped.snow));
  const Tc = arr24(-2); Tc[5] = -1; Tc[10] = 3;
  const Pm = arr24(0); Pm[5] = 2; Pm[10] = 2; const Sm = arr24(0); Sm[5] = 2; Sm[10] = 2;
  const mixed = SB.computeZoneBadge(zone({ temperature_2m: Tc, precipitation: Pm, snowfall_water_equivalent: Sm, temperature_2m_max: 3, temperature_2m_min: -2, elevation_m: 500 }), {});
  ok('C5: gate per ora: 2 mm in ora T=-1 + 2 mm in ora T=3 -> accumulo 24h freddo = 2 mm (L1), NON 4 (che sarebbe L2)',
    mixed.metrics.swe24hColdMm === 2 && badgeOf(mixed, 'snow') && badgeOf(mixed, 'snow').level === 1, JSON.stringify([mixed.metrics.swe24hColdMm, mixed.badges.map((b) => [b.id, b.level])]));
  // sola fase nella stessa ora T<=0 -> L1 dichiarato
  const Pph = arr24(0); Pph[5] = 0.5; const SFph = arr24(0); SFph[5] = 1;
  const zPh = zone({ temperature_2m: arr24(-1), precipitation: Pph, snow_fraction: SFph, temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 900 });
  delete zPh.snowfall_water_equivalent;
  const ph = SB.computeZoneBadge(zPh, {});
  ok('C6: sola fase neve stessa ora T<=0 (senza SWE) -> snow L1 dichiarato (sweAvailable false)',
    badgeOf(ph, 'snow') && badgeOf(ph, 'snow').level === 1 && ph.metrics.sweAvailable === false && ph.metrics.swe24hColdMm === 0);
  // gelo per fascia
  const cold = (tmin, elev) => {
    // 1.3.2.17 - Tmin isolata: un solo valore minimo, altre ore miti (Tmed > 0),
    // cosi' il ramo Tmed (ER) non interferisce con la verifica delle soglie Tmin.
    const Tc = arr24(15); Tc[5] = tmin;
    const r = SB.computeZoneBadge(zone({ temperature_2m: Tc, temperature_2m_max: tmin + 1, temperature_2m_min: tmin, elevation_m: elev }), {});
    return r.badges.find((b) => b.id === 'cold' || b.id === 'extreme_cold') || null;
  };
  ok('C7: gelo pianura/collina (<=800 m) 0/-8/-12/-20: -0.5 L1, -7.9 L1, -8.1 L2, -12.1 L3, -20.1 L4 (extreme_cold)',
    cold(-0.5, 100).level === 1 && cold(-0.5, 100).id === 'cold' && cold(-7.9, 500).level === 1 &&
    cold(-8.1, 500).level === 2 && cold(-12.1, 500).level === 3 && cold(-20.1, 500).level === 4 && cold(-20.1, 500).id === 'extreme_cold');
  ok('C8: gelo montagna (>800 m) -5/-12/-20/-25: -4 nessun badge, -5.1 L1, -12.1 L2, -20.1 L3, -25.1 L4 (extreme_cold)',
    cold(-4, 1500) === null && cold(-5.1, 1500).level === 1 && cold(-12.1, 1500).level === 2 &&
    cold(-20.1, 1500).level === 3 && cold(-25.1, 1500).level === 4 && cold(-25.1, 1500).id === 'extreme_cold');
  ok('C9: gelo: fascia e soglia riportate nel badge (collina 500 m -8.1: thresholdNum -8, bandIt collina; 100 m -0.5: pianura; montagna -5.1: -5, montagna)',
    cold(-8.1, 500).thresholdNum === -8 && cold(-8.1, 500).bandIt === 'collina' && cold(-0.5, 100).bandIt === 'pianura' &&
    cold(-5.1, 1500).thresholdNum === -5 && cold(-5.1, 1500).bandIt === 'montagna');
  // disgelo-rigelo 2/6/12/18
  const ft = (h) => SB.computeBadgeFromMetrics({ tMin: -2, precipMaxMmH: 0, refreezeHours: h, tMaxDaily: 5, tMinDaily: -2, snowOnGroundCm: 5, elevationM: 500 }, {});
  ok('C10: disgelo-rigelo 2/6/12/18 h -> L1/L2/L3/L4; 1.5 h -> nessun badge (soglia 2)',
    badgeOf(ft(2), 'freeze_thaw').level === 1 && badgeOf(ft(6), 'freeze_thaw').level === 2 && badgeOf(ft(12), 'freeze_thaw').level === 3 &&
    badgeOf(ft(18), 'freeze_thaw').level === 4 && !badgeOf(ft(1.5), 'freeze_thaw'));
  // ghiaccio: nessun L1 forzato a 0 mm
  const iceB = (r24) => SB.computeBadgeFromMetrics({ tMin: -1, precipMaxMmH: 0, coldLiquid24hMm: r24, elevationM: 500 }, {});
  ok('C11: ghiaccio 0.2/1/5/10 mm/24h (accumulo liquido a T<=0): 0 mm e 0.1 mm -> nessun badge (niente L1 forzato); 0.2 L1, 1 L2, 5 L3, 10 L4; etichette Ghiaccio su strada',
    !badgeOf(iceB(0), 'ice') && !badgeOf(iceB(0.1), 'ice') && iceB(0.1).skipped.ice === 'below_threshold_0.2mm24h' &&
    badgeOf(iceB(0.2), 'ice').level === 1 && badgeOf(iceB(1), 'ice').level === 2 && badgeOf(iceB(5), 'ice').level === 3 && badgeOf(iceB(10), 'ice').level === 4 &&
    badgeOf(iceB(10), 'ice').description === 'Accumulo di ghiaccio su strada');
  // gelicidio: nessun L1 forzato sotto 0.1 mm/h
  const frB = (l) => SB.computeBadgeFromMetrics({ tMin: -1, precipMaxMmH: 2, liquidPrecipMaxMmH: l, elevationM: 500 }, {});
  ok('C12: gelicidio 0.1/0.5/2/5 mm/h: 0.05 -> nessun badge (non piu\' L1 forzato); 0.1 L1, 0.5 L2, 2 L3, 5 L4',
    !badgeOf(frB(0.05), 'freezing_rain') && frB(0.05).skipped.freezing_rain === 'below_threshold_0.1mmh' &&
    badgeOf(frB(0.1), 'freezing_rain').level === 1 && badgeOf(frB(0.5), 'freezing_rain').level === 2 &&
    badgeOf(frB(2), 'freezing_rain').level === 3 && badgeOf(frB(5), 'freezing_rain').level === 4);
  // snow_possible senza FL: solo >800 m
  function cw(elev, fl) {
    const T = arr24(2); T[5] = -1; const Pz = arr24(0); Pz[5] = 2; const SF = arr24(null); SF[5] = 0;
    const z = zone({ temperature_2m: T, precipitation: Pz, snowfall_water_equivalent: arr24(0), snow_fraction: SF, temperature_2m_max: 2, temperature_2m_min: -1, elevation_m: elev });
    if (fl != null) z.freezing_level_height = arr24(fl);
    return SB.computeZoneBadge(z, {});
  }
  const spLow = cw(500, null), sp800 = cw(800, null), sp801 = cw(801, null), sp1200 = cw(1200, null);
  ok('C13: snow_possible senza FL: 500 m e 800 m NIENTE (elevation_not_above_800_no_fl); 801 m e 1200 m presente',
    !badgeOf(spLow, 'snow_possible') && spLow.skipped.snow_possible === 'elevation_not_above_800_no_fl' &&
    !badgeOf(sp800, 'snow_possible') && sp800.skipped.snow_possible === 'elevation_not_above_800_no_fl' &&
    !!badgeOf(sp801, 'snow_possible') && !!badgeOf(sp1200, 'snow_possible'));
  const spFlLow = cw(1200, 2000), spFlOk = cw(1500, 2000);
  ok('C14: snow_possible con FL 2000: quota 1200 (<FL-500) NIENTE (elevation_below_snow_level); 1500 (=FL-500) presente',
    !badgeOf(spFlLow, 'snow_possible') && spFlLow.skipped.snow_possible === 'elevation_below_snow_level' && !!badgeOf(spFlOk, 'snow_possible'));
  ok('C15: snow_possible resta badge euristico value/unit null, heuristic true, label Neve possibile',
    sp1200.badges.find((b) => b.id === 'snow_possible').heuristic === true && sp1200.badges.find((b) => b.id === 'snow_possible').value === null &&
    sp1200.badges.find((b) => b.id === 'snow_possible').unit === null && sp1200.badges.find((b) => b.id === 'snow_possible').label === 'Neve possibile');
  // caldo: persistenza 2 giorni
  ctx.currentDay = 0;
  const hp = (arrT) => ctx.heatPersistenceLevel({ _tempRef: { tmax: arrT } });
  ok('C16: caldo persistenza 2 giorni (>=37/38/39 C su due giorni consecutivi) -> 0 / L2 / L3 / L4',
    hp([36, 40, 30]) === 0 && hp([37, 37, 30]) === 2 && hp([38, 38, 30]) === 3 && hp([39, 39, 30]) === 4 && hp([40, 36, 36]) === 0 && hp([30, 39, 39]) === 0);
  ctx.currentDay = 1;
  ok('C17: persistenza guarda il giorno selezionato e un vicino (giorno 1: [30,39,39] -> L4; [39,30,39] solo giorni lontani -> 0)',
    hp([30, 39, 39]) === 4 && hp([39, 30, 39]) === 0);
  ctx.currentDay = 0;
}

// ===========================================================================
// D. REGOLE FILL (massimo, L1 solo badge, esclusioni, temporali)
// ===========================================================================
{
  ctx.isSviluppoActive = false; ctx.currentHour = 'all'; ctx.currentDay = 0;
  setNow(at(0, 0));
  function evalAgg(agg) {
    const risks = ctx.computeRisksForAgg(agg);
    const summary = ctx.computeZoneRiskSummary(agg);
    const fill = ctx.getMetricValue('risk', agg);
    return { risks, summary, fill };
  }
  // L1 solo badge: nebbia L1 -> fill 0
  const fog1 = evalAgg(aggOf({ fog: { level: 1, source: 'visibility', visibility: 500, levelHour: 3, score: 80 } }));
  ok('D1: nebbia L1 (<1000 m) = solo badge: computeZoneRiskSummary 0 componenti, fill 0 (verde), non colora',
    lv(fog1.risks, 'fog') === 1 && fog1.summary.components.length === 0 && fog1.summary.level === 0 && fog1.fill === 0);
  const fog2 = evalAgg(aggOf({ fog: { level: 2, source: 'visibility', visibility: 150, levelHour: 3, score: 80 } }));
  ok('D2: nebbia L2 (<200 m) entra nel fill (livello 2, componente fog)',
    fog2.summary.level === 2 && fog2.fill === 2 && fog2.summary.driverId === 'fog');
  // massimo, non somma
  const maxAgg = evalAgg(aggOf({ fog: { level: 2, source: 'visibility', visibility: 150, levelHour: 3, score: 80 }, gusts: 85 }));
  ok('D3: rischio complessivo = MASSIMO dei pericoli (nebbia L2 + raffiche L3 -> 3, non 5)',
    maxAgg.summary.level === 3 && maxAgg.fill === 3 && maxAgg.summary.components.length === 2 &&
    /massimo dei livelli, non una somma/.test(ctx.riskDriverLine(aggOf({ fog: { level: 2, source: 'visibility', visibility: 150, levelHour: 3, score: 80 }, gusts: 85 }), maxAgg.risks)));
  // info fuori dal fill
  const infoRain = evalAgg(aggOf({ prob: 80, rain: 5 }));
  ok('D4: pioggia sub-soglia / prob>60% = info:true, fuori dal fill (0 componenti, fill 0)',
    infoRain.risks.some((r) => r.id === 'rain' && r.info) && lv(infoRain.risks, 'rain') === 0 && infoRain.summary.components.length === 0 && infoRain.fill === 0);
  const thunderPoss = evalAgg(aggOf({ cape: 600, hailMetrics: { li: -4 }, showers: 0.5, prob: 20 }));
  ok('D5: temporale possibile (rovescio + CAPE 600 LI -4) = info:true (badge grigio), fuori dal fill',
    thunderPoss.risks.some((r) => r.id === 'thunderstorm' && r.info && r.poss) && lv(thunderPoss.risks, 'thunderstorm') === 0 &&
    thunderPoss.summary.components.every((c) => c.id !== 'thunderstorm') && thunderPoss.fill === 0, JSON.stringify(thunderPoss.risks.map((r) => [r.id, r.level, !!r.info])));
  // temporale attivo: L2 senza organizzazione, L3 solo organizzato
  const thPlain = evalAgg(aggOf({ code: 95, cape: 500 }));
  const thScp03 = evalAgg(aggOf({ code: 95, cape: 500, severeIndices: { scp: 0.3 } }));
  const thWms = evalAgg(aggOf({ code: 95, cape: 500, hailMetrics: { wmaxshear: 800 } }));
  const thSrh = evalAgg(aggOf({ code: 95, cape: 150, severeIndices: { srh3: 80, shear06: 18, scp: 0 } }));
  ok('D6: temporale attivo (codice 95) L2; L3 SOLO con ambiente organizzato (WMS>=800, SRH>=80+CAPE>=150, o SCP>=1); SCP 0.3 NON basta piu\'',
    lv(thPlain.risks, 'thunderstorm') === 2 && lv(thScp03.risks, 'thunderstorm') === 2 &&
    lv(thWms.risks, 'thunderstorm') === 3 && lv(thSrh.risks, 'thunderstorm') === 3 && thWms.fill === 3);
  // supercell OFF escluso dal fill; ON (meso) livello 5
  const supAgg = aggOf({ code: 95, cape: 1000, rain: 2, severeIndices: { shear06: 25, srh3: 150, scp: 2 }, hailMetrics: { wmaxshear: 1500 } });
  ctx.isSviluppoActive = false;
  const supOff = evalAgg(supAgg);
  ok('D7: Sviluppo OFF: supercell (convezione organizzata evento) NON entra nel fill (componenti senza supercell, driver thunderstorm L3, fill 3)',
    supOff.risks.some((r) => r.id === 'supercell' && r.level === 3 && r.convEvent) &&
    supOff.summary.components.every((c) => c.id !== 'supercell') && supOff.summary.driverId === 'thunderstorm' && supOff.fill === 3,
    JSON.stringify(supOff.summary.components.map((c) => c.id + ':' + c.level)));
  ctx.isSviluppoActive = true;
  const supOn = evalAgg(supAgg);
  ok('D8: Sviluppo ON: mesociclone L5 (supercell) entra nel fill (fill 5, driver supercell, thunderstorm L4)',
    supOn.risks.some((r) => r.id === 'supercell' && r.level === 5) && supOn.summary.level === 5 && supOn.fill === 5 &&
    supOn.summary.driverId === 'supercell' && lv(supOn.risks, 'thunderstorm') === 4);
  ctx.isSviluppoActive = false;
  // snow_possible: solo badge, fuori dal fill
  const T = arr(2); T[15] = -1; const P = arr(0); P[15] = 2; const SF = arr(null); SF[15] = 0;
  const storeSP = mkStore({
    elevation: 1200,
    hourly: { temperature_2m: T, precipitation: P, snowfall_water_equivalent: arr(0), snow_fraction: SF, windgusts_10m: arr(0), windspeed_10m: arr(0), dew_point_2m: arr(-10), visibility: arr(6000) },
    daily: { temperature_2m_max: [2, 2, 2], temperature_2m_min: [-1, -1, -1], precipitation_sum: [2, 0, 0], weathercode: [3, 3, 3] }
  });
  const aggSP = ctx.computeAggregateForStore(storeSP);
  const spRisks = ctx.computeRisksForAgg(aggSP);
  const spSum = ctx.computeZoneRiskSummary(aggSP);
  ok('D9: snow_possible (euristica, solo badge): presente nei rischi (heuristic true), ESCLUSO dai componenti fill, colore verde (fill 0)',
    spRisks.some((r) => r.id === 'snow_possible' && r.heuristic === true && r.level === 1) &&
    spSum.components.every((c) => c.id !== 'snow_possible') && spSum.level === 0 && ctx.getMetricValue('risk', aggSP) === 0,
    JSON.stringify({ risks: spRisks.map((r) => [r.id, r.level, !!r.heuristic]), comps: spSum.components.map((c) => c.id), fill: ctx.getMetricValue('risk', aggSP) }));
  // coerenza badge <-> fill circolare per pioggia/vento/Vento per quota
  const cohCases = [
    [{ rain: 20 }, 0], [{ rain: 20.1 }, 1], [{ rain: 51 }, 2], [{ rain: 91 }, 3], [{ rain: 131 }, 4],
    [{ gusts: 40 }, 0], [{ gusts: 41 }, 1], [{ gusts: 61 }, 2], [{ gusts: 81 }, 3], [{ gusts: 101 }, 4],
    [{ gusts: 61, elevation: 500 }, 2], [{ gusts: 85, elevation: 1500 }, 3], [{ gusts: 121, elevation: 500 }, 4],
    [{ rain: 51, gusts: 85 }, 3], [{ prob: 80 }, 0], [{ prob: 80, showers: 1 }, 0],
    [{ rain: 5, rain12h: 45.1 }, 2], [{ rain: 5, rain12h: 111 }, 4], [{ rain: 5, rain12h: 10 }, 0]
  ];
  let cohOk = true; const bad = [];
  for (const [o, e] of cohCases) {
    const a = aggOf(o);
    const rl = ctx.riskLevelR2({ rain: a.rain, rain12h: a.rain12h, gusts: a.gusts, prob: a.prob, code: a.code, showers: a.showers }, false, a.elevation);
    const list = ctx.computeRisksForAgg(a).filter((r) => !r.info);
    const badgeMax = Math.max(lv(list, 'rain'), lv(list, 'wind'));
    if (rl !== e || badgeMax !== e) { cohOk = false; bad.push([o, e, rl, badgeMax]); }
  }
  ok('D10: badge pioggia/raffiche (+12h) e fill R2 coincidono su 19 casi (soglie uniformi 40/60/80/100 anche in quota, piu info)', cohOk, JSON.stringify(bad));
  const hailAgg = aggOf({ prob: 50, hailMetrics: { category: 'medium-large' }, hailSizeMetrics: { category: 'medium-large' } });
  const hailRisks = ctx.computeRisksForAgg(hailAgg);
  const hailSum = ctx.computeZoneRiskSummary(hailAgg);
  ok('D11: grandine (medium-large = L2) resta nei rischi/badge e nella metrica risk_hail, ma e\' ESCLUSA da Rischio complessivo/fill',
    lv(hailRisks, 'hail') === 2 && hailSum.components.every((c) => c.id !== 'hail') && hailSum.level === 0 &&
    ctx.getMetricValue('risk', hailAgg) === 0 && ctx.getMetricValue('risk_hail', hailAgg) === 2,
    JSON.stringify({ risks: hailRisks.map((r) => [r.id, r.level]), comps: hailSum.components.map((c) => c.id), riskHail: ctx.getMetricValue('risk_hail', hailAgg) }));
}

// ===========================================================================
// E. VISTA GIORNO 0 = GIORNATA INTERA 00-24 (nessun taglio dall'ora corrente);
//    VISTA ORARIA = sola ora selezionata (1.3.2.17)
// ===========================================================================
{
  ctx.isSviluppoActive = false; ctx.currentDay = 0; ctx.currentHour = 'all';
  const wcA = arr(3); wcA[5] = 95; // temporale SOLO alle 05: nella giornata intera conta sempre
  const st1 = mkStore({
    elevation: 100,
    hourly: { precipitation: arr(10), weathercode: wcA, windgusts_10m: arr(45), windspeed_10m: arr(10) },
    daily: { precipitation_sum: [240, 240, 240], weathercode: [95, 3, 3] }
  });
  function snap(store, hh, mm) {
    setNow(at(hh, mm || 0));
    ctx.currentHour = 'all';
    const agg = ctx.computeAggregateForStore(store);
    const risks = ctx.computeRisksForAgg(agg);
    const sum = ctx.computeZoneRiskSummary(agg);
    const fill = ctx.getMetricValue('risk', agg);
    return { agg, risks, sum, fill };
  }
  function snapHour(store, hh, hour) {
    setNow(at(hh, 0));
    ctx.currentHour = String(hour);
    const agg = ctx.computeAggregateForStore(store);
    const risks = ctx.computeRisksForAgg(agg);
    const fill = ctx.getMetricValue('risk', agg);
    ctx.currentHour = 'all';
    return { agg, risks, fill };
  }
  const s12 = snap(st1, 12, 0), s18 = snap(st1, 18, 0), s23 = snap(st1, 23, 0);
  ok('E1: vista giorno 0 INTERA 00-24: alle 12:00 pioggia 240 mm (L4), temporale 95 delle 05 conta (L2), fill 4, nessun taglio dall ora corrente',
    s12.agg.rain === 240 && s12.fill === 4 && lv(s12.risks, 'rain') === 4 && lv(s12.risks, 'thunderstorm') === 2 &&
    s12.sum.level === 4 && s12.agg.code === 95 && lv(s12.risks, 'wind') === 1,
    JSON.stringify({ rain: s12.agg.rain, fill: s12.fill, code: s12.agg.code }));
  ok('E2: 18:00 e 23:00 danno lo stesso risultato della giornata intera (fill 4, pioggia 240 L4, temporale L2)',
    s18.fill === 4 && lv(s18.risks, 'rain') === 4 && lv(s18.risks, 'thunderstorm') === 2 &&
    s23.fill === 4 && lv(s23.risks, 'rain') === 4 && lv(s23.risks, 'thunderstorm') === 2 && s23.agg.rain === 240);
  const h05 = snapHour(st1, 12, 5), h12 = snapHour(st1, 12, 12);
  ok('E3: vista oraria = sola ora scelta: ora 05 temporale L2 (code 95), ora 12 nessun temporale; pioggia oraria 10 mm (non 240)',
    lv(h05.risks, 'thunderstorm') === 2 && lv(h12.risks, 'thunderstorm') === 0 && h12.agg.rain === 10 && h12.agg.code !== 95,
    JSON.stringify({ h05: lv(h05.risks, 'thunderstorm'), h12: lv(h12.risks, 'thunderstorm'), rain12: h12.agg.rain }));
  // temporale alle 18: nella vista giorno conta a ogni ora (giornata intera)
  const wcB = arr(3); wcB[18] = 95;
  const st2 = mkStore({
    elevation: 100,
    hourly: { precipitation: arr(0), weathercode: wcB, windgusts_10m: arr(0), windspeed_10m: arr(0), precipitation_probability: arr(0) },
    daily: { precipitation_sum: [0, 0, 0], weathercode: [95, 3, 3] }
  });
  const t12 = snap(st2, 12, 0), t23 = snap(st2, 23, 0);
  ok('E4: temporale alle 18: vista giorno 0 a 12:00 e a 23:00 -> temporale L2 e fill 2 (giornata intera)',
    lv(t12.risks, 'thunderstorm') === 2 && t12.fill === 2 && lv(t23.risks, 'thunderstorm') === 2 && t23.fill === 2);
  // temperature: giorno intero (min 0 alle prime 12 ore, max 10 dopo)
  const tHour = arr(10); for (let h = 0; h < 12; h++) tHour[h] = 0;
  const st3 = mkStore({
    elevation: 100,
    hourly: { temperature_2m: tHour, windgusts_10m: arr(0), windspeed_10m: arr(0), precipitation: arr(0) },
    daily: { temperature_2m_max: [10, 10, 10], temperature_2m_min: [0, 0, 0] }
  });
  st3._tempRef = { elev: 100, band: 'pianura', tmax: [10, 10, 10], tmin: [0, 0, 0], temp: tHour };
  const f12 = snap(st3, 12, 0), f23 = snap(st3, 23, 0);
  ok('E5: temperature nella vista giorno (12:00 e 23:00): max 10 e min 0 dell intera giornata; tempMaxRef/tempMinRef coerenti',
    f12.agg.tempMax === 10 && f12.agg.tempMin === 0 && f12.agg.tempMaxRef === 10 && f12.agg.tempMinRef === 0 &&
    f23.agg.tempMax === 10 && f23.agg.tempMin === 0 && f23.agg.tempMaxRef === 10 && f23.agg.tempMinRef === 0,
    JSON.stringify({ f12: [f12.agg.tempMax, f12.agg.tempMin, f12.agg.tempMaxRef, f12.agg.tempMinRef], f23: [f23.agg.tempMax, f23.agg.tempMin] }));
  // neve: SWE alle 05 (freddo) -> conta nella giornata intera anche alle 12:00; in vista oraria solo l'ora scelta
  const Tn = arr(-2); const Pn = arr(0); Pn[5] = 6; const Sn = arr(0); Sn[5] = 6;
  const st4 = mkStore({
    elevation: 500,
    hourly: { temperature_2m: Tn, precipitation: Pn, snowfall_water_equivalent: Sn, weathercode: arr(3), windgusts_10m: arr(0), windspeed_10m: arr(0), dew_point_2m: arr(-10) },
    daily: { temperature_2m_max: [2, 2, 2], temperature_2m_min: [-3, -3, -3], precipitation_sum: [6, 0, 0], weathercode: [3, 3, 3] }
  });
  const n12 = snap(st4, 12, 0), n00 = snap(st4, 0, 0);
  const bN12 = ctx.snowIceBadgeResultForAgg(n12.agg).badges.find((b) => b.id === 'snow');
  const bN00 = ctx.snowIceBadgeResultForAgg(n00.agg).badges.find((b) => b.id === 'snow');
  const hn04 = snapHour(st4, 12, 4), hn05 = snapHour(st4, 12, 5);
  ok('E6: neve nella vista giorno: 00:00 e 12:00 -> snow L2 (SWE 6 mm freddi alle 05 contano nella giornata intera); vista oraria: ora 04 (prima delle 05) -> nessuna neve, ora 05 (finestra 24h scorrevole) -> snow L2',
    !!bN00 && bN00.level === 2 && !!bN12 && bN12.level === 2 &&
    !ctx.snowIceBadgeResultForAgg(hn04.agg).badges.some((b) => b.id === 'snow') &&
    (() => { const s = ctx.snowIceBadgeResultForAgg(hn05.agg).badges.find((b) => b.id === 'snow'); return !!s && s.level === 2; })(),
    JSON.stringify({ n12: ctx.snowIceBadgeResultForAgg(n12.agg).badges.map((b) => [b.id, b.level]), hn04: ctx.snowIceBadgeResultForAgg(hn04.agg).badges.map((b) => [b.id, b.level]) }));
  ctx.currentHour = 'all';
  setNow(at(0, 0));
}

// ===========================================================================
// F. DATI MANCANTI = null / grigio (mai 0/verde); shear null; merge null-safe
// ===========================================================================
{
  ctx.isSviluppoActive = false; ctx.currentDay = 0; ctx.currentHour = 'all';
  setNow(at(0, 0));
  const nullArr = arr(null);
  const stNull = {
    elevation: 100,
    hourly: { temperature_2m: nullArr, dew_point_2m: nullArr, precipitation: nullArr, precipitation_probability: nullArr,
      showers: nullArr, windgusts_10m: nullArr, windspeed_10m: nullArr, weathercode: nullArr, cape: nullArr,
      visibility: nullArr, relativehumidity_2m: nullArr, winddirection_10m: nullArr },
    daily: { precipitation_sum: [null, null, null], weathercode: [null, null, null], temperature_2m_max: [null, null, null], temperature_2m_min: [null, null, null] }
  };
  let aggNull = null, err = '';
  try { aggNull = ctx.computeAggregateForStore(stNull); } catch (e) { err = e.message; }
  ok('F1: store tutto null: computeAggregateForStore non lancia eccezioni e marca dataMissing',
    !!aggNull && aggNull.dataMissing === true && aggNull.rain === null && aggNull.gusts === null && aggNull.wind === null && aggNull.code === null && aggNull.tempMax === null, err);
  ok('F2: dati mancanti = null/grigio: getMetricValue(risk)=null, getMetricValue(wind)=null, colorForMetricValue -> #334155 (mai 0/verde)',
    ctx.getMetricValue('risk', aggNull) === null && ctx.getMetricValue('wind', aggNull) === null &&
    ctx.colorForMetricValue('risk', null) === '#334155' && ctx.colorForMetricValue('wind', null) === '#334155' &&
    ctx.colorForMetricValue('wind', ctx.getMetricValue('wind', aggNull)) === '#334155');
  const aggNoWind = aggOf({ gusts: null, wind: null, dataMissing: false });
  ok('F3: vento null (dato presente ma raffica/vento assenti) -> getMetricValue(wind) null (non 0)',
    ctx.getMetricValue('wind', aggNoWind) === null && ctx.getMetricValue('wind', aggOf({ gusts: 0, wind: 0 })) === 0);
  const siNoCape = ctx.computeSevereIndices({}, 0, 100);
  const siNoPress = ctx.computeSevereIndices({ cape: [500] }, 0, 100);
  ok('F4: shear/SRH/SCP = null (non 0) se CAPE<100 o mancano i livelli di pressione, con missing dichiarato',
    siNoCape.shear06 === null && siNoCape.srh3 === null && siNoCape.scp === null && siNoCape.stormMotion === null && siNoCape.missing === 'cape_below_100_or_missing' &&
    siNoPress.shear06 === null && siNoPress.srh3 === null && siNoPress.scp === null && siNoPress.missing === 'pressure_levels_missing');
  const mA = aggOf({ tempMax: null, tempMin: null, showers: null, dataMissing: true, heatPersistLevel: 0 });
  const mB = aggOf({ tempMax: null, tempMin: null, showers: null, dataMissing: true, heatPersistLevel: 0 });
  const mNull = ctx.mergeModelAnalyses(mA, mB, 'best_match', 'ecmwf_ifs');
  const mOne = ctx.mergeModelAnalyses(aggOf({ tempMax: 41, tempMin: -3, showers: null, dataMissing: false, heatPersistLevel: 2, pointMaxGusts: 70, pointMaxRain: 55, pointMaxProb: 80 }),
    aggOf({ tempMax: null, tempMin: null, showers: null, dataMissing: true, heatPersistLevel: 4, pointMaxGusts: 90, pointMaxRain: 12, pointMaxProb: 60 }), 'best_match', 'ecmwf_ifs');
  ok('F5: merge dual null-safe: null+null resta null (non -999/999/0); con un solo modello valorizzato prende i valori; dataMissing = A&&B; heatPersist/pointMax = max',
    mNull.tempMax === null && mNull.tempMin === null && mNull.showers === null && mNull.dataMissing === true &&
    mOne.tempMax === 41 && mOne.tempMin === -3 && mOne.dataMissing === false && mOne.heatPersistLevel === 4 &&
    mOne.pointMaxGusts === 90 && mOne.pointMaxRain === 55 && mOne.pointMaxProb === 80);
  ok('F6: funzioni di livello con input null -> 0 / nessun rischio (nessun 0/verde inventato nei badge)',
    ctx.riskLevelRainValue(null) === 0 && ctx.riskLevelRainValue(null, true) === 0 && ctx.riskLevelWindValue(null, null) === 0 &&
    ctx.riskLevelR2({ rain: null, gusts: null, prob: null, showers: null }) === 0 && ctx.riskR2Reason({ rain: null, gusts: null }) === 'nessun rischio rilevante');
}

// ===========================================================================
// G. PANNELLO / TOOLTIP: valori del punto che genera il livello
// ===========================================================================
{
  const pctx = {};
  vm.runInNewContext(extractFunc(src, 'attachZonePointAggs'), pctx);
  const pA = aggOf({ gusts: 66.6, wind: 12, rain: 51.2, prob: 75, r2Level: 3, r2Reason: 'pioggia oltre 50 mm/24h' });
  const pB = aggOf({ gusts: 43.6, wind: 20, rain: 21, prob: 90, r2Level: 1, r2Reason: 'x' });
  const za = aggOf({ gusts: 16.9, wind: 4, rain: 2, prob: 28, r2Level: 0 });
  pctx.attachZonePointAggs(za, [pA, pB]);
  ok('G1: attachZonePointAggs: pointMaxGusts/Rain/Prob = MASSIMO fra i punti (66.6 / 51.2 / 90) e r2Level = massimo (3)',
    za.pointMaxGusts === 66.6 && za.pointMaxRain === 51.2 && za.pointMaxProb === 90 && za.r2Level === 3, JSON.stringify([za.pointMaxGusts, za.pointMaxRain, za.pointMaxProb]));
  const zm = ctx.mergeModelAnalyses(za, aggOf({ pointMaxGusts: 80.5, pointMaxRain: 10, pointMaxProb: 40 }), 'best_match', 'ecmwf_ifs');
  ok('G2: merge dual propaga i massimi pointMax (80.5 / 51.2 / 90) al pannello della provincia',
    zm.pointMaxGusts === 80.5 && zm.pointMaxRain === 51.2 && zm.pointMaxProb === 90);
  const zone = src.slice(src.indexOf('function updateZonePanel('), src.indexOf('function selectZone('));
  const ui = src.slice(src.indexOf('function updateUI()'));
  ok('G3: pannello zona usa pointMaxGusts/pointMaxRain/pointMaxProb per val-wind/val-rain/val-prob (non piu\' il solo punto primario)',
    /var zGust = \(agg\.pointMaxGusts !== null && agg\.pointMaxGusts !== undefined\) \? agg\.pointMaxGusts/.test(zone) &&
    /var zRain = \(agg\.pointMaxRain !== null && agg\.pointMaxRain !== undefined\) \? agg\.pointMaxRain/.test(zone) &&
    /var zProb = \(agg\.pointMaxProb !== null && agg\.pointMaxProb !== undefined\) \? agg\.pointMaxProb/.test(zone));
  ok('G4: pannello provincia usa pointMaxGusts/pointMaxRain/pointMaxProb dall\'aggregato risk (stessi valori che generano il livello)',
    /var _showGust = \(_dispAgg && _dispAgg\.pointMaxGusts != null\) \? _dispAgg\.pointMaxGusts : rafficaMax;/.test(ui) &&
    /var _showProb = \(_dispAgg && _dispAgg\.pointMaxProb != null\) \? _dispAgg\.pointMaxProb : prob;/.test(ui) &&
    /var _showRain = \(_dispAgg && _dispAgg\.pointMaxRain != null\) \? _dispAgg\.pointMaxRain/.test(ui));
  ok('G5: pannello zona = driver gelo/caldo (tempRef); pannello provincia 1.3.2.11 = metrica unica oraria tdsBuildDay (stessa della scheda 3g), badge resta su tempRef',
    /_drvCompP\.id === 'cold' \|\| _drvCompP\.id === 'extreme_cold'/.test(zone) && /_tMinShow = _drvCompP\.temp;/.test(zone) &&
    /_drvCompP\.id === 'heat'/.test(zone) && /_tMaxShow = _drvCompP\.temp;/.test(zone) &&
    /var _canonDay = null;/.test(ui) && /_canonDay = tdsBuildDay\(dataSource\.hourly, currentDay/.test(ui) &&
    /var dMax = \(_canonDay && _canonDay\.tMax\) \? _canonDay\.tMax\.v/.test(ui) &&
    /var dMin = \(_canonDay && _canonDay\.tMin\) \? _canonDay\.tMin\.v/.test(ui) &&
    !/dMin = _drvU\.temp;/.test(ui) && !/dMax = _drvU\.temp;/.test(ui));
  ok('G6: riskDriverLine usa il livello del componente driver (non s.level) e riskTempDetail mostra soglia per fascia + persistenza',
    /var head = 'Colore dovuto a: ' \+ driver\.label \+ ' \(livello ' \+ driver\.level \+ '\)';/.test(mainSrc) &&
    /function riskTempDetail\(r\)[\s\S]{0,1400}persistenza 2 giorni/.test(mainSrc) && /soglia ' \+ op \+ thr \+ ' \\u00b0C/.test(mainSrc));
  // tooltip/driver coerente sul punto: raffiche 66.6 -> "oltre 60"; 85 in quota -> "oltre 80" (uniforme, senza fascia)
  const d1 = ctx.riskDriverLine(aggOf({ gusts: 66.6, elevation: 100 }), ctx.computeRisksForAgg(aggOf({ gusts: 66.6, elevation: 100 })));
  const d1c = ctx.riskDriverLine(aggOf({ gusts: 70, elevation: 500 }), ctx.computeRisksForAgg(aggOf({ gusts: 70, elevation: 500 })));
  const d1e = ctx.riskDriverLine(aggOf({ gusts: 85, elevation: 500 }), ctx.computeRisksForAgg(aggOf({ gusts: 85, elevation: 500 })));
  const d1m = ctx.riskDriverLine(aggOf({ gusts: 117, elevation: 2295 }), ctx.computeRisksForAgg(aggOf({ gusts: 117, elevation: 2295 })));
  ok('G7: esempio report (66.6 km/h): driver "raffiche oltre 60 km/h (livello 2)", non "oltre 80"; 70 km/h -> oltre 60 (livello 2); 85 km/h -> oltre 80 (livello 3); 117 in montagna -> oltre 100 (livello 4), senza fascia',
    /raffiche oltre 60 km\/h \(livello 2\)/.test(d1) && !/oltre 80|pianura|collina|montagna/.test(d1) &&
    /raffiche oltre 60 km\/h \(livello 2\)/.test(d1c) && !/pianura|collina|montagna/.test(d1c) &&
    /raffiche oltre 80 km\/h \(livello 3\)/.test(d1e) &&
    /raffiche oltre 100 km\/h \(livello 4\)/.test(d1m) && !/montagna/.test(d1m), d1 + ' | ' + d1c + ' | ' + d1e + ' | ' + d1m);
}

// ===========================================================================
// H. LEGENDA / TOOLTIP / TESTI
// ===========================================================================
{
  ok('H1: legenda compact risk: chip Nessuno / L1 Debole / L2 Moderato / L3 Forte / L4 Estremo (L1 in scala, solo badge/lista in nota); L5 Mesociclone solo con Sviluppo ON; note nel <details> ?',
    /risk: \(_isDev\s*\n\s*\? \[\['#22c55e','Nessuno'\],\['#a3e635','L1 Debole'\],\['#eab308','L2 Moderato'\],\['#f97316','L3 Forte'\],\['#ef4444','L4 Estremo'\],\['#a855f7','L5 Mesociclone'\]\]/.test(src) &&
    /: \[\['#22c55e','Nessuno'\],\['#a3e635','L1 Debole'\],\['#eab308','L2 Moderato'\],\['#f97316','L3 Forte'\],\['#ef4444','L4 Estremo'\]\]\)/.test(src) &&
    !/\['#a3e635','L1 Attenzione/.test(src.slice(src.indexOf('const legends = {'), src.indexOf('};', src.indexOf('const legends = {')) + 2)) &&
    /class="legend-help"><summary aria-label="Dettagli e soglie della legenda"/.test(src) &&
    /il livello L1 \(Debole\) resta solo nel badge\/lista e non colora la mappa/.test(src));
  ok('H2: nota legenda risk: massimo non somma, L1 Debole solo badge/lista, Verde != allerta ufficiale; tabella unica (pioggia 24h/12h/1h, nebbia 1000/200/50/20, neve 2/5/15/30, 5/15/30/50, 10/30/50/70, gelo, caldo, disgelo, ghiaccio, gelicidio)',
    /rischio PI\\u00d9 ALTO fra i pericoli \(massimo, non somma\) con livello \\u22652/.test(src) &&
    /il livello L1 \(Debole\) resta solo nel badge\/lista e non colora la mappa/.test(src) &&
    /Verde \\u2260 nessuna allerta ufficiale/.test(src) &&
    /Nebbia \(1\.3\.2\.41\): L1 Debole <1000 m.*L2 Moderato <200 m.*Met Office.*KNMI.*ARPAE/.test(src) &&
    /_RTl\.rainDaily\.join\('\/'\)/.test(src) && /_RTl\.rain12h\.join\('\/'\)/.test(src) && /_RTl\.rainHourly\.join\('\/'\)/.test(src) &&
    /_RTl\.fogVisM\.join\('\/'\)/.test(src) && /_RTl\.snowByBand\.low\.join\('\/'\)/.test(src) && /_RTl\.snowByBand\.veryhigh\.join\('\/'\)/.test(src) &&
    /_RTl\.coldByBand\.low\.join\('\/'\)/.test(src) && /_RTl\.heatC\.join\('\/'\)/.test(src) &&
    /_RTl\.freezeThawH\.join\('\/'\)/.test(src) && /_RTl\.iceMm24h\.join\('\/'\)/.test(src) && /_RTl\.freezingRainMmH\.join\('\/'\)/.test(src));
  ok('H3: legenda risk: regola vento UNIFORME 40/60/80/100 per ogni quota (non piu per fascia); temporali L3 solo organizzati, nessun L4 pubblico',
    /Vento \(raffiche\), soglie valide per ogni quota: ' \+ _RTl\.windByBand\.pianura\.join\('\/'\) \+ ' km\/h \(L1\\u2192L4, soglie strette &gt;\)\. Temporali:/.test(src) &&
    !/Vento \(raffiche\) per quota del punto/.test(src) &&
    /L3 solo ambiente organizzato \(WMS\\u2265800 o SRH\\u226580\+CAPE\\u2265150 o SCP\\u22651\), nessun L4 pubblico/.test(src));
  ok('H4: legenda nebbia: <1000 m L1 Debole solo badge, <200/<50/<20 m e dichiarazione mono-fonte (visibility ECMWF = best_match)',
    /WMO <1000 m = L1 Debole solo badge; densità <200\/<50\/<20 m = L2\/L3\/L4/.test(src) &&
    /la visibilità di ECMWF IFS coincide con best_match: la nebbia è di fatto mono-fonte/.test(src));
  ok('H5: RISK_DEFS: nebbia <200 fitta/<50 densa/<20 molto densa; snow_possible solo badge + solo >800 m; extreme_cold per fascia (<-20 / <-25); mesoTitle 18 m/s e 80 m2/s2',
    /fog:\s+\{ label: 'Nebbia'[\s\S]{0,700}L1 Debole solo badge\/lista[\s\S]{0,160}<200 m fitta \([^)]*\)[^<]{0,20}<50 m densa \([^)]*\)[^<]{0,20}<20 m molto densa/.test(src) &&
    /snow_possible:\{ label: 'Neve possibile'[\s\S]{0,800}solo badge \(non colora la mappa\)[\s\S]{0,260}solo > 800 m/.test(src) &&
    /extreme_cold: \{ label: 'Gelo estremo'[\s\S]{0,420}< -20 C pianura\/collina <=800 m, < -25 C montagna >800 m/.test(src) &&
    /mesoTitle: 'Mesociclone previsto dal modello NWP \(SCP >= 1 o EHI >= 0,5, shear 0-6 km >= 18 m\/s, SRH 0-3 km >= 80 m2\/s2\)/.test(src));
  const rll = extractFunc(mainSrc, 'riskLevelLine');
  const rli = extractFunc(mainSrc, 'riskLevelImpact');
  ok('H6: testi livello/impatto coerenti con la tabella: nebbia 200/50/20, neve 24h per fascia, gelo senza vecchie soglie -15, niente "cm/6 h"',
    /Nebbia fitta prevista: visibilit\\u00e0 < ' \+ _fT\[1\]/.test(rll) &&
    /Nebbia densa prevista \(visibilit\\u00e0 < ' \+ _fI\[2\]/.test(rli) &&
    /Nebbia molto densa prevista: visibilit\\u00e0 < ' \+ _fT\[3\]/.test(rll) &&
    /case 'snow':[\s\S]{0,260}riskSnowThresholdText\(r\.level\)/.test(rll) &&
    /Soglia: ' \+ riskSnowThresholdText\(r\.level\) \+ '\.'/.test(rli) &&
    !/Gelate severe con minime <= -15 C/.test(mainSrc) && !/cm\/6 h/.test(rll) && !/cm\/6 h/.test(rli) &&
    !/500 m|500\b/.test((rll.match(/var fogByLvl = \[[\s\S]{0,600}\];/) || [''])[0]));
  const sd = ctx.riskSnowThresholdText(2);
  const windImp = ctx.riskLevelImpact({ id: 'wind', level: 1 }, {});
  ok('H7: riskSnowThresholdText(2) = tre fasce (<=800 / 800-1200 / >1200 m); impatto vento invariato',
    sd === '\u2265 5 cm/24 h pianura/collina (<=800 m), \u2265 15 cm/24 h montagna (800-1200 m), \u2265 30 cm/24 h alta montagna (>1200 m)' &&
    windImp === 'Vento moderato: solo lievi raffiche, nessun impatto rilevante.', JSON.stringify(sd));
  const liveNote = src.slice(src.indexOf('id="live-windprev-note"'), src.indexOf('id="live-windprev-credit"'));
  ok('H8: nota LIVE Raffiche forti (centraline): 25/40/60/80 e\' la scala osservativa del layer, distinta dalle soglie del rischio vento in mappa (>40/60/80/100 per ogni quota)',
    /scala osservativa uniforme del layer LIVE; il rischio vento in mappa usa soglie proprie &gt;40\/60\/80\/100 km\/h per ogni quota/.test(liveNote) &&
    !/soglie per quota di badge e fill/.test(liveNote));
}

// ===========================================================================
// I. VERSIONE / RELEASE
// ===========================================================================
{
  ok('I1: versione attiva 1.3.2.41 BUILD 304 (APP_FILE, APP_VERSION, APP_RELEASE_DATE, VERSION head)',
    APP_VER === '1.3.2.41' && APP_FILE === 'mri-light-1.3.2.41.html' &&
    src.includes("const APP_VERSION = '1.3.2.41';") &&
    /^VERSION=1\.3\.2\.41\nBUILD=304\nDATE=2026-12-31\nAPP_FILE=mri-light-1\.3\.2\.41\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.41\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=304\nRELEASE_TYPE=release\nDATE=2026-12-31\nNOTE=Release 1\.3\.2\.41 BUILD=304/.test(versionSrc));
  ok('I2: sw.js CACHE_NAME = mri-1.3.2.41; nessun mri-light-1.3.2.40 residuo nel build (storico nel VERSION e in APP_CHANGELOG resta)',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.41';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')) &&
    /VERSION=1\.3\.2\.16\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=279/.test(versionSrc) && /version: '1\.3\.2\.16', date: '2026-12-28'/.test(src));
  ok('I3: APP_CHANGELOG 1.3.2.9 con la revisione (tabella unica, L1 solo badge, finestra giorno 0, pannello, dati mancanti)',
    /\{ version: '1\.3\.2\.9', date: '2026-12-28', changes: \[[\s\S]{0,2600}REVISIONE DELLE SOGLIE DEI RISCHI E COERENZA[\s\S]{0,9000}TABELLA UNICA RISK_LEVEL_THRESHOLDS/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
