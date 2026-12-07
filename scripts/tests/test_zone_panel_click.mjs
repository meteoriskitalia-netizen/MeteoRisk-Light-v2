#!/usr/bin/env node
// TEST 1.3.1.4 - CLIC SU UNA ZONA: IL PANNELLO E IL TOOLTIP PARTONO DAL NOME
// SENZA IL PREFISSO TECNICO NEI TESTI VISIBILI.
// Contratto (misurato in browser reale con work_1313/scripts/e2e_1313.mjs):
//  - onZoneClick chiama selectZone(zi), NON selectTile(provincia);
//  - selectZone imposta selectedZoneIndex e aggiorna #zone-title con il nome zona;
//  - updateZonePanel svuota #zone-type e lo nasconde;
//  - il ramo provincia ripristina #zone-type (display + label) e "Provincia di X";
//  - updateZonePanel riempie nome, geografia, quota e comuni (#zone-meta);
//  - senza dati meteo la scheda resta della zona e dice "Dati non disponibili";
//  - selectTile azzera selectedZoneIndex (il ramo provincia resta invariato).
'use strict';

import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}

const zoneClick = src.slice(src.indexOf('function onZoneClick'), src.indexOf('function ensureLayer'));
const selectZone = src.slice(src.indexOf('function selectZone('), src.indexOf('function updateUI()'));
const updateZone = src.slice(src.indexOf('function updateZonePanel('), src.indexOf('function selectZone('));
const selectTile = src.slice(src.indexOf('function selectTile(index)'), src.indexOf('function selectDay('));

failFast('onZoneClick non trovata', zoneClick.length > 50);
failFast('selectZone non trovata', selectZone.length > 50);
failFast('updateZonePanel non trovata', updateZone.length > 50);
failFast('selectTile non trovata', selectTile.length > 50);

ok('onZoneClick chiama selectZone (non selectTile/provincia)',
  /W\.selectZone\(zi\)/.test(zoneClick) && !/W\.selectTile\(pi\)/.test(zoneClick));

ok('selectZone imposta selectedZoneIndex = zi', /selectedZoneIndex = zi;/.test(selectZone));
ok('selectZone aggiorna la UI (updateUI)', /updateUI\(\);/.test(selectZone));
ok('selectZone aggiorna #zone-title con il nome della zona',
  /titleEl\.innerText = zoneName \+ zoneHourSuffix\(\);/.test(updateZone));
ok('updateZonePanel usa il nome della zona (info.name)',
  /var zoneName = \(info && info\.name\) \? info\.name/.test(updateZone));
ok('updateZonePanel NON scrive il prefisso in #zone-type',
  !/typeEl\.innerText = 'Zona DPC'/.test(updateZone));
ok('updateZonePanel svuota #zone-type (nessuna etichetta al posto del nome)',
  /typeEl\.innerText = '';/.test(updateZone));
ok('updateZonePanel nasconde #zone-type quando e vuoto (nessuno spazio vuoto)',
  /typeEl\.style\.display = 'none';/.test(updateZone));
ok('ramo provincia: #zone-type torna visibile con la sua label',
  /_provTypeEl\.style\.display = ''/.test(src) &&
  /_provTypeEl\.innerText = label/.test(src));
ok('il pannello inizia dal nome della zona (#zone-title)',
  /titleEl\.innerText = zoneName \+ zoneHourSuffix\(\);/.test(updateZone) &&
  /zoneName = \(info && info\.name\) \? info\.name/.test(updateZone));
ok('#zone-meta contiene geografia, quota media e comuni',
  /info\.geography/.test(updateZone) && /quota media/.test(updateZone) && /info\.comuni_count/.test(updateZone));
ok('fallback senza dati: badge "Dati non disponibili"',
  /badge\.innerText = 'Dati non disponibili'/.test(updateZone));
ok('fallback senza dati: summary "Dati meteo non disponibili"',
  /Dati meteo non disponibili per la zona/.test(updateZone));
ok('fallback senza dati: NON nomina la provincia',
  !/Provincia di ' \+/.test(updateZone.slice(updateZone.indexOf('if (!agg)'), updateZone.indexOf('var risks = computeRisksForDualAgg'))));
ok('selectTile azzera selectedZoneIndex (ramo provincia invariato)',
  /function selectTile\(index\) \{\s*selectedZoneIndex = null;/.test(selectTile));
ok('DPCZ espone zoneInfo(zi) con le proprieta della zona',
  /zoneInfo: function \(zi\)/.test(src) && /return st\.features\[zi\]\.properties;/.test(src));
ok('showRiskSummary usa _rsTitle (zona o provincia)',
  /'<span class="rs-title">' \+ _rsTitle \+ '<\/span>'/.test(src) &&
  /_rsTitle = 'Provincia di ' \+ item\.prov;/.test(src));
const _srs = src.indexOf('function showRiskSummary');
const showSummary = src.slice(_srs, src.indexOf('var el = getRiskSummaryEl();', _srs));
const zoneTooltip = src.slice(src.indexOf('function buildZoneRiskTooltip'), src.indexOf('// Payload DICHIARATO'));
const popupTip = src.slice(src.indexOf('function tooltipHtml'), src.indexOf('function popupHtml'));
ok('showRiskSummary: ramo zona = SOLO nome (nessun prefisso)',
  /_rsTitle = \(\(_zi && _zi\.name\) \? _zi\.name : \('Zona ' \+ \(_sz \+ 1\)\)\);/.test(showSummary) &&
  !/Zona DPC/.test(showSummary));
ok('tooltip di hover: titolo = solo nome, nessun prefisso',
  /var base = '<b>' \+ escapeHtml\(p\.name \|\| 'zona'\)/.test(zoneTooltip) &&
  !/Zona DPC/.test(zoneTooltip));
ok('popup: dpc-zone-tip-title = solo nome, nessun prefisso',
  /dpc-zone-tip-title">' \+ esc\(p\.name\)/.test(popupTip) &&
  !/Zona DPC/.test(popupTip));
ok('selectZone: status-msg = solo nome (nessun prefisso)',
  /statusEl\.innerText = info\.name;/.test(selectZone) &&
  !/Zona DPC/.test(selectZone));
ok('fallback provincia: "Provincia di X" resta',
  /_rsTitle = 'Provincia di ' \+ item\.prov;/.test(src) &&
  /var zoneName = \(!isCustomCity && typeof subLabel === 'string'\) \? \('Provincia di ' \+ subLabel\) : subLabel;/.test(src));
ok('la scheda ha il nodo #zone-meta', /<div id="zone-meta"/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
