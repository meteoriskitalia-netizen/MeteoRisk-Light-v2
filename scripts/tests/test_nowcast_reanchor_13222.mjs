#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - B3: RESET DEL NOWCAST A +30 (ri-ancoraggio).
//
// Contratto verificato (senza browser, funzioni REALI estratte dall'HTML):
//   A. REGOLA: lead <= 30 = previsione del run corrente; lead > 30 =
//      ri-ancorato all'osservazione piu' recente disponibile (finestra 30
//      dal payload `reanchor.window_min`, default 30). Etichetta frame
//      «ri-ancorato HH:MM UTC» con l'ora UTC dell'ancora del campo mostrato.
//   B. PAYLOAD -> CLIENT: `nowcastLeadList` porta reanchored/anchored_at/
//      reset_anchor_at (= valid_time - 30 min) per i 12 lead 35..90.
//   C. ETICHETTE: frame (+35..+90), vista intensita' e frequenza ensemble
//      (misura e incertezza restano), badge del regime, nota di legenda con
//      le misure del payload (20 ancore, 19 informative, sm20).
//   D. CLIENT N1: lead client 5..30 standard; 35..60 ri-ancorati allo slot
//      client L; lead server rimappati (valid_time > L+60) ri-ancorati allo
//      source_slot server.
//   E. REFRESH: si conserva il VALID_TIME del frame selezionato (non il lead):
//      lo stesso orario viene ri-ancorato con lead piu' corto (reset=refresh).
//   F. MARCATURE: badge/nota/pannello e testo opzione presenti; versione.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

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
const iso = ms => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');

// ---------- A. STATICI ----------
for (const fn of ['nowcastReanchorWindow', 'nowcastUtcHHMM', 'nowcastReanchorInfo',
  'nowcastReanchorText', 'nowcastUpdateReanchorBadge', 'nowcastUpdateReanchorNote',
  'nowcastNearestIndexByUnix']) {
  ok(`funzione presente: ${fn}()`, new RegExp('function ' + fn + '\\(').test(src));
}
ok('markup: badge #nowcast-reanchor-badge presente', /id="nowcast-reanchor-badge"/.test(src));
ok('markup: nota legenda #nowcast-reanchor-note presente con frase ri-ancorata',
  /id="nowcast-reanchor-note"[^>]*>[^<]*ri-ancorato[^<]*non una previsione a 60\/90 min/.test(src));
ok('markup: testo opzione #product-select dichiara il ri-ancoraggio oltre +30',
  /<option value="nowcast" title="[^"]*ri-ancorato all'ultima osservazione[^"]*"/.test(src));
ok('refresh: nowcastApplyFreshData conserva il valid_time (keepUnix), non il lead',
  /function nowcastApplyFreshData\(d\) \{[\s\S]*?keepUnix[\s\S]*?nowcastNearestIndexByUnix\(t, keepUnix\)/.test(src) &&
  !/function nowcastApplyFreshData\(d\) \{[\s\S]*?keepLead/.test(src));
ok('caption nowcast: dichiara il ri-ancoraggio oltre +30',
  src.indexOf("nowcastReanchorWindow(nowcastState.data) : 30) + ' min ri-ancorato all\\'ultima osservazione'") !== -1);
ok('timeline: buildNowcastTimeline copia reanchored/anchored_at/reset_anchor_at/client nel frame',
  /syncTimeline\.push\(\{[\s\S]*?reanchored: leads\[i\]\.reanchored === true,[\s\S]*?anchored_at: leads\[i\]\.anchored_at \|\| null,[\s\S]*?reset_anchor_at: leads\[i\]\.reset_anchor_at \|\| null,/.test(src));

// ---------- harness: funzioni reali del blocco nowcast ----------
let pure = '\n';
pure += 'var NOWCAST_CLIENT_LEADS = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60];\n';
pure += 'var nowcastState = { data: null, frame: 0, on: true };\n';
pure += 'var nowcastClient = { result: null, results: {}, state: "off" };\n';
pure += 'var ncProbThr = 0.5;\n';
for (const n of ['function nowcastReanchorWindow', 'function nowcastUtcHHMM',
  'function nowcastReanchorInfo', 'function nowcastLeadList', 'function nowcastFrameLabel',
  'function nowcastLowReliability', 'function nowcastCsiTxt',
  'function nowcastReliabilityForLead', 'function nowcastUpdateViewLabel',
  'function nowcastUpdateReanchorBadge', 'function nowcastReanchorText',
  'function nowcastUpdateReanchorNote', 'function nowcastNearestIndexByUnix',
  'function nowcastClientSlotIso', 'function nowcastClientSlotLabel',
  'function nowcastClientServerSlotMs', 'function nowcastClientLeads',
  'function ncProbThrText']) {
  pure += extractFn(n) + '\n';
}
function fakeEl() {
  return {
    textContent: '', innerText: '', title: '', style: {},
    attrs: {}, classes: {},
    classList: {
      toggle(c, on) { this._el.classes[c] = !!on; },
      add(c) { this._el.classes[c] = true; },
      remove(c) { this._el.classes[c] = false; },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
  };
}
const els = {};
for (const id of ['nc-view-label', 'nowcast-reanchor-badge', 'nowcast-reanchor-note']) {
  els[id] = fakeEl();
  els[id].classList._el = els[id];
}
const ctx = {
  nowcastState: null, nowcastClient: null, ncProbThr: 0.5, NOWCAST_CLIENT_LEADS: null,
  document: { getElementById(id) { return els[id] || null; } },
  console,
};
vm.runInNewContext(pure, ctx);
const ST = ctx.nowcastState;
const NC = ctx.nowcastClient;

// ---------- fixture payload (forma reale 18 lead, blocco reanchor) ----------
const SLOT = '2026-12-29T19:05:00Z';
const SLOT_MS = Date.parse(SLOT);
function makePayload(slotIso, withBlock) {
  const s = Date.parse(slotIso);
  const leads = [];
  for (let l = 5; l <= 90; l += 5) {
    const re = l > 30;
    const vt = s + l * 60000;
    leads.push({
      lead_min: l,
      valid_time: iso(vt),
      image: 'nowcast_lead' + String(l).padStart(3, '0') + '.webp',
      official: [15, 30, 60].includes(l),
      reanchored: re,
      anchored_at: re ? slotIso : null,
      reset_anchor_at: re ? iso(vt - 30 * 60000) : null,
      reliability: l === 30 ? { nowcast_csi: 0.5522, persistence_csi: 0.4583 } :
        (l === 60 ? { nowcast_csi: 0.4228, persistence_csi: 0.3435 } : null),
    });
  }
  const p = { available: true, source_slot: slotIso, leads };
  if (withBlock) {
    p.reanchor = {
      window_min: 30, applied: true, policy: 'latest_available_observation',
      anchor: slotIso,
      standard_leads: [5, 10, 15, 20, 25, 30],
      reanchored_leads: [35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90],
      measured: {
        anchors: 20, informative: 19, config: 'sm20 produzione 1.3.1.7',
        metric: 'CSI 0.5 mm/h',
        targets: {
          45: { continuous: 0.4019, reset: 0.6308, delta: 0.2289 },
          60: { continuous: 0.3148, reset: 0.4641, delta: 0.1493 },
          75: { continuous: 0.2531, reset: 0.3748, delta: 0.1217 },
          90: { continuous: 0.2509, reset: 0.3420, delta: 0.0911 },
        },
      },
    };
  }
  return p;
}
ST.data = makePayload(SLOT, true);

// ---------- B. lista lead: standard 5..30, ri-ancorati 35..90 ----------
const list = ctx.nowcastLeadList(ST.data);
ok('18 lead: 6 standard (5..30) + 12 ri-ancorati (35..90)',
  list.length === 18 &&
  list.filter(x => !x.reanchored).map(x => x.lead).join(',') === '5,10,15,20,25,30' &&
  list.filter(x => x.reanchored).map(x => x.lead).join(',') === '35,40,45,50,55,60,65,70,75,80,85,90');
const byLead = {}; for (const x of list) byLead[x.lead] = x;
ok('lead <=30: reanchored false, anchored_at e reset_anchor_at null',
  [5, 15, 30].every(l => byLead[l].reanchored === false && byLead[l].anchored_at === null &&
    byLead[l].reset_anchor_at === null));
ok('lead 35: reanchored true, anchored_at = source_slot, reset_anchor_at = valid_time - 30 min',
  byLead[35].reanchored === true && byLead[35].anchored_at === SLOT &&
  byLead[35].reset_anchor_at === '2026-12-29T19:10:00Z' &&
  byLead[35].valid === '2026-12-29T19:40:00Z', JSON.stringify(byLead[35]));
ok('lead 60: reset_anchor_at = 19:35 UTC (valid 20:05 - 30 min)',
  byLead[60].reset_anchor_at === '2026-12-29T19:35:00Z' &&
  byLead[60].valid === '2026-12-29T20:05:00Z');
ok('lead 90: anchored_at 19:05 UTC, reset_anchor_at 20:05 UTC',
  byLead[90].anchored_at === SLOT && byLead[90].reset_anchor_at === '2026-12-29T20:05:00Z');
ok('nowcastReanchorWindow legge window_min dal payload (default 30)',
  ctx.nowcastReanchorWindow(ST.data) === 30 && ctx.nowcastReanchorWindow({}) === 30 &&
  ctx.nowcastReanchorWindow({ reanchor: { window_min: 45 } }) === 45);
ok('nowcastUtcHHMM: 19:05 da ISO UTC, null su input invalido',
  ctx.nowcastUtcHHMM('2026-12-29T19:05:00Z') === '19:05' &&
  ctx.nowcastUtcHHMM('non-una-data') === null && ctx.nowcastUtcHHMM(null) === null);
// finestra dal payload: con window 45 il lead 45 e' ancora standard
const st45 = ctx.nowcastLeadList({ source_slot: SLOT, reanchor: { window_min: 45 },
  leads: ST.data.leads.map(l => Object.assign({}, l, { reanchored: false, anchored_at: null, reset_anchor_at: null })) });
ok('finestra 45 dal payload: lead 45 standard, 50..90 ri-ancorati',
  st45.find(x => x.lead === 45).reanchored === false &&
  st45.find(x => x.lead === 50).reanchored === true);

// ---------- C. etichette ----------
const info30 = ctx.nowcastReanchorInfo(byLead[30]);
const info35 = ctx.nowcastReanchorInfo(byLead[35]);
ok('reanchorInfo: null per +30, «ri-ancorato 19:05 UTC» per +35',
  info30 === null && info35 && info35.label === 'ri-ancorato 19:05 UTC' &&
  info35.anchorHHMM === '19:05' && info35.resetHHMM === '19:10' && info35.window === 30,
  JSON.stringify(info35));
const lbl30 = ctx.nowcastFrameLabel(byLead[30]);
const lbl35 = ctx.nowcastFrameLabel(byLead[35]);
const lbl60 = ctx.nowcastFrameLabel(byLead[60]);
ok('etichetta +30: nessun ri-ancorato, «ufficiale»', /^\+30 min · \d{2}:\d{2} · ufficiale$/.test(lbl30) && !/ri-ancorato/.test(lbl30), lbl30);
ok('etichetta +35: «+35 min · HH:MM · ri-ancorato 19:05 UTC»',
  /^\+35 min · \d{2}:\d{2} · ri-ancorato 19:05 UTC$/.test(lbl35), lbl35);
ok('etichetta +60: ri-ancorato 19:05 UTC e poi ufficiale',
  /^\+60 min · \d{2}:\d{2} · ri-ancorato 19:05 UTC · ufficiale$/.test(lbl60), lbl60);

ctx.nowcastUpdateViewLabel(byLead[30], 'intensity');
const vl30 = els['nc-view-label'].textContent;
ok('vista intensita +30: «Intensita prevista · +30 min · affidabilita ...» (nessun ri-ancorato)',
  vl30 === 'Intensità prevista · +30 min · affidabilità misurata su casi storici: CSI 0,55 contro 0,46 della persistenza' &&
  !/ri-ancorato/.test(vl30), vl30);
ok('badge a +30: nascosto (standard)', els['nowcast-reanchor-badge'].style.display === 'none' &&
  els['nowcast-reanchor-badge'].attrs['data-state'] === 'standard');
ctx.nowcastUpdateViewLabel(byLead[35], 'intensity');
const vl35 = els['nc-view-label'].textContent;
ok('vista intensita +35: «Intensita · +35 min · ri-ancorato 19:05 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min»',
  vl35 === 'Intensità · +35 min · ri-ancorato 19:05 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min', vl35);
ok('badge a +35: «ri-ancorato 19:05 UTC · oltre +30 min», data-state reanchored, titolo con reset 19:10 UTC',
  els['nowcast-reanchor-badge'].textContent === 'ri-ancorato 19:05 UTC · oltre +30 min' &&
  els['nowcast-reanchor-badge'].attrs['data-state'] === 'reanchored' &&
  els['nowcast-reanchor-badge'].style.display === 'inline-flex' &&
  /non è una previsione a 60\/90 min/.test(els['nowcast-reanchor-badge'].title) &&
  /19:10 UTC/.test(els['nowcast-reanchor-badge'].title), els['nowcast-reanchor-badge'].title);
ctx.nowcastUpdateViewLabel(byLead[60], 'intensity');
ok('vista intensita +60: ri-ancorato + affidabilita misurata in coda',
  els['nc-view-label'].textContent ===
  'Intensità · +60 min · ri-ancorato 19:05 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min · affidabilità misurata su casi storici: CSI 0,42 contro 0,34 della persistenza',
  els['nc-view-label'].textContent);
ctx.nowcastUpdateViewLabel(byLead[45], 'prob');
const vp45 = els['nc-view-label'].textContent;
ok('vista frequenza ensemble +45: ri-ancorato 19:05 UTC + frase incertezza, nessuna affidabilita',
  vp45 === 'Frequenza ensemble (20 membri) >0,5 mm/h · +45 min · ri-ancorato 19:05 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min · incertezza del moto, non probabilità fisica calibrata' &&
  !/affidabilità/.test(vp45), vp45);
ctx.nowcastUpdateViewLabel(byLead[20], 'prob');
ok('vista frequenza ensemble +20: standard (nessun ri-ancorato)',
  els['nc-view-label'].textContent === 'Frequenza ensemble (20 membri) >0,5 mm/h · +20 min · incertezza del moto, non probabilità fisica calibrata' &&
  els['nowcast-reanchor-badge'].style.display === 'none', els['nc-view-label'].textContent);

// nota di legenda con le misure del payload
const rt = ctx.nowcastReanchorText(ST.data);
ok('nota legenda: regola +30 e frase «non una previsione a 60/90 min»',
  rt.indexOf('Oltre +30 min il campo mostrato è un aggiornamento ri-ancorato all\'ultima osservazione, non una previsione a 60/90 min') === 0 &&
  rt.indexOf('«ri-ancorato HH:MM UTC»') !== -1, rt);
ok('nota legenda: misure dal payload (19/20 ancore sm20, CSI +45/+60/+75/+90)',
  rt.indexOf('19 ancore informative su 20 (sm20 produzione 1.3.1.7), CSI 0,5 mm/h: a +45 da 0,40 a 0,63, a +60 da 0,31 a 0,46, a +75 +0,12, a +90 +0,09.') !== -1, rt);
ctx.nowcastUpdateReanchorNote(ST.data);
ok('nota legenda DOM aggiornata da nowcastUpdateReanchorNote',
  els['nowcast-reanchor-note'].textContent === rt);
const rtNoBlock = ctx.nowcastReanchorText({ source_slot: SLOT });
ok('senza blocco reanchor: frase base, nessun numero inventato',
  rtNoBlock.indexOf('Oltre +30 min') === 0 && !/Misura/.test(rtNoBlock));

// ---------- D. client N1 + payload server rimappato ----------
ST.data = makePayload('2026-12-29T20:10:00Z', true);
const L = Date.parse('2026-12-29T20:20:00Z');
const urls = {}; for (const l of [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60]) urls[String(l)] = 'blob:' + l;
NC.result = { slotMs: L, slotIso: '2026-12-29T20:20:00Z', urls, bounds: {}, meta: { framesUsed: 6 } };
const comb = ctx.nowcastClientLeads(ctx.nowcastLeadList(ST.data));
const cb = {}; for (const x of comb) cb[x.lead] = x;
ok('combinata S=L-10: 16 frame (12 client 5..60 + 4 server rimappati 65..80)',
  comb.length === 16 && comb.map(x => x.lead).join(',') === '5,10,15,20,25,30,35,40,45,50,55,60,65,70,75,80');
ok('client 5..30: standard (ruolo previsione)',
  [5, 15, 30].every(l => cb[l].reanchored === false && cb[l].anchored_at === null && cb[l].reset_anchor_at === null));
ok('client 35..60: ri-ancorati allo slot client 20:20 UTC; +40 reset = 20:30 UTC',
  [35, 45, 60].every(l => cb[l].reanchored === true && cb[l].anchored_at === '2026-12-29T20:20:00Z') &&
  cb[40].reset_anchor_at === '2026-12-29T20:30:00Z' && cb[40].valid === '2026-12-29T21:00:00Z',
  JSON.stringify(cb[40]));
ok('server rimappati 65..80: ri-ancorati allo source_slot server 20:10 UTC',
  [65, 80].every(l => cb[l].reanchored === true && cb[l].anchored_at === '2026-12-29T20:10:00Z') &&
  cb[65].serverLead === 75 && cb[65].valid === '2026-12-29T21:25:00Z' &&
  cb[65].reset_anchor_at === '2026-12-29T20:55:00Z', JSON.stringify(cb[65]));
ok('etichetta client +40: ri-ancorato 20:20 UTC (ancora del frame N1) + N1 browser',
  /^\+40 min · \d{2}:\d{2} · ri-ancorato 20:20 UTC · N1 browser$/.test(ctx.nowcastFrameLabel(cb[40])),
  ctx.nowcastFrameLabel(cb[40]));
ok('etichetta server rimappato +65: ri-ancorato 20:10 UTC (ancora server)',
  /^\+65 min · \d{2}:\d{2} · ri-ancorato 20:10 UTC$/.test(ctx.nowcastFrameLabel(cb[65])),
  ctx.nowcastFrameLabel(cb[65]));

// ---------- E. refresh: stesso valid_time, lead piu' corto ----------
// payload vecchio slot 19:05: selezionato +60 (valid 20:05)
const oldP = makePayload('2026-12-29T19:05:00Z', true);
const oldLeads = ctx.nowcastLeadList(oldP);
const selUnix = Math.floor(Date.parse(oldLeads.find(x => x.lead === 60).valid) / 1000);
// payload nuovo slot 19:10: stessi 18 lead (5..90), il valid 20:05 ora e' +55
const newP = makePayload('2026-12-29T19:10:00Z', true);
const newLeads = ctx.nowcastLeadList(newP);
const idx = ctx.nowcastNearestIndexByUnix(newLeads, selUnix);
ok('refresh 19:05 -> 19:10: il frame +60 (20:05) resta lo stesso valid_time e diventa +55',
  idx === 10 && newLeads[idx].lead === 55 &&
  Date.parse(newLeads[idx].valid) === selUnix * 1000 &&
  newLeads[idx].anchored_at === '2026-12-29T19:10:00Z',
  `idx=${idx} lead=${newLeads[idx].lead} valid=${newLeads[idx].valid}`);
ok('refresh: il vecchio +5 (19:10, fuori dalla nuova timeline) cade sul primo frame 19:15',
  ctx.nowcastNearestIndexByUnix(newLeads, Math.floor((SLOT_MS + 5 * 60000) / 1000)) === 0 &&
  newLeads[0].lead === 5 && newLeads[0].valid === '2026-12-29T19:15:00Z');
ok('refresh: 18 lead con orari valid_time crescenti, nessun salto',
  newLeads.every((x, i) => i === 0 || Date.parse(newLeads[i - 1].valid) + 5 * 60000 === Date.parse(x.valid)));

// ---------- F. release / versione ----------
const verSrc = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');
ok('APP_VERSION = ' + APP_VER + ' (1.3.2.36), changelog attivo e storico B3 presenti',
  APP_VER === '1.3.2.36' && src.includes("const APP_VERSION = '1.3.2.36';") &&
  /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src) && /BUILD 299/.test(src) &&
  /\{ version: '1\.3\.2\.22', date: '2026-12-29', changes: \[/.test(src) && /B3 - RESET DEL NOWCAST/.test(src));
ok('VERSION head: 1.3.2.36 BUILD=299 APP_FILE=mri-light-1.3.2.36.html',
  /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(verSrc));
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
ok('sw.js CACHE_NAME = mri-1.3.2.36', swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';"));
ok('solo mri-light-1.3.2.36.html nella root (1.3.2.35 rimosso)',
  fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.36.html')) &&
  !fs.existsSync(path.join(REPO_ROOT, 'mri-light-1.3.2.35.html')));
// payload reale su disco (se aggiornato dal workflow): coerenza col contratto
const liveP = path.join(REPO_ROOT, 'data', 'radar', 'nowcast.json');
if (fs.existsSync(liveP)) {
  try {
    const jd = JSON.parse(fs.readFileSync(liveP, 'utf8'));
    if (jd && jd.reanchor) {
      const rl = ctx.nowcastLeadList(jd);
      ok('payload su disco con blocco reanchor: finestra 30 e lead >30 ri-ancorati',
        jd.reanchor.window_min === 30 &&
        rl.filter(x => x.lead > 30).every(x => x.reanchored === true) &&
        rl.filter(x => x.lead <= 30).every(x => x.reanchored === false));
    } else {
      console.log('  [INFO] data/radar/nowcast.json senza blocco reanchor (workflow non ancora ri-eseguito): contratto verificato su fixture');
    }
  } catch (e) { console.log('  [INFO] payload su disco non leggibile: ' + e.message); }
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
