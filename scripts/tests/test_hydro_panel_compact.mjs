#!/usr/bin/env node
// TEST 1.3.1.9 - PANNELLO CRITICITA' DPC COMPATTO.
//
// Difetto corretto: il pannello #hydro-panel era sempre aperto e occupava
// ~302x464 px (48,8% dell'altezza del viewport) con titolo su 2 righe, 3 badge
// mini "187 0 0 0", tabella 3x4 con dodici zeri e legenda lunga. La 1.3.1.9:
//   - riga unica chiusa di default: «Criticità DPC · 14/12 · 0 gialle»;
//   - dettaglio (i 3 rischi separati) aperto SOLO al click;
//   - niente «0 0 0 0»: nella tabella compaiono solo i livelli presenti,
//     altrimenti «nessuna»;
//   - se il giorno non e' coperto dal bollettino la riga dice «non disponibile»
//     invece di uno zero che sembrerebbe «nessuna criticità».
// Non tocca zone, badge, tooltip, switch «Criticità DPC».
'use strict';

import fs from 'fs';
import { appPath } from './_app_path.mjs';

const src = fs.readFileSync(appPath(), 'utf8');
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}

// --- markup ----------------------------------------------------------------
const panel = src.slice(src.indexOf('<div id="hydro-panel"'),
  src.indexOf('<!-- Mappe previsionali'));
failFast('pannello #hydro-panel non trovato', panel.length > 200);

ok('riga compatta: bottone #hydro-toggle con aria-expanded=false',
  /<button[^>]*id="hydro-toggle"[^>]*aria-expanded="false"[^>]*aria-controls="hydro-body"/.test(panel));
ok('riga compatta: data corta e livelli (#hydro-compact-date/levels)',
  /id="hydro-compact-date"/.test(panel) && /id="hydro-compact-levels"/.test(panel));
ok('dettaglio CHIUSO di default (#hydro-body hidden)',
  /<div id="hydro-body"[^>]*hidden/.test(panel));
ok('titolo della riga: «Criticità DPC» (senza giorno/anno nel titolo)',
  /<span id="hydro-panel-title">Criticità DPC<\/span>/.test(panel));
ok('niente badge mini «187 0 0 0» nel pannello',
  !/hydro-mini/.test(panel) && !/hydro-mini/.test(src));
ok('switch «Criticità DPC» resta al suo posto (non toccato)',
  /id="switch-hydro"/.test(src) && /onchange="toggleHydroLayer\(this\.checked\)"/.test(src));

// --- CSS -------------------------------------------------------------------
const css = src.slice(src.indexOf('.hydro-panel {'), src.indexOf('@media (max-width: 600px)', src.indexOf('.hydro-panel {')));
ok('CSS: #hydro-body[hidden] display:none',
  /\.hydro-body\[hidden\]\s*\{\s*display:\s*none;\s*\}/.test(css));
ok('CSS: riga compatta in flex su una linea (nowrap)',
  /\.hydro-summary-main\s*\{[^}]*white-space:\s*nowrap/.test(css));
ok('CSS: chevron ruota quando aria-expanded=true',
  /\.hydro-summary\[aria-expanded="true"\]\s*\.hydro-chevron\s*\{\s*transform:\s*rotate\(90deg\);\s*\}/.test(css));
ok('CSS: pannello senza padding esterno (la riga gestisce il padding)',
  /\.hydro-panel\s*\{[^}]*padding:\s*0;/.test(css));

// --- JS: funzioni ----------------------------------------------------------
const logicSrc = src.slice(src.indexOf('function levelCountLabel'), src.indexOf('function riskTableHtml'));
const tableSrc = src.slice(src.indexOf('function riskTableHtml'), src.indexOf('function availabilityHtml'));
failFast('funzioni compattamento non trovate', logicSrc.length > 200 && tableSrc.length > 200);

function countsFor(zones, key) {
  const c = { none: 0, yellow: 0, orange: 0, red: 0, unknown: 0 };
  for (const z of zones) {
    const code = (z.levels && z.levels[key]) || 'unknown';
    c[code] = (c[code] || 0) + 1;
  }
  return c;
}
const HYDRO_RISKS = [
  { key: 'hydrogeological', short: 'Idrogeol.', enc: 'righe diagonali' },
  { key: 'hydraulic', short: 'Idraulico', enc: 'riempimento pieno' },
  { key: 'thunderstorm', short: 'Temporali', enc: 'puntini' }
];
const LV_RANK = { none: 0, yellow: 1, orange: 2, red: 3 };
const CODES = ['none', 'yellow', 'orange', 'red'];
const HYDRO_LABELS = { none: 'Nessuna', yellow: 'Gialla', orange: 'Arancione', red: 'Rossa', unknown: 'Non definita' };
const HYDRO_COLORS = { none: '#90c985', yellow: '#f8f865', orange: '#f0bf01', red: '#fd6767', unknown: '#94a3b8' };

const api = new Function(
  'HYDRO_RISKS', 'LV_RANK', 'CODES', 'HYDRO_LABELS', 'HYDRO_COLORS', 'countsFor',
  logicSrc + tableSrc + '; return { levelCountLabel, compactSummary, riskTableHtml };'
)(HYDRO_RISKS, LV_RANK, CODES, HYDRO_LABELS, HYDRO_COLORS, countsFor);

function zone(levels) { return { levels }; }
const allNone = [zone({ hydrogeological: 'none', hydraulic: 'none', thunderstorm: 'none' })];

const s0 = api.compactSummary(allNone, { valid_date: '2026-12-12' });
ok('riga compatta: tutti zero -> «0 gialle»', s0.text === '0 gialle' && s0.cls === 'hydro-lv-none', JSON.stringify(s0));

const s1 = api.compactSummary([zone({ hydrogeological: 'yellow', hydraulic: 'none', thunderstorm: 'none' })], { valid_date: '2026-12-12' });
ok('riga compatta: 1 zona gialla -> «1 gialla»', s1.text === '1 gialla' && s1.cls === 'hydro-lv-yellow', JSON.stringify(s1));

const s2 = api.compactSummary([
  zone({ hydrogeological: 'yellow', hydraulic: 'none', thunderstorm: 'none' }),
  zone({ hydrogeological: 'none', hydraulic: 'orange', thunderstorm: 'none' })
], { valid_date: '2026-12-12' });
ok('riga compatta: ordine rosso/arancione/giallo', s2.text === '1 arancione · 1 gialla' && s2.cls === 'hydro-lv-orange', JSON.stringify(s2));

const s3 = api.compactSummary(allNone, null);
ok('riga compatta: giorno non coperto -> «non disponibile» (non uno zero falso)',
  s3.text === 'non disponibile', JSON.stringify(s3));

const t0 = api.riskTableHtml(allNone);
ok('tabella: tre celle «nessuna» e NESSUN «0 0 0 0»',
  (t0.match(/nessuna/g) || []).length === 3 && !/<\/i>0 <\/span>/.test(t0) && !/0 0 0 0/.test(t0));
const t1 = api.riskTableHtml([zone({ hydrogeological: 'yellow', hydraulic: 'none', thunderstorm: 'none' }),
  zone({ hydrogeological: 'yellow', hydraulic: 'none', thunderstorm: 'none' })]);
ok('tabella: solo i livelli presenti («2 gialle»), gli zeri non compaiono',
  /2 gialle/.test(t1) && !/<\/i>0 <\/span>/.test(t1) && (t1.match(/nessuna/g) || []).length === 2, t1.slice(0, 200));

// --- JS: wiring ------------------------------------------------------------
ok('renderPanel usa shortDate(t) per la data corta', /compactDate\.textContent\s*=\s*shortDate\(t\)/.test(src));
ok('renderPanel usa compactSummary(zones, d)', /var summary\s*=\s*compactSummary\(zones, d\)/.test(src));
ok('toggleHydroLayer accende il pannello CHIUSO (setHydroExpanded(false))',
  /setHydroExpanded\(false\);\s*\n\s*suspendRiskPaint\(\);/.test(src.slice(src.indexOf('window.toggleHydroLayer'))));
ok('apertura al click: hydroTogglePanel + setHydroExpanded(body.hidden)',
  /window\.hydroTogglePanel\s*=\s*function\s*\(ev\)/.test(src) && /setHydroExpanded\(body\.hidden\)/.test(src));
ok('il click non muove la mappa (stopPropagation)',
  /ev\.stopPropagation\(\)/.test(src.slice(src.indexOf('window.hydroTogglePanel'))));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
