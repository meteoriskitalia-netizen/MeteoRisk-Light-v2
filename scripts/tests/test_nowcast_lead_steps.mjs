#!/usr/bin/env node
// TEST 1.3.2.38 (BUILD 301) — NOWCAST FINO A +60 MINUTI (12 lead 5..60).
// Verifica il CONTRATTO CLIENT (leads[] dinamico, taglio duro a +60):
//   - payload di produzione 12 lead 5..60; un payload legacy 5..90 viene
//     filtrato dal client (nessun frame oltre +60);
//   - una lacuna (image:null) non rompe la lista/timeline;
//   - etichetta «+25 min · HH:MM» e ri-ancoraggio oltre +30;
//   - la legenda usa i numeri MISURATI (reliability_by_lead) fino a +60;
//   - il markup dichiara l'orizzonte di prodotto +60.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath } from './_app_path.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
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

// ---------- harness: solo le funzioni pure del blocco nowcast ----------
let pure = '';
pure += '\nvar nowcastState = { data: null, frame: 0 };';
for (const n of ['function nowcastLeadList', 'function nowcastLeads',
  'function nowcastFrameLabel', 'function nowcastLowReliability',
  'function nowcastCsiTxt', 'function nowcastReliabilityText',
  'function nowcastUpdateReliabilityNote', 'function nowcastReanchorWindow',
  'function nowcastUtcHHMM', 'function nowcastReanchorInfo']) {
  pure += '\n' + extractFn(n);
}
const noteEl = { textContent: '' };
const ctx = {
  nowcastState: { data: null, frame: 0 },
  document: { getElementById(id) { return id === 'nowcast-legend-note' ? noteEl : null; } },
  console,
};
vm.runInNewContext(pure, ctx);

// ---------- dati: 12 frame 5..60 (contratto 1.3.2.38) ----------
const leads = [];
for (let lead = 5; lead <= 60; lead += 5) {
  leads.push({
    lead_min: lead,
    step_min: 5,
    valid_time: new Date(Date.UTC(2026, 10, 25, 16, 15 + lead)).toISOString()
      .replace(/\.\d{3}Z$/, 'Z'),
    image: 'nowcast_lead' + String(lead).padStart(3, '0') + '.webp',
    official: [15, 30, 60].indexOf(lead) !== -1,
  });
}
const reliability = {
  schema: 'meteorisk.nowcast_reliability/1',
  cases: 24, days: 12, measured_on: '2026-11-25',
  method: 'stesso compute() della produzione (cascata/matching/decay/orografia spenti) contro SRI osservato',
  horizons: {
    30: { lead_min: 30, nowcast_csi: 0.5176, persistence_csi: 0.4583,
          nowcast_beats_persistence: true, low_reliability: false },
    60: { lead_min: 60, nowcast_csi: 0.4228, persistence_csi: 0.3435,
          nowcast_beats_persistence: true, low_reliability: false },
    90: { lead_min: 90, nowcast_csi: 0.2926, persistence_csi: 0.2852,
          nowcast_beats_persistence: true, low_reliability: false },
  },
};
const data = {
  available: true, source_slot: '2026-11-25T16:15:00Z',
  low_reliability_over_min: 60,
  truncation: { applied: true, max_lead_min: 60 },
  leads: leads,
  reliability_by_lead: reliability,
};

// ---------- 1. lista dinamica: 12 lead 5..60, taglio duro oltre +60 ----------
ctx.nowcastState.data = data;
const list = ctx.nowcastLeadList(data);
ok('12 lead 5..60 con immagine -> 12 voci', list.length === 12 && list[11].lead === 60);
ok('lead ordinati per lead_min', list.every((v, i, a) => i === 0 || a[i - 1].lead < v.lead));
const legacy = Object.assign({}, data, {
  truncation: { applied: true, max_lead_min: 90 },
  leads: leads.concat([65, 70, 75, 80, 85, 90].map((lead) => ({
    lead_min: lead, step_min: 5,
    valid_time: new Date(Date.UTC(2026, 10, 25, 16, 15 + lead)).toISOString().replace(/\.\d{3}Z$/, 'Z'),
    image: 'nowcast_lead' + String(lead).padStart(3, '0') + '.webp',
    official: false,
  }))),
});
const legacyList = ctx.nowcastLeadList(legacy);
ok('payload legacy 18 lead 5..90: il client scarta i lead > +60 (resta 12, nessun 65..90)',
  legacyList.length === 12 && legacyList[legacyList.length - 1].lead === 60 &&
  !legacyList.some(x => x.lead > 60));
const gapList = ctx.nowcastLeadList(Object.assign({}, data, {
  leads: leads.map(l => Object.assign({}, l, { image: null })),
}));
ok('tutti i lead senza immagine -> lista vuota (nessun crash)', gapList.length === 0);
const oneGap = ctx.nowcastLeadList(Object.assign({}, data, {
  leads: leads.map(l => l.lead_min === 25 ? Object.assign({}, l, { image: null }) : l),
}));
ok('una lacuna a +25 non rompe la lista (11 frame, +20 e +30 adiacenti)',
  oneGap.length === 11 && oneGap.some(x => x.lead === 20) && oneGap.some(x => x.lead === 30));

// ---------- 2. etichetta per frame ----------
const item25 = ctx.nowcastLeadList(data).find(x => x.lead === 25);
const label25 = ctx.nowcastFrameLabel(item25);
ok('etichetta +25: «+25 min · HH:MM»', /^\+25 min · \d{2}:\d{2}$/.test(label25), label25);
const item30 = ctx.nowcastLeadList(data).find(x => x.lead === 30);
ok('+30 ufficiale resta marcato', /· ufficiale$/.test(ctx.nowcastFrameLabel(item30)));
const item35 = ctx.nowcastLeadList(data).find(x => x.lead === 35);
ok('+35: «+35 min · HH:MM · ri-ancorato 16:15 UTC» (lead > 30)',
  /^\+35 min · \d{2}:\d{2} · ri-ancorato 16:15 UTC$/.test(ctx.nowcastFrameLabel(item35)),
  ctx.nowcastFrameLabel(item35));
ok('+30 NON e\' ri-ancorato', !/ri-ancorato/.test(ctx.nowcastFrameLabel(item30)));
ok('nessun lead 5..60 e\' «affidabilita\' bassa» (soglia 60)',
  list.every(it => !/affidabilità bassa/.test(ctx.nowcastFrameLabel(it))));
ok('nowcastLowReliability usa la soglia del server (60)',
  ctx.nowcastLowReliability(60) === false && ctx.nowcastLowReliability(61) === true);

// ---------- 3. legenda con i numeri misurati (fino a +60) ----------
const txt = ctx.nowcastReliabilityText(data);
ok('legenda cita +30 e +60 con i CSI misurati, NON +90',
  !!txt && txt.indexOf('a +30 min 0,52 contro 0,46') !== -1 &&
  txt.indexOf('a +60 min 0,42 contro 0,34') !== -1 &&
  txt.indexOf('+90 min') === -1, txt || 'null');
ok('legenda dichiara «Affidabilità misurata su casi storici» e il metodo (decay/orografia spenti)',
  !!txt && /^Affidabilità misurata su casi storici \(24 casi, 12 giornate, 2026-11-25\), nowcast deterministico, CSI contro persistenza:/.test(txt) &&
  txt.indexOf('Misura con decay/orografia spenti.') !== -1, txt || 'null');
ok('legenda dichiara che la frequenza ensemble non è una probabilità fisica calibrata',
  !!txt && /La frequenza ensemble \(vista manuale\) non è una probabilità fisica calibrata\./.test(txt), txt || 'null');
ok('legenda chiude col troncamento a +60 minuti',
  !!txt && /Il nowcast si ferma a \+60 minuti\.$/.test(txt), txt || 'null');
ok('la frase NON cita +90/+120/+150/+180, FSS, 31% o 41%',
  !!txt && !/\+90|\+120|\+150|\+180|FSS|31%|41%|PEGGIORE/.test(txt), txt || 'null');
ctx.nowcastState.data = data;
ctx.nowcastUpdateReliabilityNote();
ok('la nota DOM viene aggiornata con la frase misurata',
  noteEl.textContent === txt, noteEl.textContent);
ok('senza reliability_by_lead la frase resta quella statica',
  ctx.nowcastReliabilityText({ available: true, leads: leads }) === null);
ok('anche con payload legacy (max_lead_min 90) la frase si ferma a +60 e ignora +90',
  (function () {
    const t2 = ctx.nowcastReliabilityText(legacy);
    return !!t2 && t2.indexOf('a +30 min') !== -1 && t2.indexOf('a +60 min') !== -1 &&
      t2.indexOf('+90 min') === -1 && /si ferma a \+60 minuti/.test(t2);
  })());
const htmlNote = src.match(/id="nowcast-legend-note"[^>]*>([^<]*)</);
ok('il markup ha una frase statica coerente col troncamento a +60 (non «dopo 30 minuti cala»)',
  !!htmlNote && /nowcast si ferma a \+60 minuti/.test(htmlNote[1]) &&
  /oltre \+60 non viene pubblicato nulla/.test(htmlNote[1]) && !/dopo 30 minuti/.test(htmlNote[1]),
  htmlNote ? htmlNote[1] : 'mancante');

// ---------- 4. testi e limiti ----------
ok('l\'etichetta usa la soglia del server (low_reliability_over_min), non una costante 90',
  /low_reliability_over_min/.test(extractFn('function nowcastLowReliability')));
ok('nessun testo UI «5-90 min» / «5 a 90 minuti» / «5..90» nell\'help e nelle opzioni',
  !/Nowcast pioggia.*5-90 min/.test(src) && !/frame da 5 a 90 minuti/.test(src) &&
  !/\+5\.\.\+90 min/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
