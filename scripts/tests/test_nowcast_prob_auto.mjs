#!/usr/bin/env node
// TEST 1.3.2.10 — VISTA MANUALE DEL NOWCAST (sostituisce l'Auto di 1.3.0.93).
//
// Contratto verificato (senza browser, sulle funzioni REALI estratte dall'HTML):
//   - DEFAULT = INTENSITA' su TUTTI i lead (5..90): nessuno switch automatico
//     a +45 (NC_PROB_FROM_MIN e il pulsante Auto non esistono piu');
//   - la vista "Frequenza ensemble (20 membri)" (ex Probabilita') e' un toggle
//     MANUALE: ora si resta su tutti i lead (nessun cambio da solo col lead);
//   - l'etichetta sopra la mappa dice SEMPRE cosa si guarda: in intensita'
//     «Intensità prevista · +N min» (+ affidabilità misurata su casi storici
//     SOLO per i lead con dato nel payload, 30/60/90); nella frequenza ensemble
//     «Frequenza ensemble (20 membri) >X mm/h · +N min · incertezza del moto,
//     non probabilità fisica calibrata» — MAI «affidabilità misurata»;
//   - la risoluzione dell'immagine usa il payload (`ensemble.leads[L].images`),
//     non un nome costruito a mano: a +60 con 0,5 -> nowcast_prob060.webp,
//     con 5 -> nowcast_prob060_t5.webp;
//   - il markup ha Intensità (default, classe on) + Frequenza ensemble (20 membri),
//     le 5 soglie 0,5/2/5/10/20, l'etichetta #nc-view-label e le DUE legende
//     (mm/h e frequenza 0-100% con la dichiarazione onesta).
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
pure += '\nvar nowcastViewMode = ' + (/var nowcastViewMode = '[a-z]+';/.exec(src) || [])[0]
  .replace('var nowcastViewMode = ', '').replace(';', '') + ';';
for (const n of ['function nowcastEffectiveView', 'function ncProbThrKey',
  'function ncProbThrText', 'function ncProbResolve',
  'function nowcastCsiTxt', 'function nowcastReliabilityForLead',
  'function nowcastUpdateViewLabel', 'function nowcastReanchorWindow',
  'function nowcastUtcHHMM', 'function nowcastReanchorInfo']) {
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

// ---------- 1. default intensità su tutti i lead; prob solo manuale ----------
ok('default del client = Intensità', ctx.nowcastViewMode === 'intensity');
const ALL = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90];
ok('default: +5…+90 TUTTI intensità (nessun auto-switch a +45/+50)',
  ALL.every(l => ctx.nowcastEffectiveView(l) === 'intensity'));
ok('nessuna soglia automatica NC_PROB_FROM_MIN nel sorgente', !/NC_PROB_FROM_MIN/.test(src));
ok('nessun ramo auto in nowcastEffectiveView',
  !/nowcastViewMode === 'auto'/.test(src) && !/Number\(lead\) >/.test(src));
ctx.nowcastViewMode = 'prob';
ok('scelta manuale prob: +5…+90 TUTTI frequenza ensemble',
  ALL.every(l => ctx.nowcastEffectiveView(l) === 'prob'));
ctx.nowcastViewMode = 'intensity';

// ---------- 2. etichetta sopra la mappa ----------
const ANCH = '2026-12-20T18:00:00Z';
const item15 = { lead: 15 }, item30 = { lead: 30 },
      item45 = { lead: 45, anchored_at: ANCH }, item50 = { lead: 50, anchored_at: ANCH },
      item60 = { lead: 60, anchored_at: ANCH }, item75 = { lead: 75, anchored_at: ANCH },
      item90 = { lead: 90, anchored_at: ANCH };
// 1.3.2.26 - B3: oltre +30 il frame e' ri-ancorato (ancora 18:00 UTC)
const RQ = ' · ri-ancorato 18:00 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min';
ctx.nowcastUpdateViewLabel(item15, 'intensity');
ok('etichetta +15: «Intensità prevista · +15 min»',
  labelEl.textContent === 'Intensità prevista · +15 min', labelEl.textContent);
ctx.nowcastUpdateViewLabel(item45, 'intensity');
ok('etichetta +45: ri-ancorata (non più «prevista»)',
  labelEl.textContent === 'Intensità · +45 min' + RQ, labelEl.textContent);
ctx.nowcastUpdateViewLabel(item50, 'intensity');
ok('etichetta +50: ri-ancorata (non piu\' probabilità automatica)',
  labelEl.textContent === 'Intensità · +50 min' + RQ, labelEl.textContent);
ctx.nowcastUpdateViewLabel(item90, 'intensity');
ok('etichetta +90: ri-ancorata (nessuna affidabilità senza dato)',
  labelEl.textContent === 'Intensità · +90 min' + RQ, labelEl.textContent);
ctx.nowcastUpdateViewLabel(item60, 'prob');
ok('etichetta +60 prob: ri-ancorata + incertezza del moto',
  labelEl.textContent ===
  'Frequenza ensemble (20 membri) >0,5 mm/h · +60 min' + RQ + ' · incertezza del moto, non probabilità fisica calibrata',
  labelEl.textContent);
ctx.nowcastUpdateViewLabel(item75, 'prob');
ok('etichetta +75 prob: virgola decimale, ri-ancorata e frase onesta',
  labelEl.textContent ===
  'Frequenza ensemble (20 membri) >0,5 mm/h · +75 min' + RQ + ' · incertezza del moto, non probabilità fisica calibrata',
  labelEl.textContent);
ctx.nowcastUpdateViewLabel(item90, 'prob');
ok('etichetta +90 prob: ri-ancorata, nessuna «affidabilità misurata»',
  labelEl.textContent ===
  'Frequenza ensemble (20 membri) >0,5 mm/h · +90 min' + RQ + ' · incertezza del moto, non probabilità fisica calibrata' &&
  !/affidabilità/.test(labelEl.textContent), labelEl.textContent);

// affidabilità SOLO dove esiste (lead 30/60/90 del payload) e SOLO in intensità
ctx.nowcastState.data = {
  leads: [],
  truncation: { max_lead_min: 90 },
  reliability_by_lead: { cases: 24, days: 12, measured_on: '2026-11-25', horizons: {
    30: { lead_min: 30, nowcast_csi: 0.5522, persistence_csi: 0.4583 },
    60: { lead_min: 60, nowcast_csi: 0.4228, persistence_csi: 0.3435 },
    90: { lead_min: 90, nowcast_csi: 0.3513, persistence_csi: 0.2852 },
  } },
};
ctx.nowcastUpdateViewLabel(item15, 'intensity');
ok('+15 (senza dato): nessuna affidabilità',
  labelEl.textContent === 'Intensità prevista · +15 min', labelEl.textContent);
ctx.nowcastUpdateViewLabel(item50, 'intensity');
ok('+50 (senza dato, ri-ancorata): nessuna affidabilità',
  labelEl.textContent === 'Intensità · +50 min' + RQ, labelEl.textContent);
ctx.nowcastUpdateViewLabel(item30, 'intensity');
ok('+30 (dato presente): «affidabilità misurata su casi storici: CSI 0,55 contro 0,46 della persistenza»',
  labelEl.textContent ===
  'Intensità prevista · +30 min · affidabilità misurata su casi storici: CSI 0,55 contro 0,46 della persistenza',
  labelEl.textContent);
ctx.nowcastUpdateViewLabel(item60, 'intensity');
ok('+60 (dato presente): CSI 0,42 contro 0,34',
  /affidabilità misurata su casi storici: CSI 0,42 contro 0,34 della persistenza$/.test(labelEl.textContent),
  labelEl.textContent);
ctx.nowcastUpdateViewLabel(item90, 'intensity');
ok('+90 (dato presente): CSI 0,35 contro 0,29',
  /affidabilità misurata su casi storici: CSI 0,35 contro 0,29 della persistenza$/.test(labelEl.textContent),
  labelEl.textContent);
ctx.nowcastUpdateViewLabel(item60, 'prob');
ok('vista prob a +60: NESSUNA affidabilità (la reliability è del deterministico)',
  !/affidabilità/.test(labelEl.textContent) && /incertezza del moto, non probabilità fisica calibrata$/.test(labelEl.textContent),
  labelEl.textContent);
ctx.nowcastState.data = null;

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
ok('+45, soglia default -> nowcast_prob045.webp (immagine disponibile, vista manuale)',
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

// ---------- 4. markup e testi ----------
ok('esiste #nc-view-label sopra la mappa', /id="nc-view-label"/.test(src));
ok('pulsanti: Intensità + Frequenza ensemble (20 membri); NIENTE Auto',
  /id="nc-view-intensity"/.test(src) && /id="nc-view-prob"/.test(src) &&
  /Frequenza ensemble \(20 membri\)<\/button>/.test(src) &&
  !/id="nc-view-auto"/.test(src) && !/nowcastSetView\('auto'\)/.test(src));
ok('Intensità è il default (classe on su #nc-view-intensity)',
  /id="nc-view-intensity"[^>]*class="nc-prob-btn on"|class="nc-prob-btn on"[^>]*id="nc-view-intensity"/.test(src) &&
  !/id="nc-view-prob"[^>]*class="nc-prob-btn on"|class="nc-prob-btn on"[^>]*id="nc-view-prob"/.test(src));
ok('5 soglie selezionabili 0,5/2/5/10/20',
  ['0.5', '2', '5', '10', '20'].every(t => src.indexOf('data-thr="' + t + '"') !== -1));
ok('0,5 mm/h è la soglia di default (classe on)',
  /data-thr="0.5"[^>]*class="nc-prob-btn on"|class="nc-prob-btn on"[^>]*data-thr="0.5"/.test(src));
ok('rimosso il selettore lead separato «Entro»', !/id="ncprob-lead-row"/.test(src));
ok('legenda intensità (mm/h) presente', /id="nowcast-legend-intensity"/.test(src));
ok('legenda frequenza 0-100% presente', /id="nowcast-legend-prob"/.test(src) &&
  /id="nc-prob-legend-ramp"/.test(src));
ok('legenda prob dichiara «frequenza dell\'ensemble (20 membri)» e «incertezza del moto, non probabilità fisica calibrata»',
  /id="nc-prob-legend-note"[^>]*>[^<]*frequenza dell'ensemble \(20 membri\)[^<]*incertezza del moto, non probabilità fisica calibrata/.test(src));
ok('nota controlli dichiara «frequenza dell\'ensemble (20 membri)» e non probabilità fisica calibrata',
  /id="ncprob-note"[^>]*>[^<]*frequenza dell'ensemble \(20 membri\)[^<]*incertezza del moto, non probabilità fisica calibrata/.test(src));
ok('nessuna vecchia etichetta «Probabilità di pioggia >» nel blocco nowcast',
  !/Probabilità di pioggia >/.test(src.slice(src.indexOf('id="nowcast-panel"'), src.indexOf('id="nowcast-panel"') + 8000)));
ok('il cambio di vista è esplicito (flash dell\'etichetta)',
  /function nowcastFlashViewLabel/.test(src) && /nc-view-flash/.test(src));
ok('la vista è applicata a OGNI frame (nowcastApplyFrame -> nowcastApplyView)',
  /nowcastApplyView\(leads\[nowcastState\.frame\]\)/.test(src));
ok('il default del client è intensity',
  /var nowcastViewMode = 'intensity'/.test(src));
ok('la soglia di default del client è 0,5',
  /ncProbThr = 0\.5/.test(src));
ok('nowcastSetView accetta solo prob|intensity (auto -> intensity)',
  /function nowcastSetView\(mode\) \{[\s\S]*?nowcastViewMode = \(mode === 'prob'\) \? 'prob' : 'intensity';/.test(src));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
