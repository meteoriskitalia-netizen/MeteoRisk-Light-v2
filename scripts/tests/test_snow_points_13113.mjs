// 1.3.1.13 - test dedicato layer «Neve prevista (punti 306)».
// Estrae il blocco //#snow13113# dall'HTML vero (nessuna copia) e lo esegue in
// sandbox. Verifica filtro SWE>0 + snow_fraction>=0,5, quota FL-500 (+/-300),
// FL mancante -> null con motivo (mai inventata, non usata come filtro unico),
// classi colore/intensita', modo Tutto il giorno (max orario), popup con unita'
// e n/d, etichetta data, e presenza di toggle/legenda/hook nel client.
import fs from 'node:fs';
import vm from 'node:vm';
import { appPath } from './_app_path.mjs';

const html = fs.readFileSync(appPath(), 'utf8');
const i0 = html.indexOf('//#snow13113# BEGIN');
const i1 = html.indexOf('//#snow13113# END');
if (i0 < 0 || i1 < 0) throw new Error('blocco //#snow13113# assente');
const block = html.slice(i0, i1);
const sandbox = { console, Date, Math, Number, String, isFinite, parseInt, Infinity };
vm.createContext(sandbox);
vm.runInContext(block, sandbox);

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail !== undefined ? ' -- ' + JSON.stringify(detail) : ''));
  }
}

function localHourly(overrides) {
  // 48 ore (2 giorni): tutti 0, poi override {indice: valore}
  const h = {
    snowfall_water_equivalent: new Array(48).fill(0),
    precipitation: new Array(48).fill(0),
    freezing_level_height: new Array(48).fill(2000),
  };
  for (const idxStr of Object.keys(overrides || {})) {
    const idx = Number(idxStr);
    const o = overrides[idxStr];
    if (o.swe !== undefined) h.snowfall_water_equivalent[idx] = o.swe;
    if (o.precip !== undefined) h.precipitation[idx] = o.precip;
    if (o.fl !== undefined) h.freezing_level_height[idx] = o.fl;
  }
  return h;
}

// --- classi intensita' / colori ---
{
  const C = sandbox.snowPointsClassify;
  check('classe debole <0.5', C(0.1).key === 'debole' && C(0.1).color === '#7dd3fc' && C(0.49).key === 'debole');
  check('classe moderata 0.5-2', C(0.5).key === 'moderata' && C(1.9).key === 'moderata' && C(0.5).color === '#3b82f6');
  check('classe forte 2-4', C(2).key === 'forte' && C(3.9).key === 'forte' && C(2).color === '#6366f1');
  check('classe molto forte >=4', C(4).key === 'molto_forte' && C(6.8).key === 'molto_forte' && C(4).color === '#a855f7');
  check('SWE <= 0 -> nessuna classe', C(0) === null && C(-0.1) === null && C(null) === null);
}

// --- quota neve stimata FL - 500 (+/-300) ---
{
  const S = sandbox.snowPointsSnowLevel;
  const a = S(2040);
  check('quota = FL - 500 (2040 -> 1540)', a.value === 1540 && a.range_m === 300 && a.offset_m === 500 && a.null_reason === null, a);
  const b = S(null);
  check('FL null -> quota null con motivo', b.value === null && b.null_reason === 'freezing_level_height_missing', b);
  const c = S(undefined);
  check('FL undefined -> quota null con motivo', c.value === null && c.null_reason === 'freezing_level_height_missing', c);
}

// --- evaluate: filtro e caso misto ---
const meta = [
  { index: 1, sigla: 'AO', lat: 45.8, lon: 7.4, elevation: 2330, is_virtual: false },
  { index: 2, sigla: 'CN', lat: 44.4, lon: 7.5, elevation: 2174, is_virtual: false },
  { index: 3, sigla: 'VA', lat: 45.9, lon: 8.6, elevation: 1638, is_virtual: false },
  { index: 4, sigla: 'TO', lat: 45.0, lon: 7.7, elevation: 1500, is_virtual: false },
  { index: 5, sigla: 'SO', lat: 46.2, lon: 9.4, elevation: 1200, is_virtual: false },
  { index: 6, sigla: 'XX', lat: 46.5, lon: 11.0, elevation: 1000, is_virtual: false },
  { index: 99, sigla: 'VIRT', lat: 45.0, lon: 9.0, elevation: 100, is_virtual: true },
];
const store = {
  1: { hourly: localHourly({ 19: { swe: 0.8, precip: 0.8, fl: 2040 } }) },           // passa, moderata
  2: { hourly: localHourly({ 19: { swe: 0.1, precip: 0.6, fl: 1720 } }) },           // frazione 0.167 -> escluso
  3: { hourly: localHourly({ 19: { swe: 0.2, precip: 0.2, fl: null } }) },           // passa, FL manca
  4: { hourly: localHourly({ 19: { swe: 0, precip: 0, fl: 2000 } }) },               // zero
  5: { hourly: localHourly({ 19: { swe: 0.3, precip: 0, fl: 1800 } }) },             // precip mancante
  6: { hourly: localHourly({ 19: { swe: 6, precip: 6, fl: 2000 } }) },               // passa, molto forte
  99: { hourly: localHourly({ 19: { swe: 9, precip: 9, fl: 1500 } }) },              // virtuale: mai
};
const E = sandbox.snowPointsEvaluate;
const res = E(store, meta, 0, 19);
check('ora 19: 3 punti passano su 5 reali', res.features.length === 3 && res.stats.totalPoints === 6, res.stats);
check('stats swePositive=5, excludedFraction=1, excludedPrecipMissing=1, flMissing=1',
  res.stats.swePositive === 5 && res.stats.excludedFraction === 1 &&
  res.stats.excludedPrecipMissing === 1 && res.stats.flMissing === 1, res.stats);
const f1 = res.features.find((f) => f.id === 1);
check('punto 1: SWE 0.8 mm/h, frazione 1, quota 1540, classe moderata',
  f1 && f1.swe_mm_h === 0.8 && f1.cm_h_10to1 === 0.8 && f1.snow_fraction === 1 &&
  f1.snow_level_m === 1540 && f1.snow_level_range_m === 300 &&
  f1.band.key === 'moderata' && f1.hour === 19 && f1.isDailyMax === false, f1);
const f3 = res.features.find((f) => f.id === 3);
check('punto 3 (FL mancante): incluso, quota null con motivo',
  f3 && f3.snow_level_m === null && f3.snow_level_null_reason === 'freezing_level_height_missing' &&
  f3.band.key === 'debole', f3);
check('punto 2 (frazione <0,5) escluso, punto 4 (SWE 0) escluso, virtuale escluso',
  !res.features.some((f) => f.id === 2 || f.id === 4 || f.id === 99));
const f6 = res.features.find((f) => f.id === 6);
check('punto 6 (SWE 6) molto forte', f6 && f6.band.key === 'molto_forte');

// boundary frazione 0,5 e SWE>precip
{
  const m2 = [
    { index: 1, sigla: 'A', lat: 45, lon: 7, elevation: 1000 },
    { index: 2, sigla: 'B', lat: 45, lon: 7.1, elevation: 1000 },
    { index: 3, sigla: 'C', lat: 45, lon: 7.2, elevation: 1000 },
  ];
  const s2 = {
    1: { hourly: localHourly({ 5: { swe: 0.5, precip: 1.0, fl: 1000 } }) },  // 0.5 esatto -> passa
    2: { hourly: localHourly({ 5: { swe: 0.49, precip: 1.0, fl: 1000 } }) }, // 0.49 -> escluso
    3: { hourly: localHourly({ 5: { swe: 1.0, precip: 0.5, fl: 1000 } }) },  // SWE>precip (frazione 2) -> passa
  };
  const r2 = E(s2, m2, 0, 5);
  check('soglia frazione: 0,5 passa; 0,49 no; SWE>precip passa',
    r2.features.length === 2 && r2.features.some((f) => f.id === 1) &&
    r2.features.some((f) => f.id === 3) && !r2.features.some((f) => f.id === 2), r2.stats);
}

// --- Tutto il giorno (max orario) ---
{
  const mD = [{ index: 1, sigla: 'AO', lat: 45.8, lon: 7.4, elevation: 2330 }];
  const sD = {
    1: { hourly: localHourly({
      5: { swe: 0.4, precip: 0.4, fl: 1500 },
      6: { swe: 1.2, precip: 1.2, fl: 1600 },
      7: { swe: 0.8, precip: 2.0, fl: 1600 },   // frazione 0.4 -> non candidato
      30: { swe: 7.0, precip: 7.0, fl: 1000 },  // giorno 1: ignorato per day 0
    }) },
  };
  const rD = E(sD, mD, 0, 'all');
  check('Tutto il giorno: massimo orario day 0 = ora 6 SWE 1.2, quota 1100',
    rD.features.length === 1 && rD.features[0].hour === 6 && rD.features[0].swe_mm_h === 1.2 &&
    rD.features[0].isDailyMax === true && rD.features[0].snow_level_m === 1100, rD.features[0]);
  check('stats mode day_max', rD.stats.mode === 'day_max');
}

// --- etichetta data e popup ---
{
  check('data label', sandbox.snowPointsDateLabel(0, 19, '2026-12-17') === '2026-12-17 19:00 (Europe/Rome)',
    sandbox.snowPointsDateLabel(0, 19, '2026-12-17'));
  check('data label giorno 1', sandbox.snowPointsDateLabel(1, 0, '2026-12-17') === '2026-12-18 00:00 (Europe/Rome)',
    sandbox.snowPointsDateLabel(1, 0, '2026-12-17'));
  const pop = sandbox.snowPointsFeaturePopup(f1);
  check('popup: punto, unita mm/h e cm/h 10:1, quota 1540 +/-300, FL 2040',
    /Neve prevista/.test(pop) && /0\.8 mm\/h/.test(pop) && /0\.8 cm\/h/.test(pop) &&
    /10:1/.test(pop) && /1540 m/.test(pop) && /± 300 m/.test(pop) && /FL 2040 m/.test(pop) &&
    /Previsione/.test(pop) && /NON osservazione/.test(pop), pop);
  const popNull = sandbox.snowPointsFeaturePopup(f3);
  check('popup FL null: quota n/d con motivo, nessun numero inventato',
    /Quota neve stimata: <b>n\/d/.test(popNull) && /freezing_level_height_missing/.test(popNull) &&
    !/Quota neve stimata: <b>\d/.test(popNull), popNull);
}

// --- presenza UI/struttura nel client ---
check('toggle visibile nel pannello LIVE', /id="live-toggle-snowpoints"[^>]*onclick="toggleLiveSnowPoints\(\)"/.test(html));
check('etichetta toggle Neve prevista (punti 306)', /Neve prevista \(punti 306\)<\/button>/.test(html));
check('box legenda live-snowpoints-box', /id="live-snowpoints-box"/.test(html));
check('legenda: unita mm/h e quota FL - 500 +/-300', /mm\/h di acqua equivalente/.test(html) && /freezing_level_height − 500 m \(±300 m\)/.test(html));
check('legenda: n/d se FL manca e nota filtro', /n\/d<\/b> se FL manca/.test(html) && /SWE &gt; 0 e snow_fraction = SWE\/precipitazione ≥ 0,5/.test(html));
check('legenda: nota produzione punti 306', /Nota produzione:[\s\S]*?DWD fermo al 30\/11[\s\S]*?punti 306 best_match/.test(html));
check('legenda: 10:1 dichiarato e classi colore', /10:1, indicativo/.test(html) && /debole &lt;0,5 · moderata 0,5–2 · forte 2–4 · molto forte ≥4/.test(html));
check('attribuzione Open-Meteo CC BY 4.0', /Open-Meteo best_match \(CC BY 4\.0\)/.test(html));
check('funzioni layer presenti', /function toggleLiveSnowPoints\(\)/.test(html) && /function snowPointsSetActive\(on\)/.test(html) && /function snowPointsRender\(\)/.test(html));
check('hook updateUI aggiorna il layer a cambio ora/giorno', /function updateUI\(\) \{[\s\S]{0,500}snowPointsActive[\s\S]{0,300}snowPointsRender\(\)/.test(html));
check('chiusura pannello LIVE spegne il layer', /liveShowSnowPoints = false;[\s\S]{0,300}snowPointsSetActive\(false\)/.test(html));
check('layer distinto da «Neve al suolo» centraline (box e toggle separati)',
  /id="live-stations-box"/.test(html) && /id="live-snowpoints-box"/.test(html) &&
  /Distinto da «Neve al suolo»/.test(html));

if (failures) {
  console.log('RESULT: FAIL (' + failures + ')');
  process.exit(1);
}
console.log('RESULT: PASS');
