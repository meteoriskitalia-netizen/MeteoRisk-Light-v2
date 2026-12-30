/* nowcast-core.js — N1: porto JS di `sm20` (nowcast lato client, senza DOM).
 *
 * Modulo UMD: in un Web Worker classic si carica con importScripts() e si usa
 * `self.NowcastCore`; in Node `require('./nowcast-core.js')`.
 *
 * Algoritmo (stessi parametri di sm20, misurati in work_irene_why/REPORT_WHY):
 *   1. intensita' = sqrt(mm/h) (comprime il range, nessun valore inventato)
 *   2. piramide 2x, 4x con media pesata sulla maschera (>0.5 validi)
 *   3. Lucas-Kanade piramidale: livello 4x (sigma 4, 8 iter, passo max 2),
 *      livello 2x (sigma 3, 5 iter, passo max 1.5), upsample x2 del flusso
 *   4. 3 coppie consecutive, mediana per componente (dt reale normalizzato a
 *      300 s; coppie fuori banda 240-360 s scartate se i timestamp sono noti)
 *   5. cap 110 km/h: vettore AZZERATO (dense, come sm20)
 *   6. smoother del moto sigma 8 km sulla maschera di pioggia (pioggia =
 *      dominio & latest >= 0.05 mm/h): gaussiana normalizzata, box-blur a 3
 *      passate equivalente (O(1)/px) di default
 *   7. TRASPORTO (1.3.2.36, allineato al server nowcast_field.py):
 *      - UN solo warp CUBICO (Catmull-Rom) per lead sullo spostamento TOTALE
 *        (u * lead/5), non piu' lead/5 warp bilineari cumulativi (che
 *        diffondevano: blob +75% a +15, HF -30%, massa +66%);
 *      - mass cap della sola crescita (somma dopo <= somma osservato);
 *      - ripristino HF: unsharp deterministico sigma 4 px, livello 0.70,
 *        crescita 0.20/90min, lambda risolto in forma chiusa sul target di
 *        varianza alto-pass dell'osservato (stessi parametri del server);
 *      - il lead +5 e' l'osservato esatto (nessun warp, nessun HF).
 *   8. N2 opzionale: post-smoothing 3 km + guadagno 1.1
 *
 * Colore: palette A FASCE 0,3/0,5/1/2/5/10/20/50/100 mm/h; sotto 0,3
 * trasparente, alpha 70 in 0,3-0,5 (traccia leggera), 165 in 0,5-1, 235 da 1
 * (stessa _rgba del server, 1.3.2.37). HF neutro sulla massa (F1).
 *
 * Solo Float32Array/Uint8Array; nessuna dipendenza esterna.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.NowcastCore = factory();
})(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : this), function () {
  'use strict';

  var RAIN_MIN_MMH = 0.05;
  var SPEED_CAP_KMH = 110.0;
  var STEP_S = 300.0;      // passo nominale (5 min)
  var STEP_MIN = 5;
  var PIXEL_RAIN_MAX = 100.0;   // mm/h a R=255 (DPC_PRODUCTS.SRI srcMax=100)
  var FLOW_PAIRS = 3;
  var PAIR_MAX_CANDIDATES = 6;
  var PAIR_DT_BAND_S = [240.0, 360.0];
  var MOTION_REF_S = 300.0;
  var DEFAULT_LEADS = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60];
  // Palette A FASCE del nowcast (1.3.2.36, stessa PALETTE di nowcast_field.py):
  // nodi 0,5/1/2/5/10/20/50/100 mm/h; 0,5 e 2 sono gradazioni coerenti della
  // rampa DPC_SRI_STOPS (1 -> (0,85,136), 5 -> (0,163,224)).
  var PALETTE = [
    [0.3, [0, 40, 80]],
    [0.5, [0, 55, 100]],
    [1, [0, 85, 136]],
    [2, [0, 124, 180]],
    [5, [0, 163, 224]],
    [10, [136, 221, 238]],
    [20, [255, 238, 0]],
    [50, [255, 170, 0]],
    [100, [193, 0, 0]]
  ];
  // Alpha a fasce (stessa _rgba del server, 1.3.2.37): 0 sotto 0,3; 70
  // (27%) in 0,3-0,5 (traccia del ponte fra lobi); 165 in 0,5-1; 235 da 1.
  // Niente velo 0,15-0,3.
  var ALPHA_FLOOR_MMH = 0.3;
  var ALPHA_VEIL_MMH = 0.5;
  var ALPHA_VEIL_ALPHA = 70;
  var ALPHA_LOW_MMH = 1.0;
  var ALPHA_LOW_ALPHA = 165;
  var ALPHA_MAX = 235;
  // Ripristino HF (stessi parametri del server nowcast_field.py).
  var HF_RESTORE_SIGMA_PX = 4.0;
  var HF_RESTORE_LEVEL = 0.70;
  var HF_RESTORE_GROWTH_PER_90MIN = 0.20;

  var now = (typeof performance !== 'undefined' && performance && performance.now)
    ? function () { return performance.now(); }
    : function () { return Date.now(); };

  // ------------------------------------------------------------------
  // filtri: gaussiana esatta e box-blur a 3 passate (approssimazione O(1))
  // ------------------------------------------------------------------
  function gaussianFilter(src, h, w, sigma, truncate, mode) {
    var out = new Float32Array(h * w);
    if (!(sigma > 0.01)) { out.set(src); return out; }
    gaussianInto(src, out, new Float32Array(h * w), h, w, sigma, truncate, mode);
    return out;
  }

  function gaussianInto(src, out, tmp, h, w, sigma, truncate, mode) {
    if (!(sigma > 0.01)) { out.set(src); return; }
    var r = Math.floor(truncate * sigma + 0.5);
    var k = new Float32Array(2 * r + 1);
    var sum = 0, i;
    for (i = -r; i <= r; i++) { var v = Math.exp(-(i * i) / (2 * sigma * sigma)); k[i + r] = v; sum += v; }
    for (i = 0; i < k.length; i++) k[i] /= sum;
    var row, base, col, acc, t, t0, t1;
    for (row = 0; row < h; row++) {
      base = row * w;
      if (mode === 'nearest') {
        for (col = 0; col < w; col++) {
          acc = 0;
          for (t = -r; t <= r; t++) {
            var cc = col + t;
            if (cc < 0) cc = 0; else if (cc >= w) cc = w - 1;
            acc += src[base + cc] * k[t + r];
          }
          tmp[base + col] = acc;
        }
      } else {
        for (col = 0; col < w; col++) {
          acc = 0;
          t0 = Math.max(-r, -col); t1 = Math.min(r, w - 1 - col);
          for (t = t0; t <= t1; t++) acc += src[base + col + t] * k[t + r];
          tmp[base + col] = acc;
        }
      }
    }
    if (mode === 'nearest') {
      for (row = 0; row < h; row++) {
        base = row * w;
        for (col = 0; col < w; col++) {
          acc = 0;
          for (t = -r; t <= r; t++) {
            var rr = row + t;
            if (rr < 0) rr = 0; else if (rr >= h) rr = h - 1;
            acc += tmp[rr * w + col] * k[t + r];
          }
          out[base + col] = acc;
        }
      }
    } else {
      for (row = 0; row < h; row++) {
        base = row * w;
        t0 = Math.max(-r, -row); t1 = Math.min(r, h - 1 - row);
        for (col = 0; col < w; col++) {
          acc = 0;
          for (t = t0; t <= t1; t++) acc += tmp[(row + t) * w + col] * k[t + r];
          out[base + col] = acc;
        }
      }
    }
  }

  // 3 passate di box blur separabile: varianza 3*(wb^2-1)/12 ~ sigma^2.
  function boxBlurInto(src, out, tmp, h, w, sigma, mode) {
    if (!(sigma > 0.01)) { out.set(src); return; }
    var wb = Math.round(Math.sqrt(4 * sigma * sigma + 1));
    if (wb % 2 === 0) wb += 1;
    if (wb < 1) wb = 1;
    var r = (wb - 1) >> 1;
    if (r === 0) { out.set(src); return; }
    var inv = 1 / wb;
    var inA = src;
    var row, base, col, sum, t, tmax, ca, cr, ra, rr, ba, br;
    for (var pass = 0; pass < 3; pass++) {
      for (row = 0; row < h; row++) {
        base = row * w;
        sum = 0;
        if (mode === 'nearest') {
          for (t = -r; t <= r; t++) { var c0 = t < 0 ? 0 : (t >= w ? w - 1 : t); sum += inA[base + c0]; }
          for (col = 0; col < w; col++) {
            tmp[base + col] = sum * inv;
            ca = col + r + 1; if (ca >= w) ca = w - 1;
            cr = col - r; if (cr < 0) cr = 0;
            sum += inA[base + ca] - inA[base + cr];
          }
        } else {
          tmax = Math.min(r, w - 1);
          for (t = 0; t <= tmax; t++) sum += inA[base + t];
          for (col = 0; col < w; col++) {
            tmp[base + col] = sum * inv;
            ca = col + r + 1; cr = col - r;
            if (ca < w) sum += inA[base + ca];
            if (cr >= 0) sum -= inA[base + cr];
          }
        }
      }
      var cs = new Float64Array(w); // accumulatore in doppia precisione: con Float32 la
      // cancellazione nelle code (den ~1e-6) introduceva errori ~1e-7 (10% del rapporto su/den)
      if (mode === 'nearest') {
        for (t = -r; t <= r; t++) {
          rr = t < 0 ? 0 : (t >= h ? h - 1 : t);
          var b0 = rr * w;
          for (col = 0; col < w; col++) cs[col] += tmp[b0 + col];
        }
        for (row = 0; row < h; row++) {
          base = row * w;
          for (col = 0; col < w; col++) out[base + col] = cs[col] * inv;
          ra = row + r + 1; if (ra >= h) ra = h - 1;
          rr = row - r; if (rr < 0) rr = 0;
          ba = ra * w; br = rr * w;
          for (col = 0; col < w; col++) cs[col] += tmp[ba + col] - tmp[br + col];
        }
      } else {
        tmax = Math.min(r, h - 1);
        for (t = 0; t <= tmax; t++) {
          var b1 = t * w;
          for (col = 0; col < w; col++) cs[col] += tmp[b1 + col];
        }
        for (row = 0; row < h; row++) {
          base = row * w;
          for (col = 0; col < w; col++) out[base + col] = cs[col] * inv;
          ra = row + r + 1; rr = row - r;
          ba = ra * w; br = rr * w;
          if (ra < h && rr >= 0) { for (col = 0; col < w; col++) cs[col] += tmp[ba + col] - tmp[br + col]; }
          else if (ra < h) { for (col = 0; col < w; col++) cs[col] += tmp[ba + col]; }
          else if (rr >= 0) { for (col = 0; col < w; col++) cs[col] -= tmp[br + col]; }
        }
      }
      inA = out;
    }
  }

  function blurInto(src, out, tmp, h, w, sigma, truncate, mode, method) {
    if (method === 'gauss') gaussianInto(src, out, tmp, h, w, sigma, truncate, mode);
    else boxBlurInto(src, out, tmp, h, w, sigma, mode);
  }

  // ------------------------------------------------------------------
  // griglia: decodifica, down/up-sampling, crop
  // ------------------------------------------------------------------
  // RGBA (Uint8ClampedArray/Uint8Array, riga-major) -> mm/h + valid.
  // R = mm/h * 255 / 100 (DPC_SRI_STOPS srcMin=0, srcMax=100);
  // alpha 0 = fuori copertura. NON si applica DPC_TRANSPARENT_R (R<25).
  function decodeRGBA(rgba, w, h) {
    var n = w * h;
    var field = new Float32Array(n);
    var valid = new Uint8Array(n);
    var scale = PIXEL_RAIN_MAX / 255.0;
    for (var i = 0; i < n; i++) {
      var a = rgba[i * 4 + 3];
      if (a > 0) {
        valid[i] = 1;
        field[i] = rgba[i * 4] * scale;
      }
    }
    return { field: field, valid: valid, w: w, h: h };
  }

  // Riduzione 2x (media sui validi; valido se >50% dei 4 sottopixel e' valido).
  function downsample2(field, validU8, h, w) {
    var H = Math.floor(h / 2), W = Math.floor(w / 2);
    var out = new Float32Array(H * W);
    var mout = new Uint8Array(H * W);
    for (var r = 0; r < H; r++) {
      var r0 = 2 * r, r1 = r0 + 1;
      for (var c = 0; c < W; c++) {
        var c0 = 2 * c, c1 = c0 + 1;
        var num = 0, den = 0;
        var i00 = r0 * w + c0, i01 = r0 * w + c1, i10 = r1 * w + c0, i11 = r1 * w + c1;
        if (validU8[i00]) { num += field[i00]; den += 1; }
        if (validU8[i01]) { num += field[i01]; den += 1; }
        if (validU8[i10]) { num += field[i10]; den += 1; }
        if (validU8[i11]) { num += field[i11]; den += 1; }
        out[r * W + c] = den > 0 ? num / den : 0;
        mout[r * W + c] = den > 0.5 ? 1 : 0;
      }
    }
    return { field: out, valid: mout, h: H, w: W };
  }

  // Ricampionamento bilineare su griglia dst (centri pixel allineati ai bordi).
  // valid dst se la somma dei pesi dei 4 vicini validi > 0.5.
  function resampleBilinear(field, valid, sh, sw, dh, dw) {
    var out = new Float32Array(dh * dw);
    var mout = new Uint8Array(dh * dw);
    var sx = sw / dw, sy = sh / dh;
    for (var r = 0; r < dh; r++) {
      var yf = (r + 0.5) * sy - 0.5;
      if (yf < 0) yf = 0; else if (yf > sh - 1) yf = sh - 1;
      var r0 = Math.floor(yf), fr = yf - r0;
      var r1 = r0 < sh - 1 ? r0 + 1 : r0;
      for (var c = 0; c < dw; c++) {
        var xf = (c + 0.5) * sx - 0.5;
        if (xf < 0) xf = 0; else if (xf > sw - 1) xf = sw - 1;
        var c0 = Math.floor(xf), fc = xf - c0;
        var c1 = c0 < sw - 1 ? c0 + 1 : c0;
        var i00 = r0 * sw + c0, i01 = r0 * sw + c1, i10 = r1 * sw + c0, i11 = r1 * sw + c1;
        var w00 = (1 - fr) * (1 - fc), w01 = (1 - fr) * fc, w10 = fr * (1 - fc), w11 = fr * fc;
        var num = 0, den = 0;
        if (valid[i00]) { num += w00 * field[i00]; den += w00; }
        if (valid[i01]) { num += w01 * field[i01]; den += w01; }
        if (valid[i10]) { num += w10 * field[i10]; den += w10; }
        if (valid[i11]) { num += w11 * field[i11]; den += w11; }
        var o = r * dw + c;
        if (den > 0.5) { out[o] = num / den; mout[o] = 1; }
      }
    }
    return { field: out, valid: mout, h: dh, w: dw };
  }

  // Bounding box dei pixel validi (per ritagliare il mosaico alla copertura).
  function validBBox(valid, h, w) {
    var r0 = h, r1 = -1, c0 = w, c1 = -1;
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        if (valid[base + c]) {
          if (r < r0) r0 = r;
          if (r > r1) r1 = r;
          if (c < c0) c0 = c;
          if (c > c1) c1 = c;
        }
      }
    }
    if (r1 < 0) return null;
    return { r0: r0, c0: c0, r1: r1, c1: c1, h: r1 - r0 + 1, w: c1 - c0 + 1 };
  }

  function cropGrid(field, valid, h, w, r0, c0, ch, cw) {
    var out = new Float32Array(ch * cw);
    var mout = new Uint8Array(ch * cw);
    for (var r = 0; r < ch; r++) {
      var rs = (r0 + r) * w + c0;
      out.set(field.subarray(rs, rs + cw), r * cw);
      mout.set(valid.subarray(rs, rs + cw), r * cw);
    }
    return { field: out, valid: mout, h: ch, w: cw, r0: r0, c0: c0 };
  }

  // ------------------------------------------------------------------
  // flusso ottico (Lucas-Kanade piramidale)
  // ------------------------------------------------------------------
  function gradient(a, h, w) {
    var gx = new Float32Array(h * w), gy = new Float32Array(h * w);
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        var i = base + c;
        if (w === 1) gx[i] = 0;
        else if (c === 0) gx[i] = a[i + 1] - a[i];
        else if (c === w - 1) gx[i] = a[i] - a[i - 1];
        else gx[i] = 0.5 * (a[i + 1] - a[i - 1]);
        if (h === 1) gy[i] = 0;
        else if (r === 0) gy[i] = a[i + w] - a[i];
        else if (r === h - 1) gy[i] = a[i] - a[i - w];
        else gy[i] = 0.5 * (a[i + w] - a[i - w]);
      }
    }
    return { gx: gx, gy: gy };
  }

  function warpBilinear(src, h, w, u, v, out) {
    var h1 = h - 1, w1 = w - 1;
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        var i = base + c;
        var rr = r + v[i], cc = c + u[i];
        if (rr < 0 || rr > h1 || cc < 0 || cc > w1) { out[i] = 0; continue; }
        var r0 = Math.floor(rr), c0 = Math.floor(cc);
        var fr = rr - r0, fc = cc - c0;
        var r1 = r0 < h1 ? r0 + 1 : r0, c1 = c0 < w1 ? c0 + 1 : c0;
        var a = src[r0 * w + c0], b = src[r0 * w + c1];
        var d = src[r1 * w + c0], e = src[r1 * w + c1];
        out[i] = (1 - fr) * ((1 - fc) * a + fc * b) + fr * ((1 - fc) * d + fc * e);
      }
    }
  }

  function warpMaskBilinear(srcU8, h, w, u, v, out) {
    var h1 = h - 1, w1 = w - 1;
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        var i = base + c;
        var rr = r + v[i], cc = c + u[i];
        if (rr < 0 || rr > h1 || cc < 0 || cc > w1) { out[i] = 0; continue; }
        var r0 = Math.floor(rr), c0 = Math.floor(cc);
        var fr = rr - r0, fc = cc - c0;
        var r1 = r0 < h1 ? r0 + 1 : r0, c1 = c0 < w1 ? c0 + 1 : c0;
        var a = srcU8[r0 * w + c0], b = srcU8[r0 * w + c1];
        var d = srcU8[r1 * w + c0], e = srcU8[r1 * w + c1];
        out[i] = (1 - fr) * ((1 - fc) * a + fc * b) + fr * ((1 - fc) * d + fc * e);
      }
    }
  }

  function lkLevel(i0, i1, validU8, u, v, h, w, sigma, iters, maxInc, method) {
    var n = h * w;
    var g = gradient(i0, h, w);
    var gx = g.gx, gy = g.gy;
    var vf = new Float32Array(n);
    for (var i = 0; i < n; i++) vf[i] = validU8[i] ? 1 : 0;
    var i1w = new Float32Array(n), vw = new Float32Array(n), it = new Float32Array(n);
    var gxx = new Float32Array(n), gyy = new Float32Array(n), gxy = new Float32Array(n);
    var gxt = new Float32Array(n), gyt = new Float32Array(n);
    var tmp = new Float32Array(n), tr = new Float32Array(n), tc = new Float32Array(n);
    var ok = new Uint8Array(n);
    for (var iter = 0; iter < iters; iter++) {
      warpBilinear(i1, h, w, u, v, i1w);
      warpMaskBilinear(vf, h, w, u, v, vw);
      for (i = 0; i < n; i++) {
        var o = (validU8[i] && vw[i] > 0.99) ? 1 : 0;
        ok[i] = o;
        it[i] = o ? (i1w[i] - i0[i]) : 0;
        gxx[i] = o ? gx[i] * gx[i] : 0;
        gyy[i] = o ? gy[i] * gy[i] : 0;
        gxy[i] = o ? gx[i] * gy[i] : 0;
        gxt[i] = o ? gx[i] * it[i] : 0;
        gyt[i] = o ? gy[i] * it[i] : 0;
      }
      blurInto(gxx, tr, tc, h, w, sigma, 3.0, 'nearest', method); gxx.set(tr);
      blurInto(gyy, tr, tc, h, w, sigma, 3.0, 'nearest', method); gyy.set(tr);
      blurInto(gxy, tr, tc, h, w, sigma, 3.0, 'nearest', method); gxy.set(tr);
      blurInto(gxt, tr, tc, h, w, sigma, 3.0, 'nearest', method); gxt.set(tr);
      blurInto(gyt, tr, tc, h, w, sigma, 3.0, 'nearest', method); gyt.set(tr);
      for (i = 0; i < n; i++) {
        var a = gxx[i], b = gyy[i], c = gxy[i];
        var det = a * b - c * c;
        if (det > 1e-6) {
          var du = -(b * gxt[i] - c * gyt[i]) / det;
          var dv = -(a * gyt[i] - c * gxt[i]) / det;
          if (du > maxInc) du = maxInc; else if (du < -maxInc) du = -maxInc;
          if (dv > maxInc) dv = maxInc; else if (dv < -maxInc) dv = -maxInc;
          u[i] += du; v[i] += dv;
        }
      }
    }
  }

  function upsampleFlow(uC, vC, ch, cw, fh, fw) {
    var u = new Float32Array(fh * fw), v = new Float32Array(fh * fw);
    var sy = (ch - 1) / (fh - 1), sx = (cw - 1) / (fw - 1);
    var ky = fh / ch, kx = fw / cw;
    var cw1 = cw - 1, ch1 = ch - 1;
    for (var r = 0; r < fh; r++) {
      var rr = r * sy;
      var r0 = Math.floor(rr); if (r0 > ch1) r0 = ch1; var r1 = r0 < ch1 ? r0 + 1 : r0;
      var fr = rr - r0;
      for (var c = 0; c < fw; c++) {
        var cc = c * sx;
        var c0 = Math.floor(cc); if (c0 > cw1) c0 = cw1; var c1 = c0 < cw1 ? c0 + 1 : c0;
        var fc = cc - c0;
        var i00 = r0 * cw + c0, i01 = r0 * cw + c1, i10 = r1 * cw + c0, i11 = r1 * cw + c1;
        var w00 = (1 - fr) * (1 - fc), w01 = (1 - fr) * fc, w10 = fr * (1 - fc), w11 = fr * fc;
        u[r * fw + c] = (w00 * uC[i00] + w01 * uC[i01] + w10 * uC[i10] + w11 * uC[i11]) * kx;
        v[r * fw + c] = (w00 * vC[i00] + w01 * vC[i01] + w10 * vC[i10] + w11 * vC[i11]) * ky;
      }
    }
    return { u: u, v: v };
  }

  // Flusso denso (u,v in pixel/step) tra due frame mm/h.
  // opts: itersQ (8), itersH (5), flowSmoothSigma (2.0 px; nowcastN1 lo
  // converte in max(0.5, 2.0/pixelKm)), blurMethod ('box'|'gauss').
  function estimateFlow(prev, curr, validU8, h, w, opts) {
    opts = opts || {};
    var p = { down: 0, lkQ: 0, up1: 0, lkH: 0, up2: 0, final: 0 };
    var n = h * w;
    var t0 = now();
    var i0 = new Float32Array(n), i1 = new Float32Array(n);
    for (var i = 0; i < n; i++) {
      i0[i] = Math.sqrt(prev[i] > 0 ? prev[i] : 0);
      i1[i] = Math.sqrt(curr[i] > 0 ? curr[i] : 0);
    }
    var half0 = downsample2(i0, validU8, h, w), half1 = downsample2(i1, validU8, h, w);
    var hm = new Uint8Array(half0.valid.length);
    for (i = 0; i < hm.length; i++) hm[i] = half0.valid[i] & half1.valid[i];
    var q0 = downsample2(half0.field, hm, half0.h, half0.w);
    var q1 = downsample2(half1.field, hm, half0.h, half0.w);
    var qm = new Uint8Array(q0.valid.length);
    for (i = 0; i < qm.length; i++) qm[i] = q0.valid[i] & q1.valid[i];
    p.down = now() - t0;
    var method = opts.blurMethod || 'box';
    var u = new Float32Array(q0.h * q0.w), v = new Float32Array(q0.h * q0.w);
    t0 = now();
    lkLevel(q0.field, q1.field, qm, u, v, q0.h, q0.w, 4.0, opts.itersQ === undefined ? 8 : opts.itersQ, 2.0, method);
    p.lkQ = now() - t0;
    t0 = now();
    var up = upsampleFlow(u, v, q0.h, q0.w, half0.h, half0.w);
    u = up.u; v = up.v;
    p.up1 = now() - t0;
    t0 = now();
    lkLevel(half0.field, half1.field, hm, u, v, half0.h, half0.w, 3.0, opts.itersH === undefined ? 5 : opts.itersH, 1.5, method);
    p.lkH = now() - t0;
    t0 = now();
    up = upsampleFlow(u, v, half0.h, half0.w, h, w);
    u = up.u; v = up.v;
    p.up2 = now() - t0;
    t0 = now();
    var smoothSigma = opts.flowSmoothSigma === undefined ? 2.0 : opts.flowSmoothSigma;
    var us = u, vs = v;
    if (smoothSigma > 0.01) {
      us = gaussianFilter(u, h, w, smoothSigma, 3.0, 'nearest');
      vs = gaussianFilter(v, h, w, smoothSigma, 3.0, 'nearest');
    }
    for (i = 0; i < n; i++) if (!validU8[i]) { us[i] = 0; vs[i] = 0; }
    p.final = now() - t0;
    return { u: us, v: vs, profile: p };
  }

  function median3(a, b, c) {
    return a < b ? (b < c ? b : (a < c ? c : a)) : (a < c ? a : (b < c ? c : b));
  }

  function medianArrays(arrays, n) {
    var len = arrays.length;
    var out = new Float32Array(n);
    var i;
    if (len === 1) { out.set(arrays[0]); return out; }
    if (len === 2) {
      var a0 = arrays[0], a1 = arrays[1];
      for (i = 0; i < n; i++) out[i] = 0.5 * (a0[i] + a1[i]);
      return out;
    }
    var x = arrays[0], y = arrays[1], z = arrays[2];
    for (i = 0; i < n; i++) out[i] = median3(x[i], y[i], z[i]);
    return out;
  }

  // Moto (u,v) normalizzato a 300 s dalle ultime `pairs` coppie valide.
  // validMasks: un Uint8Array comune oppure un array per frame.
  // opts.timestamps (ms) opzionale: dt reale, coppie fuori banda scartate,
  // scansione fino a maxCandidates (6) coppie. Senza timestamp: passo 300 s.
  function estimateMotion(frames, validMasks, h, w, opts) {
    opts = opts || {};
    var n = h * w;
    var nf = frames.length;
    if (nf < 2) return null;
    var perFrame = Array.isArray(validMasks) || (validMasks && validMasks.length === nf && validMasks[0] && validMasks[0].length === n);
    var want = Math.min(opts.pairs === undefined ? FLOW_PAIRS : opts.pairs, nf - 1);
    var maxCand = Math.min(opts.maxCandidates === undefined ? PAIR_MAX_CANDIDATES : opts.maxCandidates, nf - 1);
    var ts = opts.timestamps || null;
    var band = opts.pairDtBandS || PAIR_DT_BAND_S;
    var refS = opts.refS === undefined ? MOTION_REF_S : opts.refS;
    var us = [], vs = [], used = 0, discarded = 0;
    var tex = new Uint8Array(n);
    for (var k = 1; k <= maxCand && used < want; k++) {
      var prev = frames[nf - 1 - k], curr = frames[nf - k];
      var dt = 300.0;
      if (ts) {
        dt = (ts[nf - k] - ts[nf - 1 - k]) / 1000.0;
        if (dt < band[0] || dt > band[1]) { discarded++; continue; }
      }
      var vp = perFrame ? validMasks[nf - 1 - k] : validMasks;
      var vc = perFrame ? validMasks[nf - k] : validMasks;
      var cnt = 0;
      for (var i = 0; i < n; i++) {
        var t = (vp[i] && vc[i] && (prev[i] > 0.02 || curr[i] > 0.02)) ? 1 : 0;
        tex[i] = t; cnt += t;
      }
      if (cnt < 50) { discarded++; continue; }
      var fl = estimateFlow(prev, curr, tex, h, w, opts);
      var scale = refS / dt;
      if (scale !== 1.0) {
        for (i = 0; i < n; i++) { fl.u[i] *= scale; fl.v[i] *= scale; }
      }
      us.push(fl.u); vs.push(fl.v);
      used++;
    }
    if (!used) return null;
    return { u: medianArrays(us, n), v: medianArrays(vs, n), pairs: used, discarded: discarded };
  }

  // Cap 110 km/h: vettore AZZERATO (dense/sm20). Ritorna il conteggio azzerati.
  function capSpeed(u, v, pixelKm, stepS, capKmh) {
    if (capKmh === undefined) capKmh = SPEED_CAP_KMH;
    if (stepS === undefined) stepS = STEP_S;
    var nZero = 0;
    for (var i = 0; i < u.length; i++) {
      var speed = Math.sqrt(u[i] * u[i] + v[i] * v[i]) * pixelKm * 3600 / stepS;
      if (speed > capKmh) { u[i] = 0; v[i] = 0; nZero++; }
    }
    return nZero;
  }

  function medianOfArray(arr) {
    if (!arr.length) return 0;
    arr.sort(function (a, b) { return a - b; });
    var m = arr.length >> 1;
    return (arr.length & 1) ? arr[m] : 0.5 * (arr[m - 1] + arr[m]);
  }

  // Smoother del moto normalizzato sulla maschera di pioggia (sm20: sigma
  // 8 km -> 8/pixelKm px). Fuori dalla maschera: mediana del moto sulla
  // maschera (nessun buco, nessuno zero inventato).
  function smoothLevel(u, v, maskU8, sigma, h, w, method) {
    method = method || 'box';
    var n = h * w;
    var wf = new Float32Array(n), uw = new Float32Array(n), vw = new Float32Array(n);
    for (var i = 0; i < n; i++) { var m = maskU8[i] ? 1 : 0; wf[i] = m; uw[i] = u[i] * m; vw[i] = v[i] * m; }
    var tmp = new Float32Array(n), den = new Float32Array(n), su = new Float32Array(n), sv = new Float32Array(n);
    blurInto(wf, den, tmp, h, w, sigma, 4.0, 'constant', method);
    blurInto(uw, su, tmp, h, w, sigma, 4.0, 'constant', method);
    blurInto(vw, sv, tmp, h, w, sigma, 4.0, 'constant', method);
    var valsU = [], valsV = [];
    var outU = new Float32Array(n), outV = new Float32Array(n);
    for (i = 0; i < n; i++) {
      if (den[i] > 1e-6) { outU[i] = su[i] / den[i]; outV[i] = sv[i] / den[i]; }
      else { outU[i] = NaN; outV[i] = NaN; }
      if (maskU8[i] && Number.isFinite(outU[i])) { valsU.push(outU[i]); valsV.push(outV[i]); }
    }
    var fu = medianOfArray(valsU), fv = medianOfArray(valsV);
    for (i = 0; i < n; i++) {
      if (!Number.isFinite(outU[i])) { outU[i] = fu; outV[i] = fv; }
    }
    return { u: outU, v: outV };
  }

  // Un passo semi-Lagrangiano: out[r,c] = field[r - v, c - u] (bilineare),
  // 0 fuori dominio o fuori griglia.
  function semiLagrangian(field, u, v, domainU8, h, w) {
    var out = new Float32Array(h * w);
    var h1 = h - 1, w1 = w - 1;
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        var i = base + c;
        if (!domainU8[i]) { out[i] = 0; continue; }
        var rr = r - v[i], cc = c - u[i];
        if (rr < 0 || rr > h1 || cc < 0 || cc > w1) { out[i] = 0; continue; }
        var r0 = Math.floor(rr), c0 = Math.floor(cc);
        var fr = rr - r0, fc = cc - c0;
        var r1 = r0 < h1 ? r0 + 1 : r0, c1 = c0 < w1 ? c0 + 1 : c0;
        var a = field[r0 * w + c0], b = field[r0 * w + c1];
        var d = field[r1 * w + c0], e = field[r1 * w + c1];
        out[i] = (1 - fr) * ((1 - fc) * a + fc * b) + fr * ((1 - fc) * d + fc * e);
      }
    }
    return out;
  }

  function advectLeads(latest, domainU8, u, v, h, w, leads, opts) {
    opts = opts || {};
    var out = {};
    var leadSet = {};
    var maxLead = 0;
    for (var li = 0; li < leads.length; li++) {
      var L = leads[li] | 0;
      if (L > 0 && L % STEP_MIN === 0) { leadSet[L] = true; if (L > maxLead) maxLead = L; }
    }
    var cur = new Float32Array(h * w);
    for (var i = 0; i < cur.length; i++) cur[i] = domainU8[i] ? latest[i] : 0;
    if (leadSet[0]) out[0] = cur;
    var maxStep = Math.round(maxLead / STEP_MIN);
    for (var s = 1; s <= maxStep; s++) {
      cur = semiLagrangian(cur, u, v, domainU8, h, w);
      if (opts.onStep) opts.onStep(s, cur);
      var lead = s * STEP_MIN;
      if (leadSet[lead]) out[lead] = cur;
    }
    return out;
  }

  // ------------------------------------------------------------------
  // 1.3.2.36 - trasporto a WARP UNICO CUBICO + mass cap + ripristino HF
  // (stessi parametri del server nowcast_field.py: transport_mode single,
  // order 3, hf sigma 4 px, level 0.70, growth 0.20/90min, primo lead
  // osservato). Sostituisce i lead/5 warp bilineari cumulativi.
  // ------------------------------------------------------------------
  // Catmull-Rom (Keys a=-0.5): peso del tap a distanza |t| in [0, 2].
  function cubicWeight(t) {
    t = t < 0 ? -t : t;
    if (t <= 1) return (1.5 * t - 2.5) * t * t + 1;
    if (t < 2) return ((-0.5 * t + 2.5) * t - 4) * t + 2;
    return 0;
  }

  // Un warp cubico: out[r,c] = src(r - v[r,c], c - u[r,c]) se dentro griglia
  // e dominio, altrimenti 0; valori negativi (lobi del cubico) -> 0.
  function warpCubic(src, u, v, domainU8, h, w) {
    var out = new Float32Array(h * w);
    var h1 = h - 1, w1 = w - 1;
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        var i = base + c;
        if (!domainU8[i]) continue;
        var rr = r - v[i], cc = c - u[i];
        if (rr < 0 || rr > h1 || cc < 0 || cc > w1) continue;
        var r0 = Math.floor(rr), c0 = Math.floor(cc);
        var fr = rr - r0, fc = cc - c0;
        var wr0 = cubicWeight(fr + 1), wr1 = cubicWeight(fr);
        var wr2 = cubicWeight(1 - fr), wr3 = cubicWeight(2 - fr);
        var wc0 = cubicWeight(fc + 1), wc1 = cubicWeight(fc);
        var wc2 = cubicWeight(1 - fc), wc3 = cubicWeight(2 - fc);
        var acc = 0;
        for (var dr = -1; dr <= 2; dr++) {
          var rr2 = r0 + dr;
          if (rr2 < 0 || rr2 > h1) continue;
          var rb = rr2 * w;
          var rw = dr === -1 ? wr0 : (dr === 0 ? wr1 : (dr === 1 ? wr2 : wr3));
          var line = 0;
          if (c0 - 1 >= 0 && c0 - 1 <= w1) line += wc0 * src[rb + c0 - 1];
          if (c0 >= 0 && c0 <= w1) line += wc1 * src[rb + c0];
          if (c0 + 1 >= 0 && c0 + 1 <= w1) line += wc2 * src[rb + c0 + 1];
          if (c0 + 2 >= 0 && c0 + 2 <= w1) line += wc3 * src[rb + c0 + 2];
          acc += rw * line;
        }
        out[i] = acc > 0 ? acc : 0;
      }
    }
    return out;
  }

  // Bounding box (inclusivo) dei valori > 0; null se il campo e' tutto nullo.
  function nonzeroBBox(field, h, w) {
    var r0 = h, r1 = -1, c0 = w, c1 = -1;
    for (var r = 0; r < h; r++) {
      var base = r * w;
      for (var c = 0; c < w; c++) {
        if (field[base + c] > 0) {
          if (r < r0) r0 = r;
          if (r > r1) r1 = r;
          if (c < c0) c0 = c;
          if (c > c1) c1 = c;
        }
      }
    }
    if (r1 < 0) return null;
    return { r0: r0, c0: c0, r1: r1, c1: c1 };
  }

  function gaussianKernel(sigma, truncate) {
    var r = Math.floor(truncate * sigma + 0.5);
    var k = new Float32Array(2 * r + 1);
    var sum = 0, i;
    for (i = -r; i <= r; i++) { var v = Math.exp(-(i * i) / (2 * sigma * sigma)); k[i + r] = v; sum += v; }
    for (i = 0; i < k.length; i++) k[i] /= sum;
    return { r: r, k: k };
  }

  // G(src) separabile con zero fuori griglia, calcolata solo sul bbox dei
  // valori non nulli espanso del raggio del kernel (fuori e' 0 per costruzione).
  function gaussianBlurZero(src, h, w, sigma, truncate, bbox) {
    var out = new Float32Array(h * w);
    if (!bbox) return out;
    var g = gaussianKernel(sigma, truncate === undefined ? 3.0 : truncate);
    var r = g.r, k = g.k;
    var r0 = Math.max(0, bbox.r0 - r), r1 = Math.min(h - 1, bbox.r1 + r);
    var c0 = Math.max(0, bbox.c0 - r), c1 = Math.min(w - 1, bbox.c1 + r);
    var rows = r1 - r0 + 1, cols = c1 - c0 + 1;
    var tmp = new Float32Array(rows * cols);
    var rr, cc, t, acc, lo, hi;
    for (rr = r0; rr <= r1; rr++) {
      var sb = rr * w, tb = (rr - r0) * cols;
      for (cc = c0; cc <= c1; cc++) {
        acc = 0;
        lo = Math.max(-r, -cc); hi = Math.min(r, w - 1 - cc);
        for (t = lo; t <= hi; t++) acc += src[sb + cc + t] * k[t + r];
        tmp[tb + cc - c0] = acc;
      }
    }
    for (rr = r0; rr <= r1; rr++) {
      var ob = rr * w;
      var vlo = Math.max(-r, r0 - rr), vhi = Math.min(r, r1 - rr);
      for (cc = c0; cc <= c1; cc++) {
        acc = 0;
        var ci = cc - c0;
        for (t = vlo; t <= vhi; t++) acc += tmp[(rr + t - r0) * cols + ci] * k[t + r];
        out[ob + cc] = acc;
      }
    }
    return out;
  }

  // Erosione 4-vicini (bordo = 0), come scipy.ndimage.binary_erosion default.
  function erodeMask(maskU8, h, w, iters) {
    var n = h * w;
    var cur = new Uint8Array(n);
    cur.set(maskU8);
    var nxt = new Uint8Array(n);
    for (var it = 0; it < iters; it++) {
      for (var r = 0; r < h; r++) {
        var base = r * w;
        for (var c = 0; c < w; c++) {
          var i = base + c;
          if (!cur[i]) { nxt[i] = 0; continue; }
          var ok = r > 0 && cur[i - w] && r < h - 1 && cur[i + w] &&
                   c > 0 && cur[i - 1] && c < w - 1 && cur[i + 1];
          nxt[i] = ok ? 1 : 0;
        }
      }
      var sw = cur; cur = nxt; nxt = sw;
    }
    return cur;
  }

  // Varianza alto-pass (sigma) sul nucleo dell'eco (erosione 2 px di
  // dominio & field > RAIN_MIN; fallback senza erosione). Come hf_stats().
  function hfStats(field, domainU8, h, w, sigma) {
    var n = h * w;
    var rain = new Uint8Array(n);
    var cnt = 0, i;
    for (i = 0; i < n; i++) {
      var d = (domainU8[i] && field[i] > RAIN_MIN_MMH) ? 1 : 0;
      rain[i] = d; cnt += d;
    }
    if (cnt < 100) return null;
    var core = erodeMask(rain, h, w, 2);
    var cn = 0;
    for (i = 0; i < n; i++) cn += core[i];
    if (cn < 100) { core = rain; cn = cnt; }
    var bbox = nonzeroBBox(field, h, w);
    if (!bbox) return null;
    var blur = gaussianBlurZero(field, h, w, sigma, 3.0, bbox);
    var s = 0, s2 = 0;
    for (i = 0; i < n; i++) {
      if (!core[i]) continue;
      var hp = field[i] - blur[i];
      s += hp; s2 += hp * hp;
    }
    var mean = s / cn;
    var varr = s2 / cn - mean * mean;
    return varr > 0 ? varr : 0;
  }

  // Unsharp deterministico al target di varianza HF dell'analisi (restore_hf
  // del server). lambda risolto in forma chiusa: con hp = a - G(a) e
  // hpg = hp - G(hp), la varianza su core di a + lam*hp e' un quadratico in
  // lam -> nessuna ricerca binaria (stesso risultato, 2 blur invece di 14).
  function restoreHf(a, refVar, leadMin, domainU8, h, w, opts) {
    opts = opts || {};
    var sigma = opts.hfSigmaPx === undefined ? HF_RESTORE_SIGMA_PX : opts.hfSigmaPx;
    var level = opts.hfLevel === undefined ? HF_RESTORE_LEVEL : opts.hfLevel;
    var growth = opts.hfGrowth === undefined ? HF_RESTORE_GROWTH_PER_90MIN : opts.hfGrowth;
    var n = h * w;
    var info = { applied: false, null_reason: null, lambda: 0, hf_before: null, hf_after: null };
    if (!(refVar > 0) || !(sigma > 0.01)) {
      info.null_reason = 'hf_reference_unavailable';
      return { field: a, info: info };
    }
    var target = refVar * level * (1 + growth * leadMin / 90.0);
    var bbox = nonzeroBBox(a, h, w);
    if (!bbox) { info.null_reason = 'rain_core_too_small'; return { field: a, info: info }; }
    var ga = gaussianBlurZero(a, h, w, sigma, 3.0, bbox);
    var hp = new Float32Array(n);
    var i;
    for (i = 0; i < n; i++) hp[i] = domainU8[i] ? (a[i] - ga[i]) : 0;
    var ghp = gaussianBlurZero(hp, h, w, sigma, 3.0, nonzeroBBox(hp, h, w));
    var hpg = new Float32Array(n);
    for (i = 0; i < n; i++) hpg[i] = hp[i] - ghp[i];
    var rain = new Uint8Array(n);
    var cnt = 0;
    for (i = 0; i < n; i++) {
      var d = (domainU8[i] && a[i] > RAIN_MIN_MMH) ? 1 : 0;
      rain[i] = d; cnt += d;
    }
    var core = erodeMask(rain, h, w, 2);
    var cn = 0;
    for (i = 0; i < n; i++) cn += core[i];
    if (cn < 100) { core = rain; cn = cnt; }
    if (cn < 100) { info.null_reason = 'rain_core_too_small'; return { field: a, info: info }; }
    var m1 = 0, m2 = 0, s1 = 0, s12 = 0, s2 = 0;
    for (i = 0; i < n; i++) {
      if (!core[i]) continue;
      var h1 = hp[i], h2 = hpg[i];
      m1 += h1; m2 += h2; s1 += h1 * h1; s12 += h1 * h2; s2 += h2 * h2;
    }
    m1 /= cn; m2 /= cn; s1 /= cn; s12 /= cn; s2 /= cn;
    var var0 = s1 - m1 * m1;
    info.hf_before = var0;
    if (var0 >= target) {
      info.null_reason = 'already_above_target';
      info.hf_after = var0;
      return { field: a, info: info };
    }
    var A = s2 - m2 * m2;
    var B = 2 * (s12 - m1 * m2);
    var C = var0 - target;
    var lam;
    if (A > 1e-12) {
      var disc = B * B - 4 * A * C;
      if (disc < 0) disc = 0;
      lam = (-B + Math.sqrt(disc)) / (2 * A);
    } else if (B > 1e-12) {
      lam = -C / B;
    } else {
      lam = 8;
    }
    if (!(lam > 0)) lam = 0;
    if (lam > 8) lam = 8;
    var out = new Float32Array(n);
    var preMass = 0, postMass = 0;
    for (i = 0; i < n; i++) {
      if (!domainU8[i]) { out[i] = 0; continue; }
      var v = a[i] + lam * hp[i];
      out[i] = v > 0 ? v : 0;
      preMass += a[i];
      postMass += out[i];
    }
    // F1 (1.3.2.37): HF neutro sulla massa (come restore_hf del server).
    var massScale = 1.0;
    if (preMass > 0 && postMass > 0 && postMass !== preMass) {
      massScale = preMass / postMass;
      for (i = 0; i < n; i++) out[i] *= massScale;
    }
    info.applied = true;
    info.lambda = lam;
    info.hf_after = var0 + B * lam + A * lam * lam;
    info.mass_before = preMass;
    info.mass_after = preMass;
    info.mass_scale = massScale;
    return { field: out, info: info };
  }

  // Lead a spostamento COMPOSTO: un warp cubico per lead su (u,v)*lead/5,
  // mass cap della sola crescita, ripristino HF; lead +5 = osservato esatto.
  function advectLeadsSingle(latest, domainU8, u, v, h, w, leads, opts) {
    opts = opts || {};
    var out = {};
    var n = h * w;
    var leadSet = {};
    var i, li;
    for (li = 0; li < leads.length; li++) {
      var L0 = leads[li] | 0;
      if (L0 > 0 && L0 % STEP_MIN === 0) leadSet[L0] = true;
    }
    var before = 0;
    for (i = 0; i < n; i++) if (domainU8[i]) before += latest[i];
    var hfOn = opts.hfRestore !== false;
    var hfSigma = opts.hfSigmaPx === undefined ? HF_RESTORE_SIGMA_PX : opts.hfSigmaPx;
    var refHf = hfOn ? hfStats(latest, domainU8, h, w, hfSigma) : null;
    var firstObs = opts.firstLeadObserved !== false;
    var tu = new Float32Array(n), tv = new Float32Array(n);
    for (li = 0; li < leads.length; li++) {
      var lead = leads[li] | 0;
      if (!leadSet[lead]) continue;
      if (firstObs && lead === 5) {
        var obs = new Float32Array(n);
        for (i = 0; i < n; i++) obs[i] = domainU8[i] ? latest[i] : 0;
        out[lead] = obs;
        continue;
      }
      var steps = lead / STEP_MIN;
      for (i = 0; i < n; i++) { tu[i] = u[i] * steps; tv[i] = v[i] * steps; }
      var f = warpCubic(latest, tu, tv, domainU8, h, w);
      var cur = 0;
      for (i = 0; i < n; i++) cur += f[i];
      if (cur > before && before > 0) {
        var sc = before / cur;
        for (i = 0; i < n; i++) f[i] *= sc;
      }
      if (hfOn && refHf !== null && refHf > 0) {
        f = restoreHf(f, refHf, lead, domainU8, h, w, opts).field;
      }
      out[lead] = f;
    }
    return out;
  }

  // ------------------------------------------------------------------
  // N1 completo
  // fills: null -> persistenza (se persistenceFallback) altrimenti no_motion.
  // opts:
  //   pairs (3), itersQ (8), itersH (5), blurMethod ('box'|'gauss'),
  //   flowSmoothSigma (max(0.5, 2/pixelKm)), smoothKm (8),
  //   leads (DEFAULT_LEADS), capKmh (110), timestamps (ms) opzionale,
  //   persistenceFallback (false), motionScale (1),
  //   postSmoothKm (0) e postGain (1) = N2 opzionale,
  //   postBlurMethod ('box')
  function nowcastN1(frames, validMasks, h, w, pixelKm, opts) {
    opts = opts || {};
    var tStart = now();
    var n = h * w;
    var nf = frames.length;
    var perFrame = Array.isArray(validMasks) || (validMasks && validMasks.length === nf && validMasks[0] && validMasks[0].length === n);
    var latestValid = perFrame ? validMasks[nf - 1] : validMasks;
    var leadsIn = opts.leads || DEFAULT_LEADS;
    var leadsOut = {};
    var motion = estimateMotion(frames, validMasks, h, w, Object.assign({}, opts, {
      flowSmoothSigma: opts.flowSmoothSigma === undefined ? Math.max(0.5, 2.0 / pixelKm) : opts.flowSmoothSigma
    }));
    var u, v, pairs = 0, capped = 0, persFallback = false;
    if (!motion) {
      if (!opts.persistenceFallback) return { ok: false, reason: 'no_motion' };
      u = new Float32Array(n); v = new Float32Array(n);
      persFallback = true;
    } else {
      u = motion.u; v = motion.v; pairs = motion.pairs;
    }
    var tFlow = now() - tStart;
    var t0 = now();
    capped = capSpeed(u, v, pixelKm, STEP_S, opts.capKmh === undefined ? SPEED_CAP_KMH : opts.capKmh);
    var latest = frames[nf - 1];
    var rainMask = new Uint8Array(n);
    var rainPixels = 0;
    for (var i = 0; i < n; i++) {
      var r = (latestValid[i] && latest[i] >= RAIN_MIN_MMH) ? 1 : 0;
      rainMask[i] = r; rainPixels += r;
    }
    var sigmaSmooth = (opts.smoothKm === undefined ? 8.0 : opts.smoothKm) / pixelKm;
    var sm = smoothLevel(u, v, rainMask, sigmaSmooth, h, w, opts.blurMethod || 'box');
    var tSmooth = now() - t0;
    // N2 opzionale: guadagno di velocita' (motionScale) e post-smoothing 3 km + gain
    var motionScale = opts.motionScale === undefined ? 1.0 : opts.motionScale;
    var uu = sm.u, vv = sm.v;
    if (motionScale !== 1.0) {
      uu = new Float32Array(n); vv = new Float32Array(n);
      for (i = 0; i < n; i++) { uu[i] = sm.u[i] * motionScale; vv[i] = sm.v[i] * motionScale; }
    }
    t0 = now();
    // 1.3.2.36: warp unico cubico + mass cap + ripristino HF (non piu'
    // lead/5 warp bilineari cumulativi); +5 = osservato esatto.
    leadsOut = advectLeadsSingle(latest, latestValid, uu, vv, h, w, leadsIn, opts);
    var postSmoothKm = opts.postSmoothKm || 0;
    var postGain = opts.postGain === undefined ? 1.0 : opts.postGain;
    if (postSmoothKm > 0.01 || postGain !== 1.0) {
      var sigmaPx = postSmoothKm / pixelKm;
      for (var li = 0; li < leadsIn.length; li++) {
        var L = leadsIn[li] | 0;
        var f = leadsOut[L];
        if (!f) continue;
        if (sigmaPx > 0.01) {
          var blurred = new Float32Array(n), tmp = new Float32Array(n);
          blurInto(f, blurred, tmp, h, w, sigmaPx, 4.0, 'constant', opts.postBlurMethod || 'box');
          f = blurred;
        }
        var g = Array.isArray(postGain) ? (postGain[L] === undefined ? 1.0 : postGain[L]) : postGain;
        if (g !== 1.0) {
          for (i = 0; i < n; i++) f[i] *= g;
        }
        leadsOut[L] = f;
      }
    }
    var tAdvect = now() - t0;
    var validCopy = new Uint8Array(n);
    validCopy.set(latestValid);
    return {
      ok: true, leads: leadsOut, valid: validCopy, h: h, w: w, pixelKm: pixelKm,
      pairs: pairs, capped: capped, rainPixels: rainPixels, persistenceFallback: persFallback,
      discardedPairs: motion ? motion.discarded : 0,
      t: { flow: tFlow, smooth: tSmooth, advect: tAdvect, total: now() - tStart }
    };
  }

  // ------------------------------------------------------------------
  // colorazione: palette A FASCE + alpha a fasce (come _rgba produzione)
  // ------------------------------------------------------------------
  // field/valid -> RGBA Uint8ClampedArray (4*w*h). Sotto 0,5 mm/h: alpha 0 e
  // RGB 0; fascia 0,5-1: colore del nodo 0,5 e alpha 165; da 1 mm/h: colore
  // del nodo piu' alto <= v (fasce 0,5/1/2/5/10/20/50/100) e alpha 235.
  function colorizeField(field, valid, w, h, opts) {
    opts = opts || {};
    var stops = opts.stops || PALETTE;
    var aFloor = opts.alphaFloor === undefined ? ALPHA_FLOOR_MMH : opts.alphaFloor;
    var aVeil = opts.alphaVeil === undefined ? ALPHA_VEIL_MMH : opts.alphaVeil;
    var aVeilA = opts.alphaVeilAlpha === undefined ? ALPHA_VEIL_ALPHA : opts.alphaVeilAlpha;
    var aLow = opts.alphaLow === undefined ? ALPHA_LOW_MMH : opts.alphaLow;
    var aLowA = opts.alphaLowAlpha === undefined ? ALPHA_LOW_ALPHA : opts.alphaLowAlpha;
    var aMax = opts.alphaMax === undefined ? ALPHA_MAX : opts.alphaMax;
    var ns = stops.length;
    var n = w * h;
    var out = new Uint8ClampedArray(n * 4);
    for (var i = 0; i < n; i++) {
      var v = field[i];
      if (!valid[i] || !(v >= aFloor)) continue;
      var k = 0;
      for (var j = 1; j < ns; j++) {
        if (v >= stops[j][0]) k = j; else break;
      }
      var rgb = stops[k][1];
      out[i * 4] = rgb[0];
      out[i * 4 + 1] = rgb[1];
      out[i * 4 + 2] = rgb[2];
      out[i * 4 + 3] = v >= aLow ? aMax : (v >= aVeil ? aLowA : aVeilA);
    }
    return out;
  }

  // Statistiche sintetiche di un campo (per il payload del worker).
  function fieldStats(field, valid, w, h) {
    var n = w * h;
    var max = 0, cnt05 = 0, cnt2 = 0, cnt5 = 0, validPx = 0;
    for (var i = 0; i < n; i++) {
      if (!valid[i]) continue;
      validPx++;
      var v = field[i];
      if (v > max) max = v;
      if (v >= 0.5) cnt05++;
      if (v >= 2.0) cnt2++;
      if (v >= 5.0) cnt5++;
    }
    return { max: max, validPx: validPx, px_ge05: cnt05, px_ge2: cnt2, px_ge5: cnt5 };
  }

  return {
    VERSION: '1.1.1',
    RAIN_MIN_MMH: RAIN_MIN_MMH,
    SPEED_CAP_KMH: SPEED_CAP_KMH,
    STEP_S: STEP_S,
    STEP_MIN: STEP_MIN,
    PIXEL_RAIN_MAX: PIXEL_RAIN_MAX,
    DEFAULT_LEADS: DEFAULT_LEADS,
    PALETTE: PALETTE,
    ALPHA_FLOOR_MMH: ALPHA_FLOOR_MMH,
    ALPHA_VEIL_MMH: ALPHA_VEIL_MMH,
    ALPHA_VEIL_ALPHA: ALPHA_VEIL_ALPHA,
    ALPHA_LOW_MMH: ALPHA_LOW_MMH,
    ALPHA_LOW_ALPHA: ALPHA_LOW_ALPHA,
    ALPHA_MAX: ALPHA_MAX,
    HF_RESTORE_SIGMA_PX: HF_RESTORE_SIGMA_PX,
    HF_RESTORE_LEVEL: HF_RESTORE_LEVEL,
    HF_RESTORE_GROWTH_PER_90MIN: HF_RESTORE_GROWTH_PER_90MIN,
    gaussianFilter: gaussianFilter,
    gaussianInto: gaussianInto,
    boxBlurInto: boxBlurInto,
    blurInto: blurInto,
    decodeRGBA: decodeRGBA,
    downsample2: downsample2,
    resampleBilinear: resampleBilinear,
    validBBox: validBBox,
    cropGrid: cropGrid,
    gradient: gradient,
    estimateFlow: estimateFlow,
    estimateMotion: estimateMotion,
    capSpeed: capSpeed,
    smoothLevel: smoothLevel,
    semiLagrangian: semiLagrangian,
    advectLeads: advectLeads,
    cubicWeight: cubicWeight,
    warpCubic: warpCubic,
    hfStats: hfStats,
    restoreHf: restoreHf,
    advectLeadsSingle: advectLeadsSingle,
    nowcastN1: nowcastN1,
    colorizeField: colorizeField,
    fieldStats: fieldStats
  };
});
