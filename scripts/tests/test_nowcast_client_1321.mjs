#!/usr/bin/env node
// TEST 1.3.2.1 — NOWCAST CLIENT: timeline ancorata allo slot L + mappatura
// valid_time per lead server (probabilita'/ensemble, nuvole), stale > 2 slot.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const src = appHtml();
const APP_VER = appVersion();
let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` — ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function extractFn(name) {
  const base = name.replace('()', '');
  const esc = base.replace(/[()]/g, c => '\\' + c);
  const re = new RegExp(esc + '\\([^)]*\\) \\{[\\s\\S]*?\\n    \\}');
  const m = src.match(re);
  failFast(`${base}() non estratta`, !!m);
  return m[0];
}

// ---------- harness: funzioni reali del blocco nowcast/client ----------
let pure = '\n';
pure += 'var NOWCAST_CLIENT_LEADS = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60];\n';
pure += 'var nowcastState = { data: null };\n';
pure += 'var nowcastClient = { result: null, results: {}, state: "off" };\n';
for (const n of ['function nowcastLeadList', 'function nowcastClientSlotIso',
  'function nowcastClientSlotLabel', 'function nowcastClientServerSlotMs',
  'function nowcastClientServerLeadFor', 'function nowcastClientLeads',
  'function nowcastClientImageFor']) {
  pure += extractFn(n) + '\n';
}
const ctx = {
  nowcastState: null, nowcastClient: null, console,
  NOWCAST_CLIENT_LEADS: null,
};
vm.runInNewContext(pure, ctx);
const ST = ctx.nowcastState;
const NC = ctx.nowcastClient;

function makeBase(slotIso) {
  const s0 = Date.parse(slotIso);
  const leads = [];
  for (let l = 5; l <= 90; l += 5) {
    leads.push({
      lead_min: l,
      image: 'nowcast_lead' + String(l).padStart(3, '0') + '.webp',
      valid_time: new Date(s0 + l * 60000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
      official: [15, 30, 60].includes(l),
    });
  }
  return { source_slot: slotIso, leads };
}
function makeClient(slotIso) {
  const urls = {};
  for (const l of [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60]) urls[String(l)] = 'blob:' + l;
  return { slotMs: Date.parse(slotIso), slotIso: new Date(Date.parse(slotIso)).toISOString(), urls, bounds: { tag: 'B' }, meta: { framesUsed: 6 } };
}
function byLead(list) { const o = {}; for (const it of list) o[it.lead] = it; return o; }

// ===========================================================================
// 1) STATICI: il client attivo non richiede piu' slot server == slot client
// ===========================================================================
ok('APP_VERSION = versione attiva (' + APP_VER + ')', new RegExp("const APP_VERSION = '" + APP_VER.replace(/\./g, '\\.') + "';").test(src));
ok('StoreResult attiva sempre il risultato e ricostruisce la timeline',
  /nowcastClient\.result = result;\s*\n\s*if \(nowcastState\.on && nowcastState\.timelineActive\) \{\s*\n\s*nowcastClientRebuildTimeline\(prevUnix\);/.test(src) &&
  !/if \(srv === null \|\| result\.slotMs === srv\)/.test(src));
ok('nowcastClientImageFor (1.3.2.37): immagine N1 solo se il suo slot e\' piu\' recente del payload',
  /if \(srv2 !== null && r\.slotMs <= srv2\) return null;/.test(src) &&
  !/if \(srv !== null && r\.slotMs !== srv\) return null;/.test(src));
ok('nowcastLeads usa la lista combinata nowcastClientLeads',
  /function nowcastLeads\(\) \{[\s\S]*?if \(typeof nowcastClientLeads === 'function'\) return nowcastClientLeads\(base\);[\s\S]*?return base;/.test(src));
ok('nowcastClientLeads rimappa i lead server > L+60 per valid_time',
  /var rel = Math\.round\(\(v - L\) \/ 60000\);\s*\n\s*if \(rel > 60 && rel <= 240/.test(src) &&
  /image: b\.image, valid: b\.valid,\s*\n\s*official: !!\(b\.official \|\| \[15, 30, 60\]\.indexOf\(rel\) !== -1\),\s*\n\s*serverLead: b\.lead/.test(src));
ok('probabilita\'/ensemble restano server ma con mapping valid_time',
  /function ncProbResolve\(lead\) \{[\s\S]*?nowcastClientServerLeadFor\(lead\)[\s\S]*?var blk = \(ens\.leads \|\| \{\}\)\[String\(lead\)\]/.test(src) &&
  /function nowcastEffectiveView\(lead\) \{[\s\S]*?return \(nowcastViewMode === 'prob'\) \? 'prob' : 'intensity';/.test(src));
ok('nuvole restano server ma con mapping valid_time',
  /function nowcastCloudsName\(cl, lead\) \{[\s\S]*?nowcastClientServerLeadFor\(lead\)/.test(src));
ok('nowcastSlotLabel mostra lo slot del risultato client quando attivo',
  /function nowcastSlotLabel\(d\) \{[\s\S]*?nowcastClient\.result[\s\S]*?nowcastClientSlotIso\(nowcastClient\.result\.slotMs\)/.test(src));
ok('nowcastSrc e preload/refresh gestiscono i lead client senza WebP fittizi',
  /if \(item && item\.client\) \{\s*\n\s*var ci = \(typeof nowcastClientImageFor === 'function'\)/.test(src) &&
  /function nowcastPreload\(\) \{[\s\S]*?indexOf\('client:'\) === 0\)\) continue;/.test(src) &&
  /function nowcastRefreshImages\(cb\) \{[\s\S]*?serverLeads\.push\(leads\[si\]\);/.test(src));
ok('server allineato o piu\' recente: nowcastClientSyncToServerSlot scarta il risultato N1',
  /function nowcastClientSyncToServerSlot\(\) \{[\s\S]*?nowcastClient\.result\.slotMs <= srv[\s\S]*?client_not_newer_than_server/.test(src) &&
  /function nowcastClientLeads\(baseLeads\) \{[\s\S]*?if \(srv !== null && L <= srv\) return baseLeads;/.test(src));
ok('fallback silenzioso invariato (Server fallback, timeout 30000, coverage/leads incomplete)',
  /var NOWCAST_CLIENT_TIMEOUT_MS = 30000;/.test(src) &&
  /txt = 'Server \(fallback\)';/.test(src) &&
  /nowcastClientFailActive\('coverage_incomplete'/.test(src) &&
  /nowcastClientFailActive\('leads_incomplete'/.test(src));
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
ok('sw.js CACHE_NAME = mri-' + APP_VER, swSrc.indexOf("var CACHE_NAME = 'mri-" + APP_VER + "';") >= 0);
ok('VERSION head coerente con APP_FILE attivo',
  fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8').split(/\r?\n/).slice(0, 4).join('|') ===
  'VERSION=' + APP_VER + '|BUILD=' + (fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8').match(/^BUILD=(\d+)$/m) || [])[1] + '|DATE=' + (fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8').match(/^DATE=(\d{4}-\d{2}-\d{2})$/m) || [])[1] + '|APP_FILE=mri-light-' + APP_VER + '.html');

// ===========================================================================
// 2) CASO REALE: payload server 20:10, risultato client 20:20 (2 slot avanti)
// ===========================================================================
ST.data = makeBase('2026-12-19T20:10:00Z');
NC.result = makeClient('2026-12-19T20:20:00Z');
const base = ctx.nowcastLeadList(ST.data);
ok('base server: 18 lead 5..90', base.length === 18 && base[0].lead === 5 && base[17].lead === 90);
const comb = ctx.nowcastClientLeads(base);
const cl = byLead(comb);
ok('combinata (S=L-10): 16 frame = 12 client (5..60) + 4 server rimappati (65..80)',
  comb.length === 16 && comb[0].lead === 5 && comb[15].lead === 80 &&
  comb.map(x => x.lead).join(',') === '5,10,15,20,25,30,35,40,45,50,55,60,65,70,75,80',
  comb.map(x => x.lead).join(','));
// 1.3.2.7 - i lead calcolati nel browser NON sono ufficiali (official:false), anche 15/30/60.
ok('lead client 5..60: marcati client, valid = L+lead, official:false (1.3.2.7)',
  [5, 15, 30, 45, 60].every(l => cl[l] && cl[l].client === true && cl[l].official === false) &&
  cl[5].valid.startsWith('2026-12-19T20:25:00') && cl[60].valid.startsWith('2026-12-19T21:20:00') &&
  cl[5].image === 'client:5' && cl[60].image === 'client:60');
ok('lead server rimappati 65..80: immagine del lead server con lo stesso valid_time',
  cl[65].image === 'nowcast_lead075.webp' && cl[65].valid.startsWith('2026-12-19T21:25:00') &&
  cl[80].image === 'nowcast_lead090.webp' && cl[80].valid.startsWith('2026-12-19T21:40:00') &&
  cl[65].client === undefined && cl[65].serverLead === 75 && cl[80].serverLead === 90);
// 1.3.2.36 - B3: oltre +30 ri-ancorato (ancora = slot del frame mostrato)
ok('client 5..30 standard, 35..60 ri-ancorati allo slot client 20:20 UTC',
  [5, 10, 15, 20, 25, 30].every(l => cl[l].reanchored === false && cl[l].anchored_at === null) &&
  [35, 40, 45, 50, 55, 60].every(l => cl[l].reanchored === true &&
    Date.parse(cl[l].anchored_at) === Date.parse('2026-12-19T20:20:00Z')) &&
  cl[35].reset_anchor_at === '2026-12-19T20:25:00Z');
ok('server rimappati 65..80 ri-ancorati allo source_slot server 20:10 UTC',
  [65, 70, 75, 80].every(l => cl[l].reanchored === true &&
    Date.parse(cl[l].anchored_at) === Date.parse('2026-12-19T20:10:00Z')) &&
  cl[65].reset_anchor_at === '2026-12-19T20:55:00Z');
ok('ordine stretto per lead e valid_time crescenti',
  comb.every((x, i) => i === 0 || comb[i - 1].lead < x.lead) &&
  comb.every((x, i) => i === 0 || Date.parse(comb[i - 1].valid) <= Date.parse(x.valid)));
ok('nessun lead oltre il massimo valido del payload server (+85/+90 non esistono)',
  !cl[85] && !cl[90]);

// mappatura lead mostrato -> lead server (valid_time)
ok('mapping: +5 mostrato (L+5=20:25) -> lead server 15',
  ctx.nowcastClientServerLeadFor(5) === 15);
ok('mapping: +50 mostrato (21:10) -> lead server 60 (ensemble/probabilita\')',
  ctx.nowcastClientServerLeadFor(50) === 60);
ok('mapping: +60 mostrato (21:20) -> lead server 70',
  ctx.nowcastClientServerLeadFor(60) === 70);
ok('mapping: +65 mostrato (21:25) -> lead server 75 (nuvola)',
  ctx.nowcastClientServerLeadFor(65) === 75);
ok('mapping: +90 mostrato (21:50) oltre payload server -> null (nota dichiarata)',
  ctx.nowcastClientServerLeadFor(90) === null);

// immagine: client per 5..60, server per 65..80, null oltre/stantio
ok('nowcastClientImageFor: +5 e +60 blob client, +65 null (resta server)',
  (ctx.nowcastClientImageFor(cl[5]) || {}).url === 'blob:5' &&
  (ctx.nowcastClientImageFor(cl[60]) || {}).url === 'blob:60' &&
  ctx.nowcastClientImageFor(cl[65]) === null);

// ===========================================================================
// 3) CASO 1 SLOT DI LAG: S=20:15, L=20:20 -> 18 frame (5..60 client + 65..85)
// ===========================================================================
ST.data = makeBase('2026-12-19T20:15:00Z');
NC.result = makeClient('2026-12-19T20:20:00Z');
const comb5 = ctx.nowcastClientLeads(ctx.nowcastLeadList(ST.data));
ok('combinata (S=L-5): 17 frame 5..60 client + 65..85 server (lead server 70..90)',
  comb5.length === 17 && comb5[12].lead === 65 && comb5[16].lead === 85 &&
  comb5[12].image === 'nowcast_lead070.webp' && comb5[16].image === 'nowcast_lead090.webp' &&
  comb5.map(x => x.lead).join(',') === '5,10,15,20,25,30,35,40,45,50,55,60,65,70,75,80,85',
  comb5.map(x => x.lead).join(','));
ok('mapping S=L-5: +50 -> server 55, +65 -> server 70, +85 -> server 90',
  ctx.nowcastClientServerLeadFor(50) === 55 && ctx.nowcastClientServerLeadFor(65) === 70 &&
  ctx.nowcastClientServerLeadFor(85) === 90);

// ===========================================================================
// 4) CASO ALLINEATO (1.3.2.37 server-first): S=L -> timeline del server (18
//    WebP 5..90), N1 non mostrato; S>L idem.
// ===========================================================================
ST.data = makeBase('2026-12-19T20:20:00Z');
NC.result = makeClient('2026-12-19T20:20:00Z');
const combA = ctx.nowcastClientLeads(ctx.nowcastLeadList(ST.data));
ok('combinata (S=L): server-first -> 18 frame 5..90 tutti WebP del server (nessun lead client)',
  combA.length === 18 && combA[0].lead === 5 && combA[17].lead === 90 &&
  combA.every(x => !x.client && /^nowcast_lead\d+\.webp$/.test(x.image)),
  combA.slice(0, 2).map(x => x.image).join(','));
ok('S=L: immagine N1 non usata (nowcastClientImageFor null -> WebP server)',
  ctx.nowcastClientImageFor({ lead: 5 }) === null && ctx.nowcastClientImageFor({ lead: 60 }) === null);
ok('mapping S=L: identita\' (65 -> 65, 50 -> 50)',
  ctx.nowcastClientServerLeadFor(65) === 65 && ctx.nowcastClientServerLeadFor(50) === 50);
ST.data = makeBase('2026-12-19T20:25:00Z');
NC.result = makeClient('2026-12-19T20:20:00Z');
const combB = ctx.nowcastClientLeads(ctx.nowcastLeadList(ST.data));
ok('S>L (server piu\' recente del client): timeline del server 18 frame 5..90',
  combB.length === 18 && combB.every(x => !x.client) && ctx.nowcastClientImageFor({ lead: 5 }) === null);

// ===========================================================================
// 5) STALE: payload server > 2 slot avanti al risultato client -> base server
// ===========================================================================
ST.data = makeBase('2026-12-19T20:35:00Z');
NC.result = makeClient('2026-12-19T20:20:00Z');
const combS = ctx.nowcastClientLeads(ctx.nowcastLeadList(ST.data));
ok('client piu\' vecchio di 2 slot: timeline torna quella server (18 lead 5..90)',
  combS.length === 18 && combS[0].lead === 5 && combS[17].lead === 90 &&
  combS.every(x => !x.client && !/^client:/.test(x.image)));
ok('client stantio: nowcastClientImageFor null (nessuna immagine vecchia)',
  ctx.nowcastClientImageFor({ lead: 5 }) === null && ctx.nowcastClientImageFor({ lead: 60 }) === null);

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
