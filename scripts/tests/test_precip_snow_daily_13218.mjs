#!/usr/bin/env node
// TEST 1.3.2.18 (BUILD 281) - PIOGGE PREVISTE: GIORNI (ACCUMULO 24 H) + TABELLA SETTORI.
// Release attiva verificata: 1.3.2.19 (BUILD 282); il link Mare e' stato rimosso dal footer.
//
// COSA COPRE:
//   A) struttura: toggle Giorni (default) / Orario nel pannello, chip giorni,
//      box settori, legenda Giorni con precipitation_24h, link Mare nel footer;
//   B) costanti e palette precipitation_24h (18 bande 0..200) allineate al JSON;
//   C) funzioni pure: fmSnowDayLabel (token -> "mar 29/12", oggi/domani),
//      fmSnowSectorsPayloadValid (schema), fmSnowSectorAlert (Delta >= 200 m e
//      max_rate >= 2 mm/h), fmSnowSectorsUrl, fmSnowSectorRowHtml (n.d. senza neve);
//   D) flusso reale in vm con DOM finto e fetch mock: attivazione -> Giorni di
//      default, 12 chip, click sul 1/1 -> WebP del giorno giusto (fmIdx=3) e tabella
//      settori con Nord 160 m / 680 m / Delta +520 m / avviso, n.d. per Sicilia
//      (0 celle), fetch sectors.json UNA volta per run con ?v=<run_id>;
//   E) toggle Orario -> __precip_snowlevel, player visibile (classe daily rimossa),
//      chip e settori nascosti; toggle Giorni -> ritorno a __precip_snow_daily;
//   F) preload escluso: fmPreloadQueue(..., __precip_snow_daily) == [] e
//      fmStartPreload non parte in modalita' Giorni;
//   G) fallback 404 / malformato / rete: SOLO "Tabella settori non disponibile",
//      nessun valore inventato;
//   H) release attiva: APP_VERSION 1.3.2.19, VERSION BUILD=282, sw.js CACHE_NAME
//      mri-1.3.2.19, mri-light-1.3.2.19.html presente, 1.3.2.18 rimosso.
// LIMITI DICHIARATI: DOM finto in vm, nessun browser/Leaflet: il comportamento
// reale (WebP, mappa, mobile 390x844) e' verificato a parte con Edge headless/CDP.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` - ${detail}` : ''}`);
  if (!cond) failures++;
}

// ---------- FIXTURE settori (righe reali del run 2026-12-29T00Z, 1/1 Nord/Sicilia) ----------
const NORD_1_1 = {
  date: '2027-01-01', sector: 'Nord', hours_covered: 24.0, partial: false, cells: 220,
  snow_cells: 103, rain_cells: 189, rain_mean_mm: 2.38, rain_mm_area_total: 522.6,
  snow_mm_area_total: 852.7, max_snow_mm: 30.8, max_rain_mm: 17.4,
  max_rate_mm_h: 4.87, max_snow_rate_mm_h: 4.87,
  snow_min_altitude_m: 160, snow_min_alt_lat: 45.25, snow_min_alt_lon: 8.25,
  sl_min_on_snow_m: 37, sl_med_on_snow_m: 337, sl_min_at_lowest_snow_cell_m: 680,
  lowest_snow_cell_dz_sl_minus_alt: 520, snow_cells_sl_undefined: 0, sl_min_sector_all_m: 0,
};
const SICILIA_1_1 = {
  date: '2027-01-01', sector: 'Sicilia', hours_covered: 24.0, partial: false, cells: 44,
  snow_cells: 0, rain_cells: 10, rain_mean_mm: 0.1, rain_mm_area_total: 4.4,
  snow_mm_area_total: 0, max_snow_mm: 0, max_rain_mm: 2.1, max_rate_mm_h: 2.1,
  max_snow_rate_mm_h: 0, snow_min_altitude_m: null, snow_min_alt_lat: null,
  snow_min_alt_lon: null, sl_min_on_snow_m: null, sl_med_on_snow_m: null,
  sl_min_at_lowest_snow_cell_m: null, lowest_snow_cell_dz_sl_minus_alt: null,
  snow_cells_sl_undefined: 0, sl_min_sector_all_m: 900,
};
const SARDEGNA_1_1 = {
  date: '2027-01-01', sector: 'Sardegna', hours_covered: 24.0, partial: false, cells: 42,
  snow_cells: 4, rain_cells: 5, rain_mean_mm: 0.5, rain_mm_area_total: 21,
  snow_mm_area_total: 3.2, max_snow_mm: 1.4, max_rain_mm: 3.0,
  max_rate_mm_h: 1.6, max_snow_rate_mm_h: 0.9,
  snow_min_altitude_m: 750, snow_min_alt_lat: 40.5, snow_min_alt_lon: 9.0,
  sl_min_on_snow_m: 800, sl_med_on_snow_m: 850, sl_min_at_lowest_snow_cell_m: 900,
  lowest_snow_cell_dz_sl_minus_alt: 150, snow_cells_sl_undefined: 0, sl_min_sector_all_m: 700,
};
const NORD_29_12 = Object.assign({}, NORD_1_1, {
  date: '2026-12-29', hours_covered: 23.0, partial: true,
  snow_cells: 0, max_snow_mm: 0, snow_min_altitude_m: null,
  sl_min_at_lowest_snow_cell_m: null, lowest_snow_cell_dz_sl_minus_alt: null,
});
const SECTORS = ['Nord', 'Centro Tirreno', 'Centro Adriatico', 'Sud', 'Sicilia', 'Sardegna'];
function mkRow(date, sector) {
  return { date, sector, hours_covered: 24, partial: false, cells: 44, snow_cells: 0, rain_cells: 0,
    max_snow_mm: 0, max_rate_mm_h: 0, max_snow_rate_mm_h: 0, snow_min_altitude_m: null,
    sl_min_on_snow_m: null, sl_min_at_lowest_snow_cell_m: null, lowest_snow_cell_dz_sl_minus_alt: null };
}
const FIXTURE = {
  schema: 'meteorisk.precip_snow_daily/1',
  generated_at: '2026-12-29T12:33:00Z', reference_time: '2026-12-29T00:00:00Z',
  run_id: '20261229T000000Z', domain: 'ecmwf_ifs025', region: 'italia',
  timezone: 'Europe/Rome', window: 'local_day', snow_fraction_threshold: 0.5,
  snow_level_offset_m: 500.0, sectors: SECTORS,
  sector_cell_counts: { Nord: 220, 'Centro Tirreno': 87, 'Centro Adriatico': 44, Sud: 96, Sicilia: 44, Sardegna: 42 },
  days: [
    { date: '2026-12-29', token: '2026-12-29T00:00Z', file: '2026-12-29T0000.webp', hours_covered: 23.0, expected_hours: 24.0, partial: true, steps: [] },
    { date: '2027-01-01', token: '2027-01-01T00:00Z', file: '2027-01-01T0000.webp', hours_covered: 24.0, expected_hours: 24.0, partial: false, steps: [] },
  ],
  omitted_days: [],
  rows: [
    NORD_29_12,
    ...[SECTORS.slice(1)].flat().map((s) => mkRow('2026-12-29', s)),
    NORD_1_1, SARDEGNA_1_1, SICILIA_1_1,
    ...SECTORS.filter((s) => !['Nord', 'Sicilia', 'Sardegna'].includes(s)).map((s) => mkRow('2027-01-01', s)),
  ],
};
const DAY_TOKENS = ['2026-12-29T00:00Z', '2026-12-30T00:00Z', '2026-12-31T00:00Z', '2027-01-01T00:00Z',
  '2027-01-02T00:00Z', '2027-01-03T00:00Z', '2027-01-04T00:00Z', '2027-01-05T00:00Z',
  '2027-01-06T00:00Z', '2027-01-07T00:00Z', '2027-01-08T00:00Z', '2027-01-09T00:00Z'];

// ---------- A. STRUTTURA STATICA ----------
{
  const m = src.match(/<select id="metric-select"[\s\S]*?<\/select>/);
  ok('A1: option "Piogge previste" invariata', !!m && /<option value="precip_snow">Piogge previste<\/option>/.test(m[0]));
  ok('A2: toggle Giorni (default attivo) e Orario nel pannello',
    /id="fm-snow-mode-daily"[^>]*class="fm-snow-mode active"[^>]*onclick="snowModeSet\('daily'\)"[^>]*>Giorni \(accumulo 24 h\)</.test(src) &&
    /id="fm-snow-mode-hourly"[^>]*onclick="snowModeSet\('hourly'\)"[^>]*>Orario</.test(src));
  ok('A3: contenitori chip giorni e tabella settori presenti nel pannello',
    /id="fm-snow-days"/.test(src) && /id="fm-snow-sectors"/.test(src));
  ok('A4: CSS nasconde il player in modalita\' Giorni (nessuna animazione/play)',
    /#forecast-maps-panel\.fm-snow-daily\s+\.fm-player\s*\{\s*display:\s*none;\s*\}/.test(src));
  const _footerBlock = (src.match(/footer\.innerHTML = 'MeteoRisk[\s\S]{0,900}document\.body\.appendChild\(footer\)/) || [''])[0];
  ok('A5: link Mare RIMOSSO dal footer Pro (1.3.2.19: ora sezione della Mappa dei rischi; il link "Pagina Mare completa" vive nel pannello #mare-panel)',
    _footerBlock.length > 0 && !/href="mare\/"/.test(_footerBlock) && !/Mare<\/a>/.test(_footerBlock) &&
    /<div id="mare-panel"[\s\S]{0,900}<a class="mare-link" href="mare\/" title="Apri la pagina Mare completa/.test(src) &&
    !/href="\/mare\/"/.test(src));
  ok('A6: Simple e Mare non toccati dal link (simple/index.html senza link mare)',
    !/href="mare\/"/.test(fs.readFileSync(path.join(ROOT, 'simple', 'index.html'), 'utf8')));
}

// ---------- B. PALETTE precipitation_24h ----------
{
  const scales = JSON.parse(fs.readFileSync(path.join(ROOT, 'scripts', 'forecast_v2', 'color_scales.json'), 'utf8')).scales;
  const arr = (name) => {
    const m = src.match(new RegExp('var\\s+' + name + '\\s*=\\s*(\\[[\\s\\S]*?\\]);'));
    return m ? vm.runInNewContext('(' + m[1] + ')') : null;
  };
  const bp = arr('FM_PRECIP24H_BREAKPOINTS');
  const colors = arr('FM_PRECIP24H_COLORS');
  ok('B1: FM_PRECIP24H_BREAKPOINTS / COLORS presenti (18 bande)', Array.isArray(bp) && Array.isArray(colors) &&
    bp.length === 18 && colors.length === 18);
  ok('B2: copia identica di scales.precipitation_24h (light+dark)',
    !!scales.precipitation_24h &&
    JSON.stringify(bp) === JSON.stringify(scales.precipitation_24h.light.breakpoints) &&
    JSON.stringify(colors) === JSON.stringify(scales.precipitation_24h.light.colors) &&
    JSON.stringify(scales.precipitation_24h.light) === JSON.stringify(scales.precipitation_24h.dark));
  ok('B3: scala registrata in FM_COLOR_SCALE_OVERRIDES (anti-prefisso precipitation)',
    /precipitation_24h:\s*FM_PRECIP24H_COLOR_SCALE/.test(src));
  ok('B4: legenda Giorni usa precipitation_24h + snow_solid + etichette 100 m',
    /FM_PRECIP24H_BREAKPOINTS,\s*FM_PRECIP24H_COLORS,\s*'mm \/ 24 h'/.test(src) &&
    /Pioggia accumulata 24 h/.test(src) && /Neve accumulata 24 h/.test(src) &&
    /ogni 100 m \(maggiori ogni 500 m\)/.test(src));
}

// ---------- MODULO FM IN VM ----------
const MARK_START = 'MAPPE PREVISIONALI (Open-Meteo Weather Map Layer)';
const MARK_END = 'Toggle Sviluppo: mostra/nasconde';
const bStart = src.indexOf(MARK_START);
const bEnd = src.indexOf(MARK_END, bStart);
if (bStart < 0 || bEnd <= bStart) { console.error('FATAL: marcatori modulo FM'); process.exit(1); }
const moduleSrc = src.slice(src.lastIndexOf('\n', bStart) + 1, src.lastIndexOf('\n', bEnd) + 1);

function makeClassList() {
  const set = new Set();
  return {
    add(c) { set.add(c); }, remove(c) { set.delete(c); },
    contains(c) { return set.has(c); },
    toggle(c, on) { if (on === undefined) { if (set.has(c)) set.delete(c); else set.add(c); } else if (on) set.add(c); else set.delete(c); },
    _set: set,
  };
}
function makeEl(extra = {}) {
  const style = { setProperty(k, v) { this[k] = v; }, removeProperty(k) { delete this[k]; } };
  return Object.assign({
    innerHTML: '', textContent: '', hidden: false, value: '', style,
    attrs: {}, classList: makeClassList(),
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; },
    appendChild() {}, removeAttribute() {},
  }, extra);
}
function makeEnv(fetchImpl) {
  const byId = {
    'forecast-maps-panel': makeEl(),
    'fm-panel-title': makeEl({ textContent: 'Mappe previsionali' }),
    'fm-snow-modes': makeEl({ hidden: true }),
    'fm-snow-mode-daily': makeEl(),
    'fm-snow-mode-hourly': makeEl(),
    'fm-snow-days': makeEl({ hidden: true }),
    'fm-snow-sectors': makeEl({ hidden: true }),
    'fm-legend': makeEl(),
    'fm-time-display': makeEl(),
    'fm-run-display': makeEl(),
    'fm-status': makeEl(),
    'fm-slider': makeEl(),
    'fm-timeline-run': makeEl(),
    'hour-slider-wrap': makeEl(),
    'legend-container': makeEl(),
    'metric-select': makeEl(),
    'fm-play-btn': makeEl(),
    'fm-preload-btn': makeEl(),
    'fm-preload-status': makeEl(),
    'fm-newrun': makeEl({ hidden: true }),
  };
  const tc = makeEl();
  const fetchCalls = [];
  const ctx = {
    document: {
      getElementById(id) { return byId[id] || null; },
      querySelector(sel) { return sel === '.time-controls' ? tc : null; },
      querySelectorAll() { return []; },
    },
    window: { addEventListener() {}, removeEventListener() {} },
    L: undefined,
    isFeatureEnabled() { return true; },
    fetch(url, opts) { fetchCalls.push({ url: String(url), opts: opts || {} }); return fetchImpl(url, opts); },
    setInterval() { return 0; }, clearInterval() {}, setTimeout, clearTimeout,
    AbortController: undefined,
    console,
  };
  vm.runInNewContext(moduleSrc, ctx, { filename: 'forecastMaps.js' });
  // stubs minimi: pannello gia' attivo, niente fetch di dominio (testiamo il flusso Giorni)
  ctx.toggleForecastMaps = function () { byId['forecast-maps-panel'].classList.add('active'); };
  ctx.fmPopulateDomains = function () {};
  ctx.fmLoadDomain = function () {};
  ctx.fmStopPlay = function () {};
  ctx.fmStopPreload = function () {};
  ctx.fmStopWarm = function () {};
  ctx.fmRebuild = function () { env.rebuilds++; };
  // data mock: 12 giorni (timeline g0) + 3 frame orari (g1)
  const tlDaily = DAY_TOKENS.map((t, i) => ({
    valid_time: t, run_id: '20261229T000000Z', bucket: 0,
    file: t.slice(0, 10) + 'T0000.webp', projection: 'mercator',
  }));
  const tlHourly = ['2026-12-29T03:00Z', '2026-12-29T06:00Z', '2026-12-29T09:00Z'].map((t) => ({
    valid_time: t, run_id: '20261229T000000Z', bucket: 0,
    file: t.replace(/[-:]/g, '').replace('Z', '') + '.webp', projection: 'mercator',
  }));
  ctx.fmMeta = { valid_times: tlHourly.map((e) => e.valid_time), reference_time: '2026-12-29T00:00:00Z' };
  ctx.fmTimeline = {
    file_base: 'data/fm2-rendered/italia/', file_template: '<dominio>/runs/<run_id>/<variabile>/<file>',
    domains: {
      ecmwf_ifs025: {
        current_run: '20261229T000000Z',
        variables: { __precip_snow_daily: { group: 'g0' }, __precip_snowlevel: { group: 'g1' } },
        timeline_groups: { g0: { timeline: tlDaily }, g1: { timeline: tlHourly } },
      },
    },
  };
  ctx.fmTimelineRegion = 'italia';
  ctx.fmWebpIndex = { generated_at: '2026-12-29T12:33:00Z', domains: { ecmwf_ifs025: { current_run: '20261229T000000Z', runs: [], variables: {} } } };
  ctx.fmWebpIndexRegion = 'italia';
  ctx.fmDomain = 'dwd_icon_eu';
  ctx.fmVariable = 'temperature_2m';
  ctx.fmRegion = 'europe';
  ctx.fmRegionUserChosen = true;
  ctx.fmSelectedRunId = '20261217T120000Z';
  ctx.fmRunManual = true;
  ctx.currentMetric = 'precip_snow';
  ctx.fmSnowTodayKey = function () { return '2026-12-29'; };
  const env = { ctx, byId, tc, fetchCalls, rebuilds: 0 };
  return env;
}
function flush(n = 8) {
  let p = Promise.resolve();
  for (let i = 0; i < n; i++) p = p.then(() => new Promise((r) => setImmediate(r)));
  return p;
}

// ---------- C/D. FUNZIONI PURE + FLUSSO GIORNI ----------
{
  const env = makeEnv(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(FIXTURE) }));
  const ctx = env.ctx;

  // C: etichette giorni dal token (senza conversione di fuso del browser)
  const l0 = ctx.fmSnowDayLabel('2026-12-29T00:00Z', '2026-12-29');
  const l1 = ctx.fmSnowDayLabel('2026-12-30T00:00Z', '2026-12-29');
  const l3 = ctx.fmSnowDayLabel('2027-01-01T00:00Z', '2026-12-29');
  ok('C1: token 2026-12-29T00:00Z -> "mar 29/12" (oggi)', l0 && l0.text === 'mar 29/12' && l0.tag === 'oggi', l0 && l0.text);
  ok('C2: token 2026-12-30T00:00Z -> "mer 30/12" (domani)', l1 && l1.text === 'mer 30/12' && l1.tag === 'domani');
  ok('C3: token 2027-01-01T00:00Z -> "ven 1/1" (nessun tag oggi/domani)', l3 && l3.text === 'ven 1/1' && l3.tag === '');
  ok('C4: fmSnowSectorsPayloadValid accetta lo schema e rifiuta malformati',
    ctx.fmSnowSectorsPayloadValid(FIXTURE) === true &&
    ctx.fmSnowSectorsPayloadValid({ schema: 'altro', rows: [], sectors: ['Nord'], days: [] }) === false &&
    ctx.fmSnowSectorsPayloadValid(null) === false && ctx.fmSnowSectorsPayloadValid({ schema: 'meteorisk.precip_snow_daily/1' }) === false);
  const al = ctx.fmSnowSectorAlert(NORD_1_1);
  ok('C5: avviso su 1/1 Nord (Delta 520 >= 200 e rate 4,87 >= 2)',
    !!al && al.delta === 520 && al.rate === 4.87 && al.sl === 680 && al.alt === 160, JSON.stringify(al));
  ok('C6: nessun avviso se Delta < 200 (Sardegna 150 m, rate 1,6) o rate < 2 o 0 celle',
    ctx.fmSnowSectorAlert(SARDEGNA_1_1) === null &&
    ctx.fmSnowSectorAlert(Object.assign({}, NORD_1_1, { lowest_snow_cell_dz_sl_minus_alt: 199 })) === null &&
    ctx.fmSnowSectorAlert(Object.assign({}, NORD_1_1, { max_rate_mm_h: 1.99 })) === null &&
    ctx.fmSnowSectorAlert(SICILIA_1_1) === null);
  const altRow = ctx.fmSnowSectorRowHtml(NORD_1_1);
  ok('C7: riga Nord: quota 160 m, FL-500 680 m, Delta +520 m, max 30,8 mm, 4,9 mm/h, avviso',
    altRow.indexOf('neve nel modello fino a <b>160 m</b>') >= 0 &&
    altRow.indexOf('quota FL\u2212500 l\u00ec: <b>680 m</b> (\u0394 +520 m)') >= 0 &&
    altRow.indexOf('103/220 celle') >= 0 && altRow.indexOf('30,8 mm SWE') >= 0 &&
    altRow.indexOf('4,9 mm/h') >= 0 &&
    altRow.indexOf('Con precipitazioni intense (4,9 mm/h) la neve nel modello arriva 520 m pi\u00f9 in basso della quota FL\u2212500 (680 m)') >= 0);
  const noSnowRow = ctx.fmSnowSectorRowHtml(SICILIA_1_1);
  ok('C8: settore senza neve (0 celle) -> "n.d." e nessun valore neve inventato',
    noSnowRow.indexOf('n.d.') >= 0 && noSnowRow.indexOf('nessuna neve nel modello') >= 0 &&
    noSnowRow.indexOf('0/44 celle') >= 0 && noSnowRow.indexOf('160') < 0 && noSnowRow.indexOf('680') < 0 &&
    !/has-snow/.test(noSnowRow));
  ok('C9: URL sectors.json dal contratto + cache-busting ?v=<run_id>',
    ctx.fmSnowSectorsUrl('italia', '20261229T000000Z') ===
    'https://raw.githubusercontent.com/meteoriskitalia-netizen/MeteoRisk-Light-v2/refs/heads/fm2-rendered/data/fm2-rendered/italia/ecmwf_ifs025/runs/20261229T000000Z/__precip_snow_daily/sectors.json?v=20261229T000000Z',
    ctx.fmSnowSectorsUrl('italia', '20261229T000000Z'));

  // D: attivazione -> Giorni di default, preset, pannello
  ctx.snowMapActivate();
  ok('D0: attivazione -> Giorni di default, preset ECMWF/Italia, pannello aperto',
    ctx.snowMode === 'daily' && ctx.fmVariable === '__precip_snow_daily' &&
    ctx.fmDomain === 'ecmwf_ifs025' && ctx.fmRegion === 'italy' && ctx.snowMapActive === true);
  ok('D1: fmRenderRegionId() = italia (presupposto del test) e titolo "Giorni (accumulo 24 h)"',
    ctx.fmRenderRegionId() === 'italia' && /Piogge previste/.test(env.byId['fm-panel-title'].textContent) &&
    /Giorni \(accumulo 24 h\)/.test(env.byId['fm-panel-title'].textContent),
    env.byId['fm-panel-title'].textContent);
  ok('D2: classi pannello fm-snow-preset + fm-snow-daily; toggle e chip visibili',
    env.byId['forecast-maps-panel'].classList.contains('fm-snow-preset') &&
    env.byId['forecast-maps-panel'].classList.contains('fm-snow-daily') &&
    env.byId['fm-snow-modes'].hidden === false &&
    env.byId['fm-snow-days'].hidden === false &&
    env.byId['fm-snow-sectors'].hidden === false);
  ok('D3: bottone Giorni attivo, Orario no',
    env.byId['fm-snow-mode-daily'].classList.contains('active') &&
    env.byId['fm-snow-mode-daily'].getAttribute('aria-pressed') === 'true' &&
    !env.byId['fm-snow-mode-hourly'].classList.contains('active'));

  // popola tempi (timeline g0 = 12 giorni) -> chip + fetch sectors una volta
  ctx.fmIdx = 0;
  ctx.fmPopulateTimes(ctx.fmDisplayValidTimes());
  const daysHtml = env.byId['fm-snow-days'].innerHTML;
  ok('D4: 12 chip giorno con etichette dal token (mar 29/12 ... sab 9/1)',
    (daysHtml.match(/<button type="button" class="fm-snow-day/g) || []).length === 12 &&
    daysHtml.indexOf('data-date="2026-12-29"') >= 0 && daysHtml.indexOf('mar 29/12') >= 0 &&
    daysHtml.indexOf('data-date="2027-01-09"') >= 0 && daysHtml.indexOf('sab 9/1') >= 0);
  ok('D5: chip oggi evidenziato (is-today) e 29/12 attivo di default (fmIdx=0)',
    /class="fm-snow-day active is-today"[^>]*data-date="2026-12-29"/.test(daysHtml));
  ok('D6: fetch sectors.json UNA volta, URL del run corrente con ?v=',
    env.fetchCalls.length === 1 &&
    env.fetchCalls[0].url.endsWith('/italia/ecmwf_ifs025/runs/20261229T000000Z/__precip_snow_daily/sectors.json?v=20261229T000000Z'),
    env.fetchCalls.map((c) => c.url).join(' | '));

  await flush();
  const html29 = env.byId['fm-snow-sectors'].innerHTML;
  ok('D7: giorno 29/12 -> tabella con Nord n.d. (0 celle) e Sicilia n.d.',
    html29.indexOf('data-date="2026-12-29"') >= 0 && html29.indexOf('n.d.') >= 0 &&
    /Nord[\s\S]{0,120}n\.d\./.test(html29));
  ok('D8: chip 29/12 marcato parziale dopo sectors.json (days[].partial)',
    /class="fm-snow-day is-partial"[^>]*data-date="2026-12-29"|class="fm-snow-day active is-today is-partial"[^>]*data-date="2026-12-29"/.test(env.byId['fm-snow-days'].innerHTML) &&
    env.byId['fm-time-display'].textContent.indexOf('parziale') >= 0,
    env.byId['fm-time-display'].textContent);

  // click sul 1/1 (indice 3)
  ctx.snowDaySelect(3);
  ok('D9: click 1/1 -> fmIdx=3, rebuild del layer richiesto, nessun nuovo fetch settori',
    ctx.fmIdx === 3 && env.rebuilds >= 1 && env.fetchCalls.length === 1);
  ok('D10: chip 1/1 attivo, data-date 2027-01-01, time display "4/12 · ven 1/1"',
    /class="fm-snow-day active"[^>]*data-date="2027-01-01"/.test(env.byId['fm-snow-days'].innerHTML) &&
    env.byId['fm-time-display'].textContent === '4/12 \u00b7 ven 1/1',
    env.byId['fm-time-display'].textContent);
  const html11 = env.byId['fm-snow-sectors'].innerHTML;
  ok('D11: tabella 1/1: Nord 103/220 celle, 160 m, 680 m, Delta +520 m, 30,8 mm SWE, 4,9 mm/h',
    html11.indexOf('data-date="2027-01-01"') >= 0 &&
    html11.indexOf('neve nel modello fino a <b>160 m</b>') >= 0 &&
    html11.indexOf('quota FL\u2212500 l\u00ec: <b>680 m</b> (\u0394 +520 m)') >= 0 &&
    html11.indexOf('103/220 celle') >= 0 && html11.indexOf('30,8 mm SWE') >= 0 &&
    html11.indexOf('4,9 mm/h') >= 0);
  ok('D12: tabella 1/1: avviso intense su Nord + dichiarazione snow_fraction + ARPAV/ARPA Piemonte/MeteoSwiss',
    html11.indexOf('Con precipitazioni intense (4,9 mm/h) la neve nel modello arriva 520 m pi\u00f9 in basso della quota FL\u2212500 (680 m)') >= 0 &&
    /snow_fraction del modello/.test(html11) && /non \u00e8 una previsione fisica validata/.test(html11) &&
    html11.indexOf('ARPAV, ARPA Piemonte e MeteoSwiss') >= 0);
  ok('D13: tabella 1/1: nota "Quota FL-500 ±300 m; etichette isolinee ogni 100 m (maggiori 500 m)"',
    html11.indexOf('Quota FL\u2212500 \u00b1300 m; etichette isolinee ogni 100 m (maggiori 500 m)') >= 0);
  {
    const sarda = html11.slice(html11.indexOf('data-sector="Sardegna"'), html11.indexOf('fm-snow-notes'));
    ok('D14: tabella 1/1: Sicilia 0 celle = n.d., Sardegna Delta +150 m SENZA avviso intense',
      /data-sector="Sicilia"[\s\S]{0,260}n\.d\./.test(html11) &&
      sarda.indexOf('\u0394 +150 m') >= 0 && sarda.indexOf('precipitazioni intense') < 0);
  }
  ok('D15: ordine aree = sectors.json (Nord, Centro Tirreno, Centro Adriatico, Sud, Sicilia, Sardegna)',
    (() => {
      const order = [...html11.matchAll(/data-sector="([^"]+)"/g)].map((m) => m[1]);
      return JSON.stringify(order) === JSON.stringify(SECTORS);
    })());
  ok('D16: niente link/valori inventati: 6 righe (una per macro-area)',
    (html11.match(/class="fm-snow-sec /g) || []).length === 6);

  // legenda Giorni
  ctx.fmVariable = '__precip_snow_daily';
  ctx.fmUpdateLegend();
  const legD = env.byId['fm-legend'].innerHTML;
  ok('D17: legenda Giorni: Pioggia accumulata 24 h (mm / 24 h, 200), Neve accumulata 24 h, 2 barre',
    legD.indexOf('Pioggia accumulata 24 h') >= 0 && legD.indexOf('mm / 24 h') >= 0 &&
    legD.indexOf('>200<') >= 0 && legD.indexOf('Neve accumulata 24 h') >= 0 &&
    (legD.match(/fm-legend-bar/g) || []).length === 2);
  ok('D18: legenda Giorni: isolinee ogni 100 m (maggiori 500 m), ±300 m e stima, fonte',
    legD.indexOf('ogni 100 m (maggiori ogni 500 m)') >= 0 &&
    legD.indexOf('\u00b1300 m') >= 0 && legD.indexOf('stima') >= 0 &&
    legD.indexOf('ECMWF IFS 0.025 via Open-Meteo') >= 0);

  // ---------- E. TOGGLE ORARIO / GIORNI ----------
  ctx.snowModeSet('hourly');
  ok('E1: toggle Orario -> __precip_snowlevel, titolo Orario, classe daily rimossa',
    ctx.snowMode === 'hourly' && ctx.fmVariable === '__precip_snowlevel' &&
    /Orario/.test(env.byId['fm-panel-title'].textContent) &&
    !env.byId['forecast-maps-panel'].classList.contains('fm-snow-daily') &&
    env.byId['fm-snow-days'].hidden === true && env.byId['fm-snow-sectors'].hidden === true);
  ok('E2: toggle Orario -> bottone Orario attivo, Giorni no',
    env.byId['fm-snow-mode-hourly'].classList.contains('active') &&
    !env.byId['fm-snow-mode-daily'].classList.contains('active'));
  ok('E3: toggle Orario -> chip/settori svuotati, nessun fetch settori aggiuntivo',
    env.byId['fm-snow-days'].innerHTML === '' && env.byId['fm-snow-sectors'].innerHTML === '' &&
    env.fetchCalls.length === 1);
  ctx.fmUpdateLegend();
  const legH = env.byId['fm-legend'].innerHTML;
  ok('E4: legenda Orario: Pioggia (passo) + Neve + isolinee 100 m, senza "accumulata 24 h"',
    legH.indexOf('Pioggia') >= 0 && legH.indexOf('Neve') >= 0 &&
    legH.indexOf('ogni 100 m (maggiori ogni 500 m)') >= 0 &&
    legH.indexOf('accumulata 24 h') < 0);
  ctx.snowModeSet('daily');
  ok('E5: toggle Giorni -> torna a __precip_snow_daily, chip e settori di nuovo visibili',
    ctx.snowMode === 'daily' && ctx.fmVariable === '__precip_snow_daily' &&
    env.byId['forecast-maps-panel'].classList.contains('fm-snow-daily') &&
    env.byId['fm-snow-days'].hidden === false && env.byId['fm-snow-sectors'].hidden === false &&
    /Giorni \(accumulo 24 h\)/.test(env.byId['fm-panel-title'].textContent));

  // ---------- F. PRELOAD ESCLUSO ----------
  ok('F1: fmPreloadQueue con __precip_snow_daily restituisce [] (nessun frame giornaliero in coda)',
    Array.isArray(ctx.fmPreloadQueue([{ run_id: 'r', valid_time: '2026-12-29T00:00Z' }], 'r', 0, 1, '__precip_snow_daily')) &&
    ctx.fmPreloadQueue([{ run_id: 'r' }], 'r', 0, 1, '__precip_snow_daily').length === 0);
  ok('F2: fmPreloadQueue con __precip_snowlevel (orario) invariato (non vuoto)',
    ctx.fmPreloadQueue([{ run_id: 'r' }, { run_id: 'r' }], 'r', 0, 2, '__precip_snowlevel').length === 2);
  const beforePreload = env.fetchCalls.length;
  ctx.fmVariable = '__precip_snow_daily';
  ctx.fmStartPreload();
  ok('F3: fmStartPreload in modalita\' Giorni non parte (nessun fetch/preload)',
    env.fetchCalls.length === beforePreload && ctx.fmPreloadActive !== true);
  ctx.fmVariable = '__precip_snow_daily';
  ctx.fmWarmWebpNext();
  ok('F4: fmWarmWebpNext non riscalda il giorno successivo in modalita\' Giorni (guardia presente)',
    /function fmWarmWebpNext\(\) \{[\s\S]{0,220}FM_SYNTH_PRECIP_SNOW_DAILY\) return;/.test(src));
  ok('F5: fmStartPlay non anima in modalita\' Giorni (guardia presente)',
    /function fmStartPlay\(\) \{[\s\S]{0,120}FM_SYNTH_PRECIP_SNOW_DAILY\) return;/.test(src));
}

// ---------- G. FALLBACK 404 / MALFORMATO / RETE ----------
async function fallbackScenario(label, fetchImpl, expectCalls = 1) {
  const env = makeEnv(fetchImpl);
  const ctx = env.ctx;
  ctx.snowMapActivate();
  ctx.fmIdx = 0;
  ctx.fmPopulateTimes(ctx.fmDisplayValidTimes());
  await flush();
  const html = env.byId['fm-snow-sectors'].innerHTML;
  ok(label + ': solo "Tabella settori non disponibile", nessun valore inventato',
    env.fetchCalls.length === expectCalls &&
    html.indexOf('Tabella settori non disponibile') >= 0 &&
    html.indexOf('Nord') < 0 && html.indexOf('160 m') < 0 && html.indexOf('680') < 0 &&
    /data-state="error"/.test(html), html.slice(0, 160));
  return { env, ctx };
}
{
  await fallbackScenario('G1: 404', () => Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) }));
  await fallbackScenario('G2: malformato (schema errato)', () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ schema: 'altro', rows: [] }) }));
  await fallbackScenario('G3: errore rete', () => Promise.reject(new Error('rete')));
  await fallbackScenario('G4: JSON non valido', () => Promise.resolve({ ok: true, status: 200, json: () => Promise.reject(new SyntaxError('bad json')) }));
}

// ---------- H. RELEASE ATTIVA 1.3.2.25 (BUILD 288; lo storico 1.3.2.24 resta) ----------
{
  const APP_VER = appVersion();
  const APP_FILE = appHtmlName();
  ok('H1: versione attiva 1.3.2.25, file mri-light-1.3.2.25.html, VERSION head BUILD=288',
    APP_VER === '1.3.2.25' && APP_FILE === 'mri-light-1.3.2.25.html' &&
    src.includes("const APP_VERSION = '1.3.2.25';") &&
    src.includes("const APP_RELEASE_DATE = '2026-12-29';") &&
    /^VERSION=1\.3\.2\.25\nBUILD=288\nDATE=2026-12-29\nAPP_FILE=mri-light-1\.3\.2\.25\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.25\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=288\nRELEASE_TYPE=release\nDATE=2026-12-29\nNOTE=Release 1\.3\.2\.25 BUILD=288/.test(versionSrc));
  ok('H2: sw.js CACHE_NAME = mri-1.3.2.25; 1.3.2.24 rimosso; changelog 1.3.2.24 e 1.3.2.25 presenti',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.25';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.24.html')) &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.25.html')) &&
    /\{ version: '1\.3\.2\.24', date: '2026-12-29', changes: \[/.test(src) &&
    /\{ version: '1\.3\.2\.25', date: '2026-12-29', changes: \[/.test(src) &&
    /DOMINIO MARE NELLA MAPPA DEI RISCHI/.test(src) &&
    /AUDIT DELLA SINTESI PREVISIONALE/.test(src) &&
    /FIX TEMPERATURE AREE E GELATE/.test(src));
  ok('H3: VERSION conserva lo storico 1.3.2.17 (blocco e changelog restano)',
    /VERSION=1\.3\.2\.17\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=280/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.17', date: '2026-12-29', changes: \[/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
