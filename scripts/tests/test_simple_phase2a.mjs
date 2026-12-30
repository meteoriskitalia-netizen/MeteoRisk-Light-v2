#!/usr/bin/env node
// TEST SIMPLE 2.1 — FASE 2A: centraline leggere e cliccabili (index.json con
// fallback latest.json, default Raffica 3 ore, marker/popup, 5 più vicine) e
// radar animato (history/index.json, play/pausa, slider, stato tile reale) con
// overlay celle/tracce (convective_structures.json + storm_tracks.json,
// caricati solo nel layer Radar) e disclaimer "descrittore morfologico, non
// probabilità". Nessuna rete: usa i file reali del working tree e fixture
// sintetiche per l'archivio history (che vive sul branch radar-history).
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
failFast('SimpleFmt non esposto', F && typeof F.indexStationRows === 'function' && typeof F.radarFramesFrom === 'function');

// ---------- 1. centraline: index.json fonte primaria, fallback latest.json ----------
{
  const idxPath = path.join(ROOT, 'data', 'stations', 'index.json');
  const latPath = path.join(ROOT, 'data', 'stations', 'latest.json');
  ok('data/stations/index.json presente', fs.existsSync(idxPath));
  const rawIdx = fs.readFileSync(idxPath);
  const rawLat = fs.readFileSync(latPath);
  const IDX = JSON.parse(rawIdx.toString('utf8'));
  const LAT = JSON.parse(rawLat.toString('utf8'));
  const gzIdx = zlib.gzipSync(rawIdx, { level: 9 }).length;
  const gzLat = zlib.gzipSync(rawLat, { level: 9 }).length;
  const gzIdxN = gzIdx, gzLatN = gzLat;
  console.log(`    index.json: ${rawIdx.length} B raw / ${gzIdx} B gzip9 · latest.json: ${rawLat.length} B raw / ${gzLat} B gzip9`);
  ok('index.json: schema stations-index/1, 65 campi, stesse stazioni di latest.json',
    IDX.schema === 'stations-index/1' && IDX.station_fields.length === 65 &&
    IDX.count === IDX.stations.length && IDX.stations.length === LAT.stations.length,
    `${IDX.stations.length} stazioni`);
  ok('peso index.json < 50% di latest.json (raw e gzip9): risparmio >= 50%',
    rawIdx.length < rawLat.length * 0.5 && gzIdxN < gzLatN * 0.5,
    `raw ${(100 - rawIdx.length / rawLat.length * 100).toFixed(1)}% in meno, gzip ${(100 - gzIdxN / gzLatN * 100).toFixed(1)}% in meno`);
  const rows = F.indexStationRows(IDX);
  ok('indexStationRows ricostruisce tutte le stazioni con i campi nome/id/coord/obs_time',
    rows.length === IDX.stations.length &&
    rows.every((r) => typeof r.id === 'string' && typeof r.name === 'string' &&
      F.isNum(r.lat) && F.isNum(r.lon) && typeof r.obs_time === 'string' && typeof r.network === 'string'));
  ok('indexStationRows: schema errato o riga troncata -> nessuna stazione inventata',
    F.indexStationRows({ schema: 'altro', station_fields: ['id'], stations: [['x']] }).length === 0 &&
    F.indexStationRows({ schema: 'stations-index/1', station_fields: ['id', 'lat', 'lon', 'name', 'network', 'obs_time'],
      stations: [['solo-id']] }).length === 0 &&
    F.indexStationRows(null).length === 0);

  // Confronto valori con latest.json (stesso id): 0 differenze sui campi condivisi usati dalla Simple.
  const byId = new Map(LAT.stations.map((s) => [s.id, s]));
  const fields = ['temperature_2m', 'relative_humidity_2m', 'rain_1h_mm', 'rain_3h_mm',
    'wind_mean_1h_ms', 'wind_mean_3h_ms', 'gust_max_1h_ms', 'gust_max_3h_ms',
    'temp_max_1h_c', 'temp_max_3h_c', 'temp_min_1h_c', 'temp_min_3h_c'];
  let compared = 0, diffs = 0, nullDiff = 0;
  for (const r of rows) {
    const l = byId.get(r.id);
    if (!l) { diffs++; continue; }
    for (const f of fields) {
      const a = r[f], b = l[f];
      if (a == null && b == null) continue;
      if (typeof a === 'number' && typeof b === 'number') {
        compared++;
        if (Math.abs(a - b) > 1e-9) diffs++;
      } else { nullDiff++; }
    }
  }
  ok('valori index.json == latest.json sui 12 campi condivisi (stesso id)',
    compared > 5000 && diffs === 0 && nullDiff === 0, `confrontati ${compared}, diff ${diffs}, null-diff ${nullDiff}`);

  // Campi di copertura: index.json non li pubblica -> il gate non e' applicabile.
  const covUsedBySimple = ['rain_1h_coverage_frac', 'rain_3h_coverage_frac', 'wind_mean_1h_coverage_frac',
    'wind_mean_3h_coverage_frac', 'gust_max_1h_coverage_frac', 'gust_max_3h_coverage_frac',
    'temp_1h_coverage_frac', 'temp_3h_coverage_frac'];
  const covPresent = covUsedBySimple.filter((f) => IDX.station_fields.includes(f));
  ok('index.json NON pubblica i campi di copertura usati dalla Simple (solo gust_est_* ha coverage_frac)',
    covPresent.length === 0 && IDX.station_fields.includes('gust_est_3h_coverage_frac'), covPresent.join(','));
  const specIdx = F.stationSpecForSource('rain1h', '', 'index');
  const specLat = F.stationSpecForSource('rain1h', '', 'latest');
  ok('spec index: coverageField null, gate false, dataset index; spec latest: gate copertura attivo',
    specIdx.field === 'rain_1h_mm' && specIdx.coverageField === null && specIdx.coverageGate === false &&
    specIdx.dataset === 'index' && /non pubblica i campi di copertura/.test(specIdx.coverageNote || '') &&
    specLat.coverageField === 'rain_1h_coverage_frac' && specLat.coverageGate === true && specLat.dataset === 'latest');
  const specDay = F.stationSpecForSource('tmax', 'day', 'index');
  ok('spec tmax+day con fonte index: resta daily (campi da daily_summary, partial/coverage attivi)',
    specDay.source === 'daily' && specDay.coverageField === 'temp_day_coverage_frac' &&
    specDay.partialField === 'temp_day_partial' && specDay.dataset === 'index');

  // Default Raffica 3 ore e copertura dichiarata.
  ok('HTML: default Raffica 3 ore (option gust selected + finestra 3h selected)',
    /<option value="gust" selected>Raffica<\/option>/.test(html) &&
    /<option value="3h" selected>3 ore<\/option>/.test(html));
  ok('stato iniziale: stationsVar gust e stationsWindow 3h',
    /stationsVar: "gust", stationsWindow: "3h"/.test(html));
  const sg = F.stationSpecForSource('gust', '3h', 'index');
  const g = IDX.generated_at;
  const gs = F.stationFieldStats(sg, rows, g);
  const pct = gs.used / rows.length * 100;
  console.log(`    Raffica 3h (index.json): ${gs.used} usate / ${rows.length} (${pct.toFixed(1)}%), ${gs.total} con il campo ${sg.field}`);
  ok('raffica 3h su index.json: disponibile, campo gust_max_3h_ms, ~6-7% di copertura',
    sg.field === 'gust_max_3h_ms' && gs.available === true && gs.used > 250 && gs.used <= gs.total &&
    gs.total <= 400 && pct > 5.5 && pct < 7.5 && gs.reason === null,
    `${gs.used}/${gs.total}, copertura ${pct.toFixed(1)}%`);
  const gl = F.stationFieldStats(F.stationSpec('gust', '3h'), LAT.stations, LAT.generated_at);
  ok('fallback latest.json (gate copertura attivo) per raffica 3h: stesse stazioni usate',
    gl.available === true && Math.abs(gl.used - gs.used) <= 2, `${gl.used} vs ${gs.used}`);

  // Compatibilita' daily_summary -> coordinate da index.json (per id).
  const D = readJson('data/stations/daily_summary.json');
  const ids = new Set(rows.map((r) => r.id));
  const idsLatest = new Set(LAT.stations.map((s) => s.id));
  const dIds = Object.keys(D.stations);
  const missingDaily = dIds.filter((id) => !ids.has(id)).length;
  const missingLatest = dIds.filter((id) => !idsLatest.has(id)).length;
  ok('daily_summary.json: join per id con index.json (stesse assenze di latest.json, 0 regressioni)',
    missingDaily === missingLatest && dIds.length - missingDaily > 3000 && missingDaily <= 20,
    `${dIds.length} stazioni, senza coordinate ${missingDaily} (latest ${missingLatest})`);

  // Fallback nel codice: index prima, latest se fallisce.
  ok('HTML: fetchStationsDoc prova index.json e in catch usa latest.json (fallback dichiarato)',
    /getJSON\(DATA\.stationsIndex\)/.test(html) && /fallback latest\.json/.test(html) &&
    /getJSON\(DATA\.stations\)/.test(html) && /source: "latest", indexError:/.test(html));
  ok('DATA: presenti stationsIndex e stations (fallback) e daily_summary',
    /stationsIndex: "\.\.\/data\/stations\/index\.json"/.test(html) &&
    /stations: "\.\.\/data\/stations\/latest\.json"/.test(html) &&
    /stationsDaily: "\.\.\/data\/stations\/daily_summary\.json"/.test(html));
}

// ---------- 2. marker/popup, 5 più vicine, zero dichiarato ----------
{
  const spec = F.stationSpecForSource('gust', '3h', 'index');
  const pop = F.stationPopupHtml({ name: '<b>Muggia</b>', value: 4.56, obs_time: '2026-12-28T10:00:00Z', network: 'arpafvg' }, spec, 'OSMER <FVG>');
  ok('popup: nome (escapato), variabile, valore+unità, ora locale+UTC, rete',
    pop.includes('Raffica') && pop.includes('4,6 m/s') && pop.includes('Ora: 28/12 11:00') &&
    pop.includes('(2026-12-28T10:00:00Z)') && pop.includes('Rete: OSMER &lt;FVG&gt;') &&
    pop.includes('&lt;b&gt;Muggia&lt;/b&gt;') && !pop.includes('<b>Muggia</b>'),
    pop.slice(0, 180));
  ok('fmtDateTimeRome e fmtUtcClock', F.fmtDateTimeRome('2026-12-28T10:00:00Z') === '28/12 11:00' &&
    F.fmtUtcClock('2026-12-28T10:05:00Z') === '10:05' && F.fmtDateTimeRome(null) === '—');
  const pts = [
    { id: 'a', name: 'A', lat: 41.90, lon: 12.50, v: 1, net: 'x' },
    { id: 'b', name: 'B', lat: 41.91, lon: 12.50, v: 2, net: 'x' },
    { id: 'c', name: 'C', lat: 42.20, lon: 12.50, v: 3, net: 'x' },
    { id: 'd', name: 'D', lat: 40.00, lon: 12.50, v: 4, net: 'x' },
    { id: 'e', name: 'E', lat: 41.92, lon: 12.50, v: 5, net: 'x' },
    { id: 'f', name: 'F', lat: 41.93, lon: 12.50, v: 6, net: 'x' }
  ];
  const near = F.stationNearest(pts, 41.90, 12.50, 5);
  ok('stationNearest: 5 risultati ordinati per distanza, primo = punto sul posto, distanza km',
    near.length === 5 && near[0].id === 'a' && near[1].id === 'b' && near[2].id === 'e' &&
    near[3].id === 'f' && near[4].id === 'c' && near.every((p) => p.distanceKm >= 0) &&
    near[0].distanceKm < near[4].distanceKm);
  ok('stationNearest: limite personalizzabile e input vuoto -> lista vuota',
    F.stationNearest(pts, 41.9, 12.5, 3).length === 3 && F.stationNearest([], 41.9, 12.5, 5).length === 0);
  const col = F.stationColorHex(spec, 4.5);
  ok('stationColorHex: raffica 4,5 m/s nella classe vento < 5 m/s', col === F.WIND_CLASSES[0].color, col);

  ok('HTML: marker per stazione usata (circleMarker + canvas), popup al click e stop bubbling',
    /renderStationMarkers\(pts, spec\)/.test(html) && /L\.circleMarker\(\[p\.lat, p\.lon\]/.test(html) &&
    /bubblingMouseEvents: false/.test(html) && /openStationPopup\(\[p\.lat, p\.lon\], stationPopupHtmlFor\(p, spec\)\)/.test(html));
  ok('HTML: click sulla mappa in Centraline apre le 5 stazioni più vicine',
    /F\.stationNearest\(state\.stationsUsedPts, ev\.latlng\.lat, ev\.latlng\.lng, 5\)/.test(html) &&
    /5 stazioni più vicine/.test(html));
  ok('HTML: stato zero dichiarato (nessun marker né interpolazione, nessun valore inventato)',
    /0 stazioni usate/.test(html) && /nessun marker né interpolazione/.test(html) &&
    /nessun valore inventato/.test(html) && /st\.used === 0/.test(html));
  ok('HTML: legenda centraline con copertura %, fonte index/fallback e nota campi di copertura',
    /copertura " \+ F\.fmtNum\(pct, 1\) \+ "%"/.test(html) && /fonte index\.json/.test(html) &&
    /fonte latest\.json \(fallback/.test(html) && /spec\.coverageNote/.test(html));
  ok('HTML: zero usate -> nessun marker (renderStationMarkers non chiamata) e clear dei layer',
    /state\.stationsUsedPts = \[\];/.test(html) && /clearStationLayers\(\);/.test(html));
}

// ---------- 3. radar: frame da history, play/pausa, slider, stato tile reale ----------
{
  ok('radarSlotToIso: slot history -> ISO UTC', F.radarSlotToIso('2026-12-28T10-05-00Z') === '2026-12-28T10:05:00Z' &&
    F.radarSlotToIso('boh') === null);
  const slots = [];
  for (let h = 3; h <= 15; h++) slots.push(`2026-12-28T${String(h).padStart(2, '0')}-05-00Z`);
  const latestIso = '2026-12-28T15:05:00Z';
  const frames = F.radarFramesFrom({ radar_timestamp: latestIso }, { slots }, 12);
  ok('radarFramesFrom: ultimi 12 slot, ordinati, ultimo = radar_timestamp, nessun duplicato',
    frames.length === 12 && frames[11] === latestIso && new Set(frames).size === 12 &&
    frames[0] === '2026-12-28T04:05:00Z' && frames.every((x, i) => i === 0 || x > frames[i - 1]), frames[0] + ' … ' + frames[11]);
  const fNoLast = F.radarFramesFrom({ radar_timestamp: latestIso }, { slots: slots.slice(0, 11) }, 12);
  ok('radarFramesFrom: ultimo timestamp aggiunto se manca dall\'archivio',
    fNoLast[fNoLast.length - 1] === latestIso && fNoLast.length === 12);
  const fOnly = F.radarFramesFrom({ radar_timestamp: latestIso }, null, 12);
  ok('radarFramesFrom: history assente -> solo ultimo frame (fallback dichiarato)',
    fOnly.length === 1 && fOnly[0] === latestIso);
  const fHistOnly = F.radarFramesFrom({}, { slots }, 12);
  ok('radarFramesFrom: radar senza timestamp -> usa gli slot history', fHistOnly.length === 12 && fHistOnly[11] === '2026-12-28T15:05:00Z');
  const fFuture = F.radarFramesFrom({ radar_timestamp: '2026-12-28T10:05:00Z' },
    { slots: ['2026-12-28T09-05-00Z', '2026-12-28T10-05-00Z', '2026-12-28T11-05-00Z'] }, 12);
  ok('radarFramesFrom: nessun frame più recente del radar_timestamp pubblicato',
    fFuture.join(',') === '2026-12-28T09:05:00Z,2026-12-28T10:05:00Z', fFuture.join(','));
  ok('radarFramesFrom: dati vuoti -> nessun frame inventato',
    F.radarFramesFrom(null, null, 12).length === 0 && F.radarFramesFrom({}, { slots: ['x', null] }, 12).length === 0);
  ok('radarTimeLabel: UTC + ora di Roma (inverno +1, estate +2)',
    F.radarTimeLabel('2026-12-28T10:05:00Z') === '10:05 UTC (11:05 a Roma)' &&
    F.radarTimeLabel('2026-07-01T10:05:00Z') === '10:05 UTC (12:05 a Roma)' &&
    F.radarTimeLabel('boh') === '—', F.radarTimeLabel('2026-12-28T10:05:00Z'));

  ok('radarTileStatus: inattivo / caricamento / caricati / parziali / non disponibili',
    /nessuna immagine/.test(F.radarTileStatus(null)) &&
    /in caricamento/.test(F.radarTileStatus({ active: true, loaded: 0, errored: 0 })) &&
    F.radarTileStatus({ active: true, loaded: 4, errored: 0 }) === 'tile VMI caricati (4)' &&
    F.radarTileStatus({ active: true, loaded: 10, errored: 2 }) === 'tile VMI parziali: 10 caricati, 2 non disponibili' &&
    F.radarTileStatus({ active: true, loaded: 0, errored: 3 }) === 'tile VMI non disponibili (3 errori): resta lo stato testuale');
  ok('HTML: stato tile pilotato da tileload/tileerror (non più «tile VMI sovrapposti» fisso)',
    /layer\.on\("tileload", onRadarTileLoad\)/.test(html) && /layer\.on\("tileerror", onRadarTileError\)/.test(html) &&
    /F\.radarTileStatus\(state\.radarTileStats\)/.test(html) && !/tile VMI sovrapposti/.test(html));
  ok('HTML: layer radar con minNativeZoom 6, bounds Italia e maxNativeZoom 7 (niente tile z5 in 403)',
    /minNativeZoom: 6, maxNativeZoom: 7, maxZoom: 12/.test(html) && /bounds: L\.latLngBounds\(ITALY_BOUNDS\)/.test(html));
  ok('HTML: url tile VMI storici = bucket DPC /VMI/<YYYY>/<MM>/<DD>/<HHMM>/{z}/{x}/{y}/vmi.webp',
    /s3-prod-dpc-radar-webp-cache\.s3\.eu-south-1\.amazonaws\.com\/VMI\//.test(html) && /\/vmi\.webp/.test(html));
  ok('HTML: DATA.radarHistory = ../data/radar/history/index.json',
    /radarHistory: "\.\.\/data\/radar\/history\/index\.json"/.test(html));

  // Play/pausa + slider.
  ok('HTML: controlli radar (play/pausa aria-pressed, slider range con oninput, orario frame, checkbox celle)',
    /id="radar-play"[^>]*onclick="toggleRadarPlay\(\)"[^>]*aria-pressed="false"/.test(html) &&
    /id="radar-frame-slider"[^>]*type="range"[^>]*oninput="setRadarFrame\(this\.value\)"/.test(html) &&
    /id="radar-time"/.test(html) && /id="radar-cells-toggle"[^>]*checked[^>]*onchange="toggleRadarCells\(this\.checked\)"/.test(html));
  ok('HTML: play/pausa e slider implementati (setInterval RADAR_PLAY_MS, stop, setUrl, sync)',
    /var RADAR_MAX_FRAMES = 12/.test(html) && /var RADAR_PLAY_MS = 900/.test(html) &&
    /function toggleRadarPlay\(\)/.test(html) && /function stopRadarPlay\(\)/.test(html) &&
    /function setRadarFrame\(value\)/.test(html) && /state\.radarLayer\.setUrl\(url\)/.test(html) &&
    /setInterval\(function \(\) \{/.test(html) && /aria-valuetext/.test(html) &&
    /btn\.setAttribute\("aria-pressed", state\.radarPlaying \? "true" : "false"\)/.test(html));
  ok('HTML: play disabilitato con <2 frame; slider min/max sincronizzati',
    /sl\.disabled = n < 2/.test(html) && /btn\.disabled = n < 2/.test(html) && /sl\.max = String\(Math\.max\(0, n - 1\)\)/.test(html));
  ok('HTML: SimpleApp espone toggleRadarPlay/setRadarFrame/toggleRadarCells/RADAR_MAX_FRAMES',
    /toggleRadarPlay: toggleRadarPlay, setRadarFrame: setRadarFrame, toggleRadarCells: toggleRadarCells/.test(html) &&
    /RADAR_MAX_FRAMES: RADAR_MAX_FRAMES/.test(html));
  ok('HTML: l\'animazione non parte al boot (caricamento on-demand in loadRadar)',
    /if \(name === "radar"\) loadRadar\(\)/.test(html) && /window\.toggleRadarPlay = toggleRadarPlay/.test(html));
}

// ---------- 4. overlay celle/tracce: dati reali, tooltip, dettaglio, disclaimer, peso ----------
{
  const CS = readJson('data/radar/convective_structures.json');
  const ST = readJson('data/radar/storm_tracks.json');
  ok('convective_structures.json: structures[] con SOI/intensità/moto; summary coerente',
    Array.isArray(CS.structures) && CS.structures.length === CS.summary.structures &&
    CS.structures.every((s) => Array.isArray(s.position) && s.position.length === 2) &&
    CS.summary.on_latest_frame === CS.structures.filter((s) => s.on_latest_frame).length,
    `${CS.structures.length} strutture, ${CS.summary.on_latest_frame} sull'ultimo frame`);
  const s0 = CS.structures[0];
  const tip = F.radarTooltipText(s0);
  ok('tooltip: cella/struttura, SOI, intensità, moto (numerico o n.d. con motivo)',
    /^(Cella|Struttura) /.test(tip) && /SOI \d+ \(/.test(tip) && /intensità max [\d,]+ dBZ/.test(tip) &&
    (/moto [\d,]+ km\/h verso \d+°/.test(tip) || /moto n\.d\. \([a-z0-9_]+\)/.test(tip)), tip);
  const sNull = { structure_id: 'CS-X', track_type: 'storm_object', soi: null, level: 'boh', intensity: {}, motion: { motion_null_reason: 'nope' }, on_latest_frame: false };
  const tipNull = F.radarTooltipText(sNull);
  ok('tooltip: campi null dichiarati (n.d., motivo) e "non sull\'ultimo frame"',
    /Struttura CS-X/.test(tipNull) && /SOI n\.d\./.test(tipNull) && /intensità n\.d\./.test(tipNull) &&
    /moto n\.d\. \(nope\)/.test(tipNull) && /non sull'ultimo frame/.test(tipNull), tipNull);
  const det = F.radarDetailHtml(s0);
  ok('dettaglio: id, SOI, intensità, moto, fase, area, track, ultimo frame',
    det.includes(s0.structure_id) && /SOI \(0-100\)/.test(det) && /Intensità/.test(det) && /Moto/.test(det) &&
    /Fase/.test(det) && /Area/.test(det) && /Track/.test(det) && /Ultimo frame/.test(det));
  ok('dettaglio: disclaimer «Descrittore morfologico, non probabilità» + chiusura accessibile',
    /Descrittore morfologico, non probabilità/.test(det) && /onclick="hideRadarDetail\(\)"/.test(det) &&
    /aria-label="Chiudi il dettaglio della struttura"/.test(det));
  let matched = 0;
  for (const s of CS.structures) {
    const t = F.radarTrackForStructure(s, ST);
    const line = F.radarTrackPolyline(t, 12);
    if (t && line.length >= 2) matched++;
    if (t && line.some((p) => !(p[0] > 30 && p[0] < 50 && p[1] > 5 && p[1] < 20))) matched = -999;
  }
  ok('storm_tracks.json: tracce abbinate alle strutture (track_id/system_key), polilinea [lat,lon] valida',
    matched === CS.structures.length, `${matched}/${CS.structures.length}`);
  ok('radarTrackForStructure: nessuna traccia -> null (nessuna linea inventata)',
    F.radarTrackForStructure({ track_id: 999999, system_key: 'x:999999' }, ST) === null &&
    F.radarTrackPolyline(null, 12).length === 0);

  ok('HTML: overlay celle/tracce su layer Radar con tooltip, click toggle dettaglio e mappa chiude',
    /convective_structures\.json/.test(html) && /storm_tracks\.json/.test(html) &&
    /marker\.bindTooltip\(esc\(F\.radarTooltipText\(s\)\)/.test(html) &&
    /toggleRadarDetail\(s\.structure_id \|\| ""\)/.test(html) &&
    /if \(state\.radarDetailId === id\) \{ hideRadarDetail\(\); return; \}/.test(html) &&
    /id="radar-detail"[^>]*role="region"[^>]*aria-live="polite"/.test(html));
  ok('HTML: caricamento on-demand solo nel layer Radar (fetchRadarOverlay non chiamata al boot)',
    /function fetchRadarOverlay\(force\)/.test(html) && /function ensureRadarOverlay\(\)/.test(html) &&
    /ensureRadarOverlay\(\);/.test(html) && /radarStructures: "\.\.\/data\/radar\/convective_structures\.json"/.test(html) &&
    /radarTracks: "\.\.\/data\/radar\/storm_tracks\.json"/.test(html) &&
    !/getJSON\(DATA\.radarStructures\)[\s\S]{0,120}boot\(\)/.test(html));
  ok('HTML: checkbox Celle/tracce spegne overlay e nasconde dettaglio',
    /function toggleRadarCells\(checked\)/.test(html) && /if \(state\.radarOverlayOn\) ensureRadarOverlay\(\); else \{ renderRadarOverlay\(\); hideRadarDetail\(\); \}/.test(html));
  ok('HTML: errore celle/tracce dichiarato in status e legenda (niente caricamento eterno)',
    /celle\/tracce non disponibili: " \+ state\.radarStructuresError/.test(html) &&
    /tracce non disponibili: " \+ state\.radarTracksError/.test(html));
  const note = /var RADAR_OVERLAY_WEIGHT_NOTE = "([^"]+)"/.exec(html);
  ok('HTML: peso celle/tracce dichiarato (~1,05 MB raw / ~107 KB gzip) e disclaimer nella legenda',
    !!note && /1,05 MB raw/.test(note[1]) && /107 KB gzip/.test(note[1]) &&
    /descrittore morfologico, non probabilità/i.test(html) && /SOI 0-100/.test(html));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
