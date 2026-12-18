#!/usr/bin/env node
// TEST 1.3.1.5 - STATO DEL PRELOAD: ATTESI DELLA RUN, NON FRAME PRESENTI.
//
// Difetto coperto: fmStartPreload usava n = times.length come denominatore e
// fmPreloadAdvance chiudeva con "n/n ✓". Con una run parziale (GFS 143 frame su
// expected_frames=209) il preload dichiarava completo un set incompleto.
//
// Il test estrae dal file REALE le tre funzioni pure del client
// (fmPreloadExpectedFrames / fmPreloadFinoA / fmPreloadStatusText) e le esegue
// in un contesto vm con fmPad2. Poi verifica:
//   - GFS 143/209: denominatore 209, nessun ✓, " · fino al 19/12 00:00";
//   - ECMWF 85/85: "85/85 ✓";
//   - coda di run precedente (86 frame reali, expected 85): "85/85 ✓", mai 86/85;
//   - expected_frames assente: fallback dichiarato a n -> "n/n ✓";
//   - il wiring usa expected e lastValid (guardie sul sorgente);
//   - le invarianti del preload restano 4 / 6 / 8.
//
// LIMITE DICHIARATO: e' un test statico/puro, non un browser. La prova reale
// (WebP caricati, ✓ mostrato) e' fatta con CDP su GFS e ECMWF e salvata in
// evidence/.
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
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}

// ---------- estrazione delle funzioni pure dal file reale ----------
const start = src.indexOf('function fmPreloadExpectedFrames');
const end = src.indexOf('function fmStopPreload');
failFast('blocco helper preload non trovato', start >= 0 && end > start);
const block = src.slice(start, end);
const ctx = {
  fmPad2: (n) => (n < 10 ? '0' : '') + n,
  Number, Math, Date, isFinite, isNaN,
};
vm.createContext(ctx);
vm.runInContext(block, ctx);
failFast('fmPreloadExpectedFrames non definita',
  typeof ctx.fmPreloadExpectedFrames === 'function');
failFast('fmPreloadFinoA non definita', typeof ctx.fmPreloadFinoA === 'function');
failFast('fmPreloadStatusText non definita', typeof ctx.fmPreloadStatusText === 'function');

const expectedOf = ctx.fmPreloadExpectedFrames;
const finoA = ctx.fmPreloadFinoA;
const statusText = ctx.fmPreloadStatusText;

// Date di prova coerenti con i dati reali del 2026-12-11.
const GFS_LAST = '2026-12-19T00:00Z';   // 143esimo frame reale GFS 0.25
const GFS = { run_id: '20261211T060000Z', expected_frames: 209, frames: 143, completed: false };
const ECMWF = { run_id: '20261211T000000Z', expected_frames: 85, frames: 85, completed: true };

// ---------- 1) GFS: run parziale 143/209 ----------
const gfsExpected = expectedOf(143, GFS);
ok('GFS: expected_frames letto dalla run (209)', gfsExpected === 209, String(gfsExpected));
ok("GFS: stato iniziale '0/209'", statusText(0, gfsExpected, false, null) === '0/209',
  statusText(0, gfsExpected, false, null));
ok("GFS: avanzamento '71/209'", statusText(71, gfsExpected, false, null) === '71/209',
  statusText(71, gfsExpected, false, null));
const gfsDone = statusText(143, gfsExpected, true, GFS_LAST);
ok("GFS: fine corsa '143/209 · fino al 19/12 00:00' (senza ✓)",
  gfsDone === '143/209 · fino al 19/12 00:00' && gfsDone.indexOf('✓') < 0, gfsDone);

// ---------- 2) ECMWF: run completa 85/85 ----------
const ecmwfExpected = expectedOf(85, ECMWF);
ok('ECMWF: expected_frames = 85', ecmwfExpected === 85, String(ecmwfExpected));
ok("ECMWF: fine corsa '85/85 ✓'",
  statusText(85, ecmwfExpected, true, '2026-12-26T00:00Z') === '85/85 ✓',
  statusText(85, ecmwfExpected, true, '2026-12-26T00:00Z'));

// ---------- 3) coda di run precedente: 86 frame reali, 85 attesi ----------
// La timeline ECMWF del 2026-12-11 contiene 85 frame della run corrente + 1
// frame (21:00Z) della run precedente. Il numeratore NON deve diventare 86.
ok("coda run precedente: '85/85 ✓', mai '86/85'",
  statusText(86, 85, true, '2026-12-26T00:00Z') === '85/85 ✓' &&
  statusText(86, 85, false, null) === '85/85',
  statusText(86, 85, true, '2026-12-26T00:00Z'));

// ---------- 4) expected_frames assente: fallback dichiarato a n ----------
ok('fallback: run senza expected_frames -> n (95)', expectedOf(95, {}) === 95,
  String(expectedOf(95, {})));
ok('fallback: nessuna run -> n (95)', expectedOf(95, null) === 95, String(expectedOf(95, null)));
ok("fallback: fine corsa '95/95 ✓'",
  statusText(95, 95, true, '2026-12-19T00:00Z') === '95/95 ✓',
  statusText(95, 95, true, '2026-12-19T00:00Z'));

// ---------- 5) ultimo valid_time reale e formattazione ----------
ok('fmPreloadFinoA: 2026-12-19T00:00Z -> " · fino al 19/12 00:00"',
  finoA('2026-12-19T00:00Z') === ' · fino al 19/12 00:00', finoA('2026-12-19T00:00Z'));
ok('fmPreloadFinoA: data assente o invalida -> stringa vuota',
  finoA(null) === '' && finoA('non-una-data') === '', JSON.stringify([finoA(null), finoA('non-una-data')]));

// ---------- 6) guardie sul wiring: il sorgente usa expected e lastValid ----------
ok('wiring: expected calcolato da fmPreloadExpectedFrames(n, runRecord)',
  /var expected = fmPreloadExpectedFrames\(n, runRecord\);/.test(src));
ok('wiring: stato iniziale su expected',
  /fmPreloadStatus\('0\/' \+ expected\);/.test(src));
// 1.3.1.20: preload limitato alla run corrente + lead adiacenti (fmPreloadQueue) e
// lastValid = ultimo frame della run corrente (fmPreloadRunLastValid), non times[n-1].
ok('wiring: lastValid da fmPreloadRunLastValid(times, tlFrames, currentRunId)',
  /var lastValid = fmPreloadRunLastValid\(times, tlFrames, currentRunId\);/.test(src));
ok('wiring: queue da fmPreloadQueue(tlFrames, currentRunId, fmIdx, n)',
  /var queue = fmPreloadQueue\(tlFrames, currentRunId, fmIdx, n\);/.test(src));
ok('wiring: state porta expected e lastValid con total = queue.length',
  /var state = \{ done: 0, total: queue\.length, expected: expected, lastValid: lastValid, running: 0, queue: queue \};/.test(src));
ok('wiring: fmPreloadQueue e fmPreloadRunLastValid definite nel client',
  /function fmPreloadQueue\(frames, currentRunId, startIdx, totalFrames\)/.test(src) &&
  /function fmPreloadRunLastValid\(times, frames, currentRunId\)/.test(src));
ok('regressione 1.3.1.20: il preload non usa piu\' il ciclo su tutti i frame (queue.push)',
  src.indexOf('queue.push((fmIdx + 1 + i) % n)') < 0);
ok('wiring: la chiusura usa fmPreloadStatusText(done, expected, finished, lastValid)',
  /fmPreloadStatus\(fmPreloadStatusText\(state\.done, state\.expected, finished, state\.lastValid\)\);/.test(src));
ok('wiring: la corsa finisce su state.total (frame reali)',
  /var finished = state\.done >= state\.total;/.test(src));
ok('regressione: il vecchio denominatore n non e\' piu\' usato per lo stato',
  src.indexOf("fmPreloadStatus('0/' + n)") < 0 &&
  src.indexOf("state.done + '/' + state.total") < 0 &&
  src.indexOf("state.total + '/' + state.total + ' ✓'") < 0);

// ---------- 7) invarianti del preload non toccate ----------
ok('invariante: FM_PRELOAD_CONCURRENCY = 4', /var FM_PRELOAD_CONCURRENCY = 4;/.test(src));
ok('invariante: FM_WEBP_DECODE_CACHE_LIMIT = 6', /var FM_WEBP_DECODE_CACHE_LIMIT = 6;/.test(src));
ok('invariante: FM_FRAME_SKIP_MAX = 8', /var FM_FRAME_SKIP_MAX = 8;/.test(src));

console.log(failures === 0 ? 'PASS (0 fallimenti)' : `FAIL (${failures} fallimenti)`);
process.exit(failures === 0 ? 0 : 1);
