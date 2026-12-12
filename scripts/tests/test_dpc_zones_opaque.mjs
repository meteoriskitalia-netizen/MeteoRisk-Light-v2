#!/usr/bin/env node
// TEST 1.3.1.8 - SOTTO LE ZONE DPC NON SI VEDE LA BASEMAP.
//
// Difetto corretto: con le 187 zone attive il fill delle zone era a 0.55 e
// lasciava trasparire la basemap OSM (che contiene i confini delle 20
// regioni) e il riempimento delle 107 province: in mappa sembravano
// "regioni sfocate". Non esiste un layer vettoriale regions/admin1: le
// regioni sono nelle tile OSM. Il fill delle zone diventa OPACO (1) e il
// gate e' lo stesso di _zoneBordersOff: lo stile esiste solo con DPCZ
// attivo; senza il dato zone il modulo non parte e la basemap torna.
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

const styleZone = src.slice(src.indexOf('function styleZone'),
  src.indexOf('function riskLine'));
const restyle = src.slice(src.indexOf('function restyleBorderOverlay'),
  src.indexOf('function updateMarkerSelection'));
const moduleGuard = src.slice(src.indexOf("if (!DOC || DOC.schema !== SCHEMA"),
  src.indexOf("function decodeRing"));

failFast('styleZone non trovata', styleZone.length > 50);
failFast('restyleBorderOverlay non trovata', restyle.length > 50);
failFast('guardia del modulo DPCZ non trovata', moduleGuard.length > 20);

ok('styleZone: fill delle zone OPACO (1)',
  /fillOpacity:\s*1\b/.test(styleZone));
ok('styleZone: niente fill 0.55/0.10 (basemap sotto le zone)',
  !/fillOpacity:\s*agg\s*\?/.test(styleZone) &&
  !/fillOpacity:\s*0\.55\b/.test(styleZone) &&
  !/fillOpacity:\s*0\.10\b/.test(styleZone));
ok('styleZone: il commento dichiara che le regioni sono nelle tile OSM',
  /tile OSM/.test(styleZone) && /regions/.test(styleZone) && /admin1/.test(styleZone));
ok('styleZone: bordo delle zone resta (prodotto)',
  /weight:\s*0\.6/.test(styleZone) && /className:\s*'dpc-zone'/.test(styleZone));
ok('gate _zoneBordersOff: usa DPCZ.isActive()',
  /_zoneBordersOff\s*=\s*!!\(typeof DPCZ !== 'undefined' && DPCZ\.isActive && DPCZ\.isActive\(\)\)/.test(restyle));
ok('gate _zoneBordersOff: con zone attive i bordi provincia sono weight 0/opacity 0',
  /if \(_zoneBordersOff\) \{\s*layer\.setStyle\(\{ fill: false, weight: 0, opacity: 0 \}\);/.test(restyle));
ok('fallback: senza il dato zone il modulo non parte (return anticipato)',
  /W\.__dpcZoneStatus = \{ ready: false/.test(moduleGuard) && /return;/.test(moduleGuard));
ok('DPCZ.isActive esiste ed e lo stesso gate usato dai bordi',
  /isActive: function \(\) \{ return !!\(st\.active && st\.booted\); \}/.test(src));
ok('nessun layer vettoriale regioni/admin1 creato dall app',
  !/L\.geoJSON\([^)]*regions/i.test(src) && !/admin1Layer/i.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
