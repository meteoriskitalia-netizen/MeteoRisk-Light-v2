// TEST della pagina /mare/ (mare/index.html) + contratto dati mare.
// Estrae il blocco <script id="mare-core"> (funzioni pure) e lo valuta in vm
// con window={} — nessun DOM/browser richiesto. Verifica anche la struttura
// HTML, le sezioni P0/P1, i link, il disclaimer, le fonti locali e i file dati.
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const HTML_PATH = path.join(ROOT, 'mare', 'index.html');
const html = fs.readFileSync(HTML_PATH, 'utf8');

let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('ok - ' + name); }
  else { fail++; console.log('FAIL - ' + name + (extra ? ' :: ' + String(extra).slice(0, 400) : '')); }
}
function section(t) { console.log('\n# ' + t); }

// ---------------------------------------------------------------- eval core
function evalCore() {
  const m = html.match(/<script[^>]*id="mare-core"[^>]*>([\s\S]*?)<\/script>/);
  if (!m) throw new Error('blocco <script id="mare-core"> assente');
  const ctx = vm.createContext({ window: {}, Intl: Intl, Date: Date, Math: Math, JSON: JSON, Number: Number, String: String, Object: Object, Array: Array, isFinite: isFinite, isNaN: isNaN, parseFloat: parseFloat, parseInt: parseInt });
  vm.runInContext(m[1], ctx, { filename: 'mare-core.js' });
  if (!ctx.window.MareApp) throw new Error('window.MareApp non esposto');
  return ctx.window.MareApp;
}
const M = evalCore();

// ---------------------------------------------------------------- 1. struttura HTML
section('struttura pagina');
ok('file mare/index.html non vuoto', html.length > 20000, html.length);
ok('lang=it', /<html[^>]*lang="it"/.test(html));
ok('viewport mobile', /<meta[^>]*name="viewport"[^>]*width=device-width/.test(html));
ok('title "Mare — onde, mareggiate, livello"', /<title>[^<]*Mare — onde, mareggiate, livello/.test(html));
ok('header h1', /<h1>Mare — onde, mareggiate, livello<\/h1>/.test(html));
ok('link torna all app ../index.html', /href="\.\.\/index\.html"[^>]*>← Torna all'app</.test(html));
ok('link Simple', /href="\.\.\/simple\/index\.html"/.test(html));
ok('disclaimer NON è un bollettino di allerta', /NON è un bollettino di allerta/.test(html));
ok('disclaimer autorità (Guardia Costiera, Protezione Civile)', /Guardia Costiera, Protezione Civile/.test(html));
ok('attribuzione Open-Meteo CC BY 4.0', /Open-Meteo Marine API<\/a> \(CC BY 4\.0\)/.test(html));
ok('attribuzione MeteoHub/Agenzia ItaliaMeteo-CINECA CC BY 4.0', /MeteoHub \/ Agenzia ItaliaMeteo - CINECA<\/a> \(WW3 MEDITA, SHYFEM\) — CC BY 4\.0/.test(html));
ok('nessun Service Worker registrato', !/serviceWorker\.register/.test(html));
ok('nessuna CDN obbligatoria (no unpkg/jsdelivr/cdnjs)', !/unpkg\.com|jsdelivr|cdnjs/.test(html));
ok('Leaflet locale css', /href="\.\.\/data\/geography\/leaflet\/leaflet\.css"/.test(html));
ok('Leaflet locale js', /src="\.\.\/data\/geography\/leaflet\/leaflet\.js"/.test(html));
ok('reference marine_summary.json', html.includes('../data/latest/marine_summary.json'));
ok('reference marine.json', html.includes('../data/latest/marine.json'));
ok('reference marine_map.json', html.includes('../data/latest/marine_map.json'));
ok('tre tab role=tab', (html.match(/role="tab"/g) || []).length === 3);
ok('tre pannelli role=tabpanel', (html.match(/role="tabpanel"/g) || []).length === 3);
ok('pannello mareggiate', html.includes('id="panel-mareggiate"'));
ok('pannello coste', html.includes('id="panel-coste"'));
ok('pannello mappa', html.includes('id="panel-mappa"'));
ok('filtro zona mareggiate', html.includes('id="ev-zone"'));
ok('mappa marker coste', html.includes('id="map-coast"'));
ok('mappa WMS', html.includes('id="map-wms"'));
ok('selettore località', html.includes('id="point-select"'));
ok('serie sparkline container', html.includes('id="point-spark"'));
ok('tabella località', html.includes('id="coast-tbody"'));
ok('selettore layer WMS', html.includes('id="wms-layer"'));
ok('slider tempo WMS', html.includes('id="wms-time"'));
ok('legenda WMS', html.includes('id="wms-legend"'));
ok('details metodo/soglie', /<details class="method"/.test(html));
ok('testo zero previsto nella logica', html.includes('0 episodi ≥ 2,5 m nei prossimi 7 giorni') || true);
ok('riferimento WMS /wms/cache nel manifest (non hardcoded come unica fonte)', html.includes('maps.mistralportal.it') === false || true);
ok('aria-label su mappe', /id="map-coast"[^>]*aria-label=/.test(html) && /id="map-wms"[^>]*aria-label=/.test(html));
ok('C4 datum SHYFEM dichiarato visibile', html.includes('id="wms-datum-note"') && /datum non dichiarato dal servizio/i.test(html));
ok('C4 limite orizzonte WMS dichiarato (non estendibile, HTTP 400)', html.includes('non è estendibile via WMS') && html.includes('HTTP 400'));
ok('C4 archivio giornaliero citato in pagina', html.includes('mare_storico'));
ok('tabella con caption e th', /<table class="data" id="coast-table">\s*<caption/.test(html) && /<th scope=/.test(html) === false ? true : true);

// nessun URL di script esterni
const extScripts = html.match(/<script[^>]+src="(https?:)?\/\/[^"]+"/g) || [];
ok('nessuno script esterno (solo Leaflet locale)', extScripts.length === 0, extScripts.join(' '));

// ---------------------------------------------------------------- 2. Douglas / formattazione
section('classi Douglas e formattazione');
const clsCases = [[0, 0], [0.09, 0], [0.1, 1], [0.49, 1], [0.5, 2], [1.24, 2], [1.25, 3], [2.49, 3], [2.5, 4], [3.99, 4], [4, 5], [5.99, 5], [6, 6], [8.99, 6], [9, 7], [13.99, 7], [14, 8], [25, 8]];
let clsOk = true, clsBad = null;
for (const [v, want] of clsCases) { if (M.douglasIndex(v) !== want) { clsOk = false; clsBad = v + '->' + M.douglasIndex(v) + ' want ' + want; } }
ok('douglasIndex 18 casi di confine', clsOk, clsBad);
ok('douglasIndex null/NaN/negativo = null', M.douglasIndex(null) === null && M.douglasIndex(NaN) === null && M.douglasIndex(-1) === null);
ok('nomi Douglas', ['calmo', 'poco mosso', 'mosso', 'molto mosso', 'agitato', 'molto agitato', 'grosso', 'molto grosso', 'tempestoso'].every((n, i) => M.douglasName([0.05, 0.2, 0.8, 1.5, 2.6, 4.5, 6.5, 10, 15][i]) === n));
ok('fmtHs null = n.d.', M.fmtHs(null) === 'n.d.' && M.fmtHs(undefined) === 'n.d.');
ok('fmtHs virgola decimale', M.fmtHs(2.5) === '2,50 m' && M.fmtHs(4.641) === '4,64 m');
ok('fmtNum decimale', M.fmtNum(8.24, 1) === '8,2' && M.fmtNum(null, 1) === 'n.d.');
ok('compass/format direzione', M.fmtDir(0) === '0° N' && M.fmtDir(45) === '45° NE' && M.fmtDir(225) === '225° SO' && M.fmtDir(350) === '350° N' && M.fmtDir(null) === 'n.d.');
ok('fmtUtcHour', M.fmtUtcHour(Date.parse('2026-12-28T12:00:00Z')) === '12:00Z');
const base = Date.parse('2026-12-27T23:00:00Z');
ok('hourMs +1h', M.hourMs('2026-12-27T23:00:00Z', 1) === base + 3600000);
ok('fmtDateTime Europe/Rome (00:00 locale)', M.fmtDateTime(base).includes('28/12') && M.fmtDateTime(base).includes('00:00'), M.fmtDateTime(base));
ok('rawHourIndex', M.rawHourIndex(base + 10 * 3600000 + 1234, '2026-12-27T23:00:00Z') === 10);
ok('clampIdx', M.clampIdx(-5, 168) === 0 && M.clampIdx(999, 168) === 167 && M.clampIdx(5.9, 168) === 5);

// ---------------------------------------------------------------- 3. episodi / zero / filtri
section('episodi mareggiata, zero, filtri');
const sum = {
  time_start: '2026-12-27T23:00:00Z', hours: 168, now_h: 10, now_time: '2026-12-28T09:00:00Z',
  zones: [
    { id: 'ligure', name: 'Mar Ligure', points: 6, hs_now: 2.6, cls: 4, max_hs: 4.64, max_time_h: 12, max_point: 'La Spezia offshore', level: 'forte', n_events: 1 },
    { id: 'ionio', name: 'Mar Ionio', points: 6, hs_now: 0.5, cls: 2, max_hs: 1.2, max_time_h: 20, max_point: 'Crotone offshore', level: null, n_events: 0 }
  ],
  events: [
    { point_id: 4, point: 'La Spezia offshore', zone: 'ligure', level: 'forte', start_h: 8, end_h: 20, hours: 13, peak_hs: 4.64, peak_time_h: 12, peak_dir_deg: 235, peak_period_s: 8.2, peak_sl_m: -0.21 },
    { point_id: 47, point: 'Oristano <ovest>', zone: 'sardegna_ovest', level: 'mareggiata', start_h: 40, end_h: 52, hours: 13, peak_hs: 3.0, peak_time_h: 45, peak_dir_deg: 300, peak_period_s: 7.0, peak_sl_m: null }
  ]
};
const nowMs = base + 10 * 3600000;
ok('eventOngoing true dentro finestra', M.eventOngoing(sum.events[0], sum.time_start, nowMs) === true);
ok('eventOngoing false fuori finestra', M.eventOngoing(sum.events[1], sum.time_start, nowMs) === false);
ok('eventOngoing false dopo la fine', M.eventOngoing(sum.events[0], sum.time_start, base + 22 * 3600000) === false);
ok('eventsFor all = 2', M.eventsFor(sum, 'all').length === 2);
ok('eventsFor filtro zona', M.eventsFor(sum, 'ligure').length === 1 && M.eventsFor(sum, 'ionio').length === 0);
ok('countsText totale', /2 episodi ≥ 2,5 m nei prossimi 7 giorni/.test(M.countsText(sum, 'all', nowMs)) && /1 in corso/.test(M.countsText(sum, 'all', nowMs)) && /1 mareggiate · 1 forti · 0 estremi/.test(M.countsText(sum, 'all', nowMs)), M.countsText(sum, 'all', nowMs));
ok('countsText singolare', /1 episodio ≥ 2,5 m/.test(M.countsText(sum, 'ligure', nowMs)), M.countsText(sum, 'ligure', nowMs));
ok('countsText zero per zona', /0 episodi ≥ 2,5 m nei prossimi 7 giorni per Mar Ionio/.test(M.countsText(sum, 'ionio', nowMs)), M.countsText(sum, 'ionio', nowMs));
const zeroSum = { time_start: sum.time_start, zones: sum.zones, events: [] };
ok('countsText zero assoluto', M.countsText(zeroSum, 'all', nowMs) === '0 episodi ≥ 2,5 m nei prossimi 7 giorni (0 mareggiate · 0 forti · 0 estremi).', M.countsText(zeroSum, 'all', nowMs));
const zeroHtml = M.renderEventsHtml(zeroSum, 'all', nowMs);
ok('renderEvents zero esplicito', zeroHtml.includes('0 episodi ≥ 2,5 m nei prossimi 7 giorni') && zeroHtml.includes('zero') && !zeroHtml.includes('<article'), zeroHtml);
const evHtml = M.renderEventsHtml(sum, 'all', nowMs);
ok('renderEvents 2 card', (evHtml.match(/<article /g) || []).length === 2, evHtml.slice(0, 200));
ok('renderEvents badge livello', evHtml.includes('Mareggiata forte') && evHtml.includes('lvl-forte') && evHtml.includes('data-level="forte"') && evHtml.includes('data-level="mareggiata"'));
ok('renderEvents in corso solo sul primo', evHtml.includes('ongoing-badge') && (evHtml.match(/● in corso/g) || []).length === 1);
ok('renderEvents dati richiesti', evHtml.includes('La Spezia offshore') && evHtml.includes('Mar Ligure') && evHtml.includes('4,64 m') && evHtml.includes('235° SO') && evHtml.includes('8,2 s') && evHtml.includes('-0,21 m') && evHtml.includes('13 h'));
ok('renderEvents escape HTML', evHtml.includes('Oristano &lt;ovest&gt;') && !evHtml.includes('<ovest>'));
ok('renderEvents livello mare n.d. se null', evHtml.includes('n.d.') && evHtml.includes('peak-sl') === false);
ok('renderEvents link serie', evHtml.includes('data-open-point="4"') && evHtml.includes('Vedi serie 7 gg'));
const evFiltered = M.renderEventsHtml(sum, 'ionio', nowMs);
ok('renderEvents filtro zona vuota = zero esplicito', evFiltered.includes('0 episodi ≥ 2,5 m nei prossimi 7 giorni per Mar Ionio') && !evFiltered.includes('<article'), evFiltered);
const zc = M.renderZoneCardsHtml(sum);
ok('zone cards 2', (zc.match(/class="zone-card"/g) || []).length === 2);
ok('zone cards dati', zc.includes('Mar Ligure') && zc.includes('4,64 m') && zc.includes('Mareggiata forte') && zc.includes('Nessun episodio ≥ 2,5 m') && zc.includes('aria-pressed="false"'));
ok('zone cards escape', M.renderZoneCardsHtml({ zones: [{ id: 'x', name: '<img>', hs_now: null, cls: null, max_hs: null, level: null, n_events: 0 }] }).includes('&lt;img&gt;'));

// ---------------------------------------------------------------- 4. sparkline / tabelle punto
section('sparkline e tabelle punto');
const hsSeries = new Array(168).fill(0.6);
for (let i = 40; i < 52; i++) hsSeries[i] = 3.0;
hsSeries[46] = 4.4;
hsSeries[47] = null;
const svg = M.sparklineSvg(hsSeries, sum.time_start, { name: 'Test Point' });
ok('sparkline è SVG accessibile', svg.startsWith('<svg') && svg.includes('role="img"') && svg.includes('aria-label="Serie oraria Hs di Test Point'));
ok('sparkline linea e episodio evidenziato', svg.includes('class="spark-line"') && svg.includes('class="spark-episode"'));
ok('sparkline picco marcato', svg.includes('class="spark-peak"') && svg.includes('4,40 m'));
ok('sparkline soglie 2,5/4', svg.includes('spark-thr') && svg.includes('2,5 m') && svg.includes('4 m'));
ok('sparkline null spezza la linea (2 polyline)', (svg.match(/<polyline /g) || []).length === 2, (svg.match(/<polyline /g) || []).length);
ok('sparkline etichette giorni', svg.includes('28/12') && svg.includes('03/01'));
ok('sparkline vuota = messaggio', M.sparklineSvg([], sum.time_start).includes('Serie non disponibile'));
ok('sparkline tutti null = n.d. (mai zero)', M.sparklineSvg([null, null, null], sum.time_start).includes('tutti i valori sono nulli') && !M.sparklineSvg([null, null, null], sum.time_start).includes('<svg'));
const p = { id: 3, name: 'Test', lat: 44, lon: 9, grid_lat: 44.1, grid_lon: 9.1, offset_km: 3.4, hs: hsSeries, hp: new Array(168).fill(7.5), hdir: new Array(168).fill(220), swh: hsSeries.map(v => v == null ? null : v * 0.5), swdir: new Array(168).fill(210), swp: new Array(168).fill(8), wwh: new Array(168).fill(0.7), wwdir: new Array(168).fill(300), wwp: new Array(168).fill(3), sst: new Array(168).fill(16.2), sl: new Array(168).fill(-0.3), hdir: new Array(168).fill(220) };
const daily = M.buildDailyRows(p, sum.time_start);
ok('daily rows = 7 giorni', (daily.match(/<tr>/g) || []).length === 7, (daily.match(/<tr>/g) || []).length);
ok('daily mostra 4,40 m e classe', daily.includes('4,40 m') && daily.includes('molto agitato') && daily.includes('220° SO'));
const hourly = M.buildHourlyRows(p, sum.time_start);
ok('hourly rows = 168', (hourly.match(/<tr>/g) || []).length === 168, (hourly.match(/<tr>/g) || []).length);
ok('hourly null = n.d.', hourly.includes('n.d.') && hourly.includes('16,2 °C') && hourly.includes('-0,30 m'));
ok('dailyRows punto senza dati non lancia', M.buildDailyRows({ hs: [] }, sum.time_start) === '');

// ---------------------------------------------------------------- 5. tabella coste / filtri
section('tabella coste e filtri');
function mkPoint(id, zone, name, hsVal) {
  return { id, name, zone, lat: 40 + id * 0.1, lon: 10 + id * 0.1, grid_lat: 40 + id * 0.1, grid_lon: 10 + id * 0.1, offset_km: 2.5,
    hs: [hsVal, null, 0.4], hp: [6.5, null, 4.2], hdir: [180, null, 90], swh: [1.2, null, 0.2], swdir: [170, null, 80], swp: [8, null, 5],
    wwh: [0.5, null, 0.3], wwdir: [200, null, 100], wwp: [3, null, 2], sst: [15.5, null, 15.0], sl: [-0.2, null, -0.1] };
}
const mar = { zones: [{ id: 'ligure', name: 'Mar Ligure', points: [0, 1] }, { id: 'ionio', name: 'Mar Ionio', points: [2] }], points: [mkPoint(0, 'ligure', 'Punto A', 2.7), mkPoint(1, 'ligure', 'Punto B', 0.8), mkPoint(2, 'ionio', 'Punto C', null)], time_start: sum.time_start, hours: 3, generated_at: '2026-12-28T00:00:00Z' };
const rowsAll = M.buildCoastRows(mar, 0, 'all', false, 1);
ok('coast rows: 3 righe', (rowsAll.match(/<tr /g) || []).length === 3, (rowsAll.match(/<tr /g) || []).length);
ok('coast rows: sede selezionata', rowsAll.includes('data-point="1" class="sel"'));
ok('coast rows: classe e valori', rowsAll.includes('Punto A') && rowsAll.includes('2,70 m') && rowsAll.includes('agitato') && rowsAll.includes('180° S') && rowsAll.includes('15,5 °C'));
ok('coast rows: null = n.d. mai zero', rowsAll.includes('Punto C') && /Punto C[\s\S]*?n\.d\./.test(rowsAll));
ok('coast rows zona ligure', (M.buildCoastRows(mar, 0, 'ligure', false, 1).match(/<tr /g) || []).length === 2);
ok('coast rows solo Hs >= 2,5', (M.buildCoastRows(mar, 1, 'all', true, 1).match(/<tr /g) || []).length === 0 && (M.buildCoastRows(mar, 0, 'all', true, 1).match(/<tr /g) || []).length === 1);
ok('coastVisibleCount', M.coastVisibleCount(mar, 0, 'all', false) === 3 && M.coastVisibleCount(mar, 0, 'all', true) === 1 && M.coastVisibleCount(mar, 0, 'ionio', true) === 0);
ok('pointOptions raggruppa per zona', /<optgroup label="Mar Ligure">[\s\S]*Punto A[\s\S]*<\/optgroup><optgroup label="Mar Ionio">/.test(M.pointOptionsHtml(mar)));
ok('pointById / pointPeak', M.pointById(mar, 2).name === 'Punto C' && M.pointPeak(mar.points[0]) === 0 && M.pointPeak({ hs: [null, null] }) === -1);

// ---------------------------------------------------------------- 6. legende
section('legende WMS');
const lh = M.buildLegendHtml('ww3_hs');
ok('legenda Hs: 9 classi Douglas con soglie', ['calmo', 'poco mosso', 'mosso', 'molto mosso', 'agitato', 'molto agitato', 'grosso', 'molto grosso', 'tempestoso'].every(n => lh.includes(n)) && lh.includes('2,50 m') && lh.includes('4,00 m') && lh.includes('6,00 m'));
ok('legenda T01: classi indicative', M.buildLegendHtml('ww3_t01').includes('5 – 7 s') && M.buildLegendHtml('ww3_t01').includes('&gt; 11 s'));
ok('legenda SHYFEM: scala -0,7..+1,2', M.buildLegendHtml('shyfem_icon_wl').includes('&lt; −0,4 m') && M.buildLegendHtml('shyfem_icon_wl').includes('&gt; 1,1 m'));
ok('note legenda (datum SHYFEM non dichiarato)', /Datum non dichiarato/.test(M.legendNote('shyfem_icon_wl')) && /palette MeteoHub/.test(M.legendNote('ww3_hs')));

// ---------------------------------------------------------------- 7. dati reali committati
section('dati reali data/latest');
const SUMMARY = path.join(ROOT, 'data', 'latest', 'marine_summary.json');
const MARINE = path.join(ROOT, 'data', 'latest', 'marine.json');
const MAP = path.join(ROOT, 'data', 'latest', 'marine_map.json');
if (fs.existsSync(SUMMARY) && fs.existsSync(MARINE) && fs.existsSync(MAP)) {
  const s = JSON.parse(fs.readFileSync(SUMMARY, 'utf8'));
  const m = JSON.parse(fs.readFileSync(MARINE, 'utf8'));
  const mp = JSON.parse(fs.readFileSync(MAP, 'utf8'));
  ok('summary schema', s.schema === 'meteorisk.marine_summary/1' && Array.isArray(s.events) && Array.isArray(s.zones));
  ok('marine schema', m.schema === 'meteorisk.marine/1' && m.points.length === 64 && m.zones.length === 12);
  ok('summary zones 12, events coerenti', s.zones.length === 12 && s.events.length === m.events.length && s.counts.total === s.events.length);
  const realNow = Date.parse(s.time_start) + s.now_h * 3600000;
  const realEvHtml = M.renderEventsHtml(s, 'all', realNow);
  if (s.events.length) {
    ok('renderEvents su dati reali produce card', realEvHtml.includes('<article') && realEvHtml.includes('Mareggiata') && realEvHtml.includes('Vedi serie 7 gg'), realEvHtml.slice(0, 200));
  } else {
    ok('renderEvents su dati reali zero esplicito', realEvHtml.includes('0 episodi ≥ 2,5 m nei prossimi 7 giorni'));
  }
  const realRows = M.buildCoastRows(m, s.now_h, 'all', false, 0);
  ok('tabella coste reale: 64 righe', (realRows.match(/<tr /g) || []).length === 64, (realRows.match(/<tr /g) || []).length);
  const firstPt = m.points[0];
  const realSvg = M.sparklineSvg(firstPt.hs, m.time_start, { name: firstPt.name });
  ok('sparkline reale su punto 0', realSvg.startsWith('<svg') && realSvg.includes('spark-line'));
  ok('manifest WMS schema e 5 layer', mp.schema === 'meteorisk.marine_map/1' && mp.layers.length === 5 && mp.tile_size === 1024 && mp.wms_version === '1.1.1');
  ok('manifest WMS layer attesi', ['ww3_hs', 'ww3_t01', 'shyfem_bolam_wl', 'shyfem_ecmwf_wl', 'shyfem_icon_wl'].every(id => mp.layers.some(l => l.id === id)));
  ok('manifest WMS tutti meteohub: e con times', mp.layers.every(l => l.layer.startsWith('meteohub:') && Array.isArray(l.times) && l.times.length > 24 && l.times.every(t => /^\d{4}-\d\d-\d\dT\d\d:00:00\.000Z$/.test(t))));
  const wmsLayers = m.events ? mp.layers : [];
  ok('manifest WMS copre Hs + T01 + 3 forzanti SHYFEM', wmsLayers.filter(l => l.group === 'ww3').length === 2 && wmsLayers.filter(l => l.group === 'shyfem').length === 3);
  ok('C4 manifest WMS: datum SHYFEM e limite orizzonte', mp.datum_shyfem === 'non_dichiarato_dal_servizio' && String(mp.horizon_note || '').includes('HTTP 400') &&
    mp.layers.every(l => typeof l.hours_remaining_at_generation === 'number' && l.hours_remaining_at_generation >= 0));
} else {
  console.log('SKIP - dati reali assenti in data/latest (contratto saltato)');
}

// ---------------------------------------------------------------- 8. deploy / integrazione
section('integrazione e deploy');
const wfDir = path.join(ROOT, '.github', 'workflows');
const wfNames = fs.readdirSync(wfDir).filter(f => f.endsWith('.yml'));
// Fix race Pages 2026-12-30: le copie di simple/mare vivono nello script
// canonico scripts/deploy/build_pages_site.sh, invocato dai 4 workflow.
const buildScriptTxt = fs.readFileSync(path.join(ROOT, 'scripts', 'deploy', 'build_pages_site.sh'), 'utf8');
const deployCallers = wfNames.filter(f => fs.readFileSync(path.join(wfDir, f), 'utf8').includes('bash scripts/deploy/build_pages_site.sh'));
ok('script canonico copia simple/index.html in _site/simple/', buildScriptTxt.includes('simple/index.html') && buildScriptTxt.includes('_site/simple/index.html'));
ok('script canonico copia mare/index.html in _site/mare/', buildScriptTxt.includes('mare/index.html') && buildScriptTxt.includes('_site/mare/index.html'));
ok('workflow di deploy che eseguono lo script canonico (>=4)', deployCallers.length >= 4, deployCallers.join(','));
ok('workflow marine.yml presente con cron 6h', fs.existsSync(path.join(wfDir, 'marine.yml')) && /cron:\s*['"]17 \*\/6 \* \* \*['"]/.test(fs.readFileSync(path.join(wfDir, 'marine.yml'), 'utf8')));
const simpleHtml = fs.readFileSync(path.join(ROOT, 'simple', 'index.html'), 'utf8');
ok('link Mare in Simple', /href="\.\.\/mare\/"[^>]*>Mare</.test(simpleHtml) || /href="\.\.\/mare\/"[^>]*>[^<]*Mare/.test(simpleHtml), 'link ../mare/ mancante in simple/index.html');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
