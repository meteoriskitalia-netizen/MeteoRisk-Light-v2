#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - METEORISK SCIENTIFIC DIAGNOSTICS (§15, sezioni A-G).
//
// COSA COPRE:
//   A) struttura: pannello #scientdiag-panel Pro (non dev) con 7 sezioni A-G,
//      legenda 4 stati §17, prodotto #product-select, link in Fonti, voce nel
//      foglio mobile, link diretto ?scientdiag=1/#diagnostica, CSS responsive;
//   B) funzioni pure in VM sui JSON REALI del repo (data_source_status,
//      data_reliability, scientific_validation_status, nowcast_reliability_live,
//      nowcast_performance, soi_mesh_audit, model_comparison, storm_tracks,
//      tracks, tracking_audit): ogni sezione legge i valori dal documento
//      (conteggi coerenti), nessun valore inventato;
//   C) JSON mancante o schema errato -> "n.d." (nessun VALIDATO/PASS inventato);
//      fixture sintetiche (dichiarate) per stato VALIDATO e conteggi tracking;
//   D) wrapper di caricamento: laziness (0 fetch al boot, fetch solo su
//      scientDiagEnsureLoaded), 10 URL attesi, cache e force reload;
//   E) copie _site in build_pages_site.sh con guardia "se esiste" e release
//      attiva 1.3.2.39 BUILD 302.
//
// Le fixture sintetiche sono usate SOLO per verificare il comportamento del
// codice (es. stato VALIDATO, conteggi tracking); i dati di riferimento sono i
// JSON reali letti da docs/ e data/radar/.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = appPath();
const src = fs.readFileSync(HTML_PATH, 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` - ${String(detail).slice(0, 420)}` : ''}`);
  if (!cond) failures++;
}
function readJson(rel) {
  return JSON.parse(fs.readFileSync(path.join(ROOT, rel), 'utf8'));
}
function grabBlock(begin, end) {
  const i = src.indexOf(begin);
  const j = src.indexOf(end, i);
  return (i >= 0 && j > i) ? src.slice(i + begin.length, j) : '';
}
function grabFunction(name) {
  const start = src.indexOf('function ' + name + '(');
  if (start < 0) return '';
  let i = src.indexOf('{', start), depth = 0, j = i, inS = null, esc = false;
  for (; j < src.length; j++) {
    const c = src[j];
    if (inS) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === inS) inS = null; }
    else if (c === '"' || c === "'" || c === '`') inS = c;
    else if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { j++; break; } }
  }
  return src.slice(start, j);
}
function countMatches(s, re) { return (s.match(re) || []).length; }
function escHtml(s) {
  return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// ------------------------------------------------------------------ fixture reali
const real = {
  sources: readJson('docs/DATA_SOURCE_STATUS.json'),
  reliability: readJson('docs/DATA_RELIABILITY_STATUS.json'),
  sci: readJson('docs/SCIENTIFIC_VALIDATION_STATUS.json'),
  nowcastLive: readJson('data/radar/nowcast_reliability_live.json'),
  nowcastPerf: readJson('docs/NOWCAST_PERFORMANCE.json'),
  soiMesh: readJson('docs/SOI_MESH_AUDIT.json'),
  models: readJson('docs/MODEL_COMPARISON.json'),
  stormTracks: readJson('data/radar/storm_tracks.json'),
  cellTracks: readJson('data/radar/tracks.json'),
  trackingAudit: readJson('docs/TRACKING_AUDIT.json')
};

// ------------------------------------------------------------------ VM: blocchi puri
const relBlock = grabBlock('//#pure# BEGIN dataReliability', '//#pure# END dataReliability');
const sdBlock = grabBlock('//#pure# BEGIN scientDiag', '//#pure# END scientDiag');
const ctx = {
  console, Math, JSON, String, Number, Date, isFinite, isNaN, Array, Object, RegExp,
  encodeURIComponent, decodeURIComponent
};
vm.createContext(ctx);
vm.runInContext('var DATA_REL_STALE_H = 6;\n' + relBlock + '\n' + sdBlock, ctx);

// ------------------------------------------------------------------ A. STRUTTURA
console.log('A. STRUTTURA (statica)');
{
  const APP_VER = appVersion();
  ok('A1: release attiva 1.3.2.39 BUILD 302 (APP_VERSION, APP_FILE, VERSION, sw.js, changelog)',
    APP_VER === '1.3.2.39' && appHtmlName() === 'mri-light-1.3.2.39.html' &&
    src.includes("const APP_VERSION = '1.3.2.39';") &&
    /^VERSION=1\.3\.2\.39\nBUILD=302\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.39\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.39\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=302\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.39 BUILD=302/.test(versionTxt) &&
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.39';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.38';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.39.html')) && !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.38.html')) &&
    /\{ version: '1\.3\.2\.39', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.39, BUILD 302\): PIOGGE PREVISTE - NCEP GFS 0\.013 CON QUOTA NEVE/.test(src) &&
    /\{ version: '1\.3\.2\.38', date: '2026-12-30', changes: \[/.test(src) &&
    /VERSION=1\.3\.2\.38\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=301/.test(versionTxt));
  ok('A2: html LF, nessun BOM', !src.includes('\r') && !src.startsWith('\ufeff'));

  ok('A3: pannello #scientdiag-panel (role=region, aria-label) con 7 sezioni A-G e titoli attesi',
    /<div id="scientdiag-panel" class="syn-panel scientdiag-panel" role="region" aria-label="Diagnostica scientifica/.test(src) &&
    ['a', 'b', 'c', 'd', 'e', 'f', 'g'].every(k => src.includes(`id="sd-sec-${k}"`) && src.includes(`id="sd-h-${k}"`) && src.includes(`id="sd-body-${k}"`)) &&
    /DATA SOURCES[\s\S]{0,80}Sorgenti dati/.test(src) && /SCIENTIFIC INDICES[\s\S]{0,80}Indici scientifici/.test(src) &&
    /C<\/span> NOWCASTING/.test(src) && /D<\/span> SOI \/ MESH/.test(src) &&
    /E<\/span> MODEL COMPARISON/.test(src) && /F<\/span> TRACKING/.test(src) && /G<\/span> SCIENTIFIC ISSUES/.test(src));

  const legend = (src.match(/data-legend-state="([^"]+)"/g) || []).map(x => x.split('"')[1]);
  ok('A4: legenda dei 4 stati §17 (VALIDATO, IMPLEMENTATO NON VALIDATO, SPERIMENTALE, NON DISPONIBILE) + nota "nessun algoritmo VALIDATO senza prova"',
    JSON.stringify(legend) === JSON.stringify(['VALIDATO', 'IMPLEMENTATO NON VALIDATO', 'SPERIMENTALE', 'NON DISPONIBILE']) &&
    /Nessun algoritmo \u00e8 dichiarato VALIDATO senza prova empirica/.test(src) &&
    /Questa sezione non dichiara PASS se un test non \u00e8 stato eseguito/.test(src) &&
    (src.match(/class="sd-state /g) || []).length >= 4);

  ok('A5: prodotto DEV (solo Sviluppo ON): opzione #product-select data-dev=1, productDefs dev:true, isDevProduct include scientdiag, mappa nascosta, link Fonti sviluppo-only-item hidden, voce mobile data-dev=1 hidden',
    /<option value="scientdiag" data-dev="1" title="Diagnostica scientifica \(solo modalit\u00e0 Sviluppo\)/.test(src) &&
    /'scientdiag':\s*\{ run: function \(\) \{ return \(typeof toggleScientDiag === 'function'\) \? toggleScientDiag\(\) : undefined; \},[\s\S]{0,200}dev: true,/.test(src) &&
    /function isDevProduct\(id\) \{ return id === 'newindices' \|\| id === 'indici' \|\| id === 'scientdiag'; \}/.test(src) &&
    /productId === 'scientdiag'/.test(src) &&
    /if \(typeof syncScientDiagPanelVisibility === 'function'\) syncScientDiagPanelVisibility\(\);/.test(src) &&
    /class="fl-section sviluppo-only-item" id="scientdiag-link-section" hidden/.test(src) &&
    /id="btn-scientdiag"[^>]*onclick="openScientDiag\(\)"/.test(src) &&
    /data-sheet-product="scientdiag" data-dev="1" hidden onclick="mobSheetPick\('scientdiag'\)"/.test(src) &&
    /'scientdiag': \[\],/.test(src));

  ok('A6: link diretto ?scientdiag=1 / #diagnostica nel boot + window.MRIScientDiag esposto',
    /wantSci[\s\S]{0,520}isSviluppoActive[\s\S]{0,260}openScientDiag\(\)/.test(src) &&
    /\?scientdiag=1/.test(src) && /#diagnostica/.test(src) &&
    /window\.MRIScientDiag = \{/.test(src));

  ok('A7: lazy (0 richieste al boot): scientDiagEnsureLoaded chiamata solo da toggleScientDiag / reload, non nel boot',
    /function toggleScientDiag\(\)[\s\S]{0,900}scientDiagEnsureLoaded\(false\)/.test(src) &&
    /function scientDiagReload\(\)[\s\S]{0,220}scientDiagEnsureLoaded\(true\)/.test(src) &&
    /var SCIENTDIAG_STATE = \{ promise: null, data: null, error: '', loadedAt: 0 \};/.test(src) &&
    countMatches(src, /scientDiagEnsureLoaded\(/g) <= 6);

  ok('A11: gate Sviluppo: guardie in toggleScientDiag/openScientDiag/syncScientDiagPanelVisibility, syncScientDiagDevVisibility in toggleSviluppo, link diretto solo con isSviluppoActive',
    /function toggleScientDiag\(\) \{[\s\S]{0,260}if \(typeof isSviluppoActive === 'undefined' \|\| !isSviluppoActive\) \{[\s\S]{0,260}panel\.classList\.remove\('active'\);[\s\S]{0,200}return;/.test(src) &&
    /function openScientDiag\(\) \{[\s\S]{0,240}if \(typeof isSviluppoActive === 'undefined' \|\| !isSviluppoActive\) \{[\s\S]{0,220}return;/.test(src) &&
    /function syncScientDiagPanelVisibility\(\) \{[\s\S]{0,420}isSviluppoActive/.test(src) &&
    /function syncScientDiagDevVisibility\(\) \{[\s\S]{0,520}sec\.hidden = !on;[\s\S]{0,200}item\.hidden = !on;/.test(src) &&
    /if \(typeof syncScientDiagDevVisibility === 'function'\) syncScientDiagDevVisibility\(\);/.test(src) &&
    /if \(typeof isSviluppoActive !== 'undefined' && isSviluppoActive && typeof openScientDiag === 'function'\)/.test(src));

  ok('A8: accessibilita\': aria-live su stato e messaggio, role=status, tabindex=0 sugli scroller, focus-visible, 44px su mobile',
    /id="sd-loaded-at" role="status" aria-live="polite"/.test(src) &&
    /id="scientdiag-msg" role="status" aria-live="polite"/.test(src) &&
    /\.sd-toc a:focus-visible \{ border-color: #7dd3fc; outline: 2px solid #7dd3fc/.test(src) &&
    /\.sd-details > summary:focus-visible \{ outline: 2px solid #7dd3fc/.test(src) &&
    /@media \(max-width: 600px\) \{[\s\S]{0,400}\.sd-toc a \{ min-height: 44px; \}[\s\S]{0,120}\.sd-btn \{ min-height: 44px; \}/.test(src) &&
    /overflow-wrap: anywhere/.test(src) &&
    /\.sd-scroll \{ overflow-x: auto; max-width: 100%;/.test(src));

  ok('A9: 10 URL di stato dichiarati (Pages data/latest + data/radar live) e 4 nuove copie _site con guardia "se esiste"',
    /var SCIENTDIAG_URLS = \{[\s\S]{0,900}\};/.test(src) &&
    ['data/latest/data_source_status.json', 'data/latest/data_reliability.json', 'data/latest/scientific_validation_status.json',
      'data/radar/nowcast_reliability_live.json', 'data/latest/nowcast_performance.json', 'data/latest/soi_mesh_audit.json',
      'data/latest/model_comparison.json', 'data/radar/storm_tracks.json', 'data/radar/tracks.json', 'data/latest/tracking_audit.json']
      .every(u => src.includes("'" + u + "'")));
  const bs = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');
  ok('A10: build_pages_site.sh copia scientific_validation_status, soi_mesh_audit, tracking_audit, nowcast_performance in _site/data/latest con guardia if [ -f ]',
    bs.includes('if [ -f docs/SCIENTIFIC_VALIDATION_STATUS.json ]; then') &&
    bs.includes('cp docs/SCIENTIFIC_VALIDATION_STATUS.json _site/data/latest/scientific_validation_status.json') &&
    bs.includes('if [ -f docs/SOI_MESH_AUDIT.json ]; then') &&
    bs.includes('cp docs/SOI_MESH_AUDIT.json _site/data/latest/soi_mesh_audit.json') &&
    bs.includes('if [ -f docs/TRACKING_AUDIT.json ]; then') &&
    bs.includes('cp docs/TRACKING_AUDIT.json _site/data/latest/tracking_audit.json') &&
    bs.includes('if [ -f docs/NOWCAST_PERFORMANCE.json ]; then') &&
    bs.includes('cp docs/NOWCAST_PERFORMANCE.json _site/data/latest/nowcast_performance.json'));
}

// ------------------------------------------------------------------ B. SEZIONI A-G SU DATI REALI
console.log('\nB. SEZIONI A-G (VM, JSON reali del repo)');
{
  const html = ctx.sdAllHtml(real);
  ok('B0: sdAllHtml restituisce 7 sezioni a..g non vuote', ['a', 'b', 'c', 'd', 'e', 'f', 'g'].every(k => typeof html[k] === 'string' && html[k].length > 100 && !html[k].includes('data-sd-missing')));

  // A DATA SOURCES
  const nSrc = real.sources.sources.length;
  const relLevels = real.reliability.summary.by_level;
  const a = html.a;
  ok('B1: A DATA SOURCES: tutte le sorgenti del documento (data-source count = sorgenti JSON), stati, età, motivi, limiti, data fotografia',
    nSrc === 19 && countMatches(a, /data-source="/g) === nSrc &&
    a.includes('data_source_status.json') && a.includes(real.sources.evaluated_at) &&
    a.includes('Sorgenti: <b>19</b>') && a.includes('DEGRADED') &&
    a.includes(real.sources.summary.by_status.OK + '') &&
    real.sources.sources.every(s => a.includes(s.id)) &&
    real.sources.sources.every(s => a.includes('data-source-status="' + s.status + '"')) &&
    a.includes('Motivi:') && a.includes('Limiti (') && a.includes('Ultimo dato:'));
  ok('B2: A palette affidabilità dedicata (5 livelli dal JSON, colori #1B4F72/#2E86C1/#7FB3D5/#6C3483/#6E6E6E, mai verde) e conteggi by_level coerenti',
    a.includes('data_reliability.json') && a.includes(real.reliability.evaluated_at) &&
    a.includes('#1B4F72') && a.includes('#2E86C1') && a.includes('#7FB3D5') && a.includes('#6C3483') && a.includes('#6E6E6E') &&
    !/#22c55e|#16a34a|#15803d/i.test(a) &&
    ['OTTIMA', 'BUONA', 'LIMITATA', 'INSUFFICIENTE', 'NON DISPONIBILE'].every(k => a.includes('data-rel-level="' + k + '"') && a.includes(relLevels[k] + '</b>')));

  // B SCIENTIFIC INDICES
  const b = html.b;
  const areas = real.sci.areas;
  const byState = real.sci.summary.by_state;
  ok('B3: B SCIENTIFIC INDICES: tutte le aree del documento (data-area count = aree JSON), stati §17 dal documento, data e build, 0 VALIDATO dichiarati',
    countMatches(b, /data-area="/g) === areas.length && areas.length === real.sci.summary.areas_total &&
    areas.every(x => b.includes('data-area="' + x.id + '"')) &&
    areas.every(x => b.includes('data-state="' + x.state + '"')) &&
    b.includes('data-validated-count="0"') && b.includes(real.sci.summary.note) &&
    b.includes('app ' + real.sci.app_version) && b.includes('build ' + real.sci.build) &&
    b.includes('data-state-count="VALIDATO"') &&
    b.includes('>' + byState['VALIDATO'] + '</b>') &&
    b.includes('>' + byState['IMPLEMENTATO NON VALIDATO'] + '</b>') &&
    b.includes('>' + byState['SPERIMENTALE'] + '</b>') &&
    b.includes('>' + byState['NON DISPONIBILE'] + '</b>') &&
    countMatches(b, /data-area="[^"]*" data-state="VALIDATO"/g) === 0 &&
    [...b.matchAll(/data-valid-state="([^"]+)"/g)].every(m => ['VALIDATO', 'IMPLEMENTATO NON VALIDATO', 'SPERIMENTALE', 'NON DISPONIBILE'].includes(m[1])) &&
    !/data-[a-z-]+="PASS"/.test(b) && !/>\s*PASS\s*</.test(b));
  ok('B4: B mostra evidenza, limiti/approssimazioni e fonti di ogni area (nessun valore sintetizzato)',
    areas.every(x => b.includes(x.id)) &&
    areas.filter(x => x.limits).every(x => b.includes(x.limits.slice(0, 40).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;'))) &&
    b.includes('Evidenza:') && b.includes('Limiti / approssimazioni:') && b.includes('Fonti:'));

  // C NOWCASTING
  const c = html.c;
  const live = real.nowcastLive;
  const leads = live.leads_official_min, thrs = live.thresholds_mmh;
  const h15 = live.horizons['15'].thresholds['0.5'];
  const fmt = (v, d) => v.toFixed(d).replace('.', ',');
  ok('B5: C NOWCASTING: tabella POD/FAR/CSI/bias per lead ufficiali x soglie (righe = leads*thrs), valori dal JSON live, persistenza, orizzonte +60 (niente +90) e limiti',
    countMatches(c, /<tr data-lead="/g) === leads.length * thrs.length &&
    c.includes(live.generated_at) && c.includes('nowcast_reliability_live.json') &&
    c.includes(fmt(h15.nowcast.pod, 4)) && c.includes(fmt(h15.nowcast.far, 4)) && c.includes(fmt(h15.nowcast.csi, 4)) && c.includes(fmt(h15.nowcast.bias, 4)) && c.includes(fmt(h15.persistence.csi, 4)) &&
    c.includes('Orizzonte di prodotto:</b> +60 min') && !c.includes('data-nowcast-lead90') &&
    c.includes('Limiti della verifica operativa live (' + live.limits.length + ')') &&
    c.includes('>+' + leads[0] + ' min<'));
  const perf = real.nowcastPerf;
  ok('B6: C ledger storico da nowcast_performance.json (periodo, record, slot, lead, validazione indipendente, limiti)',
    c.includes('nowcast_performance.json') && c.includes(perf.generated_at) &&
    c.includes(perf.operational_ledger.period.days + ' giorni') &&
    c.includes('' + perf.operational_ledger.sample.records) &&
    c.includes('' + perf.operational_ledger.sample.slots) &&
    c.includes(escHtml(perf.validation_summary.independent_validation)) &&
    c.includes('+45 min: ' + perf.operational_ledger.leads['45'].status));

  // D SOI / MESH
  const d = html.d;
  const audit = real.soiMesh;
  const x = audit.mesh_matching.hail_labels_in_window;
  ok('B7: D SOI/MESH: stati dal documento (SPERIMENTALE), formula Witt, coefficiente/dh/livelli, potere statistico, 0 etichette grandine, matching n.d.',
    d.includes('soi_mesh_audit.json') && d.includes(audit.tool_version) &&
    d.includes('2,54') && d.includes('1000') && d.includes('MEHS') && d.includes('2.54 * sqrt(SHI)') &&
    d.includes(audit.mesh_matching.reason) &&
    d.includes('Etichette di grandine nella finestra') && d.includes('previsioni:</b> 0 \u00b7') &&
    d.includes('n richiesto <b>' + audit.power.n_required + '</b>') &&
    d.includes('SPERIMENTALE') && d.includes('soi_v2') && d.includes('mesh_witt') &&
    d.includes(audit.status_14.mesh_validation_italy));

  // E MODEL COMPARISON
  const e = html.e;
  const m = real.models;
  const wcH = m.diff_stats.hourly.weathercode, wcD = m.diff_stats.daily.weathercode;
  const tH = m.diff_stats.hourly.temperature_2m;
  const bm = m.coverage.points_hourly.models.best_match, ec = m.coverage.points_hourly.models.ecmwf_ifs;
  ok('B8: E MODEL COMPARISON: copertura modelli (ECMWF 19/52, best_match 51/52), 7 domini FM2, run e valid time, accordo weathercode 33,23%/20,15%, diff temperatura, limiti',
    e.includes('model_comparison.json') &&
    e.includes(bm.fields_covered + '/' + bm.fields_total) && e.includes(ec.fields_covered + '/' + ec.fields_total) &&
    e.includes('19/52') && e.includes('51/52') &&
    e.includes('7 domini') && Object.keys(m.time_alignment.fm2_reference_times).every(k => e.includes('data-domain="' + k + '"')) &&
    e.includes(m.time_alignment.points_run_reference) &&
    e.includes(fmt(wcH.exact_agreement_pct, 2) + '% (' + wcH.exact_agreement + '/' + wcH.n + ')') &&
    e.includes(fmt(wcD.exact_agreement_pct, 2) + '% (' + wcD.exact_agreement + '/' + wcD.n + ')') &&
    e.includes('33,23%') && e.includes('20,15%') &&
    e.includes(fmt(tH.bias_bm_minus_ec, 2)) && e.includes(fmt(tH.mae, 3)) && e.includes(fmt(tH.rmse, 3)) &&
    e.includes('Limiti del confronto modelli (' + m.limitations.length + ')'));

  // F TRACKING
  const f = html.f;
  const st = real.stormTracks, ct = real.cellTracks;
  function exp(doc) {
    let active = 0, dead = 0, coasted = 0, pts = 0;
    const q = { OTTIMA: 0, BUONA: 0, INCERTA: 0, INSTABILE: 0, INTERROTTA: 0 };
    doc.tracks.forEach(t => {
      if (t.status === 'active') active++; else if (t.status === 'dead') dead++;
      if (q[t.quality_class] !== undefined) q[t.quality_class]++;
      (t.points || []).forEach(p => { pts++; if (p.observed === false || p.position_source === 'coasted') coasted++; });
    });
    return { active, dead, coasted, pts, q, n: doc.tracks.length };
  }
  const es = exp(st), ec2 = exp(ct);
  ok('B9: F TRACKING: conteggi da storm_tracks.json e tracks.json (oggetti, attivi, terminati, quality_class 5 classi, punti estrapolati/coasting) + disclaimer estrapolazione + limiti audit',
    countMatches(f, /data-track-doc="/g) === 2 &&
    f.includes(st.generated_at) && f.includes(ct.generated_at) &&
    f.includes('<b>Oggetti:</b> ' + es.n + ' \u00b7 <b>attivi:</b> ' + es.active + ' \u00b7 <b>terminati:</b> ' + es.dead) &&
    f.includes('<b>Oggetti:</b> ' + ec2.n + ' \u00b7 <b>attivi:</b> ' + ec2.active + ' \u00b7 <b>terminati:</b> ' + ec2.dead) &&
    f.includes('data-quality-class="OTTIMA">OTTIMA: <b>' + es.q.OTTIMA + '</b>') &&
    f.includes('data-quality-class="INCERTA">INCERTA: <b>' + es.q.INCERTA + '</b>') &&
    f.includes('data-track-doc="data/radar/tracks.json"') &&
    f.includes('<b>estrapolati/coasting (observed=false o position_source=coasted):</b> ' + es.coasted + '</p>') &&
    f.includes('<b>estrapolati/coasting (observed=false o position_source=coasted):</b> ' + ec2.coasted + '</p>') &&
    f.includes('<b>Punti traiettoria:</b> ' + ec2.pts + ' \u00b7') &&
    f.includes('id="sd-tracking-disclaimer"') && f.includes('estrapolazione cinematica, non un\u2019osservazione') &&
    f.includes('tracking_audit.json') && f.includes('Limiti e disclaimer del tracking (' + real.trackingAudit.limitations.length + ')'));

  // G SCIENTIFIC ISSUES
  const g = html.g;
  const notVal = real.sci.areas.filter(x => x.state !== 'VALIDATO');
  ok('B10: G SCIENTIFIC ISSUES: aree non VALIDATO dal documento, gap del tracking audit, limiti modelli, esiti test n.d. (nessun PASS dichiarato)',
    g.includes('data-open-areas="' + notVal.length + '"') &&
    countMatches(g, /data-issue-area="/g) === notVal.length &&
    notVal.every(x => g.includes('data-issue-area="' + x.id + '"')) &&
    g.includes('<b>Validazioni mancanti / problemi aperti:</b> ' + notVal.length + ' aree su ' + real.sci.areas.length) &&
    countMatches(g, /data-gap="/g) === real.trackingAudit.gaps.length &&
    g.includes('Problemi aperti dal tracking audit (' + real.trackingAudit.gaps.length + ')') &&
    g.includes('Limiti dichiarati del confronto modelli (' + real.models.limitations.length + ')') &&
    g.includes('Esiti dei test automatici:') && g.includes('nessun PASS dichiarato se il test non \u00e8 stato eseguito') &&
    !/data-test-status="pass"/.test(g));

  // Ogni sezione cita almeno una fonte con data
  ok('B11: ogni sezione A-G dichiara il documento di origine (data-sd-source o Fonte:) e una data',
    ['a', 'b', 'c', 'd', 'e', 'f', 'g'].every(k => /(data-sd-source="|Fonte: <b>)/.test(html[k]) && /\d{4}-\d{2}-\d{2}/.test(html[k])));
}

// ------------------------------------------------------------------ C. MANCANZA DATI / FIXTURE SINTETICHE
console.log('\nC. JSON MANCANTE / SCHEMA ERRATO / FIXTURE SINTETICHE');
{
  const empty = ctx.sdAllHtml({});
  ok('C1: documenti mancanti -> tutte le 7 sezioni mostrano n.d. e nessuno stato VALIDATO inventato',
    ['a', 'b', 'c', 'd', 'e', 'f', 'g'].every(k => empty[k].includes('n.d.') && !empty[k].includes('data-valid-state="VALIDATO"') && !/data-test-status="pass"/.test(empty[k])));
  ok('C2: assenza documenti: nessun numero o badge di validazione inventato (nessuna area/sorgente/riga tabella)',
    !empty.a.includes('data-source="') && !empty.b.includes('data-area="') &&
    !empty.c.includes('<tr data-lead=') && !empty.d.includes('data-area="') &&
    !empty.e.includes('data-domain="') && !empty.f.includes('data-track-doc="'));

  const wrongSchema = { schema: 'altro/1', areas: [{ id: 'x', name: 'X', state: 'VALIDATO' }] };
  ok('C3: schema non riconosciuto -> n.d. (nessuna area VALIDATO mostrata)',
    ctx.sdIndicesHtml(wrongSchema).includes('n.d.') && !ctx.sdIndicesHtml(wrongSchema).includes('data-valid-state="VALIDATO"'));

  // fixture sintetica dichiarata: un'area VALIDATO compare SOLO se il documento la dichiara
  const syn = {
    schema: 'meteorisk.scientific_validation_status/1', date: '2026-01-02', app_version: '0.0.0-test', build: 1,
    snapshot_main: 'synthetic', summary: { areas_total: 2, by_state: { 'VALIDATO': 1, 'SPERIMENTALE': 1 }, validated_count: 1, note: 'nota test' },
    states_definition: {}, areas: [
      { id: 'a_test', name: 'Area test validata', state: 'VALIDATO', master_section: '§x', evidence: 'ev', limits: 'lim', sources: ['doc'] },
      { id: 'b_test', name: 'Area test sperimentale', state: 'SPERIMENTALE', master_section: '§y', evidence: 'ev2', limits: 'lim2', sources: [] }
    ]
  };
  const hb = ctx.sdIndicesHtml(syn);
  ok('C4: fixture sintetica: VALIDATO mostrato solo per l\'area che il documento dichiara tale (1 card area + chip sintesi + legenda), conteggio validated 1',
    countMatches(hb, /data-valid-state="VALIDATO"/g) === 3 &&
    hb.includes('data-validated-count="1"') && hb.includes('data-area="a_test" data-state="VALIDATO"') &&
    countMatches(hb, /data-area="[^"]+" data-state="VALIDATO"/g) === 1 && hb.includes('data-area="b_test" data-state="SPERIMENTALE"'));
  const hg = ctx.sdIssuesHtml(syn, null, null);
  ok('C5: fixture sintetica: G elenca solo l\'area non VALIDATO (1 su 2)',
    hg.includes('data-open-areas="1"') && countMatches(hg, /data-issue-area="/g) === 1 && hg.includes('data-issue-area="b_test"') && !hg.includes('data-issue-area="a_test"'));

  // fixture sintetica dichiarata: tracking con 3 oggetti (attivo/dead, quality class, observed false)
  const synTracks = {
    generated_at: '2026-01-02T00:00:00Z', radar_timestamp: '2026-01-02T00:00:00Z', status: 'ok',
    tracks: [
      { track_id: 1, status: 'active', quality_class: 'OTTIMA', points: [{ observed: true }, { observed: false }] },
      { track_id: 2, status: 'dead', quality_class: 'INCERTA', points: [{ observed: true }, { observed: true }, { position_source: 'coasted' }] },
      { track_id: 3, status: 'dead', quality_class: 'INTERROTTA', points: [] }
    ]
  };
  const hf = ctx.sdTrackingHtml(synTracks, null, null);
  ok('C6: fixture sintetica tracking: attivi 1, terminati 2, quality_class 1/1/1, punti 5, estrapolati 2; documento celle mancante -> n.d.',
    hf.includes('<b>Oggetti:</b> 3 \u00b7 <b>attivi:</b> 1 \u00b7 <b>terminati:</b> 2') &&
    hf.includes('data-quality-class="OTTIMA">OTTIMA: <b>1</b>') &&
    hf.includes('data-quality-class="INCERTA">INCERTA: <b>1</b>') &&
    hf.includes('data-quality-class="INTERROTTA">INTERROTTA: <b>1</b>') &&
    hf.includes('data-quality-class="BUONA">BUONA: <b>0</b>') &&
    hf.includes('<b>Punti traiettoria:</b> 5 \u00b7 <b>estrapolati/coasting (observed=false o position_source=coasted):</b> 2') &&
    hf.includes('data-sd-missing="data/radar/tracks.json"') &&
    hf.includes('sd-tracking-disclaimer'));

  // escaping XSS
  const xss = ctx.sdIndicesHtml({ schema: 'meteorisk.scientific_validation_status/1', date: '2026-01-02', areas: [{ id: 'x"><img src=x>', name: '<img src=x onerror=alert(1)>', state: 'SPERIMENTALE', evidence: '<script>evil()</script>', limits: '<b>x</b>' }], summary: { by_state: {} } });
  ok('C7: escaping HTML di nomi/evidenze/limiti (nessun tag eseguibile iniettato)',
    !xss.includes('<img src=x') && !xss.includes('<script>evil') && xss.includes('&lt;img src=x onerror=alert(1)&gt;') && xss.includes('&lt;script&gt;evil()'));

  // nowcast live +60: orizzonte di prodotto dichiarato, backtest +60 n.d., ledger mancante -> n.d.
  const synNc = {
    schema: 'meteorisk.nowcast_reliability_live/1', generated_at: '2026-01-02T00:00:00Z', measured_on: '2026-01-02', cases: 1, days: 1,
    variant: 'test', leads_official_min: [15], thresholds_mmh: [0.5], thresholds: undefined,
    horizons: { '15': { lead_min: 15, cases: 1, thresholds: { '0.5': { cases: 1, nowcast: { pod: 0.5, far: 0.1, csi: 0.45, bias: 1.0 }, persistence: { csi: 0.4 } } } } }, limits: []
  };
  const hnc = ctx.sdNowcastHtml(synNc, null);
  ok('C8: nowcast fixture: riga +15 con valori, orizzonte +60, backtest +60 assente n.d., ledger mancante -> n.d.',
    hnc.includes('<tr data-lead="15" data-thr="0.5"') && hnc.includes('0,5000') && hnc.includes('0,4500') &&
    hnc.includes('data-nowcast-horizon="1"') && hnc.includes('Orizzonte di prodotto:</b> +60 min') &&
    hnc.includes('Backtest statico +60 min:</b> <span class="sd-nd">n.d. — blocco assente nel documento</span>') &&
    hnc.includes('data-sd-missing="nowcastPerf"'));
}

// ------------------------------------------------------------------ D. WRAPPER / LAZY
console.log('\nD. WRAPPER DI CARICAMENTO (lazy)');
{
  const fnFetch = grabFunction('scientDiagFetchJson');
  const fnLoad = grabFunction('scientDiagLoadAll');
  ok('D1: scientDiagFetchJson (cache no-store, 404/errore -> null) e scientDiagLoadAll (tutte le chiavi di SCIENTDIAG_URLS)',
    fnFetch.includes("cache: 'no-store'") && fnFetch.includes('if (!r || !r.ok) return null;') &&
    fnLoad.includes('Object.keys(SCIENTDIAG_URLS)') && fnLoad.includes('Promise.all(jobs)') &&
    /var SCIENTDIAG_URLS = \{\s*sources: 'data\/latest\/data_source_status\.json',/.test(src) &&
    countMatches((src.match(/var SCIENTDIAG_URLS = \{[\s\S]*?\};/) || [''])[0], /:\s*'data\//g) === 10);
  let calls = 0;
  const ctx2 = { console, Promise, Object, Array, JSON, Math, isFinite, isNaN };
  ctx2.fetch = function (url, opts) { calls++; return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve(null) }); };
  ctx2.SCIENTDIAG_URLS = { a: 'data/a.json', b: 'data/b.json', c: 'data/c.json' };
  vm.createContext(ctx2);
  vm.runInContext(fnFetch + '\n' + fnLoad, ctx2);
  ctx2.scientDiagLoadAll().then(out => {
    ok('D2: scientDiagLoadAll con 404 su tutti i documenti -> 3 chiamate e tutte le chiavi null (n.d. a valle)',
      calls === 3 && out && out.a === null && out.b === null && out.c === null);
    return Promise.resolve();
  }).then(() => {
    ok('D3: scientDiagEnsureLoaded/Reload: cache su st.data se !force, force azzera; window.MRIScientDiag esposto con build A-G',
      /if \(st\.data && !force\) \{ scientDiagRender\(\); return Promise\.resolve\(st\.data\); \}/.test(src) &&
      /function scientDiagReload\(\) \{[\s\S]{0,160}SCIENTDIAG_STATE\.data = null;[\s\S]{0,160}return scientDiagEnsureLoaded\(true\);/.test(src) &&
      /window\.MRIScientDiag = \{[\s\S]{0,600}build: \{ sources: sdSourcesHtml, indices: sdIndicesHtml, nowcast: sdNowcastHtml, soimesh: sdSoiMeshHtml, models: sdModelsHtml, tracking: sdTrackingHtml, issues: sdIssuesHtml \}/.test(src));
    ok('D4: toggleScientDiag aggiunge/toglie .active e chiama scientDiagEnsureLoaded(false) solo all\'apertura (e solo con Sviluppo ON)',
      /function toggleScientDiag\(\) \{[\s\S]{0,900}if \(panel\.classList\.contains\('active'\)\) \{ panel\.classList\.remove\('active'\); return; \}[\s\S]{0,120}panel\.classList\.add\('active'\);[\s\S]{0,120}scientDiagEnsureLoaded\(false\);/.test(src));
    runGateVm().then(() => {
      console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
      process.exit(failures === 0 ? 0 : 1);
    });
  });
}

// ------------------------------------------------------------------ E. GATE SVILUPPO (VM)
async function runGateVm() {
  console.log('\nE. GATE SVILUPPO (VM: OFF -> nessuna apertura/nessun fetch; ON -> apertura; sync visibilita)');
  const c = { console };
  vm.createContext(c);
  vm.runInContext('var isSviluppoActive = false;', c);
  const panel = {
    active: false,
    classList: {
      contains: function (k) { return k === 'active' && panel.active; },
      add: function (k) { if (k === 'active') panel.active = true; },
      remove: function (k) { if (k === 'active') panel.active = false; }
    }
  };
  const sec = { hidden: true };
  const item = { hidden: true };
  const sel = { value: '' };
  let loadCalls = 0, loadForce = null, statusTxt = '', selectCalls = [];
  c.document = { getElementById: (id) => (id === 'scientdiag-panel' ? panel : (id === 'scientdiag-link-section' ? sec : (id === 'product-select' ? sel : null))), querySelector: (q) => (q.indexOf('scientdiag') >= 0 ? item : null) };
  c.scientDiagEnsureLoaded = (f) => { loadCalls++; loadForce = f; };
  c.setProductStatus = (t) => { statusTxt = t; };
  c.selectProduct = (v) => { selectCalls.push(v); };
  vm.runInContext([grabFunction('toggleScientDiag'), grabFunction('openScientDiag'), grabFunction('syncScientDiagPanelVisibility'), grabFunction('syncScientDiagDevVisibility')].join('\n'), c);
  // OFF: toggle non apre e non carica
  c.toggleScientDiag();
  ok('E1: Sviluppo OFF: toggleScientDiag non apre il pannello, non chiama scientDiagEnsureLoaded (0 fetch) e scrive il motivo nello stato',
    panel.active === false && loadCalls === 0 && /solo in Sviluppo/.test(statusTxt));
  // OFF: open negato
  c.openScientDiag();
  ok('E2: Sviluppo OFF: openScientDiag non seleziona il prodotto, non apre il pannello e non carica nulla',
    selectCalls.length === 0 && sel.value === '' && panel.active === false && loadCalls === 0 && /solo in Sviluppo/.test(statusTxt));
  // OFF: sync visibility nasconde pulsante sezione e voce mobile, chiude pannello
  panel.active = true; sec.hidden = false; item.hidden = false;
  c.syncScientDiagDevVisibility();
  ok('E3: Sviluppo OFF: syncScientDiagDevVisibility nasconde pulsante Fonti e voce mobile e chiude il pannello',
    sec.hidden === true && item.hidden === true && panel.active === false);
  c.syncScientDiagPanelVisibility();
  ok('E4: Sviluppo OFF: syncScientDiagPanelVisibility non lascia attivo il pannello (activeProductId scientdiag forzato)',
    (function () { vm.runInContext("var activeProductId = 'scientdiag';", c); panel.active = true; c.syncScientDiagPanelVisibility(); return panel.active === false; })());
  // ON: visibilita' mostra pulsante e voce mobile
  c.isSviluppoActive = true;
  c.syncScientDiagDevVisibility();
  ok('E5: Sviluppo ON: syncScientDiagDevVisibility mostra pulsante Fonti e voce mobile',
    sec.hidden === false && item.hidden === false);
  // ON: toggle apre e carica (force false)
  c.toggleScientDiag();
  ok('E6: Sviluppo ON: toggleScientDiag apre il pannello e chiama scientDiagEnsureLoaded(false)',
    panel.active === true && loadCalls === 1 && loadForce === false);
  // ON: toggle richiude senza nuovo fetch
  c.toggleScientDiag();
  ok('E7: Sviluppo ON: secondo toggleScientDiag chiude il pannello senza nuove chiamate',
    panel.active === false && loadCalls === 1);
  // ON: open seleziona prodotto e apre tramite selectProduct; OFF: gia' verificato sopra
  c.openScientDiag();
  ok('E8: Sviluppo ON: openScientDiag seleziona scientdiag e chiama selectProduct("scientdiag")',
    sel.value === 'scientdiag' && selectCalls.length === 1 && selectCalls[0] === 'scientdiag');
  // OFF: openScientDiag non deve selezionare nulla (rifatto dopo ON per ordine)
  c.isSviluppoActive = false; sel.value = 'rischi'; selectCalls = []; panel.active = false;
  c.openScientDiag();
  ok('E9: Sviluppo OFF (dopo ON): openScientDiag lascia il prodotto corrente e non richiama selectProduct',
    sel.value === 'rischi' && selectCalls.length === 0 && panel.active === false);
}
