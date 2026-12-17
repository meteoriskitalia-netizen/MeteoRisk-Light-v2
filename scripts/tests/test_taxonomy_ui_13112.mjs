// 1.3.1.12 — test funzionale dell'etichetta del tipo di sistema nel pannello.
// Estrae le funzioni vere dall'HTML (nessuna copia) e le esegue in sandbox.
import fs from 'node:fs';
import vm from 'node:vm';
import { appPath } from './_app_path.mjs';

const html = fs.readFileSync(appPath(), 'utf8');

function extract(startMarker, endMarker) {
  const i = html.indexOf(startMarker);
  if (i < 0) throw new Error('marcatore iniziale assente: ' + startMarker);
  const j = html.indexOf(endMarker, i);
  if (j < 0) throw new Error('marcatore finale assente: ' + endMarker);
  return html.slice(i, j);
}

const block = extract('var SC_MORPH_LABELS = {', 'function scCompass(');
const sandbox = { console };
vm.createContext(sandbox);
vm.runInContext(block, sandbox);

let failures = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log('  [PASS] ' + name);
  } else {
    failures += 1;
    console.log('  [FAIL] ' + name + (detail ? ' -- ' + detail : ''));
  }
}

const c1 = sandbox.scSystemType({
  system_type: {
    value: 'mcs_candidate',
    basis: 'storm_object & area>=5000 km2 & celle>=4 & durata>=60 min & echo_top>=6000 m',
    rule_support: 1.0,
    confidence: 'medium',
    nwp_influence: 'none',
    evidence: { aspect_ratio: 1.8, length_km: 120.5, echo_top_m: 10000 },
  },
  lifecycle_stage: { value: 'DISSIPATING' },
});
check('Tipo: MCS (candidato)', /^Tipo: MCS \(candidato\)/.test(c1.text), c1.text);
check('fase lifecycle in italiano', /fase: dissipazione/.test(c1.text), c1.text);
check('title con regola e supporto', /regola:/.test(c1.title) && /supporto regole/.test(c1.title), c1.title);
check('title esclude NWP', /contesto NWP: none/.test(c1.title), c1.title);

const c2 = sandbox.scSystemType({
  system_type: { value: 'isolated_cell', confidence: 'low', basis: 'x', rule_support: 1 },
  lifecycle_stage: { value: 'MATURE' },
});
check('Cella isolata + fase matura', /^Tipo: Cella isolata · fase: matura$/.test(c2.text), c2.text);

const c3 = sandbox.scSystemType({
  system_type: { value: null, null_reason: 'no_valid_radar_datum' },
});
check('system_type null dichiarato', /Tipo: non determinato/.test(c3.text), c3.text);

// fallback payload precedente: senza system_type si mostra morphology_class
const c4 = sandbox.scSystemType({
  morphology_class: { value: 'MULTICELL', raw_value: 'MULTICELL',
                      hysteresis: { frames: 3, stable_frames: 2 } },
});
check('fallback payload vecchio (Multicella)', /Multicella/.test(c4.text), c4.text);

// la riga candidato usa scSystemType e la classe sc-row-system
check('riga usa scSystemType', /var systemType = scSystemType\(c\);/.test(html));
check('riga mostra sc-row-system', /sc-row-class sc-row-system/.test(html));
check('didascalia Tipo presente', /<b>Tipo<\/b> — tipo di sistema/.test(html));

if (failures) {
  console.log('RESULT: FAIL (' + failures + ')');
  process.exit(1);
}
console.log('RESULT: PASS');
