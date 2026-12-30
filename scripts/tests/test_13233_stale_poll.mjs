#!/usr/bin/env node
// TEST 1.3.2.38 (BUILD 301) - staleness nowcast/radar globale (fix falso positivo banner):
//   A) VM con orologio simulato, fetch fake e timer fake:
//      - eta' nowcast da generated_at (non da source_slot): slot 32' fa + generated 2' fa -> nessun banner;
//      - payload davvero vecchio (generated 35' fa) -> banner ambra con pubblicazione E slot dati;
//      - il timer globale 5 min rilegge nowcast.json/latest.json/metadata.json e il banner sparisce;
//      - visibilitychange: hidden ferma il timer, visible rifetcha subito e riavvia il timer;
//      - server 404/errore: silenzioso, nessuna eccezione, stato precedente conservato.
//   B) statico: URL/cache no-store, REFRESH_MS 5 min, call-site nowcast con generated_at + slotIso.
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
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 360) : ''}`);
  if (!cond) failures++;
}
const flush = () => new Promise(r => setImmediate(r));
async function flushAll(n = 6) { for (let i = 0; i < n; i++) await flush(); }

const i0 = src.indexOf('const THRESHOLDS_MIN = {');
const i1 = src.indexOf('// 1.2.4.62 - TERZA VIA ESPLICITA');
const mod = src.slice(i0, i1);
ok('A0: modulo MRIStale estraibile (THRESHOLDS_MIN .. prima della ricerca citta)', i0 > 0 && i1 > i0 && mod.includes('function refreshSources') && mod.includes('visibilitychange'));

function makeEl(id, attrs = {}) {
  return {
    id, style: {}, hidden: true, textContent: '', innerHTML: '', title: '', attrs: { ...attrs },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    removeAttribute(k) { delete this.attrs[k]; },
    appendChild() {}, insertBefore() {}
  };
}
function makeCtx(nowMs) {
  const els = {
    'stale-banner': makeEl('stale-banner'),
    'stale-chip': makeEl('stale-chip'),
    'nowcast-client-badge': makeEl('nowcast-client-badge', { 'data-state': 'off' })
  };
  const body = { children: [], appendChild(el) { this.children.push(el); els[el.id] = el; } };
  const card = { parentNode: { insertBefore() { } } };
  const listeners = {};
  const document = {
    body, hidden: false,
    getElementById(id) { return els[id] || null; },
    createElement() { return makeEl(''); },
    querySelector(sel) { return sel === '.map-card' ? card : null; },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); }
  };
  const win = { nowcastClient: null };
  const payloads = {};
  const fetchCalls = [];
  const fetchOpts = [];
  let fetchMode = 'ok';
  async function fetchFake(url, opts) {
    fetchCalls.push(url);
    fetchOpts.push(opts || {});
    if (fetchMode === 'throw') throw new Error('offline');
    if (fetchMode === '404') return { ok: false, status: 404, json: async () => ({}) };
    const p = payloads[url];
    if (!p) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(p)) };
  }
  const intervals = new Map();
  let nextTimer = 1;
  function setIntervalFake(fn, ms) { const id = nextTimer++; intervals.set(id, { fn, ms }); return id; }
  function clearIntervalFake(id) { intervals.delete(id); }
  const ctx = {
    document, window: win, console, Date, Map, Math, isFinite, isNaN, parseFloat, String, Number, JSON, Promise,
    fetch: fetchFake, setInterval: setIntervalFake, clearInterval: clearIntervalFake, setTimeout, clearTimeout,
    NOW: nowMs, _els: els, _payloads: payloads, _fetchCalls: fetchCalls, _fetchOpts: fetchOpts, _intervals: intervals,
    _listeners: listeners, _setFetchMode(m) { fetchMode = m; }
  };
  vm.createContext(ctx);
  vm.runInContext('Date.now = function(){ return NOW; };', ctx);
  return ctx;
}
function setPayloads(c, nowIso, offsetsMin) {
  // offsetsMin: { nowcastSlot, nowcastGen, radar, meteo } minuti indietro rispetto a nowIso
  const base = Date.parse(nowIso);
  const iso = (m) => new Date(base - m * 60000).toISOString().replace('.000Z', 'Z');
  c._payloads['data/radar/nowcast.json'] = { source_slot: iso(offsetsMin.nowcastSlot), generated_at: iso(offsetsMin.nowcastGen) };
  c._payloads['data/radar/latest.json'] = { radar_timestamp: iso(offsetsMin.radar), generated_at: iso(offsetsMin.radar) };
  c._payloads['data/latest/metadata.json'] = { generated_at: iso(offsetsMin.meteo) };
}
function pollTimerId(c) {
  for (const [id, t] of c._intervals.entries()) if (t.ms === 300000) return id;
  return null;
}
function renderTimerId(c) {
  for (const [id, t] of c._intervals.entries()) if (t.ms === 30000) return id;
  return null;
}
async function triggerRefresh(c) {
  await vm.runInContext('refreshSources()', c);
  await flushAll();
}
async function fireVisibility(c, hidden) {
  c.document.hidden = hidden;
  for (const fn of (c._listeners.visibilitychange || [])) { try { fn(); } catch (e) {} }
  await flushAll();
}

console.log('A. VM orologio simulato - polling globale e banner');
// A1: falsa staleness da source_slot (32') ma generated_at recente (2') -> nessun banner
{
  const NOW = Date.parse('2026-12-30T11:12:00Z');
  const c = makeCtx(NOW);
  setPayloads(c, '2026-12-30T11:12:00Z', { nowcastSlot: 32, nowcastGen: 2, radar: 4, meteo: 127 });
  vm.runInContext(mod, c);
  await flushAll();
  const st = JSON.parse(vm.runInContext("JSON.stringify(sources.get('nowcast'))", c));
  const b = c._els['stale-banner'];
  ok('A1: slot nowcast 32 min ma generated_at 2 min -> NESSUN banner (eta da generated_at)',
    b.hidden === true && b.textContent === '' && st.tsMs === Date.parse('2026-12-30T11:10:00Z') &&
    st.slotIso === '2026-12-30T10:40:00Z', JSON.stringify(st));
  ok('A2: refreshSources legge i 3 payload con cache no-store (nowcast, latest, metadata)',
    c._fetchCalls.includes('data/radar/nowcast.json') && c._fetchCalls.includes('data/radar/latest.json') &&
    c._fetchCalls.includes('data/latest/metadata.json') &&
    c._fetchOpts.every(o => o && o.cache === 'no-store'));
  ok('A3: timer polling 5 min e timer render 30 s registrati; REFRESH_MS = 300000',
    vm.runInContext('window.MRIStale._test.REFRESH_MS', c) === 300000 && pollTimerId(c) !== null && renderTimerId(c) !== null);
}

// A4: payload davvero vecchio (generated 35') -> banner ambra con pubblicazione E slot
{
  const NOW = Date.parse('2026-12-30T11:47:00Z');
  const c = makeCtx(NOW);
  setPayloads(c, '2026-12-30T11:47:00Z', { nowcastSlot: 67, nowcastGen: 37, radar: 2, meteo: 2 });
  vm.runInContext(mod, c);
  await flushAll();
  const b = c._els['stale-banner'];
  ok('A4: nowcast generated 37 min fa (slot 67) -> banner ambra con testo pubblicato + slot dati',
    b.hidden === false && b.getAttribute('data-level') === 'amber' &&
    b.textContent === 'Nowcast del server fermo: pubblicato alle 11:10 UTC (37 min fa), slot dati 10:40 UTC \u2014 probabilit\u00e0 e nuvole non aggiornate.',
    b.textContent);
}

// A5: il timer globale 5 min rilegge payload aggiornato -> il banner sparisce
{
  const NOW = Date.parse('2026-12-30T11:47:00Z');
  const c = makeCtx(NOW);
  setPayloads(c, '2026-12-30T11:47:00Z', { nowcastSlot: 67, nowcastGen: 37, radar: 2, meteo: 2 });
  vm.runInContext(mod, c);
  await flushAll();
  const b = c._els['stale-banner'];
  const wasVisible = b.hidden === false;
  // il server pubblica un payload nuovo; l'orologio avanza di 5 min e scatta il timer globale
  const NEW_NOW = Date.parse('2026-12-30T11:52:00Z');
  c.NOW = NEW_NOW;
  const pid = pollTimerId(c);
  for (const [id, t] of c._intervals.entries()) {
    if (id === pid) { /* timer callback del polling */ }
  }
  // invoca il callback del timer 5 min (come farebbe setInterval)
  const timerFn = c._intervals.get(pid).fn;
  setPayloads(c, '2026-12-30T11:52:00Z', { nowcastSlot: 38, nowcastGen: 8, radar: 1, meteo: 1 });
  timerFn();
  await flushAll();
  ok('A5: al tick del timer 5 min con payload aggiornato il banner sparisce (senza reload ne prodotto Nowcast)',
    wasVisible === true && b.hidden === true && b.textContent === '', 'wasVisible=' + wasVisible + ' txt=' + b.textContent);
}

// A6: visibilitychange ferma il timer quando hidden, rifetcha e riavvia su visible
{
  const NOW = Date.parse('2026-12-30T11:12:00Z');
  const c = makeCtx(NOW);
  setPayloads(c, '2026-12-30T11:12:00Z', { nowcastSlot: 32, nowcastGen: 2, radar: 4, meteo: 127 });
  vm.runInContext(mod, c);
  await flushAll();
  const pid0 = pollTimerId(c);
  const fetches0 = c._fetchCalls.length;
  await fireVisibility(c, true);
  ok('A6: hidden -> polling fermato (timer 5 min rimosso)',
    pid0 !== null && pollTimerId(c) === null && !c._intervals.has(pid0));
  const fetchesHidden = c._fetchCalls.length;
  await fireVisibility(c, false);
  const pid1 = pollTimerId(c);
  ok('A7: visible -> refresh immediato (fetch aumentate) e nuovo timer 5 min riavviato',
    c._fetchCalls.length > fetchesHidden && pid1 !== null && pid1 !== pid0 && fetchesHidden === fetches0);
  const b = c._els['stale-banner'];
  ok('A8: al rientro con payload aggiornato il banner resta nascosto',
    b.hidden === true && b.textContent === '');
}

// A9: server giu / 404 silenzioso: nessuna eccezione, banner coerente con ultimo dato noto
{
  const NOW = Date.parse('2026-12-30T11:47:00Z');
  const c = makeCtx(NOW);
  setPayloads(c, '2026-12-30T11:47:00Z', { nowcastSlot: 67, nowcastGen: 37, radar: 2, meteo: 2 });
  vm.runInContext(mod, c);
  await flushAll();
  const b = c._els['stale-banner'];
  const beforeTxt = b.textContent;
  c._setFetchMode('404');
  let threw = false;
  try { await triggerRefresh(c); } catch (e) { threw = true; }
  c._setFetchMode('throw');
  try { await triggerRefresh(c); } catch (e) { threw = true; }
  ok('A9: 404/errore di rete: nessuna eccezione e il banner resta coerente con l ultimo timestamp noto',
    threw === false && b.hidden === false && b.textContent === beforeTxt, b.textContent);
}

// A10: timer nascosto non fa fetch (guard document.hidden nel callback)
{
  const NOW = Date.parse('2026-12-30T11:12:00Z');
  const c = makeCtx(NOW);
  setPayloads(c, '2026-12-30T11:12:00Z', { nowcastSlot: 32, nowcastGen: 2, radar: 4, meteo: 127 });
  vm.runInContext(mod, c);
  await flushAll();
  const pid = pollTimerId(c);
  c.document.hidden = true;
  const f0 = c._fetchCalls.length;
  c._intervals.get(pid).fn();
  await flushAll();
  ok('A10: callback del timer con pagina hidden non fa fetch', c._fetchCalls.length === f0);
}

console.log('\nB. Call-site e statica');
{
  ok('B1: nowcastLoad e nowcastApplyFreshData passano generated_at come eta e source_slot come slotIso',
    /MRIStale\.track\('nowcast',\s*\(_ncd && \(_ncd\.generated_at \|\| _ncd\.source_slot\)\)/.test(src) &&
    /_ncd\.source_slot\) \? \{ slotIso: _ncd\.source_slot \} : null/.test(src) &&
    /MRIStale\.track\('nowcast', d\.generated_at \|\| d\.source_slot \|\| null, 'Nowcast',\s*d\.source_slot \? \{ slotIso: d\.source_slot \} : null\)/.test(src));
  ok('B2: refreshSources usa cache no-store per i tre file e il timer globale e indipendente dal prodotto',
    /fetchJsonNoStore\('data\/radar\/nowcast\.json'\)/.test(src) &&
    /fetchJsonNoStore\('data\/radar\/latest\.json'\)/.test(src) &&
    /fetchJsonNoStore\('data\/latest\/metadata\.json'\)/.test(src) &&
    /\{ cache: 'no-store' \}/.test(src) &&
    /const REFRESH_MS = 5 \* 60 \* 1000;/.test(src) &&
    /window\.MRIStale = \{ track: track, render: render, ageText: ageText, refresh: refreshSources,/.test(src));
  ok('B3: visibilitychange ferma/riavvia il polling e rifetcha al ritorno visible',
    /document\.addEventListener\('visibilitychange', function \(\) \{[\s\S]{0,260}if \(document\.hidden\) \{ stopPoll\(\); \}[\s\S]{0,120}else \{ refreshSources\(\); startPoll\(\); \}/.test(src));
  ok('B4: soglie invariate (radar 45, nowcast 30, meteo 180); renderBanner usa lo slot solo come testo aggiuntivo',
    /BANNER_THRESHOLDS_MIN = \{\s*radar: 45,\s*nowcast: 30,\s*meteo: 180\s*\}/.test(src) &&
    /var nSlotMs = nowc\.slotIso \? parseTs\(nowc\.slotIso\) : null;/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori, ${checks} check)`);
process.exit(failures === 0 ? 0 : 1);
