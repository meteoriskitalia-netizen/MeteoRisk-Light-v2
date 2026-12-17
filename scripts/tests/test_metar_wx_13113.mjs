// 1.3.1.13 - test dedicato parser METAR WMO del tempo presente.
// Estrae il blocco //#metar13113# dall'HTML vero (nessuna copia) e lo esegue
// in sandbox. Casi: RESN!=SN, RASN, -SN/SN/+SN/SHSN/SG, TS/TSRA/VCTS,
// FZFG/BR/DZ, CAVOK/NSC, token non-meteo, RMK ignorato, casi misurati LIRQ/LIPO.
import fs from 'node:fs';
import vm from 'node:vm';
import { appPath } from './_app_path.mjs';

const html = fs.readFileSync(appPath(), 'utf8');
const i0 = html.indexOf('//#metar13113# BEGIN');
const i1 = html.indexOf('//#metar13113# END');
if (i0 < 0 || i1 < 0) throw new Error('blocco //#metar13113# assente');
const block = html.slice(i0, i1);
const sandbox = { console };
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

const parse = sandbox.metarParsePresentWx;
const label = sandbox.metarPresentWxLabel;

// --- RESN: neve RECENTE, non tempo presente ---
{
  const p = parse('LIPO 120550Z 00000KT 0050 FZFG VV001 M00/M00 Q1023 RESN');
  check('RESN in recent, nessun SN nel tempo presente', p.present.every((x) => x.token !== 'RESN' && !x.snow) && p.recent.includes('RESN'), p);
  const l = label('LIPO 120550Z 00000KT 0050 FZFG VV001 M00/M00 Q1023 RESN');
  check('RESN+FZFG -> Nebbia gelata, non Neve', l === 'Nebbia gelata', l);
  check('solo RESN -> nessuna etichetta di tempo presente', label('LIPO 120550Z 00000KT 9999 RESN') === '', label('LIPO 120550Z 00000KT 9999 RESN'));
}

// --- RASN: pioggia e neve, non Pioggia ---
{
  const p = parse('LIPE 171850Z 00000KT 4000 -RASN BKN010 03/02 Q1012');
  check('RASN ha fenomeni RA+SN', p.present.length === 1 && p.present[0].rain && p.present[0].snow, p.present);
  const l = label('LIPE 171850Z 00000KT 4000 -RASN BKN010 03/02 Q1012');
  check('RASN -> Pioggia e neve', l === 'Pioggia e neve', l);
  check('RASN non e Pioggia', l !== 'Pioggia', l);
}

// --- intensita' WMO ---
check('-SN -> Neve debole', label('LIRQ 171850Z 00000KT 9999 -SN SCT020 10/08 Q1015') === 'Neve debole');
check('SN -> Neve', label('LIMZ 171850Z 00000KT 2000 SN OVC010 00/M01 Q1010') === 'Neve');
check('+SN -> Neve forte', label('LIMZ 171850Z 00000KT 0300 +SN VV002 M01/M02 Q1010') === 'Neve forte');
check('SHSN -> Rovescio di neve', label('LIMZ 171850Z 00000KT 1500 SHSN BKN010 01/M01 Q1010') === 'Rovescio di neve');
check('SG -> Neve tonda', label('LIMZ 171850Z 00000KT 2000 SG OVC005 M01/M02 Q1010') === 'Neve tonda');
check('BLSN -> Neve sollevata dal vento', label('LIMZ 171850Z 34025KT 1000 BLSN SCT020 M02/M05 Q1008') === 'Neve sollevata dal vento');

// --- temporali ---
check('TS -> Temporale', label('LIRF 171850Z 00000KT 9999 TS FEW020 SCT040 14/09 Q1010') === 'Temporale');
check('TSRA -> Temporale con pioggia', label('LIRF 171850Z 00000KT 5000 TSRA BKN020 14/11 Q1010') === 'Temporale con pioggia');
check('TSGR -> Temporale con grandine', label('LIRF 171850Z 00000KT 4000 TSGR BKN020 14/11 Q1010') === 'Temporale con grandine');
check('VCTS -> Temporale in vicinanza', label('LIRF 171850Z 00000KT 9999 VCTS FEW020 14/09 Q1010') === 'Temporale in vicinanza');
check('SHRASN -> Pioggia e neve', label('LIRF 171850Z 00000KT 4000 SHRASN BKN010 05/04 Q1010') === 'Pioggia e neve');

// --- altri fenomeni ---
check('-RA -> Pioggia debole', label('LIRF 171850Z 00000KT 8000 -RA SCT020 12/10 Q1010') === 'Pioggia debole');
check('+RA -> Pioggia forte', label('LIRF 171850Z 00000KT 3000 +RA BKN015 12/10 Q1010') === 'Pioggia forte');
check('DZ -> Pioviggine', label('LIRF 171850Z 00000KT 3000 DZ OVC005 10/09 Q1010') === 'Pioviggine');
check('FG -> Nebbia', label('LIRF 171850Z 00000KT 0100 FG VV001 05/05 Q1010') === 'Nebbia');
check('FZFG -> Nebbia gelata', label('LIPO 171850Z 00000KT 0100 FZFG VV001 M00/M00 Q1023') === 'Nebbia gelata');
check('BR -> Foschia', label('LIRF 171850Z 00000KT 4000 BR SCT010 08/07 Q1010') === 'Foschia');
check('HZ -> Caligine', label('LIRF 171850Z 00000KT 6000 HZ SCT030 15/05 Q1010') === 'Caligine');

// --- CAVOK/NSC e token che non sono tempo presente ---
check('CAVOK', label('LIRF 171850Z 00000KT 9999 CAVOK 12/05 Q1015') === 'CAVOK');
check('NSC', label('LIRF 171850Z 00000KT 9999 NSC 12/05 Q1015') === 'Nessuna nuvola sign.');
{
  const p = parse('LIRF 171850Z 24008KT 9999 FEW020 SCT040 BKN100 12/05 Q1015 NOSIG R28/1000 RMK -SN RESN');
  check('token non meteo e RMK ignorati', p.present.length === 0 && p.recent.length === 0, p);
  check('solo token non meteo -> label vuota', label('LIRF 171850Z 24008KT 9999 FEW020 SCT040 12/05 Q1015 R28/1000 NOSIG') === '');
}
check('CAVOK con RMK RESN resta CAVOK', label('LIRF 171850Z 00000KT 9999 CAVOK 12/05 Q1015 RMK -SN') === 'CAVOK');

// --- casi misurati: LIRQ Firenze (falso positivo METAR, QC non in questo pezzo) ---
{
  const l = label('LIRQ 171850Z 00000KT 9999 -SN SCT020 10/08 Q1015');
  check('LIRQ -SN: il parser tokenizza Neve debole (QC fisico resta pezzo 6)', l === 'Neve debole', l);
}

// --- integrazione nel client: entrambi i call site usano il parser, niente indexOf ---
check('call site 1 usa metarPresentWxLabel', /var presentWx = metarPresentWxLabel\(rawMetar\);/.test(html));
check('niente raw.indexOf sui fenomeni', !/rawMetar\.indexOf\('(SN|RA|TS|FG|DZ|CAVOK|NSC)'\)/.test(html));
check('due chiamate a metarPresentWxLabel(rawMetar)', (html.match(/metarPresentWxLabel\(rawMetar\)/g) || []).length === 2);

if (failures) {
  console.log('RESULT: FAIL (' + failures + ')');
  process.exit(1);
}
console.log('RESULT: PASS');
