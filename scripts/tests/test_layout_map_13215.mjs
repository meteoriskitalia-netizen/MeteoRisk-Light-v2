#!/usr/bin/env node
// TEST 1.3.2.15 (BUILD 278) - FIX REGRESSIONE LAYOUT MAPPA 1.3.2.13 (statico/CSS).
// Causa: .hourly-strip { min-width:max-content } (24 celle x 68 px = 1724 px) dentro
// .details-card senza min-width:0; con 3 figli visibili nel .container (grid
// 1fr 400px: weather-model-wrapper in Sviluppo ON + Mappa dei rischi, oppure
// forecast-legend-panel in Previsioni) il track 1fr si allargava a 1762 px
// (.map-card 1762, #leaflet-map 1732x640 invece di 754x640, scrollWidth 2306).
// Qui si pinna il CSS del fix (minmax(0,1fr), details-card min-width:0, wrapper
// mobile) e si verifica che la striscia oraria resti scrollabile internamente.
'use strict';

import fs from 'node:fs';
import { appPath, appVersion } from './_app_path.mjs';

const src = fs.readFileSync(appPath(), 'utf8');
const APP_VER = appVersion();
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' -- ' + detail : ''}`);
  if (!cond) failures++;
}
function cssRule(selector) {
  const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = new RegExp('(^|\\n)\\s*' + esc + '\\s*\\{([^}]*)\\}').exec(src);
  return m ? m[2] : '';
}

ok('A1: versione 1.3.2.16 (BUILD 279)', APP_VER === '1.3.2.16', APP_VER);

const container = cssRule('.container');
ok('A2: .container usa grid-template-columns: minmax(0, 1fr) 400px (non piu' + "'" + ' il track 1fr che cresce al min-content)',
  /grid-template-columns\s*:\s*minmax\(\s*0\s*,\s*1fr\s*\)\s+400px\s*;/.test(container), container.trim());
ok('A3: nessuna regola .container con il vecchio grid-template-columns: 1fr 400px',
  !/\.container\s*\{[^}]*grid-template-columns\s*:\s*1fr\s+400px\s*;/.test(src));
ok('A4: media query <=950px: .container usa minmax(0, 1fr) (colonna singola senza pavimento min-content)',
  /@media\s*\(\s*max-width\s*:\s*950px\s*\)\s*\{\s*\.container\s*\{\s*grid-template-columns\s*:\s*minmax\(\s*0\s*,\s*1fr\s*\)\s*;\s*\}\s*\}/.test(src));
const details = cssRule('.details-card');
ok('A5: .details-card ha min-width: 0 (anche fuori dal mobile: il min-width:auto come grid item valeva 1762 px)',
  /(^|;)\s*min-width\s*:\s*0\s*(;|$)/.test(details), details.trim().slice(0, 160));
const mw = cssRule('#weather-model-wrapper');
ok('A6: #weather-model-wrapper min-width:0; max-width:100% !important; width:100% !important (chiude l\'overflow mobile 390 px)',
  /min-width\s*:\s*0\s*;/.test(mw) && /max-width\s*:\s*100%\s*!important\s*;/.test(mw) && /width\s*:\s*100%\s*!important\s*;/.test(mw), mw.trim());
const mwSel = cssRule('#weather-model-wrapper select');
ok('A7: #weather-model-wrapper select max-width:100%; min-width:0',
  /max-width\s*:\s*100%\s*;/.test(mwSel) && /min-width\s*:\s*0\s*;/.test(mwSel), mwSel.trim());
const hs = cssRule('.hourly-strip');
const hss = cssRule('.hourly-strip-scroll');
ok('A8: #hourly-strip resta min-width:max-content dentro .hourly-strip-scroll (overflow-x:auto): lo scroller interno non deve allargare la pagina',
  /min-width\s*:\s*max-content\s*;/.test(hs) && /overflow-x\s*:\s*auto\s*;/.test(hss), { strip: hs.trim(), scroll: hss.trim() });
ok('A9: markup con i 3 figli nel .container resta (weather-model-wrapper, forecast-legend-panel) e .map-card + .details-card',
  /<div id="weather-model-wrapper"/.test(src) && /<div id="forecast-legend-panel"/.test(src) &&
  /<div class="map-card">/.test(src) && /<div class="details-card">/.test(src));
ok('A10: changelog 1.3.2.15 cita il fix layout (minmax(0, 1fr), min-width:0)',
  /FIX REGRESSIONE LAYOUT 1\.3\.2\.13/.test(src) && /minmax\(0, 1fr\) 400px/.test(src) && /details-card min-width:0/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
