#!/usr/bin/env node
// TEST 1.3.1.11 (BUILD 249) - MAPPA RISCHI P0 (aggiornato 1.3.2.9: soglie
// dalla TABELLA UNICA RISK_LEVEL_THRESHOLDS: pioggia 24h 20/50/90/130, 1h
// 10/25/40/60; vento per quota 40/60/80/100 - 60/80/100/120 - 80/100/150/200;
// nebbia 1000/200/50/20 m; L1 solo badge; prob>60% e rovesci = info):
//   A) nebbia da visibility (WMO: <1000 m L1 solo badge, <200 L2, <50 L3, <20 L4;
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
    'var RISK_LEVEL_THRESHOLDS = { fogVisM: [1000, 200, 50, 20] };',
    extractFunc('riskThresholds'),
    extractFunc('fogLevelFromVisibility'),
    extractFunc('fogScoreC'),
    extractFunc('fogViewForStore'),
    extractFunc('fogHourLabelC'),
    extractFunc('fogWindowLabelC'),
  ].join('\n');
  const ctx = { currentDay: 0 };
  vm.runInNewContext(code, ctx);

  const t = (v, exp) => ok(`fogLevelFromVisibility(${v}) = ${exp}`, ctx.fogLevelFromVisibility(v) === exp, 'got ' + ctx.fogLevelFromVisibility(v));
  t(1200, 0); t(1000, 0); t(999.9, 1); t(500, 1); t(200, 1); t(199.9, 2);
  t(50, 2); t(49.9, 3); t(20, 3); t(19.9, 4); t(0, 4); t(null, 0); t(undefined, 0);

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
  ok('day: ora piu\' severa = vis 40 m (<50) -> L3, source visibility', r1.fogLevel === 3 && r1.fogLevelHour === 9 && r1.fogLevelVisibility === 40 && r1.fogLevelSource === 'visibility');
  ok('oraria: livelli per ora [3]=1 [6]=2 [9]=3 [12]=1 (700 m <1000) [0]=0',
    r1.fogLevels[3] === 1 && r1.fogLevels[6] === 2 && r1.fogLevels[9] === 3 && r1.fogLevels[12] === 1 && r1.fogLevels[0] === 0);
  ok('oraria: source visibility solo dove c\'e\' nebbia', r1.fogSources[6] === 'visibility' && r1.fogSources[0] === null);

  // pari livello: vince la visibilita' piu' bassa
  const v2 = Array(24).fill(5000); v2[2] = 450; v2[8] = 300;
  const r2 = ctx.fogViewForStore(store(v2, Array(24).fill(3)));
  ok('pari livello L1: vince la visibility minore (300 m, ora 8)', r2.fogLevel === 1 && r2.fogLevelHour === 8 && r2.fogLevelVisibility === 300);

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

  const lblVis = ctx.fogWindowLabelC({ source: 'visibility', visibility: 150, level: 2, hour: 3 });
  const lblCod = ctx.fogWindowLabelC({ source: 'wmo_code', code: 45, level: 1, hour: 5 });
  ok('etichetta badge: mostra la visibilita\' prevista (150 m) e la densita\' (< 200 m)', /150 m/.test(lblVis) && /fitta|< 200/.test(lblVis) && /03:00/.test(lblVis));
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
    'var RISK_LEVEL_THRESHOLDS = ' + JSON.stringify({
      rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
      windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] },
      fogVisM: [1000, 200, 50, 20]
    }) + ';',
    extractFunc('riskThresholds'),
    extractFunc('riskElevBandName'),
    extractFunc('riskWindBandOf'),
    extractFunc('riskWindThresholdsFor'),
    extractFunc('riskAggElevation'),
    extractFunc('riskLevelRainValue'), extractFunc('riskLevelRain12hValue'),
    extractFunc('riskLevelRainForAgg'), extractFunc('riskRainReasonForAgg'),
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

  const rv = [[19.99, 0], [20, 0], [20.01, 1], [50, 1], [50.01, 2], [90, 2], [90.01, 3], [130, 3], [130.01, 4]];
  ok('soglie pioggia 24h badge/fill = >20/50/90/130 mm',
    rv.every(([v, e]) => ctx.riskLevelRainValue(v) === e));
  const rvh = [[9.99, 0], [10, 0], [10.01, 1], [25, 1], [25.01, 2], [40, 2], [40.01, 3], [50, 3], [50.01, 4]];
  ok('soglie pioggia 1h = >10/25/40/50 mm/h (finestra separata, L4 50)',
    rvh.every(([v, e]) => ctx.riskLevelRainValue(v, true) === e));
  const wv = [[40, 0], [40.01, 1], [60, 1], [60.01, 2], [80, 2], [80.01, 3], [100, 3], [100.01, 4]];
  ok('soglie raffiche pianura (<300 m, quota null) = >40/60/80/100',
    wv.every(([v, e]) => ctx.riskLevelWindValue(v) === e && ctx.riskLevelWindValue(v, 100) === e && ctx.riskLevelWindValue(v, null) === e));
  ok('soglie raffiche UNIFORMI 40/60/80/100 per ogni quota (collina 300-800 m e montagna >800 m comprese): 40/60/80/100 = L1/L2/L3/L4, 117->L4, 97.2->L3, 70->L2, 45->L1',
    wv.every(([v, e]) => [500, 1500, 2295].every((el) => ctx.riskLevelWindValue(v, el) === e)) &&
    ctx.riskLevelWindValue(117, 2295) === 4 && ctx.riskLevelWindValue(97.2, 2295) === 3 &&
    ctx.riskLevelWindValue(70, 500) === 2 && ctx.riskLevelWindValue(45, 100) === 1);

  const cases = [
    [{ rain: 21 }, 1], [{ gusts: 43.6 }, 1], [{ rain: 21, gusts: 43.6 }, 1],
    [{ rain: 0.5, prob: 61 }, 0], [{ rain: 0.5, prob: 20 }, 0],
    [{ rain: 0.5, prob: 20, showers: 0.2 }, 0],
    [{ rain: 5, code: 95 }, 0], [{ rain: 21, code: 95 }, 1],
    [{ rain: 21, gusts: 70 }, 2], [{ rain: 55, gusts: 70 }, 2], [{ rain: 131, gusts: 70 }, 4],
    [{ gusts: 41 }, 1], [{ gusts: 61 }, 2], [{ gusts: 81 }, 3], [{ gusts: 101 }, 4],
  ];
  let allOk = true; const bad = [];
  for (const [o, e] of cases) {
    const got = ctx.riskLevelR2(o);
    if (got !== e) { allOk = false; bad.push([JSON.stringify(o), e, got]); }
  }
  ok('riskLevelR2 allineato al badge (pioggia 24h/raffiche per quota; prob/rovesci = info, non L1)', allOk, JSON.stringify(bad));
  ok('riskLevelR2 con quota: soglie uniformi, la quota NON abbassa il livello (61 km/h = L2 a 500/1500 m; 101 = L4; 117 = L4; 97.2 = L3)',
    ctx.riskLevelR2({ gusts: 61 }, false, 500) === 2 && ctx.riskLevelR2({ gusts: 61 }, false, 1500) === 2 &&
    ctx.riskLevelR2({ gusts: 101 }, false, 500) === 4 && ctx.riskLevelR2({ gusts: 101 }, false, 1500) === 4 &&
    ctx.riskLevelR2({ gusts: 117 }, false, 2295) === 4 && ctx.riskLevelR2({ gusts: 97.2 }, false, 2295) === 3);
  ok('reason pioggia usa le stesse soglie (24h >130/>90/>50/>20 mm; 12h >110/>80/>45/>20 mm; 1h >50/>40/>25/>10 mm/h)',
    ctx.riskR2Reason({ rain: 131 }) === 'pioggia oltre 130 mm/24h' &&
    ctx.riskR2Reason({ rain: 91 }) === 'pioggia oltre 90 mm/24h' &&
    ctx.riskR2Reason({ rain: 51 }) === 'pioggia oltre 50 mm/24h' &&
    ctx.riskR2Reason({ rain: 21 }) === 'pioggia oltre 20 mm/24h' &&
    ctx.riskR2Reason({ rain: 51 }, true) === 'pioggia oltre 50 mm/h' &&
    ctx.riskR2Reason({ rain: 41 }, true) === 'pioggia oltre 40 mm/h' &&
    ctx.riskR2Reason({ rain12h: 111 }) === 'pioggia oltre 110 mm/12h' &&
    ctx.riskR2Reason({ rain12h: 46 }) === 'pioggia oltre 45 mm/12h');
  ok('reason raffiche: soglie uniformi senza fascia (101->oltre 100, 81->oltre 80, 61->oltre 60, 41->oltre 40; 85 a 1500 m -> oltre 80; 121 a 500 m -> oltre 100)',
    ctx.riskR2Reason({ gusts: 101 }) === 'raffiche oltre 100 km/h' &&
    ctx.riskR2Reason({ gusts: 81 }) === 'raffiche oltre 80 km/h' &&
    ctx.riskR2Reason({ gusts: 61 }) === 'raffiche oltre 60 km/h' &&
    ctx.riskR2Reason({ gusts: 41 }) === 'raffiche oltre 40 km/h' &&
    ctx.riskR2Reason({ gusts: 85 }, false, 1500) === 'raffiche oltre 80 km/h' &&
    ctx.riskR2Reason({ gusts: 121 }, false, 500) === 'raffiche oltre 100 km/h');
  ok('probabilita\' >60% da sola NON e\' piu\' L1 (badge informativo): riskLevelR2 = 0',
    ctx.riskLevelR2({ rain: 0.5, prob: 61 }) === 0 && ctx.riskLevelRainBadge({ prob: 61 }) === 0);

  // R2_COVERED: temporale fuori, rain/wind coperti da R2 allineato
  ok('R2_COVERED_RISK_IDS = { rain: 1, wind: 1 } (thunderstorm tolto)',
    /var R2_COVERED_RISK_IDS = \{ rain: 1, wind: 1 \};/.test(src) &&
    !/R2_COVERED_RISK_IDS = \{[^}]*thunderstorm/.test(src));
  ok('computeRisksForAgg usa le stesse funzioni di soglia del fill (con quota e finestra oraria)',
    /riskLevelRainValue\(agg\.rain, _isHourlyView\)/.test(src) && /riskLevelWindValue\(windGustActive, _elevAgg\)/.test(src));
  const r2store = extractFunc('computeR2ForStore');
  ok('computeR2ForStore: giornaliera su cumulata 24 h con riskLevelR2 (niente piu\' soglie orarie su cumulate)',
    /daily\.precipitation_sum/.test(r2store) && /riskLevelR2\(r2in, false, elev\)/.test(r2store) &&
    !/rain > 0\.2/.test(src.slice(src.indexOf('function riskLevelR2('), src.indexOf('function riskRainReason'))));
  ok('nessuna vecchia soglia oraria 0.2/1/15/45 in riskLevelR2', !/rain > 0\.2/.test(extractFunc('riskLevelR2')) && !/gusts > 50/.test(src.slice(src.indexOf('function riskLevelR2'), src.indexOf('function computeR2ForStore'))));
  ok('zoneRiskComponents non salta piu\' supercell evento', !/r\.id === 'supercell' && !r\.potential/.test(src));

  // componenti del fill: temporale entra come componente; supercell OFF escluso; L1 escluso (solo badge)
  const zrcCode = "var R2_COVERED_RISK_IDS = { rain: 1, wind: 1 };\nvar RISK_LEVEL_THRESHOLDS = { fillMinLevel: 2 };\nfunction riskThresholds(){ return RISK_LEVEL_THRESHOLDS; }\nfunction riskAggElevation(){ return null; }\nfunction riskLevelR2(){ return 0; }\nfunction riskR2Reason(){ return 'r2'; }\n" + extractFunc('zoneRiskComponents');
  const zc = {
    isSviluppoActive: false,
    computeRisksForAgg() {
      return [
        { id: 'rain', level: 2 }, { id: 'wind', level: 3 }, { id: 'thunderstorm', level: 2 },
        { id: 'fog', level: 1 }, { id: 'fog', level: 2 }, { id: 'supercell', level: 3, potential: false, convEvent: true },
        { id: 'snow_possible', level: 1, heuristic: true }, { id: 'xinfo', level: 1, info: true }
      ];
    },
    riskComponentLabel(r) { return r.id; },
  };
  vm.runInNewContext(zrcCode, zc);
  const comps = zc.zoneRiskComponents({ r2Level: 3, r2Reason: 'r2', prob: 0, rain: 0 });
  const ids = comps.map(c => c.id + ':' + c.level).sort();
  ok('componenti fill: risk(R2), thunderstorm, fog L2; esclusi L1 (fog L1, snow_possible), supercell OFF, rain/wind/info',
    ids.includes('risk:3') && ids.includes('thunderstorm:2') && ids.includes('fog:2') &&
    !ids.some(x => x.startsWith('fog:1')) && !ids.some(x => x.startsWith('supercell')) &&
    !ids.some(x => x.startsWith('snow_possible')) &&
    !ids.some(x => x.startsWith('rain')) && !ids.some(x => x.startsWith('wind')) && !ids.some(x => x.startsWith('xinfo')),
    JSON.stringify(ids));
  zc.isSviluppoActive = true;
  const compsOn = zc.zoneRiskComponents({ r2Level: 0, r2Reason: 'r2', prob: 0, rain: 0 });
  ok('componenti fill con Sviluppo ON: supercell evento entra (livello >=2)',
    compsOn.some(c => c.id === 'supercell' && c.level === 3), JSON.stringify(compsOn.map(c => c.id + ':' + c.level)));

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
