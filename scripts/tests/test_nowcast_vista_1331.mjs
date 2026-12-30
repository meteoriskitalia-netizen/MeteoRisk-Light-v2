#!/usr/bin/env node
// TEST 1.3.2.10 (BUILD 273) — NOWCAST A+C-LITE: vista manuale, niente auto-switch,
// etichette oneste e affidabilità solo dove esiste.
//
// Contratto verificato (senza browser, funzioni REALI estratte dall'HTML):
//   A. DEFAULT = INTENSITÀ su TUTTI i lead 5..90 (nessun cambio automatico a +45);
//      il pulsante Auto non esiste più e `nowcastSetView('auto')` resta Intensità;
//   B. TOGGLE MANUALE: scelta Probabilità/Frequenza ensemble resta su TUTTI i
//      lead attraversando i frame (anche +5, +45, +50, +60, +90) senza cambiare
//      da sola; tornare a Intensità la spegne; nessuna persistenza (localStorage
//      assente dalle funzioni di vista; nowcastShow(false) riazzera il modo);
//   C. TESTI: la vista ensemble dichiara SEMPRE «frequenza dell'ensemble (20
//      membri) — incertezza del moto, non probabilità fisica calibrata»;
//      l'etichetta intensità mostra l'affidabilità SOLO per i lead con dato nel
//      payload (30/60/90) con «affidabilità misurata su casi storici»; la vista
//      ensemble non mostra MAI «affidabilità misurata»;
//   D. LEGENDA: nowcastReliabilityText cita SOLO 30/60/90, dice «Affidabilità
//      misurata su casi storici» + metodo (decay/orografia spenti), NON cita
//      +120/+150/+180 né FSS/31%/41%/PEGGIORE; il markup non ha più +180/41%.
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

// ---------- 1. STATICI: niente Auto, niente soglia +45, default intensity ----------
ok('nessun pulsante/ID Auto nel markup', !/nc-view-auto/.test(src));
ok('nessuna chiamata nowcastSetView(\'auto\')', !/nowcastSetView\('auto'\)/.test(src));
ok('nessuna costante NC_PROB_FROM_MIN', !/NC_PROB_FROM_MIN/.test(src));
ok('nessuna assegnazione a nowcastViewMode = \'auto\'', !/nowcastViewMode\s*=\s*'auto'/.test(src));
ok('default: var nowcastViewMode = \'intensity\'', /var nowcastViewMode = 'intensity';/.test(src));
ok('vista applicata a ogni frame (nowcastApplyFrame -> nowcastApplyView)',
  /nowcastApplyView\(leads\[nowcastState\.frame\]\)/.test(src));
const showOff = src.slice(src.indexOf('function nowcastShow(on)'), src.indexOf('function nowcastSuppressOtherLayers'));
ok('uscendo dal prodotto il modo torna a intensità (nessuna persistenza tra aperture)',
  /nowcastView = 'intensity';\s*\n\s*nowcastViewMode = 'intensity';/.test(showOff));
for (const fn of ['nowcastEffectiveView', 'nowcastSetView', 'nowcastMarkView', 'nowcastApplyView', 'toggleNowcastProb']) {
  ok(`${fn}: nessun uso di localStorage`, !/localStorage/.test(extractFn('function ' + fn)));
}

// ---------- 2. HARNESS: funzioni reali + DOM finto ----------
function fakeEl() {
  return {
    textContent: '', innerText: '', hidden: false, offsetWidth: 0,
    style: {}, attrs: {},
    classes: {},
    classList: {
      toggle(c, on) { this._el.classes[c] = !!on; },
      add(c) { this._el.classes[c] = true; },
      remove(c) { this._el.classes[c] = false; },
      contains(c) { return !!this._el.classes[c]; },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
  };
}
const els = {};
for (const id of ['nc-view-label', 'nc-view-intensity', 'nc-view-prob', 'ncprob-controls',
  'nowcast-legend-intensity', 'nowcast-legend-prob', 'nc-prob-legend-title', 'nc-prob-legend-ramp']) {
  els[id] = fakeEl();
  els[id].classList._el = els[id];
}
const calls = [];
const LEADS = [{ lead: 5, valid: '2026-12-28T00:00:00Z' }, { lead: 45 }, { lead: 50 }, { lead: 60 }, { lead: 90 }];
const reliability = {
  cases: 24, days: 12, measured_on: '2026-11-25',
  method: 'stesso compute() della produzione (cascata/matching/decay/orografia spenti) contro SRI osservato; persistenza = SRI dell\'ancora',
  horizons: {},
};
for (const [lead, n, p] of [[30, 0.5522, 0.4583], [60, 0.4228, 0.3435], [90, 0.3513, 0.2852],
  [120, 0.3008, 0.2413], [150, 0.2533, 0.1971], [180, 0.2269, 0.1736]]) {
  reliability.horizons[String(lead)] = { lead_min: lead, nowcast_csi: n, persistence_csi: p,
    nowcast_fss: 0.5, persistence_fss: 0.4 };
}
const data = {
  available: true, leads: [], truncation: { max_lead_min: 90 },
  source_slot: '2026-12-20T18:15:00Z',
  reliability_by_lead: reliability,
  ensemble: { applied: true, legend: [{ prob: 0, rgb: [10, 20, 30] }, { prob: 1, rgb: [200, 10, 20] }] },
};

let pure = '\nvar nowcastViewMode = ' + (/var nowcastViewMode = '[a-z]+';/.exec(src) || [])[0]
  .replace('var nowcastViewMode = ', '').replace(';', '') + ';';
pure += '\nvar nowcastView = \'intensity\';';
pure += '\nvar nowcastState = { data: null, frame: 0, on: true, layer: { opacity: 0.75, setOpacity(o) { this.opacity = o; } } };';
pure += '\nvar ncProbThr = 0.5;';
pure += '\nvar ncProbOn = false;';
pure += '\nvar ncProbData = null;';
for (const n of ['function nowcastEffectiveView', 'function nowcastMarkView',
  'function nowcastApplyView', 'function nowcastSetView', 'function toggleNowcastProb',
  'function nowcastUpdateViewLabel', 'function nowcastUpdateLegend',
  'function nowcastBuildProbLegend', 'function nowcastFlashViewLabel',
  'function ncProbThrKey', 'function ncProbThrText', 'function nowcastCsiTxt',
  'function nowcastReliabilityForLead', 'function nowcastReliabilityText',
  'function nowcastReanchorWindow', 'function nowcastUtcHHMM',
  'function nowcastReanchorInfo']) {
  pure += '\n' + extractFn(n);
}
const ctx = {
  document: { getElementById(id) { return els[id] || null; } },
  nowcastLeads() { return LEADS; },
  ncProbResolve(lead) { return { name: 'nowcast_prob' + String(lead).padStart(3, '0') + '.webp', thr: ctx.ncProbThr, exact: true, reason: null }; },
  ncProbDraw(item) { calls.push('draw:' + item.lead); },
  ncProbClearLayer() { calls.push('clear'); },
  ncProbLoad() { calls.push('load'); },
  ncProbNote(t) { calls.push('note:' + t); },
  console,
};
vm.runInNewContext(pure, ctx);
ctx.nowcastState.data = data;

ok('harness: nowcastViewMode iniziale = intensity', ctx.nowcastViewMode === 'intensity');

// ---------- 3. DEFAULT INTENSITÀ A TUTTI I LEAD (5..90) ----------
for (let i = 0; i < LEADS.length; i++) {
  ctx.nowcastState.frame = i;
  ctx.nowcastApplyView(LEADS[i]);
  const lbl = els['nc-view-label'].textContent;
  // 1.3.2.32 - B3: oltre +30 il frame e' ri-ancorato (ancora = source_slot 18:15 UTC)
  const expPrefix = LEADS[i].lead <= 30
    ? 'Intensità prevista · +' + LEADS[i].lead + ' min'
    : 'Intensità · +' + LEADS[i].lead + ' min · ri-ancorato 18:15 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min';
  ok(`default lead +${LEADS[i].lead}: vista intensità, label coerente, nessuna immagine prob`,
    ctx.nowcastView === 'intensity' && ctx.nowcastViewMode === 'intensity' &&
    ctx.nowcastState.layer.opacity === 0.75 &&
    lbl.indexOf(expPrefix) === 0 &&
    !calls.some(c => c.indexOf('draw:') === 0), `${lbl} | calls=${calls.join(',')}`);
}
ok('default: controlli soglia nascosti finché la vista è intensità', els['ncprob-controls'].hidden === true);
ok('default: legenda intensità visibile, legenda ensemble nascosta',
  els['nowcast-legend-intensity'].style.display === 'block' && els['nowcast-legend-prob'].style.display === 'none');

// ---------- 4. TOGGLE MANUALE PERSISTENTE AL CAMBIO LEAD (nessun auto-switch) ----------
ctx.nowcastState.frame = 0;
calls.length = 0;
ctx.nowcastSetView('prob');
ok('toggle manuale su +5: modo prob, vista prob, intensità trasparente, immagine disegnata',
  ctx.nowcastViewMode === 'prob' && ctx.nowcastView === 'prob' &&
  ctx.nowcastState.layer.opacity === 0 && calls.indexOf('draw:5') !== -1,
  calls.join(','));
ok('toggle manuale: controlli soglia visibili, legenda ensemble visibile',
  els['ncprob-controls'].hidden === false &&
  els['nowcast-legend-prob'].style.display === 'block' &&
  els['nowcast-legend-intensity'].style.display === 'none');
ok('pulsanti: on su Frequenza ensemble, off su Intensità, aria-pressed coerenti',
  els['nc-view-prob'].classes.on === true && els['nc-view-intensity'].classes.on === false &&
  els['nc-view-prob'].attrs['aria-pressed'] === 'true' && els['nc-view-intensity'].attrs['aria-pressed'] === 'false');
for (const idx of [1, 2, 3, 4]) {
  const lead = LEADS[idx].lead;
  const before = calls.length;
  ctx.nowcastState.frame = idx;
  ctx.nowcastApplyView(LEADS[idx]);
  const newCalls = calls.slice(before);
  const lbl = els['nc-view-label'].textContent;
  ok(`scelta manuale prob resta a +${lead}: vista prob, nessun ritorno automatico`,
    ctx.nowcastViewMode === 'prob' && ctx.nowcastView === 'prob' &&
    ctx.nowcastState.layer.opacity === 0 && newCalls.indexOf('draw:' + lead) !== -1,
    `${lbl} | ${newCalls.join(',')}`);
  ok(`etichetta +${lead} prob: «Frequenza ensemble (20 membri) … incertezza del moto, non probabilità fisica calibrata», niente affidabilità`,
    lbl.indexOf('Frequenza ensemble (20 membri) >0,5 mm/h · +' + lead + ' min') === 0 &&
    lbl.indexOf('incertezza del moto, non probabilità fisica calibrata') !== -1 &&
    lbl.indexOf('affidabilità') === -1, lbl);
  ok(`+${lead} prob: controlli restano visibili e legenda ensemble attiva`,
    els['ncprob-controls'].hidden === false && els['nowcast-legend-prob'].style.display === 'block');
}
ok('legend title dinamico: «Frequenza ensemble (20 membri) >0,5 mm/h · +90 min · ri-ancorato 18:15 UTC · incertezza del moto, non probabilità fisica calibrata»',
  els['nc-prob-legend-title'].textContent ===
  'Frequenza ensemble (20 membri) >0,5 mm/h · +90 min · ri-ancorato 18:15 UTC · incertezza del moto, non probabilità fisica calibrata',
  els['nc-prob-legend-title'].textContent);

// toggle compat legacy: da prob torna intensity, poi di nuovo prob
ctx.toggleNowcastProb();
ok('toggleNowcastProb da prob -> intensity (immagine ensemble rimossa, opacità 0,75)',
  ctx.nowcastViewMode === 'intensity' && ctx.nowcastView === 'intensity' &&
  ctx.nowcastState.layer.opacity === 0.75 && calls.indexOf('clear') !== -1);
ctx.toggleNowcastProb();
ok('toggleNowcastProb da intensity -> prob', ctx.nowcastViewMode === 'prob' && ctx.nowcastView === 'prob');
ctx.nowcastSetView('auto');
ok('nowcastSetView(\'auto\') non attiva la frequenza ensemble: resta intensity',
  ctx.nowcastViewMode === 'intensity' && ctx.nowcastView === 'intensity');

// ---------- 5. AFFIDABILITÀ SOLO DOVE ESISTE (30/60/90) ----------
ctx.nowcastSetView('intensity');
const REANCH = ' · ri-ancorato 18:15 UTC — aggiornamento sull\'ultima osservazione, non una previsione a 60/90 min';
for (const lead of [5, 45, 50]) {
  ctx.nowcastUpdateViewLabel({ lead }, 'intensity');
  ok(`intensità +${lead}: nessun dato di affidabilità -> nessuna etichetta`,
    els['nc-view-label'].textContent ===
      (lead <= 30 ? 'Intensità prevista · +' + lead + ' min' : 'Intensità · +' + lead + ' min' + REANCH) &&
    !/affidabilità/.test(els['nc-view-label'].textContent),
    els['nc-view-label'].textContent);
}
for (const [lead, csi, per] of [[30, '0,55', '0,46'], [60, '0,42', '0,34'], [90, '0,35', '0,29']]) {
  ctx.nowcastUpdateViewLabel({ lead }, 'intensity');
  ok(`intensità +${lead}: «affidabilità misurata su casi storici: CSI ${csi} contro ${per} della persistenza»`,
    els['nc-view-label'].textContent ===
    (lead <= 30 ? 'Intensità prevista · +' + lead + ' min' : 'Intensità · +' + lead + ' min' + REANCH) +
    ` · affidabilità misurata su casi storici: CSI ${csi} contro ${per} della persistenza`,
    els['nc-view-label'].textContent);
}
ctx.nowcastUpdateViewLabel({ lead: 60 }, 'prob');
ok('vista ensemble +60: NESSUNA «affidabilità misurata»',
  !/affidabilità/.test(els['nc-view-label'].textContent));

// ---------- 6. LEGENDA: SOLO 30/60/90, niente +180/41% ----------
const legTxt = ctx.nowcastReliabilityText(data);
ok('legenda: cita 30/60/90 con i CSI del payload e nient\'altro',
  !!legTxt &&
  legTxt.indexOf('a +30 min 0,55 contro 0,46') !== -1 &&
  legTxt.indexOf('a +60 min 0,42 contro 0,34') !== -1 &&
  legTxt.indexOf('a +90 min 0,35 contro 0,29') !== -1, legTxt || 'null');
ok('legenda: «Affidabilità misurata su casi storici (24 casi, 12 giornate, 2026-11-25), nowcast deterministico»',
  !!legTxt && legTxt.indexOf('Affidabilità misurata su casi storici (24 casi, 12 giornate, 2026-11-25), nowcast deterministico, CSI contro persistenza:') === 0,
  legTxt || 'null');
ok('legenda: dichiara «Misura con decay/orografia spenti» e chiude a +90 minuti',
  !!legTxt && legTxt.indexOf('Misura con decay/orografia spenti.') !== -1 &&
  /Il nowcast si ferma a \+90 minuti\.$/.test(legTxt), legTxt || 'null');
ok('legenda: NIENTE +120/+150/+180, FSS, 31%, 41%, PEGGIORE',
  !!legTxt && !/\+120|\+150|\+180|FSS|31%|41%|PEGGIORE/.test(legTxt), legTxt || 'null');
ok('nowcastReliabilityForLead: null per i lead senza dato (5/45/50)', [5, 45, 50].every(l => ctx.nowcastReliabilityForLead(l) === null));
ok('nowcastReliabilityForLead: dato presente per 30/60/90', [30, 60, 90].every(l => !!ctx.nowcastReliabilityForLead(l)));
ok('nowcastReliabilityForLead: oltre truncation.max_lead_min non restituisce nulla (60 -> 90 null)',
  (function () {
    ctx.nowcastState.data = Object.assign({}, data, { truncation: { max_lead_min: 60 } });
    const r = ctx.nowcastReliabilityForLead(90) === null && !!ctx.nowcastReliabilityForLead(60);
    ctx.nowcastState.data = data;
    return r;
  })());
ok('senza reliability_by_lead il testo resta null (markup statico, niente numeri inventati)',
  ctx.nowcastReliabilityText({ available: true, leads: [], truncation: { max_lead_min: 90 } }) === null);

// ---------- 7. TESTI MARKUP ----------
const panel = src.slice(src.indexOf('id="nowcast-panel"'), src.indexOf('id="nowcast-panel"') + 12000);
ok('markup: legenda ensemble con «frequenza dell\'ensemble (20 membri) — incertezza del moto, non probabilità fisica calibrata»',
  /id="nc-prob-legend-note"[^>]*>[^<]*frequenza dell'ensemble \(20 membri\)[^<]*incertezza del moto, non probabilità fisica calibrata/.test(panel));
ok('markup: nota controlli con «Frequenza dell\'ensemble (20 membri) — incertezza del moto, non probabilità fisica calibrata»',
  /<b>Frequenza dell'ensemble \(20 membri\) — incertezza del moto, non probabilità fisica calibrata\.<\/b>/.test(panel));
ok('markup: pulsante «Frequenza ensemble (20 membri)» e Intensità con classe on',
  /id="nc-view-intensity"[^>]*class="nc-prob-btn on"|class="nc-prob-btn on"[^>]*id="nc-view-intensity"/.test(panel) &&
  />Frequenza ensemble \(20 membri\)<\/button>/.test(panel));
ok('markup: nessun «+180» né «41%» nel pannello nowcast', !/\+180|41%/.test(panel));
ok('markup: nessuna vecchia frase «affidabilità verificata su celle di 20 km»', !/Affidabilità verificata su celle di 20 km/.test(panel));
ok('markup: la vista ensemble dichiara che non c\'è perturbazione d\'ambiente né membro NWP',
  /nessuna perturbazione d'ambiente \(CAPE, shear\) e nessun membro NWP/.test(panel));
ok('markup: ancora 5 soglie 0,5/2/5/10/20', ['0.5', '2', '5', '10', '20'].every(t => panel.indexOf('data-thr="' + t + '"') !== -1));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
