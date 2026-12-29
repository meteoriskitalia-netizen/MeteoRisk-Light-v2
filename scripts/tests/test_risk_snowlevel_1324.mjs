#!/usr/bin/env node
// TEST 1.3.2.4 (BUILD 267) - QUOTA NEVE nel riepilogo rischi (riskLevelImpact).
// Regola: quota neve = zero termico (freezing_level_height) - 500 m, calcolata SOLO
// nelle ore con snowfall_water_equivalent > 0, arrotondata a 100 m, con +/-300 m
// dichiarato nel testo. Se SWE o FL mancano, o nessuna ora ha SWE > 0 -> nessuna
// quota (mai il freezing level grezzo, che resta la mappa "Quota dello zero").
// Estrae le FUNZIONI VERE dall'HTML (nessuna copia) e le esegue in sandbox.
'use strict';

import fs from 'node:fs';
import vm from 'node:vm';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion } from './_app_path.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, '..', '..');
const src = fs.readFileSync(appPath(), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' :: ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function extractFunc(name, s = src) {
  const start = s.indexOf('function ' + name + '(');
  failFast('funzione ' + name + ' non trovata', start >= 0);
  let i = s.indexOf('{', start);
  let depth = 0;
  for (let k = i; k < s.length; k++) {
    const ch = s[k];
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return s.slice(start, k + 1);
    }
  }
  failFast('funzione ' + name + ' non chiusa', false);
}

// Funzioni reali estratte dall'HTML
const ctx = { console,
  RISK_LEVEL_THRESHOLDS: { snowByBand: { low: [2, 5, 15, 30], high: [5, 15, 30, 50], veryhigh: [10, 30, 50, 70] }, fogVisM: [1000, 200, 50, 20],
    coldByBand: { low: [0, -8, -12, -20], high: [-5, -12, -20, -25] } } };
vm.createContext(ctx);
vm.runInContext([
  extractFunc('riskThresholds'),
  extractFunc('riskSnowThresholdText'),
  extractFunc('computeSnowLevelM'),
  extractFunc('snowLevelForAgg'),
  extractFunc('snowLevelImpactText'),
  extractFunc('riskLevelImpact')
].join('\n'), ctx, { filename: 'risk_snowlevel.js' });
const { computeSnowLevelM, snowLevelForAgg, snowLevelImpactText, riskLevelImpact } = ctx;
failFast('computeSnowLevelM non caricata', typeof computeSnowLevelM === 'function');
failFast('riskLevelImpact non caricata', typeof riskLevelImpact === 'function');

// Fixture: 3 giorni x 24 ore. Array SWE e FL con null di default.
function hourlyFixture(sweIdx, flIdx) {
  const swe = Array(72).fill(null);
  const fl = Array(72).fill(null);
  for (const [i, v] of Object.entries(sweIdx || {})) swe[Number(i)] = v;
  for (const [i, v] of Object.entries(flIdx || {})) fl[Number(i)] = v;
  return { snowfall_water_equivalent: swe, freezing_level_height: fl };
}

// ===========================================================================
// A. computeSnowLevelM - regola FL-500 m solo ore SWE>0, arrotondata a 100 m
// ===========================================================================
{
  // FL 2000 + SWE > 0 (ora 3 del giorno 1) -> 1500 m
  const h = hourlyFixture({ 27: 0.6 }, { 27: 2000 });
  ok('A1: FL 2000 + SWE>0 -> 1500 m (vista giornaliera)',
    computeSnowLevelM(h, 1, 'all') === 1500, String(computeSnowLevelM(h, 1, 'all')));
  ok('A2: FL 2000 + SWE>0 -> 1500 m (vista oraria, stessa ora)',
    computeSnowLevelM(h, 1, '3') === 1500, String(computeSnowLevelM(h, 1, '3')));
  ok('A3: vista oraria su ora SENZA SWE -> null (nessuna quota inventata)',
    computeSnowLevelM(h, 1, '4') === null, String(computeSnowLevelM(h, 1, '4')));

  // Ore senza SWE ignorate: FL basso (1000 m -> 500 m) in ore asciutte/nulle NON conta;
  // restano solo le ore nevose (FL 2600 e 2500 -> minimo 2500 - 500 = 2000 m).
  const hIgnore = hourlyFixture(
    { 24: 0, 25: null, 26: 0, 27: 0.4, 28: 1.2 },
    { 24: 1000, 25: 1000, 26: 1000, 27: 2600, 28: 2500 });
  ok('A4: ore senza SWE (0/null) ignorate -> resta il min FL delle ore nevose (2500-500 -> 2000 m)',
    computeSnowLevelM(hIgnore, 1, 'all') === 2000,
    String(computeSnowLevelM(hIgnore, 1, 'all')));
  const hNoSwe = hourlyFixture({ 27: 0, 28: null }, { 27: 3000, 28: 2500 });
  ok('A5: nessuna ora con SWE>0 -> null',
    computeSnowLevelM(hNoSwe, 1, 'all') === null, String(computeSnowLevelM(hNoSwe, 1, 'all')));

  // FL assente
  const hNoFl = hourlyFixture({ 27: 0.8 }, {});
  ok('A6: SWE>0 ma FL null -> null (niente quota)',
    computeSnowLevelM(hNoFl, 1, 'all') === null, String(computeSnowLevelM(hNoFl, 1, 'all')));
  const hNoSweField = { freezing_level_height: Array(72).fill(2000) };
  ok('A7: campo snowfall_water_equivalent assente -> null',
    computeSnowLevelM(hNoSweField, 0, 'all') === null, String(computeSnowLevelM(hNoSweField, 0, 'all')));
  const hNoFlField = { snowfall_water_equivalent: Array(72).fill(1) };
  ok('A8: campo freezing_level_height assente -> null',
    computeSnowLevelM(hNoFlField, 0, 'all') === null, String(computeSnowLevelM(hNoFlField, 0, 'all')));
  ok('A9: hourly null -> null', computeSnowLevelM(null, 0, 'all') === null);

  // Arrotondamento a 100 m (come il resto del client)
  const round = (fl) => computeSnowLevelM(hourlyFixture({ 0: 1 }, { 0: fl }), 0, 'all');
  ok('A10: FL 2370 -> 1870 -> 1900 m', round(2370) === 1900, String(round(2370)));
  ok('A11: FL 2249 -> 1749 -> 1700 m', round(2249) === 1700, String(round(2249)));
  ok('A12: FL 2250 -> 1750 -> 1800 m', round(2250) === 1800, String(round(2250)));
  ok('A13: FL 2000 -> 1500 m esatto', round(2000) === 1500, String(round(2000)));
  ok('A14: FL 400 -> -100 -> pavimento 0 m', round(400) === 0, String(round(400)));
  ok('A15: risultato sempre multiplo di 100',
    [1999, 2051, 2600, 3100, 3550].every((fl) => round(fl) % 100 === 0));

  // Isolamento del giorno: il giorno 0 non usa la neve del giorno 1
  const hDays = hourlyFixture(
    { 2: 1, 30: 1 }, { 2: 2400, 30: 2000 });
  ok('A16: giorno 0 usa solo le proprie ore (FL 2400 -> 1900 m)',
    computeSnowLevelM(hDays, 0, 'all') === 1900, String(computeSnowLevelM(hDays, 0, 'all')));
  ok('A17: giorno 1 usa solo le proprie ore (FL 2000 -> 1500 m)',
    computeSnowLevelM(hDays, 1, 'all') === 1500, String(computeSnowLevelM(hDays, 1, 'all')));
  ok('A18: giorno 2 senza neve -> null',
    computeSnowLevelM(hDays, 2, 'all') === null, String(computeSnowLevelM(hDays, 2, 'all')));

  // Vista oraria: un\'altra ora nevosa non entra nel conto
  const hHour = hourlyFixture({ 5: 1, 6: 1 }, { 5: 2000, 6: 2900 });
  ok('A19: vista oraria ora 5 -> 1500 m (ignora ora 6)',
    computeSnowLevelM(hHour, 0, '5') === 1500, String(computeSnowLevelM(hHour, 0, '5')));
  ok('A20: vista oraria ora 6 -> 2400 m (2900-500)',
    computeSnowLevelM(hHour, 0, '6') === 2400, String(computeSnowLevelM(hHour, 0, '6')));
}

// ===========================================================================
// B. snowLevelForAgg - minimo fra punti/modelli; MAI freezingLevel grezzo
// ===========================================================================
{
  ok('B1: agg.snowLevel diretto', snowLevelForAgg({ snowLevel: 1500 }) === 1500);
  ok('B2: _zonePointAggs -> minimo fra i punti (ignora null)',
    snowLevelForAgg({ snowLevel: 1900, _zonePointAggs: [
      { snowLevel: 1900 }, { snowLevel: 1500 }, { snowLevel: null }
    ] }) === 1500);
  ok('B3: _zonePointAggs tutti null -> null (non usa il proprio snowLevel)',
    snowLevelForAgg({ snowLevel: 1900, _zonePointAggs: [{ snowLevel: null }, {}] }) === null);
  ok('B4: _modelAggA null, _modelAggB 1400 -> 1400',
    snowLevelForAgg({ _modelAggA: { snowLevel: null }, _modelAggB: { snowLevel: 1400 } }) === 1400);
  ok('B5: due modelli -> minimo (1600 vs 1500 -> 1500)',
    snowLevelForAgg({ _modelAggA: { snowLevel: 1600 }, _modelAggB: { snowLevel: 1500 } }) === 1500);
  ok('B6: dual annidato con _zonePointAggs -> minimo globale 1500',
    snowLevelForAgg({
      _modelAggA: { _zonePointAggs: [{ snowLevel: 1700 }, { snowLevel: 2000 }] },
      _modelAggB: { _zonePointAggs: [{ snowLevel: null }, { snowLevel: 1500 }] }
    }) === 1500);
  ok('B7: SOLO freezingLevel grezzo (senza snowLevel) -> null, mai usato come quota neve',
    snowLevelForAgg({ freezingLevel: 2000 }) === null &&
    snowLevelForAgg({ freezingLevel: 2000, snowLevel: null }) === null);
  ok('B8: agg null -> null', snowLevelForAgg(null) === null);
}

// ===========================================================================
// C. Testo e riskLevelImpact
// ===========================================================================
{
  const txt = snowLevelImpactText({ snowLevel: 1500 });
  ok('C1: testo quota neve: "Quota neve attorno ai 1500 m (±300 m)."',
    txt === 'Quota neve attorno ai 1500 m (\u00b1300 m).', JSON.stringify(txt));
  ok('C2: snowLevel null -> nessun testo quota neve', snowLevelImpactText({ snowLevel: null }) === '');
  ok('C3: freezingLevel grezzo senza snowLevel -> nessun testo',
    snowLevelImpactText({ freezingLevel: 2000 }) === '');

  const snowBase = [
    'Neve prevista: possibili accumuli deboli, attenzione alla viabilita.',
    'Neve moderata: possibili disagi locali.',
    'Neve abbondante: disagi a circolazione e trasporti.',
    'Neve estrema: possibili isolamenti.'
  ];
  const baseByLevel = [1, 2, 3, 4].map((lv) => snowBase[lv - 1] + ' Soglia: ' + ctx.riskSnowThresholdText(lv) + '.');
  let allOk = true;
  for (let lv = 1; lv <= 4; lv++) {
    const t = riskLevelImpact({ id: 'snow', level: lv }, { snowLevel: 1500 });
    const want = baseByLevel[lv - 1] + ' Quota neve attorno ai 1500 m (\u00b1300 m).';
    if (t !== want) { allOk = false; console.log('    lv', lv, JSON.stringify(t)); }
  }
  ok('C4: riskLevelImpact snow livelli 1-4: frase + soglia 24h per fascia + " Quota neve attorno ai 1500 m (±300 m)."', allOk);

  const noQ = riskLevelImpact({ id: 'snow', level: 2 }, { snowLevel: null });
  ok('C5: snowLevel null -> frase base senza alcuna quota',
    noQ === baseByLevel[1] && !/Quota neve/.test(noQ), JSON.stringify(noQ));
  const rawOnly = riskLevelImpact({ id: 'snow', level: 3 }, { freezingLevel: 2000 });
  ok('C6: freezingLevel grezzo 2000 -> NESSUNA "Quota neve" (regressione del difetto)',
    rawOnly === baseByLevel[2] && !/Quota neve/.test(rawOnly), JSON.stringify(rawOnly));
  const viaZone = riskLevelImpact({ id: 'snow', level: 1 },
    { _zonePointAggs: [{ snowLevel: 1700 }, { snowLevel: 1500 }] });
  ok('C7: riskLevelImpact usa il minimo dei punti (_zonePointAggs) -> 1500 m',
    /Quota neve attorno ai 1500 m \(\u00b1300 m\)\.$/.test(viaZone), JSON.stringify(viaZone));
  const sp = riskLevelImpact({ id: 'snow_possible', level: 1 }, { snowLevel: 1500 });
  ok('C8: snow_possible invariato (nessuna quota neve: stima senza SWE)',
    /^Neve possibile in quota/.test(sp) && !/Quota neve/.test(sp));
  const wind = riskLevelImpact({ id: 'wind', level: 1 }, { snowLevel: 1500 });
  ok('C9: altri rischi invariati (wind L1)',
    wind === 'Vento moderato: solo lievi raffiche, nessun impatto rilevante.');

  // Rounding end-to-end: FL 2370 + SWE>0 -> 1900 m nel testo
  const q = computeSnowLevelM(hourlyFixture({ 2: 0.5 }, { 2: 2370 }), 0, 'all');
  const t = riskLevelImpact({ id: 'snow', level: 2 }, { snowLevel: q });
  ok('C10: end-to-end FL 2370 + SWE>0 -> "Quota neve attorno ai 1900 m (±300 m)."',
    /Quota neve attorno ai 1900 m \(\u00b1300 m\)\.$/.test(t), JSON.stringify(t));
}

// ===========================================================================
// D. Wiring nel sorgente e invarianti (mappa Quota dello zero, sintesi, badge)
// ===========================================================================
{
  ok('D1: computeAggregateForStore espone snowLevel = computeSnowLevelM(store.hourly, currentDay, currentHour)',
    /freezingLevel: hourData\.freezingLevel \?\? null,\s*\n\s*snowLevel: computeSnowLevelM\(store\.hourly, currentDay, currentHour\),/.test(src));
  ok('D2: mergeModelAnalyses imposta merged.snowLevel = snowLevelForAgg(merged)',
    /merged\.snowLevel = snowLevelForAgg\(merged\);\s*\n\s*return merged;/.test(src));
  ok('D3: riskLevelImpact NON usa piu il FL grezzo (via fzl/Math.round(fzl))',
    !/Math\.round\(fzl\)\s*\+\s*' m\.'/.test(src) &&
    !/function riskLevelImpact\(r, agg\) \{\s*\n\s*var fzl = agg && agg\.freezingLevel;/.test(src));
  ok('D4: riskLevelImpact snow usa snowLevelImpactText e dichiara ±300 m',
    /case 'snow': \{[\s\S]{0,1200}var qNeve = snowLevelImpactText\(agg\);[\s\S]{0,300}return qNeve \? \(snowImp \+ ' ' \+ qNeve\) : snowImp;/.test(src) &&
    /return 'Quota neve attorno ai ' \+ q \+ ' m \(\\u00b1300 m\)\.';/.test(extractFunc('snowLevelImpactText')));
  ok('D5: regola esistente delle sintesi invariata (FL-500 solo ore SWE>0; arrotondamento 100 m)',
    /if \(sw !== null && sw !== undefined && isFinite\(sw\) && Number\(sw\) > 0\) \{\s*\n\s*snowQ\.push\(Number\(fl\) - 500\);/.test(src) &&
    /Math\.max\(0, Math\.round\(st\.snowQMin \/ 100\) \* 100\)/.test(src));
  ok('D6: mappa "Quota dello zero" NON toccata (etichetta + variabile curata + freezingLevel grezzo)',
    /freezing_level_height: 'Quota dello zero'/.test(src) &&
    /var FM_CURATED_VARS = \[[^\]]*'freezing_level_height'/.test(src) &&
    /freezingLevel: max\(sliceFrz\)/.test(src) &&
    /freezingLevel: hourData\.freezingLevel \?\? null,/.test(src));
  ok('D7: SnowIceBadge 3.2.0 e soglie neve 24h per fascia (2/5/15/30 e 5/15/30/50, snowFractionMin 0.5, FL-500)',
    /levelsCm24hLow: RISK_THRESHOLDS\.snowByBand\.low/.test(src) && /levelsCm24hHigh: RISK_THRESHOLDS\.snowByBand\.high/.test(src) && /snowFractionMin: 0\.5/.test(src) &&
    /freezingLevelOffsetM: 500/.test(src) && /var VERSION = '3\.2\.0';/.test(src));
  ok('D8: nessun nuovo layer/mappa quota neve (FM_VAR_LABELS senza snow_level, proposta P1 non fatta)',
    !/snow_level_height/.test(src) && !/['"]?: ['"]?Quota neve['"]/.test(src));
}

// ===========================================================================
// E. Versione / VERSION / sw.js / changelog
// ===========================================================================
{
  const v = appVersion();
  ok('E1: APP_VERSION = ' + v, new RegExp("const APP_VERSION = '" + v.replace(/\./g, '\\.') + "';").test(src));
  const vl = versionSrc.split(/\r?\n/);
  ok('E2: VERSION head coerente con APP_FILE/appVersion',
    vl[0] === 'VERSION=' + v && /^BUILD=\d+$/.test(vl[1]) && /^DATE=\d{4}-\d{2}-\d{2}$/.test(vl[2]) &&
    vl[3] === 'APP_FILE=mri-light-' + v + '.html', vl.slice(0, 4).join('|'));
  ok('E3: sw.js CACHE_NAME coerente con APP_FILE (mri-' + v + ')',
    swSrc.indexOf("var CACHE_NAME = 'mri-" + v + "';") >= 0);
  ok('E4: changelog 1.3.2.4 presente (quota neve FL-500, ±300, solo SWE>0)',
    /\{ version: '1\.3\.2\.4', date: '2026-12-20', changes: \[/.test(src) &&
    /snowfall_water_equivalent > 0/.test(src) && /Quota neve attorno ai 1500 m/.test(src));
  ok('E5: release 1.3.2.4 / BUILD 267 / APP_FILE mri-light-1.3.2.4.html (storico in VERSION) + release corrente coerente',
    versionSrc.includes('VERSION=1.3.2.4\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=267') &&
    versionSrc.includes('APP_FILE=mri-light-1.3.2.4.html') &&
    vl[0] === 'VERSION=' + v && vl[3] === 'APP_FILE=mri-light-' + v + '.html');
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
