#!/usr/bin/env node
// TEST 1.3.1.18 — RIGHE PHENOMENA: click -> centra la mappa.
// Estrae dal sorgente HTML le funzioni reali (scPhenomenaRowHtml, handler
// click, scFocusCandidate, scCenterOnCandidate, scTrackKey) e le esegue in un
// contesto vm con map mock e window SENZA map (riproduce il bug window.map:
// map e' let a livello di script, non proprieta' di window).
// Verifica:
//  A) con match: click seleziona/evidenzia la struttura, apre la timeline e
//     centra la mappa sulla posizione della struttura; secondo click NON
//     deseleziona (scFocusCandidate senza toggle); dettaglio togglato.
//  B) senza match: click centra la posizione osservata del badge (anchor),
//     nessuna selezione/timeline.
//  C) chiave stantia (struttura non piu' nel payload): fallback posizione badge.
//  D) handler idempotente (data-sc-click-bound) e nessun window.map.
'use strict';

import fs from 'fs';
import vm from 'vm';
import path from 'path';
import { fileURLToPath } from 'url';
import { appPath } from './_app_path.mjs';

const src = fs.readFileSync(appPath(), 'utf8');
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function extractFn(name) {
  const esc = name.replace(/[()]/g, (c) => '\\' + c);
  const re = new RegExp('function ' + esc + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}');
  const m = src.match(re);
  failFast(`${name}() non estratta`, !!m);
  return m[0];
}

const FNS = [
  'scFmtDec', 'scHaversineKm', 'scMatchBadgeCandidate', 'scTrackKey',
  'scPhenTrackName', 'scPhenStructureName', 'scPhenAnchorName', 'scPhenMatchText',
  'scPhenClockText', 'scPhenTimesText', 'scPhenomenaGlyph', 'scPhenomenaTypeLabel',
  'scPhenomenaStateLabel', 'scPhenomenaIsProxy', 'scPhenomenaDetailText',
  'scPhenomenaRowHtml', 'scFocusCandidate', 'scCenterOnCandidate',
  'scEnsurePhenomenaClickHandler',
];
const code = FNS.map(extractFn).join('\n');

function makeClassList() {
  const set = new Set();
  return {
    add: (c) => set.add(c),
    remove: (c) => set.delete(c),
    contains: (c) => set.has(c),
    toggle: (c) => { if (set.has(c)) { set.delete(c); return false; } set.add(c); return true; },
    values: () => Array.from(set),
  };
}

function makeDetail() {
  const cl = makeClassList();
  const detail = { open: false, toggles: 0, classList: cl };
  cl.toggle = (c) => {
    if (c === 'open') { detail.open = !detail.open; detail.toggles += 1; return detail.open; }
    return cl.toggle(c);
  };
  return detail;
}

function makeDataRow(key) {
  const cl = makeClassList();
  return {
    attrs: { 'data-sc-key': key },
    classList: cl,
    getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attrs, n) ? this.attrs[n] : null; },
  };
}

function makePhenRow(attrs) {
  const detail = makeDetail();
  return {
    attrs: attrs || {},
    detail,
    getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attrs, n) ? this.attrs[n] : null; },
    querySelector(sel) { return sel === '.sc-phenomena-detail' ? detail : null; },
  };
}

function makeBox() {
  const attrs = {};
  const listeners = [];
  return {
    attrs,
    listeners,
    getAttribute(n) { return Object.prototype.hasOwnProperty.call(attrs, n) ? attrs[n] : null; },
    setAttribute(n, v) { attrs[n] = String(v); },
    addEventListener(type, fn) { if (type === 'click') listeners.push(fn); },
    contains() { return true; },
    fireClick(row) {
      const e = { target: { closest: (sel) => (sel === '.sc-phenomena-row' ? row : null) } };
      for (const fn of listeners) fn(e);
    },
  };
}

function attrsFromRowHtml(html) {
  const m = html.match(/^<div class="sc-phenomena-row"([^>]*)>/);
  failFast('riga HTML senza div.sc-phenomena-row', !!m);
  const attrs = {};
  const re = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
  let x;
  while ((x = re.exec(m[1])) !== null) attrs[x[1]] = x[2].replace(/&quot;/g, '"');
  return attrs;
}

const badge = {
  id: 'VORTEX-cell-114', type: 'VORTEX', state: 'SUSPECT',
  position: [5.92614, 43.14788], area_id: 'cell-13',
  labels: ['tier SUSPECT', 'proxy riflettività'],
  evidence: { anchor: 'cell-13', track_type: 'cell', source: 'MLI' },
};
const candMatch = {
  structure_id: 'CS-2026-12-17T20-sto213', track_type: 'storm_object', track_id: 213,
  position: [5.92614, 43.17788], on_latest_frame: true,
};
const candFar = {
  structure_id: 'CS-2026-12-17T21-cel311', track_type: 'cell', track_id: 311,
  position: [5.92614, 44.0], on_latest_frame: true,
};

const boxes = {};
const dataRows = [makeDataRow('CS-2026-12-17T20-sto213'), makeDataRow('CS-2026-12-17T21-cel311')];
const calls = { timeline: [], logs: [], warns: [] };
let zoom = 8;
const mapCalls = { setView: [], panTo: [] };
const mapMock = {
  getZoom() { return zoom; },
  setView(ll, z) { mapCalls.setView.push({ ll: ll.slice(), z }); zoom = z; },
  panTo(ll) { mapCalls.panTo.push(ll.slice()); },
};
const sandbox = {
  window: {},   // window.map NON esiste: replica il difetto originale
  document: {
    querySelectorAll(sel) {
      if (String(sel).indexOf('.sc-item') >= 0) return dataRows;
      return [];
    },
  },
  scRadarEl(id) { return boxes[id] || null; },
  scRadarData: { structures: [candMatch, candFar], radar_timestamp: '2026-12-17T21:55:00Z' },
  scPhenomenaData: { radar_timestamp: '2026-12-17T21:45:00Z' },
  scSelectedTrackKey: null,
  scSelectedCandidate: null,
  scRenderTimeline(c) { calls.timeline.push(c); },
  map: mapMock,
  console: {
    log: (...a) => calls.logs.push(a.join(' ')),
    warn: (...a) => calls.warns.push(a.join(' ')),
    error: (...a) => calls.warns.push(a.join(' ')),
  },
};
vm.runInNewContext(code + '\nthis.__api = { scPhenomenaRowHtml, scEnsurePhenomenaClickHandler, scFocusCandidate };', sandbox);
const api = sandbox.__api;

// ---------- D. handler idempotente ----------
const box = makeBox();
boxes['live-sc-phenomena'] = box;
api.scEnsurePhenomenaClickHandler('live-sc-phenomena');
api.scEnsurePhenomenaClickHandler('live-sc-phenomena');
ok('D1: handler bindato una sola volta (data-sc-click-bound=1, 1 listener)',
  box.attrs['data-sc-click-bound'] === '1' && box.listeners.length === 1,
  `listeners=${box.listeners.length}`);
ok('D2: window.map resta undefined nel contesto (bug originale riprodotto)',
  sandbox.window.map === undefined && typeof mapMock === 'object');
const handlerSrc = extractFn('scEnsurePhenomenaClickHandler');
ok('D3: handler usa il guard lessicale typeof map !== \'undefined\' e non window.map',
  /typeof map !== 'undefined'/.test(handlerSrc) && !/window\.map/.test(handlerSrc));

// ---------- A. click CON match -> centra la struttura + selezione ----------
{
  const html = api.scPhenomenaRowHtml(badge, [candMatch, candFar]);
  const attrs = attrsFromRowHtml(html);
  ok('A1: riga con match porta data-phen-key della struttura e data-phen-pos del badge',
    attrs['data-phen-key'] === 'CS-2026-12-17T20-sto213' &&
    attrs['data-phen-pos'] === '5.92614,43.14788',
    JSON.stringify({ key: attrs['data-phen-key'], pos: attrs['data-phen-pos'] }));
  const row = makePhenRow(attrs);
  zoom = 8; mapCalls.setView.length = 0; mapCalls.panTo.length = 0;
  calls.timeline.length = 0;
  box.fireClick(row);
  const lastSet = mapCalls.setView[mapCalls.setView.length - 1];
  ok('A2: click con match centra la mappa sulla STRUTTURA (setView zoom 9)',
    !!lastSet && lastSet.ll[0] === 43.17788 && lastSet.ll[1] === 5.92614 && lastSet.z === 9,
    JSON.stringify(lastSet || null));
  ok('A3: click con match seleziona la struttura (scSelectedTrackKey, riga sc-selected, timeline)',
    sandbox.scSelectedTrackKey === 'CS-2026-12-17T20-sto213' &&
    dataRows[0].classList.contains('sc-selected') && !dataRows[1].classList.contains('sc-selected') &&
    calls.timeline.length === 1 && calls.timeline[0] === candMatch &&
    sandbox.scSelectedCandidate === candMatch);
  ok('A4: click con match apre il dettaglio (toggle open=true)', row.detail.open === true);
  // secondo click: NON deve deselezionare (scFocusCandidate senza toggle), e
  // a zoom 9 centra con panTo
  box.fireClick(row);
  ok('A5: secondo click con match: selezione mantenuta (nessun toggle) e panTo sulla struttura',
    sandbox.scSelectedTrackKey === 'CS-2026-12-17T20-sto213' &&
    mapCalls.panTo.length === 1 && mapCalls.panTo[0][0] === 43.17788 && mapCalls.panTo[0][1] === 5.92614 &&
    row.detail.open === false,
    JSON.stringify({ panTo: mapCalls.panTo, open: row.detail.open }));
}

// ---------- B. click SENZA match -> centra la posizione del badge ----------
{
  const html = api.scPhenomenaRowHtml(badge, [candFar]);
  const attrs = attrsFromRowHtml(html);
  ok('B1: riga senza match NON ha data-phen-key e dichiara nessuna struttura entro 10 km',
    !('data-phen-key' in attrs) && /nessuna struttura entro 10 km/.test(html) &&
    attrs['data-phen-pos'] === '5.92614,43.14788');
  const row = makePhenRow(attrs);
  sandbox.scSelectedTrackKey = 'CS-2026-12-17T21-cel311';
  sandbox.scSelectedCandidate = candFar;
  zoom = 8; mapCalls.setView.length = 0; mapCalls.panTo.length = 0;
  calls.timeline.length = 0;
  box.fireClick(row);
  const lastSet = mapCalls.setView[mapCalls.setView.length - 1];
  ok('B2: click senza match centra la posizione OSSERVATA del badge (setView zoom 9)',
    !!lastSet && lastSet.ll[0] === 43.14788 && lastSet.ll[1] === 5.92614 && lastSet.z === 9,
    JSON.stringify(lastSet || null));
  ok('B3: click senza match non cambia selezione ne\' timeline',
    sandbox.scSelectedTrackKey === 'CS-2026-12-17T21-cel311' && calls.timeline.length === 0);
  ok('B4: click senza match apre il dettaglio (toggle)', row.detail.open === true);
}

// ---------- C. chiave stantia -> fallback posizione badge ----------
{
  const row = makePhenRow({ 'data-phen-key': 'CS-NON-ESISTE', 'data-phen-pos': '5.92614,43.14788' });
  zoom = 8; mapCalls.setView.length = 0; mapCalls.panTo.length = 0;
  box.fireClick(row);
  const lastSet = mapCalls.setView[mapCalls.setView.length - 1];
  ok('C1: data-phen-key non trovata nel payload -> fallback posizione badge',
    !!lastSet && lastSet.ll[0] === 43.14788 && lastSet.ll[1] === 5.92614);
}

// ---------- E. nessuna eccezione, nessun warn ----------
ok('E1: nessuna eccezione/warn durante i click', calls.warns.length === 0, calls.warns.join(' | '));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
