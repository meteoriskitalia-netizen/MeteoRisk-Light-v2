#!/usr/bin/env node
// TEST SIMPLE 2.1 - FASE 2B: layer LIVE "In Italia ora".
// Copre: mini-player nowcast (+15/+30/+60, max +90, limiti/non NWP, fallback),
// riga eventi LIVE (SRI pioggia intensa, grandine MESH >=19,05, raffiche
// wind_gust_10m >25/40/60/80 km/h, neve METAR + stima radar+TEMP), conteggi
// con 0 dichiarato / n/d, click->centra, satellite IR+GeoColour con fallback.
// Nessuna rete: file reali del working tree + fixture sintetiche.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import zlib from 'zlib';
import { fileURLToPath } from 'url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = path.join(ROOT, 'simple', 'index.html');
const html = fs.readFileSync(HTML_PATH, 'utf8');
const RAW_HTML = fs.readFileSync(HTML_PATH);

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` — ${detail}` : ''}`);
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
function exists(rel) { return fs.existsSync(path.join(ROOT, rel)); }

// ---------- estrazione blocco puro ----------
const m = /<script id="simple-formatters">([\s\S]*?)<\/script>/.exec(html);
failFast('blocco <script id="simple-formatters"> non trovato', !!m);
const ctx = { window: {}, Intl, Math, Date, isFinite, parseInt };
vm.runInNewContext(m[1], ctx);
const F = ctx.SimpleFmt || ctx.window.SimpleFmt;
failFast('SimpleFmt non esposto', F && typeof F.nowcastLeads === 'function' && typeof F.liveEventsFrom === 'function' && typeof F.satelliteFrames === 'function');

const TOP = 5;

// ---------- 1. nowcast: lead ufficiali +15/+30/+60, max 90, limiti/fallback ----------
{
  console.log('1. Nowcast mini-player');
  const NC = readJson('data/radar/nowcast.json');
  const n = F.nowcastLeads(NC);
  ok('payload reale: available=true, slot sorgente normalizzato, lead_origin source_slot',
    n.available === true && n.sourceSlot === NC.source_slot && n.leadOrigin === NC.lead_origin,
    `slot ${n.sourceSlot} · origine ${n.leadOrigin}`);
  ok('mini-player Simple limitato a +60 (payload truncation.max_lead_min = 90 dichiarato)', n.maxLeadMin === 60 && n.payloadMaxLeadMin === 90 && NC.truncation.max_lead_min === 90, `max ${n.maxLeadMin} payload ${n.payloadMaxLeadMin}`);
  const wantLeads = (NC.official_leads || [15, 30, 60]).slice().sort((a, b) => a - b);
  ok('3 frame ufficiali +15/+30/+60 dal payload', n.frames.length === 3 && n.frames.map((f) => f.leadMin).join(',') === wantLeads.join(','),
    n.frames.map((f) => '+' + f.leadMin + ' ' + f.image).join(' | '));
  let framesOk = true, statOk = true, imgBytes = [];
  for (const f of n.frames) {
    const src = (NC.leads || []).find((l) => l.lead_min === f.leadMin);
    if (!src || f.validTime !== src.valid_time || f.image !== src.image || f.official !== (src.official === true)) framesOk = false;
    if (f.maxMmh !== src.stats.max_mmh || f.area05Km2 !== src.stats.area_by_threshold_km2['0.5']) statOk = false;
    const ip = path.join(ROOT, 'data', 'radar', f.image);
    if (!fs.existsSync(ip)) { framesOk = false; continue; }
    const b = fs.readFileSync(ip);
    imgBytes.push(b.length);
    if (b.slice(0, 4).toString('ascii') !== 'RIFF' || b.slice(8, 12).toString('ascii') !== 'WEBP') framesOk = false;
  }
  ok('valid_time, image, official, stats (max mm/h e area >=0,5) coincidono col payload', framesOk && statOk);
  ok('le 3 immagini WebP esistono e sono leggere (misurate, non stimate)', imgBytes.length === 3 && imgBytes.every((b) => b > 1000 && b < 40000),
    `${imgBytes.join(' + ')} B = ${imgBytes.reduce((a, b) => a + b, 0)} B`);
  ok('limiti dichiarati nel payload: trasporto puro, niente crescita/decadimento, troncamento a +90', /Trasporto puro/.test(NC.limits) && /\+90 minuti/.test(NC.limits) && /non e' rumore|non è rumore|non crea pioggia/.test(NC.limits));

  const bad = F.nowcastLeads({ available: false, null_reason: 'dato di test mancante' });
  ok('available=false: nessun frame, motivo dichiarato (non 0 finto)', bad.available === false && bad.frames.length === 0 && /dato di test mancante/.test(bad.reason), bad.reason);
  const noLeads = F.nowcastLeads({ available: true, source_slot: '2026-01-01T00:00:00Z', leads: [] });
  ok('available=true senza lead: non disponibile con motivo', noLeads.available === false && /senza lead/.test(noLeads.reason));
  const syn = F.nowcastLeads({
    available: true, source_slot: '2026-01-01T00:00:00Z', official_leads: [15, 30],
    leads: [
      { lead_min: 15, image: '../../etc/passwd.webp', stats: { max_mmh: 1.5 } },
      { lead_min: 30, valid_time: '2026-01-01T00:45:00Z', image: 'nowcast_lead030.webp' },
      { lead_min: 60, image: 'nowcast_lead060.webp' }
    ]
  });
  ok('solo lead ufficiali; nome immagine non sicuro -> fallback nowcast_leadNNN.webp; valid_time mancante = slot+lead',
    syn.frames.length === 2 && syn.frames[0].leadMin === 15 && syn.frames[0].image === 'nowcast_lead015.webp' &&
    syn.frames[0].validTime === '2026-01-01T00:15:00Z' && syn.frames[1].validTime === '2026-01-01T00:45:00Z',
    JSON.stringify(syn.frames.map((f) => [f.leadMin, f.image, f.validTime])));
  const syn2 = F.nowcastLeads({
    available: true, source_slot: '2026-01-01T00:00:00Z',
    leads: [{ lead_min: 10, image: 'a.webp' }, { lead_min: 15, image: 'b.webp' }, { lead_min: 30, image: 'c.webp' }, { lead_min: 60, image: 'd.webp' }]
  });
  ok('official_leads assente -> fallback ai lead 15/30/60 presenti; lead > +60 esclusi', syn2.frames.map((f) => f.leadMin).join(',') === '15,30,60');
  const syn90 = F.nowcastLeads({ available: true, source_slot: '2026-01-01T00:00:00Z', official_leads: [15, 30, 60, 90], leads: [{ lead_min: 15, image: 'a.webp' }, { lead_min: 30, image: 'b.webp' }, { lead_min: 60, image: 'c.webp' }, { lead_min: 90, image: 'd.webp' }] });
  ok('lead +90 del payload escluso dal mini-player Simple (max +60)', syn90.frames.map((f) => f.leadMin).join(',') === '15,30,60' && syn90.maxLeadMin === 60 && F.NOWCAST_MAX_LEAD_MIN === 60, syn90.frames.map((f) => f.leadMin).join(','));

  ok('HTML: titolo «Pioverà nelle prossime 3 ore?» + risposta parziale +60 minuti (non 3 ore piene; payload può dichiarare +90)',
    html.includes('Pioverà nelle prossime 3 ore?') && /Risposta parziale:<\/b> il nowcast copre fino a <b>\+60 minuti<\/b> \(mini-player Simple limitato a \+60; il payload può dichiarare fino a \+90\), non 3 ore piene/.test(html));
  ok('HTML: etichetta «trasporto del radar (nowcasting, non previsione NWP)» e limiti (truncation.max_lead_min)',
    html.includes('Trasporto del radar (nowcasting, non previsione NWP)') && /truncation\.max_lead_min=/.test(html) &&
    /Trasporto puro senza crescita\/decadimento fisico/.test(html) && /Non è una previsione del modello NWP/.test(html));
  ok('HTML: mini-player con play/pausa, step -1/+1, lead cliccabili, aria-pressed, NOWCAST_PLAY_MS',
    /id="nowcast-play"[^>]*onclick="toggleNowcastPlay\(\)"[^>]*aria-pressed="false"/.test(html) && /id="nowcast-prev"[^>]*onclick="stepNowcast\(-1\)"/.test(html) &&
    /id="nowcast-next"[^>]*onclick="stepNowcast\(1\)"/.test(html) && /class="nc-lead"[^>]*onclick="setNowcastLead\(/.test(html) &&
    /function toggleNowcastPlay\(\)/.test(html) && /NOWCAST_PLAY_MS = 1100/.test(html) && /setInterval\(function \(\) \{/.test(html));
  ok('HTML: fallback immagine nowcast dichiarato (errore di caricamento, resta il dato testuale, nessuna immagine inventata)',
    /function nowcastImgError\(/.test(html) && /Immagine \+/.test(html) && /non disponibile<\/b> \(errore di caricamento\): resta il dato testuale/.test(html) &&
    /Nessuna immagine inventata/.test(html) && /Nowcast non disponibile/.test(html) && /Nessuna immagine o previsione inventata/.test(html));
  ok('HTML: sfondo nowcast_bg.webp dichiarato nel CSS (contesto, non previsione) + img ora richiesta solo nel layer LIVE',
    /nowcast_bg\.webp/.test(html) && /nowcastImageBase: "\.\.\/data\/radar\/"/.test(html) && /nowcast: "\.\.\/data\/radar\/nowcast\.json"/.test(html));
}

// ---------- 2. pioggia intensa SRI ----------
{
  console.log('2. Pioggia intensa (SRI)');
  const D = readJson('data/radar/rain_intense.json');
  const r = F.rainEventsFrom(D);
  const expectEvents = (D.events || []).filter((e) => e && Array.isArray(e.centroid) && e.centroid.length === 2 &&
    isFinite(Number(e.centroid[0])) && isFinite(Number(e.centroid[1])));
  ok('payload reale: available, soglia 30 mm/h, slot, conteggio = eventi validi',
    r.available === (D.available === true) && r.threshold === (D.threshold_mmh || 30) && r.slot === (D.radar_timestamp || D.slot_iso) && r.count === expectEvents.length,
    `count ${r.count} · slot ${r.slot} · max SRI ${JSON.stringify(D.coverage && D.coverage.sri_max_mmh)}`);
  ok('payload reale: 0 eventi resta available=true, count 0 (0 dichiarato, non n/d)',
    D.available !== true || (r.count === 0 ? (r.available === true && r.events.length === 0) : (r.count === expectEvents.length)));
  if (r.count) ok('eventi reali ordinati per max_mmh decrescente', r.events.every((x, i) => i === 0 || x.maxMmh <= r.events[i - 1].maxMmh));
  const syn = F.rainEventsFrom({
    available: true, radar_timestamp: '2026-01-01T10:00:00Z', threshold_mmh: 30, coverage: { sri_max_mmh: 55, valid_pixels: 1000 },
    events: [
      { event_id: 'RI-01', rank: 1, centroid: [12.5, 41.9], max_mmh: 42.38, mean_mmh: 38.5, area_km2: 19, pixels: 19 },
      { event_id: 'ROTTA', rank: 9, centroid: ['x', 41], max_mmh: 99 },
      { event_id: 'RI-02', rank: 2, centroid: [10.56, 43.77], max_mmh: 55, mean_mmh: 50, area_km2: 8, pixels: 8 }
    ]
  });
  ok('sintetico: centroidi non validi scartati, ordinamento per max_mmh, campi preservati',
    syn.available && syn.count === 2 && syn.events[0].maxMmh === 55 && syn.events[0].lon === 10.56 && syn.events[0].lat === 43.77 &&
    syn.events[1].maxMmh === 42.38 && syn.events[1].areaKm2 === 19 && syn.events[1].pixels === 19 && syn.coverage.sri_max_mmh === 55);
  const un = F.rainEventsFrom({ available: false, null_reason: 'SRI non pubblicato' });
  ok('available=false: motivo dichiarato e nessun evento (non 0 aree)', un.available === false && un.count === 0 && un.events.length === 0 && /SRI non pubblicato/.test(un.reason));
  ok('HTML: etichetta «OSSERVATO dal radar DPC (SRI) — intensità istantanea», soglia ingegneristica, zero dichiarato',
    html.includes('OSSERVATO dal radar DPC (SRI) — intensità istantanea') && /soglia ingegneristica non calibrata/.test(html) &&
    /0 aree<\/b> con SRI ≥/.test(html) && /0 dichiarato/.test(html) && /max SRI /.test(html));
}

// ---------- 3. grandine (stima MESH) ----------
{
  console.log('3. Grandine (stima MESH)');
  const D = readJson('data/radar/convective_structures.json');
  const h = F.hailEventsFrom(D);
  let withMesh = 0, missing = 0, maxMesh = null, ev = 0;
  for (const s of (D.structures || [])) {
    const m = (s && s.hail && s.hail.mesh_mm);
    const v = (m && typeof m === 'object') ? (typeof m.value === 'number' && isFinite(m.value) ? m.value : null) : (typeof m === 'number' ? m : null);
    if (v === null) { missing++; continue; }
    withMesh++; if (maxMesh === null || v > maxMesh) maxMesh = v; if (v >= 19.05) ev++;
  }
  ok('payload reale: total/withMesh/missing/maxMesh/count coerenti con hail.mesh_mm.value',
    h.available === true && h.total === (D.structures || []).length && h.withMesh === withMesh && h.missing === missing &&
    h.maxMesh === maxMesh && h.count === ev && h.threshold === 19.05,
    `${h.total} strutture · ${h.withMesh} con MESH · max ${h.maxMesh} · ${h.count} eventi >=19,05`);
  if (h.events.length) ok('eventi reali ordinati per MESH decrescente', h.events.every((x, i) => i === 0 || x.meshMm <= h.events[i - 1].meshMm));
  const syn = F.hailEventsFrom({
    radar_timestamp: '2026-01-01T10:00:00Z',
    structures: [
      { structure_id: 'A', track_id: 5, track_type: 'cell', soi: 70, status: 'active', on_latest_frame: true, position: [11, 45], hail: { mesh_mm: { value: 19.04 } } },
      { structure_id: 'B', track_id: 7, track_type: 'storm_object', soi: 80, status: 'dead', on_latest_frame: false, position: [12, 46], hail: { mesh_mm: { value: 19.05 } } },
      { structure_id: 'C', track_id: 9, soi: 90, position: [10, 44], hail: { mesh_mm: { value: 25.4 } } },
      { structure_id: 'D', position: [13, 41], hail: { mesh_mm: { value: null, null_reason: 'no_cappi_coverage_in_window' } } },
      { structure_id: 'E', track_id: 11, track_type: 'cell', position: [14, 42], hail: {} }
    ]
  });
  ok('soglia esatta >= 19,05 inclusa, 19,04 esclusa; MESH null contata con motivo; ordinamento MESH',
    syn.available && syn.total === 5 && syn.withMesh === 3 && syn.missing === 2 && syn.maxMesh === 25.4 &&
    syn.count === 2 && syn.events[0].structureId === 'C' && syn.events[0].meshMm === 25.4 && syn.events[1].meshMm === 19.05 &&
    syn.events[1].name === 'Sistema #7' && syn.missingReasons.no_cappi_coverage_in_window === 1 && syn.missingReasons.mesh_missing === 1,
    JSON.stringify(syn.missingReasons));
  const un = F.hailEventsFrom(null);
  ok('documento assente: non disponibile con motivo (niente 0 finto)', un.available === false && /assente/.test(un.reason));
  ok('HTML: etichetta «da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo» + 0 dichiarato + motivo MESH mancante',
    html.includes('da radar DPC (CAPPI) — stima MESH (Witt 1998), non segnalazione al suolo') && /strutture con MESH ≥/.test(html) &&
    /0 dichiarato/.test(html) && /senza MESH \(/.test(html) && /soglia ingegneristica non calibrata/.test(html));
}

// ---------- 4. raffiche forti dalle centraline (wind_gust_10m, >25/40/60/80) ----------
{
  console.log('4. Raffiche forti (centraline)');
  const IDX = readJson('data/stations/index.json');
  failFast('index.json non valido', IDX.schema === 'stations-index/1' && Array.isArray(IDX.station_fields) && Array.isArray(IDX.stations));
  const rows = F.indexStationRows(IDX);
  ok('index.json: campo wind_gust_10m pubblicato (stessa fonte della Pro)', IDX.station_fields.includes('wind_gust_10m') && rows.length === IDX.count);
  const ds = { stations: rows, generated_at: IDX.generated_at };
  const w = F.windEventsFrom(ds);
  // controllo indipendente sui dati grezzi
  const ref = Date.parse(IDX.generated_at);
  const thr = [25, 40, 60, 80];
  let fresh = 0, stale = 0, withGust = 0, missing = 0, maxG = null, ev = [];
  const c = { above25: 0, above40: 0, above60: 0, above80: 0 };
  for (const r of rows) {
    const t = Date.parse(r.obs_time || '');
    const age = (ref - t) / 60000;
    if (!isFinite(age) || age > 90) { stale++; continue; }
    fresh++;
    if (typeof r.wind_gust_10m !== 'number' || !isFinite(r.wind_gust_10m)) { missing++; continue; }
    const kmh = r.wind_gust_10m * 3.6;
    withGust++;
    if (maxG === null || kmh > maxG) maxG = kmh;
    if (kmh > thr[0]) c.above25++;
    if (kmh > thr[1]) c.above40++;
    if (kmh > thr[2]) c.above60++;
    if (kmh > thr[3]) c.above80++;
    const lvl = kmh > 80 ? 4 : kmh > 60 ? 3 : kmh > 40 ? 2 : kmh > 25 ? 1 : 0;
    if (lvl >= 1) ev.push({ id: r.id, kmh, lvl, t });
  }
  const cov = fresh ? Math.round(1000 * withGust / fresh) / 10 : null;
  ok('conteggi indipendenti coincidono: fresh/stale/withGust/missing, copertura, max e soglie >25/40/60/80',
    w.available && w.total === rows.length && w.fresh === fresh && w.stale === stale && w.withGust === withGust && w.missing === missing &&
    w.coveragePct === cov && w.maxGust === maxG && w.counts.above25 === c.above25 && w.counts.above40 === c.above40 &&
    w.counts.above60 === c.above60 && w.counts.above80 === c.above80 && w.count === c.above25 && w.events.length === c.above25,
    `${withGust}/${fresh} con raffica (${cov}%) · >25 ${c.above25} · >40 ${c.above40} · >60 ${c.above60} · >80 ${c.above80} · max ${maxG && maxG.toFixed(1)} km/h`);
  ok('copertura reale ~6% (4-9%) e soglie strette: eventi = stazioni oltre 25 km/h', cov >= 4 && cov <= 9 && w.count === w.events.length && w.events.every((e) => e.gustKmh > 25));
  ok('eventi ordinati per raffica decrescente; primo = massimo; livello coerente con la soglia',
    w.events.every((e, i) => i === 0 || e.gustKmh <= w.events[i - 1].gustKmh) && w.events[0].gustKmh === w.maxGust &&
    w.events.every((e) => e.level === (e.gustKmh > 80 ? 4 : e.gustKmh > 60 ? 3 : e.gustKmh > 40 ? 2 : e.gustKmh > 25 ? 1 : 0)));
  ok('campi evento: nome, rete, coordinate, lettura, età min dal dataset', w.events.length > 0 &&
    typeof w.events[0].name === 'string' && w.events[0].name.length > 0 && isFinite(w.events[0].lat) && isFinite(w.events[0].lon) &&
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(w.events[0].timeIso) && w.events[0].ageMin >= 0);

  const syn = F.windEventsFrom({
    generated_at: '2026-01-01T12:00:00Z',
    stations: [
      { id: 'A', name: 'Soglia25', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T11:00:00Z', wind_gust_10m: 25 / 3.6 },
      { id: 'B', name: 'Poco25', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T11:00:00Z', wind_gust_10m: 25.01 / 3.6 },
      { id: 'C', name: 'Poco40', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T11:00:00Z', wind_gust_10m: 40.01 / 3.6 },
      { id: 'D', name: 'Poco60', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T11:00:00Z', wind_gust_10m: 60.01 / 3.6 },
      { id: 'E', name: 'Poco80', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T11:00:00Z', wind_gust_10m: 80.01 / 3.6 },
      { id: 'F', name: 'SenzaRaffica', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T11:00:00Z', wind_gust_10m: null },
      { id: 'G', name: 'Vecchia', network: 'n', lat: 45, lon: 9, obs_time: '2026-01-01T10:29:00Z', wind_gust_10m: 100 / 3.6 }
    ]
  });
  ok('sintetico: >25 stretto (25,0 escluso), livelli 1-4, stale >90 min esclusa, missing contata, copertura 83,3%',
    syn.available && syn.total === 7 && syn.fresh === 6 && syn.stale === 1 && syn.withGust === 5 && syn.missing === 1 &&
    syn.counts.above25 === 4 && syn.counts.above40 === 3 && syn.counts.above60 === 2 && syn.counts.above80 === 1 &&
    syn.coveragePct === 83.3 && syn.events.map((e) => e.id).join(',') === 'E,D,C,B' && syn.events.map((e) => e.level).join(',') === '4,3,2,1',
    JSON.stringify(syn.counts));
  ok('sintetico: età e lettura calcolate dal generated_at; nessun dato inventato', syn.events[0].ageMin === 60 && syn.events[0].timeIso === '2026-01-01T11:00:00Z');
  const empty = F.windEventsFrom(null);
  ok('centraline assenti: non disponibile con motivo (non 0 stazioni)', empty.available === false && empty.events.length === 0 && /non caricate/.test(empty.reason));
  ok('HTML: etichetta «OSSERVATO — raffiche dalle centraline», campo wind_gust_10m, soglie >25/40/60/80, fallback latest.json, zero dichiarato',
    html.includes('OSSERVATO — raffiche dalle centraline') && /wind_gust_10m/.test(html) && />25\/40\/60\/80 km\/h/.test(html) &&
    /data\/stations\/latest\.json \(fallback\)/.test(html) && /Nessuna stazione con raffica >25 km\/h \(<b>0 dichiarato<\/b>\)/.test(html) &&
    /Non significa 0 stazioni oltre soglia/.test(html) && /MeteoHub CC BY 4\.0/.test(html));
}

// ---------- 5. neve: METAR osservati + stima radar+TEMP ----------
{
  console.log('5. Neve (METAR + stima radar+TEMP)');
  const M = readJson('data/latest/snow_metar.json');
  const E = readJson('data/radar/snow_est.json');
  const s = F.snowEventsFrom(M, E);
  ok('METAR reale: available, count = stations_snow, total/fresh dal payload',
    s.metar.available === true && s.metar.count === Math.max(M.stations_snow || 0, s.metar.events.length) && s.metar.total === M.stations_total && s.metar.fresh === M.stations_fresh,
    `snow ${s.metar.count} · total ${s.metar.total} · fresh ${s.metar.fresh}`);
  ok('stima reale: available, pixel neve/mista/precipitazione e slot coerenti col payload',
    s.est.available === true && s.est.snowPixels === (E.counts.snow_pixels || 0) && s.est.mixedPixels === (E.counts.mixed_pixels || 0) &&
    s.est.precipPixels === (E.counts.precip_pixels || 0) && s.est.snowAreaKm2 === E.counts.snow_area_km2 && s.est.radarSlotIso === (E.radar_slot_iso || E.reference_time),
    `pixel neve ${s.est.snowPixels}, mista ${s.est.mixedPixels}, su ${s.est.precipPixels} con precipitazione`);
  const ms = F.snowEventsFrom({
    generated_at: '2026-01-01T11:00:00Z', stations_total: 99, stations_fresh: 70, stations_snow: 1, max_age_min: 90,
    stations: [{ id: 'LIML', name: 'Milano Linate', lat: 45.44, lon: 9.28, label: 'neve debole', phenomenon: '-SN', kind: 'snow', intensity: 'light', elevation_m: 107, tw_c: -0.5, temp_c: 0.5, valid_utc: '2026-01-01T10:50:00Z' }]
  }, {
    available: true, radar_slot_iso: '2026-01-01T10:00:00Z', temp_slot_iso: '2026-01-01T09:00:00Z',
    counts: { snow_pixels: 10, mixed_pixels: 2, snow_area_km2: 22.5, mixed_area_km2: 4.5, precip_pixels: 100, snow_pct_of_precip: 10 }
  });
  ok('sintetico: METAR 1 stazione -> evento con quota/Tw/bollettino; stima -> pixel/aree/slot',
    ms.metar.available && ms.metar.count === 1 && ms.metar.events.length === 1 && ms.metar.events[0].id === 'LIML' &&
    ms.metar.events[0].elevationM === 107 && ms.metar.events[0].twC === -0.5 && ms.metar.events[0].label === 'neve debole' &&
    ms.est.available && ms.est.snowPixels === 10 && ms.est.mixedPixels === 2 && ms.est.snowAreaKm2 === 22.5 && ms.est.mixedAreaKm2 === 4.5 &&
    ms.est.radarSlotIso === '2026-01-01T10:00:00Z' && ms.est.tempSlotIso === '2026-01-01T09:00:00Z');
  const un = F.snowEventsFrom({ generated_at: '2026-01-01T11:00:00Z', stations_total: 99, stations_fresh: 70, stations_snow: 0, stations: [] },
    { available: false, null_reason: 'TEMP mancante' });
  ok('METAR 0 stazioni = available con count 0 (0 dichiarato); stima unavailable con motivo',
    un.metar.available && un.metar.count === 0 && un.est.available === false && /TEMP mancante/.test(un.est.reason));
  ok('HTML: etichette «OSSERVATO diretto — METAR/SPECI» e «STIMA — non osservazione», 0 dichiarato, rete rada, non osservazione',
    html.includes('OSSERVATO diretto — METAR/SPECI') && html.includes('STIMA — non osservazione') &&
    /Nessuna stazione METAR segnala neve \(<b>0 dichiarato<\/b>\)/.test(html) && /0 non significa «non nevica»/.test(html) &&
    /Nessuna neve stimata in questo momento \(<b>0 dichiarato<\/b>\)/.test(html) && /Non significa 0 stazioni/.test(html));
}

// ---------- 6. riga compatta «In Italia ora»: conteggi, n/d, zero dichiarato, click ----------
{
  console.log('6. Riga eventi LIVE, conteggi e click');
  const docs = {
    rainIntense: readJson('data/radar/rain_intense.json'),
    structures: readJson('data/radar/convective_structures.json'),
    snowEst: readJson('data/radar/snow_est.json'),
    snowMetar: readJson('data/latest/snow_metar.json'),
    stations: { stations: F.indexStationRows(readJson('data/stations/index.json')), generated_at: readJson('data/stations/index.json').generated_at }
  };
  const ev = F.liveEventsFrom(docs);
  const sum = F.liveSummaryText(ev);
  const expectSum = `Pioggia intensa: ${ev.rain.count} ${ev.rain.count === 1 ? 'area' : 'aree'} · Grandine: ${ev.hail.count} · Raffiche >25 km/h: ${ev.wind.count} · Neve: ${ev.snow.metar.count} METAR · ${F.fmtNum((ev.snow.est.snowAreaKm2 || 0) + (ev.snow.est.mixedAreaKm2 || 0), 1)} km² stima`;
  ok('riga compatta reale: «Pioggia intensa: … · Grandine: … · Raffiche >25 km/h: … · Neve: … METAR · … km² stima»', sum === expectSum, sum);
  const parts = F.liveCountParts(ev);
  ok('4 parti con chiavi rain/hail/wind/snow e valori coerenti', parts.length === 4 && parts.map((p) => p.key).join(',') === 'rain,hail,wind,snow' &&
    parts[0].value === (ev.rain.count + (ev.rain.count === 1 ? ' area' : ' aree')) && parts[2].value === String(ev.wind.count));
  const un = F.liveEventsFrom({});
  ok('tutte le fonti assenti: n/d (non 0) in ogni voce, nessun evento inventato',
    F.liveSummaryText(un) === 'Pioggia intensa: n/d · Grandine: n/d · Raffiche >25 km/h: n/d · Neve: n/d METAR · n/d stima' &&
    un.rain.count === 0 && un.hail.count === 0 && un.wind.count === 0 && un.snow.metar.count === 0 && un.snow.est.available === false,
    F.liveSummaryText(un));
  const zero = F.liveEventsFrom({
    rainIntense: { available: true, threshold_mmh: 30, events: [], coverage: {} },
    structures: { structures: [] },
    snowMetar: { stations_total: 99, stations_fresh: 70, stations_snow: 0, stations: [] },
    snowEst: { available: true, counts: { snow_pixels: 0, mixed_pixels: 0, precip_pixels: 10 } },
    stations: { generated_at: '2026-01-01T12:00:00Z', stations: [{ id: 'X', obs_time: '2026-01-01T11:30:00Z', wind_gust_10m: null, lat: 45, lon: 9 }] }
  });
  ok('fonti disponibili con 0 eventi: 0 dichiarato (0 aree, 0, 0 METAR, 0,0 km² stima)',
    F.liveSummaryText(zero) === 'Pioggia intensa: 0 aree · Grandine: 0 · Raffiche >25 km/h: 0 · Neve: 0 METAR · 0,0 km² stima' &&
    zero.rain.available && zero.hail.available && zero.snow.metar.available && zero.snow.est.available && zero.wind.available,
    F.liveSummaryText(zero));

  ok('HTML: riga conteggi cliccabile (openLiveGroup) + dettagli espandibili (details/summary) + top 5 (LIVE_TOP_N)',
    /<option value="live">In Italia ora \(LIVE\)<\/option>/.test(html) && /<aside id="live-panel" class="live-panel"/.test(html) &&
    /id="live-counts" class="live-counts"/.test(html) && /id="live-events-details"/.test(html) && /<summary[^>]*>Elenco eventi \(top 5 per tipo, fonti e disclaimer\)<\/summary>/.test(html) &&
    /function openLiveGroup\(/.test(html) && /LIVE_TOP_N = 5/.test(html) && /class="live-chip"[^>]*onclick="openLiveGroup\(/.test(html));
  ok('HTML: elenco top limitato a LIVE_TOP_N, note «altri sono marker sulla mappa» e stati zero/non disponibile',
    /Math\.min\(rain\.events\.length,\s*LIVE_TOP_N\)/.test(html) && /Math\.min\(hail\.events\.length,\s*LIVE_TOP_N\)/.test(html) &&
    /Math\.min\(wind\.events\.length,\s*LIVE_TOP_N\)/.test(html) && /Math\.min\(metar\.events\.length,\s*LIVE_TOP_N\)/.test(html) &&
    /altri sono marker sulla mappa/.test(html) && /Nessun evento: <b>0 aree<\/b>/.test(html) && /Nessun evento: <b>0<\/b> strutture/.test(html) &&
    /Pioggia intensa non disponibile:/.test(html) && /Grandine \(stima MESH\) non disponibile:/.test(html) && /Raffiche forti non disponibili:/.test(html));
  const clickRow = "class=\"live-row\" data-live-kind=\"'+kind+'\" data-live-idx=\"'+idx+'\" title=\"Centra sulla mappa e apri il dettaglio\" onclick=\"focusLiveEvent(\\''+kind+'\\','+idx+')\"";
  ok('HTML: click su riga -> focusLiveEvent -> setView con zoom >=9, pan sul pannello mobile, popup marker',
    /function focusLiveEvent\(kind,\s*idx\)/.test(html) && /state\.map\.setView\(\[pos\.lat,pos\.lon\],Math\.max\(state\.map\.getZoom\(\),9\),\{animate:false\}\)/.test(html) &&
    /state\.map\.panBy\(\[0,off\],\{animate:false\}\)/.test(html) && /mk\.openPopup\(\)/.test(html) && html.includes(clickRow));
  ok('HTML: marker delle categorie (rain/hail/wind/snowMetar) + legenda LIVE',
    /"rain:"\+i/.test(html) && /"hail:"\+i/.test(html) && /"wind:"\+i/.test(html) && /"snowMetar:"\+i/.test(html) &&
    /state\.layer === "live"/.test(html) && /Pioggia intensa SRI/.test(html) && /Grandine MESH \(stima\)/.test(html) &&
    /Raffica >25 km\/h/.test(html) && /Neve METAR \/ stima/.test(html));
  ok('HTML: layer LIVE caricato on-demand (nessuna chiamata al boot) e spento uscendo dal layer',
    /if \(name === "live"\) loadLive\(false\);/.test(html) && /if \(name !== "live"\) \{ stopNowcastPlay\(\); clearLiveLayers\(\); \}/.test(html) &&
    (() => { const b = /function boot\(\) \{[\s\S]*?setLayer\(PERMALINK\.layer \|\| "precip"\);/.exec(html); return !!b && !/loadLive|fetchLiveDocs|DATA\.nowcast|DATA\.liveRain|DATA\.satelliteManifest/.test(b[0]); })());
  ok('HTML: auto-refresh LIVE solo a layer attivo e dati caricati (fetchLiveDocs(true)); stop nowcast se pagina nascosta',
    /if \(state\.layer === "live" && state\.liveLoaded\) jobs\.live = fetchLiveDocs\(true\);/.test(html) &&
    /if \(state\.layer === "live" && changedLive\) renderLive\(\);/.test(html) &&
    /document\.visibilityState === "hidden"\) \{ stopRadarPlay\(\); stopNowcastPlay\(\); return; \}/.test(html));
}

// ---------- 7. satellite: IR + Geo Colour RGB dal manifest, fallback ----------
{
  console.log('7. Satellite (EUMETSAT)');
  const MAN = 'satellite/manifest.json';
  if (exists(MAN)) {
    const M = readJson(MAN);
    const sat = F.satelliteFrames(M);
    ok('manifest reale: ok, 2 frame (IR 10,5 µm + Geo Colour RGB), nessun missing',
      sat.ok === true && sat.partial === false && sat.frames.length === 2 && sat.missing.length === 0 &&
      sat.frames.map((f) => f.key).join(',') === 'ir,geocolour' && /IR 10,5/.test(sat.frames[0].label) && /Geo Colour RGB/.test(sat.frames[1].label),
      sat.frames.map((f) => f.label + ' ' + f.slotIso).join(' · '));
    let slotsOk = true, filesOk = true, sizes = [];
    for (const [i, f] of sat.frames.entries()) {
      const src = i === 0 ? 'eumetsat_italy' : 'eumetsat_geocolour_italy';
      const arr = (M.sources && M.sources[src]) || [];
      if (f.source !== src || f.slot !== arr[arr.length - 1] || !f.url.startsWith('../satellite/' + src + '/') || !f.url.endsWith('.webp')) slotsOk = false;
      const fp = path.join(ROOT, 'satellite', src, f.slot + '.webp');
      if (!fs.existsSync(fp)) { filesOk = false; continue; }
      const b = fs.readFileSync(fp);
      sizes.push(b.length);
      if (b.slice(0, 4).toString('ascii') !== 'RIFF' || b.slice(8, 12).toString('ascii') !== 'WEBP') filesOk = false;
    }
    ok('slot = ultimo pubblicato per fonte, URL ../satellite/<fonte>/<slot>.webp, file WebP presenti (IR+GeoColour)', slotsOk && filesOk && sizes.length === 2,
      sizes.join(' + ') + ' B');
    ok('peso immagini satellite contenuto (<200 KB totali misurati)', sizes.length === 2 && sizes[0] < 60000 && sizes[1] < 200000 && (sizes[0] + sizes[1]) < 200000);
  } else {
    console.log('  [SKIP] satellite/manifest.json assente nel working tree (vive sul branch satellite-cache): contratto reale saltato, dichiarato.');
  }
  const syn = F.satelliteFrames({
    generated_at: '2026-01-01T12:00:00Z', slot: '2026-01-01T11-55-00Z',
    sources: {
      eumetsat_italy: ['2026-01-01T11-00-00Z', '2026-01-01T11-05-00Z'],
      eumetsat_geocolour_italy: ['slot-non-valido']
    }
  });
  ok('sintetico: sceglie lo slot più recente valido; fonte mancante -> partial con missing dichiarato (nessuna immagine inventata)',
    syn.ok && syn.partial && syn.frames.length === 1 && syn.frames[0].source === 'eumetsat_italy' && syn.frames[0].slot === '2026-01-01T11-05-00Z' &&
    syn.missing.length === 1 && syn.missing[0].key === 'geocolour', JSON.stringify(syn.frames.map((f) => f.slot)));
  const noslot = F.satelliteFrames({ sources: { eumetsat_italy: ['x'], eumetsat_geocolour_italy: [] } });
  ok('nessuno slot valido -> ok=false con motivo, 2 missing', noslot.ok === false && noslot.frames.length === 0 && noslot.missing.length === 2 && /nessuna immagine satellite/.test(noslot.reason));
  const no = F.satelliteFrames(null);
  ok('manifest assente -> non disponibile con motivo (niente immagini inventate)', no.ok === false && no.frames.length === 0 && no.missing.length === 2 && /assente/.test(no.reason));

  ok('HTML: satellite in due immagini (IR + Geo Colour RGB), timestamp, fonte EUMETSAT, link EUMETView, © EUMETSAT CC BY 4.0',
    /id="live-sat-title">Satellite \(EUMETSAT\)<\/h3>/.test(html) && /IR \+ Geo Colour RGB più recenti/.test(html) &&
    /href="https:\/\/view\.eumetsat\.int\/"[^>]*>EUMETView<\/a>/.test(html) && /EUMETSAT \/ EUMETView<\/a>/.test(html) &&
    /id="sat-img-/.test(html) && /class="sat-grid"/.test(html) && /F\.radarTimeLabel\(f\.slotIso\)/.test(html));
  ok('HTML: fallback satellite dichiarati (manifest assente, frame parziale, errore immagine -> EUMETView, nessuna immagine sostituita)',
    /Satellite non disponibile:/.test(html) && /Nessuna immagine inventata/.test(html) && /non disponibile: '\+esc\(info\.missing\[m\]\.reason/.test(html) &&
    /function satImgError\(key\)/.test(html) && /errore\): nessuna immagine sostituita, apri <a href="https:\/\/view\.eumetsat\.int\//.test(html));
  ok('HTML: satellite caricato solo nel layer LIVE (manifest in fetchLiveDocs, non nel boot)',
    html.includes('satelliteManifest: "../satellite/manifest.json"') && html.includes('one("satelliteManifest",DATA.satelliteManifest)') &&
    html.includes('if(!state.liveLoaded){if(!state.liveLoading)loadLive(false);return;}'));
}

// ---------- 8. vincoli «Simple»: un solo file, nessun file Pro toccato, peso boot ----------
{
  console.log('8. Vincoli e peso boot');
  const basePath = path.join(ROOT, '..', 'base_copy', 'simple', 'index.html');
  if (fs.existsSync(basePath)) {
    const gzBase = zlib.gzipSync(fs.readFileSync(basePath), { level: 9 }).length;
    const gzNew = zlib.gzipSync(RAW_HTML, { level: 9 }).length;
    console.log(`    boot simple/index.html: ${RAW_HTML.length} B raw, ${gzNew} B gzip9; base: 170736 B raw, ${gzBase} B gzip9; delta gzip9 = ${gzNew - gzBase} B`);
    ok('boot gzip delta <= ~15 KB (misurato con gzip9)', (gzNew - gzBase) <= 15500, `${gzNew - gzBase} B`);
  } else {
    console.log('  [SKIP] copia base_copy assente nel checkout: delta gzip rispetto alla base misurato in fase di sviluppo (15.096 B Node zlib / 14.998 B gzip9 Python), non ricalcolabile qui.');
  }
  ok('Service Worker proprio della Simple (sw.js scope ./) e cache mri-simple-2.1.3', /navigator\.serviceWorker\.register\("sw\.js", \{ scope: "\.\/" \}\)/.test(html) && /SIMPLE_SW_CACHE = "mri-simple-2\.1\.3"/.test(html));
  ok('nessun asset nuovo: solo simple/index.html + test; fonti dati esistenti su Pages/satellite-cache', !/http:\/\/127\.0\.0\.1|file:\/\//.test(html));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
