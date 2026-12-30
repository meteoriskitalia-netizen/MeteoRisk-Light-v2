#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - DUE INTERVENTI CLIENT.
// A) Scheda 3 giorni compatta:
//    - markup: una riga #tds-source-note + <details id="tds-help"> chiuso di
//      default con summary "?" aria-label "Note e fonti"; CAPE, provenienza
//      completa, box ECMWF e legenda provincia dentro .legend-help-body;
//      nessuno stile ambra sul box ECMWF; nessun IDW/CAPE fuori dal details;
//    - tdsSourceNoteText (breve) per dual / best_match / ecmwf_ifs / custom /
//      senza copertura; tdsSourceDetailText (completo, invariato) per tutti;
//    - tdsUpdateSourceNote aggiorna riga e dettaglio; tdsUpdateProvinceMeta
//      tiene #tds-ecmwf-cov e #tds-prov-legend dentro il details (nascosti
//      quando non hanno senso: cov in best_match, legenda su custom city).
// B) Verifica operativa del nowcast nel pannello Fonti e metodologie:
//    - sezione #nowcast-rel-section nel pannello, URL
//      data/radar/nowcast_reliability_live.json (NON il backtest statico),
//      caricamento LAZY solo all'apertura del pannello (zero richieste al boot);
//    - render con il JSON reale del repo: 9 righe (lead 15/30/60 x soglie
//      0,5/2/5 mm/h) con POD/FAR/CSI/bias nowcast + CSI persistenza + casi,
//      stamp casi/giorni/generated_at, orizzonte di prodotto +60 e backtest
//      60 (niente +90: fuori dall'orizzonte di prodotto), limiti (dal file)
//      e definizioni;
//    - null -> n.d. mai 0 (0 legittimo -> 0,000), righe mancanti -> n.d.;
//    - fallback dichiarato su fetch fallita / schema errato, cache e force.
// C) Release attiva 1.3.2.39 BUILD 302.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath, appHtml, appHtmlName, appVersion, REPO_ROOT } from './_app_path.mjs';

const HTML_PATH = appPath();
const src = appHtml();
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' → ' + detail : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error('FATAL: ' + label); process.exit(1); }
}
function grab(name) {
  const m = src.match(new RegExp('function\\s+' + name + '\\([\\s\\S]*?\\n    \\}'));
  failFast('funzione ' + name + ' non trovata', !!m);
  return m[0];
}

// ============ A. SCHEDA 3 GIORNI COMPATTA ============
console.log('\nA. SCHEDA 3 GIORNI COMPATTA');

const iCard = src.indexOf('<div class="tds-card" id="three-day-summary"');
const iCardEnd = src.indexOf('<div class="tds-phrase" id="tds-phrase" role="status"></div>', iCard);
failFast('card #three-day-summary non trovata', iCard >= 0 && iCardEnd > iCard);
const cardHtml = src.slice(iCard, src.indexOf('</div>', iCardEnd + 10) + 6);
{
  const iDet = cardHtml.indexOf('<details class="legend-help tds-help" id="tds-help">');
  failFast('#tds-help non trovato nella card', iDet > 0);
  const iDetEnd = cardHtml.indexOf('</details>', iDet);
  failFast('chiusura #tds-help non trovata', iDetEnd > iDet);
  const outside = cardHtml.slice(0, iDet) + cardHtml.slice(iDetEnd + 10);
  const inside = cardHtml.slice(iDet, iDetEnd + 10);
  ok('A1: #tds-help è un details chiuso di default con summary "?" aria-label="Note e fonti"',
    /<details class="legend-help tds-help" id="tds-help">/.test(inside) && !/id="tds-help"[^>]*\bopen\b/.test(inside) &&
    /<summary aria-label="Note e fonti"[^>]*>\?<\/summary>/.test(inside) &&
    /<div class="legend-help-body">/.test(inside));
  ok('A2: CAPE, provenienza completa, box ECMWF e legenda provincia sono SOLO dentro #tds-help',
    /id="tds-cape-note"[^>]*>CAPE = potenziale previsto dal modello NWP, non un temporale osservato\.<\/p>/.test(inside) &&
    /id="tds-source-detail"/.test(inside) && /id="tds-ecmwf-cov"/.test(inside) && /id="tds-prov-legend"/.test(inside) &&
    !/id="tds-cape-note"|id="tds-source-detail"|id="tds-ecmwf-cov"|id="tds-prov-legend"|CAPE = potenziale|IDW/.test(outside));
  ok('A3: visibile fuori dal details solo la riga compatta #tds-source-note dentro .tds-head',
    /<div class="tds-head">\s*<span class="tds-note" id="tds-source-note"><\/span>/.test(outside) &&
    !/class="tds-note"[^>]*>[^<]+</.test(outside) && (outside.match(/class="tds-note"/g) || []).length === 1);
  const cssCov = src.slice(src.indexOf('.tds-cov {'), src.indexOf('.tds-prov-legend {'));
  ok('A4: CSS card position:relative, .tds-head compatto, ? 24x24 in alto a destra; box ECMWF senza stile ambra',
    /\.tds-card \{[^}]*position: relative;/.test(src) &&
    /\.tds-head \{ display: flex; flex-direction: column; gap: 0; min-width: 0; \}/.test(src) &&
    /\.tds-help > summary \{ top: 8px; right: 8px; \}/.test(src) &&
    /\.tds-cov \{[^}]*color: #cbd5e1;[^}]*border: 0;/.test(cssCov) &&
    !/#fde68a|#854d0e/.test(cssCov) && /\.tds-cov\[hidden\] \{ display: none; \}/.test(cssCov));
  ok('A5: il render aggiorna la riga compatta anche nel ramo senza store e tdsUpdateSourceNote scrive dettaglio e riga',
    /if \(typeof tdsUpdateSourceNote === 'function'\) tdsUpdateSourceNote\(\);\s*\n\s*if \(typeof tdsUpdateProvinceMeta === 'function'\) tdsUpdateProvinceMeta\(\);\s*\n\s*fcUpdateSummary\(\);\s*\n\s*return;/.test(src) &&
    /var det = document\.getElementById\('tds-source-detail'\);/.test(grab('tdsUpdateSourceNote')));
}

// --- funzioni pure tdsSourceNoteText / tdsSourceDetailText ---
{
  const ctx = {
    provinceSamplePoints: [
      { provinceIdx: 0, index: 1, is_virtual: false },
      { provinceIdx: 0, index: 2, is_virtual: false },
      { provinceIdx: 0, index: 3, is_virtual: true },
    ],
    selectedIndex: 0, selectedZoneIndex: null, isCustomCity: false,
    selectedWeatherModel: 'dual_best_ecmwf',
    datasetState: { day0: '2026-12-29', ecmwfCoverage: { fields_total: 52, fields_covered: 19, fields_null: 33, null_pct: 63.5 } },
  };
  vm.runInNewContext(grab('tdsProvincePointCount') + '\n' + grab('tdsSourceNoteText') + '\n' + grab('tdsSourceDetailText'), ctx);
  const tDual = ctx.tdsSourceNoteText();
  ok('A6: dual -> "Punto più convettivo (2 punti) · best_match · ECMWF 19/52" (una riga, breve)',
    tDual === 'Punto più convettivo (2 punti) · best_match · ECMWF 19/52' && tDual.length <= 64 && !/\n/.test(tDual), tDual);
  const dDual = ctx.tdsSourceDetailText();
  ok('A7: dettaglio dual completo (provenienza, fonte, copertura, dove ECMWF è vuoto non è dual) e più lungo della riga',
    /Punto più convettivo della provincia \(2 punti nel dataset\)/.test(dDual) && /non media provinciale/.test(dDual) &&
    /Fonte: best_match/.test(dDual) && /19\/52 campi orari/.test(dDual) && /NON è dual, mostra best_match/.test(dDual) &&
    dDual.length > 250, String(dDual.length));
  ctx.selectedWeatherModel = 'best_match';
  ok('A8: best_match -> "Punto più convettivo (2 punti) · best_match" (copertura ECMWF nascosta)',
    ctx.tdsSourceNoteText() === 'Punto più convettivo (2 punti) · best_match' && !/ECMWF/.test(ctx.tdsSourceNoteText()),
    ctx.tdsSourceNoteText());
  ctx.selectedWeatherModel = 'ecmwf_ifs';
  ok('A9: ecmwf_ifs -> "Fonte: ecmwf_ifs · ECMWF 19/52"',
    ctx.tdsSourceNoteText() === 'Fonte: ecmwf_ifs · ECMWF 19/52', ctx.tdsSourceNoteText());
  ctx.selectedWeatherModel = 'dual_best_ecmwf';
  ctx.isCustomCity = true;
  const tCust = ctx.tdsSourceNoteText();
  const dCust = ctx.tdsSourceDetailText();
  ok('A10: località personalizzata -> riga "Punto selezionato (località personalizzata)", dettaglio singolo punto Open-Meteo',
    tCust === 'Punto selezionato (località personalizzata)' && /singolo punto Open-Meteo/.test(dCust) && !/Punto più convettivo/.test(dCust),
    tCust);
  ctx.isCustomCity = false;
  ctx.selectedZoneIndex = 4;
  ctx.zoneInfoFor = () => ({ name: 'Zona Test' });
  ctx.regionsData = [{ prov: 'Roma' }];
  ok('A11: la zona resta nel DETTAGLIO (non gonfia la riga compatta); nessun IDW nella riga compatta',
    /^Zona Zona Test → dettaglio della provincia di riferimento: Roma\./.test(ctx.tdsSourceDetailText()) &&
    !/Zona/.test(ctx.tdsSourceNoteText()) && !/IDW/.test(ctx.tdsSourceNoteText()),
    ctx.tdsSourceNoteText());
  ctx.selectedZoneIndex = null;
  ctx.datasetState = { day0: '2026-12-29' };
  ok('A12: senza copertura ECMWF misurata nessun numero inventato nella riga compatta',
    ctx.tdsSourceNoteText() === 'Punto più convettivo (2 punti) · best_match' && !/ECMWF|campi/.test(ctx.tdsSourceDetailText()),
    ctx.tdsSourceNoteText());
}

// --- DOM simulato: tdsUpdateSourceNote + tdsUpdateProvinceMeta (visibilità reale) ---
{
  const els = {};
  ['tds-source-note', 'tds-source-detail', 'tds-ecmwf-cov', 'tds-prov-legend'].forEach((id) => {
    els[id] = { textContent: '', hidden: false };
  });
  const ctx = {
    document: { getElementById: (id) => els[id] || null },
    provinceSamplePoints: [{ provinceIdx: 0, is_virtual: false }, { provinceIdx: 0, is_virtual: false }],
    selectedIndex: 0, selectedZoneIndex: null, isCustomCity: false,
    selectedWeatherModel: 'dual_best_ecmwf',
    datasetState: { day0: '2026-12-29', ecmwfCoverage: { fields_total: 52, fields_covered: 19, fields_full: 18, fields_partial: 1, fields_null: 33, null_pct: 63.5, missing_fields: ['freezing_level_height', 'lifted_index'] } },
    tdsState: { provStats: [{ n: 2 }] },
    italiaRiskThresholds: () => ({ rainDaily: [20, 50, 90, 130] }),
  };
  vm.runInNewContext([
    'tdsProvincePointCount', 'tdsSourceNoteText', 'tdsSourceDetailText', 'tdsUpdateSourceNote',
    'tdsPanelModel', 'ecmwfCoverageDetailText', 'tdsCoverageBoxText', 'tdsUpdateProvinceMeta',
  ].map(grab).join('\n'), ctx);
  ctx.tdsUpdateSourceNote();
  ctx.tdsUpdateProvinceMeta();
  ok('A13: DOM dual: riga compatta in #tds-source-note, testo lungo in #tds-source-detail, cov e legenda visibili',
    els['tds-source-note'].textContent === 'Punto più convettivo (2 punti) · best_match · ECMWF 19/52' &&
    /Punto più convettivo della provincia/.test(els['tds-source-detail'].textContent) &&
    els['tds-ecmwf-cov'].hidden === false && /ECMWF IFS: 19\/52 campi orari coperti/.test(els['tds-ecmwf-cov'].textContent) &&
    els['tds-prov-legend'].hidden === false && /reali \+ virtuali IDW/.test(els['tds-prov-legend'].textContent) &&
    !/IDW/.test(els['tds-source-note'].textContent) && !/IDW/.test(els['tds-source-detail'].textContent),
    els['tds-source-note'].textContent);
  ctx.isCustomCity = true;
  ctx.tdsUpdateSourceNote();
  ctx.tdsUpdateProvinceMeta();
  ok('A14: DOM località personalizzata: legenda provincia nascosta e vuota; riga compatta custom',
    els['tds-prov-legend'].hidden === true && els['tds-prov-legend'].textContent === '' &&
    els['tds-source-note'].textContent === 'Punto selezionato (località personalizzata)');
  ctx.isCustomCity = false;
  ctx.selectedWeatherModel = 'best_match';
  ctx.tdsUpdateSourceNote();
  ctx.tdsUpdateProvinceMeta();
  ok('A15: DOM best_match: box ECMWF nascosto e vuoto; riga compatta senza ECMWF; legenda di nuovo visibile',
    els['tds-ecmwf-cov'].hidden === true && els['tds-ecmwf-cov'].textContent === '' &&
    els['tds-source-note'].textContent === 'Punto più convettivo (2 punti) · best_match' &&
    els['tds-prov-legend'].hidden === false);
}

// ============ B. VERIFICA OPERATIVA DEL NOWCAST ============
console.log('\nB. VERIFICA OPERATIVA DEL NOWCAST (8b)');

const realDoc = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'data', 'radar', 'nowcast_reliability_live.json'), 'utf8'));
{
  ok('B1: file live reale nowcast_reliability_live.json: lead 15/30/60, NIENTE +90 (orizzonte +60), backtest 30/60',
    realDoc.schema === 'meteorisk.nowcast_reliability_live/1' &&
    Array.isArray(realDoc.leads_official_min) && realDoc.leads_official_min.join(',') === '15,30,60' &&
    realDoc.horizons && ['15', '30', '60'].every((k) => !!realDoc.horizons[k]) &&
    !realDoc.horizons['90'] &&
    realDoc.reliability_backtest && realDoc.reliability_backtest.by_lead &&
    Object.keys(realDoc.reliability_backtest.by_lead).sort().join(',') === '30,60',
    'cases ' + realDoc.cases + ' days ' + realDoc.days + ' gen ' + realDoc.generated_at);

  const iPanel = src.indexOf('id="sources-panel"');
  const panelSrc = src.slice(iPanel, src.indexOf('<!-- ===== FONTI DATI ===== -->', iPanel));
  ok('B2: sezione «Verifica operativa del nowcast» dentro #sources-panel, prima delle FONTI DATI, con container e aria-label',
    /<div class="fl-section" id="nowcast-rel-section">/.test(panelSrc) &&
    /<div class="fl-section-title">Verifica operativa del nowcast<\/div>/.test(panelSrc) &&
    /id="nowcast-rel-live"[^>]*role="region"[^>]*aria-label="[^"]*nowcast/.test(panelSrc) &&
    /#sources-panel\.sources-panel \{ min-width: 0; width: 100%; box-sizing: border-box; \}/.test(src) &&
    /\.nrel-scroll \{ overflow-x: auto; overflow-y: hidden;/.test(src) &&
    /<details class="legend-help tds-help" id="tds-help">/.test(src));
  ok('B3: URL = data/radar/nowcast_reliability_live.json (NON il backtest statico), schema verificato, fetch solo via NOWCAST_REL_URL',
    /var NOWCAST_REL_URL = 'data\/radar\/nowcast_reliability_live\.json';/.test(src) &&
    /var NOWCAST_REL_SCHEMA = 'meteorisk\.nowcast_reliability_live\/1';/.test(src) &&
    /fetch\(NOWCAST_REL_URL, \{ cache: 'no-store' \}\)/.test(grab('nowcastRelEnsureLoaded')) &&
    !/NOWCAST_REL_URL = 'data\/radar\/nowcast_reliability\.json'/.test(src));
  const calls = src.match(/nowcastRelEnsureLoaded\s*\(/g) || [];
  const fnToggle = src.slice(src.indexOf('function toggleSourcesPanel() {'), src.indexOf('function toggleSourcesPanelCollapse() {'));
  const fnCollapse = src.slice(src.indexOf('function toggleSourcesPanelCollapse() {'), src.indexOf('function toggleSourcesPanelCollapse() {') + 900);
  ok('B4: caricamento LAZY solo all\'apertura del pannello: ensureLoaded definita + 2 chiamate (apri, espandi), nessuna chiamata al boot',
    calls.length === 3 &&
    /nowcastRelEnsureLoaded\(\)/.test(fnToggle) && /nowcastRelEnsureLoaded\(\)/.test(fnCollapse) &&
    !/nowcastRelEnsureLoaded\(\);\n/.test(src.slice(0, src.indexOf('function nowcastRelEnsureLoaded'))));
}

// --- render con il JSON reale ---
const NREL_FNS = ['nrelEsc', 'nrelNum', 'nrelThrLabel', 'nrelThrEntry', 'nrelCell', 'nrelCount', 'nowcastRelBuildHtml'];
function nrelCtx(extra = {}) {
  const ctx = {
    nowcastRelState: { promise: null, data: null, error: '' },
    NOWCAST_REL_URL: 'data/radar/nowcast_reliability_live.json',
    NOWCAST_REL_SCHEMA: 'meteorisk.nowcast_reliability_live/1',
    ...extra,
  };
  vm.runInNewContext(NREL_FNS.concat(['nowcastRelRender', 'nowcastRelEnsureLoaded']).map(grab).join('\n'), ctx);
  return ctx;
}
function fmt3(v) {
  if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return 'n.d.';
  return Number(v).toFixed(3).replace('.', ',');
}
function parseRows(html) {
  const rows = [];
  const re = /<tr class="nrel-row nrel-lead-(\d+)"[^>]*>([\s\S]*?)<\/tr>/g;
  let m;
  while ((m = re.exec(html))) {
    const tds = [];
    const tre = /<td>([\s\S]*?)<\/td>/g;
    let t;
    while ((t = tre.exec(m[2]))) tds.push(t[1]);
    rows.push({ lead: Number(m[1]), cells: tds });
  }
  return rows;
}
{
  const ctx = nrelCtx();
  const html = ctx.nowcastRelBuildHtml(realDoc);
  ok('B5: stamp "misurata su N casi / N giorni — aggiornata generated_at" dai dati reali',
    html.includes('misurata su <b>' + realDoc.cases + '</b> casi / <b>' + realDoc.days + '</b> giorni — aggiornata ' + realDoc.generated_at));
  ok('B6: limite essenziale visibile (retention, lead ufficiali, pixel non indipendenti, variante no_orog)',
    html.includes('retention ' + realDoc.sample.retention_days + ' giorni') &&
    html.includes('lead ufficiali 15/30/60 min') && /pixel non indipendenti/.test(html) &&
    html.includes('variante ' + realDoc.variant));
  const rows = parseRows(html);
  ok('B7: 9 righe tabella = lead 15/30/60 × soglie 0,5/2/5 mm/h (chiavi "0.5","2.0","5.0" risolte)',
    rows.length === 9 &&
    rows.filter((r) => r.lead === 15).length === 3 && rows.filter((r) => r.lead === 30).length === 3 && rows.filter((r) => r.lead === 60).length === 3 &&
    JSON.stringify(rows.filter((r) => r.lead === 15).map((r) => r.cells[1])) === JSON.stringify(['0,5', '2', '5']) &&
    /<div class="nrel-scroll" tabindex="0" role="region"/.test(html) && /id="nowcast-rel-table"/.test(html));
  let allMatch = true, detail = '';
  const leads = realDoc.leads_official_min;
  const thrs = realDoc.thresholds_mmh;
  for (let li = 0; li < leads.length; li++) {
    for (let ti = 0; ti < thrs.length; ti++) {
      const lead = leads[li], thr = thrs[ti];
      const kThr = Object.keys(realDoc.horizons[String(lead)].thresholds).find((k) => Number(k) === Number(thr));
      const e = realDoc.horizons[String(lead)].thresholds[kThr];
      const row = rows[li * thrs.length + ti];
      const want = ['+' + lead + ' min', String(thr).replace('.', ','), fmt3(e.nowcast.pod), fmt3(e.nowcast.far), fmt3(e.nowcast.csi),
        fmt3(e.nowcast.bias), fmt3(e.persistence.csi), String(e.cases)];
      for (let c = 0; c < want.length; c++) {
        if (row.cells[c] !== want[c]) { allMatch = false; detail = want[0] + ' / ' + want[1] + ' col ' + c + ': got ' + JSON.stringify(row.cells[c]) + ' want ' + JSON.stringify(want[c]); }
      }
    }
  }
  ok('B8: per ogni lead/soglia POD·FAR·CSI·bias (nowcast), CSI persistenza e casi coincidono col JSON reale (3 decimali, virgola)',
    allMatch && /0,\d{3}/.test(html), detail || rows[0].cells.join(' | '));
  const b60 = realDoc.reliability_backtest.by_lead['60'];
  ok('B9: orizzonte di prodotto +60 dichiarato (nessun blocco +90) + backtest statico 60 (CSI nowcast vs persistenza dai dati reali)',
    html.includes('id="nowcast-rel-horizon"') && html.includes('Orizzonte di prodotto: <b>+60 min</b>') &&
    !/\+90 min/.test(html) && !/lead90/.test(html) &&
    html.includes('Backtest statico (+60 min, ' + realDoc.reliability_backtest.cases + ' casi, ' + realDoc.reliability_backtest.days + ' giorni, 2026-11-25)') &&
    html.includes('CSI nowcast <b>' + fmt3(b60.nowcast_csi) + '</b> vs persistenza <b>' + fmt3(b60.persistence_csi) + '</b>'),
    fmt3(b60.nowcast_csi) + ' vs ' + fmt3(b60.persistence_csi));
  ok('B10: limiti (tutti quelli del file) e definizioni dentro <details> chiuso di default',
    (html.match(/<li>/g) || []).length === realDoc.limits.length &&
    /<details class="nrel-limits" id="nowcast-rel-limits"><summary>Limiti e definizioni<\/summary>/.test(html) &&
    html.includes('POD</b> = H/(H+M)') && html.includes('FAR</b> = FA/(H+FA)') && html.includes('bias</b> ='));
}

// --- null / mancanti / zero ---
{
  const ctx = nrelCtx();
  const doc = JSON.parse(JSON.stringify(realDoc));
  doc.horizons['15'].thresholds['0.5'].nowcast.pod = null;
  doc.horizons['15'].thresholds['0.5'].nowcast.csi = null;
  doc.horizons['15'].thresholds['0.5'].persistence.csi = null;
  doc.horizons['15'].thresholds['0.5'].cases = null;
  let html = ctx.nowcastRelBuildHtml(doc);
  let rows = parseRows(html);
  const r0 = rows[0];
  ok('B11: null -> n.d. (mai 0,000) nella cella; le altre metriche della riga restano numeriche; casi null -> n.d.',
    r0.cells[2] === '<span class="nrel-nd">n.d.</span>' && r0.cells[4] === '<span class="nrel-nd">n.d.</span>' &&
    r0.cells[6] === '<span class="nrel-nd">n.d.</span>' && r0.cells[7] === '<span class="nrel-nd">n.d.</span>' &&
    /^\d,\d{3}$/.test(r0.cells[3]) && !/0,000/.test(r0.cells.slice(2).join('|')), r0.cells.join(' | '));
  doc.horizons['30'].thresholds = {};
  delete doc.horizons['60'];
  doc.horizons['30'].cases = null;
  html = ctx.nowcastRelBuildHtml(doc);
  rows = parseRows(html);
  ok('B12: soglie vuote o orizzonte mancante -> righe ancora presenti con n.d., nessun NaN/undefined',
    rows.length === 9 && rows.filter((r) => r.lead === 30 || r.lead === 60).every((r) => r.cells.slice(2).every((c) => c === '<span class="nrel-nd">n.d.</span>')) &&
    !/NaN|undefined/.test(html), rows[3].cells.join(' | '));
  const docZero = JSON.parse(JSON.stringify(realDoc));
  docZero.horizons['15'].thresholds['0.5'].nowcast.bias = 0;
  html = ctx.nowcastRelBuildHtml(docZero);
  rows = parseRows(html);
  ok('B13: lo zero legittimo resta 0,000 (distinto da n.d.)',
    rows[0].cells[5] === '0,000' && rows[0].cells[2] !== '0,000');
  delete docZero.reliability_backtest.by_lead['60'];
  docZero.reliability_backtest.null_reason = 'reliability_backtest_missing';
  html = ctx.nowcastRelBuildHtml(docZero);
  ok('B14: backtest 60 assente -> riga dichiarata non disponibile col motivo, nessun numero inventato',
    /Backtest statico \+60 min non disponibile \(reliability_backtest_missing\)\./.test(html) && !/vs persistenza/.test(html));
  const empty = ctx.nowcastRelBuildHtml(null);
  ok('B15: documento assente -> messaggio di fallback, nessuna tabella/numero',
    /non disponibile/.test(empty) && !/<table/.test(empty) && !/\d,\d{3}/.test(empty));
}

// --- lazy/fetch/fallback/cache con DOM e fetch simulati ---
{
  const el = { innerHTML: '' };
  const mkFetch = (impl) => {
    const calls = [];
    const f = (url, opts) => { calls.push({ url, opts }); return impl(url, opts); };
    f.calls = calls;
    return f;
  };
  const ctx = nrelCtx({
    document: { getElementById: (id) => (id === 'nowcast-rel-live' ? el : null) },
  });
  let f = mkFetch(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(realDoc) }));
  ctx.fetch = f;
  ok('B16: nessuna fetch finché ensureLoaded non viene chiamata (zero peso al boot)',
    f.calls.length === 0 && el.innerHTML === '');
  const p = ctx.nowcastRelEnsureLoaded();
  ok('B17: stato di caricamento mostrato subito, poi tabella completa dopo la fetch',
    /Caricamento della verifica operativa del nowcast/.test(el.innerHTML) && f.calls.length === 1 && f.calls[0].url === 'data/radar/nowcast_reliability_live.json');
  await p;
  ok('B18: dopo la fetch il container contiene tabella, stamp e 9 righe; seconda chiamata = cache (nessuna nuova fetch)',
    /id="nowcast-rel-table"/.test(el.innerHTML) && parseRows(el.innerHTML).length === 9 &&
    el.innerHTML.includes('misurata su <b>' + realDoc.cases + '</b> casi') && f.calls.length === 1);
  await ctx.nowcastRelEnsureLoaded();
  ok('B19: ora è in cache (fetch calls resta 1)', f.calls.length === 1);
  await ctx.nowcastRelEnsureLoaded(true);
  ok('B20: force ricarica (fetch calls 2)', f.calls.length === 2);

  // fetch fallita -> fallback dichiarato, nessun numero
  const elErr = { innerHTML: '' };
  const ctxErr = nrelCtx({ document: { getElementById: () => elErr } });
  ctxErr.fetch = mkFetch(() => Promise.reject(new Error('HTTP 503')));
  await ctxErr.nowcastRelEnsureLoaded();
  ok('B21: fetch fallita -> "Verifica operativa del nowcast non disponibile: HTTP 503. Nessun valore mostrato." senza tabella/numero',
    /Verifica operativa del nowcast non disponibile: HTTP 503\. Nessun valore mostrato\./.test(elErr.innerHTML) &&
    !/<table/.test(elErr.innerHTML) && !/\d,\d{3}/.test(elErr.innerHTML), elErr.innerHTML);
  const el404 = { innerHTML: '' };
  const ctx404 = nrelCtx({ document: { getElementById: () => el404 } });
  ctx404.fetch = mkFetch(() => Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) }));
  await ctx404.nowcastRelEnsureLoaded();
  ok('B22: HTTP 404 -> fallback HTTP 404 dichiarato, nessun numero inventato',
    /non disponibile: HTTP 404\. Nessun valore mostrato\./.test(el404.innerHTML) && !/<table/.test(el404.innerHTML));
  const elSchema = { innerHTML: '' };
  const ctxSchema = nrelCtx({ document: { getElementById: () => elSchema } });
  ctxSchema.fetch = mkFetch(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ schema: 'altro/1' }) }));
  await ctxSchema.nowcastRelEnsureLoaded();
  ok('B23: schema non riconosciuto -> fallback dichiarato (schema non riconosciuto), nessun numero',
    /non disponibile: schema non riconosciuto\. Nessun valore mostrato\./.test(elSchema.innerHTML) && !/<table/.test(elSchema.innerHTML));
}

// ============ C. RELEASE 1.3.2.39 BUILD 302 ============
console.log('\nC. RELEASE 1.3.2.39 (BUILD 302)');
{
  const APP_VER = appVersion();
  const APP_FILE = appHtmlName();
  ok('C1: versione attiva 1.3.2.39 BUILD 302 (APP_VERSION, APP_FILE, VERSION head, NOTE, changelog)',
    APP_VER === '1.3.2.39' && APP_FILE === 'mri-light-1.3.2.39.html' &&
    src.includes("const APP_VERSION = '1.3.2.39';") &&
    src.includes("const APP_RELEASE_DATE = '2026-12-30';") &&
    /^VERSION=1\.3\.2\.39\nBUILD=302\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.39\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.39\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=302\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.39 BUILD=302/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.39', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.39, BUILD 302\): PIOGGE PREVISTE - NCEP GFS 0\.013 CON QUOTA NEVE/.test(src) &&
    /tds-help/.test(src) && /Verifica operativa del nowcast/.test(src) && /nowcast_reliability_live\.json/.test(src));
  ok('C2: sw.js CACHE_NAME = mri-1.3.2.39; mri-light-1.3.2.38.html rimosso; 1.3.2.39 presente; storico 1.3.2.38 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.39';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.38';") &&
    !fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.38.html')) &&
    fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.39.html')) &&
    /VERSION=1\.3\.2\.38\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=301/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.38', date: '2026-12-30', changes: \[/.test(src));
  ok('C3: APP_CHANGELOG 1.3.2.39 conserva lo storico 1.3.2.38 e il file HTML apre senza BOM/CR',
    !fs.readFileSync(HTML_PATH, 'utf8').startsWith('\uFEFF') &&
    !fs.readFileSync(HTML_PATH, 'utf8').includes('\r'));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
