#!/usr/bin/env node
// HARNESS DI MISURA DEL SISTEMA DI RISCHIO (Intervento 6, sezione 6 del disciplinare).
//
// Carica le funzioni REALI del client attivo (stesso metodo dei test .mjs:
// estrazione delle funzioni e del blocco SnowIceBadge dal file HTML e
// esecuzione in un contesto vm) e le esegue sui dati live pubblicati:
//   node scripts/quality/risk_audit_harness.mjs <html> <points.json> <provinces.json>
// Stampa su stdout un unico oggetto JSON (nessun orologio, deterministico).
//
// Nessuna formula viene riscritta qui: livelli pericolo, componenti del fill,
// riepilogo complessivo e metriche per pericolo sono quelli del client.
// Il file Python scripts/quality/risk_audit.py aggiunge l'analisi statica
// dell'HTML, il confronto con la cattura di verifica e scrive il JSON finale.

import fs from 'node:fs';
import vm from 'node:vm';

const HTML = process.argv[2];
const POINTS = process.argv[3];
const PROVINCES = process.argv[4];
if (!HTML || !POINTS || !PROVINCES) {
  console.error('uso: risk_audit_harness.mjs <html> <points.json> <provinces.json>');
  process.exit(2);
}
const src = fs.readFileSync(HTML, 'utf8');

// ---------- estrazione (stessa logica dei test .mjs del repo) ----------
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

const MAIN_FUNCS = [
  'isSnowCode', 'isThunderstormCode', 'isConvectiveShowerCode', 'visibleSummaryRisks', 'visibleSummaryComponents', 'summaryRiskLabel',
  'riskIconSvg', 'riskDiscHtml', 'mergeZoneRiskLists', 'mergeSnowIceBadgeResults', 'snowIceBadgeResultForAgg', 'snowIceRisksForAgg',
  'computeRisksForDualAgg', 'mergeOrgClass', 'mergeRiskLists', 'riskLevelLineTemp', 'riskTempDetail', 'riskLevelLine', 'riskLevelImpact', 'riskDriverLine',
  'orgClassOf', 'orgPhrase', 'orgShortOf', 'orgFromAgg', 'orgImpactNote', 'thunderOrgRisk', 'riskComponentLabel',
  'zoneRiskRank', 'zoneRiskImportance', 'zoneRiskCompare', 'zoneRiskComponents', 'mergeComponentLists', 'computeZoneRiskSummary',
  'riskLevelRainValue', 'riskLevelRain12hValue', 'riskRain12hAt', 'riskRain12hForStore', 'riskLevelRainForAgg', 'riskRainReasonForAgg',
  'riskLevelWindValue', 'riskLevelRainBadge', 'riskLevelWindBadge', 'riskLevelR2', 'riskThresholds', 'riskElevBandName',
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
  'riskHazardLevel', 'riskHazardLegendItems', 'riskFilterRisksForHazardMetric', 'riskHazardThresholdNote'
];
const MAIN_VARS = [
  'CONV_POTENTIAL_LABEL', 'RISK_DEFS', 'RISK_IMPORTANCE', 'RISK_PLAIN_NAMES', 'RISK_LEVEL_WORD', 'GATE_LEVEL_WORD',
  'CONV_CAPE_SAT', 'CONV_RH_DRY', 'CONV_WMS_MIN', 'ORG_WMS_MIN', 'ORG_SHEAR_MIN', 'ORG_SRH_MIN', 'WIND_GUST_LEVEL_THRESHOLDS',
  'SNOW_ICE_RISK_IDS', 'R2_COVERED_RISK_IDS', 'FOG_DPD_SAT', 'FOG_DPD_DRY', 'FOG_WIND_CALM', 'FOG_WIND_MIXED', 'FOG_RH_LOW',
  'FOG_RH_HIGH', 'FOG_COLOR_MIN_SCORE', 'FOG_COLOR_MAX_WIND_KMH', 'FOG_COLOR_MIN_RH', 'RISK_BAND_COLORS', 'FOG_BAND_COLORS',
  'RISK_HAZARD_METRICS', 'INDICI_RISCHIO_VERSION', 'HAZARD_LABELS'
];

const snowMarker = src.indexOf('/* SNOW_ICE_BADGE');
if (snowMarker < 0) throw new Error('blocco SNOW_ICE_BADGE non trovato');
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
  var datasetState = { day0: '2026-12-30' }; var regionsData = []; var provinceSamplePoints = [];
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
  if (ib >= 0 && ie > ib) vm.runInContext(mainSrc.slice(ib, ie), ctx, { filename: 'indici_pure.js' });
}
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
if (missing.length) {
  console.error('ESTRAZIONE INCOMPLETA: ' + JSON.stringify(missing));
  process.exit(3);
}

// ---------- utilita ----------
const inc = (obj, key, n = 1) => { obj[key] = (obj[key] || 0) + n; };
const max0 = (a, b) => Math.max(a || 0, b || 0);
function sortedObj(obj) {
  const out = {};
  for (const k of Object.keys(obj).sort()) out[k] = obj[k];
  return out;
}
function sortedCounts(obj) {
  const out = {};
  for (const k of Object.keys(obj).sort((a, b) => obj[b] - obj[a] || String(a).localeCompare(String(b)))) out[k] = obj[k];
  return out;
}

// ---------- dichiarazioni del client ----------
const R = ctx.riskThresholds();
const HAZ = ctx.RISK_HAZARD_METRICS;
const METRIC_KEYS = Object.keys(HAZ).sort();
const declared = {
  thresholds: JSON.parse(JSON.stringify(R)),
  hazard_metrics: JSON.parse(JSON.stringify(HAZ)),
  hazard_notes: {},
  legend_items: {},
  r2_covered_ids: Object.keys(ctx.R2_COVERED_RISK_IDS || {}),
  risk_importance: Array.from(ctx.RISK_IMPORTANCE || []),
  risk_defs: {},
  risk_plain_names: JSON.parse(JSON.stringify(ctx.RISK_PLAIN_NAMES || {})),
  fill_min_level: R.fillMinLevel
};
for (const m of METRIC_KEYS) {
  declared.hazard_notes[m] = ctx.riskHazardThresholdNote(m);
  declared.legend_items[m] = ctx.riskHazardLegendItems(m);
}
for (const k of Object.keys(ctx.RISK_DEFS)) declared.risk_defs[k] = { label: ctx.RISK_DEFS[k].label, color: ctx.RISK_DEFS[k].color };

// ---------- valutazione di un aggregato (stessa logica del client) ----------
function phenomOf(sum) {
  if (!sum || !sum.level) return null;
  const id = sum.driverId;
  if (id === 'risk') {
    const lbl = String(sum.driverLabel || '');
    if (/^pioggia/i.test(lbl)) return 'rain';
    if (/^raffiche/i.test(lbl)) return 'wind';
    return 'risk_other';
  }
  return id || 'none';
}
function evalAgg(agg, dev) {
  ctx.isSviluppoActive = !!dev;
  let list = ctx.computeRisksForAgg(agg) || [];
  if (!dev) list = ctx.visibleSummaryRisks(list) || list; // con Sviluppo OFF supercell non e' un badge visibile
  const active = {};
  const info = {};
  for (const r of list) {
    if (!r || !r.level) continue;
    if (r.info) { info[r.id] = Math.max(info[r.id] || 0, r.level); }
    else active[r.id] = Math.max(active[r.id] || 0, r.level);
  }
  const comps = ctx.zoneRiskComponents(agg) || [];
  const sum = ctx.computeZoneRiskSummary(agg) || { level: 0, driverId: null, driverLabel: '', components: [] };
  const metrics = {};
  for (const m of METRIC_KEYS) metrics[m] = ctx.riskHazardLevel(m, agg);
  return {
    active: sortedObj(active),
    info: sortedObj(info),
    comps: comps.map((c) => ({ id: c.id, level: c.level, label: c.label })),
    summary: { level: sum.level, driverId: sum.driverId, driverLabel: sum.driverLabel, driverPhenomenon: phenomOf(sum),
               componentIds: (sum.components || []).map((c) => c.id) },
    metrics: sortedObj(metrics)
  };
}

// ---------- dati live ----------
const data = JSON.parse(fs.readFileSync(POINTS, 'utf8'));
const provPayload = JSON.parse(fs.readFileSync(PROVINCES, 'utf8'));
ctx.datasetState.day0 = data.day0;
const MODELS = data.models.slice();
const NDAYS = data.forecast_days;
const dayKeys = [];
for (let d = 0; d < NDAYS; d++) {
  const p0 = (provPayload.provinces || [])[0];
  dayKeys.push((p0 && p0.days && p0.days[d] && p0.days[d].day) || ('day' + d));
}
const pointsByProv = new Map();
for (const pt of data.points) {
  if (!pointsByProv.has(pt.provinceIdx)) pointsByProv.set(pt.provinceIdx, []);
  pointsByProv.get(pt.provinceIdx).push(pt);
}
function tempRefFor(pidx, model) {
  const list = pointsByProv.get(pidx) || [];
  let best = null, bestE = null;
  for (const pt of list) {
    const md = pt.models[model];
    if (!md || !md.daily || !md.hourly) continue;
    const e = pt.elevation;
    if (e === null || e === undefined || !isFinite(e)) continue;
    if (best === null || Number(e) < bestE) { best = pt; bestE = Number(e); }
  }
  if (!best) return null;
  const md = best.models[model];
  return {
    elev: Math.round(bestE),
    band: ctx.italiaElevBand(bestE),
    tmin: md.daily.temperature_2m_min || null,
    tmax: md.daily.temperature_2m_max || null,
    temp: (md.hourly && md.hourly.temperature_2m) || null
  };
}
function buildAggs(pidx, model, d, tref) {
  ctx.currentDay = d; ctx.currentHour = 'all'; ctx.isSviluppoActive = false;
  const out = [];
  for (const pt of (pointsByProv.get(pidx) || [])) {
    const md = pt.models[model];
    if (!md || !md.daily || !md.hourly) continue;
    const store = { elevation: pt.elevation, hourly: md.hourly, daily: md.daily };
    if (tref) store._tempRef = tref;
    const agg = ctx.computeAggregateForStore(store);
    agg.__ptId = pt.id; agg.__prov = pidx;
    out.push({ pt, agg });
  }
  return out;
}

function newCaseCounters() {
  return {
    cases: 0,
    overall_level_dist: {},
    overall_ge2: 0,
    fill_cases: 0,
    l1_only_cases: 0,
    components_count_dist: {},
    multihazard_ge2: 0,
    driver_id: {},
    driver_phenomenon: {},
    driver_label_top: {},
    active_ge1: {},
    active_ge2: {},
    metric_ge1: {},
    metric_ge2: {},
    metric_max: {},
    info_only: {},
    coherence_ge2_eq: 0,
    coherence_mismatch: 0,
    coherence_mismatch_examples: [],
    r2_eq_max_rain_wind: 0,
    r2_ne_max_rain_wind: 0,
    r2_mismatch_examples: [],
    hail_ge1: 0,
    hail_ge2: 0,
    hail_ge2_gt_overall: 0,
    hail_ge2_eq_overall: 0,
    hail_ge2_overall_lt2: 0,
    snow_possible_ge1: 0,
    snow_possible_without_fill: 0,
    heat_l1: 0,
    cold_l1: 0,
    fog_l1: 0,
    info_only_rain: 0,
    info_only_thunderstorm: 0
  };
}
function tallyCase(c, ev, agg) {
  c.cases++;
  inc(c.overall_level_dist, String(ev.summary.level));
  if (ev.summary.level >= 2) {
    c.overall_ge2++;
    inc(c.driver_id, String(ev.summary.driverId));
    inc(c.driver_phenomenon, String(ev.summary.driverPhenomenon || 'none'));
    const lbl = String(ev.summary.driverLabel || '').slice(0, 80);
    inc(c.driver_label_top, lbl);
  }
  const ncomp = ev.comps.length;
  inc(c.components_count_dist, String(ncomp));
  if (ncomp >= 1) c.fill_cases++;
  if (!ev.summary.level && Object.keys(ev.active).length) c.l1_only_cases++;
  if (ncomp >= 2) c.multihazard_ge2++;
  for (const id of Object.keys(ev.active)) {
    const lv = ev.active[id];
    if (lv >= 1) inc(c.active_ge1, id);
    if (lv >= 2) inc(c.active_ge2, id);
  }
  for (const id of Object.keys(ev.info)) {
    if (!ev.active[id]) inc(c.info_only, id);
  }
  for (const m of METRIC_KEYS) {
    const v = ev.metrics[m];
    if (v !== null && v !== undefined) {
      if (v >= 1) inc(c.metric_ge1, m);
      if (v >= 2) inc(c.metric_ge2, m);
      if (v > (c.metric_max[m] || 0)) c.metric_max[m] = v;
    }
  }
  // coerenza: complessivo (livelli >=2, il fill parte da 2) = massimo dei livelli >=2
  // dei pericoli, esclusa la grandine (fuori dal complessivo) e supercell (solo Sviluppo).
  let mx = 0;
  for (const m of METRIC_KEYS) {
    if (m === 'risk_hail' || m === 'risk_supercell') continue;
    const v = ev.metrics[m] || 0;
    if (v >= 2 && v > mx) mx = v;
  }
  if (mx === ev.summary.level) c.coherence_ge2_eq++;
  else {
    c.coherence_mismatch++;
    if (c.coherence_mismatch_examples.length < 12) {
      c.coherence_mismatch_examples.push({ pt: agg.__ptId, prov: agg.__prov, level: ev.summary.level, max: mx,
        driver: ev.summary.driverId, metrics: ev.metrics });
    }
  }
  // coerenza R2 <-> badge pioggia/vento
  const r2 = agg.r2Level || 0;
  const mxrw = Math.max(ev.active.rain || 0, ev.active.wind || 0);
  if (r2 === mxrw) c.r2_eq_max_rain_wind++;
  else {
    c.r2_ne_max_rain_wind++;
    if (c.r2_mismatch_examples.length < 12) {
      c.r2_mismatch_examples.push({ pt: agg.__ptId, prov: agg.__prov, r2: r2, rain: ev.active.rain || 0, wind: ev.active.wind || 0,
        r2Reason: agg.r2Reason });
    }
  }
  const hail = ev.active.hail || 0;
  if (hail >= 1) c.hail_ge1++;
  if (hail >= 2) {
    c.hail_ge2++;
    if (hail > ev.summary.level) c.hail_ge2_gt_overall++;
    if (hail === ev.summary.level) c.hail_ge2_eq_overall++;
    if (ev.summary.level < 2) c.hail_ge2_overall_lt2++;
    if (!ev.comps.some((x) => x.id === 'hail')) { /* esclusione attesa */ }
  }
  if ((ev.active.snow_possible || 0) >= 1) {
    c.snow_possible_ge1++;
    if (ncomp === 0) c.snow_possible_without_fill++;
  }
  if ((ev.active.heat || 0) === 1) c.heat_l1++;
  if ((ev.active.cold || 0) === 1 || (ev.active.extreme_cold || 0) === 1) c.cold_l1++;
  if ((ev.active.fog || 0) === 1) c.fog_l1++;
  if (ev.info.rain && !ev.active.rain) c.info_only_rain++;
  if (ev.info.thunderstorm && !ev.active.thunderstorm) c.info_only_thunderstorm++;
}
function finalizeCase(c) {
  const out = { ...c };
  out.overall_level_dist = sortedObj(c.overall_level_dist);
  out.components_count_dist = sortedObj(c.components_count_dist);
  out.driver_id = sortedCounts(c.driver_id);
  out.driver_phenomenon = sortedCounts(c.driver_phenomenon);
  out.driver_label_top = Object.fromEntries(Object.entries(c.driver_label_top).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 15));
  out.active_ge1 = sortedCounts(c.active_ge1);
  out.active_ge2 = sortedCounts(c.active_ge2);
  out.metric_ge1 = sortedCounts(c.metric_ge1);
  out.metric_ge2 = sortedCounts(c.metric_ge2);
  out.metric_max = sortedObj(c.metric_max);
  out.info_only = sortedCounts(c.info_only);
  return out;
}

const byDayModel = {};
const totals = newCaseCounters();
const totalsDevOn = newCaseCounters();
const byDay = {};
const byModel = {};
const provCounters = {
  cases: 0, level_dist: {}, driver_id: {}, driver_phenomenon: {}, points_per_province_dist: {},
  gt_selected_point: 0, eq_selected_point: 0, lt_selected_point: 0, driver_diff_vs_selected: 0,
  hail_ge1: 0, hail_ge2: 0, snow_ge2: 0, multi_ge2: 0,
  dual_cases: 0, dual_level_dist: {}, dual_eq_max_single: 0, dual_ne_max_single: 0,
  dual_driver_phenomenon: {}, dual_gt_selected: 0, dual_eq_selected: 0, dual_lt_selected: 0
};
for (const pidx of Array.from(pointsByProv.keys()).sort((a, b) => a - b)) {
  inc(provCounters.points_per_province_dist, String((pointsByProv.get(pidx) || []).length));
}
const selPointByProvDay = {};
for (const pr of (provPayload.provinces || [])) {
  const sp = pr.selected_point || {};
  selPointByProvDay[pr.idx] = sp.id;
}

for (const model of MODELS) {
  byModel[model] = newCaseCounters();
}
for (let d = 0; d < NDAYS; d++) {
  byDay[String(d)] = newCaseCounters();
  for (const model of MODELS) {
    const key = model + '|' + String(d);
    const c = newCaseCounters();
    const cOn = newCaseCounters();
    const provAggByProv = new Map();
    for (const pidx of Array.from(pointsByProv.keys()).sort((a, b) => a - b)) {
      const tref = tempRefFor(pidx, model);
      const aggs = buildAggs(pidx, model, d, tref);
      provAggByProv.set(pidx, aggs);
      for (const { pt, agg } of aggs) {
        agg.__ptId = pt.id; agg.__prov = pidx;
        const ev = evalAgg(agg, false);
        tallyCase(c, ev, agg);
        tallyCase(byModel[model], ev, agg);
        tallyCase(byDay[String(d)], ev, agg);
        tallyCase(totals, ev, agg);
        const evOn = evalAgg(agg, true);
        tallyCase(cOn, evOn, agg);
        tallyCase(totalsDevOn, evOn, agg);
      }
    }
    byDayModel[key] = finalizeCase(c);
    byDayModel[key + '|dev_on'] = finalizeCase(cOn);
    // ---- livello PROVINCIA (aggregazione multi-punto reale del client) ----
    const provList = (provPayload.provinces || []).slice().sort((a, b) => a.idx - b.idx);
    for (const pr of provList) {
      const aggs = provAggByProv.get(pr.idx) || [];
      if (!aggs.length) continue;
      const aggList = aggs.map((x) => x.agg);
      provCounters.cases++;
      const provAgg = (aggList.length > 1) ? { _zonePointAggs: aggList } : aggList[0];
      const ev = evalAgg(provAgg, false);
      inc(provCounters.level_dist, String(ev.summary.level));
      if (ev.summary.level >= 2) {
        inc(provCounters.driver_id, String(ev.summary.driverId));
        inc(provCounters.driver_phenomenon, String(ev.summary.driverPhenomenon || 'none'));
      }
      if (ev.comps.length >= 2) provCounters.multi_ge2++;
      if ((ev.active.hail || 0) >= 1) provCounters.hail_ge1++;
      if ((ev.active.hail || 0) >= 2) provCounters.hail_ge2++;
      if ((ev.active.snow || 0) >= 2) provCounters.snow_ge2++;
      // confronto col solo punto selezionato (selected_point di meteorisk-provinces.json)
      const spid = selPointByProvDay[pr.idx];
      const sel = aggs.find((x) => x.pt.id === spid);
      if (sel) {
        const evSel = evalAgg(sel.agg, false);
        if (ev.summary.level > evSel.summary.level) provCounters.gt_selected_point++;
        else if (ev.summary.level < evSel.summary.level) provCounters.lt_selected_point++;
        else provCounters.eq_selected_point++;
        if ((ev.summary.driverPhenomenon || null) !== (evSel.summary.driverPhenomenon || null)) provCounters.driver_diff_vs_selected++;
      }
    }
    provAggByProv.clear();
  }
}
// dual model per provincia/giorno: ogni modello i suoi livelli, poi massimo
for (let d = 0; d < NDAYS; d++) {
  const perModel = {};
  for (const model of ['best_match', 'ecmwf_ifs']) {
    if (!MODELS.includes(model)) continue;
    perModel[model] = new Map();
    for (const pidx of Array.from(pointsByProv.keys()).sort((a, b) => a - b)) {
      const tref = tempRefFor(pidx, model);
      const aggs = buildAggs(pidx, model, d, tref);
      perModel[model].set(pidx, aggs.map((x) => x.agg));
    }
  }
  if (!perModel.best_match || !perModel.ecmwf_ifs) continue;
  for (const pidx of Array.from(pointsByProv.keys()).sort((a, b) => a - b)) {
    const aList = perModel.best_match.get(pidx) || [];
    const bList = perModel.ecmwf_ifs.get(pidx) || [];
    if (!aList.length || !bList.length) continue;
    const aggA = aList.length > 1 ? { _zonePointAggs: aList } : aList[0];
    const aggB = bList.length > 1 ? { _zonePointAggs: bList } : bList[0];
    const dual = { _modelAggA: aggA, _modelAggB: aggB };
    const evDual = evalAgg(dual, false);
    const evA = evalAgg(aggA, false);
    const evB = evalAgg(aggB, false);
    provCounters.dual_cases++;
    inc(provCounters.dual_level_dist, String(evDual.summary.level));
    if (evDual.summary.level >= 2) inc(provCounters.dual_driver_phenomenon, String(evDual.summary.driverPhenomenon || 'none'));
    const mx = Math.max(evA.summary.level, evB.summary.level);
    if (evDual.summary.level === mx) provCounters.dual_eq_max_single++;
    else provCounters.dual_ne_max_single++;
    const spid = selPointByProvDay[pidx];
    const selA = aList.find((x) => x.__ptId === spid);
    const selB = bList.find((x) => x.__ptId === spid);
    const selAgg = selA && selB ? { _modelAggA: selA, _modelAggB: selB } : (selA || selB);
    if (selAgg) {
      const evSel = evalAgg(selAgg, false);
      if (evDual.summary.level > evSel.summary.level) provCounters.dual_gt_selected++;
      else if (evDual.summary.level < evSel.summary.level) provCounters.dual_lt_selected++;
      else provCounters.dual_eq_selected++;
    }
  }
  for (const model of Object.keys(perModel)) perModel[model].clear();
}
provCounters.level_dist = sortedObj(provCounters.level_dist);
provCounters.driver_id = sortedCounts(provCounters.driver_id);
provCounters.driver_phenomenon = sortedCounts(provCounters.driver_phenomenon);
provCounters.points_per_province_dist = sortedObj(provCounters.points_per_province_dist);
provCounters.dual_level_dist = sortedObj(provCounters.dual_level_dist);
provCounters.dual_driver_phenomenon = sortedCounts(provCounters.dual_driver_phenomenon);

// ---------- probe con aggregati sintetici (funzioni reali) ----------
function aggOf(o) {
  return Object.assign({ prob: 0, rain: 0, showers: 0, wind: 0, gusts: 0, code: 3, cape: 0,
    severeIndices: {}, hailMetrics: {}, hailSizeMetrics: null, tempMaxRef: null, tempMax: null, tempMinRef: null,
    tempMin: null, tempRefBand: null, fog: null, scLevel: 0, rh850: null, rh700: null, elevation: 100,
    dataMissing: false, heatPersistLevel: 0, r2Level: null, r2Reason: null }, o);
}
function probeAgg(name, o, dev) {
  const agg = aggOf(o);
  const ev = evalAgg(agg, !!dev);
  return { name, dev: !!dev, active: ev.active, info: ev.info, comps: ev.comps, summary: ev.summary, metrics: ev.metrics };
}
const probes = [
  probeAgg('rain_24h_21_L1', { rain: 21 }),
  probeAgg('rain_24h_51_L2', { rain: 51 }),
  probeAgg('rain_24h_91_L3', { rain: 91 }),
  probeAgg('rain_24h_131_L4', { rain: 131 }),
  probeAgg('rain_12h_46_L2', { rain: 5, rain12h: 46, r2Level: 2, r2Reason: 'pioggia oltre 45 mm/12h' }),
  probeAgg('wind_gust_45_L1', { gusts: 45 }),
  probeAgg('wind_gust_65_L2', { gusts: 65 }),
  probeAgg('wind_gust_85_L3', { gusts: 85 }),
  probeAgg('wind_gust_105_L4', { gusts: 105 }),
  probeAgg('wind_mean_only_90', { wind: 90, gusts: 20 }),
  probeAgg('fog_vis_900_L1', { fog: { level: 1, source: 'visibility', visibility: 900, levelHour: 3, score: 60 } }),
  probeAgg('fog_vis_400_L2', { fog: { level: 2, source: 'visibility', visibility: 400, levelHour: 3, score: 80 } }),
  probeAgg('fog_vis_30_L3', { fog: { level: 3, source: 'visibility', visibility: 30, levelHour: 3, score: 90 } }),
  probeAgg('fog_vis_10_L4', { fog: { level: 4, source: 'visibility', visibility: 10, levelHour: 3, score: 95 } }),
  probeAgg('heat_36_L1', { tempMax: 36, tempMaxRef: 36 }),
  probeAgg('heat_38_5_L2', { tempMax: 38.5, tempMaxRef: 38.5 }),
  probeAgg('heat_39_5_L3', { tempMax: 39.5, tempMaxRef: 39.5 }),
  probeAgg('heat_41_L4', { tempMax: 41, tempMaxRef: 41 }),
  probeAgg('cold_m1_L1_low', { tempMin: -1, tempMinRef: -1, elevation: 100, tempRefBand: 'pianura' }),
  probeAgg('cold_m9_L2_low', { tempMin: -9, tempMinRef: -9, elevation: 100, tempRefBand: 'pianura' }),
  probeAgg('cold_m13_L3_low', { tempMin: -13, tempMinRef: -13, elevation: 100, tempRefBand: 'pianura' }),
  probeAgg('cold_m21_L4_low', { tempMin: -21, tempMinRef: -21, elevation: 100, tempRefBand: 'pianura' }),
  probeAgg('thunder_code95_L2', { code: 95, cape: 300, rain: 2 }),
  probeAgg('thunder_org_wms850_L3', { code: 95, cape: 500, rain: 2, hailMetrics: { wmaxshear: 850 } }),
  probeAgg('thunder_meso_no_dev', { code: 95, cape: 1500, rain: 5, severeIndices: { shear06: 25, srh3: 150, scp: 3 }, hailMetrics: { wmaxshear: 2000 }, rain12h: 0 }, false),
  probeAgg('thunder_meso_dev_on', { code: 95, cape: 1500, rain: 5, severeIndices: { shear06: 25, srh3: 150, scp: 3 }, hailMetrics: { wmaxshear: 2000 }, rain12h: 0 }, true),
  probeAgg('hail_L2_mediumlarge', { code: 3, rain: 3, cape: 600, showers: 0, hailMetrics: { category: 'medium-large' }, hailSizeMetrics: { category: 'medium-large' } }),
  probeAgg('hail_L4_verylarge', { code: 3, rain: 3, cape: 600, hailMetrics: { category: 'very-large' }, hailSizeMetrics: { category: 'very-large' } })
];

// ---------- probe da STORE (computeAggregateForStore reale) per il confronto con la cattura di verifica ----------
const N = 72;
const arr = (v) => new Array(N).fill(v);
function mkHourly(over) {
  const H = {
    temperature_850hPa: arr(15), dew_point_850hPa: arr(12), temperature_700hPa: arr(5), dew_point_700hPa: arr(2), temperature_500hPa: arr(-15),
    relative_humidity_850hPa: arr(60), relative_humidity_700hPa: arr(50), wind_speed_850hPa: arr(20), wind_direction_850hPa: arr(200),
    wind_speed_500hPa: arr(30), wind_direction_500hPa: arr(250), windspeed_10m: arr(10), winddirection_10m: arr(180), cape: arr(0),
    geopotential_height_850hPa: arr(1500), geopotential_height_700hPa: arr(3000), geopotential_height_500hPa: arr(5500),
    total_column_integrated_water_vapour: arr(15), lifted_index: arr(2), convective_inhibition: arr(0), weathercode: arr(3),
    showers: arr(0), precipitation: arr(0), windgusts_10m: arr(10), precipitation_probability: arr(10),
    temperature_2m: arr(10), dew_point_2m: arr(5), relativehumidity_2m: arr(70), pressure_msl: arr(1013), visibility: arr(10000),
    snowfall_water_equivalent: arr(0), snowfall: arr(0), snow_depth: arr(0), freezing_level_height: arr(2500), k_index: arr(null),
    cloud_cover: arr(50), wind_speed_600hPa: arr(25), wind_direction_600hPa: arr(240), temperature_600hPa: arr(-5), dew_point_600hPa: arr(-10)
  };
  return Object.assign(H, over || {});
}
function mkStore(o) {
  o = o || {};
  const hourly = mkHourly(o.hourly);
  const daily = Object.assign({ precipitation_sum: [0, 0, 0], weathercode: [3, 3, 3], temperature_2m_max: [10, 10, 10], temperature_2m_min: [5, 5, 5] }, o.daily || {});
  const elev = o.elevation != null ? o.elevation : 100;
  return {
    hourly,
    daily,
    elevation: elev,
    _tempRef: { elev, band: ctx.italiaElevBand(elev), tmax: daily.temperature_2m_max, tmin: daily.temperature_2m_min, temp: hourly.temperature_2m }
  };
}
const storeSpecs = [
  { name: 'rain_25_24h', daily: { precipitation_sum: [25, 0, 0] }, hourly: { precipitation: arr(0) } },
  { name: 'rain_55_24h', daily: { precipitation_sum: [55, 0, 0] }, hourly: { precipitation: arr(0) } },
  { name: 'rain_100_24h', daily: { precipitation_sum: [100, 0, 0] }, hourly: { precipitation: arr(0) } },
  { name: 'rain_140_24h', daily: { precipitation_sum: [140, 0, 0] }, hourly: { precipitation: arr(0) } },
  { name: 'rain_10_24h', daily: { precipitation_sum: [10, 0, 0] }, hourly: { precipitation: arr(0) } },
  { name: 'gusts_45', daily: {}, hourly: { windgusts_10m: arr(45) } },
  { name: 'gusts_65', daily: {}, hourly: { windgusts_10m: arr(65) } },
  { name: 'gusts_85', daily: {}, hourly: { windgusts_10m: arr(85) } },
  { name: 'gusts_105', daily: {}, hourly: { windgusts_10m: arr(105) } },
  { name: 'heat_36', daily: { temperature_2m_max: [36, 10, 10] }, hourly: { temperature_2m: arr(36) } },
  { name: 'heat_38_5', daily: { temperature_2m_max: [38.5, 10, 10] }, hourly: { temperature_2m: arr(38.5) } },
  { name: 'heat_39_5', daily: { temperature_2m_max: [39.5, 10, 10] }, hourly: { temperature_2m: arr(39.5) } },
  { name: 'heat_41', daily: { temperature_2m_max: [41, 10, 10] }, hourly: { temperature_2m: arr(41) } },
  { name: 'cold_m1', daily: { temperature_2m_max: [10, 10, 10], temperature_2m_min: [-1, 5, 5] }, hourly: { temperature_2m: (() => { const a = arr(10); for (let h = 18; h < 24; h++) a[h] = -1; return a; })() } },
  { name: 'cold_m9', daily: { temperature_2m_max: [10, 10, 10], temperature_2m_min: [-9, 5, 5] }, hourly: { temperature_2m: (() => { const a = arr(10); for (let h = 18; h < 24; h++) a[h] = -9; return a; })() } },
  { name: 'cold_m13', daily: { temperature_2m_max: [10, 10, 10], temperature_2m_min: [-13, 5, 5] }, hourly: { temperature_2m: (() => { const a = arr(10); for (let h = 18; h < 24; h++) a[h] = -13; return a; })() } },
  { name: 'cold_m21', daily: { temperature_2m_max: [10, 10, 10], temperature_2m_min: [-21, 5, 5] }, hourly: { temperature_2m: (() => { const a = arr(10); for (let h = 18; h < 24; h++) a[h] = -21; return a; })() } },
  { name: 'cold_m6_mont1000', elevation: 1000, daily: { temperature_2m_max: [10, 10, 10], temperature_2m_min: [-6, 5, 5] }, hourly: { temperature_2m: (() => { const a = arr(10); for (let h = 18; h < 24; h++) a[h] = -6; return a; })() } },
  { name: 'thunder_95_calm', daily: { weathercode: [95, 3, 3], precipitation_sum: [2, 0, 0] }, hourly: { weathercode: (() => { const a = arr(3); a[0] = 95; return a; })(), precipitation: arr(1), cape: arr(200), showers: arr(0) } },
  { name: 'thunder_95_org', daily: { weathercode: [95, 3, 3], precipitation_sum: [3, 0, 0] }, hourly: { weathercode: (() => { const a = arr(3); a[0] = 95; return a; })(), precipitation: arr(2), cape: arr(800), showers: arr(0.5) } },
  { name: 'fog_vis_900', daily: {}, hourly: { visibility: arr(900), relativehumidity_2m: arr(98), temperature_2m: arr(4), dew_point_2m: arr(3.5), windspeed_10m: arr(2), cloud_cover: arr(80) } },
  { name: 'fog_vis_30', daily: {}, hourly: { visibility: arr(30), relativehumidity_2m: arr(99), temperature_2m: arr(4), dew_point_2m: arr(3.8), windspeed_10m: arr(1), cloud_cover: arr(90) } }
];
const storeProbes = [];
for (const sp of storeSpecs) {
  const store = mkStore(sp);
  ctx.currentDay = 0; ctx.currentHour = 'all'; ctx.isSviluppoActive = false;
  const agg = ctx.computeAggregateForStore(store);
  const ev = evalAgg(agg, false);
  storeProbes.push({
    name: sp.name,
    input: { precip_sum: store.daily.precipitation_sum[0],
             gusts: store.hourly.windgusts_10m[0],
             temp_max: store.daily.temperature_2m_max[0],
             temp_min: store.daily.temperature_2m_min[0],
             weathercode: store.hourly.weathercode[0],
             cape_max: store.hourly.cape[0],
             elevation: store.elevation },
    r2: agg.r2Level, r2Reason: agg.r2Reason,
    active: ev.active, comps: ev.comps, summary: ev.summary, metrics: ev.metrics
  });
}

const out = {
  meta: {
    html: HTML.replace(/\\/g, '/').split('/').pop(),
    day0: data.day0,
    generated_at: data.generated_at || null,
    provinces_generated_at: provPayload.generated_at || null,
    days: dayKeys,
    models: MODELS,
    points: data.points.length,
    provinces: (provPayload.provinces || []).length,
    hours: 'vista giornaliera (currentHour=all), 3 giorni, 2 modelli, Sviluppo OFF (dev_on misurato a parte)',
    extraction_missing: missing
  },
  declared,
  live: {
    totals: finalizeCase(totals),
    totals_dev_on: finalizeCase(totalsDevOn),
    by_day_model: byDayModel,
    provinces: provCounters
  },
  probes,
  store_probes: storeProbes
};
process.stdout.write(JSON.stringify(out));
