#!/usr/bin/env node
// TEST 1.3.2.11 (BUILD 274) — LOGICA PREVISIONI P0.
// Contratti verificati (senza rete, fixture locali):
//  - icona giornaliera: computeDailyWeathercode = moda 24h delle serie orarie
//    (weathercode/weather_code), a parita' vince la PRIMA occorrenza (come
//    weekly.json / build_weekly._window_mode_int), senza richiedere h.time;
//    fallback dichiarato sulla daily solo se l'orario manca;
//  - temperatura: pannello e scheda 3g usano la stessa serie oraria (tdsBuildDay);
//  - fascia pioggia: ora precedente Open-Meteo H-1..H (run 18..21 -> 17..21;
//    run che parte da 00:00 -> 23:00 del giorno prima..);
//  - probabilita': etichetta "prob. oraria max X% (HH:00)" + nota 0 mm/prob alta;
//  - "Notte" = 00-06 dello stesso giorno (Dopodomani compreso, fascia funzionante);
//  - weeklyEnsureLoaded: rifetch con ?v=<gen> e cache no-store quando il dataset
//    cambia, retry dopo errore, ri-allineamento;
//  - celle 7g: prob/vento/raffica visibili (raffica n.d. se gust assente);
//  - summary: segue tdsSelectedDay (giorno cliccato) e dichiara il giorno;
//  - selezione zona: aggiorna #forecast-details (provincia di riferimento
//    dichiarata in #tds-source-note) e seleziona il giorno mappa.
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
function grabVars(re) {
  const m = src.match(re);
  failFast('var non trovata: ' + re, !!m);
  return m[0];
}
function pureBlock(begin, end) {
  const b = src.indexOf(begin);
  const e = src.indexOf(end);
  failFast('blocco ' + begin + ' non trovato', b >= 0 && e > b);
  return src.slice(b, e + end.length);
}
const zeros = (n, v = 0) => new Array(n).fill(v);

// ============ 1. computeDailyWeathercode: moda oraria 24h (prima occorrenza) ============
{
  const ctx = {};
  vm.runInNewContext(grab('computeDailyWeathercode'), ctx);
  const F = ctx.computeDailyWeathercode;
  // BZ del report: daily 71 (neve debole) ma la serie oraria delle 24 h ha moda 3 (coperto)
  const codes = [];
  for (let i = 0; i < 24; i++) codes.push(i < 12 ? 3 : (i < 18 ? 71 : 2));
  const data = { daily: { weathercode: [71, 61, 45] }, hourly: { weathercode: codes } };
  ok('D1: 24h con moda 3 e daily 71 -> 3 (niente fallback daily, nessun h.time richiesto)',
    F(data, 0) === 3, String(F(data, 0)));
  ok('D2: nessun uso di h.time nella funzione/guardia', !/\.time\b/.test(grab('computeDailyWeathercode')));
  // a parita' di conteggio vince la PRIMA occorrenza
  const tieA = []; for (let i = 0; i < 12; i++) tieA.push(2, 3);
  const tieB = []; for (let i = 0; i < 12; i++) tieB.push(3, 2);
  ok('D3: parita 12-12 [2,3...] -> 2 (prima occorrenza)', F({ daily: { weathercode: [9] }, hourly: { weathercode: tieA } }, 0) === 2);
  ok('D4: parita 12-12 [3,2...] -> 3 (prima occorrenza)', F({ daily: { weathercode: [9] }, hourly: { weathercode: tieB } }, 0) === 3);
  ok('D5: stessa regola a 3 codici (moda unica vince)', F({ daily: { weathercode: [9] }, hourly: { weathercode: [1, 2, 2, 3, 3, 1, 1] } }, 0) === 1);
  ok('D6: indice giorno 1 usa le ore 24..47', F({ daily: { weathercode: [9, 9] }, hourly: { weathercode: zeros(24, 3).concat(zeros(24, 61)) } }, 1) === 61);
  ok('D7: alias weather_code (serie oraria) supportato', F({ daily: {}, hourly: { weather_code: zeros(24, 45) } }, 0) === 45);
  ok('D8: null/non numerici ignorati nella moda', F({ daily: {}, hourly: { weathercode: [null, 61, 61, null, 61, 3] } }, 0) === 61);
  ok('D9: senza serie oraria -> fallback daily.weathercode[d]', F({ daily: { weathercode: [45, 48] }, hourly: {} }, 1) === 48);
  ok('D10: senza nulla -> 0 (mai undefined)', F({ daily: {}, hourly: null }, 0) === 0);
  ok('D11: daily.weather_code alias fallback', F({ daily: { weather_code: [71] }, hourly: null }, 0) === 71);
}

// ============ 2. tdsRainBand H-1..H, tdsBuildDay, etichette prob/oraria ============
{
  const ctx = {
    TDS_CAPE_THRESHOLD: 300,
    TDS_DAY_NAMES: ['Oggi', 'Domani', 'Dopodomani'],
    tdsSelectedDay: 0,
    tdsDayName: () => 'Oggi',
    tdsState: { day0: '2026-12-28', days: [] },
    fmtNum: (v, d) => (v === null || v === undefined || !isFinite(v)) ? '--' : Number(v).toFixed(d).replace('.', ','),
  };
  const code = [
    'tdsFinite', 'tdsFmtTemp', 'tdsHour', 'tdsClock', 'tdsStats', 'tdsExtreme', 'tdsSum', 'tdsMean',
    'tdsRainBand', 'tdsBandText', 'tdsDayLabel', 'tdsPeriod', 'tdsBuildDay', 'tdsRainText', 'tdsMetricHtml', 'tdsDayHtml', 'tdsProbWord', 'tdsPhrase',
  ].map(grab).join('\n');
  vm.runInNewContext(code, ctx);
  const mkArr = () => zeros(72);
  let arr = mkArr();
  arr[18] = 0.5; arr[19] = 0.7; arr[20] = 0.6; arr[21] = 0.2;
  let b = ctx.tdsRainBand(arr, 0, 24);
  ok('R1: run etichette 18..21 = ora precedente -> dalle 17:00 alle 21:00',
    b && b.from === 17 && b.to === 21 && b.fromPrevDay === false && b.hours === 4 && Math.abs(b.total - 2.0) < 1e-9,
    JSON.stringify(b));
  ok('R2: tdsBandText -> "dalle 17:00 alle 21:00"', ctx.tdsBandText(b) === 'dalle 17:00 alle 21:00', ctx.tdsBandText(b));
  arr = mkArr(); arr[9] = 1.2;
  b = ctx.tdsRainBand(arr, 0, 24);
  ok('R3: singola ora etichetta 09:00 -> 08:00-09:00', b.from === 8 && b.to === 9, JSON.stringify(b));
  arr = mkArr(); arr[0] = 0.4;
  b = ctx.tdsRainBand(arr, 0, 24);
  ok('R4: etichetta 00:00 -> 23:00 del giorno prima .. 24:00 (fromPrevDay)',
    b.from === 23 && b.to === 24 && b.fromPrevDay === true, JSON.stringify(b));
  ok('R5: testo run a cavallo mezzanotte', ctx.tdsBandText(b) === 'dalle 23:00 del giorno prima alle 24:00', ctx.tdsBandText(b));
  arr = mkArr(); arr[0] = 0.4; arr[1] = 0.3; arr[2] = 0.2;
  b = ctx.tdsRainBand(arr, 0, 24);
  ok('R6: etichette 00..02 -> 23:00 del giorno prima .. 02:00', b.from === 23 && b.to === 2 && b.fromPrevDay === true, JSON.stringify(b));
  arr = mkArr(); arr[22] = 0.3; arr[23] = 0.4;
  b = ctx.tdsRainBand(arr, 0, 24);
  ok('R7: etichette 22,23 -> 21:00-23:00 (fine = ultima etichetta, non +1)', b.from === 21 && b.to === 23, JSON.stringify(b));
  arr = mkArr(); arr[2] = 0.2; arr[3] = 0.2; arr[10] = 1.0; arr[11] = 1.0; arr[12] = 0.9;
  b = ctx.tdsRainBand(arr, 0, 24);
  ok('R8: vince il run con somma maggiore; extra ore contate', b.from === 9 && b.to === 12 && b.extra === 2 && b.wetHours === 5, JSON.stringify(b));
  arr = mkArr(); arr[5] = 0.1; arr[6] = 0.11;
  b = ctx.tdsRainBand(arr, 0, 24);
  ok('R9: soglia >0.1 (0.1 escluso, 0.11 incluso)', b && b.from === 5 && b.to === 6, JSON.stringify(b));
  ok('R10: nessuna pioggia -> null', ctx.tdsRainBand(mkArr(), 0, 24) === null);

  const h = {
    temperature_2m: zeros(72, 5),
    precipitation: mkArr(),
    precipitation_probability: zeros(72, 10),
    weathercode: zeros(72, 3),
    windspeed_10m: zeros(72, 10),
    windgusts_10m: zeros(72, 20),
    cape: zeros(72, 0),
    freezing_level_height: zeros(72, 1500),
    snowfall_water_equivalent: zeros(72, 0),
  };
  h.temperature_2m[14] = 12.3; h.temperature_2m[5] = 1.1;
  h.precipitation[18] = 1.2; h.precipitation[19] = 2.0; h.precipitation[20] = 0.5; h.precipitation[21] = 0.4;
  h.precipitation_probability[18] = 80; h.precipitation_probability[3] = 20;
  const day = ctx.tdsBuildDay(h, 0, '2026-12-28');
  ok('B1: tdsBuildDay max/min orari (12,3 alle 14; 1,1 alle 05)',
    day.tMax.v === 12.3 && day.tMax.hour === 14 && day.tMin.v === 1.1 && day.tMin.hour === 5, JSON.stringify([day.tMax, day.tMin]));
  ok('B2: probMax = max orario con ora del picco (80 alle 18)',
    day.precip.probMax && day.precip.probMax.v === 80 && day.precip.probMax.hour === 18, JSON.stringify(day.precip.probMax));
  ok('B3: band = 17:00-21:00 (H-1..H)', day.precip.band && day.precip.band.from === 17 && day.precip.band.to === 21);
  const html = ctx.tdsDayHtml(day, 0);
  ok('B4: scheda 3g mostra "prob. oraria max 80% (18:00)" e fascia 17-21',
    /prob\. oraria max 80% \(18:00\)/.test(html) && /dalle 17:00 alle 21:00/.test(html) && !/prob\. max /.test(html),
    html.slice(0, 400));
  const phrase = ctx.tdsPhrase(day, 0);
  ok('B5: frase usa "dalle 17:00 alle 21:00" (non piu\' "tra le 18 e le 22")',
    /dalle 17:00 alle 21:00/.test(phrase) && !/tra le/.test(phrase), phrase.slice(0, 240));
  // 0 mm con prob. oraria alta: la scheda e la frase chiariscono che non e' prob. del giorno
  const h2 = JSON.parse(JSON.stringify(h));
  h2.precipitation = mkArr(); h2.precipitation_probability = zeros(72, 0); h2.precipitation_probability[17] = 73;
  const day2 = ctx.tdsBuildDay(h2, 0, '2026-12-28');
  const html2 = ctx.tdsDayHtml(day2, 0);
  ok('B6: 0 mm con prob 73% -> etichetta oraria con ora e nota "non del giorno"',
    /prob\. oraria max 73% \(17:00\)/.test(html2) && /0 mm: probabilità di una singola ora, non del giorno/.test(html2), html2.slice(0, 400));
  const phrase2 = ctx.tdsPhrase(day2, 0);
  ok('B7: frase 0 mm/prob alta dichiara "Prob. oraria max 73% alle 17:00" e "non del giorno"',
    /Prob\. oraria max 73% alle 17:00/.test(phrase2) && /non del giorno/.test(phrase2), phrase2.slice(0, 300));
  ok('B7b: pioggia assente non aggiunge "0.0 mm"/"0,0 mm"', /pioggia assente/.test(phrase2) && !/0[.,]0 mm/.test(phrase2), phrase2.slice(0, 200));
  // P-C: raffiche in riga solo da 40 km/h in su
  const dayLow = JSON.parse(JSON.stringify(day));
  dayLow.gust = { v: 20, hour: 20 };
  const phLow = ctx.tdsPhrase(dayLow, 0);
  const dayHigh = JSON.parse(JSON.stringify(day));
  dayHigh.gust = { v: 44, hour: 17 };
  const phHigh = ctx.tdsPhrase(dayHigh, 0);
  ok('B8: raffica 20 km/h NON menzionata in riga (sotto soglia 40); 39,9 esclusa, 40 inclusa, 44 menzionata',
    !/Raffiche/.test(phLow) && !/20 km\/h/.test(phLow) &&
    !/Raffiche/.test(ctx.tdsPhrase(Object.assign({}, dayLow, { gust: { v: 39.9, hour: 12 } }), 0)) &&
    /Raffiche fino a 40 km\/h/.test(ctx.tdsPhrase(Object.assign({}, dayLow, { gust: { v: 40, hour: 12 } }), 0)) &&
    /Raffiche fino a 44 km\/h nel pomeriggio\./.test(phHigh), phHigh.slice(0, 220));
  ok('B9: cornice punto selezionato in riga; la provincia e\' separata ("In provincia") e il vento medio resta fuori',
    /^Oggi: punto selezionato — massima /.test(phHigh) && !/vento\b/i.test(phHigh));
}

// ============ 3. weeklyEnsureLoaded: rifetch su nuovo generated_at, no-store, retry ============
{
  const doc = (day) => ({ version: 'meteorisk.weekly/1', days: [day], provinces: [], point_rule: 'selected_point.id' });
  const calls = [];
  const pending = [];
  const ctx = {
    WK_URL: 'data/latest/weekly.json',
    WK_RENDERED_KEY: '',
    WK_STATE: { status: 'idle', data: null, error: null, loadedGen: '', requestGen: '', retryAt: 0, promise: null },
    datasetState: { generatedAt: '2026-12-28T00:05:37Z', day0: '2026-12-28', runKey: '111' },
    renderStatuses: [],
    weeklyRender: function () { if (ctx.renderStatuses) ctx.renderStatuses.push(ctx.WK_STATE.status); },
    fetch: function (url, opts) {
      calls.push({ url, opts });
      return new Promise(function (resolve, reject) { pending.push({ resolve, reject }); });
    },
    Date: Date,
    encodeURIComponent: encodeURIComponent,
  };
  vm.runInNewContext(
    grab('weeklyGenKey') + '\n' + grab('weeklyUrlFor') + '\n' + grab('weeklyRetryNow') + '\n' + grab('weeklyEnsureLoaded'),
    ctx);
  const genA = ctx.weeklyGenKey();
  ok('WE0: gen key contiene generatedAt|day0|runKey', genA === '2026-12-28T00:05:37Z|2026-12-28|111', genA);

  const p1 = ctx.weeklyEnsureLoaded();
  ok('WE1: primo caricamento -> loading, 1 fetch con ?v=<gen> e cache no-store',
    ctx.WK_STATE.status === 'loading' && calls.length === 1 &&
    calls[0].url === 'data/latest/weekly.json?v=' + encodeURIComponent(genA) &&
    calls[0].opts && calls[0].opts.cache === 'no-store', JSON.stringify(calls[0]));
  ok('WE1b: durante il fetch weeklyRender vede "loading" (non "non allineata")',
    ctx.renderStatuses.indexOf('loading') >= 0);
  pending[0].resolve({ ok: true, json: () => Promise.resolve(doc('2026-12-28')) });
  await p1;
  ok('WE2: risolto -> ok, loadedGen = genA, dati presenti',
    ctx.WK_STATE.status === 'ok' && ctx.WK_STATE.loadedGen === genA && ctx.WK_STATE.data.days[0] === '2026-12-28');

  ctx.weeklyEnsureLoaded();
  ok('WE3: stesso gen -> nessun nuovo fetch', calls.length === 1, String(calls.length));

  ctx.datasetState.generatedAt = '2026-12-28T00:10:00Z';
  const p2 = ctx.weeklyEnsureLoaded();
  ok('WE4: nuovo generated_at -> riparte loading e rifetch con ?v=<nuovo gen>',
    ctx.WK_STATE.status === 'loading' && calls.length === 2 && /\?v=2026-12-28T00%3A10%3A00Z%7C/.test(calls[1].url),
    calls[1] && calls[1].url);
  pending[1].resolve({ ok: true, json: () => Promise.resolve(doc('2026-12-28')) });
  await p2;
  ok('WE5: nuovo documento -> ok e loadedGen aggiornato al nuovo gen (ri-allineato senza reload)',
    ctx.WK_STATE.status === 'ok' && ctx.WK_STATE.loadedGen === ctx.weeklyGenKey() &&
    ctx.WK_STATE.loadedGen.indexOf('00:10:00Z') >= 0);

  ctx.datasetState.generatedAt = '2026-12-28T00:15:00Z';
  const p3 = ctx.weeklyEnsureLoaded();
  pending[2].reject(new Error('HTTP 500'));
  await p3;
  ok('WE6: errore -> status error, retryAt impostato, data azzerata',
    ctx.WK_STATE.status === 'error' && ctx.WK_STATE.error === 'HTTP 500' &&
    ctx.WK_STATE.retryAt > Date.now() && ctx.WK_STATE.data === null);
  ctx.weeklyEnsureLoaded();
  ok('WE7: errore con backoff attivo -> nessun fetch immediato', calls.length === 3, String(calls.length));
  ctx.WK_STATE.retryAt = 0;
  const p4 = ctx.weeklyEnsureLoaded();
  ok('WE8: passato il backoff -> retry automatico (nuovo fetch)', calls.length === 4 && ctx.WK_STATE.status === 'loading');
  pending[3].resolve({ ok: true, json: () => Promise.resolve(doc('2026-12-28')) });
  await p4;
  ok('WE9: retry riuscito -> ok e retryAt azzerato', ctx.WK_STATE.status === 'ok' && ctx.WK_STATE.retryAt === 0);

  ctx.datasetState.runKey = '222';
  ctx.weeklyRetryNow();
  ok('WE10: weeklyRetryNow ricarica se il dataset e\' cambiato (run_key)', calls.length === 5 && ctx.WK_STATE.status === 'loading');
  const p5 = ctx.WK_STATE.promise;
  pending[4].resolve({ ok: true, json: () => Promise.resolve({ version: 'wrong', days: [], provinces: [] }) });
  await p5;
  ok('WE11: schema errato -> status error (nessun dato mostrato come valido)',
    ctx.WK_STATE.status === 'error' && /schema/.test(String(ctx.WK_STATE.error)), JSON.stringify({ st: ctx.WK_STATE.status, err: ctx.WK_STATE.error }));

  const srcEnsure = grab('weeklyEnsureLoaded');
  ok('WE12: wiring: cache no-store e ?v= nel sorgente; visibilitychange e polling chiamano weeklyRetryNow',
    /cache: 'no-store'/.test(srcEnsure) && /\?v=/.test(grab('weeklyUrlFor')) &&
    /if \(typeof weeklyRetryNow === 'function'\) weeklyRetryNow\(\);/.test(src) &&
    /if \(typeof weeklyRetryNow === 'function'\) \{ try \{ weeklyRetryNow\(\); \} catch \(eWkRetry\) \{\} \}/.test(src));
}

// ============ 4. fcUpdateSummary: segue il giorno cliccato (tdsSelectedDay) ============
{
  const el = { innerHTML: '', title: '' };
  const ctx = {
    tdsSelectedDay: 2,
    currentDay: 0,
    tdsDayName: (i) => ['Oggi', 'Domani', 'Dopodomani'][i] || '',
    italiaSynthesis: { days: [{ d: 0, ddmm: '29/12' }, { d: 1, ddmm: '30/12' }, { d: 2, ddmm: '31/12' }] },
    italiaSynthesisSentence: (dd) => 'frase-giorno-' + dd.d,
    document: { getElementById: () => el },
  };
  vm.runInNewContext(grab('fcUpdateSummary'), ctx);
  ctx.fcUpdateSummary();
  ok('S1: con tdsSelectedDay=2 (Dopodomani) e currentDay=0 la sintesi usa il giorno 2, etichetta compatta "Sintesi Dopodomani 31/12" senza doppione',
    /<b>Sintesi Dopodomani 31\/12<\/b> —/.test(el.innerHTML) && /frase-giorno-2/.test(el.innerHTML) && !/frase-giorno-0/.test(el.innerHTML) &&
    !/Sintesi \(Dopodomani\)/.test(el.innerHTML) && !/\): \(/.test(el.innerHTML),
    el.innerHTML);
  ok('S2: title dichiara che e\' la sintesi del giorno selezionato nella scheda 3 giorni',
    /giorno selezionato nella scheda 3 giorni/.test(el.title) && /Dopodomani/.test(el.title), el.title);
  ctx.tdsSelectedDay = 1;
  ctx.fcUpdateSummary();
  ok('S3: cambiando il giorno cliccato la sintesi segue (frase-giorno-1, etichetta "Sintesi Domani 30/12")',
    /<b>Sintesi Domani 30\/12<\/b> —/.test(el.innerHTML) && /frase-giorno-1/.test(el.innerHTML));
  ok('S4: il sorgente usa tdsSelectedDay (non solo currentDay)',
    /tdsSelectedDay/.test(grab('fcUpdateSummary')) && !/var di = \(typeof currentDay === 'number' && currentDay >= 0 && currentDay < days\.length\) \? currentDay : 0;/.test(src));
  ok('S5: selectDay sincronizza tdsSelectedDay col giorno mappa scelto',
    /if \(typeof tdsSelectedDay !== 'undefined' && dsIdx >= 0 && dsIdx < 3\) tdsSelectedDay = dsIdx;/.test(src));
  ok('S6: renderThreeDaySummary riallinea tdsSelectedDay a currentDay su nuovo store/dataset',
    /if \(typeof currentDay === 'number' && currentDay >= 0 && currentDay < tdsState\.days\.length\) tdsSelectedDay = currentDay;/.test(src));
}

// ============ 5. zona -> #forecast-details aggiornato e provincia dichiarata ============
{
  const uiStart = src.indexOf('function updateUI()');
  const ui = src.slice(uiStart);
  const zoneBranch = ui.slice(0, ui.indexOf('var _zoneMetaEl'));
  ok('Z1: updateUI ramo zona chiama updateZonePanel E aggiorna il dettaglio 3g/7g prima del return',
    /updateZonePanel\(selectedZoneIndex\);[\s\S]*renderThreeDaySummary\(weatherStore\[selectedIndex\]\)[\s\S]*weeklyEnsureLoaded\(\)[\s\S]*weeklyRender\(\)[\s\S]*return;/.test(zoneBranch),
    zoneBranch.slice(0, 420));
  const ctx = {
    selectedZoneIndex: 4,
    selectedIndex: 0,
    regionsData: [{ prov: 'Roma' }],
    provinceSamplePoints: [{ provinceIdx: 0, is_virtual: false }, { provinceIdx: 0, is_virtual: false }],
    isCustomCity: false,
    selectedWeatherModel: 'best_match',
    datasetState: { day0: '2026-12-28' },
    zoneInfoFor: () => ({ name: 'Zona Test' }),
  };
  vm.runInNewContext(grab('tdsProvincePointCount') + '\n' + grab('tdsSourceNoteText') + '\n' + grab('tdsSourceDetailText'), ctx);
  const tZone = ctx.tdsSourceDetailText();
  const tZoneShort = ctx.tdsSourceNoteText();
  ok('Z2: con una zona selezionata il dettaglio dichiara zona e provincia di riferimento; la riga compatta resta Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match',
    /^Zona Zona Test \u2192 dettaglio della provincia di riferimento: Roma\./.test(tZone) && /Punto pi\u00F9 convettivo della provincia \(2 punti nel dataset\)/.test(tZone) &&
    tZoneShort === 'Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match', tZone.slice(0, 260) + ' | ' + tZoneShort);
  ctx.selectedZoneIndex = null;
  const tProv = ctx.tdsSourceDetailText();
  const tProvShort = ctx.tdsSourceNoteText();
  ok('Z3: senza zona il dettaglio resta invariato (nessun prefisso Zona) e la riga compatta non contiene Zona',
    !/^Zona /.test(tProv) && /^Punto pi\u00F9 convettivo/.test(tProv) && tProvShort === 'Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match', tProv.slice(0, 120));
}

// ============ 6. metrica unica temperatura/icona + getForecastSlotData orario ============
{
  const uiStart = src.indexOf('function updateUI()');
  const ui = src.slice(uiStart);
  ok('T1: updateUI giorno usa tdsBuildDay(dataSource.hourly, currentDay) per val-temp (stessa formula della scheda 3g)',
    /_canonDay = tdsBuildDay\(dataSource\.hourly, currentDay/.test(ui) &&
    /var dMax = \(_canonDay && _canonDay\.tMax\) \? _canonDay\.tMax\.v/.test(ui) &&
    /var dMin = \(_canonDay && _canonDay\.tMin\) \? _canonDay\.tMin\.v/.test(ui));
  ok('T2: il pannello NON usa piu\' tempMaxRef/_dispAgg per la temperatura mostrata',
    !/var dMax = \(_dispAgg/.test(ui) && !/dMin = _drvU\.temp;/.test(ui) && !/dMax = _drvU\.temp;/.test(ui));
  ok('T3: etichetta metrica Prob. oraria max (non "Prob. Precipitazioni") con title "non probabilità giornaliera"',
    /<div class="metric-title">Prob\. oraria max<\/div>/.test(src) && !/>Prob\. Precipitazioni</.test(src) &&
    /probabilità di una singola ora, non probabilità giornaliera/.test(src));
  ok('T4: computeAggregateForStore tempMax/tempMin dalla serie oraria (fallback daily)',
    /tempMax: \(currentHour === 'all' && _winAgg\.active\) \? _wTMax : \(\(_fullTMax !== null\) \? _fullTMax/.test(src) &&
    /tempMin: \(currentHour === 'all' && _winAgg\.active\) \? _wTMin : \(\(_fullTMin !== null\) \? _fullTMin/.test(src));
  ok('T5: fcSummaryCityDetail dichiara prob. oraria max (con ora) e non probabilità giornaliera',
    /prob\. oraria max ' \+ Math\.round\(day\.precip\.probMax\.v\) \+ '%'/.test(src) && /non probabilità giornaliera/.test(src));

  const ctx = {
    TDS_CAPE_THRESHOLD: 300,
    forecastTimeSlot: 'all',
    currentDay: 0,
    isThunderstormCode: (c) => c >= 95 && c <= 99,
  };
  const code = [
    pureBlock('//#pure# BEGIN fasciaIndices', '//#pure# END fasciaIndices'),
    grab('wcIsWet'), grab('wcIsThunder'), grab('wcIsSnow'), grab('wcMode'),
    grab('tdsFinite'), grab('tdsStats'), grab('tdsExtreme'),
    grabVars(/    var DAILY_ICON_RAIN_DOMINANT_SHARE = 0\.7;[^\n]*\n/),
    grab('computeSlotWeathercode'), grab('computeDailyWeathercode'), grab('getForecastSlotData'),
  ].join('\n');
  vm.runInNewContext(code, ctx);
  const h = {
    temperature_2m: zeros(72, 5),
    precipitation: zeros(72, 0),
    precipitation_probability: zeros(72, 0),
    weathercode: zeros(72, 3),
    windspeed_10m: zeros(72, 5),
  };
  h.temperature_2m[0 * 24 + 14] = 10.4; h.temperature_2m[0 * 24 + 5] = 1.2;
  h.windspeed_10m[0 * 24 + 16] = 22;
  const store = {
    daily: { temperature_2m_max: [27, 27, 27], temperature_2m_min: [16, 16, 16], windspeed_10m_max: [20, 20, 20], weathercode: [71, 71, 71] },
    hourly: h,
  };
  ctx.weatherStore = { 0: store };
  const dAll = ctx.getForecastSlotData(0);
  ok('T6: Previsioni "Tutto il giorno" usa max/min orari e vento orario (non daily): 10,4 / 1,2 / 22',
    dAll && dAll.tempMax === 10.4 && dAll.tempMin === 1.2 && dAll.wind === 22, JSON.stringify(dAll));
  ok('T7: icona "Tutto il giorno" = moda oraria 3 (non daily 71)', dAll && dAll.code === 3, JSON.stringify(dAll));

  ctx.forecastTimeSlot = 'night';
  ctx.currentDay = 2;
  const dNight = ctx.getForecastSlotData(0);
  ok('T8: Previsioni "Notte" su Dopodomani (day2) restituisce dati reali (ore 48-53), non null',
    dNight && dNight.tempMax !== null && dNight.tempMin !== null && dNight.code !== null, JSON.stringify(dNight));
  ok('T9: fasciaIndices night day2 = {48,6}', JSON.stringify(ctx.fasciaIndices('night', 2, 72)) === JSON.stringify({ startIdx: 48, count: 6 }));
}

// ============ 7. celle 7g: visibilita' campi (funzionale) ============
{
  const ctx = {
    WK_DOW: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'],
    wkDate(iso) { const t = Date.parse(String(iso) + 'T00:00:00Z'); return isFinite(t) ? new Date(t) : null; },
    wkNum(v, d) { var s = Number(v).toFixed(d).replace('.', ','); return /^-0(,0+)?$/.test(s) ? s.slice(1) : s; },
  };
  vm.runInNewContext(grab('wkDow') + '\n' + grab('wkShortDate') + '\n' + grab('wkSeriesCells'), ctx);
  const recs = [
    { code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 100, wind: 30.7, gust: 65.9 },
    { code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 10, wind: 12 },
    { code: 3, tmax: 14, tmin: 8, prcp: 1.5, pprob: 40, wind: 8 },
  ];
  const html = ctx.wkSeriesCells(recs, ['2026-12-18', '2026-12-19', '2026-12-22']);
  ok('K1: 3 celle, prob. oraria max / vento / raffica visibili in cella (non solo title)',
    (html.match(/class="wk-day"/g) || []).length === 3 &&
    /<div class="wk-pr">prob\. oraria max 100%<\/div>/.test(html) &&
    /<div class="wk-w">vento 31 km\/h<\/div>/.test(html) &&
    /<div class="wk-g">raffica 66 km\/h<\/div>/.test(html), html.slice(0, 300));
  ok('K2: gust assente -> "raffica n.d." con classe wk-nd; vento presente mostrato anche nei giorni oltre il 3',
    /<div class="wk-g wk-nd">raffica n\.d\.<\/div>/.test(html) && /<div class="wk-w">vento 12 km\/h<\/div>/.test(html) &&
    /<div class="wk-w">vento 8 km\/h<\/div>/.test(html));
  ok('K3: title chiarisce che la probabilita\' e\' oraria massima, non giornaliera',
    /probabilità oraria massima \(non giornaliera\)/.test(html));
}

// ============ 8. punto di display provincia = SOLO punti reali (no virtuali IDW) ============
{
  const ctx = {
    provinceSamplePoints: [
      { index: 1, provinceIdx: 0, is_virtual: false },
      { index: 100007, provinceIdx: 0, is_virtual: true },
    ],
    DENSIFY: { _confOf: () => 1 },
  };
  vm.runInNewContext(grab('scorePointForProvince') + '\n' + grab('worstPointForProvince'), ctx);
  const arr = (v, n = 72) => new Array(n).fill(v);
  const real = { daily: {}, hourly: { cape: arr(0), weathercode: arr(0) } };
  const virt = { daily: {}, hourly: { cape: arr(500), weathercode: arr(95) } };
  const raw = { 1: real, 100007: virt };
  ok('W1: worstPointForProvince ignora i virtuali (anche con score interpolato alto): sceglie il punto reale',
    ctx.worstPointForProvince(raw, 0) === real);
  ok('W2: senza reali validi e solo virtuale -> null (nessun punto inventato)',
    ctx.worstPointForProvince({ 100007: virt }, 0) === null);
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
