#!/usr/bin/env node
// TEST 1.3.2.41 (BUILD 304) - SOTTO-SELETTORI METRIC-SPECIFIC ACCANTO A #metric-select.
//
// Spostamento (stessi id/opzioni/onchange/title) di #thermalrisk-index-select,
// #conv-shear-select e #hail-level-select da .map-toolbar-scroll a
// #metric-select-row subito dopo #metric-select; CSS (stessa riga desktop,
// wrap su mobile <=767px); visibilita' centralizzata in syncMetricSubcontrols():
// ogni sotto-selettore SOLO per la sua metrica (via il quirk Sviluppo che
// mostrava conv/hail anche fuori metrica e fino a 3 selettori insieme).
//
// COSA COPRE:
//   A) DOM: i 3 select sono figli di #metric-select-row dopo #metric-select e
//      prima di #metric-select-reason; rimossi da .map-toolbar-scroll; opzioni,
//      handler e title invariati; CSS richiesto presente;
//   B) runtime vm della funzione reale syncMetricSubcontrols(): matrice di
//      visibilita' per metrica (thermalrisk/conv/hail/risk) con Sviluppo ON e
//      OFF (Heat Index non sempre visibile; mai piu' di un sotto-selettore);
//   C) wiring: selectMetric, syncDevRiskControls e toggleSviluppo chiamano
//      syncMetricSubcontrols(); selectMetric non assegna piu' display ai 3 id;
//      syncDevRiskControls non forza piu' conv-shear-select; toggleSviluppo
//      non forza piu' hail-level-select;
//   D) release attiva 1.3.2.41 BUILD 304.
// LIMITI: la geometria reale (x/y desktop e wrap mobile, overflow) e' misurata
// in Edge headless con evidenze in work_ui_fixes_13223/evidence/.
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

// ---------- A. DOM / CSS ----------
console.log('A. DOM E CSS');
{
  const rowStart = src.indexOf('<div class="metric-tabs" id="metric-select-row"');
  const reasonIdx = src.indexOf('id="metric-select-reason"');
  const rowEnd = src.indexOf('</div>', reasonIdx);
  ok('A1: #metric-select-row e #metric-select-reason trovati', rowStart > 0 && reasonIdx > rowStart && rowEnd > reasonIdx);
  const rowBlock = src.slice(rowStart, rowEnd + 6);
  const iSel = rowBlock.indexOf('id="metric-select"');
  const iSelClose = rowBlock.indexOf('</select>', iSel);
  const iTr = rowBlock.indexOf('id="thermalrisk-index-select"');
  const iCs = rowBlock.indexOf('id="conv-shear-select"');
  const iHl = rowBlock.indexOf('id="hail-level-select"');
  const iReason = rowBlock.indexOf('id="metric-select-reason"');
  ok('A2: i 3 select sono dentro #metric-select-row, dopo #metric-select e prima di #metric-select-reason, in ordine termico/conv/hail',
    iSel > 0 && iSelClose > iSel && iTr > iSelClose && iCs > iTr && iHl > iCs && iReason > iHl,
    JSON.stringify({ iSel, iSelClose, iTr, iCs, iHl, iReason }));
  const tbStart = src.indexOf('class="map-toolbar-scroll"');
  const tbEnd = src.indexOf('id="sync-timeline-panel"');
  const toolbar = src.slice(tbStart, tbEnd);
  ok('A3: .map-toolbar-scroll (toolbar prodotti) non contiene piu\' i 3 sotto-selettori',
    tbStart > 0 && tbEnd > tbStart &&
    !toolbar.includes('id="thermalrisk-index-select"') &&
    !toolbar.includes('id="conv-shear-select"') &&
    !toolbar.includes('id="hail-level-select"'));
  ok('A4: id/onchange/opzioni invariati (thermalrisk: heatindex/humidex/windchill, onchange selectThermalRiskIndex)',
    /<select id="thermalrisk-index-select" class="tool-btn" onchange="selectThermalRiskIndex\(this\.value\)"/.test(rowBlock) &&
    /<option value="heatindex">/.test(rowBlock) && /<option value="humidex">/.test(rowBlock) && /<option value="windchill">/.test(rowBlock));
  ok('A5: id/onchange/opzioni invariati (conv: no/yes/thunderprob/mesocicloni/vorticosi/downburst, onchange selectConvCategory)',
    /<select id="conv-shear-select" class="tool-btn" onchange="selectConvCategory\(this\.value\)"/.test(rowBlock) &&
    ['no', 'yes', 'thunderprob', 'mesocicloni', 'vorticosi', 'downburst'].every((v) => rowBlock.includes('<option value="' + v + '">')));
  ok('A6: id/onchange/opzioni invariati (hail: prob/size, onchange selectHailLevel)',
    /<select id="hail-level-select" class="tool-btn" onchange="selectHailLevel\(this\.value\)"/.test(rowBlock) &&
    rowBlock.includes('<option value="prob">') && rowBlock.includes('<option value="size">'));
  ok('A7: tutti e 3 partono nascosti (style display:none) e hanno title',
    (rowBlock.match(/id="(thermalrisk-index-select|conv-shear-select|hail-level-select)"/g) || []).length === 3 &&
    (rowBlock.match(/style="font-size:11px; display:none;/g) || []).length === 3 &&
    rowBlock.includes("title=\"Scegli l'indice del rischio termico") &&
    rowBlock.includes('title="Scegli la categoria convettiva da colorare sulla mappa"') &&
    rowBlock.includes('title="Indice euristico del potenziale grandine'));
  ok('A8: CSS #metric-select-row > select.tool-btn { min-width:0; max-width:100% }',
    /#metric-select-row\s*>\s*select\.tool-btn\s*\{\s*min-width:\s*0;\s*max-width:\s*100%;\s*\}/.test(src));
  ok('A9: CSS @media (max-width:767px) #metric-select-row { flex-wrap:wrap; row-gap:6px; overflow-x:visible }',
    /@media \(max-width: 767px\)\s*\{\s*#metric-select-row\s*\{\s*flex-wrap:\s*wrap;\s*row-gap:\s*6px;\s*overflow-x:\s*visible;\s*\}\s*\}/.test(src));
}

// ---------- B. RUNTIME syncMetricSubcontrols ----------
console.log('\nB. RUNTIME syncMetricSubcontrols (funzione reale in vm)');
{
  const fnSrc = extractFn(src, 'syncMetricSubcontrols');
  ok('B0: function syncMetricSubcontrols() estratta', !!fnSrc);
  const mkEl = () => ({ style: {}, value: '' });
  const els = {
    'thermalrisk-index-select': mkEl(),
    'conv-shear-select': mkEl(),
    'hail-level-select': mkEl(),
  };
  const ctx = {
    console,
    document: { getElementById: (id) => els[id] || null },
    currentMetric: 'risk', isSviluppoActive: false,
    convCategory: 'no', hailLevel: 'prob',
  };
  vm.createContext(ctx);
  vm.runInContext(fnSrc, ctx, { filename: 'syncMetricSubcontrols_13223.js' });
  function vis(m, dev) {
    ctx.currentMetric = m; ctx.isSviluppoActive = dev;
    ctx.syncMetricSubcontrols();
    return {
      tr: els['thermalrisk-index-select'].style.display,
      cs: els['conv-shear-select'].style.display,
      hl: els['hail-level-select'].style.display,
    };
  }
  let v = vis('thermalrisk', false);
  ok('B1: thermalrisk (Sviluppo OFF) -> SOLO thermalrisk visibile', v.tr === '' && v.cs === 'none' && v.hl === 'none', JSON.stringify(v));
  v = vis('thermalrisk', true);
  ok('B2: thermalrisk con Sviluppo ON -> SOLO thermalrisk (niente quirk 3 selettori)', v.tr === '' && v.cs === 'none' && v.hl === 'none', JSON.stringify(v));
  ctx.convCategory = 'yes';
  v = vis('conv', true);
  ok('B3: conv con Sviluppo ON -> SOLO conv-shear-select visibile, valore da convCategory',
    v.tr === 'none' && v.cs === '' && v.hl === 'none' && els['conv-shear-select'].value === 'yes', JSON.stringify(v));
  ctx.hailLevel = 'size';
  v = vis('hail', true);
  ok('B4: hail con Sviluppo ON -> SOLO hail-level-select visibile, valore da hailLevel',
    v.tr === 'none' && v.cs === 'none' && v.hl === '' && els['hail-level-select'].value === 'size', JSON.stringify(v));
  v = vis('risk', true);
  ok('B5: risk con Sviluppo ON -> nessuno dei 3 visibile', v.tr === 'none' && v.cs === 'none' && v.hl === 'none', JSON.stringify(v));
  v = vis('conv', false);
  ok('B6: conv con Sviluppo OFF -> conv nascosto (metrica dev non disponibile)', v.tr === 'none' && v.cs === 'none' && v.hl === 'none', JSON.stringify(v));
  v = vis('hail', false);
  ok('B7: hail con Sviluppo OFF -> hail nascosto', v.tr === 'none' && v.cs === 'none' && v.hl === 'none', JSON.stringify(v));
  v = vis('tempmax', true);
  ok('B8: tempmax (altra metrica pubblica) -> nessuno dei 3 visibile (Heat Index non sempre)', v.tr === 'none' && v.cs === 'none' && v.hl === 'none', JSON.stringify(v));
}

// ---------- C. WIRING ----------
console.log('\nC. WIRING');
{
  const selMetric = extractFn(src, 'selectMetric');
  const devCtl = extractFn(src, 'syncDevRiskControls');
  const togDev = extractFn(src, 'toggleSviluppo');
  ok('C1: selectMetric chiama syncMetricSubcontrols() e non gestisce piu\' direttamente i 3 display',
    selMetric.includes('syncMetricSubcontrols();') &&
    !selMetric.includes('thermalrisk-index-select') &&
    !selMetric.includes('conv-shear-select') &&
    !selMetric.includes('hail-level-select'));
  ok('C2: syncDevRiskControls chiama syncMetricSubcontrols() e non forza piu\' conv-shear-select',
    devCtl.includes('syncMetricSubcontrols();') && !devCtl.includes('conv-shear-select'));
  ok('C3: toggleSviluppo chiama syncMetricSubcontrols() e non mostra piu\' hail-level-select per il solo Sviluppo',
    togDev.includes('syncMetricSubcontrols();') &&
    !/hlSel\.style\.display\s*=\s*isSviluppoActive/.test(togDev));
  ok('C4: syncMetricSubcontrols e\' l\'unico punto che assegna display ai 3 select',
    (src.match(/\.style\.display\s*=\s*\(m === 'thermalrisk'\)/g) || []).length === 1 &&
    !/trSel\.style\.display/.test(src) && !/csSel\.style\.display\s*=\s*show/.test(src) && !/hlSel\.style\.display\s*=\s*isSviluppoActive/.test(src));
}

// ---------- D. RELEASE ----------
console.log('\nD. RELEASE ATTIVA 1.3.2.41 (BUILD 304)');
{
  const APP_VER = appVersion(), APP_FILE = appHtmlName();
  ok('D1: versione attiva 1.3.2.41 BUILD 304 (APP_VERSION, APP_FILE, VERSION head)',
    APP_VER === '1.3.2.41' && APP_FILE === 'mri-light-1.3.2.41.html' &&
    src.includes("const APP_VERSION = '1.3.2.41';") &&
    /^VERSION=1\.3\.2\.41\nBUILD=304\nDATE=2026-12-31\nAPP_FILE=mri-light-1\.3\.2\.41\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.41\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=304\nRELEASE_TYPE=release\nDATE=2026-12-31\nNOTE=Release 1\.3\.2\.41 BUILD=304/.test(versionSrc));
  ok('D2: sw.js CACHE_NAME = mri-1.3.2.41; 1.3.2.41 presente; 1.3.2.40 rimosso; changelog 1.3.2.41 presente',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.41';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.41.html')) &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')) &&
    /\{ version: '1\.3\.2\.41', date: '2026-12-31', changes: \[/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
