/* ==== ZONE DPC COME UNITA' SPAZIALE DELLA MAPPA DEI RISCHI ====
   SOLO geometria e unita' spaziale: i rischi (soglie, colori, badge) restano
   quelli calcolati da MeteoRisk sugli stessi dati di sempre. I livelli del
   bollettino DPC NON vengono letti ne' mostrati qui: restano nel layer separato
   "Criticita' DPC" (data/hydro/criticality.json).

   Dato: data/geography/dpc_zones.json (187 zone di allertamento, geometria
   ufficiale DPC, licenza CC BY 4.0). Il file e' incorporato nell'app come
   window.LOCAL_DPC_ZONES.

   Unita' di calcolo: ogni zona raccoglie i punti di campionamento che cadono
   dentro il suo poligono; il valore della zona e' quello del punto peggiore
   (stessa funzione di score usata per le province). Se una zona non contiene
   nessun punto, usa il punto piu' vicino e lo dichiara nel tooltip.
   Le province restano il fallback: se il dato zone manca o non e' valido,
   questa unita' non si attiva e la mappa resta esattamente quella di prima. */
(function () {
    'use strict';

    var W = window;
    var DOC = W.LOCAL_DPC_ZONES;
    var SCHEMA = 'meteorisk.dpc_zones/1';
    var G = DOC && DOC.geometry;
    var st = {
        active: false,
        booted: false,
        features: null,
        layer: null,
        layerAdded: false,
        ptsKey: '',
        zonePts: null,
        nearestKm: null,
        primaryProv: null,
        aggKey: '',
        aggs: {},
        status: null,
        lastPaint: 0
    };

    function esc(v) {
        return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }
    function mapRef() {
        try { return (typeof map !== 'undefined') ? map : null; }
        catch (e) { return null; }
    }
    function mapReady() {
        var m = mapRef();
        try { return !!(W.L && m && typeof m.addLayer === 'function'); }
        catch (e) { return false; }
    }

    if (!DOC || DOC.schema !== SCHEMA || !(DOC.zones instanceof Array) || !DOC.zones.length || !G) {
        W.__dpcZoneStatus = { ready: false, reason: 'dato zone assente o schema non riconosciuto: resta il fallback province' };
        return;
    }

    function decodeRing(flat, scale, translate) {
        var pts = [], x = 0, y = 0, i;
        for (i = 0; i + 1 < flat.length; i += 2) {
            x += flat[i];
            y += flat[i + 1];
            pts.push([x * scale[0] + translate[0], y * scale[1] + translate[1]]);
        }
        return pts;
    }

    function featureOf(z) {
        var polys = [], p, r, rings, i, pt;
        var minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
        for (p = 0; p < z.polygons.length; p++) {
            rings = [];
            for (r = 0; r < z.polygons[p].length; r++) {
                rings.push(decodeRing(z.polygons[p][r], G.scale, G.translate));
            }
            polys.push(rings);
        }
        /* bbox SEMPRE dalla geometria decodificata, non dal campo z.bbox:
           21/187 bbox dichiarati erano piu' stretti del poligono e il filtro
           rapido in pipFeature escludeva punti che stavano DENTRO (es. dpc-050
           e il punto 105 di Rimini, 0,63 km dal bordo). */
        for (p = 0; p < polys.length; p++) {
            for (r = 0; r < polys[p].length; r++) {
                rings = polys[p][r];
                for (i = 0; i < rings.length; i++) {
                    pt = rings[i];
                    if (pt[0] < minx) { minx = pt[0]; }
                    if (pt[0] > maxx) { maxx = pt[0]; }
                    if (pt[1] < miny) { miny = pt[1]; }
                    if (pt[1] > maxy) { maxy = pt[1]; }
                }
            }
        }
        return {
            type: 'Feature',
            properties: {
                index: z.index,
                zone_id: z.zone_id,
                name: z.name,
                comuni_count: z.comuni_count,
                geography: z.geography,
                mean_elevation_m: z.mean_elevation_m,
                area_km2: z.area_km2,
                centroid: z.centroid,
                label_point: z.label_point || z.centroid,
                bbox: [minx, miny, maxx, maxy]
            },
            geometry: polys.length === 1
                ? { type: 'Polygon', coordinates: polys[0] }
                : { type: 'MultiPolygon', coordinates: polys }
        };
    }

    function buildFeatures() {
        var out = [], i;
        for (i = 0; i < DOC.zones.length; i++) { out.push(featureOf(DOC.zones[i])); }
        st.features = out;
        st.primaryProv = new Array(out.length);
        return out;
    }

    function pipRing(lon, lat, ring) {
        var inside = false, i, j, xi, yi, xj, yj;
        for (i = 0, j = ring.length - 1; i < ring.length; j = i++) {
            xi = ring[i][0]; yi = ring[i][1];
            xj = ring[j][0]; yj = ring[j][1];
            if (((yi > lat) !== (yj > lat)) && (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi)) {
                inside = !inside;
            }
        }
        return inside;
    }

    function pipFeature(f, lon, lat) {
        var b = f.properties.bbox;
        if (lon < b[0] || lon > b[2] || lat < b[1] || lat > b[3]) { return false; }
        var g = f.geometry, polys, pi, rings, ri;
        polys = g.type === 'MultiPolygon' ? g.coordinates : [g.coordinates];
        for (pi = 0; pi < polys.length; pi++) {
            rings = polys[pi];
            if (!pipRing(lon, lat, rings[0])) { continue; }
            var inHole = false;
            for (ri = 1; ri < rings.length; ri++) {
                if (pipRing(lon, lat, rings[ri])) { inHole = true; break; }
            }
            if (!inHole) { return true; }
        }
        return false;
    }

    function findZone(lon, lat) {
        var i;
        for (i = 0; i < st.features.length; i++) {
            if (pipFeature(st.features[i], lon, lat)) { return i; }
        }
        return -1;
    }

    function havKm(a, b) {
        var R = 6371, p1 = a.lat * Math.PI / 180, p2 = b.lat * Math.PI / 180;
        var dp = p2 - p1, dl = (b.lon - a.lon) * Math.PI / 180;
        var x = Math.sin(dp / 2) * Math.sin(dp / 2) +
                Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) * Math.sin(dl / 2);
        return 2 * R * Math.asin(Math.sqrt(x));
    }

    function stampData() {
        var n = 0, m, raw;
        try {
            raw = W.rawPointStores || {};
            for (m in raw) {
                if (Object.prototype.hasOwnProperty.call(raw, m)) {
                    n += Object.keys(raw[m] || {}).length;
                }
            }
        } catch (e) { n = 0; }
        return n;
    }

    function sampleKey() {
        var pts = W.provinceSamplePoints || [];
        var gen = (W.weatherFetchGeneration !== undefined) ? W.weatherFetchGeneration : '';
        /* Hash delle posizioni: la reticolazione puo' cambiare i punti senza
           cambiarne il numero; senza hash l'indice zone resterebbe stale. */
        var h = 0, step = Math.max(1, Math.floor(pts.length / 24)), i;
        for (i = 0; i < pts.length; i += step) {
            h = (h + Math.round((pts[i].lat || 0) * 1e4) + Math.round((pts[i].lon || 0) * 1e4)) % 2147483647;
        }
        return pts.length + '|' + h + '|' + gen;
    }

    function slotStore(slot, model) {
        try {
            var raw = W.rawPointStores || null;
            var ms = W.modelStores || null;
            var d;
            if (model === 'best_match') {
                d = raw && raw.dual_best_ecmwf && raw.dual_best_ecmwf[slot.index];
                if (d) { return d; }
                d = ms && ms.best_match && ms.best_match[slot.index];
                if (d) { return d; }
            }
            d = raw && raw[model] && raw[model][slot.index];
            if (d) { return d; }
            d = ms && ms[model] && ms[model][slot.index];
            if (d) { return d; }
        } catch (e) { /* store non ancora pronto */ }
        return null;
    }

    function buildIndex() {
        var pts = W.provinceSamplePoints || [];
        var zpts = [], nk = [], i, zi, assigned = 0, byNearest = 0, maxDist = 0;
        for (zi = 0; zi < st.features.length; zi++) { zpts.push([]); nk.push(null); }
        for (i = 0; i < pts.length; i++) {
            var p = pts[i];
            zi = findZone(p.lon, p.lat);
            if (zi >= 0) { zpts[zi].push(p); assigned++; }
        }
        for (zi = 0; zi < zpts.length; zi++) {
            if (zpts[zi].length || !pts.length) { continue; }
            var best = -1, bd = Infinity, j;
            var cen = st.features[zi].properties.label_point || st.features[zi].properties.centroid;
            var cpt = { lat: cen[1], lon: cen[0] };
            for (j = 0; j < pts.length; j++) {
                var dd = havKm(cpt, pts[j]);
                if (dd < bd) { bd = dd; best = j; }
            }
            if (best >= 0) {
                zpts[zi].push(pts[best]);
                nk[zi] = Math.round(bd * 10) / 10;
                if (nk[zi] > maxDist) { maxDist = nk[zi]; }
                byNearest++;
            }
        }
        st.zonePts = zpts;
        st.nearestKm = nk;
        st.ptsKey = sampleKey();
        st.status = {
            ready: true,
            features: st.features.length,
            sample_points: pts.length,
            assigned_inside: assigned,
            zones_by_nearest: byNearest,
            zones_with_point: zpts.filter(function (a) { return a.length > 0; }).length,
            nearest_km_max: maxDist,
            source: DOC.source || null,
            licence: DOC.licence || null
        };
        console.log('[DPCZones] zone=' + st.features.length + ' punti=' + pts.length +
            ' dentro=' + assigned + ' per-vicinanza=' + byNearest +
            ' coperte=' + st.status.zones_with_point + '/' + st.features.length +
            ' distanza-max=' + maxDist + ' km');
    }

    function worstPoint(zi, model) {
        var pts = st.zonePts[zi] || [], best = null, bestScore = -1, bestSlot = null, i;
        for (i = 0; i < pts.length; i++) {
            var slot = pts[i];
            var d = slotStore(slot, model);
            if (!d || !d.daily || !d.hourly) { continue; }
            var sc = 0;
            try { sc = (typeof W.scorePointForProvince === 'function') ? W.scorePointForProvince(d) : 0; } catch (e) { sc = 0; }
            if (slot.is_virtual && typeof DENSIFY !== 'undefined' && DENSIFY && DENSIFY._confOf) {
                sc = sc * (0.6 + 0.4 * DENSIFY._confOf(slot));
            }
            if (sc > bestScore) { bestScore = sc; best = d; bestSlot = slot; }
        }
        return best ? { store: best, slot: bestSlot } : null;
    }

    function tempRefFor(zi, model) {
        var pts = st.zonePts[zi] || [], real = null, virt = null, eR = null, eV = null, i;
        for (i = 0; i < pts.length; i++) {
            var slot = pts[i], d = slotStore(slot, model);
            if (!d || !d.daily) { continue; }
            var e = d.elevation;
            if (e === null || e === undefined || !isFinite(e)) { continue; }
            if (slot.is_virtual) {
                if (eV === null || e < eV) { virt = d; eV = e; }
            } else {
                if (eR === null || e < eR) { real = d; eR = e; }
            }
        }
        var ref = real || virt, elev = real ? eR : eV;
        if (!ref) { return null; }
        return {
            elev: Math.round(elev),
            band: (typeof italiaElevBand === 'function') ? italiaElevBand(elev) : null,
            tmin: ref.daily.temperature_2m_min || null,
            tmax: ref.daily.temperature_2m_max || null,
            temp: (ref.hourly && ref.hourly.temperature_2m) || null
        };
    }

    function withTempRef(store, ref, fn) {
        var had = Object.prototype.hasOwnProperty.call(store, '_tempRef');
        var prev = store._tempRef;
        if (ref) { store._tempRef = ref; }
        else { try { delete store._tempRef; } catch (e) { store._tempRef = undefined; } }
        try {
            return fn();
        } finally {
            if (had) { store._tempRef = prev; }
            else { try { delete store._tempRef; } catch (e) { store._tempRef = undefined; } }
        }
    }

    function keyNow() {
        var gen = (W.weatherFetchGeneration !== undefined) ? W.weatherFetchGeneration : '';
        var dh = (typeof W.dualHourKey === 'function') ? W.dualHourKey() : '';
        var cd = (typeof currentDay !== 'undefined') ? currentDay : '';
        var ch = (typeof currentHour !== 'undefined') ? currentHour : '';
        var sv = (typeof isSviluppoActive !== 'undefined') ? (isSviluppoActive ? 1 : 0) : 0;
        return [cd, ch, W.selectedWeatherModel, sv, gen, dh, st.ptsKey, stampData()].join('|');
    }

    function computeAgg(zi) {
        var dual = false;
        try { dual = (typeof W.isDualModelMode === 'function') && W.isDualModelMode(); } catch (e) { dual = false; }
        var modelA = dual ? 'best_match' : W.selectedWeatherModel;
        var a = worstPoint(zi, modelA);
        if (!a) { return null; }
        var aggA = withTempRef(a.store, tempRefFor(zi, modelA), function () {
            return W.computeAggregateForStore(a.store);
        });
        if (a.slot && a.slot.provinceIdx !== undefined) { st.primaryProv[zi] = a.slot.provinceIdx; }
        if (!dual) { return aggA; }
        var b = worstPoint(zi, 'ecmwf_ifs');
        if (!b) { return aggA; }
        var aggB = withTempRef(b.store, tempRefFor(zi, 'ecmwf_ifs'), function () {
            return W.computeAggregateForStore(b.store);
        });
        return W.mergeModelAnalyses(aggA, aggB, 'best_match', 'ecmwf_ifs');
    }

    function aggFor(zi) {
        if (!st.zonePts) { return null; }
        var key = keyNow();
        if (key !== st.aggKey) { st.aggKey = key; st.aggs = {}; }
        if (Object.prototype.hasOwnProperty.call(st.aggs, zi)) { return st.aggs[zi]; }
        var agg = null;
        try { agg = computeAgg(zi); }
        catch (e) { console.warn('[DPCZones] aggregato zona ' + zi + ': ' + e); }
        st.aggs[zi] = agg;
        return agg;
    }

    function zoneColor(agg) {
        if (!agg) { return '#334155'; }
        try {
            if (typeof W.colorForStoreForCurrentMetric === 'function') { return W.colorForStoreForCurrentMetric(agg) || '#334155'; }
            return W.colorForMetric(W.currentMetric, agg) || '#334155';
        } catch (e) { return '#334155'; }
    }

    function styleZone(f) {
        var zi = f.properties.index, agg = aggFor(zi);
        return {
            pane: 'dpcZonePane',
            className: 'dpc-zone',
            color: 'rgba(15,23,42,0.55)',
            weight: 0.6,
            opacity: 0.8,
            fillColor: zoneColor(agg),
            /* 1.3.1.8 - SOTTO LE ZONE NON SI VEDE PIU' NULLA.
               I confini delle 20 regioni NON sono un layer vettoriale
               dell'app (non esiste un layer `regions`/`admin1`: 0 path nel
               DOM; l'app ha solo 107 province e 187 zone DPC). Le regioni
               sono disegnate DENTRO le tile OSM: con fill 0.55 le linee
               viola della basemap e i riempimenti delle province
               trasparivano e sembravano "regioni sfocate" sotto le zone.
               Il riempimento diventa OPACO: la basemap non passa piu'
               attraverso le zone. Il gate e' lo stesso di _zoneBordersOff:
               questo stile viene applicato SOLO quando DPCZ e' attivo; se
               il dato zone manca il modulo non parte, la basemap resta
               quella di sempre e regioni/province tornano (fallback). */
            fillOpacity: 1
        };
    }

    function riskLine(agg) {
        if (!agg) { return 'dato meteo non disponibile'; }
        try {
            var s = W.computeZoneRiskSummary(agg);
            if (!s || !s.level) { return 'nessun rischio rilevante'; }
            return 'livello ' + s.level + ' - ' + (s.driverLabel || 'rischio');
        } catch (e) { return 'rischio non calcolabile'; }
    }

    function tooltipHtml(zi) {
        var f = st.features[zi], p = f.properties, agg = aggFor(zi);
        var geo = p.geography || 'non definita';
        if (p.mean_elevation_m !== null && p.mean_elevation_m !== undefined) {
            geo += ' (quota media ' + Math.round(p.mean_elevation_m) + ' m)';
        }
        var near = (st.nearestKm && st.nearestKm[zi] !== null)
            ? '<div class="dpc-zone-near">Nessun punto di campionamento dentro la zona: valore dal punto piu\' vicino a ' +
              st.nearestKm[zi] + ' km.</div>'
            : '';
        return '<div class="dpc-zone-tip-inner">' +
            '<div class="dpc-zone-tip-title">Zona DPC - ' + esc(p.name) + '</div>' +
            '<div class="dpc-zone-tip-meta">' + esc(geo) + ' - ' + (p.comuni_count || 0) + ' comuni</div>' +
            '<div class="dpc-zone-tip-risk">' + esc(riskLine(agg)) + '</div>' + near +
            '<div class="dpc-zone-tip-note">Rischio calcolato da MeteoRisk sui nostri dati; non e\' il livello del bollettino DPC.</div>' +
            '<div class="dpc-zone-tip-note">Geometria: Dipartimento della Protezione Civile (CC BY 4.0).</div>' +
            '</div>';
    }

    function popupHtml(zi) {
        var agg = aggFor(zi), discs = '';
        try {
            if (agg && typeof W.computeRisksForAgg === 'function') {
                var risks = W.computeRisksForAgg(agg) || [];
                risks.sort(function (a, b) { return (b.level || 0) - (a.level || 0); });
                for (var i = 0; i < risks.length && i < 8; i++) {
                    if (typeof W.riskDiscHtml === 'function') { discs += W.riskDiscHtml(risks[i]); }
                }
            }
        } catch (e) { /* popup senza dischi */ }
        var pi = st.primaryProv[zi], prov = '';
        try {
            var regs = (typeof regionsData !== 'undefined') ? regionsData : null;
            if (pi !== undefined && pi !== null && regs && regs[pi]) {
                prov = '<div class="dpc-zone-tip-note">Scheda meteo: provincia di ' + esc(regs[pi].prov) + '.</div>';
            }
        } catch (e) { /* nessuna provincia */ }
        return tooltipHtml(zi) + (discs ? '<div class="dpc-zone-discs">' + discs + '</div>' : '') + prov;
    }

    function onZoneClick(zi, ev) {
        var pi = st.primaryProv[zi];
        if (pi !== undefined && pi !== null && typeof W.selectTile === 'function') {
            try { W.selectTile(pi); } catch (e) { /* la scheda non blocca il popup */ }
        }
        var m = mapRef();
        if (!W.L || !m) { return; }
        W.L.popup({ className: 'dpc-zone-pop', maxWidth: 320 })
            .setLatLng(ev.latlng)
            .setContent(popupHtml(zi))
            .openOn(m);
    }

    function ensureLayer() {
        if (!mapReady()) { return null; }
        var m = mapRef();
        if (!m) { return null; }
        if (!m.getPane('dpcZonePane')) {
            var pane = m.createPane('dpcZonePane');
            pane.style.zIndex = '250'; /* sopra il riempimento province (tilePane 200), sotto bordi (410) e marker (600) */
        }
        if (!st.layer) {
            st.layer = W.L.geoJSON(null, {
                pane: 'dpcZonePane',
                interactive: true,
                bubblingMouseEvents: false,
                style: styleZone,
                onEachFeature: function (feature, lyr) {
                    var zi = feature.properties.index;
                    lyr.bindTooltip(function () { return tooltipHtml(zi); },
                        { direction: 'auto', sticky: true, className: 'dpc-zone-tip' });
                    lyr.on('click', function (ev) { onZoneClick(zi, ev); });
                }
            });
        }
        return st.layer;
    }

    function addLayerOnce() {
        var lyr = ensureLayer();
        if (!lyr) { return false; }
        if (!st.layerAdded) {
            lyr.addData({ type: 'FeatureCollection', features: st.features });
            var m1 = mapRef();
            if (m1 && !m1.hasLayer(lyr)) { m1.addLayer(lyr); }
            st.layerAdded = true;
        } else {
            var m2 = mapRef();
            if (m2 && !m2.hasLayer(lyr)) { m2.addLayer(lyr); }
        }
        return true;
    }

    function paint() {
        if (!st.active) { return; }
        if (!st.features) { buildFeatures(); }
        if (st.ptsKey !== sampleKey()) { buildIndex(); }
        if (!addLayerOnce()) { return; }
        try { st.layer.setStyle(styleZone); } catch (e) { /* layer in transizione */ }
        st.lastPaint = Date.now();
        W.__dpcZoneStatus = st.status;
    }

    function hide() {
        var m = mapRef();
        if (st.layer && m && m.hasLayer(st.layer)) {
            try { m.removeLayer(st.layer); } catch (e) { /* gia' rimosso */ }
        }
    }

    function boot(tries) {
        tries = tries || 0;
        if (!mapReady()) {
            if (tries < 80) { setTimeout(function () { boot(tries + 1); }, 250); }
            return;
        }
        var pts = W.provinceSamplePoints || [];
        if (!pts.length && tries < 120) {
            setTimeout(function () { boot(tries + 1); }, 250);
            return;
        }
        if (!st.features) { buildFeatures(); }
        buildIndex();
        st.active = true;
        st.booted = true;
        try { W.updateMapColors(); } catch (e) { console.warn('[DPCZones] updateMapColors: ' + e); }
        W.__dpcZoneStatus = st.status;
    }

    W.DPCZ = {
        isActive: function () { return !!(st.active && st.booted); },
        paint: paint,
        hide: hide,
        boot: boot,
        status: function () { return st.status; },
        _test: {
            decodeRing: decodeRing,
            featureOf: featureOf,
            pipRing: pipRing,
            findZone: findZone,
            buildFeatures: buildFeatures,
            buildIndex: buildIndex,
            aggFor: aggFor,
            tooltipHtml: tooltipHtml
        }
    };

    if (document && document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { setTimeout(function () { boot(0); }, 0); }, { once: true });
    } else {
        setTimeout(function () { boot(0); }, 0);
    }
})();
