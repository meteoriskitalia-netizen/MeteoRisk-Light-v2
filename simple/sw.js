/* MeteoRisk · Simple 2.1 Fase 3 — Service Worker dedicato a /simple/
 *
 * SCOPO: Simple funziona anche offline/su rete lenta (shell + ultima copia dei
 * dati letti), senza chiedere nulla a CDN esterni.
 *   - scope: /simple/ (registrato da simple/index.html con { scope: './' });
 *     NON intercetta la Pro (scope "/") ne' /mare/.
 *   - cache: mri-simple-2.1.3 (nome allineato a SIMPLE_SW_CACHE in
 *     simple/index.html; indipendente dalla cache del SW della Pro).
 *   - precache (install, tollerante: un 404 non fa fallire l'install):
 *     index.html, offline.html, Leaflet locale (vendor/leaflet/).
 *   - fetch (solo GET stessa origine; il cross-origin — tile OSM, bucket DPC,
 *     geocoding Open-Meteo — resta alla rete, dichiarato nel footer):
 *       navigazione            -> network-first con timeout, fallback cache
 *                                 (request ignoreSearch -> index.html -> offline.html)
 *       shell e Leaflet locale -> cache-first
 *       altri GET stessa origine (JSON dati, satellite, geojson, immagini)
 *                              -> network-first con timeout 2,5 s e cache come
 *                                 riserva offline; le risposte ok vengono salvate
 *                                 (LRU, max 300 voci). Anche se la pagina chiede
 *                                 cache:'no-store' (auto-refresh), online vince la
 *                                 rete e la copia valida resta per l'offline.
 *   - activate: elimina SOLO le cache 'mri-simple-*' diverse da CACHE_NAME;
 *     non tocca le cache della Pro (mri-*, mri-tiles-*, mri-frames-*).
 *   - messaggio {type:'SKIP_WAITING'} -> skipWaiting().
 * LIMITE DICHIARATO: il SW della Pro (sw.js alla radice) elimina all'attivazione
 * tutte le cache non sue, compresa 'mri-simple-*'; Simple la ricrea al
 * successivo caricamento online.
 */
'use strict';

var CACHE_NAME = 'mri-simple-2.1.3';
var SHELL_PATHS = ['./', './index.html', './offline.html', './vendor/leaflet/leaflet.css', './vendor/leaflet/leaflet.js'];
var MAX_ENTRIES = 300;
var NAV_TIMEOUT_MS = 4000;
var DATA_TIMEOUT_MS = 2500;
var OWN_PREFIX = 'mri-simple-';
var RE_SHELL = /\/simple\/(?:vendor\/leaflet\/leaflet\.(?:js|css)|offline\.html|index\.html)$/i;

function scopeUrl(path) {
  try { return new URL(path, self.registration.scope).href; } catch (e) { return path; }
}
function indexUrl() { return scopeUrl('./index.html'); }
function offlineUrl() { return scopeUrl('./offline.html'); }

function isCacheable(res) {
  if (!res || !res.ok || res.status !== 200) return false;
  try {
    var cc = String((res.headers && res.headers.get('cache-control')) || '');
    if (/\bno-store\b/i.test(cc)) return false;
  } catch (e) { }
  return true;
}

function trimCache(cache) {
  return cache.keys().then(function (keys) {
    if (keys.length <= MAX_ENTRIES) return 0;
    var excess = keys.length - MAX_ENTRIES;
    var chain = Promise.resolve();
    for (var i = 0; i < excess; i++) {
      (function (k) { chain = chain.then(function () { return cache.delete(k); }); })(keys[i]);
    }
    return chain.then(function () { return excess; });
  }).catch(function () { return 0; });
}

function putCache(request, response) {
  if (!isCacheable(response)) return Promise.resolve(false);
  return caches.open(CACHE_NAME).then(function (cache) {
    return cache.put(request, response.clone()).then(function () { return trimCache(cache); }).then(function () { return true; });
  }).catch(function () { return false; });
}

function offlineMiss() {
  return new Response('{"__offline":true,"error":"offline: risposta non presente nella cache di Simple"}', {
    status: 503,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'X-MRI-Simple': 'offline-miss' }
  });
}

function offlineDoc() {
  return caches.open(CACHE_NAME).then(function (cache) {
    return cache.match(offlineUrl()).then(function (hit) {
      if (hit) return hit;
      return new Response('<!doctype html><html lang="it"><meta charset="utf-8"><title>MeteoRisk Simple offline</title><body style="background:#0b1220;color:#e2e8f0;font:14px system-ui;padding:24px"><h1>MeteoRisk Simple — offline</h1><p>Pagina non presente nella cache: torna online e ricarica.</p><a href="./">Riprova</a></body></html>', {
        status: 200,
        headers: { 'Content-Type': 'text/html; charset=utf-8', 'X-MRI-Simple': 'offline-fallback' }
      });
    });
  }).catch(function () { return new Response('offline', { status: 503 }); });
}

function cacheFirstShell(request) {
  return caches.open(CACHE_NAME).then(function (cache) {
    return cache.match(request, { ignoreSearch: true }).then(function (hit) {
      if (hit) return hit;
      return fetch(request).then(function (res) {
        if (isCacheable(res)) putCache(request, res.clone());
        return res;
      }, function () { return offlineDoc(); });
    });
  }).catch(function () { return fetch(request); });
}

function navNetworkFirst(request, event) {
  return new Promise(function (resolve) {
    var settled = false;
    var network = fetch(request).then(function (res) {
      if (isCacheable(res)) {
        putCache(request, res.clone());
        putCache(new Request(indexUrl(), { method: 'GET' }), res.clone());
      }
      return res;
    }, function () { return null; });
    if (event && typeof event.waitUntil === 'function') {
      try { event.waitUntil(network.then(function () { return null; }, function () { return null; })); } catch (e) { }
    }
    function fallback() {
      return caches.open(CACHE_NAME).then(function (cache) {
        return cache.match(request, { ignoreSearch: true }).then(function (hit) {
          if (hit) return hit;
          return cache.match(indexUrl()).then(function (idx) { return idx || offlineDoc(); });
        });
      }).catch(function () { return offlineDoc(); });
    }
    var timer = setTimeout(function () {
      if (settled) return;
      settled = true;
      fallback().then(resolve);
    }, NAV_TIMEOUT_MS);
    network.then(function (res) {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (res) { resolve(res); return; }
      fallback().then(resolve);
    });
  });
}

function dataNetworkFirst(request, event) {
  return new Promise(function (resolve) {
    var settled = false;
    var network = fetch(request).then(function (res) {
      if (isCacheable(res)) putCache(request, res.clone());
      return res;
    }, function () { return null; });
    if (event && typeof event.waitUntil === 'function') {
      try { event.waitUntil(network.then(function () { return null; }, function () { return null; })); } catch (e) { }
    }
    function fallback() {
      return caches.open(CACHE_NAME).then(function (cache) {
        return cache.match(request, { ignoreSearch: true });
      }).catch(function () { return undefined; }).then(function (hit) { return hit || offlineMiss(); });
    }
    var timer = setTimeout(function () {
      if (settled) return;
      settled = true;
      caches.open(CACHE_NAME).then(function (cache) {
        return cache.match(request, { ignoreSearch: true });
      }).then(function (hit) {
        if (hit) { resolve(hit); return; }
        network.then(function (res) { resolve(res || offlineMiss()); });
      }, function () {
        network.then(function (res) { resolve(res || offlineMiss()); });
      });
    }, DATA_TIMEOUT_MS);
    network.then(function (res) {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (res) { resolve(res); return; }
      fallback().then(resolve);
    });
  });
}

self.addEventListener('install', function (event) {
  event.waitUntil(caches.open(CACHE_NAME).then(function (cache) {
    return Promise.all(SHELL_PATHS.map(function (p) {
      var u = scopeUrl(p);
      return fetch(u, { cache: 'reload' }).then(function (res) {
        if (isCacheable(res)) return cache.put(u, res.clone());
        return null;
      }).catch(function () { return null; });
    }));
  }).catch(function () { return null; }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener('activate', function (event) {
  event.waitUntil(caches.keys().then(function (names) {
    return Promise.all(names.map(function (name) {
      if (name.indexOf(OWN_PREFIX) !== 0 || name === CACHE_NAME) return null;
      return caches.delete(name);
    }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener('message', function (event) {
  var data = event && event.data;
  if (data && (data === 'SKIP_WAITING' || data.type === 'SKIP_WAITING')) {
    try { self.skipWaiting(); } catch (e) { }
  }
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  if (!request || request.method !== 'GET') return;
  if (request.headers && request.headers.get('range')) return;
  var url;
  try { url = new URL(request.url); } catch (e) { return; }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;
  if (url.origin !== self.location.origin) return; // cross-origin: resta alla rete
  var path = url.pathname;
  var nav = request.mode === 'navigate' || request.destination === 'document';
  if (nav) { event.respondWith(navNetworkFirst(request, event)); return; }
  if (RE_SHELL.test(path)) { event.respondWith(cacheFirstShell(request)); return; }
  event.respondWith(dataNetworkFirst(request, event));
});
