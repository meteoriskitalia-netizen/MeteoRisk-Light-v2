#!/usr/bin/env node
// TEST 1.3.2.41 (BUILD 304) - PACCHETTO IGIENE UI/CONSOLE DALL'AUDIT.
//
// COSA COPRE:
//   A) statico: banner #stale-banner in flusso sopra .map-card + CSS ambra/rosso,
//      badge versione completo (header + <title>), guida ? senza voci morte e con
//      soglie RISK_LEVEL_THRESHOLDS, Fonti allineate, DPC minNativeZoom 5 + bounds
//      su provider/player/LIVE/preload, memo 404 index fm2-rendered, link Mare nel
//      footer, easter egg La Caletta (bottone spostato in riga visibile, admin1 Lazio),
//      nota soglie non validate nella legenda Rischio complessivo;
//   B) VM: modulo MRIStale (banner solo se stale: fresh -> hidden; 32h + fallback ->
//      visibile rosso, HH:MM UTC, h/min, "(fallback server)"; N1 attivo -> variante N1;
//      solo-nowcast fermo -> ambra; timestamp assenti -> nessun errore);
//   C) VM: nowcastSlotLabel/UpdateSlot (lo slot server resta primario, N1 accanto;
//      eta' in h/min e "dati fermi" ambra/rosso, mai "1923 min fa");
//   D) release attiva 1.3.2.41 BUILD 304 (VERSION, sw.js, changelog, file html).
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = appPath();
const src = fs.readFileSync(HTML_PATH, 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 500) : ''}`);
  if (!cond) failures++;
}
function decodeEntities(t) {
  return t.replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&ge;/g, '\u2265').replace(/&le;/g, '\u2264')
    .replace(/&amp;/g, '&').replace(/&agrave;/g, '\u00e0').replace(/&deg;/g, '\u00b0')
    .replace(/&laquo;/g, '\u00ab').replace(/&raquo;/g, '\u00bb').replace(/&#39;/g, "'").replace(/&quot;/g, '"');
}

// ------------------------------------------------------------------ A. STATICO
console.log('A. STATICO UI / HELP / DPC / FOOTER / CALETTA');

// A1 badge versione completo
{
  const badgeStart = src.indexOf('// Auto-update version badge from APP_VERSION');
  const badgeBlock = badgeStart >= 0 ? src.slice(badgeStart, badgeStart + 520) : '';
  const oldSplit = "var parts = APP_VERSION.split('.');";
  ok('A1: badge header e <title> usano la versione COMPLETA (v + APP_VERSION), niente split MAJOR.MINOR',
    /if \(badge\) badge\.textContent = 'v' \+ APP_VERSION;/.test(badgeBlock) &&
    /document\.title = 'MeteoRisk Italia [^']* v' \+ APP_VERSION \+ ' - Educational \/ Public Edition';/.test(badgeBlock) &&
    !badgeBlock.includes(oldSplit) && !/parts\[0\]/.test(badgeBlock) &&
    /<title>MeteoRisk Italia [^<]* v1\.3\.2\.41 - Educational \/ Public Edition<\/title>/.test(src) &&
    /id="app-version-badge"[^>]*>v1\.3\.2\.41<\/span>/.test(src));
}

// A2 banner in flusso sopra .map-card
ok('A2: #stale-banner nel markup subito prima di .map-card, role=status aria-live=polite, hidden di default; CSS grid-column 1/-1 + ambra/rosso',
  /<div class="container"[^>]*>\s*\n\s*<div id="stale-banner" role="status" aria-live="polite" hidden><\/div>\s*\n\s*<div class="map-card">/.test(src) &&
  /#stale-banner \{[^}]*grid-column:\s*1 \/ -1[^}]*max-width:\s*1200px[^}]*font-size:\s*12px/.test(src) &&
  /#stale-banner\[data-level="amber"\][^}]*#fde68a/.test(src) &&
  /#stale-banner\[data-level="red"\][^}]*#fecaca/.test(src) &&
  /#stale-banner\[hidden\] \{ display: none !important; \}/.test(src));

// A3 help modal
let helpBlock = '';
{
  const i = src.indexOf('<div id="help-modal"');
  const j = src.indexOf('<div id="mri-tip-pop"', i);
  helpBlock = i >= 0 && j > i ? src.slice(i, j) : '';
  const helpText = decodeEntities(helpBlock.replace(/<[^>]+>/g, ' ').replace(/\s+([,.;:])/g, '$1').replace(/\s+/g, ' '));
  ok('A3: #help-modal esiste ed e\' popolato', helpBlock.length > 3000);
  ok('A3a: guida ? senza voci morte (Analisi sinottica, WMAXSHEAR/SCP/SHIP/HSLC)',
    !/Analisi sinottica/.test(helpText) && !/WMAXSHEAR/.test(helpText) && !/SCP/.test(helpText) &&
    !/SHIP/.test(helpText) && !/HSLC/.test(helpText) &&
    !/verde Basso|Moderato-Alto|probabilita' oltre il 20%|oltre il 60%/.test(helpText));
  ok('A3b: guida ? con Nowcast pioggia e Indici sperimentali (solo Sviluppo) + 6 macro-aree',
    /Nowcast pioggia/.test(helpText) && /Indici sperimentali/.test(helpText) && /6 macro-aree/.test(helpText) &&
    /solo in Sviluppo/.test(helpText) && !/5 macro-aree/.test(helpText) && !/257 punti/.test(helpText));
  ok('A3c: guida ? §2 con scala Nessuno/L1 Debole/L2 Moderato/L3 Forte/L4 Estremo e soglie RISK_LEVEL_THRESHOLDS',
    /Nessuno/.test(helpText) && /L1 Debole/.test(helpText) && /L2 Moderato/.test(helpText) && /L3 Forte/.test(helpText) && /L4 Estremo/.test(helpText) &&
    /pioggia 24 h >20\/50\/90\/130 mm, 12 h >20\/45\/80\/110 mm, 1 h >10\/25\/40\/50 mm\/h; raffiche 40\/60\/80\/100 km\/h uguali per ogni quota; nebbia visibilità <1000\/200\/50\/20 m/.test(helpText) &&
    /L1 \(Debole\) resta solo nel badge\/lista/.test(helpText));
  ok('A3d: guida ? §9 cita le voci Sviluppo reali (Nebbia, Conv., Grandine, Convezione organizzata) e Indici sperimentali',
    /sblocca nella Mappa dei rischi le metriche Nebbia, Conv\., Grandine e Convezione organizzata/.test(helpText) &&
    /Indici sperimentali \(PWAT, K-index, Total Totals, SWEAT, Theta-e 850 hPa, BRN, lapse rate/.test(helpText));
  ok('A3e: guida ? §4 descrive anche il prodotto Nowcast pioggia (SRI DPC 5-60 min, oltre +30 ri-ancorato)',
    /Nowcast pioggia.*SRI DPC.*5-60 min.*[Oo]ltre \+30 min.*ri-ancorato/.test(helpText));
}

// A4 Fonti allineate
{
  const m = src.match(/<div class="src-item"><b>Classificazione del rischio<\/b>[\s\S]*?<\/div>/);
  const fonti = m ? decodeEntities(m[0].replace(/<[^>]+>/g, ' ')) : '';
  ok('A4: Fonti "Classificazione del rischio" allineata a RISK_LEVEL_THRESHOLDS (20/50/90/130, 20/45/80/110, 10/25/40/50, 40/60/80/100, nebbia 1000/200/50/20; Nessuno/L1 Debole/L2/L3/L4)',
    /Nessuno \/ L1 Debole \/ L2 Moderato \/ L3 Forte \/ L4 Estremo/.test(fonti) &&
    /RISK_LEVEL_THRESHOLDS/.test(fonti) && /20\/50\/90\/130/.test(fonti) && /20\/45\/80\/110/.test(fonti) &&
    /10\/25\/40\/50/.test(fonti) && /40\/60\/80\/100/.test(fonti) && /1000\/200\/50\/20/.test(fonti) &&
    !/probabilit/.test(fonti) && !/20-60%/.test(fonti) && !/0\.2-1 mm/.test(fonti));
}

// A5 DPC minNativeZoom/bounds + preload
ok('A5: DPC provider minNativeZoom 5 + bounds [[35,6],[48,20]] + skip tile 403 (z6/z7, misurati su 3 slot); Radar Player e LIVE propagano minNativeZoom/bounds e saltano i tile fuori copertura',
  /'dpc': \{[\s\S]{0,500}maxNativeZoom: 7,[\s\S]{0,400}minNativeZoom: 5,[\s\S]{0,120}bounds: \[\[35, 6\], \[48, 20\]\],/.test(src) &&
  /var DPC_SKIP_TILES = \{[\s\S]{0,120}6: \{ '33,25': 1, '35,22': 1 \},[\s\S]{0,300}7: \{ '66,44': 1, '66,50': 1, '67,50': 1, '69,44': 1,[\s\S]{0,200}'71,50': 1 \}/.test(src) &&
  /function dpcTileAllowed\(z, x, y\) \{[\s\S]{0,120}var m = DPC_SKIP_TILES\[z\];/.test(src) &&
  /DPCRadarLayer = L\.TileLayer\.extend\(\{[\s\S]{0,240}_isValidTile: function\(coords\) \{[\s\S]{0,240}return L\.TileLayer\.prototype\._isValidTile\.call\(this, coords\);/.test(src) &&
  /function getDPCSkipLayerClass\(\) \{[\s\S]{0,500}_isValidTile: function\(coords\)/.test(src) &&
  /var xyzOpts = \{[\s\S]{0,260}minNativeZoom: p\.minNativeZoom \|\| 0,[\s\S]{0,120}bounds: p\.bounds \|\| undefined,/.test(src) &&
  /var _liveTileOpts = \{[\s\S]{0,360}minNativeZoom: _lp\.minNativeZoom \|\| 0,[\s\S]{0,120}bounds: _lp\.bounds \|\| undefined,/.test(src) &&
  /if \(_lp\.id === 'dpc' && typeof getDPCSkipLayerClass === 'function'\) \{\s*\n\s*liveRadarLayer = new \(getDPCSkipLayerClass\(\)\)\(url, _liveTileOpts\)/.test(src));
ok('A5b: preload radarPrepBuild salta z<minNativeZoom e filtra i tile fuori bounds; preload timeline fa lo stesso',
  /function radarPrepBuild\(ri, p, pb, vpKey\) \{[\s\S]{0,900}var minNZ = \(p && p\.minNativeZoom\) \? p\.minNativeZoom : 0;[\s\S]{0,220}if \(z < minNZ\) \{ st\.ready = true; return st; \}/.test(src) &&
  /function radarPrepBuild[\s\S]{0,2600}function _tileInBounds\(zb, xb, yb\)[\s\S]{0,1600}if \(_tileInBounds\(z, x, y\)\) tiles\.push\(\[x, y\]\);/.test(src) &&
  /var _minNZ = \(_p && _p\.minNativeZoom\) \? _p\.minNativeZoom : 0;[\s\S]{0,300}if \(_p\.type === 'xyz' && z >= _minNZ\)/.test(src) &&
  /function _tileInPBounds\(zb, xb, yb\)[\s\S]{0,1800}if \(!_tileInPBounds\(z, x, y\)\) continue;/.test(src) &&
  /function _tileInBounds\(zb, xb, yb\) \{\s*\n\s*if \(p && p\.id === 'dpc' && typeof dpcTileAllowed === 'function' && !dpcTileAllowed\(zb, xb, yb\)\) return false;/.test(src) &&
  /function _tileInPBounds\(zb, xb, yb\) \{\s*\n\s*if \(_p && _p\.id === 'dpc' && typeof dpcTileAllowed === 'function' && !dpcTileAllowed\(zb, xb, yb\)\) return false;/.test(src));
ok('A5c: fm2-rendered index.json 404 memorizzato per regione (fmWebpIndexMissing) e non ripetuto a ogni poll',
  /var fmWebpIndexMissing = \{\};/.test(src) &&
  /if \(!fmWebpIndexLoading && !fmWebpIndexMissing\[region\]\) \{[\s\S]{0,250}if \(idxRes && idxRes\.status === 404\) fmWebpIndexMissing\[region\] = true;/.test(src) &&
  /if \(fmWebpIndexMissing\[serverRegion\]\) \{\s*\n\s*if \(cb\) cb\(new Error\('HTTP 404'\)\);[\s\S]{0,200}\}/.test(src) &&
  /if \(r && r\.status === 404\) fmWebpIndexMissing\[serverRegion\] = true;/.test(src));
ok('A5d: preload worker/core N1 lazy: chiamato in nowcastProductOn, NON piu\' in nowcastBoot',
  /function nowcastProductOn\(\) \{[\s\S]{0,320}nowcastClientPreconnect\(\);[\s\S]{0,220}nowcastClientPreloadAssets\(\);/.test(src) &&
  !/function nowcastBoot\(\) \{\s*\n\s*if \(typeof nowcastClientPreloadAssets === 'function'\) nowcastClientPreloadAssets\(\);/.test(src));

// A6 footer Mare + easter egg
{
  const fb = (src.match(/footer\.innerHTML = 'MeteoRisk[\s\S]{0,1300}document\.body\.appendChild\(footer\)/) || [''])[0];
  ok('A6: footer Pro con link stabile <a href="mare/">Mare</a> + uovo easter egg',
    /<a href="mare\/" title="Apri la pagina Mare completa[^>]*>Mare<\/a>/.test(fb) &&
    /id="easter-egg"/.test(fb) && src.includes("id=\"mare-panel\""));
  ok('A6b: easter egg La Caletta: crackEgg sposta #btn-caletta in #product-select-row visibile; admin1 Lazio (non Sardegna)',
    /var row = document\.getElementById\('product-select-row'\);[\s\S]{0,220}row\.appendChild\(btn\);/.test(src) &&
    /id="btn-caletta"[^>]*onclick="showCaletta\(\)"/.test(src) &&
    /admin1: 'Lazio'/.test(src) && !/admin1: 'Sardegna'/.test(src));
}

// A7 legenda Rischio complessivo: nota soglie non validate
ok('A7: legenda Rischio complessivo: nota esplicita che la regola temporali L2 (K/TT/SWEAT/PWAT/theta-e/lapse) usa soglie ingegneristiche non validate sul Mediterraneo',
  /Nota: la regola &laquo;temporali possibili&raquo; L2 basata sugli indici convettivi \(K-index, Total Totals, SWEAT, PWAT, theta-e, lapse rate\) usa soglie ingegneristiche non validate sul Mediterraneo/.test(src));

// ------------------------------------------------------------------ B. VM MRIStale banner
console.log('\nB. VM - BANNER STALENESS (MRIStale)');
{
  const i0 = src.indexOf('const THRESHOLDS_MIN = {');
  const i1 = src.indexOf('async function bootstrapFetch()');
  ok('B0: blocco MRIStale estraibile dal sorgente', i0 > 0 && i1 > i0);
  const mod = src.slice(i0, i1);

  function makeEl(id, attrs = {}) {
    return {
      id, style: {}, hidden: true, textContent: '', innerHTML: '', title: '', attrs: { ...attrs },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
      removeAttribute(k) { delete this.attrs[k]; },
      appendChild() { },
      insertBefore() { }
    };
  }
  function mkCtx(nowMs, clientState) {
    const els = {
      'stale-banner': makeEl('stale-banner'),
      'stale-chip': makeEl('stale-chip'),
      'nowcast-client-badge': makeEl('nowcast-client-badge', { 'data-state': clientState || 'off' })
    };
    const body = { children: [], appendChild(el) { this.children.push(el); els[el.id] = el; } };
    const card = { parentNode: { insertBefore() { } } };
    const document = {
      body,
      getElementById(id) { return els[id] || null; },
      createElement(tag) { return makeEl(''); },
      querySelector(sel) { return sel === '.map-card' ? card : null; },
      addEventListener() { }
    };
    const win = { nowcastClient: null };
    const ctx = { document, window: win, console, Date, Map, Math, isFinite, isNaN, parseFloat, String, Number, JSON,
      NOW: nowMs, _els: els };
    vm.createContext(ctx);
    vm.runInContext('Date.now = function(){ return NOW; };', ctx);
    vm.runInContext(mod, ctx);
    return ctx;
  }

  // B1 fresco -> nessun banner e badge nascosto
  {
    const NOW = Date.parse('2026-12-29T22:15:00Z');
    const c = mkCtx(NOW, 'off');
    c.NOW = NOW;
    vm.runInContext("track('radar','2026-12-29T22:05:00Z','Radar DPC'); track('meteo','2026-12-29T22:08:00Z','Dataset meteo'); track('nowcast','2026-12-29T22:15:00Z','Nowcast');", c);
    const b = c._els['stale-banner'];
    const badge = c._els['stale-badge'];
    ok('B1: fresco (radar 10 min, nowcast 0 min) -> banner hidden, testo vuoto, nessun data-level; badge fisso nascosto',
      b.hidden === true && b.textContent === '' && b.getAttribute('data-level') === null &&
      badge && badge.style.display === 'none', JSON.stringify({ hidden: b.hidden, txt: b.textContent, bd: badge && badge.style.display }));
  }

  // B2 32h 4 min + fallback server
  {
    const NOW = Date.parse('2026-12-29T22:15:00Z');
    const c = mkCtx(NOW, 'fallback');
    c.NOW = NOW;
    vm.runInContext("track('radar','2026-12-28T14:11:00Z','Radar DPC'); track('meteo','2026-12-29T22:08:00Z','Dataset meteo'); track('nowcast','2026-12-28T14:11:00Z','Nowcast');", c);
    const b = c._els['stale-banner'];
    const badge = c._els['stale-badge'];
    ok('B2: stale 32 h 4 min + fallback server -> banner visibile ROSSO, HH:MM UTC, "32 h 4 min fa", "(fallback server)", mai "1923 min fa"',
      b.hidden === false && b.getAttribute('data-level') === 'red' &&
      b.textContent === 'Dati radar fermi alle 14:11 UTC (32 h 4 min fa) \u2014 il nowcast non \u00e8 aggiornato (fallback server).' &&
      !/1923/.test(b.textContent), b.textContent);
    ok('B2b: badge fisso visibile solo in stale, livello rosso e testo in h/min',
      badge && badge.style.display === 'block' && badge.getAttribute('data-level') === 'red' &&
      /Radar DPC: aggiornato 32 h 4 min fa/.test(badge.innerHTML) && !/1923/.test(badge.innerHTML), badge && badge.innerHTML);
  }

  // B3 stale server + N1 attivo -> variante N1 e slot server non mascherato
  {
    const NOW = Date.parse('2026-12-29T22:15:00Z');
    const c = mkCtx(NOW, 'active');
    c.NOW = NOW;
    vm.runInContext("track('radar','2026-12-28T14:11:00Z','Radar DPC'); track('nowcast','2026-12-28T14:11:00Z','Nowcast');", c);
    const b = c._els['stale-banner'];
    ok('B3: stale server + N1 browser attivo -> banner visibile variante N1 (server fermo, N1 aggiornato, probabilita/nuvole del server no)',
      b.hidden === false && b.getAttribute('data-level') === 'red' &&
      b.textContent === 'Dati radar del server fermi alle 14:11 UTC (32 h 4 min fa) \u2014 N1 del browser aggiornato, probabilit\u00e0 e nuvole del server no.',
      b.textContent);
  }

  // B4 solo nowcast fermo, radar fresco -> ambra
  {
    const NOW = Date.parse('2026-12-29T22:15:00Z');
    const c = mkCtx(NOW, 'off');
    c.NOW = NOW;
    vm.runInContext("track('radar','2026-12-29T22:05:00Z','Radar DPC'); track('nowcast','2026-12-29T21:40:00Z','Nowcast');", c);
    const b = c._els['stale-banner'];
    ok('B4: radar fresco + solo nowcast fermo da 35 min -> banner ambra "Nowcast del server fermo alle 21:40 UTC (35 min fa)"',
      b.hidden === false && b.getAttribute('data-level') === 'amber' &&
      b.textContent === 'Nowcast del server fermo alle 21:40 UTC (35 min fa) \u2014 probabilit\u00e0 e nuvole non aggiornate.',
      b.textContent);
  }

  // B5 nessun timestamp / 404 -> nessun banner, nessuna eccezione
  {
    const c = mkCtx(Date.parse('2026-12-29T22:15:00Z'), 'off');
    let threw = false;
    try { vm.runInContext("track('radar', null, 'Radar DPC'); track('nowcast', undefined, 'Nowcast'); render();", c); }
    catch (e) { threw = true; }
    const b = c._els['stale-banner'];
    ok('B5: timestamp assenti/404 -> nessun banner, nessuna eccezione', !threw && b.hidden === true && b.textContent === '');
  }

  // B6 formato eta'
  {
    const c = mkCtx(Date.parse('2026-12-29T22:15:00Z'), 'off');
    c.NOW = Date.parse('2026-12-29T22:15:00Z');
    const t = vm.runInContext("ageShort(Date.now() - (32 * 60 + 4) * 60000)", c);
    const t2 = vm.runInContext("ageShort(Date.now() - 5 * 60000)", c);
    ok('B6: ageShort in h/min ("32 h 4 min fa", "5 min fa"), mai minuti totali',
      t === '32 h 4 min fa' && t2 === '5 min fa', t + ' | ' + t2);
  }
}

// ------------------------------------------------------------------ C. VM nowcast slot label
console.log('\nC. VM - #nowcast-slot (server primario, N1 accanto, eta h/min)');
{
  const start = src.indexOf('    function nowcastAgeLabel(ms) {');
  const end = src.indexOf("    // Ricarica i WebP con cache:'reload'", start);
  const block = start >= 0 && end > start ? src.slice(start, end) : '';
  const isoMatch = src.match(/    function nowcastClientSlotIso\(ms\) \{[\s\S]*?\n    \}/);
  const isoFn = isoMatch ? isoMatch[0] : '';
  ok('C0: funzioni nowcastSlotLabel/UpdateSlot/nowcastClientSlotIso estraibili', block.length > 500 && isoFn.length > 40);

  function mkSlotCtx(nowMs, data, clientResult) {
    const slotEl = {
      textContent: '', title: '', attrs: {},
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
      removeAttribute(k) { delete this.attrs[k]; }
    };
    const ctx = {
      NOW: nowMs, NOWCAST_STALE_MIN: 30,
      nowcastState: { data }, nowcastClient: { result: clientResult || null },
      document: { getElementById(id) { return id === 'nowcast-slot' ? slotEl : null; } },
      console, Date, Math, isNaN, isFinite, String, Number, JSON, _slotEl: slotEl
    };
    vm.createContext(ctx);
    vm.runInContext('Date.now = function(){ return NOW; };', ctx);
    vm.runInContext(isoFn + '\n' + block, ctx);
    return ctx;
  }

  const NOW = Date.parse('2026-12-29T22:15:00Z');
  // C1 fresh + N1 piu' recente: server primario, N1 accanto, nessun data-stale
  {
    const c = mkSlotCtx(NOW,
      { source_slot: '2026-12-29T22:10:00Z', gap_minutes: [] },
      { slotMs: Date.parse('2026-12-29T22:15:00Z') });
    vm.runInContext('nowcastUpdateSlot();', c);
    const el = c._slotEl;
    ok('C1: fresco con N1 piu\' recente -> "slot 22:10 UTC · N1 slot 22:15 UTC", nessun data-stale, nessun "dati fermi"',
      el.textContent === 'slot 22:10 UTC \u00b7 N1 slot 22:15 UTC' && el.getAttribute('data-stale') === null &&
      !/dati fermi/.test(el.textContent), el.textContent);
  }
  // C2 stale 32 h 4 min + N1 attivo: slot server resta primario, stato rosso, eta' h/min
  {
    const c = mkSlotCtx(NOW,
      { source_slot: '2026-12-28T14:11:00Z', gap_minutes: [] },
      { slotMs: Date.parse('2026-12-29T22:15:00Z') });
    vm.runInContext('nowcastUpdateSlot();', c);
    const el = c._slotEl;
    ok('C2: stale 32 h 4 min + N1 attivo -> slot server 14:11 UTC primario + "N1 slot 22:15 UTC", "dati fermi", "32 h 4 min fa" (mai 1923 min fa), data-stale=red',
      /^slot 14:11 UTC \u00b7 N1 slot 22:15 UTC \u00b7 dati fermi \u00b7 32 h 4 min fa$/.test(el.textContent) &&
      !/1923/.test(el.textContent) && el.getAttribute('data-stale') === 'red' &&
      /fermo da 32 h 4 min fa/.test(el.title), el.textContent + ' | ' + el.title);
  }
  // C3 stale 45 min (<=60): ambra, minuti
  {
    const c = mkSlotCtx(NOW,
      { source_slot: '2026-12-29T21:30:00Z', gap_minutes: [] }, null);
    vm.runInContext('nowcastUpdateSlot();', c);
    const el = c._slotEl;
    ok('C3: stale 45 min -> slot 21:30 UTC, "dati fermi", "45 min fa", data-stale=amber',
      el.textContent === 'slot 21:30 UTC \u00b7 dati fermi \u00b7 45 min fa' && el.getAttribute('data-stale') === 'amber', el.textContent);
  }
  // C4 testo esplicito "aggiorno..." non mostra data-stale
  {
    const c = mkSlotCtx(NOW, { source_slot: '2026-12-28T14:11:00Z' }, null);
    vm.runInContext("nowcastUpdateSlot('aggiorno\u2026');", c);
    const el = c._slotEl;
    ok('C4: testo transitorio "aggiorno..." senza data-stale residuo', el.textContent === 'aggiorno\u2026' && el.getAttribute('data-stale') === null);
  }
}

// ------------------------------------------------------------------ D. RELEASE
console.log('\nD. RELEASE ATTIVA 1.3.2.41 (BUILD 304)');
{
  const APP_VER = appVersion();
  ok('D1: versione attiva 1.3.2.41 BUILD 304 (APP_VERSION, APP_FILE, VERSION head, NOTE, changelog); 1.3.2.40 storico ancora presente',
    APP_VER === '1.3.2.41' && appHtmlName() === 'mri-light-1.3.2.41.html' &&
    src.includes("const APP_VERSION = '1.3.2.41';") &&
    /^VERSION=1\.3\.2\.41\nBUILD=304\nDATE=2026-12-31\nAPP_FILE=mri-light-1\.3\.2\.41\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.41\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=304\nRELEASE_TYPE=release\nDATE=2026-12-31\nNOTE=Release 1\.3\.2\.41 BUILD=304/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.41', date: '2026-12-31', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.41, BUILD 304\): LEGENDA CON L1 DEBOLE E NEBBIA RICALIBRATA/.test(src) &&
    /CLIENT \(1\.3\.2\.40, BUILD 303\): CHIUSURA DEI 4 FINDING CLIENT APERTI/.test(src) && /CLIENT \(1\.3\.2\.39, BUILD 302\): PIOGGE PREVISTE - NCEP GFS 0\.013 CON QUOTA NEVE/.test(src));
  ok('D2: sw.js CACHE_NAME = mri-1.3.2.41; html 1.3.2.41 presente, 1.3.2.40 rimosso; storico 1.3.2.40 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.41';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.40';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.41.html')) &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')) &&
    /VERSION=1\.3\.2\.40\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=303/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.40', date: '2026-12-30', changes: \[/.test(src));
  ok('D3: html LF, nessun BOM', !src.includes('\r') && !src.startsWith('\ufeff'));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
