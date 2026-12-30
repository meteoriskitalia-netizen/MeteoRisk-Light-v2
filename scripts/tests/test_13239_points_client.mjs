#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - P2 FASE 1 CLIENT: asset colonnare
// data/latest/meteorisk-points-client.json (schema mri-points-client/1).
//
// COSA COPRE:
//   A) wiring statico: client provato per primo, fallback dichiarato al
//      canonico, normalizzazione senza materializzare [null x 72], coverage
//      usata da ecmwfHourlyCoverage;
//   B) normalizzazione vs canonico reale (data/latest): punti, summary, array
//      colonna riusati per identita' (nessuna copia), campi omessi assenti e
//      tutti-null nel canonico, valori identici per ogni campo presente;
//   C) coverage: conteggi indipendenti sul canonico == coverage.*; fast-path
//      ecmwfHourlyCoverage(points, coverage.ecmwf_ifs) == scan legacy (52/19/33,
//      celle nulle e 63,7% identici);
//   D) fallback loadStaticDataset in VM: 200 valido -> client; 404 / schema
//      errato / normalizzazione fallita / errore / canonico 404 -> canonico o
//      compatto, sempre con motivo dichiarato e datasetState.clientAsset;
//   E) parita' applyStaticDataset: canonico vs payload client normalizzato ->
//      stessi rawPointStores/modelStores/coverage (fixture sintetica 2 punti).
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const DATA = path.join(ROOT, 'data', 'latest');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 400) : ''}`);
  if (!cond) failures++;
}

function grabFunction(name, kind = 'function') {
  const start = src.indexOf(kind + ' ' + name + '(');
  if (start < 0) return '';
  let i = src.indexOf('{', start), depth = 0, j = i, inS = null, esc = false;
  for (; j < src.length; j++) {
    const c = src[j];
    if (inS) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === inS) inS = null; }
    else if (c === '"' || c === "'" || c === '`') inS = c;
    else if (c === '/' && src[j + 1] === '/') { const nl = src.indexOf('\n', j); j = nl < 0 ? src.length : nl - 1; }
    else if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { j++; break; } }
  }
  return src.slice(start, j);
}

// ---------- A. WIRING STATICO ----------
{
  const iClient = src.indexOf("DATASET_PREFIX + 'meteorisk-points-client.json?v='");
  const iCanon = src.indexOf("var payloadUrl = DATASET_PREFIX + 'meteorisk-points.json?v='");
  ok('A1: loadStaticDataset prova PRIMA meteorisk-points-client.json, poi il canonico',
    iClient > 0 && iCanon > iClient && src.indexOf('meteorisk-points-client.json?v=') > 0);
  ok('A2: fallback dichiarato (console.warn + datasetState.clientAsset/clientFallbackReason/clientStats)',
    src.includes('meteorisk-points-client.json non usabile') &&
    src.includes('fallback a meteorisk-points.json') &&
    src.includes('clientAsset') && src.includes('clientFallbackReason') && src.includes('clientStats'));
  const normSrc = grabFunction('normalizeClientPayload');
  ok('A3: normalizeClientPayload presente, valida mri-points-client/1, non materializza [null x 72]',
    normSrc.length > 500 &&
    normSrc.includes("payload.client_format !== 'mri-points-client/1'") &&
    !/new Array\(\s*72\s*\)/.test(normSrc) && !/\.fill\(\s*null\s*\)/.test(normSrc) &&
    !/Array\([^)]*\)\.map\([^)]*=>\s*null\)/.test(normSrc));
  ok('A4: ecmwfHourlyCoverage accetta coverageHint (arguments[1], firma points compatibile) e applyStaticDataset passa payload.coverage.ecmwf_ifs',
    /function ecmwfHourlyCoverage\(points\) \{/.test(src) &&
    /var coverageHint = \(arguments\.length > 1\) \? arguments\[1\] : null;/.test(src) &&
    /ecmwfHourlyCoverage\(points, _ecCovHint\)/.test(src) &&
    /payload\.coverage\.ecmwf_ifs/.test(src) &&
    /datasetState\.coverage =/.test(src));
  ok('A5: status line dichiara l\'asset (client colonnare / canonico fallback / compatto)',
    src.includes('asset client colonnare (mri-points-client/1)') &&
    src.includes('asset canonico (fallback client: ') &&
    src.includes('asset compatto (fallback)'));
}

// ---------- B. NORMALIZZAZIONE VS CANONICO REALE ----------
const canonPath = path.join(DATA, 'meteorisk-points.json');
const clientPath = path.join(DATA, 'meteorisk-points-client.json');
ok('B0: fixture reali presenti in data/latest (canonico + client), app ' + appHtmlName(),
  fs.existsSync(canonPath) && fs.existsSync(clientPath));
const canon = JSON.parse(fs.readFileSync(canonPath, 'utf8'));
const client = JSON.parse(fs.readFileSync(clientPath, 'utf8'));

const normSrc = grabFunction('normalizeClientPayload');
const covSrc = grabFunction('ecmwfHourlyCoverage');
const normCtx = { console };
vm.createContext(normCtx);
vm.runInContext(normSrc + '\nthis.normalizeClientPayload = normalizeClientPayload;', normCtx);
vm.runInContext(covSrc + '\nthis.ecmwfHourlyCoverage = ecmwfHourlyCoverage;', normCtx);

{
  ok('B1: schema client mri-points-client/1, hours=72, days=3, source_generated_at=generated_at',
    client.client_format === 'mri-points-client/1' && client.hours === 72 && client.days === 3 &&
    client.source_generated_at === client.generated_at &&
    client.generated_at === canon.generated_at &&
    client.timezone === canon.timezone && client.day0 === canon.day0);
  ok('B2: coverage per modello presente (best_match, ecmwf_ifs) con campi contrattuali',
    client.coverage && client.coverage.best_match && client.coverage.ecmwf_ifs &&
    ['fields_total', 'fields_full', 'fields_partial', 'fields_null', 'fields_covered', 'cells_total', 'cells_null', 'null_pct', 'missing_fields']
      .every((k) => client.coverage.ecmwf_ifs[k] !== undefined) &&
    Array.isArray(client.coverage.ecmwf_ifs.missing_fields));
  ok('B3: coverage.ecmwf_ifs = 19/52 campi coperti, 33 vuoti, 63,7% celle nulle (numeri attesi)',
    client.coverage.ecmwf_ifs.fields_total === 52 &&
    client.coverage.ecmwf_ifs.fields_covered === 19 &&
    client.coverage.ecmwf_ifs.fields_null === 33 &&
    client.coverage.ecmwf_ifs.fields_partial === 1 &&
    client.coverage.ecmwf_ifs.null_pct === 63.7,
    JSON.stringify({ t: client.coverage.ecmwf_ifs.fields_total, c: client.coverage.ecmwf_ifs.fields_covered, n: client.coverage.ecmwf_ifs.fields_null, p: client.coverage.ecmwf_ifs.null_pct }));

  const norm = normCtx.normalizeClientPayload(client);
  ok('B4: normalizeClientPayload(payload reale) ricostruisce 306 punti e i modelli',
    !!norm && norm.points.length === canon.points.length && norm.points.length === 306 &&
    norm.points.every((p) => p.models && p.models.best_match && p.models.ecmwf_ifs && p.models.best_match.hourly && p.models.ecmwf_ifs.hourly) &&
    norm.hours === 72 && norm.days === 3 && norm.generated_at === canon.generated_at &&
    norm.coverage === client.coverage);

  let metaOk = true, summaryOk = true;
  for (let i = 0; i < canon.points.length; i++) {
    const a = canon.points[i], b = norm.points[i];
    for (const k of ['id', 'provinceIdx', 'sigla', 'coordIdx', 'lat', 'lon', 'elevation']) {
      if (a[k] !== b[k]) { metaOk = false; break; }
    }
    if (JSON.stringify(a.summary) !== JSON.stringify(b.summary)) summaryOk = false;
  }
  ok('B5: metadati punto + summary identici al canonico per tutti i 306 punti', metaOk && summaryOk);

  // Riuso per identita' degli array colonna (nessuna copia dei valori).
  let reused = 0, copyViolations = 0, fieldChecks = 0;
  for (const m of ['best_match', 'ecmwf_ifs']) {
    const cols = client.models_columnar[m];
    for (const grp of ['daily', 'hourly']) {
      for (const f of Object.keys(cols[grp])) {
        const col = cols[grp][f];
        for (let i = 0; i < norm.points.length; i++) {
          fieldChecks++;
          if (norm.points[i].models[m][grp][f] === col[i]) reused++;
          else copyViolations++;
        }
      }
    }
  }
  ok('B6: array colonna riusati per identita\' (0 copie): ' + reused + ' riferimenti verificati',
    copyViolations === 0 && reused === fieldChecks && reused > 0);

  //campo omesso == assente nel punto normalizzato; nel canonico e' tutto null.
  let omittedMissingOk = true, omittedNullOk = true, omittedCount = 0;
  const omittedInfo = [];
  for (const m of ['best_match', 'ecmwf_ifs']) {
    const present = Object.keys(client.models_columnar[m].hourly);
    const canonFields = Object.keys(canon.points[0].models[m].hourly);
    for (const f of canonFields) {
      if (present.indexOf(f) >= 0) continue;
      omittedCount++;
      omittedInfo.push(m + '.' + f);
      for (let i = 0; i < canon.points.length; i++) {
        const hp = norm.points[i].models[m].hourly;
        if (Object.prototype.hasOwnProperty.call(hp, f) || hp[f] !== undefined) omittedMissingOk = false;
        const arr = canon.points[i].models[m].hourly[f];
        if (!Array.isArray(arr)) { omittedNullOk = false; continue; }
        for (let j = 0; j < arr.length; j++) if (arr[j] !== null) { omittedNullOk = false; break; }
      }
    }
    // tutte le chiavi presenti in client sono anche nel canonico
    for (const f of present) if (canonFields.indexOf(f) < 0) omittedMissingOk = false;
  }
  ok('B7: campi omessi (' + omittedCount + ': ' + (omittedInfo.includes('best_match.k_index') ? 'k_index BM + 33 ECMWF' : omittedInfo.slice(0, 3).join(',')) + ') assenti dal punto normalizzato e tutti-null nel canonico',
    omittedMissingOk && omittedNullOk && omittedCount === 34 &&
    Object.keys(norm.points[0].models.ecmwf_ifs.hourly).length === 19 &&
    Object.keys(norm.points[0].models.best_match.hourly).length === 51);
  ok('B8: nessun array [null x 72] materializzato per i campi omessi (ordinamento chiavi presente)',
    !Object.prototype.hasOwnProperty.call(norm.points[0].models.ecmwf_ifs.hourly, 'k_index') &&
    !Object.prototype.hasOwnProperty.call(norm.points[0].models.ecmwf_ifs.hourly, 'freezing_level_height') &&
    Object.keys(norm.points[0].models.ecmwf_ifs.hourly).length === 19);
  {
    const hEC = norm.points[0].models.ecmwf_ifs.hourly;
    const hBM = norm.points[0].models.best_match.hourly;
    const dEC = Object.getOwnPropertyDescriptor(hEC, '__omittedNull');
    const dBM = Object.getOwnPropertyDescriptor(hBM, '__omittedNull');
    ok('B8c: marcatore NON enumerabile __omittedNull dai coverage.missing_fields (33 ECMWF, 1 best_match k_index) senza chiavi in piu\'',
      !!dEC && dEC.enumerable === false && dEC.value.freezing_level_height === true &&
      Object.keys(dEC.value).length === 33 && dEC.value.k_index === true &&
      !!dBM && dBM.enumerable === false && dBM.value.k_index === true &&
      Object.keys(dBM.value).length === 1 && dBM.value.freezing_level_height === undefined);
    const dOrder = Object.getOwnPropertyDescriptor(hEC, '__fieldOrder');
    ok('B8d: ordine canonico dei campi in __fieldOrder non enumerabile = field_catalog.hourly (52 voci)',
      !!dOrder && dOrder.enumerable === false && Array.isArray(dOrder.value) &&
      dOrder.value.length === 52 && dOrder.value.join(',') === client.field_catalog.hourly.join(',') &&
      dOrder.value[15] === 'wind_speed_1000hPa' && dOrder.value[14] === 'freezing_level_height' &&
      Object.keys(hEC).length === 19);
  }

  // Valori identici per ogni campo presente (hourly + daily).
  let values = 0, valueMismatch = 0;
  for (const m of ['best_match', 'ecmwf_ifs']) {
    const cols = client.models_columnar[m];
    for (const grp of ['daily', 'hourly']) {
      for (const f of Object.keys(cols[grp])) {
        for (let i = 0; i < canon.points.length; i++) {
          const a = canon.points[i].models[m][grp][f];
          const b = norm.points[i].models[m][grp][f];
          if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) { valueMismatch++; continue; }
          for (let j = 0; j < a.length; j++) {
            values++;
            if (a[j] !== b[j]) valueMismatch++;
          }
        }
      }
    }
  }
  ok('B8b: ' + values + ' valori confrontati canonico vs normalizzato: 0 differenze', valueMismatch === 0 && values > 1500000);

  // Coverage indipendente calcolata sul canonico.
  for (const m of ['best_match', 'ecmwf_ifs']) {
    const fields = Object.keys(canon.points[0].models[m].hourly);
    let full = 0, partial = 0, nul = 0, cellsTotal = 0, cellsNull = 0;
    const missing = [];
    for (const f of fields) {
      let tot = 0, nn = 0;
      for (const p of canon.points) {
        const arr = p.models[m].hourly[f];
        if (!Array.isArray(arr)) continue;
        for (const v of arr) { tot++; cellsTotal++; if (v === null || v === undefined) { nn++; cellsNull++; } }
      }
      if (tot > 0 && nn === tot) { nul++; missing.push(f); }
      else if (nn > 0) partial++;
      else if (tot > 0) full++;
    }
    const cov = client.coverage[m];
    ok('B9 [' + m + ']: coverage coincide col conteggio indipendente sul canonico (' + fields.length + ' campi, ' + (fields.length - nul) + ' coperti, ' + nul + ' vuoti)',
      cov.fields_total === fields.length && cov.fields_full === full && cov.fields_partial === partial &&
      cov.fields_null === nul && cov.fields_covered === fields.length - nul &&
      cov.cells_total === cellsTotal && cov.cells_null === cellsNull &&
      cov.null_pct === Math.round((cellsNull / cellsTotal) * 1000) / 10 &&
      JSON.stringify(cov.missing_fields) === JSON.stringify(missing));
  }

  // ---------- C. COVERAGE FAST PATH ----------
  const legacy = normCtx.ecmwfHourlyCoverage(canon.points);
  const fast = normCtx.ecmwfHourlyCoverage(norm.points, client.coverage.ecmwf_ifs);
  ok('C1: ecmwfHourlyCoverage scan legacy sul canonico = fast-path su coverage (campi, celle, null_pct, missing_fields)',
    JSON.stringify(legacy) === JSON.stringify(fast) &&
    legacy.fields_total === 52 && legacy.fields_covered === 19 && legacy.fields_null === 33 &&
    legacy.fields_full === 18 && legacy.fields_partial === 1 &&
    legacy.cells_total === 306 * 52 * 72 && legacy.null_pct === 63.7 &&
    legacy.missing_fields.length === 33,
    JSON.stringify({ t: fast.fields_total, c: fast.fields_covered, n: fast.fields_null, p: fast.null_pct, cn: fast.cells_null, ct: fast.cells_total }));
  ok('C2: fast-path senza hint (o hint non valido) ricade sullo scan legacy (compatibilita\' test/canonico)',
    JSON.stringify(normCtx.ecmwfHourlyCoverage(canon.points, null)) === JSON.stringify(legacy) &&
    JSON.stringify(normCtx.ecmwfHourlyCoverage(canon.points, { fields_covered: 19 })) === JSON.stringify(legacy));
  const bad = normCtx.normalizeClientPayload({ client_format: 'altro/1', points_meta: [], models_columnar: {} });
  const bad2 = normCtx.normalizeClientPayload({ client_format: 'mri-points-client/1', points_meta: client.points_meta, models_columnar: { best_match: { hourly: { temperature_2m: [] } } } });
  ok('C3: normalizeClientPayload rifiuta schema errato e colonne di lunghezza incoerente (null)',
    bad === null && bad2 === null && normCtx.normalizeClientPayload(null) === null);
}

// ---------- D. FALLBACK loadStaticDataset (VM) ----------
{
  const dsJsonSrc = grabFunction('datasetFetchJson', 'async function');
  const startMarker = 'async function loadStaticDataset(reason, opts) {';
  const endMarker = '    // 0 = nessun fallback live fatto;';
  const i0 = src.indexOf(startMarker);
  const i1 = src.indexOf(endMarker, i0);
  const loadSrc = (i0 >= 0 && i1 > i0) ? src.slice(i0, i1).trim() : '';
  ok('D0: funzioni loadStaticDataset/datasetFetchJson estratte', loadSrc.length > 1000 && dsJsonSrc.length > 100);

  const META = { status: 'live', point_count: 2, generated_at: '2026-12-30T12:00:00+00:00', day0: '2026-12-30', models_covered: ['best_match'], forecast_days: 3 };
  const CANON = { generated_at: '2026-12-30T12:00:00+00:00', points: [{ id: 0, models: {} }, { id: 1, models: {} }] };
  const SMALL_CLIENT = {
    client_format: 'mri-points-client/1', schema_version: 4, status: 'live', generated_at: '2026-12-30T12:00:00+00:00',
    hours: 72, days: 3, forecast_days: 3, timezone: 'Europe/Rome', models: ['best_match'], day0: '2026-12-30',
    points_meta: [{ id: 0, provinceIdx: 0, sigla: 'TO', coordIdx: 0, lat: 45, lon: 7.6, elevation: 240 }, { id: 1, provinceIdx: 1, sigla: 'MI', coordIdx: 0, lat: 45.46, lon: 9.19, elevation: 120 }],
    summary: [[{ day: '2026-12-31' }], [{ day: '2026-12-31' }]],
    models_columnar: { best_match: { daily: { weathercode: [[1, 2, 3], [2, 2, 3]] }, hourly: { temperature_2m: [[1, 2, 3], [4, 5, 6]] } } },
    coverage: { best_match: { fields_total: 1, fields_full: 1, fields_partial: 0, fields_null: 0, fields_covered: 1, cells_total: 6, cells_null: 0, null_pct: 0, missing_fields: [] } },
  };
  const COMPACT = { generated_at: '2026-12-30T12:00:00+00:00', provinces: [['TO', 45, 7.6]], series: { temperature_2m: [[1, 2, 3]] }, daily: { weathercode: [[1, 2, 3]] } };

  function resp(status, payload, url) {
    return { ok: status >= 200 && status < 300, status, url, json: () => Promise.resolve(payload) };
  }
  function makeLoadHarness(routes) {
    const calls = [];
    const warns = [];
    let applied = null;
    const sandbox = {
      console: { warn: (m) => warns.push(String(m)), info: () => {}, log: () => {} },
      document: { getElementById: () => ({ innerText: '' }) },
      performance: undefined,
      DATASET_PREFIX: 'data/latest/',
      DATASET_COVERED_MODELS: ['best_match'],
      datasetLoading: false,
      datasetState: { loaded: false, generatedAt: null, day0: null, clientAsset: null, clientFallbackReason: null, clientStats: null },
      weatherFetchGeneration: 0,
      liveFallbackStage: 0,
      provinceGeoJsonPromise: null,
      applyDatasetModelCoverage: () => ['best_match'],
      applyStaticDataset: (meta, payload) => { applied = payload; sandbox.datasetState.loaded = true; },
      sleepMs: () => Promise.resolve(),
      normalizeClientPayload: normCtx.normalizeClientPayload,
      datasetFetchJson: null,
      fetch: async (url) => {
        const u = String(url);
        const key = u.split('?')[0].replace('data/latest/', '');
        calls.push(key);
        const r = routes[key];
        if (typeof r === 'function') return r(u);
        if (r === undefined) return resp(404, {}, u);
        if (r && r.__status) return resp(r.__status, {}, u);
        return resp(200, r, u);
      },
    };
    vm.createContext(sandbox);
    vm.runInContext(dsJsonSrc, sandbox);
    vm.runInContext(loadSrc + '\nthis.loadStaticDataset = loadStaticDataset;', sandbox);
    return { sandbox, calls, warns, getApplied: () => applied };
  }
  async function runCase(routes) {
    const h = makeLoadHarness(routes);
    const res = await h.sandbox.loadStaticDataset('startup', { retryTransient: false });
    return { h, res };
  }

  // 1) client 200 valido -> usato, canonico NON richiesto.
  {
    const { h, res } = await runCase({ 'metadata.json': META, 'meteorisk-points-client.json': SMALL_CLIENT, 'meteorisk-points.json': CANON });
    const p = h.getApplied();
    ok('D1: client valido -> usato per primo, canonico non scaricato, datasetState.clientAsset=client',
      res.ok && h.calls.join(',') === 'metadata.json,meteorisk-points-client.json' &&
      h.sandbox.datasetState.clientAsset === 'client' &&
      h.sandbox.datasetState.clientFallbackReason === null &&
      h.sandbox.datasetState.clientStats && h.sandbox.datasetState.clientStats.asset === 'client' &&
      typeof h.sandbox.datasetState.clientStats.normalizeMs === 'number' &&
      typeof h.sandbox.datasetState.clientStats.fetchParseMs === 'number' &&
      !!p && p.client_format === 'mri-points-client/1' && p.points.length === 2 &&
      p.points[0].models.best_match.hourly.temperature_2m.length === 3 &&
      p.points[0].models.best_match.hourly.temperature_2m === SMALL_CLIENT.models_columnar.best_match.hourly.temperature_2m[0] &&
      p.points[0].summary[0].day === '2026-12-31' && p.coverage === SMALL_CLIENT.coverage,
      h.calls.join(',') + ' | ' + JSON.stringify(h.sandbox.datasetState.clientStats));
  }
  // 2) client 404 -> canonico, motivo HTTP 404 dichiarato (warn + stato).
  {
    const { h, res } = await runCase({ 'metadata.json': META, 'meteorisk-points-client.json': { __status: 404 }, 'meteorisk-points.json': CANON });
    ok('D2: client 404 -> fallback canonico dichiarato (clientAsset=canonical, reason HTTP 404, console.warn)',
      res.ok && h.calls.join(',') === 'metadata.json,meteorisk-points-client.json,meteorisk-points.json' &&
      h.sandbox.datasetState.clientAsset === 'canonical' &&
      h.sandbox.datasetState.clientFallbackReason === 'HTTP 404' &&
      h.sandbox.datasetState.clientStats.asset === 'canonical' &&
      h.warns.some((w) => w.includes('fallback a meteorisk-points.json') && w.includes('HTTP 404')) &&
      h.getApplied() === CANON,
      h.warns.join(' | '));
  }
  // 3) client 200 schema errato -> canonico, motivo schema.
  {
    const { h, res } = await runCase({ 'metadata.json': META, 'meteorisk-points-client.json': { client_format: 'sbagliato/1', foo: 1 }, 'meteorisk-points.json': CANON });
    ok('D3: client schema errato -> fallback canonico (reason schema client non valido)',
      res.ok && h.sandbox.datasetState.clientAsset === 'canonical' &&
      h.sandbox.datasetState.clientFallbackReason === 'schema client non valido' && h.getApplied() === CANON);
  }
  // 4) client 200 ma normalizzazione fallita (colonna incoerente) -> canonico.
  {
    const badClient = JSON.parse(JSON.stringify(SMALL_CLIENT));
    badClient.models_columnar.best_match.hourly.temperature_2m = [[1, 2]]; // lunghezza != 2 punti
    const { h, res } = await runCase({ 'metadata.json': META, 'meteorisk-points-client.json': badClient, 'meteorisk-points.json': CANON });
    ok('D4: client con colonna incoerente -> normalizzazione null -> fallback canonico (reason normalizzazione fallita)',
      res.ok && h.sandbox.datasetState.clientAsset === 'canonical' &&
      h.sandbox.datasetState.clientFallbackReason === 'normalizzazione fallita' && h.getApplied() === CANON);
  }
  // 5) errore 500 sul client -> canonico senza far fallire il boot.
  {
    const { h, res } = await runCase({ 'metadata.json': META, 'meteorisk-points-client.json': { __status: 500 }, 'meteorisk-points.json': CANON });
    ok('D5: errore HTTP 500 sul client -> fallback canonico (reason errore, nessuna eccezione)',
      res.ok && h.sandbox.datasetState.clientAsset === 'canonical' &&
      /^errore:/.test(h.sandbox.datasetState.clientFallbackReason || '') && h.getApplied() === CANON);
  }
  // 6) client 404 + canonico 404 -> compatto (come prima).
  {
    const { h, res } = await runCase({ 'metadata.json': META, 'meteorisk-points-client.json': { __status: 404 }, 'meteorisk-points.json': { __status: 404 }, 'meteorisk-points-compact.json': COMPACT });
    ok('D6: client 404 + canonico 404 -> fallback compatto (asset=compact), nessuna regressione',
      res.ok && h.sandbox.datasetState.clientAsset === 'compact' &&
      h.calls.join(',') === 'metadata.json,meteorisk-points-client.json,meteorisk-points.json,meteorisk-points-compact.json' &&
      h.getApplied() === COMPACT);
  }
}

// ---------- E. PARITA' applyStaticDataset canonico vs client normalizzato ----------
{
  const asdSrc = grabFunction('applyStaticDataset');
  function series(len, gen) { const a = []; for (let i = 0; i < len; i++) a.push(gen(i)); return a; }
  function mkModel(dm, hm) {
    return {
      daily: {
        weathercode: [1 + dm, 2, 3], temperature_2m_max: [20 + dm, 21, 22], temperature_2m_min: [10, 11, 12],
        precipitation_sum: [0, 0, 0], windspeed_10m_max: [10 + hm, 12, 14], precipitation_probability_max: [10, 20, 30],
      },
      hourly: {
        temperature_2m: series(72, (i) => 10 + hm + (i % 24) * 0.5),
        precipitation: series(72, (i) => (i % 12 === 0 ? 0.4 : 0)),
        cape: series(72, (i) => (hm === 0 ? i : null)),
      },
    };
  }
  const canonSmall = {
    schema_version: 4, status: 'live', generated_at: '2026-12-30T12:00:00Z', forecast_days: 3, timezone: 'Europe/Rome',
    models: ['best_match', 'ecmwf_ifs'], day0: '2026-12-30',
    points: [
      { id: 0, provinceIdx: 0, sigla: 'TO', coordIdx: 0, lat: 45, lon: 7.6, elevation: 240, models: { best_match: mkModel(0, 0), ecmwf_ifs: mkModel(1, 2) }, summary: [{ day: '2026-12-30' }, { day: '2026-12-31' }, { day: '2027-01-01' }] },
      { id: 1, provinceIdx: 1, sigla: 'MI', coordIdx: 0, lat: 45.46, lon: 9.19, elevation: 120, models: { best_match: mkModel(0, 0), ecmwf_ifs: mkModel(1, 2) }, summary: [{ day: '2026-12-30' }, { day: '2026-12-31' }, { day: '2027-01-01' }] },
    ],
  };
  // Costruisce l'asset colonnare equivalente con i soli campi non tutti-null.
  function toClientPayload(can) {
    const models = can.models;
    const cols = {};
    const allNullFields = {};
    for (const m of models) {
      cols[m] = { daily: {}, hourly: {} };
      allNullFields[m] = [];
      for (const grp of ['daily', 'hourly']) {
        const fields = Object.keys(can.points[0].models[m][grp]);
        for (const f of fields) {
          const col = can.points.map((p) => p.models[m][grp][f]);
          let allNull = true;
          for (const arr of col) for (const v of arr) if (v !== null && v !== undefined) { allNull = false; break; }
          if (allNull) { allNullFields[m].push(f); continue; }
          cols[m][grp][f] = col;
        }
      }
    }
    // coverage calcolata dal canonico (stessa regola del generatore server)
    const cov = {};
    for (const m of models) {
      const fields = [];
      for (const f of Object.keys(can.points[0].models[m].hourly)) fields.push(['hourly', f]);
      let full = 0, partial = 0, nul = 0, cellsTotal = 0, cellsNull = 0;
      const missing = [];
      for (const [grp, f] of fields) {
        let tot = 0, nn = 0;
        for (const p of can.points) {
          const arr = p.models[m][grp][f];
          if (!Array.isArray(arr)) continue;
          for (const v of arr) { tot++; cellsTotal++; if (v === null || v === undefined) { nn++; cellsNull++; } }
        }
        if (tot > 0 && nn === tot) { nul++; missing.push(f); }
        else if (nn > 0) partial++;
        else if (tot > 0) full++;
      }
      cov[m] = { fields_total: fields.length, fields_full: full, fields_partial: partial, fields_null: nul, fields_covered: fields.length - nul, cells_total: cellsTotal, cells_null: cellsNull, null_pct: cellsTotal ? Math.round((cellsNull / cellsTotal) * 1000) / 10 : 0, missing_fields: missing };
    }
    return {
      client_format: 'mri-points-client/1', schema_version: 4, status: 'live', generated_at: can.generated_at,
      forecast_days: 3, timezone: can.timezone, models, day0: can.day0, hours: 72, days: 3,
      points_meta: can.points.map((p) => ({ id: p.id, provinceIdx: p.provinceIdx, sigla: p.sigla, coordIdx: p.coordIdx, lat: p.lat, lon: p.lon, elevation: p.elevation })),
      summary: can.points.map((p) => p.summary),
      models_columnar: cols,
      coverage: cov,
    };
  }
  // aggiunge un campo orario tutti-null al canonico (deve essere omesso nel client)
  for (const p of canonSmall.points) p.models.ecmwf_ifs.hourly.k_index = series(72, () => null);
  const clientSmall = toClientPayload(canonSmall);
  const normSmall = normCtx.normalizeClientPayload(clientSmall);

  function runApply(payload, coverage) {
    const calls = { densify: [], updateMapColors: 0 };
    const ctx = {
      document: { getElementById: () => ({ innerText: '', options: [] }), querySelector: () => null },
      console: { warn() {}, log() {} },
      regionsData: [{}, {}],
      provinceGeoJsonData: { type: 'FeatureCollection', features: [] },
      provinceSamplePoints: [], provinceSamplesReady: false,
      rawPointStores: {}, modelStores: {}, weatherStore: {},
      datasetModelByCoord: {}, datasetEcmwfByCoord: {}, datasetBestMatchByCoord: {},
      datasetState: { loaded: false, generatedAt: '', day0: '', pointCount: 0, virtualCount: 0 },
      DENSIFY: { VIRTUAL_INDEX_START: 100000, _status: { enabled: true, virtuals: 0 } },
      DATASET_PRIMARY_MODEL: 'best_match', DATASET_DUAL_MODEL: 'dual_best_ecmwf',
      DATASET_COVERED_MODELS: ['best_match', 'ecmwf_ifs', 'dual_best_ecmwf'],
      applyDatasetModelCoverage: () => ['best_match', 'ecmwf_ifs', 'dual_best_ecmwf'],
      modelCompareCoordKey: (lat, lon) => Number(lat).toFixed(4) + ',' + Number(lon).toFixed(4),
      densifyVirtualPoints: (m) => { calls.densify.push(m); },
      worstPointForProvince: (rawPts, pr) => {
        for (const k of Object.keys(rawPts)) {
          const rec = rawPts[k];
          if (rec && rec.daily && rec.hourly && Number(k) === pr) return rec;
        }
        return null;
      },
      attachProvinceTempRef: (b) => b,
      assembleDualModelStores: (a, b) => { const merged = Object.assign({}, a, b); ctx.weatherStore = merged; ctx.modelStores['dual_best_ecmwf'] = merged; },
      updateMapColors: () => { calls.updateMapColors++; },
      renderContinuousOverlay: () => {},
      rebuildForecastSlotOptions: () => {},
      window: {}, MRIStale: undefined,
      resolveEffectiveDay0: (meta) => meta.day0,
      datasetIndexForDayLabel: () => 0,
      buildItaliaSynthesis: () => ({ ok: true }), renderItaliaSynthesis: () => {}, updateUI: () => {},
      updateDayButtonLabels: () => {}, syncDayButtons: () => {}, syncChartModelSelect: () => {},
      dateKeyInTimeZone: () => '2026-12-30', cellsUpdateCountLine: () => {},
      weatherFetchGeneration: 0, selectedWeatherModel: 'dual_best_ecmwf',
    };
    vm.createContext(ctx);
    vm.runInContext(covSrc, ctx);
    vm.runInContext(asdSrc + '\nthis.__asd = applyStaticDataset;', ctx);
    const meta = { status: 'live', point_count: 2, forecast_days: 3, generated_at: '2026-12-30T12:00:00Z', day0: '2026-12-30' };
    ctx.__asd(meta, payload);
    return ctx;
  }
  const ctxCanon = runApply(canonSmall, null);
  const ctxClient = runApply(normSmall, null);
  const snap = (c) => JSON.stringify({
    raw: Object.keys(c.rawPointStores.best_match).sort().map((k) => [k, c.rawPointStores.best_match[k]]),
    rawEc: Object.keys(c.rawPointStores.ecmwf_ifs).sort().map((k) => [k, c.rawPointStores.ecmwf_ifs[k]]),
    model: Object.keys(c.modelStores).sort().map((m) => [m, c.modelStores[m]]),
    store: c.weatherStore,
    cov: c.datasetState.ecmwfCoverage,
  });
  const sCanon = JSON.parse(snap(ctxCanon));
  const sClient = JSON.parse(snap(ctxClient));
  // il campo k_index e' omesso nel client: nel canonico e' [null x 72]; le letture del client trattano undefined come null.
  // Confronto: stessi campi presenti con valori uguali; il campo omesso e' assente (non [null]).
  const stripEcKi = (o) => { for (const k of Object.keys(o.rawEc || {})) delete o.ecmwf_ifs; return o; };
  ok('E1: applyStaticDataset: datasetState.ecmwfCoverage identico (canonico scan vs client coverage)',
    JSON.stringify(ctxCanon.datasetState.ecmwfCoverage) === JSON.stringify(ctxClient.datasetState.ecmwfCoverage) &&
    ctxCanon.datasetState.ecmwfCoverageSource === 'scan' && ctxClient.datasetState.ecmwfCoverageSource === 'coverage');
  ok('E2: rawPointStores/modelStores/weatherStore identici per tutti i campi presenti (campi omessi assenti solo nel client)',
    ctxCanon.rawPointStores.best_match[0].hourly.temperature_2m.join() === ctxClient.rawPointStores.best_match[0].hourly.temperature_2m.join() &&
    ctxCanon.rawPointStores.ecmwf_ifs[1].daily.weathercode.join() === ctxClient.rawPointStores.ecmwf_ifs[1].daily.weathercode.join() &&
    ctxCanon.weatherStore[0].hourly.temperature_2m.join() === ctxClient.weatherStore[0].hourly.temperature_2m.join() &&
    !Object.prototype.hasOwnProperty.call(ctxClient.rawPointStores.ecmwf_ifs[0].hourly, 'k_index') &&
    Object.prototype.hasOwnProperty.call(ctxCanon.rawPointStores.ecmwf_ifs[0].hourly, 'k_index') &&
    JSON.stringify(ctxCanon.rawPointStores.best_match) === JSON.stringify(ctxClient.rawPointStores.best_match) &&
    JSON.stringify(ctxCanon.modelStores.best_match) === JSON.stringify(ctxClient.modelStores.best_match) &&
    JSON.stringify(ctxCanon.weatherStore[0].daily) === JSON.stringify(ctxClient.weatherStore[0].daily));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
