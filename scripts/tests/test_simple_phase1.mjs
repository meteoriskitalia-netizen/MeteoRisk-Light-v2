#!/usr/bin/env node
// TEST FASE 1 "Simple 2.0, essenziale" — funzioni pure + contratto HTML/dati.
// Copre: badge 5 giorni, finestre orarie da adesso, guardia DPC Oggi/Domani,
// point-in-polygon province (casi sardi) + ricerca locale + geolocalizzazione,
// riepilogo centraline leggero, auto-refresh/rollover.
// Nessuna rete: usa i file reali del working tree (data/latest, data/stations,
// data/hydro, data/geography).
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import zlib from 'zlib';
import { fileURLToPath } from 'url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = path.join(ROOT, 'simple', 'index.html');
const html = fs.readFileSync(HTML_PATH, 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function readJson(rel) {
  const p = path.join(ROOT, rel);
  failFast('file dati mancante: ' + rel, fs.existsSync(p));
  return JSON.parse(fs.readFileSync(p, 'utf8'));
}

// ---------- estrazione blocco puro ----------
const m = /<script id="simple-formatters">([\s\S]*?)<\/script>/.exec(html);
failFast('blocco <script id="simple-formatters"> non trovato', !!m);
const ctx = { window: {}, Intl, Math, Date, isFinite, parseInt };
vm.runInNewContext(m[1], ctx);
const F = ctx.SimpleFmt || ctx.window.SimpleFmt;
failFast('SimpleFmt non esposto', F && typeof F.provinceBadges === 'function');

// ---------- 1. ora corrente Europe/Rome e finestre "da adesso" ----------
{
  ok('romeHourLabel inverno (UTC+1): 23:30Z -> 00:00 del giorno dopo',
    F.romeHourLabel(new Date('2026-12-25T23:30:00Z')) === '2026-12-26T00:00',
    F.romeHourLabel(new Date('2026-12-25T23:30:00Z')));
  ok('romeHourLabel estate (UTC+2): 22:15Z -> etichetta ora 00:00 del giorno dopo (ora locale 00:15)',
    F.romeHourLabel(new Date('2026-07-01T22:15:00Z')) === '2026-07-02T00:00',
    F.romeHourLabel(new Date('2026-07-01T22:15:00Z')));
  ok('romeTodayIso a cavallo di mezzanotte UTC', F.romeTodayIso(new Date('2026-12-25T23:30:00Z')) === '2026-12-26');
  ok('addDaysIso attraversa fine mese/anno',
    F.addDaysIso('2026-12-31', 1) === '2027-01-01' && F.addDaysIso('2026-03-01', -1) === '2026-02-28');
  const hours = ['2026-12-26T22:00', '2026-12-26T23:00', '2026-12-27T00:00', '2026-12-27T01:00', '2026-12-27T02:00'];
  ok('hourStartIndex: prima ora >= adesso (stessa ora inclusa)',
    F.hourStartIndex(hours, '2026-12-26T23:00') === 1, String(F.hourStartIndex(hours, '2026-12-26T23:00')));
  ok('hourStartIndex: prima ora futura se adesso e\' a meta\' ora',
    F.hourStartIndex(hours, '2026-12-26T23:30') === 2, String(F.hourStartIndex(hours, '2026-12-26T23:30')));
  ok('hourStartIndex: prima ora del payload se adesso e\' prima', F.hourStartIndex(hours, '2026-12-26T00:00') === 0);
  ok('hourStartIndex: oltre l\'ultima ora -> hours.length (nessuna riga inventata)',
    F.hourStartIndex(hours, '2026-12-28T00:00') === hours.length);
  const w = F.hourlyWindowIndices(hours, '2026-12-26T23:00', 24);
  ok('hourlyWindowIndices parte dall\'ora corrente e attraversa il giorno',
    w.start === 1 && w.indices.join(',') === '1,2,3,4', w.indices.join(','));
  ok('hourlyWindowIndices oltre la fine: lista vuota', F.hourlyWindowIndices(hours, '2026-12-29T00:00', 24).indices.length === 0);
  ok('HTML: bottoni Prossime 24/48/72h e nessun testo 72 ore',
    /\[24, 48, 72\]\.map/.test(html) && /Prossime ' \+ n \+ 'h/.test(html) && !/72 ore/.test(html));
  ok('HTML: riga adesso evidenziata (classe now + tag adesso) e auto-scroll',
    /class="now"/.test(html) && /now-tag/.test(html) && /scrollHourlyToNow/.test(html) && /tr\.now/.test(html));
}

// ---------- 2. badge semplici (soglie dichiarate, null -> n.d.) ----------
{
  const mk = (d) => [{ day: 'd0', ...d }];
  const byKey = (arr, k) => arr.find((b) => b.key === k);
  const bRain = (v) => byKey(F.provinceBadges(mk({ precip_sum: v })), 'rain');
  ok('pioggia: 4,9 mm livello 0', bRain(4.9).level === 0);
  ok('pioggia: 5 mm livello 1 (moderata)', bRain(5).level === 1);
  ok('pioggia: 15 mm livello 2 (intensa)', bRain(15).level === 2);
  ok('pioggia null -> n.d. (non 0)', bRain(null).level === 'nd' && /n\.d\./.test(bRain(null).text));
  const bGust = (g, wv) => byKey(F.provinceBadges(mk({ gusts: g, wind_max: wv })), 'wind');
  ok('raffica: 39,9 livello 0, 40 livello 1, 60 livello 2',
    bGust(39.9, 1).level === 0 && bGust(40, 1).level === 1 && bGust(60, 1).level === 2);
  ok('raffica null ma vento 30 -> livello 1 con soglia vento',
    bGust(null, 30).level === 1 && /Vento 30,0 km\/h/.test(bGust(null, 30).text), bGust(null, 30).text);
  ok('raffica null e vento null -> n.d.', bGust(null, null).level === 'nd');
  const bH = (k, v) => byKey(F.provinceBadges(mk({ [k]: v })), k === 'thunder_hours' ? 'thunder' : 'snow');
  ok('temporali: 0 -> 0, 1 -> 1, 3 -> 2', bH('thunder_hours', 0).level === 0 && bH('thunder_hours', 1).level === 1 && bH('thunder_hours', 3).level === 2);
  ok('neve: 0 -> 0, 1 -> 1, 3 -> 2', bH('snow_hours', 0).level === 0 && bH('snow_hours', 1).level === 1 && bH('snow_hours', 3).level === 2);
  ok('temporali/neve null -> n.d.', bH('thunder_hours', null).level === 'nd' && bH('snow_hours', null).level === 'nd');
  const bT = (mx, mn) => byKey(F.provinceBadges(mk({ temp_max: mx, temp_min: mn })), 'temp');
  ok('caldo: 31,9 -> 0, 32 -> 1, 35 -> 2', bT(31.9, 10).level === 0 && bT(32, 10).level === 1 && bT(35, 10).level === 2);
  ok('freddo: 0,1 -> 0, 0 -> 1, -5 -> 2', bT(10, 0.1).level === 0 && bT(10, 0).level === 1 && bT(10, -5).level === 2);
  ok('temperature null -> n.d.', bT(null, null).level === 'nd');
  ok('5 badge con chiavi e ordine dichiarati',
    F.provinceBadges(mk({ precip_sum: 1, wind_max: 1, gusts: 1, thunder_hours: 0, snow_hours: 0, temp_max: 10, temp_min: 5 }))
      .map((b) => b.key).join(',') === 'rain,wind,thunder,snow,temp');
  ok('soglie dichiarate nel titolo e nella nota', /≥15 mm/.test(bRain(15).title) && /≥60 km\/h/.test(bGust(60, 1).title) && /non calibrate/.test(F.BADGE_THRESHOLDS_NOTE));
  const provs = readJson('data/latest/meteorisk-provinces.json').provinces;
  const real = F.provinceBadges(provs[0].days.slice(0, 3));
  ok('badge su provincia reale (RM): 5 badge, nessun n.d. con dati reali pieni',
    real.length === 5 && real.every((b) => b.level !== 'nd'), real.map((b) => b.text).join(' | '));
  ok('HTML: riga badge + nota soglie + prob_max + etichetta quota zero termico (non quota neve)',
    /class="badges"/.test(html) && /BADGE_THRESHOLDS_NOTE/.test(html) && /prob_max/.test(html) &&
    /quota zero termico \(non quota neve\)/i.test(html) && /freezing_max/.test(html));
}

// ---------- 3. criticità DPC: Oggi/Domani + guardia ----------
{
  const H = readJson('data/hydro/criticality.json');
  ok('criticality.json: 2 giorni (oggi+domani del bollettino), 187 zone ciascuno',
    H.days.length === 2 && H.zones.length === 187 &&
    Object.keys(H.days[0].levels_by_zone).length === 187 && Object.keys(H.days[1].levels_by_zone).length === 187,
    `${H.days.length} giorni, zone ${H.zones.length}`);
  const d0 = H.days[0].valid_date, d1 = H.days[1].valid_date;
  const g0 = F.hydroDayFor(H, 0, d0), g1 = F.hydroDayFor(H, 1, d0);
  ok('con today = valid_date di days[0]: Oggi -> days[0] e Domani -> days[1]',
    g0.ok && g0.day.valid_date === d0 && g1.ok && g1.day.valid_date === d1, `${g0.day && g0.day.valid_date} / ${g1.day && g1.day.valid_date}`);
  const gNext = F.hydroDayFor(H, 0, d1);
  ok('rollover: con today = days[1].valid_date, Oggi trova days[1] per valid_date (non per indice)',
    gNext.ok && gNext.day.valid_date === d1, gNext.day && gNext.day.valid_date);
  const gNo = F.hydroDayFor(H, 1, d1);
  ok('giorno non coperto: nessuna zona da colorare, motivo con data attesa e date disponibili',
    !gNo.ok && gNo.reason.includes(F.addDaysIso(d1, 1)) && gNo.reason.includes(d0) && gNo.reason.includes('Domani'), gNo.reason);
  const staleDoc = { ...H, stale: true, stale_reason: 'Bollettino di prova vecchio' };
  const gStale = F.hydroDayFor(staleDoc, 0, d0);
  ok('bollettino stale=true: bloccato con motivo dichiarato', !gStale.ok && /Bollettino di prova vecchio/.test(gStale.reason), gStale.reason);
  ok('documento null: bloccato', !F.hydroDayFor(null, 0, d0).ok);
  const noLevels = { days: [{ valid_date: d0, levels_by_zone: {} }] };
  ok('giorno senza livelli: bloccato', !F.hydroDayFor(noLevels, 0, d0).ok);
  ok('HTML: selettore Oggi/Domani + guardia + data bollettino in legenda/popup',
    /id="hydro-day-select"/.test(html) && /value="0" selected>Oggi/.test(html) && /value="1">Domani/.test(html) &&
    /NON COLORATA/.test(html) && /Validità: <b>/.test(html) && /Bollettino: /.test(html));
}

// ---------- 4. ricerca robusta: PIP province + Reggio Emilia + geolocalizzazione ----------
{
  const GEO = readJson('data/geography/province_italiane.geojson');
  const PROV = readJson('data/latest/meteorisk-provinces.json').provinces;
  ok('geojson province: 107 feature con SIGLA e geometria', GEO.features.length === 107);
  const cases = [
    ['Roma', 41.89332, 12.482932, 'RM'], ['Milano', 45.4642, 9.19, 'MI'],
    ['Olbia', 40.9236, 9.4964, 'SS'], ['Tempio Pausania', 40.9019, 9.1047, 'SS'],
    ['Carbonia', 39.1672, 8.5222, 'SU'], ['Iglesias', 39.31, 8.5333, 'SU'],
    ['Sanluri', 39.5611, 8.9022, 'SU'], ['Villacidro', 39.4556, 8.7411, 'SU'],
    ['Lanusei', 39.8794, 9.5417, 'NU'], ['Tortoli', 39.9256, 9.6586, 'NU'],
    ['Cagliari', 39.2238, 9.1217, 'CA'],
  ];
  let pipOk = 0;
  for (const [name, lat, lon, exp] of cases) {
    const got = F.provinceAtPoint(GEO, lat, lon);
    if (got === exp) pipOk++;
    else console.log(`    PIP mismatch ${name}: ${got} != ${exp}`);
  }
  ok('point-in-polygon su 11 comuni (inclusi 8 sardi storici Olbia/Tempio/Carbonia/Iglesias/Lanusei/Tortoli/Sanluri/Villacidro)',
    pipOk === cases.length, `${pipOk}/${cases.length}`);
  ok('punto in mare -> null (nessuna provincia inventata)', F.provinceAtPoint(GEO, 40.0, 8.0) === null);

  const olbiaHist = { name: 'Olbia', admin1: 'Sardegna', admin2: 'Provincia di Olbia-Tempio', latitude: 40.9236, longitude: 9.4964 };
  const rOlbia = F.geoResultRow(olbiaHist, PROV, GEO);
  ok('Olbia con admin2 storico (Olbia-Tempio): risolta a SS via point-in-polygon, resolvedBy=point',
    rOlbia.sigla === 'SS' && rOlbia.resolvedBy === 'point' && /Provincia di Sassari \(SS\)/.test(rOlbia.sub),
    `${rOlbia.sigla} ${rOlbia.resolvedBy} ${rOlbia.sub}`);
  const rOlbiaNoGeo = F.geoResultRow(olbiaHist, PROV);
  ok('stesso risultato senza geometria: non risolta (dimostra che serve il PIP)', rOlbiaNoGeo.sigla === null);
  const reggio = { name: "Reggio nell'Emilia", admin1: 'Emilia-Romagna', admin2: 'Provincia di Reggio Emilia', latitude: 44.69825, longitude: 10.63125 };
  ok('Reggio Emilia con geometria -> RE', F.geoResultRow(reggio, PROV, GEO).sigla === 'RE');
  const locRE = F.localProvinceRows('Reggio Emilia', PROV);
  ok('localProvinceRows("Reggio Emilia") trova RE (token subset con "nell" stopword)',
    locRE.length === 1 && locRE[0].sigla === 'RE', locRE.map((x) => x.sigla).join(','));
  const locR = F.localProvinceRows('reggio', PROV).map((x) => x.sigla).sort().join(',');
  ok('localProvinceRows("reggio") trova RC e RE', locR === 'RC,RE', locR);
  ok('geocodeComune usa localProvinceRows anche quando l\'API risponde 0 risultati',
    /if \(!rows\.length\)/.test(html) && /F\.localProvinceRows\(qq, provinceList\(\)\)/.test(html));
  const olbiaSafe = F.geoResultRow({ name: 'Olbia', admin2: 'Provincia di Olbia-Tempio', latitude: 40.9236, longitude: 9.4964 }, PROV, GEO);
  ok('la scheda apre la provincia (forecast=provincia) e non un punto inventato', olbiaSafe.forecast === 'provincia');

  ok('messaggi geolocalizzazione: negata / non disponibile / timeout distinti e chiari',
    /negata/i.test(F.geoLocateErrorMessage(1)) && /non disponibile/i.test(F.geoLocateErrorMessage(2)) &&
    /scaduto/i.test(F.geoLocateErrorMessage(3)) && /codice 9/.test(F.geoLocateErrorMessage(9)));
  ok('HTML: pulsante "La mia posizione" con title + navigator.geolocation + point-in-polygon + messaggio negato',
    /id="geo-me"/.test(html) && /La mia posizione/.test(html) && /navigator\.geolocation\.getCurrentPosition/.test(html) &&
    /F\.provinceAtPoint\(state\.geo, lat, lon\)/.test(html) && /geoLocateErrorMessage/.test(html));
}

// ---------- 5. centraline: riepilogo leggero daily_summary (niente daily_series) ----------
{
  const sumPath = path.join(ROOT, 'data', 'stations', 'daily_summary.json');
  ok('data/stations/daily_summary.json presente', fs.existsSync(sumPath));
  const raw = fs.readFileSync(sumPath);
  const S = JSON.parse(raw.toString('utf8'));
  const gz = zlib.gzipSync(raw, { level: 9 }).length;
  console.log(`    daily_summary.json: ${raw.length} byte raw / ${gz} byte gzip / ${S.count} stazioni / day ${S.day}`);
  ok('schema stations-daily-summary/1, fields dichiarati, count coerente',
    S.schema === 'stations-daily-summary/1' &&
    JSON.stringify(S.fields) === JSON.stringify(['temp_max_day_c', 'temp_min_day_c', 'temp_max_day_hour', 'temp_min_day_hour', 'temp_day_coverage_frac', 'temp_day_partial']) &&
    S.count === Object.keys(S.stations).length && !!S.generated_at && !!S.day);
  let shape = true, partialOk = true;
  for (const [id, row] of Object.entries(S.stations)) {
    if (!Array.isArray(row) || row.length !== 6 || (row[0] === null && row[1] === null)) shape = false;
    if (!(row[5] === null || row[5] === 0 || row[5] === 1)) partialOk = false;
  }
  ok('righe compatte: 6 campi, almeno tmax/tmin, partial 0/1/null', shape && partialOk);
  ok('peso wire (gzip) <= 150 KB', gz <= 150 * 1024, `${gz} byte`);
  ok('peso raw <= 300 KB (al massimo giornata intera ~250 KB stimati)', raw.length <= 300 * 1024, `${raw.length} byte`);
  ok('HTML: usa daily_summary.json, non daily_series.json né il branch stations-daily',
    /daily_summary\.json/.test(html) && !/daily_series\.json/.test(html) && !/stations-daily\/data\/stations/.test(html));
  ok('HTML: schede tmax/tmin giorno leggono i campi daily_summary e il merge è per id',
    /stations-daily-summary\/1/.test(html) && /temp_max_day_c/.test(html) && /dailySummaryRow/.test(html) &&
    /dailySummaryIsCurrent/.test(html));
}

// ---------- 6. auto-refresh + rollover ----------
{
  ok('HTML: intervallo 12 minuti (10-15 min) dichiarato', /REFRESH_INTERVAL_MS = 12 \* 60 \* 1000/.test(html));
  ok('HTML: getJSON con cache:"no-store" (nessuna copia stantia da HTTP/SW)', /fetch\(url, \{ cache: "no-store" \}\)/.test(html));
  ok('HTML: refresh su visibilitychange + timer + nessun reload della pagina',
    /visibilitychange/.test(html) && /onVisibilityChange/.test(html) && /setInterval\(function \(\) \{ refreshAll\(\); \}/.test(html) &&
    !/location\.reload/.test(html));
  ok('HTML: rollover day0 -> dayIndex 0 e re-render card/layer/legenda',
    /dayRolled/.test(html) && /if \(dayRolled\) state\.dayIndex = 0/.test(html) && /renderProvinces\(\)/.test(html) && /scenarioLegend\(\)/.test(html));
  ok('SimpleApp espone refreshAll e REFRESH_INTERVAL_MS per i test', /refreshAll: refreshAll/.test(html) && /REFRESH_INTERVAL_MS: REFRESH_INTERVAL_MS/.test(html));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
