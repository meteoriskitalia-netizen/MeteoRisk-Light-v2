#!/usr/bin/env node
// TEST 1.3.2.38 (BUILD 301) - release: nowcast fino a +60 e NCEP GFS 0.013.
// Pin sintetici di release + testi UI + guardie client (i dettagli di flusso
// sono in test_13234_multimodel.mjs e test_nowcast_*.mjs).
'use strict';

import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { appPath, appHtml, appVersion, appHtmlName, REPO_ROOT } from './_app_path.mjs';

const src = appHtml();
const sw = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const ver = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + detail : ''}`);
  if (!cond) failures++;
}

ok('release: APP_VERSION 1.3.2.38, APP_FILE mri-light-1.3.2.38.html, VERSION BUILD=301',
  appVersion() === '1.3.2.38' && appHtmlName() === 'mri-light-1.3.2.38.html' &&
  src.includes("const APP_VERSION = '1.3.2.38';") &&
  /^VERSION=1\.3\.2\.38\nBUILD=301\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.38\.html\n/.test(ver) &&
  /CLIENT \(1\.3\.2\.38, BUILD 301\): NOWCAST FINO A \+60 MINUTI E NCEP GFS 0\.013/.test(src));
ok('sw.js CACHE_NAME mri-1.3.2.38; 1.3.2.37 rimosso, 1.3.2.38 presente',
  sw.includes("var CACHE_NAME = 'mri-1.3.2.38';") &&
  fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.38.html')) &&
  !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.37.html')));
ok('storico preservato: VERSION contiene ancora il blocco 1.3.2.37 BUILD=300',
  /VERSION=1\.3\.2\.37\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=300/.test(ver));

// --- Nowcast +60 ---
ok('nowcast: opzione prodotto e help citano 5-60 min (12 lead), non 5-90',
  /player a frame da 5 a 60 minuti \(passo 5, 12 lead\)/.test(src) &&
  /mostra pioggia prevista a 5-60 min \(passo 5, 12 lead\)/.test(src) &&
  /Nowcast pioggia<\/b> \(SRI DPC, 5-60 min\)/.test(src) &&
  /<span class="ms-sub">\+5\.\.\+60 min<\/span>/.test(src) &&
  !/da 5 a 90 minuti/.test(src) && !/prevista a 5-90 min/.test(src));
ok('nowcast: nota legenda +60 onesta (oltre +60 non pubblicato) e pulsanti ensemble 5-60',
  /id="nowcast-legend-note"[^>]*>[^<]*si ferma a \+60 minuti[^<]*oltre \+60 non viene pubblicato nulla/.test(src) &&
  (src.match(/nei prossimi 5-60 minuti/g) || []).length === 5 &&
  !/nei prossimi 5-90 minuti/.test(src));
ok('nowcast client: filtro duro maxLead=60 in nowcastLeadList + fallback maxLead 60 clampato',
  /function nowcastLeadList\(d\) \{[\s\S]*?var maxLead = 60;[\s\S]*?if \(m > maxLead\) continue;/.test(src) &&
  /function nowcastReliabilityText\(d\) \{[\s\S]*?var maxLead = 60;[\s\S]*?Math\.min\(60, parseInt\(d\.truncation\.max_lead_min, 10\)\)/.test(src) &&
  /function nowcastLowReliability\(lead\) \{\s*\n\s*var thr = 60;/.test(src));
ok('nowcast: striscia e verifica senza +90 (caption +5..+60, orizzonte +60, nessun lead90)',
  src.includes("lead +5..+60 min' + slotTxt + ' \\u00B7 oltre +60 min nessun dato nowcast") &&
  src.includes('id="nowcast-rel-horizon"') && src.includes('data-nowcast-horizon="1"') &&
  !src.includes('data-nowcast-lead90') && !src.includes('id="nowcast-rel-lead90"') &&
  !src.includes('data-nowcast-backtest="1"') === false);

// --- NCEP GFS 0.013 in Piogge previste ---
const sel = (src.match(/<select id="fm-snow-model-select"[\s\S]*?<\/select>/) || [''])[0];
ok('selettore Piogge previste: opzione ncep_gfs013 (solo accumulo, senza quota neve) + nota GFS 0.025 escluso',
  /<option value="ncep_gfs013"[^>]*>NCEP GFS 0\.013 \(solo accumulo, senza quota neve\)<\/option>/.test(sel) &&
  sel.includes('GFS 0.025 escluso: il modello non fornisce campi precipitazione') &&
  !/value="ncep_gfs025"/.test(sel));
ok('FM_SNOW_MODELS: 6 modelli, ncep_gfs013 snowlevel:false, helper snowModelHasSnowLevel, nota dedicata',
  (src.match(/\{ id: '/g) || []).length >= 6 &&
  /id: 'ncep_gfs013', label: 'NCEP GFS 0\.013', short: 'GFS 0\.013', source: 'NCEP GFS 0\.013', partial: false, snowlevel: false/.test(src) &&
  /function snowModelHasSnowLevel\(id\) \{/.test(src) &&
  /Quota neve non disponibile: ' \+ snowModelShort\(id\) \+ ' solo accumulo pioggia\/neve/.test(src) &&
  /quota neve: n\.d\. \(non fornita dal modello\)/.test(src) &&
  /if \(snowCells === null\) \{/.test(src) && /dato neve assente nel modello/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
