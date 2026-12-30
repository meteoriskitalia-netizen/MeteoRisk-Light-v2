#!/usr/bin/env node
// TEST 1.3.2.15 (BUILD 278) - INDICI SPERIMENTALI NEL CALCOLO RISCHI + PERICOLI IN #metric-select.
// Copre senza rete, con le funzioni REALI estratte dall'HTML attivo:
//  A) option del selettore metrica: Rischio complessivo prima, Piogge previste e
//     metriche meteo conservate, 11 pericoli pubblici + Rischio conv. org. DEV;
//  B) regola conservativa "temporali possibili" L2: >=2 fra K>=30, TT>=50,
//     SWEAT>=250 + umidita' (PWAT>=25 mm o theta-e 850>=330 K) + lapse
//     (850-700>=5.5 o 700-500>=6.0), casi soglia, null ECMWF, CIN>150;
//  C) integrazione end-to-end su store sintetico: hailMetrics.kIndex CALCOLATO,
//     convIndicesRisk, thunderstorm L2 attivo (info:false, fill 2) con Sviluppo
//     OFF e ON, fallback badge informativo L1 storico, consumatori K (conv/thunder);
//  D) metriche per pericolo: getMetricValue/colorForMetricValue = livello del
//     badge (RISK_BAND_COLORS), L1 incluso, null/grigio, supercell solo ON,
//     filtro badge coerente;
//  E) testi: glossario/notice/Fonti/legende dichiarano indici e soglie, il
//     pannello Indici sperimentali resta DEV.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { appPath, appVersion } from './_app_path.mjs';

const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const APP_VER = appVersion();

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' -- ' + detail : ''}`);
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
    const m = new RegExp('function\\s+' + name.replace(/[$]/g, '\\$') + '\\s*\\(').exec(s);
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
  const m = re.exec(s);
  if (!m) throw new Error('var not found: ' + name);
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

// ======================= A) STATICI =========================================
ok('A1: versione 1.3.2.41 (BUILD 304) attiva nel file pubblicato', APP_VER === '1.3.2.41', APP_VER);
{
  const m = src.match(/<select id="metric-select"[\s\S]*?<\/select>/);
  failFast('#metric-select non trovata', !!m);
  const body = m[0];
  const opts = [...body.matchAll(/<option value="([^"]+)"[^>]*>([^<]+)<\/option>/g)].map((x) => ({ value: x[1], label: x[2], raw: x[0] }));
  const values = opts.map((o) => o.value);
  ok('A2: Rischio complessivo e la PRIMA opzione; Piogge previste resta la seconda', values[0] === 'risk' && opts[0].label === 'Rischio complessivo' && values[1] === 'precip_snow' && opts[1].label === 'Piogge previste', values.slice(0, 3).join(','));
  const expectedHaz = [
    ['risk_rain', 'Pioggia'], ['risk_wind', 'Vento e raffiche'], ['risk_thunderstorm', 'Temporali'],
    ['risk_hail', 'Grandine'], ['risk_snow', 'Neve (accumulo)'], ['risk_freezing_rain', 'Gelicidio (pioggia gelata)'],
    ['risk_ice', 'Ghiaccio su strada (accumulo)'], ['risk_freeze_thaw', 'Disgelo/rigelo notturno'], ['risk_cold', 'Gelo (temperature minime)'],
    ['risk_heat', 'Caldo'], ['risk_fog', 'Nebbia (visibilità)']
  ];
  ok('A3: 11 pericoli pubblici selezionabili con nome leggibile', expectedHaz.every(([v, l]) => opts.some((o) => o.value === v && o.label === l)),
    expectedHaz.filter(([v, l]) => !opts.some((o) => o.value === v && o.label === l)).map((x) => x.join('=')).join(','));
  const sup = opts.find((o) => o.value === 'risk_supercell');
  ok('A4: Convezione organizzata e DEV (data-metric-dev=1 hidden disabled) come il badge supercell OFF', !!sup && /data-metric-dev="1" hidden disabled/.test(sup.raw) && sup.label === 'Convezione organizzata');
  ok('A5: metriche meteo esistenti conservate (Temp. Max/Min, Umidita, Pressione, Vento, Rischio Termico) + dev fog/conv/hail',
    ['tempmax', 'tempmin', 'humidity', 'pressure', 'wind', 'thermalrisk', 'fog', 'conv', 'hail'].every((v) => values.includes(v)) &&
    /value="fog" data-metric-dev="1" hidden disabled/.test(body) && /value="hail" data-metric-dev="1" hidden disabled/.test(body));
  ok('A6: nessun valore duplicato nel selettore (26 voci dal 1.3.2.19: 22 pubbliche - incluse le 3 sezioni Mare - + 4 dev)', new Set(values).size === values.length && values.length === 26 &&
    ['mare_mareggiate', 'mare_coste', 'mare_onde'].every((v) => values.includes(v)), 'n=' + values.length);
}
ok('A7: wiring statico: updateRiskBadges filtra al pericolo, renderLegend ha legenda pericolo, toggleSviluppo spegne risk_supercell, selectMetric aggiorna mappa/badge',
  /if \(typeof riskFilterRisksForHazardMetric === 'function'\) zrisks = riskFilterRisksForHazardMetric\(zrisks, currentMetric\);/.test(src) &&
  /if \(typeof riskFilterRisksForHazardMetric === 'function'\) risks = riskFilterRisksForHazardMetric\(risks, currentMetric\);/.test(src) &&
  /_legendItems = riskHazardLegendItems\(currentMetric\);/.test(src) &&
  /if \(!isSviluppoActive && currentMetric === 'risk_supercell'\) \{ selectMetric\('risk'\); \}/.test(src) &&
  /function selectMetric\(metric\) \{[\s\S]*currentMetric = metric;[\s\S]*updateMapColors\(\);/.test(src));
ok('A8: testi e documentazione: glossario/notice/Fonti dichiarano gli indici nel rischio, soglie e BRN descrittore; pannello resta DEV',
  /id="indici-rischio-nota"/.test(src) && /Uso nel calcolo dei rischi \(1\.3\.2\.15, anche con Sviluppo OFF\)/.test(src) &&
  /almeno 2<\/b> indicatori di instabilit&agrave;/.test(src) && /PWAT &ge; 25 mm oppure theta-e 850 &ge; 330 K/.test(src) &&
  /BRN resta descrittore/.test(src) && /Indici convettivi sperimentali nel rischio \(1\.3\.2\.15\)/.test(src) &&
  /Il pannello resta un prodotto di Sviluppo\./.test(src) &&
  /data-dev="1"[^>]*>Indici sperimentali<\/option>/.test(src));
ok('A9: legenda compact risk complessiva: chip Nessuno / L1 Debole / L2-L4 (+ L5 solo Sviluppo), regola temporali possibili L2 nel <details> ?',
  /Temporali possibili L2 \(1\.3\.2\.15, indici convettivi sperimentali/.test(src) &&
  /risk: \(_isDev[\s\S]{0,260}\['#22c55e','Nessuno'\],\['#a3e635','L1 Debole'\],\['#eab308','L2 Moderato'\][\s\S]{0,200}\['#ef4444','L4 Estremo'\]\]/.test(src) &&
  /class="legend-help"><summary aria-label="Dettagli e soglie della legenda"/.test(src) &&
  !/\['#a3e635','L1 Attenzione/.test(src.slice(src.indexOf('const legends = {'), src.indexOf('};', src.indexOf('const legends = {')) + 2)));

// ======================= B) FUNZIONI REALI IN VM ============================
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
  var currentDay = 0; var currentHour = 'all'; var isSviluppoActive = false; var isNewIndicesActive = false;
  var selectedWeatherModel = 'best_match'; var thermalRiskIndex = 'heatindex';
  var datasetState = { day0: '2026-12-28' }; var regionsData = []; var provinceSamplePoints = [];
  var rawPointStores = {}; var modelStores = {}; var weatherStore = {};
  var isHighRiskFilterActive = false; var currentMetric = 'risk';
  var DENSIFY = { _confOf: function(){ return 1; } }; var hailLevel = 'prob';
  var HAIL_SCALES = { size: [], prob: [] }; var THERMALRISK_SCALES = { heatindex: [] };
  var HAZARD_COLORS = []; var activeProductId = 'rischi'; var convCategory = 'no';
  var HAZARD_LABELS = ['n/d', 'Molto basso', 'Basso', 'Moderato', 'Alto', 'Molto alto'];
`, ctx);
{
  const ib = mainSrc.indexOf('//#pure# BEGIN indiciSperimentali');
  const ie = mainSrc.indexOf('//#pure# END indiciSperimentali');
  failFast('blocco indiciSperimentali non trovato', ib >= 0 && ie > ib);
  vm.runInContext(mainSrc.slice(ib, ie), ctx, { filename: 'indici_pure.js' });
}
const MAIN_FUNCS = [
  'isSnowCode', 'isThunderstormCode', 'isConvectiveShowerCode', 'visibleSummaryRisks', 'visibleSummaryComponents', 'summaryRiskLabel',
  'riskIconSvg', 'riskDiscHtml', 'mergeZoneRiskLists', 'mergeSnowIceBadgeResults', 'snowIceBadgeResultForAgg', 'snowIceRisksForAgg',
  'computeRisksForDualAgg', 'mergeOrgClass', 'mergeRiskLists', 'riskLevelLineTemp', 'riskTempDetail', 'riskLevelLine', 'riskLevelImpact', 'riskDriverLine',
  'orgClassOf', 'orgPhrase', 'orgShortOf', 'orgFromAgg', 'orgImpactNote', 'thunderOrgRisk', 'riskComponentLabel',
  'zoneRiskRank', 'zoneRiskImportance', 'zoneRiskCompare', 'zoneRiskComponents', 'mergeComponentLists', 'computeZoneRiskSummary',
  'riskLevelRainValue', 'riskLevelRain12hValue', 'riskRain12hAt', 'riskRain12hForStore', 'riskLevelRainForAgg', 'riskRainReasonForAgg', 'riskLevelWindValue', 'riskLevelRainBadge', 'riskLevelWindBadge', 'riskLevelR2', 'riskThresholds', 'riskElevBandName',
  'riskWindBandOf', 'riskWindThresholdsFor', 'riskAggElevation', 'riskFogThresholdText', 'riskSnowThresholdText', 'heatPersistenceLevel',
  'riskRainReason', 'riskWindReason', 'riskR2Reason', 'riskValidTimeParts', 'riskDayWindow', 'riskWindowText', 'r2HourlyInput', 'computeR2ForStore',
  'getHourOrDailyData', 'computeSnowLevelM', 'snowLevelForAgg', 'snowLevelImpactText', 'buildSnowIcePayload', 'computeAggregateForStore',
  'computeSevereIndices', 'calcSCPimproved', 'computeEHI', 'mesocycloneEnvironment', 'detectMesocyclone', 'assessConvOrg',
  'computeHailMetrics', 'computeHailFromParams', 'detectVorticosi', 'detectDownburst', 'computeConvectiveIndex', 'computeDayMaxForStore',
  'fogScoreC', 'fogLevelFromVisibility', 'fogViewForStore', 'fogHourLabelC', 'fogWindowLabelC',
  'getMetricValue', 'colorForMetricValue', 'colorForStoreForCurrentMetric', 'mergeModelAnalyses', 'scorePointForProvince', 'italiaElevBand',
  'italiaNum', 'getRiskProfile', 'getRiskProfileNew', 'computeHailProb', 'computeThermalRisk', 'fmtNum', 'colorForMetric',
  'toUV', 'meanWind', 'meanWindStrata', 'computeLclApprox', 'bulkShearUV', 'bunkersRM', 'toUVkmh', 'geoAGL', 'geoToMetres', 'levelsAGLTable',
  'srh03km', 'windToUVms', 'mixingRatio', 'dewpointFromRH', 'cinPenalty', 'detectGraupel', 'detectHail', 'hasSignificantRain', 'levelFromScore',
  'numOrNull', 'seasonInfo', 'wcIsSnow', 'wcIsThunder', 'wcIsWet', 'wcMode', 'indexOfColorIn', 'computeThunderProb', 'computeMesocycloneProb',
  'computeVorticosiProb', 'computeDownburstProb', 'computeRisksForAgg',
  'riskIndiciFromHourly', 'riskConvIndicesRule', 'riskApplyIndicesToHailMetrics', 'isRiskHazardMetric', 'riskHazardIds', 'riskHazardLabel',
  'riskHazardLevel', 'riskHazardLegendItems', 'riskFilterRisksForHazardMetric'
];
const MAIN_VARS = [
  'CONV_POTENTIAL_LABEL', 'RISK_DEFS', 'RISK_IMPORTANCE', 'RISK_PLAIN_NAMES', 'RISK_LEVEL_WORD', 'GATE_LEVEL_WORD',
  'CONV_CAPE_SAT', 'CONV_RH_DRY', 'CONV_WMS_MIN', 'ORG_WMS_MIN', 'ORG_SHEAR_MIN', 'ORG_SRH_MIN', 'WIND_GUST_LEVEL_THRESHOLDS',
  'SNOW_ICE_RISK_IDS', 'R2_COVERED_RISK_IDS', 'FOG_DPD_SAT', 'FOG_DPD_DRY', 'FOG_WIND_CALM', 'FOG_WIND_MIXED', 'FOG_RH_LOW',
  'FOG_RH_HIGH', 'FOG_COLOR_MIN_SCORE', 'FOG_COLOR_MAX_WIND_KMH', 'FOG_COLOR_MIN_RH', 'RISK_BAND_COLORS', 'FOG_BAND_COLORS',
  'RISK_HAZARD_METRICS', 'INDICI_RISCHIO_VERSION', 'HAZARD_LABELS'
];
const missing = [];
for (const v of MAIN_VARS) {
  try { vm.runInContext(extractVar(mainSrc, v), ctx, { filename: 'var_' + v + '.js' }); }
  catch (e) {
    const lm = new RegExp('^[ \\t]*var\\s+[^;\\n]*\\b' + v + '\\s*=[^\\n]*;', 'm').exec(mainSrc);
    if (lm) { try { vm.runInContext(lm[0], ctx, { filename: 'varline_' + v + '.js' }); continue; } catch (e2) { /* fall */ } }
    missing.push('VAR ' + v + ': ' + e.message);
  }
}
for (const f of MAIN_FUNCS) {
  try { vm.runInContext(extractFunc(mainSrc, f), ctx, { filename: 'fn_' + f + '.js' }); }
  catch (e) { missing.push('FN ' + f + ': ' + e.message); }
}
ok('B0: loader: tutte le funzioni/variabili reali estratte (0 mancanti)', missing.length === 0, JSON.stringify(missing));

const setNow = (ms) => vm.runInContext('Date.now = function(){ return ' + ms + '; };', ctx);
setNow(new Date(2026, 11, 28, 0, 0, 0).getTime());
const N = 72;
const arr = (v) => new Array(N).fill(v);
const clone = (o) => JSON.parse(JSON.stringify(o));
function mkHourly(over) {
  const H = {
    temperature_850hPa: arr(15), dew_point_850hPa: arr(12), temperature_700hPa: arr(5), dew_point_700hPa: arr(2), temperature_500hPa: arr(-15),
    relative_humidity_850hPa: arr(60), relative_humidity_700hPa: arr(50), wind_speed_850hPa: arr(37.04), wind_direction_850hPa: arr(200),
    wind_speed_500hPa: arr(55.56), wind_direction_500hPa: arr(250), windspeed_10m: arr(10), winddirection_10m: arr(180), cape: arr(1500),
    geopotential_height_850hPa: arr(1500), geopotential_height_700hPa: arr(3000), geopotential_height_500hPa: arr(5500),
    total_column_integrated_water_vapour: arr(26), lifted_index: arr(-4), convective_inhibition: arr(0), weathercode: arr(3),
    showers: arr(0.8), precipitation: arr(1), windgusts_10m: arr(10), precipitation_probability: arr(20),
    temperature_2m: arr(10), dew_point_2m: arr(5), relativehumidity_2m: arr(70), pressure_msl: arr(1013), visibility: arr(10000),
    snowfall_water_equivalent: arr(0), snowfall: arr(0), snow_depth: arr(0), freezing_level_height: arr(2500), k_index: arr(null)
  };
  return Object.assign(H, over || {});
}
function mkStore(over) {
  const hourly = mkHourly(over && over.hourly);
  return {
    hourly,
    daily: Object.assign({ precipitation_sum: arr(10), weathercode: arr(3), temperature_2m_max: arr(12), temperature_2m_min: arr(8) }, (over && over.daily) || {}),
    elevation: 100,
    _tempRef: { elev: 100, band: 'pianura', tmax: arr(12), tmin: arr(8), temp: hourly.temperature_2m }
  };
}
function baseRi() {
  return { available: true, k_index: 39, total_totals: 57, sweat: 494.8, theta_e_850: 332.9, pwat: 26, brn: 13.9, lapse_850_700: 6.67, lapse_700_500: 8.0 };
}
function riOf(over) { return Object.assign(baseRi(), over || {}); }

// ---- B1) regola: casi soglia, 2 su 3, umidita', lapse, null ----
{
  const R = ctx.riskThresholds().convIndices;
  ok('B1: soglie in RISK_LEVEL_THRESHOLDS.convIndices (K30, TT50, SWEAT250, >=2 indicatori, PWAT25, theta-e330, lapse 5.5/6.0, L2)',
    R.kMin === 30 && R.ttMin === 50 && R.sweatMin === 250 && R.minInstabilityCount === 2 && R.pwatMinMm === 25 &&
    R.thetaEMinK === 330 && R.lapse850_700MinCkm === 5.5 && R.lapse700_500MinCkm === 6.0 && R.possibleThunderLevel === 2);
  const full = ctx.riskConvIndicesRule({ ri: baseRi() });
  ok('B2: tutti e 3 gli indicatori + PWAT 26 + lapse 8 -> qualifies L2, reasons citano K/TT/SWEAT/PWAT/lapse',
    full.qualifies === true && full.level === 2 && full.instabilityCount === 3 && full.moisture && full.lapse &&
    /K-index 39/.test(full.reasons.join(' ')) && /Total Totals 57/.test(full.reasons.join(' ')) && /SWEAT 495/.test(full.reasons.join(' ')) &&
    /PWAT 26/.test(full.reasons.join(' ')) && /lapse 700-500 8/.test(full.reasons.join(' ')));
  const two = ctx.riskConvIndicesRule({ ri: riOf({ k_index: 30, total_totals: 50, sweat: 141, theta_e_850: 320, pwat: 25, lapse_850_700: 4, lapse_700_500: 6.0 }) });
  ok('B3: 2 indicatori al confine (K=30, TT=50, SWEAT 141) + PWAT=25 + lapse 700-500=6.0 -> qualifies L2',
    two.qualifies === true && two.level === 2 && two.instabilityCount === 2 && two.moisture && two.lapse);
  const one = ctx.riskConvIndicesRule({ ri: riOf({ k_index: 30, total_totals: 49.9, sweat: 249.9, pwat: 45, theta_e_850: 340, lapse_850_700: 8, lapse_700_500: 8 }) });
  ok('B4: un solo indicatore (K=30, TT 49.9, SWEAT 249.9) NON basta anche con umidita/lapse estremi -> non qualifies',
    one.qualifies === false && one.level === 0 && one.instabilityCount === 1);
  const noMoist = ctx.riskConvIndicesRule({ ri: riOf({ pwat: 24.9, theta_e_850: 329.9 }) });
  const thetaMoist = ctx.riskConvIndicesRule({ ri: riOf({ pwat: 10, theta_e_850: 330 }) });
  ok('B5: umidita: PWAT 24.9 e theta-e 329.9 -> non qualifies; theta-e 330 (con PWAT 10) -> qualifies',
    noMoist.qualifies === false && noMoist.moisture === false && thetaMoist.qualifies === true && thetaMoist.moisture === true);
  const noLapse = ctx.riskConvIndicesRule({ ri: riOf({ lapse_850_700: 5.49, lapse_700_500: 5.99 }) });
  const l1 = ctx.riskConvIndicesRule({ ri: riOf({ lapse_850_700: 5.5, lapse_700_500: 5.9 }) });
  ok('B6: lapse: 5.49/5.99 -> non qualifies; 850-700=5.5 -> qualifies (co-condizione OR)',
    noLapse.qualifies === false && noLapse.lapse === false && l1.qualifies === true && l1.lapse === true);
  const nulls = ctx.riskConvIndicesRule({ ri: { available: true, k_index: null, total_totals: null, sweat: null, theta_e_850: null, pwat: 30, brn: null, lapse_850_700: null, lapse_700_500: null } });
  const ec = ctx.riskIndiciFromHourly({ total_column_integrated_water_vapour: [30], cape: [500], lifted_index: [-2], showers: [1] }, 0, 'ecmwf_ifs');
  const ecRule = ctx.riskConvIndicesRule(ec);
  ok('B7: null restano null: ECMWF senza livelli (solo PWAT 30) -> K/TT/SWEAT/theta-e/lapse null, non qualifies; nessun 0 inventato',
    nulls.qualifies === false && ec.k_index === null && ec.total_totals === null && ec.sweat === null && ec.lapse_700_500 === null &&
    ec.pwat === 30 && ecRule.qualifies === false && ctx.riskConvIndicesRule(null).qualifies === false);
}

// ---- B8) integrazione end-to-end su store sintetico ----
{
  ctx.isSviluppoActive = false; ctx.currentDay = 0; ctx.currentHour = 'all';
  const store = mkStore();
  const agg = ctx.computeAggregateForStore(store);
  ok('B8: hailMetrics.kIndex = K CALCOLATO 39 (il campo sorgente k_index e null) + descrittori in hailMetrics',
    agg.hailMetrics.kIndex === 39 && agg.hailMetrics.kIndexSource === 'calcolato' &&
    agg.riskIndices.k_index === 39 && agg.riskIndices.total_totals === 57 && agg.riskIndices.sweat > 494 && agg.riskIndices.pwat === 26 &&
    agg.hailMetrics.totalTotals === 57 && agg.hailMetrics.brn > 0 && Math.abs(agg.hailMetrics.lapse700_500 - 8) < 0.01);
  const risks = ctx.computeRisksForAgg(agg);
  const th = risks.find((r) => r.id === 'thunderstorm' && !r.info);
  const summary = ctx.computeZoneRiskSummary(agg);
  ok('B9: Sviluppo OFF: rovescio + regola indici -> thunderstorm L2 ATTIVO (poss:true, experimental:true, info:false), entra nel fill 2',
    !!th && th.level === 2 && th.poss === true && th.experimental === true && th.info === false &&
    Array.isArray(th.experimentalReasons) && th.experimentalReasons.length >= 4 &&
    ctx.getMetricValue('risk', agg) === 2 && summary.driverId === 'thunderstorm' && summary.components.some((c) => c.id === 'thunderstorm' && c.level === 2) &&
    /temporale possibile \(indici convettivi\)/.test(summary.driverLabel));
  ok('B10: consumatori del K calcolato: computeConvectiveIndex e computeThunderProb citano K=39 nei reasons (prima kIndex era null)',
    ctx.computeConvectiveIndex(agg).reasons.some((x) => /K=39/.test(x)) &&
    ctx.computeThunderProb(agg).reasons.some((x) => /K=39/.test(x)));
  ctx.isSviluppoActive = true;
  const aggOn = ctx.computeAggregateForStore(mkStore());
  const thOn = ctx.computeRisksForAgg(aggOn).find((r) => r.id === 'thunderstorm' && !r.info);
  ok('B11: la regola indici vale anche con Sviluppo ON (stesso L2 attivo, experimental)',
    !!thOn && thOn.level === 2 && thOn.experimental === true && thOn.info === false && ctx.getMetricValue('risk', aggOn) === 2);
  ctx.isSviluppoActive = false;

  // fallback informativo L1 se la regola non scatta (stesso CAPE/LI, niente indici)
  const aggNoIdx = Object.assign({}, agg, { convIndicesRisk: null });
  const risksNoIdx = ctx.computeRisksForAgg(aggNoIdx);
  const thInfo = risksNoIdx.find((r) => r.id === 'thunderstorm');
  ok('B12: senza regola indici resta il badge informativo L1 storico (CAPE 1500, LI -4, showers 0.8): info:true, fuori fill 0',
    !!thInfo && thInfo.level === 1 && thInfo.poss === true && thInfo.info === true && !thInfo.experimental &&
    ctx.getMetricValue('risk', aggNoIdx) === 0 && ctx.computeZoneRiskSummary(aggNoIdx).components.every((c) => c.id !== 'thunderstorm'));
  // un solo indicatore non alza: convIndicesRisk con solo K=30
  const aggOne = Object.assign({}, agg, { convIndicesRisk: { idx: 0, hour: 0, cin: 0, ri: riOf({ total_totals: 40, sweat: 100, pwat: 26, theta_e_850: 300, lapse_850_700: 4, lapse_700_500: 5 }) } });
  ok('B13: convIndicesRisk con un solo indicatore (K=30) NON alza il temporale: resta info L1, fill 0',
    ctx.computeRisksForAgg(aggOne).find((r) => r.id === 'thunderstorm').info === true && ctx.getMetricValue('risk', aggOne) === 0);
  // CIN > 150 inibisce
  const aggCin = Object.assign({}, agg, { convIndicesRisk: Object.assign({}, agg.convIndicesRisk, { cin: 200 }) });
  const risksCin = ctx.computeRisksForAgg(aggCin);
  ok('B14: CIN 200 (>150) inibisce la regola: nessun temporale attivo (nessun L2, fill 0)',
    !risksCin.some((r) => r.id === 'thunderstorm' && !r.info) && ctx.getMetricValue('risk', aggCin) === 0);
  // ECMWF-like: senza livelli di pressione, solo PWAT e CAPE
  const ecStore = mkStore({ hourly: {
    temperature_850hPa: arr(null), dew_point_850hPa: arr(null), temperature_700hPa: arr(null), dew_point_700hPa: arr(null), temperature_500hPa: arr(null),
    relative_humidity_850hPa: arr(null), relative_humidity_700hPa: arr(null), wind_speed_850hPa: arr(null), wind_direction_850hPa: arr(null),
    wind_speed_500hPa: arr(null), wind_direction_500hPa: arr(null), geopotential_height_850hPa: arr(null), geopotential_height_700hPa: arr(null),
    geopotential_height_500hPa: arr(null), total_column_integrated_water_vapour: arr(30), cape: arr(300), lifted_index: arr(-4), showers: arr(0.8)
  } });
  const aggEc = ctx.computeAggregateForStore(ecStore);
  const risksEc = ctx.computeRisksForAgg(aggEc);
  const thEc = risksEc.find((r) => r.id === 'thunderstorm');
  ok('B15: ECMWF-like (solo PWAT 30, niente livelli): kIndex null, regola non qualifica, temporale solo info L1 (non fill), nessun contributo inventato',
    aggEc.hailMetrics.kIndex === null && aggEc.riskIndices.k_index === null &&
    !(aggEc.convIndicesRisk && aggEc.convIndicesRisk.rule && aggEc.convIndicesRisk.rule.qualifies) &&
    !!thEc && thEc.level === 1 && thEc.info === true && ctx.getMetricValue('risk', aggEc) === 0);
  // picco giornaliero: regola qualifica solo alle 14 (PWAT/lapse) con CAPE max alle 14
  const H14 = mkHourly({
    total_column_integrated_water_vapour: (() => { const a = arr(10); a[14] = 28; return a; })(),
    theta_e_850: undefined,
    dew_point_850hPa: (() => { const a = arr(-10); a[14] = 12; return a; })(),
    temperature_850hPa: (() => { const a = arr(5); a[14] = 15; return a; })(),
    temperature_700hPa: (() => { const a = arr(10); a[14] = 5; return a; })(),
    dew_point_700hPa: (() => { const a = arr(5); a[14] = 2; return a; })(),
    temperature_500hPa: (() => { const a = arr(0); a[14] = -15; return a; })(),
    wind_speed_850hPa: (() => { const a = arr(0); a[14] = 37.04; return a; })(),
    wind_direction_850hPa: (() => { const a = arr(0); a[14] = 200; return a; })(),
    wind_speed_500hPa: (() => { const a = arr(0); a[14] = 55.56; return a; })(),
    wind_direction_500hPa: (() => { const a = arr(0); a[14] = 250; return a; })(),
    showers: (() => { const a = arr(0); a[14] = 0.8; return a; })(),
    precipitation: (() => { const a = arr(0); a[14] = 1; return a; })(),
    cape: (() => { const a = arr(0); a[14] = 1500; return a; })(),
    lifted_index: (() => { const a = arr(2); a[14] = -4; return a; })(),
    geopotential_height_850hPa: arr(1500), geopotential_height_700hPa: arr(3000), geopotential_height_500hPa: arr(5500)
  });
  delete H14.theta_e_850;
  const st14 = mkStore({ hourly: H14, daily: { precipitation_sum: [1, 0, 0], temperature_2m_max: [15, 12, 12], temperature_2m_min: [8, 8, 8] } });
  const agg14 = ctx.computeAggregateForStore(st14);
  const th14 = ctx.computeRisksForAgg(agg14).find((r) => r.id === 'thunderstorm' && !r.info);
  ok('B16: picco giornaliero in un\'ora specifica (14:00): convIndicesRisk.hour=14 e temporale L2 attivo con experimentalHour 14',
    !!th14 && th14.level === 2 && th14.experimental === true && th14.experimentalHour === 14 &&
    !!agg14.convIndicesRisk && agg14.convIndicesRisk.hour === 14);
  // CAPE=0 per tutte le ore (convezione elevata): la regola indici non usa CAPE e deve funzionare anche nel giorno
  const H0 = mkHourly({
    cape: arr(0), lifted_index: arr(2), precipitation: arr(0),
    showers: (() => { const a = arr(0); a[12] = 0.8; return a; })(),
    weathercode: arr(3)
  });
  const st0 = mkStore({ hourly: H0, daily: { precipitation_sum: [1, 0, 0], weathercode: [3, 3, 3], temperature_2m_max: [12, 12, 12], temperature_2m_min: [8, 8, 8] } });
  const agg0 = ctx.computeAggregateForStore(st0);
  const th0 = ctx.computeRisksForAgg(agg0).find((r) => r.id === 'thunderstorm' && !r.info);
  ok('B17: giorno con CAPE=0 ma indici convettivi sopra soglia (convezione elevata): convIndicesRisk.hour=12, thunderstorm L2 attivo (fill 2)',
    agg0.hailMetrics === null && !!agg0.convIndicesRisk && agg0.convIndicesRisk.hour === 12 &&
    !!th0 && th0.level === 2 && th0.experimental === true && ctx.getMetricValue('risk', agg0) === 2);
}

// ---- C) metriche per pericolo: valore = livello badge, colore = RISK_BAND_COLORS ----
{
  function aggOf(o) {
    return Object.assign({ prob: 0, rain: 0, showers: 0, wind: 0, gusts: 0, code: 3, cape: 0, severeIndices: {}, hailMetrics: {},
      tempMaxRef: null, tempMax: null, tempMinRef: null, tempMin: null, tempRefBand: null, fog: null, scLevel: 0, rh850: null, rh700: null,
      elevation: 100, dataMissing: false, heatPersistLevel: 0, r2Level: null, r2Reason: null }, o);
  }
  const HAZ = [
    ['risk_fog', aggOf({ fog: { level: 1, source: 'visibility', visibility: 500, levelHour: 3, score: 80 } }), 1],
    ['risk_fog', aggOf({ fog: { level: 2, source: 'visibility', visibility: 150, levelHour: 3, score: 80 } }), 2],
    ['risk_fog', aggOf({ fog: { level: 3, source: 'visibility', visibility: 40, levelHour: 3, score: 80 } }), 3],
    ['risk_rain', aggOf({ rain: 21 }), 1],
    ['risk_rain', aggOf({ rain: 51 }), 2],
    ['risk_wind', aggOf({ gusts: 61, elevation: 100 }), 2],
    ['risk_wind', aggOf({ gusts: 101, elevation: 100 }), 4],
    ['risk_heat', aggOf({ tempMaxRef: 39, tempMax: 39 }), 3],
    ['risk_thunderstorm', aggOf({ code: 95, cape: 500 }), 2],
    ['risk_thunderstorm', aggOf({ code: 95, cape: 500, hailMetrics: { wmaxshear: 850 } }), 3]
  ];
  let coh = true; const bad = [];
  for (const [m, a, exp] of HAZ) {
    const v = ctx.getMetricValue(m, a);
    const col = ctx.colorForMetricValue(m, v);
    if (v !== exp || col !== ctx.RISK_BAND_COLORS[exp]) { coh = false; bad.push([m, exp, v, col]); }
  }
  ok('C1: 10 casi reali (nebbia/pioggia/vento/caldo/temporale): getMetricValue(risk_X) = livello del badge e colore = RISK_BAND_COLORS[livello] (L1 incluso)', coh, JSON.stringify(bad));
  const fog1 = HAZ[0][1];
  ok('C2: nebbia L1: metrica risk_fog=1 (lime #a3e635) mentre il Rischio complessivo resta 0 (L1 solo badge/lista nel complessivo)',
    ctx.getMetricValue('risk_fog', fog1) === 1 && ctx.colorForMetricValue('risk_fog', 1) === '#a3e635' &&
    ctx.getMetricValue('risk', fog1) === 0 && ctx.colorForMetricValue('risk', 0) === '#22c55e');
  const infoRain = aggOf({ prob: 80, rain: 5 });
  ok('C3: pioggia solo informativa (prob>60%, sotto soglia): risk_rain=0 (verde), non 1; badge info escluso dal filtro',
    ctx.getMetricValue('risk_rain', infoRain) === 0 && ctx.colorForMetricValue('risk_rain', 0) === '#22c55e' &&
    ctx.riskFilterRisksForHazardMetric(ctx.computeRisksForAgg(infoRain), 'risk_rain').length === 0);
  const miss = aggOf({ dataMissing: true });
  ok('C4: dato mancante: TUTTE le metriche pericolo = null -> grigio #334155 (mai verde/0 inventato)',
    Object.keys(ctx.RISK_HAZARD_METRICS).every((m) => ctx.getMetricValue(m, miss) === null && ctx.colorForMetricValue(m, null) === '#334155'));
  const gustAgg = aggOf({ gusts: 61, elevation: 100, rain: 0 });
  const listG = ctx.computeRisksForDualAgg(gustAgg);
  ok('C5: filtro badge per pericolo: risk_wind tiene solo wind, risk_fog solo fog, risk_cold tiene cold+extreme_cold; non-pericolo lascia invariato',
    eq(ctx.riskFilterRisksForHazardMetric(listG, 'risk_wind').map((r) => r.id), ['wind']) &&
    eq(ctx.riskFilterRisksForHazardMetric([{ id: 'fog', level: 2 }, { id: 'wind', level: 3 }, { id: 'rain', level: 1, info: true }], 'risk_fog').map((r) => r.id), ['fog']) &&
    eq(ctx.riskFilterRisksForHazardMetric([{ id: 'cold', level: 2 }, { id: 'extreme_cold', level: 4 }, { id: 'fog', level: 2 }], 'risk_cold').map((r) => r.id), ['cold', 'extreme_cold']) &&
    ctx.riskFilterRisksForHazardMetric(listG, 'risk').length === listG.length);
  // supercell: OFF nascosto/fuori fill, ON livello 5 viola; metrica e filtro coerenti
  const supAgg = aggOf({ code: 95, cape: 1000, rain: 2, severeIndices: { shear06: 25, srh3: 150, scp: 2 }, hailMetrics: { wmaxshear: 1500 } });
  ctx.isSviluppoActive = false;
  const supOff = ctx.computeRisksForDualAgg(supAgg);
  const offVal = ctx.getMetricValue('risk_supercell', supAgg);
  const offFilt = ctx.riskFilterRisksForHazardMetric(supOff, 'risk_supercell');
  ctx.isSviluppoActive = true;
  const supOn = ctx.computeRisksForDualAgg(supAgg);
  const onVal = ctx.getMetricValue('risk_supercell', supAgg);
  const onFilt = ctx.riskFilterRisksForHazardMetric(supOn, 'risk_supercell');
  ok('C6: supercell DEV: OFF risk_supercell=0 e filtro vuoto (badge nascosto/fuori fill); ON risk_supercell=5 (viola #a855f7) e filtro=[supercell]',
    offVal === 0 && offFilt.length === 0 && onVal === 5 && ctx.colorForMetricValue('risk_supercell', onVal) === '#a855f7' &&
    eq(onFilt.map((r) => r.id), ['supercell']) && onFilt[0].level === 5);
  ctx.isSviluppoActive = false;
  ok('C7: legenda pericolo compatta: 5 chip Nessuno + L1 Debole/L2 Moderato/L3 Forte/L4 Estremo, L5 Mesociclone solo con Sviluppo ON e solo per supercell',
    eq(ctx.riskHazardLegendItems('risk_fog').map((x) => x[1]), ['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo']) &&
    ctx.riskHazardLegendItems('risk_supercell').length === 5 &&
    (() => { ctx.isSviluppoActive = true; const a = ctx.riskHazardLegendItems('risk_supercell'); const n = a.length; const n2 = ctx.riskHazardLegendItems('risk_fog').length; ctx.isSviluppoActive = false; return n === 6 && a[5][1] === 'L5 Mesociclone' && n2 === 5; })());
  ok('C8: RISK_HAZARD_METRICS copre 12 pericoli con id attesi (rain/wind/thunderstorm/hail/snow/freezing_rain/ice/freeze_thaw/cold+extreme_cold/heat/fog/supercell)',
    Object.keys(ctx.RISK_HAZARD_METRICS).length === 12 &&
    eq(ctx.RISK_HAZARD_METRICS.risk_cold.ids, ['cold', 'extreme_cold']) &&
    Object.keys(ctx.RISK_HAZARD_METRICS).every((m) => ctx.isRiskHazardMetric(m) === true) &&
    ctx.isRiskHazardMetric('risk') === false && ctx.isRiskHazardMetric('wind') === false && ctx.isRiskHazardMetric('hail') === false);
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
