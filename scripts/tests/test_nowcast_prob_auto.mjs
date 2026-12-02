#!/usr/bin/env node
// TEST 1.3.0.93 — VISTA PROBABILISTICA AUTOMATICA DEL NOWCAST.
//
// Contratto verificato (senza browser, sulle funzioni REALI estratte dall'HTML):
//   - fino a +45 min la vista effettiva e' INTENSITA'; da +50 in poi PROBABILITA';
//   - una vista forzata dall'utente resta quella su tutti i lead;
//   - l'etichetta sopra la mappa dice SEMPRE cosa si guarda, con la virgola
//     decimale (0,5 mm/h) e «affidabilità misurata» nella vista probabilità;
//   - la soglia di default e' 0,5 mm/h; la risoluzione dell'immagine usa il
//     payload (`ensemble.leads[L].images`), non un nome costruito a mano:
//     a +60 con 0,5 -> nowcast_prob060.webp, con 5 -> nowcast_prob060_t5.webp;
//   - il markup ha Auto/Intensità/Probabilità, le 5 soglie 0,5/2/5/10/20,
//     l'etichetta #nc-view-label e le DUE legende (mm/h e 0-100%).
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

// ---------- harness: funzioni pure del blocco nowcast ----------
let pure = '';
pure += '\nvar nowcastState = { data: null, frame: 0, on: true };';
pure += '\nvar ncProbThr = 0.5;';
pure += '\nvar ncProbData = null;';
pure += '\nvar NC_PROB_FROM_MIN = 45;';
for (const n of ['function nowcastEffectiveView', 'function ncProbThrKey',
  'function ncProbThrText', 'function ncProbResolve',
  'function nowcastUpdateViewLabel']) {
  pure += '\n' + extractFn(n);
}
const labelEl = { textContent: '', style: {}, classList: { toggle() {} } };
const ctx = {
  nowcastState: { data: null, frame: 0, on: true },
  ncProbThr: 0.5,
  document: { getElementById(id) { return id === 'nc-view-label' ? labelEl : null; } },
  console,
};
vm.runInNewContext(pure, ctx);

// ---------- 1. soglia automatica ----------
ctx.nowcastState.on = true;
ctx.nowcastViewMode = 'auto';
ok('auto: +5 intensità', ctx.nowcastEffectiveView(5) === 'intensity');
ok('auto: +15 intensità', ctx.nowcastEffectiveView(15) === 'intensity');
ok('auto: +45 intensità (ultimo lead deterministico)', ctx.nowcastEffectiveView(45) === 'intensity');
ok('auto: +50 probabilità (primo lead probabilistico)', ctx.nowcastEffectiveView(50) === 'prob');
ok('auto: +60 probabilità', ctx.nowcastEffectiveView(60) === 'prob');
ok('auto: +90 probabilità', ctx.nowcastEffectiveView(90) === 'prob');

ctx.nowcastViewMode = 'prob';
ok('forzata prob: +15 probabilità', ctx.nowcastEffectiveView(15) === 'prob');
ok('forzata prob: +45 probabilità', ctx.nowcastEffectiveView(45) === 'prob');
ctx.nowcastViewMode = 'intensity';
ok('forzata intensità: +60 intensità', ctx.nowcastEffectiveView(60) === 'intensity');
ok('forzata intensità: +90 intensità', ctx.nowcastEffectiveView(90) === 'intensity');
ctx.nowcastViewMode = 'auto';

// ---------- 2. etichetta sopra la mappa ----------
const item15 = { lead: 15 }, item45 = { lead: 45 },
      item60 = { lead: 60 }, item75 = { lead: 75 }, item90 = { lead: 90 };
ctx.nowcastUpdateViewLabel(item15, 'intensity');
ok('etichetta +15: «Intensità prevista · +15 min»',
  labelEl.textContent === 'Intensità prevista · +15 min', labelEl.textContent);
ctx.nowcastUpdateViewLabel(item45, 'intensity');
ok('etichetta +45: intensità, non probabilità',
  labelEl.textContent === 'Intensità prevista · +45 min', labelEl.textContent);
ctx.nowcastUpdateViewLabel(item60, 'prob');
ok('etichetta +60: «Probabilità di pioggia >0,5 mm/h · +60 min · affidabilità misurata»',
  labelEl.textContent ===
  'Probabilità di pioggia >0,5 mm/h · +60 min · affidabilità misurata',
  labelEl.textContent);
ctx.nowcastUpdateViewLabel(item75, 'prob');
ok('etichetta +75 con virgola decimale e «affidabilità misurata»',
  /^Probabilità di pioggia >0,5 mm\/h · \+75 min · affidabilità misurata$/
    .test(labelEl.textContent), labelEl.textContent);
ctx.nowcastUpdateViewLabel(item90, 'prob');
ok('etichetta +90 resta probabilistica',
  /^Probabilità di pioggia >0,5 mm\/h · \+90 min/.test(labelEl.textContent),
  labelEl.textContent);

// ---------- 3. risoluzione immagine dal payload (18 lead x 5 soglie) ----------
const leads = {};
const thresholds = [[0.5, ''], [2, '_t2'], [5, '_t5'], [10, '_t10'], [20, '_t20']];
for (let lead = 5; lead <= 90; lead += 5) {
  const imgs = {};
  for (const [thr, suffix] of thresholds) {
    const key = 'prob_' + String(Number(thr).toFixed(1)).replace('.', 'p');
    imgs[key] = 'nowcast_prob' + String(lead).padStart(3, '0') + suffix + '.webp';
  }
  leads[String(lead)] = { images: imgs, applied: true };
}
ctx.nowcastState.data = {
  available: true,
  grid: { bounds: [504349.918, 4173378.794, 2278637.352, 6081022.777] },
  ensemble: { applied: true, leads: leads },
};
ctx.ncProbThr = 0.5;
let r = ctx.ncProbResolve(60);
ok('+60, soglia default 0,5 -> nowcast_prob060.webp',
  r.name === 'nowcast_prob060.webp' && r.thr === 0.5 && r.exact === true, JSON.stringify(r));
ctx.ncProbThr = 5;
r = ctx.ncProbResolve(60);
ok('+60, soglia 5 -> nowcast_prob060_t5.webp',
  r.name === 'nowcast_prob060_t5.webp' && r.thr === 5 && r.exact === true, JSON.stringify(r));
ctx.ncProbThr = 20;
r = ctx.ncProbResolve(90);
ok('+90, soglia 20 -> nowcast_prob090_t20.webp',
  r.name === 'nowcast_prob090_t20.webp' && r.thr === 20 && r.exact === true, JSON.stringify(r));
ctx.ncProbThr = 0.5;
r = ctx.ncProbResolve(45);
ok('+45, soglia default -> nowcast_prob045.webp (immagine disponibile anche se la vista e\' intensità)',
  r.name === 'nowcast_prob045.webp', JSON.stringify(r));
// soglia non disponibile nel payload -> si dichiara la piu' vicina
ctx.nowcastState.data.ensemble.leads['60'].images = { prob_0p5: 'nowcast_prob060.webp' };
ctx.ncProbThr = 10;
r = ctx.ncProbResolve(60);
ok('soglia assente -> usa la più vicina e lo dichiara (exact:false)',
  r.name === 'nowcast_prob060.webp' && r.exact === false && r.thr === 0.5, JSON.stringify(r));
// ensemble spento -> nessuna immagine, motivo esplicito
ctx.nowcastState.data.ensemble = { applied: false, null_reason: 'disabled_by_config' };
r = ctx.ncProbResolve(60);
ok('ensemble spento -> name null con motivo',
  r.name === null && r.reason === 'disabled_by_config', JSON.stringify(r));

// ---------- 4. markup ----------
ok('esiste #nc-view-label sopra la mappa', /id="nc-view-label"/.test(src));
ok('tre pulsanti di vista: Auto + Intensità + Probabilità',
  /id="nc-view-auto"/.test(src) && /id="nc-view-intensity"/.test(src) &&
  /id="nc-view-prob"/.test(src));
ok('Auto è il default (classe on su #nc-view-auto)',
  /id="nc-view-auto"[^>]*class="nc-prob-btn on"|class="nc-prob-btn on"[^>]*id="nc-view-auto"/.test(src));
ok('5 soglie selezionabili 0,5/2/5/10/20',
  ['0.5', '2', '5', '10', '20'].every(t => src.indexOf('data-thr="' + t + '"') !== -1));
ok('0,5 mm/h è la soglia di default (classe on)',
  /data-thr="0.5"[^>]*class="nc-prob-btn on"|class="nc-prob-btn on"[^>]*data-thr="0.5"/.test(src));
ok('rimosso il selettore lead separato «Entro»', !/id="ncprob-lead-row"/.test(src));
ok('legenda intensità (mm/h) presente', /id="nowcast-legend-intensity"/.test(src));
ok('legenda probabilità 0-100% presente', /id="nowcast-legend-prob"/.test(src) &&
  /id="nc-prob-legend-ramp"/.test(src));
ok('il cambio di vista è esplicito (flash dell\'etichetta)',
  /function nowcastFlashViewLabel/.test(src) && /nc-view-flash/.test(src));
ok('la vista è applicata a OGNI frame (nowcastApplyFrame -> nowcastApplyView)',
  /nowcastApplyView\(leads\[nowcastState\.frame\]\)/.test(src));
ok('il default del client è auto',
  /var nowcastViewMode = 'auto'/.test(src));
ok('la soglia di default del client è 0,5',
  /ncProbThr = 0\.5/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
