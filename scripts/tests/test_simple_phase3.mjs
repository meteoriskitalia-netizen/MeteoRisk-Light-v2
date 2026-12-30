#!/usr/bin/env node
// TEST SIMPLE 2.1 - FASE 3: guida, accessibilita', Leaflet locale, rischi
// semplificati, permalink, Service Worker/offline, nowcast limitato a +60.
// Nessuna rete: file reali del working tree + fixture sintetiche.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = path.join(ROOT, 'simple', 'index.html');
const html = fs.readFileSync(HTML_PATH, 'utf8');
const RAW_HTML = fs.readFileSync(HTML_PATH);
const SW_PATH = path.join(ROOT, 'simple', 'sw.js');
const OFFLINE_PATH = path.join(ROOT, 'simple', 'offline.html');
const VENDOR = path.join(ROOT, 'simple', 'vendor', 'leaflet');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' — ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function exists(rel) { return fs.existsSync(path.join(ROOT, rel)); }
function readJson(rel) { return JSON.parse(fs.readFileSync(path.join(ROOT, rel), 'utf8')); }

const m = /<script id="simple-formatters">([\s\S]*?)<\/script>/.exec(html);
failFast('blocco <script id="simple-formatters"> non trovato', !!m);
const ctx = { window: {}, Intl, Math, Date, isFinite, parseInt, URLSearchParams };
vm.runInNewContext(m[1], ctx);
const F = ctx.SimpleFmt || ctx.window.SimpleFmt;
failFast('SimpleFmt non esposto', F && typeof F.riskForDay === 'function' && typeof F.parseSimpleState === 'function');

// ---------- 1. rischi semplificati: soglie, nd, max ----------
{
  console.log('1. Rischi semplificati (riskForDay / riskSummaryText)');
  const base = { precip_sum: 0, gusts: 0, wind_max: 0, thunder_hours: 0, snow_hours: 0, temp_max: 20, temp_min: 10 };
  const r0 = F.riskForDay(base);
  ok('giorno sotto soglia: 5 pericoli, maxLevel 0, label Nessuno, allNd false',
    r0.hazards.length === 5 && r0.hazards.map((h) => h.key).join(',') === 'rain,wind,thunder,snow,temp' &&
    r0.maxLevel === 0 && r0.label === 'Nessuno' && r0.allNd === false && r0.anyNd === false, r0.label);
  const r = (patch) => F.riskForDay(Object.assign({}, base, patch));
  ok('pioggia: 4,9=0 · 5=1 · 14,9=1 · 15=2 (confini)',
    r({ precip_sum: 4.9 }).hazards[0].level === 0 && r({ precip_sum: 5 }).hazards[0].level === 1 &&
    r({ precip_sum: 14.9 }).hazards[0].level === 1 && r({ precip_sum: 15 }).hazards[0].level === 2);
  ok('raffica: 39,9=0 · 40=1 · 60=2; vento usato solo se raffica null (29,9=0 · 30=1 · 50=2)',
    r({ gusts: 39.9 }).hazards[1].level === 0 && r({ gusts: 40 }).hazards[1].level === 1 && r({ gusts: 60 }).hazards[1].level === 2 &&
    r({ gusts: null, wind_max: 29.9 }).hazards[1].level === 0 && r({ gusts: null, wind_max: 30 }).hazards[1].level === 1 &&
    r({ gusts: null, wind_max: 50 }).hazards[1].level === 2 && /vento/.test(r({ gusts: null, wind_max: 30 }).hazards[1].valueText));
  ok('temporali e neve: 0/1 h=1 · 3 h=2', r({ thunder_hours: 0 }).hazards[2].level === 0 && r({ thunder_hours: 1 }).hazards[2].level === 1 &&
    r({ thunder_hours: 3 }).hazards[2].level === 2 && r({ snow_hours: 0 }).hazards[3].level === 0 && r({ snow_hours: 1 }).hazards[3].level === 1 &&
    r({ snow_hours: 3 }).hazards[3].level === 2);
  ok('caldo/freddo: 32/35 °C e 0/-5 °C (max fra i due)',
    r({ temp_max: 31.9 }).hazards[4].level === 0 && r({ temp_max: 32 }).hazards[4].level === 1 && r({ temp_max: 35 }).hazards[4].level === 2 &&
    r({ temp_min: 0 }).hazards[4].level === 1 && r({ temp_min: -5 }).hazards[4].level === 2 &&
    r({ temp_max: 36, temp_min: -6 }).hazards[4].level === 2);
  const rMax = r({ precip_sum: 20, snow_hours: 1 });
  ok('maxLevel = massimo tra pericoli e label Forte', rMax.maxLevel === 2 && rMax.label === 'Forte' && rMax.numericCount === 5);
  const nd = F.riskForDay({});
  ok('tutti null: allNd true, ndCount 5, maxLevel 0, label n.d., summary n.d. (nessun dato)',
    nd.allNd === true && nd.ndCount === 5 && nd.maxLevel === 0 && nd.label === 'n.d.' && F.riskSummaryText(nd) === 'n.d. (nessun dato)');
  const partial = F.riskForDay({ precip_sum: 18, gusts: 10, wind_max: 5, thunder_hours: null, snow_hours: 0, temp_max: 20, temp_min: 10 });
  ok('nd parziali contati (anyNd) e riportati nel riassunto',
    partial.anyNd === true && partial.ndCount === 1 && partial.maxLevel === 2 && /1 pericoli n\.d\./.test(F.riskSummaryText(partial)) &&
    /Pioggia forte \(18,0 mm\)/.test(F.riskSummaryText(partial)), F.riskSummaryText(partial));
  ok('soglie dichiarate nella funzione (commento) e nei testi HTML: non calibrate, non DPC',
    /non calibrate/.test(html) && /NON è il bollettino DPC/.test(html) && /Sperimentale, non validato/.test(html));
}

// ---------- 2. rischi sul dataset reale (solo campi gia' in memoria) ----------
{
  console.log('2. Rischi sul dataset reale');
  const prov = readJson('data/latest/meteorisk-provinces.json').provinces;
  let counts = [{ none: 0, moderate: 0, strong: 0, nd: 0 }, { none: 0, moderate: 0, strong: 0, nd: 0 }, { none: 0, moderate: 0, strong: 0, nd: 0 }];
  let valid = true;
  for (const p of prov) {
    for (let d = 0; d < 3; d++) {
      const r = F.riskForDay(p.days[d]);
      if (!r || !Array.isArray(r.hazards) || r.hazards.length !== 5) { valid = false; continue; }
      if (r.allNd) counts[d].nd++;
      else if (r.maxLevel >= 2) counts[d].strong++;
      else if (r.maxLevel >= 1) counts[d].moderate++;
      else counts[d].none++;
    }
  }
  ok('107 province x 3 giorni: riskForDay valido su tutti (5 pericoli)', valid && prov.length === 107);
  ok('conteggi per giorno sommano 107', counts.every((c) => c.none + c.moderate + c.strong + c.nd === 107),
    counts.map((c) => `L2=${c.strong} L1=${c.moderate} L0=${c.none} nd=${c.nd}`).join(' | '));
  ok('la mappa rischi non introduce nuovi file dati (usa meteorisk-provinces.json gia\' caricato)',
    !/DATA\.risks\b/.test(html) && !/risk[s]?\.json/.test(html) && /riskForProv\(prov\) \{ return F\.riskForDay\(prov && prov\.days/.test(html));
}

// ---------- 3. permalink: parser puro e stato in URL ----------
{
  console.log('3. Permalink (parseSimpleState + updatePermalink)');
  const s = F.parseSimpleState('?layer=radar&lat=45.07&lon=7.69&zoom=8&prov=to&day=2&var=rain3h&win=3h&slot=2026-12-30T16:55:00Z&tab=hour');
  ok('query completa normalizzata (layer, lat/lon/zoom, prov maiuscola, day, var, win, slot, tab)',
    s.layer === 'radar' && s.lat === 45.07 && s.lon === 7.69 && s.zoom === 8 && s.prov === 'TO' && s.day === 2 &&
    s.var === 'rain3h' && s.win === '3h' && s.slot === '2026-12-30T16:55:00Z' && s.tab === 'hour', JSON.stringify(s));
  const bad = F.parseSimpleState('?layer=evil&lat=10&lon=99&zoom=99&prov=XYZ&day=9&var=nope&win=5m&slot=%3Cscript%3E&tab=xx');
  ok('parametri non validi ignorati (niente layer/coordinate/slot iniettati)', Object.keys(bad).length === 0, JSON.stringify(bad));
  const empty = F.parseSimpleState('');
  ok('query vuota -> stato vuoto; layers ammessi elencati', Object.keys(empty).length === 0 &&
    F.PERMALINK_LAYERS.join(',') === 'precip,live,risks,hydro,radar,stations');
  ok('HTML: updatePermalink usa history.replaceState + URLSearchParams, chiavi layer/lat/lon/zoom/prov/slot/day/var/win/tab',
    /function updatePermalink\(\)/.test(html) && /history\.replaceState\(null, "", url\)/.test(html) && /new URLSearchParams\(\)/.test(html) &&
    /p\.set\("slot", iso\)/.test(html) && /p\.set\("prov", state\.selected\)/.test(html) && /p\.set\("var", state\.stationsVar\)/.test(html));
  ok('HTML: boot applica il permalink (layer, lat/lon/zoom, prov+tab, day, var/win, slot radar)',
    /setLayer\(PERMALINK\.layer \|\| "precip"\)/.test(html) && /PERMALINK\.lat != null && PERMALINK\.lon != null/.test(html) &&
    /PERMALINK\.prov && findProv\(PERMALINK\.prov\)/.test(html) && /pendingRadarSlot: PERMALINK\.layer === "radar" \? \(PERMALINK\.slot \|\| null\) : null/.test(html) &&
    /if \(state\.pendingRadarSlot && frames\.length\)/.test(html) && /PERMALINK\.var/.test(html) && /PERMALINK\.win/.test(html) && /PERMALINK\.day != null/.test(html));
  ok('HTML: Copia link (pulsante con title) + clipboard con fallback dichiarato',
    /id="share-link"[^>]*onclick="copyShareLink\(\)"[^>]*title="[^"]{20,}"/.test(html) && /function copyShareLink\(\)/.test(html) &&
    /navigator\.clipboard\.writeText\(url\)\.then\(ok, fail\)/.test(html) && /Copia automatica non disponibile/.test(html));
  ok('HTML: moveend aggiorna il permalink (debounce) senza pushState', /map\.on\("moveend", function \(\) \{ if \(state\.permalinkReady\)/.test(html));
}

// ---------- 4. Leaflet locale + licenza ----------
{
  console.log('4. Leaflet locale (vendor) e licenza');
  ok('HTML: CSS/JS Leaflet da vendor/leaflet/, zero unpkg/jsdelivr, zero integrity CDN',
    /<link rel="stylesheet" href="vendor\/leaflet\/leaflet\.css">/.test(html) && /<script src="vendor\/leaflet\/leaflet\.js"><\/script>/.test(html) &&
    !/unpkg\.com|cdn\.jsdelivr\.net/.test(html) && !/integrity="sha256-/.test(html));
  const files = ['leaflet.js', 'leaflet.css', 'LICENSE'];
  ok('file vendor presenti e non vuoti', files.every((f) => fs.existsSync(path.join(VENDOR, f)) && fs.statSync(path.join(VENDOR, f)).size > 0),
    files.map((f) => f + '=' + fs.statSync(path.join(VENDOR, f)).size).join(', '));
  const lic = fs.readFileSync(path.join(VENDOR, 'LICENSE'), 'utf8');
  ok('licenza Leaflet BSD-2-Clause inclusa nel vendor', /BSD-2-Clause/.test(lic) && /Redistribution and use in source and binary forms/.test(lic) &&
    /Vladimir Agafonkin/.test(lic));
  const geoLeaf = path.join(ROOT, 'data', 'geography', 'leaflet');
  const same = fs.existsSync(path.join(geoLeaf, 'leaflet.js')) &&
    fs.readFileSync(path.join(geoLeaf, 'leaflet.js')).equals(fs.readFileSync(path.join(VENDOR, 'leaflet.js'))) &&
    fs.readFileSync(path.join(geoLeaf, 'leaflet.css')).equals(fs.readFileSync(path.join(VENDOR, 'leaflet.css')));
  ok('vendor byte-identico alla copia locale giae\' nel repo (data/geography/leaflet, Leaflet 1.9.4)', same);
}

// ---------- 5. Service Worker dedicato + offline + build Pages ----------
{
  console.log('5. Service Worker / offline / deploy');
  const sw = fs.readFileSync(SW_PATH, 'utf8');
  ok('index.html registra il proprio sw.js con scope ./', /navigator\.serviceWorker\.register\("sw\.js", \{ scope: "\.\/" \}\)/.test(html) &&
    /function registerSimpleSW\(\)/.test(html) && /registerSimpleSW\(\);/.test(html));
  const mHtml = /SIMPLE_SW_CACHE = "([^"]+)"/.exec(html);
  const mSw = /var CACHE_NAME = '([^']+)'/.exec(sw);
  ok('cache name coerente tra pagina e sw.js (mri-simple-2.1.3) e distinta dalla cache Pro',
    mHtml && mSw && mHtml[1] === mSw[1] && mHtml[1] === 'mri-simple-2.1.3', mHtml && mHtml[1]);
  ok('sw.js: precache shell (index, offline, Leaflet locale), niente CDN, solo cache mri-simple-* rimosse',
    /SHELL_PATHS = \['\.\/', '\.\/index\.html', '\.\/offline\.html', '\.\/vendor\/leaflet\/leaflet\.css', '\.\/vendor\/leaflet\/leaflet\.js'\]/.test(sw) &&
    !/unpkg|jsdelivr|https?:\/\//.test(sw) && /name\.indexOf\(OWN_PREFIX\) !== 0 \|\| name === CACHE_NAME/.test(sw) && /var OWN_PREFIX = 'mri-simple-'/.test(sw));
  ok('sw.js: cross-origin (tile OSM, DPC, geocoding) non intercettato; navigazione network-first con fallback cache/offline',
    /if \(url\.origin !== self\.location\.origin\) return;/.test(sw) && /function navNetworkFirst/.test(sw) &&
    /cache\.match\(request, \{ ignoreSearch: true \}\)/.test(sw) && /function offlineDoc\(\)/.test(sw) && /function dataNetworkFirst/.test(sw));
  ok('simple/offline.html presente, in italiano, senza URL esterni, link a ./', fs.existsSync(OFFLINE_PATH) &&
    /<html lang="it">/.test(fs.readFileSync(OFFLINE_PATH, 'utf8')) && !/https?:\/\//.test(fs.readFileSync(OFFLINE_PATH, 'utf8')) &&
    /href="\.\/"/.test(fs.readFileSync(OFFLINE_PATH, 'utf8')));
  const buildScript = path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh');
  if (fs.existsSync(buildScript)) {
    const bs = fs.readFileSync(buildScript, 'utf8');
    ok('build_pages_site.sh copia simple/sw.js, simple/offline.html e simple/vendor in _site/simple/ (riga index.html intatta)',
      bs.includes('cp simple/index.html _site/simple/index.html') && bs.includes('cp simple/sw.js _site/simple/sw.js') &&
      bs.includes('cp simple/offline.html _site/simple/offline.html') && bs.includes('cp -R simple/vendor _site/simple/vendor'));
  } else {
    console.log('  [SKIP] build_pages_site.sh assente nel checkout');
  }
  ok('footer dichiara SW/offline, guida/permalink e rischi (nessun testo "non registra un Service Worker")',
    /Service Worker e offline/.test(html) && /Guida, stato e permalink/.test(html) && /Rischi \(semplificata\)/.test(html) &&
    !/non registra un Service Worker/.test(html));
}

// ---------- 6. Banner/guida accessibile + localStorage ----------
{
  console.log('6. Banner/guida');
  const iMain = html.indexOf('<main id="main">');
  const iIntro = html.indexOf('<section id="simple-intro"');
  const iControls = html.indexOf('<div class="controls" role="group"');
  ok('guida in flusso dentro <main>, prima dei controlli, non modale, hidden di default',
    iMain >= 0 && iIntro > iMain && iIntro < iControls &&
    /<section id="simple-intro" class="simple-intro" role="region" aria-labelledby="simple-intro-title" hidden>/.test(html));
  ok('guida: titolo h2, pulsanti Chiudi / Ho capito / Guida con title, aria-label su Chiudi',
    /<h2 id="simple-intro-title">/.test(html) && /id="simple-intro-close"[^>]*onclick="closeSimpleIntro\(\)"[^>]*title="[^"]+"[^>]*aria-label="Chiudi la guida"/.test(html) &&
    /id="simple-intro-ok"[^>]*onclick="closeSimpleIntro\(\)"[^>]*title="[^"]+"/.test(html) &&
    /id="simple-intro-reopen"[^>]*onclick="openSimpleIntro\(true\)"[^>]*title="[^"]+"/.test(html));
  ok('guida: contenuti (layer, osservato vs previsto, fonti, limiti non bollettino, n.d., tastiera, offline)',
    /osservati da radar DPC e centraline/.test(html) && /\+60 minuti/.test(html) && /Osservato<\/b>.*previsto/s.test(html) &&
    /non .* un bollettino di allerta/.test(html) && /Dipartimento della Protezione Civile/.test(html) && /<b>Rischi \(semplificata\)<\/b>/.test(html) &&
    /<b>n\.d\.<\/b>/.test(html) && /<b>Esc<\/b>/.test(html) && /Offline resta l'ultima copia in cache/.test(html));
  ok('localStorage: chiave mri.simpleIntro.v1 con try/catch (degrado dichiarato), primo avvio senza flag mostra la guida',
    /SIMPLE_STORAGE_KEY = "mri\.simpleIntro\.v1"/.test(html) && /function initSimpleIntro\(\)/.test(html) &&
    /try \{ seen = window\.localStorage\.getItem\(SIMPLE_STORAGE_KEY\) === "1"; \} catch \(e\) \{ seen = false; \}/.test(html) &&
    /try \{ window\.localStorage\.setItem\(SIMPLE_STORAGE_KEY, "1"\); \} catch \(e\) \{ \}/.test(html) && /initSimpleIntro\(\);/.test(html) &&
    /localStorage<\/code> \(<code>mri\.simpleIntro\.v1<\/code>\).*storage è disabilitato ricompare/s.test(html));
}

// ---------- 7. Accessibilita' estesa ----------
{
  console.log('7. Accessibilita estesa');
  ok('skip-link -> #main (tabindex=-1 e title impostati al boot via JS; markup esatto per test 13228), focus-visible',
    /<a class="skip" href="#main">Salta al contenuto<\/a>/.test(html) && /<main id="main">/.test(html) &&
    /mnEl\.setAttribute\("tabindex", "-1"\)/.test(html) && /skEl\.setAttribute\("title"/.test(html) &&
    /:focus-visible\{outline:2px solid #60a5fa;outline-offset:2px\}/.test(html));
  ok('ruoli: mappa e legenda region, controlli group, status aria-live, card dialog con aria-labelledby, card-close aria-label',
    /id="map-wrap" role="region" aria-label="Mappa interattiva"/.test(html) && /class="legend-bar" role="region" aria-label="Legenda"/.test(html) &&
    /<div class="controls" role="group" aria-label="Controlli della mappa">/.test(html) && /id="status" role="status" aria-live="polite"/.test(html) &&
    /<aside id="card" role="dialog" aria-labelledby="card-title">/.test(html) && /id="card-close"[^>]*aria-label="Chiudi il pannello di dettaglio"/.test(html) &&
    /id="app-mode-select"[^>]*aria-label="/.test(html));
  ok('tab: roving tabindex (0 attivo / -1 inattivi), onkeydown tabsKeyDown, frecce/Home/End + focus',
    /id="tab-d3"[^>]*role="tab" tabindex="0"/.test(html) && /id="tab-d7"[^>]*role="tab" tabindex="-1"/.test(html) &&
    /id="tab-hour"[^>]*role="tab" tabindex="-1"/.test(html) && /onkeydown="tabsKeyDown\(event\)"/.test(html) &&
    /if \(ev\.key === "ArrowRight"\) next = \(idx \+ 1\) % keys\.length;/.test(html) && /if \(ev\.key === "ArrowLeft"\)/.test(html) &&
    /else if \(ev\.key === "Home"\) next = 0;/.test(html) && /else if \(ev\.key === "End"\) next = keys\.length - 1;/.test(html) &&
    /btn\.setAttribute\("tabindex", on \? "0" : "-1"\);/.test(html));
  ok('Esc chiude in ordine geo-list, radar-detail, popup, scheda, guida (onGlobalKeyDown)',
    /function onGlobalKeyDown\(ev\) \{/.test(html) && /document\.addEventListener\("keydown", onGlobalKeyDown\);/.test(html) &&
    /classList\.contains\("open"\)\) \{ closeGeoList\(\)/.test(html) && /state\.map\.closePopup\(\);/.test(html) &&
    /closeCard\(\); ev\.preventDefault\(\); return;/.test(html) && /closeSimpleIntro\(\); ev\.preventDefault\(\); return;/.test(html));
  ok('font >= 11px e contrasto: fix live (10px -> 11px), app-title span e zoom disabilitato',
    /\.live-panel div,\.live-refresh,\.nc-lead,\.nc-meta,\.nc-stats\{font-size:11px\}/.test(html) &&
    /\.app-title span\{color:#94a3b8\}/.test(html) && /\.leaflet-control-zoom a\.leaflet-disabled\{color:#334155!important;background:#e2e8f0!important\}/.test(html));
  ok('rischi: controlli accessibili da tastiera (Giorno + Provincia select con label e title) e layer nel selettore',
    /<option value="risks">Rischi \(semplificata\)<\/option>/.test(html) && /<label for="risk-day-select">Giorno rischi<\/label>/.test(html) &&
    /<label for="risk-prov-select">Provincia<\/label>/.test(html) && /id="risk-prov-select"[^>]*title="[^"]{20,}"/.test(html) &&
    /id="risk-day-select"[^>]*title="[^"]{20,}"/.test(html) && /function renderRiskProvSelect\(\)/.test(html) && /function riskProvincePicked\(sigla\)/.test(html));
}

// ---------- 8. Rischi + nowcast +60: integrazione nel flusso della pagina ----------
{
  console.log('8. Integrazione rischi/nowcast/permali');
  ok('layer rischi: setLayer mostra #risk-wrap, renderRisks carica/colora province, refreshAll aggiorna se changedProv',
    /if \(rkw\) rkw\.style\.display = name === "risks" \? "" : "none";/.test(html) &&
    /if \(name === "risks"\) renderRisks\(\);/.test(html) && /function renderRisks\(\)/.test(html) &&
    /if \(state\.layer === "risks" && changedProv\) renderRisks\(\);/.test(html) && /if \(name !== "risks"\) clearRiskLayer\(\);/.test(html));
  ok('layer rischi: clic provincia apre la scheda con banner rischio, legenda e status dichiarano sperimentale/non DPC',
    /if \(!bannerText && state\.layer === "risks"\) \{ var provB = findProv\(sigla\); if \(provB\) bannerText = riskBannerText\(provB\); \}/.test(html) &&
    /Rischi SEMPLIFICATI e SPERIMENTALI \(non validati; soglie semplici dichiarate, non calibrate\)/.test(html) &&
    /non è il bollettino DPC/.test(html) && /if \(name !== "precip" && name !== "risks" && state\.selected\) closeCard\(\);/.test(html));
  ok('nowcast Simple limitato a +60: costante 60, filtro lead > 60, testi +60 (non +90 minuti)',
    /NOWCAST_MAX_LEAD_MIN=60;/.test(html) && /l\.lead_min>NOWCAST_MAX_LEAD_MIN/.test(html) && /F\.NOWCAST_MAX_LEAD_MIN === 60/.test('') === false &&
    /il nowcast copre fino a <b>\+60 minuti<\/b>/.test(html) && /nowcast \(fino a \+60 min\)/.test(html) && !/fino a <b>\+90 minuti<\/b>/.test(html) &&
    /limite mini-player Simple/.test(html));
  ok('file: index.html LF senza BOM/CR, nessun riferimento locale assoluto (127.0.0.1/file://)',
    !RAW_HTML.includes('\r') && !(RAW_HTML[0] === 0xef && RAW_HTML[1] === 0xbb && RAW_HTML[2] === 0xbf) &&
    !/http:\/\/127\.0\.0\.1|file:\/\//.test(html));
  ok('pesi dichiarati: HTML Fase 3 leggero (incremento raw rispetto a Fase 2B ~25 KB, nessun asset dati nuovo)',
    RAW_HTML.length < 270000, `${RAW_HTML.length} B raw`);
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
