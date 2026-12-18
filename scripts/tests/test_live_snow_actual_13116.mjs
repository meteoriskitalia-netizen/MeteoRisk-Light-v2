// 1.3.1.16 - TEST dedicato «NEVE ATTUALE nel pannello LIVE»:
//  A) il layer «Neve prevista (punti 306)» (1.3.1.13) e' stato RIMOSSO;
//  B) «Neve stimata radar+T»: overlay raster + legenda STIMA non osservazione,
//     formula Stull 2011, soglie, stato 0 pixel, fallback unavailable;
//  C) «Neve in atto (METAR)»: marker osservati, popup con quota/Tw/visibilita'/
//     eta', stato «0 stazioni in questo momento»;
//  D) nota legenda radar LibreWXR snow=1 = stima IFS.
// Il blocco //#snowactual13116# viene eseguito in sandbox vm con DOM/L/fetch finti.
import fs from 'node:fs';
import vm from 'node:vm';
import { appPath } from './_app_path.mjs';

const html = fs.readFileSync(appPath(), 'utf8');

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail !== undefined ? ' -- ' + JSON.stringify(detail) : ''));
  }
}

// ---------- A. rimozione layer punti 306 ----------
check('A1: toggle live-toggle-snowpoints assente', !/live-toggle-snowpoints/.test(html));
check('A2: box live-snowpoints-box assente', !/live-snowpoints-box/.test(html));
check('A3: blocco //#snow13113# assente', !/\/\/#snow13113#/.test(html));
check('A4: funzioni snowPoints* assenti',
  !/function toggleLiveSnowPoints/.test(html) &&
  !/function snowPointsRender/.test(html) &&
  !/liveShowSnowPoints/.test(html) &&
  !/snowPointsSetActive/.test(html));

// ---------- B/C/D. presenza toggle, box, etichette ----------
check('B1: toggle live-toggle-snowest presente con handler',
  /id="live-toggle-snowest"[^>]*onclick="toggleLiveSnowEst\(\)"/.test(html));
check('B2: toggle live-toggle-snowmetar presente con handler',
  /id="live-toggle-snowmetar"[^>]*onclick="toggleLiveSnowMetar\(\)"/.test(html));
check('B3: box live-snowest-box con titolo STIMA non osservazione',
  /id="live-snowest-title">Neve stimata radar \+ temperatura — STIMA, non osservazione</.test(html));
check('B4: box snowest contiene formula Stull 2011 e soglie 0,5/1,5',
  /id="live-snowest-note"[\s\S]{0,900}Stull 2011[\s\S]{0,400}Tw ≤ 0,5 °C[\s\S]{0,200}1,5 °C/.test(html));
check('C1: box live-snowmetar-box con titolo OSSERVATO',
  /id="live-snowmetar-title">Neve in atto \(METAR\/SPECI\) — OSSERVATO</.test(html));
check('C2: box snowmetar cita «0 stazioni» e QC wet-bulb 2,5 °C',
  /id="live-snowmetar-note"[\s\S]{0,700}«0 stazioni»[\s\S]{0,500}≤ 2,5 °C/.test(html));
check('D1: legenda LibreWXR dichiara snow=1 come stima IFS non osservazione',
  /LibreWXR<\/b>: la tinta neve delle tile \(parametro snow=1\) è una <b>STIMA del modello ECMWF IFS 0,1°<\/b>/.test(html) &&
  /non è OPERA, non è un\\'osservazione/.test(html));
check('E1: chiusura pannello LIVE spegne entrambi i layer',
  /liveShowSnowEst = false;[\s\S]{0,400}snowEstSetActive\(false\);[\s\S]{0,400}liveShowSnowMetar = false;[\s\S]{0,400}snowMetarSetActive\(false\);/.test(html));
check('E2: refreshLivePanel aggiorna i due layer',
  /if \(liveShowSnowEst\) snowEstRefresh\(\);[\s\S]{0,200}if \(liveShowSnowMetar\) snowMetarRefresh\(\);/.test(html));

// ---------- F. comportamento in sandbox vm ----------
const i0 = html.indexOf('//#snowactual13116# BEGIN');
const i1 = html.indexOf('//#snowactual13116# END');
if (i0 < 0 || i1 < 0) throw new Error('blocco //#snowactual13116# assente');
const block = html.slice(i0, i1);

function makeSandbox(fetchImpl) {
  const els = {};
  function el(id) {
    if (!els[id]) {
      els[id] = {
        id, innerText: '', innerHTML: '', style: {},
        classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } }
      };
    }
    return els[id];
  }
  const layers = { overlays: [], groups: [], markers: [] };
  const sandbox = {
    console, Date, Math, Number, String, isFinite, parseInt, JSON, Promise,
    document: { getElementById: (id) => el(id) },
    fetch: fetchImpl,
    map: (() => {
      const panes = {};
      return {
        options: { crs: { unproject: (p) => p } },
        hasLayer: () => false,
        removeLayer: () => {},
        addLayer: () => {},
        getPane: (name) => panes[name] || null,
        createPane: (name) => { panes[name] = { style: {} }; },
      };
    })(),
    L: {
      point: (x, y) => ({ x, y }),
      latLngBounds: (a, b) => ({ a, b }),
      imageOverlay: (url, bounds, opts) => {
        const o = { url, bounds, opts, addTo(m) { layers.overlays.push(o); return o; } };
        return o;
      },
      circleMarker: (ll, opts) => {
        const m = { ll, opts, popup: null, tooltip: null,
          bindPopup(h) { this.popup = h; return this; },
          bindTooltip(h) { this.tooltip = h; return this; } };
        layers.markers.push(m);
        return m;
      },
      layerGroup: (arr) => ({ _arr: arr, addTo(m) { layers.groups.push(this); return this; }, getLayers() { return this._arr; } }),
    },
    __els: els, __layers: layers,
    liveShowSnowEst: false, snowEstActive: false, snowEstLayer: null, snowEstLastRender: null,
    liveShowSnowMetar: false, snowMetarActive: false, snowMetarLayer: null,
    snowMetarLastRender: null, snowMetarData: null,
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(block, sandbox);
  return sandbox;
}

const estPayload = {
  schema: 'meteorisk.snow_estimate/1', available: true, null_reason: null,
  generated_at: '2026-12-18T00:36:00Z',
  label: 'STIMA — non osservazione',
  formula: 'Tw = Stull 2011 da T (TEMP DPC ~2 km) e RH (Open-Meteo best_match); SRI DPC > 0,1 mm/h; neve Tw <= 0,5 C, mista 0,5 < Tw <= 1,5 C',
  radar_slot_iso: '2026-12-18T00:30:00Z', temp_slot_iso: '2026-12-18T00:00:00Z',
  grid: { crs: 'EPSG:3857', bounds: [504349.918, 4173378.794, 2278637.352, 6081022.777], width: 1183, height: 1272, resolution_m: 1500 },
  image: { file: 'snow_est.webp', available: true, bytes: 5544 },
  counts: { snow_pixels: 10777, mixed_pixels: 3667, precip_pixels: 151763, snow_pct_of_precip: 7.101, snow_area_km2: 24248.25, mixed_area_km2: 8250.75 },
};
const metarPayload = {
  schema: 'meteorisk.snow_metar/1', generated_at: '2026-12-18T00:50:00Z',
  stations_total: 74, stations_fresh: 50, stations_snow: 1, stations_pure: 1,
  stations_mixed: 0, stations_rejected_qc: 0, max_age_min: 90, qc_tw_max_c: 2.5,
  stations: [{
    id: 'LIVP', name: 'Paganella', lat: 46.1434, lon: 11.0376, elevation_m: 2129,
    phenomenon: '-SN', label: 'Neve debole', kind: 'pure', intensity: 'light',
    visibility_m: 100, temp_c: -2, dewpoint_c: -2, tw_c: -2.15, rh_pct: 100,
    valid_utc: '2026-12-17T23:55:00Z', age_min: 55, qc: 'ok', qc_reason: null,
    raw: 'LIVP 172355Z AUTO 17012KT 0100 -SN FZFG M02/M02 Q1016'
  }],
  qc_rejected: [],
};
const zeroMetarPayload = Object.assign({}, metarPayload, {
  stations_snow: 0, stations_pure: 0, stations: [], generated_at: '2026-12-18T01:10:00Z'
});

const tests = [];
function t(name, fn) { tests.push([name, fn]); }

t('F1: snowEstStatusText zero pixel -> «nessuna neve stimata» e STIMA', (sb) => {
  const s = sb.snowEstStatusText(Object.assign({}, estPayload, {
    counts: { snow_pixels: 0, mixed_pixels: 0, precip_pixels: 2000 }
  }));
  return s.includes('STIMA — non osservazione') && s.includes('nessuna neve stimata') &&
    s.includes('00:30Z');
});
t('F2: snowEstStatusText conteggi/aree/percentuale/timestamp TEMP', (sb) => {
  const s = sb.snowEstStatusText(estPayload);
  return s.includes('10777 pixel neve') && s.includes('3667 pixel mista') &&
    s.includes('151763') && s.includes('7,1% neve') && s.includes('00:30Z') &&
    s.includes('00:00Z');
});
t('F3: snowEstStatusText unavailable dichiara il motivo', (sb) => {
  const s = sb.snowEstStatusText({ available: false, null_reason: 'temperature_missing:X' });
  return s.includes('non disponibile') && s.includes('temperature_missing:X');
});
t('F4: snowEstRefresh crea overlay snow_est.webp e lastRender coerente', async (sb) => {
  sb.snowEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => estPayload });
  await sb.snowEstRefresh();
  const lr = sb.snowEstLastRender;
  return lr && lr.ok === true && lr.available === true && lr.layerCount === 1 &&
    sb.__layers.overlays.length === 1 &&
    sb.__layers.overlays[0].url === 'data/radar/snow_est.webp' &&
    sb.__layers.overlays[0].opts.pane === 'snowEstPane' &&
    sb.__els['live-snowest-status'].innerText.includes('STIMA — non osservazione') &&
    sb.__els['live-snowest-meta'].innerText.includes('Stull 2011');
});
t('F5: snowEstRefresh unavailable -> nessun overlay', async (sb) => {
  sb.snowEstActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => ({ available: false, null_reason: 'temperature_missing' }) });
  await sb.snowEstRefresh();
  return sb.snowEstLastRender.ok === false && sb.snowEstLastRender.layerCount === 0 &&
    sb.__layers.overlays.length === 0 &&
    sb.__els['live-snowest-status'].innerText.includes('temperature_missing');
});
t('F6: snowEstRefresh fetch fallito -> messaggio, nessun layer inventato', async (sb) => {
  sb.snowEstActive = true;
  sb.fetch = async () => ({ ok: false, status: 404 });
  await sb.snowEstRefresh();
  return sb.snowEstLastRender.ok === false && sb.__layers.overlays.length === 0 &&
    sb.__els['live-snowest-status'].innerText.includes('HTTP 404');
});
t('F7: snowMetarRefresh con LIVP crea 1 marker e popup completo', async (sb) => {
  sb.snowMetarActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => metarPayload });
  await sb.snowMetarRefresh();
  const lr = sb.snowMetarLastRender;
  if (!(lr && lr.stationCount === 1 && lr.layerCount === 1 && sb.__layers.markers.length === 1)) return false;
  const mk = sb.__layers.markers[0];
  return mk.popup.includes('LIVP') && mk.popup.includes('Neve debole') &&
    mk.popup.includes('OSSERVATO METAR/SPECI') && mk.popup.includes('Quota 2129 m') &&
    mk.popup.includes('-2,15') && mk.popup.includes('Visibilità 100 m') &&
    mk.popup.includes('età') && mk.opts.fillColor === '#7dd3fc' &&
    mk.opts.pane === 'markerPane' && mk.opts.radius === 9 &&
    lr.stations[0].color === '#7dd3fc' && lr.stations[0].tw_c === -2.15 &&
    sb.__els['live-snowmetar-status'].innerText.includes('1 stazioni segnalano neve') &&
    sb.__els['live-snowmetar-status'].innerText.includes('OSSERVATO');
});
t('F8: snowMetarRefresh con 0 stazioni dichiara «0 stazioni in questo momento»', async (sb) => {
  sb.snowMetarActive = true;
  sb.fetch = async () => ({ ok: true, json: async () => zeroMetarPayload });
  await sb.snowMetarRefresh();
  const lr = sb.snowMetarLastRender;
  const st = sb.__els['live-snowmetar-status'].innerText;
  return lr.stationCount === 0 && lr.layerCount === 0 && sb.__layers.markers.length === 0 &&
    st.includes('0 stazioni in questo momento segnalano neve') &&
    st.includes('74 stazioni nella rete') && st.includes('50 con bollettino entro 90 min');
});
t('F9: colori intensita light/moderate/heavy/mixed', (sb) => {
  return sb.snowMetarColor({ kind: 'pure', intensity: 'light' }) === '#7dd3fc' &&
    sb.snowMetarColor({ kind: 'pure', intensity: 'moderate' }) === '#3b82f6' &&
    sb.snowMetarColor({ kind: 'pure', intensity: 'heavy' }) === '#1e3a8a' &&
    sb.snowMetarColor({ kind: 'mixed', intensity: 'moderate' }) === '#f59e0b';
});
t('F10: snowMetarRefresh fetch fallito non dice 0 stazioni', async (sb) => {
  sb.snowMetarActive = true;
  sb.fetch = async () => ({ ok: false, status: 503 });
  await sb.snowMetarRefresh();
  return sb.snowMetarLastRender.ok === false &&
    sb.__els['live-snowmetar-status'].innerText.includes('non disponibile') &&
    sb.__els['live-snowmetar-status'].innerText.includes('non significa 0 stazioni');
});
t('F11: snowEstFmtTime formatta UTC (oggi/data)', (sb) => {
  return sb.snowEstFmtTime('2026-12-18T00:30:00Z').endsWith('00:30Z') &&
    sb.snowEstFmtTime(null) === 'n/d';
});
t('F12: snowEstSetActive(false) rimuove box e azzera lastRender', (sb) => {
  sb.snowEstLastRender = { ok: true };
  sb.snowEstSetActive(false);
  return sb.snowEstActive === false && sb.__els['live-snowest-box'].style.display === 'none' &&
    sb.snowEstLastRender === null;
});
t('F13: snowMetarSetActive(false) rimuove box e azzera lastRender', (sb) => {
  sb.snowMetarLastRender = { ok: true };
  sb.snowMetarSetActive(false);
  return sb.snowMetarActive === false && sb.__els['live-snowmetar-box'].style.display === 'none' &&
    sb.snowMetarLastRender === null;
});

(async () => {
  for (const [name, fn] of tests) {
    const sb = makeSandbox(async () => { throw new Error('fetch non mockato'); });
    let res = false;
    try {
      res = await fn(sb);
    } catch (e) {
      res = false;
      console.log('  [ERR] ' + name + ': ' + (e && e.stack ? e.stack.split('\n')[0] : e));
    }
    check(name, res === true);
  }
  if (failures) {
    console.error('FALLITI: ' + failures + ' su ' + tests.length + ' (piu\' i controlli statici)');
    process.exit(1);
  }
  console.log('TUTTI I TEST 1.3.1.16 PASS');
})().catch((e) => { console.error(e); process.exit(1); });
