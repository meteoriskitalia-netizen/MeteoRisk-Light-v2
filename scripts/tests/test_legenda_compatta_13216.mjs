#!/usr/bin/env node
// TEST 1.3.2.17 (BUILD 280) - LEGENDA COMPATTA (#legend-container).
// Verifica: una sola scala di chip per metrica, etichette brevi, L1 nel Rischio
// complessivo solo in nota, note lunghe dentro <details> "?" (chiuso di default),
// elementi dev solo con Sviluppo ON, aria/role, DPC cleanup, nessun testuale
// residuo delle vecchie note fisse.
'use strict';

import fs from 'node:fs';
import vm from 'node:vm';
import { appPath, appVersion } from './_app_path.mjs';

const src = fs.readFileSync(appPath(), 'utf8');
const APP_VER = appVersion();
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${!cond && detail ? ' -- ' + String(detail).slice(0, 700) : ''}`);
  if (!cond) failures++;
}
function failFast(msg, cond) { if (!cond) { console.error('FATAL: ' + msg); process.exit(1); } }

function skipString(s, k, q) {
  let esc = false;
  for (let i = k + 1; i < s.length; i++) {
    const c = s[i];
    if (esc) { esc = false; continue; }
    if (c === '\\') { esc = true; continue; }
    if (c === q) return i;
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
  const open = s.indexOf('{', start);
  let depth = 0, inLine = false, inBlock = false;
  for (let k = open; k < s.length; k++) {
    const c = s[k], n = s[k + 1];
    if (inLine) { if (c === '\n') inLine = false; continue; }
    if (inBlock) { if (c === '*' && n === '/') { inBlock = false; k++; } continue; }
    if (c === '/' && n === '/') { inLine = true; k++; continue; }
    if (c === '/' && n === '*') { inBlock = true; k++; continue; }
    if (c === '"' || c === "'" || c === '`') { k = skipString(s, k, c); continue; }
    if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) return s.slice(start, k + 1); }
  }
  throw new Error('function not closed: ' + name);
}
function extractVar(s, name) {
  const m = new RegExp('^[ \\t]*var\\s+' + name + '\\s*=', 'm').exec(s);
  if (!m) throw new Error('var not found: ' + name);
  let depth = 0, inLine = false, inBlock = false;
  for (let k = s.indexOf('=', m.index); k < s.length; k++) {
    const c = s[k], n = s[k + 1];
    if (inLine) { if (c === '\n') inLine = false; continue; }
    if (inBlock) { if (c === '*' && n === '/') { inBlock = false; k++; } continue; }
    if (c === '/' && n === '/') { inLine = true; k++; continue; }
    if (c === '/' && n === '*') { inBlock = true; k++; continue; }
    if (c === '"' || c === "'" || c === '`') { k = skipString(s, k, c); continue; }
    if (c === '{' || c === '(' || c === '[') depth++;
    else if (c === '}' || c === ')' || c === ']') depth--;
    else if (c === ';' && depth === 0) return s.slice(m.index, k + 1);
  }
  throw new Error('var not closed: ' + name);
}

// ===========================================================================
// A. STATICO: versione, CSS, wiring
// ===========================================================================
console.log('A. STATICO');
ok('A1: versione 1.3.2.41 (BUILD 304)', APP_VER === '1.3.2.41' && src.includes("const APP_VERSION = '1.3.2.41';"), APP_VER);
const style = src.slice(src.indexOf('<style'), src.indexOf('</style>'));
ok('A2: CSS legenda compatta: blocco dedicato, chip inline-flex nowrap, summary ? in alto a destra, body con overflow-wrap:anywhere',
  /\.legend\.legend-compact-mode\s*\{[^}]*display:\s*block/.test(style) &&
  /\.legend-chip\s*\{[^}]*display:\s*inline-flex[^}]*white-space:\s*nowrap/.test(style) &&
  /\.legend-help\s*>\s*summary\s*\{[^}]*position:\s*absolute;\s*top:\s*0;\s*right:\s*0/.test(style) &&
  /\.legend-help-body\s*\{[^}]*overflow-wrap:\s*anywhere/.test(style) &&
  /\.legend-sr\s*\{[^}]*clip:\s*rect\(0,\s*0,\s*0,\s*0\)/.test(style));
ok('A3: mobile <=767px: la scala compatta resta allineata a sinistra (flex-start), nessuna larghezza fissa sui chip',
  /\.legend\.legend-compact-mode\s+\.legend-scale\s*\{\s*justify-content:\s*flex-start/.test(src) &&
  !/\.legend-chip\s*\{[^}]*width:\s*\d+px/.test(style));
const renderFn = extractFunc(src, 'renderLegend');
ok('A4: renderLegend costruisce chip + <details class="legend-help"> con summary "?" e NON usa piu insertAdjacentHTML per le note',
  /class="legend-chip"/.test(renderFn) && /<details class="legend-help"><summary aria-label="Dettagli e soglie della legenda" title="Dettagli e soglie">\?<\/summary>/.test(renderFn) &&
  /role="list"/.test(renderFn) && /aria-describedby/.test(renderFn) && !/insertAdjacentHTML/.test(renderFn));
ok('A5: renderDpcLegend rimuove classe compatta e attributi aria (contenitore condiviso pulito)',
  /function renderDpcLegend\(\)[\s\S]{0,500}classList\.remove\('legend-compact-mode'\)[\s\S]{0,300}removeAttribute\('aria-describedby'\)/.test(src));
const helperFn = extractFunc(src, 'riskHazardLegendItems');
ok('A6: riskHazardLegendItems: etichette brevi (Nessuno / L1 Debole / L2 Moderato / L3 Forte / L4 Estremo), L5 Mesociclone solo dev+supercell',
  /Nessuno/.test(helperFn) && /L1 Debole/.test(helperFn) && /L2 Moderato/.test(helperFn) && /L3 Forte/.test(helperFn) && /L4 Estremo/.test(helperFn) &&
  /if \(dev && metric === 'risk_supercell'\) items\.push\(\['#a855f7', 'L5 Mesociclone'\]\)/.test(helperFn) && !/L1 Attenzione|L0 Nessuno|L1 Lieve/.test(helperFn));

// ===========================================================================
// B. RUNTIME in VM: renderLegend reale + helper reali
// ===========================================================================
console.log('\nB. RUNTIME renderLegend (VM)');
const snowMarker = src.indexOf('/* SNOW_ICE_BADGE');
failFast('blocco SNOW_ICE_BADGE non trovato', snowMarker >= 0);
const sTag = src.lastIndexOf('<script', snowMarker);
const snowBlock = src.slice(src.indexOf('>', sTag) + 1, src.indexOf('</script>', snowMarker));
const mainStartTag = src.indexOf('<script>', src.indexOf('</script>', snowMarker));
const mainBodyStart = src.indexOf('>', mainStartTag) + 1;
const mainSrc = src.slice(mainBodyStart, src.indexOf('</script>', mainBodyStart));
const ctx = { console: { log() {}, warn() {}, error() {}, info() {} }, setTimeout: () => 0, clearTimeout: () => {} };
ctx.globalThis = ctx; ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(snowBlock, ctx, { filename: 'snow_block.js' });
ctx.currentMetric = 'risk';
ctx.isSviluppoActive = false;
ctx.snowMapActive = false;
ctx.convCategory = '';
ctx.hailLevel = 'prob';
ctx.dpcAlertMode = 'off';
ctx.radarEmbedActive = false;
ctx.hydroRiskSuspended = false;
ctx.isRiskProductActive = function() { return true; };
let legendEl = null;
ctx.document = { getElementById(id) { return id === 'legend-container' ? legendEl : null; } };
for (const v of ['FOG_BAND_COLORS', 'RISK_HAZARD_METRICS']) {
  try { vm.runInContext(extractVar(mainSrc, v), ctx, { filename: 'var_' + v + '.js' }); }
  catch (e) { failFast('var ' + v + ': ' + e.message, false); }
}
for (const f of ['escapeHtml', 'riskThresholds', 'isRiskHazardMetric', 'riskHazardLabel', 'riskHazardLegendItems', 'riskHazardThresholdNote', 'renderLegend', 'renderDpcLegend']) {
  try { vm.runInContext(extractFunc(mainSrc, f), ctx, { filename: 'fn_' + f + '.js' }); }
  catch (e) { failFast('fn ' + f + ': ' + e.message, false); }
}
function makeEl() {
  const attrs = new Map(); const classes = new Set(['legend']);
  return {
    style: { display: '' }, innerHTML: '',
    classList: { add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains(c) { return classes.has(c); }, list() { return [...classes]; } },
    setAttribute(k, v) { attrs.set(k, String(v)); }, getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    removeAttribute(k) { attrs.delete(k); }, attrs() { return Object.fromEntries(attrs); }
  };
}
function decodeEntities(t) {
  return t.replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&ge;/g, '\u2265').replace(/&le;/g, '\u2264')
    .replace(/&amp;/g, '&').replace(/&agrave;/g, '\u00e0').replace(/&deg;/g, '\u00b0').replace(/&rarr;/g, '\u2192')
    .replace(/&#39;/g, "'").replace(/&quot;/g, '"');
}
function render(metric, dev) {
  legendEl = makeEl();
  ctx.currentMetric = metric;
  ctx.isSviluppoActive = !!dev;
  ctx.hydroRiskSuspended = false;
  ctx.renderLegend();
  const html = legendEl.innerHTML;
  const chips = [...html.matchAll(/class="legend-chip"[^>]*>.*?aria-hidden="true"><\/span>([^<]*)<\/span>/g)].map((m) => decodeEntities(m[1]));
  const dm = html.match(/<details class="legend-help"><summary[^>]*>\?<\/summary><div class="legend-help-body">([\s\S]*?)<\/div><\/details>/);
  const detailsText = dm ? decodeEntities(dm[1].replace(/<\/?p>/g, ' ').replace(/<\/?b>/g, ' ').replace(/\s+/g, ' ').trim()) : '';
  const outsideDetails = decodeEntities(html.replace(/<details class="legend-help">[\s\S]*?<\/details>/, '').replace(/<span id="legend-desc" class="legend-sr">[\s\S]*?<\/span>/, '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
  return { el: legendEl, html, chips, detailsCount: (html.match(/<details/g) || []).length, detailsText, outsideDetails, attrs: legendEl.attrs(), classes: legendEl.classList.list() };
}

const rRiskOff = render('risk', false);
ok('B1: Rischio complessivo OFF: chip Nessuno / L1 Debole / L2 Moderato / L3 Forte / L4 Estremo (L1 incluso nella scala), niente L5/Mesociclone/nota Sviluppo',
  JSON.stringify(rRiskOff.chips) === JSON.stringify(['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo']) &&
  /#a3e635/.test(rRiskOff.html) && !/Mesociclone|L5|In Sviluppo/.test(rRiskOff.html) && rRiskOff.outsideDetails === 'Nessuno L1 Debole L2 Moderato L3 Forte L4 Estremo',
  JSON.stringify(rRiskOff.chips) + ' | ' + rRiskOff.outsideDetails);
ok('B2: Rischio complessivo: 1 solo <details> chiuso (senza attributo open) e TUTTE le note lunghe/soglie dentro il body; niente note fisse visibili',
  rRiskOff.detailsCount === 1 && !/<details[^>]*\bopen\b/.test(rRiskOff.html) &&
  /L1 \(Debole\) resta solo nel badge\/lista/.test(rRiskOff.detailsText) &&
  /Nebbia \(1\.3\.2\.41\): L1 Debole <1000 m.*L2 Moderato <200 m.*L3 Forte <50 m.*L4 Estremo <20 m/.test(rRiskOff.detailsText) &&
  /Soglie \(tabella unica\).*20\/50\/90\/130.*20\/45\/80\/110.*10\/25\/40\/50.*1000\/200\/50\/20.*2\/5\/15\/30.*5\/15\/30\/50.*10\/30\/50\/70.*0\/-8\/-12\/-20.*-5\/-12\/-20\/-25.*35\/38\/39\/40.*2\/6\/12\/18.*0\.2\/1\/5\/10.*0\.1\/0\.5\/2\/5.*gelo media Tmed/.test(rRiskOff.detailsText) &&
  /Verde ≠ nessuna allerta ufficiale/.test(rRiskOff.detailsText) &&
  /Vento \(raffiche\), soglie valide per ogni quota: 40\/60\/80\/100 km\/h/.test(rRiskOff.detailsText) &&
  !/60\/80\/100\/120|80\/100\/150\/200/.test(rRiskOff.detailsText) &&
  /Temporali possibili L2 \(1\.3\.2\.15.*K-index.*Total Totals.*SWEAT.*PWAT.*theta-e 850.*lapse.*BRN/.test(rRiskOff.detailsText) &&
  /Nota: la regola .*temporali possibili.* L2 basata sugli indici convettivi \(K-index, Total Totals, SWEAT, PWAT, theta-e, lapse rate\) usa soglie ingegneristiche non validate sul Mediterraneo/.test(rRiskOff.detailsText) &&
  !/Soglie \(tabella unica\)|Il colore della mappa|Temporali possibili L2/.test(rRiskOff.outsideDetails), rRiskOff.detailsText.slice(0, 400));
const rRiskOn = render('risk', true);
ok('B3: Rischio complessivo ON: compare SOLO con Sviluppo ON il chip L5 Mesociclone e la nota Sviluppo',
  JSON.stringify(rRiskOn.chips) === JSON.stringify(['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo', 'L5 Mesociclone']) &&
  /In Sviluppo .* attivo anche L5 Mesociclone/.test(rRiskOn.detailsText), JSON.stringify(rRiskOn.chips));
ok('B4: role/aria: role=region, aria-label "Legenda: Rischio complessivo", aria-describedby=legend-desc e span #legend-desc sr-only presenti; classe legend-compact-mode',
  rRiskOff.attrs.role === 'region' && rRiskOff.attrs['aria-label'] === 'Legenda: Rischio complessivo' && rRiskOff.attrs['aria-describedby'] === 'legend-desc' &&
  /id="legend-desc" class="legend-sr"/.test(rRiskOff.html) && rRiskOff.classes.includes('legend-compact-mode'));

for (const [metric, label, reDetails] of [
  ['risk_thunderstorm', 'Temporali', /Temporali possibili L2.*K-index.*Total Totals.*SWEAT.*PWAT.*theta-e 850.*lapse.*CIN.*Soglie ingegneristiche non validate.*BRN resta descrittore/],
  ['risk_snow', 'Neve (accumulo)', /Soglie neve 24 h \(L1\u2192L4\): pianura\/collina \u2264800 m 2\/5\/15\/30 cm; montagna 800-1200 m 5\/15\/30\/50 cm; alta montagna >1200 m 10\/30\/50\/70 cm/],
  ['risk_fog', 'Nebbia (visibilit\u00e0)', /Soglie nebbia \(L1\u2192L4\): visibilit\u00e0 <1000\/200\/50\/20 m\..*Met Office.*KNMI.*ARPAE/],
  ['risk_wind', 'Vento e raffiche', /Soglie raffiche \(L1\u2192L4, uniformi per ogni quota\): 40\/60\/80\/100 km\/h/]
]) {
  const r = render(metric, false);
  ok(`B5 ${metric}: pericolo selezionato -> 5 chip con L1 Debole (coerente col badge) e nessun L5; details con ${label} e soglie`,
    JSON.stringify(r.chips) === JSON.stringify(['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo']) &&
    r.attrs['aria-label'] === 'Legenda: Pericolo ' + label.toLowerCase() && r.attrs.role === 'region' &&
    new RegExp('Mappa del pericolo selezionato: ' + label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).test(r.detailsText) && reDetails.test(r.detailsText) &&
    !/Mesociclone|L5|In Sviluppo/.test(r.html) && r.outsideDetails === 'Nessuno L1 Debole L2 Moderato L3 Forte L4 Estremo',
    r.detailsText);
}
const rSupOff = render('risk_supercell', false);
const rSupOn = render('risk_supercell', true);
ok('B6: Convezione organizzata: OFF 5 chip e nessuna menzione L5/Sviluppo; ON 6 chip con L5 Mesociclone e nota Sviluppo',
  rSupOff.chips.length === 5 && !/Mesociclone|L5|Sviluppo/.test(rSupOff.html) &&
  JSON.stringify(rSupOn.chips) === JSON.stringify(['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo', 'L5 Mesociclone']) &&
  /In Sviluppo .* attivo anche L5 Mesociclone/.test(rSupOn.detailsText) && /L5 solo in Sviluppo/.test(rSupOn.detailsText));
const rFogOn = render('risk_fog', true);
ok('B7: altro pericolo con Sviluppo ON: la scala resta 5 chip (L5 solo per convezione organizzata), la nota cita Sviluppo',
  JSON.stringify(rFogOn.chips) === JSON.stringify(['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo']) && /In Sviluppo .* L5 Mesociclone/.test(rFogOn.detailsText));

const rWind = render('wind', false);
ok('B8: metrica meteo Vento: una sola scala di 5 chip, NESSUN <details> e nessuna nota rischi',
  JSON.stringify(rWind.chips) === JSON.stringify(['\u226440 km/h', '40-60', '60-80', '80-100', '>100 km/h']) &&
  rWind.detailsCount === 0 && rWind.attrs['aria-label'] === 'Legenda: Vento (raffiche)' && !/Soglie|Temporali|Rischio complessivo/.test(rWind.html),
  JSON.stringify({ chips: rWind.chips, dc: rWind.detailsCount, label: rWind.attrs['aria-label'], html: rWind.html.slice(0, 300) }));
const rTemp = render('tempmax', false);
ok('B9: metrica meteo Temp. Max: 15 fasce in chip, nessun <details>, aria-label Temperatura massima',
  rTemp.chips.length === 15 && rTemp.chips[0] === '\u2264-10\u00b0C' && rTemp.chips[14] === '>45\u00b0C' && rTemp.detailsCount === 0 && rTemp.attrs['aria-label'] === 'Legenda: Temperatura massima',
  JSON.stringify({ n: rTemp.chips.length, first: rTemp.chips[0], last: rTemp.chips[14], dc: rTemp.detailsCount, label: rTemp.attrs['aria-label'], html: rTemp.html.slice(0, 220) }));
const rFogM = render('fog', true);
ok('B10: metrica meteo Indice nebbia (dev): 4 chip indice, nota WMO/mono-fonte dentro il <details> ? (non fissa)',
  rFogM.chips.length === 4 && rFogM.detailsCount === 1 && /WMO <1000 m = L1 Debole solo badge; densit\u00e0 <200\/<50\/<20 m = L2\/L3\/L4/.test(rFogM.detailsText) &&
  /mono-fonte/.test(rFogM.detailsText) && !/WMO <1000|mono-fonte/.test(rFogM.outsideDetails), JSON.stringify({ chips: rFogM.chips, dc: rFogM.detailsCount, dt: rFogM.detailsText.slice(0, 500), out: rFogM.outsideDetails }));

legendEl = makeEl(); ctx.currentMetric = 'risk'; ctx.isSviluppoActive = false; ctx.hydroRiskSuspended = true; ctx.renderLegend();
const hyg = legendEl.innerHTML;
ok('B11: hydroRiskSuspended: avviso visibile fuori dal details + scala compatta intatta',
  /<div class="legend-susp legend-hydro-susp">colorazione dei rischi sospesa: attivo il layer Criticit\u00e0 DPC<\/div>/.test(hyg) &&
  /class="legend-chip"/.test(hyg) && (hyg.match(/<details/g) || []).length === 1);

ctx.hydroRiskSuspended = false;
ctx.renderDpcLegend();
ok('B12: renderDpcLegend sullo stesso contenitore: rimuove legend-compact-mode, role, aria-label, aria-describedby e scrive la legenda DPC',
  !legendEl.classList.contains('legend-compact-mode') && legendEl.getAttribute('role') === null &&
  legendEl.getAttribute('aria-label') === null && legendEl.getAttribute('aria-describedby') === null && /Allerte DPC/.test(legendEl.innerHTML));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
