#!/usr/bin/env node
// TEST 1.3.2.40 (BUILD 303) - badge #product-data-status cliccabile/tappabile con popover:
//   - productStatusPopoverData/Html: livello, TUTTI i motivi del documento, evaluated_at,
//     nota dataset NWP, avviso fotografia >6 h, rimando a Fonti e metodologie;
//   - binding statico: ruolo button/tabindex/aria-expanded sul badge, popover fixed con
//     clamp anti-overflow (390x360), chiusura con secondo click / click fuori / Esc / chiudi;
//   - pill 70x19 invariata (style ui-fix-1-3-2-31 non modificato).
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 360) : ''}`);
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

console.log('A. Popover dettagli stato dato (funzioni pure)');
{
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'DATA_RELIABILITY_STATUS.json'), 'utf8'));
  const relBlock = grabBlock('//#pure# BEGIN dataReliability', '//#pure# END dataReliability');
  const prodBlock = grabBlock('//#pure# BEGIN productStatus', '//#pure# END productStatus');
  const ctx = { console, Math, JSON, String, Number, Date, isFinite, isNaN, Array, Object, RegExp };
  vm.createContext(ctx);
  vm.runInContext('var DATA_REL_STALE_H = 6;\nvar dataRelState = {data:null,promise:null,error:""};\n' + relBlock + '\n' + prodBlock, ctx);
  const evalMs = Date.parse(doc.evaluated_at);
  const src0 = doc.sources.find(s => s.id === 'forecast_openmeteo');
  const d1 = ctx.productStatusPopoverData(doc, 'rischi', evalMs + 60000);
  ok('A1: popover data per rischi: livello dal documento, tutti i motivi, evaluated_at, non stale',
    !!d1 && d1.level === src0.level && d1.reasons.length === src0.reasons.length &&
    JSON.stringify(d1.reasons) === JSON.stringify(src0.reasons) &&
    d1.evaluatedAt === doc.evaluated_at && d1.stale === false && d1.staleHours === 6 &&
    /1 min fa/.test(d1.ageText), d1 && (d1.level + ' ' + d1.reasons.length + ' ' + d1.ageText));
  ok('A2: la nota dataset NWP chiarita e nel popover (32,83% celle nulle, 752.262/2.291.328, 34/104, 33 campi)',
    !!d1 && /valutazione del dataset NWP/.test(d1.note) &&
    d1.note.includes('32,83% celle nulle (752.262 su 2.291.328)') &&
    d1.note.includes('34/104 serie mancanti (33 campi non forniti da ECMWF IFS + k_index di best_match') &&
    d1.note.includes('3.174 nulli parziali in ECMWF convective_inhibition'));
  const h1 = ctx.productStatusPopoverHtml(doc, 'rischi', evalMs + 60000);
  ok('A3: HTML popover: badge livello, tutti i motivi escapati, evaluated_at, pulsante Fonti, nessun avviso stale',
    h1.includes('LIMITATA') && h1.includes('data-pds-close') && h1.includes('data-pds-src') &&
    h1.includes('Apri Fonti e metodologie') && h1.includes(doc.evaluated_at) &&
    src0.reasons.every(r => h1.includes(r.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;'))) &&
    !h1.includes('Fotografia vecchia'), h1.length);
  const d8 = ctx.productStatusPopoverData(doc, 'rischi', evalMs + 8 * 3600000);
  const h8 = ctx.productStatusPopoverHtml(doc, 'rischi', evalMs + 8 * 3600000);
  ok('A4: oltre 6 h scatta l avviso fotografia vecchia (dato stale=true, HTML con role=alert e > 6 h)',
    d8.stale === true && h8.includes('pds-pop-stale') && h8.includes('role="alert"') &&
    h8.includes('Fotografia vecchia') && h8.includes('6 h'));
  ok('A5: prodotto senza sorgente (sources) o documento null -> nessun popover',
    ctx.productStatusPopoverData(doc, 'sources', evalMs) === null &&
    ctx.productStatusPopoverHtml(doc, 'sources', evalMs) === '' &&
    ctx.productStatusPopoverData(null, 'rischi', evalMs) === null &&
    ctx.productStatusPopoverHtml(null, 'rischi', evalMs) === '');
  const dNow = ctx.productStatusPopoverHtml(doc, 'nowcast', evalMs + 60000);
  const nowReasons = doc.sources.filter(s => s.id === 'radar_nowcast').flatMap(s => s.reasons || []);
  ok('A6: per nowcast il popover mostra i motivi della sorgente (non la frase dataset NWP)',
    dNow.includes('rel-badge') && dNow.includes('data-pds-src') &&
    !dNow.includes('valutazione del dataset NWP') &&
    nowReasons.some(r => dNow.includes(r.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;'))),
    dNow.slice(0, 260));
}

console.log('\nB. Binding, aria e CSS popover');
{
  const syncFn = grabFunction('syncProductDataStatus');
  ok('B1: il badge riceve role=button, tabindex=0, aria-expanded=false, aria-haspopup=dialog, aria-controls=pds-popover',
    /badge\.setAttribute\('role', 'button'\)/.test(syncFn) &&
    /badge\.setAttribute\('tabindex', '0'\)/.test(syncFn) &&
    /badge\.setAttribute\('aria-expanded', 'false'\)/.test(syncFn) &&
    /badge\.setAttribute\('aria-haspopup', 'dialog'\)/.test(syncFn) &&
    /badge\.setAttribute\('aria-controls', 'pds-popover'\)/.test(syncFn));
  ok('B2: il popover aggiorna aria-expanded true/false e viene creato con role=dialog e hidden',
    /badge\.setAttribute\('aria-expanded', 'true'\)/.test(grabFunction('pdsPopOpen')) &&
    /badge\.setAttribute\('aria-expanded', 'false'\)/.test(grabFunction('pdsPopClose')) &&
    /pop\.setAttribute\('role', 'dialog'\)/.test(grabFunction('pdsPopEnsure')) &&
    /pop\.hidden = true;/.test(grabFunction('pdsPopEnsure')));
  ok('B3: click/tap sul badge fa toggle; tastiera Enter/Spazio fa toggle (keydown sul badge)',
    /addEventListener\('click'/.test(grabFunction('pdsPopBind')) &&
    /pdsPopToggle\(\)/.test(grabFunction('pdsPopBind')) &&
    /addEventListener\('keydown'/.test(grabFunction('pdsPopBind')) &&
    /Enter/.test(grabFunction('pdsPopBind')) && /pdsPopToggle\(\)/.test(grabFunction('pdsPopBind')));
  ok('B4: chiusura con click fuori, Esc, secondo click e pulsante [data-pds-close]',
    /addEventListener\('click'/.test(grabFunction('pdsPopBind')) &&
    /if \(!pop \|\| pop\.hidden\) return;/.test(grabFunction('pdsPopBind')) &&
    /pop\.contains && pop\.contains\(t\)/.test(grabFunction('pdsPopBind')) &&
    /addEventListener\('keydown'/.test(grabFunction('pdsPopBind')) &&
    /Escape/.test(grabFunction('pdsPopBind')) &&
    /data-pds-close/.test(grabFunction('pdsPopBind')) &&
    /pdsPopClose\(\)/.test(grabFunction('pdsPopBind')));
  ok('B5: il pulsante Fonti chiude il popover, apre il prodotto sources, espande il pannello e scorre #data-reliability-section',
    /pdsPopClose\(true\)/.test(grabFunction('pdsPopOpenSources')) &&
    /sel\.value = 'sources'/.test(grabFunction('pdsPopOpenSources')) &&
    /selectProduct\('sources'\)/.test(grabFunction('pdsPopOpenSources')) &&
    /classList\.remove\('collapsed'\)/.test(grabFunction('pdsPopOpenSources')) &&
    /getElementById\('data-reliability-section'\)/.test(grabFunction('pdsPopOpenSources')) &&
    /scrollIntoView/.test(grabFunction('pdsPopOpenSources')) &&
    /data-pds-src/.test(grabFunction('pdsPopBind')));
  const style32 = (src.match(/<style id="ui-fix-1-3-2-32">[\s\S]*?<\/style>/) || [''])[0];
  ok('B6: CSS ui-fix-1-3-2-32: popover fixed, width min(340px, 100vw-16px), max-height 100vh-16px, overflow-y auto, hidden display none',
    /#pds-popover \{[^}]*position:fixed/.test(style32) &&
    /width:min\(340px, calc\(100vw - 16px\)\)/.test(style32) &&
    /max-height:calc\(100vh - 16px\)/.test(style32) &&
    /overflow-y:auto/.test(style32) &&
    /#pds-popover\[hidden\] \{ display:none !important; \}/.test(style32));
  const posFn = grabFunction('pdsPopPosition');
  ok('B7: clamp anti-overflow e mai sopra il badge: popover sotto/sopra con max-height sullo spazio disponibile (scroll interno) e left clampsato',
    /Math\.min\(Math\.max\(margin, r\.left\), Math\.max\(margin, vw - w - margin\)\)/.test(posFn) &&
    /var below = Math\.max\(0, vh - margin - \(r\.bottom \+ gap\)\)/.test(posFn) &&
    /var above = Math\.max\(0, r\.top - gap - margin\)/.test(posFn) &&
    /var useBelow = below >= above/.test(posFn) &&
    /pop\.style\.maxHeight = Math\.max\(60, Math\.round\(space\)\) \+ 'px'/.test(posFn) &&
    /var top = useBelow \? \(r\.bottom \+ gap\) : Math\.max\(margin, r\.top - gap - h2\)/.test(posFn));
  ok('B8: pill 70x19 invariata: la regola compatta ui-fix-1-3-2-31 resta (font 11, nowrap, padding 1px 6px, raggio 999) e il markup base resta role=status',
    /#product-data-status \{ display:inline-flex;[^}]*white-space:nowrap; cursor:help; \}/.test(src) &&
    /#product-data-status \.rel-badge \{ font-size:11px; line-height:1\.5; padding:1px 6px; border-radius:999px; white-space:nowrap; \}/.test(src) &&
    /id="product-data-status" hidden role="status" aria-live="polite"/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori, ${checks} check)`);
process.exit(failures === 0 ? 0 : 1);
