#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - NAVIGAZIONE MOBILE N1-N2 + G3-G8 + PROFILO NEVE + P1 RESIDUI.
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

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 420) : ''}`);
  if (!cond) failures++;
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

// ------------------------------------------------------------------ A. RELEASE
console.log('A. RELEASE 1.3.2.36 (BUILD 299)');
{
  const APP_VER = appVersion();
  ok('A1: versione attiva 1.3.2.36 BUILD 299 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.36' && appHtmlName() === 'mri-light-1.3.2.36.html' &&
    src.includes("const APP_VERSION = '1.3.2.36';") &&
    /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(versionTxt) &&
    /VERSION=1\.3\.2\.36\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=299\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.36 BUILD=299/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.36', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src));
  ok('A2: sw.js CACHE_NAME mri-1.3.2.36; html 1.3.2.36 presente, 1.3.2.35 rimosso; storico 1.3.2.35 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';") && !swSrc.includes("var CACHE_NAME = 'mri-1.3.2.35';") &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.36.html')) && !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.35.html')) &&
    /VERSION=1\.3\.2\.35\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=298/.test(versionTxt) &&
    /\{ version: '1\.3\.2\.35', date: '2026-12-30', changes: \[/.test(src));
  ok('A3: html LF, nessun BOM', !src.includes('\r') && !src.startsWith('\ufeff'));
  const bs = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');
  ok('A4: script canonico di deploy copia data_reliability.json + model_comparison.json (1.3.2.36) ed e\' invocato dai 4 workflow; phenomena-verify committa heartbeat.json',
    bs.includes('data/latest/data_reliability.json') && bs.includes('docs/MODEL_COMPARISON.json') &&
    bs.includes('_site/data/latest/model_comparison.json') && bs.includes('1.3.2.36') &&
    ['deploy-pages.yml', 'radar-engine.yml', 'update-weather-data.yml', 'nowcast-frame.yml'].every(w => {
      const t = fs.readFileSync(path.join(ROOT, '.github', 'workflows', w), 'utf8');
      return t.includes('bash scripts/deploy/build_pages_site.sh');
    }) && fs.readFileSync(path.join(ROOT, '.github', 'workflows', 'phenomena-verify.yml'), 'utf8')
      .includes('data/phenomena/heartbeat.json'));
}

// ------------------------------------------------------------------ B. MOBILE N1/N2 + P1 residui
console.log('\nB. MOBILE N1-N2 + P1 residui');
{
  ok('B1: N1 markup #mob-nav (role=navigation, 5 voci Mappa/Radar/Nowcast/LIVE/Altro, aria-current sync) + CSS <=767',
    /<nav id="mob-nav" role="navigation" aria-label="Sezioni principali">/.test(src) &&
    (src.match(/class="mob-nav-btn"/g) || []).length === 5 &&
    /id="mob-nav-map" data-product="rischi"/.test(src) && /id="mob-nav-radar" data-product="radar-player"/.test(src) &&
    /id="mob-nav-nowcast" data-product="nowcast"/.test(src) && /id="mob-nav-live" data-product="live"/.test(src) &&
    /id="mob-nav-alt"[^>]*onclick="mobSheetOpen\(\)"[^>]*aria-haspopup="dialog"[^>]*aria-controls="mob-sheet"/.test(src) &&
    /#mob-nav \.mob-nav-btn \{[^}]*min-height:48px; max-height:56px;[^}]*font-size:11px;/.test(src) &&
    /#mob-nav \.mob-nav-btn\[aria-current="page"\] \{[^}]*box-shadow: inset 0 -2px 0 #38bdf8;/.test(src) &&
    /@media \(max-width:767px\) \{\s*body \{ padding-bottom: calc\(60px \+ env\(safe-area-inset-bottom\)\); \}\s*#mob-nav \{ display:flex; gap:2px; \}/.test(src) &&
    /function mobNavSync\(\)/.test(src) && /function mobNavGo\(prod\)/.test(src) &&
    /if \(typeof mobNavSync === 'function'\) mobNavSync\(\);/.test(grabFunction('syncProductUI')));
  ok('B2: N2 bottom sheet #mob-sheet (role=dialog aria-modal, chiudi 44, ESC, focus, prodotti, Guida, Mare, Modalita); backdrop',
    /<div id="mob-sheet" role="dialog" aria-modal="true" aria-labelledby="mob-sheet-title" hidden>/.test(src) &&
    /<div id="mob-sheet-backdrop" hidden onclick="mobSheetClose\(\)"><\/div>/.test(src) &&
    /class="ms-close"[^>]*aria-label="Chiudi il menu"/.test(src) &&
    (src.match(/<button type="button" class="ms-item" data-sheet-product="/g) || []).length === 10 && /* 1.3.2.36: + Diagnostica scientifica */
    /id="mob-sheet-help"[^>]*onclick="mobSheetHelp\(\)"/.test(src) && /href="mare\/"/.test(src) &&
    /id="mob-sheet-mode"/.test(src) &&
    /function mobSheetOpen\(\)/.test(src) && /function mobSheetClose\(/.test(src) && /function mobSheetKey\(e\)/.test(src) &&
    /#mob-sheet \.ms-item \{[^}]*min-height:48px;/.test(src) &&
    /#mob-sheet \.ms-close \{[^}]*min-width:44px; min-height:44px;/.test(src));
  ok('B3: N3 select prodotto/metrica 48px e font 16 su mobile; label 12px',
    /#product-select, #metric-select \{ min-height:48px !important; font-size:16px !important; \}/.test(src) &&
    /#product-select-row label, #metric-select-row label \{ font-size:12px !important; \}/.test(src));
  ok('B4: P1 residui prodotti secondari in ui-fix-1-3-2-29 (forecast-maps/radar-player/nowcast/forecast/live/teleconn/indici/intro/contrasto)',
    /<style id="ui-fix-1-3-2-29">/.test(src) &&
    /\.fm-close \{[^}]*min-width:44px; min-height:44px;/.test(src) && /#fm-slider, input#sync-slider \{ height:44px; \}/.test(src) &&
    /\.btn-timeline, #sync-play-btn, #sync-preload-btn \{[^}]*min-height:44px;/.test(src) &&
    /#nowcast-refresh, \.nc-prob-btn, #nc-view-intensity, #nc-view-prob \{ min-height:44px;/.test(src) &&
    /#forecast-slot \{ min-height:44px; font-size:13px; \}/.test(src) && /\.forecast-div-icon \{[^}]*min-height:44px;/.test(src) &&
    /#live-dpc-toggle \{ min-height:44px; font-size:11px; \}/.test(src) &&
    /\.syn-tele-cap, #tele-method-notice, \.syn-stamp, #tele-stamp/.test(src) && /#indici-context, #indici-stamp \{ font-size:11px !important; \}/.test(src) &&
    /#intro-where, #intro-where b \{ font-size:11px !important; \}/.test(src) &&
    /#sync-caption \{ color:#94a3b8 !important; \}/.test(src) && /\.fm-attrib \{ color:#94a3b8 !important; \}/.test(src));
}

// ------------------------------------------------------------------ C. G3 status client
console.log('\nC. G3/G4 CONTRATTO data_status');
{
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'DATA_RELIABILITY_STATUS.json'), 'utf8'));
  const relBlock = grabBlock('//#pure# BEGIN dataReliability', '//#pure# END dataReliability');
  const prodBlock = grabBlock('//#pure# BEGIN productStatus', '//#pure# END productStatus');
  const ctx = { console, Math, JSON, String, Number, Date, isFinite, isNaN, Array, Object };
  vm.createContext(ctx);
  vm.runInContext('var DATA_REL_STALE_H = 6;\nvar dataRelState = {data:null,promise:null,error:""};\n' + relBlock + '\n' + prodBlock, ctx);
  ok('C1: mapping prodotto->sorgente + productStatusPick + badge (rischi -> forecast_openmeteo LIMITATA, motivo, eta)',
    ctx.productStatusSourceIds('rischi').join(',') === 'forecast_openmeteo' &&
    JSON.stringify(ctx.productStatusSourceIds('live')) === JSON.stringify(['radar_engine_dpc', 'satellite_engine']) &&
    ctx.productStatusSourceIds('sources').length === 0 &&
    ctx.productStatusPick(doc, 'rischi') !== null && ctx.productStatusPick(doc, 'rischi').level === doc.sources.find(s => s.id === 'forecast_openmeteo').level &&
    ctx.productStatusPick(doc, 'not-a-product') === null);
  const evalMs = Date.parse(doc.evaluated_at);
  const badge = ctx.productStatusBadgeHtml(doc, 'nowcast', evalMs + 60000);
  ok('C2: badge prodotto contiene level badge + motivo + eta; fotografia vecchia segnalata; sorgente vuota -> stringa vuota',
    /rel-badge/.test(badge) && /pds-reason/.test(badge) && /pds-stamp/.test(badge) &&
    ctx.productStatusBadgeHtml(doc, 'nowcast', evalMs + 8 * 3600000).includes('fotografia vecchia') &&
    ctx.productStatusBadgeHtml(doc, 'sources', evalMs) === '' &&
    ctx.productStatusBadgeHtml(null, 'rischi', evalMs) === '');
  ok('C3: markup #product-data-status + syncProductDataStatus chiamato da syncProductUI e dataRelRender; espone PRODUCT_STATUS_SOURCES',
    /id="product-data-status"/.test(src) && /function syncProductDataStatus\(\)/.test(src) &&
    /syncProductDataStatus\(\)/.test(grabFunction('syncProductUI')) && /syncProductDataStatus\(\)/.test(grabFunction('dataRelRender')) &&
    /var PRODUCT_STATUS_SOURCES = \{/.test(src) &&
    /dataRelEnsureLoaded\(\)/.test(grabFunction('syncProductDataStatus')));
}

// ------------------------------------------------------------------ D. G5 tracking quality + cono
console.log('\nD. G5 QUALITA TRACKING + CONO');
{
  const qBlock = grabBlock('//#pure# BEGIN trackQuality', '//#pure# END trackQuality');
  const qFns = [grabFunction('scTrackQualityClass'), grabFunction('scQualityText')].join('\n');
  const ctx = { console, Math, JSON, String, Number, isFinite, isNaN, Array, Object };
  vm.createContext(ctx);
  vm.runInContext(qFns, ctx);
  const stormGood = { track_type: 'storm_object', tracking_confidence: 'full', motion_quality: 'reliable', motion_confidence: 'high', tracking_ambiguity: 'low', motion_status: 'valid', n_observed: 6 };
  const cellGood = { track_type: 'cell', tracking_confidence: 'full', motion_quality: 'reliable' };
  const low = { tracking_confidence: 'low', motion_quality: 'unreliable' };
  const unstable = { track_coherent: false, tracking_confidence: 'full', motion_quality: 'reliable' };
  const interrupted = { status: 'dead', death_kind: 'lost', tracking_confidence: 'full', motion_quality: 'reliable' };
  const obj = { tracking_confidence: 'full', motion_quality: 'reliable', tracking_ambiguity: 'medium' };
  ok('D1: quality class 5 classi (OTTIMA storm / BUONA cell / INCERTA low+ambiguity / INSTABILE / INTERROTTA)',
    ctx.scTrackQualityClass(stormGood) === 'OTTIMA' && ctx.scTrackQualityClass(cellGood) === 'BUONA' &&
    ctx.scTrackQualityClass(low) === 'INCERTA' && ctx.scTrackQualityClass(obj) === 'INCERTA' &&
    ctx.scTrackQualityClass(unstable) === 'INSTABILE' && ctx.scTrackQualityClass(interrupted) === 'INTERROTTA' &&
    ctx.scTrackQualityClass({ quality_class: 'INSTABILE' }) === 'INSTABILE');
  ok('D2: scQualityText mostra classe, base e "sorgente in ritardo" quando quality_source_stale',
    ctx.scQualityText({ quality_class: 'INCERTA', quality_basis: ['source_stale'], quality_source_stale: true }).includes('INCERTA') &&
    ctx.scQualityText({ quality_class: 'INCERTA', quality_basis: ['source_stale'], quality_source_stale: true }).includes('sorgente in ritardo'));
  const unc = grabFunction('scForecastUncertaintyHtml');
  vm.runInContext(unc, ctx);
  const uTxt = ctx.scForecastUncertaintyHtml({ ensemble_members: [[0, 0]], ensemble_spread_km: { '60': { along_std_km: 5.2, cross_std_km: 3.1, cross_p90_km: 8.4 }, '120': { along_std_km: 9.1, cross_std_km: 6.2, cross_p90_km: 12.3 } }, motion_quality: 'reliable' });
  ok('D3: incertezza cono 4 righe (Posizione, Spread 60/120, Velocita, Evoluzione, Intensita) + probability_calibrated=false',
    /Posizione:/.test(uTxt) && /Spread 60 min:/.test(uTxt) && /5,2 km/.test(uTxt) && /120 min:/.test(uTxt) &&
    /Velocit\u00e0: coerenza moto reliable/.test(uTxt) && /Evoluzione: estrapolazione cinematica max 2 h/.test(uTxt) &&
    /Intensit\u00e0:/.test(uTxt) && /probability_calibrated = false/.test(uTxt));
  ok('D4: riga struttura e popup celle mostrano qualita; scForecastLine dice Estrapolazione cinematica e non previsione completa',
    /scQualityText\(c\)/.test(grabFunction('scCandidateRowEl')) && /scForecastUncertaintyHtml\(c\)/.test(grabFunction('scCandidateRowEl')) &&
    /scQualityText\(t\)/.test(grabFunction('cellsPopupHtml')) &&
    /Estrapolazione cinematica ' \+ hTxt/.test(grabFunction('scForecastLine')) &&
    /non \u00e8 una previsione completa/.test(grabFunction('scForecastLine')));
}

// ------------------------------------------------------------------ E. G7 incertezza
console.log('\nE. G7 INCERTEZZA');
{
  const ncStats = grabFunction('ncProbStatsHtml');
  const ctx = { console, Math, JSON, String, Number, isFinite, isNaN, Array, Object };
  vm.createContext(ctx);
  vm.runInContext(ncStats, ctx);
  const stats = { spread_mean_mmh: 0.0001, spread_max_mmh: 0.4215,
    quantiles: { p10: { max: 0 }, p50: { max: 0.0004 }, p90: { max: 0.7615 } },
    prob: { prob_0p5: { max: 0.2 } } };
  const h = ctx.ncProbStatsHtml(stats);
  ok('E1: ncProbStatsHtml: dispersione media/max, quantili p10/p50/p90, frazione >0,5 (20%), non probabilita calibrata',
    /Dispersione fra i 20 membri: media 0,0001 mm\/h, max 0,4215 mm\/h/.test(h) &&
    /p10 0/.test(h) && /p50 0,0004/.test(h) && /p90 0,7615/.test(h) && /Frazione ensemble >0,5 mm\/h \(max\): 20%/.test(h) &&
    /Non \u00e8 una probabilit\u00e0 calibrata/.test(h) && /non disponibili/.test(ctx.ncProbStatsHtml(null)));
  ok('E2: markup #nc-prob-stats nel pannello prob + nowcastUpdateLegend lo popola con ncProbStatsHtml',
    /id="nc-prob-stats"/.test(src) && /ncProbStatsHtml\(/.test(grabFunction('nowcastUpdateLegend')));
  ok('E3: fallback legenda probabilita con palette dedicata (blu-slate, nessun verde)',
    /stops = \['rgb\(248,248,252\) 0%', 'rgb\(225,222,238\) 25%'/.test(src) &&
    /'rgb\(188,180,214\) 50%', 'rgb\(140,126,178\) 75%'/.test(src) && /'rgb\(82,63,120\) 100%'/.test(src) &&
    !/rgb\(55,195,95\)/.test(src));
  const ensFns = [grabFunction('ensFin'), grabFunction('ensStatsFrom'), grabFunction('ensTooltipText')].join('\n');
  const ctx2 = { console, Math, JSON, String, Number, isFinite, isNaN, Array, Object };
  vm.createContext(ctx2);
  vm.runInContext('var ENS_RAIN_THRESHOLD_MM = 0.1;\nfunction ensFmtLong(s){ return String(s); }\n' + ensFns, ctx2);
  const members = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((v) => ({ values: [v, v * 2] }));
  const st = ctx2.ensStatsFrom(members, 2);
  ok('E4: ensStatsFrom: p25/p75 invariati + p10/median/p90/stdev aggiunti e null-safe',
    st.p25[0] === 3 && st.p75[0] === 8 && st.p10[0] !== null && st.median[0] !== null && st.p90[0] !== null && st.stdev[0] > 0 &&
    ctx2.ensStatsFrom([], 1).median[0] === null && ctx2.ensStatsFrom([], 1).stdev[0] === null);
  const v = { chart: 'spaghetti', label: 'Temp', unit: 'C', decimals: 1, times: ['2026-12-30T12:00'], mean: [5.5],
    members, stats: st, run: null };
  const tip = ctx2.ensTooltipText(v, 0);
  ok('E5: tooltip ensemble: Mediana, P10/P90, Spread (dev. std); bars dichiara frequenza non probabilita calibrata',
    /Mediana:/.test(tip) && /P10 \/ P90:/.test(tip) && /Spread \(dev\. std fra i membri\):/.test(tip) &&
    /frequenza fra i membri/.test(grabFunction('ensTooltipText')) &&
    /frequenza fra i membri \(non probabilit\u00e0 calibrata\)/.test(grabFunction('ensDrawLegend')) &&
    /Mediana, P10\/P90 e spread/.test(grabFunction('ensDrawLegend')));
}

// ------------------------------------------------------------------ F. G8 rischi + P8 accordo + modello indici
console.log('\nF. G8 RISCHI + P8 ACCORDO + PROFILO NEVE');
{
  const rFn = grabFunction('riskDriverPhenomenon');
  const ctx = { console, Math, JSON, String, Number, isFinite, isNaN, Array, Object };
  vm.createContext(ctx);
  vm.runInContext(rFn, ctx);
  ok('F1: riskDriverPhenomenon mappa id e motivo r2 (pioggia->rain, raffiche->wind, temporale->thunderstorm, neve, nebbia, gelo, caldo)',
    ctx.riskDriverPhenomenon('risk', 'Pioggia intensa 62 mm/24h') === 'rain' &&
    ctx.riskDriverPhenomenon('risk', 'Raffiche 75 km/h') === 'wind' &&
    ctx.riskDriverPhenomenon('risk', 'Temporale attivo') === 'thunderstorm' &&
    ctx.riskDriverPhenomenon('wind', 'x') === 'wind' && ctx.riskDriverPhenomenon('rain', 'x') === 'rain' &&
    ctx.riskDriverPhenomenon('snow', 'x') === 'snow' && ctx.riskDriverPhenomenon('fog', 'x') === 'fog' &&
    ctx.riskDriverPhenomenon('cold', 'x') === 'cold' && ctx.riskDriverPhenomenon('heat', 'x') === 'heat' &&
    ctx.riskDriverPhenomenon('risk', 'Nessun rischio rilevante') === null);
  ok('F2: computeZoneRiskSummary espone driverPhenomenon; legenda pericoli "Pericolo <fenomeno>"; Rischio complessivo = sintesi di pericolo non socioeconomico; definizioni in Fonti',
    /function riskDriverPhenomenon\(driverId, reason\)/.test(src) && /driverPhenomenon: _phen/.test(src) &&
    /driverPhenomenon: null/.test(grabFunction('computeZoneRiskSummary')) &&
    /_legendTitle = 'Pericolo ' \+ String\(_hzLab \|\| ''\)\.toLowerCase\(\);/.test(src) &&
    /Rischio complessivo = sintesi di pericolo \(massimo fra i pericoli\), non rischio socioeconomico\./.test(src) &&
    /id="risk-definitions-section"/.test(src) && /<b>Pericolo<\/b>/.test(src) && /<b>Rischio complessivo<\/b>/.test(src) &&
    /<b>Esposizione<\/b> e <b>vulnerabilit&agrave;<\/b>/.test(src) && /<b>Fenomeno dominante<\/b>/.test(src) &&
    /FENOMENO DOMINANTE:/.test(src));
  ok('F3: riskIndiciFromHourly usa il modello dello store in computeDayMaxForStore (non piu best_match fisso)',
    /riskIndiciFromHourly\(hourly, _ixNC, \(store\.model \|\| 'best_match'\), elev\)/.test(src) &&
    /riskIndiciFromHourly\(hourly, ix, \(store\.model \|\| 'best_match'\), elev\)/.test(src) &&
    /riskIndiciFromHourly\(hourly, repIdx, \(store\.model \|\| 'best_match'\), elev\)/.test(src));
  const ma = grabBlock('//#pure# BEGIN modelAgreement', '//#pure# END modelAgreement');
  const ctx2 = { console, Math, JSON, String, Number, isFinite, isNaN, Array, Object };
  vm.createContext(ctx2);
  vm.runInContext(ma, ctx2);
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs', 'MODEL_COMPARISON.json'), 'utf8'));
  const txt = ctx2.modelAgreementHtml(doc);
  ok('F4: modelAgreementHtml: accordo weathercode 33,23% (7321/22032) orario e 20,15% (185/918) giornaliero, "accordo misurato"',
    /33,23% \(7321\/22032\)/.test(txt) && /20,15% \(185\/918\)/.test(txt) && /accordo misurato, non un/.test(txt) &&
    ctx2.modelAgreementHtml({}) === '');
  ok('F5: markup #model-compare-agreement + renderModelComparison chiama modelCompareAgreementLoad; URL data/latest/model_comparison.json',
    /id="model-compare-agreement"/.test(src) && /modelCompareAgreementLoad\(\)/.test(grabFunction('renderModelComparison')) &&
    /var MODEL_COMPARE_AGREEMENT_URL = 'data\/latest\/model_comparison\.json';/.test(src));
  const snowBlock = grabBlock('//#pure# BEGIN snowPhase', '//#pure# END snowPhase');
  const ctx3 = { console, Math, JSON, String, Number, isFinite, isNaN, Array, Object };
  vm.createContext(ctx3);
  vm.runInContext(snowBlock, ctx3);
  const hourly = { precipitation: [2], snowfall_water_equivalent: [1.2], temperature_2m: [0.5], relative_humidity_2m: [92],
    dew_point_2m: [-0.5], temperature_850hPa: [-2], relative_humidity_850hPa: [90], dew_point_850hPa: [-3],
    geopotential_height_850hPa: [1480], temperature_700hPa: [-8], relative_humidity_700hPa: [80], dew_point_700hPa: [-10],
    geopotential_height_700hPa: [3020], temperature_500hPa: [-22], relative_humidity_500hPa: [60], dew_point_500hPa: [-28],
    geopotential_height_500hPa: [5580], freezing_level_height: [1400] };
  const res = ctx3.snowPhaseForHour(hourly, 0, 200);
  const svg = ctx3.snowProfileSvg(res);
  const html = ctx3.snowPhaseHtml(res, 14);
  ok('F6: profilo neve completo: zero_c_m dal profilo, fl_model_m dal modello, SVG T/Tw + strato caldo, html con zero termico e svg',
    typeof res.zero_c_m === 'number' && res.fl_model_m === 1400 &&
    /<svg class="sp-svg"/.test(svg) && /polyline fill="none" stroke="#fbbf24"/.test(svg) &&
    /stroke="#a78bfa"/.test(svg) && /stroke="#7dd3fc"/.test(svg) &&
    /zero termico dal profilo: \d+ m/.test(html) && /freezing_level_height modello: 1400 m/.test(html) && /<svg class="sp-svg"/.test(html));
}

console.log(`\nTOTAL ${checks} checks, ${failures} failures`);
if (failures) process.exit(1);
process.exit(0);
