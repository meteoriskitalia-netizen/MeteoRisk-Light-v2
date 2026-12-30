#!/usr/bin/env node
// TEST 1.3.2.40 (BUILD 303) - release: chiusura dei 4 finding client
// (C F11, C F14, D F3, D F12). Pin sintetici di release + guardie statiche;
// i flussi sono in test_13240_findings.mjs.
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

ok('release: APP_VERSION 1.3.2.40, APP_FILE mri-light-1.3.2.40.html, VERSION BUILD=303',
  appVersion() === '1.3.2.40' && appHtmlName() === 'mri-light-1.3.2.40.html' &&
  src.includes("const APP_VERSION = '1.3.2.40';") &&
  /^VERSION=1\.3\.2\.40\nBUILD=303\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.40\.html\n/.test(ver) &&
  /CLIENT \(1\.3\.2\.40, BUILD 303\): CHIUSURA DEI 4 FINDING CLIENT APERTI \(C F11, C F14, D F3, D F12\)/.test(src));
ok('sw.js CACHE_NAME mri-1.3.2.40; 1.3.2.39 rimosso, 1.3.2.40 presente',
  sw.includes("var CACHE_NAME = 'mri-1.3.2.40';") &&
  fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')) &&
  !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.39.html')));
ok('storico preservato: VERSION contiene ancora il blocco 1.3.2.39 BUILD=302',
  /VERSION=1\.3\.2\.39\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=302/.test(ver));
ok('C F11: client/dpc_zones_module.js rimosso e nessun riferimento residuo',
  !fs.existsSync(path.join(ROOT, 'client', 'dpc_zones_module.js')) && !/<script[^>]*dpc_zones_module/.test(src));
ok('C F14: una sola definizione fogScoreC nell\'HTML',
  (src.match(/function\s+fogScoreC\s*\(/g) || []).length === 1);
ok('D F3: motionScale 0.8 nel worker N1 (worker + HTML) e N1 browser non avviato',
  fs.readFileSync(path.join(ROOT, 'client', 'nowcast-worker.js'), 'utf8').includes('motionScale: 0.8') &&
  src.includes('motionScale: 0.8, // 1.3.2.40 D F3') &&
  /nowcastClient\.state = 'server';[\s\S]{0,120}\n\s+return;/.test(src));
ok('D F12: con timeline il selettore run e\' visibile (fmTimelineRuns + ramo timeline in fmRunChanged)',
  /function fmTimelineRuns\(\)/.test(src) &&
  /function fmPopulateRunSelector\(\) \{[\s\S]{0,300}var tlRuns = fmTimelineRuns\(\)/.test(src) &&
  /function fmRunChanged\(\) \{[\s\S]{0,200}var tlFrames = fmTimelineFramesActive\(\);/.test(src) &&
  !/il selettore non ha piu' un significato e viene NASCOSTO/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
