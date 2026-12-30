#!/usr/bin/env node
// TEST 1.3.2.13 (BUILD 276) - LOGICA PREVISIONI P1.
// Contratti verificati (fixture locali, nessuna rete):
//  - neve multi-punto provincia: statistiche su TUTTI i punti (reali+virtuali),
//    badge neve da SnowIceBadge/snowIceBadgeResultForAgg (_zonePointAggs, massimo
//    livello per pericolo) e dichiarazione "su N punti"; il valore del punto
//    selezionato resta distinto;
//  - estremi/media provincia (Tmax, Tmin, pioggia) + conteggio punti;
//  - copertura ECMWF IFS dichiarata (18/51, 65,2% celle nulle, campi mancanti);
//  - Aree: etichette Oggi/Domani/Dopodomani derivate da day0 (non hardcoded),
//    dichiarazione macro-aree amministrative non pesate, soglie uniche condivise
//    con RISK_LEVEL_THRESHOLDS (pioggia >20/50/90/130, vento per quota);
//  - grafico/striscia oraria da adesso (Europe/Rome): finestre 24/48/72h,
//    riga/ora "adesso" evidenziata, cambio data gg/mm, giorno 0 e giorni 1-2;
//  - weekly: gust n.d. dove manca (giorni 4-7), ET0 n.d. dichiarato, mai 0 inventato.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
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
function grab(name) {
  const m = src.match(new RegExp('function\\s+' + name + '\\([\\s\\S]*?\\n    \\}'));
  failFast('funzione ' + name + ' non trovata', !!m);
  return m[0];
}
function pureBlock(begin, end) {
  const b = src.indexOf(begin);
  const e = src.indexOf(end);
  failFast('blocco ' + begin + ' non trovato', b >= 0 && e > b);
  return src.slice(b, e + end.length);
}
const zeros = (n, v = 0) => new Array(n).fill(v);
const CM = 0; // placeholder per evitare variabili non usate

// ============ 1. statistiche multi-punto provincia + badge neve + scheda 3g ============
{
  const ctx = {
    fmtNum: (v, d) => (v === null || v === undefined || !isFinite(v)) ? '--' : Number(v).toFixed(d).replace('.', ','),
    TDS_CAPE_THRESHOLD: 300,
    TDS_DAY_NAMES: ['Oggi', 'Domani', 'Dopodomani'],
    tdsState: { day0: '2026-12-28', days: [] },
    tdsSelectedDay: 0,
    tdsDayName: (i) => ['Oggi', 'Domani', 'Dopodomani'][i] || '',
    datasetState: { generatedAt: 'g1', day0: '2026-12-28' },
    selectedWeatherModel: 'dual_best_ecmwf',
    currentDay: 0,
    // 3 punti reali + 1 virtuale IDW nella stessa provincia
    provinceSamplePoints: [
      { index: 10, provinceIdx: 5, is_virtual: false },
      { index: 11, provinceIdx: 5, is_virtual: false },
      { index: 12, provinceIdx: 5, is_virtual: false },
      { index: 100001, provinceIdx: 5, is_virtual: true },
      { index: 20, provinceIdx: 6, is_virtual: false },
    ],
    rawPointStores: {},
  };
  const hA = {
    temperature_2m: zeros(72, 5), precipitation: zeros(72), precipitation_probability: zeros(72),
    weathercode: zeros(72, 3), windspeed_10m: zeros(72, 5), windgusts_10m: zeros(72, 10),
    cape: zeros(72), freezing_level_height: zeros(72, 1500),
    snowfall_water_equivalent: zeros(72),
  };
  hA.temperature_2m[14] = 20; hA.temperature_2m[5] = 5;
  const hB = {
    temperature_2m: zeros(72, 2), precipitation: zeros(72), precipitation_probability: zeros(72),
    weathercode: zeros(72, 71), windspeed_10m: zeros(72, 10), windgusts_10m: zeros(72, 20),
    cape: zeros(72), freezing_level_height: zeros(72, 0),
    snowfall_water_equivalent: zeros(72),
  };
  hB.temperature_2m[12] = 10; hB.temperature_2m[3] = 0; hB.precipitation[12] = 5; hB.snowfall_water_equivalent[12] = 1.5;
  const hC = {
    temperature_2m: zeros(72, 4), precipitation: zeros(72), precipitation_probability: zeros(72),
    weathercode: zeros(72, 3), windspeed_10m: zeros(72, 10), windgusts_10m: zeros(72, 30),
    cape: zeros(72), freezing_level_height: zeros(72, 800),
    snowfall_water_equivalent: zeros(72),
  };
  hC.temperature_2m[15] = 15; hC.temperature_2m[4] = 2; hC.precipitation[10] = 2;
  const hD = {
    temperature_2m: zeros(72, 3), precipitation: zeros(72), precipitation_probability: zeros(72),
    weathercode: zeros(72, 3), windspeed_10m: zeros(72, 10), windgusts_10m: zeros(72, 15),
    cape: zeros(72), freezing_level_height: zeros(72, 500),
    snowfall_water_equivalent: zeros(72),
  };
  hD.temperature_2m[13] = 12; hD.temperature_2m[2] = 1; hD.precipitation[9] = 1; hD.snowfall_water_equivalent[9] = 0.2;
  const stores = {
    10: { daily: { temperature_2m_max: [20], temperature_2m_min: [5], weathercode: [3] }, hourly: hA, elevation: 100 },
    11: { daily: { temperature_2m_max: [10], temperature_2m_min: [0], weathercode: [71] }, hourly: hB, elevation: 2000 },
    12: { daily: { temperature_2m_max: [15], temperature_2m_min: [2], weathercode: [3] }, hourly: hC, elevation: 500 },
    100001: { daily: { temperature_2m_max: [12], temperature_2m_min: [1], weathercode: [3] }, hourly: hD, elevation: 1500 },
  };
  ctx.slotStore = (slot, model) => model === 'best_match' ? stores[slot.index] : null;
  // payload/badge: il punto B (montagna, 1.5 mm SWE) da' badge snow L2; A da' snow_possible L1.
  ctx.buildSnowIcePayload = (st, day) => ({ marker: st.elevation, day: day });
  ctx.snowIceBadgeResultForAgg = (agg) => {
    if (!agg || !agg._zonePointAggs) return null;
    let best = { snow: 0, snow_possible: 0 };
    for (const p of agg._zonePointAggs) {
      const m = p.snowIcePayload && p.snowIcePayload.marker;
      if (m === 2000) best.snow = Math.max(best.snow, 2);
      if (m === 100) best.snow_possible = Math.max(best.snow_possible, 1);
    }
    return {
      badges: [
        best.snow ? { id: 'snow', level: best.snow, level_word: ['', 'Lieve', 'Moderato', 'Forte', 'Estremo'][best.snow], value_cm: 1.5, threshold: '5/15/30/50 cm/24 h' } : null,
        best.snow_possible ? { id: 'snow_possible', level: 1, level_word: 'Stima' } : null,
      ].filter(Boolean),
    };
  };
  const code = [
    'tdsFinite', 'tdsFmtTemp', 'tdsHour', 'tdsClock', 'tdsStats', 'tdsExtreme', 'tdsSum', 'tdsMean',
    'tdsRainBand', 'tdsBandText', 'tdsDayLabel', 'tdsPeriod', 'tdsBuildDay',
    'tdsPanelModel', 'provinceStoreForSlot', 'provincePointStoresFor', 'tdsStatSummary', 'provinceMultiPointDayStats',
    'tdsProvNLabel', 'tdsProvBadgeHtml', 'tdsProvExtremesText', 'tdsProvSnowText', 'tdsProvBlockHtml', 'tdsProvStatsFor',
    'tdsRainText', 'tdsMetricHtml', 'tdsDayHtml', 'tdsProbWord', 'tdsPhrase',
  ].map(grab).join('\n') + '\nvar _tdsProvDayCache = { key: "", map: {} };\n';
  vm.runInNewContext(code, ctx);
  const s = ctx.tdsStatSummary([3, null, 1, 9, NaN, 5]);
  ok('M1: tdsStatSummary min/max/media su valori finiti (1..9, media 4.5)',
    s.min === 1 && s.max === 9 && s.mean === 4.5 && s.n === 4, JSON.stringify(s));
  ok('M2: tdsStatSummary su lista vuota -> n/d senza inventare 0',
    JSON.stringify(ctx.tdsStatSummary([null, undefined, NaN])) === JSON.stringify({ min: null, max: null, mean: null, n: 0 }));
  const ps = ctx.provinceMultiPointDayStats(5, 0, 'best_match');
  ok('M3: multi-punto include 3 reali + 1 virtuale IDW (n=4, nReal=3, nVirtual=1)',
    ps && ps.n === 4 && ps.nReal === 3 && ps.nVirtual === 1, JSON.stringify(ps && { n: ps.n, r: ps.nReal, v: ps.nVirtual }));
  ok('M4: estremi/media Tmax = 10–20 (media 14,25), Tmin = 0–5 (media 2), pioggia 0–5 (media 2)',
    ps.tMax.min === 10 && ps.tMax.max === 20 && Math.abs(ps.tMax.mean - 14.25) < 1e-9 &&
    ps.tMin.min === 0 && ps.tMin.max === 5 && Math.abs(ps.tMin.mean - 2) < 1e-9 &&
    ps.precip.min === 0 && ps.precip.max === 5 && Math.abs(ps.precip.mean - 2) < 1e-9,
    JSON.stringify({ tMax: ps.tMax, tMin: ps.tMin, precip: ps.precip }));
  ok('M5: neve multi-punto: max 1,5 mm eq., 2 punti con SWE>0 (B 1.5 + virtuale 0.2)',
    ps.snow.max === 1.5 && ps.snow.positive === 2 && ps.snow.used === 4, JSON.stringify(ps.snow));
  ok('M6: badge neve da _zonePointAggs = massimo livello per pericolo (snow L2 + snow_possible L1)',
    ps.snowBadges.length === 2 && ps.snowBadges[0].id === 'snow' && ps.snowBadges[0].level === 2 &&
    ps.snowBadges[1].id === 'snow_possible', JSON.stringify(ps.snowBadges));
  ok('M7: cache per (provincia, giorno, modello, gen): stessa istanza al secondo acceso',
    ctx.provinceMultiPointDayStats(5, 0, 'best_match') === ps);
  ctx.datasetState.generatedAt = 'g2';
  ok('M8: nuovo generated_at invalida la cache (nuovo oggetto, stessi valori)',
    ctx.provinceMultiPointDayStats(5, 0, 'best_match') !== ps && ctx.provinceMultiPointDayStats(5, 0, 'best_match').snow.max === 1.5);
  // blocco UI provincia
  const block = ctx.tdsProvBlockHtml(ps);
  ok('M9: blocco provincia dichiara "Estremi su 4 punti" (senza IDW in scheda) e i valori; IDW resta nella nota metodologica',
    /Estremi su 4 punti:/.test(block) && !/IDW/.test(block) && /Tmax 10,0–20,0 °C \(media 14,3\)/.test(block) &&
    /Tmin 0,0–5,0 °C \(media 2,0\)/.test(block) && /pioggia 0,0–5,0 mm \(media 2,0\)/.test(block) &&
    /reali \+ virtuali IDW/.test(src), block.slice(0, 420));
  ok('M10: badge neve "Neve Moderato" + "neve su 4 punti: max 1,5 mm eq. (2 punti con SWE>0)" senza IDW in scheda',
    /Neve Moderato/.test(block) && /neve su 4 punti: max 1,5 mm eq\. \(2 punti con SWE>0\)/.test(block) && !/IDW/.test(block) &&
    /data-snow-positive="2"/.test(block) && /data-snow-level="2"/.test(block), block.slice(350, 800));
  // scheda giorno: punto selezionato (A) = 0 mm, ma la provincia ha neve altrove -> NON dice "Neve assente"
  const dayA = ctx.tdsBuildDay(hA, 0, '2026-12-28');
  ctx.tdsState = { day0: '2026-12-28', days: [dayA], provStats: [ps], provModel: 'best_match' };
  const html = ctx.tdsDayHtml(dayA, 0);
  ok('M11: scheda 3g: Neve (punto) = 0 mm (punto) e max provincia 1,5 mm su 4 punti (non "assente")',
    /Neve \(punto\)/.test(html) && /0 mm \(punto\)/.test(html) &&
    /punto selezionato · max provincia 1,5 mm su 4 punti/.test(html) && !/Neve<\/span><span class="tds-v">assente/.test(html),
    html.slice(0, 700));
  ok('M12: scheda 3g include blocco multi-punto con estremi e neve su 4 punti',
    /Estremi su 4 punti/.test(html) && /Neve \(tutti i punti\):/.test(html) && /Neve Moderato/.test(html));
  const phrase = ctx.tdsPhrase(dayA, 0);
  ok('M13: frase dichiara "punto selezionato — massima", "In provincia (4 punti)", estremi e neve su N punti (senza IDW)',
    /Oggi: punto selezionato — massima 20,0 °C alle 14:00, pioggia assente\./.test(phrase) &&
    /In provincia \(4 punti\): Tmax 10,0–20,0 °C, Tmin 0,0–5,0 °C, pioggia max 5,0 mm\./.test(phrase) &&
    /Neve su 4 punti: max 1,5 mm eq\. \(2 punti con SWE>0\)/.test(phrase) && !/IDW/.test(phrase), phrase.slice(-260));
  // provincia senza neve: la frase non aggiunge nulla di inventato
  ctx.provinceSamplePoints = [{ index: 10, provinceIdx: 5, is_virtual: false }];
  const psNoSnow = null; // nuova provincia 9 senza punti
  ok('M14: provincia senza punti -> null (nessun dato inventato)', ctx.provinceMultiPointDayStats(9, 0, 'best_match') === null);
  ok('M15: wiring reale: usa buildSnowIcePayload(st, day, "all", 0) e snowIceBadgeResultForAgg({_zonePointAggs})',
    /buildSnowIcePayload\(st, dayIdx, 'all', 0\)/.test(grab('provinceMultiPointDayStats')) &&
    /snowIceBadgeResultForAgg\(\{ _zonePointAggs: snowAggs \}\)/.test(grab('provinceMultiPointDayStats')) &&
    /_zonePointAggs/.test(grab('provinceMultiPointDayStats')));
}

// ============ 2. copertura ECMWF IFS dichiarata (dual / ecmwf) ============
{
  const MISSING = ['freezing_level_height', 'wind_speed_1000hPa', 'wind_direction_1000hPa', 'wind_speed_975hPa', 'wind_direction_975hPa',
    'wind_speed_950hPa', 'wind_direction_950hPa', 'wind_speed_925hPa', 'wind_direction_925hPa', 'wind_speed_900hPa', 'wind_direction_900hPa',
    'wind_speed_850hPa', 'wind_direction_850hPa', 'wind_speed_800hPa', 'wind_direction_800hPa', 'wind_speed_700hPa', 'wind_direction_700hPa',
    'wind_speed_600hPa', 'wind_direction_600hPa', 'wind_speed_500hPa', 'wind_direction_500hPa', 'temperature_850hPa', 'temperature_700hPa',
    'temperature_500hPa', 'relative_humidity_850hPa', 'relative_humidity_700hPa', 'dew_point_850hPa', 'dew_point_700hPa',
    'geopotential_height_850hPa', 'geopotential_height_700hPa', 'geopotential_height_500hPa', 'lifted_index', 'k_index'];
  const ctx = {
    selectedWeatherModel: 'dual_best_ecmwf',
    datasetState: { ecmwfCoverage: { fields_total: 51, fields_covered: 18, fields_full: 17, fields_partial: 1, fields_null: 33, null_pct: 65.2, missing_fields: MISSING } },
    fmtNum: (v, d) => Number(v).toFixed(d).replace('.', ','),
    TDS_CAPE_THRESHOLD: 300, TDS_DAY_NAMES: ['Oggi', 'Domani', 'Dopodomani'], tdsSelectedDay: 0,
    tdsState: { day0: '2026-12-28', days: [], provStats: [] },
  };
  vm.runInNewContext(grab('tdsPanelModel') + '\n' + grab('ecmwfCoverageDetailText') + '\n' + grab('tdsCoverageBoxText'), ctx);
  const detail = ctx.ecmwfCoverageDetailText(ctx.datasetState.ecmwfCoverage);
  ok('E1: dettaglio campi ECMWF mancanti dal payload: FL, 10 livelli vento, T/RH/dew/geo, lifted+K',
    /zero termico \(freezing_level_height\)/.test(detail) &&
    /vento su 10 livelli di pressione \(1000–500 hPa\)/.test(detail) &&
    /temperatura 850\/700\/500 hPa/.test(detail) && /umidità relativa 850\/700 hPa/.test(detail) &&
    /dew point 850\/700 hPa/.test(detail) && /geopotenziale 850\/700\/500 hPa/.test(detail) &&
    /lifted index e K index/.test(detail), detail);
  const tDual = ctx.tdsCoverageBoxText();
  ok('E2: dual dichiara 18/51 campi, 65,2% celle nulle, 33/51 vuoti, uso best_match e cosa manca',
    /ECMWF IFS: 18\/51 campi orari coperti/.test(tDual) && /65,2% celle nulle/.test(tDual) &&
    /33\/51 campi vuoti al 100%/.test(tDual) && /dettaglio dati usa best_match/.test(tDual) &&
    /non è un dato ECMWF/.test(tDual) && /zero termico/.test(tDual), tDual.slice(0, 360));
  ctx.selectedWeatherModel = 'ecmwf_ifs';
  const tEc = ctx.tdsCoverageBoxText();
  ok('E3: vista ECMWF dichiara Dati mostrati ecmwf_ifs + campi mancanti n/d senza fallback automatico',
    /Dati mostrati: ecmwf_ifs/.test(tEc) && /nessun fallback automatico/.test(tEc) && /Campi mancanti/.test(tEc) && /18\/51/.test(tEc), tEc.slice(0, 280));
  ctx.selectedWeatherModel = 'best_match';
  ok('E4: vista best_match non mostra il box ECMWF', ctx.tdsCoverageBoxText() === '');
  ctx.selectedWeatherModel = 'dual_best_ecmwf';
  ctx.datasetState.ecmwfCoverage = null;
  ok('E5: copertura non ancora misurata -> nessun numero inventato (box vuoto)', ctx.tdsCoverageBoxText() === '');
  // scheda ECMWF: zero termico n/d dichiara il motivo
  ctx.selectedWeatherModel = 'ecmwf_ifs';
  ctx.datasetState = { day0: '2026-12-28', generatedAt: 'g' };
  ctx.provinceSamplePoints = [];
  const h = {
    temperature_2m: zeros(24, 5), precipitation: zeros(24), precipitation_probability: zeros(24),
    weathercode: zeros(24, 3), windspeed_10m: zeros(24, 10), windgusts_10m: zeros(24, 20),
    cape: zeros(24, 100), freezing_level_height: zeros(24, null), snowfall_water_equivalent: zeros(24, 0),
  };
  h.freezing_level_height = new Array(24).fill(null);
  const dayCtx = {
    fmtNum: ctx.fmtNum, TDS_CAPE_THRESHOLD: 300, plain: true,
    tdsState: { day0: '2026-12-28', provStats: [] }, selectedWeatherModel: 'ecmwf_ifs',
    tdsSelectedDay: 0, tdsDayName: () => 'Oggi',
  };
  vm.runInNewContext([
    'tdsFinite', 'tdsFmtTemp', 'tdsHour', 'tdsClock', 'tdsStats', 'tdsExtreme', 'tdsSum', 'tdsMean',
    'tdsRainBand', 'tdsBandText', 'tdsDayLabel', 'tdsPeriod', 'tdsBuildDay', 'tdsPanelModel', 'tdsProvStatsFor',
    'tdsRainText', 'tdsMetricHtml', 'tdsDayHtml',
  ].map(grab).join('\n'), dayCtx);
  const day = dayCtx.tdsBuildDay(h, 0, '2026-12-28');
  const htmlEc = dayCtx.tdsDayHtml(day, 0);
  ok('E6: scheda ECMWF zero termico n/d dichiara "campo non coperto da ECMWF IFS"',
    /Zero termico<\/span><span class="tds-v">n\/d<\/span><span class="tds-d">n\/d: campo non coperto da ECMWF IFS/.test(htmlEc), htmlEc.slice(0, 500));
  ok('E7: markup e update meta presenti (#tds-ecmwf-cov e #tds-prov-legend dentro #tds-help chiuso di default, tdsUpdateProvinceMeta, nessuno stile ambra nel box ECMWF)',
    /<details class="legend-help tds-help" id="tds-help">/.test(src) &&
    /id="tds-ecmwf-cov"/.test(src) && /id="tds-prov-legend"/.test(src) &&
    /function tdsUpdateProvinceMeta\(\)/.test(src) && /tdsUpdateProvinceMeta\(\)/.test(src) &&
    !/#fde68a/.test(src.slice(src.indexOf('.tds-cov {'), src.indexOf('.tds-prov-legend {'))) &&
    !/#854d0e/.test(src.slice(src.indexOf('.tds-cov {'), src.indexOf('.tds-prov-legend {'))));
}

// ============ 3. Aree: etichette day0-aware, soglie condivise, dichiarazione ============
{
  const ctx = {
    ITALIA_DAY_NAMES_FALLBACK: ['Oggi', 'Domani', 'Dopodomani'],
    ITALIA_RISK_FALLBACK: { rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110], windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] } },
    ITALIA_AREA_RULES: { wetMm: 1, trendStableC: 1.5 },
    RISK_LEVEL_THRESHOLDS: { rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110], windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] } },
    riskThresholds: function () { return ctx.RISK_LEVEL_THRESHOLDS; },
  };
  vm.runInNewContext(pureBlock('//#pure# BEGIN dayMapping', '//#pure# END dayMapping') + '\n' +
    grab('italiaRiskThresholds') + '\n' + grab('riskElevBandName') + '\n' + grab('riskWindBandOf') + '\n' +
    grab('riskWindThresholdsFor') + '\n' + grab('italiaSynthDayLabel') + '\n' + grab('italiaGustText'), ctx);
  const now = new Date('2026-12-28T10:00:00Z'); // 28/12 11:00 Europe/Rome
  ok('A1: day0 == oggi -> Oggi / Domani / Dopodomani', ctx.italiaSynthDayLabel('2026-12-28', 0, now) === 'Oggi' &&
    ctx.italiaSynthDayLabel('2026-12-28', 1, now) === 'Domani' && ctx.italiaSynthDayLabel('2026-12-28', 2, now) === 'Dopodomani');
  ok('A2: day0 = ieri -> NON dice Oggi (giorno settimana, Dom per il 27/12/2026)',
    ctx.italiaSynthDayLabel('2026-12-27', 0, now) === 'Dom' && ctx.italiaSynthDayLabel('2026-12-27', 0, now) !== 'Oggi',
    ctx.italiaSynthDayLabel('2026-12-27', 0, now));
  ok('A3: day0 futuro (02/01/2027) -> giorno settimana Sab, non Oggi/Domani', ctx.italiaSynthDayLabel('2027-01-02', 0, now) === 'Sab');
  ok('A4: day0 mancante -> fallback dichiarato Oggi/Domani/Dopodomani', ctx.italiaSynthDayLabel('', 1, now) === 'Domani');
  ok('A5: buildItaliaSynthesis usa italiaSynthDayLabel(day0, d) e non ITALIA_SYNTH_DAY_LABELS hardcoded',
    /label: italiaSynthDayLabel\(day0, d\),/.test(src) && !/ITALIA_SYNTH_DAY_LABELS/.test(src) && !/var ITALIA_SYNTH_DAY_LABELS/.test(src));
  ok('A6: italiaRiskThresholds restituisce la STESSA tabella RISK_LEVEL_THRESHOLDS (non copia)',
    ctx.italiaRiskThresholds() === ctx.RISK_LEVEL_THRESHOLDS &&
    JSON.stringify(ctx.italiaRiskThresholds().rainDaily) === JSON.stringify([20, 50, 90, 130]));
  ok('A7: fallback locale identico se il modulo manca (stessi numeri condivisi)',
    JSON.stringify(ctx.ITALIA_RISK_FALLBACK.rainDaily) === JSON.stringify([20, 50, 90, 130]) &&
    JSON.stringify(ctx.ITALIA_RISK_FALLBACK.windByBand.pianura) === JSON.stringify([40, 60, 80, 100]) &&
    JSON.stringify(ctx.ITALIA_RISK_FALLBACK.windByBand.collina) === JSON.stringify([40, 60, 80, 100]) &&
    JSON.stringify(ctx.ITALIA_RISK_FALLBACK.windByBand.montagna) === JSON.stringify([40, 60, 80, 100]));
  ok('A8: raffiche UNIFORMI (soglie strette > 40/60/80/100): 45->lieve, 65->moderato, 85->forte, 105->estremo',
    ctx.italiaGustText(45, 100) === 'lieve' && ctx.italiaGustText(65, 100) === 'moderato' &&
    ctx.italiaGustText(85, 100) === 'forte' && ctx.italiaGustText(105, 100) === 'estremo', JSON.stringify([ctx.italiaGustText(45, 100), ctx.italiaGustText(105, 100)]));
  ok('A9: stessa scala in montagna (>800 m): 85 km/h = forte (soglia 80), 105 = estremo, 70 = moderato, 45 = lieve (1.3.2.16 soglie uniformi)',
    ctx.italiaGustText(85, 1500) === 'forte' && ctx.italiaGustText(105, 1500) === 'estremo' &&
    ctx.italiaGustText(70, 1500) === 'moderato' && ctx.italiaGustText(45, 1500) === 'lieve' &&
    ctx.italiaGustText(117, 2295) === 'estremo' && ctx.italiaGustText(97.2, 2295) === 'forte');
  ok('A10: collina 300-800 m: stessa scala uniforme, 65->moderato, 70->moderato, 85->forte, 45->lieve',
    ctx.italiaGustText(65, 500) === 'moderato' && ctx.italiaGustText(70, 500) === 'moderato' &&
    ctx.italiaGustText(85, 500) === 'forte' && ctx.italiaGustText(45, 500) === 'lieve');
  // wkPunteMm / wkAreaPhrases usano la tabella condivisa (20/50/90/130, 60 km/h pianura)
  const ctx2 = Object.assign({
    wkDate(iso) { const t = Date.parse(String(iso) + 'T00:00:00Z'); return isFinite(t) ? new Date(t) : null; },
    wkDow(iso, long) { const d = new Date(iso + 'T00:00:00Z'); return (long ? ['domenica', 'lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato'] : ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'])[d.getUTCDay()]; },
    WK_DOW: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'],
    ITALIA_AREAS: [{ name: 'Nord', regions: { 'Lombardia': 1 } }],
    regionsData: [{ sigla: 'MI', region: 'Lombardia' }],
    wkRecords(row) { return row[1]; },
    italiaPercentile(arr, p) { const a = arr.slice().sort((x, y) => x - y); const i = Math.min(a.length - 1, Math.max(0, Math.floor((a.length - 1) * p))); return a.length ? a[i] : null; },
    italiaFmtRange(a, b, u, d) { return a === null ? 'n/d' : Number(a).toFixed(d) + '–' + Number(b).toFixed(d) + u; },
  }, ctx);
  vm.runInNewContext(grab('italiaRiskThresholds') + '\n' + grab('wkRunLabel') + '\n' + grab('wkPunteMm') + '\n' + grab('wkAreaPhrases') + '\n' + grab('wkGustCoverageNote'), ctx2);
  ok('A11: wkPunteMm usa le soglie condivise 20/50/90/130 (>) con etichetta "punte locali": 25->20, 55->50, 95->90, 140->130, 18->nessuna',
    ctx2.wkPunteMm(25, 5) === 'punte locali oltre 20 mm' && ctx2.wkPunteMm(55, 10) === 'punte locali oltre 50 mm' &&
    ctx2.wkPunteMm(95, 20) === 'punte locali oltre 90 mm' && ctx2.wkPunteMm(140, 30) === 'punte locali oltre 130 mm' &&
    ctx2.wkPunteMm(18, 2) === '', JSON.stringify([ctx2.wkPunteMm(25, 5), ctx2.wkPunteMm(140, 30)]));
  const recGust = (g) => ({ tmax: 10, tmin: 5, prcp: 0, pprob: 40, wind: 15, code: 3, gust: g });
  const mkRecs = (gusts) => gusts.map((g) => ({ tmax: 10, tmin: 5, prcp: 0, pprob: 40, wind: 15, code: 3, gust: g }));
  const out55 = ctx2.wkAreaPhrases({ days: ['2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03'],
    provinces: [['MI', mkRecs([55, 55, 0, 0, 0, 0, 0])]] });
  ok('A12: wkAreaPhrases: 55 km/h NON supera la soglia condivisa pianura 60 (prima con 52.9 era "Raffiche tese")',
    !/Raffiche tese/.test(out55[0].text), out55[0].text.slice(0, 160));
  const out61 = ctx2.wkAreaPhrases({ days: ['2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03'],
    provinces: [['MI', mkRecs([61, 61, 0, 0, 0, 0, 0])]] });
  ok('A13: wkAreaPhrases: 61 km/h supera 60 -> "Raffiche tese (≥60 km/h)" SENZA nota copertura per-area',
    /Raffiche tese \(≥60 km\/h\)/.test(out61[0].text) && !/raffiche disponibili/.test(out61[0].text), out61[0].text.slice(0, 220));
  const gnote = ctx2.wkGustCoverageNote({ days: ['2026-12-29','2026-12-30','2026-12-31','2027-01-01','2027-01-02','2027-01-03','2027-01-04'],
    provinces: [['MI', [recGust(61), recGust(61), recGust(61), recGust(0), recGust(0), recGust(0), recGust(0)]]] });
  // recGust(0) imposta gust=0 (numero finito): per il test copertura servono giorni SENZA gust
  const mkGust = (g) => { const o = { tmax: 10, tmin: 5, prcp: 0, pprob: 40, wind: 15, code: 3 }; if (g !== undefined) o.gust = g; return o; };
  const gnote2 = ctx2.wkGustCoverageNote({ days: ['2026-12-29','2026-12-30','2026-12-31','2027-01-01','2027-01-02','2027-01-03','2027-01-04'],
    provinces: [['MI', [mkGust(61), mkGust(61), mkGust(61), mkGust(), mkGust(), mkGust(), mkGust()]]] });
  ok('A13b: nota raffiche GLOBALE unica: "Raffiche disponibili solo mar–gio (giorni 4-7 senza dato)."',
    gnote2 === 'Raffiche disponibili solo mar–gio (giorni 4-7 senza dato).' && gnote === '', JSON.stringify({ gnote, gnote2 }));
  const recsPeak = [mkGust(50), mkGust(50), mkGust(50), mkGust(50), mkGust(50), mkGust(50), mkGust(50)].map((r, i) => Object.assign(r, { prcp: i === 0 ? 4 : (i === 1 ? 4 : 0), tmax: 10, code: i === 0 ? 95 : 3 }));
  const outPeak = ctx2.wkAreaPhrases({ days: ['2026-12-29','2026-12-30','2026-12-31','2027-01-01','2027-01-02','2027-01-03','2027-01-04'], provinces: [['MI', recsPeak], ['MI', recsPeak]] });
  ok('A13c: forma 7 giorni "Martedì rovesci e temporali: cumulati 4–4 mm" (en-dash, niente "Picco X: ... punte Y")',
    /Martedì rovesci e temporali: cumulati 4–4 mm\./.test(outPeak[0].text) && !/Picco /.test(outPeak[0].text) && !/pausa /.test(outPeak[0].text), outPeak[0].text.slice(0, 220));
  ok('A14: costanti Aree vecchie rimosse (14.5/39.3/28.6/52.9/94.1 non piu\' globali separate)',
    !/ITALIA_RAIN_DIFFUSE_MM|ITALIA_RAIN_INTENSE_MM|ITALIA_RAIN_WET_MM|ITALIA_GUST_WEAK_KMH|ITALIA_GUST_MODERATE_KMH|ITALIA_GUST_STRONG_KMH/.test(src));
  const _ls = src.split('\n'); let _cs = -1, _ce = -1;
  for (let _i = 0; _i < _ls.length; _i++) {
    if (_ls[_i].includes('const APP_CHANGELOG = [')) { _cs = _i; continue; }
    if (_cs >= 0 && /^\s*\];\s*$/.test(_ls[_i])) { _ce = _i; break; }
  }
  const activeSrc = _ls.slice(0, _cs).concat(_ls.slice(_ce + 1)).join('\n');
  ok('A15 (1.3.2.35): markup Aree dichiara macro-aree amministrative non pesate + title con estremi su tutti i punti dell\'area; #italia-synth-disclaimer rimosso (markup/runtime/CSS); zero "soglia Lieve/Moderato/Forte/Estremo" (codice attivo) e zero riferimento morto #italia-synth-sentence',
    !/italia-synth-disclaimer/.test(activeSrc) && !/is-disclaimer/.test(activeSrc) && !/nonWeightedNote/.test(activeSrc) && !/non meteo-climatiche e non pesate/.test(activeSrc) &&
    /macro-aree amministrative \(non pesate\)/.test(activeSrc) &&
    /badge\.textContent = '6 macro-aree amministrative \(non pesate\)/.test(activeSrc) &&
    /RISK_LEVEL_THRESHOLDS/.test(activeSrc) && /Soglie uniche condivise con la mappa rischi/.test(activeSrc) &&
    /estremi su tutti i punti dell/.test(activeSrc) && /non del punto selezionato nella scheda 7 giorni/.test(activeSrc) &&
    !/soglia Lieve|soglia Moderato|soglia Forte|soglia Estremo/.test(activeSrc) &&
    !/id="italia-synth-sentence"/.test(activeSrc) && !/getElementById\('italia-synth-sentence'\)/.test(activeSrc) && !/function renderItaliaSentence/.test(activeSrc));
  ok('A16: nessun residuo soglie Aree storiche nel titolo markup (14,5 / 39,3 / 28,6 / 52,9 / 94,1)',
    !/14,5|39,3|28,6|52,9|94,1/.test(src.slice(src.indexOf('<div class="italia-synth"'), src.indexOf('<div class="is-cols" id="italia-synth-cols">'))));
}

// ============ 4. grafico/striscia oraria da adesso ============
{
  const ctx = { Intl: Intl };
  vm.runInNewContext(pureBlock('//#pure# BEGIN dayMapping', '//#pure# END dayMapping') + '\n' + [
    'proRomeNowParts', 'proHourlyLen', 'proHourlyNowIndex', 'proHourlyDateKey', 'proHourlyDateLabel',
    'proHourlyIntervalLabel', 'proHourlyWindowFor', 'proHourlyChartLabels', 'proFmtNum', 'proHourlyStripBuild',
  ].map(grab).join('\n'), ctx);
  const now = new Date('2026-12-28T10:30:00Z'); // 11:30 Europe/Rome (CET)
  const np = ctx.proRomeNowParts(now);
  ok('H1: proRomeNowParts converte in Europe/Rome (28/12 11:30), non ora locale/UTC',
    np.date === '2026-12-28' && np.hour === 11 && np.minute === 30 && np.hourLabel === '11:30', JSON.stringify(np));
  ok('H2: indice ora corrente nel dataset day0 28/12 len72 = 11', ctx.proHourlyNowIndex('2026-12-28', 72, now) === 11);
  let w = ctx.proHourlyWindowFor('2026-12-28', 72, 0, 24, now);
  ok('H3: giorno 0, 24h -> da adesso: prima finestra aperta idx 12 (11-12), 24 ore, anchor now, nowIdx=11',
    w.start === 12 && w.end === 36 && w.indices.length === 24 && w.anchor === 'now' && w.nowIdx === 11 && !w.truncated,
    JSON.stringify({ s: w.start, e: w.end, a: w.anchor, t: w.truncated }));
  w = ctx.proHourlyWindowFor('2026-12-28', 72, 0, 48, now);
  ok('H4: giorno 0, 48h -> start=12, end=60, 48 ore (attraversa la mezzanotte)', w.start === 12 && w.end === 60 && w.indices.length === 48 && w.anchor === 'now');
  w = ctx.proHourlyWindowFor('2026-12-28', 72, 0, 72, now);
  ok('H5: giorno 0, 72h -> troncata a fine serie: 60 ore reali (12..71), truncated=true, nessuna ora inventata',
    w.start === 12 && w.end === 72 && w.indices.length === 60 && w.truncated === true, JSON.stringify({ s: w.start, e: w.end, n: w.indices.length, tr: w.truncated }));
  w = ctx.proHourlyWindowFor('2026-12-28', 72, 1, 24, now);
  ok('H6: giorno 1 (Domani) -> parte da 00:00 (start=24), anchor day, nessuna riga adesso', w.start === 24 && w.end === 48 && w.anchor === 'day' && w.indices.length === 24);
  w = ctx.proHourlyWindowFor('2026-12-28', 72, 2, 24, now);
  ok('H7: giorno 2 (Dopodomani) -> start=48, 24 ore fino a 72', w.start === 48 && w.end === 72 && w.anchor === 'day' && w.indices.length === 24);
  w = ctx.proHourlyWindowFor('2026-12-27', 72, 0, 24, now);
  ok('H8: dataset vecchio (day0=ieri): giorno 0 non e\' oggi -> anchor day start=0; giorno 1 (oggi) -> anchor now idx=36 (prima finestra aperta)',
    w.start === 0 && w.anchor === 'day' && ctx.proHourlyWindowFor('2026-12-27', 72, 1, 24, now).start === 36 &&
    ctx.proHourlyWindowFor('2026-12-27', 72, 1, 24, now).anchor === 'now');
  const labels = ctx.proHourlyChartLabels('2026-12-28', 11, 15);
  ok('H9: etichette grafico: prima ora "28/12 11:00", mezzanotte "29/12 00:00", poi "01:00"',
    labels[0] === '28/12 11:00' && labels[13] === '29/12 00:00' && labels[14] === '01:00', JSON.stringify(labels.slice(12, 15)));
  // fixture oraria: T = indice, pioggia = 0.1*indice, prob = indice, vento = indice
  const hourly = {
    temperature_2m: Array.from({ length: 72 }, (_, i) => i),
    precipitation: Array.from({ length: 72 }, (_, i) => Math.round(i * 0.1 * 10) / 10),
    precipitation_probability: Array.from({ length: 72 }, (_, i) => i % 100),
    windspeed_10m: Array.from({ length: 72 }, () => 12),
  };
  let sb = ctx.proHourlyStripBuild(hourly, '2026-12-28', 0, 24, now);
  ok('H10: striscia giorno 0 24h: 24 celle, prima cella is-now idx 12 con tag adesso, data 28/12, intervallo pioggia 11-12',
    sb.cells === 24 && /hourly-cell is-now" data-hour-idx="12"/.test(sb.html) && /<span class="now-tag">adesso<\/span>/.test(sb.html) &&
    /hourly-date">28\/12</.test(sb.html) && /hourly-hh">11\u201312</.test(sb.html) && !/hourly-cell is-now" data-hour-idx="11"/.test(sb.html), sb.html.slice(0, 300));
  ok('H11: cambio data gg/mm dentro la finestra: 29/12 all indice 24 (intervallo 23-24) e 00-01 all indice 25',
    /hourly-date">29\/12</.test(sb.html) && /hourly-date">28\/12</.test(sb.html) &&
    /data-hour-idx="24"[^>]*>[\s\S]*?hourly-hh">23\u201324/.test(sb.html) && /data-hour-idx="25"[^>]*>[\s\S]*?hourly-hh">00\u201301/.test(sb.html));
  ok('H12: caption Da adesso 11:30 con intervallo H-1->H e T/vento all ora di fine, 24 ore', sb.caption === 'Da adesso (11:30 Europe/Roma) \u00B7 pioggia per intervallo H\u22121\u2192H, T/vento all\'ora di fine \u00B7 24 ore', sb.caption);
  sb = ctx.proHourlyStripBuild(hourly, '2026-12-28', 0, 72, now);
  ok('H13: 72h troncata: 60 celle e caption dichiara fine serie (72 h totali)', sb.cells === 60 && /fine serie \(72 h totali\)/.test(sb.caption), sb.caption);
  sb = ctx.proHourlyStripBuild(hourly, '2026-12-28', 1, 24, now);
  ok('H14: striscia giorno 1: 24 celle da idx 24 (29/12, intervallo 23-24), nessuna cella is-now, caption H-1->H',
    sb.cells === 24 && !/is-now/.test(sb.html) && /hourly-date">29\/12</.test(sb.html) && /hourly-hh">23\u201324</.test(sb.html) &&
    sb.caption === 'Giorno selezionato 29/12 \u00B7 pioggia per intervallo H\u22121\u2192H \u00B7 24 ore', sb.caption);
  sb = ctx.proHourlyStripBuild(hourly, '2026-12-28', 2, 24, now);
  ok('H15: striscia giorno 2: 24 celle da idx 48 (30/12, intervallo 23-24), caption intervallo H-1->H',
    sb.cells === 24 && /hourly-date">30\/12</.test(sb.html) && /hourly-hh">23\u201324</.test(sb.html) && sb.caption === 'Giorno selezionato 30/12 \u00B7 pioggia per intervallo H\u22121\u2192H \u00B7 24 ore', sb.caption);
  ok('H16: markup: pulsanti 24/48/72h, striscia #hourly-strip, caption, canvas; default 24h attivo',
    /id="hourly-win-24"[^>]*data-hours="24"[^>]*aria-pressed="true"/.test(src) && /id="hourly-win-48"[^>]*data-hours="48"/.test(src) &&
    /id="hourly-win-72"[^>]*data-hours="72"/.test(src) && /id="hourly-strip-caption"/.test(src) &&
    /id="hourly-strip-scroll"/.test(src) && /<div class="hourly-strip" id="hourly-strip"><\/div>/.test(src) &&
    /<canvas id="hourlyChart"><\/canvas>/.test(src));
  ok('H17: wiring: updateChart usa applyChartWindow (finestra da adesso), non piu\' slice(currentDay*24, +24) fisso; auto-scroll e setHourlyWindow presenti',
    /function applyChartWindow\(/.test(src) && /proHourlyWindowFor\(day0, len, cd, proHourlyWindowHours, new Date\(\)\)/.test(src) &&
    /function scrollHourlyStripToNow\(/.test(src) && /function setHourlyWindow\(/.test(src) &&
    !/const start = currentDay \* 24;/.test(grab('updateChart')) && !/var st = currentDay \* 24;/.test(grab('buildChart')));
}

// ============ 5. weekly: gust n.d. e ET0 n.d. ============
{
  const ctx = {
    WK_DOW: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'],
    wkDate(iso) { const t = Date.parse(String(iso) + 'T00:00:00Z'); return isFinite(t) ? new Date(t) : null; },
    wkNum(v, d) { return Number(v).toFixed(d).replace('.', ','); },
  };
  vm.runInNewContext(grab('wkDow') + '\n' + grab('wkShortDate') + '\n' + grab('wkSeriesCells'), ctx);
  const recs = [
    { code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 100, wind: 30.7, gust: 65.9 },
    { code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 10, wind: 12 },
    { code: 3, tmax: 14, tmin: 8, prcp: 1.5, pprob: 40, wind: 8, gust: 25, et0: 2.345 },
  ];
  const html = ctx.wkSeriesCells(recs, ['2026-12-28', '2026-12-31', '2027-01-01']);
  ok('W1: 3 celle; giorno 0 raffica 66 km/h presente, ET0 n.d. visibile',
    (html.match(/class="wk-day"/g) || []).length === 3 && /raffica 66 km\/h/.test(html) &&
    /<div class="wk-g">raffica 66 km\/h<\/div>/.test(html) && /<div class="wk-et0 wk-nd">et0 n\.d\.<\/div>/.test(html), html.slice(0, 350));
  ok('W2: giorno 4-7 gust assente -> "raffica n.d." (classe wk-nd) e title "raffica (gust) n.d.", mai 0 inventato',
    /<div class="wk-g wk-nd">raffica n\.d\.<\/div>/.test(html) && /raffica \(gust\) n\.d\./.test(html) && !/raffica 0/.test(html));
  ok('W3: giorno con ET0 presente -> "et0 2,35 mm" senza classe nd (nessun valore forzato a n.d.)',
    /<div class="wk-et0">et0 2,35 mm<\/div>/.test(html) && !/et0 0,00/.test(html));
  ok('W4: title dichiara ET0 n.d. "non disponibile nel dataset a punti" per i giorni senza ET0',
    /ET0 n\.d\. \(non disponibile nel dataset a punti\)/.test(html));
  ok('W5: markup/nota weekly: #wk-nd-note presente e weeklyRender la popola con gust gg 4-7 ed ET0',
    /id="wk-nd-note"/.test(src) && /raffica \(gust\) n\.d\. nei giorni 4-7/.test(src) && /et0 n\.d\. in tutti i giorni/.test(src));
}

// ============ 6. residui P0 (fallback icona, summary giorno, zona) restano ============
{
  const ctx = { fmtNum: (v, d) => Number(v).toFixed(d).replace('.', ','), TDS_CAPE_THRESHOLD: 300 };
  vm.runInNewContext(grab('computeDailyWeathercode') + '\n' + grab('tdsFinite') + '\n' + grab('tdsFmtTemp') + '\n' + grab('tdsHour') + '\n' + grab('tdsClock') +
    '\n' + grab('tdsStats') + '\n' + grab('tdsExtreme') + '\n' + grab('tdsSum') + '\n' + grab('tdsMean') + '\n' + grab('tdsRainBand') + '\n' + grab('tdsBandText') +
    '\n' + grab('tdsDayLabel') + '\n' + grab('tdsPeriod') + '\n' + grab('tdsBuildDay'), ctx);
  const codes = Array.from({ length: 24 }, (_, i) => i < 12 ? 3 : (i < 18 ? 71 : 2));
  ok('R1: computeDailyWeathercode invariato: moda oraria 24h senza h.time (3)',
    ctx.computeDailyWeathercode({ daily: { weathercode: [71] }, hourly: { weathercode: codes } }, 0) === 3);
  ok('R2: computeDailyWeathercode fallback daily solo senza serie oraria',
    ctx.computeDailyWeathercode({ daily: { weathercode: [45, 48] }, hourly: {} }, 1) === 48);
  ok('R3: fcUpdateSummary segue tdsSelectedDay e dichiara il giorno (P0 invariato)',
    /tdsSelectedDay/.test(grab('fcUpdateSummary')) && /Sintesi/.test(grab('fcUpdateSummary')));
  ok('R4: zona -> dettaglio 3g/7g aggiornato in updateUI (P0 invariato)',
    /updateZonePanel\(selectedZoneIndex\);[\s\S]*?renderThreeDaySummary\(weatherStore\[selectedIndex\]\)/.test(src.slice(src.indexOf('function updateUI()'), src.indexOf('var _zoneMetaEl', src.indexOf('function updateUI()')))));
  ok('R5: fcSummaryCityDetail usa tdsBandText H-1..H per la fascia pioggia',
    /fascia pioggia ' \+ tdsBandText\(day\.precip\.band\)/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
