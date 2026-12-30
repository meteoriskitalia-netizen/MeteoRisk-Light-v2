/* nowcast-worker.js — Web Worker CLASSIC (compatibile Safari/iOS) del nowcast
 * lato client N1 (porto di sm20). Carica nowcast-core.js con importScripts().
 *
 * Flusso (messaggi main -> worker):
 *   {type:'config', config:{...}}            imposta / fonde la configurazione
 *   {type:'compute', jobId, slotMs}          calcola il nowcast per l'ultimo slot
 *   {type:'cancel', jobId}                   annulla un job in coda / in corso
 * Worker -> main:
 *   {type:'progress', jobId, phase, done, total}
 *   {type:'result', jobId, slotMs, grid, leads:[{lead, bitmap|rgba, ...}], meta}
 *   {type:'error', jobId, code, message, detail}
 *
 * Input: tile WebP SRI pubblici DPC (bucket CORS *), URL
 *   {tileBaseUrl}/SRI/{YYYY}/{MM}/{DD}/{HHMM}/{z}/{x}/{y}/sri.webp
 * Decodifica: createImageBitmap(blob) (fallback Image+objectURL), canvas
 * OffscreenCanvas (fallback canvas del documento se disponibile), mosaico
 * 256 px per tile, getImageData una volta, R -> mm/h = R*100/255 (alpha 0 =
 * fuori copertura; i tile 403 = fuori copertura, non errore).
 *
 * Il file e' testabile in Node (module.exports espone le funzioni pure).
 */
if (typeof importScripts === 'function') {
  try {
    // 1.3.2.0 - propaga la query ?v=<APP_VERSION> del worker al core (cache-busting
    // coerente: il worker e' richiesto come nowcast-worker.js?v=<APP_VERSION>).
    var _ncv = '';
    try { _ncv = (typeof self !== 'undefined' && self.location && self.location.search) || ''; } catch (_nce) { _ncv = ''; }
    importScripts('nowcast-core.js' + _ncv);
  } catch (e) { /* gia' caricato o test */ }
}

(function (root, factory) {
  var Core = (root && root.NowcastCore) || (typeof require === 'function' ? require('./nowcast-core.js') : null);
  var api = factory(root, Core);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else if (root && typeof root.addEventListener === 'function') {
    root.addEventListener('message', function (ev) { api.handleMessage(ev.data); });
  }
})(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : this), function (root, Core) {
  'use strict';

  if (!Core) throw new Error('nowcast-worker: NowcastCore non caricato (importScripts nowcast-core.js)');

  var DEFAULT_CONFIG = {
    tileBaseUrl: 'https://s3-prod-dpc-radar-webp-cache.s3.eu-south-1.amazonaws.com',
    productDir: 'SRI',
    productFile: 'sri',
    zoom: 6,
    // 1.3.2.36 - bbox esteso al footprint del prodotto in EPSG:3857 (il raster
    // SRI in Transverse Mercator sporge oltre il bbox lon/lat: a z7 serviva
    // anche la colonna di tile x=71, altrimenti il bordo est veniva tagliato).
    // A z6 il tile range resta 4x4 (32..35, 22..25): invariato.
    bbox: { lon0: 4.4, lat0: 34.9, lon1: 20.6, lat1: 48.0 },
    frameWanted: 6,
    stepMin: 5,
    leads: [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60],
    downscale: 1,            // 2 = griglia 4 km (dopo z6) per mobile
    // 1.3.2.2 - config B_FAST (4/3 iter, 2 coppie): numeri VAL validati
    // 0,4438/0,3137/0,2431/0,1555, compute ~meta' di B_LIVE (8/5, 3 coppie).
    // 1.3.2.36 - resa allineata al server: warp unico cubico + mass cap +
    // ripristino HF (sigma 4 px, livello 0.70, crescita 0.20/90min) e +5 =
    // osservato esatto. Stessi parametri di nowcast_field.py.
    // 1.3.2.40 (D F3): motionScale 0.8 = MOTION_SPEED_FACTOR del server
    // (nowcast_field.py). Il nowcast N1 nel browser NON viene piu' avviato
    // dal client dal 1.3.2.37 (si mostra solo il server): worker e core
    // restano come libreria, con la config N1 allineata al server.
    n1: { itersQ: 4, itersH: 3, pairs: 2, blurMethod: 'box', smoothKm: 8, capKmh: 110, persistenceFallback: true,
          motionScale: 0.8,
          hfRestore: true, hfSigmaPx: Core.HF_RESTORE_SIGMA_PX, hfLevel: Core.HF_RESTORE_LEVEL,
          hfGrowth: Core.HF_RESTORE_GROWTH_PER_90MIN, firstLeadObserved: true },
    n2: null,                // opzionale: { postSmoothKm: 3, postGain: 1.1 }
    stops: Core.PALETTE,
    alpha: { floor: Core.ALPHA_FLOOR_MMH, low: Core.ALPHA_LOW_MMH, lowAlpha: Core.ALPHA_LOW_ALPHA, max: Core.ALPHA_MAX },
    tileBaseUrls: null,      // 1.3.2.2 - lista di origin S3 equivalenti (sharding deterministico)
    skipTiles: [],           // 1.3.2.2 - tile 'x,y' noti fuori copertura (403): non richiesti
    concurrency: 8,
    fetchTimeoutMs: 12000,
    fetchRetries: 1,
    frameCacheMax: 8,        // frame decodificati tenuti in memoria (slot)
    returnType: 'bitmap',    // 'bitmap' | 'raw'
    cropToProduct: true,     // ritaglia al footprint SRI (PRODUCT_BBOX_3857): -46% pixel a z6
    pad: 0
  };

  function clone(o) { return JSON.parse(JSON.stringify(o)); }

  function mergeConfig(base, patch) {
    var out = clone(base);
    if (!patch) return out;
    for (var k in patch) {
      if (!Object.prototype.hasOwnProperty.call(patch, k)) continue;
      if (patch[k] && typeof patch[k] === 'object' && !Array.isArray(patch[k]) && out[k] && typeof out[k] === 'object' && !Array.isArray(out[k])) {
        out[k] = mergeConfig(out[k], patch[k]);
      } else {
        out[k] = patch[k];
      }
    }
    return out;
  }

  // ------------------------------------------------------------------
  // geometria tile
  // ------------------------------------------------------------------
  function tileRange(zoom, bbox) {
    var n = Math.pow(2, zoom);
    function tx(lon) { return Math.floor((lon + 180.0) / 360.0 * n); }
    function ty(lat) {
      var lr = lat * Math.PI / 180.0;
      return Math.floor((1.0 - Math.log(Math.tan(lr) + 1.0 / Math.cos(lr)) / Math.PI) / 2.0 * n);
    }
    var xs = [], ys = [];
    for (var x = tx(bbox.lon0); x <= tx(bbox.lon1); x++) xs.push(x);
    for (var y = ty(bbox.lat1); y <= ty(bbox.lat0); y++) ys.push(y);
    return { zoom: zoom, xs: xs, ys: ys, nx: xs.length, ny: ys.length };
  }

  function pad(n, w) { n = String(n); while (n.length < w) n = '0' + n; return n; }

  function slotDir(slotMs) {
    var d = new Date(slotMs);
    return d.getUTCFullYear() + '/' + pad(d.getUTCMonth() + 1, 2) + '/' + pad(d.getUTCDate(), 2) + '/' + pad(d.getUTCHours(), 2) + pad(d.getUTCMinutes(), 2);
  }

  function tileUrl(cfg, slotMs, z, x, y) {
    return cfg.tileBaseUrl + '/' + cfg.productDir + '/' + slotDir(slotMs) + '/' + z + '/' + x + '/' + y + '/' + cfg.productFile + '.webp';
  }

  // 1.3.2.2 - origin S3 equivalenti (stesso bucket, CORS *). Lo sharding e'
  // deterministico per (x,y): lo stesso tile resta sullo stesso origin tra frame
  // e slot (cache HTTP/SW valida). Le basi path-style includono il bucket.
  function tileBaseList(cfg) {
    if (Array.isArray(cfg.tileBaseUrls) && cfg.tileBaseUrls.length) return cfg.tileBaseUrls;
    return [cfg.tileBaseUrl];
  }

  function tileUrlFor(cfg, bases, slotMs, z, x, y) {
    if (!bases || bases.length === 1) return tileUrl(cfg, slotMs, z, x, y);
    var b = bases[(((x + 4 * y) % bases.length) + bases.length) % bases.length];
    return b + '/' + cfg.productDir + '/' + slotDir(slotMs) + '/' + z + '/' + x + '/' + y + '/' + cfg.productFile + '.webp';
  }

  var EARTH_R = 6378137.0;
  // Bounding box in EPSG:3857 del footprint del prodotto SRI DPC (GeoTIFF
  // 1400x1200 a 1 km in Transverse Mercator: i 4 angoli/bordi trasformati in
  // WebMercator). Ritaglio deterministico: toglie ~46% di pixel vuoti a z6.
  var PRODUCT_BBOX_3857 = [503541.63, 4172729.56, 2279445.64, 6081768.69];

  // Rettangolo di crop in pixel del mosaico a zoom z (intero dentro i tile).
  function cropRectFor(z, tr) {
    var n = Math.pow(2, z);
    var pxM = 2.0 * Math.PI * EARTH_R / (n * 256.0);
    var x0 = tr.xs[0] / n * (2.0 * Math.PI * EARTH_R) - Math.PI * EARTH_R;
    var y1 = Math.PI * EARTH_R - tr.ys[0] / n * (2.0 * Math.PI * EARTH_R);
    var Wt = tr.nx * 256, Ht = tr.ny * 256;
    var c0 = Math.max(0, Math.floor((PRODUCT_BBOX_3857[0] - x0) / pxM));
    var c1 = Math.min(Wt, Math.ceil((PRODUCT_BBOX_3857[2] - x0) / pxM));
    var r0 = Math.max(0, Math.floor((y1 - PRODUCT_BBOX_3857[3]) / pxM));
    var r1 = Math.min(Ht, Math.ceil((y1 - PRODUCT_BBOX_3857[1]) / pxM));
    // Allinea a 4 px (2 livelli di piramide, 2x e 4x): la fase dei blocchi di
    // downsample resta identica alla griglia piena, cosi' il crop non cambia
    // il flusso stimato (solo il bordo esterno, fuori dal footprint).
    c0 = Math.floor(c0 / 4) * 4;
    r0 = Math.floor(r0 / 4) * 4;
    if (c1 < Wt) c1 = Math.min(Wt, Math.ceil(c1 / 4) * 4);
    if (r1 < Ht) r1 = Math.min(Ht, Math.ceil(r1 / 4) * 4);
    return { c0: c0, r0: r0, c1: c1, r1: r1 };
  }

  function gridInfo(cfg, tr, downscale, crop) {
    var z = tr.zoom !== undefined ? tr.zoom : cfg.zoom;
    var ds = downscale || 1;
    var pxM = 2.0 * Math.PI * EARTH_R / (Math.pow(2, z) * 256.0) * ds;
    var Wt = tr.nx * 256, Ht = tr.ny * 256;
    var c0 = crop ? crop.c0 : 0, r0 = crop ? crop.r0 : 0;
    var Wfull = crop ? (crop.c1 - crop.c0) : Wt;
    var Hfull = crop ? (crop.r1 - crop.r0) : Ht;
    var W = Math.floor(Wfull / ds), H = Math.floor(Hfull / ds);
    var pxMerc = 2.0 * Math.PI * EARTH_R / (Math.pow(2, z) * 256.0);
    var X0 = tr.xs[0] / Math.pow(2, z) * (2.0 * Math.PI * EARTH_R) - Math.PI * EARTH_R;
    var Y0 = Math.PI * EARTH_R - tr.ys[0] / Math.pow(2, z) * (2.0 * Math.PI * EARTH_R);
    var x0 = X0 + c0 * pxMerc;
    var ytop = Y0 - r0 * pxMerc;
    var xmax = x0 + W * pxM, ymin = ytop - H * pxM;
    var ymid = 0.5 * (ytop + ymin);
    var latMid = Math.atan(Math.sinh(ymid / EARTH_R)) * 180.0 / Math.PI;
    function toLon(x) { return x / EARTH_R * 180.0 / Math.PI; }
    function toLat(y) { return (2.0 * Math.atan(Math.exp(y / EARTH_R)) - Math.PI / 2.0) * 180.0 / Math.PI; }
    return {
      zoom: z, downscale: ds, xs: [tr.xs[0], tr.xs[tr.nx - 1]], ys: [tr.ys[0], tr.ys[tr.ny - 1]],
      crop: crop ? [c0, r0, crop.c1 - crop.c0, crop.r1 - crop.r0] : null,
      W: W, H: H, pixel_m_mercator: pxM, lat_center: latMid,
      pixel_km: pxM * Math.cos(latMid * Math.PI / 180.0) / 1000.0,
      bounds_3857: [x0, ymin, xmax, ytop],
      bounds_latlng: [[toLat(ymin), toLon(x0)], [toLat(ytop), toLon(xmax)]]
    };
  }

  // elenco slot: dall'ultimo all'indietro di frameWanted passi (ordinato crescente)
  function slotList(slotMs, cfg) {
    var out = [];
    var step = cfg.stepMin * 60000;
    for (var k = cfg.frameWanted - 1; k >= 0; k--) out.push(slotMs - k * step);
    return out;
  }

  // ------------------------------------------------------------------
  // decodifica tile e mosaico (browser)
  // ------------------------------------------------------------------
  var hasOffscreen = (typeof OffscreenCanvas !== 'undefined');
  var hasCreateBitmap = (typeof createImageBitmap === 'function');

  function makeCanvas(w, h) {
    if (hasOffscreen) return new OffscreenCanvas(w, h);
    if (typeof document !== 'undefined' && document.createElement) {
      var c = document.createElement('canvas');
      c.width = w; c.height = h;
      return c;
    }
    return null;
  }

  function loadBitmapFromBlob(blob) {
    if (hasCreateBitmap) {
      return createImageBitmap(blob).catch(function () { return loadImageElement(blob); });
    }
    return loadImageElement(blob);
  }

  function loadImageElement(blob) {
    return new Promise(function (resolve, reject) {
      if (typeof Image === 'undefined' || typeof URL === 'undefined' || !URL.createObjectURL) {
        reject(new Error('decode_unsupported: ne createImageBitmap ne Image/URL')); return;
      }
      var url = URL.createObjectURL(blob);
      var img = new Image();
      img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error('image_decode_failed')); };
      img.src = url;
    });
  }

  // fetch di un tile; 403/404 = fuori copertura (non errore), altri errori = error
  function fetchOne(cfg, url, signal) {
    function attempt(left) {
      var ctl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
      var timer = null;
      if (ctl && cfg.fetchTimeoutMs > 0) timer = setTimeout(function () { try { ctl.abort(); } catch (e) {} }, cfg.fetchTimeoutMs);
      var opts = { method: 'GET', mode: 'cors', credentials: 'omit', cache: 'force-cache' };
      if (ctl) opts.signal = ctl.signal;
      return fetch(url, opts).then(function (res) {
        if (timer) clearTimeout(timer);
        if (res.status === 403 || res.status === 404) return { noCoverage: true, status: res.status };
        if (!res.ok) {
          if (left > 0) return attempt(left - 1);
          return { error: 'http_' + res.status, status: res.status };
        }
        return res.blob().then(function (b) { return { blob: b, status: res.status }; });
      }, function (err) {
        if (timer) clearTimeout(timer);
        if (left > 0) return attempt(left - 1);
        return { error: 'network:' + (err && err.message ? err.message : String(err)) };
      });
    }
    return attempt(cfg.fetchRetries || 0);
  }

  function fetchTileFrame(cfg, tr, slotMs, job) {
    // wrapper compatibile: un solo frame tramite fetchSlots
    return fetchSlots(cfg, tr, [slotMs], job).then(function (recs) {
      var r = recs[slotMs];
      return { decoded: r.decoded, stats: r.stats };
    });
  }

  // 1.3.2.2 - fetch di piu' frame con un UNICO pool di richieste (concurrency
  // globale): i frame non sono piu' serializzati. 403 = fuori copertura (non
  // errore): i tile gia' noti (skipTiles) o osservati (state.learnedMissing)
  // non vengono richiesti negli altri frame.
  function fetchSlots(cfg, tr, slots, job) {
    var bases = tileBaseList(cfg);
    var skipSet = {};
    var lz = cfg.zoom + ':';
    // 1.3.2.36 - skipTiles con chiave '<zoom>:<x>,<y>' (o 'x,y' = zoom corrente):
    // la lista z6 non deve saltare tile validi quando il worker gira a z7.
    (cfg.skipTiles || []).forEach(function (k) {
      var s = String(k);
      skipSet[s.indexOf(':') >= 0 ? s : (cfg.zoom + ':' + s)] = true;
    });
    for (var lk in state.learnedMissing) {
      if (Object.prototype.hasOwnProperty.call(state.learnedMissing, lk) && state.learnedMissing[lk] && lk.indexOf(lz) === 0) {
        skipSet[lk] = true;
      }
    }
    var records = {};
    var tasks = [];
    slots.forEach(function (sl) {
      var rec = { slot: sl, decoded: [], stats: { requests: 0, ok: 0, noCoverage: 0, skipped: 0, errors: 0, bytes: 0, errorMessages: [] } };
      records[sl] = rec;
      for (var iy = 0; iy < tr.ny; iy++) for (var ix = 0; ix < tr.nx; ix++) {
        var key = tr.xs[ix] + ',' + tr.ys[iy];
        if (skipSet[lz + key]) { rec.stats.skipped++; continue; }
        tasks.push({ slot: sl, rec: rec, x: tr.xs[ix], y: tr.ys[iy], ix: ix, iy: iy, key: key });
      }
    });
    if (!tasks.length) return Promise.resolve(records);
    var idx = 0;
    function worker() {
      if (job.cancelled) return Promise.resolve();
      if (idx >= tasks.length) return Promise.resolve();
      var t = tasks[idx++];
      var url = tileUrlFor(cfg, bases, t.slot, cfg.zoom, t.x, t.y);
      t.rec.stats.requests++;
      return fetchOne(cfg, url, job.signal).then(function (r) {
        if (r.noCoverage) {
          t.rec.stats.noCoverage++;
          state.learnedMissing[lz + t.key] = true;
          return;
        }
        if (r.error) {
          t.rec.stats.errors++;
          if (t.rec.stats.errorMessages.length < 3) t.rec.stats.errorMessages.push(r.error);
          return;
        }
        t.rec.stats.ok++; t.rec.stats.bytes += r.blob.size || 0;
        return loadBitmapFromBlob(r.blob).then(function (bm) {
          t.rec.decoded.push({ ix: t.ix, iy: t.iy, bitmap: bm });
        }, function (e) {
          t.rec.stats.errors++;
          if (t.rec.stats.errorMessages.length < 3) t.rec.stats.errorMessages.push('decode:' + String(e && e.message || e));
        });
      }).then(worker);
    }
    var pool = [];
    var n = Math.min(cfg.concurrency || 8, tasks.length);
    for (var w = 0; w < n; w++) pool.push(worker());
    return Promise.all(pool).then(function () { return records; });
  }

  function composeFrame(cfg, tr, decoded, downscale, crop) {
    var Wt = tr.nx * 256, Ht = tr.ny * 256;
    var cv = makeCanvas(Wt, Ht);
    if (!cv) throw new Error('decode_unsupported: nessun canvas (OffscreenCanvas/document) nel worker');
    var ctx = cv.getContext('2d');
    ctx.clearRect(0, 0, Wt, Ht);
    for (var i = 0; i < decoded.length; i++) {
      var d = decoded[i];
      ctx.drawImage(d.bitmap, d.ix * 256, d.iy * 256, 256, 256);
      if (d.bitmap && typeof d.bitmap.close === 'function') d.bitmap.close();
    }
    var c0 = crop ? crop.c0 : 0, r0 = crop ? crop.r0 : 0;
    var cw = crop ? (crop.c1 - crop.c0) : Wt, ch = crop ? (crop.r1 - crop.r0) : Ht;
    var img = ctx.getImageData(c0, r0, cw, ch);
    var fr = Core.decodeRGBA(img.data, cw, ch);
    if (downscale > 1 && downscale % 2 === 0) {
      for (var s = 0; s < downscale / 2; s++) {
        var ds = Core.downsample2(fr.field, fr.valid, fr.h, fr.w);
        fr = { field: ds.field, valid: ds.valid, h: ds.h, w: ds.w };
      }
    }
    return fr;
  }

  // ------------------------------------------------------------------
  // stato worker
  // ------------------------------------------------------------------
  var state = {
    cfg: clone(DEFAULT_CONFIG),
    cache: new Map(),      // key: zoom+slotMs -> {field, valid, h, w}
    learnedMissing: {},    // 1.3.2.2 - tile '<zoom>:<x>,<y>' osservati 403 (fuori copertura)
    queue: Promise.resolve(),
    pending: null,         // ultimo job in coda
    active: null
  };

  function emit(msg, transfer) {
    if (root && typeof root.postMessage === 'function') root.postMessage(msg, transfer || []);
  }

  function cacheKey(slotMs, cfg) { return cfg.zoom + ':' + cfg.downscale + ':' + slotMs; }

  function pruneCache(cfg) {
    while (state.cache.size > (cfg.frameCacheMax || 8)) {
      var k = state.cache.keys().next().value;
      state.cache.delete(k);
    }
  }

  function computeJob(job) {
    var cfg = state.cfg;
    var slotMs = job.slotMs;
    var tStart = Date.now();
    var timings = { fetchMs: 0, decodeMs: 0, computeMs: 0, colorMs: 0 };
    var tr = tileRange(cfg.zoom, cfg.bbox);
    var crop = cfg.cropToProduct ? cropRectFor(cfg.zoom, tr) : null;
    var grid = gridInfo(cfg, tr, cfg.downscale, crop);
    if (!slotMs) return Promise.reject(mkErr('no_slot', 'slotMs mancante'));
    var slots = job.slots && job.slots.length ? job.slots.slice().sort(function (a, b) { return a - b; }) : slotList(slotMs, cfg);
    var tileStats = { frames: slots.length, requests: 0, ok: 0, noCoverage: 0, skippedKnown: 0, errors: 0, bytes: 0, perFrame: [] };
    var fields = [], valids = [], ts = [];
    var missingFrames = 0;
    var cachedBySlot = {}, pendingSlots = [];
    slots.forEach(function (s) {
      var key = cacheKey(s, cfg);
      if (state.cache.has(key)) {
        var c = state.cache.get(key);
        cachedBySlot[s] = c;
        state.cache.delete(key); state.cache.set(key, c); // LRU
        tileStats.perFrame.push({ slot: s, cached: true });
      } else {
        pendingSlots.push(s);
      }
    });
    var tF = Date.now();
    var fetchP = pendingSlots.length ? fetchSlots(cfg, tr, pendingSlots, job) : Promise.resolve({});
    var chain = fetchP.then(function (fetched) {
      timings.fetchMs = Date.now() - tF;
      var ch = Promise.resolve();
      slots.forEach(function (s) {
        ch = ch.then(function () {
          if (job.cancelled) return;
          var key = cacheKey(s, cfg);
          if (cachedBySlot[s]) {
            var c = cachedBySlot[s];
            fields.push(c.field); valids.push(c.valid); ts.push(s);
            return;
          }
          var rec = fetched[s];
          if (!rec) return;
          var res = { stats: rec.stats, decoded: rec.decoded };
          tileStats.requests += res.stats.requests; tileStats.ok += res.stats.ok;
          tileStats.noCoverage += res.stats.noCoverage; tileStats.errors += res.stats.errors;
          tileStats.skippedKnown += (res.stats.skipped || 0);
          tileStats.bytes += res.stats.bytes;
          var avail = res.decoded.length;
          if (avail === 0) {
            missingFrames++;
            tileStats.perFrame.push({ slot: s, ok: 0, noCoverage: res.stats.noCoverage, errors: res.stats.errors, skipped: true });
            return;
          }
          var tD = Date.now();
          var fr;
          try {
            fr = composeFrame(cfg, tr, res.decoded, cfg.downscale, crop);
          } catch (e) {
            res.decoded.forEach(function (d) { if (d.bitmap && d.bitmap.close) d.bitmap.close(); });
            throw e;
          }
          timings.decodeMs += Date.now() - tD;
          tileStats.perFrame.push({ slot: s, ok: res.stats.ok, noCoverage: res.stats.noCoverage, skippedKnown: res.stats.skipped || 0, errors: res.stats.errors, errorsSample: res.stats.errorMessages, validPx: countValid(fr.valid) });
          state.cache.set(key, { field: fr.field, valid: fr.valid, h: fr.h, w: fr.w });
          pruneCache(cfg);
          fields.push(fr.field); valids.push(fr.valid); ts.push(s);
        });
      });
      return ch;
    });
    return chain.then(function () {
      if (job.cancelled) throw mkErr('cancelled', 'job annullato');
      if (fields.length < 2) throw mkErr('frames_lt_2', 'frame disponibili < 2 (tile mancanti o copertura assente)',
        { framesAvailable: fields.length, tileStats: tileStats });
      var H = grid.H, W = grid.W;
      var latestValid = valids[valids.length - 1];
      var nValid = countValid(latestValid);
      if (nValid === 0) throw mkErr('no_coverage', 'nessun pixel di copertura nell\'ultimo frame', { tileStats: tileStats });
      // pioggia nell'ultimo frame (>= RAIN_MIN_MMH)
      var latest = fields[fields.length - 1];
      var rainPx = 0;
      for (var i = 0; i < latest.length; i++) if (latestValid[i] && latest[i] >= Core.RAIN_MIN_MMH) rainPx++;
      if (rainPx === 0) throw mkErr('no_rain', 'nessuna pioggia nell\'ultimo frame', { tileStats: tileStats, grid: grid });
      var opts = mergeConfig(cfg.n1 || {}, {
        leads: cfg.leads, timestamps: ts, smoothKm: cfg.n1 && cfg.n1.smoothKm !== undefined ? cfg.n1.smoothKm : 8
      });
      if (cfg.n2) {
        opts.postSmoothKm = cfg.n2.postSmoothKm;
        opts.postGain = cfg.n2.postGain;
      }
      var tC = Date.now();
      var res = Core.nowcastN1(fields, valids, H, W, grid.pixel_km, opts);
      timings.computeMs = Date.now() - tC;
      if (!res.ok) throw mkErr(res.reason || 'no_motion', 'moto non stimabile', { tileStats: tileStats });
      // colora i lead e prepara il trasferimento
      var tCol = Date.now();
      var outLeads = [];
      var transfer = [];
      for (var li = 0; li < cfg.leads.length; li++) {
        var L = cfg.leads[li];
        var f = res.leads[L];
        if (!f) continue;
        var st = Core.fieldStats(f, res.valid, W, H);
        var rgba = Core.colorizeField(f, res.valid, W, H, {
          stops: cfg.stops,
          alphaFloor: cfg.alpha.floor, alphaLow: cfg.alpha.low, alphaLowAlpha: cfg.alpha.lowAlpha,
          alphaMax: cfg.alpha.max
        });
        var leadRec = { lead: L, validPx: st.validPx, max: st.max, px_ge05: st.px_ge05, px_ge2: st.px_ge2, px_ge5: st.px_ge5 };
        var entry = { lead: leadRec, rgba: rgba, W: W, H: H };
        if (cfg.returnType === 'bitmap' && hasCreateBitmap && typeof ImageData !== 'undefined') {
          try {
            var id = new ImageData(rgba, W, H);
            entry._id = id;
          } catch (e) { entry._id = null; }
        }
        outLeads.push(entry);
      }
      // createImageBitmap e' asincrono
      var bmpChain = Promise.resolve();
      outLeads.forEach(function (entry) {
        bmpChain = bmpChain.then(function () {
          if (!entry._id) {
            entry.kind = 'rgba'; transfer.push(entry.rgba.buffer);
            delete entry._id;
            return;
          }
          return createImageBitmap(entry._id).then(function (bm) {
            entry.kind = 'bitmap'; entry.bitmap = bm; delete entry._id; delete entry.rgba;
            transfer.push(bm);
          }, function () {
            entry.kind = 'rgba'; transfer.push(entry.rgba.buffer); delete entry._id;
          });
        });
      });
      return bmpChain.then(function () {
        timings.colorMs = Date.now() - tCol;
        var totalMs = Date.now() - tStart;
        var leadsMsg = outLeads.map(function (e) {
          var o = { lead: e.lead.lead, kind: e.kind, validPx: e.lead.validPx, max: e.lead.max, px_ge05: e.lead.px_ge05, px_ge2: e.lead.px_ge2, px_ge5: e.lead.px_ge5 };
          if (e.kind === 'bitmap') o.bitmap = e.bitmap; else o.rgba = e.rgba;
          return o;
        });
        return {
          type: 'result', jobId: job.jobId, slotMs: slotMs, slotIso: new Date(slotMs).toISOString(),
          grid: grid, leads: leadsMsg, transfer: transfer,
          meta: {
            engine: 'client-n1', coreVersion: Core.VERSION, source: 'DPC SRI WebP z' + cfg.zoom + (cfg.downscale > 1 ? ' -> ' + grid.pixel_km.toFixed(2) + ' km' : ''),
            framesUsed: fields.length, frameSlots: ts, n2: cfg.n2 || null,
            transport: { mode: 'single_cubic', warpsPerLead: 1, firstLeadObserved: (cfg.n1 && cfg.n1.firstLeadObserved !== false), massCap: 'growth_only' },
            hfRestore: { enabled: !(cfg.n1 && cfg.n1.hfRestore === false), sigmaPx: (cfg.n1 && cfg.n1.hfSigmaPx) || Core.HF_RESTORE_SIGMA_PX,
                         level: (cfg.n1 && cfg.n1.hfLevel) || Core.HF_RESTORE_LEVEL, growthPer90min: (cfg.n1 && cfg.n1.hfGrowth) || Core.HF_RESTORE_GROWTH_PER_90MIN },
            pairs: res.pairs, capped: res.capped, rainPixels: res.rainPixels, persistenceFallback: res.persistenceFallback,
            timings: { fetchMs: timings.fetchMs, decodeMs: timings.decodeMs, computeMs: timings.computeMs, colorMs: timings.colorMs, totalMs: totalMs },
            tileStats: { requests: tileStats.requests, ok: tileStats.ok, noCoverage: tileStats.noCoverage, skippedKnown: tileStats.skippedKnown, errors: tileStats.errors, bytes: tileStats.bytes, framesSkipped: missingFrames, perFrame: tileStats.perFrame }
          }
        };
      });
    });
  }

  function countValid(v) { var n = 0; for (var i = 0; i < v.length; i++) n += v[i] ? 1 : 0; return n; }
  function mkErr(code, message, detail) { var e = new Error(message); e.code = code; e.detail = detail || null; return e; }

  // coda: un job attivo alla volta; se arriva un nuovo compute, sostituisce il pendente
  function scheduleJob(job) {
    if (state.pending) {
      state.pending.cancelled = true;
      emit({ type: 'cancelled', jobId: state.pending.jobId, reason: 'superseded' });
    }
    state.pending = job;
    if (state.active) return;
    runNext();
  }

  function runNext() {
    var job = state.pending;
    state.pending = null;
    if (!job || job.cancelled) { state.active = null; return; }
    state.active = job;
    emit({ type: 'progress', jobId: job.jobId, phase: 'start', done: 0, total: 1 });
    computeJob(job).then(function (res) {
      state.active = null;
      if (!job.cancelled) {
        emit({ type: 'result', jobId: res.jobId, slotMs: res.slotMs, slotIso: res.slotIso, grid: res.grid, leads: res.leads, meta: res.meta }, res.transfer);
      }
      runNext();
    }, function (err) {
      state.active = null;
      if (!job.cancelled) {
        emit({ type: 'error', jobId: job.jobId, code: (err && err.code) || 'compute_error',
               message: (err && err.message) || String(err), detail: (err && err.detail) || null });
      }
      runNext();
    });
  }

  function handleMessage(msg) {
    if (!msg || typeof msg !== 'object') return;
    if (msg.type === 'config') {
      var prevZoom = state.cfg.zoom;
      state.cfg = mergeConfig(DEFAULT_CONFIG, msg.config || {});
      if (state.cfg.cacheReset) state.cache.clear();
      if (state.cfg.zoom !== prevZoom || state.cfg.cacheReset) state.learnedMissing = {};
      emit({ type: 'ready', config: { zoom: state.cfg.zoom, downscale: state.cfg.downscale, leads: state.cfg.leads } });
    } else if (msg.type === 'compute') {
      scheduleJob({ jobId: msg.jobId || 0, slotMs: msg.slotMs, slots: msg.slots || null, cancelled: false });
    } else if (msg.type === 'cancel') {
      if (state.pending && state.pending.jobId === msg.jobId) { state.pending.cancelled = true; state.pending = null; }
      if (state.active && state.active.jobId === msg.jobId) state.active.cancelled = true;
    } else if (msg.type === 'clearCache') {
      state.cache.clear();
      state.learnedMissing = {};
    }
  }

  return {
    handleMessage: handleMessage,
    DEFAULT_CONFIG: DEFAULT_CONFIG,
    mergeConfig: mergeConfig,
    tileRange: tileRange,
    slotDir: slotDir,
    tileUrl: tileUrl,
    gridInfo: gridInfo,
    cropRectFor: cropRectFor,
    PRODUCT_BBOX_3857: PRODUCT_BBOX_3857,
    slotList: slotList,
    computeJob: computeJob,
    _state: state,
    _setConfig: function (patch) { state.cfg = mergeConfig(DEFAULT_CONFIG, patch || {}); return state.cfg; },
    _composeFrame: composeFrame,
    _fetchTileFrame: fetchTileFrame,
    tileBaseList: tileBaseList,
    tileUrlFor: tileUrlFor
  };
});
