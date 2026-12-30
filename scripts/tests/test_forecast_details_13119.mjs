#!/usr/bin/env node
// TEST 1.3.1.19 — forecast-details P1:
//  - guard-rail weekly<->dataset (wkAlignStateFor): ok / legacy / misaligned
//    (giorno diverso, run diversa, fonte diversa, giorni assenti);
//  - ecmwfHourlyCoverage: campi pieni/parziali/vuoti e percentuale celle vuote;
//  - wkSeriesCells: tooltip con pprob/vento/raffica quando presenti;
//  - tdsDayName: "Oggi/Domani/Dopodomani" solo se day0 e' oggi/domani/dopodomani
//    Europe/Rome, altrimenti giorno della settimana;
//  - tdsSourceNoteText: punto più convettivo + N punti + fonte best_match +
//    copertura ECMWF IFS (niente dual dove ECMWF è vuoto), ecmwf_ifs e
//    localita' personalizzata;
//  - dayLabel: data da datasetState.day0 (fallback clock);
//  - wkAreaPhrases: raffiche parziali (gust solo giorni 1-3) non inventano
//    "tutta la settimana" e dichiarano i giorni disponibili;
//  - testi: badge Aree con conteggio punti, nota fonte, wk-align, pannello
//    Fonti con ECMWF parziale; nessun residuo 5 macro-aree / 257 punti nel
//    codice attivo (fuori dal changelog storico e dai commenti storici).
'use strict';

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { appPath } from './_app_path.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML = appPath();
const src = fs.readFileSync(HTML, 'utf8');

let failures = 0;
function ok(label, cond, detail = '') {
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${label}${detail ? ` · ${detail}` : ''}`);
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
function pureBlock(begin, end) {
  const b = src.indexOf(begin);
  const e = src.indexOf(end);
  failFast('blocco ' + begin + ' non trovato', b >= 0 && e > b);
  return src.slice(b, e + end.length);
}

// ============ 1. wkAlignStateFor (guard-rail) ============
{
  const ctx = {};
  vm.runInNewContext(grab('wkAlignStateFor') + '\n' + grab('wkAlignState'), ctx);
  const F = ctx.wkAlignStateFor;
  const doc = { days: ['2026-12-18', '2026-12-19'], source: 'best_match',
                point_rule: 'selected_point.id di meteorisk-provinces.json',
                run_key: '1797530400' };
  const rOk = F(doc, '2026-12-18', '1797530400');
  ok('G1: weekly allineato (giorno, run, fonte, point_rule) -> ok', rOk.status === 'ok' && rOk.newFormat === true, JSON.stringify(rOk));
  const rDay = F(doc, '2026-12-19', '1797530400');
  ok('G2: day0 diverso -> misaligned con motivo esplicito',
    rDay.status === 'misaligned' && /diverso dal giorno 0/.test(rDay.reason), rDay.reason);
  const rRun = F(doc, '2026-12-18', '1797539999');
  ok('G3: run diversa -> misaligned',
    rRun.status === 'misaligned' && /run weekly/.test(rRun.reason), rRun.reason);
  const rSrc = F({ days: ['2026-12-18'], source: 'gfs_seamless', point_rule: 'selected_point.id' }, '2026-12-18', '');
  ok('G4: fonte diversa da best_match -> misaligned',
    rSrc.status === 'misaligned' && /fonte weekly/.test(rSrc.reason), rSrc.reason);
  const rNoSrc = F({ days: ['2026-12-18'] }, '2026-12-18', '');
  ok('G5: fonte non dichiarata -> misaligned', rNoSrc.status === 'misaligned' && /non dichiarata/.test(rNoSrc.reason));
  const rNoDays = F({ source: 'best_match' }, '2026-12-18', '');
  ok('G6: giorni assenti -> misaligned', rNoDays.status === 'misaligned');
  const rNull = F(null, '2026-12-18', '');
  ok('G7: documento assente -> misaligned', rNull.status === 'misaligned');
  const legacy = { days: ['2026-12-18'], source: 'best_match', generated_at: 'x' };
  const rLeg = F(legacy, '2026-12-18', '1797530400');
  ok('G8: formato precedente (senza point_rule) -> legacy (visibile, non ok)',
    rLeg.status === 'legacy' && rLeg.newFormat === false && /formato precedente/.test(rLeg.reason), rLeg.reason);
  const rLegDay = F(legacy, '2026-12-17', '');
  ok('G9: legacy di un altro giorno -> misaligned (giorno vince su legacy)',
    rLegDay.status === 'misaligned');
  const rNoRun = F({ days: ['2026-12-18'], source: 'best_match', point_rule: 'selected_point.id' }, '2026-12-18', '');
  ok('G10: nuovo formato senza run_key nel documento -> ok (run non richiesta se assente)',
    rNoRun.status === 'ok');
  ok('G11: weeklyRender usa lo stato misaligned (celle NON mostrate) e legacy etichettato',
    /align\.status === 'misaligned'/.test(src) &&
    /badge\.textContent = 'tendenza non allineata'/.test(src) &&
    /Tendenza non allineata al dataset: /.test(src) &&
    /align\.status === 'legacy'/.test(src) &&
    /punto di riferimento, formato precedente/.test(src));
  ok('G12: markup #wk-align presente e nascosto di default',
    /<div class="wk-align" id="wk-align" role="status" hidden><\/div>/.test(src));
}

// ============ 2. ecmwfHourlyCoverage ============
{
  const ctx = {};
  vm.runInNewContext(grab('ecmwfHourlyCoverage'), ctx);
  const cov = ctx.ecmwfHourlyCoverage;
  const sh = ctx.ecmwfHourlyCoverage([]);
  ok('C0: lista vuota -> zeri, nessuna eccezione', sh.fields_total === 0 && sh.cells_null === 0);
  const mk = (arrs) => ({ models: { ecmwf_ifs: { hourly: arrs } } });
  const points = [
    mk({ a: [1, 2, null, 4], b: [null, null, null, null], c: [1, 1, 1, 1] }),
    mk({ a: [1, null, 3, 4], b: [null, null, null, null], c: [2, 2, 2, 2] }),
  ];
  const c = cov(points);
  ok('C1: 3 campi totali', c.fields_total === 3, JSON.stringify({ t: c.fields_total }));
  ok('C2: a parziale, b 100% null, c pieno', c.fields_partial === 1 && c.fields_null === 1 && c.fields_full === 1,
    JSON.stringify({ p: c.fields_partial, n: c.fields_null, f: c.fields_full }));
  ok('C3: fields_covered = totali - null', c.fields_covered === 2);
  ok('C4: missing_fields contiene solo b', JSON.stringify(c.missing_fields) === JSON.stringify(['b']));
  ok('C5: celle 24 totali, 10 nulle (41.7%)', c.cells_total === 24 && c.cells_null === 10 && c.null_pct === 41.7,
    JSON.stringify({ t: c.cells_total, n: c.cells_null, p: c.null_pct }));
  ok('C6: applyStaticDataset calcola datasetState.ecmwfCoverage e aggiorna l\'etichetta dual',
    /datasetState\.ecmwfCoverage = _ecCov;/.test(src) &&
    /Best Match \+ ECMWF \\u2014 Analisi combinata \(ECMWF ' \+ _ecCov\.fields_covered \+ '\/' \+ _ecCov\.fields_total/.test(src));
}

// ============ 3. wkSeriesCells: tooltip con campi extra ============
{
  const ctx = {
    WK_DOW: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'],
    WK_DOW_LONG: ['domenica', 'lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato'],
    wkDate(iso) { const t = Date.parse(String(iso) + 'T00:00:00Z'); return isFinite(t) ? new Date(t) : null; },
    wkNum(v, d) { var s = Number(v).toFixed(d).replace('.', ','); return /^-0(,0+)?$/.test(s) ? s.slice(1) : s; },
  };
  vm.runInNewContext(grab('wkDow') + '\n' + grab('wkShortDate') + '\n' + grab('wkSeriesCells'), ctx);
  const recs = [{ code: 80, tmax: 15.9, tmin: 12.4, prcp: 15.7, pprob: 100, wind: 30.7, gust: 65.9 },
                { code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 10, wind: 12, gust: 25 }];
  const html = ctx.wkSeriesCells(recs, ['2026-12-18', '2026-12-19']);
  ok('W1: 2 celle generate', (html.match(/class="wk-day"/g) || []).length === 2);
  ok('W2: tooltip e celle mostrano prob. oraria max/vento/raffica (1.3.2.11 visibili)',
    /prob\. oraria max 100%/.test(html) && /vento 31 km\/h/.test(html) && /raffica 66 km\/h/.test(html) &&
    /class="wk-pr"/.test(html) && /class="wk-w"/.test(html) && /class="wk-g"/.test(html), html.slice(0, 420));
  ok('W3: celle mostrano tmax/tmin/prcp come prima', /16°\/12°/.test(html) && /15,7mm/.test(html));
  const htmlNoGust = ctx.wkSeriesCells([{ code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 100, wind: 12 }], ['2026-12-22']);
  ok('W4: senza gust la cella dice "raffica n.d." (classe wk-nd), mai 0 inventato; prob/vento restano visibili',
    /raffica n\.d\./.test(htmlNoGust) && /wk-g wk-nd/.test(htmlNoGust) && /prob\. oraria max 100%/.test(htmlNoGust) &&
    /vento 12 km\/h/.test(htmlNoGust) && !/raffica 0/.test(htmlNoGust), htmlNoGust.slice(0, 300));
  const htmlNoExtra = ctx.wkSeriesCells([{ code: 3, tmax: 14, tmin: 8, prcp: 0 }], ['2026-12-22']);
  ok('W4b: senza gust/wind/pprob la cella dichiara n.d. e non inventa numeri',
    /raffica n\.d\./.test(htmlNoExtra) && /vento n\.d\./.test(htmlNoExtra) && /prob\. oraria max n\.d\./.test(htmlNoExtra) &&
    !/\d+\s*km\/h/.test(htmlNoExtra) && !/prob\. oraria max \d/.test(htmlNoExtra), htmlNoExtra.slice(0, 300));
  const htmlGust = ctx.wkSeriesCells([{ code: 3, tmax: 14, tmin: 8, prcp: 0, pprob: 40, wind: 12, gust: 25 }], ['2026-12-19']);
  ok('W4c: raffica presente (giorni 0-2) mostrata in cella senza wk-nd',
    /raffica 25 km\/h/.test(htmlGust) && !/wk-g wk-nd/.test(htmlGust));
}

// ============ 4. tdsDayName + tdsSourceNoteText + dayLabel ============
{
  const ctx = { TDS_DAY_NAMES: ['Oggi', 'Domani', 'Dopodomani'], tdsState: { day0: '' } };
  vm.runInNewContext(pureBlock('//#pure# BEGIN dayMapping', '//#pure# END dayMapping') +
    '\n' + grab('tdsDayName') + '\n' + grab('tdsProvincePointCount') + '\n' + grab('tdsSourceNoteText') + '\n' + grab('tdsSourceDetailText') +
    '\n' + grab('dayLabel'), ctx);
  const now = new Date();
  const todayKey = ctx.dateKeyInTimeZone('Europe/Rome', now);
  ctx.tdsState.day0 = todayKey;
  ok('D1: day0 == oggi -> idx0 Oggi', ctx.tdsDayName(0) === 'Oggi', ctx.tdsDayName(0));
  ok('D2: day0 == oggi -> idx1 Domani, idx2 Dopodomani', ctx.tdsDayName(1) === 'Domani' && ctx.tdsDayName(2) === 'Dopodomani');
  const yest = ctx.dateKeyInTimeZone('Europe/Rome', new Date(now.getTime() - 86400000));
  ctx.tdsState.day0 = yest;
  ok('D3: day0 != oggi -> NON dice Oggi per il giorno 0 (giorno settimana)',
    ctx.tdsDayName(0) !== 'Oggi' && /^(Dom|Lun|Mar|Mer|Gio|Ven|Sab)$/.test(ctx.tdsDayName(0)), ctx.tdsDayName(0));
  ctx.tdsDayName = ctx.tdsDayName; // no-op
  ctx.tdsState = { day0: '' };
  ok('D4: senza day0 fallback TDS_DAY_NAMES', ctx.tdsDayName(0) === 'Oggi');

  // dayLabel: da datasetState.day0, non dal clock
  ctx.datasetState = { day0: '2026-09-05' };
  ctx.datasetIndexForDayLabel = function () { return null; };
  ok('L1: dayLabel(0) usa datasetState.day0 (05/09)', ctx.dayLabel(0, 'Oggi') === 'Oggi 05/09', ctx.dayLabel(0, 'Oggi'));
  ok('L2: dayLabel(2) = day0+2 (07/09)', ctx.dayLabel(2, 'Dopodomani') === 'Dopodomani 07/09', ctx.dayLabel(2, 'Dopodomani'));
  ctx.datasetIndexForDayLabel = function (off) { return off; };
  ok('L3: con mapping identita\' resta day0+offset', ctx.dayLabel(1, 'Domani') === 'Domani 06/09', ctx.dayLabel(1, 'Domani'));
  ctx.datasetState = { day0: '' };
  const clock = ctx.dayLabel(0, 'Oggi');
  ok('L4: senza day0 fallback al clock (formato Oggi dd/mm)', /^Oggi \d{2}\/\d{2}$/.test(clock), clock);

  // tdsSourceNoteText (1.3.2.28: riga compatta) + tdsSourceDetailText (testo completo nel "?")
  ctx.provinceSamplePoints = [
    { provinceIdx: 0, index: 1, is_virtual: false },
    { provinceIdx: 0, index: 2, is_virtual: false },
    { provinceIdx: 0, index: 3, is_virtual: true },
    { provinceIdx: 1, index: 4, is_virtual: false },
  ];
  ctx.selectedIndex = 0;
  ctx.isCustomCity = false;
  ctx.selectedWeatherModel = 'dual_best_ecmwf';
  ctx.datasetState = { day0: todayKey, ecmwfCoverage: { fields_total: 51, fields_covered: 18,
    fields_null: 33, fields_partial: 1, null_pct: 64.9 } };
  const tDual = ctx.tdsSourceNoteText();
  const dDual = ctx.tdsSourceDetailText();
  ok('S1: dual (riga compatta) = Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match \u00B7 ECMWF 18/51',
    tDual === 'Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match \u00B7 ECMWF 18/51', tDual);
  ok('S2: dettaglio dual dichiara punto pi\u00F9 convettivo + 2 punti (solo reali), fonte best_match e dove ECMWF \u00E8 vuoto NON \u00E8 dual',
    /Punto pi\u00F9 convettivo della provincia \(2 punti nel dataset\)/.test(dDual) && /non media provinciale/.test(dDual) &&
    /Fonte: best_match/.test(dDual) && /18\/51 campi orari/.test(dDual) && /33 campi su 51 vuoti/.test(dDual) &&
    /NON \u00E8 dual, mostra best_match/.test(dDual), dDual.slice(0, 360));
  ctx.selectedWeatherModel = 'ecmwf_ifs';
  const tEc = ctx.tdsSourceNoteText();
  const dEc = ctx.tdsSourceDetailText();
  ok('S3: ecmwf_ifs (riga compatta) = Fonte: ecmwf_ifs \u00B7 ECMWF 18/51; dettaglio dichiara campi mancanti n/d senza prendere dati da altri',
    tEc === 'Fonte: ecmwf_ifs \u00B7 ECMWF 18/51' &&
    /Fonte: ecmwf_ifs\./.test(dEc) && /campi mancanti restano n\/d/.test(dEc), tEc + ' | ' + dEc.slice(0, 220));
  ctx.selectedWeatherModel = 'best_match';
  const tBm = ctx.tdsSourceNoteText();
  const dBm = ctx.tdsSourceDetailText();
  ok('S4: best_match (riga compatta) = Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match (nessuna copertura ECMWF); dettaglio Fonte: best_match',
    tBm === 'Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match' && !/ECMWF/.test(tBm) &&
    /Fonte: best_match\./.test(dBm) && !/18\/51/.test(dBm), tBm);
  ctx.isCustomCity = true;
  const tCust = ctx.tdsSourceNoteText();
  const dCust = ctx.tdsSourceDetailText();
  ok('S5: localit\u00E0 personalizzata: riga compatta Punto selezionato (localit\u00E0 personalizzata); dettaglio singolo punto Open-Meteo (non punto convettivo)',
    tCust === 'Punto selezionato (localit\u00E0 personalizzata)' &&
    /singolo punto Open-Meteo/.test(dCust) && !/Punto pi\u00F9 convettivo/.test(dCust), tCust + ' | ' + dCust.slice(0, 150));
  ctx.isCustomCity = false;
  ctx.selectedWeatherModel = 'dual_best_ecmwf';
  ctx.datasetState = { day0: todayKey };
  const tNoCov = ctx.tdsSourceNoteText();
  const dNoCov = ctx.tdsSourceDetailText();
  ok('S6: senza copertura misurata non inventa numeri ECMWF (riga compatta senza ECMWF, dettaglio senza 18/51)',
    tNoCov === 'Punto pi\u00F9 convettivo (2 punti) \u00B7 best_match' && !/18\/51|campi su/.test(tNoCov) && !/18\/51|campi su/.test(dNoCov) && /Fonte: best_match/.test(dNoCov), tNoCov);
  ok('S7: dettaglio completo (dettaglio/cov/legenda) dentro #tds-help chiuso di default; riga compatta in #tds-source-note',
    /<details class="legend-help tds-help" id="tds-help">/.test(src) && /<summary aria-label="Note e fonti"[^>]*>\?<\/summary>/.test(src) &&
    /id="tds-source-note"/.test(src) && /id="tds-source-detail"/.test(src) && /id="tds-cape-note"/.test(src));
}

// ============ 5. wkAreaPhrases: raffiche solo giorni con dato ============
{
  const ctx = {
    WK_DOW: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab'],
    WK_DOW_LONG: ['domenica', 'lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato'],
    ITALIA_AREAS: [{ name: 'Nord', regions: { 'Lombardia': 1 } }],
    regionsData: [{ sigla: 'MI', region: 'Lombardia' }, { sigla: 'BG', region: 'Lombardia' }],
    ITALIA_AREA_RULES: { wetMm: 1, trendStableC: 1.5 },
    RISK_LEVEL_THRESHOLDS: { rainDaily: [20, 50, 90, 130], rainHourly: [10, 25, 40, 50], rain12h: [20, 45, 80, 110],
      windByBand: { pianura: [40, 60, 80, 100], collina: [40, 60, 80, 100], montagna: [40, 60, 80, 100] } },
    italiaPercentile(arr, p) {
      if (!arr || !arr.length) return null;
      const a = arr.slice().sort((x, y) => x - y);
      const i = Math.min(a.length - 1, Math.max(0, Math.floor((a.length - 1) * p)));
      return a[i];
    },
    italiaFmtRange(a, b, unit, dec) {
      if (a === null || a === undefined) return 'n/d';
      return Number(a).toFixed(dec) + '-' + Number(b).toFixed(dec) + unit;
    },
  };
  vm.runInNewContext(
    grab('wkDate') + '\n' + grab('wkDow') + '\n' + grab('wkRecords') + '\n' + grab('wkRunLabel') +
    '\n' + grab('italiaRiskThresholds') + '\n' + grab('wkPunteMm') + '\n' + grab('wkAreaPhrases') + '\n' + grab('wkGustCoverageNote'), ctx);
  const days = ['2026-12-18', '2026-12-19', '2026-12-20', '2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24'];
  const rec = (tmax, prcp, gust) => {
    const o = { tmax, tmin: tmax - 5, prcp, pprob: 40, wind: 15, code: 3 };
    if (gust !== undefined) o.gust = gust;
    return o;
  };
  // gust forte (>52.9) solo giorni 0-2 (0-2 disponibili); giorni 3-6 gust assente
  const recsMI = [
    rec(10, 0, 70), rec(10, 0, 60), rec(10, 0, 55),
    rec(10, 0), rec(10, 0), rec(10, 0), rec(10, 0),
  ];
  const recsBG = [rec(9, 0, 80), rec(9, 0, 70), rec(9, 0, 60), rec(9, 0), rec(9, 0), rec(9, 0), rec(9, 0)];
  const out = ctx.wkAreaPhrases({ days, provinces: [['MI', recsMI], ['BG', recsBG]] });
  const txt = out[0].text;
  ok('A1: frase area generata per Nord', out.length === 1 && out[0].name === 'Nord' && txt.length > 10, txt.slice(0, 200));
  ok('A2: raffiche tese riconosciute sui giorni con gust, con soglia esplicita (≥60 km/h)', /Raffiche tese \(≥60 km\/h\)/.test(txt));
  ok('A3: la nota copertura raffiche NON e\' piu\' ripetuta nella frase d\'area (sta nella riga globale unica #wk-gust-note)',
    !/raffiche disponibili solo/.test(txt) && /id="wk-gust-note"/.test(src) && /wkGustCoverageNote\(WK_STATE\.data\)/.test(src), txt);
  const gnote = ctx.wkGustCoverageNote({ days, provinces: [['MI', recsMI], ['BG', recsBG]] });
  ok('A3b: wkGustCoverageNote produce UNA nota globale con i giorni disponibili (ven–dom) e i giorni senza dato (4-7)',
    /^Raffiche disponibili solo ven–dom \(giorni 4-7 senza dato\)\.$/.test(gnote), gnote);
  ok('A4: NON dice "per tutta la settimana" per le raffiche', !/Raffiche tese per tutta la settimana/.test(txt));
  // senza gust ovunque: nessuna frase raffiche inventata
  const recsNoG = [rec(10, 0), rec(10, 0), rec(10, 0), rec(10, 0), rec(10, 0), rec(10, 0), rec(10, 0)];
  const out2 = ctx.wkAreaPhrases({ days, provinces: [['MI', recsNoG], ['BG', recsNoG]] });
  ok('A5: nessun gust -> nessuna frase "Raffiche tese"', !/Raffiche tese/.test(out2[0].text), out2[0].text.slice(0, 120));
}

// ============ 6. testi e markup ============
{
  ok('T1: badge Aree con conteggio punti (usedPoints) e dichiarazione non pesate',
    /badge\.textContent = '6 macro-aree amministrative \(non pesate\) \\u00B7 ' \+ italiaSynthesis\.usedPoints \+ ' punti provincia';/.test(src));
  ok('T2: nessun badge Aree col vecchio testo senza conteggio',
    !/badge\.textContent = '6 macro-aree \\u00B7 punti provincia del dataset'/.test(src));
  ok('T3: nota fonte #tds-source-note nel markup e aggiornata da tdsRenderPhrase',
    /id="tds-source-note"/.test(src) && /if \(typeof tdsUpdateSourceNote === 'function'\) tdsUpdateSourceNote\(\);/.test(src));
  ok('T4: pannello Fonti dichiara ECMWF parziale (33 dei 52 campi orari mancanti)',
    /Best Match \+ ECMWF \(Dual-Model, ECMWF parziale\)/.test(src) && /33 dei 52 campi orari/.test(src) &&
    /dove ECMWF è vuoto la fonte è il solo Best Match/.test(src));
  ok('T5: opzione selettore dual marcata "ECMWF parziale"', /Analisi combinata \(ECMWF parziale\)<\/option>/.test(src));
  ok('T6: riga di stato dataset dichiara la copertura ECMWF reale',
    /ECMWF ' \+ _ecCov\.fields_covered \+ '\/' \+ _ecCov\.fields_total \+ ' campi orari \(' \+ _ecCov\.fields_null \+ ' vuoti: dinamica da best_match\)/.test(src));
  // codice attivo senza changelog: nessun residuo 5 macro-aree / 257 punti
  const ci = src.indexOf('const APP_CHANGELOG = [');
  // il changelog finisce prima della prima direttiva successiva nota: taglia fino a "function " successiva dopo changelog
  // (basta escludere l'intervallo delle righe changelog: dall'inizio array alla riga '];' isolata)
  const lines = src.split('\n');
  let cs = -1, ce = -1;
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].includes('const APP_CHANGELOG = [')) { cs = i; continue; }
    if (cs >= 0 && /^\s*\];\s*$/.test(lines[i])) { ce = i; break; }
  }
  failFast('blocco APP_CHANGELOG non delimitato', cs >= 0 && ce > cs);
  const active = lines.slice(0, cs).concat(lines.slice(ce + 1)).join('\n');
  const activeNoComments = active.split('\n').filter(l => !/^\s*\/\//.test(l)).join('\n');
  ok('T7: nessun "5 macro-aree" nel codice attivo (fuori changelog/commenti)',
    !/5 macro-aree/i.test(activeNoComments));
  ok('T8: nessun "257 punti" nel codice attivo (fuori changelog/commenti)',
    !/257 punti/i.test(activeNoComments));
  ok('T9: commento 5 macro-aree corretto in 6 (pannello)',
    /Aree \(6 macro-aree\), 7 giorni/.test(src));
}

console.log(`\nRESULT: ${failures === 0 ? 'PASS' : 'FAIL'} (${failures} errori)`);
process.exit(failures === 0 ? 0 : 1);
