#!/usr/bin/env node
// TEST 1.3.1.23 (BUILD 261) - FIX PROVINCE: punto peggiore per singolo pericolo.
//   A) allPointAggsForProvince / provinceTempRefFor / attachProvincePointAggs:
//      - TUTTI i punti della provincia (reali + virtuali), anche se un punto manca;
//      - tempRef = quota bassa REALE della provincia (i virtuali non contano, come
//        attachProvinceTempRef); withTempRef ripristina lo store;
//      - _zonePointAggs allegato via attachZonePointAggs (r2Level = max punti);
//      - provincia con 1 punto: nessun _zonePointAggs (fallback invariato);
//      - cache invalidata da giorno/ora/modello/generazione/dataset/punti/raw stores.
//   B) Wiring reale (funzioni estratte ed eseguite in vm):
//      - getAggregateForZone: ramo dual, ramo finale singolo, ramo zonePreview dual;
//      - getDualMergedAggForZone: attach ai due modelli PRIMA del merge + cache;
//      - assembleDualModelStores: attach per provincia sui due modelli + merge;
//      - export su window (il modulo DPCZ e' una IIFE).
//   C) End-to-end per provincia: punto peggiore per singolo pericolo (vento da un
//      punto, pioggia da un altro, neve da un altro, gelo da un altro).
//   D) SnowIceBadge / scorePointForProvince / VERSION / sw.js invariati o coerenti.
'use strict';

import fs from 'node:fs';
import vm from 'node:vm';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion } from './_app_path.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, '..', '..');
const src = fs.readFileSync(appPath(), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' :: ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function extractFunc(name, s = src) {
  const start = s.indexOf('function ' + name + '(');
  failFast('funzione ' + name + ' non trovata', start >= 0);
  let i = s.indexOf('{', start);
  let depth = 0;
  for (let k = i; k < s.length; k++) {
    const ch = s[k];
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return s.slice(start, k + 1);
    }
  }
  failFast('funzione ' + name + ' non chiusa', false);
}
function newCtx(extras = {}) {
  const sb = Object.assign({ console: { log() {}, warn() {}, info() {}, error() {} } }, extras);
  vm.createContext(sb);
  vm.runInContext('var W = globalThis; var window = globalThis;', sb);
  return sb;
}
const PROV_FUNCS = ['var _provPointAggCache = { key: "", map: {} };'].concat([
  'withTempRef', 'slotStore', 'stampData', 'attachZonePointAggs',
  'provinceTempRefFor', 'provincePointAggKey', 'allPointAggsForProvince',
  'attachProvincePointAggs'
].map((n) => extractFunc(n))).join('\n');

// ===========================================================================
// A. allPointAggsForProvince / attachProvincePointAggs / cache
// ===========================================================================
function makeProvinceFixture() {
  const rec = (tag, elev, daily, hourly, extra) => Object.assign({
    __tag: tag, elevation: elev, daily: daily || { temperature_2m_min: [-2, -1, 0], temperature_2m_max: [5, 6, 7] },
    hourly: hourly || { temperature_2m: [1, 2, 3] }
  }, extra || {});
  const slots = [
    { index: 0, provinceIdx: 0, is_virtual: false, lat: 46.0, lon: 12.0 },
    { index: 1, provinceIdx: 0, is_virtual: false, lat: 46.2, lon: 12.2 },
    { index: 2, provinceIdx: 0, is_virtual: true, lat: 46.1, lon: 12.1 },
    { index: 3, provinceIdx: 1, is_virtual: false, lat: 45.0, lon: 9.0 },
    { index: 4, provinceIdx: 0, is_virtual: false, lat: 46.3, lon: 12.3 } // store assente
  ];
  const bm = {
    0: rec('b0', 1500, null, null, { __rain: 51, __gusts: 66, __r2: 1, __snowIce: [{ id: 'snow', level: 2, value: 4 }] }),
    1: rec('b1', 450, null, null, { __rain: 2, __gusts: 0, __code: 95, __r2: 3, __snowIce: [{ id: 'snow', level: 3, value: 6 }] }),
    2: rec('b2', 120, null, null, { __rain: 0, __gusts: 0, __r2: 2, __snowIce: [{ id: 'cold', level: 4, temp: -15 }, { id: 'snow', level: 1, value: 1 }] }),
    3: rec('b3', 2000, null, null, { __r2: 0 })
  };
  const ec = {
    0: rec('e0', 1500, null, null, { __r2: 2 }),
    1: rec('e1', 450, null, null, { __r2: 1 }),
    2: rec('e2', 120, null, null, { __r2: 4 }),
    3: rec('e3', 2000, null, null, { __r2: 0 })
  };
  const dual = { 0: bm[0], 1: bm[1], 3: bm[3] }; // come applyStaticDataset: copia pre-virtuali
  return { slots, rawPointStores: { best_match: bm, ecmwf_ifs: ec, dual_best_ecmwf: dual } };
}
function makeProvinceCtx(fixture) {
  const calls = [];
  const sb = newCtx({
    weatherFetchGeneration: 1,
    selectedWeatherModel: 'dual_best_ecmwf',
    currentDay: 0, currentHour: 'all', isSviluppoActive: false,
    datasetState: { generatedAt: '2026-12-18T10:45:48Z' },
    provinceSamplePoints: fixture.slots,
    rawPointStores: fixture.rawPointStores,
    modelStores: { best_match: {}, ecmwf_ifs: {} },
    italiaElevBand: (e) => (e < 300 ? 'pianura' : (e <= 800 ? 'collina' : 'montagna')),
    __calls: calls,
    W: null
  });
  sb.rawPointStores = fixture.rawPointStores;
  sb.W = sb;
  sb.computeAggregateForStore = function (store) {
    calls.push({ tag: store.__tag, tref: store._tempRef ? store._tempRef.elev : null });
    return {
      __tag: store.__tag, rain: store.__rain || 0, showers: 0, prob: 0,
      wind: 0, gusts: store.__gusts || 0, code: store.__code || 3, cape: 0,
      severeIndices: {}, hailMetrics: {}, hailSizeMetrics: null,
      tempMaxRef: null, tempMax: null, tempRefBand: null, fog: null, scLevel: 0, rh850: null, rh700: null,
      __snowIce: store.__snowIce || [],
      r2Level: store.__r2 || 0, r2Reason: 'r2-' + store.__tag, r2Hour: 0,
      _seenTempRef: store._tempRef ? store._tempRef.elev : null
    };
  };
  vm.runInContext(PROV_FUNCS, sb);
  return sb;
}

{
  const fx = makeProvinceFixture();
  const sb = makeProvinceCtx(fx);
  // slotStore dallo store globale
  sb.rawPointStores = fx.rawPointStores;
  sb.modelStores = { best_match: {}, ecmwf_ifs: {} };
  const slotStore = sb.slotStore;
  ok('A0: slotStore risolve reale via dual_best_ecmwf e virtuale via raw best_match',
    slotStore(fx.slots[0], 'best_match').__tag === 'b0' && slotStore(fx.slots[2], 'best_match').__tag === 'b2' &&
    slotStore(fx.slots[0], 'ecmwf_ifs').__tag === 'e0');

  // provinceTempRefFor: quota REALE piu' bassa (450), non il virtuale a 120
  const tref0 = sb.provinceTempRefFor(0, 'best_match');
  ok('A1: provinceTempRefFor = quota minima REALE della provincia (450 m, non il virtuale 120 m)',
    !!tref0 && tref0.elev === 450 && tref0.band === 'collina' &&
    tref0.tmin[0] === -2 && tref0.tmax[0] === 5 && tref0.temp[0] === 1, JSON.stringify(tref0));
  const trefE = sb.provinceTempRefFor(0, 'ecmwf_ifs');
  ok('A1b: provinceTempRefFor ecmwf_ifs usa i record del modello (450 m)', trefE && trefE.elev === 450);
  const tref1 = sb.provinceTempRefFor(1, 'best_match');
  ok('A1c: provinceTempRefFor provincia con 1 punto reale = 2000 m (montagna)',
    tref1 && tref1.elev === 2000 && tref1.band === 'montagna');
  const trefMissing = sb.provinceTempRefFor(2, 'best_match');
  ok('A1d: provincia senza punti -> tempRef null', trefMissing === null);

  // allPointAggsForProvince: tutti i punti (reali + virtuali), salta store assente
  sb.__calls.length = 0;
  const list0 = sb.allPointAggsForProvince(0, 'best_match');
  ok('A2: allPointAggsForProvince(0, best_match) = 3 punti (b0,b1,b2 virtuale; salta lo slot senza store)',
    list0.length === 3 && list0.map((x) => x.__tag).join(',') === 'b0,b1,b2',
    list0.map((x) => x.__tag).join(','));
  ok('A2b: ogni punto aggregato con lo STESSO tempRef della provincia (450 m)',
    list0.every((x) => x._seenTempRef === 450), JSON.stringify(list0.map((x) => x._seenTempRef)));
  ok('A2c: withTempRef ripristina gli store (nessun _tempRef residuo sui raw)',
    Object.keys(fx.rawPointStores.best_match).every((k) => !Object.prototype.hasOwnProperty.call(fx.rawPointStores.best_match[k], '_tempRef')) &&
    Object.keys(fx.rawPointStores.ecmwf_ifs).every((k) => !Object.prototype.hasOwnProperty.call(fx.rawPointStores.ecmwf_ifs[k], '_tempRef')));
  const callsAfter = sb.__calls.length;
  const list0b = sb.allPointAggsForProvince(0, 'best_match');
  ok('A3: cache: seconda chiamata stesso array, nessun ricalcolo',
    list0b === list0 && sb.__calls.length === callsAfter);

  // model separation
  const listE = sb.allPointAggsForProvince(0, 'ecmwf_ifs');
  ok('A4: allPointAggsForProvince(0, ecmwf_ifs) usa i record ECMWF (e0,e1,e2)',
    listE.length === 3 && listE.map((x) => x.__tag).join(',') === 'e0,e1,e2');

  // attachProvincePointAggs
  const agg0 = { id: 'prov0' };
  const out0 = sb.attachProvincePointAggs(agg0, 0, 'best_match');
  ok('A5: attachProvincePointAggs allega _zonePointAggs (3 punti) e r2Level massimo (3 da b1) + count',
    out0 === agg0 && Array.isArray(agg0._zonePointAggs) && agg0._zonePointAggs.length === 3 &&
    agg0._zonePointCount === 3 && agg0.r2Level === 3 && agg0.r2Reason === 'r2-b1',
    JSON.stringify({ n: agg0._zonePointAggs && agg0._zonePointAggs.length, r2: agg0.r2Level, why: agg0.r2Reason }));
  const agg1 = { id: 'prov1' };
  const out1 = sb.attachProvincePointAggs(agg1, 1, 'best_match');
  ok('A6: provincia con 1 punto: nessun _zonePointAggs (comportamento invariato)',
    out1 === agg1 && !agg1._zonePointAggs && agg1._zonePointAggs === undefined);

  // invalidazione cache: giorno, ora, modello, generazione, dataset, punti, raw stores
  function invalidatedBy(mutate, label) {
    const before = sb.allPointAggsForProvince(0, 'best_match');
    const n0 = sb.__calls.length;
    mutate();
    const after = sb.allPointAggsForProvince(0, 'best_match');
    const changed = after !== before && sb.__calls.length > n0 && after.length === 3;
    ok('A7: cache invalidata da ' + label, changed);
  }
  invalidatedBy(() => { sb.currentDay = 1; }, 'currentDay');
  invalidatedBy(() => { sb.currentHour = '12'; }, 'currentHour');
  invalidatedBy(() => { sb.selectedWeatherModel = 'best_match'; }, 'selectedWeatherModel');
  invalidatedBy(() => { sb.weatherFetchGeneration = 2; }, 'weatherFetchGeneration');
  invalidatedBy(() => { sb.datasetState = { generatedAt: '2026-12-18T11:00:00Z' }; }, 'datasetState.generatedAt');
  invalidatedBy(() => { sb.provinceSamplePoints = fx.slots.slice(); }, 'provinceSamplePoints (nuovo array)');
  invalidatedBy(() => { sb.rawPointStores = { best_match: Object.assign({}, fx.rawPointStores.best_match), ecmwf_ifs: fx.rawPointStores.ecmwf_ifs, dual_best_ecmwf: fx.rawPointStores.dual_best_ecmwf }; }, 'rawPointStores (swap)');

  // store con _tempRef preesistente: withTempRef lo ripristina
  fx.rawPointStores.best_match[0]._tempRef = { elev: 9999 };
  sb.weatherFetchGeneration = 3;
  const l3 = sb.allPointAggsForProvince(0, 'best_match');
  ok('A8: withTempRef ripristina il _tempRef preesistente dello store (9999) e usa 450 nel calcolo',
    l3[0]._seenTempRef === 450 && fx.rawPointStores.best_match[0]._tempRef && fx.rawPointStores.best_match[0]._tempRef.elev === 9999);
  delete fx.rawPointStores.best_match[0]._tempRef;
}

// ===========================================================================
// B. Wiring dinamico (funzioni reali estratte in vm)
// ===========================================================================
{
  const getAggSrc = extractFunc('getAggregateForZone');
  const dualSrc = extractFunc('getDualMergedAggForZone');
  const asmSrc = extractFunc('assembleDualModelStores');

  // B1 getAggregateForZone - ramo finale singolo modello
  {
    const calls = [];
    const sb = newCtx({
      zonePreview: null, weatherStore: { 0: { marker: 'store0' } },
      selectedWeatherModel: 'ecmwf_ifs',
      isDualModelMode: () => false,
      rawPointStores: { best_match: {} },
      computeAggregateForStore: (s) => ({ from: s.marker }),
      attachProvincePointAggs: (agg, pidx, model) => { calls.push([agg.from, pidx, model]); return agg; }
    });
    vm.runInContext(getAggSrc, sb);
    const agg = sb.getAggregateForZone(0);
    ok('B1: getAggregateForZone (singolo): computeAggregateForStore(weatherStore[i]) + attach del modello',
      agg && agg.from === 'store0' && calls.length === 1 && calls[0].join('|') === 'store0|0|ecmwf_ifs',
      JSON.stringify(calls));
  }
  // B1b getAggregateForZone - ramo dual con cache (getDualMergedAggForZone)
  {
    const calls = [];
    const sb = newCtx({
      zonePreview: null, weatherStore: {},
      isDualModelMode: () => true,
      getDualMergedAggForZone: (i) => ({ dual: i }),
      attachProvincePointAggs: (agg, pidx, model) => { calls.push([pidx, model]); return agg; }
    });
    vm.runInContext(getAggSrc, sb);
    const agg = sb.getAggregateForZone(0);
    ok('B1b: getAggregateForZone (dual): usa getDualMergedAggForZone senza riattaccare (gia\' fatto nel dual)',
      agg && agg.dual === 0 && calls.length === 0);
  }
  // B1c getAggregateForZone - ramo zonePreview (fetch incrementale) dual
  {
    const calls = [];
    const order = [];
    const sb = newCtx({
      zonePreview: { 0: { marker: 'pv' } },
      isDualModelMode: () => true,
      selectedWeatherModel: 'dual_best_ecmwf',
      rawPointStores: { best_match: {}, dual_best_ecmwf: {} },
      modelStores: { ecmwf_ifs: { 0: { marker: 'b' } } },
      computeAggregateForStore: (s) => ({ from: s.marker }),
      worstPointForProvince: (raw, i) => ({ marker: 'worstB' }),
      attachProvincePointAggs: (agg, pidx, model) => { calls.push([agg.from, pidx, model]); order.push('attach-' + model); return agg; },
      mergeModelAnalyses: (a, b) => { order.push('merge'); return { merged: true, a: a.from, b: b.from }; }
    });
    vm.runInContext(getAggSrc, sb);
    const agg = sb.getAggregateForZone(0);
    ok('B1c: getAggregateForZone (zonePreview dual): attach best_match + ecmwf_ifs PRIMA del merge',
      agg && agg.merged && agg.a === 'pv' && agg.b === 'worstB' &&
      calls.length === 2 && calls[0].join('|') === 'pv|0|best_match' && calls[1].join('|') === 'worstB|0|ecmwf_ifs' &&
      order.join(',') === 'attach-best_match,attach-ecmwf_ifs,merge', JSON.stringify({ calls, order }));
  }
  // B1d getAggregateForZone - ramo zonePreview non dual
  {
    const calls = [];
    const sb = newCtx({
      zonePreview: { 0: { marker: 'pv2' } },
      isDualModelMode: () => false,
      selectedWeatherModel: 'best_match',
      computeAggregateForStore: (s) => ({ from: s.marker }),
      attachProvincePointAggs: (agg, pidx, model) => { calls.push([agg.from, pidx, model]); return agg; }
    });
    vm.runInContext(getAggSrc, sb);
    const agg = sb.getAggregateForZone(0);
    ok('B1d: getAggregateForZone (zonePreview singolo): attach col modello selezionato',
      agg && agg.from === 'pv2' && calls.length === 1 && calls[0].join('|') === 'pv2|0|best_match');
  }

  // B2 getDualMergedAggForZone: attach ai due modelli prima del merge, cache day/hour
  {
    const calls = [];
    const order = [];
    const sb = newCtx({
      dualAggCache: {}, currentDay: 0, currentHour: 'all',
      dualHourKey: () => 'all',
      dualStoresA: { 0: { marker: 'A' } }, dualStoresB: { 0: { marker: 'B' } },
      computeAggregateForStore: (s) => ({ from: s.marker }),
      attachProvincePointAggs: (agg, pidx, model) => { calls.push([agg.from, pidx, model]); order.push('attach-' + model); return agg; },
      mergeModelAnalyses: (a, b) => { order.push('merge'); return { _modelAggA: a, _modelAggB: b }; }
    });
    vm.runInContext(dualSrc, sb);
    const m1 = sb.getDualMergedAggForZone(0);
    ok('B2: getDualMergedAggForZone: attach A(best_match) + B(ecmwf_ifs) PRIMA del merge',
      m1 && m1._modelAggA.from === 'A' && m1._modelAggB.from === 'B' &&
      calls.length === 2 && calls[0].join('|') === 'A|0|best_match' && calls[1].join('|') === 'B|0|ecmwf_ifs' &&
      order.join(',') === 'attach-best_match,attach-ecmwf_ifs,merge', JSON.stringify({ calls, order }));
    const n = calls.length;
    const m2 = sb.getDualMergedAggForZone(0);
    ok('B2b: cache dualAggCache (stesso day/hour) restituisce lo stesso aggregato senza ricalcolo',
      m2 === m1 && calls.length === n && sb.dualAggCache[0].day === 0 && sb.dualAggCache[0].hour === 'all');
    sb.currentDay = 1;
    const m3 = sb.getDualMergedAggForZone(0);
    ok('B2c: cambio giorno -> ricalcolo con nuovo attach ai punti',
      m3 !== m1 && calls.length === n + 2 && sb.dualAggCache[0].day === 1);
  }

  // B3 assembleDualModelStores: attach per provincia sui due modelli prima del merge
  {
    const calls = [];
    const merges = [];
    const sb = newCtx({
      regionsData: [{}, {}],
      currentDay: 0, dualHourKey: () => 'all',
      dualStoresA: null, dualStoresB: null, dualAggCache: {}, dualMergedAgg: {},
      weatherStore: {}, modelStores: {},
      storeA: { 0: { marker: 'a0' }, 1: { marker: 'a1' } },
      storeB: { 0: { marker: 'b0' }, 1: { marker: 'b1' } },
      computeAggregateForStore: (s) => ({ from: s.marker }),
      attachProvincePointAggs: (agg, pidx, model) => { calls.push([agg.from, pidx, model]); return agg; },
      mergeModelAnalyses: (a, b, sa, sbm) => { merges.push([a.from, b.from, sa, sbm]); return { _modelAggA: a, _modelAggB: b, _dualDominant: {}, _dualDisagreement: {} }; }
    });
    vm.runInContext(asmSrc, sb);
    sb.assembleDualModelStores(sb.storeA, sb.storeB, 'best_match', 'ecmwf_ifs', 1);
    ok('B3: assembleDualModelStores: attach aggA+aggB per OGNI provincia prima del merge',
      calls.length === 4 &&
      calls.map((x) => x.join('|')).join(' ; ') === 'a0|0|best_match ; b0|0|ecmwf_ifs ; a1|1|best_match ; b1|1|ecmwf_ifs' &&
      merges.length === 2 && merges[0][0] === 'a0' && merges[0][1] === 'b0' && merges[1][0] === 'a1' && merges[1][1] === 'b1' &&
      sb.weatherStore[0] === sb.storeA[0] && sb.modelStores.__dualAggCache[0].day === 0,
      JSON.stringify({ calls, merges }));
  }

  // B4 wiring/testuali nel sorgente
  const asmF = extractFunc('assembleDualModelStores');
  ok('B4: wiring assembleDualModelStores usa window.attachProvincePointAggs(aggA,p,sourceA)/(aggB,p,sourceB) prima del merge',
    asmF.indexOf('window.attachProvincePointAggs(aggA, p, sourceA)') >= 0 &&
    asmF.indexOf('window.attachProvincePointAggs(aggB, p, sourceB)') > asmF.indexOf('window.attachProvincePointAggs(aggA, p, sourceA)') &&
    asmF.indexOf('mergeModelAnalyses(aggA, aggB, sourceA, sourceB)') > asmF.indexOf('window.attachProvincePointAggs(aggB, p, sourceB)'));
  const dualF = extractFunc('getDualMergedAggForZone');
  ok('B4b: wiring getDualMergedAggForZone usa attach best_match/ecmwf_ifs prima del merge',
    dualF.indexOf("window.attachProvincePointAggs(aggA, i, 'best_match')") >= 0 &&
    dualF.indexOf("window.attachProvincePointAggs(aggB, i, 'ecmwf_ifs')") > dualF.indexOf("window.attachProvincePointAggs(aggA, i, 'best_match')") &&
    dualF.indexOf("mergeModelAnalyses(aggA, aggB, 'best_match', 'ecmwf_ifs')") > dualF.indexOf("window.attachProvincePointAggs(aggB, i, 'ecmwf_ifs')"));
  ok('B4c: wiring getAggregateForZone (zonePreview) usa attach per best_match e per aggB ecmwf_ifs',
    getAggSrc.indexOf("window.attachProvincePointAggs(agg, i, isDualModelMode() ? 'best_match' : selectedWeatherModel)") >= 0 &&
    getAggSrc.indexOf("window.attachProvincePointAggs(aggB, i, 'ecmwf_ifs')") >= 0 &&
    getAggSrc.indexOf('window.attachProvincePointAggs(agg, i, pmodel)') >= 0);
  ok('B4d: modulo DPCZ (IIFE) esporta su window attachProvincePointAggs e allPointAggsForProvince',
    /W\.attachProvincePointAggs = attachProvincePointAggs;/.test(src) &&
    /W\.allPointAggsForProvince = allPointAggsForProvince;/.test(src));
  const att = extractFunc('attachProvincePointAggs');
  ok('B4e: attachProvincePointAggs riusa attachZonePointAggs + allPointAggsForProvince (nessuna nuova soglia/merge)',
    /return attachZonePointAggs\(agg, allPointAggsForProvince\(pidx, model\)\);/.test(att));
  ok('B4f: allPointAggsForProvince itera TUTTI i provinceSamplePoints della provincia (reali + virtuali) con slotStore + withTempRef + W.computeAggregateForStore',
    /slot\.provinceIdx !== pidx\) continue;/.test(src) && /var pstore = slotStore\(slot, model\);/.test(src) &&
    /withTempRef\(store, tref, function \(\) \{\s*return W\.computeAggregateForStore\(store\);/.test(PROV_FUNCS));
  ok('B4g: nessuna modifica a scorePointForProvince (punto convettivo resta per display)',
    /function scorePointForProvince\(/.test(src) &&
    !/scorePointForProvince\s*\(/.test(PROV_FUNCS) && !/scorePointForProvince\s*\(/.test(asmF) && !/scorePointForProvince\s*\(/.test(dualF) &&
    !/_zonePointAggs/.test(extractFunc('scorePointForProvince')));
}

// ===========================================================================
// C. End-to-end provincia: punto peggiore per singolo pericolo
// ===========================================================================
{
  const fx = makeProvinceFixture();
  const sb = makeProvinceCtx(fx);
  const list0 = sb.allPointAggsForProvince(0, 'best_match');
  const provAgg = { _zonePointAggs: list0 };
  // merge reale dei rischi (come computeRisksForAgg sul ramo _zonePointAggs)
  const mergeCtx = newCtx({
    currentHour: 'all', currentDay: 0,
    isSviluppoActive: false, isNewIndicesActive: false,
    RISK_LEVEL_THRESHOLDS: { rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
      windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] },
      fogVisM: [1000, 200, 50, 20], fillMinLevel: 2,
      thunderstorm: { organizedWms: 800, organizedSrh: 80, organizedCape: 150, organizedScp: 1, publicCap: 3 } },
    isThunderstormCode: (c) => c >= 95 && c <= 99,
    getRiskProfile: () => 1, getRiskProfileNew: () => 1,
    detectMesocyclone: () => false, mesocycloneEnvironment: () => false,
    orgFromAgg: () => ({ orgClass: 'none', orgMeso: false, orgWms: null, orgShear: null, orgSrh: null }),
    assessConvOrg: () => ({ kind: 'none', level: 0, trigger: false, env: false, reasons: [] }),
    snowIceRisksForAgg: (agg) => agg.__snowIce || [],
    riskComponentLabel: (r) => r.id, orgClassOf: () => null
  });
  const block = [
    extractFunc('riskThresholds'), extractFunc('riskElevBandName'), extractFunc('riskWindBandOf'),
    extractFunc('riskWindThresholdsFor'), extractFunc('riskAggElevation'),
    extractFunc('riskLevelRainValue'), extractFunc('riskLevelRain12hValue'), extractFunc('riskLevelRainForAgg'), extractFunc('riskRainReasonForAgg'), extractFunc('riskLevelWindValue'),
    extractFunc('riskLevelRainBadge'), extractFunc('riskLevelWindBadge'), extractFunc('riskLevelR2'),
    extractFunc('mergeZoneRiskLists'), extractFunc('computeRisksForAgg')
  ].join('\n');
  vm.runInContext(block, mergeCtx);
  const lvl = (list, id) => { const r = list.find((x) => x.id === id); return r ? (r.level || 0) : 0; };
  // b0: rain 51 (L2), gusts 66 (L2), snow L2 v4
  // b1: rain 2 (sotto soglia), code 95 (temporale L2), snow L3 v6
  // b2: cold L4 (-15), snow L1 v1
  const risks = mergeCtx.computeRisksForAgg({ _zonePointAggs: list0 });
  ok('C1: computeRisksForAgg(_zonePointAggs provincia): pioggia L2 (b0), vento L2 (b0), temporale L2 (b1), gelo L4 (b2), neve L3 value 6 (b1)',
    lvl(risks, 'rain') === 2 && lvl(risks, 'wind') === 2 && lvl(risks, 'thunderstorm') === 2 &&
    lvl(risks, 'cold') === 4 && lvl(risks, 'snow') === 3 &&
    risks.find((r) => r.id === 'snow').value === 6 &&
    risks.find((r) => r.id === 'cold').temp === -15,
    JSON.stringify(risks.map((r) => [r.id, r.level, r.value, r.temp])));
  const pR = list0.map((x) => {
    const m = {};
    mergeCtx.computeRisksForAgg(x).forEach((r) => { if (r && r.level) m[r.id] = r.level; });
    return m;
  });
  ok('C2: i pericoli vengono da punti DIVERSI (per-pericolo, non da un solo punto): b0 pioggia/vento, b1 temporale/neve, b2 gelo',
    pR[0].wind === 2 && pR[0].rain === 2 && pR[0].snow === 2 && !pR[0].cold &&
    pR[1].thunderstorm === 2 && pR[1].snow === 3 && !pR[1].wind &&
    pR[2].cold === 4 && pR[2].snow === 1 && !pR[2].wind,
    JSON.stringify(pR));
  // snowIceBadgeResultForAgg con _zonePointAggs: merge badge per id livello massimo
  const sibCtx = newCtx({});
  vm.runInContext(extractFunc('mergeSnowIceBadgeResults'), sibCtx);
  vm.runInContext('function snowIceBadgeResultForAgg(agg){ if (!agg || !agg._zonePointAggs) return { badges: agg && agg.__badges ? agg.__badges : [], null_reasons: {}, skipped: {} }; var res=null; for (var i=0;i<agg._zonePointAggs.length;i++) res = mergeSnowIceBadgeResults(res, snowIceBadgeResultForAgg(agg._zonePointAggs[i])); return res; }', sibCtx);
  const ptsBadges = [
    { __badges: [{ id: 'snow', level: 2, value: 4 }, { id: 'freezing_rain', level: 1, value: 0.5 }] },
    { __badges: [{ id: 'snow', level: 3, value: 6 }, { id: 'ice', level: 1, value: 0.2 }] },
    { __badges: [{ id: 'cold', level: 4, value: -15 }, { id: 'snow', level: 1, value: 1 }] }
  ];
  const zres = sibCtx.snowIceBadgeResultForAgg({ _zonePointAggs: ptsBadges });
  const bb = Object.fromEntries((zres.badges || []).map((b) => [b.id, b]));
  ok('C3: snowIceBadgeResultForAgg(_zonePointAggs provincia): neve L3 (valore 6, non L1/L2), gelo L4, gelicidio L1, ghiaccio L1',
    bb.snow && bb.snow.level === 3 && bb.snow.value === 6 && bb.cold && bb.cold.level === 4 &&
    bb.freezing_rain && bb.freezing_rain.level === 1 && bb.ice && bb.ice.level === 1,
    JSON.stringify(zres.badges));
}

// ===========================================================================
// D. Invarianza soglie / versione / sw.js
// ===========================================================================
{
  ok('D1: APP_VERSION = ' + appVersion(),
    new RegExp("const APP_VERSION = '" + appVersion().replace(/\./g, '\\.') + "';").test(src));
  ok('D2: VERSION head coerente con APP_FILE/appVersion (version-agnostico)',
    versionSrc.split(/\r?\n/).slice(0, 1)[0] === 'VERSION=' + appVersion() &&
    /^BUILD=\d+$/.test(versionSrc.split(/\r?\n/)[1]) &&
    versionSrc.split(/\r?\n/)[3] === 'APP_FILE=mri-light-' + appVersion() + '.html');
  ok('D3: sw.js CACHE_NAME coerente con APP_FILE (mri-' + appVersion() + ')',
    swSrc.indexOf("var CACHE_NAME = 'mri-" + appVersion() + "';") >= 0);
  ok('D4: SnowIceBadge 3.2.0 con tabella unica (neve 24h per fascia 2/5/15/30 e 5/15/30/50, snowFractionMin 0.5)',
    /levelsCm24hLow: RISK_THRESHOLDS\.snowByBand\.low/.test(src) && /levelsCm24hHigh: RISK_THRESHOLDS\.snowByBand\.high/.test(src) &&
    /snowByBand: \{\s*low: \[2, 5, 15, 30\],\s*high: \[5, 15, 30, 50\],\s*veryhigh: \[10, 30, 50, 70\]\s*\}/.test(src) && /snowFractionMin:\s*0\.5/.test(src));
  ok('D5: changelog 1.3.1.23 presente con la misura 13/13 e BL/PN/UD/VB/VI',
    /\{ version: '1\.3\.1\.23', date: '2026-12-18', changes: \[/.test(src) &&
    /13\/13 visibili/.test(src) && /BL, PN, UD, VB, VI/.test(src));
  ok('D6: composito ECMWF non toccato (nessun riferimento a __precip_snowlevel/snow_fraction nelle funzioni nuove)',
    !/precip_snowlevel|snow_fraction/.test(PROV_FUNCS));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
