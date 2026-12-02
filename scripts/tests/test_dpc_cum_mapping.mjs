#!/usr/bin/env node
// TEST 1.3.0.90 - MAPPATURA SRT -> CUM NELLE TILE DPC.
//
// Il difetto misurato il 2026-12-01: il client chiedeva
//   /SRT3/.../7/68/45/srt3.webp  -> HTTP 403
//   findLastProductByType?type=SRT3 -> HTTP 404
// mentre il prodotto DPC corretto e'
//   /CUM3/.../7/68/45/cum3.webp  -> HTTP 200
//   findLastProductByType?type=CUM3 -> HTTP 200
// Le etichette per l'utente restano SRT3..SRT24.
//
// Inoltre HRD non ha tile (403): dalla 1.3.0.92 resta nel selettore e legge il
// GeoJSON pubblicato dal radar-engine (data/radar/hrd.geojson), non un tile.
//
// Il test FALLISCE sul client 1.3.0.89 pristino (URL /SRT3 e HRD senza GeoJSON).
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

function appPath() {
  const arg = process.argv[2];
  if (arg) return path.resolve(arg);
  const versionSrc = fs.readFileSync(path.join(ROOT, 'VERSION'), 'utf8');
  const appFile = ((versionSrc.match(/^APP_FILE=(.+)$/m) || [])[1] || '').trim();
  if (appFile && fs.existsSync(path.join(ROOT, appFile))) return path.join(ROOT, appFile);
  const files = fs.readdirSync(ROOT).filter((f) => /^mri-light-\d+(\.\d+)+\.html$/.test(f));
  files.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  return path.join(ROOT, files[files.length - 1]);
}

let failures = 0;
function ok(name, cond, detail) {
  if (cond) {
    console.log('PASS ' + name);
  } else {
    failures += 1;
    console.log('FAIL ' + name + (detail ? ' :: ' + detail : ''));
  }
}

function extractBalanced(src, openIndex, openChar = '{', closeChar = '}') {
  let depth = 0;
  let quote = null;
  let escape = false;
  for (let i = openIndex; i < src.length; i++) {
    const ch = src[i];
    if (quote) {
      if (escape) escape = false;
      else if (ch === '\\') escape = true;
      else if (ch === quote) quote = null;
      continue;
    }
    // Commenti: un apostrofo dentro un commento (es. "probabilita'") non apre
    // una stringa. Senza questo salto il blocco estratto inghiottiva il file.
    if (ch === '/' && src[i + 1] === '/') {
      const nl = src.indexOf('\n', i + 2);
      if (nl < 0) break;
      i = nl;
      continue;
    }
    if (ch === '/' && src[i + 1] === '*') {
      const end = src.indexOf('*/', i + 2);
      if (end < 0) break;
      i = end + 1;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === '`') { quote = ch; continue; }
    if (ch === openChar) depth += 1;
    else if (ch === closeChar) {
      depth -= 1;
      if (depth === 0) return src.slice(openIndex, i + 1);
    }
  }
  throw new Error('blocco non chiuso');
}

const htmlPath = appPath();
const src = fs.readFileSync(htmlPath, 'utf8');

// ---- 1. DPC_PRODUCTS: etichetta utente SRT, codice di rete CUM ------------
const productsMatch = /var DPC_PRODUCTS = (\{[\s\S]*?\n    \});/.exec(src);
ok('A1: blocco DPC_PRODUCTS trovato', !!productsMatch);
const productsSrc = productsMatch ? productsMatch[1] : '{}';
const sandbox = { DPC_PRODUCTS: null };
vm.createContext(sandbox);
vm.runInContext('DPC_PRODUCTS = ' + productsSrc + ';', sandbox);
const products = sandbox.DPC_PRODUCTS;

const expected = { SRT1: 'SRT1', SRT3: 'CUM3', SRT6: 'CUM6', SRT12: 'CUM12', SRT24: 'CUM24' };
for (const [label, dpcType] of Object.entries(expected)) {
  const entry = products[label] || {};
  ok('A2: ' + label + ' -> ' + dpcType + ' (etichetta ' + entry.label + ')',
    entry.dpcType === dpcType && String(entry.label || '').startsWith(label));
}
ok('A3: HRD dichiarato senza tile (tile:false)',
  products.HRD && products.HRD.tile === false);

// ---- 2. buildTileUrl usa il codice dpcType ------------------------------
const methodNeedle = 'buildTileUrl(host, frame) {';
let searchFrom = 0;
let methodBody = null;
while (true) {
  const idx = src.indexOf(methodNeedle, searchFrom);
  if (idx < 0) break;
  const brace = src.indexOf('{', idx);
  const body = extractBalanced(src, brace);
  if (body.includes('tileBaseUrl')) { methodBody = body; break; }
  searchFrom = idx + methodNeedle.length;
}
ok('B1: buildTileUrl del provider DPC trovato', !!methodBody);

if (methodBody) {
  const factory = new Function('DPC_PRODUCTS', 'dpcProductType',
    'return function (host, frame) {' + methodBody.slice(1, -1) + '};');
  const frame = { _dpcMs: Date.UTC(2026, 11, 1, 20, 0), time: 1796155200 };
  const cases = [
    ['SRT3', '/CUM3/2026/12/01/2000/{z}/{x}/{y}/cum3.webp'],
    ['SRT6', '/CUM6/'],
    ['SRT12', '/CUM12/'],
    ['SRT24', '/CUM24/'],
    ['SRT1', '/SRT1/2026/12/01/2000/{z}/{x}/{y}/srt1.webp'],
    ['VMI', '/VMI/2026/12/01/2000/{z}/{x}/{y}/vmi.webp'],
  ];
  for (const [product, needle] of cases) {
    const fn = factory(products, product).bind({ tileBaseUrl: 'https://tiles.example' });
    const url = fn('', frame);
    const mapped = ['SRT3', 'SRT6', 'SRT12', 'SRT24'].includes(product);
    ok('B2: ' + product + ' costruisce ' + needle,
      url.includes(needle) && (!mapped || !url.includes('/' + product + '/')),
      url);
  }
  const hrd = factory(products, 'HRD').bind({ tileBaseUrl: 'https://tiles.example' });
  const hrdUrl = hrd('', frame);
  ok('B3: HRD non costruisce un URL (nessun 403)', hrdUrl === '', JSON.stringify(hrdUrl));
}

// ---- 3. findLastProductByType usa il codice reale -----------------------
ok('C1: fetchFrames usa dpcType (CUM*) e VMI come ancora per HRD (404)',
  /var pApiType = pConfig\.tile === false \? 'VMI' : \(pConfig\.dpcType \|\| pType\);/.test(src) &&
  /findLastProductByType\?type=' \+ pApiType/.test(src));

// ---- 4. il selettore offre HRD e le cumulate con l'etichetta SRT ---------
const selectBlock = /<select id="dpc-product-select"[\s\S]*?<\/select>/.exec(src);
ok('D1: <select id="dpc-product-select"> trovato', !!selectBlock);
if (selectBlock) {
  ok('D2: <option value="HRD"> presente (HRD ora legge il GeoJSON, non un tile)',
    /<option value="HRD"/.test(selectBlock[0]));
  ok('D3: le 4 cumulate restano selezionabili con etichetta SRT',
    ['SRT3', 'SRT6', 'SRT12', 'SRT24'].every((v) =>
      new RegExp('<option value="' + v + '">' + v + ' — Cumulata').test(selectBlock[0])));
  ok('D4: changeDpcProduct NON rifiuta piu\' HRD (nessuna guardia tile===false in testa)',
    /function changeDpcProduct[\s\S]{0,400}?if \(!_cfg\)/.test(src) &&
    !/function changeDpcProduct[\s\S]{0,300}?_cfg\.tile === false/.test(src));
  ok('D5: changeDpcProduct chiama hrdEnsure/hrdHide per il GeoJSON',
    /function changeDpcProduct[\s\S]{0,900}?hrdHide\(\)/.test(src) &&
    /function changeDpcProduct[\s\S]{0,900}?hrdEnsure\(\)/.test(src));
}

// ---- 5. HRD letto dal GeoJSON: 404 ed empty dichiarati ------------------
ok('E1: il client legge data/radar/hrd.geojson', /data\/radar\/hrd\.geojson/.test(src));
ok('E2: empty:true -> "nessun poligono in questo slot"',
  /nessun poligono in questo slot/.test(src));
ok('E3: 404 -> "dato non disponibile"',
  /dato non disponibile \(data\/radar\/hrd\.geojson: HTTP/.test(src));
ok('E4: popup con HRI/SSI/Pers/Vel/Dir',
  /function hrdPopupHtml[\s\S]{0,1400}\['HRI'/.test(src) &&
  /function hrdPopupHtml[\s\S]{0,1400}\['SSI'/.test(src) &&
  /function hrdPopupHtml[\s\S]{0,1400}\['Pers'/.test(src) &&
  /function hrdPopupHtml[\s\S]{0,1400}\['Vel'/.test(src) &&
  /function hrdPopupHtml[\s\S]{0,1400}\['Dir'/.test(src));
ok('E5: Vel/Dir n/d quando sentinella',
  /sentinella -9999/.test(src));
ok('E6: colore per SSI (4 bande + n/d)',
  /function hrdSsiColor[\s\S]{0,600}?0\.7/.test(src) &&
  /function hrdSsiColor[\s\S]{0,600}?0\.5/.test(src) &&
  /function hrdSsiColor[\s\S]{0,600}?0\.3/.test(src));

// ---- 6. comportamento HRD: colore SSI, popup, stati ---------------------
function extractFn(name) {
  const needle = 'function ' + name + '(';
  const start = src.indexOf(needle);
  if (start < 0) return '';
  const brace = src.indexOf('{', start);
  return 'function ' + name + src.slice(src.indexOf('(', start), brace) + extractBalanced(src, brace) + ';';
}
const hrdSandbox = {
  escapeHtml: (s) => String(s),
  isFinite: (v) => Number.isFinite(v),
  Number: Number,
  hrdGeoState: null
};
vm.createContext(hrdSandbox);
vm.runInContext(extractFn('hrdSsiColor') + '\n' + extractFn('hrdNum') + '\n' +
  extractFn('hrdPopupHtml') + '\n' + extractFn('hrdStatusText'), hrdSandbox);
ok('F1: colore SSI per banda (azzurro/giallo/arancio/rosso/grigio)',
  hrdSandbox.hrdSsiColor(0.1) === '#38bdf8' &&
  hrdSandbox.hrdSsiColor(0.4) === '#facc15' &&
  hrdSandbox.hrdSsiColor(0.6) === '#fb923c' &&
  hrdSandbox.hrdSsiColor(0.9) === '#ef4444' &&
  hrdSandbox.hrdSsiColor(null) === '#94a3b8');
const popupOk = hrdSandbox.hrdPopupHtml({ HRI: 0.54, SSI: 0.69, Pers: 90, Vel: 7.22, Dir: 62 });
ok('F2: popup con HRI/SSI/Pers/Vel/Dir reali',
  popupOk.indexOf('0.540') >= 0 && popupOk.indexOf('0.690') >= 0 &&
  popupOk.indexOf('7.22') >= 0 && popupOk.indexOf('62') >= 0 &&
  popupOk.indexOf('sentinella -9999') < 0);
const popupNull = hrdSandbox.hrdPopupHtml({ HRI: 0.54, SSI: 0.69, Pers: 90, Vel: null, Dir: null });
ok('F3: popup con Vel/Dir null scrive n/d e il motivo della sentinella',
  popupNull.indexOf('n/d') >= 0 && popupNull.indexOf('sentinella -9999') >= 0 &&
  popupNull.indexOf('7.22') < 0);
hrdSandbox.hrdGeoState = { status: 'missing', http: 404 };
ok('F4: stato 404 = dato non disponibile',
  hrdSandbox.hrdStatusText() === 'dato non disponibile (data/radar/hrd.geojson: HTTP 404)',
  hrdSandbox.hrdStatusText());
hrdSandbox.hrdGeoState = { status: 'empty', slot: '2026-12-01T20:35:00Z' };
ok('F5: stato empty = nessun poligono in questo slot',
  hrdSandbox.hrdStatusText() === 'nessun poligono in questo slot (2026-12-01T20:35:00Z)',
  hrdSandbox.hrdStatusText());
hrdSandbox.hrdGeoState = { status: 'ok', slot: '2026-12-01T20:35:00Z', features: 16 };
ok('F6: stato ok = 16 poligoni con slot',
  hrdSandbox.hrdStatusText().indexOf('16 poligoni') === 0 &&
  hrdSandbox.hrdStatusText().indexOf('20:35') > 0,
  hrdSandbox.hrdStatusText());

if (failures > 0) {
  console.log('\n' + failures + ' FAIL');
  process.exit(1);
}
console.log('\nTUTTI I CONTROLLI PASS');
