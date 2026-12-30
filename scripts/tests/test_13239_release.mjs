#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - release: GFS 0.013 con quota neve guidata dai
// flag del manifest/sectors + P2 Fase 1 client (asset colonnare con fallback).
// Pin sintetici di release + guardie statiche; i flussi sono in
// test_13234_multimodel.mjs (GFS013 quota) e test_13239_points_client.mjs.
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

ok('release: APP_VERSION 1.3.2.39, APP_FILE mri-light-1.3.2.39.html, VERSION BUILD=302',
  appVersion() === '1.3.2.39' && appHtmlName() === 'mri-light-1.3.2.39.html' &&
  src.includes("const APP_VERSION = '1.3.2.39';") &&
  /^VERSION=1\.3\.2\.39\nBUILD=302\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.39\.html\n/.test(ver) &&
  /CLIENT \(1\.3\.2\.39, BUILD 302\): PIOGGE PREVISTE - NCEP GFS 0\.013 CON QUOTA NEVE GUIDATA DAI FLAG DEL MANIFEST; P2 FASE 1 CLIENT/.test(src));
ok('sw.js CACHE_NAME mri-1.3.2.39; 1.3.2.38 rimosso, 1.3.2.39 presente',
  sw.includes("var CACHE_NAME = 'mri-1.3.2.39';") &&
  fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.39.html')) &&
  !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.38.html')));
ok('storico preservato: VERSION contiene ancora il blocco 1.3.2.38 BUILD=301',
  /VERSION=1\.3\.2\.38\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=301/.test(ver));

// --- A) GFS 0.013 quota neve da flag manifest/sectors ---
ok('A1: lettura flag dal manifest: fmSnowFlagsFromManifest/Sectors/Normalize + snow_level_available/null_reason/source/partial/missing',
  /function fmSnowFlagsFromManifest\(j, variable\)/.test(src) &&
  /function fmSnowFlagsFromSectors\(j\)/.test(src) &&
  /function fmSnowFlagsNormalize\(o\)/.test(src) &&
  /snow_level_available/.test(src) && /snow_level_null_reason/.test(src) &&
  /snow_level_source/.test(src) && /snow_level_resolution_deg/.test(src) &&
  /snow_level_regridded/.test(src) && /snow_level_partial/.test(src) &&
  /snow_level_missing_valid_times/.test(src) && /snow_level_missing_days/.test(src) &&
  /snow_level_days_without_data/.test(src));
ok('A2: manifest URL dall\'index (themes.light.manifest) + ensure con cache per regione|dominio|run|variabile',
  /function fmSnowManifestUrl\(variable, region, runId, domain\)/.test(src) &&
  /function fmSnowFlagsEnsure\(variable\)/.test(src) &&
  src.includes("var key = region + '|' + domain + '|' + runId + '|' + v;") &&
  src.includes("themes") && src.includes('fmWebpIndex.domains'));
ok('A3: etichetta selettore dinamica "(quota neve da GFS 0.25)" / "(solo accumulo, senza quota neve)" + nota "da GFS 0.25 (0.25°, riproiettata)"',
  src.includes("o.textContent = 'NCEP GFS 0.013 ' + (srcG ? '(quota neve da GFS 0.25)' : '(con quota neve)');") &&
  src.includes("o.textContent = 'NCEP GFS 0.013 (solo accumulo, senza quota neve)';") &&
  src.includes("return 'da GFS 0.25' + res;") &&
  /function snowUpdateModelOptionLabels\(\)/.test(src));
ok('A4: giorni/righe senza quota = n.d. + motivo gfs025_frame_missing; snow_level_partial dichiarato in UI (legenda, chip, settori)',
  src.includes('gfs025_frame_missing') &&
  src.includes('data-snow-level-partial="1"') &&
  src.includes('data-snow-level-available="0"') &&
  src.includes('quota neve: n.d.') &&
  src.includes('Quota neve parziale') &&
  src.includes('Quota neve n.d. in questo giorno (') &&
  src.includes('fmSnowPartialText'));
ok('A5: fallback legado invariato: manifest senza flag -> neve statica del modello; GFS013 "senza quota neve" come prima',
  /function snowModelHasSnowLevel\(id\) \{[\s\S]{0,420}\(d && d\.snowlevel === false\)/.test(src) &&
  /id: 'ncep_gfs013', label: 'NCEP GFS 0\.013', short: 'GFS 0\.013', source: 'NCEP GFS 0\.013', partial: false, snowlevel: false/.test(src) &&
  /<option value="ncep_gfs013"[^>]*>NCEP GFS 0\.013 \(solo accumulo, senza quota neve\)<\/option>/.test(src));

// --- B) P2 Fase 1 client: asset colonnare ---
ok('B1: loadStaticDataset prova prima meteorisk-points-client.json; fallback canonico dichiarato (warn + stato)',
  src.includes("DATASET_PREFIX + 'meteorisk-points-client.json?v='") &&
  src.indexOf("meteorisk-points-client.json?v=") < src.indexOf("var payloadUrl = DATASET_PREFIX + 'meteorisk-points.json?v='") &&
  src.includes('meteorisk-points-client.json non usabile') &&
  src.includes('fallback a meteorisk-points.json') &&
  src.includes('clientFallbackReason') && src.includes('clientAsset'));
ok('B2: normalizeClientPayload schema mri-points-client/1, array colonna riusati, nessun [null x 72]',
  /function normalizeClientPayload\(payload\)/.test(src) &&
  src.includes("payload.client_format !== 'mri-points-client/1'") &&
  src.includes('points_meta') && src.includes('models_columnar') &&
  !/new Array\(72\)/.test(src) && src.includes('I campi omessi restano assenti'));
ok('B3: ecmwfHourlyCoverage usa il coverageHint (arguments[1]) e payload.coverage.ecmwf_ifs (fast-path)',
  /function ecmwfHourlyCoverage\(points\) \{/.test(src) &&
  /var coverageHint = \(arguments\.length > 1\) \? arguments\[1\] : null;/.test(src) &&
  src.includes('payload.coverage.ecmwf_ifs') &&
  src.includes('ECMWF') && src.includes('campi orari (') &&
  src.includes("datasetState.ecmwfCoverageSource = _ecCovHint ? 'coverage' : 'scan'"));
ok('B4: status line dichiara l\'asset usato (client colonnare / canonico fallback / compatto)',
  src.includes('asset client colonnare (mri-points-client/1)') &&
  src.includes('asset canonico (fallback client: ') &&
  src.includes('asset compatto (fallback)'));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
