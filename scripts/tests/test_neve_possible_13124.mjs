#!/usr/bin/env node
// TEST 1.3.1.24 (BUILD 262) - NEVE POSSIBILE (STIMA DA T E QUOTA, euristica non validata).
//   A) Modulo reale SnowIceBadge 3.1.0 estratto dall'HTML:
//      - AQ 2097 ECMWF IFS 3 giorni (Tmin -2,7/-2,2/-0,4, precip 4,3/21,4/31,8, SWE 0, FL assente):
//        badge snow_possible, NIENTE gelicidio/ghiaccio/neve; heuristic, nessun cm;
//      - AQ 2097 best_match 3 giorni (Tmin > 0, SWE 0, FL presente): NESSUN badge (invariato);
//      - casi a valle: T>0, quota sotto FL-500 -> gelicidio invariato, niente snow_possible;
//        quota >= FL-500 -> snow_possible al posto del gelicidio; senza FL: Tmin<0 si', Tmin=0 no;
//        stessa ora richiesta (T<0 di notte + pioggia di giorno -> niente stima);
//        fase mista (SF 0.4, SWE 0.2) -> ghiaccio invariato, niente stima;
//      - badge neve vero (SWE / snow_fraction) INVARIATO (L1/L2, niente snow_possible).
//   B) buildSnowIcePayload: passa freezing_level_height (giorno e ora), campi esistenti invariati.
//   C) UI: RISK_DEFS / ICONS / tratteggio CSS / legend / riskLevelLine / riskLevelImpact /
//      RISK_IMPORTANCE / riskComponentLabel / RISK_PLAIN_NAMES / snowIceRisksForAgg heuristic.
//   D) versione, VERSION, sw.js, soglie esistenti invariate.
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

// ---------- SnowIceBadge: modulo REALE estratto dal blocco <script> dell'HTML ----------
const marker = src.indexOf('/* SNOW_ICE_BADGE');
failFast('blocco SNOW_ICE_BADGE non trovato', marker >= 0);
const sTag = src.lastIndexOf('<script', marker);
const bodyStart = src.indexOf('>', sTag) + 1;
const eTag = src.indexOf('</script>', marker);
const snowBlock = src.slice(bodyStart, eTag);
const snowCtx = { console };
vm.createContext(snowCtx);
vm.runInContext(snowBlock, snowCtx, { filename: 'snow_ice_badge.js' });
const SnowIceBadge = snowCtx.SnowIceBadge;
failFast('SnowIceBadge non caricato dal blocco HTML', SnowIceBadge && typeof SnowIceBadge.computeZoneBadge === 'function');

// Payload AQ 2097 reale (snapshot live 2026-12-18T10:45:48Z, punto id 78 AQ quota 2097 m)
const AQ = {"ecmwf_ifs":[{"temperature_2m":[-2.7,-1.3,-1.1,-1.3,-1.3,-1.0,-0.9,-0.7,-0.5,-0.1,0.3,0.7,0.9,1.8,1.8,1.6,0.4,-0.9,-1.2,-1.4,-1.1,-1.2,-1.2,-0.9],"precipitation":[0.0,0.0,0.0,0.1,0.1,0.2,0.2,0.2,0.4,0.8,0.6,0.5,0.4,0.2,0.2,0.1,0.0,0.0,0.0,0.0,0.0,0.0,0.1,0.2],"snowfall_water_equivalent":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"freezing_level_height":[null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],"temperature_2m_max":1.8,"temperature_2m_min":-2.7,"elevation_m":2097},{"temperature_2m":[-0.8,-1.3,-1.7,-1.8,-1.4,-1.2,-1.4,-1.9,-2.2,-1.8,-1.4,-0.4,0.1,0.7,0.6,0.3,-0.5,-1.5,-1.0,-0.5,-0.2,-0.1,0.1,0.2],"precipitation":[0.3,0.2,0.1,0.1,0.4,1.0,1.5,3.9,4.0,2.6,2.2,1.6,0.7,0.3,0.1,0.0,0.0,0.0,0.0,0.0,0.1,0.4,1.0,0.9],"snowfall_water_equivalent":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"freezing_level_height":[null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],"temperature_2m_max":0.8,"temperature_2m_min":-2.3,"elevation_m":2097},{"temperature_2m":[0.5,0.8,1.3,1.5,1.6,1.5,1.1,0.9,0.8,0.6,0.5,0.9,0.9,0.8,0.9,1.2,1.3,0.7,0.1,-0.0,-0.1,0.0,-0.1,-0.4],"precipitation":[1.1,1.1,1.0,0.9,1.1,1.3,0.7,0.5,0.7,1.2,1.4,1.6,1.8,2.6,2.0,1.4,2.8,1.8,0.6,0.4,0.5,1.0,1.2,3.1],"snowfall_water_equivalent":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"freezing_level_height":[null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],"temperature_2m_max":1.7,"temperature_2m_min":-0.4,"elevation_m":2097}],"best_match":[{"temperature_2m":[1.0,1.0,1.1,1.1,1.1,0.8,0.6,0.9,1.1,1.6,1.7,1.8,1.9,1.8,1.9,1.8,1.5,1.2,0.9,0.9,0.9,0.9,0.7,0.5],"precipitation":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.2,0.3,0.4,0.3,0.2,0.3,0.1,0.3,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.1,0.1],"snowfall_water_equivalent":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"freezing_level_height":[2280.0,3020.0,2180.0,2170.0,2120.0,2090.0,2110.0,2170.0,2220.0,2270.0,2270.0,2220.0,2240.0,2210.0,2220.0,2180.0,2160.0,2130.0,2100.0,2110.0,2100.0,2110.0,2080.0,2070.0],"temperature_2m_max":1.9,"temperature_2m_min":0.5,"elevation_m":2097},{"temperature_2m":[0.5,0.5,0.4,0.5,0.3,0.3,0.5,0.4,0.5,0.7,1.4,1.5,1.8,1.8,1.7,1.9,1.7,1.5,1.8,2.0,2.3,2.7,3.1,3.3],"precipitation":[1.0,1.0,0.6,0.8,0.1,0.4,0.6,2.4,3.4,2.5,2.3,0.4,0.1,0.0,0.0,0.0,0.0,0.0,0.1,0.5,1.5,1.4,2.0,2.1],"snowfall_water_equivalent":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"freezing_level_height":[2080.0,2060.0,2060.0,2060.0,2020.0,2040.0,2090.0,2090.0,2090.0,2190.0,2200.0,2150.0,2160.0,2090.0,2100.0,2130.0,2190.0,2250.0,2350.0,2480.0,2560.0,2610.0,2640.0,2680.0],"temperature_2m_max":3.6,"temperature_2m_min":0.3,"elevation_m":2097},{"temperature_2m":[3.6,3.4,3.2,3.4,3.6,3.6,3.4,3.4,3.1,2.9,2.7,2.7,2.7,2.7,2.7,2.6,2.8,2.9,2.9,2.6,2.8,2.6,2.6,2.6],"precipitation":[2.0,0.2,0.3,0.3,0.0,0.2,0.2,0.3,0.4,0.8,1.8,1.0,0.7,0.5,0.3,0.3,0.7,0.9,1.0,1.2,1.0,0.7,0.4,0.5],"snowfall_water_equivalent":[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"freezing_level_height":[2620.0,2570.0,2600.0,2620.0,2610.0,2570.0,2570.0,2580.0,2490.0,2510.0,2410.0,2360.0,2340.0,2310.0,2290.0,2350.0,2440.0,2460.0,2490.0,2440.0,2460.0,2400.0,2420.0,2360.0],"temperature_2m_max":3.7,"temperature_2m_min":2.4,"elevation_m":2097}]};

// buildSnowIcePayload REALE: ricostruisce lo store dal fixture (stessa pipeline del client)
const payCtx = {};
vm.runInNewContext(extractFunc('buildSnowIcePayload'), payCtx);
function aqStore(model) {
  const days = AQ[model];
  const cat = (k) => days.flatMap((d) => d[k]);
  return {
    elevation: 2097,
    hourly: {
      temperature_2m: cat('temperature_2m'),
      precipitation: cat('precipitation'),
      snowfall_water_equivalent: cat('snowfall_water_equivalent'),
      freezing_level_height: cat('freezing_level_height'),
      dew_point_2m: Array(72).fill(-10),
      weathercode: Array(72).fill(3),
      snow_depth: Array(72).fill(0),
      snowfall: Array(72).fill(0)
    },
    daily: {
      temperature_2m_max: days.map((d) => d.temperature_2m_max),
      temperature_2m_min: days.map((d) => d.temperature_2m_min)
    }
  };
}
function aqPayload(model, day) { return payCtx.buildSnowIcePayload(aqStore(model), day, 'all'); }
function badgeOf(res, id) { return ((res && res.badges) || []).find((b) => b.id === id) || null; }

const arr24 = (v) => Array(24).fill(v);
function zone(over) {
  const base = {
    temperature_2m: arr24(2),
    precipitation: arr24(0),
    snowfall_water_equivalent: arr24(0),
    dew_point_2m: arr24(-10),
    weathercode: arr24(3),
    temperature_2m_max: 2,
    temperature_2m_min: 2,
    elevation_m: 1200
  };
  return Object.assign(base, over);
}
// ora 5 con T=-1 e precipitazione 2 mm; SF 0 (liquida) e SWE 0 salvo override
function coldWetZone(over) {
  const T = arr24(2); T[5] = -1;
  const P = arr24(0); P[5] = 2;
  const SF = arr24(null); SF[5] = 0;
  return zone(Object.assign({
    temperature_2m: T, precipitation: P,
    snowfall_water_equivalent: arr24(0),
    snow_fraction: SF,
    temperature_2m_max: 2, temperature_2m_min: -1,
    elevation_m: 1200
  }, over || {}));
}

// ===========================================================================
// A. Regola snow_possible (modulo reale)
// ===========================================================================
{
  const sc = SnowIceBadge;
  ok('A0: modulo SnowIceBadge 3.2.0; neve 24h per fascia 2/5/15/30 e 5/15/30/50, snowFractionMin 0.5, liquid 0.5 (1.3.2.17), snow_possible offset 500 e minElevationNoFlM 800',
    sc.VERSION === '3.2.0' && JSON.stringify(sc.THRESHOLDS.snow.levelsCm24hLow) === '[2,5,15,30]' && JSON.stringify(sc.THRESHOLDS.snow.levelsCm24hHigh) === '[5,15,30,50]' &&
    sc.DEFAULTS.snowFractionMin === 0.5 && sc.DEFAULTS.liquidSnowFractionMax === 0.5 &&
    sc.THRESHOLDS.snow_possible.freezingLevelOffsetM === 500 && sc.THRESHOLDS.snow_possible.minElevationNoFlM === 800 && sc.THRESHOLDS.snow_possible.kind === 'heuristic',
    JSON.stringify({ v: sc.VERSION, off: sc.THRESHOLDS.snow_possible.freezingLevelOffsetM }));

  // A1) AQ 2097 ECMWF IFS: 3 giorni con T<0 + precip, SWE 0, FL assente -> Neve possibile (non solo gelicidio)
  const aqE = [0, 1, 2].map((d) => {
    const p = aqPayload('ecmwf_ifs', d);
    const r = sc.computeZoneBadge(p, { zoneId: 'test-aq', zoneName: 'AQ 2097 ECMWF g' + d });
    return { p, r, sp: badgeOf(r, 'snow_possible'), fr: badgeOf(r, 'freezing_rain'), ice: badgeOf(r, 'ice'), snow: badgeOf(r, 'snow') };
  });
  ok('A1: AQ 2097 ECMWF IFS g0/g1/g2: badge snow_possible in tutti e 3 i giorni, NIENTE freezing_rain/ice/snow',
    aqE.every((x) => !!x.sp && !x.fr && !x.ice && !x.snow && x.r.metrics.snowPossible === true),
    JSON.stringify(aqE.map((x) => ({ d: x.r.zone_name, badges: (x.r.badges || []).map((b) => b.id + ':' + b.level) }))));
  const sp0 = aqE[0].sp;
  ok('A1b: snow_possible e\' un badge DISTINTO: label Neve possibile, description quota non disponibile senza FL (1.3.2.17), title con nessun accumulo in cm, heuristic, kind heuristic, value/unit null, NIENTE cm ne\' value_cm',
    sp0.label === 'Neve possibile' && sp0.description === 'Neve possibile in quota (>800 m): quota non disponibile (senza FL, stima da Tmin)' &&
    /^Neve possibile in quota \(>800 m\): quota non disponibile \(senza FL, stima da Tmin\) — euristica non validata, nessun accumulo in cm$/.test(sp0.title) && sp0.heuristic === true &&
    sp0.kind === 'heuristic' && sp0.value === null && sp0.unit === null &&
    sp0.value_cm === undefined && sp0.accumulation_cm === null && sp0.level_word === 'Stima' &&
    sp0.snow_level_m === null && sp0.snow_level_source === 'no_freezing_level' &&
    /senza FL: quota > 800 m e Tmin < 0/.test(sp0.threshold) && /STIMA\/EURISTICA NON VALIDATA/i.test(sp0.source),
    JSON.stringify({ label: sp0.label, kind: sp0.kind, value: sp0.value, unit: sp0.unit, level_word: sp0.level_word }));
  ok('A1c: AQ 2097 ECMWF payload: snow_fraction derivata 0, freezing_level_height null, elevation 2097',
    aqE[0].p.elevation_m === 2097 && aqE[0].p.freezing_level_height.every((v) => v === null) &&
    aqE[0].p.snowfall_water_equivalent.every((v) => v === 0) &&
    aqE[0].p.snow_fraction.filter((v) => v !== null).every((v) => v === 0),
    JSON.stringify({ elev: aqE[0].p.elevation_m, fl: aqE[0].p.freezing_level_height.slice(0, 3), sf: aqE[0].p.snow_fraction.slice(0, 8) }));
  const rendered = sc.renderBadge(sp0);
  ok('A1d: renderBadge(snow_possible): tratteggio dedicato, quota non disponibile senza FL, nessun "(Lieve)", nessun cm/6h',
    /risk-disc-snow-possible/.test(rendered) && /repeating-linear-gradient/.test(rendered) &&
    /Neve possibile in quota \(&gt;800 m\): quota non disponibile \(senza FL, stima da Tmin\)/.test(rendered) && !/Lieve/.test(rendered) && !/cm\/6h/.test(rendered));

  // A2) AQ 2097 best_match: Tmin > 0 (0.5 / 0.3 / 2.4), SWE 0, FL presente -> NESSUN badge (invariato)
  const aqB = [0, 1, 2].map((d) => {
    const p = aqPayload('best_match', d);
    const r = sc.computeZoneBadge(p, {});
    return { p, r };
  });
  ok('A2: AQ 2097 best_match g0/g1/g2 (Tmin > 0, SWE 0, FL 2020-2290): NESSUN badge (neve possibile NON scatta con T>0)',
    aqB.every((x) => (x.r.badges || []).length === 0) &&
    aqB[1].p.freezing_level_height.some((v) => v !== null) &&
    aqB.every((x) => x.r.skipped.snow_possible === 'thermal_gate_tmin_gt_0' || x.r.skipped.snow_possible === 'snow_signal_present'),
    JSON.stringify(aqB.map((x) => ({ badges: (x.r.badges || []).map((b) => b.id), skip: x.r.skipped.snow_possible, tmin: x.r.metrics.tMinC }))));

  // A3) casi a valle con FL disponibile: quota sotto FL-500 -> resta gelicidio (invariato)
  const below = sc.computeZoneBadge(coldWetZone({ elevation_m: 1200, freezing_level_height: arr24(2000) }), {});
  ok('A3: quota 1200 m < FL 2000-500=1500: NIENTE snow_possible, gelicidio L3 (2 mm/h) + ghiaccio su strada L2 (accumulo 2 mm, 1.3.2.17), skipped elevation_below_snow_level',
    !badgeOf(below, 'snow_possible') && badgeOf(below, 'freezing_rain') && badgeOf(below, 'freezing_rain').level === 3 &&
    badgeOf(below, 'ice') && badgeOf(below, 'ice').level === 2 && badgeOf(below, 'ice').value === 2 &&
    below.skipped.snow_possible === 'elevation_below_snow_level' &&
    below.metrics.snowPossible === false,
    JSON.stringify({ badges: below.badges.map((b) => [b.id, b.level]), skip: below.skipped.snow_possible }));

  // A4) quota >= FL-500 (boundary incluso): Neve possibile al posto del gelicidio
  const above = sc.computeZoneBadge(coldWetZone({ elevation_m: 1500, freezing_level_height: arr24(2000) }), {});
  const above2 = sc.computeZoneBadge(coldWetZone({ elevation_m: 1800, freezing_level_height: arr24(2000) }), {});
  ok('A4: quota 1500 m (= FL-500) e 1800 m (> FL-500): snow_possible presente, gelicidio NON emesso',
    !!badgeOf(above, 'snow_possible') && !badgeOf(above, 'freezing_rain') && !badgeOf(above, 'ice') &&
    !!badgeOf(above2, 'snow_possible') && !badgeOf(above2, 'freezing_rain'),
    JSON.stringify({ a: above.badges.map((b) => b.id), b: above2.badges.map((b) => b.id) }));

  // A5) senza FL: Tmin < 0 -> snow_possible; Tmin = 0 esatto -> resta gelicidio (regola dichiarata)
  const noflNeg = sc.computeZoneBadge(coldWetZone({ elevation_m: 1200 }), {});
  const T0 = arr24(2); T0[5] = 0; const P0 = arr24(0); P0[5] = 2;
  const SF0 = arr24(null); SF0[5] = 0;
  const noflZero = sc.computeZoneBadge(zone({
    temperature_2m: T0, precipitation: P0, snowfall_water_equivalent: arr24(0), snow_fraction: SF0,
    temperature_2m_max: 2, temperature_2m_min: 0, elevation_m: 1200
  }), {});
  ok('A5: senza FL: Tmin -1 -> snow_possible al posto del gelicidio; Tmin = 0 esatto -> NIENTE snow_possible, gelicidio L3 invariato',
    !!badgeOf(noflNeg, 'snow_possible') && !badgeOf(noflNeg, 'freezing_rain') &&
    !badgeOf(noflZero, 'snow_possible') && badgeOf(noflZero, 'freezing_rain') && badgeOf(noflZero, 'freezing_rain').level === 3 &&
    noflZero.skipped.snow_possible === 'elevation_not_above_800_no_fl',
    JSON.stringify({ neg: noflNeg.badges.map((b) => b.id), zero: noflZero.badges.map((b) => [b.id, b.level]), skip0: noflZero.skipped.snow_possible }));
  const noflLow = sc.computeZoneBadge(coldWetZone({ elevation_m: 500 }), {});
  ok('A5b: senza FL e quota 500 m (pianura/collina) Tmin -1: NIENTE snow_possible (non scatta a quote pianeggianti), skipped elevation_not_above_800_no_fl',
    !badgeOf(noflLow, 'snow_possible') && noflLow.skipped.snow_possible === 'elevation_not_above_800_no_fl',
    JSON.stringify({ badges: noflLow.badges.map((b) => [b.id, b.level]), skip: noflLow.skipped.snow_possible }));

  // A6) T > 0: nessuna stima, nessun badge invernale
  const warm = sc.computeZoneBadge(coldWetZone({
    temperature_2m: arr24(2), temperature_2m_max: 3, temperature_2m_min: 2, elevation_m: 2000
  }), {});
  ok('A6: T>0 (min 2 C) con precip e SWE 0, quota 2000, FL assente: NESSO badge (invariato)',
    (warm.badges || []).length === 0 && warm.skipped.snow_possible === 'thermal_gate_tmin_gt_0',
    JSON.stringify({ badges: warm.badges.map((b) => b.id), skip: warm.skipped.snow_possible }));

  // A7) stessa ora richiesta: Tmin -1 di notte, pioggia 2 mm alle 14 con T=5 -> NESSUNA stima
  const Tn = arr24(2); Tn[2] = -1; const Pn = arr24(0); Pn[14] = 2; const SFn = arr24(null); SFn[14] = 0;
  const night = sc.computeZoneBadge(zone({
    temperature_2m: Tn, precipitation: Pn, snowfall_water_equivalent: arr24(0), snow_fraction: SFn,
    temperature_2m_max: 5, temperature_2m_min: -1, elevation_m: 1200
  }), {});
  ok('A7: Tmin -1 di notte + pioggia 2 mm alle 14 con T=5 (nessuna ora con T<=0 e precip>0): NIENTE snow_possible',
    !badgeOf(night, 'snow_possible') && night.skipped.snow_possible === 'no_same_hour_cold_precip' && night.metrics.coldPrecipSameHour === false,
    JSON.stringify({ badges: night.badges.map((b) => b.id), skip: night.skipped.snow_possible }));

  // A8) fase mista (SF 0.4, SWE 0.2): NON e' il gap SWE=0 -> ghiaccio L1 invariato, niente snow_possible
  const Tm = arr24(2); Tm[5] = -1; const Pm = arr24(0); Pm[5] = 0.5;
  const SWEm = arr24(0); SWEm[5] = 0.2; const SFm = arr24(null); SFm[5] = 0.4;
  const mixed = sc.computeZoneBadge(zone({
    temperature_2m: Tm, precipitation: Pm, snowfall_water_equivalent: SWEm, snow_fraction: SFm,
    temperature_2m_max: 2, temperature_2m_min: -1, elevation_m: 500
  }), {});
  ok('A8: fase mista SF 0.4 / SWE 0.2 con T=-1 (no FL, quota 500): SF < 0,5 = liquida (1.3.2.17) -> gelicidio L2 (0,5 mm/h) + ghiaccio su strada L1 (accumulo 0,3 mm), NIENTE snow_possible',
    !badgeOf(mixed, 'snow_possible') && badgeOf(mixed, 'freezing_rain') && badgeOf(mixed, 'freezing_rain').level === 2 &&
    badgeOf(mixed, 'ice') && badgeOf(mixed, 'ice').level === 1,
    JSON.stringify({ badges: mixed.badges.map((b) => [b.id, b.level]), skip: mixed.skipped.snow_possible }));

  // A9) badge neve VERO (SWE / snow_fraction) INVARIATO
  const Ts = arr24(-1);
  const Ps = arr24(0); Ps[5] = 3;
  const SWEs = arr24(0); SWEs[5] = 3;
  const SFs = arr24(null); SFs[5] = 1;
  const realSwe = sc.computeZoneBadge(zone({
    temperature_2m: Ts, precipitation: Ps, snowfall_water_equivalent: SWEs, snow_fraction: SFs,
    temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 500
  }), {});
  ok('A9: neve vera SWE 3 mm (SF 1) con Tmin -2 a quota 500 m: badge snow L1 (>=2 cm) value 3, NIENTE snow_possible',
    badgeOf(realSwe, 'snow') && badgeOf(realSwe, 'snow').level === 1 && badgeOf(realSwe, 'snow').value === 3 &&
    !badgeOf(realSwe, 'snow_possible') && !badgeOf(realSwe, 'freezing_rain'));
  const Pph = arr24(0); Pph[5] = 0.5;
  const SFph = arr24(null); SFph[5] = 1;
  const realPhase = sc.computeZoneBadge({
    temperature_2m: arr24(-1), precipitation: Pph, snow_fraction: SFph,
    dew_point_2m: arr24(-3), weathercode: arr24(3), temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 900
  }, {});
  ok('A9b: sola fase neve (senza SWE, SF 1) con Tmin<=0: badge snow L1 dichiarato invariato, NIENTE snow_possible',
    badgeOf(realPhase, 'snow') && badgeOf(realPhase, 'snow').level === 1 && realPhase.metrics.sweAvailable === false &&
    !badgeOf(realPhase, 'snow_possible'));
  const SFhalf = arr24(null); SFhalf[5] = 0.5;
  const halfPhase = sc.computeZoneBadge({
    temperature_2m: arr24(-1), precipitation: (() => { const p = arr24(0); p[5] = 0.5; return p; })(),
    snow_fraction: SFhalf, dew_point_2m: arr24(-3), weathercode: arr24(3),
    temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 900
  }, {});
  ok('A9c: SF = 0.5 (confine, non < 0.5): nessuna stima, resta il badge neve L1 di fase',
    !badgeOf(halfPhase, 'snow_possible') && badgeOf(halfPhase, 'snow') && badgeOf(halfPhase, 'snow').level === 1);
}

// ===========================================================================
// B. buildSnowIcePayload: freezing_level_height
// ===========================================================================
{
  const hourly = {
    temperature_2m: Array(48).fill(2), precipitation: Array(48).fill(0),
    snowfall_water_equivalent: Array(48).fill(0), dew_point_2m: Array(48).fill(-12),
    weathercode: Array(48).fill(3), snow_depth: Array(48).fill(0), snowfall: Array(48).fill(0),
    freezing_level_height: Array(48).fill(null)
  };
  hourly.freezing_level_height[10] = 1800; hourly.freezing_level_height[36] = 2200;
  const store = { hourly, daily: { temperature_2m_max: [6.5, 4], temperature_2m_min: [-2, -1] }, elevation: 900 };
  const day = payCtx.buildSnowIcePayload(store, 0, 'all');
  const h12 = payCtx.buildSnowIcePayload(store, 0, '12');
  const h1_12 = payCtx.buildSnowIcePayload(store, 1, 12);
  ok('B1: buildSnowIcePayload passa freezing_level_height: giorno 24 valori (1800), ora singola 1 valore, giorno 1 ora 12 = 2200',
    Array.isArray(day.freezing_level_height) && day.freezing_level_height.length === 24 &&
    day.freezing_level_height[10] === 1800 && day.freezing_level_height[0] === null &&
    h12.freezing_level_height.length === 1 && h12.freezing_level_height[0] === null &&
    h1_12.freezing_level_height.length === 1 && h1_12.freezing_level_height[0] === 2200,
    JSON.stringify({ day10: day.freezing_level_height[10], h12: h12.freezing_level_height, h1: h1_12.freezing_level_height }));
  const storeNoFl = { hourly: Object.fromEntries(Object.entries(hourly).filter(([k]) => k !== 'freezing_level_height')),
    daily: store.daily, elevation: 900 };
  const nofl = payCtx.buildSnowIcePayload(storeNoFl, 0, 'all');
  ok('B2: store senza freezing_level_height -> payload.freezing_level_height null (nessuna eccezione); campi esistenti invariati',
    nofl.freezing_level_height === null && nofl.view === 'day' && nofl.window_hours === 24 &&
    nofl.elevation_m === 900 && nofl.temperature_2m_max === 6.5 && nofl.temperature_2m_min === -2 &&
    nofl.precipitation.length === 24 && nofl.snowfall_water_equivalent.length === 24);
  const aqP = aqPayload('ecmwf_ifs', 1);
  ok('B3: payload AQ 2097 ECMWF (buildSnowIcePayload reale): 24 h, elevation 2097, FL tutti null, SWE 0, SF derivata 0',
    aqP.elevation_m === 2097 && aqP.freezing_level_height.length === 24 &&
    aqP.freezing_level_height.every((v) => v === null) && aqP.snowfall_water_equivalent.every((v) => v === 0) &&
    aqP.snow_fraction.some((v) => v === 0), JSON.stringify({ fl: aqP.freezing_level_height.slice(0, 3), sf: aqP.snow_fraction.slice(0, 12) }));
}

// ===========================================================================
// C. UI / risk pipeline
// ===========================================================================
{
  const rctx = { SnowIceBadge, console };
  vm.createContext(rctx);
  vm.runInContext(extractFunc('snowIceBadgeResultForAgg') + '\n' + extractFunc('snowIceRisksForAgg'), rctx);
  const risks = rctx.snowIceRisksForAgg({ snowIcePayload: aqPayload('ecmwf_ifs', 0) });
  const spRisk = risks.find((r) => r.id === 'snow_possible');
  ok('C1: snowIceRisksForAgg(AQ ECMWF g0): rischio id snow_possible, level 1, heuristic true, value/unit null, NIENTE freezing_rain',
    !!spRisk && spRisk.level === 1 && spRisk.heuristic === true && spRisk.value === null && spRisk.unit === null &&
    !risks.some((r) => r.id === 'freezing_rain' || r.id === 'ice' || r.id === 'snow'),
    JSON.stringify(risks.map((r) => [r.id, r.level, r.value, r.heuristic])));

  ok('C2: RISK_DEFS.snow_possible (label Neve possibile, tratteggio hatch, title stima/euristica senza accumulo)',
    /snow_possible:\{ label: 'Neve possibile',\s+color: '#64748b', hatch: 'repeating-linear-gradient/.test(src) &&
    /title: 'stima da T e quota — euristica non validata, nessun accumulo in cm/.test(src));
  ok('C3: CSS .risk-disc.risk-disc-snow-possible con tratteggio + bordo dashed',
    /\.risk-disc\.risk-disc-snow-possible \{\s*background: repeating-linear-gradient\(135deg, #475569 0 4px, #94a3b8 4px 8px\) !important;\s*border: 1px dashed #e2e8f0;\s*\}/.test(src));
  ok('C4: riskIconSvg case snow_possible + ICONS.snow_possible nel modulo',
    /case 'snow_possible': return cloud \+ snowflake \+/.test(src) && /snow_possible: '<path d="M14 29/.test(src));
  ok('C5: riskDiscHtml ramo dedicato snow_possible + classe risk-disc-snow-possible',
    /else if \(risk\.id === 'snow_possible'\)/.test(src) &&
    /var spCls = \(risk\.id === 'snow_possible'\) \? ' risk-disc-snow-possible' : '';/.test(src));
  ok('C6: map badge: hatch dedicato e titolo senza BADGE_LEVEL_NAME per snow_possible',
    /if \(r\.id === 'snow_possible'\) \{\s*\/\/ 1\.3\.1\.24 - stima: tratteggio dedicato/.test(src) &&
    /r\.id !== 'snow_possible' && r\.level >= 1 && r\.level <= 4 && typeof BADGE_LEVEL_NAME/.test(src));
  ok('C7: RISK_IMPORTANCE, SNOW_ICE_RISK_IDS, merge priority, RISK_PLAIN_NAMES, BADGE_LEVEL_RANGE, badgeOrder includono snow_possible',
    /var RISK_IMPORTANCE = \[[^\]]*'snow', 'snow_possible'/.test(src) &&
    /var SNOW_ICE_RISK_IDS = \{ snow: 1, snow_possible: 1,/.test(src) &&
    /var priority = \{[^}]*snow_possible: 2/.test(src) &&
    /snow_possible: 'neve possibile \(stima da T e quota\)'/.test(src) &&
    /snow: \[1,2,3,4\], snow_possible: \[\],/.test(src) &&
    /var badgeOrder = \[[^\]]*'snow','snow_possible'/.test(src));
  ok('C8: riskLevelLine e riskLevelImpact dedicati con quota stimata o quota non disponibile senza FL (1.3.2.17) e nessun accumulo in cm',
    /Neve possibile oltre ~' \+ _spQ \+ ' m \(stima da T e quota\)/.test(src) &&
    /Neve possibile in quota \(>800 m\): quota non disponibile \(senza FL, stima da Tmin\)/.test(src) &&
    /nessun accumulo in cm\. Seguire gli aggiornamenti ufficiali\./.test(src));
  ok('C9: riskComponentLabel e prefisso "Stima" (non Lieve/L1) in showRiskSummary e updateZonePanel',
    /if \(r\.id === 'snow_possible'\) return 'neve possibile \(stima da T e quota\)';/.test(src) &&
    (src.match(/zr\.driverId === 'snow_possible' \? 'Stima'/g) || []).length === 2);
  ok('C10: legend: tip origin "Stima/euristica non validata" e refColor hatch per snow_possible',
    /id === 'snow_possible'\)\s*\n\s*\? '<span class="bl-tip-origin">Stima\/euristica non validata/.test(src) &&
    /var refColor = \(id === 'snow_possible'\) \? \(d\.hatch \|\| d\.color\)/.test(src));
  ok('C11: gate neve 1.3.2.9 (snowSignal da SWE ore T<=0 o fase stessa ora; soglie 24h per fascia; snowFractionMin 0.5)',
    /var snowSignal = coldSnowPhaseSameHour \|\| \(swe24h !== null && swe24h > 0\);/.test(src) &&
    /snowByBand: \{\s*low: \[2, 5, 15, 30\],\s*high: \[5, 15, 30, 50\],\s*veryhigh: \[10, 30, 50, 70\]\s*\}/.test(src) && /snowFractionMin: 0\.5/.test(src) &&
    /if \(!snowLevel\) snowSignal = false;/.test(src));
}

// ===========================================================================
// D. Versione / VERSION / sw.js
// ===========================================================================
{
  const v = appVersion();
  ok('D1: APP_VERSION = ' + v, new RegExp("const APP_VERSION = '" + v.replace(/\./g, '\\.') + "';").test(src));
  const vl = versionSrc.split(/\r?\n/);
  ok('D2: VERSION head coerente con APP_FILE/appVersion (version-agnostico)',
    vl[0] === 'VERSION=' + v && /^BUILD=\d+$/.test(vl[1]) && /^DATE=\d{4}-\d{2}-\d{2}$/.test(vl[2]) &&
    vl[3] === 'APP_FILE=mri-light-' + v + '.html', vl.slice(0, 4).join('|'));
  ok('D3: sw.js CACHE_NAME coerente con APP_FILE (mri-' + v + ')', swSrc.indexOf("var CACHE_NAME = 'mri-" + v + "';") >= 0);
  ok('D4: changelog 1.3.1.24 presente (stima da T e quota, AQ 2097, FL-500, nessun accumulo in cm)',
    /\{ version: '1\.3\.1\.24', date: '2026-12-19', changes: \[/.test(src) &&
    /Neve possibile \(stima da T e quota\)/.test(src) && /AQ 2097/.test(src) && /nessun accumulo in cm/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
