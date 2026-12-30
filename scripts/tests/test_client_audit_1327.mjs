#!/usr/bin/env node
// TEST 1.3.2.7 — FIX CLIENT (fronte A audit 20/12/2026).
// Copre: refresh centraline con tempo simulato (TTL reale in stationsLoad),
// Doppler messaggio visibile, slot nowcast UTC, lead client senza «ufficiale»,
// chiusura LIVE (reset supercells/celle/timer), AFA con liveRadarFrames,
// neve stimata con pixel senza Tw, Leaflet locale + SW, note background nowcast,
// badge/aria/mobile/DPC/URL relativi/race. Include test VM sulle funzioni pure.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const HTML = appPath();
const src = appHtml();
const APP_VER = appVersion();
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const versionSrc = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' -- ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error('FATAL: ' + label); process.exit(1); }
}
function extractFn(name, source = src) {
  const esc = name.replace(/[()]/g, (c) => '\\' + c);
  const re = new RegExp('(?:async\\s+)?function\\s+' + esc + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}');
  const m = source.match(re);
  failFast(name + '() non estratta', !!m);
  return m[0];
}

// ===========================================================================
// 1) STATICI — presenze e assenze dei fix
// ===========================================================================
ok('A1: versione attiva = ' + APP_VER + ', APP_VERSION/APP_FILE coerenti',
  // 1.3.2.8 - versione attesa = APP_FILE di VERSION, non piu' il letterale 1.3.2.7
  new RegExp("const APP_VERSION = '" + APP_VER.replace(/\./g, '\\.') + "';").test(src) &&
  versionSrc.split(/\r?\n/)[3] === 'APP_FILE=' + path.basename(HTML) &&
  /^BUILD=\d+$/m.test(versionSrc));
ok('A2: favicon <link rel="icon"> verso icona locale (niente 404 /favicon.ico)',
  /<link rel="icon" type="image\/png" href="icons\/icon-192\.png">/.test(src));
ok('A3: Leaflet locale prima, fallback CDN solo se manca; CSS/JS locali esistono e il CSS e\' self-contained',
  /__leafletCss\.href = 'data\/geography\/leaflet\/leaflet\.css'/.test(src) &&
  /document\.write\('<script src="data\/geography\/leaflet\/leaflet\.js">/.test(src) &&
  /unpkg\.com\/leaflet@1\.9\.4\/dist\/leaflet\.js/.test(src) &&
  fs.existsSync(path.join(REPO_ROOT, 'data/geography/leaflet/leaflet.js')) &&
  fs.existsSync(path.join(REPO_ROOT, 'data/geography/leaflet/leaflet.css')) &&
  !/url\(images\//.test(fs.readFileSync(path.join(REPO_ROOT, 'data/geography/leaflet/leaflet.css'), 'utf8')) &&
  /data:image\/png;base64,/.test(fs.readFileSync(path.join(REPO_ROOT, 'data/geography/leaflet/leaflet.css'), 'utf8')));
ok('A4: sw.js CACHE_NAME = mri-' + APP_VER + ', precache Leaflet locale+CDN, cache-first e waitUntil',
  swSrc.includes("var CACHE_NAME = 'mri-" + APP_VER + "';") &&
  /var LEAFLET_LOCAL_PATHS = \['data\/geography\/leaflet\/leaflet\.css', 'data\/geography\/leaflet\/leaflet\.js'\];/.test(swSrc) &&
  /var LEAFLET_CDN_URLS = \[/.test(swSrc) &&
  /isLeafletAsset\(url\)\) \{ event\.respondWith\(cacheFirstPure\(request, event\)\); return; \}/.test(swSrc) &&
  /function cacheFirstPure\(request, event\)/.test(swSrc) &&
  /waitInBackground\(event, network\)/.test(swSrc) &&
  /waitInBackground\(event, refresh\)/.test(swSrc));
ok('A5: code morto toggleLightning rimosso; HYDRO_URL e STATIONS_INDEX_URL relativi',
  !/function toggleLightning\(\)/.test(src) &&
  /var HYDRO_URL = 'data\/hydro\/criticality\.json';/.test(src) &&
  /var STATIONS_INDEX_URL = 'data\/stations\/index\.json';/.test(src));
ok('A6: DPC usa fmtHydroTimeUtc (HH:MM UTC) e non stampa piu\' l\'ISO grezzo + UTC',
  /function fmtHydroTimeUtc\(v\)/.test(src) &&
  /aggiornato ' \+ fmtHydroTimeUtc\(st\.doc\.generated_at\)/.test(src) &&
  !/st\.doc\.generated_at \|\| 'n\/d'\) \+\s*\n\s*' UTC/.test(src) &&
  /<link rel="icon"/.test(src));
ok('A7: testi LIVE aggiornati (sottotitolo toggle, riferimenti index.json fallback latest.json, versioni fonti)',
  /toggle: Struttura convettiva, celle tracciate, centraline, campo centraline, raffiche forti, pioggia intensa, grandine, neve stimata\/METAR, AFA, area Doppler/.test(src) &&
  /data\/stations\/index\.json<\/b> \(fallback <b>data\/stations\/latest\.json<\/b>\)/.test(src) &&
  /index\.json \(fallback latest\.json\) \(wind_gust_10m, obs_time\)/.test(src) &&
  !/logica aggiornata in 1\.2\.4\.95/.test(src) && !/\(1\.2\.4\.94\)/.test(src));
ok('A8: CSS mobile: .day-btn min-height 32px e #product-status su riga propria (wrap)',
  /\.day-btn \{[^}]*min-height: 32px;/.test(src) &&
  /\.day-btn \{ flex: 1; text-align: center; min-height: 32px;/.test(src) &&
  /#product-select-row \{ flex-wrap: wrap !important; overflow-x: visible !important; row-gap: 6px; \}/.test(src) &&
  /#product-status \{ flex: 1 0 100%; order: 99; white-space: normal; overflow-wrap: anywhere; \}/.test(src));
const liveToggleTags = src.match(/<button type="button" id="live-toggle-[a-z]+" class="sc-toggle"[^>]*>/g) || [];
ok('A9: tutti i 15 toggle LIVE hanno aria-pressed iniziale; scSetToggleBtn e i toggle aggiornano aria-pressed',
  liveToggleTags.length === 15 && liveToggleTags.every((t) => /aria-pressed="false"/.test(t)) &&
  /function mriSetToggleButton\(btn, on\) \{[\s\S]*?setAttribute\('aria-pressed', on \? 'true' : 'false'\)/.test(src) &&
  /function scSetToggleBtn\(id, on\) \{[\s\S]*?mriSetToggleButton\(btn, on\)/.test(src));
ok('A10: Doppler unavailable: box reso visibile e motivo scritto DOPO removeDopplerCoverageLayer',
  /removeDopplerCoverageLayer\(\);\s*\n\s*dopplerSetToggleState\(false\);\s*\n\s*\/\/ 1\.3\.2\.7[\s\S]{0,300}dopplerSetLegendVisible\(true\);[\s\S]{0,300}st3\.innerText = "Area Doppler non disponibile: " \+ why3/.test(src));
ok('A11: AFA usa anche liveRadarFrames in afaSlotIsoForUi', (() => {
  const f = extractFn('afaSlotIsoForUi');
  return /liveRadarFrames/.test(f) && /_lfr\.iso/.test(f) && /_lfr\.time/.test(f);
})());
ok('A12: neve stimata dichiara i pixel senza Tw (non classificati) e usa il denominatore Tw',
  /precip_with_tw_pixels/.test(extractFn('snowEstStatusText')) &&
  /precip_missing_aux_pixels/.test(extractFn('snowEstStatusText')) &&
  /senza Tw \(non classificati\)/.test(extractFn('snowEstStatusText')) &&
  /100 \* nSnow \/ nWithTw/.test(extractFn('snowEstStatusText')));
ok('A13: centraline — TTL, helper refresh e aggancio a refreshLivePanel/timer 60s',
  /var STATIONS_REFRESH_TTL_MS = 4 \* 60 \* 1000;/.test(src) &&
  /var cacheFresh = !!\(stationsData && stationsLoadedAt && \(Date\.now\(\) - stationsLoadedAt\) < STATIONS_REFRESH_TTL_MS\);/.test(src) &&
  /function stationsRefreshDue\(\)/.test(src) &&
  /function stationsLiveRefreshTick\(\)/.test(src) &&
  /if \(typeof stationsLiveRefreshTick === 'function'\) stationsLiveRefreshTick\(\);/.test(src) &&
  /if \(stationsRefreshDue\(\)\) \{\s*\n\s*stationsLoad\(false\)\.then\(function \(\) \{\s*\n\s*if \(!stationsActive\) return;\s*\n\s*stationsEnsureLayer\(\);\s*\n\s*stationsRedraw\(\);/.test(src) &&
  /if \(stationsRefreshDue\(\)\) \{\s*\n\s*stationsLoad\(false\)\.then\(function \(\) \{\s*\n\s*if \(!stationFieldActive\) return;/.test(src));
ok('A14: chiusura LIVE resetta Struttura convettiva, checkbox Celle tracciate e ferma scRefreshTimer',
  /if \(typeof liveShowSupercells !== 'undefined'\) liveShowSupercells = false;/.test(src) &&
  /scSetToggleBtn\('live-toggle-supercells', false\);/.test(src) &&
  /liveShowCellsAll = false;[\s\S]{0,200}live-cells-show-all'\);\s*\n\s*if \(liveCellsAllCb\) liveCellsAllCb\.checked = false;/.test(src) &&
  /if \(!scDataActive\(\) && !liveShowCells\) stopScRefreshTimer\(\);/.test(src));
ok('A15: nowcast — slot UTC, lead client official:false + N1 browser, nota bg solo se disponibile, guardia race',
  /toISOString\(\)\.slice\(11, 16\) \+ ' UTC'/.test(extractFn('nowcastSlotLabel')) &&
  /official: false, client: true/.test(src) &&
  /else if \(item\.client\) txt \+= ' \\u00b7 N1 browser';/.test(src) &&
  /function nowcastBgNoteText\(d\)/.test(src) && /function nowcastBgNoteSync\(d\)/.test(src) &&
  !/satellite\/IR \(grigi, opacità 0,6\) — contesto, non previsione'\s*\n\s*:\s*'satellite\/IR \(grigi, opacità 0,6\) — contesto, non previsione'/.test(src) &&
  /if \(!nowcastState\.timelineActive \|\| \(activeProductId && activeProductId !== 'nowcast'\)\) return;/.test(src) &&
  /<div class="legend-row" id="nowcast-bg-note" style="display:none; font-size:10px; color:#94a3b8;"><\/div>/.test(src));
ok('A16: race Radar Player/LIVE — guardie post-await e status solo senza cambio prodotto',
  /if \(!isRadarPlayerActive\) return;   \/\/ 1\.3\.2\.7: chiuso\/cambiato durante l'await/.test(src) &&
  /if \(activeProductId === 'radar-player' && !productSwitchInProgress\) \{\s*\n\s*document\.getElementById\('status-msg'\)\.innerText = 'Radar Player chiuso';/.test(src) &&
  /var productSwitchInProgress = false;/.test(src) &&
  /if \(!isLivePanelActive\) return;   \/\/ 1\.3\.2\.7: chiuso durante l'attesa/.test(src) &&
  /if \(!isLivePanelActive\) return;   \/\/ 1\.3\.2\.7: niente timer dopo chiusura durante l'await/.test(src));
ok('A17: VERSION/HTML changelog 1.3.2.8 (e storico 1.3.2.7) presente e senza apostrofi non escapati (sintassi coperta da test_html_js_syntax)',
  // 1.3.2.9 - il blocco 1.3.2.8 resta nello storico in forma completa (VERSION=.. MAJOR.. NOTE.. APP_FILE)
  /VERSION=1\.3\.2\.8\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=271\nRELEASE_TYPE=release\nDATE=2026-12-25\nNOTE=Release 1\.3\.2\.8 BUILD=271/.test(versionSrc) &&
  /^VERSION=1\.3\.2\.7\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=270\nRELEASE_TYPE=release\nDATE=2026-12-20\nNOTE=Release 1\.3\.2\.7 BUILD=270/m.test(versionSrc) &&
  /version: '1\.3\.2\.8', date: '2026-12-25'/.test(src) &&
  /version: '1\.3\.2\.7', date: '2026-12-20'/.test(src));

// ===========================================================================
// 2) VM — funzioni pure / comportamento
// ===========================================================================
function mkCtx(globals = {}) {
  const ctx = Object.assign({ console, NOWCAST_STALE_MIN: 30 }, globals);
  vm.createContext(ctx);
  return ctx;
}
function runIn(ctx, code) { vm.runInContext(code, ctx); return ctx; }

// B1) nowcastSlotLabel UTC + nowcastFrameLabel / official client
{
  const ctx = mkCtx({
    nowcastState: { data: { source_slot: '2026-12-20T18:15:00Z', gap_minutes: [] } },
    nowcastClient: { result: null },
  });
  const code = [
    extractFn('nowcastClientSlotIso'),
    extractFn('nowcastAgeLabel'),
    extractFn('nowcastSlotLabel'),
    extractFn('nowcastFrameLabel'),
    extractFn('nowcastLowReliability'),
  ].join('\n');
  runIn(ctx, code);
  const label = ctx.nowcastSlotLabel();
  ok('B1: #nowcast-slot usa UTC esplicito («slot 18:15 UTC»), coerente col badge',
    /^slot 18:15 UTC/.test(label), label);
  ctx.nowcastClient.result = { slotMs: Date.parse('2026-12-20T18:20:00Z') };
  const labelClient = ctx.nowcastSlotLabel();
  ok('B1b (1.3.2.38): con risultato client attivo resta primario lo slot server e N1 e\' accanto (non maschera lo stallo)',
    /^slot 18:15 UTC/.test(labelClient) && labelClient.includes('N1 slot 18:20 UTC'), labelClient);
  ctx.nowcastState.data = { low_reliability_over_min: 90, source_slot: '2026-12-20T18:15:00Z' };
  const lblOfficial = ctx.nowcastFrameLabel({ lead: 30, valid: '2026-12-20T18:45:00Z', official: true });
  const lblClient = ctx.nowcastFrameLabel({ lead: 15, valid: '2026-12-20T18:30:00Z', official: false, client: true });
  ok('B1c: server official -> «ufficiale»; client 15 -> nessun «ufficiale» e «N1 browser»',
    /ufficiale/.test(lblOfficial) && !/ufficiale/.test(lblClient) && /N1 browser/.test(lblClient),
    lblOfficial + ' | ' + lblClient);
}

// B2) nowcastBgNoteText / Sync
{
  const el = { style: {}, textContent: '' };
  const ctx = mkCtx({ document: { getElementById: (id) => (id === 'nowcast-bg-note' ? el : null) } });
  runIn(ctx, extractFn('nowcastBgNoteText') + '\n' + extractFn('nowcastBgNoteSync'));
  ctx.nowcastBgNoteSync({ background: { enabled: false, available: false, mode: null, image: null, null_reason: 'disabled_by_config' } });
  ok('B2: background disabled -> nota nascosta e testo vuoto (niente satellite/IR fantasma)',
    el.style.display === 'none' && el.textContent === '', JSON.stringify(el));
  ctx.nowcastBgNoteSync({ background: { enabled: true, available: true, mode: 'day', image: 'bg.webp' } });
  ok('B2b: background disponibile -> nota visibile e descrittiva',
    el.style.display === '' && /base satellite\/IR/.test(el.textContent) && /colori naturali/.test(el.textContent), el.textContent);
  ctx.nowcastBgNoteSync({ background: { enabled: true, available: false, null_reason: 'no_frame' } });
  ok('B2c: availability false -> di nuovo nascosta', el.style.display === 'none' && el.textContent === '');
}

// B3) snowEstStatusText con conteggi reali (precip 129056, Tw 49938, senza Tw 79118, snow 1666, mixed 702)
{
  const ctx = mkCtx({ document: { getElementById: () => null } });
  runIn(ctx, extractFn('snowEstFmtTime') + '\n' + extractFn('snowEstStatusText'));
  const txt = ctx.snowEstStatusText({
    available: true, radar_slot_iso: '2026-12-20T20:00:00Z', temp_slot_iso: '2026-12-20T19:00:00Z',
    counts: { snow_pixels: 1666, mixed_pixels: 702, precip_pixels: 129056, precip_with_tw_pixels: 49938,
              precip_missing_aux_pixels: 79118, snow_pct_of_precip: 1.291, snow_area_km2: 3748.5, mixed_area_km2: 1579.5 },
  });
  ok('B3: testo neve dichiara 129056 con precipitazione · 49938 valutati (Tw) · 79118 senza Tw (non classificati) e % sui valutati',
    /129056 con precipitazione/.test(txt) && /49938 valutati \(Tw\)/.test(txt) &&
    /79118 senza Tw \(non classificati\)/.test(txt) && /3,3% neve dei valutati/.test(txt), txt);
  const txt0 = ctx.snowEstStatusText({
    available: true, radar_slot_iso: '2026-12-20T20:00:00Z', temp_slot_iso: '2026-12-20T19:00:00Z',
    counts: { snow_pixels: 0, mixed_pixels: 0, precip_pixels: 100, precip_with_tw_pixels: 40, precip_missing_aux_pixels: 60 },
  });
  ok('B3b: anche lo zero esplicito riporta i pixel senza Tw', /0 pixel neve, 0 mista/.test(txt0) && /60 senza Tw \(non classificati\)/.test(txt0), txt0);
}

// B4) afaSlotIsoForUi con solo LIVE aperto
{
  const ctx = mkCtx({
    syncTimeline: [], syncIndex: 0, radarFrames: [], liveRadarFrames: [{ time: 1797790500 }],
    liveAfaSlotIso: () => null,
  });
  runIn(ctx, extractFn('afaSlotIsoForUi'));
  ok('B4: AFA usa l\'ultimo frame del LIVE (liveRadarFrames.time) se non c\'e\' il player',
    ctx.afaSlotIsoForUi() === new Date(1797790500 * 1000).toISOString().replace(/\.\d{3}Z$/, '.000Z'), ctx.afaSlotIsoForUi());
  ctx.liveRadarFrames = [{ iso: '2026-12-20T18:15:00Z' }];
  ok('B4b: AFA preferisce liveRadarFrames[].iso quando presente', ctx.afaSlotIsoForUi() === '2026-12-20T18:15:00Z');
}

// B5) fmtHydroTimeUtc
{
  const ctx = mkCtx();
  runIn(ctx, extractFn('fmtHydroTimeUtc'));
  ok('B5: DPC generated_at ISO -> HH:MM UTC (e fallback su stringa non data)',
    ctx.fmtHydroTimeUtc('2026-12-20T14:01:31Z') === '14:01 UTC' && ctx.fmtHydroTimeUtc(null) === 'n/d' &&
    ctx.fmtHydroTimeUtc('non-data') === 'non-data',
    ctx.fmtHydroTimeUtc('2026-12-20T14:01:31Z'));
}

// B6) mriSetToggleButton + scSetToggleBtn aggiornano aria-pressed
{
  const el = { classes: new Set(), attrs: {}, classList: null };
  el.classList = {
    add: (c) => el.classes.add(c), remove: (c) => el.classes.delete(c),
    contains: (c) => el.classes.has(c),
  };
  el.setAttribute = (k, v) => { el.attrs[k] = v; };
  const ctx = mkCtx({ _els: { 'sc-toggle-trails': el }, scRadarEl: (id) => ctx._els[id] || null });
  runIn(ctx, extractFn('mriSetToggleButton') + '\n' + extractFn('scSetToggleBtn'));
  ctx.mriSetToggleButton(el, true);
  const on = el.attrs['aria-pressed'] === 'true' && el.classes.has('on');
  ctx.scSetToggleBtn('sc-toggle-trails', false);
  ok('B6: aria-pressed aggiornato da mriSetToggleButton e scSetToggleBtn (ON/OFF)',
    on && el.attrs['aria-pressed'] === 'false' && !el.classes.has('on'));
}

// B7) stationsLoad con TEMPO SIMULATO: TTL, force, ridisegno consumatori
{
  let fakeNow = 1000000;
  const fetchCalls = [];
  const ctx = mkCtx({
    Date: { now: () => fakeNow },
    window: {},
    STATIONS_REFRESH_TTL_MS: 4 * 60 * 1000,
    STATIONS_INDEX_URL: 'data/stations/index.json',
    STATIONS_FULL_URL: 'https://example/latest.json',
    stationsData: null, stationsLoadedAt: 0, stationsLoading: null, stationsError: null,
    stationsLastLoadMs: 0,
    stationsDailyLoad: async () => null,
    stationsRedraw: () => { ctx.redrawCalls = (ctx.redrawCalls || 0) + 1; },
    stationFieldActive: false, stationFieldSyncControls: () => { }, renderStationFieldOverlay: () => { },
    stationsActive: true, stationsEnsureLayer: () => { }, stationsUpdateStatus: () => { ctx.statusCalls = (ctx.statusCalls || 0) + 1; },
    liveShowWindPrev: false, liveShowStations: true, liveShowStationField: false,
    fetchWithTimeout: async (url, timeout, opts) => {
      fetchCalls.push({ url, timeout, opts });
      return { ok: true, status: 200, json: async () => ({ n: fetchCalls.length }) };
    },
    stationsNormalize: (payload, url) => ({ n: payload.n, url, stations: [], meta: { generatedAt: fakeNow } }),
  });
  runIn(ctx, [
    extractFn('stationsLoad'),
    extractFn('stationsRefreshDue'),
    extractFn('stationsRedrawConsumers'),
    extractFn('stationsLiveRefreshTick'),
  ].join('\n'));
  const d1 = await ctx.stationsLoad(false);
  const loaded1 = ctx.stationsLoadedAt;
  const d2 = await ctx.stationsLoad(false); // entro il TTL: nessun fetch
  ok('B7: stationsLoad(false) al primo uso carica e entro il TTL riusa la cache in memoria (1 fetch)',
    fetchCalls.length === 1 && d1.n === 1 && d2.n === 1 && loaded1 === fakeNow,
    `calls=${fetchCalls.length} loadedAt=${loaded1} n=${d2.n}`);
  // Avanza il tempo simulato oltre il TTL: stationsLoad(false) DEVE rifetchare (bug audit #1).
  fakeNow += 4 * 60 * 1000 + 60000;
  const d3 = await ctx.stationsLoad(false);
  ok('B7b: dopo >TTL simulato (+5 min) stationsLoad(false) rifetcha davvero e aggiorna data/timestamp',
    fetchCalls.length === 2 && d3.n === 2 && ctx.stationsData.n === 2 && ctx.stationsLoadedAt === fakeNow && ctx.stationsRefreshDue() === false,
    `calls=${fetchCalls.length} n=${d3.n} loadedAt=${ctx.stationsLoadedAt} now=${fakeNow}`);
  // stationsLiveRefreshTick (ciclo LIVE) ridisegna i consumatori attivi.
  ctx.liveShowWindPrev = false; ctx.liveShowStations = true;
  fakeNow += 4 * 60 * 1000 + 60000;
  ctx.statusCalls = 0;
  await ctx.stationsLiveRefreshTick();
  ok('B7c: stationsLiveRefreshTick (ciclo LIVE 5 min) rifetcha e ridisegna il layer attivo',
    fetchCalls.length === 3 && ctx.redrawCalls >= 1 && ctx.statusCalls >= 1,
    `calls=${fetchCalls.length} redraw=${ctx.redrawCalls} status=${ctx.statusCalls}`);
  // force=true ignora il TTL (fresco) e rifetcha subito.
  fakeNow += 1000;
  const d4 = await ctx.stationsLoad(true);
  ok('B7d: stationsLoad(true) forza il fetch anche con cache fresca',
    fetchCalls.length === 4 && d4.n === 4 && fetchCalls.every((c) => c.url === 'data/stations/index.json'),
    `calls=${fetchCalls.length} n=${d4.n}`);
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
