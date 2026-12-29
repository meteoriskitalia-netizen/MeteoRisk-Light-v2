#!/usr/bin/env node
// TEST 1.3.1.21 (BUILD 259) - MAPPA RISCHI P1:
//   A) SnowIceBadge (modulo reale estratto dall'HTML) - soglie 1.3.2.9:
//      - disgelo-rigelo: ore <= 0 DOPO l'ora di T_max dalla serie oraria (lineare solo fallback)
//      - neve 24h per fascia 2/5/15/30 (<=800 m) e 5/15/30/50 (>800 m), gate per ora T<=0
//      - gelo per fascia 0/-8/-12/-20 (<=800 m) e -5/-12/-20/-25 (>800 m)
//      - ghiaccio 0.2/1/5/10 mm/24h senza L1 forzato; disgelo-rigelo 2/6/12/18 h
//   B) buildSnowIcePayload: vista giornaliera (24 h, max/min giorno) vs ORARIA (1 h, T max=min)
//   C) Punto peggiore per singolo pericolo: mergeZoneRiskLists + hook _zonePointAggs
//      in computeRisksForAgg / zoneRiskComponents / snowIceBadgeResultForAgg / DPCZ
//   D) computeRisksForAgg, riskLevelR2 (coerenza badge<->fill), assessConvOrg,
//      scorePointForProvince
'use strict';

import fs from 'fs';
import vm from 'vm';
import { appPath, appVersion } from './_app_path.mjs';

const src = fs.readFileSync(appPath(), 'utf8');
const swSrc = fs.readFileSync(new URL('../../sw.js', import.meta.url), 'utf8');
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' · ' + detail : ''}`);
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

const arr24 = (v) => Array(24).fill(v);
function zone(over) {
  const base = {
    temperature_2m: arr24(2),
    precipitation: arr24(0),
    snowfall_water_equivalent: arr24(0),
    dew_point_2m: arr24(-40),
    weathercode: arr24(3),
    temperature_2m_max: 2,
    temperature_2m_min: 2,
    elevation_m: 500
  };
  return Object.assign(base, over);
}
function badgeOf(res, id) { return (res.badges || []).find((b) => b.id === id) || null; }

// ===========================================================================
// A. SnowIceBadge - regole 1.3.1.21
// ===========================================================================
{
  // A1) disgelo-rigelo: ore <= 0 DOPO l'ora di T_max (serie oraria)
  const T = arr24(-2); T[8] = 5; // Tmax all'ora 8 -> dopo: ore 9..23 = 15 ore <= 0
  for (let i = 0; i < 8; i++) T[i] = -2;
  for (let i = 9; i < 24; i++) T[i] = -1;
  T[12] = 0.5; T[13] = 0.5; T[14] = 0.5; T[15] = 0.5; T[16] = 0.5; T[17] = 0.5; T[18] = 0.5; // 8 ore >0 dopo il picco
  // ore <=0 dopo l'ora 8 (indice 9..23): 15 ore totali - 7 ore >0 = 8 ore <=0 -> L3 (soglia 8)
  const zft = zone({
    temperature_2m: T, temperature_2m_max: 5, temperature_2m_min: -2,
    snowfall_water_equivalent: [0.5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
  });
  const rft = SnowIceBadge.computeZoneBadge(zft, {});
  const bft = badgeOf(rft, 'freeze_thaw');
  ok('disgelo-rigelo: ore <=0 DOPO T_max = 8 -> L2 (soglie 2/6/12/18)',
    !!bft && bft.level === 2 && bft.value === 8 && rft.metrics.refreezeHours === 8,
    bft ? `level ${bft.level} value ${bft.value}` : 'assente');
  const T2 = arr24(-3); T2[10] = 4; for (let i = 11; i < 24; i++) T2[i] = -2; // 13 ore <=0 dopo T_max
  const rft2 = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: T2, temperature_2m_max: 4, temperature_2m_min: -3,
    snowfall_water_equivalent: [0.5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
  }), {});
  ok('disgelo-rigelo: 13 ore <=0 dopo T_max -> L3 (soglia 12 h; L4 a 18 h)',
    badgeOf(rft2, 'freeze_thaw') && badgeOf(rft2, 'freeze_thaw').level === 3 && badgeOf(rft2, 'freeze_thaw').value === 13);
  const T3 = arr24(-2); T3[23] = 3; // Tmax all'ultima ora -> 0 ore di rigelo dopo
  const rft3 = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: T3, temperature_2m_max: 3, temperature_2m_min: -2,
    snowfall_water_equivalent: [0.5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
  }), {});
  ok('disgelo-rigelo: T_max all\'ultima ora -> 0 h di rigelo, nessun badge',
    rft3.metrics.refreezeHours === 0 && !badgeOf(rft3, 'freeze_thaw'));

  // A1b) fallback dichiarato: senza serie oraria (1 solo valore) usa il ciclo lineare
  const rfb = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: [-5], temperature_2m_max: 5, temperature_2m_min: -5,
    precipitation: [0], snowfall_water_equivalent: [0.5], dew_point_2m: [-8], weathercode: [3]
  }), {});
  ok('disgelo-rigelo: fallback lineare quando la serie oraria manca (1 valore): 24*(0-(-5))/(5-(-5)) = 12 h -> L3',
    rfb.metrics.refreezeHours === 12 && badgeOf(rfb, 'freeze_thaw') && badgeOf(rfb, 'freeze_thaw').level === 3,
    `refreezeHours=${rfb.metrics.refreezeHours}`);

  // A2) ghiaccio: STESSA ORA T<=0 e (precip>0 o T-Td<=1)
  const Ti = arr24(5); Ti[2] = -1; // gelo alle 2 con pioggia 0 e Td -10 (secco)
  const Pi = arr24(0); Pi[14] = 3; // 3 mm caduti alle 14 con T=5 (mite)
  const Tdi = arr24(0); Tdi[2] = -10;
  const ric = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: Ti, precipitation: Pi, dew_point_2m: Tdi,
    temperature_2m_max: 6, temperature_2m_min: -1
  }), {});
  ok('ghiaccio 1.3.2.17: Tmin -1 di notte + pioggia 3 mm di giorno (T=5) -> NESSUN badge (nessuna precipitazione liquida a T<=0)',
    !badgeOf(ric, 'ice') && ric.metrics.freezingMoistureSameHour === false && ric.skipped.ice === 'no_cold_liquid_precip',
    JSON.stringify({ ice: !!badgeOf(ric, 'ice'), same: ric.metrics.freezingMoistureSameHour, skip: ric.skipped.ice }));
  const Pi2 = arr24(0); Pi2[2] = 0.5; // 0.5 mm alle 2 con T=-1, fase mista (SF 0.4 < 0,5 = liquida per 1.3.2.17)
  const SWE2 = arr24(0); SWE2[2] = 0.2;
  const ric2 = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: Ti, precipitation: Pi2, snowfall_water_equivalent: SWE2, dew_point_2m: Tdi,
    temperature_2m_max: 6, temperature_2m_min: -1
  }), {});
  ok('ghiaccio/gelicidio 1.3.2.17: T=-1 e precip 0.5 mm nella stessa ora, SF derivata 0,4 (< 0,5) -> gelicidio L2 (0,5 mm/h) + ghiaccio su strada L1 (accumulo 0,3 mm)',
    badgeOf(ric2, 'freezing_rain') && badgeOf(ric2, 'freezing_rain').level === 2 && badgeOf(ric2, 'ice') && badgeOf(ric2, 'ice').level === 1 &&
    ric2.metrics.freezingMoistureSameHour === true,
    JSON.stringify(ric2.badges.map((b) => [b.id, b.level])));
  const Td3 = arr24(0); Td3[2] = -1.5; // T=-1, Td=-1.5 -> T-Td=0.5 <=1 stessa ora
  const ric3 = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: Ti, precipitation: arr24(0), dew_point_2m: Td3,
    temperature_2m_max: 6, temperature_2m_min: -1
  }), {});
  ok('ghiaccio 1.3.2.17: T=-1 e T-Td=0.5 K nella stessa ora senza pioggia (0 mm/24h) -> NESSUN badge (niente L1 forzato, no_cold_liquid_precip)',
    !badgeOf(ric3, 'ice') && ric3.metrics.dewpointDepressionMinK === 0.5 && ric3.skipped.ice === 'no_cold_liquid_precip',
    JSON.stringify({ ice: !!badgeOf(ric3, 'ice'), skip: ric3.skipped.ice }));

  // A3) neve: gate termico Tmin<=0
  const TsnowWarm = arr24(2); TsnowWarm[5] = 0.7; TsnowWarm[6] = 0.7;
  const rsnw = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: TsnowWarm,
    precipitation: (() => { const p = arr24(0); p[5] = 3; return p; })(),
    snowfall_water_equivalent: (() => { const s = arr24(0); s[5] = 3; return s; })(),
    temperature_2m_max: 2.5, temperature_2m_min: 0.7
  }), {});
  ok('neve: SWE 3 mm in ora calda (Tmax +0.7 C, Tmin +0.7) -> NESSUN badge (gate per ora T<=0)',
    !badgeOf(rsnw, 'snow') && rsnw.skipped.snow === 'snow_only_in_warm_hours',
    JSON.stringify({ snow: !!badgeOf(rsnw, 'snow'), skip: rsnw.skipped.snow }));
  const TsnowCold = arr24(-1);
  const rsnc = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: TsnowCold,
    precipitation: (() => { const p = arr24(0); p[5] = 3; return p; })(),
    snowfall_water_equivalent: (() => { const s = arr24(0); s[5] = 3; return s; })(),
    temperature_2m_max: -0.5, temperature_2m_min: -2
  }), {});
  ok('neve: SWE 3 mm a quota 500 m (pianura/collina) in ora T=-1 -> badge snow L1 (soglia 2 cm)',
    badgeOf(rsnc, 'snow') && badgeOf(rsnc, 'snow').level === 1 && badgeOf(rsnc, 'snow').value === 3);

  // A4) neve: soglie 24h per fascia 2/5/15/30 cm (<=800 m) e 5/15/30/50 (>800 m)
  function snowZone(sweVal) {
    const p = arr24(0); p[5] = sweVal;
    const s = arr24(0); s[5] = sweVal;
    return zone({ temperature_2m: arr24(-1), precipitation: p, snowfall_water_equivalent: s,
      temperature_2m_max: -0.5, temperature_2m_min: -2 });
  }
  const r04 = SnowIceBadge.computeZoneBadge(snowZone(1.9), {});
  ok('neve: SWE 1.9 mm (<2 cm a quota 500 m) -> nessun badge, skipped below_threshold',
    !badgeOf(r04, 'snow') && r04.skipped.snow === 'below_threshold', r04.skipped.snow);
  const r2 = SnowIceBadge.computeZoneBadge(snowZone(2), {});
  const r5 = SnowIceBadge.computeZoneBadge(snowZone(5), {});
  const r15 = SnowIceBadge.computeZoneBadge(snowZone(15), {});
  const r30 = SnowIceBadge.computeZoneBadge(snowZone(30), {});
  ok('neve: soglie 2/5/15/30 cm/24h (<=800 m) -> L1/L2/L3/L4 (confini inclusi)',
    r2.primary && r2.primary.level === 1 && r5.primary && r5.primary.level === 2 &&
    r15.primary && r15.primary.level === 3 && r30.primary && r30.primary.level === 4,
    [r2, r5, r15, r30].map((r) => r.primary && r.primary.level).join('/'));
  const r2m = SnowIceBadge.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: (() => { const p = arr24(0); p[5] = 2; return p; })(), snowfall_water_equivalent: (() => { const q = arr24(0); q[5] = 2; return q; })(), temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 1000 }), {});
  const r5m = SnowIceBadge.computeZoneBadge(zone({ temperature_2m: arr24(-1), precipitation: (() => { const p = arr24(0); p[5] = 5; return p; })(), snowfall_water_equivalent: (() => { const q = arr24(0); q[5] = 5; return q; })(), temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: 1000 }), {});
  ok('neve montagna >800 m: 2 cm nessun badge, 5 cm L1 (soglie 5/15/30/50)',
    !badgeOf(r2m, 'snow') && badgeOf(r5m, 'snow') && badgeOf(r5m, 'snow').level === 1 && r5m.metrics.snowBand === 'high',
    JSON.stringify([r2m.skipped.snow, r5m.metrics.snowBand]));
  // sola fase senza SWE: L1 dichiarato
  const pPh = arr24(0); pPh[5] = 0.5;
  const rPh = SnowIceBadge.computeZoneBadge({
    temperature_2m: arr24(-1), precipitation: pPh, snow_fraction: (() => { const s = arr24(0); s[5] = 1; return s; })(),
    dew_point_2m: arr24(-3), weathercode: arr24(3), temperature_2m_max: -0.5, temperature_2m_min: -2
  }, {});
  ok('neve: sola fase (senza SWE, sweAvailable false) con Tmin<=0 -> L1 dichiarato',
    badgeOf(rPh, 'snow') && badgeOf(rPh, 'snow').level === 1 && rPh.metrics.sweAvailable === false,
    JSON.stringify({ badges: rPh.badges.map((b) => [b.id, b.level, b.value]), swe: rPh.metrics.swe6hDirectMm, av: rPh.metrics.sweAvailable, skip: rPh.skipped }));

  // A5) gelo: soglie invariate 0/-5/-10/-15
  const rc = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: arr24(-4).map((v, i) => (i === 3 ? -4 : 3)),
    temperature_2m_max: 5, temperature_2m_min: -4
  }), {});
  const rcc = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: arr24(-4).map((v, i) => (i === 3 ? -4 : 3)),
    temperature_2m_max: 5, temperature_2m_min: -4
  }), {});
  ok('gelo: Tmin -4 secco a quota 500 m -> badge cold L1 (soglie 0/-8/-12/-20)',
    badgeOf(rcc, 'cold') && badgeOf(rcc, 'cold').level === 1 && badgeOf(rcc, 'cold').value === -4);
  const t16a = arr24(15); t16a[5] = -16; // Tmin isolata: Tmed > 0 (ramo Tmed non interferisce)
  const r16 = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: t16a, temperature_2m_max: -15.5, temperature_2m_min: -16
  }), {});
  ok('gelo: Tmin -16 secco a quota 500 m -> cold L3 (soglia -12, non ancora estremo)',
    badgeOf(r16, 'cold') && badgeOf(r16, 'cold').level === 3 && badgeOf(r16, 'cold').value === -16);
  const t16b = arr24(15); t16b[5] = -16;
  const r16m = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: t16b, temperature_2m_max: -15.5, temperature_2m_min: -16, elevation_m: 1500
  }), {});
  ok('gelo: Tmin -16 secco in montagna (>800 m) -> cold L2 (soglie -5/-12/-20/-25)',
    badgeOf(r16m, 'cold') && badgeOf(r16m, 'cold').level === 2);
  const rext = SnowIceBadge.computeZoneBadge(zone({
    temperature_2m: arr24(-21), temperature_2m_max: -20.5, temperature_2m_min: -21
  }), {});
  ok('gelo: Tmin -21 secco a quota 500 m -> extreme_cold L4 (soglia < -20)', badgeOf(rext, 'extreme_cold') && badgeOf(rext, 'extreme_cold').level === 4);

  // A6) vista oraria 1 h: nessun freeze_thaw (serve un ciclo diurno)
  const rh1 = SnowIceBadge.computeZoneBadge({
    temperature_2m: [-2], precipitation: [0], snowfall_water_equivalent: [2], dew_point_2m: [-5],
    weathercode: [3], temperature_2m_max: -2, temperature_2m_min: -2, window_hours: 1, view: 'hour', hour: 12
  }, {});
  ok('vista oraria 1 h (T=-2, SWE 2): snow L1 presente, cold assente (precedenza neve), freeze_thaw assente (refreezeHours null)',
    !!badgeOf(rh1, 'snow') && badgeOf(rh1, 'snow').level === 1 && !badgeOf(rh1, 'cold') &&
    !badgeOf(rh1, 'freeze_thaw') && rh1.metrics.refreezeHours === null,
    JSON.stringify({ badges: rh1.badges.map((b) => [b.id, b.level]), rr: rh1.metrics.refreezeHours }));
}

// ===========================================================================
// B. buildSnowIcePayload: vista giornaliera vs ORARIA
// ===========================================================================
{
  const ctx = {};
  vm.runInNewContext(extractFunc('buildSnowIcePayload'), ctx);
  const hourly = {
    temperature_2m: Array(48).fill(2),
    precipitation: Array(48).fill(0),
    snowfall_water_equivalent: Array(48).fill(0),
    dew_point_2m: Array(48).fill(-12),
    weathercode: Array(48).fill(3),
    snow_depth: Array(48).fill(0),
    snowfall: Array(48).fill(0)
  };
  // giorno 0: notte fredda (-2 ore 0..8, 13 ore); mezzogiorno mite e asciutto (6 C); sera fredda (-1)
  for (let h = 0; h < 24; h++) hourly.temperature_2m[h] = (h <= 8 || h >= 20) ? -2 : 6;
  hourly.temperature_2m[12] = 6.5;
  // giorno 1: alle 12 nevica (SWE 2 mm/h, precip 2 mm/h), T=-1
  for (let h = 24; h < 48; h++) hourly.temperature_2m[h] = 4;
  hourly.temperature_2m[36] = -1; hourly.precipitation[36] = 2; hourly.snowfall_water_equivalent[36] = 2;
  const store = { hourly, daily: { temperature_2m_max: [6.5, 4], temperature_2m_min: [-2, -1] }, elevation: 900 };

  const day = ctx.buildSnowIcePayload(store, 0, 'all');
  ok('payload giorno 0: 24 valori, view day, window_hours 24, max/min dal daily, hour null',
    day.temperature_2m.length === 24 && day.view === 'day' && day.window_hours === 24 &&
    day.temperature_2m_max === 6.5 && day.temperature_2m_min === -2 && day.hour === null &&
    day.elevation_m === 900 && day.precipitation.length === 24);
  const h12 = ctx.buildSnowIcePayload(store, 0, '12');
  ok('payload ora 12 del giorno 0: 1 valore (T 6.5), max=min=6.5, view hour, hour 12, window 1',
    h12.temperature_2m.length === 1 && h12.temperature_2m[0] === 6.5 &&
    h12.temperature_2m_max === 6.5 && h12.temperature_2m_min === 6.5 &&
    h12.view === 'hour' && h12.window_hours === 1 && h12.hour === 12);
  const h1_12 = ctx.buildSnowIcePayload(store, 1, 12);
  ok('payload ora 12 del giorno 1 (stringa o numero): SWE 2, precip 2, snow_fraction derivata 1',
    h1_12.temperature_2m[0] === -1 && h1_12.snowfall_water_equivalent[0] === 2 &&
    h1_12.precipitation[0] === 2 && h1_12.snow_fraction[0] === 1 && h1_12.view === 'hour' && h1_12.hour === 12);

  // integrazione col modulo reale: giorno 0 solo (senza pericolo a mezzogiorno) vs vista oraria 12
  const day1only = { hourly: {}, daily: store.daily };
  for (const k of Object.keys(hourly)) day1only.hourly[k] = hourly[k].slice(0, 24);
  const pDay0 = ctx.buildSnowIcePayload(day1only, 0, 'all');
  const p12 = ctx.buildSnowIcePayload(day1only, 0, '12');
  const rDay = SnowIceBadge.computeZoneBadge(pDay0, {});
  const r12 = SnowIceBadge.computeZoneBadge(p12, {});
  ok('giorno 0 intero: Tmin -2 -> cold L1 (e freeze_thaw? nessuna neve al suolo -> no)',
    !!badgeOf(rDay, 'cold') && !badgeOf(rDay, 'snow'));
  ok('vista oraria ore 12: T 6.5 e asciutto -> NESSUN badge invernale (prima giornaliero)',
    r12.badges.length === 0, JSON.stringify(r12.badges.map((b) => b.id)));
  const pDay1 = ctx.buildSnowIcePayload(store, 1, 'all');
  const rDay1 = SnowIceBadge.computeZoneBadge(pDay1, {});
  ok('giorno 1 (SWE 2 mm in 1 h, Tmin -1), quota 900 m (montagna): sotto soglia 5 cm -> nessun badge snow',
    !badgeOf(rDay1, 'snow'), JSON.stringify((rDay1.badges || []).map((b) => b.id + ':' + b.level)));
  const storeLow = { hourly, daily: store.daily, elevation: 500 };
  const rDay1Low = SnowIceBadge.computeZoneBadge(ctx.buildSnowIcePayload(storeLow, 1, 'all'), {});
  ok('giorno 1 stesso SWE 2 mm a quota 500 m -> snow L1 (soglia 2 cm)',
    !!badgeOf(rDay1Low, 'snow') && badgeOf(rDay1Low, 'snow').level === 1);
}

// ===========================================================================
// C. Punto peggiore per singolo pericolo: merge + hook
// ===========================================================================
{
  // C1) mergeZoneRiskLists
  const mc = { orgClassOf: () => null };
  vm.runInNewContext(extractFunc('mergeZoneRiskLists'), mc);
  const m = mc.mergeZoneRiskLists([
    [{ id: 'wind', level: 2 }, { id: 'snow', level: 3, value: 6 }, { id: 'cold', level: 2, temp: -7 }, { id: 'rain', level: 1, info: true }],
    [{ id: 'wind', level: 4 }, { id: 'snow', level: 3, value: 4 }, { id: 'cold', level: 2, temp: -9 }, { id: 'rain', level: 1, info: false }],
    [{ id: 'fog', level: 2, visibility: 400, source: 'visibility' }, { id: 'fog2', level: 1 }]
  ]);
  const by = Object.fromEntries(m.map((r) => [r.id, r]));
  ok('mergeZoneRiskLists: vento L4 dal punto 2, neve L3 value 6 (a pari livello valore maggiore), gelo L2 temp -9 (piu\' freddo)',
    by.wind.level === 4 && by.snow.level === 3 && by.snow.value === 6 && by.cold.temp === -9,
    JSON.stringify(by));
  ok('mergeZoneRiskLists: pioggia info (A) + attiva (B) a pari livello -> vince la attiva; nebbia vis minore',
    by.rain.info === false && by.fog.visibility === 400);
  const mFog = mc.mergeZoneRiskLists([
    [{ id: 'fog', level: 2, visibility: 400, source: 'visibility' }],
    [{ id: 'fog', level: 2, visibility: 180, source: 'visibility' }],
    [{ id: 'fog', level: 2, source: 'wmo_code', code: 45 }]
  ]);
  ok('mergeZoneRiskLists: nebbia a pari livello -> visibilita\' minore (180 m)',
    mFog[0].visibility === 180 && mFog[0].source === 'visibility');

  // C2) zoneRiskComponents con _zonePointAggs: unione per pericolo fra i punti
  const zc = {
    R2_COVERED_RISK_IDS: { rain: 1, wind: 1 },
    isSviluppoActive: false,
    riskThresholds: () => ({ fillMinLevel: 2 }),
    riskAggElevation: () => null,
    currentHour: 'all',
    computeRisksForAgg(agg) { return agg.__risks || []; },
    riskLevelR2: () => 0,
    riskR2Reason: () => 'r2',
    riskComponentLabel(r) { return r.id; }
  };
  vm.runInNewContext(extractFunc('mergeComponentLists') + '\n' + extractFunc('zoneRiskComponents'), zc);
  const pA = { r2Level: 3, r2Reason: 'raffiche oltre 60 km/h',
    __risks: [{ id: 'wind', level: 3 }, { id: 'thunderstorm', level: 2 }, { id: 'fog', level: 2 }, { id: 'rain', level: 1, info: true }] };
  const pB = { r2Level: 0, r2Reason: 'nessun rischio rilevante',
    __risks: [{ id: 'cold', level: 4, temp: -16 }, { id: 'snow', level: 3, value: 6 }, { id: 'thunderstorm', level: 1 }] };
  const zoneAgg = { _zonePointAggs: [pB, pA] };
  const comps = zc.zoneRiskComponents(zoneAgg);
  const cb = Object.fromEntries(comps.map((c) => [c.id, c.level]));
  ok('zoneRiskComponents(_zonePointAggs): risk 3 (R2 punto A), cold 4 (punto B), snow 3, thunderstorm 2 (max), fog 2; niente rain/wind',
    cb.risk === 3 && cb.cold === 4 && cb.snow === 3 && cb.thunderstorm === 2 && cb.fog === 2 &&
    cb.rain === undefined && cb.wind === undefined, JSON.stringify(cb));

  // C3) computeRisksForAgg: hook zona + regole soglie (tabella unica 1.3.2.9) + coerenza con riskLevelR2
  const RLT = {
    rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
    windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] },
    fogVisM: [1000, 200, 50, 20],
    heatC: [35, 38, 39, 40], heatPersistThresholds: [37, 38, 39],
    thunderstorm: { organizedWms: 800, organizedSrh: 80, organizedCape: 150, organizedScp: 1, publicCap: 3 }
  };
  const cra = {
    RISK_LEVEL_THRESHOLDS: RLT,
    currentHour: 'all', currentDay: 0,
    isSviluppoActive: false, isNewIndicesActive: false,
    isThunderstormCode: (c) => c >= 95 && c <= 99,
    getRiskProfile: () => 1,
    getRiskProfileNew: () => 1,
    detectMesocyclone: () => false,
    mesocycloneEnvironment: () => false,
    orgFromAgg: () => ({ orgClass: 'none', orgMeso: false, orgWms: null, orgShear: null, orgSrh: null }),
    assessConvOrg: () => ({ kind: 'none', level: 0, trigger: false, env: false, reasons: [] }),
    snowIceRisksForAgg: (agg) => agg.__snowIce || [],
    riskComponentLabel: (r) => r.id,
    orgClassOf: () => null
  };
  const block = [
    extractFunc('riskThresholds'), extractFunc('riskElevBandName'), extractFunc('riskWindBandOf'),
    extractFunc('riskWindThresholdsFor'), extractFunc('riskAggElevation'),
    extractFunc('riskLevelRainValue'), extractFunc('riskLevelRain12hValue'), extractFunc('riskLevelRainForAgg'), extractFunc('riskRainReasonForAgg'), extractFunc('riskLevelWindValue'),
    extractFunc('riskLevelRainBadge'), extractFunc('riskLevelWindBadge'), extractFunc('riskLevelR2'),
    extractFunc('mergeZoneRiskLists'), extractFunc('computeRisksForAgg')
  ].join('\n');
  vm.runInNewContext(block, cra);
  function aggOf(o) {
    return Object.assign({ prob: 0, rain: 0, showers: 0, wind: 0, gusts: 0, code: 3, cape: 0,
      severeIndices: {}, hailMetrics: {}, hailSizeMetrics: null, tempMaxRef: null, tempMax: null,
      tempRefBand: null, fog: null, scLevel: 0, rh850: null, rh700: null, elevation: null }, o);
  }
  function lv(list, id) { const r = list.find((x) => x.id === id && !x.info); return r ? (r.level || 0) : 0; }
  const cases = [
    [aggOf({ rain: 20 }), 'rain', 0], [aggOf({ rain: 21 }), 'rain', 1], [aggOf({ rain: 51 }), 'rain', 2],
    [aggOf({ rain: 91 }), 'rain', 3], [aggOf({ rain: 131 }), 'rain', 4],
    [aggOf({ prob: 61 }), 'rain', 0], [aggOf({ showers: 0.5, prob: 10 }), 'rain', 0],
    [aggOf({ gusts: 41 }), 'wind', 1], [aggOf({ gusts: 61 }), 'wind', 2],
    [aggOf({ gusts: 81 }), 'wind', 3], [aggOf({ gusts: 101 }), 'wind', 4],
    [aggOf({ gusts: 61, elevation: 500 }), 'wind', 2], [aggOf({ gusts: 150, elevation: 1200 }), 'wind', 4],
    [aggOf({ gusts: 117, elevation: 2295 }), 'wind', 4], [aggOf({ gusts: 97.2, elevation: 2295 }), 'wind', 3],
    [aggOf({ gusts: 70, elevation: 500 }), 'wind', 2], [aggOf({ gusts: 45, elevation: 100 }), 'wind', 1],
    [aggOf({ code: 95 }), 'thunderstorm', 2],
    [aggOf({ code: 95, severeIndices: { scp: 0.3 } }), 'thunderstorm', 2],
    [aggOf({ code: 95, cape: 500, hailMetrics: { wmaxshear: 900 } }), 'thunderstorm', 3],
    [aggOf({ code: 95, cape: 500, severeIndices: { srh3: 100, scp: 0 } }), 'thunderstorm', 3],
    [aggOf({ tempMaxRef: 34 }), 'heat', 0], [aggOf({ tempMaxRef: 35 }), 'heat', 1],
    [aggOf({ tempMaxRef: 38 }), 'heat', 2], [aggOf({ tempMaxRef: 39 }), 'heat', 3],
    [aggOf({ tempMaxRef: 40 }), 'heat', 4],
    [aggOf({ cape: 300, hailSizeMetrics: { category: 'large' } }), 'hail', 3],
    [aggOf({ fog: { level: 2, source: 'visibility', visibility: 400, levelHour: 3, score: 80 } }), 'fog', 2]
  ];
  let casesOk = true; const bad = [];
  for (const [a, id, exp] of cases) {
    const got = lv(cra.computeRisksForAgg(a), id);
    if (got !== exp) { casesOk = false; bad.push([id, exp, got]); }
  }
  ok('computeRisksForAgg: soglie pioggia/vento UNIFORMI 40/60/80/100 per ogni quota/temporale/grandine/caldo/nebbia (28 casi)', casesOk, JSON.stringify(bad));
  const infoRain = cra.computeRisksForAgg(aggOf({ prob: 61 })).find((r) => r.id === 'rain');
  ok('computeRisksForAgg: prob>60% o rovescio sotto soglia -> rain info:true (badge grigio, NON L1 attivo)',
    !!infoRain && infoRain.info === true && infoRain.level === 1, JSON.stringify(infoRain));
  const aHeatP = cra.computeRisksForAgg(aggOf({ tempMaxRef: 36, heatPersistLevel: 3 })).find((r) => r.id === 'heat');
  ok('computeRisksForAgg: persistenza 2 giorni (heatPersistLevel 3) -> heat L3 con threshold 38 e persist true',
    !!aHeatP && aHeatP.level === 3 && aHeatP.threshold === 38 && aHeatP.persist === true, JSON.stringify(aHeatP));
  const aHeatD = cra.computeRisksForAgg(aggOf({ tempMaxRef: 36, heatPersistLevel: 2 })).find((r) => r.id === 'heat');
  ok('computeRisksForAgg: persistenza 2 giorni (>=37) -> heat L2 con threshold 37', !!aHeatD && aHeatD.level === 2 && aHeatD.threshold === 37);
  const aHeatM = cra.computeRisksForAgg(aggOf({ tempMaxRef: 40, tempRefBand: 'montagna' }));
  ok('computeRisksForAgg: caldo 40 in montagna -> L4 (nessun cap altimetrico: tempRef e\' gia\' il punto piu\' basso)',
    aHeatM.find((r) => r.id === 'heat').level === 4 && aHeatM.find((r) => r.id === 'heat').capped === false);
  const aTsRain = aggOf({ code: 95, rain: 5 });
  ok('computeRisksForAgg: temporale attivo con pioggia 5 mm -> rain soppressa, resta thunderstorm L2',
    lv(cra.computeRisksForAgg(aTsRain), 'rain') === 0 && lv(cra.computeRisksForAgg(aTsRain), 'thunderstorm') === 2);

  // coerenza badge <-> fill (riskLevelR2) sugli stessi ingressi
  const coh = [
    { rain: 20 }, { rain: 21 }, { rain: 51 }, { rain: 91 }, { rain: 131 }, { prob: 61 },
    { showers: 0.5, prob: 10 }, { gusts: 41 }, { gusts: 61 }, { gusts: 81 }, { gusts: 101 },
    { rain: 21, gusts: 70 }, { rain: 0.5, prob: 20 }
  ];
  let cohOk = true; const cohBad = [];
  for (const c of coh) {
    const a = aggOf(c);
    const risks = cra.computeRisksForAgg(a).filter((r) => !r.info);
    const badgeMax = Math.max(lv(risks, 'rain'), lv(risks, 'wind'));
    const fill = cra.riskLevelR2({ rain: a.rain, gusts: a.gusts, prob: a.prob, code: a.code, showers: a.showers });
    if (badgeMax !== fill) { cohOk = false; cohBad.push([c, badgeMax, fill]); }
  }
  ok('riskLevelR2 coerente con i badge pioggia/raffiche di computeRisksForAgg (13 casi)', cohOk, JSON.stringify(cohBad));
  const aTsR21 = aggOf({ code: 95, rain: 21 });
  ok('temporale attivo + pioggia 21 mm (L1): rain L1 soppressa nel badge, resta thunderstorm L2; R2=1 < fillMin 2 (non colora)',
    lv(cra.computeRisksForAgg(aTsR21), 'rain') === 0 && lv(cra.computeRisksForAgg(aTsR21), 'thunderstorm') === 2 &&
    cra.riskLevelR2({ rain: 21, code: 95 }) === 1);

  // hook zona in computeRisksForAgg: pericoli diversi da punti diversi
  const zP1 = aggOf({ gusts: 66, __snowIce: [{ id: 'snow', level: 3, value: 6 }] });
  const zP2 = aggOf({ gusts: 0, __snowIce: [{ id: 'snow', level: 1, value: 2 }, { id: 'cold', level: 2, temp: -9, value: -9 }, { id: 'ice', level: 1, value: 2 }], rain: 51 });
  const zAgg = aggOf({ _zonePointAggs: [zP1, zP2] });
  const zRisks = cra.computeRisksForAgg(zAgg);
  ok('computeRisksForAgg(_zonePointAggs): vento L2 da P1 + pioggia L2 da P2 + neve L3 + gelo L2 + ghiaccio L1 (per-pericolo)',
    lv(zRisks, 'wind') === 2 && lv(zRisks, 'rain') === 2 && lv(zRisks, 'snow') === 3 &&
    lv(zRisks, 'cold') === 2 && lv(zRisks, 'ice') === 1 && zRisks.find((r) => r.id === 'snow').value === 6,
    JSON.stringify(zRisks.map((r) => [r.id, r.level, r.value])));
}

// ===========================================================================
// D. assessConvOrg, scorePointForProvince, wiring
// ===========================================================================
{
  const ac = {
    CONV_CAPE_SAT: 800, CONV_RH_DRY: 50, CONV_WMS_MIN: 800, isSviluppoActive: false,
    isThunderstormCode: (c) => c >= 95 && c <= 99
  };
  vm.runInNewContext(extractFunc('assessConvOrg'), ac);
  const none = ac.assessConvOrg({ code: 3, cape: 100, srh3: 50, wms6: 700 });
  ok('assessConvOrg: nessun ambiente (WMS 700, CAPE 100, SRH 50) -> none L0',
    none.kind === 'none' && none.level === 0 && none.env === false);
  const ev = ac.assessConvOrg({ code: 95, cape: 200, wms6: 800 });
  ok('assessConvOrg: WMS 800 + codice 95 -> event L3 (trigger true)',
    ev.kind === 'event' && ev.level === 3 && ev.trigger === true && ev.env === true);
  const evM = ac.assessConvOrg({ code: 96, cape: 600, wms6: 900, meso: true });
  ok('assessConvOrg: evento + meso -> level 5', evM.kind === 'event' && evM.level === 5);
  const pot = ac.assessConvOrg({ code: 3, cape: 200, wms6: 850 });
  ok('assessConvOrg: ambiente senza innesco -> potential L1', pot.kind === 'potential' && pot.level === 1 && pot.trigger === false);
  const dry = ac.assessConvOrg({ code: 95, cape: 300, wms6: 900, rh850: 40, rh700: 40 });
  ok('assessConvOrg: veto umidita\' (RH 40%) -> level 3-1 = 2, dryVeto true, rhHours 2',
    dry.level === 2 && dry.dryVeto === true && dry.rhHours === 2 && dry.kind === 'event');
  const srh = ac.assessConvOrg({ code: 3, cape: 160, srh3: 85, wms6: 0 });
  ok('assessConvOrg: SRH 85 con CAPE 160 -> env true (potential L1)', srh.env === true && srh.kind === 'potential');
  const sat = ac.assessConvOrg({ code: 3, cape: 2000, wms6: 900 });
  ok('assessConvOrg: CAPE 2000 saturato a 800 (capeEff 800) e motivo dichiarato',
    sat.capeEff === 800 && sat.reasons.some((x) => /saturato/i.test(x)));

  const sp = {};
  vm.runInNewContext(extractFunc('scorePointForProvince'), sp);
  const d1 = { hourly: { cape: [100, 230, 0], weathercode: [3, 95, 99] } };
  // maxCape 230 + 2 ore temporale *150 + 1 ora grandine (99) *300 = 830
  ok('scorePointForProvince: CAPE max 230 + 2h>=95*150 + 1h 96/99*300 = 830',
    sp.scorePointForProvince(d1) === 830, String(sp.scorePointForProvince(d1)));
  const d2 = { hourly: { cape: [50], weathercode: [96] } };
  ok('scorePointForProvince: codice 96 conta sia temporale sia grandine (50+150+300=500)',
    sp.scorePointForProvince(d2) === 500);
  ok('scorePointForProvince: dati vuoti/null -> 0', sp.scorePointForProvince({ hourly: {} }) === 0);
}

// ---------- wiring delle modifiche nel client reale ----------
{
  ok('wiring: buildSnowIcePayload usata in computeAggregateForStore con currentDay/currentHour e fromHour (finestra)',
    /snowIcePayload = buildSnowIcePayload\(store, currentDay, currentHour, \(_winAgg\.active \? _wStart : 0\)\);/.test(src));
  ok('wiring: DPCZ.computeAgg allega i punti della zona ai modelli A e B',
    /attachZonePointAggs\(aggA, allPointAggsFor\(zi, modelA\)\);/.test(src) &&
    /attachZonePointAggs\(aggB, allPointAggsFor\(zi, 'ecmwf_ifs'\)\);/.test(src));
  const cra = extractFunc('computeRisksForAgg');
  ok('wiring: computeRisksForAgg usa _zonePointAggs + mergeZoneRiskLists',
    /_zonePointAggs/.test(cra) && /mergeZoneRiskLists\(zlists\)/.test(cra));
  const zrc = extractFunc('zoneRiskComponents');
  ok('wiring: zoneRiskComponents unisce i componenti per punto su _zonePointAggs',
    /_zonePointAggs/.test(zrc) && /mergeComponentLists\(zcomps, pcomps\)/.test(zrc));
  const sbr = extractFunc('snowIceBadgeResultForAgg');
  ok('wiring: snowIceBadgeResultForAgg unisce i badge SnowIce per punto su _zonePointAggs',
    /_zonePointAggs/.test(sbr) && /mergeSnowIceBadgeResults\(res, snowIceBadgeResultForAgg/.test(sbr));
  const est = src.slice(src.indexOf('function estimateRefreezeHours'), src.indexOf('function buildMetrics'));
  ok('wiring: estimateRefreezeHours conta le ore <=0 DOPO maxIdx (non piu\' solo lineare)',
    /maxIdx/.test(est) && /for \(var j = maxIdx \+ 1;/.test(est) && /valid >= 6/.test(est));
  ok('wiring: ghiaccio same-hour in buildMetrics (freezingMoistureSameHour)',
    /freezingMoistureSameHour = true;/.test(src) && /T !== null && T <= 0 &&/.test(src));
  ok('wiring: neve gate per ora (SWE in ore T<=0) e L1 solo a soglia raggiunta (snowLevel24h per fascia)',
    /var snowSignal = coldSnowPhaseSameHour \|\| \(swe24h !== null && swe24h > 0\);/.test(src) &&
    /if \(!snowLevel\) snowSignal = false;/.test(src) && /function snowLevel24h\(cm24, elevM\)/.test(src));
  ok('testo: riga livello neve con soglie 24h per fascia (riskSnowThresholdText), nessun cm/6 h',
    /case 'snow':\s+return \['Neve prevista', 'Neve moderata', 'Neve abbondante', 'Neve estrema'\]\[r\.level - 1\] \+ ' \(' \+ riskSnowThresholdText\(r\.level\) \+ '\)';/.test(src) && !/accumuli < 3 cm\/6 h/.test(src) && !/cm\/6 h/.test(extractFunc('riskLevelLine')));
  ok('sw.js: CACHE_NAME coerente con APP_FILE (' + appVersion() + ')', swSrc.indexOf("var CACHE_NAME = 'mri-" + appVersion() + "';") >= 0);
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
