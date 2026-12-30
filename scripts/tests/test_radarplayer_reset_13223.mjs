#!/usr/bin/env node
// TEST 1.3.2.38 (BUILD 301) - RADAR PLAYER -> ALTRO PRODOTTO: NESSUN RESIDUO.
//
// BUG (work_radarsat/REPORT.md): productDefs() aveva 'radar', 'satellite' e
// 'radar-player' con off === toggle (toggle NON idempotenti). selectProduct()
// calcolava la lista toOff PRIMA di spegnere e poi li spegneva in sequenza:
// toggleRadarPlayer() OFF spegneva satellite+radar, poi toggleRadar() e
// toggleSatellite() li RIACCENDEVANO. Risultato: dopo Radar Player -> Mappa dei
// rischi / Piogge previste / Mappe previsionali / Teleconnessioni / LIVE
// restavano satellite e radar accesi e il player sincronizzato animava
// satellite+radar invece delle piogge.
//
// COSA COPRE:
//   A) statico: off guardati in productDefs, selectProduct spegne prima
//      activeProductId e rivaluta on(), difesa in snowMapActivate;
//   B) runtime in vm con le funzioni REALI estratte dall'HTML (productDefs,
//      productOff, selectProduct, snowMapActivate) e toggle simulati con la
//      stessa semantica (toggleRadarPlayer OFF spegne satellite+radar; poi
//      toggleRadar/toggleSatellite riaccenderebbero se chiamati a vuoto):
//      - Radar Player -> rischi: stato pulito, 0 chiamate a toggleRadar/Satellite;
//      - Radar Player -> forecast-maps / teleconn / live: stato pulito;
//      - Radar Player -> rischi -> precip_snow: nessun overlay satellite/radar,
//        player fermo;
//      - difesa snowMapActivate con satellite/radar/play accesi a mano;
//      - off() idempotenti (due chiamate = spento, nessuna chiamata in piu');
//      - toggle manuali (run) accendono/spegnono due volte (ciclo completo);
//   C) release attiva 1.3.2.38 BUILD 301.
// LIMITI: i toggle sono simulati (stessa semantica di stato dei reali); il
// rendering e il player reali sono verificati in Edge headless (CDP) con
// evidenze in work_ui_fixes_13223/evidence/.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const src = fs.readFileSync(appPath(), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 500) : ''}`);
  if (!cond) failures++;
}

// Estrae una funzione dichiarata (`function nome(...) { ... }`) con graffe
// bilanciate, ignorando stringhe e commenti.
function extractFn(source, name) {
  const start = source.indexOf('function ' + name + '(');
  if (start < 0) return '';
  let i = source.indexOf('{', start);
  if (i < 0) return '';
  let depth = 0, inStr = null, esc = false, lineC = false, blockC = false;
  for (let j = i; j < source.length; j++) {
    const c = source[j], n = source[j + 1];
    if (lineC) { if (c === '\n') lineC = false; continue; }
    if (blockC) { if (c === '*' && n === '/') { blockC = false; j++; } continue; }
    if (inStr) {
      if (esc) { esc = false; continue; }
      if (c === '\\') { esc = true; continue; }
      if (c === inStr) inStr = null;
      continue;
    }
    if (c === '/' && n === '/') { lineC = true; j++; continue; }
    if (c === '/' && n === '*') { blockC = true; j++; continue; }
    if (c === "'" || c === '"' || c === '`') { inStr = c; continue; }
    if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) return source.slice(start, j + 1); }
  }
  return '';
}

const DEFS_SRC = extractFn(src, 'productDefs');
const OFF_SRC = extractFn(src, 'productOff');
const SEL_SRC = extractFn(src, 'selectProduct');
const SNOW_SRC = extractFn(src, 'snowMapActivate');

// ---------- A. STATICO ----------
console.log('A. STATICO');
{
  ok('A1: productDefs/selectProduct/productOff/snowMapActivate estratti', !!DEFS_SRC && !!OFF_SRC && !!SEL_SRC && !!SNOW_SRC);
  ok('A2: off di radar guardato (if (isRadarActive) toggleRadar())',
    /'radar':\s*\{\s*run:\s*toggleRadar,\s*off:\s*function \(\) \{ if \(isRadarActive\) toggleRadar\(\); \},/.test(DEFS_SRC));
  ok('A3: off di satellite guardato (if (isSatelliteActive) toggleSatellite())',
    /'satellite':\s*\{\s*run:\s*toggleSatellite,\s*off:\s*function \(\) \{ if \(isSatelliteActive\) toggleSatellite\(\); \},/.test(DEFS_SRC));
  ok('A4: off di radar-player guardato (if (isRadarPlayerActive) toggleRadarPlayer())',
    /'radar-player':\s*\{\s*run:\s*toggleRadarPlayer,\s*off:\s*function \(\) \{ if \(isRadarPlayerActive\) toggleRadarPlayer\(\); \},/.test(DEFS_SRC));
  ok('A5: run dei toggle resta il toggle manuale (toggleRadar/toggleSatellite/toggleRadarPlayer)',
    /'radar':\s*\{\s*run:\s*toggleRadar,/.test(DEFS_SRC) &&
    /'satellite':\s*\{\s*run:\s*toggleSatellite,/.test(DEFS_SRC) &&
    /'radar-player':\s*\{\s*run:\s*toggleRadarPlayer,/.test(DEFS_SRC));
  ok('A6: selectProduct spegne PRIMA prevActive e poi rivaluta defs[id].on() (niente lista toOff cieca)',
    SEL_SRC.includes('var prevActive = activeProductId;') &&
    SEL_SRC.includes('if (prevActive && prevActive !== v) productOff(prevActive);') &&
    SEL_SRC.indexOf('productOff(prevActive)') < SEL_SRC.indexOf('stillOn = !!defs[id].on()') &&
    SEL_SRC.includes('if (stillOn) productOff(id);') &&
    !SEL_SRC.includes('toOff.push'));
  ok('A7: snowMapActivate ferma il play e spegne radar/satellite se attivi (con guardie typeof)',
    /typeof isSyncPlaying !== 'undefined' && isSyncPlaying && typeof toggleSyncPlay === 'function'\) toggleSyncPlay\(\)/.test(SNOW_SRC) &&
    /typeof isRadarActive !== 'undefined' && isRadarActive && typeof toggleRadar === 'function'\) toggleRadar\(\)/.test(SNOW_SRC) &&
    /typeof isSatelliteActive !== 'undefined' && isSatelliteActive && typeof toggleSatellite === 'function'\) toggleSatellite\(\)/.test(SNOW_SRC));
}

// ---------- B. RUNTIME (funzioni reali estratte + toggle simulati) ----------
console.log('\nB. RUNTIME (vm: productDefs+productOff+selectProduct+snowMapActivate reali)');

function makeEnv() {
  const t = {
    radarPlayer: 0, radar: 0, satellite: 0, play: 0, fm: 0, tele: 0, live: 0,
    fmStopPlay: 0, fmStopPreload: 0, dpczHide: 0, snowDeactivate: 0, productUI: 0,
    metricCalls: [], toggleForecast: 0, highRisk: 0, newIndices: 0, sources: 0, indici: 0, synwebp: 0, caletta: 0,
  };
  const panels = {};
  function panel(id) {
    if (!panels[id]) {
      const s = new Set();
      panels[id] = { classList: { contains: (c) => s.has(c), add: (c) => s.add(c), remove: (c) => s.delete(c) } };
    }
    return panels[id];
  }
  const els = {
    'forecast-maps-panel': panel('forecast-maps-panel'),
    'teleconn-panel': panel('teleconn-panel'),
    'indici-panel': panel('indici-panel'),
    'synwebp-panel': panel('synwebp-panel'),
    'sources-panel': panel('sources-panel'),
    'product-status': { textContent: '' },
  };
  const ctx = {
    console,
    document: {
      getElementById: (id) => els[id] || null,
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    setTimeout, clearTimeout,
    // stato prodotto (globals del client)
    activeProductId: '', productSwitchInProgress: false, isSviluppoActive: false,
    isRadarPlayerActive: false, isRadarActive: false, isSatelliteActive: false, isSyncPlaying: false,
    forecastActive: false, isHighRiskFilterActive: false, isLivePanelActive: false, isNewIndicesActive: false,
    nowcastState: { on: false, layer: null },
    mareMetricActive: null,
    // dipendenze reali di snowMapActivate
    snowMapActive: false, snowMapPrevPreset: null, snowMapInternalClose: false,
    fmDomain: '', fmVariable: '', fmRegion: 'domain', fmRegionUserChosen: false,
    fmSelectedRunId: null, fmRunManual: false, snowMode: 'daily',
    snowSectorsGen: 0, snowSectorsState: null,
    fmUserMovedFrame: false, fmOverlayVariable: null, fmLayerKey: null,
    FM_SYNTH_PRECIP_SNOW_DOMAIN: 'ecmwf_ifs025',
    FM_SYNTH_PRECIP_SNOW_DAILY: '__precip_snow_daily',
    FM_SYNTH_PRECIP_SNOW_REGION: 'italy',
    DPCZ: { hide: () => { t.dpczHide++; } },
    isFeatureEnabled: () => true,
    // contatori di overlay/layer (0 = nessun overlay satellite/radar in mappa)
    satelliteOverlays: 0, radarOverlays: 0,
    __t: t, __els: els, __panels: panels,
  };
  // Toggle simulati con la STESSA semantica dei reali: radar-player OFF spegne
  // anche satellite e radar; radar/satellite sono toggle puri (se spenti riaccendono).
  ctx.toggleRadarPlayer = function () {
    t.radarPlayer++;
    if (!ctx.isRadarPlayerActive) {
      ctx.isRadarPlayerActive = true; ctx.isSatelliteActive = true; ctx.isRadarActive = true; ctx.isSyncPlaying = true;
      ctx.satelliteOverlays = 1; ctx.radarOverlays = 1;
    } else {
      ctx.isRadarPlayerActive = false; ctx.isSatelliteActive = false; ctx.isRadarActive = false; ctx.isSyncPlaying = false;
      ctx.satelliteOverlays = 0; ctx.radarOverlays = 0;
    }
    return Promise.resolve();
  };
  ctx.toggleRadar = function () {
    t.radar++;
    if (!ctx.isRadarActive) { ctx.isRadarActive = true; ctx.radarOverlays = 1; }
    else { ctx.isRadarActive = false; ctx.radarOverlays = 0; }
    return Promise.resolve();
  };
  ctx.toggleSatellite = function () {
    t.satellite++;
    if (!ctx.isSatelliteActive) { ctx.isSatelliteActive = true; ctx.satelliteOverlays = 1; }
    else { ctx.isSatelliteActive = false; ctx.satelliteOverlays = 0; }
  };
  ctx.toggleSyncPlay = function () { t.play++; ctx.isSyncPlaying = !ctx.isSyncPlaying; };
  ctx.toggleForecastMaps = function () {
    t.fm++;
    const p = els['forecast-maps-panel'].classList;
    if (p.contains('active')) p.remove('active'); else p.add('active');
  };
  ctx.toggleTeleconn = function () {
    t.tele++;
    const p = els['teleconn-panel'].classList;
    if (p.contains('active')) p.remove('active'); else p.add('active');
  };
  ctx.toggleLivePanel = function () { t.live++; ctx.isLivePanelActive = !ctx.isLivePanelActive; };
  ctx.toggleForecast = function () { t.toggleForecast++; ctx.forecastActive = !ctx.forecastActive; };
  ctx.showCaletta = function () { t.caletta++; };
  ctx.toggleHighRiskFilter = function () { t.highRisk++; ctx.isHighRiskFilterActive = !ctx.isHighRiskFilterActive; };
  ctx.toggleNewIndices = function () { t.newIndices++; ctx.isNewIndicesActive = !ctx.isNewIndicesActive; };
  ctx.toggleSourcesPanel = function () {
    t.sources++;
    const p = els['sources-panel'].classList;
    if (p.contains('active')) p.remove('active'); else p.add('active');
  };
  ctx.toggleIndici = function () {
    t.indici++;
    const p = els['indici-panel'].classList;
    if (p.contains('active')) p.remove('active'); else p.add('active');
  };
  ctx.toggleSynWebp = function () {
    t.synwebp++;
    const p = els['synwebp-panel'].classList;
    if (p.contains('active')) p.remove('active'); else p.add('active');
  };
  ctx.nowcastProductOn = function () { ctx.nowcastState = { on: true, layer: {} }; };
  ctx.nowcastProductOff = function () { ctx.nowcastState = { on: false, layer: null }; };
  ctx.isDevProduct = (id) => id === 'newindices' || id === 'indici';
  ctx.setProductStatus = (s) => { els['product-status'].textContent = s || ''; };
  ctx.syncProductUI = () => { t.productUI++; };
  ctx.snowMapDeactivate = () => { t.snowDeactivate++; ctx.snowMapActive = false; };
  ctx.mareMetricDeactivate = () => {};
  ctx.selectMetric = (m) => { t.metricCalls.push(m); if (m === 'precip_snow') ctx.snowMapActivate(); };
  ctx.snowMapApplyPresetUI = () => {};
  ctx.fmStopPlay = () => { t.fmStopPlay++; };
  ctx.fmStopPreload = () => { t.fmStopPreload++; };
  ctx.fmPopulateDomains = () => {};
  ctx.fmLoadDomain = () => {};
  vm.createContext(ctx);
  vm.runInContext(DEFS_SRC + '\n' + OFF_SRC + '\n' + SEL_SRC + '\n' + SNOW_SRC, ctx, { filename: 'products_sim_13223.js' });
  return ctx;
}

// B1. Radar Player -> Mappa dei rischi (il caso del report)
{
  const c = makeEnv();
  const t = c.__t;
  c.selectProduct('radar-player');
  ok('B1a: Radar Player ON -> radar-player, satellite e radar accesi, player in play',
    c.activeProductId === 'radar-player' && c.isRadarPlayerActive === true && c.isSatelliteActive === true &&
    c.isRadarActive === true && c.isSyncPlaying === true && c.satelliteOverlays === 1 && c.radarOverlays === 1);
  c.selectProduct('rischi');
  ok('B1b: Radar Player -> Mappa dei rischi: NESSUN residuo satellite/radar/player (0 overlay)',
    c.activeProductId === 'rischi' && c.isRadarPlayerActive === false && c.isSatelliteActive === false &&
    c.isRadarActive === false && c.isSyncPlaying === false && c.satelliteOverlays === 0 && c.radarOverlays === 0,
    JSON.stringify({ rp: c.isRadarPlayerActive, sat: c.isSatelliteActive, rad: c.isRadarActive, play: c.isSyncPlaying, satOv: c.satelliteOverlays, radOv: c.radarOverlays }));
  ok('B1c: gli off guardati NON richiamano toggleRadar/toggleSatellite dopo lo spegnimento di Radar Player',
    t.radar === 0 && t.satellite === 0 && t.radarPlayer === 2,
    `radar=${t.radar} satellite=${t.satellite} radarPlayer=${t.radarPlayer}`);
  ok('B1d: rischi.run ha chiamato selectMetric(risk) una volta, stato prodotto aggiornato',
    t.metricCalls.length === 1 && t.metricCalls[0] === 'risk' &&
    c.__els['product-status'].textContent.includes('Mappa dei rischi attivato'));
  // passo successivo: metrica "Piogge previste" (selectMetric('precip_snow') -> snowMapActivate)
  c.selectMetric('precip_snow');
  ok('B1e: Radar Player -> rischi -> precip_snow: 0 overlay satellite/radar, player fermo, snowMapActive',
    c.snowMapActive === true && c.isSatelliteActive === false && c.isRadarActive === false &&
    c.isSyncPlaying === false && c.satelliteOverlays === 0 && c.radarOverlays === 0 && c.activeProductId === 'rischi');
}

// B1f. percorso inverso simulato: rischi + precip_snow -> Radar Player
{
  const c = makeEnv();
  c.selectProduct('rischi');
  c.selectMetric('precip_snow');
  const sm = c.snowMapActive;
  c.selectProduct('radar-player');
  ok('B1f: percorso inverso rischi (precip_snow) -> Radar Player: snowMapDeactivate e radar-player/satellite/radar attivi',
    sm === true && c.snowMapActive === false && c.isRadarPlayerActive === true &&
    c.isSatelliteActive === true && c.isRadarActive === true && c.activeProductId === 'radar-player');
  if (c.isSyncPlaying) c.toggleSyncPlay();
}

// B2. Radar Player -> altri prodotti (forecast-maps, teleconn, live)
for (const target of ['forecast-maps', 'teleconn', 'live']) {
  const c = makeEnv();
  c.selectProduct('radar-player');
  c.selectProduct(target);
  ok('B2[' + target + ']: Radar Player -> ' + target + ': nessun residuo satellite/radar/player',
    c.activeProductId === target && c.isRadarPlayerActive === false && c.isSatelliteActive === false &&
    c.isRadarActive === false && c.isSyncPlaying === false && c.satelliteOverlays === 0 && c.radarOverlays === 0,
    JSON.stringify({ rp: c.isRadarPlayerActive, sat: c.isSatelliteActive, rad: c.isRadarActive, play: c.isSyncPlaying }));
}

// B3. Toggle manuali accesi senza prodotto -> selectProduct li spegne (rivalutazione on())
{
  const c = makeEnv();
  c.toggleSatellite();
  c.toggleRadar();
  ok('B3a: precondizione: satellite e radar accesi a mano, nessun prodotto attivo',
    c.isSatelliteActive === true && c.isRadarActive === true && c.activeProductId === '');
  c.selectProduct('rischi');
  ok('B3b: selectProduct(rischi) rivaluta on() e spegne sia radar sia satellite (nessun residuo)',
    c.isRadarActive === false && c.isSatelliteActive === false && c.satelliteOverlays === 0 && c.radarOverlays === 0);
}

// B4. snowMapActivate: difesa in profondita' (stato radar/satellite/play acceso a mano)
{
  const c = makeEnv();
  const t = c.__t;
  c.isSatelliteActive = true; c.satelliteOverlays = 1;
  c.isRadarActive = true; c.radarOverlays = 1;
  c.isSyncPlaying = true;
  c.snowMapActivate();
  ok('B4a: snowMapActivate con satellite/radar/play accesi: ferma il play e spegne entrambi i layer',
    c.isSyncPlaying === false && c.isSatelliteActive === false && c.isRadarActive === false &&
    c.satelliteOverlays === 0 && c.radarOverlays === 0 && c.snowMapActive === true,
    JSON.stringify({ play: c.isSyncPlaying, sat: c.isSatelliteActive, rad: c.isRadarActive }));
  ok('B4b: snowMapActivate ha chiamato toggleSyncPlay, toggleRadar e toggleSatellite (una volta ciascuno)',
    t.play === 1 && t.radar === 1 && t.satellite === 1);
}

// B5. off() idempotenti e toggle manuali (run) a ciclo completo
{
  const c = makeEnv();
  const t = c.__t;
  const defs = c.productDefs();
  defs.radar.off(); defs.radar.off();
  defs.satellite.off(); defs.satellite.off();
  defs['radar-player'].off(); defs['radar-player'].off();
  ok('B5a: off() su estado spento e\' idempotente (nessuna chiamata ai toggle, stato invariato)',
    t.radar === 0 && t.satellite === 0 && t.radarPlayer === 0 &&
    c.isRadarActive === false && c.isSatelliteActive === false && c.isRadarPlayerActive === false);
  // toggle manuali: due click accendono e spengono (ciclo completo)
  defs.radar.run(); const rOn = c.isRadarActive;
  defs.radar.run(); const rOff = c.isRadarActive;
  defs.satellite.run(); const sOn = c.isSatelliteActive;
  defs.satellite.run(); const sOff = c.isSatelliteActive;
  defs['radar-player'].run(); const pOn = c.isRadarPlayerActive && c.isRadarActive && c.isSatelliteActive;
  defs['radar-player'].run(); const pOff = !c.isRadarPlayerActive && !c.isRadarActive && !c.isSatelliteActive;
  ok('B5b: toggle manuali radar/satellite/radar-player: run due volte accende e spegne (ciclo completo)',
    rOn === true && rOff === false && sOn === true && sOff === false && pOn === true && pOff === true,
    JSON.stringify({ rOn, rOff, sOn, sOff, pOn, pOff }));
  // acceso -> off due volte: il secondo off non deve richiamare il toggle (che riaccenderebbe)
  defs.radar.run();
  const before = t.radar;
  defs.radar.off(); defs.radar.off();
  ok('B5c: radar acceso -> off() due volte: spento e il secondo off e\' un no-op (1 sola chiamata)',
    c.isRadarActive === false && t.radar === before + 1);
  defs.satellite.run();
  const beforeS = t.satellite;
  defs.satellite.off(); defs.satellite.off();
  ok('B5d: satellite acceso -> off() due volte: spento e il secondo off e\' un no-op (1 sola chiamata)',
    c.isSatelliteActive === false && t.satellite === beforeS + 1);
  defs['radar-player'].run();
  const beforeP = t.radarPlayer;
  defs['radar-player'].off(); defs['radar-player'].off();
  ok('B5e: radar-player acceso -> off() due volte: spegne tutto e il secondo off e\' un no-op',
    c.isRadarPlayerActive === false && c.isRadarActive === false && c.isSatelliteActive === false &&
    t.radarPlayer === beforeP + 1);
}

// ---------- C. RELEASE ----------
console.log('\nC. RELEASE ATTIVA 1.3.2.38 (BUILD 301)');
{
  const APP_VER = appVersion(), APP_FILE = appHtmlName();
  ok('C1: versione attiva 1.3.2.38 BUILD 301 (APP_VERSION, APP_FILE, VERSION head)',
    APP_VER === '1.3.2.38' && APP_FILE === 'mri-light-1.3.2.38.html' &&
    src.includes("const APP_VERSION = '1.3.2.38';") &&
    /^VERSION=1\.3\.2\.38\nBUILD=301\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.38\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.38\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=301\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.38 BUILD=301/.test(versionSrc));
  ok('C2: sw.js CACHE_NAME = mri-1.3.2.38; 1.3.2.38 presente; 1.3.2.37 rimosso; changelog 1.3.2.38 presente',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.38';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.38.html')) &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.37.html')) &&
    /\{ version: '1\.3\.2\.38', date: '2026-12-30', changes: \[/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
