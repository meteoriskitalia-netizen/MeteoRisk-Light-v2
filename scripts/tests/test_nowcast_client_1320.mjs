#!/usr/bin/env node
// TEST 1.3.2.0 — NOWCAST LATO CLIENT (N1 NEL BROWSER).
//
// Verifica:
//  - client/nowcast-core.js e client/nowcast-worker.js esistono e sono coerenti:
//    decodeRGBA (R*100/255, alpha 0 = fuori copertura), colorizeField con
//    DPC_SRI_STOPS e rampa alpha del server, geometria tile z6/crop 728x784
//    (downscale 2 -> 364x392), protocollo messaggi worker (config -> ready,
//    compute senza slot -> errore no_slot).
//  - funzioni reali estratte dall'HTML: scelta slot (API piu' recente / payload
//    server), immagine client solo per i lead 5..60 e solo con slot allineato,
//    badge («Calcolato nel browser · N1 · slot ...», «Server (fallback)»),
//    fallback su errore worker (decode_unsupported) e su copertura incompleta.
//  - statici: badge nel markup, worker URL versionato ?v=APP_VERSION, avvio
//    solo con nowcastProductOn, cancel su off/change, copia in _site/client/
//    nei 4 workflow che costruiscono _site, CACHE_NAME = mri-1.3.2.0.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';
const APP_VER = appVersion();

const require = createRequire(import.meta.url);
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
function extractFn(name) {
  const base = name.replace('()', '');
  const esc = base.replace(/[()]/g, c => '\\' + c);
  const re = new RegExp(esc + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}');
  const m = src.match(re);
  failFast(`${base}() non estratta`, !!m);
  return m[0];
}
function read(p) { return fs.readFileSync(p, 'utf8'); }

// ===========================================================================
// 1) FILE CLIENT: core + worker
// ===========================================================================
const corePath = path.join(REPO_ROOT, 'client', 'nowcast-core.js');
const workerPath = path.join(REPO_ROOT, 'client', 'nowcast-worker.js');
ok('client/nowcast-core.js esiste', fs.existsSync(corePath));
ok('client/nowcast-worker.js esiste', fs.existsSync(workerPath));
const coreSrc = read(corePath);
const workerSrc = read(workerPath);
ok('worker propaga ?v= a importScripts(nowcast-core.js)',
  /importScripts\('nowcast-core\.js' \+ _ncv\)/.test(workerSrc) &&
  /self\.location && self\.location\.search/.test(workerSrc));
ok('decode da alpha, non da DPC_TRANSPARENT_R (worker senza riferimenti; core solo commento)',
  !/DPC_TRANSPARENT_R/.test(workerSrc) &&
  coreSrc.split(/\r?\n/).filter((l) => l.includes('DPC_TRANSPARENT_R')).every((l) => /^\s*\/\//.test(l)));

// I file client sono UMD ma il package.json del repo e' "type": "module":
// per caricarli come CommonJS nel test si usa un loader con modulo proprio.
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
const WMod = loadCjs(workerPath);
ok('core: VERSION 1.1.1 (1.3.2.37: warp unico cubico + HF neutro massa + palette a fasce 0,3)', Core.VERSION === '1.1.1', Core.VERSION);
ok('core: PALETTE = 9 fasce 0,3/0,5/1/2/5/10/20/50/100 con RGB coerenti', Core.PALETTE.length === 9 &&
  Core.PALETTE.map(s => s[0]).join(',') === '0.3,0.5,1,2,5,10,20,50,100' &&
  Core.PALETTE[0][1].join(',') === '0,40,80' &&
  Core.PALETTE[1][1].join(',') === '0,55,100' &&
  Core.PALETTE[2][1].join(',') === '0,85,136' &&
  Core.PALETTE[3][1].join(',') === '0,124,180' &&
  Core.PALETTE[8][1].join(',') === '193,0,0');

// decodeRGBA: R=255 -> 100 mm/h, R=128 -> 50.196, alpha 0 = non valido
{
  const rgba = new Uint8ClampedArray(4 * 4);
  rgba[0] = 255; rgba[3] = 255;          // px0 valido 100 mm/h
  rgba[4] = 128; rgba[7] = 255;          // px1 valido ~50.2
  rgba[8] = 200; rgba[11] = 0;           // px2 R ma alpha 0 -> non valido
  rgba[12] = 0; rgba[15] = 255;          // px3 valido 0
  const d = Core.decodeRGBA(rgba, 2, 2);
  ok('decodeRGBA: R*100/255', Math.abs(d.field[0] - 100) < 1e-4 &&
    Math.abs(d.field[1] - 128 * 100 / 255) < 1e-4, String(d.field[0]) + ',' + String(d.field[1]));
  ok('decodeRGBA: alpha 0 = fuori copertura', d.valid[0] === 1 && d.valid[1] === 1 &&
    d.valid[2] === 0 && d.valid[3] === 1 && d.field[2] === 0);
}

// colorizeField 1.3.2.37: palette A FASCE + alpha a fasce del server (sotto
// 0,3 trasparente; 0,3-0,5 alpha 70; 0,5-1 alpha 165; >=1 alpha 235);
// alpha 0 se non valido.
{
  const field = new Float32Array([0.1, 0.29, 0.3, 0.49, 0.5, 2.0, 5.0, 200.0]);
  const valid = new Uint8Array([1, 1, 1, 1, 1, 1, 1, 0]);
  const rgba = Core.colorizeField(field, valid, 8, 1, {});
  ok('colorizeField: valore < 0,3 -> alpha 0 (RGB 0, niente velo)',
    rgba[3] === 0 && rgba[7] === 0 && rgba[4] === 0 && rgba[0] === 0);
  ok('colorizeField: 0,3-0,5 mm/h -> fascia 0,3 RGB (0,40,80) alpha 70',
    rgba[8] === 0 && rgba[9] === 40 && rgba[10] === 80 && rgba[11] === 70 &&
    rgba[15] === 70, [rgba[8], rgba[9], rgba[10], rgba[11]].join(','));
  ok('colorizeField: 0.5 mm/h -> fascia 0,5 RGB (0,55,100) alpha 165',
    rgba[16] === 0 && rgba[17] === 55 && rgba[18] === 100 && rgba[19] === 165,
    [rgba[16], rgba[17], rgba[18], rgba[19]].join(','));
  ok('colorizeField: 2.0 mm/h -> fascia 2 RGB (0,124,180) alpha 235 (piena)',
    rgba[20] === 0 && rgba[21] === 124 && rgba[22] === 180 && rgba[23] === 235,
    [rgba[20], rgba[21], rgba[22], rgba[23]].join(','));
  ok('colorizeField: 5 mm/h -> RGB stop 5 (0,163,224) alpha 235',
    rgba[24] === 0 && rgba[25] === 163 && rgba[26] === 224 && rgba[27] === 235,
    [rgba[24], rgba[25], rgba[26], rgba[27]].join(','));
  ok('colorizeField: non valido -> alpha 0', rgba[31] === 0);
}

// downsample2 media 2x2 su validi
{
  const f = new Float32Array([1, 3, 5, 7]);
  const v = new Uint8Array([1, 1, 1, 1]);
  const d = Core.downsample2(f, v, 2, 2);
  ok('downsample2: media 2x2 = 4', d.w === 1 && d.h === 1 && Math.abs(d.field[0] - 4) < 1e-6);
}

// worker: geometria, URL tile, elenco slot, messaggi
ok('worker: tileRange z6 bbox SRI = 4x4 (16 richieste)', (() => {
  const tr = WMod.tileRange(6, WMod.DEFAULT_CONFIG.bbox);
  return tr.nx === 4 && tr.ny === 4 && tr.xs[0] === 32 && tr.xs[3] === 35 && tr.ys[0] === 22 && tr.ys[3] === 25;
})());
ok('worker: crop footprint z6 = 728x784', (() => {
  const tr = WMod.tileRange(6, WMod.DEFAULT_CONFIG.bbox);
  const crop = WMod.cropRectFor(6, tr);
  const g = WMod.gridInfo(WMod.DEFAULT_CONFIG, tr, 1, crop);
  return g.W === 728 && g.H === 784 && g.pixel_m_mercator > 0 && g.bounds_3857[2] > g.bounds_3857[0];
})(), (() => { const tr = WMod.tileRange(6, WMod.DEFAULT_CONFIG.bbox); const g = WMod.gridInfo(WMod.DEFAULT_CONFIG, tr, 1, WMod.cropRectFor(6, tr)); return g.W + 'x' + g.H; })());
ok('worker: downscale 2 -> griglia ~4 km 364x392', (() => {
  const tr = WMod.tileRange(6, WMod.DEFAULT_CONFIG.bbox);
  const g = WMod.gridInfo(WMod.DEFAULT_CONFIG, tr, 2, WMod.cropRectFor(6, tr));
  return g.W === 364 && g.H === 392 && Math.abs(g.pixel_km - 3.7) < 0.25;
})());
ok('worker: URL tile SRI z6 nella forma attesa', (() => {
  const cfg = { tileBaseUrl: 'https://x', productDir: 'SRI', productFile: 'sri', zoom: 6 };
  return WMod.tileUrl(cfg, Date.UTC(2026, 11, 19, 19, 5), 6, 33, 22) ===
    'https://x/SRI/2026/12/19/1905/6/33/22/sri.webp';
})());
ok('worker: slotList = 6 slot da 5 min terminanti sullo slot',
  WMod.slotList(Date.UTC(2026, 11, 19, 19, 5), { frameWanted: 6, stepMin: 5 }).join(',') ===
  [Date.UTC(2026, 11, 19, 18, 40), Date.UTC(2026, 11, 19, 18, 45), Date.UTC(2026, 11, 19, 18, 50),
   Date.UTC(2026, 11, 19, 18, 55), Date.UTC(2026, 11, 19, 19, 0), Date.UTC(2026, 11, 19, 19, 5)].join(','));
ok('worker: default leads 5..60 (12) e n1 B_FAST 4/3 2 coppie cap 110 smooth 8 km',
  WMod.DEFAULT_CONFIG.leads.join(',') === '5,10,15,20,25,30,35,40,45,50,55,60' &&
  WMod.DEFAULT_CONFIG.n1.itersQ === 4 && WMod.DEFAULT_CONFIG.n1.itersH === 3 &&
  WMod.DEFAULT_CONFIG.n1.pairs === 2 && WMod.DEFAULT_CONFIG.n1.capKmh === 110 &&
  WMod.DEFAULT_CONFIG.n1.smoothKm === 8);
const workerMsg = await (async () => {
  const msgs = [];
  const prev = globalThis.postMessage;
  globalThis.postMessage = (m) => { msgs.push(m); };
  try {
    WMod.handleMessage({ type: 'config', config: { zoom: 6, downscale: 1, leads: [5, 10] } });
    WMod.handleMessage({ type: 'compute', jobId: 7 });
    await new Promise((r) => setTimeout(r, 20));
    const ready = msgs.find((m) => m.type === 'ready');
    const err = msgs.find((m) => m.type === 'error' && m.jobId === 7);
    return { ready, err };
  } finally {
    globalThis.postMessage = prev;
  }
})();
ok('worker: messaggi config/ready e compute senza slot -> errore no_slot',
  !!workerMsg.ready && workerMsg.ready.config.leads.join(',') === '5,10' &&
  !!workerMsg.err && workerMsg.err.code === 'no_slot');

// ===========================================================================
// 2) STATICI HTML
// ===========================================================================
ok('APP_VERSION = versione del file attivo (' + APP_VER + ')', new RegExp("const APP_VERSION = '" + APP_VER.replace(/\./g, '\\.') + "';").test(src));
ok('HTML: badge #nowcast-client-badge nel markup della riga slot',
  /<span id="nowcast-slot"[^>]*>slot -<\/span>\s*\n\s*<span id="nowcast-client-badge" data-state="off" style="display:none;"/.test(src));
// 1.3.2.36 - B3: badge del regime ri-ancorato accanto ai badge dello slot
ok('HTML: badge #nowcast-reanchor-badge nella riga slot e nota #nowcast-reanchor-note in legenda',
  /<span id="nowcast-client-badge"[^>]*><\/span>\s*\n\s*<span id="nowcast-reanchor-badge" data-state="standard" style="display:none;"/.test(src) &&
  /id="nowcast-reanchor-note"[^>]*>[^<]*ri-ancorato[^<]*non una previsione a 60\/90 min/.test(src));
ok('HTML: costante worker versionato client/nowcast-worker.js + ?v=APP_VERSION',
  /var NOWCAST_CLIENT_WORKER_URL = 'client\/nowcast-worker\.js';/.test(src) &&
  /new Worker\(NOWCAST_CLIENT_WORKER_URL \+ v\)/.test(src) &&
  /\?v=' \+ encodeURIComponent\(APP_VERSION\)/.test(src));
ok('HTML: 12 lead client 5..60 e NON 65..90',
  /var NOWCAST_CLIENT_LEADS = \[5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60\];/.test(src));
ok('HTML: timeout client dichiarato 30 s', /var NOWCAST_CLIENT_TIMEOUT_MS = 30000;/.test(src));
ok('HTML: slot dall\'API findLastProductByType?type=SRI', /findLastProductByType\?type=SRI/.test(src) &&
  /radar-api\.protezionecivile\.it/.test(src));
ok('HTML: nowcastApplyFrame usa nowcastClientImageFor e setBounds',
  /nowcastClientImageFor\(leads\[nowcastState\.frame\]\)/.test(src) &&
  /nowcastState\.layer\.setBounds\(ci\.bounds\)/.test(src) &&
  /nowcastState\.layer\.setBounds\(nowcastBounds\(nowcastState\.data\.grid\.bounds\)\)/.test(src));
ok('HTML: worker avviato solo con nowcastProductOn (non in nowcastBoot)',
  /nowcastShow\(true\);\s*\n\s*nowcastTimelineActivate\(\);\s*\n\s*nowcastStartAutoRefresh\(\);\s*\n\s*if \(typeof nowcastClientRefresh === 'function'\) nowcastClientRefresh\(\);/.test(src) &&
  !/function nowcastBoot\(\) \{[\s\S]*?nowcastClientRefresh/.test(src));
ok('HTML: cancel client su nowcastProductOff e nowcastProductChanged',
  /function nowcastProductOff\(\) \{[\s\S]*?nowcastClientCancel\(\)/.test(src) &&
  /function nowcastProductChanged\(\) \{[\s\S]*?nowcastClientCancel\(\)/.test(src));
ok('HTML: nowcastApplyFreshData allinea il client al payload server',
  /nowcastCloudsRefresh\(\);[\s\S]{0,400}nowcastClientOnServerData\(d\);/.test(src));
ok('HTML: fallback copertura (1.3.2.37: soglie min frame / max saltati / max errori vecchi / ultimo slot / errore ultimo frame) e lead incomplete',
  /NOWCAST_CLIENT_MIN_FRAMES = 4;/.test(src) && /NOWCAST_CLIENT_MAX_SKIPPED_FRAMES = 1;/.test(src) &&
  /NOWCAST_CLIENT_MAX_OLD_TILE_ERRORS = 2;/.test(src) && /function nowcastClientCoverageCheck\(meta, slotMs\)/.test(src) &&
  /nowcastClientCoverageCheck\(meta, slotMs\)/.test(src) && /leads_incomplete/.test(src) && /coverage_incomplete/.test(src));
ok('HTML: worker error -> fallback worker_error + terminate',
  /nowcastClientFailActive\('worker_error'/.test(src) && /w\.terminate\(\)/.test(src));
ok('HTML: mobile downscale 2', /downscale: nowcastClientMobile\(\) \? 2 : 1/.test(src));
ok('HTML: 1.3.2.10 vista manuale, niente switch automatico a +45',
  !/NC_PROB_FROM_MIN/.test(src) && !/nc-view-auto/.test(src) &&
  /var nowcastViewMode = 'intensity';/.test(src) &&
  /return \(nowcastViewMode === 'prob'\) \? 'prob' : 'intensity';/.test(src));

// ===========================================================================
// 3) FUNZIONI REALI ESTRATTE: scelta slot, immagine, badge, fallback
// ===========================================================================
const badgeEl = { textContent: '', title: '', style: {}, attrs: {},
  setAttribute(k, v) { this.attrs[k] = v; } };
let pure = '\n';
pure += 'var nowcastState = { data: null };\n';
pure += 'var nowcastClient = { worker: null, seq: 0, job: null, timer: null, results: {}, result: null, busy: false, failedSlotMs: null, lastReason: null, state: "off", lastApiSlotMs: null, lastVia: null };\n';
pure += 'var NOWCAST_CLIENT_MIN_FRAMES = 4; var NOWCAST_CLIENT_MAX_SKIPPED_FRAMES = 1; var NOWCAST_CLIENT_MAX_OLD_TILE_ERRORS = 2;\n';
for (const n of ['function nowcastClientSlotIso', 'function nowcastClientSlotLabel',
  'function nowcastClientServerSlotMs', 'function nowcastClientTargetSlot',
  'function nowcastClientImageFor', 'function nowcastClientBadgeUpdate',
  'function nowcastClientUpdateState', 'function nowcastClientFailActive',
  'function nowcastClientCoverageCheck', 'function nowcastClientOnMessage']) {
  pure += extractFn(n) + '\n';
}
let applyFrameCalls = 0;
const ctx = {
  nowcastState: { data: null },
  nowcastClient: null,
  document: { getElementById(id) { return id === 'nowcast-client-badge' ? badgeEl : null; } },
  nowcastApplyFrame() { applyFrameCalls++; },
  URL: { revokeObjectURL() {} },
  console,
};
vm.runInNewContext(pure, ctx);
const NC = ctx.nowcastClient;
const ST = ctx.nowcastState;

const SRV = Date.UTC(2026, 11, 19, 19, 5);
ST.data = { source_slot: '2026-12-19T19:05:00Z' };
ok('server slot ms = 19:05Z', ctx.nowcastClientServerSlotMs() === SRV);
ok('slot label HH:MM UTC', ctx.nowcastClientSlotLabel(SRV) === '19:05 UTC',
  ctx.nowcastClientSlotLabel(SRV));
ok('slot ISO senza millisecondi', ctx.nowcastClientSlotIso(SRV) === '2026-12-19T19:05:00Z');

ok('target slot: API piu\' recente (19:10) vince sul payload (19:05)',
  ctx.nowcastClientTargetSlot(Date.UTC(2026, 11, 19, 19, 10)) === Date.UTC(2026, 11, 19, 19, 10));
ok('target slot: API assente -> payload server',
  ctx.nowcastClientTargetSlot(null) === SRV);
ok('target slot: API piu\' vecchia del payload -> payload',
  ctx.nowcastClientTargetSlot(Date.UTC(2026, 11, 19, 19, 0)) === SRV);
ST.data = null;
ok('target slot: ne payload ne API -> arrotondato a 5 min',
  ctx.nowcastClientTargetSlot(null) % 300000 === 0);
ST.data = { source_slot: '2026-12-19T19:05:00Z' };

// 1.3.2.37 - server-first: immagine client SOLO se lo slot N1 e' piu' recente
// del payload server; con slot allineato restano i WebP del server.
NC.result = { slotMs: SRV, bounds: { tag: 'B' }, urls: { '5': 'blob:5', '60': 'blob:60' }, slotIso: '2026-12-19T19:05:00Z' };
ok('slot allineato (L == srv): immagine client null -> WebP del server per tutti i lead',
  ctx.nowcastClientImageFor({ lead: 5 }) === null && ctx.nowcastClientImageFor({ lead: 60 }) === null);
NC.result.slotMs = SRV - 300000;
ok('client piu\' vecchio (L < srv): immagine client null (server-first)',
  ctx.nowcastClientImageFor({ lead: 5 }) === null);
NC.result.slotMs = SRV + 300000;
ok('slot client piu\' recente del payload (+5 min) -> blob mostrato subito (1.3.2.37)',
  (() => {
    const r = ctx.nowcastClientImageFor({ lead: 5 });
    return r && r.url === 'blob:5' && r.bounds.tag === 'B';
  })());
ok('slot client piu\' recente: lead +60 blob client', (ctx.nowcastClientImageFor({ lead: 60 }) || {}).url === 'blob:60');
ok('lead +45 senza URL client -> null (resta server)', ctx.nowcastClientImageFor({ lead: 45 }) === null);
ok('lead +65/+70 (fuori 5..60) -> null (resta server)', ctx.nowcastClientImageFor({ lead: 65 }) === null &&
  ctx.nowcastClientImageFor({ lead: 70 }) === null);
NC.result.slotMs = SRV - 900000;
ok('risultato client piu\' vecchio del payload -> null (server-first)',
  ctx.nowcastClientImageFor({ lead: 5 }) === null);
NC.result.slotMs = SRV;

// badge
NC.result = { slotMs: SRV, slotIso: '2026-12-19T19:05:00Z', bounds: { tag: 'B' }, urls: { '5': 'blob:5' }, meta: { framesUsed: 6 } };
ctx.nowcastClientBadgeUpdate('active');
ok('badge attivo: «Calcolato nel browser · N1 · slot 19:05 UTC»',
  badgeEl.textContent === 'Calcolato nel browser \u00b7 N1 \u00b7 slot 19:05 UTC' &&
  badgeEl.style.display === 'inline-flex' && badgeEl.attrs['data-state'] === 'active',
  badgeEl.textContent);
ctx.nowcastClientBadgeUpdate('ready', SRV + 300000);
ok('badge pronto (slot da allineare)', /^N1 pronto · slot 19:10 UTC$/.test(badgeEl.textContent), badgeEl.textContent);
ctx.nowcastClientBadgeUpdate('computing');
ok('badge calcolo in corso', badgeEl.textContent === 'Calcolo nel browser (N1)\u2026', badgeEl.textContent);
ctx.nowcastClientBadgeUpdate('fallback');
ok('badge fallback: «Server (fallback)»', badgeEl.textContent === 'Server (fallback)' &&
  badgeEl.attrs['data-state'] === 'fallback', badgeEl.textContent);
ctx.nowcastClientBadgeUpdate('server');
ok('badge server (1.3.2.37): «Server · slot 19:05 UTC» con data-state server',
  badgeEl.textContent === 'Server \u00b7 slot 19:05 UTC' && badgeEl.attrs['data-state'] === 'server' &&
  /WebP 1,5 km\/px/.test(badgeEl.title), badgeEl.textContent);
ctx.nowcastClientBadgeUpdate('off');
ok('badge spento: nascosto', badgeEl.style.display === 'none' && badgeEl.textContent === '');

// updateState: active se result piu' recente del payload, computing se job,
// ready se risultato piu' recente in cache, server se allineato (1.3.2.37)
ST.data = { source_slot: '2026-12-19T19:00:00Z' };
NC.result = { slotMs: SRV, urls: {}, meta: {} };
ctx.nowcastClientUpdateState();
ok('updateState: result piu\' recente del server (19:05 > 19:00) -> badge attivo',
  NC.state === 'active' && badgeEl.attrs['data-state'] === 'active');
ST.data = { source_slot: '2026-12-19T19:05:00Z' };
ctx.nowcastClientUpdateState();
ok('updateState: server allineato al risultato N1 -> stato server (N1 non mostrato)',
  NC.state === 'server' && badgeEl.textContent === 'Server \u00b7 slot 19:05 UTC' &&
  badgeEl.attrs['data-state'] === 'server', badgeEl.textContent);
NC.result = null; NC.job = { jobId: 1, slotMs: SRV + 300000 };
ctx.nowcastClientUpdateState();
ok('updateState: job in corso -> computing', NC.state === 'computing' && badgeEl.attrs['data-state'] === 'computing');
NC.job = null; NC.results[String(SRV + 300000)] = { slotMs: SRV + 300000, urls: {}, meta: {} };
ctx.nowcastClientUpdateState();
ok('updateState: risultato piu\' recente in attesa del payload -> ready',
  NC.state === 'ready' && /^N1 pronto · slot 19:10 UTC$/.test(badgeEl.textContent), badgeEl.textContent);
NC.results = {};

// onMessage: errore worker reale (decode_unsupported) -> fallback server
applyFrameCalls = 0;
NC.job = { jobId: 4, slotMs: SRV };
ctx.nowcastClientOnMessage({ type: 'error', jobId: 4, code: 'decode_unsupported', message: 'no OffscreenCanvas' });
ok('errore worker decode_unsupported -> fallback, failedSlotMs, badge Server (fallback)',
  NC.job === null && NC.state === 'fallback' && NC.failedSlotMs === SRV &&
  NC.lastReason === 'decode_unsupported' && badgeEl.textContent === 'Server (fallback)' &&
  applyFrameCalls === 1);
// messaggio di un altro job ignorato
NC.job = { jobId: 5, slotMs: SRV };
ctx.nowcastClientOnMessage({ type: 'error', jobId: 4, code: 'decode_unsupported' });
ok('messaggio di un job precedente ignorato', NC.job && NC.job.jobId === 5);
// copertura incompleta -> fallback
NC.state = 'off'; NC.failedSlotMs = null; NC.lastReason = null;
ctx.nowcastClientOnMessage({ type: 'result', jobId: 5, slotMs: SRV,
  meta: { engine: 'client-n1', framesUsed: 4, tileStats: { framesSkipped: 2, errors: 0 } },
  grid: { W: 728, H: 784, bounds_3857: [0, 0, 1, 1] }, leads: [{ lead: 5 }] });
ok('copertura incompleta (framesSkipped>0) -> fallback coverage_incomplete',
  NC.state === 'fallback' && NC.lastReason === 'coverage_incomplete' && NC.failedSlotMs === SRV,
  String(NC.lastReason));
NC.state = 'off'; NC.failedSlotMs = null; NC.lastReason = null;
NC.job = { jobId: 6, slotMs: SRV };
ctx.nowcastClientOnMessage({ type: 'result', jobId: 6, slotMs: SRV,
  meta: { engine: 'client-n1', framesUsed: 6,
          frameSlots: [SRV - 1500000, SRV - 1200000, SRV - 900000, SRV - 600000, SRV - 300000, SRV],
          tileStats: { frames: 6, framesSkipped: 0, errors: 1, perFrame: [
            { slot: SRV - 1500000, cached: true }, { slot: SRV - 1200000, cached: true },
            { slot: SRV - 900000, cached: true }, { slot: SRV - 600000, cached: true },
            { slot: SRV - 300000, cached: true },
            { slot: SRV, ok: 11, noCoverage: 1, skippedKnown: 0, errors: 1, validPx: 500000 } ] } },
  grid: { W: 728, H: 784, bounds_3857: [0, 0, 1, 1] }, leads: [{ lead: 5 }] });
ok('copertura incompleta (errors>0 nell\'ultimo frame) -> fallback coverage_incomplete',
  NC.state === 'fallback' && NC.lastReason === 'coverage_incomplete');

// ===========================================================================
// 4) WORKFLOW: copia in _site/client/ + sw.js
// ===========================================================================
{
  // Fix race Pages 2026-12-30: le copie stanno nello script canonico; i 4
  // workflow lo invocano dentro il job serializzato pages-deploy-2.
  const bs = read(path.join(REPO_ROOT, 'scripts', 'deploy', 'build_pages_site.sh'));
  ok('script canonico: copia client/nowcast-core.js e nowcast-worker.js in _site/client/',
    /mkdir -p _site\/client/.test(bs) &&
    /cp client\/nowcast-core\.js _site\/client\/nowcast-core\.js/.test(bs) &&
    /cp client\/nowcast-worker\.js _site\/client\/nowcast-worker\.js/.test(bs));
  for (const wf of ['deploy-pages.yml', 'nowcast-frame.yml', 'radar-engine.yml', 'update-weather-data.yml']) {
    const y = read(path.join(REPO_ROOT, '.github', 'workflows', wf));
    ok(`${wf}: esegue lo script canonico di build Pages`, /bash scripts\/deploy\/build_pages_site\.sh/.test(y));
  }
}
const swSrc = read(path.join(REPO_ROOT, 'sw.js'));
ok('sw.js CACHE_NAME = mri-' + APP_VER + ' (versione client attiva)',
  swSrc.indexOf("var CACHE_NAME = 'mri-" + APP_VER + "';") >= 0);
ok('sw.js: tile SRI DPC restano coperti da RE_DPC_TILE/FRAME_CACHE (nessuna cache nuova)',
  /FRAME_TTL_MS = 30 \* 60 \* 1000/.test(swSrc) && /MAX_FRAMES_PER_FAMILY = 6/.test(swSrc));
ok('VERSION: VERSION/BUILD/APP_FILE coerenti con il file attivo',
  read(path.join(REPO_ROOT, 'VERSION')).split(/\r?\n/).slice(0, 4).join('|') ===
    'VERSION=' + APP_VER + '|BUILD=' + (read(path.join(REPO_ROOT, 'VERSION')).match(/^BUILD=(\d+)$/m) || [])[1] + '|DATE=' + (read(path.join(REPO_ROOT, 'VERSION')).match(/^DATE=(\d{4}-\d{2}-\d{2})$/m) || [])[1] + '|APP_FILE=mri-light-' + APP_VER + '.html' &&
  fs.existsSync(appPath()));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
