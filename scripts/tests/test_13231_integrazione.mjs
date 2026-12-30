#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - FIX DESKTOP (regole P1 1.3.2.28/29 solo <=767px) + STATO DATO DISCRETO E CHIARITO.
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
function grabStyle(id) {
  const i = src.indexOf('<style id="' + id + '">');
  if (i < 0) return '';
  const j = src.indexOf('</style>', i);
  return j > i ? src.slice(i, j) : '';
}

// ------------------------------------------------------------------ A. RELEASE
console.log('A. RELEASE 1.3.2.36 (BUILD 299)');
{
  const APP_VER = appVersion();
  ok('A1: versione attiva 1.3.2.36 BUILD 299 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.36' && appHtmlName() === 'mri-light-1.3.2.36.html' &&
    src.includes("const APP_VERSION = '1.3.2.36';") &&
    /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.36\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=299\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.36 BUILD=299/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.36', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src));
  ok('A2: sw.js CACHE_NAME mri-1.3.2.36; html 1.3.2.36 presente, 1.3.2.35 rimosso; storico 1.3.2.35 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.35';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.36.html')) && !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.35.html')) &&
    /VERSION=1\.3\.2\.35\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=298/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.35', date: '2026-12-30', changes: \[/.test(src));
  ok('A3: html LF, nessun BOM', !src.includes('\r') && !src.startsWith('\ufeff'));
  const bs = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');
  ok('A4: deploy script cita 1.3.2.36, cp data/latest non annidata, copia data_reliability.json',
    bs.includes('1.3.2.36') && bs.includes('cp -R data/latest/. _site/data/latest/') &&
    bs.includes('cp docs/DATA_RELIABILITY_STATUS.json _site/data/latest/data_reliability.json'));
  const ua = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'UNCERTAINTY_AUDIT.json'), 'utf8'));
  ok('A5: docs/UNCERTAINTY_AUDIT.json rigenerato su 1.3.2.36 BUILD 299',
    ua.generated_from && ua.generated_from.app_version === '1.3.2.36' && ua.generated_from.build === 299 &&
    ua.generated_from.app_file === 'mri-light-1.3.2.36.html');
}

// ------------------------------------------------------------------ B. CSS DESKTOP
console.log('\nB. CSS: regole P1 1.3.2.28/29 confinate a <=767px');
{
  const s28 = grabStyle('ui-fix-1-3-2-28');
  const s29 = grabStyle('ui-fix-1-3-2-29');
  const s31 = grabStyle('ui-fix-1-3-2-31');
  ok('B1: ui-fix-1-3-2-28: blocco touch/leaflet/slider/font 11 dentro @media (max-width: 767px)',
    /@media \(max-width: 767px\) \{\s*\/\* Touch target principali >= 44 px/.test(s28) &&
    /#hour-slider \{ height: 44px; \}[\s\S]{0,900}\}\s*\/\* Contrasto WCAG 2\.x/.test(s28) &&
    /@media \(max-width: 767px\) \{\s*#app-footer \{ font-size: 11px !important; \}/.test(s28) &&
    /#indici-notice \{ font-size: 11px !important; \}\s*\}\s*\.bg-mod-high/.test(s28));
  ok('B2: ui-fix-1-3-2-29: blocco P1 residui (fm-close, btn-timeline, forecast-slot, live-dpc-toggle) dentro @media (max-width: 767px)',
    /@media \(max-width: 767px\) \{\s*\.fm-close \{/.test(s29) &&
    /#intro-where, #intro-where b \{ font-size:11px !important; \}\s*\}\s*\/\* G7 -/.test(s29) &&
    /#product-select, #metric-select \{ min-height:48px !important; font-size:16px !important; \}/.test(s29));
  ok('B3: ui-fix-1-3-2-31: pillola #product-data-status compatta (font 11, nowrap, cursor help), badge 11px raggio 999',
    /<style id="ui-fix-1-3-2-31">/.test(src) &&
    /#product-data-status \{[^}]*font-size:11px;[^}]*white-space:nowrap;[^}]*cursor:help;/.test(s31) &&
    /#product-data-status \.rel-badge \{[^}]*font-size:11px;[^}]*border-radius:999px;[^}]*white-space:nowrap;/.test(s31));
  ok('B5: mobile compatto 1.3.2.36: zoom 34px, attribution 9px inline senza min-height 44, bottoni secondari 34-38, select 44/16',
    /\.leaflet-control-zoom a \{ width:34px !important; height:34px !important; line-height:34px !important; font-size:19px !important; \}/.test(s31) &&
    /\.leaflet-control-attribution \{[^}]*font-size:11px !important;[^}]*\}/.test(s31) &&
    /\.leaflet-control-attribution a \{[^}]*display:inline !important; min-height:0 !important;/.test(s31) &&
    /#product-select, #metric-select \{ min-height:44px !important; font-size:16px !important; \}/.test(s31) &&
    /\.tool-btn \{ min-height:34px !important;/.test(s31) &&
    /\.sc-toggle[\s\S]{0,400}min-height:34px !important;/.test(s31) &&
    /\.mp-switch, \.mp-select \{ min-height:34px; height:34px; \}/.test(s31));
  ok('B6: LIVE mobile collassato (toggle) + striscia oraria con scrollbar discreta e nascosta fuori focus',
    /id="live-panel-toggle"/.test(src) && /window\.toggleLivePanelMobile = function/.test(src) &&
    /#live-panel:not\(\.live-expanded\) > :not\(\.live-header\):not\(#live-panel-toggle\) \{ display:none !important; \}/.test(s31) &&
    /#hourly-strip-scroll::-webkit-scrollbar[\s\S]{0,700}height:6px/.test(s31) &&
    /scrollbar-color: rgba\(148,163,184,\.35\) transparent/.test(s31) &&
    /body\[data-product="live"\] #hourly-strip-block/.test(s31) &&
    /<div id="hourly-strip-block">/.test(src) &&
    /setAttribute\('data-product'/.test(grabFunction('syncProductUI')));
  ok('B4: le regole originali restano nel sorgente (compat test statici 1.3.2.28/29) e i colori/contrasto restano globali',
    /\.toolbar \.tool-btn, \.day-btn,[\s\S]{0,900}\{\s*min-height: 44px; \}/.test(src) &&
    /#hourly-win-24, #hourly-win-48, #hourly-win-72 \{ min-width: 44px; \}/.test(src) &&
    /#app-footer \{ color: #94a3b8 !important; \}/.test(src) &&
    /\.bg-mod-high \{ color: #0b1220 !important; \}/.test(src));
}

// ------------------------------------------------------------------ C. STATO DATO COMPATTO E CHIARITO
console.log('\nC. #product-data-status discreto + formulazione dataset NWP');
{
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'DATA_RELIABILITY_STATUS.json'), 'utf8'));
  const relBlock = grabBlock('//#pure# BEGIN dataReliability', '//#pure# END dataReliability');
  const prodBlock = grabBlock('//#pure# BEGIN productStatus', '//#pure# END productStatus');
  const ctx = { console, Math, JSON, String, Number, Date, isFinite, isNaN, Array, Object, RegExp };
  vm.createContext(ctx);
  vm.runInContext('var DATA_REL_STALE_H = 6;\nvar dataRelState = {data:null,promise:null,error:""};\n' + relBlock + '\n' + prodBlock, ctx);
  const evalMs = Date.parse(doc.evaluated_at);
  const src0 = doc.sources.find(s => s.id === 'forecast_openmeteo');
  const cm = src0.components.completeness.metrics;
  const sm = src0.metrics;
  const t = ctx.productStatusTitle(doc, 'rischi', evalMs + 60000);
  const pctTxt = Number(cm.null_pct).toFixed(2).replace('.', ',') + '%';
  const allNullCells = Math.round(cm.all_null_series * cm.cells / cm.series);
  const partial = cm.nulls - allNullCells;
  const fmt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  ok('C1: productStatusTitle chiarisce che e il dataset NWP (non il punto selezionato) con i numeri del documento',
    t.includes('Affidabilità dato: LIMITATA') &&
    t.includes('valutazione del dataset NWP (' + sm.spatial_n + ' punti × 2 modelli × 52 campi × 72 h)') &&
    t.includes('non del punto selezionato') &&
    t.includes(pctTxt + ' celle nulle (' + fmt(cm.nulls) + ' su ' + fmt(cm.cells) + ')') &&
    t.includes(cm.all_null_series + '/' + cm.series + ' serie mancanti (33 campi non forniti da ECMWF IFS + k_index di best_match') &&
    t.includes(fmt(partial) + ' nulli parziali in ECMWF convective_inhibition') &&
    /fotografia 1 min fa/.test(t), t);
  ok('C2: numeri del documento coerenti con il payload live atteso (306 punti, 2.291.328 celle, 752.262 nulli, 34/104 serie, 3.174 parziali)',
    sm.spatial_n === 306 && cm.cells === 2291328 && cm.nulls === 752262 && cm.series === 104 && cm.all_null_series === 34 && partial === 3174 &&
    allNullCells === 749088 && pctTxt === '32,83%');
  const t8 = ctx.productStatusTitle(doc, 'rischi', evalMs + 8 * 3600000);
  ok('C3: fotografia vecchia segnalata; sorgente non-forecast mantiene motivo senza frase dataset',
    t8.includes('fotografia vecchia') &&
    ctx.productStatusTitle(doc, 'sources', evalMs) === '' &&
    !ctx.productStatusTitle(doc, 'nowcast', evalMs + 60000).includes('valutazione del dataset NWP') &&
    ctx.productStatusTitle(doc, 'nowcast', evalMs + 60000).includes('Affidabilità dato:'));
  const inline = ctx.productStatusInlineHtml(doc, 'rischi', evalMs + 60000);
  ok('C4: productStatusInlineHtml usa lo stesso testo chiarito; null -> stringa vuota; badge storico compatibile',
    inline === t && ctx.productStatusInlineHtml(null, 'rischi', evalMs) === '' &&
    /rel-badge/.test(ctx.productStatusBadgeHtml(doc, 'nowcast', evalMs + 60000)) &&
    /pds-reason/.test(ctx.productStatusBadgeHtml(doc, 'nowcast', evalMs + 60000)));
  const syncFn = grabFunction('syncProductDataStatus');
  ok('C5: syncProductDataStatus rende solo il badge (niente pds-label/pds-reason/pds-stamp) con title e aria-label completi',
    /dataRelBadgeHtml\(pick\.level\)/.test(syncFn) && /el\.title = full;/.test(syncFn) &&
    /el\.setAttribute\('aria-label', full\)/.test(syncFn) && /dataRelEnsureLoaded\(\)/.test(syncFn) &&
    !/pds-label/.test(syncFn) && !/pds-reason/.test(syncFn) && !/pds-stamp/.test(syncFn) &&
    /id="product-data-status" hidden role="status" aria-live="polite"/.test(src));
  ok('C6: docs/DATA_RELIABILITY_STATUS.json reasons[0] chiarita (dataset NWP, non del punto selezionato) con gli stessi numeri',
    /completezza serie orarie del dataset NWP \(non del punto selezionato\)/.test(src0.reasons[0]) &&
    src0.reasons[0].includes('32.83% celle nulle (752262/2291328)') &&
    src0.reasons[0].includes('34/104 serie mancanti') &&
    src0.reasons[0].includes('749088 celle') &&
    src0.reasons[0].includes('3174 nulli') && src0.reasons[0].includes('convective_inhibition'));
}

console.log(`\nTOTAL ${checks} checks, ${failures} failures`);
if (failures) process.exit(1);
process.exit(0);
