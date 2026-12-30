#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - PIOGGE PREVISTE MULTIMODELLO (client).
//
// COSA COPRE:
//   A) struttura: selettore #fm-snow-model-select nel pannello preset (visibile
//      solo per Piogge previste, non e' il selettore dominio generico FM2),
//      6 opzioni (ECMWF default, ICON-EU, ICON globale, ARPEGE 0.25,
//      NCEP GFS 0.013 "solo accumulo, senza quota neve", ICON-D2 "solo a nord
//      di 43,18N / parziale"), ncep_gfs025 escluso (nessun campo precipitazione);
//   B) helper puri: tabella modelli, titolo/fonte/nota dinamici, parita' ECMWF
//      (titolo, nota, fonte, righe settori identiche a prima);
//   C) flusso VM: default ECMWF -> ICON-EU -> ICON-D2 (fuori dominio/parziali/
//      coverage_fraction/domain_coverage) -> ritorno ECMWF da cache per dominio
//      -> NCEP GFS 0.013 (solo accumulo senza quota neve: quota n.d. mai 0,
//      niente isolinee quota, Orario assente dichiarato) -> modello senza
//      composito (assenza dichiarata, nessun fallback, nessun fetch) -> Orario
//      -> deattivazione (reset default);
//   D) wiring statico e release attiva 1.3.2.39 BUILD 302.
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
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` - ${String(detail).slice(0, 400)}` : ''}`);
  if (!cond) failures++;
}

const SECTORS = ['Nord', 'Centro Tirreno', 'Centro Adriatico', 'Sud', 'Sicilia', 'Sardegna'];
const RUN_EC = '20261229T000000Z';
const RUN_EU = '20261230T060000Z';
const RUN_D2 = '20261230T090000Z';
const RUN_ICON = '20261230T060000Z';
const RUN_ARP = '20261230T060000Z';
const RUN_GFS = '20261230T060000Z';
const DAYS_EC = ['2026-12-29T00:00Z', '2026-12-30T00:00Z', '2026-12-31T00:00Z', '2027-01-01T00:00Z',
  '2027-01-02T00:00Z', '2027-01-03T00:00Z', '2027-01-04T00:00Z', '2027-01-05T00:00Z',
  '2027-01-06T00:00Z', '2027-01-07T00:00Z', '2027-01-08T00:00Z', '2027-01-09T00:00Z'];

// ---------- FIXTURE righe (valori reali schema server) ----------
function ecRow(date, sector, over = {}) {
  return Object.assign({
    date, sector, hours_covered: 24, expected_hours: 24, partial: false,
    cells: 44, cells_total: 44, cells_observed: 44, cells_observed_full: 44,
    cells_partial_data: 0, cells_no_data: 0, cells_outside_domain: 0,
    coverage_fraction: 1.0, outside_domain: false, partial_domain: false, null_reason: null,
    snow_cells: 0, rain_cells: 0, rain_mean_mm: 0, rain_mm_area_total: 0, snow_mm_area_total: 0,
    max_snow_mm: 0, max_rain_mm: 0, max_rate_mm_h: 0, max_snow_rate_mm_h: 0,
    snow_min_altitude_m: null, sl_min_on_snow_m: null, sl_min_at_lowest_snow_cell_m: null,
    lowest_snow_cell_dz_sl_minus_alt: null,
  }, over);
}
const EC_NORD_29 = ecRow('2026-12-29', 'Nord', { cells: 220, cells_total: 220, cells_observed: 220, hours_covered: 23, partial: true });
const EC_NORD_1_1 = ecRow('2027-01-01', 'Nord', {
  cells: 220, cells_total: 220, cells_observed: 220, snow_cells: 103, rain_cells: 189,
  max_snow_mm: 30.8, max_rate_mm_h: 4.87, snow_min_altitude_m: 160,
  sl_min_on_snow_m: 37, sl_min_at_lowest_snow_cell_m: 680, lowest_snow_cell_dz_sl_minus_alt: 520,
});
const EC_SECTORS = {
  schema: 'meteorisk.precip_snow_daily/1', domain: 'ecmwf_ifs025', region: 'italia',
  reference_time: '2026-12-29T00:00:00Z', run_id: RUN_EC, sectors: SECTORS,
  days: [
    { date: '2026-12-29', token: '2026-12-29T00:00Z', file: '2026-12-29T0000.webp', hours_covered: 23, expected_hours: 24, partial: true, steps: [] },
    { date: '2027-01-01', token: '2027-01-01T00:00Z', file: '2027-01-01T0000.webp', hours_covered: 24, expected_hours: 24, partial: false, steps: [] },
  ],
  omitted_days: [],
  rows: [
    EC_NORD_29, ...SECTORS.slice(1).map((s) => ecRow('2026-12-29', s)),
    EC_NORD_1_1, ...SECTORS.slice(1).map((s) => ecRow('2027-01-01', s)),
  ],
};
// ICON-EU: run 2026-12-30T06Z, giorno 31/12 completo (valori reali daily_real.json)
function euRow(sector, over = {}) {
  const cells = { Nord: 3536, 'Centro Tirreno': 1369, 'Centro Adriatico': 687, Sud: 1574, Sicilia: 673, Sardegna: 653 }[sector];
  return ecRow('2026-12-31', sector, Object.assign({
    cells, cells_total: cells, cells_observed: cells, cells_observed_full: cells,
    snow_cells: 0, max_rate_mm_h: sector === 'Nord' ? 10.0 : (sector === 'Centro Tirreno' ? 12.6 : 5.5),
  }, over));
}
const EU_SECTORS = {
  schema: 'meteorisk.precip_snow_daily/1', domain: 'dwd_icon_eu', region: 'italia',
  reference_time: '2026-12-30T06:00:00Z', run_id: RUN_EU, sectors: SECTORS,
  days: [{ date: '2026-12-31', token: '2026-12-31T00:00Z', file: '2026-12-31T0000.webp', hours_covered: 24, expected_hours: 24, partial: false, steps: [] }],
  omitted_days: [],
  domain_coverage: { complete: true, sectors_outside_bbox: [], sectors_partial_bbox: [] },
  rows: [
    euRow('Nord', { snow_cells: 974, rain_cells: 2687, max_snow_mm: 49.6, max_rain_mm: 84.6,
      snow_min_altitude_m: 575, sl_min_on_snow_m: 213, sl_min_at_lowest_snow_cell_m: 739,
      lowest_snow_cell_dz_sl_minus_alt: 164 }),
    euRow('Centro Tirreno'), euRow('Centro Adriatico'), euRow('Sud'), euRow('Sicilia'), euRow('Sardegna'),
  ],
};
// ICON-D2: run 2026-12-30T09Z, giorno 31/12 parziale 9 h (valori reali daily_real.json)
const D2_COVERAGE = {
  complete: false,
  sectors_outside_bbox: ['Sud', 'Sicilia', 'Sardegna'],
  sectors_partial_bbox: ['Centro Tirreno', 'Centro Adriatico'],
  sector_cells_in_region: { Nord: 34550, 'Centro Tirreno': 5074, 'Centro Adriatico': 1741, Sud: 0, Sicilia: 0, Sardegna: 0 },
  sector_cells_total: { Nord: 34550, 'Centro Tirreno': 13401, 'Centro Adriatico': 6727, Sud: 15398, Sicilia: 6545, Sardegna: 6369 },
  sector_cells_outside_bbox: { Nord: 0, 'Centro Tirreno': 8327, 'Centro Adriatico': 4986, Sud: 15398, Sicilia: 6545, Sardegna: 6369 },
};
const D2_NORD = ecRow('2026-12-31', 'Nord', {
  hours_covered: 9, partial: true, cells: 34550, cells_total: 34550, cells_observed: 34550,
  cells_observed_full: 34550, snow_cells: 7973, rain_cells: 26577, max_snow_mm: 29.2,
  max_rate_mm_h: 3.0, snow_min_altitude_m: 508, sl_min_on_snow_m: 400,
  sl_min_at_lowest_snow_cell_m: 600, lowest_snow_cell_dz_sl_minus_alt: 92,
});
const D2_CT = ecRow('2026-12-31', 'Centro Tirreno', {
  hours_covered: 9, partial: true, cells: 5074, cells_total: 13401, cells_observed: 2436,
  cells_observed_full: 2436, cells_no_data: 2638, cells_outside_domain: 8327,
  coverage_fraction: 0.1818, partial_domain: true, max_rate_mm_h: 4.2, rain_cells: 2436,
});
const D2_CA = ecRow('2026-12-31', 'Centro Adriatico', {
  hours_covered: 9, partial: true, cells: 1741, cells_total: 6727, cells_observed: 598,
  cells_observed_full: 598, cells_no_data: 1143, cells_outside_domain: 4986,
  coverage_fraction: 0.0889, partial_domain: true, max_rate_mm_h: 3.1, rain_cells: 598,
});
function d2Outside(sector, total) {
  return ecRow('2026-12-31', sector, {
    hours_covered: 9, partial: true, cells: 0, cells_total: total, cells_observed: 0,
    cells_observed_full: 0, cells_no_data: 0, cells_outside_domain: total,
    coverage_fraction: 0.0, outside_domain: true, partial_domain: false, null_reason: 'outside_domain',
    snow_cells: null, rain_cells: null, snow_min_altitude_m: null, max_snow_mm: null,
    max_rate_mm_h: null, sl_min_on_snow_m: null, sl_min_at_lowest_snow_cell_m: null,
    lowest_snow_cell_dz_sl_minus_alt: null,
  });
}
const D2_SECTORS = {
  schema: 'meteorisk.precip_snow_daily/1', domain: 'dwd_icon_d2', region: 'italia',
  reference_time: '2026-12-30T09:00:00Z', run_id: RUN_D2, sectors: SECTORS,
  days: [{ date: '2026-12-31', token: '2026-12-31T00:00Z', file: '2026-12-31T0000.webp', hours_covered: 9, expected_hours: 24, partial: true, steps: [] }],
  omitted_days: [], domain_coverage: D2_COVERAGE,
  rows: [D2_NORD, D2_CT, D2_CA, d2Outside('Sud', 15398), d2Outside('Sicilia', 6545), d2Outside('Sardegna', 6369)],
};
// NCEP GFS 0.013 (1.3.2.39): SOLO accumulo pioggia/neve, SENZA quota neve
// (nessun campo sl_*/snow_min_altitude/lowest_snow_cell_dz_sl_minus_alt).
function gfsRow(sector, over = {}) {
  return ecRow('2026-12-31', sector, Object.assign({
    cells: 100, cells_total: 100, cells_observed: 100,
    snow_cells: 0, max_snow_mm: 0, max_rate_mm_h: 0,
    snow_min_altitude_m: null, sl_min_on_snow_m: null,
    sl_min_at_lowest_snow_cell_m: null, lowest_snow_cell_dz_sl_minus_alt: null,
  }, over));
}
const GFS_NORD = gfsRow('Nord', { snow_cells: 40, rain_cells: 60, max_snow_mm: 12.5, max_rate_mm_h: 2.5 });
const GFS_SECTORS = {
  schema: 'meteorisk.precip_snow_daily/1', domain: 'ncep_gfs013', region: 'italia',
  reference_time: '2026-12-30T06:00:00Z', run_id: RUN_GFS, sectors: SECTORS,
  days: [{ date: '2026-12-31', token: '2026-12-31T00:00Z', file: '2026-12-31T0000.webp', hours_covered: 24, expected_hours: 24, partial: false, steps: [] }],
  omitted_days: [], domain_coverage: { complete: true, sectors_outside_bbox: [], sectors_partial_bbox: [] },
  rows: [GFS_NORD, ...SECTORS.slice(1).map((s) => gfsRow('2026-12-31', s))],
};
const ARP_SECTORS = {
  schema: 'meteorisk.precip_snow_daily/1', domain: 'meteofrance_arpege_world025', region: 'italia',
  reference_time: '2026-12-30T06:00:00Z', run_id: RUN_ARP, sectors: SECTORS,
  days: [{ date: '2026-12-31', token: '2026-12-31T00:00Z', file: '2026-12-31T0000.webp', hours_covered: 24, expected_hours: 24, partial: false, steps: [] }],
  omitted_days: [], domain_coverage: { complete: true, sectors_outside_bbox: [], sectors_partial_bbox: [] },
  rows: SECTORS.map((s) => ecRow('2026-12-31', s, { cells: 100, cells_total: 100, cells_observed: 100 })),
};

// ---------- A. STRUTTURA STATICA ----------
{
  const selBlock = (src.match(/<select id="fm-snow-model-select"[\s\S]*?<\/select>/) || [''])[0];
  ok('A1: select #fm-snow-model-select presente nel pannello preset, onchange=snowModelChanged(this.value)',
    /<select id="fm-snow-model-select"[^>]*onchange="snowModelChanged\(this\.value\)"/.test(src));
  const vals = [...selBlock.matchAll(/<option value="([^"]+)"/g)].map((m) => m[1]);
  ok('A2: 6 opzioni modello nell\'ordine ECMWF(default), ICON-EU, ICON globale, ARPEGE 0.25, NCEP GFS 0.013, ICON-D2',
    JSON.stringify(vals) === JSON.stringify(['ecmwf_ifs025', 'dwd_icon_eu', 'dwd_icon', 'meteofrance_arpege_world025', 'ncep_gfs013', 'dwd_icon_d2']), vals.join(','));
  ok('A3: ncep_gfs013 nel selettore con etichetta "solo accumulo, senza quota neve"; NCEP GFS 0.025 escluso e dichiarato nel tooltip',
    /<option value="ncep_gfs013"[^>]*>NCEP GFS 0\.013 \(solo accumulo, senza quota neve\)<\/option>/.test(selBlock) &&
    !/value="ncep_gfs025"/.test(selBlock) &&
    /title="[^"]*GFS 0\.025 escluso: il modello non fornisce campi precipitazione[^"]*"/.test(selBlock));
  ok('A4: opzione ICON-D2 con etichetta "solo a nord di 43,18N (parziale)" e default ECMWF',
    /value="dwd_icon_d2">DWD ICON-D2[\s\S]{0,80}43,18&deg;N \(parziale\)</.test(selBlock) &&
    /value="ecmwf_ifs025">ECMWF IFS 0\.025 \(default\)</.test(selBlock));
  ok('A5: il selettore generico dominio/variabile/area resta nascosto in preset (.fm-snow-preset .fm-row)',
    /#forecast-maps-panel\.fm-snow-preset \.fm-row \{ display: none; \}/.test(src));
  const rowEl = (src.match(/<label id="fm-snow-model-row"[^>]*>/) || [''])[0];
  ok('A6: riga modello dedicata (#fm-snow-model-row, classe fm-snow-model, hidden di default) distinta da .fm-row',
    /id="fm-snow-model-row" class="fm-snow-model"/.test(rowEl) && /hidden/.test(rowEl) &&
    /\.fm-snow-model\[hidden\] \{ display: none; \}/.test(src));
  const jsModels = (src.match(/var FM_SNOW_MODELS = \[[\s\S]*?\];/) || [''])[0];
  ok('A7: FM_SNOW_MODELS in JS: 6 domini, ncep_gfs013 snowlevel:false, ncep_gfs025 assente, dwd_icon_d2 partial:true',
    (jsModels.match(/\{ id: '/g) || []).length === 6 && !/ncep_gfs025/.test(jsModels) &&
    /id: 'ncep_gfs013', label: 'NCEP GFS 0\.013', short: 'GFS 0\.013', source: 'NCEP GFS 0\.013', partial: false, snowlevel: false/.test(jsModels) &&
    /id: 'dwd_icon_d2', label: 'DWD ICON-D2', short: 'ICON-D2', source: 'DWD ICON-D2', partial: true, snowlevel: true/.test(jsModels));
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
    appendChild() {}, removeAttribute() {}, querySelectorAll() { return []; },
  }, extra);
}

function dayFrames(tokens, runId) {
  return tokens.map((t) => ({ valid_time: t, run_id: runId, bucket: 0, file: t.slice(0, 10) + 'T0000.webp', projection: 'mercator' }));
}
function hourFrames(tokens, runId) {
  return tokens.map((t) => ({ valid_time: t, run_id: runId, bucket: 0, file: t.replace(/[-:]/g, '').replace('Z', '') + '.webp', projection: 'mercator' }));
}
function domainVars(daily, hourly) {
  return { __precip_snow_daily: { group: daily }, __precip_snowlevel: { group: hourly } };
}
function idxVar(dir, tokens) {
  return { unit: 'mm', dir, themes: { light: { count: tokens.length, valid_times: tokens, dir, manifest: null } } };
}
function runRec(id, ref) {
  return { id, reference_time: ref, variables: {}, bounds: [[35.5, 6.5], [47.5, 19]], frames_available: 10, expected_frames: 10 };
}

function makeEnv(fetchImpl) {
  const byId = {
    'forecast-maps-panel': makeEl(),
    'fm-panel-title': makeEl({ textContent: 'Mappe previsionali' }),
    'fm-snow-modes': makeEl({ hidden: true }),
    'fm-snow-mode-daily': makeEl(),
    'fm-snow-mode-hourly': makeEl(),
    'fm-snow-model-row': makeEl({ hidden: true }),
    'fm-snow-model-select': makeEl({ value: 'ecmwf_ifs025' }),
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
    setInterval() { return 0; }, clearInterval() {}, setTimeout() { return 0; }, clearTimeout() {},
    AbortController: undefined,
    console,
  };
  vm.runInNewContext(moduleSrc, ctx, { filename: 'forecastMaps.js' });
  const loadCalls = [];
  ctx.toggleForecastMaps = function () { byId['forecast-maps-panel'].classList.add('active'); };
  ctx.fmPopulateDomains = function () {};
  ctx.fmLoadDomain = function (d) { loadCalls.push(d); };
  // timeline multi-dominio: ecmwf/eu/d2/arpege con i compositi, dwd_icon SENZA
  ctx.fmTimeline = {
    file_base: 'data/fm2-rendered/italia/', file_template: '<dominio>/runs/<run_id>/<variabile>/<file>',
    domains: {
      ecmwf_ifs025: {
        current_run: RUN_EC, runs: [{ run_id: RUN_EC, reference_time: '2026-12-29T00:00:00Z' }],
        variables: domainVars('g_ec_d', 'g_ec_h'),
        timeline_groups: {
          g_ec_d: { timeline: dayFrames(DAYS_EC, RUN_EC) },
          g_ec_h: { timeline: hourFrames(['2026-12-29T03:00Z', '2026-12-29T06:00Z', '2026-12-29T09:00Z'], RUN_EC) },
        },
      },
      dwd_icon_eu: {
        current_run: RUN_EU, runs: [{ run_id: RUN_EU, reference_time: '2026-12-30T06:00:00Z' }],
        variables: domainVars('g_eu_d', 'g_eu_h'),
        timeline_groups: {
          g_eu_d: { timeline: dayFrames(['2026-12-31T00:00Z'], RUN_EU) },
          g_eu_h: { timeline: hourFrames(['2026-12-30T07:00Z', '2026-12-30T10:00Z'], RUN_EU) },
        },
      },
      dwd_icon_d2: {
        current_run: RUN_D2, runs: [{ run_id: RUN_D2, reference_time: '2026-12-30T09:00:00Z' }],
        variables: domainVars('g_d2_d', 'g_d2_h'),
        timeline_groups: {
          g_d2_d: { timeline: dayFrames(['2026-12-31T00:00Z'], RUN_D2) },
          g_d2_h: { timeline: hourFrames(['2026-12-30T10:00Z'], RUN_D2) },
        },
      },
      meteofrance_arpege_world025: {
        current_run: RUN_ARP, runs: [{ run_id: RUN_ARP, reference_time: '2026-12-30T06:00:00Z' }],
        variables: domainVars('g_arp_d', 'g_arp_h'),
        timeline_groups: {
          g_arp_d: { timeline: dayFrames(['2026-12-31T00:00Z'], RUN_ARP) },
          g_arp_h: { timeline: hourFrames(['2026-12-30T07:00Z'], RUN_ARP) },
        },
      },
      ncep_gfs013: {
        current_run: RUN_GFS, runs: [{ run_id: RUN_GFS, reference_time: '2026-12-30T06:00:00Z' }],
        variables: { __precip_snow_daily: { group: 'g_gfs_d' } },
        timeline_groups: {
          g_gfs_d: { timeline: dayFrames(['2026-12-31T00:00Z'], RUN_GFS) },
        },
      },
      dwd_icon: {
        current_run: RUN_ICON, runs: [{ run_id: RUN_ICON, reference_time: '2026-12-30T06:00:00Z' }],
        variables: {}, timeline_groups: {},
      },
    },
  };
  ctx.fmTimelineRegion = 'italia';
  const idxDomains = {};
  idxDomains.ecmwf_ifs025 = {
    current_run: RUN_EC, runs: [runRec(RUN_EC, '2026-12-29T00:00:00Z')],
    variables: {
      __precip_snow_daily: idxVar('ecmwf_ifs025/runs/' + RUN_EC + '/__precip_snow_daily', DAYS_EC),
      __precip_snowlevel: idxVar('ecmwf_ifs025/runs/' + RUN_EC + '/__precip_snowlevel', ['2026-12-29T03:00Z']),
    },
  };
  idxDomains.dwd_icon_eu = {
    current_run: RUN_EU, runs: [runRec(RUN_EU, '2026-12-30T06:00:00Z')],
    variables: {
      __precip_snow_daily: idxVar('dwd_icon_eu/runs/' + RUN_EU + '/__precip_snow_daily', ['2026-12-31T00:00Z']),
    },
  };
  idxDomains.dwd_icon_d2 = {
    current_run: RUN_D2, runs: [runRec(RUN_D2, '2026-12-30T09:00:00Z')],
    variables: {
      __precip_snow_daily: idxVar('dwd_icon_d2/runs/' + RUN_D2 + '/__precip_snow_daily', ['2026-12-31T00:00Z']),
    },
  };
  idxDomains.meteofrance_arpege_world025 = {
    current_run: RUN_ARP, runs: [runRec(RUN_ARP, '2026-12-30T06:00:00Z')],
    variables: {
      __precip_snow_daily: idxVar('meteofrance_arpege_world025/runs/' + RUN_ARP + '/__precip_snow_daily', ['2026-12-31T00:00Z']),
    },
  };
  idxDomains.ncep_gfs013 = {
    current_run: RUN_GFS, runs: [runRec(RUN_GFS, '2026-12-30T06:00:00Z')],
    variables: {
      __precip_snow_daily: idxVar('ncep_gfs013/runs/' + RUN_GFS + '/__precip_snow_daily', ['2026-12-31T00:00Z']),
    },
  };
  idxDomains.dwd_icon = { current_run: RUN_ICON, runs: [runRec(RUN_ICON, '2026-12-30T06:00:00Z')], variables: {} };
  ctx.fmWebpIndex = { generated_at: '2026-12-30T12:00:00Z', domains: idxDomains };
  ctx.fmWebpIndexRegion = 'italia';
  ctx.fmMeta = { valid_times: ['2026-12-29T03:00Z', '2026-12-29T06:00Z', '2026-12-29T09:00Z'], reference_time: '2026-12-29T00:00:00Z' };
  ctx.fmDomain = 'dwd_icon_eu';
  ctx.fmVariable = 'temperature_2m';
  ctx.fmRegion = 'europe';
  ctx.fmRegionUserChosen = true;
  ctx.fmSelectedRunId = '20261217T120000Z';
  ctx.fmRunManual = true;
  ctx.currentMetric = 'precip_snow';
  ctx.fmSnowTodayKey = function () { return '2026-12-30'; };
  return { ctx, byId, tc, fetchCalls, loadCalls };
}
function flush(n = 10) {
  let p = Promise.resolve();
  for (let i = 0; i < n; i++) p = p.then(() => new Promise((r) => setImmediate(r)));
  return p;
}
const FIXTURES = [
  ['/italia/ecmwf_ifs025/runs/' + RUN_EC + '/__precip_snow_daily/sectors.json', EC_SECTORS],
  ['/italia/dwd_icon_eu/runs/' + RUN_EU + '/__precip_snow_daily/sectors.json', EU_SECTORS],
  ['/italia/dwd_icon_d2/runs/' + RUN_D2 + '/__precip_snow_daily/sectors.json', D2_SECTORS],
  ['/italia/meteofrance_arpege_world025/runs/' + RUN_ARP + '/__precip_snow_daily/sectors.json', ARP_SECTORS],
  ['/italia/ncep_gfs013/runs/' + RUN_GFS + '/__precip_snow_daily/sectors.json', GFS_SECTORS],
];
function fixtureFetch(url) {
  const u = String(url);
  for (const [suffix, payload] of FIXTURES) {
    if (u.indexOf(suffix) >= 0) return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(payload) });
  }
  return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
}

// ---------- B. HELPER PURI + PARITA' ECMWF ----------
{
  const env = makeEnv(fixtureFetch);
  const ctx = env.ctx;
  ctx.fmRegion = 'italy';
  ok('B1: default snowModel = ecmwf_ifs025 e snowModelCurrent() coerente',
    ctx.snowModel === 'ecmwf_ifs025' && ctx.snowModelCurrent() === 'ecmwf_ifs025');
  ok('B2: titoli modello (ECMWF, DWD ICON-EU, DWD ICON globale, ARPEGE 0.25, NCEP GFS 0.013, DWD ICON-D2)',
    ctx.snowModelTitle('ecmwf_ifs025') === 'ECMWF IFS 0.025' &&
    ctx.snowModelTitle('dwd_icon_eu') === 'DWD ICON-EU' &&
    ctx.snowModelTitle('dwd_icon') === 'DWD ICON globale' &&
    ctx.snowModelTitle('meteofrance_arpege_world025') === 'M\u00e9t\u00e9o-France ARPEGE 0.25' &&
    ctx.snowModelTitle('ncep_gfs013') === 'NCEP GFS 0.013' &&
    ctx.snowModelTitle('dwd_icon_d2') === 'DWD ICON-D2');
  ok('B3: nota quota e fonte ECMWF IDENTICHE a prima (FM_PRECIP_SNOW_NOTE)',
    ctx.fmSnowNote('ecmwf_ifs025') === ctx.FM_PRECIP_SNOW_NOTE &&
    ctx.fmSnowNote('ecmwf_ifs025') === 'Quota neve stimata da ECMWF FL\u2212500 (\u00b1300 m) \u00b7 stima' &&
    ctx.snowModelSource('ecmwf_ifs025') === 'ECMWF IFS 0.025 via Open-Meteo (CC BY 4.0)');
  ok('B4: nota/fonte modello dinamiche (ICON-EU, ICON-D2 parziale)',
    ctx.fmSnowNote('dwd_icon_eu') === 'Quota neve stimata da ICON-EU FL\u2212500 (\u00b1300 m) \u00b7 stima' &&
    ctx.snowModelSource('dwd_icon_eu') === 'DWD ICON-EU via Open-Meteo (CC BY 4.0)' &&
    ctx.fmSnowNote('dwd_icon_d2').indexOf('ICON-D2') >= 0 &&
    ctx.snowModelDef('dwd_icon_d2').partial === true && ctx.snowModelDef('dwd_icon_eu').partial === false);
  ok('B4b: NCEP GFS 0.013 senza quota neve (snowlevel:false), nota dedicata, nessuna stima FL-500; ICON-EU/ECMWF/D2 con quota',
    ctx.snowModelDef('ncep_gfs013').snowlevel === false &&
    ctx.snowModelHasSnowLevel('ncep_gfs013') === false &&
    ctx.snowModelHasSnowLevel('ecmwf_ifs025') === true &&
    ctx.snowModelHasSnowLevel('dwd_icon_d2') === true &&
    ctx.snowModelSource('ncep_gfs013') === 'NCEP GFS 0.013 via Open-Meteo (CC BY 4.0)' &&
    ctx.fmSnowNote('ncep_gfs013').indexOf('Quota neve non disponibile') === 0 &&
    ctx.fmSnowNote('ncep_gfs013').indexOf('solo accumulo pioggia/neve') >= 0 &&
    ctx.fmSnowNote('ncep_gfs013').indexOf('stimata') < 0);
  ok('B5: fmSnowSectorsUrl per dominio (default ECMWF invariato; D2/ICON-EU nel path del dominio)',
    ctx.fmSnowSectorsUrl('italia', RUN_EC) ===
      'https://raw.githubusercontent.com/meteoriskitalia-netizen/MeteoRisk-Light-v2/refs/heads/fm2-rendered/data/fm2-rendered/italia/ecmwf_ifs025/runs/' + RUN_EC + '/__precip_snow_daily/sectors.json?v=' + RUN_EC &&
    ctx.fmSnowSectorsUrl('italia', RUN_D2, 'dwd_icon_d2').indexOf('/italia/dwd_icon_d2/runs/' + RUN_D2 + '/__precip_snow_daily/sectors.json?v=') >= 0 &&
    ctx.fmSnowSectorsUrl('italia', RUN_EU, 'dwd_icon_eu').indexOf('/italia/dwd_icon_eu/runs/' + RUN_EU + '/') >= 0 &&
    ctx.fmSnowSectorsUrl('italia', RUN_GFS, 'ncep_gfs013').indexOf('/italia/ncep_gfs013/runs/' + RUN_GFS + '/__precip_snow_daily/sectors.json?v=') >= 0);
  // PARITA' ECMWF: i campi nuovi (coverage 1.0, outside false, partial false) NON cambiano l'HTML
  const legacyNord = Object.assign({}, EC_NORD_1_1); delete legacyNord.cells_total; delete legacyNord.cells_observed;
  delete legacyNord.coverage_fraction; delete legacyNord.outside_domain; delete legacyNord.partial_domain; delete legacyNord.null_reason;
  const legacySic = Object.assign({}, ecRow('2027-01-01', 'Sicilia', { snow_cells: 0 })); delete legacySic.cells_total;
  ok('B6: parita\' ECMWF riga con neve: HTML identico con o senza i campi di copertura (coverage 1.0)',
    ctx.fmSnowSectorRowHtml(EC_NORD_1_1) === ctx.fmSnowSectorRowHtml(legacyNord) &&
    ctx.fmSnowSectorRowHtml(EC_NORD_1_1).indexOf('neve nel modello fino a <b>160 m</b>') >= 0 &&
    ctx.fmSnowSectorRowHtml(EC_NORD_1_1).indexOf('103/220 celle') >= 0 &&
    ctx.fmSnowSectorRowHtml(EC_NORD_1_1).indexOf('Con precipitazioni intense (4,9 mm/h) la neve nel modello arriva 520 m pi\u00f9 in basso') >= 0 &&
    ctx.fmSnowSectorRowHtml(EC_NORD_1_1).indexOf('copertura') < 0);
  ok('B7: parita\' ECMWF riga senza neve: "n.d. \u00b7 nessuna neve nel modello (0/44 celle con neve)", nessuna copertura',
    ctx.fmSnowSectorRowHtml(ecRow('2027-01-01', 'Sicilia')) === ctx.fmSnowSectorRowHtml(legacySic) &&
    /n\.d\. \u00b7 nessuna neve nel modello \(0\/44 celle con neve\)/.test(ctx.fmSnowSectorRowHtml(ecRow('2027-01-01', 'Sicilia'))) &&
    ctx.fmSnowSectorRowHtml(ecRow('2027-01-01', 'Sicilia')).indexOf('copertura') < 0);
  // D2: fuori dominio, senza dato, parziale
  const outRow = ctx.fmSnowSectorRowHtml(D2_SECTORS.rows[3]);
  ok('B8: riga fuori dominio (D2 Sud): "fuori dominio del modello", MAI "nessuna neve", null_reason e copertura 0,0%',
    outRow.indexOf('fuori dominio del modello') >= 0 && outRow.indexOf('nessuna neve') < 0 &&
    outRow.indexOf('data-outside-domain="1"') >= 0 && outRow.indexOf('data-null-reason="outside_domain"') >= 0 &&
    outRow.indexOf('15398/15398 celle fuori dominio') >= 0 && outRow.indexOf('copertura 0,0%') >= 0 &&
    !/has-snow/.test(outRow) && !/no-snow/.test(outRow));
  const nodata = d2Outside('Sud', 15398);
  nodata.cells = 100; nodata.cells_no_data = 100; nodata.cells_outside_domain = 15398; nodata.null_reason = 'no_data';
  const ndRow = ctx.fmSnowSectorRowHtml(nodata);
  ok('B9: riga con celle nel crop ma tutte NaN: null_reason no_data -> "senza dato nel modello" (non "nessuna neve")',
    ndRow.indexOf('senza dato nel modello') >= 0 && ndRow.indexOf('nessuna neve') < 0 &&
    ndRow.indexOf('data-null-reason="no_data"') >= 0);
  const ctRow = ctx.fmSnowSectorRowHtml(D2_CT);
  ok('B10: settore parziale D2 Centro Tirreno: n.d. senza neve + copertura 18,2% (2.436/13.401 celle) + flag partial',
    ctRow.indexOf('data-partial-domain="1"') >= 0 && ctRow.indexOf('n.d. \u00b7 nessuna neve nel modello (0/5074 celle con neve)') >= 0 &&
    ctRow.indexOf('copertura 18,2% (2436/13401 celle)') >= 0);
  const ctSnow = Object.assign({}, D2_CT, { snow_cells: 12, max_snow_mm: 5.5, snow_min_altitude_m: 900, max_rate_mm_h: 1.0 });
  const ctSnowRow = ctx.fmSnowSectorRowHtml(ctSnow);
  ok('B11: settore parziale D2 con neve: meta include copertura 18,2% (2.436/13.401 celle) e data-partial-domain',
    ctSnowRow.indexOf('12/5074 celle') >= 0 && ctSnowRow.indexOf('copertura 18,2% (2436/13401 celle)') >= 0 &&
    ctSnowRow.indexOf('data-partial-domain="1"') >= 0 && ctSnowRow.indexOf('fino a <b>900 m</b>') >= 0);
  ok('B12: assenza composito: fmSnowAbsentMessage null per ECMWF e messaggio per dominio senza variabile (dwd_icon)',
    (function () {
      ctx.fmDomain = 'ecmwf_ifs025'; ctx.fmVariable = '__precip_snow_daily';
      const a = ctx.fmSnowAbsentMessage('__precip_snow_daily');
      ctx.fmDomain = 'dwd_icon'; ctx.fmVariable = '__precip_snow_daily';
      const b = ctx.fmSnowAbsentMessage('__precip_snow_daily');
      ctx.fmVariable = '__precip_snowlevel';
      const c = ctx.fmSnowAbsentMessage('__precip_snowlevel');
      ctx.fmDomain = 'ecmwf_ifs025'; ctx.fmVariable = '__precip_snow_daily';
      return a === null && b === 'Questo modello non ha il composito giornaliero.' &&
        c === 'Questo modello non ha il composito orario.';
    })());
  ok('B13: fmSnowVarState: present per ecmwf/eu/d2/arpege, absent per dwd_icon',
    (function () {
      const res = {};
      for (const d of ['ecmwf_ifs025', 'dwd_icon_eu', 'dwd_icon_d2', 'meteofrance_arpege_world025', 'dwd_icon']) {
        ctx.fmDomain = d; res[d] = ctx.fmSnowVarState('__precip_snow_daily');
      }
      ctx.fmDomain = 'ecmwf_ifs025';
      return JSON.stringify(res) === JSON.stringify({ ecmwf_ifs025: 'present', dwd_icon_eu: 'present', dwd_icon_d2: 'present', meteofrance_arpege_world025: 'present', dwd_icon: 'absent' });
    })());
  // NCEP GFS 0.013: daily presente, hourly assente; assenza composito dichiarata.
  ok('B14: NCEP GFS 0.013: __precip_snow_daily present, __precip_snowlevel absent (assenza oraria dichiarata)',
    (function () {
      ctx.fmDomain = 'ncep_gfs013';
      ctx.fmVariable = '__precip_snow_daily';
      const daily = ctx.fmSnowVarState('__precip_snow_daily') === 'present' &&
        ctx.fmSnowAbsentMessage('__precip_snow_daily') === null;
      ctx.fmVariable = '__precip_snowlevel';
      const hourly = ctx.fmSnowVarState('__precip_snowlevel') === 'absent' &&
        ctx.fmSnowAbsentMessage('__precip_snowlevel') === 'Questo modello non ha il composito orario.';
      ctx.fmDomain = 'ecmwf_ifs025'; ctx.fmVariable = '__precip_snow_daily';
      return daily && hourly;
    })());
  ok('B15: NCEP GFS 0.013 assente da index/timeline -> "Questo modello non ha il composito giornaliero." (nessun fallback)',
    (function () {
      ctx.fmDomain = 'ncep_gfs013';
      const savedTl = ctx.fmTimeline.domains.ncep_gfs013;
      const savedIdx = ctx.fmWebpIndex.domains.ncep_gfs013;
      ctx.fmTimeline.domains.ncep_gfs013 = { current_run: RUN_GFS, runs: [], variables: {}, timeline_groups: {} };
      ctx.fmWebpIndex.domains.ncep_gfs013 = { current_run: RUN_GFS, runs: [], variables: {} };
      const msg = ctx.fmSnowAbsentMessage('__precip_snow_daily');
      ctx.fmTimeline.domains.ncep_gfs013 = savedTl;
      ctx.fmWebpIndex.domains.ncep_gfs013 = savedIdx;
      ctx.fmDomain = 'ecmwf_ifs025';
      return msg === 'Questo modello non ha il composito giornaliero.';
    })());
  ok('B16: riga NCEP GFS 0.013 con neve ma SENZA campi quota: accumulo mostrato, quota n.d. dichiarata, mai 0/stima',
    (function () {
      ctx.snowModel = 'ncep_gfs013';
      const row = gfsRow('2026-12-31', { snow_cells: 40, max_snow_mm: 12.5, max_rate_mm_h: 2.5 });
      delete row.snow_min_altitude_m; delete row.sl_min_at_lowest_snow_cell_m; delete row.lowest_snow_cell_dz_sl_minus_alt;
      const html = ctx.fmSnowSectorRowHtml(row);
      ctx.snowModel = 'ecmwf_ifs025';
      return html.indexOf('40/100 celle') >= 0 && html.indexOf('max 12,5 mm SWE') >= 0 &&
        html.indexOf('quota neve: n.d. (non fornita dal modello)') >= 0 &&
        html.indexOf('neve nel modello fino a') < 0 && html.indexOf('quota FL') < 0 &&
        html.indexOf('precipitazioni intense') < 0;
    })());
  ok('B17: riga senza snow_cells (dato neve assente) -> "dato neve assente nel modello", MAI 0/"nessuna neve"',
    (function () {
      ctx.snowModel = 'ncep_gfs013';
      const row = gfsRow('2026-12-31', {});
      delete row.snow_cells;
      const html = ctx.fmSnowSectorRowHtml(row);
      ctx.snowModel = 'ecmwf_ifs025';
      return html.indexOf('dato neve assente nel modello') >= 0 &&
        html.indexOf('nessuna neve') < 0 && html.indexOf('(0/') < 0;
    })());
}

// ---------- C. FLUSSO VM MULTIMODELLO ----------
{
  const env = makeEnv(fixtureFetch);
  const ctx = env.ctx;
  const byId = env.byId;
  // attivazione: default ECMWF identico a prima
  ctx.snowMapActivate();
  ok('C1: attivazione -> default ECMWF IFS 0.025, Giorni, preset; selettore modello visibile con valore ecmwf',
    ctx.snowModel === 'ecmwf_ifs025' && ctx.fmDomain === 'ecmwf_ifs025' && ctx.fmVariable === '__precip_snow_daily' &&
    ctx.snowMode === 'daily' && ctx.fmRegion === 'italy' &&
    byId['fm-snow-model-row'].hidden === false && byId['fm-snow-model-select'].value === 'ecmwf_ifs025');
  ok('C2: titolo default IDENTICO a 1.3.2.38 (ECMWF IFS 0.025)',
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Giorni (accumulo 24 h) \u00b7 ECMWF IFS 0.025',
    byId['fm-panel-title'].textContent);
  ctx.fmIdx = 0;
  ctx.fmPopulateTimes(ctx.fmDisplayValidTimes());
  await flush();
  ok('C3: ECMWF 12 chip giorno + fetch sectors URL ecmwf_ifs025 invariato',
    (byId['fm-snow-days'].innerHTML.match(/<button type="button" class="fm-snow-day/g) || []).length === 12 &&
    env.fetchCalls.length === 1 &&
    env.fetchCalls[0].url.endsWith('/italia/ecmwf_ifs025/runs/' + RUN_EC + '/__precip_snow_daily/sectors.json?v=' + RUN_EC),
    env.fetchCalls.map((c) => c.url).join(' | '));
  ctx.fmUpdateLegend();
  const legEC = byId['fm-legend'].innerHTML;
  ok('C4: legenda default ECMWF invariata (Fonte ECMWF IFS 0.025, nota FL-500 ECMWF, nessuna nota D2)',
    legEC.indexOf('Fonte: ECMWF IFS 0.025 via Open-Meteo (CC BY 4.0)') >= 0 &&
    legEC.indexOf('Quota neve stimata da ECMWF FL\u2212500 (\u00b1300 m) \u00b7 stima') >= 0 &&
    legEC.indexOf('43,18') < 0);

  // cambio modello -> ICON-EU
  ctx.snowModelChanged('dwd_icon_eu');
  await flush();
  ok('C5: cambio a DWD ICON-EU -> titolo, dominio, reset run/giorno, loadDomain(icon_eu)',
    ctx.snowModel === 'dwd_icon_eu' && ctx.fmDomain === 'dwd_icon_eu' &&
    ctx.fmSelectedRunId === null && ctx.fmRunManual === false && ctx.fmUserMovedFrame === false && ctx.fmIdx === 0 &&
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Giorni (accumulo 24 h) \u00b7 DWD ICON-EU' &&
    env.loadCalls[env.loadCalls.length - 1] === 'dwd_icon_eu' &&
    byId['fm-snow-model-select'].value === 'dwd_icon_eu',
    byId['fm-panel-title'].textContent);
  ok('C6: chip giorni dal dominio ICON-EU (1 giorno 2026-12-31, nessun 2026-12-29) e fetch sectors del dominio/run',
    (byId['fm-snow-days'].innerHTML.match(/<button type="button" class="fm-snow-day/g) || []).length === 1 &&
    byId['fm-snow-days'].innerHTML.indexOf('data-date="2026-12-31"') >= 0 &&
    byId['fm-snow-days'].innerHTML.indexOf('2026-12-29') < 0 &&
    env.fetchCalls.length === 2 &&
    env.fetchCalls[1].url.endsWith('/italia/dwd_icon_eu/runs/' + RUN_EU + '/__precip_snow_daily/sectors.json?v=' + RUN_EU),
    env.fetchCalls.map((c) => c.url).join(' | '));
  const secEU = byId['fm-snow-sectors'].innerHTML;
  ok('C7: settori ICON-EU reali: Nord 974/3.536 celle, 575 m, 739 m (Delta +164 m), 49,6 mm SWE, 10,0 mm/h, nessun avviso',
    secEU.indexOf('974/3536 celle') >= 0 && secEU.indexOf('neve nel modello fino a <b>575 m</b>') >= 0 &&
    secEU.indexOf('quota FL\u2212500 l\u00ec: <b>739 m</b> (\u0394 +164 m)') >= 0 &&
    secEU.indexOf('49,6 mm SWE') >= 0 && secEU.indexOf('10,0 mm/h') >= 0 &&
    secEU.slice(secEU.indexOf('data-sector="Nord"'), secEU.indexOf('data-sector="Centro Tirreno"')).indexOf('precipitazioni intense') < 0 &&
    secEU.indexOf('copertura') < 0 &&
    secEU.indexOf('data-coverage="partial"') < 0);
  ctx.fmUpdateLegend();
  ok('C8: legenda ICON-EU: fonte e nota ICON-EU (stesse scale precipitation_24h/snow_solid)',
    byId['fm-legend'].innerHTML.indexOf('Fonte: DWD ICON-EU via Open-Meteo (CC BY 4.0)') >= 0 &&
    byId['fm-legend'].innerHTML.indexOf('Quota neve stimata da ICON-EU FL\u2212500 (\u00b1300 m) \u00b7 stima') >= 0);

  // cambio modello -> ICON-D2
  ctx.snowModelChanged('dwd_icon_d2');
  await flush();
  const secD2 = byId['fm-snow-sectors'].innerHTML;
  ok('C9: cambio a DWD ICON-D2 -> titolo, run 20261230T090000Z, fetch sectors D2',
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Giorni (accumulo 24 h) \u00b7 DWD ICON-D2' &&
    ctx.fmDomain === 'dwd_icon_d2' && env.fetchCalls.length === 3 &&
    env.fetchCalls[2].url.endsWith('/italia/dwd_icon_d2/runs/' + RUN_D2 + '/__precip_snow_daily/sectors.json?v=' + RUN_D2),
    env.fetchCalls.map((c) => c.url).join(' | '));
  ok('C10: D2 banner copertura parziale (domain_coverage): fuori dominio Sud/Sicilia/Sardegna, parziali CT/CA',
    secD2.indexOf('data-coverage="partial"') >= 0 &&
    secD2.indexOf('Copertura del modello parziale') >= 0 &&
    secD2.indexOf('fuori dominio: Sud, Sicilia, Sardegna') >= 0 &&
    secD2.indexOf('parziali: Centro Tirreno, Centro Adriatico') >= 0);
  ok('C11: D2 righe fuori dominio = "fuori dominio del modello" (3 righe, mai "nessuna neve"), null_reason, copertura 0,0%',
    (secD2.match(/data-outside-domain="1"/g) || []).length === 3 &&
    (secD2.match(/data-null-reason="outside_domain"/g) || []).length === 3 &&
    (function () {
      const sud = secD2.slice(secD2.indexOf('data-sector="Sud"'), secD2.indexOf('data-sector="Sicilia"'));
      const sic = secD2.slice(secD2.indexOf('data-sector="Sicilia"'), secD2.indexOf('data-sector="Sardegna"'));
      return sud.indexOf('fuori dominio del modello') >= 0 && sud.indexOf('nessuna neve') < 0 &&
        sud.indexOf('15398/15398 celle fuori dominio') >= 0 && sud.indexOf('copertura 0,0%') >= 0 &&
        sic.indexOf('fuori dominio del modello') >= 0 && sic.indexOf('nessuna neve') < 0 &&
        sic.indexOf('6545/6545 celle fuori dominio') >= 0;
    })());
  ok('C12: D2 settori parziali: Centro Tirreno 18,2% (2.436/13.401) e Centro Adriatico 8,9% (598/6.727), data-partial-domain',
    secD2.indexOf('copertura 18,2% (2436/13401 celle)') >= 0 &&
    secD2.indexOf('copertura 8,9% (598/6727 celle)') >= 0 &&
    (secD2.match(/data-partial-domain="1"/g) || []).length === 2);
  ok('C13: D2 Nord: 7.973/34.550 celle, neve fino a 508 m, 29,2 mm SWE, giorno parziale 9/24 h',
    secD2.indexOf('7973/34550 celle') >= 0 && secD2.indexOf('neve nel modello fino a <b>508 m</b>') >= 0 &&
    secD2.indexOf('29,2 mm SWE') >= 0 && secD2.indexOf('parziale \u00b7 9/24 h') >= 0);
  ctx.fmUpdateLegend();
  ok('C14: legenda D2: fonte ICON-D2, nota ICON-D2 e avviso "solo a nord di 43,18N (copertura parziale)"',
    byId['fm-legend'].innerHTML.indexOf('Fonte: DWD ICON-D2 via Open-Meteo (CC BY 4.0)') >= 0 &&
    byId['fm-legend'].innerHTML.indexOf('Quota neve stimata da ICON-D2 FL\u2212500 (\u00b1300 m) \u00b7 stima') >= 0 &&
    /solo a nord di 43,18\u00b0N \(copertura parziale; Sud, Sicilia e Sardegna fuori dominio\)/.test(byId['fm-legend'].innerHTML));

  // ritorno a ECMWF: cache per dominio, nessun nuovo fetch e nessun dato D2
  const fetchesBefore = env.fetchCalls.length;
  ctx.snowModelChanged('ecmwf_ifs025');
  await flush();
  ok('C15: ritorno a ECMWF: settori dalla CACHE per dominio (0 nuovi fetch), tabella ECMWF e non D2',
    env.fetchCalls.length === fetchesBefore &&
    byId['fm-snow-sectors'].innerHTML.indexOf('data-coverage="partial"') < 0 &&
    byId['fm-snow-sectors'].innerHTML.indexOf('fuori dominio del modello') < 0 &&
    byId['fm-snow-days'].innerHTML.indexOf('2026-12-29') >= 0 &&
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Giorni (accumulo 24 h) \u00b7 ECMWF IFS 0.025');

  // modello senza composito (dwd_icon): assenza dichiarata, nessun fallback, nessun fetch
  const fBefore = env.fetchCalls.length;
  ctx.snowModelChanged('dwd_icon');
  await flush();
  ok('C16: passaggio a DWD ICON globale (senza composito) -> assenza dichiarata in chip, settori e time-display; 0 fetch',
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Giorni (accumulo 24 h) \u00b7 DWD ICON globale' &&
    byId['fm-snow-days'].innerHTML.indexOf('Questo modello non ha il composito giornaliero.') >= 0 &&
    byId['fm-snow-days'].innerHTML.indexOf('data-state="absent"') >= 0 &&
    byId['fm-snow-sectors'].innerHTML.indexOf('Questo modello non ha il composito giornaliero.') >= 0 &&
    byId['fm-time-display'].textContent === 'Questo modello non ha il composito giornaliero.' &&
    env.fetchCalls.length === fBefore &&
    byId['fm-snow-days'].innerHTML.indexOf('2026-12-29') < 0 &&
    byId['fm-snow-days'].innerHTML.indexOf('2026-12-31') < 0,
    byId['fm-snow-days'].innerHTML + ' | ' + byId['fm-time-display'].textContent);
  ctx.fmUpdateLegend();
  ok('C17: legenda DWD ICON globale: fonte e nota aggiornate al modello (nessun dato preso da ECMWF)',
    byId['fm-legend'].innerHTML.indexOf('Fonte: DWD ICON globale via Open-Meteo (CC BY 4.0)') >= 0 &&
    byId['fm-legend'].innerHTML.indexOf('Quota neve stimata da ICON globale FL\u2212500 (\u00b1300 m) \u00b7 stima') >= 0);
  // Orario su dominio senza composito orario
  ctx.snowModeSet('hourly');
  await flush();
  ok('C18: Orario su DWD ICON globale -> "Questo modello non ha il composito orario." e nessun frame inventato',
    ctx.snowMode === 'hourly' && ctx.fmVariable === '__precip_snowlevel' &&
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Orario \u00b7 DWD ICON globale' &&
    byId['fm-time-display'].textContent === 'Questo modello non ha il composito orario.' &&
    ctx.fmDisplayValidTimes().length === 0 && env.fetchCalls.length === fBefore,
    byId['fm-time-display'].textContent);
  ctx.snowModeSet('daily');

  // Orario su ICON-EU: frames del gruppo orario del dominio
  ctx.snowModelChanged('dwd_icon_eu');
  await flush();
  ctx.snowModeSet('hourly');
  await flush();
  ok('C19: Orario su DWD ICON-EU -> 2 frame del gruppo orario icon_eu, titolo Orario · DWD ICON-EU, nessun fetch settori',
    ctx.fmVariable === '__precip_snowlevel' &&
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Orario \u00b7 DWD ICON-EU' &&
    JSON.stringify(ctx.fmDisplayValidTimes()) === JSON.stringify(['2026-12-30T07:00Z', '2026-12-30T10:00Z']) &&
    !byId['forecast-maps-panel'].classList.contains('fm-snow-daily') &&
    env.fetchCalls.length === fetchesBefore,
    ctx.fmDisplayValidTimes().join(','));
  ctx.fmUpdateLegend();
  ok('C20: legenda Orario ICON-EU: Pioggia (passo modello) + Neve + isolinee 100 m, fonte ICON-EU, senza "accumulata 24 h"',
    byId['fm-legend'].innerHTML.indexOf('Fonte: DWD ICON-EU via Open-Meteo (CC BY 4.0)') >= 0 &&
    byId['fm-legend'].innerHTML.indexOf('accumulata 24 h') < 0 &&
    byId['fm-legend'].innerHTML.indexOf('ogni 100 m (maggiori ogni 500 m)') >= 0);

  // deattivazione: reset default e selettore nascosto
  ctx.snowMapDeactivate();
  ok('C21: deattivazione -> snowModel torna default ecmwf, riga modello nascosta',
    ctx.snowModel === 'ecmwf_ifs025' && byId['fm-snow-model-row'].hidden === true &&
    !byId['forecast-maps-panel'].classList.contains('fm-snow-preset'));
}

// ---------- C2. FLUSSO NCEP GFS 0.013 (accumulo senza quota neve) ----------
{
  const env = makeEnv(fixtureFetch);
  const ctx = env.ctx;
  const byId = env.byId;
  ctx.snowMapActivate();
  await flush();
  ctx.snowModelChanged('ncep_gfs013');
  await flush();
  ok('C22: cambio a NCEP GFS 0.013 -> titolo, dominio, fetch sectors ncep_gfs013',
    ctx.snowModel === 'ncep_gfs013' && ctx.fmDomain === 'ncep_gfs013' &&
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Giorni (accumulo 24 h) \u00b7 NCEP GFS 0.013' &&
    env.fetchCalls.length >= 1 &&
    env.fetchCalls[env.fetchCalls.length - 1].url.endsWith('/italia/ncep_gfs013/runs/' + RUN_GFS + '/__precip_snow_daily/sectors.json?v=' + RUN_GFS) &&
    byId['fm-snow-model-select'].value === 'ncep_gfs013',
    env.fetchCalls.map((c) => c.url).join(' | '));
  const sec = byId['fm-snow-sectors'].innerHTML;
  ok('C23: settori NCEP: solo accumulo, quota n.d. dichiarata, nessuna isolinea/stima quota, nessun 0 inventato',
    sec.indexOf('Accumulo pioggia/neve per settore') >= 0 &&
    sec.indexOf('Quota neve per settore') < 0 &&
    sec.indexOf('quota neve: n.d. (non fornita dal modello)') >= 0 &&
    sec.indexOf('40/100 celle') >= 0 && sec.indexOf('12,5 mm SWE') >= 0 &&
    sec.indexOf('neve nel modello fino a') < 0 && sec.indexOf('quota FL') < 0 &&
    sec.indexOf('Quota neve non disponibile: NCEP GFS 0.013 non fornisce i campi di quota neve') >= 0 &&
    sec.indexOf('Quota FL\u2212500') < 0);
  ctx.fmUpdateLegend();
  const leg = byId['fm-legend'].innerHTML;
  ok('C24: legenda NCEP: fonte GFS 0.013, quota n.d. dichiarata, nessuna frase isolinee quota neve',
    leg.indexOf('Fonte: NCEP GFS 0.013 via Open-Meteo (CC BY 4.0)') >= 0 &&
    leg.indexOf('Quota neve non disponibile: GFS 0.013 solo accumulo pioggia/neve') >= 0 &&
    leg.indexOf('non fornisce campi di quota neve') >= 0 &&
    leg.indexOf('Isolinee bianche: quota neve') < 0 &&
    leg.indexOf('Quota neve stimata da') < 0 &&
    leg.indexOf('Pioggia accumulata 24 h') >= 0 && leg.indexOf('Neve accumulata 24 h') >= 0);
  ctx.snowModeSet('hourly');
  await flush();
  ok('C25: Orario su NCEP GFS 0.013 -> "Questo modello non ha il composito orario." e 0 frame',
    ctx.snowMode === 'hourly' && ctx.fmVariable === '__precip_snowlevel' &&
    byId['fm-time-display'].textContent === 'Questo modello non ha il composito orario.' &&
    ctx.fmDisplayValidTimes().length === 0);
}
{
  // NCEP non ancora pubblicato nell'indice: assenza dichiarata come gli altri
  const env = makeEnv(fixtureFetch);
  const ctx = env.ctx;
  const byId = env.byId;
  ctx.fmTimeline.domains.ncep_gfs013 = { current_run: RUN_GFS, runs: [], variables: {}, timeline_groups: {} };
  ctx.fmWebpIndex.domains.ncep_gfs013 = { current_run: RUN_GFS, runs: [], variables: {} };
  ctx.snowMapActivate();
  await flush();
  const fBefore = env.fetchCalls.length;
  ctx.fmMeta = { valid_times: [] };
  ctx.snowModelChanged('ncep_gfs013');
  await flush();
  ok('C26: NCEP senza composito in index/timeline -> "Questo modello non ha il composito giornaliero." in chip/settori/time-display, 0 fetch',
    byId['fm-snow-days'].innerHTML.indexOf('Questo modello non ha il composito giornaliero.') >= 0 &&
    byId['fm-snow-sectors'].innerHTML.indexOf('Questo modello non ha il composito giornaliero.') >= 0 &&
    byId['fm-time-display'].textContent === 'Questo modello non ha il composito giornaliero.' &&
    env.fetchCalls.length === fBefore,
    byId['fm-snow-days'].innerHTML.slice(0, 200) + ' | ' + byId['fm-snow-sectors'].innerHTML.slice(0, 200) + ' | ' + byId['fm-time-display'].textContent + ' | fetch ' + env.fetchCalls.length + ' vs ' + fBefore);
}

// ---------- C3. GFS 0.013 CON QUOTA NEVE GUIDATA DAI FLAG (1.3.2.39) ----------
const GFSQ_RUN = '20261230T120000Z';
const GFSQ_DAYS = ['2026-12-30T00:00Z', '2026-12-31T00:00Z'];
const GFSQ_CELLS = { Nord: 1000, 'Centro Tirreno': 397, 'Centro Adriatico': 193, Sud: 450, Sicilia: 189, Sardegna: 189 };
function gfsqFlags(over = {}) {
  return Object.assign({
    snow_level_available: true, snow_level_null_reason: null, snow_level_partial: false,
    snow_level_source: 'ncep_gfs025', snow_level_resolution_deg: 0.25, snow_level_regridded: true,
    snow_level_missing_valid_times: [], snow_level_missing_days: [], snow_level_days_without_data: [],
  }, over);
}
function gfsqManifestDaily(over = {}, dailyOver = {}) {
  return {
    composite: Object.assign({ kind: 'precip_snow_daily' }, gfsqFlags(over)),
    daily: Object.assign({ schema: 'meteorisk.precip_snow_daily/1', sectors_file: 'sectors.json', sectors_available: true }, gfsqFlags(over), dailyOver),
  };
}
const GFSQ_MANIFEST_HOURLY = { composite: Object.assign({ kind: 'precip_snowlevel' }, gfsqFlags()) };
function gfsqRow(date, sector, over = {}) {
  const cells = GFSQ_CELLS[sector];
  return Object.assign({
    date, sector, hours_covered: 24, expected_hours: 24, partial: false,
    cells, cells_total: cells, cells_observed: cells, cells_observed_full: cells,
    cells_partial_data: 0, cells_no_data: 0, cells_outside_domain: 0, coverage_fraction: 1.0,
    outside_domain: false, partial_domain: false, null_reason: null,
    snow_cells: 0, rain_cells: cells, rain_mean_mm: 0, rain_mm_area_total: 0, snow_mm_area_total: 0,
    max_snow_mm: 0, max_rain_mm: 0, max_rate_mm_h: 0, max_snow_rate_mm_h: 0,
    snow_min_altitude_m: null, sl_min_on_snow_m: null, sl_med_on_snow_m: null,
    sl_min_at_lowest_snow_cell_m: null, lowest_snow_cell_dz_sl_minus_alt: null,
    snow_cells_sl_undefined: 0, sl_min_sector_all_m: null,
    snow_level_available: true, snow_level_null_reason: null, snow_level_partial: false,
  }, over);
}
function gfsqSectors(over = {}, dayOver = [], rowMut = null) {
  const d30 = Object.assign({ date: '2026-12-30', token: '2026-12-30T00:00Z', file: '2026-12-30T0000.webp', hours_covered: 11, expected_hours: 24, partial: true, steps: [], snow_level_available: true, snow_level_null_reason: null, snow_level_partial: false, snow_level_missing_steps: [] }, dayOver[0] || {});
  const d31 = Object.assign({ date: '2026-12-31', token: '2026-12-31T00:00Z', file: '2026-12-31T0000.webp', hours_covered: 14, expected_hours: 24, partial: true, steps: [], snow_level_available: true, snow_level_null_reason: null, snow_level_partial: false, snow_level_missing_steps: [] }, dayOver[1] || {});
  const rows30 = [
    gfsqRow('2026-12-30', 'Nord', { hours_covered: 11, partial: true, snow_cells: 220, max_snow_mm: 6.5, max_rate_mm_h: 1.5, snow_min_altitude_m: 772, sl_min_on_snow_m: 310, sl_med_on_snow_m: 872, sl_min_at_lowest_snow_cell_m: 824, lowest_snow_cell_dz_sl_minus_alt: 52, sl_min_sector_all_m: 63 }),
    ...SECTORS.slice(1).map((s) => gfsqRow('2026-12-30', s, { hours_covered: 11, partial: true, sl_min_sector_all_m: 1306 })),
  ];
  const rows31 = [
    gfsqRow('2026-12-31', 'Nord', { hours_covered: 14, partial: true, snow_cells: 295, max_snow_mm: 40.0, max_rate_mm_h: 3.0, snow_min_altitude_m: 730, sl_min_on_snow_m: 554, sl_med_on_snow_m: 844, sl_min_at_lowest_snow_cell_m: 744, lowest_snow_cell_dz_sl_minus_alt: 15, sl_min_sector_all_m: 554 }),
    ...SECTORS.slice(1).map((s) => gfsqRow('2026-12-31', s, { hours_covered: 14, partial: true })),
  ];
  const allRows = rows30.concat(rows31);
  if (rowMut) for (const r of allRows) rowMut(r);
  return Object.assign({
    schema: 'meteorisk.precip_snow_daily/1', domain: 'ncep_gfs013', region: 'italia', run_id: GFSQ_RUN,
    reference_time: '2026-12-30T12:00:00Z', sectors: SECTORS, days: [d30, d31], omitted_days: [],
    domain_coverage: { complete: true, sectors_outside_bbox: [], sectors_partial_bbox: [] },
    rows: allRows,
  }, gfsqFlags(over));
}
function gfsqIdxVar(dir, tokens, manifestRel) {
  return { unit: 'mm', dir, themes: { light: { count: tokens.length, valid_times: tokens, dir, manifest: manifestRel } } };
}
function makeGfsQuotaEnv(opts = {}) {
  const dailyRel = 'ncep_gfs013/runs/' + GFSQ_RUN + '/__precip_snow_daily/latest.json';
  const hourlyRel = 'ncep_gfs013/runs/' + GFSQ_RUN + '/__precip_snowlevel/latest.json';
  const dirD = 'ncep_gfs013/runs/' + GFSQ_RUN + '/__precip_snow_daily';
  const dirH = 'ncep_gfs013/runs/' + GFSQ_RUN + '/__precip_snowlevel';
  const manifestDaily = opts.manifestDaily === undefined ? gfsqManifestDaily() : opts.manifestDaily;
  const manifestHourly = opts.manifestHourly === undefined ? GFSQ_MANIFEST_HOURLY : opts.manifestHourly;
  const sectors = opts.sectors === undefined ? gfsqSectors() : opts.sectors;
  const fetchImpl = (url) => {
    const u = String(url);
    if (u.indexOf('/italia/' + dailyRel) >= 0) {
      if (manifestDaily === 404) return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(manifestDaily) });
    }
    if (u.indexOf('/italia/' + hourlyRel) >= 0) {
      if (manifestHourly === 404) return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(manifestHourly) });
    }
    if (u.indexOf('/italia/' + dirD + '/sectors.json') >= 0) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(sectors) });
    }
    return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
  };
  const env = makeEnv(fetchImpl);
  const ctx = env.ctx;
  env.byId['fm-snow-model-select'].options = [
    { value: 'ecmwf_ifs025', textContent: 'ECMWF IFS 0.025 (default)', title: '' },
    { value: 'ncep_gfs013', textContent: 'NCEP GFS 0.013 (solo accumulo, senza quota neve)', title: 'Solo accumulo pioggia/neve: quota neve n.d. (campi quota non forniti dal modello). GFS 0.025 escluso: il modello non fornisce campi precipitazione' },
  ];
  env.byId['fm-snow-model-select'].title = 'Scegli il modello per Piogge previste: composito giornaliero, serie oraria e (dove disponibile) quota neve per settore seguono il modello scelto. NCEP GFS 0.013: solo accumulo pioggia/neve, senza quota neve. GFS 0.025 escluso: il modello non fornisce campi precipitazione';
  ctx.fmTimeline.domains.ncep_gfs013 = {
    current_run: GFSQ_RUN, runs: [{ run_id: GFSQ_RUN, reference_time: '2026-12-30T12:00:00Z' }],
    variables: { __precip_snow_daily: { group: 'g_gfsq_d' }, __precip_snowlevel: { group: 'g_gfsq_h' } },
    timeline_groups: {
      g_gfsq_d: { timeline: dayFrames(GFSQ_DAYS, GFSQ_RUN) },
      g_gfsq_h: { timeline: hourFrames(['2026-12-30T13:00Z', '2026-12-30T14:00Z'], GFSQ_RUN) },
    },
  };
  const run = runRec(GFSQ_RUN, '2026-12-30T12:00:00Z');
  run.variables = {
    __precip_snow_daily: gfsqIdxVar(dirD, GFSQ_DAYS, dailyRel),
    __precip_snowlevel: gfsqIdxVar(dirH, ['2026-12-30T13:00Z', '2026-12-30T14:00Z'], hourlyRel),
  };
  ctx.fmWebpIndex.domains.ncep_gfs013 = {
    current_run: GFSQ_RUN, runs: [run],
    variables: {
      __precip_snow_daily: gfsqIdxVar(dirD, GFSQ_DAYS, dailyRel),
      __precip_snowlevel: gfsqIdxVar(dirH, ['2026-12-30T13:00Z', '2026-12-30T14:00Z'], hourlyRel),
    },
  };
  return env;
}

{
  // Caso reale: manifest + sectors ncep_gfs013 con quota da ncep_gfs025.
  const env = makeGfsQuotaEnv();
  const ctx = env.ctx, byId = env.byId;
  ctx.snowMapActivate();
  await flush();
  ctx.snowModelChanged('ncep_gfs013');
  await flush(25);
  const sel = byId['fm-snow-model-select'];
  const opt = Array.prototype.find.call(sel.options || [], (o) => o && o.value === 'ncep_gfs013');
  ok('C27: GFS013 con snow_level_available true -> etichetta selettore "(quota neve da GFS 0.25)" e tooltip con fonte/regrid',
    !!opt && opt.textContent === 'NCEP GFS 0.013 (quota neve da GFS 0.25)' &&
    opt.title.indexOf('da GFS 0.25 (0.25\u00b0, riproiettata)') >= 0 &&
    (sel.title || '').indexOf('da GFS 0.25 (0.25\u00b0, riproiettata)') >= 0 &&
    (sel.title || '').indexOf('GFS 0.025 escluso: il modello non fornisce campi precipitazione') >= 0,
    (opt && opt.textContent) + ' | ' + (opt && opt.title));
  ok('C28: snowModelHasSnowLevel e fmSnowNote guidati dal manifest: quota + nota "da GFS 0.25 (0.25\u00b0, riproiettata)"',
    ctx.snowModelHasSnowLevel('ncep_gfs013') === true &&
    ctx.snowModelHasSnowLevel() === true &&
    ctx.fmSnowNote('ncep_gfs013') === 'Quota neve stimata da GFS 0.013 FL\u2212500 (\u00b1300 m) \u00b7 da GFS 0.25 (0.25\u00b0, riproiettata) \u00b7 stima',
    ctx.fmSnowNote('ncep_gfs013'));
  const leg = byId['fm-legend'].innerHTML;
  ok('C29: legenda Giorni con isolinee quota (non n.d.), nota fonte GFS 0.25, nessun "Quota neve: n.d."',
    leg.indexOf('Isolinee bianche: quota neve minima del giorno') >= 0 &&
    leg.indexOf('da GFS 0.25 (0.25\u00b0, riproiettata)') >= 0 &&
    leg.indexOf('Quota neve: n.d.') < 0 &&
    leg.indexOf('Fonte: NCEP GFS 0.013 via Open-Meteo (CC BY 4.0)') >= 0 &&
    leg.indexOf('data-snow-level-partial') < 0);
  const sec = byId['fm-snow-sectors'].innerHTML;
  ok('C30: settori GFS013 con quota: titolo Quota neve, sl_* reali (772/824/Delta +52, 220/1000 celle, 6,5 mm SWE), nota fonte',
    sec.indexOf('Quota neve per settore') >= 0 &&
    sec.indexOf('Quota neve da GFS 0.25 (0.25\u00b0, riproiettata).') >= 0 &&
    sec.indexOf('220/1000 celle') >= 0 &&
    sec.indexOf('max 6,5 mm SWE') >= 0 &&
    sec.indexOf('neve nel modello fino a <b>772 m</b>') >= 0 &&
    sec.indexOf('quota FL\u2212500 l\u00ec: <b>824 m</b> (\u0394 +52 m)') >= 0 &&
    sec.indexOf('data-warn="1"') < 0 &&
    sec.indexOf('quota neve: n.d.') < 0,
    sec.slice(0, 400));
  // Orario: __precip_snowlevel presente in index/timeline, manifest con quota -> frame + legenda isolinee.
  ctx.snowModeSet('hourly');
  await flush(25);
  const legH = byId['fm-legend'].innerHTML;
  ok('C31: Orario GFS013 attivo (__precip_snowlevel): 2 frame, titolo Orario, legenda isolinee + fonte GFS 0.25',
    ctx.snowMode === 'hourly' && ctx.fmVariable === '__precip_snowlevel' &&
    ctx.fmDisplayValidTimes().length === 2 &&
    byId['fm-panel-title'].textContent === '\uD83C\uDF27\uFE0F\u2744\uFE0F Piogge previste \u00b7 Orario \u00b7 NCEP GFS 0.013' &&
    legH.indexOf('Isolinee bianche: quota neve (m)') >= 0 &&
    legH.indexOf('da GFS 0.25 (0.25\u00b0, riproiettata)') >= 0 &&
    legH.indexOf('Quota neve: n.d.') < 0,
    byId['fm-time-display'].textContent);
}

{
  // Quota PARZIALE e giorno SENZA quota: snow_level_partial dichiarato, giorno/riga n.d. + gfs025_frame_missing.
  const sectors = gfsqSectors(
    { snow_level_partial: true, snow_level_missing_valid_times: ['2026-12-31T03:00Z', '2026-12-31T06:00Z'], snow_level_missing_days: ['2026-12-31'], snow_level_days_without_data: ['2026-12-31'] },
    [{ snow_level_partial: true, snow_level_missing_steps: ['2026-12-30T12:00Z'] },
     { snow_level_available: false, snow_level_null_reason: 'gfs025_frame_missing', snow_level_partial: false }],
    (r) => {
      if (r.date === '2026-12-30' && r.sector === 'Nord') { r.snow_level_partial = true; r.snow_cells_sl_undefined = 3; }
      if (r.date === '2026-12-31') { r.snow_level_available = false; r.snow_level_null_reason = 'gfs025_frame_missing'; r.snow_level_partial = false; r.sl_min_on_snow_m = null; r.sl_med_on_snow_m = null; r.sl_min_at_lowest_snow_cell_m = null; r.lowest_snow_cell_dz_sl_minus_alt = null; r.snow_cells_sl_undefined = null; r.sl_min_sector_all_m = null; }
    });
  const manifestDaily = gfsqManifestDaily(
    { snow_level_partial: true, snow_level_missing_valid_times: ['2026-12-31T03:00Z', '2026-12-31T06:00Z'], snow_level_missing_days: ['2026-12-31'], snow_level_days_without_data: ['2026-12-31'] });
  const env = makeGfsQuotaEnv({ manifestDaily, sectors });
  const ctx = env.ctx, byId = env.byId;
  ctx.snowMapActivate();
  await flush();
  ctx.snowModelChanged('ncep_gfs013');
  await flush(25);
  const leg = byId['fm-legend'].innerHTML;
  ok('C32: quota parziale dichiarata in legenda (snow_level_partial + giorni senza quota + gfs025_frame_missing)',
    leg.indexOf('data-snow-level-partial="1"') >= 0 &&
    leg.indexOf('Quota neve parziale') >= 0 &&
    leg.indexOf('2 passi senza GFS 0.25') >= 0 &&
    leg.indexOf('giorni senza quota: 2026-12-31') >= 0 &&
    leg.indexOf('gfs025_frame_missing') >= 0 &&
    leg.indexOf('da GFS 0.25 (0.25\u00b0, riproiettata)') >= 0,
    leg.slice(0, 700));
  const daysHtml = byId['fm-snow-days'].innerHTML;
  ok('C33: chip giorni: 31/12 "quota n.d." (data-snow-level-available=0), 30/12 "quota parziale" (data-snow-level-partial=1)',
    /data-date="2026-12-31"[\s\S]{0,500}quota n\.d\./.test(daysHtml) &&
    /data-date="2026-12-30"[\s\S]{0,500}data-snow-level-partial="1"[\s\S]{0,120}quota parziale/.test(daysHtml) &&
    daysHtml.indexOf('quota neve n.d. (gfs025_frame_missing)') >= 0,
    daysHtml.slice(0, 600));
  const day30 = ctx.fmSnowSectorsBodyHtml('2026-12-30');
  ok('C34: giorno 30/12 con quota parziale: titolo Quota neve, blocco parziale, riga Nord parziale + 3 celle senza quota',
    day30.indexOf('Quota neve per settore') >= 0 &&
    day30.indexOf('data-snow-level-partial="1"') >= 0 &&
    day30.indexOf('Quota neve parziale: alcuni passi del giorno senza GFS 0.25 (gfs025_frame_missing).') >= 0 &&
    day30.indexOf('quota neve parziale (passi senza GFS 0.25: gfs025_frame_missing)') >= 0 &&
    day30.indexOf('3 celle con neve in passi senza quota') >= 0 &&
    day30.indexOf('quota neve: n.d.') < 0);
  const day31 = ctx.fmSnowSectorsBodyHtml('2026-12-31');
  ok('C34b: giorno 31/12 SENZA quota: accumulo pioggia/neve, quota n.d. (gfs025_frame_missing), alt DEM mostrata, sl_* e avviso assenti',
    day31.indexOf('Accumulo pioggia/neve per settore') >= 0 &&
    day31.indexOf('Quota neve per settore') < 0 &&
    day31.indexOf('data-snow-level-available="0" data-reason="gfs025_frame_missing"') >= 0 &&
    day31.indexOf('Quota neve n.d. in questo giorno (gfs025_frame_missing)') >= 0 &&
    day31.indexOf('quota neve: n.d. (gfs025_frame_missing)') >= 0 &&
    day31.indexOf('neve nel modello fino a <b>730 m</b>') >= 0 &&
    day31.indexOf('quota FL') < 0 &&
    day31.indexOf('data-warn="1"') < 0 &&
    day31.indexOf('40,0 mm SWE') >= 0,
    day31.slice(0, 500));
  // cambio al 31/12 nell'UI: chip/settori mostrano il giorno senza quota
  ctx.snowDaySelect(1);
  await flush();
  ok('C35: click chip 31/12 -> settori del giorno senza quota con motivo visibile (n.d. + gfs025_frame_missing)',
    byId['fm-snow-sectors'].innerHTML.indexOf('quota neve: n.d. (gfs025_frame_missing)') >= 0 &&
    byId['fm-snow-sectors'].innerHTML.indexOf('Accumulo pioggia/neve per settore') >= 0);
}

{
  // Flag esplicito snow_level_available=false (gfs025_frame_missing): come "senza quota neve", con motivo.
  const falseFlags = { snow_level_available: false, snow_level_null_reason: 'gfs025_frame_missing', snow_level_partial: false, snow_level_source: 'ncep_gfs025', snow_level_resolution_deg: 0.25, snow_level_regridded: true, snow_level_missing_valid_times: [], snow_level_missing_days: [], snow_level_days_without_data: ['2026-12-30', '2026-12-31'] };
  const manifestDaily = { composite: Object.assign({}, falseFlags), daily: Object.assign({}, falseFlags) };
  const sectors = gfsqSectors(falseFlags,
    [{ snow_level_available: false, snow_level_null_reason: 'gfs025_frame_missing' }, { snow_level_available: false, snow_level_null_reason: 'gfs025_frame_missing' }],
    (r) => { r.snow_level_available = false; r.snow_level_null_reason = 'gfs025_frame_missing'; r.sl_min_on_snow_m = null; r.sl_min_at_lowest_snow_cell_m = null; r.lowest_snow_cell_dz_sl_minus_alt = null; r.sl_min_sector_all_m = null; });
  const env = makeGfsQuotaEnv({ manifestDaily, sectors });
  const ctx = env.ctx, byId = env.byId;
  ctx.snowMapActivate();
  await flush();
  ctx.snowModelChanged('ncep_gfs013');
  await flush(25);
  const sel = byId['fm-snow-model-select'];
  const opt = Array.prototype.find.call(sel.options || [], (o) => o && o.value === 'ncep_gfs013');
  ok('C36: manifest snow_level_available=false -> etichetta "solo accumulo, senza quota neve" + tooltip con motivo gfs025_frame_missing',
    !!opt && opt.textContent === 'NCEP GFS 0.013 (solo accumulo, senza quota neve)' &&
    opt.title.indexOf('gfs025_frame_missing') >= 0 &&
    ctx.snowModelHasSnowLevel('ncep_gfs013') === false &&
    ctx.fmSnowNote('ncep_gfs013').indexOf('Quota neve non disponibile (gfs025_frame_missing)') === 0,
    (opt && opt.textContent) + ' | ' + ctx.fmSnowNote('ncep_gfs013'));
  const leg = byId['fm-legend'].innerHTML;
  ok('C37: legenda n.d. con motivo gfs025_frame_missing, nessuna isolinea quota',
    leg.indexOf('Quota neve: n.d. (gfs025_frame_missing)') >= 0 &&
    leg.indexOf('Isolinee bianche: quota neve') < 0 &&
    leg.indexOf('Quota neve non disponibile (gfs025_frame_missing)') >= 0);
  const sec = byId['fm-snow-sectors'].innerHTML;
  ok('C38: settori giorno senza quota: titolo Accumulo, n.d. (gfs025_frame_missing), neve fino a 772 m (DEM), nessuna quota/avviso',
    sec.indexOf('Accumulo pioggia/neve per settore') >= 0 &&
    sec.indexOf('quota neve: n.d. (gfs025_frame_missing)') >= 0 &&
    sec.indexOf('neve nel modello fino a <b>772 m</b>') >= 0 &&
    sec.indexOf('quota FL') < 0 && sec.indexOf('data-warn="1"') < 0);
}

{
  // Manifest 404/legacy ma sectors.json con i flag: il client usa comunque i flag (fonte di verita').
  const env = makeGfsQuotaEnv({ manifestDaily: 404, manifestHourly: 404 });
  const ctx = env.ctx, byId = env.byId;
  ctx.snowMapActivate();
  await flush();
  ctx.snowModelChanged('ncep_gfs013');
  await flush(25);
  const sel = byId['fm-snow-model-select'];
  const opt = Array.prototype.find.call(sel.options || [], (o) => o && o.value === 'ncep_gfs013');
  ok('C39: manifest 404 ma sectors.json con snow_level_available true -> quota mostrata (flag da sectors)',
    !!opt && opt.textContent === 'NCEP GFS 0.013 (quota neve da GFS 0.25)' &&
    ctx.snowModelHasSnowLevel('ncep_gfs013') === true &&
    byId['fm-snow-sectors'].innerHTML.indexOf('quota FL\u2212500 l\u00ec: <b>824 m</b>') >= 0 &&
    byId['fm-legend'].innerHTML.indexOf('Isolinee bianche: quota neve minima del giorno') >= 0,
    (opt && opt.textContent));
}

// ---------- D. WIRING STATICO + RELEASE ----------
{
  const strip = (s) => s.replace(/\/\/[^\r\n]*/g, '').replace(/\/\*[\s\S]*?\*\//g, '');
  const fn = (name) => {
    const i = src.indexOf('function ' + name + '(');
    if (i < 0) return '';
    let j = src.indexOf('\n}', i);
    return src.slice(i, j + 2);
  };
  ok('D1: snowModelChanged chiama snowModelSet; snowModelSet resetta run/giorno e chiama fmLoadDomain(snowModel)',
    /snowModelSet\(value\)/.test(fn('snowModelChanged')) &&
    /fmSelectedRunId = null/.test(fn('snowModelSet')) && /fmUserMovedFrame = false/.test(fn('snowModelSet')) &&
    /fmLoadDomain\(snowModel\)/.test(fn('snowModelSet')) && /fmUpdateLegend\(\)/.test(fn('snowModelSet')));
  ok('D2: fmRebuild dichiara l\'assenza del composito per modello (fmSnowAbsentMessage) e non ricade su .om/altri domini',
    /fmSnowAbsentMessage\(fmVariable\)/.test(fn('fmRebuild')) &&
    /Questo modello non ha il composito giornaliero\./.test(src) &&
    /Questo modello non ha il composito orario\./.test(src) &&
    /Arriver\\u00e0 col prossimo ciclo ' \+ snowSrc/.test(src));
  ok('D3: fmSnowDailyEnsureSectors chiave region|domain|run, controllo dominio del payload, cache per dominio',
    /region \+ '\|' \+ domain \+ '\|' \+ runId/.test(fn('fmSnowDailyEnsureSectors')) &&
    /snowSectorsCache\[key\]/.test(fn('fmSnowDailyEnsureSectors')) &&
    /j\.domain !== domain/.test(fn('fmSnowDailyEnsureSectors')) &&
    /fmSnowSectorsUrl\(region, runId, domain\)/.test(fn('fmSnowDailyEnsureSectors')));
  ok('D4: legenda dinamica (fmSnowNote/snowModelSource) in entrambe le modalita\' e nota D2 parziale',
    (fn('fmPrecipSnowLegend').match(/fmSnowNote\(\)/g) || []).length === 4 &&
    (fn('fmPrecipSnowLegend').match(/snowModelSource\(\)/g) || []).length === 2 &&
    /solo a nord di 43,18\\u00b0N \(copertura parziale; Sud, Sicilia e Sardegna fuori dominio\)/.test(fn('fmPrecipSnowLegend')));
  ok('D5: snowMapActivate imposta default ECMWF e azzera cache settori; snowMapDeactivate ripristina default',
    /snowModel = FM_SYNTH_PRECIP_SNOW_DOMAIN;/.test(fn('snowMapActivate')) &&
    /fmDomain = \(typeof snowModelCurrent === 'function'\) \? snowModelCurrent\(\) : FM_SYNTH_PRECIP_SNOW_DOMAIN;/.test(fn('snowMapActivate')) &&
    /snowSectorsCache = Object\.create\(null\);/.test(fn('snowMapActivate')) &&
    /snowModel = FM_SYNTH_PRECIP_SNOW_DOMAIN;/.test(fn('snowMapDeactivate')));
  ok('D6: fmSnowSectorRowHtml: ramo outside_domain con null_reason e coverage_fraction; niente "nessuna neve"',
    /row\.outside_domain/.test(fn('fmSnowSectorRowHtml')) &&
    /data-null-reason=/.test(fn('fmSnowSectorRowHtml')) &&
    /fuori dominio del modello/.test(fn('fmSnowSectorRowHtml')) &&
    /senza dato nel modello/.test(fn('fmSnowSectorRowHtml')) &&
    /coverage_fraction/.test(fn('fmSnowSectorRowHtml')));
  ok('D7: fmSnowSectorsBodyHtml mostra il banner domain_coverage (complete false) con settori fuori/parziali',
    /domain_coverage/.test(fn('fmSnowSectorsBodyHtml')) && /data-coverage="partial"/.test(fn('fmSnowSectorsBodyHtml')) &&
    /sectors_outside_bbox/.test(fn('fmSnowSectorsBodyHtml')) && /sectors_partial_bbox/.test(fn('fmSnowSectorsBodyHtml')));
  ok('D8: nessuna modifica al selettore dominio generico ne\' alle altre metriche (fm-domain-select intatto)',
    /<select id="fm-domain-select" class="fm-select" onchange="fmDomainChanged\(\)"/.test(src) &&
    !/fm-snow-model-select/.test(fn('fmPopulateDomains')));
  ok('D9: wiring GFS 0.013: snowModelHasSnowLevel guidato dai flag manifest/sectors + ramo n.d. + guardia snow_cells assente + GFS 0.025 escluso',
    /function snowModelHasSnowLevel\(id\)/.test(src) &&
    /function fmSnowFlagsFromManifest\(j, variable\)/.test(src) &&
    /function fmSnowFlagsFromSectors\(j\)/.test(src) &&
    /function fmSnowManifestUrl\(variable, region, runId, domain\)/.test(src) &&
    /function fmSnowFlagsEnsure\(variable\)/.test(src) &&
    /snow_level_available/.test(src) && /gfs025_frame_missing/.test(src) &&
    /da GFS 0\.25/.test(src) &&
    /quota neve: n\.d\./.test(fn('fmSnowSectorRowHtml')) &&
    /non fornita dal modello/.test(fn('fmSnowSectorRowHtml')) &&
    /if \(snowCells === null\)/.test(fn('fmSnowSectorRowHtml')) &&
    /dato neve assente nel modello/.test(fn('fmSnowSectorRowHtml')) &&
    /GFS 0\.025 escluso: il modello non fornisce campi precipitazione/.test(src) &&
    /NCEP GFS 0\.013 \(solo accumulo, senza quota neve\)/.test(src));
}

// ---------- E. RELEASE ATTIVA 1.3.2.39 (BUILD 302; 1.3.2.38 rimosso) ----------
{
  const APP_VER = appVersion();
  const APP_FILE = appHtmlName();
  ok('E1: versione attiva 1.3.2.39, file mri-light-1.3.2.39.html, VERSION head BUILD=302',
    APP_VER === '1.3.2.39' && APP_FILE === 'mri-light-1.3.2.39.html' &&
    src.includes("const APP_VERSION = '1.3.2.39';") &&
    src.includes("const APP_RELEASE_DATE = '2026-12-30';") &&
    /^VERSION=1\.3\.2\.39\nBUILD=302\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.39\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.39\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=302\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.39 BUILD=302/.test(versionSrc));
  ok('E2: sw.js CACHE_NAME = mri-1.3.2.39; 1.3.2.38 rimosso; changelog 1.3.2.38 e 1.3.2.39 presenti',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.39';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.38.html')) &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.39.html')) &&
    /\{ version: '1\.3\.2\.38', date: '2026-12-30', changes: \[/.test(src) &&
    /\{ version: '1\.3\.2\.39', date: '2026-12-30', changes: \[/.test(src));
  ok('E3: VERSION conserva lo storico 1.3.2.38 (blocco e changelog restano) e 1.3.2.17',
    /VERSION=1\.3\.2\.38\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=301/.test(versionSrc) &&
    /VERSION=1\.3\.2\.17\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=280/.test(versionSrc));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
