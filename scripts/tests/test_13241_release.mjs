#!/usr/bin/env node
// TEST 1.3.2.41 (BUILD 304) - release: legenda L1 Debole + nebbia [1000,200,50,20].
// Pin sintetici di release, audit rigenerati e guardie statiche.
'use strict';

import fs from 'fs';
import path from 'path';
import crypto from 'crypto';
import { fileURLToPath } from 'url';
import { appPath, appHtml, appVersion, appHtmlName, REPO_ROOT } from './_app_path.mjs';

const src = appHtml();
const sw = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const ver = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const htmlPath = appPath();
const sha = (p) => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + detail : ''}`);
  if (!cond) failures++;
}

ok('release: APP_VERSION 1.3.2.41, APP_RELEASE_DATE 2026-12-31, APP_FILE mri-light-1.3.2.41.html, VERSION BUILD=304',
  appVersion() === '1.3.2.41' && appHtmlName() === 'mri-light-1.3.2.41.html' &&
  src.includes("const APP_VERSION = '1.3.2.41';") &&
  src.includes("const APP_RELEASE_DATE = '2026-12-31';") &&
  /^VERSION=1\.3\.2\.41\nBUILD=304\nDATE=2026-12-31\nAPP_FILE=mri-light-1\.3\.2\.41\.html\n/.test(ver) &&
  /CLIENT \(1\.3\.2\.41, BUILD 304\): LEGENDA CON L1 DEBOLE E NEBBIA RICALIBRATA/.test(src));
ok('sw.js CACHE_NAME mri-1.3.2.41; 1.3.2.40 rimosso, 1.3.2.41 presente; test_13240_release sostituito',
  sw.includes("var CACHE_NAME = 'mri-1.3.2.41';") &&
  fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.41.html')) &&
  !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.40.html')) &&
  fs.existsSync(path.join(ROOT, 'scripts', 'tests', 'test_13241_release.mjs')) &&
  !fs.existsSync(path.join(ROOT, 'scripts', 'tests', 'test_13240_release.mjs')));
ok('storico preservato: VERSION e APP_CHANGELOG contengono ancora 1.3.2.40 BUILD=303',
  /VERSION=1\.3\.2\.40\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=303/.test(ver) &&
  /\{ version: '1\.3\.2\.40', date: '2026-12-30', changes: \[/.test(src) &&
  /CLIENT \(1\.3\.2\.40, BUILD 303\): CHIUSURA DEI 4 FINDING CLIENT APERTI/.test(src));
ok('changelog 1.3.2.41 dichiara L1 Debole e nebbia 1000/200/50/20 con fonti e note invariate',
  /LEGENDA CON L1 DEBOLE E NEBBIA RICALIBRATA \(L1 <1000 m, L2 <200 m, L3 <50 m, L4 <20 m\)/.test(src) &&
  /Nebbia 200-1000 m = L1 Debole/.test(src) &&
  /temporali L2 non validati/.test(src) &&
  /Verde != allerta ufficiale/.test(src));
ok('file HTML LF, nessun BOM/CR',
  !fs.readFileSync(htmlPath).includes(0x0d) && !fs.readFileSync(htmlPath).subarray(0, 3).equals(Buffer.from([0xef, 0xbb, 0xbf])));
const svs = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'SCIENTIFIC_VALIDATION_STATUS.json'), 'utf8'));
ok('SCIENTIFIC_VALIDATION_STATUS 1.3.2.41 BUILD 304 DATE 2026-12-31',
  svs.app_version === '1.3.2.41' && svs.build === 304 && svs.date === '2026-12-31');
const risk = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'RISK_METHODOLOGY.json'), 'utf8'));
ok('RISK_METHODOLOGY.json rigenerato: fogVisM [1000,200,50,20], 0 stale comments, html sha = release, live coerente',
  JSON.stringify(risk.declared.thresholds.fogVisM) === JSON.stringify([1000, 200, 50, 20]) &&
  risk.static.stale_comments.length === 0 &&
  risk.sources.html.path === 'mri-light-1.3.2.41.html' &&
  risk.sources.html.sha256 === sha(htmlPath) &&
  risk.static.threshold_texts.fog_help_uses_table === true &&
  risk.live.totals.cases === 1836);
const ua = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'UNCERTAINTY_AUDIT.json'), 'utf8'));
const ta = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'TRACKING_AUDIT.json'), 'utf8'));
ok('UNCERTAINTY_AUDIT e TRACKING_AUDIT rigenerati su 1.3.2.41 BUILD 304',
  ua.generated_from.app_version === '1.3.2.41' && ua.generated_from.build === 304 && ua.generated_from.app_file === 'mri-light-1.3.2.41.html' &&
  ta.generated_from.app_version === '1.3.2.41' && ta.generated_from.build === 304 && ta.generated_from.app_file === 'mri-light-1.3.2.41.html');

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
