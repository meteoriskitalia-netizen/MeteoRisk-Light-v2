#!/usr/bin/env node
// TEST 1.3.2.36 (BUILD 299) - FIX TEMPERATURE AREE E GELATE.
// Verifica con fixture dichiarate le funzioni reali estratte dall'html attivo:
//  A) buildItaliaSynthesis calcola gli estremi REALI su tutti i punti dell'area
//     (tmin..tminMax, tmaxMin..tmax) oltre ai minimi/massimi di banda;
//  B) italiaTempPhrase stampa i range reali e mantiene il fallback per fascia se
//     i nuovi campi mancano (fixture/payload vecchi);
//  C) italiaGelatePhrase non dice piu' "Gelate ovunque.": elenca le fasce mostrate;
//     subzeroBands e' calcolato SOLO sulle fasce mostrate (bandShown, n>=3 province);
//  D) wkNum normalizza -0/-0,0/-0,00 in 0 (niente "-0°" in 7 giorni);
//  E) disclaimer statico/runtime + title dichiarano che gli estremi sono su tutti
//     i punti dell'area, non del punto selezionato nella scheda 7 giorni;
//     #wk-scope dichiara "punto selezionato: <Provincia>".
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath, appVersion, appHtmlName } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` — ${detail}` : ''}`);
  if (!cond) failures++;
}
function failFast(label, cond) {
  if (!cond) { console.error(`FATAL: ${label}`); process.exit(1); }
}
function grab(name) {
  const m = src.match(new RegExp('function\\s+' + name + '\\([\\s\\S]*?\\n    \\}'));
  failFast('funzione ' + name + ' non trovata', !!m);
  return m[0];
}
function activeSource() {
  const lines = src.split('\n');
  let cs = -1, ce = -1;
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].includes('const APP_CHANGELOG = [')) { cs = i; continue; }
    if (cs >= 0 && /^\s*\];\s*$/.test(lines[i])) { ce = i; break; }
  }
  failFast('blocco APP_CHANGELOG non delimitato', cs >= 0 && ce > cs);
  return lines.slice(0, cs).concat(lines.slice(ce + 1)).join('\n');
}
const ACTIVE = activeSource();

// ============ A/B/C. buildItaliaSynthesis + italiaTempPhrase + italiaGelatePhrase ============
console.log('\nA. ESTREMI REALI SU TUTTI I PUNTI (buildItaliaSynthesis + italiaTempPhrase)');

const synthCtx = {
  ITALIA_AREAS: [{ name: 'Nord', regions: { 'Lombardia': 1 } }],
  ITALIA_CONV_CODES: {},
  ITALIA_AREA_RULES: { wetMm: 1, trendStableC: 1.5 },
  datasetState: { day0: '2026-12-29' },
  regionsData: [
    { sigla: 'MI', region: 'Lombardia', prov: 'Milano (MI)', lon: 9.19 },
    { sigla: 'BG', region: 'Lombardia', prov: 'Bergamo (BG)', lon: 9.67 },
    { sigla: 'CO', region: 'Lombardia', prov: 'Como (CO)', lon: 9.08 },
  ],
  italiaSynthDayLabel: (day0, off) => ['Oggi', 'Domani', 'Dopodomani'][off] || '',
  italiaProvName: (i) => ['Milano', 'Bergamo', 'Como'][i] || '',
  italiaProvRegion: () => 'Lombardia',
  italiaSkyText: () => 'Poco nuvoloso',
  italiaSkyIndex: () => null,
  italiaTrendText: () => '',
  italiaBandTrendText: () => '',
  italiaAreaSentence: () => '',
};
const synthFns = [
  'italiaNum', 'italiaBandPhrase', 'italiaTempVal', 'italiaTempPhrase', 'italiaGelatePhrase',
  'italiaElevBand', 'italiaPercentile', 'italiaDayLabel', 'italiaLower', 'italiaCompass', 'italiaBandTemp',
  'buildItaliaSynthesis',
];
vm.runInNewContext(synthFns.map(grab).join('\n'), synthCtx);
const F = synthCtx;

function mkPoint(provinceIdx, elevation, tmin, tmax) {
  return {
    provinceIdx,
    elevation,
    models: {
      best_match: {
        daily: {
          temperature_2m_max: [tmax, tmax, tmax],
          temperature_2m_min: [tmin, tmin, tmin],
          precipitation_sum: [0, 0, 0],
        },
        hourly: {},
      },
    },
  };
}

// Fixture 1: 3 province x 3 fasce (9 punti), valori ispirati al Centro Tirreno
// Oggi 29/12 (pianura -3.3..15.1, collina -1.0..12.5, montagna -2.1..8.5,
// punto costiero caldo con minima 10.0, punto montano freddo con massima 6.0).
const pts3 = [
  mkPoint(0, 150, -3.3, 8.2), mkPoint(0, 500, -1.0, 9.7), mkPoint(0, 1000, -2.1, 7.0),
  mkPoint(1, 50, 10.0, 15.1), mkPoint(1, 450, 2.3, 12.5), mkPoint(1, 1200, 0.0, 8.5),
  mkPoint(2, 200, 2.0, 12.0), mkPoint(2, 600, 1.0, 10.0), mkPoint(2, 1400, -1.5, 6.0),
];
const syn3 = F.buildItaliaSynthesis(pts3, 'best_match');
const st3 = syn3.days[0].areas[0];
ok('A1: aree e fasce popolate (3 province per fascia, 9 punti usati)',
  syn3.usedPoints === 9 && st3.bandShown.join(',') === 'pianura,collina,montagna' &&
  st3.tempBands.pianura.n === 3 && st3.tempBands.collina.n === 3 && st3.tempBands.montagna.n === 3,
  JSON.stringify({ used: syn3.usedPoints, shown: st3.bandShown }));
ok('A2: estremi reali per fascia invariati (pianura -3.3..15.1, collina -1.0..12.5, montagna -2.1..8.5)',
  st3.tempBands.pianura.tmin === -3.3 && st3.tempBands.pianura.tmax === 15.1 &&
  st3.tempBands.collina.tmin === -1.0 && st3.tempBands.collina.tmax === 12.5 &&
  st3.tempBands.montagna.tmin === -2.1 && st3.tempBands.montagna.tmax === 8.5);
ok('A3: nuovi campi area: tmin=-3.3, tminMax=10.0, tmaxMin=6.0, tmax=15.1, tminBand=pianura',
  st3.tmin === -3.3 && st3.tminMax === 10.0 && st3.tmaxMin === 6.0 && st3.tmax === 15.1 && st3.tminBand === 'pianura',
  JSON.stringify({ tmin: st3.tmin, tminMax: st3.tminMax, tmaxMin: st3.tmaxMin, tmax: st3.tmax, band: st3.tminBand }));
ok('A4: italiaTempPhrase usa i VERI estremi: "Massime comprese tra 6 e 15 °C, minime comprese tra −3 e 10 °C." (non −3 e −1)',
  st3.bandText === 'Massime comprese tra 6 e 15 °C, minime comprese tra \u22123 e 10 °C.' &&
  !/\u22123 e \u22121/.test(st3.bandText), st3.bandText);
ok('A5: subzeroBands = tutte e 3 le fasce mostrate; gelate per fascia, MAI "ovunque"',
  st3.subzeroBands.map((x) => x.band).join(',') === 'pianura,collina,montagna' &&
  st3.gelateText === 'Gelate in pianura, collina e montagna.' && !/ovunque/i.test(st3.gelateText),
  st3.gelateText);

// Fixture 2: la montagna ha solo 2 province (n=2 < 3) -> NON e' in bandShown e NON
// deve comparire in subzeroBands ne' nella frase gelate, pur restando nei range reali.
const pts2 = [
  mkPoint(0, 150, -2.0, 10.0), mkPoint(1, 50, 1.0, 12.0), mkPoint(2, 200, 3.0, 11.0),
  mkPoint(0, 500, 0.0, 9.0), mkPoint(1, 450, 2.0, 10.0), mkPoint(2, 600, 1.0, 8.0),
  mkPoint(0, 1000, -8.0, 0.0), mkPoint(1, 1200, -9.0, -1.0),
];
const syn2 = F.buildItaliaSynthesis(pts2, 'best_match');
const st2 = syn2.days[0].areas[0];
ok('A6: montagna n=2 esclusa da bandShown (solo pianura,collina); subzeroBands SOLO sulle fasce mostrate',
  st2.bandShown.join(',') === 'pianura,collina' &&
  st2.subzeroBands.map((x) => x.band).join(',') === 'pianura,collina' &&
  !st2.subzeroBands.some((x) => x.band === 'montagna'),
  JSON.stringify({ shown: st2.bandShown, subzero: st2.subzeroBands }));
ok('A7: frase gelate senza montagna (banda non mostrata): "Gelate in pianura e nelle vallate."',
  st2.gelateText === 'Gelate in pianura e nelle vallate.' && !/montagna/.test(st2.gelateText), st2.gelateText);
ok('A8: gli estremi reali includono comunque TUTTI i punti (anche la montagna n=2): max -1..12, min -9..3, nota minima in montagna',
  st2.tmin === -9.0 && st2.tminMax === 3.0 && st2.tmaxMin === -1.0 && st2.tmax === 12.0 &&
  st2.tminBand === 'montagna' &&
  st2.bandText === 'Massime comprese tra \u22121 e 12 °C, minime comprese tra \u22129 e 3 °C, con le minime pi\u00F9 basse in montagna.',
  st2.bandText);

// ============ B. Fallback senza nuovi campi ============
console.log('\nB. FALLBACK SENZA NUOVI CAMPI (fixture/payload vecchi)');
{
  const stFb = {
    bandShown: ['pianura', 'collina', 'montagna'],
    tempBands: {
      pianura: { n: 3, tmin: -3.3, tmax: 15.1 },
      collina: { n: 3, tmin: -1.0, tmax: 12.5 },
      montagna: { n: 3, tmin: -2.1, tmax: 9.2 },
    },
    subzeroBands: [{ band: 'pianura', tmin: -3.3 }, { band: 'collina', tmin: -1.0 }, { band: 'montagna', tmin: -2.1 }],
  };
  const sFb = F.italiaTempPhrase(stFb, {});
  ok('B1: senza tmin/tminMax/tmaxMin/tmax usa gli estremi per fascia mostrata (comportamento 1.3.2.35)',
    sFb === 'Massime comprese tra 9 e 15 °C, minime comprese tra \u22123 e \u22121 °C.', sFb);
  const stFb2 = {
    bandShown: ['pianura', 'collina'],
    tempBands: {
      pianura: { n: 3, tmin: 4.0, tmax: 14.0 },
      collina: { n: 3, tmin: 2.0, tmax: 10.0 },
      montagna: { n: 2, tmin: -1.0, tmax: 6.0 },
    },
    subzeroBands: [],
  };
  const sFb2 = F.italiaTempPhrase(stFb2, {});
  ok('B2: fallback con sole fasce mostrate (montagna n=2 esclusa) e nessuna gelata: estremi per fascia 10..14 e 2..4',
    sFb2 === 'Massime comprese tra 10 e 14 °C, minime comprese tra 2 e 4 °C.', sFb2);
  ok('B3: fallback: nessun campo -> stringa vuota (nessun dato inventato)',
    F.italiaTempPhrase({ bandShown: [] }, {}) === '' && F.italiaTempPhrase({ bandShown: ['pianura'], tempBands: {} }, {}) === '');
}

// ============ C. Frasi gelate per banda ============
console.log('\nC. ITALIA GELATE PHRASE (nessun "ovunque")');
{
  const G = F.italiaGelatePhrase;
  ok('C1: 3 fasce -> "Gelate in pianura, collina e montagna." (non "Gelate ovunque.")',
    G([{ band: 'montagna' }, { band: 'pianura' }, { band: 'collina' }]) === 'Gelate in pianura, collina e montagna.' &&
    !/ovunque/i.test(G([{ band: 'pianura' }, { band: 'collina' }, { band: 'montagna' }])));
  ok('C2: 2 fasce -> "in pianura e in montagna" / "in pianura e nelle vallate" / "nelle vallate e in montagna"',
    G([{ band: 'pianura' }, { band: 'montagna' }]) === 'Gelate in pianura e in montagna.' &&
    G([{ band: 'pianura' }, { band: 'collina' }]) === 'Gelate in pianura e nelle vallate.' &&
    G([{ band: 'collina' }, { band: 'montagna' }]) === 'Gelate nelle vallate e in montagna.');
  ok('C3: 1 fascia -> "Gelate in pianura." / "Gelate nelle vallate." / "Gelate in montagna."; vuoto -> ""',
    G([{ band: 'pianura' }]) === 'Gelate in pianura.' &&
    G([{ band: 'collina' }]) === 'Gelate nelle vallate.' &&
    G([{ band: 'montagna' }]) === 'Gelate in montagna.' &&
    G([]) === '' && G(null) === '');
  const gelSrc = grab('italiaGelatePhrase');
  ok('C4: il sorgente della funzione non contiene piu\' "Gelate ovunque."',
    !/Gelate ovunque/.test(gelSrc) && /Gelate in pianura, collina e montagna\./.test(gelSrc));
  const bsSrc = grab('buildItaliaSynthesis');
  ok('C5: buildItaliaSynthesis accumula tminMax/tmaxMin/tminBand e calcola subzero dentro il ramo bandShown (n>=3)',
    /tminMax/.test(bsSrc) && /tmaxMin/.test(bsSrc) && /tminBand/.test(bsSrc) &&
    /if \(bval\.n >= 3 && bval\.tmin !== null && bval\.tmax !== null\) \{[\s\S]*?st\.bandShown\.push\(bkey2\);[\s\S]*?subzero\.push/.test(bsSrc));
}

// ============ D. wkNum senza -0 ============
console.log('\nD. wkNum: normalizza -0');
{
  const ctxW = {};
  vm.runInNewContext(grab('wkNum'), ctxW);
  const W = ctxW.wkNum;
  ok('D1: wkNum(-0.3, 0) === "0" (non "-0"); wkNum(-0.04, 1) === "0,0"; wkNum(-0.004, 2) === "0,00"',
    W(-0.3, 0) === '0' && W(-0.04, 1) === '0,0' && W(-0.004, 2) === '0,00',
    JSON.stringify([W(-0.3, 0), W(-0.04, 1), W(-0.004, 2)]));
  ok('D2: wkNum(-0.6, 0) === "-1"; wkNum(4.8, 0) === "5"; wkNum(13.0, 0) === "13"; wkNum(-1.4, 0) === "-1"',
    W(-0.6, 0) === '-1' && W(4.8, 0) === '5' && W(13.0, 0) === '13' && W(-1.4, 0) === '-1',
    JSON.stringify([W(-0.6, 0), W(4.8, 0), W(13.0, 0), W(-1.4, 0)]));
  ok('D3: wkNum(-0.3, 1) === "-0,3" (negativo vero, non azzerato); null/undefined -> "n/d"',
    W(-0.3, 1) === '-0,3' && W(null, 0) === 'n/d' && W(undefined, 0) === 'n/d');
  ok('D4: nessun output di wkNum e\' "-0" o "-0,0...": scansione -9..0 con 0 decimali',
    [0, -0.001, -0.04, -0.1, -0.3, -0.49, -0.5, -0.6, -0.99].every((v) => !/^-0(,0+)?$/.test(W(v, 0))));
}

// ============ E. Contesto visibile: disclaimer, title, wk-scope ============
console.log('\nE. CONTESTO VISIBILE (disclaimer / title / wk-scope)');
{
  ok('E1 (1.3.2.35): #italia-synth-disclaimer rimosso (nessun elemento, nessun popolamento runtime, nessun CSS .is-disclaimer); #italia-synth-cols e badge restano',
    !/italia-synth-disclaimer/.test(ACTIVE) && !/is-disclaimer/.test(ACTIVE) && !/nonWeightedNote/.test(ACTIVE) &&
    /id="italia-synth-cols"/.test(ACTIVE) && /id="italia-synth-badge"/.test(ACTIVE));
  const discCount = (ACTIVE.match(/estremi su tutti i punti dell/g) || []).length;
  ok('E2 (1.3.2.35): il title di #italia-synth conserva la precisazione "estremi su tutti i punti dell\'area, non del punto selezionato nella scheda 7 giorni" (1 sola occorrenza, quella del title); rimossa la vecchia dicitura "fra le fasce mostrate"',
    discCount === 1 && /non del punto selezionato nella scheda 7 giorni/.test(ACTIVE) &&
    !/massime e minime comprese fra le fasce mostrate/.test(ACTIVE) &&
    !/comprese tra sono gli estremi/.test(ACTIVE), String(discCount));
  const wr = grab('weeklyRender');
  ok('E3: #wk-scope dichiara "punto selezionato: <Provincia>" (piu\' convettivo, best_match)',
    /punto selezionato: ' \+ wkProvName\(sigla\) \+ ' \(pi/.test(wr) || /punto selezionato: /.test(wr) && /wkProvName\(sigla\)/.test(wr),
    (wr.match(/pointNote = align\.newFormat[^\n]*/g) || []).join(' | ').slice(0, 260));
  ok('E4: nel codice attivo (fuori changelog) non esiste piu\' la stringa "Gelate ovunque"',
    !/Gelate ovunque/.test(ACTIVE));
}

// ============ F. Release 1.3.2.36 (BUILD 299) ============
console.log('\nF. RELEASE 1.3.2.36 (BUILD 299)');
{
  const APP_VER = appVersion();
  const APP_FILE = appHtmlName();
  const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
  const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
  ok('F1: versione attiva 1.3.2.36 BUILD 299 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.36' && APP_FILE === 'mri-light-1.3.2.36.html' &&
    src.includes("const APP_VERSION = '1.3.2.36';") &&
    /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.36\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=299\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.36 BUILD=299/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.36', date: '2026-12-30', changes: \[/.test(src) &&
    /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src));
  ok('F2: sw.js CACHE_NAME = mri-1.3.2.36; mri-light-1.3.2.35.html rimosso; 1.3.2.36 presente; storico 1.3.2.35 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.35.html')) &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.36.html')) &&
    /VERSION=1\.3\.2\.35\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=298/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.35', date: '2026-12-30', changes: \[/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
