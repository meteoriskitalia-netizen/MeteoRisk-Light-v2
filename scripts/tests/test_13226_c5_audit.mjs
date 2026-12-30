#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - C5 AUDIT CLIENT.
// A) Finding 20 - fallback nowcast client:
//    - soglie dichiarate (min 4/6 frame, max 1 frame saltato, max 2 tile
//      mancanti nei frame precedenti, ultimo slot presente, zero tile
//      mancanti nell'ultimo frame);
//    - VM su nowcastClientCoverageCheck / nowcastClientOnMessage / badge:
//      copertura piena -> invariato; 5/6 frame o 1-2 tile vecchi -> accettato
//      con degrado dichiarato (badge + title + result.coverage); errori
//      nell'ultimo frame, 3 tile vecchi, 2 frame saltati, ultimo slot
//      saltato, frame<4, errori senza perFrame -> fallback coverage_incomplete.
// B) Finding 18 residuo: toggleBlitzEmbed / updateBlitzEmbedUrl con id
//    assenti dal markup non lanciano (guardie null-safe).
// C) SW cache: TILE_CACHE/FRAME_CACHE restano 1.3.0.68 (non legati alla
//    release) con criterio dichiarato; CACHE_NAME = mri-<APP_VER>.
// D) Fronte D F9 (extra): nuvole IR, lead non mappato sul payload server ->
//    layer opacity 0 + nota che dichiara il motivo; ripristino al lead mappato.
// E) Release attiva 1.3.2.36 BUILD 299.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { appPath, appHtml, appHtmlName, appVersion, REPO_ROOT } from './_app_path.mjs';

const HTML_PATH = appPath();
const src = appHtml();
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');
const APP_VER = appVersion();

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' -- ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error('FATAL: ' + label); process.exit(1); }
}
function extractFn(name, source = src) {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = source.match(new RegExp('(?:async\\s+)?function\\s+' + esc + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}'));
  failFast(name + '() non estratta', !!m);
  return m[0];
}

// ===========================================================================
// A. FINDING 20 - SOGLIE + VM
// ===========================================================================
console.log('\nA. FINDING 20 - FALLBACK NOWCAST CLIENT');

ok('A1: costanti soglie dichiarate (MIN_FRAMES=4, MAX_SKIPPED=1, MAX_OLD_TILE_ERRORS=2)',
  /var NOWCAST_CLIENT_MIN_FRAMES = 4;/.test(src) &&
  /var NOWCAST_CLIENT_MAX_SKIPPED_FRAMES = 1;/.test(src) &&
  /var NOWCAST_CLIENT_MAX_OLD_TILE_ERRORS = 2;/.test(src));
ok('A2: la vecchia condizione tutto-o-niente (framesUsed<2 || framesSkipped>0 || errors>0) e\' rimossa; OnMessage usa nowcastClientCoverageCheck',
  !/framesUsed \|\| 0\) < 2 \|\| Number\(ts\.framesSkipped \|\| 0\) > 0 \|\| Number\(ts\.errors \|\| 0\) > 0\)/.test(src) &&
  /function nowcastClientCoverageCheck\(meta, slotMs\) \{/.test(src) &&
  /var coverage = nowcastClientCoverageCheck\(meta, slotMs\);/.test(src) &&
  /if \(!coverage\.ok\) \{/.test(src) &&
  /res\.coverage = coverage;/.test(src));
ok('A3: result.coverage salvato in nowcastClientStoreResult e badge attivo usa coverage (short/title)',
  /coverage: res\.coverage \|\| null/.test(src) &&
  /var cov = r\.coverage \|\| null;/.test(src) &&
  /if \(cov && cov\.degraded && cov\.short\) txt \+= ' \\u00b7 ' \+ cov\.short;/.test(src) &&
  /'Degrado dichiarato: ' \+ cov\.detail \+ '\. ' /.test(src));
ok('A4: worker fornisce frameSlots, frames, framesSkipped, errors, perFrame (dati su cui lavora il check)',
  /frames:\s*slots\.length|frames: tileStats\.frames|frames: slots\.length/.test(fs.readFileSync(path.join(REPO_ROOT, 'client/nowcast-worker.js'), 'utf8')) ||
  /frames: slots\.length/.test(fs.readFileSync(path.join(REPO_ROOT, 'client/nowcast-worker.js'), 'utf8')));
const workerSrc = fs.readFileSync(path.join(REPO_ROOT, 'client/nowcast-worker.js'), 'utf8');
ok('A4b: worker emette tileStats.frames, framesSkipped, errors, perFrame e meta.frameSlots',
  /var tileStats = \{ frames: slots\.length, requests: 0, ok: 0, noCoverage: 0, skippedKnown: 0, errors: 0, bytes: 0, perFrame: \[\] \};/.test(workerSrc) &&
  /framesUsed: fields\.length, frameSlots: ts,/.test(workerSrc) &&
  /tileStats: \{ requests: tileStats\.requests, ok: tileStats\.ok, noCoverage: tileStats\.noCoverage, skippedKnown: tileStats\.skippedKnown, errors: tileStats\.errors, bytes: tileStats\.bytes, framesSkipped: missingFrames, perFrame: tileStats\.perFrame \}/.test(workerSrc));

// --- VM: coverage check + onMessage + badge ---
const badgeEl = { textContent: '', title: '', style: {}, attrs: {},
  setAttribute(k, v) { this.attrs[k] = v; } };
let stored = null;
let applyFrameCalls = 0;
function mkPure() {
  let pure = '\n';
  pure += 'var nowcastState = { data: { source_slot: "2026-12-29T19:00:00Z" } };\n';
  pure += 'var nowcastClient = { worker: null, seq: 0, job: null, timer: null, results: {}, result: null, busy: false, failedSlotMs: null, lastReason: null, state: "off", lastApiSlotMs: null, lastVia: null };\n';
  pure += 'var NOWCAST_CLIENT_MIN_FRAMES = 4; var NOWCAST_CLIENT_MAX_SKIPPED_FRAMES = 1; var NOWCAST_CLIENT_MAX_OLD_TILE_ERRORS = 2;\n';
  for (const n of ['nowcastClientSlotIso', 'nowcastClientSlotLabel', 'nowcastClientServerSlotMs',
    'nowcastClientCoverageCheck', 'nowcastClientBadgeUpdate', 'nowcastClientUpdateState',
    'nowcastClientFailActive', 'nowcastClientOnMessage']) {
    pure += extractFn(n) + '\n';
  }
  return pure;
}
function mkCtx() {
  const ctx = {
    nowcastState: { data: { source_slot: '2026-12-29T19:00:00Z' } },
    nowcastClient: null,
    document: { getElementById(id) { return id === 'nowcast-client-badge' ? badgeEl : null; } },
    nowcastApplyFrame() { applyFrameCalls++; },
    URL: { revokeObjectURL() {} },
    nowcastClientStoreResult(res, slotMs) {
      stored = { res, slotMs };
      ctx.nowcastClient.result = { slotMs, slotIso: res.slotIso || '', urls: {}, meta: res.meta || {}, coverage: res.coverage || null };
      ctx.nowcastClientUpdateState();
    },
    console,
  };
  vm.runInNewContext(mkPure(), ctx);
  return ctx;
}
const ctx = mkCtx();
const NC = ctx.nowcastClient;
const SRV = Date.UTC(2026, 11, 29, 19, 5);
const SLOTS = [SRV - 1500000, SRV - 1200000, SRV - 900000, SRV - 600000, SRV - 300000, SRV];
function pfFull(errsByIndex) {
  return SLOTS.map((sl, i) => ({
    slot: sl, ok: 12 - ((errsByIndex && errsByIndex[i]) || 0), noCoverage: 0, skippedKnown: 0,
    errors: (errsByIndex && errsByIndex[i]) || 0, validPx: 500000
  }));
}
function runResult(jobId, opts) {
  NC.state = 'off'; NC.failedSlotMs = null; NC.lastReason = null; NC.result = null;
  stored = null;
  const slotMs = opts.slotMs || SRV;
  NC.job = { jobId, slotMs };
  ctx.nowcastClientOnMessage({
    type: 'result', jobId, slotMs,
    meta: {
      engine: 'client-n1',
      framesUsed: opts.framesUsed,
      frameSlots: opts.frameSlots !== undefined ? opts.frameSlots : SLOTS,
      tileStats: {
        frames: 6, framesSkipped: opts.framesSkipped || 0,
        errors: opts.errors || 0, perFrame: opts.perFrame
      }
    },
    grid: { W: 728, H: 784, bounds_3857: [0, 0, 1, 1] },
    leads: [{ lead: 5 }]
  });
  return { stored, state: NC.state, lastReason: NC.lastReason, badge: badgeEl.textContent, title: badgeEl.title };
}

// 1) copertura piena -> accettato, badge invariato
{
  const r = runResult(1, { framesUsed: 6, framesSkipped: 0, errors: 0, perFrame: pfFull() });
  ok('A5: 6/6 frame, 0 errori -> accettato NON degradato, badge invariato (nessun suffisso)',
    r.state === 'active' && r.lastReason === null && r.stored &&
    r.stored.res.coverage.ok === true && r.stored.res.coverage.degraded === false &&
    r.badge === 'Calcolato nel browser \u00b7 N1 \u00b7 slot 19:05 UTC' && !/Degrado/.test(r.title),
    r.badge + ' | ' + r.title);
}

// 2) 5/6 frame (1 frame storico saltato, errors=0) -> accettato degradato
{
  const slots5 = [SLOTS[0], SLOTS[1], SLOTS[2], SLOTS[3], SLOTS[5]];
  const pf = [0, 1, 2, 3].map((i) => ({ slot: SLOTS[i], ok: 12, noCoverage: 0, skippedKnown: 0, errors: 0, validPx: 500000 }));
  pf.push({ slot: SLOTS[4], ok: 0, noCoverage: 12, errors: 0, skipped: true });
  pf.push({ slot: SLOTS[5], ok: 12, noCoverage: 0, skippedKnown: 0, errors: 0, validPx: 500000 });
  const r = runResult(2, { framesUsed: 5, frameSlots: slots5, framesSkipped: 1, errors: 0, perFrame: pf });
  ok('A6: 5/6 frame (1 saltato) -> accettato con degrado dichiarato: coverage.degraded, badge "5/6 frame", title con dettaglio',
    r.state === 'active' && r.stored && r.stored.res.coverage.ok === true &&
    r.stored.res.coverage.degraded === true && r.stored.res.coverage.framesSkipped === 1 &&
    r.stored.res.coverage.frames === 6 && r.stored.res.coverage.short === '5/6 frame' &&
    r.badge === 'Calcolato nel browser \u00b7 N1 \u00b7 slot 19:05 UTC \u00b7 5/6 frame' &&
    /Degrado dichiarato: 5\/6 frame, 1 saltato\./.test(r.title),
    r.badge + ' | ' + r.title);
}

// 3) 6/6 con 1 tile mancante in un frame precedente -> accettato degradato
{
  const r = runResult(3, { framesUsed: 6, framesSkipped: 0, errors: 1, perFrame: pfFull({ 2: 1 }) });
  ok('A7: 6/6 frame, 1 tile mancante in frame precedente -> accettato degradato (badge "6/6 frame . 1 tile mancante")',
    r.state === 'active' && r.stored && r.stored.res.coverage.ok === true &&
    r.stored.res.coverage.degraded === true && r.stored.res.coverage.oldTileErrors === 1 &&
    r.stored.res.coverage.latestTileErrors === 0 &&
    r.stored.res.coverage.short === '6/6 frame \u00b7 1 tile mancante' &&
    r.badge === 'Calcolato nel browser \u00b7 N1 \u00b7 slot 19:05 UTC \u00b7 6/6 frame \u00b7 1 tile mancante' &&
    /1 tile mancante nei frame precedenti \(max 2\)/.test(r.title),
    r.badge + ' | ' + r.title);
}

// 4) 6/6 con 2 tile mancanti (soglia esatta) -> accettato
{
  const r = runResult(4, { framesUsed: 6, framesSkipped: 0, errors: 2, perFrame: pfFull({ 1: 1, 3: 1 }) });
  ok('A8: 6/6 frame, 2 tile mancanti (soglia esatta) -> accettato degradato',
    r.state === 'active' && r.stored && r.stored.res.coverage.ok === true &&
    r.stored.res.coverage.oldTileErrors === 2 &&
    r.stored.res.coverage.short === '6/6 frame \u00b7 2 tile mancanti',
    r.badge);
}

// 5) 6/6 con 3 tile mancanti -> fallback
{
  const r = runResult(5, { framesUsed: 6, framesSkipped: 0, errors: 3, perFrame: pfFull({ 1: 1, 3: 1, 4: 1 }) });
  ok('A9: 6/6 frame, 3 tile mancanti nei frame precedenti (> max 2) -> fallback coverage_incomplete',
    r.state === 'fallback' && r.lastReason === 'coverage_incomplete' && r.stored === null &&
    r.badge === 'Server (fallback)');
}

// 6) 1 tile mancante nell'ULTIMO frame -> fallback (buco visibile in output)
{
  const r = runResult(6, { framesUsed: 6, framesSkipped: 0, errors: 1, perFrame: pfFull({ 5: 1 }) });
  ok('A10: tile mancante nell\'ultimo frame -> fallback coverage_incomplete (nessun buco visibile accettato)',
    r.state === 'fallback' && r.lastReason === 'coverage_incomplete' && r.stored === null);
}

// 7) 2 frame saltati (4/6) -> fallback
{
  const pf = [{ slot: SLOTS[0], ok: 12, errors: 0, validPx: 500000 }];
  pf.push({ slot: SLOTS[1], ok: 0, noCoverage: 12, errors: 0, skipped: true });
  pf.push({ slot: SLOTS[2], ok: 12, errors: 0, validPx: 500000 });
  pf.push({ slot: SLOTS[3], ok: 0, noCoverage: 12, errors: 0, skipped: true });
  pf.push({ slot: SLOTS[4], ok: 12, errors: 0, validPx: 500000 });
  pf.push({ slot: SLOTS[5], ok: 12, errors: 0, validPx: 500000 });
  const r = runResult(7, { framesUsed: 4, frameSlots: [SLOTS[0], SLOTS[2], SLOTS[4], SLOTS[5]], framesSkipped: 2, errors: 0, perFrame: pf });
  ok('A11: 4 frame usati ma 2 frame saltati (> max 1) -> fallback coverage_incomplete',
    r.state === 'fallback' && r.lastReason === 'coverage_incomplete');
}

// 8) ultimo slot saltato (frameSlots finisce prima) -> fallback, mai etichettare uno slot falso
{
  const slots5 = [SLOTS[0], SLOTS[1], SLOTS[2], SLOTS[3], SLOTS[4]];
  const pf = [0, 1, 2, 3, 4].map((i) => ({ slot: SLOTS[i], ok: 12, errors: 0, validPx: 500000 }));
  pf.push({ slot: SLOTS[5], ok: 0, noCoverage: 12, errors: 0, skipped: true });
  const r = runResult(8, { framesUsed: 5, frameSlots: slots5, framesSkipped: 1, errors: 0, perFrame: pf });
  ok('A12: ultimo slot richiesto saltato (frameSlots finisce a -5 min) -> fallback coverage_incomplete',
    r.state === 'fallback' && r.lastReason === 'coverage_incomplete' && r.stored === null);
  const cov = ctx.nowcastClientCoverageCheck({
    framesUsed: 5, frameSlots: slots5,
    tileStats: { frames: 6, framesSkipped: 1, errors: 0, perFrame: pf }
  }, SRV);
  ok('A12b: why = latest_slot_missing', cov.ok === false && cov.why === 'latest_slot_missing', cov.why);
}

// 9) meno di 4 frame usati -> fallback
{
  const pf = [SLOTS[3], SLOTS[4], SLOTS[5]].map((sl) => ({ slot: sl, ok: 12, errors: 0, validPx: 500000 }));
  const r = runResult(9, { framesUsed: 3, frameSlots: [SLOTS[3], SLOTS[4], SLOTS[5]], framesSkipped: 0, errors: 0, perFrame: pf });
  ok('A13: 3 frame usati (< min 4) -> fallback coverage_incomplete',
    r.state === 'fallback' && r.lastReason === 'coverage_incomplete');
}

// 10) errori senza perFrame (meta malformato/vecchio worker) -> fallback prudente
{
  const r = runResult(10, { framesUsed: 6, framesSkipped: 0, errors: 1, perFrame: null });
  const cov = ctx.nowcastClientCoverageCheck({ framesUsed: 6, frameSlots: SLOTS, tileStats: { frames: 6, framesSkipped: 0, errors: 1 } }, SRV);
  ok('A14: errori>0 senza perFrame -> fallback prudente (why=errors_unattributed)',
    r.state === 'fallback' && r.lastReason === 'coverage_incomplete' && cov.ok === false && cov.why === 'errors_unattributed', cov.why);
}

// 11) guardia framesUsed<2 mantenuta
{
  const cov = ctx.nowcastClientCoverageCheck({ framesUsed: 1, frameSlots: [SRV], tileStats: { frames: 6, framesSkipped: 0, errors: 0, perFrame: [{ slot: SRV, ok: 12, errors: 0 }] } }, SRV);
  ok('A15: framesUsed<2 -> ok=false (why=frames_lt_2)', cov.ok === false && cov.why === 'frames_lt_2', cov.why);
}

// 12) ultimo frame cached (nessun errore nuovo) -> accettato non degradato
{
  const pf = SLOTS.slice(0, 5).map((sl) => ({ slot: sl, ok: 12, errors: 0, validPx: 500000 }));
  pf.push({ slot: SLOTS[5], cached: true });
  const r = runResult(11, { framesUsed: 6, framesSkipped: 0, errors: 0, perFrame: pf });
  ok('A16: ultimo frame in cache del worker -> accettato non degradato (badge invariato)',
    r.state === 'active' && r.stored && r.stored.res.coverage.degraded === false &&
    r.badge === 'Calcolato nel browser \u00b7 N1 \u00b7 slot 19:05 UTC', r.badge);
}

// ===========================================================================
// B. FINDING 18 RESIDUO
// ===========================================================================
console.log('\nB. FINDING 18 RESIDUO (BLITZ EMBED)');
ok('B1: id blitz-embed-* assenti dal markup (0 id) e toggleLightning resta rimosso',
  !/id=["']blitz-embed-container["']/.test(src) && !/id=["']blitz-embed-iframe["']/.test(src) &&
  !/id=["']blitz-embed-url["']/.test(src) && !/function toggleLightning\(\)/.test(src));
ok('B2: toggleBlitzEmbed e updateBlitzEmbedUrl hanno guardie null-safe',
  /if \(!container \|\| !iframe \|\| !urlInput\) return;/.test(extractFn('toggleBlitzEmbed')) &&
  /if \(!iframe\) return;/.test(extractFn('updateBlitzEmbedUrl')));
{
  const esCtx = { document: { getElementById() { return null; } }, isFeatureEnabled() { return false; } };
  vm.runInNewContext(extractFn('toggleBlitzEmbed') + '\n' + extractFn('updateBlitzEmbedUrl') +
    '\nthis.__t = toggleBlitzEmbed; this.__u = updateBlitzEmbedUrl;', esCtx);
  let threw = '';
  try { esCtx.__t('off'); esCtx.__t('italia'); esCtx.__t('historical'); esCtx.__u('#6/42/12'); esCtx.__u('6/42/12'); } catch (e) { threw = String(e); }
  ok('B3: VM con id assenti (document.getElementById -> null): nessuna eccezione', threw === '', threw);
}

// ===========================================================================
// C. SW CACHE TILE/FRAME
// ===========================================================================
console.log('\nC. SW CACHE TILE/FRAME');
const tileName = (swSrc.match(/var TILE_CACHE = '([^']+)';/) || [])[1] || '';
const frameName = (swSrc.match(/var FRAME_CACHE = '([^']+)';/) || [])[1] || '';
ok('C1: TILE_CACHE/FRAME_CACHE restano mri-tiles-1.3.0.68 / mri-frames-1.3.0.68 (non legati alla release)',
  tileName === 'mri-tiles-1.3.0.68' && frameName === 'mri-frames-1.3.0.68' &&
  !tileName.includes(APP_VER) && !frameName.includes(APP_VER));
ok('C2: sw.js dichiara il criterio (si cambiano SOLO se cambia formato/chiave/URL, mai per release; TTL 7gg/30min)',
  /CRITERIO: si cambiano SOLO se cambia il formato/.test(swSrc) &&
  /mai per\s*\n\s*\*\s*numero di versione/.test(swSrc) &&
  /TTL interni \(tile 7 giorni/.test(swSrc));
ok('C3: CACHE_NAME = mri-' + APP_VER + ' (versione client attiva)',
  swSrc.includes("var CACHE_NAME = 'mri-" + APP_VER + "';"));

// ===========================================================================
// D. FRONTE D F9 - NUVOLE IR LEAD NON MAPPATO
// ===========================================================================
console.log('\nD. FRONTE D F9 - NUVOLE IR');
const noteBase = (src.match(/var NOWCAST_CLOUDS_NOTE_BASE = '([^']*)';/) || [])[1] || '';
const noteUnmapped = (src.match(/var NOWCAST_CLOUDS_NOTE_UNMAPPED = '([^']*)';/) || [])[1] || '';
ok('D1: costanti nota nuvole presenti e distinte (base vs non mappato)',
  noteBase.length > 20 && /Nuvole IR non mostrate a questo lead/.test(noteUnmapped) && noteBase !== noteUnmapped);
ok('D2: nowcastCloudsSetLead non fa piu\' return silenzioso: nasconde (opacity 0) e aggiorna la nota; nowcastCloudsOff ripristina',
  /function nowcastCloudsSetLead\(lead\) \{[\s\S]*?setOpacity\(0\)[\s\S]*?nowcastCloudsNoteUnmapped\(true\)/.test(extractFn('nowcastCloudsSetLead')) &&
  /nowcastCloudState\.unmapped = false;[\s\S]*?nowcastCloudsNoteUnmapped\(false\);/.test(extractFn('nowcastCloudsOff')));
{
  const layer = { url: 'data/radar/base.webp', opacity: 0.72,
    setUrl(u) { this.url = u; }, setOpacity(o) { this.opacity = o; } };
  const noteEl = { textContent: noteBase, attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    removeAttribute(k) { delete this.attrs[k]; } };
  let leadNow = 30;
  const clicked = [];
  const overlayRef = { current: null };
  const cCtx = {
    nowcastCloudState: { on: true, layer, blob: null, opacity: 0.72, unmapped: false },
    nowcastState: { data: { grid: { bounds: [[0, 0], [1, 1]] },
      clouds: { available: true, image: 'base.webp', opacity: 0.72,
        images_by_lead: { '15': 'c15.webp', '30': 'c30.webp' } } } },
    nowcastClientServerLeadFor(lead) { return lead === 60 ? null : lead; },
    document: { getElementById(id) { return id === 'nowcast-clouds-note' ? noteEl : null; } },
    nowcastCloudsLead() { return leadNow; },
    nowcastCloudsPane() { return 'pane'; },
    nowcastBounds() { return {}; },
    nowcastDimOn() {},
    nowcastCloudsButton() {},
    setProductStatus(s) { clicked.push(s); },
    map: {},
    L: { imageOverlay(url, bounds, opts) {
      const ly = { url, opacity: opts.opacity, setUrl(u) { this.url = u; }, setOpacity(o) { this.opacity = o; } };
      overlayRef.current = ly;
      return { addTo() { return ly; } };
    } },
    NOWCAST_CLOUDS_NOTE_BASE: noteBase,
    NOWCAST_CLOUDS_NOTE_UNMAPPED: noteUnmapped,
  };
  vm.runInNewContext(extractFn('nowcastCloudsName') + '\n' + extractFn('nowcastCloudsNoteUnmapped') + '\n' +
    extractFn('nowcastCloudsSetLead') + '\n' + extractFn('nowcastCloudsAdd') + '\n' +
    'this.__set = nowcastCloudsSetLead; this.__add = nowcastCloudsAdd;', cCtx);
  cCtx.__set(30);
  ok('D3: lead mappato (30) -> setUrl c30, opacity 0.72, nota base (nessun data-unmapped)',
    layer.url === 'data/radar/c30.webp' && layer.opacity === 0.72 && noteEl.textContent === noteBase &&
    !noteEl.attrs['data-unmapped'], layer.url + ' ' + layer.opacity);
  cCtx.__set(60);
  ok('D4: lead non mappato (60 -> null) -> opacity 0, nota "non mostrate" + data-unmapped=1, nessuna immagine del lead precedente',
    layer.opacity === 0 && cCtx.nowcastCloudState.unmapped === true &&
    noteEl.textContent === noteUnmapped && noteEl.attrs['data-unmapped'] === '1', noteEl.textContent);
  cCtx.__set(15);
  ok('D5: ritorno a lead mappato (15) -> opacity ripristinata 0.72, setUrl c15, nota base ripristinata, flag tolto',
    layer.opacity === 0.72 && layer.url === 'data/radar/c15.webp' && noteEl.textContent === noteBase &&
    !('data-unmapped' in noteEl.attrs) && cCtx.nowcastCloudState.unmapped === false, layer.url + ' ' + layer.opacity);
  // Add a lead non mappato: nessun URL "null", layer creato con cl.image ma nascosto e nota dichiarata
  cCtx.nowcastCloudState.on = false; cCtx.nowcastCloudState.layer = null; cCtx.nowcastCloudState.unmapped = false;
  leadNow = 60;
  noteEl.textContent = noteBase; noteEl.attrs = {};
  const added = cCtx.__add(cCtx.nowcastState.data);
  ok('D6: nowcastCloudsAdd con lead non mappato -> true, layer su cl.image (mai "data/radar/null"), opacity 0 e nota non mappata',
    added === true && overlayRef.current && overlayRef.current.url === 'data/radar/base.webp' &&
    overlayRef.current.opacity === 0 && cCtx.nowcastCloudState.on === true &&
    noteEl.textContent === noteUnmapped && noteEl.attrs['data-unmapped'] === '1',
    JSON.stringify({ url: overlayRef.current && overlayRef.current.url, op: overlayRef.current && overlayRef.current.opacity }));
}

// ===========================================================================
// E. RELEASE ATTIVA 1.3.2.36 BUILD 299
// ===========================================================================
console.log('\nE. RELEASE ATTIVA 1.3.2.36 (BUILD 299)');
ok('E1: versione attiva 1.3.2.36 BUILD 299 (APP_VERSION, APP_FILE, VERSION head, NOTE, changelog)',
  APP_VER === '1.3.2.36' && appHtmlName() === 'mri-light-1.3.2.36.html' &&
  src.includes("const APP_VERSION = '1.3.2.36';") &&
  src.includes("const APP_RELEASE_DATE = '2026-12-30';") &&
  /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(versionTxt) &&
  /VERSION=1\.3\.2\.36\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=299\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.36 BUILD=299/.test(versionTxt) &&
  /\{ version: '1\.3\.2\.36', date: '2026-12-30', changes: \[/.test(src) &&
  /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src),
  APP_VER);
ok('E2: sw.js CACHE_NAME = mri-1.3.2.36; 1.3.2.35 rimosso; 1.3.2.36 presente; storico 1.3.2.35 conservato',
  swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.35';") &&
  !fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.35.html')) &&
  fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.36.html')) &&
  /VERSION=1\.3\.2\.35\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=298/.test(versionTxt) &&
  /\{ version: '1\.3\.2\.35', date: '2026-12-30', changes: \[/.test(src));
ok('E3: file HTML senza BOM e senza CR',
  !fs.readFileSync(HTML_PATH, 'utf8').startsWith('\uFEFF') &&
  !fs.readFileSync(HTML_PATH, 'utf8').includes('\r'));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
