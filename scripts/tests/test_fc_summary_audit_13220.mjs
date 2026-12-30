#!/usr/bin/env node
// TEST 1.3.2.35 (BUILD 298) - AUDIT DELLA SINTESI PREVISIONALE (P-A, P-B, P-C, P-D).
// Verifica le funzioni reali estratte dall'html attivo con fixture dichiarate:
//  P-A header Aree: etichetta compatta, classi 1-10/10-50/>50 o convettivo, vento >=40,
//      neve se presente, all-dry/all-wet con contenuto, cap 200 caratteri senza taglio a meta' parola;
//  P-B bollettino Aree: classi descrittive (<=10/10-30/30-70/>70), cumulati con en-dash,
//      rovesci/temporali convettivi, possibile 30-70% / probabile >70%, zero "soglia ...", zero ref morto;
//  P-C provincia: raffiche solo >=40, "pioggia assente" senza "0.0 mm", finestra oraria e probabilita',
//      niente IDW in riga/scheda, cornice punto selezionato / In provincia (N punti);
//  P-D 7 giorni: "Domenica rovesci: cumulati ..., punte locali oltre ...", nota raffiche unica globale,
//      "pausa" -> "asciutto", en-dash, "Raffiche tese (>=60 km/h)".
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
function grabVars(re) {
  const m = src.match(re);
  failFast('var non trovata: ' + re, !!m);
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
function stripComments(s) {
  return s.split('\n').filter((l) => !/^\s*\/\//.test(l)).join('\n');
}
const ACTIVE = stripComments(activeSource());

// ============ A. P-A header Aree ============
console.log('\nA. P-A HEADER AREE');
{
  const ctxA = { ITALIA_AREA_RULES: { wetMm: 1 } };
  vm.runInNewContext([
    'italiaNum', 'italiaLower', 'italiaAreaPrep', 'italiaAreaShortName', 'italiaAreaList',
    'italiaHeaderClass', 'italiaPeakBandText', 'italiaHeaderMaxP', 'italiaSynthesisHeaderPrefix',
    'italiaSynthBody', 'italiaSynthesisSentence',
  ].map(grab).join('\n'), ctxA);
  const names = ['Nord', 'Centro Tirreno', 'Centro Adriatico', 'Sud', 'Sicilia', 'Sardegna'];
  const mk = (name, o) => Object.assign({
    name, nWet: 0, nConvWet: 0, hasThunder: false, maxP: 0.4, peakHour: null,
    maxGust: 10, snowProvs: [], snowQMin: null, snowQMax: null, snowQuotaMin: null, snowQuotaMax: null,
  }, o || {});
  const dd = (areas, label = 'Oggi', ddmm = '29/12') => ({ label, ddmm, areas });
  const F = ctxA;

  // A1: etichetta compatta e frase parziale
  const partial = dd(names.map((n, i) => mk(n, i === 0 ? {
    nWet: 4, maxP: 24, p25Wet: 8, p75Wet: 18, peakHour: 14, maxGust: 30,
  } : {})));
  const sPartial = F.italiaSynthesisSentence(partial);
  ok('A1: etichetta compatta "Sintesi Oggi 29/12 —" senza doppie parentesi; classe pioggia + picco + asciutto sul resto del Paese',
    /^Sintesi Oggi 29\/12 — Pioggia al Nord \(fino a 24 mm, picco nel pomeriggio\); asciutto sul resto del Paese\.$/.test(sPartial) &&
    !/Sintesi \(Oggi\)/.test(sPartial) && !/\): \(/.test(sPartial) && sPartial.length <= 200, sPartial);

  // A2: classi header
  const only = (o) => F.italiaSynthesisSentence(dd(names.map((n, i) => mk(n, i === 0 ? o : {}))));
  ok('A2a: classe pioggia debole (1-10 mm): 3,2 mm -> "Pioggia debole al Nord"',
    /^Sintesi Oggi 29\/12 — Pioggia debole al Nord \(fino a 3,2 mm/.test(only({ nWet: 2, maxP: 3.2, peakHour: 21 })), only({ nWet: 2, maxP: 3.2, peakHour: 21 }));
  ok('A2b: classe pioggia (10-50 mm): 24 mm -> "Pioggia al Nord"',
    /^Sintesi Oggi 29\/12 — Pioggia al Nord \(fino a 24 mm/.test(only({ nWet: 2, maxP: 24, peakHour: 9 })));
  ok('A2c: classe pioggia abbondante (>50 mm): 60 mm non convettivo -> "Pioggia abbondante al Nord"',
    /^Sintesi Oggi 29\/12 — Pioggia abbondante al Nord \(fino a 60 mm/.test(only({ nWet: 2, maxP: 60, peakHour: 15 })));
  ok('A2d: classe rovesci (convettiva, 15 mm, convShare 0,75) -> "Rovesci al Nord"',
    /^Sintesi Oggi 29\/12 — Rovesci al Nord \(fino a 15 mm/.test(only({ nWet: 4, nConvWet: 3, maxP: 15, peakHour: 12 })));
  ok('A2e: classe rovesci con codice temporalesco anche a 5 mm -> "Rovesci al Nord"',
    /^Sintesi Oggi 29\/12 — Rovesci al Nord \(fino a 5,0 mm/.test(only({ nWet: 2, maxP: 5, hasThunder: true, peakHour: 12 })));
  ok('A2f: convShare>=0,5 ma 4 mm (sotto il pavimento dichiarato 10 mm) resta "Pioggia debole al Nord"',
    /^Sintesi Oggi 29\/12 — Pioggia debole al Nord/.test(only({ nWet: 4, nConvWet: 4, maxP: 4, peakHour: 12 })));

  // A3: vento solo >= 40 km/h
  ok('A3a: raffica 39,9 km/h NON menzionata; 20 km/h NON menzionata',
    !/raffiche/i.test(only({ nWet: 1, maxP: 5, maxGust: 39.9, peakHour: 12 })) &&
    !/raffiche/i.test(only({ nWet: 1, maxP: 5, maxGust: 20, peakHour: 12 })));
  ok('A3b: raffica 40 km/h e 82 km/h menzionate con area',
    /; raffiche fino a 40 km\/h al Nord\.$/.test(only({ nWet: 1, maxP: 5, maxGust: 40, peakHour: 12 })) &&
    /; raffiche fino a 82 km\/h al Nord\.$/.test(only({ nWet: 1, maxP: 5, maxGust: 82.4, peakHour: 12 })));

  // A4: neve solo se presente
  ok('A4a: neve assente -> nessuna menzione',
    !/neve/i.test(only({ nWet: 1, maxP: 5, peakHour: 12 })));
  ok('A4b: neve presente con quote diverse -> "neve su Nord (quote 900–1300 m)"; quota singola -> "quota ~900 m"',
    /neve su Nord \(quote 900–1300 m\)/.test(only({ nWet: 1, maxP: 5, peakHour: 12, snowProvs: [{ sum: 2 }], snowQuotaMin: 900, snowQuotaMax: 1300 })) &&
    /neve su Nord \(quota ~900 m\)/.test(only({ nWet: 1, maxP: 5, peakHour: 12, snowProvs: [{ sum: 2 }], snowQuotaMin: 900, snowQuotaMax: 900 })));

  // A5: all-dry con contenuto
  const allDry = F.italiaSynthesisSentence(dd(names.map((n) => mk(n, { nWet: 0, maxP: 0.5 }))));
  ok('A5: all-dry -> "Sintesi Oggi 29/12 — Giornata asciutta su tutte le aree." (non ambiguo, con data)',
    allDry === 'Sintesi Oggi 29/12 — Giornata asciutta su tutte le aree.' && allDry.length <= 200, allDry);
  const allDryWind = F.italiaSynthesisSentence(dd(names.map((n, i) => mk(n, { nWet: 0, maxP: 0.5, maxGust: i === 3 ? 55 : 10 }))));
  ok('A5b: all-dry con vento >=40 aggiunge raffiche senza perdere "Giornata asciutta"',
    /^Sintesi Oggi 29\/12 — Giornata asciutta su tutte le aree; raffiche fino a 55 km\/h sul Sud\.$/.test(allDryWind), allDryWind);

  // A6: all-wet con contenuto (area piu' intensa + valore + classe)
  const wetVals = [2.5, 12, 18, 35, 65, 4];
  const allWet = F.italiaSynthesisSentence(dd(names.map((n, i) => mk(n, {
    nWet: 6, maxP: wetVals[i], peakHour: (i * 4) % 24, nConvWet: i === 4 ? 6 : 0, hasThunder: i === 4,
  })), 'Domani', '30/12'));
  ok('A6: all-wet -> "Pioggia ovunque, più intensa sulla Sicilia (rovesci, fino a 65 mm, picco nel pomeriggio)."',
    /^Sintesi Domani 30\/12 — Pioggia ovunque, più intensa sulla Sicilia \(rovesci, fino a 65 mm, picco nel pomeriggio\)\.$/.test(allWet) &&
    !/asciutto/.test(allWet) && allWet.length <= 200, allWet);

  // A7: una sola area asciutta -> preposition
  const dryOne = F.italiaSynthesisSentence(dd(names.map((n, i) => mk(n, i === 5 ? {} : { nWet: 2, maxP: 8, peakHour: 12 }))));
  ok('A7: 5 aree bagnate e solo Sardegna asciutta -> "asciutto sulla Sardegna"',
    /; asciutto sulla Sardegna\.$/.test(dryOne), dryOne);

  // A8: classi multiple + cap 200 su caso estremo (6 aree bagnate, vento 110, neve su tutte)
  const ext = names.map((n, i) => mk(n, {
    nWet: 6, maxP: [2.5, 15, 22, 48, 75, 5][i], peakHour: 20,
    nConvWet: i >= 3 ? 5 : 0, hasThunder: i === 3,
    maxGust: i === 4 ? 110 : 55,
    snowProvs: [{ sum: 2 }], snowQuotaMin: 800, snowQuotaMax: 1600,
  }));
  const sExt = F.italiaSynthesisSentence(dd(ext, 'Dopodomani', '31/12'));
  ok('A8: caso estremo (6 aree bagnate, 3 classi, vento, neve) resta <= 200 caratteri, termina con parola intera e punto',
    sExt.length <= 200 && /\.$/.test(sExt) && /^Sintesi Dopodomani 31\/12 — /.test(sExt) &&
    /raffiche fino a 110 km\/h/.test(sExt) && /neve su /.test(sExt) && /(Nord|Sud|Sicilia|Sardegna|Tirreno|Adriatico)\.$/.test(sExt), sExt + ' [' + sExt.length + ']');
  ok('A8b: il caso estremo non tronca a meta\' parola (nessuna parola tagliata: ultimo token di lunghezza plausibile, nessun "…")',
    !/…|\.\.\.$/.test(sExt) && !/\s\.$/.test(sExt));

  // A9: sorgente: usa dd.areas e i campi gia' calcolati, nessuna soglia storica
  const hdrSrc = ['italiaSynthBody', 'italiaSynthesisSentence', 'italiaHeaderClass', 'italiaPeakBandText'].map(grab).join('\n');
  ok('A9: header riusa dd.areas (nWet/maxP/nConvWet/peakHour/maxGust/snowProvs), nessun nuovo accumulo',
    /ar\.nWet > 0/.test(hdrSrc) && /ar\.maxP/.test(hdrSrc) && /ar\.nConvWet/.test(hdrSrc) &&
    /ar\.peakHour/.test(hdrSrc) && /ar\.maxGust/.test(hdrSrc) && /snowProvs/.test(hdrSrc));
}

// ============ B. P-B bollettino Aree ============
console.log('\nB. P-B BOLLETTINO AREE');
{
  const ctxB = {
    RISK_LEVEL_THRESHOLDS: {
      rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
      windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] },
    },
    ITALIA_AREA_RULES: { wetMm: 1 },
  };
  vm.runInNewContext([
    'italiaRiskThresholds', 'italiaNum', 'italiaLower', 'italiaFmtRange', 'italiaRainPunte',
    'italiaRound100', 'italiaSnowLowPlace', 'italiaSnowParts', 'italiaHourText', 'italiaAreaSentenceBuild',
  ].map(grab).join('\n'), ctxB);
  const mkSt = (o) => Object.assign({
    name: 'Test', nData: 4, nWet: 2, nConvWet: 0, hasThunder: false, maxP: 20,
    probMax: null, p25Wet: 10, p75Wet: 20, peakHour: null, bands: [0, 0, 0, 0],
    skyPhrase: '', bandText: '', gelateText: '', bandTrendText: '', sector: '',
    snowQMin: null, snowQMax: null, snowP25: null, snowP50: null, snowP75: null,
    snowAmountP25: null, snowAmountP75: null, snowAmountP75: null, snowMax: null,
    snowLowRegion: '', snowLowProvName: '', snowLowSigla: '', snowLowElev: null,
    p90Gust: null, p50Gust: null, gustDisagree: false, p99GustMax: null, windDir: null, gustRiskMax: 0,
  }, o || {});
  const B = ctxB;
  const sOf = (o) => B.italiaAreaSentenceBuild(mkSt(o), {});

  ok('B1: zero "soglia" nel testo del bollettino (varie classi)',
    [sOf({ maxP: 5, nData: 1, nWet: 1, p25Wet: 3, p75Wet: 5 }),
     sOf({ maxP: 25, nWet: 4, nConvWet: 1, p25Wet: 14, p75Wet: 25, hasThunder: true, probMax: 45 }),
     sOf({ maxP: 80, nWet: 4, p25Wet: 40, p75Wet: 80, probMax: 90 })].every((t) => !/soglia/i.test(t)));

  ok('B2a: classi descrittive debole <=10 / moderata 10-30 / abbondante 30-70 / molto abbondante >70',
    /^Piogge deboli, cumulati 3,0–5,0 mm\.$/.test(sOf({ maxP: 5, nData: 1, nWet: 1, p25Wet: 3, p75Wet: 5 })) &&
    /^Piogge moderate, cumulati 14–20 mm\.$/.test(sOf({ maxP: 20, p25Wet: 14, p75Wet: 20 })) &&
    /^Piogge abbondanti, cumulati 25–50 mm\.$/.test(sOf({ maxP: 50, p25Wet: 25, p75Wet: 50 })) &&
    /^Piogge molto abbondanti, cumulati 40–80 mm\.$/.test(sOf({ maxP: 80, p25Wet: 40, p75Wet: 80 })),
    sOf({ maxP: 50, p25Wet: 25, p75Wet: 50 }));
  ok('B2b: confini classi: 10 -> debole, 30 -> moderata, 70 -> abbondante, 70,1 -> molto abbondante',
    /Piogge deboli/.test(sOf({ maxP: 10, p25Wet: 5, p75Wet: 10 })) &&
    /Piogge moderate/.test(sOf({ maxP: 30, p25Wet: 15, p75Wet: 30 })) &&
    /Piogge abbondanti/.test(sOf({ maxP: 70, p25Wet: 40, p75Wet: 70 })) &&
    /Piogge molto abbondanti/.test(sOf({ maxP: 70.1, p25Wet: 40, p75Wet: 70 })));
  ok('B2c: en-dash nei cumulati (non trattino) e unita\' mm',
    /cumulati 14–20 mm/.test(sOf({ maxP: 20, p25Wet: 14, p75Wet: 20 })) && !/cumulati 14-20 mm/.test(sOf({ maxP: 20, p25Wet: 14, p75Wet: 20 })));

  ok('B3a: convettivo (convShare>=0,5 con >=10 mm) -> "Rovesci e temporali" anche sotto 50 mm',
    /^Rovesci e temporali, cumulati 8–16 mm\.$/.test(sOf({ maxP: 16, nWet: 4, nConvWet: 2, p25Wet: 8, p75Wet: 16 })));
  ok('B3b: codice temporalesco (hasThunder) -> "Rovesci e temporali" anche sotto 10 mm',
    /^Rovesci e temporali, cumulati 2,0–5,0 mm\.$/.test(sOf({ maxP: 5, nData: 1, nWet: 1, hasThunder: true, p25Wet: 2, p75Wet: 5 })));
  ok('B3c: convShare>=0,5 ma maxP 5 (sotto pavimento 10 mm), senza thunder -> "Piogge deboli" (non temporale)',
    /^Piogge deboli, cumulati 2,0–5,0 mm\.$/.test(sOf({ maxP: 5, nData: 1, nWet: 1, nConvWet: 1, p25Wet: 2, p75Wet: 5 })));
  ok('B3d: sparse (nWet/nData <0,5) aggiunge "sparsi/sparse"',
    /^Rovesci e temporali sparsi, cumulati /.test(sOf({ maxP: 16, nData: 10, nWet: 2, nConvWet: 2, p25Wet: 8, p75Wet: 16 })) &&
    /^Piogge deboli sparse, cumulati /.test(sOf({ maxP: 5, nData: 10, nWet: 1, p25Wet: 2, p75Wet: 5 })));

  ok('B4a: probabilita\' oraria max: 29% nessuna parola; 30% e 70% "Possibili"; 71% "Probabili"',
    !/Possibil|Probabil/.test(sOf({ maxP: 5, nData: 1, nWet: 1, p25Wet: 2, p75Wet: 5, probMax: 29 })) &&
    /^Possibili piogge deboli, cumulati /.test(sOf({ maxP: 5, nData: 1, nWet: 1, p25Wet: 2, p75Wet: 5, probMax: 30 })) &&
    /^Possibili piogge deboli, cumulati /.test(sOf({ maxP: 5, nData: 1, nWet: 1, p25Wet: 2, p75Wet: 5, probMax: 70 })) &&
    /^Probabili piogge deboli, cumulati /.test(sOf({ maxP: 5, nData: 1, nWet: 1, p25Wet: 2, p75Wet: 5, probMax: 71 })));
  ok('B4b: probabilita\' con rovesci: "Probabili rovesci e temporali, cumulati ..."',
    /^Probabili rovesci e temporali, cumulati 25–55 mm\.$/.test(sOf({ maxP: 55, nWet: 4, nConvWet: 3, hasThunder: true, p25Wet: 25, p75Wet: 55, probMax: 82 })));

  // B5: sorgente e dichiarazioni
  const bsSrc = grab('buildItaliaSynthesis');
  const abSrc = grab('italiaAreaSentenceBuild');
  ok('B5a: buildItaliaSynthesis accumula probMax oraria e flag temporalesco; il bollettino non usa piu\' rainDaily',
    /hourly\.precipitation_probability/.test(bsSrc) && /\.thunder = true/.test(bsSrc) && /st\.probMax/.test(bsSrc) &&
    /st\.hasThunder/.test(bsSrc) && !/rainDaily/.test(abSrc) && !/_rainThr/.test(abSrc));
  ok('B5b: zero "soglia Lieve/Moderato/Forte/Estremo" e zero riferimento morto #italia-synth-sentence nel sorgente attivo (fuori changelog)',
    !/soglia Lieve|soglia Moderato|soglia Forte|soglia Estremo/.test(ACTIVE) &&
    !/id="italia-synth-sentence"/.test(ACTIVE) && !/getElementById\('italia-synth-sentence'\)/.test(ACTIVE) &&
    !/function renderItaliaSentence/.test(ACTIVE));
  ok('B5c (1.3.2.36): #italia-synth-disclaimer rimosso (nessun testo runtime) e il vocabolario del bollettino resta nel codice attivo (classi ingegneristiche, Probabili, pavimento convettivo)',
    !/italia-synth-disclaimer/.test(ACTIVE) && !/Classi descrittive del bollettino/.test(ACTIVE) &&
    /Piogge molto abbondanti/.test(ACTIVE) && /Probabili /.test(ACTIVE) &&
    /convShare >= 0\.5 && st\.maxP > 10/.test(ACTIVE));
}

// ============ C. P-C Provincia ============
console.log('\nC. P-C PROVINCIA');
{
  const ctxC = {
    tdsDayName: (i) => ['Oggi', 'Domani', 'Dopodomani'][i] || '',
    tdsFmtTemp: (v) => Number(v).toFixed(1),
    tdsClock: (h) => (h >= 24 ? '24' : (h < 10 ? '0' : '') + h) + ':00',
    tdsRainText: (s) => (s > 0 && s < 1) ? Number(s).toFixed(1) + ' mm' : Math.round(s) + ' mm',
    tdsBandText: (b) => 'dalle ' + ctxC.tdsClock(b.from) + (b.fromPrevDay ? ' del giorno prima' : '') + ' alle ' + ctxC.tdsClock(b.to),
    tdsPeriod: (h) => h < 6 ? 'di notte' : (h < 12 ? 'in mattinata' : (h < 18 ? 'nel pomeriggio' : 'in serata')),
    tdsProvStatsFor: () => ctxC.__ps,
    tdsProvSnowText: (ps) => 'neve su ' + ps.n + ' punti: badge senza accumulo numerico (stima da T e quota)',
    __ps: null,
  };
  vm.runInNewContext(grab('tdsProbWord') + '\n' + grab('tdsPhrase'), ctxC);
  const ps = (rainMax) => ({
    n: 4, tMax: { n: 4, min: 11.2, max: 12.5 }, tMin: { n: 4, min: 0.3, max: 4.8 },
    precip: { n: 4, min: 0, max: rainMax }, snow: { positive: 0 }, snowBadges: [],
  });
  const day = (o) => Object.assign({
    tMax: { v: 12.5, hour: 14 }, tMin: { v: 4.0, hour: 5 },
    precip: { sum: { v: 0 }, probMax: { v: 0, hour: 0 }, band: null },
    gust: { v: 20, hour: 21 }, wind: { v: 8 }, snow: { v: 0 }, hasSnowField: true,
  }, o || {});
  ctxC.__ps = ps(0);
  const p0 = ctxC.tdsPhrase(day(), 0);
  ok('C1: raffica 20 km/h NON menzionata; "pioggia assente" senza "0.0 mm"/"pioggia max"; cornice punto selezionato + In provincia (4 punti)',
    /^Oggi: punto selezionato — massima 12.5 °C alle 14:00, pioggia assente\./.test(p0) &&
    !/Raffiche/.test(p0) && !/20 km\/h/.test(p0) && !/0[.,]0 mm/.test(p0) && !/pioggia max/.test(p0) &&
    /In provincia \(4 punti\): Tmax 11.2–12.5 °C, Tmin 0.3–4.8 °C\.$/.test(p0) && !/IDW/.test(p0), p0);

  ctxC.__ps = ps(3.7);
  const d1 = day({
    tMax: { v: 12.9, hour: 15 }, precip: { sum: { v: 4 }, probMax: { v: 45, hour: 18 }, band: { from: 16, to: 22, hours: 6, extra: 1 } },
    gust: { v: 44, hour: 17 },
  });
  const p1 = ctxC.tdsPhrase(d1, 1);
  ok('C2: raffica 44 km/h menzionata; pioggia "possibile" con finestra H-1..H in riga e pioggia max provincia',
    /pioggia possibile 4 mm dalle 16:00 alle 22:00 \(\+1 h fuori fascia\)/.test(p1) &&
    /Raffiche fino a 44 km\/h nel pomeriggio\./.test(p1) && /pioggia max 3\.7 mm/.test(p1), p1);

  const d1b = day({
    precip: { sum: { v: 0.6 }, probMax: { v: 80, hour: 16 }, band: { from: 16, to: 17, hours: 1, extra: 0 } },
    gust: { v: 64, hour: 10 },
  });
  const p1b = ctxC.tdsPhrase(d1b, 2);
  ok('C3: pioggia "probabile" con finestra 16:00-17:00; raffica 64 km/h in mattinata; 40 inclusa / 39,9 esclusa',
    /Dopodomani: punto selezionato — massima 12\.5 °C alle 14:00, pioggia probabile 0\.6 mm dalle 16:00 alle 17:00\./.test(p1b) &&
    /Raffiche fino a 64 km\/h in mattinata\./.test(p1b) &&
    /Raffiche fino a 40 km\/h/.test(ctxC.tdsPhrase(day({ gust: { v: 40, hour: 12 } }), 0)) &&
    !/Raffiche/.test(ctxC.tdsPhrase(day({ gust: { v: 39.9, hour: 12 } }), 0)));
  ok('C4: gust assente -> "Raffiche n/d."; ramo badge neve chiude con il punto (non manca la punteggiatura)',
    /Raffiche n\/d\./.test(ctxC.tdsPhrase(day({ gust: null }), 0)) &&
    (function () {
      ctxC.__ps = { n: 4, tMax: { n: 4, min: 5, max: 9 }, tMin: { n: 4, min: 0, max: 3 }, precip: { n: 4, min: 0, max: 0 }, snow: { positive: 0 }, snowBadges: [{ id: 'snow_possible' }] };
      const t = ctxC.tdsPhrase(day(), 0);
      return /neve su 4 punti: badge senza accumulo numerico \(stima da T e quota\)\.$/.test(t);
    })());
  ok('C5: tdsProvNLabel senza IDW (la nota metodologica #tds-prov-legend dentro #tds-help resta l\'unico posto con "reali + virtuali IDW")',
    !/IDW/.test(stripComments(grab('tdsProvNLabel'))) && /return ps\.n \+ ' punti';/.test(grab('tdsProvNLabel')) &&
    /reali \+ virtuali IDW/.test(ACTIVE) && /<details class="legend-help tds-help" id="tds-help">/.test(ACTIVE));
  const fcd = grab('fcSummaryCityDetail');
  ok('C6: fcSummaryCityDetail allineata: punto selezionato / in provincia, pioggia assente, nessuna "massima locale"',
    /punto selezionato: massima/.test(fcd) && /in provincia \(' \+ band\.band/.test(fcd) &&
    /pioggia assente/.test(fcd) && !/massima locale/.test(fcd) && /fascia pioggia ' \+ tdsBandText\(day\.precip\.band\)/.test(fcd));
  ok('C7: nel codice attivo non resta "massima locale" ne\' "pioggia max 0.0 mm" costruito a stringa fissa',
    !/massima locale/.test(ACTIVE) && !/pioggia max 0\.0 mm/.test(ACTIVE));
}

// ============ D. P-D 7 giorni ============
console.log('\nD. P-D 7 GIORNI');
{
  const ctxD = {
    WK_DOW: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'],
    WK_DOW_LONG: ['domenica', 'lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato'],
    ITALIA_AREA_RULES: { wetMm: 1, trendStableC: 1.5 },
    RISK_LEVEL_THRESHOLDS: {
      rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
      windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] },
    },
    ITALIA_AREAS: [{ name: 'Nord', regions: { 'Lombardia': 1, 'Piemonte': 1, 'Liguria': 1 } }],
    regionsData: [
      { sigla: 'MI', region: 'Lombardia' }, { sigla: 'BG', region: 'Lombardia' },
      { sigla: 'TO', region: 'Piemonte' }, { sigla: 'GE', region: 'Liguria' },
    ],
    italiaPercentile(arr, p) {
      if (!arr || !arr.length) return null;
      const a = arr.slice().sort((x, y) => x - y);
      const pos = (a.length - 1) * p, lo = Math.floor(pos), hi = Math.ceil(pos);
      return lo === hi ? a[lo] : a[lo] + (a[hi] - a[lo]) * (pos - lo);
    },
    wkRecords(row) { return row[1]; },
  };
  vm.runInNewContext([
    'wkDate', 'wkDow', 'wkRunLabel', 'italiaNum', 'italiaFmtRange', 'italiaRiskThresholds',
    'wkPunteMm', 'wkAreaPhrases', 'wkGustCoverageNote',
  ].map(grab).join('\n'), ctxD);
  const D = ctxD;
  const days = ['2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03', '2027-01-04'];
  const r = (prcp, code, gust, tmax) => {
    const o = { tmax: tmax === undefined ? 10 : tmax, tmin: 5, prcp, pprob: 50, wind: 15, code: code === undefined ? 3 : code };
    if (gust !== undefined) o.gust = gust;
    return o;
  };
  // Domenica 03/01 (idx 5): 4 province bagnate, una con codice temporalesco 95 e 140 mm; punte locali oltre 130 mm.
  // Gust solo mar-mer-gio (idx 0-2), 61 km/h su tutte le province del Nord il martedì.
  const recs = (arr) => arr;
  const rows = [
    ['MI', recs([r(0, 3, 61), r(0, 3, 50), r(0, 3, 50), r(0, 3), r(0, 3), r(140, 95), r(0, 3)])],
    ['BG', recs([r(0, 3, 61), r(0, 3, 50), r(0, 3, 50), r(0, 3), r(0, 3), r(4, 81), r(0, 3)])],
    ['TO', recs([r(0, 3, 61), r(0, 3, 50), r(0, 3, 50), r(0, 3), r(0, 3), r(4, 81), r(0, 3)])],
    ['GE', recs([r(0, 3, 61), r(0, 3, 50), r(0, 3, 50), r(0, 3), r(0, 3), r(4, 81), r(0, 3)])],
  ];
  const doc = { days, provinces: rows };
  const out = D.wkAreaPhrases(doc);
  const txt = out[0].text;
  ok('D1: forma "Domenica rovesci e temporali: cumulati 4–38 mm, punte locali oltre 130 mm." (en-dash, picco/punte dichiarati)',
    /Domenica rovesci e temporali: cumulati 4–38 mm, punte locali oltre 130 mm\./.test(txt), txt);
  ok('D2: "pausa" non esiste piu\': "Asciutto fino a sabato, pioggia domenica, asciutto lunedì."',
    /Asciutto fino a sabato, pioggia domenica, asciutto lunedì\./.test(txt) && !/pausa /.test(txt), txt.slice(0, 130));
  ok('D3: "Raffiche tese (≥60 km/h)" con soglia esplicita; nessuna nota copertura ripetuta nella frase',
    /Raffiche tese \(≥60 km\/h\) solo martedì\./.test(txt) && !/raffiche disponibili/.test(txt), txt);
  const gnote = D.wkGustCoverageNote(doc);
  ok('D4: nota raffiche GLOBALE unica: "Raffiche disponibili solo mar–gio (giorni 4-7 senza dato)."',
    gnote === 'Raffiche disponibili solo mar–gio (giorni 4-7 senza dato).' && out.every((a) => !/raffiche disponibili/.test(a.text)), gnote);
  // caso non convettivo: "piogge"
  const rows2 = [
    ['MI', [r(30, 3), r(0), r(0), r(0), r(0), r(0), r(0)]],
    ['BG', [r(30, 3), r(0), r(0), r(0), r(0), r(0), r(0)]],
  ];
  const out2 = D.wkAreaPhrases({ days, provinces: rows2 });
  ok('D5: senza codici convettivi -> "Martedì piogge: cumulati 30 mm." (unita\' sempre, valore singolo non range)',
    /Martedì piogge: cumulati 30 mm\./.test(out2[0].text), out2[0].text.slice(0, 160));
  // sorgente / markup
  const waSrc = grab('wkAreaPhrases');
  ok('D6: markup #wk-gust-note sotto #wk-phrase; weeklyRender la popola con wkGustCoverageNote; wkAreaPhrases senza nota copertura',
    /id="wk-phrase" role="status"><\/div>\s*<div class="wk-nd-note" id="wk-gust-note"><\/div>/.test(src) &&
    /gustNoteEl\.textContent = wkGustCoverageNote\(WK_STATE\.data\)/.test(grab('weeklyRender')) &&
    !/raffiche disponibili solo/.test(waSrc) && !/pausa /.test(waSrc) && /Raffiche tese \(\\u2265/.test(waSrc));
}

// ============ E. Release ============
console.log('\nE. RELEASE ATTIVA 1.3.2.36 (BUILD 299; storico 1.3.2.35)');
{
  const APP_VER = appVersion();
  const APP_FILE = appHtmlName();
  const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
  const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
  ok('E1: versione attiva 1.3.2.36 BUILD 299 (APP_VERSION, APP_FILE, VERSION head, changelog)',
    APP_VER === '1.3.2.36' && APP_FILE === 'mri-light-1.3.2.36.html' &&
    src.includes("const APP_VERSION = '1.3.2.36';") &&
    /^VERSION=1\.3\.2\.36\nBUILD=299\nDATE=2026-12-30\nAPP_FILE=mri-light-1\.3\.2\.36\.html\n/.test(versionSrc) &&
    /VERSION=1\.3\.2\.36\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=299\nRELEASE_TYPE=release\nDATE=2026-12-30\nNOTE=Release 1\.3\.2\.36 BUILD=299/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.36', date: '2026-12-30', changes: \[/.test(src) && /CLIENT \(1\.3\.2\.36, BUILD 299\): RESA DEL NOWCAST ALLINEATA AL SERVER E SORGENTE SERVER-FIRST/.test(src));
  ok('E2: sw.js CACHE_NAME = mri-1.3.2.36; mri-light-1.3.2.35.html rimosso; 1.3.2.36 presente; storico 1.3.2.35 conservato',
    swSrc.includes("var CACHE_NAME = 'mri-1.3.2.36';") &&
    !fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.35.html')) &&
    fs.existsSync(path.join(ROOT, 'mri-light-1.3.2.36.html')) &&
    /VERSION=1\.3\.2\.35\nMAJOR=1\nMINOR=3\nPATCH=2\nBUILD=298/.test(versionSrc) &&
    /\{ version: '1\.3\.2\.35', date: '2026-12-30', changes: \[/.test(src));
  const hdrCode = [grab('italiaSynthesisSentence'), grab('italiaSynthBody'), grab('italiaAreaSentenceBuild')].join('\n');
  ok('E3: P-E e P-F NON implementati (nessun avviso DPC/L2 in testa alla sintesi, nessuna riga fasce nazionali nel generatore)',
    !/Criticità DPC arancione/.test(src) && !/fasce orarie nazionali/i.test(hdrCode) && !/function .*NationalBand/i.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks} controlli)`);
process.exit(failures === 0 ? 0 : 1);
