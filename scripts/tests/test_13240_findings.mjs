#!/usr/bin/env node
// TEST 1.3.2.41 (BUILD 304) - CHIUSURA DEI 4 FINDING CLIENT (C F11, C F14, D F3, D F12).
//
// COSA COPRE:
//   C F11: client/dpc_zones_module.js rimosso; il modulo DPC attivo e' quello
//          inline nell'HTML (computeRisksForDualAgg, window.LOCAL_DPC_ZONES);
//          nessun riferimento residuo in HTML/sw/workflow/deploy/script.
//   C F14: fogScoreC ha UNA sola definizione nell'HTML (gia' dedup 1.3.2.28),
//          nessuna assegnazione alternativa; formula invariata verificata in VM.
//   D F3:  nowcast N1 nel browser non avviato (solo server, dal 1.3.2.37);
//          worker/core come libreria: DEFAULT_CONFIG.n1.motionScale = 0.8 =
//          MOTION_SPEED_FACTOR del server, config HTML postata con 0.8, e
//          nowcastN1 applica davvero motionScale (VM numerica: spostamento 0.8x).
//   D F12: con timeline attiva il selettore run e' VISIBILE, elenca le run della
//          timeline (corrente + storiche), la scelta porta al primo frame della
//          run, il valore segue il frame mostrato, la completezza mostra i frame
//          della run nella timeline / attesi; fallback index.json invariato.
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { appPath, appHtml, REPO_ROOT } from './_app_path.mjs';

const ROOT = REPO_ROOT;
const src = appHtml();
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const workerSrc = fs.readFileSync(path.join(ROOT, 'client', 'nowcast-worker.js'), 'utf8');
const coreSrc = fs.readFileSync(path.join(ROOT, 'client', 'nowcast-core.js'), 'utf8');
const serverNowcast = fs.readFileSync(path.join(ROOT, 'scripts', 'radar_engine', 'nowcast_field.py'), 'utf8');
const deploySrc = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');

let failures = 0;
let checks = 0;
function ok(label, cond, detail = '') {
  checks++;
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ' - ' + String(detail).slice(0, 300) : ''}`);
  if (!cond) failures++;
}
function grabFunction(name) {
  const start = src.indexOf('function ' + name + '(');
  if (start < 0) return '';
  const end = src.indexOf('\n}\n', start);
  if (end < 0) return '';
  return src.slice(start, end + 2);
}
function loadCjs(file) {
  const code = fs.readFileSync(file, 'utf8');
  const m = { exports: {} };
  const req = (p) => {
    if (p === './nowcast-core.js' || p === 'nowcast-core.js') return loadCjs(path.join(ROOT, 'client', 'nowcast-core.js'));
    throw new Error('require non previsto: ' + p);
  };
  const fn = new Function('module', 'exports', 'require', '__dirname', '__filename', code);
  fn(m, m.exports, req, path.dirname(file), file);
  return m.exports;
}

// =========================================================================
// C F11 - client/dpc_zones_module.js rimosso, modulo inline attivo
// =========================================================================
console.log('\nC F11 - dpc_zones_module.js stale rimosso');
ok('C11.1: client/dpc_zones_module.js NON esiste piu\'', !fs.existsSync(path.join(ROOT, 'client', 'dpc_zones_module.js')));
const clientFiles = fs.readdirSync(path.join(ROOT, 'client')).sort();
ok('C11.2: client/ contiene solo nowcast-core.js e nowcast-worker.js',
  clientFiles.join(',') === 'nowcast-core.js,nowcast-worker.js', clientFiles.join(','));
ok('C11.3: modulo DPC attivo inline nell\'HTML (LOCAL_DPC_ZONES + computeRisksForDualAgg)',
  src.includes('window.LOCAL_DPC_ZONES') && src.includes('computeRisksForDualAgg') &&
  src.includes('function computeRisksForDualAgg(') && src.includes('function attachZonePointAggs(') &&
  src.includes('function provincePointAggKey('));
let refs = [];
for (const rel of ['sw.js', 'scripts/deploy/build_pages_site.sh', 'server.js', 'build.js', 'resolve_app_html.mjs', 'mri-light-1.3.2.41.html']) {
  const t = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  if (rel.endsWith('.html')) {
    if (/<script[^>]*dpc_zones_module/.test(t) || /src=["'][^"']*dpc_zones_module/.test(t)) refs.push(rel);
  } else if (rel.endsWith('build_pages_site.sh')) {
    if (/cp\s+[^\n]*dpc_zones_module/.test(t)) refs.push(rel);
  } else if (t.includes('dpc_zones_module')) refs.push(rel);
}
const wfDir = path.join(ROOT, '.github', 'workflows');
for (const f of fs.readdirSync(wfDir)) {
  if (fs.readFileSync(path.join(wfDir, f), 'utf8').includes('dpc_zones_module')) refs.push('workflow:' + f);
}
ok('C11.4: nessun riferimento a dpc_zones_module in HTML/sw/deploy/workflow/script', refs.length === 0, refs.join(','));
ok('C11.5: build_pages_site.sh copia in _site/client/ solo i 2 file nowcast (non dpc_zones_module)',
  deploySrc.includes('cp client/nowcast-core.js _site/client/nowcast-core.js') &&
  deploySrc.includes('cp client/nowcast-worker.js _site/client/nowcast-worker.js') &&
  !/cp\s+[^\n]*dpc_zones_module/.test(deploySrc));

// =========================================================================
// C F14 - fogScoreC: una sola definizione, formula invariata
// =========================================================================
console.log('\nC F14 - fogScoreC definizione unica');
const defs = (src.match(/function\s+fogScoreC\s*\(/g) || []).length;
const assigns = (src.match(/fogScoreC\s*=\s*function/g) || []).length;
ok('C14.1: esattamente 1 definizione di fogScoreC e 0 assegnazioni alternative', defs === 1 && assigns === 0, `defs=${defs} assigns=${assigns}`);
const fogFn = grabFunction('fogScoreC');
const fogConsts = 'var FOG_DPD_SAT = 1.0, FOG_DPD_DRY = 4.0; var FOG_WIND_CALM = 4.0, FOG_WIND_MIXED = 22.0; var FOG_RH_LOW = 80.0, FOG_RH_HIGH = 100.0;';
const fogSb = {};
vm.createContext(fogSb);
vm.runInContext(fogConsts + '\n' + fogFn, fogSb);
const fscore = fogSb.fogScoreC;
ok('C14.2: formula invariata (dpd=2, vento=4, RH=95 -> 77; saturazione a 100)',
  typeof fscore === 'function' && fscore(2, 4, 95) === 77 && fscore(1, 2, 100) === 100 && fscore(9, 30, 50) === 0,
  `f(2,4,95)=${fscore(2, 4, 95)} f(1,2,100)=${fscore(1, 2, 100)}`);
ok('C14.3: input mancante o non finito -> null', fscore(null, 4, 95) === null && fscore(2, NaN, 95) === null);

// =========================================================================
// D F3 - motionScale nel worker N1 client allineato al server (0.8)
// =========================================================================
console.log('\nD F3 - motionScale worker N1 (client N1 non piu\' mostrato, libreria allineata)');
const W = loadCjs(path.join(ROOT, 'client', 'nowcast-worker.js'));
const Core = loadCjs(path.join(ROOT, 'client', 'nowcast-core.js'));
ok('D3.1: server MOTION_SPEED_FACTOR = 0.8 (nowcast_field.py)',
  /MOTION_SPEED_FACTOR\s*=\s*0\.8\b/.test(serverNowcast));
ok('D3.2: worker DEFAULT_CONFIG.n1.motionScale === 0.8', W.DEFAULT_CONFIG.n1.motionScale === 0.8, String(W.DEFAULT_CONFIG.n1.motionScale));
ok('D3.3: worker _setConfig({}) conserva n1.motionScale 0.8 e accetta override',
  W._setConfig({}).n1.motionScale === 0.8 && W._setConfig({ n1: { motionScale: 0.8, capKmh: 110 } }).n1.motionScale === 0.8);
ok('D3.4: HTML posta al worker n1.motionScale: 0.8 + worker passa cfg.n1 a Core.nowcastN1',
  /n1: \{ itersQ: 4, itersH: 3, pairs: 2, blurMethod: 'box', smoothKm: 8, capKmh: 110, persistenceFallback: true,\s*\n\s*motionScale: 0\.8,/.test(src) &&
  /var opts = mergeConfig\(cfg\.n1 \|\| \{\}, \{/.test(workerSrc) &&
  /Core\.nowcastN1\(fields, valids, H, W, grid\.pixel_km, opts\)/.test(workerSrc));
ok('D3.5: dal 1.3.2.37 N1 browser non avviato (nowcastClientRefresh solo server, nessun startJob)',
  /function nowcastClientRefresh\(force\) \{[\s\S]*?nowcastClient\.state = 'server';[\s\S]*?\n        return;\n    \}/.test(src) &&
  !/function nowcastClientRefresh\(force\) \{[\s\S]*?nowcastClientStartJob\(slotMs\);[\s\S]*?\n    \}/.test(src));
// VM numerica: nowcastN1 con motionScale 0.8 sposta il baricentro di ~0.8x rispetto a 1.0
{
  const H = 80, Wd = 100;
  const mk = (cx, cy) => {
    const f = new Float32Array(H * Wd);
    for (let r = 0; r < H; r++) for (let c = 0; c < Wd; c++) {
      const dx = c - cx, dy = r - cy;
      const g = 5.0 * Math.exp(-(dx * dx + dy * dy) / (2 * 12 * 12));
      f[r * Wd + c] = g > 0.05 ? g : 0;
    }
    return f;
  };
  const valid = new Uint8Array(H * Wd);
  for (let r = 0; r < H; r++) for (let c = 0; c < Wd; c++) valid[r * Wd + c] = (r > 3 && r < H - 3 && c > 3 && c < Wd - 3) ? 1 : 0;
  const frames = [], masks = [];
  for (let k = 0; k < 6; k++) { frames.push(mk(30 + k * 1.5, 40 + k * 0.5)); masks.push(valid); }
  const cent = (f) => {
    let sx = 0, sy = 0, sw = 0;
    for (let r = 0; r < H; r++) for (let c = 0; c < Wd; c++) { const v = f[r * Wd + c]; if (v > 0.05) { sx += c * v; sy += r * v; sw += v; } }
    return { x: sx / sw, y: sy / sw };
  };
  const baseOpts = { leads: [30], itersQ: 4, itersH: 3, pairs: 2, blurMethod: 'box', smoothKm: 8, capKmh: 110,
    persistenceFallback: true, hfRestore: false, firstLeadObserved: true };
  const r1 = Core.nowcastN1(frames, masks, H, Wd, 1.73, Object.assign({}, baseOpts, { motionScale: 1.0 }));
  const r08 = Core.nowcastN1(frames, masks, H, Wd, 1.73, Object.assign({}, baseOpts, { motionScale: 0.8 }));
  const c0 = cent(frames[5]), c1 = cent(r1.leads[30]), c08 = cent(r08.leads[30]);
  const d1 = Math.hypot(c1.x - c0.x, c1.y - c0.y);
  const d08 = Math.hypot(c08.x - c0.x, c08.y - c0.y);
  const ratio = d1 > 0.01 ? d08 / d1 : 0;
  ok('D3.6: nowcastN1 applica motionScale (spostamento a +30 con 0.8 = ~0.8x di 1.0)',
    r1.ok && r08.ok && ratio >= 0.70 && ratio <= 0.90, `d1=${d1.toFixed(2)} d08=${d08.toFixed(2)} ratio=${ratio.toFixed(3)}`);
  ok('D3.7: core VERSION invariata 1.1.1 e default libreria motionScale documentato',
    Core.VERSION === '1.1.1' && coreSrc.includes('motionScale (1)') && coreSrc.includes('var motionScale = opts.motionScale === undefined ? 1.0 : opts.motionScale;'));
}

// =========================================================================
// D F12 - selettore run visibile e funzionante con timeline attiva
// =========================================================================
console.log('\nD F12 - selettore run con timeline FM2 attiva');
{
  function makeSelect() {
    const el = { style: {}, value: '', disabled: true, title: '', options: [], textContent: '' };
    Object.defineProperty(el, 'innerHTML', {
      get() { return ''; },
      set(v) { if (v === '') el.options = []; }
    });
    el.appendChild = (o) => { el.options.push(o); };
    return el;
  }
  const els = { 'fm-run-select': makeSelect(), 'fm-run-completion': { style: {}, textContent: '', title: '' }, 'fm-timeline-run': { style: {}, textContent: '', title: '' } };
  const st = { moved: 0, stopped: 0, rebuilt: 0, populated: 0, synced: 0, display: null };
  const frames = [
    { valid_time: '2026-12-30T00:00Z', run_id: 'R0', bucket: 0, file: 'a.webp' },
    { valid_time: '2026-12-30T03:00Z', run_id: 'R0', bucket: 0, file: 'b.webp' },
    { valid_time: '2026-12-30T06:00Z', run_id: 'R0', bucket: 0, file: 'c.webp' },
    { valid_time: '2026-12-30T09:00Z', run_id: 'R1', bucket: 1, file: 'd.webp' },
    { valid_time: '2026-12-30T12:00Z', run_id: 'R1', bucket: 1, file: 'e.webp' }
  ];
  const tlDoc = {
    domains: {
      ecmwf_ifs025: {
        current_run: 'R0',
        runs: [
          { run_id: 'R0', reference_time: '2026-12-30T06:00:00Z', expected_frames: 4, bucket: 0 },
          { run_id: 'R1', reference_time: '2026-12-30T00:00:00Z', expected_frames: 5, bucket: 1 }
        ],
        timeline_groups: { g: { timeline: frames } }
      }
    }
  };
  const sb = {
    console,
    document: { createElement: () => ({ value: '', textContent: '' }) },
    fmEl: (id) => els[id] || null,
    fmTimeline: tlDoc,
    fmDomain: 'ecmwf_ifs025',
    fmVariable: 'temperature_2m',
    fmIdx: 1,
    fmSelectedRunId: null,
    fmRunManual: false,
    fmIsPlaying: true,
    fmFrameSkipAttempts: 0,
    fmLayerKey: 'k',
    __frames: frames,
    fmTimelineFramesActive: () => sb.__frames,
    fmTimelineBucketValue: (e) => (isFinite(Number(e && e.bucket)) && Number(e.bucket) >= 0) ? Number(e.bucket) : 0,
    fmTimelineRunRecord: (entry) => (sb.fmTimeline.domains.ecmwf_ifs025.runs || []).find((r) => r.run_id === entry.run_id) || null,
    fmTimelineRunReference: (entry) => { const r = sb.fmTimelineRunRecord(entry); return (r && (r.reference_time || r.generated_at)) || null; },
    fmTimelineRunLabel: (entry) => 'run ' + (entry && entry.run_id),
    fmMarkUserMovedFrame: () => { st.moved++; },
    fmStopPlay: () => { st.stopped++; },
    fmPopulateTimes: () => { st.populated++; },
    fmSyncSlider: () => { st.synced++; },
    fmUpdateRunDisplay: (v) => { st.display = v; },
    fmRebuild: () => { st.rebuilt++; },
    fmDeadWebpIs: () => false,
    fmTimelineFileUrl: (e) => 'url:' + e.file,
    fmDisplayValidTimes: () => sb.__frames.map((f) => f.valid_time),
    fmWebpTheme: () => 'light',
    fmVarLabel: (v) => String(v),
    fmRunDomainEntry: () => null,
    fmSelectedRun: () => ({ expected_frames: 2 }),
    fmSelectedRunVariable: () => ({ themes: { light: { valid_times: ['a', 'b'] } } }),
    fmResetPlayerForModelChange: () => { st.reset++; },
    fmStartFrameIndex: () => 0
  };
  vm.createContext(sb);
  const fnNames = ['fmRunOptionLabel', 'fmTimelineRuns', 'fmPopulateRunSelector', 'fmUpdateRunCompletion',
    'fmSyncRunSelectorToFrame', 'fmRunChanged', 'fmUpdateTimelineRunLabel'];
  let fnCode = '';
  for (const n of fnNames) {
    const code = grabFunction(n);
    if (!code) throw new Error('funzione non estratta: ' + n);
    fnCode += code + '\n';
  }
  vm.runInContext(fnCode, sb);

  sb.fmPopulateRunSelector();
  const sel = els['fm-run-select'];
  const comp = els['fm-run-completion'];
  ok('D12.1: con timeline il selettore e\' VISIBILE e abilitato (2 run), non piu\' display:none', sel.style.display === '' && sel.disabled === false);
  ok('D12.2: opzioni = run della timeline ordinate per bucket (R0 corrente, R1 storica) con conteggi',
    sel.options.length === 2 && sel.options[0].value === 'R0' && sel.options[1].value === 'R1' &&
    /3\/4 frame/.test(sel.options[0].textContent) && /corrente/.test(sel.options[0].textContent) &&
    /2\/5 frame/.test(sel.options[1].textContent) && !/corrente/.test(sel.options[1].textContent),
    sel.options.map((o) => o.value + ':' + o.textContent).join(' | '));
  ok('D12.3: valore iniziale = run del frame corrente (R0) e completezza 3/4 = 75%',
    sel.value === 'R0' && sb.fmSelectedRunId === 'R0' && comp.textContent === '3/4 frame · 75%' && comp.style.display === '',
    comp.textContent);

  sel.value = 'R1';
  sb.fmRunChanged();
  ok('D12.4: scelta run storica -> salto al PRIMO frame della run (indice 3), stop play, no riancoraggio, rebuild',
    sb.fmIdx === 3 && st.stopped === 1 && st.moved === 1 && st.rebuilt === 1 && st.populated === 1 &&
    sb.fmRunManual === true && sb.fmSelectedRunId === 'R1');
  ok('D12.5: run display e completezza aggiornati alla run scelta (R1: 2/5 = 40%)',
    st.display === '2026-12-30T00:00:00Z' && comp.textContent === '2/5 frame · 40%', String(st.display) + ' | ' + comp.textContent);

  sb.fmIdx = 0;
  sb.fmUpdateTimelineRunLabel();
  ok('D12.6: muovendo il frame sulla run corrente il selettore segue il frame (R0) e la completezza torna 3/4',
    sel.value === 'R0' && sb.fmSelectedRunId === 'R0' && comp.textContent === '3/4 frame · 75%' &&
    els['fm-timeline-run'].textContent === 'run R0', sel.value + ' | ' + comp.textContent);

  // timeline con una sola run -> visibile ma disabilitato
  sb.__frames = frames.slice(0, 3);
  sb.fmIdx = 0;
  sb.fmPopulateRunSelector();
  ok('D12.7: timeline con una sola run -> selettore visibile, 1 opzione, disabilitato',
    sel.style.display === '' && sel.disabled === true && sel.options.length === 1 && sel.value === 'R0');

  // fallback senza timeline (index.json): comportamento storico invariato
  sb.__frames = [];
  sb.fmTimeline = null;
  sb.fmRunDomainEntry = () => ({ current_run: 'R9', runs: [{ id: 'R9', reference_time: '2026-12-30T06:00:00Z', frames_available: 2, expected_frames: 2 }] });
  sb.fmPopulateRunSelector();
  ok('D12.8: fallback senza timeline invariato (index.json): selettore visibile, opzione run, completezza WebP',
    sel.style.display === '' && sel.options.length === 1 && sel.value === 'R9' && sel.disabled === true &&
    comp.textContent === '2/2 frame · 100%' && /Completezza dei frame WebP/.test(comp.title),
    comp.textContent + ' | ' + comp.title);
  ok('D12.9: wiring statico: fmUpdateTimelineRunLabel chiama fmSyncRunSelectorToFrame; fmRunChanged ha il ramo timeline',
    /el\.title = entry \? \('Frame '[\s\S]{0,240}fmSyncRunSelectorToFrame\(\);/.test(src) &&
    /function fmRunChanged\(\) \{[\s\S]{0,200}var tlFrames = fmTimelineFramesActive\(\);/.test(src) &&
    /function fmPopulateRunSelector\(\) \{[\s\S]{0,260}var tlRuns = fmTimelineRuns\(\);/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${checks - failures}/${checks})`);
process.exit(failures === 0 ? 0 : 1);
