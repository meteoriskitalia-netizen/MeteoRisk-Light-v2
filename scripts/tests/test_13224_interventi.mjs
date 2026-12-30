#!/usr/bin/env node
// TEST 1.3.2.32 (BUILD 295) - QUATTRO INTERVENTI CLIENT.
//   A) #product-select fermo: CSS toolbar in colonna, riga prodotto prima riga a piena
//      larghezza, toggle contestuali e controlli radar sotto; status con ellipsis + title;
//   B) rimosso div#italia-synth-disclaimer (markup, CSS, runtime, stringa);
//   C) C2 soglie: pioggia 1h L4 50, finestra 12h 20/45/80/110, neve >1200 m 10/30/50/70,
//      grandine fuori da Rischio complessivo/fill (resta badge + metrica risk_hail),
//      nota legenda "Verde != nessuna allerta ufficiale";
//   D) P-F riga fasce orarie nazionali (mattina 06-12, pomeriggio 12-18, sera 18-24,
//      notte 00-06) sotto l'header, fuori dal cap 200, con n.d. se mancano dati orari;
//   E) release attiva 1.3.2.32 BUILD 295.
'use strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const APP_FILE = path.basename(HTML);
const APP_VER = APP_FILE.replace(/^mri-light-/, '').replace(/\.html$/, '');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${!cond && detail ? ' -- ' + String(detail).slice(0, 500) : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) { if (!cond) { console.error('FATAL: ' + label); process.exit(1); } }
function eq(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

function skipString(s, k, quote) {
  let esc = false;
  for (let i = k + 1; i < s.length; i++) {
    const ch = s[i];
    if (esc) { esc = false; continue; }
    if (ch === '\\') { esc = true; continue; }
    if (ch === quote) return i;
  }
  return s.length - 1;
}
function extractFunc(s, name) {
  let start = s.indexOf('function ' + name + '(');
  if (start < 0) {
    const m = new RegExp('function\\s+' + name + '\\s*\\(').exec(s);
    if (!m) throw new Error('function not found: ' + name);
    start = m.index;
  }
  const i = s.indexOf('{', start);
  let depth = 0, line = false, block = false;
  for (let k = i; k < s.length; k++) {
    const ch = s[k], nx = s[k + 1];
    if (line) { if (ch === '\n') line = false; continue; }
    if (block) { if (ch === '*' && nx === '/') { block = false; k++; } continue; }
    if (ch === '/' && nx === '/') { line = true; k++; continue; }
    if (ch === '/' && nx === '*') { block = true; k++; continue; }
    if (ch === '"' || ch === "'" || ch === '`') { k = skipString(s, k, ch); continue; }
    if (ch === '{') depth++;
    else if (ch === '}') { depth--; if (depth === 0) return s.slice(start, k + 1); }
  }
  throw new Error('function not closed: ' + name);
}
function extractVar(s, name) {
  const re = new RegExp('^[ \\t]*var\\s+' + name + '\\s*=', 'm');
  const m = re.exec(s);
  if (!m) throw new Error('var not found: ' + name);
  const start = m.index, i = s.indexOf('=', start);
  let depth = 0, line = false, block = false;
  for (let k = i; k < s.length; k++) {
    const ch = s[k], nx = s[k + 1];
    if (line) { if (ch === '\n') line = false; continue; }
    if (block) { if (ch === '*' && nx === '/') { block = false; k++; } continue; }
    if (ch === '/' && nx === '/') { line = true; k++; continue; }
    if (ch === '/' && nx === '*') { block = true; k++; continue; }
    if (ch === '"' || ch === "'" || ch === '`') { k = skipString(s, k, ch); continue; }
    if (ch === '{' || ch === '(' || ch === '[') depth++;
    else if (ch === '}' || ch === ')' || ch === ']') depth--;
    else if (ch === ';' && depth === 0) return s.slice(start, k + 1);
  }
  throw new Error('var not closed: ' + name);
}
function activeSource() {
  const lines = src.split('\n');
  let cs = -1, ce = -1;
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].includes('const APP_CHANGELOG = [')) { cs = i; continue; }
    if (cs >= 0 && /^\s*\];\s*$/.test(lines[i])) { ce = i; break; }
  }
  failFast('blocco APP_CHANGELOG non delimitato', cs >= 0 && ce > cs);
  return lines.slice(0, cs).concat(lines.slice(ce + 1)).join('\n');
}
const ACTIVE = activeSource();

// ===========================================================================
// A. #product-select fermo (CSS + JS)
// ===========================================================================
console.log('A. #product-select FERMO');
{
  const sm = src.match(/<style id="ui-fix-1-3-2-24">([\s\S]*?)<\/style>/);
  ok('A1: blocco <style id="ui-fix-1-3-2-24"> presente con CSS toolbar', !!sm);
  const css = sm ? sm[1] : '';
  ok('A2: .toolbar in colonna (flex-direction:column; align-items:stretch; justify-content:flex-start; flex-wrap:nowrap)',
    /\.toolbar\s*\{[^}]*flex-direction:\s*column[^}]*align-items:\s*stretch[^}]*justify-content:\s*flex-start[^}]*flex-wrap:\s*nowrap/.test(css));
  ok('A3: #product-select-row order:0, flex:0 0 auto, width:100%, max-width:1200px, justify-content:flex-start; label/select flex:0 0 auto',
    /#product-select-row\s*\{[^}]*order:\s*0[^}]*flex:\s*0 0 auto[^}]*width:\s*100%[^}]*max-width:\s*1200px[^}]*justify-content:\s*flex-start/.test(css) &&
    /#product-select-row\s*>\s*label,\s*#product-select\s*\{[^}]*flex:\s*0 0 auto/.test(css));
  ok('A4: #standalone-toggles-row order:10 width:100%; .toolbar > .map-toolbar-scroll order:20 width:100% (scroll interno preservato dall\'inline)',
    /#standalone-toggles-row\s*\{[^}]*order:\s*10[^}]*width:\s*100%/.test(css) &&
    /\.toolbar\s*>\s*\.map-toolbar-scroll\s*\{[^}]*order:\s*20[^}]*width:\s*100%/.test(css));
  ok('A5: #product-status desktop (min-width:768px) flex:0 1 auto order:5 ellipsis nowrap; mobile (max-width:767px) flex:1 0 100% order:99',
    /@media\s*\(min-width:\s*768px\)\s*\{\s*#product-status\s*\{[^}]*flex:\s*0 1 auto[^}]*order:\s*5[^}]*white-space:\s*nowrap[^}]*text-overflow:\s*ellipsis/.test(css) &&
    /@media\s*\(max-width:\s*767px\)\s*\{\s*#product-status\s*\{[^}]*flex:\s*1 0 100%[^}]*order:\s*99[^}]*white-space:\s*normal/.test(css));
  const sps = extractFunc(ACTIVE, 'setProductStatus');
  ok('A6: setProductStatus imposta anche title (testo completo leggibile se troncato)',
    /s\.title = txt \|\| '';/.test(sps));
  const ctxS = { document: { getElementById: () => ctxS.__el } };
  ctxS.__el = { textContent: '', title: '' };
  vm.runInNewContext(sps, ctxS);
  ctxS.setProductStatus('Radar Player attivato.');
  ok('A7: setProductStatus runtime: textContent e title valorizzati; input vuoto -> stringa vuota',
    ctxS.__el.textContent === 'Radar Player attivato.' && ctxS.__el.title === 'Radar Player attivato.' &&
    (ctxS.setProductStatus(null), ctxS.__el.textContent === '' && ctxS.__el.title === ''));
}

// ===========================================================================
// B. Rimosso div#italia-synth-disclaimer
// ===========================================================================
console.log('\nB. RIMOZIONE #italia-synth-disclaimer');
{
  ok('B1: nessun riferimento a italia-synth-disclaimer / is-disclaimer / nonWeightedNote nel codice attivo',
    !/italia-synth-disclaimer/.test(ACTIVE) && !/is-disclaimer/.test(ACTIVE) && !/nonWeightedNote/.test(ACTIVE));
  ok('B2: stringa "Aree amministrative (regioni), non meteo-climatiche" assente dal codice attivo (title incluso)',
    !/Aree amministrative \(regioni\), non meteo-climatiche/.test(ACTIVE) && !/non meteo-climatiche e non pesate/.test(ACTIVE));
  ok('B3: il blocco Aree resta integro: #italia-synth con title metodologico, badge, colonne #italia-synth-cols e classi nel title',
    /id="italia-synth"/.test(ACTIVE) && /6 macro-aree amministrative \(non pesate\)/.test(ACTIVE) &&
    /id="italia-synth-badge"/.test(ACTIVE) && /id="italia-synth-cols"/.test(ACTIVE) &&
    /Classi pioggia 24 h del bollettino \(scelta ingegneristica, non calibrata\)/.test(ACTIVE) &&
    /estremi su tutti i punti dell&rsquo;area \(non del punto selezionato nella scheda 7 giorni\)/.test(ACTIVE));
  const ris = (ACTIVE.match(/function renderItaliaSynthesis\(\)[\s\S]*?\n    \}/) || [''])[0];
  ok('B4: renderItaliaSynthesis non popola piu\' disclaimer (nessun ramo disc) e renderizza ancora le colonne',
    ris.length > 100 && !/italia-synth-disclaimer/.test(ris) && /cols\.innerHTML = html/.test(ris) && /italiaSynthesis\.days/.test(ris));
}

// ===========================================================================
// C. C2 soglie (pioggia 1h/12h, neve >1200, grandine fuori fill, legenda)
// ===========================================================================
console.log('\nC. C2 SOGLIE');
{
  const snowMarker = src.indexOf('/* SNOW_ICE_BADGE');
  failFast('blocco SNOW_ICE_BADGE non trovato', snowMarker >= 0);
  const sTag = src.lastIndexOf('<script', snowMarker);
  const snowBlock = src.slice(src.indexOf('>', sTag) + 1, src.indexOf('</script>', snowMarker));
  const ctx = { console };
  ctx.globalThis = ctx; ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(snowBlock, ctx, { filename: 'snow_block.js' });
  const R = ctx.RISK_LEVEL_THRESHOLDS, SB = ctx.SnowIceBadge;
  ok('C1: tabella unica: rainHourly [10,25,40,50], rain12h [20,45,80,110], snowByBand low/high/veryhigh [10,30,50,70], split 800/1200',
    eq(R.rainDaily, [20, 50, 90, 130]) && eq(R.rainHourly, [10, 25, 40, 50]) && eq(R.rain12h, [20, 45, 80, 110]) &&
    eq(R.snowByBand.low, [2, 5, 15, 30]) && eq(R.snowByBand.high, [5, 15, 30, 50]) &&
    eq(R.snowByBand.veryhigh, [10, 30, 50, 70]) && R.snowBandSplitM === 800 && R.snowBandSplitHighM === 1200,
    JSON.stringify(R.snowByBand));
  const arr24 = (v) => Array(24).fill(v);
  const mkZone = (swe, elev) => {
    const p = arr24(0); p[5] = swe; const s = arr24(0); s[5] = swe;
    return { temperature_2m: arr24(-1), precipitation: p, snowfall_water_equivalent: s,
      dew_point_2m: arr24(-40), weathercode: arr24(3), temperature_2m_max: -0.5, temperature_2m_min: -2, elevation_m: elev };
  };
  const lvOf = (swe, elev) => {
    const r = SB.computeZoneBadge(mkZone(swe, elev), {});
    const b = (r.badges || []).find((x) => x.id === 'snow');
    return b ? b.level : 0;
  };
  ok('C2: neve >1200 m: 10/30/50/70 -> L1/L2/L3/L4; 9.9 -> 0; 29.9 -> L1; a 1200 m resta fascia 800-1200 (30 -> L3)',
    lvOf(10, 1500) === 1 && lvOf(30, 1500) === 2 && lvOf(50, 1500) === 3 && lvOf(70, 1500) === 4 &&
    lvOf(9.9, 1500) === 0 && lvOf(29.9, 1500) === 1 && lvOf(30, 1200) === 3 && lvOf(15, 1000) === 2);
  // funzioni pure pioggia/12h
  const rctx = { RISK_LEVEL_THRESHOLDS: R, currentDay: 0, currentHour: 'all' };
  vm.runInNewContext([
    'riskThresholds', 'riskLevelRainValue', 'riskLevelRain12hValue', 'riskRain12hAt', 'riskRain12hForStore',
    'riskLevelRainForAgg', 'riskRainReason', 'riskRainReasonForAgg', 'riskLevelWindValue', 'riskWindThresholdsFor',
    'riskLevelRainBadge', 'riskLevelWindBadge', 'riskLevelR2', 'riskWindReason', 'riskR2Reason'
  ].map((n) => extractFunc(ACTIVE, n)).join('\n'), rctx);
  ok('C3: pioggia 1h L4 a 50 (50->L3, 50.1->L4); 12h 20/45/80/110 (45.1->L2, 80.1->L3, 110.1->L4)',
    rctx.riskLevelRainValue(50, true) === 3 && rctx.riskLevelRainValue(50.1, true) === 4 &&
    rctx.riskLevelRain12hValue(45) === 1 && rctx.riskLevelRain12hValue(45.1) === 2 &&
    rctx.riskLevelRain12hValue(80.1) === 3 && rctx.riskLevelRain12hValue(110.1) === 4);
  const st12 = { hourly: { precipitation: [0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 0, 0, 0, 0] } };
  ok('C4: finestra 12h massima scorrevole nel giorno = 120 (ore 8-19), 12h terminanti all\'ora 18 = 110; dati null -> null; ore <12 in testa -> null',
    rctx.riskRain12hForStore(st12, 0, 'all') === 120 && rctx.riskRain12hForStore(st12, 0, 19) === 120 &&
    rctx.riskRain12hForStore(st12, 0, 18) === 110 &&
    rctx.riskRain12hForStore(st12, 0, 7) === null &&
    rctx.riskRain12hForStore({ hourly: { precipitation: arr24(null) } }, 0, 'all') === null);
  ok('C5: pioggia combinata: 5 mm/24h + 50 mm/12h -> L2; 5 + 111 -> L4; motivo "pioggia oltre 45 mm/12h"; riskLevelR2 coerente',
    rctx.riskLevelRainForAgg({ rain: 5, rain12h: 50 }, false) === 2 &&
    rctx.riskLevelRainForAgg({ rain: 5, rain12h: 111 }, false) === 4 &&
    rctx.riskLevelRainForAgg({ rain: 130.1, rain12h: null }, false) === 4 &&
    rctx.riskRainReasonForAgg({ rain: 5, rain12h: 50 }, 2, false) === 'pioggia oltre 45 mm/12h' &&
    rctx.riskLevelR2({ rain: 5, rain12h: 80.1 }) === 3 &&
    rctx.riskLevelRainBadge({ rain: 5, rain12h: 111 }) === 4);
  // grandine fuori fill
  const zctx = {
    R2_COVERED_RISK_IDS: { rain: 1, wind: 1 },
    RISK_LEVEL_THRESHOLDS: { fillMinLevel: 2 },
    isSviluppoActive: false, currentHour: 'all',
    riskLevelR2() { return 0; }, riskR2Reason() { return 'r2'; },
    mergeComponentLists(a, b) { return (a || []).concat(b || []); },
    computeRisksForAgg(agg) { return agg.__risks || []; },
    riskComponentLabel(r) { return r.id; },
  };
  vm.runInNewContext('function riskThresholds(){ return RISK_LEVEL_THRESHOLDS; }\nfunction riskAggElevation(){ return null; }\n' +
    extractFunc(ACTIVE, 'zoneRiskComponents') + '\n' + extractFunc(ACTIVE, 'mergeComponentLists'), zctx);
  const zc = zctx.zoneRiskComponents({ __risks: [{ id: 'hail', level: 3 }, { id: 'fog', level: 2 }, { id: 'rain', level: 2 }, { id: 'snow_possible', level: 1 }, { id: 'supercell', level: 3 }] });
  ok('C6: zoneRiskComponents esclude hail (resta solo fog; rain coperto da R2; snow_possible e supercell OFF esclusi)',
    eq(zc.map((c) => c.id), ['fog']));
  ok('C7: computeRisksForAgg continua a emettere il rischio hail (badge/lista) e la metrica risk_hail usa RISK_HAZARD_METRICS',
    /risks\.push\(\{ id: 'hail', level: hlvl \}\)/.test(ACTIVE) &&
    /risk_hail:\s*\{ ids: \['hail'\], label: 'Grandine' \}/.test(ACTIVE) &&
    /if \(r\.id === 'hail'\) continue;/.test(ACTIVE));
  ok('C8: legenda/note coerenti: "Verde \\u2260 nessuna allerta ufficiale", pioggia 12h, neve terza fascia, grandine non entra nel Rischio complessivo',
    /Verde \\u2260 nessuna allerta ufficiale/.test(ACTIVE) &&
    /_RTl\.rain12h\.join\('\/'\)/.test(ACTIVE) && /_RTl\.snowByBand\.veryhigh\.join\('\/'\)/.test(ACTIVE) &&
    /la grandine resta badge\/indicatore \(e metrica dedicata\) ma non entra nel Rischio complessivo/.test(ACTIVE) &&
    /12 h >' \+ j\(R\.rain12h\)/.test(ACTIVE) &&
    /alta montagna >1200 m ' \+ j\(R\.snowByBand\.veryhigh\)/.test(ACTIVE));
}

// ===========================================================================
// D. P-F riga fasce orarie nazionali
// ===========================================================================
console.log('\nD. P-F RIGA FASCE');
{
  ok('D1: markup: span#fc-summary-bands separato DOPO #fc-summary-text; CSS .fc-summary-bands e summary flex-wrap',
    /<span class="fc-summary-text" id="fc-summary-text">[\s\S]{0,80}<span class="fc-summary-bands" id="fc-summary-bands"><\/span>/.test(src) &&
    /\.fc-summary-bands\s*\{[^}]*flex:\s*1 0 100%/.test(src) && /\.forecast-details\s*>\s*summary\s*\{[^}]*flex-wrap:\s*wrap/.test(src));
  const fcu = extractFunc(ACTIVE, 'fcUpdateSummary');
  ok('D2: fcUpdateSummary scrive la frase in #fc-summary-text (cap 200 invariato in italiaSynthesisSentence) e le fasce in #fc-summary-bands',
    /getElementById\('fc-summary-bands'\)/.test(fcu) && /bandsEl\.textContent = bandsTxt/.test(fcu) &&
    /italiaSynthesisSentence\(dd, true\)/.test(fcu) && /var budget = 200 - italiaSynthesisHeaderPrefix\(dd\)\.length/.test(ACTIVE));
  const bis = extractFunc(ACTIVE, 'buildItaliaSynthesis');
  ok('D3: buildItaliaSynthesis marca hasHourly e continua ad accumulare st.bands per fascia (nessun nuovo accumulo)',
    /hasHourly: false/.test(bis) && /st\.hasHourly = true;/.test(bis) && /st\.bands\[band\] \+= areaHour\[q\]/.test(bis));
  const bctx = { ITALIA_AREA_RULES: { bandRainMm: 1 } };
  vm.runInNewContext(extractVar(ACTIVE, 'ITALIA_BAND_DEFS') + '\n' + [
    'italiaAreaShortName', 'italiaAreaList', 'italiaSynthesisBandAreas', 'italiaSynthesisBandsText'
  ].map((n) => extractFunc(ACTIVE, n)).join('\n'), bctx);
  const mkArea = (name, bands, hasHourly = true) => ({ name, bands, hasHourly });
  const dd = { areas: [
    mkArea('Nord', [0, 5, 0, 0]),
    mkArea('Centro Tirreno', [0, 3, 10, 0]),
    mkArea('Sud', [0, 0, 0, 0])
  ] };
  const txt = bctx.italiaSynthesisBandsText(dd);
  ok('D4: riga fasce ordine mattina 06-12, pomeriggio 12-18, sera 18-24, notte 00-06; aree ordinate per somma decrescente; etichette brevi; asciutto dove nulla',
    txt === 'Fasce: mattina 06\u201312 pioggia su Nord e C. Tirreno \u00b7 pomeriggio 12\u201318 pioggia su C. Tirreno \u00b7 sera 18\u201324 asciutto \u00b7 notte 00\u201306 asciutto.',
    txt);
  const ddAllWet = { areas: names3([1, 2, 3, 4]) };
  ok('D5: tutte le aree con pioggia nella fascia -> "pioggia ovunque"',
    /mattina 06\u201312 pioggia ovunque/.test(bctx.italiaSynthesisBandsText(ddAllWet)),
    bctx.italiaSynthesisBandsText(ddAllWet));
  const ddThr = { areas: [mkArea('Nord', [0, 0.99, 1.0, 0]), mkArea('Sud', [0, 0, 0, 0])] };
  ok('D6: soglia dichiarata 1 mm di somma oraria nella fascia: 0.99 escluso, 1.0 incluso',
    bctx.italiaSynthesisBandsText(ddThr) === 'Fasce: mattina 06\u201312 asciutto \u00b7 pomeriggio 12\u201318 pioggia su Nord \u00b7 sera 18\u201324 asciutto \u00b7 notte 00\u201306 asciutto.',
    bctx.italiaSynthesisBandsText(ddThr));
  const ddNoData = { areas: [mkArea('Nord', [0, 0, 0, 0], false), mkArea('Sud', [0, 0, 0, 0], false)] };
  ok('D7: dati orari mancanti in tutte le aree -> n.d. dichiarato in tutte e 4 le fasce',
    bctx.italiaSynthesisBandsText(ddNoData) === 'Fasce: mattina 06\u201312 n.d. \u00b7 pomeriggio 12\u201318 n.d. \u00b7 sera 18\u201324 n.d. \u00b7 notte 00\u201306 n.d.',
    bctx.italiaSynthesisBandsText(ddNoData));
  ok('D8: dd senza aree -> stringa vuota (nessuna riga fasce inventata)',
    bctx.italiaSynthesisBandsText(null) === '' && bctx.italiaSynthesisBandsText({ areas: [] }) === '');
  const ddNoBand = { areas: [mkArea('Nord', [0, 0, 0, 0], true), mkArea('Sud', null, true)] };
  ok('D9: area con hasHourly ma bands assenti -> trattata come 0 (asciutto), nessun crash',
    /mattina 06\u201312 asciutto/.test(bctx.italiaSynthesisBandsText(ddNoBand)));
  function names3(b) {
    return ['Nord', 'Centro Tirreno', 'Centro Adriatico', 'Sud', 'Sicilia', 'Sardegna'].map((n) => mkArea(n, b));
  }
}

// ===========================================================================
// E. Release 1.3.2.32 BUILD 295
// ===========================================================================
console.log('\nE. RELEASE 1.3.2.32 (BUILD 295)');
{
  ok('E1: versione attiva 1.3.2.32 BUILD 295 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.32' && APP_FILE === 'mri-light-1.3.2.32.html' &&
    src.includes("const APP_VERSION = '1.3.2.32';") &&
    /^VERSION=1\.3\.2\.32\nBUILD=295\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.32\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.32\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=295\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.32 BUILD=295/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.32', date: '2026-12-30', changes: \[/.test(src) &&
    /1\.3\.2\.32, BUILD 295/.test(src));
  ok('E2: sw.js CACHE_NAME = mri-1.3.2.32; mri-light-1.3.2.31.html rimosso; 1.3.2.32 presente; storico 1.3.2.31 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.32';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.31.html')) &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.32.html')) &&
    /VERSION=1\.3\.2\.31\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=294/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.31', date: '2026-12-30', changes: \[/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
