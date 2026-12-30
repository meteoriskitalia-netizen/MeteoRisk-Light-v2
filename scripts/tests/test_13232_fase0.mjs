#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - P2 performance Fase 0 (solo client):
//   A. applyStaticDataset non chiama renderContinuousOverlay() (lo fa updateMapColors
//      quando continuousMode e' ON; con Sfuma OFF il boot non deve costruire il raster).
//   B. i virtuali del dual si riusano da best_match (stessi reali -> stessi valori)
//      invece di una terza densificazione; fallback se il primario non ha virtuali.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 300) : ''}`);
  if (!cond) failures++;
}
function grabFunction(name) {
  const start = src.indexOf('function ' + name + '(');
  if (start < 0) return '';
  let i = src.indexOf('{', start), depth = 0, j = i, inS = null, esc = false;
  for (; j < src.length; j++) {
    const c = src[j];
    if (inS) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === inS) inS = null; }
    else if (c === '"' || c === "'" || c === '`') inS = c;
    else if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { j++; break; } }
  }
  return src.slice(start, j);
}

const asdSrc = grabFunction('applyStaticDataset');
const umcSrc = grabFunction('updateMapColors');
ok('A1: applyStaticDataset estratta', asdSrc.length > 2000, asdSrc.length);
const asdCodeOnly = asdSrc.replace(/\/\/[^\n]*/g, '');
ok('A2: applyStaticDataset non contiene chiamate a renderContinuousOverlay (codice, commenti esclusi)',
  !/renderContinuousOverlay\s*\(/.test(asdCodeOnly));
ok('A3: updateMapColors chiama renderContinuousOverlay nel ramo continuousMode',
  /if\s*\(continuousMode\)\s*\{[\s\S]{0,500}renderContinuousOverlay\(\)/.test(umcSrc));
ok('A4: applyStaticDataset riusa i virtuali del primario per il dual (ramo _rawPrimary)',
  asdSrc.includes('rawPointStores[dualModel][_vk] = _rawPrimary[_vk]') &&
  asdSrc.includes('_densifiedModels[primaryModel]'));

// ---------- harness vm per applyStaticDataset ----------
function series(len, gen) { const a = []; for (let i = 0; i < len; i++) a.push(gen(i)); return a; }
function model(dailyMarker, hourlyMarker) {
  return {
    daily: {
      weathercode: [1, 2, 3],
      temperature_2m_max: [27 + dailyMarker, 28, 29],
      temperature_2m_min: [16, 17, 18],
      precipitation_sum: [0, 0, 0],
      windspeed_10m_max: [20, 22, 18],
      windgusts_10m_max: [40, 44, 36],
    },
    hourly: {
      weathercode: series(72, i => [0, 3, 51, 61, 95, 1, 2, 63][i % 8]),
      temperature_2m: series(72, i => 20 + hourlyMarker + 6 * Math.sin((2 * Math.PI * (i % 24)) / 24 - Math.PI / 2)),
      precipitation: series(72, () => 0),
    },
  };
}
function fixture() {
  const point = (id, prov) => ({
    id, provinceIdx: prov, sigla: 'P' + prov, coordIdx: 0, lat: 41 + id, lon: 12 + id, elevation: 100,
    models: { best_match: model(0, 0), ecmwf_ifs: model(2, 5) },
  });
  return { status: 'live', hours: 72, days: 3, points: [point(0, 0), point(1, 1)] };
}
function extractPureFromHtml() {
  // solo applyStaticDataset + un paio di helper puri usati per day0 (non serve il resto)
  return asdSrc;
}
function makeHarness(opts = {}) {
  const calls = { densify: [], render: 0, updateMapColors: 0, throwModel: opts.throwModel || null };
  const mains = {};
  function densifyVirtualPoints(m) {
    calls.densify.push(m);
    if (calls.throwModel === m) throw new Error('boom ' + m);
    if (!mains[m]) mains[m] = {};
    // stesso valore per best_match e dual (come i 39 virtuali reali verificati 39/39), diverso per ecmwf
    const marker = (m === 'best_match' || m === 'dual_best_ecmwf') ? 0 : 9;
    mains[m][100000] = { daily: { weathercode: [1, 1, 1] }, hourly: { temperature_2m: series(72, () => 10 + marker) }, elevation: 250 };
    if (!ctx.rawPointStores[m]) ctx.rawPointStores[m] = {};
    ctx.rawPointStores[m][100000] = mains[m][100000];
    return 1;
  }
  const ctx = {
    document: { getElementById: () => ({ innerText: '', options: [] }), querySelector: () => null },
    console: { warn() {}, log() {} },
    regionsData: [{}, {}],
    provinceGeoJsonData: { type: 'FeatureCollection', features: [] },
    provinceSamplePoints: [],
    provinceSamplesReady: false,
    rawPointStores: {},
    modelStores: {},
    weatherStore: {},
    datasetModelByCoord: {}, datasetEcmwfByCoord: {}, datasetBestMatchByCoord: {},
    datasetState: { loaded: false, generatedAt: '', day0: '', pointCount: 0, virtualCount: 0 },
    DENSIFY: { VIRTUAL_INDEX_START: 100000, _status: { enabled: true, virtuals: 1 } },
    DATASET_PRIMARY_MODEL: 'best_match',
    DATASET_DUAL_MODEL: 'dual_best_ecmwf',
    DATASET_COVERED_MODELS: ['best_match', 'ecmwf_ifs', 'dual_best_ecmwf'],
    applyDatasetModelCoverage: () => ['best_match', 'ecmwf_ifs', 'dual_best_ecmwf'],
    modelCompareCoordKey: (lat, lon) => Number(lat).toFixed(4) + ',' + Number(lon).toFixed(4),
    densifyVirtualPoints,
    worstPointForProvince: (rawPts, pr) => {
      for (const k of Object.keys(rawPts)) {
        const rec = rawPts[k];
        if (rec && rec.daily && rec.hourly && Number(k) < 100000) return rec;
      }
      return null;
    },
    attachProvinceTempRef: (b) => b,
    assembleDualModelStores: (a, b) => {
      const merged = Object.assign({}, a, b);
      ctx.weatherStore = merged;
      ctx.modelStores['dual_best_ecmwf'] = merged;
    },
    updateMapColors: () => { calls.updateMapColors++; },
    renderContinuousOverlay: () => { calls.render++; },
    rebuildForecastSlotOptions: () => {},
    window: {},
    MRIStale: undefined,
    resolveEffectiveDay0: (meta) => meta.day0,
    ecmwfHourlyCoverage: () => ({ fields_total: 52, fields_covered: 19, fields_null: 33 }),
    datasetIndexForDayLabel: () => 0,
    buildItaliaSynthesis: () => ({ ok: true }),
    renderItaliaSynthesis: () => {},
    updateUI: () => {},
    updateDayButtonLabels: () => {},
    syncDayButtons: () => {},
    syncChartModelSelect: () => {},
    dateKeyInTimeZone: () => '2026-12-30',
    cellsUpdateCountLine: () => {},
    weatherFetchGeneration: 0,
    selectedWeatherModel: 'dual_best_ecmwf',
  };
  vm.runInNewContext(extractPureFromHtml() + '\nthis.__asd = applyStaticDataset;', ctx);
  return { ctx, calls, mains, meta: { status: 'live', point_count: 2, forecast_days: 3, generated_at: '2026-12-30T00:00:00Z', day0: '2026-12-30' } };
}

// scenario 1: 3 modelli coperti -> densify 2 chiamate (best_match, ecmwf_ifs), dual riusato
{
  const h = makeHarness();
  let err = null;
  try { h.ctx.__asd(h.meta, fixture()); } catch (e) { err = e; }
  ok('B1: applyStaticDataset completa senza errori', err === null, err && err.message);
  ok('B2: densifyVirtualPoints chiamata 2 volte: best_match + ecmwf_ifs, NON dual',
    JSON.stringify(h.calls.densify) === JSON.stringify(['best_match', 'ecmwf_ifs']), h.calls.densify.join(','));
  ok('B3: renderContinuousOverlay NON chiamata nel boot (0 chiamate)', h.calls.render === 0, h.calls.render);
  ok('B4: updateMapColors chiamata (>=1)', h.calls.updateMapColors >= 1, h.calls.updateMapColors);
  const bm = h.ctx.rawPointStores.best_match && h.ctx.rawPointStores.best_match[100000];
  const du = h.ctx.rawPointStores.dual_best_ecmwf && h.ctx.rawPointStores.dual_best_ecmwf[100000];
  ok('B5: il dual ha il virtuale 100000 riusato con gli stessi valori di best_match',
    !!bm && !!du && JSON.stringify(bm) === JSON.stringify(du) && du.hourly.temperature_2m[0] === 10);
  ok('B6: i virtuali del dual non sono stati ricalcolati (nessuna chiamata dual)',
    !h.calls.densify.includes('dual_best_ecmwf'));
}

// scenario 2: il primario fallisce la densificazione -> il dual torna al calcolo normale
{
  const h = makeHarness({ throwModel: 'best_match' });
  let err = null;
  try { h.ctx.__asd(h.meta, fixture()); } catch (e) { err = e; }
  ok('C1: con densify del primario in errore applyStaticDataset non lancia', err === null, err && err.message);
  ok('C2: fallback: il dual viene densificato normalmente (chiamate: best_match, ecmwf_ifs, dual_best_ecmwf)',
    JSON.stringify(h.calls.densify) === JSON.stringify(['best_match', 'ecmwf_ifs', 'dual_best_ecmwf']), h.calls.densify.join(','));
  ok('C3: il dual ha comunque il virtuale 100000', !!(h.ctx.rawPointStores.dual_best_ecmwf && h.ctx.rawPointStores.dual_best_ecmwf[100000]));
  ok('C4: nessuna renderContinuousOverlay', h.calls.render === 0);
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori, ${checks} check)`);
process.exit(failures === 0 ? 0 : 1);
