#!/usr/bin/env node
// TEST 1.3.2.8 (BUILD 271) - BANNER INTRODUTTIVO ALLA PRIMA APERTURA.
// A) statici: markup (role=region, aria-label, hidden di default, tabindex=-1),
//    contenuto (4 punti + Dove, 60-80 parole, onesta' e fonti), pulsanti (Ho capito,
//    x, azioni rapide), pulsante di riapertura nell'header (#intro-reopen, aria),
//    chiave localStorage mri.introBanner.v1 senza collisioni, CSS dedicato, #app-update
//    e guida intatti;
// B) VM sul blocco //#introbanner1328# con DOM/localStorage finti:
//    prima apertura -> visibile; chiusura -> flag '1' salvato e nascosto;
//    seconda apertura (stesso storage) -> nascosto; riapertura volontaria -> visibile
//    (e di nuovo nascosto al reload); localStorage assente/eccezione -> nessun crash
//    e banner visibile a ogni apertura; chiavi esistenti non toccate; azioni rapide
//    (selectProduct) con errore incluso; elemento assente; DOM in caricamento.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { appPath, appHtml, appVersion, REPO_ROOT } from './_app_path.mjs';

const HTML_PATH = appPath();
const html = appHtml();
const APP_VER = appVersion();
const swSrc = fs.readFileSync(path.join(REPO_ROOT, 'sw.js'), 'utf8');
const versionTxt = fs.readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8');

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail !== undefined ? ' -- ' + JSON.stringify(detail) : ''));
  }
}

// ===========================================================================
// A) STATICI
// ===========================================================================
const _vEsc = APP_VER.replace(/\./g, '\\.');
check('A1: versione attiva ' + APP_VER + ' (1.3.2.12 BUILD 275), APP_VERSION/APP_FILE/CACHE_NAME coerenti',
  APP_VER === '1.3.2.12' &&
  html.includes("const APP_VERSION = '1.3.2.12';") &&
  new RegExp('^VERSION=' + _vEsc + '\\nBUILD=275\\nDATE=2026-12-28\\nAPP_FILE=mri-light-' + _vEsc + '\\.html\\n').test(versionTxt) &&
  swSrc.includes("var CACHE_NAME = 'mri-1.3.2.12';") &&
  /version: '1\.3\.2\.12', date: '2026-12-28'/.test(html), { ver: APP_VER });

check('A2: gusto del test: il file attivo e\' mri-light-1.3.2.12.html',
  path.basename(HTML_PATH) === 'mri-light-1.3.2.12.html');

const secMatch = html.match(/<section id="intro-banner"[^>]*>/);
check('A3: markup #intro-banner: role="region", aria-label, tabindex="-1", hidden di default, prima del header',
  !!secMatch &&
  /role="region"/.test(secMatch[0]) &&
  /aria-label="Introduzione a MeteoRisk Light v2"/.test(secMatch[0]) &&
  /tabindex="-1"/.test(secMatch[0]) &&
  /\bhidden\b/.test(secMatch[0]) &&
  html.indexOf('id="intro-banner"') < html.indexOf('<div class="app-header">') &&
  html.indexOf('id="intro-banner"') > html.indexOf('<body'));

// Contenuto: 4 punti + riga Dove, parole 60-80.
const mainM = html.match(/<div class="intro-main">([\s\S]*?)<\/div>/);
const mainTxt = mainM ? mainM[1].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ') : '';
const words = mainTxt.match(/[A-Za-zÀ-ÿ0-9]+(?:[-'’][A-Za-zÀ-ÿ0-9]+)*/g) || [];
check('A4: contenuto breve: 3-6 punti (4 li) + riga Dove, 60-80 parole',
  !!mainM &&
  (mainM[1].match(/<li>/g) || []).length === 4 &&
  /class="intro-title"[^>]*>Cos'è MeteoRisk Light v2<\/h2>/.test(mainM[1]) &&
  /class="intro-where"[^>]*>Dove:/.test(mainM[1]) &&
  words.length >= 60 && words.length <= 80, { parole: words.length });

check('A5: il testo dice cosa si vede (radar/nowcast LIVE, eventi, criticità DPC, mappa rischi, mappe previsionali multi-modello 7 giorni, satellite)',
  /Radar e nowcast LIVE/.test(mainTxt) && /pioggia/.test(mainTxt) && /grandine/.test(mainTxt) &&
  /raffiche/.test(mainTxt) && /neve/.test(mainTxt) && /criticità DPC/.test(mainTxt) &&
  /Mappa dei rischi/.test(mainTxt) && /province e zone/.test(mainTxt) &&
  /Mappe previsionali/.test(mainTxt) && /ECMWF, ICON, GFS, ARPEGE/.test(mainTxt) &&
  /fino a 7 giorni/.test(mainTxt) && /satellite/.test(mainTxt));

check('A6: onestà dichiarata: limiti, non sostituisce l\'allerta ufficiale, fonti DPC e Open-Meteo; Dove: tendina «Prodotto» e «?» guida',
  /Onestà/.test(mainTxt) && /limiti dichiarati/.test(mainTxt) &&
  /non sostituiscono l'allerta ufficiale/.test(mainTxt) &&
  /DPC/.test(mainTxt) && /Open-Meteo/.test(mainTxt) &&
  /tendina «Prodotto» qui sotto/.test(mainTxt) && /Pannello LIVE, Mappe previsionali, Mappa dei rischi/.test(mainTxt) &&
  /«\?» in alto apre la guida completa/.test(mainTxt));

// Pulsanti: chiusura + azioni rapide, tutti con title (copertura tooltip) e onclick coerente.
const bannerBlock = (html.match(/<section id="intro-banner"[\s\S]*?<\/section>/) || [''])[0];
const btnTags = bannerBlock.match(/<button\b[^>]*>/g) || [];
const allBtnsHaveTitle = btnTags.length === 5 && btnTags.every((t) => {
  const tm = t.match(/\btitle="([^"]+)"/);
  return tm && tm[1].trim().length >= 6;
});
check('A7: 5 pulsanti nel banner, tutti con title >= 6 caratteri (copertura tooltip)',
  allBtnsHaveTitle && btnTags.length === 5, btnTags.length);
check('A8: chiusura: #intro-banner-ok "Ho capito" e #intro-banner-close "×" con aria-label e onclick=mriIntroBannerDismiss()',
  /<button[^>]*id="intro-banner-ok"[^>]*onclick="mriIntroBannerDismiss\(\)"[^>]*>Ho capito<\/button>/.test(bannerBlock) &&
  /<button[^>]*id="intro-banner-close"[^>]*onclick="mriIntroBannerDismiss\(\)"[^>]*aria-label="Chiudi il banner introduttivo"[^>]*>×<\/button>/.test(bannerBlock));
check('A9: azioni rapide: Apri il LIVE / Mappe previsionali / Mappa dei rischi -> mriIntroOpenProduct(live|forecast-maps|rischi)',
  /<button[^>]*id="intro-act-live"[^>]*onclick="mriIntroOpenProduct\('live'\)"[^>]*>Apri il LIVE<\/button>/.test(bannerBlock) &&
  /<button[^>]*id="intro-act-fm"[^>]*onclick="mriIntroOpenProduct\('forecast-maps'\)"[^>]*>Mappe previsionali<\/button>/.test(bannerBlock) &&
  /<button[^>]*id="intro-act-rischi"[^>]*onclick="mriIntroOpenProduct\('rischi'\)"[^>]*>Mappa dei rischi<\/button>/.test(bannerBlock));

// Pulsante di riapertura nell'header, dentro .app-title dopo il sottotitolo.
const reopenM = html.match(/<button type="button" id="intro-reopen"[^>]*>[^<]*<\/button>/);
check('A10: #intro-reopen nell\'header (.app-title, dopo il <p> del sottotitolo), unica istanza, aria-controls/aria-expanded/aria-label, onclick=mriIntroBannerShow()',
  !!reopenM &&
  (html.match(/id="intro-reopen"/g) || []).length === 1 &&
  html.indexOf('id="intro-reopen"') > html.indexOf('<div class="app-title">') &&
  html.indexOf('id="intro-reopen"') < html.indexOf('<div class="app-mode"') &&
  html.indexOf('id="intro-reopen"') > html.indexOf('Non sostituisce bollettini o allerte ufficiali</p>') &&
  /aria-controls="intro-banner"/.test(reopenM[0]) &&
  /aria-expanded="false"/.test(reopenM[0]) &&
  /aria-label="Riapri il banner introduttivo: cos'è MeteoRisk\?"/.test(reopenM[0]) &&
  /onclick="mriIntroBannerShow\(\)"/.test(reopenM[0]) &&
  /title="Riapri il banner introduttivo[^"]+"/.test(reopenM[0]) &&
  /Info · Cos'è MeteoRisk\?<\/button>/.test(reopenM[0]));

// Blocco script isolato con marcatori; chiave localStorage unica e non collidente.
const b0 = html.indexOf('//#introbanner1328# BEGIN');
const b1 = html.indexOf('//#introbanner1328# END');
const block = (b0 >= 0 && b1 > b0) ? html.slice(b0, b1) : '';
check('A11: blocco //#introbanner1328# BEGIN/END presenti una volta sola e dentro un <script>',
  b0 > -1 && b1 > b0 &&
  (html.match(/\/\/#introbanner1328# BEGIN/g) || []).length === 1 &&
  (html.match(/\/\/#introbanner1328# END/g) || []).length === 1 &&
  html.lastIndexOf('<script>', b0) > html.lastIndexOf('</script>', b0) &&
  html.indexOf('</script>', b1) > b1);
const scriptBlocksWithKey = (html.match(/<script(?![^>]*\bsrc=)[^>]*>[\s\S]*?<\/script>/g) || [])
  .filter((sb) => sb.includes('mri.introBanner.v1'));
check('A12: chiave localStorage mri.introBanner.v1 con valore \'1\', stabile (nessun APP_VERSION), UN solo blocco la usa (accessi via KEY), nessuna collisione con altre chiavi',
  block.includes("var KEY = 'mri.introBanner.v1';") &&
  block.includes("var VALUE = '1';") &&
  (html.match(/var KEY = 'mri\.introBanner\.v1';/g) || []).length === 1 &&
  !/localStorage\.(getItem|setItem|removeItem)\(\s*['"]mri\.introBanner/.test(html) &&
  /window\.localStorage\.getItem\(KEY\)/.test(block) &&
  /window\.localStorage\.setItem\(KEY, VALUE\)/.test(block) &&
  block.includes('window.mriIntroBanner =') &&
  block.includes('window.mriIntroBannerShow =') &&
  block.includes('window.mriIntroBannerDismiss =') &&
  block.includes('window.mriIntroOpenProduct = openProduct;') &&
  !/meteorisk\.legendCollapse|meteorisk\.dopplerCoverage|mri\.sc\.alert|mri_stations_series|mri\.forecast\.tab|mri\.newIndices/.test(block), { scriptsWithKey: scriptBlocksWithKey.length });

// CSS: nel flusso (non fixed), hidden rispettato, testo selezionabile, tap target, media query anti-sovrapposizione col "?".
const cssM = html.match(/<style id="intro-banner-1328">([\s\S]*?)<\/style>/);
const css = cssM ? cssM[1] : '';
check('A13: CSS #intro-banner-1328: [hidden] display:none !important, banner NEL FLUSSO (non fixed/absolute), flex, tema scuro',
  !!cssM &&
  /\.intro-banner\[hidden\] \{ display: none !important; \}/.test(css) &&
  /\.intro-banner \{[^}]*display: flex;/.test(css) &&
  !/\.intro-banner \{[^}]*position:\s*(fixed|absolute)/.test(css) &&
  !/\.intro-banner \{[^}]*z-index/.test(css) &&
  /\.intro-banner \{[^}]*user-select: text;/.test(css) &&
  /\[hidden\]/.test(css));
check('A14: CSS accessibilita/tap target: focus visibile, pulsanti banner min-height 36px, #intro-reopen min-height 32px, espanso in azzurro',
  /\.intro-banner:focus \{ outline: 2px solid #7dd3fc;/.test(css) &&
  /:focus-visible \{ outline: 2px solid #7dd3fc;/.test(css) &&
  /\.intro-act, \.intro-dismiss, \.intro-close \{[^}]*min-height: 36px;/.test(css) &&
  /\.intro-close \{ min-width: 36px;/.test(css) &&
  /\.intro-reopen \{[^}]*min-height: 32px;/.test(css) &&
  /\.intro-reopen\[aria-expanded="true"\]/.test(css));
check('A15: CSS mobile/tablet: titolo padding destro 44px (sotto il "?" fisso), banner padding destro 52px nella fascia 768-1279',
  /@media \(min-width: 768px\) and \(max-width: 1279px\) \{[\s\S]*?\.intro-banner \{ padding-right: 52px; \}/.test(css) &&
  /@media \(max-width: 767px\) \{[\s\S]*?\.intro-title \{ font-size: 13px; padding-right: 44px; margin-bottom: 8px; \}/.test(css));

// Non regressione: banner #app-update, guida, chiavi e funzioni esistenti intatti.
check('A16: non regressione: #app-update (hidden) e modale guida presenti, CSS esistente non sostituito, #intro-banner-style solo aggiunto',
  /<button[^>]*id="app-update"[^>]*hidden[^>]*>Nuova versione disponibile/.test(html) &&
  /<div id="help-modal" class="help-overlay"[^>]*role="dialog"[^>]*hidden/.test(html) &&
  /<button type="button" id="help-btn"[^>]*aria-haspopup="dialog"/.test(html) &&
  /<style id="ui-fix-1-3-0-20">/.test(html) &&
  /\.app-update \{ position: fixed; top: 12px;/.test(html) &&
  html.indexOf('<style id="intro-banner-1328">') < html.indexOf('</head>'));

check('A17: changelog 1.3.2.8 e storico 1.3.2.7 presenti nel VERSION e in APP_CHANGELOG',
  /^VERSION=1\.3\.2\.8$/m.test(versionTxt) && /\{ version: '1\.3\.2\.8', date: '2026-12-25', changes: \[[\s\S]{0,300}BANNER INTRODUTTIVO ALLA PRIMA APERTURA/.test(html) &&
  /\{ version: '1\.3\.2\.7', date: '2026-12-20', changes: \[/.test(html));

// ===========================================================================
// B) VM - comportamento reale del blocco //#introbanner1328#
// ===========================================================================
if (b0 < 0 || b1 < 0) throw new Error('blocco //#introbanner1328# assente');

function makeEl(id, hidden) {
  const attrs = {};
  const el = {
    id, hidden: !!hidden, focused: 0, scrolled: 0, value: '',
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
    focus() { el.focused += 1; },
    scrollIntoView() { el.scrolled += 1; },
  };
  return el;
}
function makeStorage(opts) {
  opts = opts || {};
  const map = Object.assign({}, opts.initial || {});
  const st = {
    map, getCalls: 0, setCalls: 0, throwGet: !!opts.throwGet, throwSet: !!opts.throwSet,
    getItem(k) {
      st.getCalls += 1;
      if (st.throwGet) throw new Error('SecurityError getItem');
      return Object.prototype.hasOwnProperty.call(map, k) ? map[k] : null;
    },
    setItem(k, v) {
      st.setCalls += 1;
      if (st.throwSet) throw new Error('QuotaExceededError setItem');
      map[k] = String(v);
    },
    removeItem(k) { delete map[k]; },
  };
  return st;
}
function makeSandbox(opts) {
  opts = opts || {};
  const banner = opts.noBanner ? null : makeEl('intro-banner', true);
  const reopen = opts.noReopen ? null : makeEl('intro-reopen');
  const sel = opts.noSelect ? null : makeEl('product-select');
  const els = { 'intro-banner': banner, 'intro-reopen': reopen, 'product-select': sel };
  const docListeners = {};
  const document = {
    readyState: opts.readyState || 'complete',
    getElementById(id) { return Object.prototype.hasOwnProperty.call(els, id) ? els[id] : null; },
    addEventListener(type, fn) { (docListeners[type] = docListeners[type] || []).push(fn); },
  };
  const win = {};
  if (opts.storage !== null) win.localStorage = opts.storage || makeStorage();
  if (opts.selectProduct) win.selectProduct = opts.selectProduct;
  const sandbox = { window: win, document, console, Object, String, Error };
  vm.runInNewContext(block, sandbox, { filename: 'introbanner1328.js' });
  return { sandbox, win, banner, reopen, sel, document, docListeners };
}

// B1) Prima apertura: nessun flag -> visibile; chiusura -> flag '1', nascosto, focus su #intro-reopen.
{
  const st = makeStorage();
  const s = makeSandbox({ storage: st });
  check('B1: prima apertura (localStorage vuoto) -> banner visibile, aria-expanded=true, nessun focus catturato al load',
    s.banner.hidden === false && s.reopen.getAttribute('aria-expanded') === 'true' &&
    s.banner.focused === 0 && s.win.mriIntroBanner.key === 'mri.introBanner.v1' &&
    s.win.mriIntroBanner.value === '1' && s.win.mriIntroBanner.isDismissed() === false);
  s.win.mriIntroBannerDismiss();
  check('B1b: "Ho capito"/× -> banner nascosto, flag mri.introBanner.v1=\'1\' salvato, aria-expanded=false, focus a #intro-reopen',
    s.banner.hidden === true && st.map['mri.introBanner.v1'] === '1' && st.setCalls === 1 &&
    s.reopen.getAttribute('aria-expanded') === 'false' && s.reopen.focused === 1 &&
    s.win.mriIntroBanner.isDismissed() === true);
  check('B1c: il dismiss salva SOLO la chiave del banner (nessuna altra chiave scritta)',
    Object.keys(st.map).length === 1 && Object.keys(st.map)[0] === 'mri.introBanner.v1');
}

// B2) Seconda apertura (stesso storage): nascosto; riapertura volontaria; reload -> di nuovo nascosto.
{
  const st = makeStorage({ initial: { 'mri.introBanner.v1': '1', 'meteorisk.legendCollapse.v1': '{"radar":true}' } });
  const s = makeSandbox({ storage: st });
  check('B2: seconda apertura (flag \'1\' presente) -> banner nascosto, aria-expanded=false, chiavi esistenti intatte',
    s.banner.hidden === true && s.reopen.getAttribute('aria-expanded') === 'false' &&
    st.map['meteorisk.legendCollapse.v1'] === '{"radar":true}');
  s.win.mriIntroBannerShow();
  check('B2b: riapertura dal pulsante Info -> banner visibile, focus sul banner, aria-expanded=true, flag ancora \'1\'',
    s.banner.hidden === false && s.banner.focused === 1 && s.reopen.getAttribute('aria-expanded') === 'true' &&
    st.map['mri.introBanner.v1'] === '1');
  // Nuovo caricamento con lo stesso storage: la riapertura NON e' persistente, resta nascosto.
  const s2 = makeSandbox({ storage: makeStorage({ initial: Object.assign({}, st.map) }) });
  check('B2c: dopo riapertura volontaria, al reload successivo il banner e\' di nuovo nascosto (one-time assoluto)',
    s2.banner.hidden === true);
  s2.win.mriIntroBannerShow();
  s2.win.mriIntroBannerDismiss();
  check('B2d: chiudere di nuovo mantiene il flag \'1\' e nasconde il banner',
    s2.banner.hidden === true && s2.reopen.getAttribute('aria-expanded') === 'false');
}

// B3) localStorage assente: nessun crash, banner visibile a ogni apertura (fallback dichiarato).
{
  const s = makeSandbox({ storage: null });
  check('B3: localStorage assente -> nessun crash, banner visibile, isDismissed() false',
    s.win.localStorage === undefined && s.banner.hidden === false && s.win.mriIntroBanner.isDismissed() === false);
  s.win.mriIntroBannerDismiss();
  check('B3b: localStorage assente -> la chiusura nasconde il banner in sessione, senza errori',
    s.banner.hidden === true && s.reopen.getAttribute('aria-expanded') === 'false');
  const s2 = makeSandbox({ storage: null });
  check('B3c: localStorage assente -> a una nuova apertura il banner torna visibile (fallback dichiarato)',
    s2.banner.hidden === false);
}

// B4) localStorage che lancia eccezioni (Safari privato / storage negato / pieno): nessun crash.
{
  const st = makeStorage({ throwGet: true, throwSet: true });
  let throwed = null;
  let s;
  try { s = makeSandbox({ storage: st }); } catch (e) { throwed = String(e); }
  check('B4: localStorage.getItem lancia -> nessuna eccezione, banner visibile (fallback)',
    throwed === null && s.banner.hidden === false && s.win.mriIntroBanner.isDismissed() === false, throwed);
  try { s.win.mriIntroBannerDismiss(); } catch (e) { throwed = String(e); }
  check('B4b: localStorage.setItem lancia -> il dismiss non solleva, il banner si nasconde in sessione, aria-expanded=false',
    throwed === null && s.banner.hidden === true && st.setCalls === 1 && s.reopen.getAttribute('aria-expanded') === 'false');
  const s2 = makeSandbox({ storage: makeStorage({ throwGet: true }) });
  check('B4c: getItem lancia al caricamento -> banner visibile a ogni apertura', s2.banner.hidden === false);
}

// B5) Valore diverso da '1' e storage con altre chiavi: il banner si mostra, nessuna collisione.
{
  const st = makeStorage({ initial: { 'mri.introBanner.v1': '0', 'mri.newIndices': '1', 'mri_stations_series_v1': '{}' } });
  const s = makeSandbox({ storage: st });
  check('B5: flag con valore diverso da \'1\' -> banner visibile (solo \'1\' significa chiuso)',
    s.banner.hidden === false);
  s.win.mriIntroBannerDismiss();
  check('B5b: il dismiss scrive \'1\' senza toccare le altre chiavi esistenti',
    st.map['mri.introBanner.v1'] === '1' && st.map['mri.newIndices'] === '1' && st.map['mri_stations_series_v1'] === '{}');
}

// B6) Azioni rapide: select + selectProduct(value), flag salvato, banner nascosto, focus sulla tendina.
{
  const calls = [];
  const st = makeStorage();
  const s = makeSandbox({ storage: st, selectProduct: (v) => calls.push(v) });
  s.win.mriIntroOpenProduct('live');
  check('B6: "Apri il LIVE" -> select.value=live, selectProduct(\'live\') chiamata, flag \'1\', banner nascosto, aria-expanded=false, focus su #product-select',
    s.sel.value === 'live' && calls.length === 1 && calls[0] === 'live' &&
    st.map['mri.introBanner.v1'] === '1' && s.banner.hidden === true &&
    s.reopen.getAttribute('aria-expanded') === 'false' && s.sel.focused === 1);
  const st2 = makeStorage();
  const s2 = makeSandbox({ storage: st2, selectProduct: () => { throw new Error('selectProduct boom'); } });
  let err = null;
  try { s2.win.mriIntroOpenProduct('forecast-maps'); } catch (e) { err = String(e); }
  check('B6b: selectProduct che lancia -> nessun crash, flag salvato, banner nascosto, select.value aggiornato',
    err === null && s2.sel.value === 'forecast-maps' && st2.map['mri.introBanner.v1'] === '1' && s2.banner.hidden === true);
  const st3 = makeStorage();
  const s3 = makeSandbox({ storage: st3 });
  let err3 = null;
  try { s3.win.mriIntroOpenProduct('rischi'); } catch (e) { err3 = String(e); }
  check('B6c: senza selectProduct definita -> nessun crash, flag salvato, banner nascosto',
    err3 === null && s3.sel.value === 'rischi' && st3.map['mri.introBanner.v1'] === '1' && s3.banner.hidden === true);
}

// B7) Elementi assenti / DOM in caricamento: nessun crash.
{
  let err = null, s;
  try { s = makeSandbox({ noBanner: true }); } catch (e) { err = String(e); }
  check('B7: #intro-banner assente -> lo script non lancia e l\'API resta disponibile',
    err === null && typeof s.win.mriIntroBanner.show === 'function' &&
    s.win.mriIntroBanner.show() === false && s.win.mriIntroBannerDismiss() === true);
  let err2 = null, s2;
  try { s2 = makeSandbox({ noReopen: true, noSelect: true }); } catch (e) { err2 = String(e); }
  check('B7b: #intro-reopen e #product-select assenti -> nessun crash, banner mostrato, openProduct non lancia',
    err2 === null && s2.banner.hidden === false && s2.win.mriIntroOpenProduct('live') === true && s2.banner.hidden === true);
  const s3 = makeSandbox({ readyState: 'loading' });
  const hasDcl = (s3.docListeners.DOMContentLoaded || []).length === 1;
  if (hasDcl) s3.docListeners.DOMContentLoaded[0]();
  check('B7c: DOM in caricamento -> listener DOMContentLoaded registrato una volta, sync aria-expanded al DOM pronto, nessun crash',
    hasDcl && s3.banner.hidden === false && s3.reopen.getAttribute('aria-expanded') === 'true');
}

console.log('\nRESULT: ' + (failures === 0 ? 'PASS' : 'FAIL') + ' (' + failures + ' errori)');
process.exit(failures === 0 ? 0 : 1);
