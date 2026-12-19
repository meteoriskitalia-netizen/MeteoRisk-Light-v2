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
 *   7. trasporto semi-Lagrangiano del campo `latest`, 1 passo = 5 min,
 *      uscite ai lead richiesti (default 5..60 ogni 5; max 90 opzionale)
 *   8. N2 opzionale: post-smoothing 3 km + guadagno 1.1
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
  // Rampa alpha del nowcast di produzione (nowcast_field._rgba): 0 a 0.15,
  // 40% a 0.5, piena a 1.5, max 235/255. Alpha 0 dove valore <= 0 o non valido.
  var ALPHA_FLOOR_MMH = 0.15;
  var ALPHA_MID_MMH = 0.5;
  var ALPHA_MID_FRACTION = 0.40;
  var ALPHA_FULL_MMH = 1.5;
  var ALPHA_MAX = 235;
  // Stessi RGB di DPC_SRI_STOPS del client (e PALETTE di nowcast_field).
  var DPC_SRI_STOPS = [
    [1, [0, 85, 136]],
    [5, [0, 163, 224]],
    [10, [136, 221, 238]],
    [20, [255, 238, 0]],
    [50, [255, 170, 0]],
    [100, [193, 0, 0]]
  ];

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
    leadsOut = advectLeads(latest, latestValid, uu, vv, h, w, leadsIn);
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
  // colorazione: palette DPC_SRI_STOPS + rampa alpha (come _rgba produzione)
  // ------------------------------------------------------------------
  function lerpStops(stops, v) {
    var i, n = stops.length;
    if (v <= stops[0][0]) return stops[0][1];
    if (v >= stops[n - 1][0]) return stops[n - 1][1];
    for (i = 1; i < n; i++) {
      if (v <= stops[i][0]) {
        var lo = stops[i - 1], hi = stops[i];
        var span = hi[0] - lo[0];
        var t = span > 0 ? (v - lo[0]) / span : 0;
        return [
          lo[1][0] + (hi[1][0] - lo[1][0]) * t,
          lo[1][1] + (hi[1][1] - lo[1][1]) * t,
          lo[1][2] + (hi[1][2] - lo[1][2]) * t
        ];
      }
    }
    return stops[n - 1][1];
  }

  // field/valid -> RGBA Uint8ClampedArray (4*w*h). Alpha 0 dove non valido o
  // valore <= 0; altrimenti rampa 0 @0.15, 40% @0.5, piena @1.5, max 235.
  function colorizeField(field, valid, w, h, opts) {
    opts = opts || {};
    var stops = opts.stops || DPC_SRI_STOPS;
    var aFloor = opts.alphaFloor === undefined ? ALPHA_FLOOR_MMH : opts.alphaFloor;
    var aMid = opts.alphaMid === undefined ? ALPHA_MID_MMH : opts.alphaMid;
    var aMidF = opts.alphaMidFraction === undefined ? ALPHA_MID_FRACTION : opts.alphaMidFraction;
    var aFull = opts.alphaFull === undefined ? ALPHA_FULL_MMH : opts.alphaFull;
    var aMax = opts.alphaMax === undefined ? ALPHA_MAX : opts.alphaMax;
    var n = w * h;
    var out = new Uint8ClampedArray(n * 4);
    for (var i = 0; i < n; i++) {
      var v = field[i];
      if (!valid[i] || !(v > 0)) continue;
      var rgb = lerpStops(stops, v);
      out[i * 4] = Math.floor(rgb[0] + 0.5);
      out[i * 4 + 1] = Math.floor(rgb[1] + 0.5);
      out[i * 4 + 2] = Math.floor(rgb[2] + 0.5);
      var ramp;
      if (v <= aFloor) ramp = 0;
      else if (v <= aMid) ramp = ((v - aFloor) / (aMid - aFloor)) * aMidF;
      else if (v <= aFull) ramp = aMidF + ((v - aMid) / (aFull - aMid)) * (1 - aMidF);
      else ramp = 1;
      out[i * 4 + 3] = Math.floor(ramp * aMax + 0.5);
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
    VERSION: '1.0.0',
    RAIN_MIN_MMH: RAIN_MIN_MMH,
    SPEED_CAP_KMH: SPEED_CAP_KMH,
    STEP_S: STEP_S,
    STEP_MIN: STEP_MIN,
    PIXEL_RAIN_MAX: PIXEL_RAIN_MAX,
    DEFAULT_LEADS: DEFAULT_LEADS,
    DPC_SRI_STOPS: DPC_SRI_STOPS,
    ALPHA_FLOOR_MMH: ALPHA_FLOOR_MMH,
    ALPHA_MID_MMH: ALPHA_MID_MMH,
    ALPHA_MID_FRACTION: ALPHA_MID_FRACTION,
    ALPHA_FULL_MMH: ALPHA_FULL_MMH,
    ALPHA_MAX: ALPHA_MAX,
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
    nowcastN1: nowcastN1,
    colorizeField: colorizeField,
    fieldStats: fieldStats
  };
});
