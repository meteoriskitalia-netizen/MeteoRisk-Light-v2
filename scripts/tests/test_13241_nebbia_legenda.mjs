#!/usr/bin/env node
// TEST 1.3.2.41 (BUILD 304) - NEBBIA RICALIBRATA + LEGENDA L1 DEBOLE.
// A) tabella unica: fogVisM [1000,200,50,20] e confini (WMO/Met Office/KNMI/KMI/ARPAE;
//    L4 <20 m scelta ingegneristica);
// B) legenda pericolo e Rischio complessivo con L1 Debole; nota "?" con fonti;
// C) conteggi live sulla distribuzione della visibilita' (snapshot 2026-12-30T22:45Z):
//    quanti valori/ punti sotto 1000, 500, 200, 50, 20 m e quanti punti cambiano
//    livello con la soglia L2 500 -> 200 m.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const src = appHtml();
const MAIN_START = src.indexOf('/* SNOW_ICE_BADGE');
const sTag = src.lastIndexOf('<script', MAIN_START);
const snowBlock = src.slice(src.indexOf('>', sTag) + 1, src.indexOf('</script>', MAIN_START));
const mainStartTag = src.indexOf('<script>', MAIN_START);
const mainBodyStart = src.indexOf('>', mainStartTag) + 1;
const mainSrc = src.slice(mainBodyStart, src.indexOf('</script>', mainBodyStart));

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + detail : ''}`);
  if (!cond) failures++;
}
function skipString(s, k, q) {
  let esc = false;
  for (let i = k + 1; i < s.length; i++) {
    const ch = s[i];
    if (esc) { esc = false; continue; }
    if (ch === '\\') { esc = true; continue; }
    if (ch === q) return i;
  }
  return s.length - 1;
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
function extractFunc(s, name) {
  let start = s.indexOf('function ' + name + '(');
  if (start < 0) throw new Error('function not found: ' + name);
  const i = s.indexOf('{', start);
  let depth = 0, line = false, block = false;
  for (let k = i; k < s.length; k++) {
    const ch = s[k], nx = s[k + 1];
    if (line) { if (ch === '\n') line = false; continue; }
    if (block) { if (ch === '*' && nx === '/') { block = false; k++; } continue; }
    if (ch === '/' && nx === '/') { line = true; k++; continue; }
    if (ch === '/' && nx === '*') { block = true; k++; continue; }
    if (ch === '"' || ch === "'" || ch === '`') { k = skipString(s, k, ch); continue; }
    if (ch === '{') depth++; else if (ch === '}') { depth--; if (depth === 0) return s.slice(start, k + 1); }
  }
  throw new Error('function not closed: ' + name);
}

const ctx = { console: { log() {}, warn() {}, error() {}, info() {} } };
ctx.globalThis = ctx; ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(snowBlock, ctx, { filename: 'snow_block.js' });
vm.runInContext("var isSviluppoActive = false;", ctx);
vm.runInContext(extractVar(mainSrc, 'RISK_HAZARD_METRICS'), ctx, { filename: 'var_RISK_HAZARD_METRICS.js' });
for (const f of ['riskThresholds', 'fogLevelFromVisibility', 'riskHazardLegendItems', 'riskHazardThresholdNote']) {
  vm.runInContext(extractFunc(mainSrc, f), ctx, { filename: 'fn_' + f + '.js' });
}

console.log('A. SOGLIE NEBBIA');
const R = ctx.riskThresholds();
ok('A1: RISK_LEVEL_THRESHOLDS.fogVisM = [1000, 200, 50, 20] (L2 riportato da 500 a 200 m)', JSON.stringify(R.fogVisM) === JSON.stringify([1000, 200, 50, 20]), JSON.stringify(R.fogVisM));
const cases = [[1200, 0], [1000, 0], [999.9, 1], [500, 1], [300, 1], [200, 1], [199.9, 2], [100, 2], [50, 2], [49.9, 3], [20, 3], [19.9, 4], [0, 4], [null, 0], [NaN, 0]];
ok('A2: confini reali: <1000 L1, 500 e 300 ora L1 (non piu L2), <200 L2, <50 L3, <20 L4, null/NaN 0',
  cases.every(([v, e]) => ctx.fogLevelFromVisibility(v) === e),
  cases.map(([v, e]) => `${v}:${ctx.fogLevelFromVisibility(v)}/${e}`).filter((x) => { const [a, b] = x.split(':'); return a.split('/')[0] !== b; }).join(',') || 'tutti coerenti');
ok('A3: 500 m e 300 m sono L1 (Debole, solo badge), 199.9 m e 100 m sono L2 (fill), 49.9 m L3, 19.9 m L4',
  ctx.fogLevelFromVisibility(500) === 1 && ctx.fogLevelFromVisibility(300) === 1 &&
  ctx.fogLevelFromVisibility(199.9) === 2 && ctx.fogLevelFromVisibility(100) === 2 &&
  ctx.fogLevelFromVisibility(49.9) === 3 && ctx.fogLevelFromVisibility(19.9) === 4);
ok('A4: la tabella unica e nel modulo SnowIceBadge (RISK_THRESHOLDS.fogVisM) e nel sorgente non restano array 1000/500/50/20 attivi',
  JSON.stringify(ctx.SnowIceBadge.RISK_THRESHOLDS.fogVisM) === JSON.stringify([1000, 200, 50, 20]) &&
  !/fogVisM:\s*\[1000,\s*500/.test(src));

console.log('\nB. LEGENDA E NOTE');
const labels = ctx.riskHazardLegendItems('risk_fog').map((x) => x[1]);
ok('B1: legenda pericolo: Nessuno / L1 Debole / L2 Moderato / L3 Forte / L4 Estremo (colore L1 #a3e635)',
  JSON.stringify(labels) === JSON.stringify(['Nessuno', 'L1 Debole', 'L2 Moderato', 'L3 Forte', 'L4 Estremo']) &&
  ctx.riskHazardLegendItems('risk_fog')[1][0] === '#a3e635');
ok('B2: tutte le scale pericolo usano lo stesso nome L1 Debole (nessun L1 Attenzione)',
  Object.keys(ctx.RISK_HAZARD_METRICS).every((m) => ctx.riskHazardLegendItems(m)[1][1] === 'L1 Debole'));
const fogNote = ctx.riskHazardThresholdNote('risk_fog');
ok('B3: nota pericolo nebbia: <1000/200/50/20 m e fonti WMO, Met Office, KNMI, KMI, ARPAE, DWD, NWS, Environment Canada, Météo-France, MeteoSvizzera, Codice della Strada, MeteoAlarm; nessun 500',
  /visibilit\u00e0 <1000\/200\/50\/20 m/.test(fogNote) &&
  ['WMO', 'Met Office', 'KNMI', 'KMI', 'ARPAE', 'DWD', 'NWS', 'Environment Canada', 'Météo-France', 'MeteoSvizzera', 'Codice della Strada', 'MeteoAlarm'].every((s) => fogNote.includes(s)) &&
  !/\b500\b/.test(fogNote), fogNote.slice(0, 260));
const renderFn = extractFunc(mainSrc, 'renderLegend');
const riskBlock = renderFn.slice(renderFn.indexOf('const legends = {'), renderFn.indexOf('};', renderFn.indexOf('const legends = {')) + 2);
ok('B4: Rischio complessivo OFF e ON includono L1 Debole fra Nessuno e L2 Moderato; L5 solo con Sviluppo',
  /: \[\['#22c55e','Nessuno'\],\['#a3e635','L1 Debole'\],\['#eab308','L2 Moderato'\],\['#f97316','L3 Forte'\],\['#ef4444','L4 Estremo'\]\]\)/.test(riskBlock) &&
  /\? \[\['#22c55e','Nessuno'\],\['#a3e635','L1 Debole'\],\['#eab308','L2 Moderato'\],\['#f97316','L3 Forte'\],\['#ef4444','L4 Estremo'\],\['#a855f7','L5 Mesociclone'\]\]/.test(riskBlock));
ok('B5: nota "?": L1 (Debole) solo badge/lista e non colora; paragrafo fonti con L1 <1000, L2 <200, L3 <50, L4 <20 e Verde != allerta ufficiale',
  /L1 \(Debole\) resta solo nel badge\/lista e non colora la mappa/.test(renderFn) &&
  /Nebbia \(1\.3\.2\.41\): L1 Debole <1000 m.*L2 Moderato <200 m.*L3 Forte <50 m.*L4 Estremo <20 m/.test(renderFn) &&
  /DWD <150 m.*NWS <400 m.*Environment Canada/.test(renderFn) &&
  /Verde \\u2260 nessuna allerta ufficiale/.test(renderFn));
ok('B6: RISK_DEFS.fog aggiornato a <200/<50/<20 e L1 Debole; guida e Fonti allineate (nessun 500 attivo)',
  /fog:\s+\{ label: 'Nebbia'[\s\S]{0,700}<200 m fitta \(L2; Met Office\/KNMI\/KMI\/ARPAE\), <50 m densa \(L3; Met Office\/Météo-France\/Codice della Strada\), <20 m molto densa \(L4; scelta ingegneristica\)/.test(src) &&
  /Nessuno \/ L1 Debole \/ L2 Moderato \/ L3 Forte \/ L4 Estremo/.test(src) &&
  /nebbia visibilit&agrave; &lt;1000\/200\/50\/20 m|nebbia visibilit[aà] &lt;1000\/200\/50\/20 m/.test(src));

console.log('\nC. LIVE: DISTRIBUZIONE VISIBILITA (snapshot 2026-12-30T22:45Z, 306 punti, 2 modelli, 72 h)');
const DATA = path.join(REPO_ROOT, 'data', 'latest', 'meteorisk-points.json');
const data = JSON.parse(fs.readFileSync(DATA, 'utf8'));
const TH = [1000, 500, 200, 50, 20];
const stat = { n: {}, pts: {}, diffModels: 0 };
for (const t of TH) { stat.n[t] = 0; stat.pts[t] = 0; }
let nVals = 0;
for (const pt of data.points) {
  const va = (pt.models.best_match && pt.models.best_match.hourly && pt.models.best_match.hourly.visibility) || [];
  const vb = (pt.models.ecmwf_ifs && pt.models.ecmwf_ifs.hourly && pt.models.ecmwf_ifs.hourly.visibility) || [];
  for (let i = 0; i < Math.max(va.length, vb.length); i++) {
    if (va[i] !== vb[i]) stat.diffModels++;
    if (va[i] == null || !isFinite(va[i])) continue;
    nVals++;
    for (const t of TH) if (va[i] < t) stat.n[t]++;
  }
  for (const t of TH) if (va.some((v) => v != null && isFinite(v) && v < t)) stat.pts[t]++;
}
const SNAP = '2026-12-30T22:45:00.082718+00:00';
const exact = data.generated_at === SNAP;
ok('C1: copertura completa 306 punti x 72 h = 22.032 valori per modello, best_match == ecmwf_ifs (0 differenze; nebbia mono-fonte)',
  data.points.length === 306 && nVals === 22032 && stat.diffModels === 0 && data.models.length === 2,
  `points=${data.points.length} n=${nVals} diff=${stat.diffModels} generated_at=${data.generated_at}`);
if (exact) {
  ok('C2: snapshot: ore-punto <1000=3914, <500=2566, <200=730, <50=1, <20=0; punti con almeno un valore <1000=256, <500=216, <200=133, <50=1, <20=0',
    stat.n[1000] === 3914 && stat.n[500] === 2566 && stat.n[200] === 730 && stat.n[50] === 1 && stat.n[20] === 0 &&
    stat.pts[1000] === 256 && stat.pts[500] === 216 && stat.pts[200] === 133 && stat.pts[50] === 1 && stat.pts[20] === 0,
    JSON.stringify({ n: stat.n, pts: stat.pts }));
  ok('C3: effetto soglia L2 500 -> 200: 83 punti con minimo 200-499.9 m passano da L2 a L1 Debole (216 -> 133 punti con almeno un livello L2+ su 3 giorni)',
    stat.pts[500] - stat.pts[200] === 83);
} else {
  ok('C2: dati aggiornati (snapshot diverso): invariante monotona <1000 >= <500 >= <200 >= <50 >= <20 e <1000 > 0',
    stat.n[1000] >= stat.n[500] && stat.n[500] >= stat.n[200] && stat.n[200] >= stat.n[50] && stat.n[50] >= stat.n[20] && stat.n[1000] > 0,
    JSON.stringify({ n: stat.n, pts: stat.pts, generated_at: data.generated_at }));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
