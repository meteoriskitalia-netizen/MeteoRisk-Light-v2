#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - MOBILE N3/N6 RESTANTI + G3/G4 SATELLITE/MARE/TELECONNESSIONI/INDICI + RIFINITURE.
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
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 420) : ''}`);
  if (!cond) failures++;
}
function grabBlock(begin, end) {
  const i = src.indexOf(begin);
  const j = src.indexOf(end, i);
  return (i >= 0 && j > i) ? src.slice(i + begin.length, j) : '';
}
function grabFunction(name) {
  const start = src.indexOf('function ' + name + '(');
  if (start < 0) return '';
  let i = src.indexOf('{', start), depth = 0, j = i, inS = null, esc = false;
  for (; j < src.length; j++) {
    const c = src[j];
    if (inS) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === inS) inS = null; }
    else if (c === '"' || c === "'" || c === '`') inS = c;
    else if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { j++; break; } }
  }
  return src.slice(start, j);
}

// ------------------------------------------------------------------ A. RELEASE
console.log('A. RELEASE 1.3.2.39 (BUILD 302)');
{
  const APP_VER = appVersion();
  ok('A1: versione attiva 1.3.2.39 BUILD 302 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.39' && appHtmlName() === 'mri-light-1.3.2.39.html' &&
    src.includes("const APP_VERSION = '1.3.2.39';") &&
    /^VERSION=1\.3\.2\.39\nBUILD=302\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.39\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.39\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=302\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.39 BUILD=302/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.39', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.39, BUILD 302\): PIOGGE PREVISTE - NCEP GFS 0\.013 CON QUOTA NEVE/.test(src));
  ok('A2: sw.js CACHE_NAME mri-1.3.2.39; html 1.3.2.39 presente, 1.3.2.38 rimosso; storico 1.3.2.38 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.39';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.38';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.39.html')) && !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.38.html')) &&
    /VERSION=1\.3\.2\.38\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=301/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.38', date: '2026-12-30', changes: \[/.test(src));
  ok('A3: html LF, nessun BOM', !src.includes('\r') && !src.startsWith('\ufeff'));
  const bs = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');
  ok('A4: script canonico di deploy cita 1.3.2.39 (nessuna nuova copia _site), copia data/latest NON annidata, resta invocato dai 4 workflow',
    bs.includes('1.3.2.39') && bs.includes('data_reliability.json') && bs.includes('model_comparison.json') &&
    bs.includes('cp -R data/latest/. _site/data/latest/') && !bs.includes('cp -R data/latest _site/data/latest;') &&
    ['deploy-pages.yml', 'radar-engine.yml', 'update-weather-data.yml', 'nowcast-frame.yml'].every(w => {
      const t = fs.readFileSync(path.join(ROOT, '.github', 'workflows', w), 'utf8');
      return t.includes('bash scripts/deploy/build_pages_site.sh');
    }));
  const ua = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'UNCERTAINTY_AUDIT.json'), 'utf8'));
  ok('A5: docs/UNCERTAINTY_AUDIT.json rigenerato su 1.3.2.39 BUILD 302',
    ua.schema === 'meteorisk.uncertainty_audit/1' && ua.generated_from && ua.generated_from.app_version === '1.3.2.39' &&
    ua.generated_from.build === 302 && ua.generated_from.app_file === 'mri-light-1.3.2.39.html' &&
    ua.nowcast_ensemble && ua.nowcast_ensemble.payload && ua.nowcast_ensemble.payload.images_present_on_disk === 60 && ua.nowcast_ensemble.payload.leads_count === 12);
}

// ------------------------------------------------------------------ B. MOBILE N3/N6
console.log('\nB. MOBILE N3/N6 (header compatto, Livelli, legenda a foglio, tooltip touch)');
{
  ok('B1: N3 header compatto mobile (<=767): griglia 2 righe, sottotitolo + live-tag + modalita nascosti, help 44, Altro 44',
    /<style id="ui-fix-1-3-2-30">/.test(src) &&
    /@media \(max-width:767px\) \{[\s\S]{0,400}\.app-header \{ display:block; margin-bottom:6px; \}/.test(src) &&
    /\.app-title p \{ display:none; \}/.test(src) && /\.app-title h1 \.live-tag \{ display:none; \}/.test(src) &&
    /\.app-mode \{ display:none !important; \}/.test(src) &&
    /#help-btn \{ top:10px; right:10px; width:44px !important; height:44px !important;/.test(src) &&
    /#mob-header-alt \{ display:inline-flex;[^}]*min-width:44px;[^}]*height:44px;/.test(src) &&
    /id="mob-header-alt"[^>]*aria-haspopup="dialog"[^>]*aria-controls="mob-sheet"[^>]*onclick="mobSheetOpen\(\)"/.test(src) &&
    /\.day-btn \{ min-height:44px !important; padding:6px 8px; font-size:12px !important; \}/.test(src));
  ok('B2: giorno Oggi/Domani/Dopodomani con aria-pressed statico e sincronizzato in selectDay; foglio Altro ha "Cos\'e MeteoRisk?"',
    /id="btn-d0"[^>]*aria-pressed="true"/.test(src) && /id="btn-d1"[^>]*aria-pressed="false"/.test(src) &&
    /id="btn-d2"[^>]*aria-pressed="false"/.test(src) &&
    /btn\.setAttribute\('aria-pressed', i === uiIdx \? 'true' : 'false'\)/.test(grabFunction('selectDay')) &&
    /id="mob-sheet-intro"[^>]*onclick="mobSheetIntro\(\)"/.test(src) && /function mobSheetIntro\(\)/.test(src) &&
    /mriIntroBannerShow\(\)/.test(grabFunction('mobSheetIntro')));
  ok('B3: N3 pulsante Livelli 44x44 apre/chiude il pannello switch (chiusura tap fuori/ESC), mobile nasconde gli switch',
    /<button type="button" id="map-layers-btn" aria-controls="map-corner-switches" aria-expanded="false"[^>]*onclick="toggleMapLayersMenu\(\)">Livelli<\/button>/.test(src) &&
    /<div class="map-corner-switches" id="map-corner-switches">/.test(src) &&
    /#map-layers-btn \{ display:inline-flex;[^}]*min-width:44px; min-height:44px;/.test(src) &&
    /\.map-card \.map-corner-switches \{ display:none; \}/.test(src) &&
    /body\.layers-open \.map-card \.map-corner-switches \{ display:flex;/.test(src) &&
    /window\.toggleMapLayersMenu = function \(force\)/.test(src) &&
    /t\.closest\('#map-corner-switches'\) \|\| t\.closest\('#map-layers-btn'\)/.test(src) &&
    /layers-open'\)\) window\.toggleMapLayersMenu\(false\)/.test(src));
  ok('B4: N6 legenda a foglio su mobile: pulsante Legenda 44, foglio fisso con aria-expanded, sync su renderLegend (MutationObserver)',
    /<button type="button" id="legend-sheet-btn" aria-controls="legend-container" aria-expanded="false" hidden onclick="toggleLegendSheet\(\)">Legenda<\/button>/.test(src) &&
    /#legend-sheet-btn:not\(\[hidden\]\) \{ display:inline-flex;[^}]*min-height:44px;/.test(src) &&
    /body\.legend-sheet-open #legend-container \{ display:block !important; position:fixed;/.test(src) &&
    /#legend-container \{ display:none !important; \}/.test(src) &&
    /#legend-container \.legend-chip \{ font-size:12px !important; \}/.test(src) &&
    /window\.toggleLegendSheet = function \(force\)/.test(src) &&
    /function syncMobileLegendUi\(\)/.test(src) &&
    /new MutationObserver\(syncMobileLegendUi\)\.observe\(lg,/.test(src) &&
    /class="legend-chip"/.test(src.slice(src.indexOf('function renderLegend()'), src.indexOf('function toggleBadgeLegend'))));
  ok('B5: N6 tooltip touch: #touch-tip + tap apre/chiude su [title] informativi, badge legend al tocco, chiudi popup 44x44',
    /<div id="touch-tip" role="tooltip" hidden><\/div>/.test(src) &&
    /if \(_tipOwner === owner\) \{ closeTouchTip\(\); _tipOwner = null; return; \}/.test(src) &&
    /var interactive = t\.closest\('button, a, input, select, textarea, summary, label, \[role="button"\], \[role="tab"\]'\);/.test(src) &&
    /bar\.addEventListener\('click', function\(e\) \{/.test(src) &&
    /__mriBadgeTipDocBound/.test(src) &&
    /\.leaflet-popup-close-button \{ width:44px !important; height:44px !important;/.test(src) &&
    /#caletta-popup \.close-caletta \{ width:44px !important; height:44px !important;/.test(src));
  ok('B6: regressione N1/N2: #mob-nav 5 voci, #mob-sheet dialog 9 prodotti + intro, select 48/16 e barra intatti',
    /<nav id="mob-nav" role="navigation" aria-label="Sezioni principali">/.test(src) &&
    (src.match(/class="mob-nav-btn"/g) || []).length === 5 &&
    /<div id="mob-sheet" role="dialog" aria-modal="true" aria-labelledby="mob-sheet-title" hidden>/.test(src) &&
    (src.match(/<button type="button" class="ms-item" data-sheet-product="/g) || []).length === 10 && /* 1.3.2.39: + Diagnostica scientifica */
    /#product-select, #metric-select \{ min-height:48px !important; font-size:16px !important; \}/.test(src) &&
    /function mobNavSync\(\)/.test(src) && /function mobSheetOpen\(\)/.test(src) && /function mobSheetKey\(e\)/.test(src));
}

// ------------------------------------------------------------------ C. G3/G4 CLIENT
console.log('\nC. G3/G4 ESTENSIONI CLIENT (satellite, mare, teleconnessioni, indici)');
{
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'DATA_RELIABILITY_STATUS.json'), 'utf8'));
  const relBlock = grabBlock('//#pure# BEGIN dataReliability', '//#pure# END dataReliability');
  const prodBlock = grabBlock('//#pure# BEGIN productStatus', '//#pure# END productStatus');
  const ctx = { console, Math, JSON, String, Number, Date, isFinite, isNaN, Array, Object };
  vm.createContext(ctx);
  vm.runInContext('var DATA_REL_STALE_H = 6;\nvar dataRelState = {data:null,promise:null,error:""};\n' + relBlock + '\n' + prodBlock, ctx);
  const lvl = (id) => doc.sources.find(s => s.id === id).level;
  const dsMare = ctx.productStatusDataStatus(doc, 'mare_mareggiate', Date.now());
  ok('C1: productStatusDataStatus: schema meteorisk.data_status/1, livello dal documento (mare_mareggiate/teleconn/indici), nessun livello inventato',
    dsMare && dsMare.schema === 'meteorisk.data_status/1' && dsMare.source_id === 'marine_forecast' &&
    dsMare.reliability_level === lvl('marine_forecast') && dsMare.reliability_available === true &&
    dsMare.fallback_active === false && dsMare.evaluated_at === doc.evaluated_at &&
    ctx.productStatusDataStatus(doc, 'teleconn', Date.now()).reliability_level === lvl('climate_teleconnections') &&
    ctx.productStatusDataStatus(doc, 'indici', Date.now()).reliability_level === lvl('forecast_openmeteo') &&
    ctx.productStatusDataStatus(doc, 'sources', Date.now()) === null);
  const dsNo = ctx.productStatusDataStatus(null, 'indici', Date.now());
  ok('C2: senza documento di affidabilita: reliability_available false e reliability_level null; productStatusInlineHtml con livello e eta',
    dsNo && dsNo.reliability_available === false && dsNo.reliability_level === null &&
    /Affidabilit\\u00E0 dato: /.test(grabFunction('productStatusInlineHtml')) &&
    ctx.productStatusInlineHtml(doc, 'rischi', Date.parse(doc.evaluated_at) + 60000).includes('Affidabilit') &&
    ctx.productStatusInlineHtml(null, 'rischi', Date.now()) === '');
  ok('C3: markup e render stato dato per Mare (#mare-data-status), Teleconnessioni (#tele-data-status), Satellite (#sat-data-status), Indici (#indici-data-status)',
    /id="mare-data-status"/.test(src) && /function mareShowDataStatus\(data\)/.test(src) &&
    /mareShowDataStatus\(data\)/.test(grabFunction('mareMetricActivate')) &&
    /id="tele-data-status"/.test(src) && /_tds\.reliability_level/.test(grabFunction('teleRenderPanel')) &&
    /id="sat-data-status"/.test(src) && /function updateSatDataStatus\(data\)/.test(src) &&
    /updateSatDataStatus\(data\)/.test(grabFunction('loadSatelliteManifest')) &&
    /id="indici-data-status"/.test(src) && /res\.data_status = productStatusDataStatus\(_rdoc, 'indici', Date\.now\(\)\)/.test(grabFunction('indiciRender')) &&
    /res\.fallback = \{ schema: 'meteorisk\.fallback\/1', active: false, reason: null, since: null \}/.test(grabFunction('indiciRender')));
}

console.log(`\nTOTAL ${checks} checks, ${failures} failures`);
if (failures) process.exit(1);
process.exit(0);
