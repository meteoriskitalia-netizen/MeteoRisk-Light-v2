#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Trend per REGIME (convettivo / stratiforme) in coordinate lagrangiane.

Perche' esiste
--------------
Il trend d'area aggregato su tutte le regioni e' anti-predittivo sullo
stratiforme: una finestra lunga (3 h) media le fasi di crescita e di
dissolvenza. Qui la classificazione e' per regione e la finestra dipende dal
regime:
  - convettivo (max >= 12 mm/h): 90 minuti;
  - stratiforme (0.5 <= max < 12 mm/h): 180 minuti.
Per ogni regione si misura il trend di log(area) e log(intensita') sulla
storia, si predice il delta a +30 e +60 minuti e si confronta la previsione
con l'osservato (frame futuri riportati nelle coordinate dell'ancora).

Modelli confrontati (solo per le regioni col trend positivo):
  - lineare: log(A_t) = log(A_0) + slope * t
  - logistico: A(t) = K / (1 + exp(-r (t - t0)))   (crescita che satura)
Il secondo si usa solo se batte il primo di almeno 0.05 di rho (Spearman).

Protocollo (dichiarato prima del run)
-------------------------------------
- 37 frame di storia (3 h a 5 min), 19 frame futuri (fino a +60 min).
- Allineamento: UNA interpolazione per frame con lo spostamento cumulativo
  -u*steps. Il vecchio `semi_lagrangian` riscrive il frame `steps` volte
  (fino a 36): la diffusione bilineare allarga la maschera >= 0.5
  all'indietro e fabbrica un trend d'area negativo. Il conteggio 55/498
  citato nel contesto usava quelle riscritture; qui i conteggi sono
  rimisurati con una sola interpolazione e possono differire (dichiarato).
- Regioni = componenti connesse del campo >= 0.5 mm/h sull'ultimo frame,
  area >= 2 px (la stessa soglia del conteggio di regime).
- Classificazione: massimo intensita' sulla storia allineata.
- Trend: fit sui frame dentro la finestra del regime in cui la regione ESISTE
  (area > 0); minimo 3 punti per la retta e 5 per entrare nell'analisi.
  Un'area a zero e' assenza della regione, non un valore di tendenza.
- Analisi: area >= 20 px (45 km2) e >= 5 frame esistenti nella finestra.
- Osservato futuro: la maschera della regione viene spostata AVANTI con lo
  stesso moto per pixel della storia e si legge il campo osservato grezzo
  (nessuna doppia interpolazione, nessun moto globale).
- Campione primario: tutte le regioni (pavimento area 1 px, intensita'
  1e-3 mm/h, come i backtest precedenti); "survivors" = solo regioni con
  area futura > 0 (sensibilita' dichiarata).

Uso:
  python scripts/validation/nowcast_regime_trend.py --anchors ISO1,ISO2 \
      --out docs/evidence/regime_trend_shard0.json
  python scripts/validation/nowcast_regime_trend.py --combine \
      docs/evidence/regime_trend_shard*.json \
      --out docs/evidence/nowcast_regime_trend.json
"""

import argparse
import glob
import json
import os
import sys
import time

import numpy as np
from scipy import ndimage as ndi
from scipy.optimize import curve_fit
from scipy.stats import spearmanr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar_engine import clock as clock_mod          # noqa: E402
from radar_engine import fetch as fetch_mod          # noqa: E402
from radar_engine import nowcast_field as nf         # noqa: E402
from radar_engine.config import load_config          # noqa: E402

CONV_MMH = 12.0
MIN_REGION_PX = 2
MIN_ANALYSIS_PX = 20
MIN_FIT_POINTS = 3
MIN_ANALYSIS_POINTS = 5
HIST_FRAMES = 37
FUT_FRAMES = 19
WINDOW_MIN = {"convective": 90.0, "stratiform": 180.0}
LEADS = (30, 60)
FUTURE_TOL_MIN = 8.0


def _classify(max_mmh):
    if max_mmh >= CONV_MMH:
        return "convective"
    return "stratiform"


def _fetch(cfg, anchor_ms, n, offset_min=0):
    rasters, _w, _t = fetch_mod.fetch_frames(
        cfg, product="SRI", max_frames=n,
        anchor_ms=int(anchor_ms) + int(offset_min) * 60000)
    out = []
    for rd in rasters:
        field, valid = nf._rain_array(rd)
        out.append((np.asarray(field, np.float32),
                    np.asarray(valid, bool), int(rd.time_ms)))
    out.sort(key=lambda z: z[2])
    return out


def _region_stats(labels, nlab, idx, frames):
    """area/intensita'/max per regione su una lista di (field, t)."""
    n = len(frames)
    area = np.zeros((n, nlab), np.float64)
    mean = np.zeros((n, nlab), np.float64)
    mx = np.zeros((n, nlab), np.float64)
    times = np.zeros(n, np.float64)
    for k, (field, t) in enumerate(frames):
        wet = field >= 0.5
        a = ndi.sum(wet, labels, idx)
        s = ndi.sum(np.where(wet, field, 0.0), labels, idx)
        area[k] = a
        mean[k] = np.where(a > 0, s / np.maximum(a, 1.0), 0.0)
        mx[k] = ndi.maximum(field, labels, idx)
        times[k] = t
    return area, mean, mx, times


def _fit_logistic(t, y, upper_factor=20.0):
    """A(t)=K/(1+exp(-r(t-t0))); K sopra il massimo osservato."""
    ymax = float(np.max(y))
    if ymax <= 0:
        return None
    lo = [-0.2, -360.0]
    hi = [0.2, 360.0]
    p0 = [0.02, 0.0]
    try:
        popt, _ = curve_fit(
            lambda tt, r, t0: ymax * 1.5 / (1.0 + np.exp(-r * (tt - t0))),
            t, y, p0=p0, bounds=(lo, hi), maxfev=4000)
        r, t0 = float(popt[0]), float(popt[1])
        # K libero in un secondo passaggio, ancorato sopra il massimo
        def curve(tt, K, rr, tt0):
            return K / (1.0 + np.exp(-rr * (tt - tt0)))
        popt2, _ = curve_fit(
            curve, t, y,
            p0=[max(ymax * 1.5, ymax + 1.0), r, t0],
            bounds=([max(ymax * 1.001, ymax + 1e-6), -0.2, -360.0],
                    [max(ymax * upper_factor, ymax + 1.0), 0.2, 360.0]),
            maxfev=4000)
        K, rr, tt0 = (float(popt2[0]), float(popt2[1]), float(popt2[2]))
        if not np.isfinite([K, rr, tt0]).all() or K <= ymax:
            return None
        return {"K": K, "r": rr, "t0": tt0}
    except Exception:
        return None


def _logi_value(par, t):
    return par["K"] / (1.0 + np.exp(-par["r"] * (t - par["t0"])))


def _slope(t, y):
    if len(t) < MIN_FIT_POINTS:
        return None
    return float(np.polyfit(np.asarray(t, np.float64),
                            np.asarray(y, np.float64), 1)[0])


def _corr(x, y):
    x = np.asarray(x, np.float64)
    y = np.asarray(y, np.float64)
    m = np.isfinite(x) & np.isfinite(y)
    n = int(m.sum())
    if n < 4:
        return {"n": n, "pearson": None, "spearman": None}
    return {
        "n": n,
        "pearson": float(np.corrcoef(x[m], y[m])[0, 1]),
        "spearman": (float(spearmanr(x[m], y[m]).statistic)
                     if n >= 4 else None),
    }


def process_anchor(cfg, iso):
    ms, _ = clock_mod.parse_iso8601_utc(iso)
    t_start = time.perf_counter()
    hist = _fetch(cfg, ms, HIST_FRAMES)
    fut = _fetch(cfg, ms, FUT_FRAMES, offset_min=60)
    if len(hist) < 10 or len(fut) < 4:
        return {"anchor": iso, "status": "short",
                "n_hist": len(hist), "n_fut": len(fut)}
    # moto per pixel: stessa align della classificazione di regime
    tuples = [(f, v, t) for f, v, t in hist]
    mv = nf.estimate_motion(tuples, [])
    if mv is None:
        return {"anchor": iso, "status": "no_motion",
                "n_hist": len(hist), "n_fut": len(fut)}
    u, v = mv["u"], mv["v"]
    cu, cv, _cm = nf.global_cloud_motion(u, v, hist[-1][1])
    latest_t = hist[-1][2]
    dom = hist[-1][1]
    aligned = []
    for field, valid, t in hist:
        steps = (latest_t - t) / 300000.0
        if steps <= 0:
            ff = np.asarray(field, np.float32)
        else:
            # UNA interpolazione per frame con lo spostamento cumulativo
            # -u*steps. `semi_lagrangian` riscriverebbe il frame `steps`
            # volte (fino a 36): ogni riscrittura bilineare diffonde il
            # campo e ALLARGA la maschera >=0.5 all'indietro, creando un
            # trend d'area negativo che e' un artefatto del metodo, non del
            # dato. Misurato sul 2026-11-26: 666 riscritture, 164 regioni
            # stratiformi contro 140 con una sola interpolazione (area >= 2;
            # 143 includendo anche le 3 regioni sotto 2 px).
            ff, inside = nf._warp(
                field, -u * np.float32(steps), -v * np.float32(steps),
                order=1)
            ff = np.where(inside & dom, ff, 0.0).astype(np.float32)
        aligned.append((ff, t))
    latest = aligned[-1][0]
    labels, nlab_raw = ndi.label((latest >= 0.5) & dom)
    # Tieni solo le regioni con area >= 2 px GIA' QUI: una giornata rumorosa
    # produce decine di migliaia di label da 1 px e `ndimage.sum` su tutte
    # diventa il collo di bottiglia. Le regioni sotto 2 px non entrano nel
    # conteggio ne' nell'analisi, quindi il filtro non cambia il campione.
    if nlab_raw:
        a0_all = ndi.sum((latest >= 0.5) & dom, labels,
                         np.arange(1, nlab_raw + 1, dtype=np.int64))
        keep = np.flatnonzero(a0_all >= MIN_REGION_PX) + 1
    else:
        keep = np.zeros(0, np.int64)
    if len(keep) != nlab_raw:
        remap = np.zeros(nlab_raw + 1, dtype=np.int64)
        remap[keep] = np.arange(1, len(keep) + 1, dtype=np.int64)
        labels = remap[labels]
    nlab = int(len(keep))
    idx = np.arange(1, nlab + 1, dtype=np.int64)
    area, mean, mx, times = _region_stats(labels, nlab, idx, aligned)
    max_over_hist = mx.max(axis=0) if nlab else np.zeros(0)
    rel_times = (times - latest_t) / 60000.0

    # Futuro: si sposta AVANTI la maschera della regione con lo stesso moto
    # per pixel usato per la storia, e si legge il campo osservato grezzo.
    # `_warp(mask, -u*steps)` sposta il contenuto verso +u: out(x)=mask(x-u).
    # L'errore opposto (portare indietro il campo col segno sbagliato)
    # raddoppia lo spostamento e falsa il confronto.
    fut_times = np.array([t for _f, _v, t in fut], np.float64)

    def future_at(lead):
        target = latest_t + lead * 60000
        k = int(np.argmin(np.abs(fut_times - target)))
        if abs(fut_times[k] - target) / 60000.0 > FUTURE_TOL_MIN:
            return None
        field = fut[k][0]
        steps = (fut_times[k] - latest_t) / 300000.0
        lab_fwd, inside = nf._warp(
            labels.astype(np.float32), -u * np.float32(steps),
            -v * np.float32(steps), order=0)
        lab_fwd = np.where(inside, lab_fwd, 0).astype(np.int64)
        wet = field >= 0.5
        a = ndi.sum(wet, lab_fwd, idx)
        s = ndi.sum(np.where(wet, field, 0.0), lab_fwd, idx)
        i = np.where(a > 0, s / np.maximum(a, 1.0), 0.0)
        return a, i

    fut_obs = {lead: future_at(lead) for lead in LEADS}
    counts = {"convective": 0, "stratiform": 0}
    analyzed = {"convective": 0, "stratiform": 0}
    rows = []
    area0 = area[-1]
    int0 = mean[-1]
    for j in range(nlab):
        a0 = float(area0[j])
        if a0 < MIN_REGION_PX:
            continue
        regime = _classify(float(max_over_hist[j]))
        counts[regime] += 1
        if a0 < MIN_ANALYSIS_PX:
            continue
        win = WINDOW_MIN[regime]
        # Solo i frame in cui la regione ESISTE (area > 0): un'area a zero
        # non e' un valore di tendenza, e' l'assenza della regione. Il
        # pavimento a 1e-9 renderebbe il fit dominato dalla nascita.
        wet_sel = (rel_times >= -win) & (area[:, j] > 0)
        if int(wet_sel.sum()) < MIN_ANALYSIS_POINTS:
            continue
        t = rel_times[wet_sel]
        t_i = t
        i_i = mean[wet_sel, j]
        slope_a = _slope(t, np.log(area[wet_sel, j]))
        slope_i = _slope(t_i, np.log(np.maximum(i_i, 1e-9)))
        if slope_a is None or slope_i is None:
            continue
        logi_a = _fit_logistic(t, area[wet_sel, j])
        logi_i = _fit_logistic(t_i, i_i)
        rec = {
            "anchor": iso, "region": int(j + 1), "regime": regime,
            "area0_px": a0, "area0_km2": round(a0 * 2.25, 2),
            "i0_mmh": round(float(int0[j]), 6),
            "max_mmh": round(float(max_over_hist[j]), 3),
            "n_window": int(wet_sel.sum()), "window_min": win,
            "slope_logA_per_min": slope_a,
            "slope_logI_per_min": slope_i,
            "logistic_A": logi_a, "logistic_I": logi_i,
        }
        for lead in LEADS:
            obs = fut_obs.get(lead)
            if obs is None:
                rec["obs_%d" % lead] = None
                continue
            fa = float(obs[0][j]); fi = float(obs[1][j])
            rec["obs_%d" % lead] = {
                "area_px": fa, "i_mmh": fi,
                "dlogA": float(np.log(max(fa, 1.0) / max(a0, 1.0))),
                "dlogI": float(np.log(max(fi, 1e-3) /
                                      max(float(int0[j]), 1e-3))),
                "dlogA_lin": float(slope_a * lead),
                "dlogI_lin": float(slope_i * lead),
                "dlogA_logi": (float(np.log(
                    max(_logi_value(logi_a, lead), 1.0) / max(a0, 1.0)))
                    if logi_a else None),
                "dlogI_logi": (float(np.log(
                    max(_logi_value(logi_i, lead), 1e-3) /
                    max(float(int0[j]), 1e-3)))
                    if logi_i else None),
            }
        rows.append(rec)
        analyzed[regime] += 1
    summary = _summarize(rows, iso)
    return {"anchor": iso, "status": "ok",
            "n_hist": len(hist), "n_fut": len(fut),
            "alignment": "single_cumulative_displacement",
            "regions_total": int(nlab),
            "rain_pixels_latest": int((latest >= 0.5).sum()),
            "motion_speed_kmh": round(float(np.hypot(cu, cv)) * 12.0 *
                                      1.5, 2),
            "counts": counts, "analyzed": analyzed,
            "seconds": round(time.perf_counter() - t_start, 1),
            "summary": summary, "rows": rows}


def _summary_rows(rows, regime):
    out = {}
    sub = [r for r in rows if r["regime"] == regime]
    for lead in LEADS:
        for var, lin_key, logi_key in (
                ("A", "dlogA_lin", "dlogA_logi"),
                ("I", "dlogI_lin", "dlogI_logi")):
            obs_key = "dlog" + var
            xs_all, ys_all = [], []
            xs_surv, ys_surv = [], []
            xl_all, xl_surv = [], []
            for r in sub:
                o = r.get("obs_%d" % lead)
                if not o:
                    continue
                y = o[obs_key]
                if y is None:
                    continue
                xs_all.append(o[lin_key]); ys_all.append(y)
                xl_all.append(o[logi_key])
                if o["area_px"] > 0:
                    xs_surv.append(o[lin_key]); ys_surv.append(y)
                    xl_surv.append(o[logi_key])
            out["lin_%s_l%d" % (var, lead)] = _corr(xs_all, ys_all)
            out["logi_%s_l%d" % (var, lead)] = _corr(xl_all, ys_all)
            out["lin_%s_l%d_surv" % (var, lead)] = _corr(xs_surv, ys_surv)
            out["logi_%s_l%d_surv" % (var, lead)] = _corr(xl_surv, ys_surv)
    out["n_regions"] = len(sub)
    out["n_anchors"] = len(sorted({r["anchor"] for r in sub}))
    return out


def _summarize(rows, iso=None):
    return {reg: _summary_rows(rows, reg)
            for reg in ("convective", "stratiform")}


def combine(paths, out_path):
    docs = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
        if isinstance(doc, dict) and isinstance(doc.get("docs"), list):
            docs.extend(doc["docs"])
        else:
            docs.append(doc)
    rows = []
    anchors = []
    for d in docs:
        anchors.append(d.get("anchor"))
        rows.extend(d.get("rows") or [])
    summary = _summarize(rows)
    # per ancora: consistenza del segno
    per_anchor = {}
    for d in docs:
        if d.get("status") == "ok":
            per_anchor[d["anchor"]] = {
                "summary": d.get("summary"),
                "counts": d.get("counts"),
                "analyzed": d.get("analyzed"),
                "regions_total": d.get("regions_total"),
            }
    result = {"schema": "meteorisk.nowcast_regime_trend/1",
              "generated_at": clock_mod.iso_from_ms(
                  int(time.time() * 1000)),
              "alignment": "single_cumulative_displacement",
              "classification": "max over aligned history; conv >= 12 mm/h",
              "anchors": anchors,
              "counts": {
                  "convective": sum((d.get("counts") or {}).get(
                      "convective", 0) for d in docs),
                  "stratiform": sum((d.get("counts") or {}).get(
                      "stratiform", 0) for d in docs)},
              "analyzed": {
                  "convective": sum((d.get("analyzed") or {}).get(
                      "convective", 0) for d in docs),
                  "stratiform": sum((d.get("analyzed") or {}).get(
                      "stratiform", 0) for d in docs)},
              "summary": summary, "per_anchor": per_anchor,
              "seconds": round(sum(d.get("seconds") or 0 for d in docs), 1),
              "rows_total": len(rows), "rows": rows}
    # criterio dichiarato
    def mean_rho(reg, var, model, surv=False):
        vals = []
        for lead in LEADS:
            key = "%s_%s_l%d%s" % (model, var, lead,
                                   "_surv" if surv else "")
            v = (summary[reg].get(key) or {}).get("spearman")
            if v is not None:
                vals.append(v)
        return float(np.mean(vals)) if vals else None
    crit = {}
    for reg in ("convective", "stratiform"):
        lin = mean_rho(reg, "A", "lin")
        logi = mean_rho(reg, "A", "logi")
        crit[reg] = {
            "rho_area_linear": lin,
            "rho_area_logistic": logi,
            "delta_logistic_minus_linear": (
                None if lin is None or logi is None else logi - lin),
            "trend_usable": (lin is not None and lin > 0.3),
            "use_logistic": (lin is not None and logi is not None
                             and (logi - lin) >= 0.05),
        }
    result["criterion"] = crit
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
    print(json.dumps({"anchors": anchors, "counts": result["counts"],
                      "analyzed": result["analyzed"],
                      "criterion": crit}, indent=1))
    print("written", out_path)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anchors", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--combine", nargs="*", default=None)
    args = ap.parse_args()
    if args.combine is not None:
        paths = []
        for p in args.combine:
            paths.extend(sorted(glob.glob(p)) or [p])
        combine(paths, args.out)
        return
    cfg = load_config()
    anchors = [a.strip() for a in args.anchors.split(",") if a.strip()]
    docs = []
    for iso in anchors:
        print("anchor", iso, flush=True)
        d = process_anchor(cfg, iso)
        print(json.dumps({"anchor": iso, "status": d.get("status"),
                          "counts": d.get("counts"),
                          "analyzed": d.get("analyzed"),
                          "seconds": d.get("seconds")}, default=str),
              flush=True)
        docs.append(d)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"docs": docs}, fh, indent=1)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"docs": docs}, fh, indent=1)


if __name__ == "__main__":
    main()
