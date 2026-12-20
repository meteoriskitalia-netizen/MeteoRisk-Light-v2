// 1.3.2.3 — CELLE TRACCIATE nel LIVE: osservato vs stimato.
// Estrae le FUNZIONI VERE dall'HTML (nessuna copia) e le esegue in sandbox.
// Regola: il layer disegna di default SOLO le track ATTIVE OSSERVATE
// all'ultimo frame; i punti coasted (observed=false / position_source=coasted)
// non sono mai presentati come osservati; stimate/terminate sono contate e
// accessibili col toggle 'Mostra anche stimate/terminate'.
import fs from 'node:fs';
import vm from 'node:vm';
import { appHtml, appVersion } from './_app_path.mjs';

const html = appHtml();
const VER = appVersion();

function extract(startMarker, endMarker) {
  const i = html.indexOf(startMarker);
  if (i < 0) throw new Error('marcatore iniziale assente: ' + startMarker);
  const j = html.indexOf(endMarker, i);
  if (j < 0) throw new Error('marcatore finale assente: ' + endMarker);
  return html.slice(i, j);
}

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail ? ' -- ' + detail : ''));
  }
}

// --- 1. funzioni di stato osservato/stimato ---------------------------------
const helpers = extract('function cellsPointObserved(p) {',
                        '// Freschezza del file: manca / senza data');
const sandbox = {
  console,
  isFinite,
  Number,
  Math,
  String,
  scFmtInt: (v) => String(v),
  scFmtDec: (v) => String(v),
  scCompass: () => 'E',
  escapeHtml: (v) => String(v),
};
vm.createContext(sandbox);
vm.runInContext(helpers, sandbox);

const obs = (lon, ts, fi) => ({ lonlat: [lon, 45.0], frame_index: fi, timestamp: ts, timestamp_ms: 1000 + fi });
const coasted = (lon, ts, fi) => ({ lonlat: [lon, 45.0], frame_index: fi, timestamp: ts, timestamp_ms: 1000 + fi, observed: false, position_source: 'coasted' });

check('punto osservato (senza campi espliciti) = observed',
      sandbox.cellsPointObserved(obs(12, 'T0', 0)) === true);
check('punto coasted NON e osservato',
      sandbox.cellsPointObserved(coasted(12, 'T0', 1)) === false);

const trkActive = {
  track_id: 1, status: 'active', n_frames: 3, n_observed: 3, n_coasted: 0,
  last_point_observed: true, last_point_coasted: false,
  last_observed_time: '2026-12-20T10:00:00Z',
  points: [obs(12.0, 'T0', 0), obs(12.1, 'T1', 1), obs(12.2, 'T2', 2)],
};
const stA = sandbox.cellsTrackStatus(trkActive);
check('attiva osservata all\'ultimo frame: activeObserved=true',
      stA.activeObserved === true && stA.lastCoasted === false);
check('testo stato attiva osservata',
      /attiva/.test(sandbox.cellsTrackStatusText(trkActive)) &&
      /osservata all'ultimo frame/.test(sandbox.cellsTrackStatusText(trkActive)),
      sandbox.cellsTrackStatusText(trkActive));

const trkLastCoast = {
  track_id: 2, status: 'active', n_frames: 3, n_observed: 2, n_coasted: 1,
  last_point_observed: false, last_point_coasted: true,
  points: [obs(12.0, 'T0', 0), obs(12.1, 'T1', 1), coasted(12.2, 'T2', 2)],
};
const stC = sandbox.cellsTrackStatus(trkLastCoast);
check('ultimo punto coasted: NON activeObserved e lastCoasted=true',
      stC.activeObserved === false && stC.lastCoasted === true &&
      stC.nObserved === 2 && stC.nCoasted === 1,
      JSON.stringify(stC));
check('testo dichiara ultimo punto STIMATO',
      /STIMATO/.test(sandbox.cellsTrackStatusText(trkLastCoast)),
      sandbox.cellsTrackStatusText(trkLastCoast));

const trkDead = {
  track_id: 3, status: 'dead', death_kind: 'dissipated', n_frames: 2,
  points: [obs(12.0, 'T0', 0), obs(12.1, 'T1', 1)],
};
const stD = sandbox.cellsTrackStatus(trkDead);
check('track morta: activeObserved=false, non coasted',
      stD.activeObserved === false && stD.active === false && stD.lastCoasted === false);
check('testo morte con death_kind dichiarato',
      /terminata \(dissipated\)/.test(sandbox.cellsTrackStatusText(trkDead)),
      sandbox.cellsTrackStatusText(trkDead));

const trkDeadCoast = {
  track_id: 4, status: 'dead', death_kind: 'lost', n_frames: 2,
  points: [obs(12.0, 'T0', 0), coasted(12.1, 'T1', 1)],
};
const stDC = sandbox.cellsTrackStatus(trkDeadCoast);
check('track morta con ultimo punto stimato: lastCoasted=true',
      stDC.activeObserved === false && stDC.lastCoasted === true);

// payload vecchio senza n_observed/n_coasted: conteggi ricavati dai punti
const legacy = {
  track_id: 5, status: 'active', n_frames: 2,
  points: [obs(12.0, 'T0', 0), obs(12.1, 'T1', 1)],
};
const stL = sandbox.cellsTrackStatus(legacy);
check('payload vecchio senza campi observed: fallback observed=true',
      stL.activeObserved === true && stL.nObserved === 2 && stL.nCoasted === 0);

// --- 2. lista "Celle tracciate": Top-10 solo attive osservate --------------
const listCode = extract('function renderScTrackedCells(payload) {',
                         '// ============ CELLE TRACCIATE: layer mappa');
const els = { 'sc-tracked-list': { innerHTML: '' }, 'sc-tracked-summary': { textContent: '' } };
const sbox2 = {
  console,
  document: { getElementById: (id) => els[id] || null },
  Array, Object, Number, String, Math, isFinite,
  scFmtInt: (v) => String(v),
  scFmtDec: (v) => String(v),
  escapeHtml: (v) => String(v),
  SC_SYSTEM_TYPE_LABELS: { isolated_cell: 'Cella isolata' },
  scTrackedOrg: (c) => (c && isFinite(c.organization_score)) ? Number(c.organization_score) : null,
  scTrackedCellName: (c) => 'Cella #' + c.track_id,
  scTrackedCellPos: (c) => 'pos',
};
vm.createContext(sbox2);
vm.runInContext(helpers + listCode, sbox2);

const payload = { tracks: [] };
for (let i = 1; i <= 12; i++) {
  payload.tracks.push({
    track_id: i, status: 'active', organization_score: 90 - i,
    system_type: i === 1 ? { value: 'isolated_cell' } : null,
    n_frames: 3, n_observed: 3, n_coasted: 0, last_point_observed: true,
    points: [obs(12, 'T0', 0), obs(12.1, 'T1', 1), obs(12.2, 'T2', 2)],
  });
}
payload.tracks.push({
  track_id: 101, status: 'dead', death_kind: 'dissipated', organization_score: 99,
  points: [obs(12, 'T0', 0), obs(12.1, 'T1', 1)],
});
payload.tracks.push({
  track_id: 102, status: 'active', organization_score: 98,
  points: [obs(12, 'T0', 0), obs(12.1, 'T1', 1), coasted(12.2, 'T2', 2)],
});
sbox2.renderScTrackedCells(payload);
const listHtml = els['sc-tracked-list'].innerHTML;
check('lista: mostra le prime 10 attive osservate', /Cella #1 /.test(listHtml) && /Cella #10 /.test(listHtml));
check('lista: NON mostra la track morta con org alta', !/Cella #101/.test(listHtml));
check('lista: NON mostra la track con ultimo punto stimato', !/Cella #102/.test(listHtml));
check('lista: conserva la tassonomia Tipo: dal system_type',
      /Cella #1 · attiva · osservata all'ultimo frame/.test(listHtml) && /Tipo: Cella isolata/.test(listHtml),
      listHtml.slice(0, 300));
check('lista: footer dichiara attive osservate e stimate/terminate',
      /12 attive osservate all'ultimo frame/.test(listHtml) &&
      /2 stimate\/terminate \(1 con ultimo punto stimato, 1 terminate\)/.test(listHtml),
      listHtml.slice(-420));
check('lista: summary con conteggio attive e totale',
      /Celle tracciate \(12 attive · 14\)/.test(els['sc-tracked-summary'].textContent),
      els['sc-tracked-summary'].textContent);

// --- 3. regole client dichiarate nell'HTML ---------------------------------
check('default: solo attive osservate (liveShowCellsAll = false)',
      /var liveShowCellsAll = false;/.test(html));
check('toggle "Mostra anche stimate/terminate" presente',
      /id="live-cells-show-all"/.test(html) && /function toggleLiveCellsAll\(on\)/.test(html));
check('canvas: default solo actives; stimate/terminate solo col toggle',
      /var list = liveShowCellsAll \? others\.concat\(actives\) : actives;/.test(html) &&
      /if \(isOther && !liveShowCellsAll\) continue;/.test(html));
check('canvas: marker cavo/tratteggiato per stimate e grigio per terminate',
      /ctx\.setLineDash\(stt\.lastCoasted \? \[2\.2, 2\.2\] : \[\]\)/.test(html));
check('legenda: non promette piu tutti i track come osservati',
      !/tutti i track di cella del radar \(osservati, non modello\)/.test(html) &&
      /attive osservate all'ultimo frame/.test(html));
check('popup: dichiara ultimo punto STIMATO e ultima osservazione',
      /ultimo punto STIMATO \(coasted\): posizione propagata, NON osservata/.test(html) &&
      /ultima osservazione: /.test(html));
check('conteggio: attive osservate / stimate / terminate',
      /attive osservate all'ultimo frame/.test(html) &&
      /ultimo punto stimato/.test(html) && /terminale|terminate/.test(html));
check('versione app = APP_FILE di VERSION (' + VER + ')',
      html.includes("const APP_VERSION = '" + VER + "';"));
check('sw.js CACHE_NAME = mri-' + VER,
      fs.readFileSync(new URL('../../sw.js', import.meta.url), 'utf8')
        .includes("var CACHE_NAME = 'mri-" + VER + "';"));

if (failures) {
  console.log('RESULT: FAIL (' + failures + ')');
  process.exit(1);
}
console.log('RESULT: PASS');
