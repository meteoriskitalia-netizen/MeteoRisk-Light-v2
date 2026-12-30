#!/usr/bin/env node
// TEST 1.3.2.39 (BUILD 302) - RESA DEL NOWCAST ALLINEATA AL SERVER:
//  A) core N1: warp unico cubico sullo spostamento totale (niente warp
//     bilineari cumulativi), mass cap della sola crescita, ripristino HF
//     unsharp (sigma 4 px, livello 0.70, crescita 0.20/90min), +5 = osservato
//     esatto; misure sintetiche: area blob, HF, massa.
//  B) palette/alpha a fasce 0,5/1/2/5/10/20/50/100 (sotto 0,5 trasparente,
//     alpha 165 in 0,5-1, 235 da 1) in core, HTML (NOWCAST_PALETTE), legenda,
//     nowcast_field.py (PALETTE, ALPHA_*, full_alpha senza rgba[wet,3]=255).
//  C) default lead = valid_time piu' vicino ad adesso (orologio :01/:10/:20).
//  D) sorgente server-first: badge Server · slot, N1 solo se piu' recente.
//  E) worker z7 (0,91 km/px) desktop, z7 downscale 2 mobile, bbox esteso,
//     skipTiles per zoom (32 richieste/frame a z7, 12 a z6).
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = appHtml();
const APP_VER = appVersion();
const read = (p) => fs.readFileSync(p, 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' — ' + String(detail).slice(0, 300) : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error('FATAL: ' + label); process.exit(1); }
}
function extractFn(name) {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = src.match(new RegExp('function\\s+' + esc + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}'));
  failFast(name + '() non estratta', !!m);
  return m[0];
}

const corePath = path.join(REPO_ROOT, 'client', 'nowcast-core.js');
const workerPath = path.join(REPO_ROOT, 'client', 'nowcast-worker.js');
// stub createImageBitmap PRIMA del load del worker (hasCreateBitmap e' catturato al load)
globalThis.createImageBitmap = async function () { return { close() { } }; };
const cjsCache = {};
function loadCjs(file) {
  const abs = path.resolve(file);
  if (cjsCache[abs]) return cjsCache[abs].exports;
  const m = { exports: {} };
  cjsCache[abs] = m;
  const req = (p) => {
    if (p === './nowcast-core.js' || p === 'nowcast-core.js') return loadCjs(corePath);
    throw new Error('require non previsto nel test: ' + p);
  };
  const fn = new Function('module', 'exports', 'require', '__dirname', '__filename', read(abs));
  fn(m, m.exports, req, path.dirname(abs), abs);
  return m.exports;
}
const Core = loadCjs(corePath);
const W = loadCjs(workerPath);
const workerSrc = read(workerPath);
const coreSrc = read(corePath);
const nfSrc = read(path.join(REPO_ROOT, 'scripts', 'radar_engine', 'nowcast_field.py'));

console.log('\nA. CORE N1: WARP UNICO CUBICO + MASS CAP + HF RESTORE');
ok('A0: core VERSION 1.1.1, costanti HF = server (sigma 4 px, livello 0.70, crescita 0.20/90min) + fascia 0,3-0,5 alpha 70',
  Core.VERSION === '1.1.1' && Core.HF_RESTORE_SIGMA_PX === 4.0 &&
  Core.HF_RESTORE_LEVEL === 0.70 && Core.HF_RESTORE_GROWTH_PER_90MIN === 0.20 &&
  Core.ALPHA_FLOOR_MMH === 0.3 && Core.ALPHA_VEIL_MMH === 0.5 && Core.ALPHA_VEIL_ALPHA === 70);
ok('A0b: cubicWeight partizione dell\'unita\' (somma pesi = 1 per t in [0,1])',
  [0, 0.13, 0.5, 0.77, 1].every(t =>
    Math.abs((Core.cubicWeight(t + 1) + Core.cubicWeight(t) + Core.cubicWeight(1 - t) + Core.cubicWeight(2 - t)) - 1) < 1e-9));

// griglia sintetica 96x120 con blob texture (HF) che si sposta di 1,6 px/frame
function makeFrame(h, w, cx, cy, amp) {
  const f = new Float32Array(h * w);
  for (let r = 0; r < h; r++) {
    for (let c = 0; c < w; c++) {
      const dx = c - cx, dy = r - cy;
      const g = amp * Math.exp(-(dx * dx + dy * dy) / (2 * 9 * 9));
      // texture a banda radar (lunghezze d'onda ~8-20 px, non Nyquist) come i
      // campi SRI reali: il warp cubico la attenua, l'unsharp la ripristina.
      const t = 0.5 * Math.sin(c * 0.55 + r * 0.35) * Math.sin(c * 0.25 - r * 0.45);
      const v = g * (1 + 0.30 * t);
      f[r * w + c] = v > 0.05 ? v : 0;
    }
  }
  return f;
}
const H = 96, Wd = 120;
const valid = new Uint8Array(H * Wd);
for (let r = 0; r < H; r++) for (let c = 0; c < Wd; c++) valid[r * Wd + c] = (r > 4 && r < H - 4 && c > 4 && c < Wd - 4) ? 1 : 0;
const frames = [], masks = [];
for (let k = 0; k < 6; k++) {
  frames.push(makeFrame(H, Wd, 30 + k * 1.6, 40 + k * 0.8, 6.0));
  masks.push(valid);
}
const sum = (f) => { let s = 0; for (let i = 0; i < f.length; i++) s += f[i]; return s; };
const count05 = (f) => { let n = 0; for (let i = 0; i < f.length; i++) if (f[i] >= 0.5) n++; return n; };
const latest = frames[5];
const obsHf = Core.hfStats(latest, valid, H, Wd, 4.0);
const obsArea = count05(latest), obsMass = sum(latest);
const res = Core.nowcastN1(frames, masks, H, Wd, 1.73, {
  leads: [5, 10, 15, 30, 60], itersQ: 4, itersH: 3, pairs: 2, blurMethod: 'box',
  smoothKm: 8, capKmh: 110, persistenceFallback: true,
  hfRestore: true, hfSigmaPx: 4.0, hfLevel: 0.70, hfGrowth: 0.20, firstLeadObserved: true
});
ok('A1: N1 ok; lead +5 = osservato esatto (nessun warp, nessun HF)', res.ok === true &&
  (() => { let mx = 0; for (let i = 0; i < latest.length; i++) mx = Math.max(mx, Math.abs(res.leads[5][i] - latest[i])); return mx === 0; })());
ok('A2: HF a +15 ~ target server (0,70 * (1+0,20*15/90) = 0,723 dell\'osservato; non -30%)', (() => {
  const hf = Core.hfStats(res.leads[15], valid, H, Wd, 4.0);
  const ratio = hf / obsHf, target = 0.70 * (1 + 0.20 * 15 / 90);
  return ratio >= target * 0.85 && ratio <= 1.05 && ratio >= 0.60;
})(), (() => { const hf = Core.hfStats(res.leads[15], valid, H, Wd, 4.0); return (hf / obsHf).toFixed(3); })());
ok('A2b: HF a +60 ~ target 0,793 dell\'osservato (non cala col lead)', (() => {
  const hf = Core.hfStats(res.leads[60], valid, H, Wd, 4.0);
  const ratio = hf / obsHf, target = 0.70 * (1 + 0.20 * 60 / 90);
  return ratio >= target * 0.85 && ratio <= 1.05;
})(), (() => { const hf = Core.hfStats(res.leads[60], valid, H, Wd, 4.0); return (hf / obsHf).toFixed(3); })());
ok('A3: mass cap: massa di ogni lead <= osservato (+1% tolleranza HF), mai +66%', [10, 15, 30, 60].every(L => sum(res.leads[L]) <= obsMass * 1.01),
  [15, 60].map(L => (sum(res.leads[L]) / obsMass).toFixed(3)).join(' / '));
ok('A4: area blob (>=0,5) a +15 e +60 non esplode (+5% / +15% su griglia sintetica; vecchio +75% a +15)', (() => {
  const a15 = count05(res.leads[15]) / obsArea, a60 = count05(res.leads[60]) / obsArea;
  return a15 <= 1.05 && a60 <= 1.15;
})(), [15, 60].map(L => (count05(res.leads[L]) / obsArea).toFixed(3)).join(' / '));

// warp unico cubico vs warp bilineari cumulativi (stesso flusso frazionario):
{
  const u = new Float32Array(H * Wd).fill(0.6), v = new Float32Array(H * Wd).fill(0.3);
  const one = Core.warpCubic(latest, new Float32Array(H * Wd).fill(0.6 * 6), new Float32Array(H * Wd).fill(0.3 * 6), valid, H, Wd);
  const steps = Core.advectLeads(latest, valid, u, v, H, Wd, [30], {})[30];
  ok('A5: warp unico cubico (spostamento totale) piu\' nitido dei 6 warp bilineari: max e area >=0,5',
    Math.max.apply(null, Array.from(one)) > Math.max.apply(null, Array.from(steps)) * 1.02 &&
    count05(one) < count05(steps),
    'cubic max ' + Math.max.apply(null, Array.from(one)).toFixed(2) + ' area ' + count05(one) +
    ' | bilinear cumulativo max ' + Math.max.apply(null, Array.from(steps)).toFixed(2) + ' area ' + count05(steps));
}
// restoreHf: un campo lisciato (HF sotto target) viene riportato al target
{
  const bl = Core.gaussianFilter(latest, H, Wd, 2.0, 3.0, 'constant');
  const before = Core.hfStats(bl, valid, H, Wd, 4.0);
  const rr = Core.restoreHf(bl, obsHf, 15, valid, H, Wd, {});
  const after = Core.hfStats(rr.field, valid, H, Wd, 4.0);
  const target = obsHf * 0.70 * (1 + 0.20 * 15 / 90);
  ok('A6: restoreHf applica l\'unsharp (lambda > 0) e porta HF al target (hf_after ~ target)',
    rr.info.applied === true && rr.info.lambda > 0 && after > before &&
    before < target && Math.abs(after - target) / target < 0.15,
    'before ' + before.toFixed(5) + ' after ' + after.toFixed(5) + ' target ' + target.toFixed(5) + ' lam ' + rr.info.lambda.toFixed(3));
  ok('A6b: restoreHf non riduce un campo gia\' sopra target (already_above_target, lambda 0)',
    (() => {
      const ft = Core.warpCubic(latest, new Float32Array(H * Wd).fill(3.6), new Float32Array(H * Wd).fill(1.8), valid, H, Wd);
      const r2 = Core.restoreHf(ft, obsHf, 15, valid, H, Wd, {});
      const hf2 = Core.hfStats(r2.field, valid, H, Wd, 4.0);
      return r2.info.applied === false && r2.info.null_reason === 'already_above_target' && hf2 > obsHf * 0.7;
    })());
  ok('A6c: F1 restoreHf e\' neutro sulla massa (massa post/pre = 1 +/- 0,5%)',
    (() => {
      const pre = sum(bl), post = sum(rr.field);
      return Math.abs(post / pre - 1) <= 0.005 && rr.info.mass_scale > 0 &&
        Math.abs(rr.info.mass_before / pre - 1) < 1e-4;
    })(), (sum(rr.field) / sum(bl)).toFixed(6));
}

console.log('\nB. PALETTE/ALPHA A FASCE (core + HTML + server + legenda)');
{
  const vals = [0.0, 0.1, 0.29, 0.3, 0.49, 0.5, 0.99, 1.0, 1.99, 2.0, 4.99, 5.0, 9.99, 10.0, 19.99, 20.0, 50.0, 100.0, 250.0];
  const field = new Float32Array(vals);
  const valid2 = new Uint8Array(vals.length).fill(1);
  const rgba = Core.colorizeField(field, valid2, vals.length, 1, {});
  const px = (i) => [rgba[i * 4], rgba[i * 4 + 1], rgba[i * 4 + 2], rgba[i * 4 + 3]].join(',');
  const exp = [
    '0,0,0,0', '0,0,0,0', '0,0,0,0',
    '0,40,80,70', '0,40,80,70',
    '0,55,100,165', '0,55,100,165',
    '0,85,136,235', '0,85,136,235',
    '0,124,180,235', '0,124,180,235',
    '0,163,224,235', '0,163,224,235',
    '136,221,238,235', '136,221,238,235',
    '255,238,0,235', '255,170,0,235', '193,0,0,235', '193,0,0,235'
  ];
  const bad = [];
  for (let i = 0; i < vals.length; i++) if (px(i) !== exp[i]) bad.push(vals[i] + '->' + px(i) + ' exp ' + exp[i]);
  ok('B1: colorizeField a fasce 1.3.2.40: sotto 0,3 trasparente; 0,3-0,5 (0,40,80,70); 0,5->(0,55,100,165); 1->(0,85,136,235); 2->(0,124,180,235); 5,10,20,50,100 esatti',
    bad.length === 0, bad.slice(0, 4).join(' | '));
  ok('B2: HTML NOWCAST_PALETTE = 9 fasce (0,3/0,5/1/2/5/10/20/50/100) e DPC_SRI_STOPS radar invariata (6 stop)',
    /var NOWCAST_PALETTE = \[\s*\n\s*\[0\.3, \[0, 40, 80\]\],\s*\n\s*\[0\.5, \[0, 55, 100\]\],\s*\n\s*\[1,\s*\[0, 85, 136\]\],\s*\n\s*\[2,\s*\[0, 124, 180\]\],\s*\n\s*\[5,\s*\[0, 163, 224\]\],/.test(src) &&
    /var DPC_SRI_STOPS = \[\s*\n\s*\[1,\s*\[0, 85, 136, 1\]\],/.test(src));
  ok('B3: legenda/nota 1.3.2.40: sotto 0,3 trasparente; 0,3-0,5 traccia leggera (27%); 0,5-1 70%; piena da 1; fasce 0,3 / 0,5 / 1 / 2 / 5 / 10 / 20 / 50 / 100',
    /sotto 0,3 mm\/h trasparente \(non mostrato\); 0,3-0,5 traccia leggera \(27%\), 0,5-1 opacità 70%, piena da 1 mm\/h; fasce 0,3 \/ 0,5 \/ 1 \/ 2 \/ 5 \/ 10 \/ 20 \/ 50 \/ 100 mm\/h/.test(src) &&
    /sotto 0,15/.test(src) === false);
  ok('B4: nowcastBuildLegend usa NOWCAST_PALETTE di fallback e formatta 0,5 con la virgola',
    /stops = \(typeof NOWCAST_PALETTE !== 'undefined' && NOWCAST_PALETTE && NOWCAST_PALETTE\.length\)/.test(src) &&
    /var vt = String\(v\)\.replace\('\.', ','\);/.test(src));
  ok('B5: server nowcast_field.py: PALETTE 0,3/0,5/1..., ALPHA_FLOOR 0,3, ALPHA_VEIL 0,5/70, ALPHA_LOW_ALPHA 165, alpha 235 da 1',
    /\(0\.3, \(0, 40, 80\)\),\s*\n\s*\(0\.5, \(0, 55, 100\)\),\s*\n\s*\(1\.0, \(0, 85, 136\)\),\s*\n\s*\(2\.0, \(0, 124, 180\)\),/.test(nfSrc) &&
    /ALPHA_FLOOR_MMH = 0\.3/.test(nfSrc) && /ALPHA_VEIL_MMH = 0\.5/.test(nfSrc) &&
    /ALPHA_VEIL_ALPHA = 70/.test(nfSrc) && /ALPHA_LOW_ALPHA = 165/.test(nfSrc) &&
    /ALPHA_LOW_MMH = 1\.0/.test(nfSrc) && /alpha\[wet\] = ALPHA_VEIL_ALPHA/.test(nfSrc) &&
    /alpha\[wet & \(vv >= ALPHA_VEIL_MMH\)\] = ALPHA_LOW_ALPHA/.test(nfSrc) &&
    /alpha\[wet & \(vv >= ALPHA_LOW_MMH\)\] = ALPHA_MAX/.test(nfSrc));
  ok('B6: server full_alpha del +5 senza rgba[wet,3]=255 (stessa rampa a fasce, RGB 0 sotto 0,3)',
    !/rgba\[wet, 3\] = 255/.test(nfSrc) && /wet = np\.isfinite\(f\) & \(f >= ALPHA_FLOOR_MMH\)/.test(nfSrc) &&
    /rgba\[~wet\] = 0/.test(nfSrc));
  ok('B7: strip: legenda di fallback a 9 fasce (0,3 primo), decodifica a fasce (alpha < 100 -> 0,3; < 200 -> 0,5; altrimenti nodo piu\' vicino), secco <0,3',
    /var NOWCAST_STRIP_FALLBACK_LEGEND = \[\s*\n\s*\{ mmh: 0\.3, rgb: \[0, 40, 80\] \},\s*\n\s*\{ mmh: 0\.5, rgb: \[0, 55, 100\] \}, \{ mmh: 1\.0, rgb: \[0, 85, 136\] \},/.test(src) &&
    /if \(a < 200\) \{\s*\n\s*var tgt = \(a < 100\) \? 0\.3 : 0\.5;/.test(src) &&
    /&lt;0,5<\/div><div class="hourly-rain">mm\/h<\/div>/.test(src));
}

console.log('\nC. DEFAULT LEAD (valid_time piu\' vicino ad adesso)');
{
  const pure = extractFn('nowcastDefaultLeadIndex');
  const ctx = { Date, Math, Number, Array, isFinite };
  vm.createContext(ctx);
  vm.runInContext(pure, ctx);
  const leads = [5, 10, 15, 20, 25, 30].map(l => ({ lead: l, valid: new Date(Date.UTC(2026, 11, 30, 13, 15 + l)).toISOString().replace(/\.\d{3}Z$/, 'Z') }));
  const at = (hh, mm) => ctx.nowcastDefaultLeadIndex(leads, Date.UTC(2026, 11, 30, hh, mm));
  ok('C1: slot 13:15, orologio 13:16 -> +5 (13:20, osservato non deformato); 13:25 -> +10; 13:30 -> +15',
    leads[at(13, 16)].lead === 5 && leads[at(13, 25)].lead === 10 && leads[at(13, 30)].lead === 15);
  ok('C2: orologio 13:26 -> +10 (13:25, 1 min fa) e NON +15 (13:30, 4 min avanti)',
    leads[at(13, 26)].lead === 10, JSON.stringify(leads[at(13, 26)]));
  ok('C3: 13:31 -> +15; 13:34 -> +20; 13:36 -> +20; parita\' 13:22:30 -> futuro (13:25, +10)',
    leads[at(13, 31)].lead === 15 &&
    leads[at(13, 34)].lead === 20 && leads[at(13, 36)].lead === 20 &&
    leads[ctx.nowcastDefaultLeadIndex(leads, Date.UTC(2026, 11, 30, 13, 22, 30))].lead === 10);
  ok('C4: tutti passati -> ultimo; vuoto -> 0; date mancanti -> 0',
    ctx.nowcastDefaultLeadIndex(leads.slice(0, 2), Date.UTC(2026, 11, 30, 14, 0)) === 1 &&
    ctx.nowcastDefaultLeadIndex([], 0) === 0 &&
    ctx.nowcastDefaultLeadIndex([{ lead: 5 }], Date.now()) === 0);
  ok('C5: HTML: commento e logica «valid_time piu\' vicino ad adesso» (non piu\' «primo >= now»)',
    /default = frame con valid_time PIU' VICINO ad adesso/.test(src) && /var d = Math\.abs\(t - now\);/.test(src));
}

console.log('\nD. SORGENTE SERVER-FIRST E BADGE');
ok('D1: F4 server-only: nowcastClientRefresh mostra SOLO il server e non avvia il worker N1',
  /function nowcastClientRefresh\(force\) \{[\s\S]*?var srvOnly = nowcastClientServerSlotMs\(\);\s*\n\s*if \(srvOnly !== null\) \{\s*\n\s*nowcastClient\.state = 'server';\s*\n\s*nowcastClientBadgeUpdate\('server'\);\s*\n\s*\}\s*\n\s*return;\s*\n\s*\}/.test(src) &&
  !/function nowcastClientRefresh\(force\) \{[\s\S]*?nowcastClientStartJob\(slotMs\);[\s\S]*?\n    \}/.test(src));
ok('D2: badge stato server: «Server · slot HH:MM UTC» con titolo WebP 1,5 km/px + warp unico cubico + HF',
  /txt = 'Server \\u00b7 slot ' \+ \(\(isFinite\(sms\) && sms\) \? nowcastClientSlotLabel\(sms\) : '\?'\);/.test(src) &&
  /Campo del server \(WebP 1,5 km\/px, warp unico cubico \+ ripristino HF\)/.test(src));
ok('D3: badge N1 attivo dichiara tile z7 ed «warp unico cubico + ripristino HF»',
  /\(tile z' \+\s*\n\s*\(\(r\.grid && r\.grid\.zoom\) \|\| 7\) \+ ', ' \+\s*\n\s*\(\(r\.meta && r\.meta\.framesUsed\) \|\| '\?'\) \+ ' frame; warp unico cubico \+ ripristino HF\); non e\\' il WebP del server\./.test(src));
ok('D4: worker meta.transport single_cubic / warpsPerLead 1 / firstLeadObserved e meta.hfRestore',
  /transport: \{ mode: 'single_cubic', warpsPerLead: 1, firstLeadObserved:/.test(workerSrc) &&
  /hfRestore: \{ enabled:/.test(workerSrc));
ok('D5: core non usa piu\' advectLeads cumulativo dentro nowcastN1 (usa advectLeadsSingle)',
  /leadsOut = advectLeadsSingle\(latest, latestValid, uu, vv, h, w, leadsIn, opts\);/.test(coreSrc) &&
  /function advectLeadsSingle\(/.test(coreSrc) &&
  /function warpCubic\(/.test(coreSrc) &&
  /function restoreHf\(/.test(coreSrc));

console.log('\nE. WORKER z7 + SKIP TILES PER ZOOM');
{
  const tr7 = W.tileRange(7, W.DEFAULT_CONFIG.bbox);
  const crop7 = W.cropRectFor(7, tr7);
  const g7 = W.gridInfo(Object.assign({}, W.DEFAULT_CONFIG, { zoom: 7 }), tr7, 1, crop7);
  const g7d2 = W.gridInfo(Object.assign({}, W.DEFAULT_CONFIG, { zoom: 7 }), tr7, 2, crop7);
  const tr6 = W.tileRange(6, W.DEFAULT_CONFIG.bbox);
  const g6 = W.gridInfo(Object.assign({}, W.DEFAULT_CONFIG, { zoom: 6 }), tr6, 1, W.cropRectFor(6, tr6));
  ok('E1: z7 bbox esteso = 7x7 tile (65..71 x 44..50), griglia 1456x1568 (2x 728x784), 0,91 km/px',
    tr7.nx === 7 && tr7.ny === 7 && tr7.xs[0] === 65 && tr7.xs[6] === 71 && tr7.ys[0] === 44 && tr7.ys[6] === 50 &&
    g7.W === 1456 && g7.H === 1568 && Math.abs(g7.pixel_km - 0.912) < 0.02 &&
    Math.abs(g7.bounds_3857[2] - 2279657.93) < 2 && Math.abs(g7.bounds_3857[1] - 4167958.28) < 2,
    tr7.nx + 'x' + tr7.ny + ' ' + g7.W + 'x' + g7.H + ' ' + g7.pixel_km.toFixed(3));
  ok('E2: z7 downscale 2 (mobile) = 728x784 (2x CSS a zoom 7, non 4x); z6 invariato 4x4 / 728x784 / 364x392',
    g7d2.W === 728 && g7d2.H === 784 && tr6.nx === 4 && tr6.ny === 4 && g6.W === 728 && g6.H === 784);
  const skipList = (src.match(/var NOWCAST_CLIENT_SKIP_TILES = \[([\s\S]*?)\];/) || ['', ''])[1]
    .split("'").filter((x, i) => i % 2 === 1);
  ok('E3: NOWCAST_CLIENT_SKIP_TILES = 21 voci (4 z6 + 17 z7) con chiave zoom:x,y',
    skipList.length === 21 && skipList.filter(k => k.indexOf('6:') === 0).length === 4 &&
    skipList.filter(k => k.indexOf('7:') === 0).length === 17);
  // fetchSlots a z7 con la lista z7: 49 - 17 = 32 richieste, 17 saltate, 0 errori
  const realFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url) => { calls.push(url); return { status: 200, ok: true, blob: async () => ({ size: 60 }) }; };
  W._setConfig({ zoom: 7, downscale: 1, cropToProduct: true, concurrency: 24,
    tileBaseUrls: ['https://x'], skipTiles: skipList, fetchRetries: 0, fetchTimeoutMs: 5000 });
  W._state.learnedMissing = {};
  const r7 = await W._fetchTileFrame(W._state.cfg, tr7, Date.UTC(2026, 11, 30, 13, 15), { cancelled: false });
  ok('E4: z7 fetch: 49 tile - 17 fuori copertura (skip per zoom) = 32 richieste, 0 richieste 403, 0 errori',
    r7.stats.requests === 32 && r7.stats.skipped === 17 && r7.stats.ok === 32 &&
    r7.stats.noCoverage === 0 && r7.stats.errors === 0 && calls.length === 32 &&
    /\/7\/(6[5-9]|7[01])\/(4[4-9]|50)\/sri\.webp$/.test(calls[0]),
    JSON.stringify({ req: r7.stats.requests, skip: r7.stats.skipped, ok: r7.stats.ok, err: r7.stats.errors }));
  // la lista z6 non salta tile validi a z7: con skipTiles z6 (senza prefisso) a z7
  // i tile 32,24 non esistono nel range z7; verifica che le chiavi z6 non
  // corrispondano a chiavi z7
  W._setConfig({ zoom: 7, downscale: 1, cropToProduct: true, concurrency: 24,
    tileBaseUrls: ['https://x'], skipTiles: ['32,24', '32,25', '33,25', '35,22'], fetchRetries: 0, fetchTimeoutMs: 5000 });
  W._state.learnedMissing = {};
  const r7b = await W._fetchTileFrame(W._state.cfg, tr7, Date.UTC(2026, 11, 30, 13, 20), { cancelled: false });
  ok('E5: skipTiles senza prefisso vale solo per il zoom corrente (z6 non salta tile z7: 49 richieste)',
    r7b.stats.requests === 49 && r7b.stats.skipped === 0, JSON.stringify({ req: r7b.stats.requests, skip: r7b.stats.skipped }));
  globalThis.fetch = realFetch;
  ok('E6: HTML passa zoom 7, downscale mobile 2, stops NOWCAST_PALETTE e skipTiles per zoom al worker',
    /zoom: 7,\s*\n\s*downscale: nowcastClientMobile\(\) \? 2 : 1,/.test(src) &&
    /stops = \(typeof NOWCAST_PALETTE !== 'undefined' && NOWCAST_PALETTE\)/.test(src) &&
    /skipTiles: NOWCAST_CLIENT_SKIP_TILES\.slice\(\),/.test(src));
}

ok('F1: release attiva ' + APP_VER + ' (APP_VERSION, VERSION, sw.js coerenti)',
  APP_VER === '1.3.2.40' && src.includes("const APP_VERSION = '1.3.2.40';") &&
  /^VERSION=1\.3\.2\.40\nBUILD=303\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.40\.html\n/.test(read(path.join(REPO_ROOT, 'VERSION'))) &&
  read(path.join(REPO_ROOT, 'sw.js')).includes("var CACHE_NAME = 'mri-1.3.2.40';") &&
  fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.40.html')) &&
  !fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.39.html')));

console.log(`\nTOTAL ${checks} checks, ${failures} failures`);
process.exit(failures ? 1 : 0);
