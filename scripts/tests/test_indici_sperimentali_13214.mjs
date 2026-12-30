#!/usr/bin/env node
// TEST 1.3.2.14 (BUILD 277) - INDICI SPERIMENTALI (modalita' Sviluppo).
// Copre senza rete (fixture e codice reali estratti dall'HTML):
//  - formule con casi noti calcolati a mano: K-index, Total Totals, SWEAT
//    (inclusi termini omessi Td850<0 e TT<49), Theta-e (Bolton 1980, con Td
//    diretto e fallback RH->Td), BRN (CAPE e shear 10m-500hPa), lapse rate
//    850-700 e 700-500, PWAT;
//  - null_reason: ECMWF IFS senza livelli di pressione, input mancanti;
//  - etichette SPERIMENTALE - non validato (warning, righe, badge, glossario);
//  - glossario in-app (<details>) con definizione/formula/soglie/fonte/null_reason;
//  - toggle nella modalita' Sviluppo: opzione data-dev=1, prodotto dev:true,
//    isDevProduct('indici'), spegnimento automatico con Sviluppo OFF;
//  - aria/markup: label/for, aria-label, role=group, caption, scope, status;
//  - CSS anti-overflow mobile 390px e tabella scrollabile interna.
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { appPath, appVersion } from './_app_path.mjs';

const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');
const APP_VER = appVersion();

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` — ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function between(a, b) {
  const i = src.indexOf(a), j = src.indexOf(b, i);
  failFast('ancora non trovata: ' + a.slice(0, 50), i >= 0 && j > i);
  return src.slice(i, j + b.length);
}
function grab(name) {
  const m = src.match(new RegExp('function\\s+' + name + '\\([\\s\\S]*?\\n    \\}'));
  failFast('funzione ' + name + ' non trovata', !!m);
  return m[0];
}
function approx(a, b, tol) { return typeof a === 'number' && isFinite(a) && Math.abs(a - b) <= tol; }

// ======================= A) STATICI ========================================
ok('A1: versione 1.3.2.35 (BUILD 298) attiva nel file pubblicato', APP_VER === '1.3.2.35', APP_VER);

const opt = '<option value="indici" data-dev="1" title="Indici sperimentali (solo modalità Sviluppo): PWAT, K-index, Total Totals, SWEAT, Theta-e 850 hPa, BRN, lapse rate 850-700 e 700-500 da best_match. SPERIMENTALE — non validato; n.d. con motivo dove non calcolabile.">Indici sperimentali</option>';
ok('A2: opzione prodotto "Indici sperimentali" con data-dev="1" (visibile solo con Sviluppo ON)', src.includes(opt));
ok('A3: prodotto dev:true in productDefs, isDevProduct include indici, map-card nascosta per indici, syncProductUI chiama indiciSyncPanelVisibility',
  /'indici':\s*\{ run: toggleIndici, off: toggleIndici, dev: true,/.test(src) &&
  /function isDevProduct\(id\) \{ return id === 'newindices' \|\| id === 'indici' \|\| id === 'scientdiag'; \}/.test(src) &&
  /var hide = \(productId === 'teleconn' \|\| productId === 'synwebp' \|\| productId === 'indici'\);/.test(src) &&
  /if \(typeof indiciSyncPanelVisibility === "function"\) indiciSyncPanelVisibility\(\);/.test(src) &&
  /if \(!isSviluppoActive && activeProductId && isDevProduct\(activeProductId\)\) \{\s*selectProduct\(''\);/.test(src));
{
  const fn = (src.match(/function isDevProduct\(id\)[^\n]+/) || [''])[0];
  const ctx = {};
  vm.runInNewContext(fn, ctx);
  ok('A4: vm isDevProduct("indici") true, "teleconn" false, "newindices" true',
    ctx.isDevProduct('indici') === true && ctx.isDevProduct('newindices') === true && ctx.isDevProduct('teleconn') === false);
}

ok('A5: HOURLY_PARAMS client include total_column_integrated_water_vapour in coda (dopo snowfall_water_equivalent)',
  /const HOURLY_PARAMS = "[^"]*snowfall_water_equivalent,total_column_integrated_water_vapour";/.test(src));
ok('A6: CONTINUOUS_FIELDS include PWAT (IDW punti virtuali) e help ECMWF aggiornato a 33/52 mancanti',
  /'cloud_cover', 'total_column_integrated_water_vapour', 'freezing_level_height'/.test(src) &&
  /ECMWF IFS NON copre 33 dei 52 campi orari/.test(src));

const panel = between('<div id="indici-panel"', '<p class="syn-stamp" id="indici-stamp">');
ok('A7: pannello con role=region, aria-label, badge e notice "SPERIMENTALE — non validato"',
  /id="indici-panel"[^>]*role="region"[^>]*aria-label="Indici sperimentali/.test(src) &&
  /id="indici-badge">SPERIMENTALE — non validato</.test(panel) &&
  /SPERIMENTALE — non validato\.<\/b>/.test(panel));
ok('A8: controlli con label for, select con aria-label, gruppo role=group, info/msg role=status',
  /<div class="indici-controls" role="group" aria-label="[^"]+">/.test(panel) &&
  ['indici-prov-select', 'indici-model-select', 'indici-day-select', 'indici-hour-select'].every((id) =>
    new RegExp(`<label for="${id}">`).test(panel) &&
    new RegExp(`id="${id}"[^>]*aria-label="[^"]+"`).test(panel)) &&
  /id="indici-info"[^>]*role="status"[^>]*aria-live="polite"/.test(panel) &&
  /id="indici-msg"[^>]*role="status"/.test(panel));
ok('A9: tabella accessibile: caption, th scope=col, wrapper scrollabile tabindex/aria-label, thead con Unita e Soglie/motivo',
  /<div class="indici-scroll" tabindex="0" aria-label="[^"]+">/.test(panel) &&
  /<table class="indici-table" id="indici-table" aria-label="[^"]+">/.test(panel) &&
  /<caption[^>]*>Tutti i valori sono SPERIMENTALE — non validato/.test(panel) &&
  /<th scope="col">Indice<\/th><th scope="col">Valore<\/th><th scope="col">Unità<\/th><th scope="col">Soglie indicative \/ motivo n\.d\.<\/th>/.test(panel));

// ======================= B) GLOSSARIO ======================================
const gloss = between('<details class="indici-gloss" id="indici-glossario">', '</details>');
ok('B1: glossario <details> con summary, 7 schede (PWAT, K, TT, SWEAT, Theta-e, BRN, lapse)',
  /<summary>Glossario indici sperimentali — definizioni, formule, soglie, fonti, null_reason<\/summary>/.test(gloss) &&
  (gloss.match(/class="indici-gloss-item"/g) || []).length === 7 &&
  ['pwat', 'k_index', 'total_totals', 'sweat', 'theta_e_850', 'brn', 'lapse'].every((g) =>
    new RegExp(`data-gloss="${g}"`).test(gloss)));
const glossChecks = [
  ['pwat', /<b>Definizione:<\/b>/, /<b>Formula:<\/b>/, /<b>Soglie indicative/, /<b>Fonte:<\/b>/, /pwat_missing/, /total_column_integrated_water_vapour/, / mm /],
  ['k_index', /<b>Definizione:<\/b>/, /K = \(T850 − T500\) \+ Td850 − \(T700 − Td700\)/, /Miller \(1972\)/, /ecmwf_pressure_levels_missing/, /°C \(indice\)/],
  ['total_totals', /TT = T850 \+ Td850 − 2·T500/, /Miller \(1972\)/, /50-54 sparsi/],
  ['sweat', /12·Td850 \+ 20·\(TT − 49\) \+ 2·f850 \+ f500 \+ 125·\[sin\(dd500 − dd850\) \+ 0,2\]/, /nodi/, /Td850 &lt; 0 °C/, /TT &lt; 49/, /15 nodi/],
  ['theta_e_850', /Bolton \(1980\)/, /850/, /K\.<\/p>|Unit.*K/, /θe/],
  ['brn', /BRN = CAPE \/ \(0,5·shear²\)/, /Weisman &amp; Klemp \(1982\)/, /wind_shear_0_6km/, /CAPE/, /shear/],
  ['lapse', /850-700 e 700-500/, /°C\/km/, /computeHailFromParams/, /geopotential_thickness_invalid/],
];
for (const [g, ...res] of glossChecks) {
  const i = gloss.indexOf(`data-gloss="${g}"`);
  const seg = gloss.slice(i, gloss.indexOf('</div>', i));
  ok(`B2.${g}: glossario con definizione/formula/soglie/fonte/null_reason`, res.every((r) => r.test(seg)));
}
ok('B3: glossario dichiara SPERIMENTALE — non validato e motivi n.d. comuni', /SPERIMENTALE — non validato/.test(gloss) && /ecmwf_pressure_levels_missing/.test(gloss) && /pwat_missing/.test(gloss) && /shear_missing/.test(gloss));

// ======================= C) CSS ANTI-OVERFLOW ==============================
const css = between('/* 1.3.2.14 - INDICI SPERIMENTALI', '/* === 1.2.4.85');
ok('C1: CSS tabella scrollabile interna (.indici-scroll overflow-x auto) e min-width tabella in media query 600px',
  /\.indici-scroll \{ overflow-x:auto; max-width:100%;/.test(css) &&
  /\.indici-table \{ width:100%; min-width:560px;/.test(css) &&
  /#indici-panel \{ padding:8px; max-width:100%; \}/.test(css) &&
  /\.indici-field \{ flex:1 1 100%; \}/.test(css) &&
  /\.indici-table \{ min-width:520px; \}/.test(css));

// ======================= D) FUNZIONI REALI IN VM ===========================
const pure = between('//#pure# BEGIN indiciSperimentali', '//#pure# END indiciSperimentali');
const rowFns = grab('indiciEsc') + '\n' + grab('indiciFmtNumber') + '\n' + grab('indiciRowHtml');
const ctx = { Math, isFinite, Number, String, Date, JSON, Object, Array };
vm.runInNewContext(pure + '\n' + rowFns, ctx);

const baseH = {
  temperature_850hPa: [15], dew_point_850hPa: [12], temperature_700hPa: [5], dew_point_700hPa: [2],
  temperature_500hPa: [-15], relative_humidity_850hPa: [60], relative_humidity_700hPa: [50],
  wind_speed_850hPa: [37.04], wind_direction_850hPa: [200], wind_speed_500hPa: [55.56], wind_direction_500hPa: [250],
  windspeed_10m: [0], winddirection_10m: [0], cape: [1500],
  geopotential_height_850hPa: [1500], geopotential_height_700hPa: [3000], geopotential_height_500hPa: [5500],
  total_column_integrated_water_vapour: [22.5], lifted_index: [-2], time: ['2026-12-28T12:00'],
};
const clone = (o) => JSON.parse(JSON.stringify(o));
const r = ctx.computeIndiciSperimentali(baseH, 0, { model: 'best_match' });

ok('D1: K-index = (15-(-15)) + 12 - (5-2) = 39,0 °C (indice)', approx(r.by_id.k_index.value, 39, 1e-9) && r.by_id.k_index.unit === '°C (indice)' && r.by_id.k_index.null_reason === null, String(r.by_id.k_index.value));
ok('D2: Total Totals = 15 + 12 - 2*(-15) = 57,0 °C (indice)', approx(r.by_id.total_totals.value, 57, 1e-9) && r.by_id.total_totals.unit === '°C (indice)', String(r.by_id.total_totals.value));
ok('D3: SWEAT = 12*12 + 20*(57-49) + 2*20 + 30 + 125*(sin50°+0,2) = 494,7556 (vento km/h->nodi)',
  approx(r.by_id.sweat.value, 494.75555538987226, 1e-6) && r.by_id.sweat.unit === 'indice' && r.by_id.sweat.null_reason === null, String(r.by_id.sweat.value));
ok('D4: Theta-e 850 hPa Bolton (T=15, Td=12) = 332,9379 K', approx(r.by_id.theta_e_850.value, 332.93793244266345, 1e-6) && r.by_id.theta_e_850.unit === 'K', String(r.by_id.theta_e_850.value));
// BRN: CAPE 1500, vento 500 hPa 72 km/h da 270° => 20 m/s, shear 20 => BRN = 1500/(0.5*400) = 7.5
const hBrn = clone(baseH); hBrn.wind_speed_500hPa = [72]; hBrn.wind_direction_500hPa = [270]; hBrn.cape = [1500];
const rBrn = ctx.computeIndiciSperimentali(hBrn, 0, { model: 'best_match' });
ok('D5: BRN = CAPE / (0,5*shear²) = 1500 / (0,5*20²) = 7,5 (shear da vento 10 m e 500 hPa)', approx(rBrn.by_id.brn.value, 7.5, 1e-9) && approx(rBrn.context.shear06, 20, 1e-9), JSON.stringify({ brn: rBrn.by_id.brn.value, shear: rBrn.context.shear06 }));
ok('D6: lapse rate 850-700 = 10 °C / 1,4992 km = 6,6701 °C/km', approx(r.by_id.lapse_850_700.value, 6.6700919012869475, 1e-6) && r.by_id.lapse_850_700.unit === '°C/km' && r.by_id.lapse_850_700.decimals === 2, String(r.by_id.lapse_850_700.value));
ok('D7: lapse rate 700-500 = 20 °C / 2,5003 km = 7,9991 °C/km', approx(r.by_id.lapse_700_500.value, 7.99908988441943, 1e-6) && r.by_id.lapse_700_500.unit === '°C/km', String(r.by_id.lapse_700_500.value));
ok('D8: PWAT = valore diretto 22,5 mm (non calcolato), unità mm', r.by_id.pwat.value === 22.5 && r.by_id.pwat.unit === 'mm' && r.by_id.pwat.null_reason === null);
ok('D9: tutti gli item sono experimental:true e warning SPERIMENTALE - non validato', r.experimental === true && r.warning === 'SPERIMENTALE - non validato' && r.items.length === 8 && r.items.every((it) => it.experimental === true && it.source && it.reference && it.thresholds));
ok('D10: ordine e id degli 8 indici', r.items.map((x) => x.id).join(',') === 'pwat,k_index,total_totals,sweat,theta_e_850,brn,lapse_850_700,lapse_700_500');

// SWEAT regole standard: Td850 < 0 => term1 0; TT < 49 => term2 0 (TT = 3-2+30 = 31)
const hSw = clone(baseH);
hSw.temperature_850hPa = [3]; hSw.dew_point_850hPa = [-2]; hSw.temperature_500hPa = [-15]; hSw.dew_point_700hPa = [0];
const rSw = ctx.computeIndiciSperimentali(hSw, 0, { model: 'best_match' });
const expSw = 2 * 20 + 30 + 125 * (Math.sin(50 * Math.PI / 180) + 0.2);
ok('D11: SWEAT termini omessi: Td850<0 e TT<49 => 0 + 0 + 2*20 + 30 + 125*(sin50°+0,2) = 190,7556',
  approx(rSw.by_id.total_totals.value, 31, 1e-9) && approx(rSw.by_id.sweat.value, expSw, 1e-6), JSON.stringify({ tt: rSw.by_id.total_totals.value, sw: rSw.by_id.sweat.value }));

// Theta-e con fallback RH -> Td (Magnus) quando dew point 850 manca
const hRh = clone(baseH);
delete hRh.dew_point_850hPa; hRh.temperature_850hPa = [20]; hRh.temperature_700hPa = [5]; hRh.relative_humidity_850hPa = [70];
const rRh = ctx.computeIndiciSperimentali(hRh, 0, { model: 'best_match' });
ok('D12: Theta-e con Td mancante ma RH presente: Td da Magnus(20,70)=14,3673 -> θe=344,1735 K; source dichiara Magnus',
  approx(rRh.by_id.theta_e_850.value, 344.1734697479421, 1e-6) && /Magnus/.test(rRh.by_id.theta_e_850.source), String(rRh.by_id.theta_e_850.value));
const hNoRh = clone(baseH); delete hNoRh.dew_point_850hPa; delete hNoRh.relative_humidity_850hPa;
const rNoRh = ctx.computeIndiciSperimentali(hNoRh, 0, { model: 'best_match' });
ok('D13: senza Td e senza RH -> theta-e e k-index null con dew_point_missing (nessun valore inventato)',
  rNoRh.by_id.theta_e_850.value === null && rNoRh.by_id.theta_e_850.null_reason === 'dew_point_missing' &&
  rNoRh.by_id.k_index.value === null && rNoRh.by_id.k_index.null_reason === 'dew_point_missing');

// ECMWF IFS: 0% livelli di pressione => n.d. motivato; PWAT se presente resta
const hEc = { total_column_integrated_water_vapour: [14.2], cape: [0], time: ['2026-12-28T12:00'] };
const rEc = ctx.computeIndiciSperimentali(hEc, 0, { model: 'ecmwf_ifs' });
ok('D14: ECMWF IFS: K/TT/SWEAT/Theta-e/BRN/lapse n.d. con ecmwf_pressure_levels_missing; PWAT 14,2 mm presente',
  ['k_index', 'total_totals', 'sweat', 'theta_e_850', 'brn', 'lapse_850_700', 'lapse_700_500'].every((id) =>
    rEc.by_id[id].value === null && rEc.by_id[id].null_reason === 'ecmwf_pressure_levels_missing') &&
  rEc.by_id.pwat.value === 14.2 && rEc.by_id.pwat.null_reason === null);
const rEcNoP = ctx.computeIndiciSperimentali({ cape: [0] }, 0, { model: 'ecmwf_ifs' });
ok('D15: ECMWF senza PWAT -> pwat null con ecmwf_pwat_missing', rEcNoP.by_id.pwat.value === null && rEcNoP.by_id.pwat.null_reason === 'ecmwf_pwat_missing');

// Altri null_reason
const r0 = ctx.computeIndiciSperimentali({}, 0, { model: 'best_match' });
ok('D16: vuoto: pwat_missing, temperature_missing, cape_missing (motivi distinti, mai 0 inventato)',
  r0.by_id.pwat.null_reason === 'pwat_missing' && r0.by_id.k_index.null_reason === 'temperature_missing' &&
  r0.by_id.brn.null_reason === 'cape_missing' && r0.by_id.lapse_850_700.null_reason === 'temperature_missing');
const hNoGeo = clone(baseH); delete hNoGeo.geopotential_height_850hPa;
const rNoGeo = ctx.computeIndiciSperimentali(hNoGeo, 0, { model: 'best_match' });
ok('D17: geopotenziale 850 mancante -> lapse_850_700 null con geopotential_missing', rNoGeo.by_id.lapse_850_700.value === null && rNoGeo.by_id.lapse_850_700.null_reason === 'geopotential_missing');
const hNoWind = clone(baseH); delete hNoWind.wind_speed_500hPa;
const rNoWind = ctx.computeIndiciSperimentali(hNoWind, 0, { model: 'best_match' });
ok('D18: vento 500 hPa mancante -> BRN null con shear_missing e SWEAT null con wind_missing',
  rNoWind.by_id.brn.value === null && rNoWind.by_id.brn.null_reason === 'shear_missing' &&
  rNoWind.by_id.sweat.value === null && rNoWind.by_id.sweat.null_reason === 'wind_missing');
const hZeroShear = clone(baseH); hZeroShear.windspeed_10m = [0]; hZeroShear.wind_speed_500hPa = [0]; hZeroShear.wind_direction_500hPa = [0];
const rZero = ctx.computeIndiciSperimentali(hZeroShear, 0, { model: 'best_match' });
ok('D19: shear 0 -> BRN null con shear_zero (divisione per zero evitata)', rZero.by_id.brn.value === null && rZero.by_id.brn.null_reason === 'shear_zero');

// ======================= E) RIGHE TABELLA / HTML ===========================
const rowP = ctx.indiciRowHtml(r.by_id.pwat);
const rowK = ctx.indiciRowHtml(r.by_id.k_index);
const rowEc = ctx.indiciRowHtml(rEc.by_id.k_index);
ok('E1: riga PWAT: data-indice=pwat, data-value=22.5, valore italiano 22,5, etichetta SPERIMENTALE, unità mm',
  /data-indice="pwat"/.test(rowP) && /data-experimental="true"/.test(rowP) && /data-value="22\.5"/.test(rowP) &&
  /data-null-reason=""/.test(rowP) && /22,5/.test(rowP) && /SPERIMENTALE/.test(rowP) && /mm/.test(rowP));
ok('E2: riga K-index: valore 39,0 e soglie indicative (K<20 ... >40)', /39,0/.test(rowK) && /K&lt;20/.test(rowK) && /°C \(indice\)/.test(rowK));
ok('E3: riga ECMWF: n.d., data-null-reason=ecmwf_pressure_levels_missing e motivo leggibile',
  /n\.d\./.test(rowEc) && /data-null-reason="ecmwf_pressure_levels_missing"/.test(rowEc) &&
  /ecmwf_pressure_levels_missing/.test(rowEc) && /livelli di pressione/.test(rowEc));
ok('E4: title riga = SPERIMENTALE — non validato + riferimento', /title="SPERIMENTALE — non validato:/.test(rowK) && /Miller \(1972\)/.test(rowK));

// ======================= F) UI / stato =====================================
ok('F1: indiciSyncPanelVisibility toglie .active quando il prodotto non è indici (Sviluppo OFF / cambio prodotto)',
  /function indiciSyncPanelVisibility\(\) \{[\s\S]*var active = \(typeof activeProductId !== "undefined" && activeProductId === "indici"\);[\s\S]*if \(!active && panel\.classList\.contains\("active"\)\) panel\.classList\.remove\("active"\);/.test(grab('indiciSyncPanelVisibility')));
ok('F2: updateUI chiama indiciOnUiUpdate (segue provincia/giorno/ora selezionati) e toggleIndici riapre su selezione corrente',
  /function updateUI\(\) \{\n        if \(typeof indiciOnUiUpdate === "function"\)/.test(src) &&
  /function toggleIndici\(\) \{[\s\S]*indiciState\.provIdx = \(typeof selectedIndex === "number"/.test(grab('toggleIndici')) &&
  /indiciRender\(\);/.test(grab('toggleIndici')));
ok('F3: indiciRender usa computeIndiciSperimentali + indiciRowHtml, gestisce hour_out_of_range e store_missing',
  /computeIndiciSperimentali\(store\.hourly, idx, \{ model: model, elevation: store\.elevation \}\)/.test(grab('indiciRender')) &&
  /hour_out_of_range/.test(grab('indiciRender')) && /store_missing/.test(grab('indiciRender')) &&
  /indiciRowHtml\(res\.items\[i\]\)/.test(grab('indiciRender')));
ok('F4: nessun fetch/rete nel blocco indici (solo lettura dataset in memoria)',
  !/fetch\(|XMLHttpRequest|synFetch|https?:\/\//.test(pure + '\n' + grab('indiciRender') + '\n' + grab('toggleIndici') + '\n' + rowFns));

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
