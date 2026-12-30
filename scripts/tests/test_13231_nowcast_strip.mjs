#!/usr/bin/env node
// TEST 1.3.2.41 (BUILD 304) - F1 intervalli pioggia H-1..H + F2 striscia Nowcast puntuale (mm/h, copertura) + F4 default lead >= adesso.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const src = fs.readFileSync(appPath(), 'utf8');

let failures = 0, checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 380) : ''}`);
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

const pure = grabBlock('//#pure# BEGIN nowcastStrip', '//#pure# END nowcastStrip');
const ctx = { Intl, Date, Math, Number, String, Array, Object, isFinite, NaN, RegExp };
vm.createContext(ctx);
vm.runInContext(pure, ctx);

console.log('A. F2 DECODIFICA PIXEL / GRIGLIA / HTML');
{
  const grid = { bounds: [504349.918, 4173378.794, 2278637.352, 6081022.777], width: 1183, height: 1272 };
  const p1 = ctx.nowcastStripPixel(grid, 45.0, 10.0);
  ok('A1: nowcastStripPixel(lat 45, lon 10) dentro la griglia EPSG:3857 (1183x1272)', p1 && p1.col > 0 && p1.col < 1183 && p1.row > 0 && p1.row < 1272, JSON.stringify(p1));
  ok('A2: fuori griglia -> null (lon -30, lat 20, input non numerico)', ctx.nowcastStripPixel(grid, 20, -30) === null && ctx.nowcastStripPixel(grid, null, 10) === null && ctx.nowcastStripPixel({}, 45, 10) === null);
  const leg = null; // fallback palette del renderer
  ok('A3: alpha 0 -> 0 (sotto 0,5 o fuori copertura); fascia 0,5-1 (alpha 165) -> 0,5',
    ctx.nowcastStripMmhFromRgba(0, 55, 100, 0, leg) === 0 &&
    Math.abs(ctx.nowcastStripMmhFromRgba(0, 55, 100, 165, leg) - 0.5) < 0.001 &&
    Math.abs(ctx.nowcastStripMmhFromRgba(0, 85, 136, 165, leg) - 0.5) < 0.001);
  ok('A4: palette a fasce (alpha 235): nodo 1 -> 1.0; nodo 2 -> 2.0; nodo 5 -> 5.0; nodo 10 -> 10.0',
    Math.abs(ctx.nowcastStripMmhFromRgba(0, 85, 136, 235, leg) - 1.0) < 0.001 &&
    Math.abs(ctx.nowcastStripMmhFromRgba(0, 124, 180, 235, leg) - 2.0) < 0.001 &&
    Math.abs(ctx.nowcastStripMmhFromRgba(0, 163, 224, 235, leg) - 5.0) < 0.001 &&
    Math.abs(ctx.nowcastStripMmhFromRgba(136, 221, 238, 235, leg) - 10.0) < 0.001);
  const items = [
    { lead: 5, valid: '2026-12-30T08:45:00Z', status: 'ok', mmh: 0.7 },   // 09:45 Roma, passato rispetto a 10:01
    { lead: 10, valid: '2026-12-30T08:50:00Z', status: 'dry', mmh: 0 },  // 09:50 passato
    { lead: 20, valid: '2026-12-30T09:05:00Z', status: 'ok', mmh: 1.24 },// 10:05 >= now 10:01 -> prossimo
    { lead: 25, valid: '2026-12-30T09:10:00Z', status: 'out', mmh: 0 },  // fuori copertura
    { lead: 30, valid: '2026-12-30T09:15:00Z', status: 'error', mmh: null },
    { lead: 35, valid: '2026-12-30T09:20:00Z', status: 'nomask', mmh: 0 }
  ];
  const now = Date.parse('2026-12-30T09:01:00Z');
  const idx = ctx.nowcastDefaultLeadIndex(items, now);
  ok('A5: nowcastDefaultLeadIndex = valid piu\' vicino ad adesso (indice 2, +20 min a 4 min), non +5 gia passato', idx === 2, String(idx));
  ok('A6: tutti passati -> ultimo indice; lista vuota -> 0', ctx.nowcastDefaultLeadIndex(items.slice(0, 2), now) === 1 && ctx.nowcastDefaultLeadIndex([], now) === 0);
  // 1.3.2.41 - orologio a :01 / :10 / :20 con slot 13:15 (lead +5 = osservato 13:15)
  const slotLeads = [5, 10, 15, 20, 25, 30].map(l => ({ lead: l, valid: new Date(Date.UTC(2026, 11, 30, 13, 15 + l)).toISOString().replace(/\.\d{3}Z$/, 'Z') }));
  const at = (hh, mm) => ctx.nowcastDefaultLeadIndex(slotLeads, Date.UTC(2026, 11, 30, hh, mm));
  ok('A6b: slot 13:15, orologio 13:16 (:01) -> +5 (13:20, osservato non deformato)',
    slotLeads[at(13, 16)].lead === 5, JSON.stringify(slotLeads[at(13, 16)]));
  ok('A6c: slot 13:15, orologio 13:25 (:10) -> +10 (13:25, adesso)',
    slotLeads[at(13, 25)].lead === 10, JSON.stringify(slotLeads[at(13, 25)]));
  ok('A6d: slot 13:15, orologio 13:26 -> +10 (13:25, 1 min fa) NON +15 (13:30, 4 min avanti)',
    slotLeads[at(13, 26)].lead === 10, JSON.stringify(slotLeads[at(13, 26)]));
  ok('A6e: slot 13:15, orologio 13:30 (:20) -> +15 (13:30, adesso)',
    slotLeads[at(13, 30)].lead === 15, JSON.stringify(slotLeads[at(13, 30)]));
  ok('A6f: slot 13:15, orologio 13:34 -> +20 (13:35, 1 min avanti) e 13:31 -> +15 (13:30)',
    slotLeads[at(13, 34)].lead === 20 && slotLeads[at(13, 31)].lead === 15);
  const html = ctx.nowcastStripBuildHtml({ items }, now);
  ok('A7: celle nowcast: lead/ora assoluta Europe/Roma, prossimo su +20, passati marcati, 0,7 e 1,2 mm/h',
    /data-lead="5"[\s\S]*?hourly-hh">\+5'/.test(html) && /hourly-nc-time">09:45</.test(html) &&
    /class="hourly-cell hourly-nc is-now" data-lead="20"[\s\S]*?now-tag">prossimo<\/span>[\s\S]*?hourly-nc-time">10:05</.test(html) &&
    /hourly-nc-past[\s\S]*?hourly-nc-val">0,7</.test(html) && /data-lead="20"[\s\S]*?hourly-nc-val">1,2</.test(html), html.slice(0, 300));
  ok('A8: fuori copertura radar dichiarato (mai 0.0); secco coperto <0,5 mm/h; errore frame n.d.; maschera assente copertura n.d.',
    /data-lead="25"[\s\S]*?fuori copertura radar/.test(html) && !/data-lead="25"[\s\S]*?0,0/.test(html) &&
    /data-lead="10"[\s\S]*?&lt;0,5<\/div><div class="hourly-rain">mm\/h/.test(html) &&
    /data-lead="30"[\s\S]*?n\.d\. \(frame non letto\)/.test(html) &&
    /data-lead="35"[\s\S]*?copertura n\.d\./.test(html));
  ok('A9: tooltip dichiara intensita istantanea non cumulo e unita mm/h',
    html.includes('(intensit') && html.includes('non cumulo') && html.includes('mm/h'));
}

console.log('\nB. F1 / F2 / F4 WIRING NEL CLIENT');
{
  const winFn = grabFunction('proHourlyWindowFor');
  const stripFn = grabFunction('proHourlyStripBuild');
  ok('B1: F1 proHourlyWindowFor ancora a now start=nowIdx+1 e proHourlyStripBuild usa intervallo H-1..H',
    /anchor = 'now'; start = nowIdx \+ 1;/.test(winFn) && /proHourlyIntervalLabel\(idx\)/.test(stripFn) &&
    /win\.anchor === 'now' && idx === win\.start/.test(stripFn));
  const rFn = grabFunction('renderHourlyStrip');
  ok('B2: F2 renderHourlyStrip devia sul nowcast nel prodotto nowcast (mai NWP)',
    /nowcastStripEnabled\(\)/.test(rFn) && /nowcastStripRender\(\)/.test(rFn));
  const loadFn = grabFunction('nowcastStripLoadSeries');
  ok('B3: F2 campiona i WebP server, decodifica mm/h con legenda, usa maschera del dato e cache per slot',
    /nowcastStripPixel/.test(loadFn) && /nowcastStripMmhFromRgba/.test(loadFn) &&
    /nowcastCoverageMaskLoad/.test(loadFn) && /data\/radar\//.test(loadFn) &&
    /mask_checked/.test(loadFn) && /nowcastStripCache/.test(grabFunction('nowcastStripRender')) &&
    /source_slot/.test(grabFunction('nowcastStripRender')));
  ok('B4: prodotto Nowcast: striscia riallineata su syncProductUI, nowcastShow, refresh dati; prodotto Off torna NWP',
    /renderHourlyStrip/.test(grabFunction('syncProductUI')) &&
    /renderHourlyStrip/.test(grabFunction('nowcastShow')) &&
    /renderHourlyStrip/.test(grabFunction('nowcastApplyFreshData')) &&
    /nowcastStripEnabled\(\)/.test(grabFunction('renderHourlyStrip')) &&
    /activeProductId === 'nowcast'/.test(grabFunction('nowcastStripEnabled')));
  ok('B5: default lead = valid piu\' vicino ad adesso in buildNowcastTimeline, nowcastTimelineActivate e nowcastShow',
    /nowcastDefaultLeadIndex\(syncTimeline, Date\.now\(\)\)/.test(grabFunction('buildNowcastTimeline')) &&
    /applySyncFrame\(syncIndex\)/.test(grabFunction('nowcastTimelineActivate')) &&
    /nowcastDefaultLeadIndex\(leads, Date\.now\(\)\)/.test(grabFunction('nowcastShow')));
}

console.log(`\nTOTAL ${checks} checks, ${failures} failures`);
if (failures) process.exit(1);
process.exit(0);
