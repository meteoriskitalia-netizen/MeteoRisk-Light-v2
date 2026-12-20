#!/usr/bin/env node
// TEST 1.3.1.20 - PRELOAD LIMITATO ALLA RUN CORRENTE (+ LEAD ADIACENTI) e WebP run-scoped SW.
//
// Difetto coperto: il pulsante Preload caricava TUTTI i frame della timeline (85 per
// ECMWF: 49 della run corrente + 36 della coda della run precedente). Con
// fmPreloadQueue il preload copre SOLO i frame della run corrente piu' i 2 frame
// adiacenti al bordo del segmento (indice prima e indice dopo): 51 invece di 85
// (-40%). Senza timeline (fallback index.json) resta il preload di tutti i frame.
//
// Il test estrae dal file REALE le funzioni pure fmPreloadQueue e
// fmPreloadRunLastValid (insieme a fmPreloadExpectedFrames/fmPreloadFinoA/
// fmPreloadStatusText) e le esegue in vm, poi verifica il wiring nel sorgente.
//
// LIMITE DICHIARATO: test puro/statico, non un browser. La prova live (richieste
// di rete reali, 51 vs 85, cache SW) e' fatta con CDP e salvata in evidence/.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' -- ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}

// ---------- estrazione delle funzioni pure dal file reale ----------
const start = src.indexOf('function fmPreloadQueue');
const end = src.indexOf('function fmStopPreload');
failFast('blocco helper preload non trovato', start >= 0 && end > start);
const block = src.slice(start, end);
const ctx = {
  fmPad2: (n) => (n < 10 ? '0' : '') + n,
  Number, Math, Date, isFinite, isNaN,
};
vm.createContext(ctx);
vm.runInContext(block, ctx);
for (const fname of ['fmPreloadQueue', 'fmPreloadRunLastValid', 'fmPreloadExpectedFrames', 'fmPreloadFinoA', 'fmPreloadStatusText']) {
  failFast(fname + ' non definita', typeof ctx[fname] === 'function');
}
const queueOf = ctx.fmPreloadQueue;
const lastValidOf = ctx.fmPreloadRunLastValid;
const expectedOf = ctx.fmPreloadExpectedFrames;
const statusText = ctx.fmPreloadStatusText;

// ---------- layout REALI della timeline (europa/timeline.json, 2026-12-18) ----------
// ECMWF: 85 frame = 1 coda run precedente prima (idx 0), 49 run corrente (idx 1..49),
// 35 coda run precedente dopo (idx 50..84).
function ecmwfFrames() {
  const prev = '20261217T120000Z';
  const cur = '20261217T180000Z';
  const out = [];
  for (let i = 0; i < 85; i++) {
    const run = (i >= 1 && i <= 49) ? cur : prev;
    out.push({ run_id: run, valid_time: 'v' + i, file: 'f' + i + '.webp', bucket: run === cur ? 0 : 1 });
  }
  return { frames: out, cur };
}
// GFS 0.25: 206 frame = 3 coda precedente prima (idx 0..2), 54 run corrente (idx 3..56),
// 149 coda precedente dopo (idx 57..205).
function gfsFrames() {
  const prev = '20261217T180000Z';
  const cur = '20261218T000000Z';
  const out = [];
  for (let i = 0; i < 206; i++) {
    const run = (i >= 3 && i <= 56) ? cur : prev;
    out.push({ run_id: run, valid_time: 'g' + i, file: 'g' + i + '.webp', bucket: run === cur ? 0 : 1 });
  }
  return { frames: out, cur };
}

// ---------- 1) ECMWF: 51 frame invece di 85, con lead adiacenti ----------
{
  const { frames, cur } = ecmwfFrames();
  const q = queueOf(frames, cur, 1, frames.length); // fmIdx = primo frame della run corrente (idx 1)
  ok('ECMWF: preload 51 frame invece di 85 (49 run corrente + 2 lead adiacenti)', q.length === 51,
    `len=${q.length} vs timeline=${frames.length}`);
  ok('ECMWF: -40.0% di frame rispetto alla timeline intera (85 -> 51)',
    Math.round((1 - q.length / frames.length) * 1000) / 10 === 40, String(Math.round((1 - q.length / frames.length) * 1000) / 10) + '%');
  const set = new Set(q);
  ok('ECMWF: tutti e soli gli indici 0..50 sono precaricati (esclusi 51..84 = coda run precedente)',
    set.size === 51 && q.every((i) => i >= 0 && i <= 50) &&
    Array.from({ length: 34 }, (_, k) => k + 51).every((i) => !set.has(i)));
  ok('ECMWF: include il lead adiacente PRIMA del segmento (idx 0) e DOPO (idx 50)',
    set.has(0) && set.has(50));
  ok('ECMWF: ordine ciclico dal frame successivo a fmIdx (2,3,...,49,50,0,1)',
    q[0] === 2 && q[1] === 3 && q[46] === 48 && q[47] === 49 && q[48] === 50 && q[49] === 0 && q[50] === 1,
    q.slice(0, 4).join(',') + ' ... ' + q.slice(-4).join(','));
  ok('ECMWF: nessun frame della coda lunga (idx 51..84) entra nel preload',
    q.indexOf(51) < 0 && q.indexOf(84) < 0 && q.indexOf(52) < 0);
  const qLast = queueOf(frames, cur, 49, frames.length);
  ok('ECMWF: start sull\'ultimo frame della run (49) -> ordine 50,0,1,...,49 (sempre 51)',
    qLast.length === 51 && qLast[0] === 50 && qLast[1] === 0 && qLast[2] === 1 && qLast[50] === 49,
    qLast.slice(0, 4).join(','));
  const q0 = queueOf(frames, cur, 0, frames.length);
  ok('ECMWF: start su un frame della coda (0) -> sempre 51 frame, ordine da 1',
    q0.length === 51 && q0[0] === 1 && q0[q0.length - 1] === 0);
}

// ---------- 2) GFS 0.25: run parziale (54/209) -> 56 frame invece di 206 ----------
{
  const { frames, cur } = gfsFrames();
  const q = queueOf(frames, cur, 3, frames.length);
  const set = new Set(q);
  ok('GFS: preload 56 frame (54 run corrente + 2 lead adiacenti idx 2 e 57), non 206',
    q.length === 56 && set.has(2) && set.has(57) && !set.has(1) && !set.has(58),
    `len=${q.length}`);
  ok('GFS: la run parziale resta dichiarata incompleta dal denominatore expected',
    expectedOf(206, { expected_frames: 209 }) === 209 && statusText(56, 209, true, '2026-12-19T00:00Z') === '56/209 \u00b7 fino al 19/12 00:00',
    statusText(56, 209, true, '2026-12-19T00:00Z'));
}

// ---------- 3) timeline con una sola run (tutti i frame correnti) ----------
{
  const cur = '20261218T000000Z';
  const frames = Array.from({ length: 125 }, (_, i) => ({ run_id: cur, valid_time: 's' + i }));
  const q = queueOf(frames, cur, 0, frames.length);
  ok('run unica (125 frame tutti correnti): preload 125/125, ordine ciclico da 1',
    q.length === 125 && q[0] === 1 && q[124] === 0);
}

// ---------- 4) fallback: senza timeline / run sconosciuta -> tutti i frame ----------
{
  const q = queueOf([], null, 1, 5);
  ok('fallback senza timeline: tutti i frame in ordine ciclico (2,3,4,0,1)',
    JSON.stringify(q) === JSON.stringify([2, 3, 4, 0, 1]), JSON.stringify(q));
  const frames = ecmwfFrames().frames;
  ok('fallback run sconosciuta: tutti i frame (85)',
    queueOf(frames, 'RUN-CHE-NON-ESISTE', 1, 85).length === 85);
  ok('fallback currentRunId assente: tutti i frame (85)',
    queueOf(frames, null, 1, 85).length === 85);
  ok('fallback timeline vuota e totalFrames 0: coda vuota', queueOf([], null, 0, 0).length === 0);
  ok('fallback timeline definita ma run assente: tutti i frame',
    queueOf(frames, '', 1, 85).length === 85);
}

// ---------- 5) fmPreloadRunLastValid: orizzonte della RUN CORRENTE, non della coda ----------
{
  const { frames, cur } = ecmwfFrames();
  const times = frames.map((f) => f.valid_time);
  ok('lastValid con timeline: ultimo valid_time della run corrente (v49), non l\'ultimo della timeline (v84)',
    lastValidOf(times, frames, cur) === 'v49', lastValidOf(times, frames, cur));
  times[84] = '2026-12-28T12:00Z';
  ok('lastValid con timeline: ignora la coda della run precedente',
    lastValidOf(times, frames, cur) === 'v49', lastValidOf(times, frames, cur));
  ok('lastValid senza timeline (frames vuoto): ultimo frame della sequenza (times[n-1])',
    lastValidOf(['a', 'b', 'c'], [], null) === 'c');
  ok('lastValid run sconosciuta: fallback a times[n-1]',
    lastValidOf(times, frames, 'RUN-X') === '2026-12-28T12:00Z');
  ok('lastValid sequenze vuote: null', lastValidOf([], [], null) === null);
}

// ---------- 6) stato del preload con i nuovi numeri (51/49 attesi) ----------
{
  const cur = '20261217T180000Z';
  const rec = { run_id: cur, expected_frames: 49 };
  const exp = expectedOf(85, rec);
  ok('ECMWF completo: expected 49, done 51 -> "49/49 \u2713" (mai 51/49)',
    exp === 49 && statusText(51, 49, true, 'v49') === '49/49 \u2713' &&
    statusText(50, 49, false, null) === '49/49',
    statusText(51, 49, true, 'v49'));
}

// ---------- 7) wiring nel client reale ----------
ok('wiring: fmStartPreload usa fmPreloadQueue(tlFrames, currentRunId, fmIdx, n)',
  /var queue = fmPreloadQueue\(tlFrames, currentRunId, fmIdx, n\);/.test(src));
ok('wiring: state.total = queue.length (la corsa finisce sui frame della coda limitata)',
  /var state = \{ done: 0, total: queue\.length, expected: expected, lastValid: lastValid, running: 0, queue: queue \};/.test(src));
ok('wiring: lastValid da fmPreloadRunLastValid(times, tlFrames, currentRunId)',
  /var lastValid = fmPreloadRunLastValid\(times, tlFrames, currentRunId\);/.test(src));
ok('wiring: il vecchio ciclo su tutti i frame e\' rimosso',
  src.indexOf('queue.push((fmIdx + 1 + i) % n)') < 0);
ok('UI: il titolo del pulsante Preload dichiara lo scope (run corrente + lead adiacenti)',
  /id="fm-preload-btn"[^>]*title="Precarica i frame della run corrente \(\+ lead adiacenti\)"/.test(src));
ok('wiring: la corsa usa ancora state.done >= state.total e expected/lastValid',
  /var finished = state\.done >= state\.total;/.test(src) &&
  /fmPreloadStatus\(fmPreloadStatusText\(state\.done, state\.expected, finished, state\.lastValid\)\);/.test(src));

// ---------- 8) Service Worker: cache-first puro run-scoped, legacy invariato ----------
ok('SW: RE_RENDERED_WEBP_RUNSCOPED richiede /runs/<run_id>/ e .webp',
  /var RE_RENDERED_WEBP_RUNSCOPED = \/.*runs.*\\\.webp\$\/i;/.test(swSrc));
ok('SW: cacheFirstPure dichiarato e usato solo per i run-scoped (1.3.2.7: + event)',
  /function cacheFirstPure\(request, event\)/.test(swSrc) &&
  /RE_RENDERED_WEBP_RUNSCOPED\.test\(path\) \? cacheFirstPure\(request, event\) : cacheFirst\(request, event\)/.test(swSrc));
ok('SW: cacheFirstPure NON chiama fetch se la copia e\' in cache (return hit prima della fetch)',
  /function cacheFirstPure\(request, event\) \{\s*return cacheMatch\(request\)\.then\(function \(hit\) \{\s*if \(hit\) return hit;\s*var network = fetch\(request\)/.test(swSrc));
ok('SW: cacheFirst legacy mantiene il refresh in background',
  /function cacheFirst\(request, event\) \{\s*return cacheMatch\(request\)\.then\(function \(hit\) \{\s*\/\/ Aggiornamento in background/.test(swSrc));
ok('SW: indici/timeline restano network-first (unchanged)', /networkFirstIndex\(request, event\)/.test(swSrc) && /RE_INDEX_JSON\.test\(path\)/.test(swSrc));

console.log(failures === 0 ? 'PASS (0 fallimenti)' : `FAIL (${failures} fallimenti)`);
process.exit(failures === 0 ? 0 : 1);
