#!/usr/bin/env node
// TEST 1.3.1.11 (BUILD 249) - MAPPA RISCHI P0:
//   A) nebbia da visibility (WMO: <1000 m L1, <500 L2, <200 L3, <50 L4;
//      visibile di default; fallback codice WMO 45/48 L1 dove visibility manca;
//      visibility/cloud_cover/snowfall_water_equivalent in HOURLY_PARAMS);
//   B) scala unica badge <-> fill (stesse soglie pioggia/raffiche per R2 e
//      badge; thunderstorm fuori da R2_COVERED; giornaliera su cumulate 24 h);
//   C) selectDay() richiama window.hydroRefreshForDay().
'use strict';

import fs from 'fs';
import vm from 'vm';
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

// ---------- estrazione funzioni con conteggio graffe ----------
function extractFunc(name) {
  const start = src.indexOf('function ' + name + '(');
  failFast('funzione ' + name + ' non trovata', start >= 0);
  let i = src.indexOf('{', start);
  let depth = 0;
  for (let k = i; k < src.length; k++) {
    const ch = src[k];
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return src.slice(start, k + 1);
    }
  }
  failFast('funzione ' + name + ' non chiusa', false);
}

// ===========================================================================
// A. NEBBIA DA VISIBILITY
// ===========================================================================
{
  const code = [
    'var FOG_DPD_SAT = 1.0, FOG_DPD_DRY = 4.0;',
    'var FOG_WIND_CALM = 4.0, FOG_WIND_MIXED = 22.0;',
    'var FOG_RH_LOW = 80.0, FOG_RH_HIGH = 100.0;',
    'var FOG_COLOR_MIN_SCORE = 75, FOG_COLOR_MAX_WIND_KMH = 4.0, FOG_COLOR_MIN_RH = 95.0;',
    'var FOG_VIS_L1 = 1000, FOG_VIS_L2 = 500, FOG_VIS_L3 = 200, FOG_VIS_L4 = 50;',
    extractFunc('fogLevelFromVisibility'),
    extractFunc('fogScoreC'),
    extractFunc('fogViewForStore'),
    extractFunc('fogHourLabelC'),
    extractFunc('fogWindowLabelC'),
  ].join('\n');
  const ctx = { currentDay: 0 };
  vm.runInNewContext(code, ctx);

  const t = (v, exp) => ok(`fogLevelFromVisibility(${v}) = ${exp}`, ctx.fogLevelFromVisibility(v) === exp, 'got ' + ctx.fogLevelFromVisibility(v));
  t(1200, 0); t(1000, 0); t(999.9, 1); t(500, 1); t(499, 2);
  t(200, 2); t(199, 3); t(50, 3); t(49, 4); t(0, 4); t(null, 0); t(undefined, 0);

  function store(vis, codes) {
    const hourly = {
      temperature_2m: Array(24).fill(3), dew_point_2m: Array(24).fill(2),
      windspeed_10m: Array(24).fill(2), relativehumidity_2m: Array(24).fill(98),
      weathercode: codes || Array(24).fill(3),
    };
    if (vis !== undefined) hourly.visibility = vis;
    return { hourly, daily: {} };
  }

  // visibility prevista alla stessa ora: gradazione di densita'
  const v1 = Array(24).fill(5000); v1[3] = 400; v1[6] = 150; v1[9] = 40; v1[12] = 700;
  const r1 = ctx.fogViewForStore(store(v1, Array(24).fill(3)));
  ok('day: ora piu\' severa = vis 40 m -> L4, source visibility', r1.fogLevel === 4 && r1.fogLevelHour === 9 && r1.fogLevelVisibility === 40 && r1.fogLevelSource === 'visibility');
  ok('oraria: livelli per ora [3]=2 [6]=3 [9]=4 [12]=1 (700 m <1000) [0]=0',
    r1.fogLevels[3] === 2 && r1.fogLevels[6] === 3 && r1.fogLevels[9] === 4 && r1.fogLevels[12] === 1 && r1.fogLevels[0] === 0);
  ok('oraria: source visibility solo dove c\'e\' nebbia', r1.fogSources[6] === 'visibility' && r1.fogSources[0] === null);

  // pari livello: vince la visibilita' piu' bassa
  const v2 = Array(24).fill(5000); v2[2] = 450; v2[8] = 300;
  const r2 = ctx.fogViewForStore(store(v2, Array(24).fill(3)));
  ok('pari livello L2: vince la visibility minore (300 m, ora 8)', r2.fogLevel === 2 && r2.fogLevelHour === 8 && r2.fogLevelVisibility === 300);

  // fallback WMO 45/48 dove visibility NON c'e'
  const c45 = Array(24).fill(3); c45[5] = 45;
  const r3 = ctx.fogViewForStore(store(Array(24).fill(null), c45));
  ok('fallback WMO 45 con visibility tutta null -> L1 ora 5 (wmo_code)', r3.fogLevel === 1 && r3.fogLevelHour === 5 && r3.fogLevelSource === 'wmo_code' && r3.fogLevelCode === 45);
  const c48 = Array(24).fill(3); c48[7] = 48;
  const r4 = ctx.fogViewForStore(store(undefined, c48));
  ok('fallback WMO 48 senza campo visibility -> L1 ora 7 code 48', r4.fogLevel === 1 && r4.fogLevelHour === 7 && r4.fogLevelSource === 'wmo_code' && r4.fogLevelCode === 48);
  const r5 = ctx.fogViewForStore(store(Array(24).fill(5000), c45));
  ok('visibility presente >=1000 m: il codice 45 non e\' piu\' unico trigger (L0)', r5.fogLevel === 0 && r5.fogLevelSource === null);
  // ora con visibility null ma codice 45: fallback alla stessa ora
  const v3 = Array(24).fill(5000); v3[4] = null; const c3 = Array(24).fill(3); c3[4] = 48;
  const r6 = ctx.fogViewForStore(store(v3, c3));
  ok('ora con visibility null + codice 48 -> fallback L1 ora 4', r6.fogLevel === 1 && r6.fogLevelHour === 4 && r6.fogLevelSource === 'wmo_code');

  const lblVis = ctx.fogWindowLabelC({ source: 'visibility', visibility: 400, level: 2, hour: 3 });
  const lblCod = ctx.fogWindowLabelC({ source: 'wmo_code', code: 45, level: 1, hour: 5 });
  ok('etichetta badge: mostra la visibilita\' prevista (400 m) e la densita\'', /400 m/.test(lblVis) && /fitta|500/.test(lblVis) && /03:00/.test(lblVis));
  ok('etichetta badge: fallback dice codice WMO 45 e visibilita\' non disponibile', /WMO 45/.test(lblCod) && /non disponibile/.test(lblCod));
}

// La nebbia NON e' piu' dietro Sviluppo: blocco fog in computeRisksForAgg
{
  const cra = extractFunc('computeRisksForAgg');
  ok('computeRisksForAgg: badge fog da agg.fog.level (nessun gate isSviluppoActive)',
    /if \(agg\.fog && agg\.fog\.level >= 1\) \{/.test(cra) && !/isSviluppoActive && agg\.fog/.test(cra));
  ok('computeRisksForAgg: fog porta level/visibility/source nel rischio',
    /id: 'fog', level: agg\.fog\.level/.test(cra) && /source: agg\.fog\.source/.test(cra));
  ok('RISK_DEFS.fog: etichetta «Nebbia»', /fog:\s*\{ label: 'Nebbia',/.test(src));
  ok('BADGE_LEVEL_RANGE.fog = [1,2,3,4]', /fog:\s*\[1,2,3,4\]/.test(src));
  ok('riskLevelLine/Impact gestiscono la densita\' da visibilita\'',
    /riskLevelLine[\s\S]{0,8000}Nebbia molto densa prevista: visibilit/.test(src) &&
    /riskLevelImpact[\s\S]{0,12000}Nebbia molto densa prevista \(visibilit/.test(src));
}

// HOURLY_PARAMS fallback live allineato al dataset/server
{
  const m = src.match(/const HOURLY_PARAMS = "([^"]+)";/);
  failFast('HOURLY_PARAMS non trovato', !!m);
  const fields = m[1].split(',');
  ok('HOURLY_PARAMS include visibility', fields.includes('visibility'));
  ok('HOURLY_PARAMS include cloud_cover', fields.includes('cloud_cover'));
  ok('HOURLY_PARAMS include snowfall_water_equivalent', fields.includes('snowfall_water_equivalent'));
  ok('HOURLY_PARAMS: ordine storico preservato (primo campo temperature_2m, k_index prima degli opzionali)',
    fields[0] === 'temperature_2m' && fields.indexOf('k_index') < fields.indexOf('visibility'));
}

// ===========================================================================
// B. SCALA UNICA BADGE <-> FILL
// ===========================================================================
{
  const code = [
    extractFunc('isThunderstormCode'),
    'var RAIN_LEVEL_THRESHOLDS = [1, 15, 45, 90];',
    'var WIND_GUST_LEVEL_THRESHOLDS = [25, 40, 60, 80];',
    extractFunc('riskLevelRainValue'),
    extractFunc('riskLevelWindValue'),
    extractFunc('riskLevelRainBadge'),
    extractFunc('riskLevelWindBadge'),
    extractFunc('riskLevelR2'),
    extractFunc('riskRainReason'),
    extractFunc('riskWindReason'),
    extractFunc('riskR2Reason'),
  ].join('\n');
  const ctx = {};
  vm.runInNewContext(code, ctx);

  const rv = [[0.5, 0], [1, 0], [1.01, 1], [15, 1], [15.01, 2], [45, 2], [45.01, 3], [90, 3], [90.01, 4]];
  ok('soglie pioggia badge/fill = >1/15/45/90',
    rv.every(([v, e]) => ctx.riskLevelRainValue(v) === e));
  const wv = [[25, 0], [25.01, 1], [40, 1], [40.01, 2], [60, 2], [60.01, 3], [80, 3], [80.01, 4]];
  ok('soglie raffiche badge/fill = >25/40/60/80',
    wv.every(([v, e]) => ctx.riskLevelWindValue(v) === e));

  const cases = [
    [{ rain: 20 }, 2], [{ gusts: 43.6 }, 2], [{ rain: 20, gusts: 43.6 }, 2],
    [{ rain: 0.5, prob: 61 }, 1], [{ rain: 0.5, prob: 20 }, 0],
    [{ rain: 0.5, prob: 20, showers: 0.2 }, 1],
    [{ rain: 5, code: 95 }, 0], [{ rain: 20, code: 95 }, 2],
    [{ rain: 20, gusts: 70 }, 3], [{ rain: 50, gusts: 70 }, 3], [{ rain: 100, gusts: 70 }, 4],
    [{ gusts: 81 }, 4], [{ gusts: 61 }, 3], [{ gusts: 41 }, 2], [{ gusts: 26 }, 1],
  ];
  let allOk = true; const bad = [];
  for (const [o, e] of cases) {
    const got = ctx.riskLevelR2(o);
    if (got !== e) { allOk = false; bad.push([JSON.stringify(o), e, got]); }
  }
  ok('riskLevelR2 allineato al badge (pioggia/raffiche/prob/conv/temporale)', allOk, JSON.stringify(bad));
  ok('reason pioggia usa le stesse soglie (>90/>45/>15/>1)',
    ctx.riskR2Reason({ rain: 91 }) === 'pioggia oltre 90 mm' &&
    ctx.riskR2Reason({ rain: 46 }) === 'pioggia oltre 45 mm' &&
    ctx.riskR2Reason({ rain: 16 }) === 'pioggia oltre 15 mm' &&
    ctx.riskR2Reason({ rain: 2 }) === 'pioggia oltre 1 mm');
  ok('reason raffiche usa le stesse soglie (>80/>60/>40/>25)',
    ctx.riskR2Reason({ gusts: 81 }) === 'raffiche oltre 80 km/h' &&
    ctx.riskR2Reason({ gusts: 61 }) === 'raffiche oltre 60 km/h' &&
    ctx.riskR2Reason({ gusts: 41 }) === 'raffiche oltre 40 km/h' &&
    ctx.riskR2Reason({ gusts: 26 }) === 'raffiche oltre 25 km/h');
  ok('reason probabilita\' >60% -> pioggia L1',
    ctx.riskLevelR2({ rain: 0.5, prob: 61 }) === 1 && /60%/.test(ctx.riskR2Reason({ rain: 0.5, prob: 61 })));

  // R2_COVERED: temporale fuori, rain/wind coperti da R2 allineato
  ok('R2_COVERED_RISK_IDS = { rain: 1, wind: 1 } (thunderstorm tolto)',
    /var R2_COVERED_RISK_IDS = \{ rain: 1, wind: 1 \};/.test(src) &&
    !/R2_COVERED_RISK_IDS = \{[^}]*thunderstorm/.test(src));
  ok('computeRisksForAgg usa le stesse funzioni di soglia del fill',
    /riskLevelRainValue\(agg\.rain\)/.test(src) && /riskLevelWindValue\(windGustActive\)/.test(src));
  const r2store = extractFunc('computeR2ForStore');
  ok('computeR2ForStore: giornaliera su cumulata 24 h con riskLevelR2 (niente piu\' soglie orarie su cumulate)',
    /daily\.precipitation_sum/.test(r2store) && /riskLevelR2\(r2in\)/.test(r2store) &&
    !/rain > 0\.2/.test(src.slice(src.indexOf('function riskLevelR2('), src.indexOf('function riskRainReason'))));
  ok('nessuna vecchia soglia oraria 0.2/1/15/45 in riskLevelR2', !/rain > 0\.2/.test(extractFunc('riskLevelR2')) && !/gusts > 50/.test(src.slice(src.indexOf('function riskLevelR2'), src.indexOf('function computeR2ForStore'))));
  ok('zoneRiskComponents non salta piu\' supercell evento', !/r\.id === 'supercell' && !r\.potential/.test(src));

  // componenti del fill: temporale e supercell evento entrano come componenti
  const zrcCode = "var R2_COVERED_RISK_IDS = { rain: 1, wind: 1 };\n" + extractFunc('zoneRiskComponents');
  const zc = {
    isSviluppoActive: false,
    computeRisksForAgg() {
      return [
        { id: 'rain', level: 2 }, { id: 'wind', level: 3 }, { id: 'thunderstorm', level: 2 },
        { id: 'fog', level: 2 }, { id: 'supercell', level: 3, potential: false, convEvent: true },
        { id: 'xinfo', level: 1, info: true }
      ];
    },
    riskComponentLabel(r) { return r.id; },
  };
  vm.runInNewContext(zrcCode, zc);
  const comps = zc.zoneRiskComponents({ r2Level: 3, r2Reason: 'r2', prob: 0, rain: 0 });
  const ids = comps.map(c => c.id + ':' + c.level).sort();
  ok('componenti: risk(R2), thunderstorm, fog, supercell evento; niente rain/wind/info',
    ids.includes('risk:3') && ids.includes('thunderstorm:2') && ids.includes('fog:2') &&
    ids.includes('supercell:3') && !ids.some(x => x.startsWith('rain')) &&
    !ids.some(x => x.startsWith('wind')) && !ids.some(x => x.startsWith('xinfo')), JSON.stringify(ids));

  // dual merge: a pari livello vince la voce ATTIVA (non info)
  const mergeCode = extractFunc('mergeRiskLists');
  const mc = { orgClassOf() { return null; } };
  vm.runInNewContext(mergeCode, mc);
  const merged = mc.mergeRiskLists(
    [{ id: 'rain', level: 1, info: true }],
    [{ id: 'rain', level: 1, info: false }]);
  ok('mergeRiskLists: info (A) + attiva (B) a pari livello -> vince la voce attiva',
    merged.length === 1 && merged[0].info === false);
}

// ===========================================================================
// C. selectDay() aggiorna il pannello DPC
// ===========================================================================
{
  const sd = src.slice(src.indexOf('function selectDay(uiIdx)'), src.indexOf('//#pure# BEGIN dayMapping'));
  ok('selectDay richiama window.hydroRefreshForDay()', /window\.hydroRefreshForDay\(\)/.test(sd));
  ok('il refresh DPC non e\' piu\' affidato al solo listener click',
    !/daySel\.addEventListener\('click'/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
