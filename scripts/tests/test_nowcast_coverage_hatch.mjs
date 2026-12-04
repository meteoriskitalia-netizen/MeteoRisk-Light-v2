#!/usr/bin/env node
// TEST 1.3.0.94 - TRATTEGGIO DI COPERTURA DEL NOWCAST (A + C).
//
// COSA COPRE: il contratto statico del client che il test HTML-syntax non vede.
//   - 26 siti (22 C-band 150 km + 4 X-band 80 km; LINATE e MIDIA compresi);
//   - opacita' 0,14 (dentro la banda richiesta 0,10-0,15);
//   - pane dedicato z 405, SOTTO le nuvole (406) e la pioggia (407);
//   - il layer e' un PNG generato in locale (toDataURL), non un asset di rete;
//   - la legenda dichiara "tratteggio = fuori copertura radar" e che il nowcast
//     copre solo dove il radar vede;
//   - ON/OFF del prodotto aggiungono/rimuovono il layer (nessun layer orfano).
//
// LIMITE DICHIARATO: non e' un test di rendering. La prova visiva e i pixel
// (dentro/ fuori copertura, pioggia sopra) sono misurati con Edge headless in
// work_cov94/capture_cov.mjs + pixel_diff2.py, non qui.
'use strict';

import fs from 'fs';
import vm from 'vm';
import { appHtml, appVersion } from './_app_path.mjs';

const html = appHtml();
let pass = 0;
const fails = [];
function ok(name, cond, detail) {
  if (cond) { pass++; }
  else { fails.push(name + (detail ? ' :: ' + detail : '')); }
}

const version = appVersion();
ok('APP_VERSION = versione del file attivo',
   html.includes(`const APP_VERSION = '${version}';`), version);

// Array dei siti: lo esegue in vm (e' un letterale puro).
const m = html.match(/var NOWCAST_COVERAGE_SITES = (\[[\s\S]*?\n    \]);/);
ok('array NOWCAST_COVERAGE_SITES presente', !!m);
let sites = [];
if (m) {
  try { sites = vm.runInNewContext('(' + m[1] + ')'); } catch (e) {
    fails.push('NOWCAST_COVERAGE_SITES non eseguibile: ' + e.message);
  }
}
ok('26 siti distinti', sites.length === 26, 'trovati ' + sites.length);
const cband = sites.filter((s) => s[3] === 150);
const xband = sites.filter((s) => s[3] === 80);
ok('22 siti C-band 150 km', cband.length === 22, 'trovati ' + cband.length);
ok('4 siti X-band 80 km', xband.length === 4, 'trovati ' + xband.length);
ok('XBAND1..4 a 80 km',
   ['XBAND1', 'XBAND2', 'XBAND3', 'XBAND4'].every(
     (n) => sites.some((s) => s[0] === n && s[3] === 80)));
ok('LINATE e MIDIA presenti (maschera dei 26 siti, non dei 24 attivi)',
   ['LINATE', 'MIDIA'].every((n) => sites.some((s) => s[0] === n)));
ok('tutte le coordinate sono numeriche e in Italia',
   sites.every((s) => typeof s[1] === 'number' && typeof s[2] === 'number' &&
                      s[1] > 35 && s[1] < 48 && s[2] > 4 && s[2] < 19));

const op = (html.match(/var NOWCAST_COVERAGE_OPACITY = ([0-9.]+);/) || [])[1];
ok('opacita 0,14', Number(op) === 0.14, String(op));
ok('opacita nella banda 0,10-0,15', Number(op) >= 0.10 && Number(op) <= 0.15, String(op));

const pane = html.match(/function nowcastCoveragePane\(\) \{[\s\S]*?zIndex = (\d+);/);
ok('pane copertura z 405', !!pane && pane[1] === '405', pane && pane[1]);
const rain = html.match(/function nowcastPane\(\) \{[\s\S]*?zIndex = (\d+);/);
ok('pane pioggia z 407 (sopra il tratteggio)', !!rain && Number(rain[1]) > Number(pane && pane[1]),
   rain && rain[1]);
const clouds = html.match(/function nowcastCloudsPane\(\) \{[\s\S]*?zIndex = (\d+);/);
ok('pane nuvole z 406 (sopra il tratteggio)',
   !!clouds && Number(clouds[1]) > Number(pane && pane[1]) && Number(clouds[1]) < Number(rain && rain[1]),
   clouds && clouds[1]);

ok('canvas -> data URL per il tratteggio',
   html.includes("canvas.toDataURL('image/png')"));
ok('fori dentro i cerchi con destination-out',
   html.includes("ctx.globalCompositeOperation = 'destination-out'"));

// ---------------------------------------------------------------------------
// 1.3.0.95 - MASCHERA DEL DATO (PNG) come sorgente PRIMARIA dei fori.
// ---------------------------------------------------------------------------
ok('directory della maschera data/radar/',
   /var NOWCAST_COVERAGE_MASK_DIR = 'data\/radar\/';/.test(html));
ok('descriptor domain_mask letto come OGGETTO (non stringa)',
   html.includes("typeof dm !== 'object'"));
ok('la maschera deve essere available:true con un file',
   html.includes('dm.available !== true') &&
   html.includes("typeof dm.file !== 'string'"));
ok('loader del PNG con cache no-store (SW stale-while-revalidate)',
   html.includes('function nowcastCoverageMaskLoad') &&
   html.includes("fetch(url, { cache: 'no-store' })"));
ok('alpha ricostruito dal PNG 1-bit (bianco = coperto)',
   html.includes('function nowcastCoverageMaskAlpha') &&
   html.includes('getImageData(0, 0, mw, mh)') &&
   html.includes('px[i + 3] = (px[i] > 127) ? 255 : 0;'));
ok('tratteggio forato con il canvas della maschera',
   /if \(maskCanvas\) \{[\s\S]*?drawImage\(maskCanvas, 0, 0, w, h\)/.test(html));
ok('firma hatch con maskCanvas + maskKey',
   /function nowcastCoverageHatchUrl\(bounds, width, height, maskCanvas, maskKey\)/.test(html));
ok('fallback geometrico ancora presente (26 cerchi)',
   /for \(var s = 0; s < NOWCAST_COVERAGE_SITES\.length; s\+\+\)/.test(html));
ok('fallback dichiarato quando il PNG non carica',
   /catch\(function \(\) \{\s*\n\s*install\(null, 'sites', 'sites'\);/.test(html));
ok('modalita del layer esposta per la verifica',
   html.includes('nowcastState.coverageMode = mode'));
ok('legenda: titolo dichiara la maschera del DATO e il fallback',
   html.includes('valid_mask SRI del frame piu') &&
   html.includes('FALLBACK geometrico'));
ok('layer con pane dedicato e opacity',
   html.includes("pane: nowcastCoveragePane()") &&
   html.includes("opacity: NOWCAST_COVERAGE_OPACITY"));
ok('ON: nowcastCoverageAdd(d) in nowcastShow',
   /nowcastBackgroundAdd\(d\);\s*\n\s*nowcastCoverageAdd\(d\);/.test(html));
ok('OFF: nowcastCoverageRemove() in nowcastShow(false)',
   /nowcastBackgroundRemove\(\);\s*\n\s*nowcastCoverageRemove\(\);\s*\n\s*nowcastDimOff\(\);/.test(html));
ok('cambio prodotto rimuove il layer',
   /nowcastDimOff\(\);\s*\n\s*if \(typeof nowcastCoverageRemove === 'function'\) \{\s*\n\s*nowcastCoverageRemove\(\);/.test(html));

const legend = 'tratteggio = fuori copertura radar';
ok('legenda: frase breve', html.includes(legend));
ok('legenda: copre solo dove il radar vede',
   html.includes('il nowcast copre solo dove il radar vede'));
ok('legenda: fuori non e sereno',
   html.includes('fuori il dato non esiste') && html.includes('sereno'));
ok('campione del tratteggio nella legenda',
   html.includes('class="nowcast-coverage-swatch"'));

const vcount = (html.match(new RegExp(version.replace(/\./g, '\\.'), 'g')) || []).length;
ok('versione presente nel changelog', vcount >= 2, String(vcount));

if (fails.length) {
  console.error('FAIL ' + fails.length + ' / PASS ' + pass);
  for (const f of fails) console.error(' - ' + f);
  process.exit(1);
}
console.log('PASS ' + pass + '/' + pass + ' (test_nowcast_coverage_hatch, ' + version + ')');
