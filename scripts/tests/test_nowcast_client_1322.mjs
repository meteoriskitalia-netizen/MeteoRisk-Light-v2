#!/usr/bin/env node
// TEST 1.3.2.2 — NOWCAST CLIENT: fetch tile DPC ottimizzato.
// - worker: config B_FAST (4/3 iter, 2 coppie), tileBaseUrls (4 origin S3 con
//   sharding deterministico per x,y), skipTiles (4 tile 403 a z6) + learnedMissing;
//   mock fetch: 72 richieste su 6 frame con skipTiles, 16 poi 12 con apprendimento.
// - HTML: preconnect/preload, worker creato prima della fetch API, config worker
//   con tileBaseUrls/skipTiles/concurrency 24, B_FAST.
// - sw.js: CACHE_NAME = mri-APP_VER, FRAME_CACHE per i 4 host DPC (dpcTilePath).
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const APP_VER = appVersion();
const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = appHtml();
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` — ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function read(p) { return fs.readFileSync(p, 'utf8'); }

const corePath = path.join(REPO_ROOT, 'client', 'nowcast-core.js');
const workerPath = path.join(REPO_ROOT, 'client', 'nowcast-worker.js');
const swSrc = read(path.join(REPO_ROOT, 'sw.js'));

// stub createImageBitmap PRIMA del load del worker (hasCreateBitmap e' catturato al load)
globalThis.createImageBitmap = async function () { return { close() { } }; };
const cjsCache = {};
function loadCjs(file) {
  const abs = path.resolve(file);
  if (cjsCache[abs]) return cjsCache[abs].exports;
  const m = { exports: {} };
  cjsCache[abs] = m;
  const req = (p) => {
    if (p === './nowcast-core.js' || p === 'nowcast-core.js') return loadCjs(corePath);
    throw new Error('require non previsto nel test: ' + p);
  };
  const fn = new Function('module', 'exports', 'require', '__dirname', '__filename', fs.readFileSync(abs, 'utf8'));
  fn(m, m.exports, req, path.dirname(abs), abs);
  return m.exports;
}
const Core = loadCjs(corePath);
const W = loadCjs(workerPath);
ok('core: VERSION 1.1.1 (1.3.2.39: warp unico cubico + HF neutro massa + palette a fasce 0,3)', Core.VERSION === '1.1.1');

// ===========================================================================
// 1) WORKER: config B_FAST + geometria/origin
// ===========================================================================
ok('worker: default n1 = B_FAST (4/3 iter, 2 coppie, box, cap 110, smooth 8 km)',
  W.DEFAULT_CONFIG.n1.itersQ === 4 && W.DEFAULT_CONFIG.n1.itersH === 3 &&
  W.DEFAULT_CONFIG.n1.pairs === 2 && W.DEFAULT_CONFIG.n1.blurMethod === 'box' &&
  W.DEFAULT_CONFIG.n1.capKmh === 110 && W.DEFAULT_CONFIG.n1.smoothKm === 8 &&
  W.DEFAULT_CONFIG.n1.persistenceFallback === true);
ok('worker: default tileBaseUrls null, skipTiles [], concurrency 8',
  W.DEFAULT_CONFIG.tileBaseUrls === null && Array.isArray(W.DEFAULT_CONFIG.skipTiles) &&
  W.DEFAULT_CONFIG.skipTiles.length === 0 && W.DEFAULT_CONFIG.concurrency === 8);
ok('worker: tileUrl invariato per test/retrocompatibilita\'', (() => {
  const cfg = { tileBaseUrl: 'https://x', productDir: 'SRI', productFile: 'sri', zoom: 6 };
  return W.tileUrl(cfg, Date.UTC(2026, 11, 19, 19, 5), 6, 33, 22) ===
    'https://x/SRI/2026/12/19/1905/6/33/22/sri.webp';
})());

const CANON = 'https://s3-prod-dpc-radar-webp-cache.s3.eu-south-1.amazonaws.com';
const ORIGINS = [
  CANON,
  'https://s3.eu-south-1.amazonaws.com/s3-prod-dpc-radar-webp-cache',
  'https://s3.dualstack.eu-south-1.amazonaws.com/s3-prod-dpc-radar-webp-cache',
  'https://s3-prod-dpc-radar-webp-cache.s3.dualstack.eu-south-1.amazonaws.com'
];
const SKIP = ['32,24', '32,25', '33,25', '35,22'];
const S = Date.UTC(2026, 11, 19, 21, 30);
const cfg4 = { tileBaseUrl: CANON, tileBaseUrls: ORIGINS, productDir: 'SRI', productFile: 'sri', zoom: 6 };
ok('worker: tileBaseList usa tileBaseUrls se presente, altrimenti [tileBaseUrl]',
  W.tileBaseList(cfg4).length === 4 && W.tileBaseList({ tileBaseUrl: 'https://y' })[0] === 'https://y');
ok('worker: tileUrlFor deterministico per (x,y) e path-style corretto', (() => {
  const a = W.tileUrlFor(cfg4, ORIGINS, S, 6, 33, 22);
  const b = W.tileUrlFor(cfg4, ORIGINS, S, 6, 33, 22);
  const c = W.tileUrlFor(cfg4, ORIGINS, S, 6, 32, 22);
  return a === b &&
    a === 'https://s3.eu-south-1.amazonaws.com/s3-prod-dpc-radar-webp-cache/SRI/2026/12/19/2130/6/33/22/sri.webp' &&
    c === CANON + '/SRI/2026/12/19/2130/6/32/22/sri.webp';
})());
ok('worker: i 12 tile utili z6 coprono tutti e 4 gli origin (sharding bilanciato 2/3/4/3)', (() => {
  const tr = W.tileRange(6, W.DEFAULT_CONFIG.bbox);
  const skip = new Set(SKIP);
  const counts = [0, 0, 0, 0];
  let total = 0;
  for (let iy = 0; iy < tr.ny; iy++) for (let ix = 0; ix < tr.nx; ix++) {
    const x = tr.xs[ix], y = tr.ys[iy];
    if (skip.has(x + ',' + y)) continue;
    total++;
    const u = W.tileUrlFor(cfg4, ORIGINS, S, 6, x, y);
    const i = ORIGINS.findIndex(o => u.indexOf(o + '/') === 0);
    if (i < 0) return false;
    counts[i]++;
  }
  return total === 12 && counts.every(c => c >= 2) &&
    counts.join(',') === '2,3,4,3';
})());
ok('worker: geometria invariata (crop 728x784, downscale 2 -> 364x392, skip 4 tile)',
  (() => {
    const tr = W.tileRange(6, W.DEFAULT_CONFIG.bbox);
    const g = W.gridInfo(W.DEFAULT_CONFIG, tr, 1, W.cropRectFor(6, tr));
    const g2 = W.gridInfo(W.DEFAULT_CONFIG, tr, 2, W.cropRectFor(6, tr));
    return g.W === 728 && g.H === 784 && g2.W === 364 && g2.H === 392 && SKIP.length === 4;
  })());

// ===========================================================================
// 2) WORKER fetchSlots con fetch mockato: skipTiles e learnedMissing
// ===========================================================================
const realFetch = globalThis.fetch;
function mockFetch(missingSet) {
  const calls = [];
  const fn = async (url, opts) => {
    calls.push(url);
    const m = /\/6\/(\d+)\/(\d+)\/sri\.webp$/.exec(url);
    const key = m ? (m[1] + ',' + m[2]) : '';
    if (missingSet && missingSet.has(key)) return { status: 403, ok: false };
    return { status: 200, ok: true, blob: async () => ({ size: 100 }) };
  };
  fn.calls = calls;
  return fn;
}
const tr6 = W.tileRange(6, W.DEFAULT_CONFIG.bbox);
const slot1 = S, slot2 = S + 300000;
// (a) skipTiles noti: 12 richieste/frame, 4 saltate, 0 403, 4 origin usati
{
  W._setConfig({ zoom: 6, downscale: 1, cropToProduct: true, concurrency: 24,
    tileBaseUrls: ORIGINS, skipTiles: SKIP, fetchRetries: 0, fetchTimeoutMs: 5000 });
  W._state.learnedMissing = {};
  const mf = mockFetch(null);
  globalThis.fetch = mf;
  const r = await W._fetchTileFrame(W._state.cfg, tr6, slot1, { cancelled: false });
  ok('skipTiles: 12 richieste (non 16), 4 saltate, 12 ok, 0 errori/403',
    r.stats.requests === 12 && r.stats.skipped === 4 && r.stats.ok === 12 &&
    r.stats.noCoverage === 0 && r.stats.errors === 0 && r.decoded.length === 12,
    JSON.stringify({ req: r.stats.requests, skip: r.stats.skipped, ok: r.stats.ok, err: r.stats.errors }));
  ok('skipTiles: nessuna richiesta per i 4 tile 403, 4 origin distinti',
    mf.calls.length === 12 && mf.calls.every(u => !/\/(32\/24|32\/25|33\/25|35\/22)\/sri\.webp$/.test(u)) &&
    new Set(mf.calls.map(u => ORIGINS.findIndex(o => u.indexOf(o + '/') === 0))).size === 4);
}
// (b) apprendimento dinamico: primo frame 16 richieste (4 403), secondo 12 (4 saltate)
{
  W._setConfig({ zoom: 6, downscale: 1, cropToProduct: true, concurrency: 24,
    tileBaseUrls: ORIGINS, skipTiles: [], fetchRetries: 0, fetchTimeoutMs: 5000 });
  W._state.learnedMissing = {};
  const mf = mockFetch(new Set(SKIP));
  globalThis.fetch = mf;
  const r1 = await W._fetchTileFrame(W._state.cfg, tr6, slot1, { cancelled: false });
  const r2 = await W._fetchTileFrame(W._state.cfg, tr6, slot2, { cancelled: false });
  ok('learnedMissing: frame 1 = 16 richieste (4 403), frame 2 = 12 richieste (4 saltate)',
    r1.stats.requests === 16 && r1.stats.noCoverage === 4 && r1.stats.skipped === 0 &&
    r2.stats.requests === 12 && r2.stats.skipped === 4 && r2.stats.noCoverage === 0 &&
    mf.calls.length === 28,
    JSON.stringify({ f1: r1.stats.requests + '/' + r1.stats.noCoverage, f2: r2.stats.requests + '/' + r2.stats.skipped, calls: mf.calls.length }));
  ok('learnedMissing: le 12 richieste del frame 2 non includono i 4 tile 403',
    mf.calls.slice(16).every(u => !/\/(32\/24|32\/25|33\/25|35\/22)\/sri\.webp$/.test(u)));
}
globalThis.fetch = realFetch;

// ===========================================================================
// 3) HTML: preconnect/preload, worker prima dell'API, config B_FAST e fetch
// ===========================================================================
ok('APP_VERSION = versione attiva (' + APP_VER + ')', new RegExp("const APP_VERSION = '" + APP_VER.replace(/\./g, '\\.') + "';").test(src));
ok('HTML head: preconnect API DPC e S3 canonico + dns-prefetch dualstack',
  /<link rel="preconnect" href="https:\/\/radar-api\.protezionecivile\.it" crossorigin="anonymous">/.test(src) &&
  /<link rel="preconnect" href="https:\/\/s3-prod-dpc-radar-webp-cache\.s3\.eu-south-1\.amazonaws\.com" crossorigin="anonymous">/.test(src) &&
  /<link rel="dns-prefetch" href="https:\/\/s3\.eu-south-1\.amazonaws\.com">/.test(src) &&
  /<link rel="dns-prefetch" href="https:\/\/s3-prod-dpc-radar-webp-cache\.s3\.dualstack\.eu-south-1\.amazonaws\.com">/.test(src));
ok('HTML: NOWCAST_CLIENT_TILE_ORIGINS = 4 origin S3 equivalenti',
  /var NOWCAST_CLIENT_TILE_ORIGINS = \[[\s\S]*?s3-prod-dpc-radar-webp-cache\.s3\.eu-south-1\.amazonaws\.com[\s\S]*?s3\.eu-south-1\.amazonaws\.com\/s3-prod-dpc-radar-webp-cache[\s\S]*?s3\.dualstack\.eu-south-1\.amazonaws\.com\/s3-prod-dpc-radar-webp-cache[\s\S]*?s3-prod-dpc-radar-webp-cache\.s3\.dualstack\.eu-south-1\.amazonaws\.com[\s\S]*?\];/.test(src) &&
  (src.match(/var NOWCAST_CLIENT_TILE_ORIGINS = \[([\s\S]*?)\];/) || ['', ''])[1].split(',').filter(x => /https:/.test(x)).length === 4);
ok('HTML: NOWCAST_CLIENT_SKIP_TILES per zoom (4 tile 403 z6 + 17 z7, chiave z:x,y) e CONCURRENCY 24',
  /var NOWCAST_CLIENT_SKIP_TILES = \['6:32,24', '6:32,25', '6:33,25', '6:35,22',/.test(src) &&
  /'7:65,44', '7:70,44', '7:71,44'/.test(src) &&
  /'7:71,50'\];/.test(src) &&
  (src.match(/var NOWCAST_CLIENT_SKIP_TILES = \[([\s\S]*?)\];/) || ['', ''])[1].split("'").filter((x, i) => i % 2 === 1).length === 21 &&
  /var NOWCAST_CLIENT_CONCURRENCY = 24;/.test(src));
ok('HTML: config worker B_FAST 4/3 iter 2 coppie + hfRestore/firstLeadObserved + zoom 7 (non piu\' 8/5 3)',
  /n1: \{ itersQ: 4, itersH: 3, pairs: 2, blurMethod: 'box', smoothKm: 8, capKmh: 110, persistenceFallback: true,/.test(src) &&
  /hfRestore: true, hfSigmaPx: 4\.0, hfLevel: 0\.70, hfGrowth: 0\.20, firstLeadObserved: true \}/.test(src) &&
  /zoom: 7,\s*\n\s*downscale: nowcastClientMobile\(\) \? 2 : 1,/.test(src) &&
  !/n1: \{ itersQ: 8, itersH: 5, pairs: 3/.test(src));
ok('HTML: worker config passa tileBaseUrls, skipTiles, concurrency 24',
  /tileBaseUrls: NOWCAST_CLIENT_TILE_ORIGINS\.slice\(\),\s*\n\s*skipTiles: NOWCAST_CLIENT_SKIP_TILES\.slice\(\),\s*\n\s*concurrency: NOWCAST_CLIENT_CONCURRENCY,/.test(src));
ok('HTML: nowcastClientPreconnect in nowcastProductOn; preload N1 lazy; 1.3.2.39 F4 nowcastClientRefresh = SOLO server (nessun worker/job N1)',
  /function nowcastProductOn\(\) \{[\s\S]*?nowcastClientPreconnect\(\)[\s\S]*?nowcastClientPreloadAssets\(\)[\s\S]*?nowcastLoad/.test(src) &&
  /function nowcastClientRefresh\(force\) \{[\s\S]*?var srvOnly = nowcastClientServerSlotMs\(\);[\s\S]*?nowcastClient\.state = 'server';[\s\S]*?\n        return;\n    \}/.test(src) &&
  !/function nowcastClientRefresh\(force\) \{[\s\S]*?nowcastClientStartJob\(slotMs\);[\s\S]*?\n    \}/.test(src) &&
  !/function nowcastBoot\(\) \{\s*\n\s*if \(typeof nowcastClientPreloadAssets === 'function'\) nowcastClientPreloadAssets\(\);/.test(src));
ok('HTML: nowcastClientPreloadAssets preload as=script di worker e core con ?v=APP_VERSION',
  /function nowcastClientPreloadAssets\(\) \{[\s\S]*?var urls = \[NOWCAST_CLIENT_WORKER_URL \+ v, 'client\/nowcast-core\.js' \+ v\];[\s\S]*?l\.rel = 'preload'; l\.as = 'script'; l\.href = urls\[i\];/.test(src));
ok('HTML: nowcastClientPreconnect crea link preconnect crossorigin per i 4 origin + API',
  /function nowcastClientPreconnect\(\) \{[\s\S]*?NOWCAST_CLIENT_TILE_ORIGINS\.concat\(\[NOWCAST_CLIENT_SLOT_API\]\)[\s\S]*?l\.rel = 'preconnect'; l\.href = origin; l\.crossOrigin = 'anonymous';/.test(src));
ok('HTML: fallback silenzioso, timeout 30 s e badge invariati (1.3.2.39: soglie coperte da nowcastClientCoverageCheck)',
  /var NOWCAST_CLIENT_TIMEOUT_MS = 30000;/.test(src) &&
  /txt = 'Server \(fallback\)';/.test(src) &&
  /NOWCAST_CLIENT_MIN_FRAMES = 4;/.test(src) && /NOWCAST_CLIENT_MAX_SKIPPED_FRAMES = 1;/.test(src) &&
  /NOWCAST_CLIENT_MAX_OLD_TILE_ERRORS = 2;/.test(src) && /function nowcastClientCoverageCheck\(meta, slotMs\)/.test(src));
// 1.3.2.38 - B3: i lead client 35..60 sono ri-ancorati allo slot client, non cambiano worker/core
ok('HTML: nowcastClientLeads marca i lead >30 ri-ancorati (ancora slot client / server)',
  /function nowcastClientLeads\(baseLeads\) \{[\s\S]*?reanchored: lead > win,[\s\S]*?anchored_at: lead > win \? \(res\.slotIso \|\| nowcastClientSlotIso\(L\)\) : null/.test(src) &&
  /serverLead: b\.lead, reanchored: true,\s*\n\s*anchored_at: srvIso \|\| nowcastClientSlotIso\(L\)/.test(src));

// ===========================================================================
// 4) SW: CACHE_NAME + FRAME_CACHE multi-origin DPC (dpcTilePath)
// ===========================================================================
ok('sw.js CACHE_NAME = mri-' + APP_VER, swSrc.indexOf("var CACHE_NAME = 'mri-" + APP_VER + "';") >= 0);
const dpcMatch = swSrc.match(/var DPC_BUCKET = [\s\S]*?function dpcTilePath\(host, path\) \{[\s\S]*?\n\}/);
failFast('blocco dpcTilePath non trovato in sw.js', !!dpcMatch);
const dctx = { out: null };
vm.runInNewContext(dpcMatch[0] + '\nout = { dpcTilePath: dpcTilePath, RE_DPC_TILE: RE_DPC_TILE };', dctx);
const dtp = dctx.out;
ok('sw.js: DPC_HOSTS ha i 4 host SRI (virtual-hosted, path-style, dualstack)',
  /'s3-prod-dpc-radar-webp-cache\.s3\.eu-south-1\.amazonaws\.com': true/.test(swSrc) &&
  /'s3-prod-dpc-radar-webp-cache\.s3\.dualstack\.eu-south-1\.amazonaws\.com': true/.test(swSrc) &&
  /'s3\.eu-south-1\.amazonaws\.com': true/.test(swSrc) &&
  /'s3\.dualstack\.eu-south-1\.amazonaws\.com': true/.test(swSrc));
const p0 = '/SRI/2026/12/19/2130/6/32/22/sri.webp';
ok('sw.js dpcTilePath: virtual-hosted path intatto, path-style normalizzato, host ignoto null',
  dtp.dpcTilePath('s3-prod-dpc-radar-webp-cache.s3.eu-south-1.amazonaws.com', p0) === p0 &&
  dtp.dpcTilePath('s3-prod-dpc-radar-webp-cache.s3.dualstack.eu-south-1.amazonaws.com', p0) === p0 &&
  dtp.dpcTilePath('s3.eu-south-1.amazonaws.com', '/s3-prod-dpc-radar-webp-cache' + p0) === p0 &&
  dtp.dpcTilePath('s3.dualstack.eu-south-1.amazonaws.com', '/s3-prod-dpc-radar-webp-cache' + p0) === p0 &&
  dtp.dpcTilePath('evil.example.com', p0) === null &&
  dtp.dpcTilePath('s3.eu-south-1.amazonaws.com', '/altro/SRI/x.webp') === null &&
  dtp.RE_DPC_TILE.test(p0));
ok('sw.js: isTileOrFrameUrl, frameInfo e fetch handler usano dpcTilePath',
  /var dpcP = dpcTilePath\(host, path\);\s*\n\s*if \(dpcP !== null && RE_DPC_TILE\.test\(dpcP\)\) return true;/.test(swSrc) &&
  /var dpcFrame = dpcTilePath\(host, path\);\s*\n\s*if \(dpcFrame !== null\) \{\s*\n\s*m = RE_DPC_TILE\.exec\(dpcFrame\);/.test(swSrc) &&
  /var dpcFetch = dpcTilePath\(hostOf\(url\), path\);\s*\n\s*if \(dpcFetch !== null && RE_DPC_TILE\.test\(dpcFetch\)\) \{ event\.respondWith\(frameCacheFirst\(request\)\); return; \}/.test(swSrc));
ok('sw.js: FRAME_TTL_MS 30 min, MAX_FRAMES_PER_FAMILY 6 invariati',
  /FRAME_TTL_MS = 30 \* 60 \* 1000/.test(swSrc) && /MAX_FRAMES_PER_FAMILY = 6/.test(swSrc));
ok('VERSION: VERSION/BUILD/APP_FILE coerenti con il file attivo',
  read(path.join(REPO_ROOT, 'VERSION')).split(/\r?\n/).slice(0, 4).join('|') ===
    'VERSION=' + APP_VER + '|BUILD=' + (read(path.join(REPO_ROOT, 'VERSION')).match(/^BUILD=(\d+)$/m) || [])[1] + '|DATE=' + (read(path.join(REPO_ROOT, 'VERSION')).match(/^DATE=(\d{4}-\d{2}-\d{2})$/m) || [])[1] + '|APP_FILE=mri-light-' + APP_VER + '.html' &&
  fs.existsSync(appPath()));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
