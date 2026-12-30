#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine -> nowcast_stau.py (dicembre 2026)

STAU OROGRAFICO SPERIMENTALE, A PASSI LUNGO I LEAD (flag OFF di default).

Perche' esiste (e in cosa differisce da `orography.py`)
--------------------------------------------------------
`orography.py` e' l'enhancement ADDITIVO Alpert & Shafir del novembre 2026:
spento dal BUILD=220 perche' peggiorava l'A/B (CSI 0,4915 contro 0,5198,
FAR 0,3614 contro 0,2562 su 42 slot). Questo modulo NON lo riattiva: e' una
modalita' separata (`orographic_stau.enabled = False` in config.py) con una
fisica diversa:

1. l'avvezione radar resta la BASE (il campo trasportato non viene toccato);
2. il termine e' MOLTIPLICATIVO e si accumula PASSO DOPO PASSO lungo i lead
   (`step()` chiamata a ogni lead, fattore cumulato F_L = F_{L-1} * exp(r*dt)),
   non un fattore unico calcolato alla fine;
3. la crescita e' SOPRAVENTO ed e' proporzionale al CAMPO LOCALE: esiste solo
   dove il campo trasportato ha pioggia >= `rain_min_mmh` (fonte idrica = il
   campo radar, mai pioggia generata dall'orografia da sola);
4. il forzante e' il vento NWP in quota (default 850 hPa; 925/700/10m
   selezionabili) proiettato sul gradiente del DEM: `upslope = u*dh/dx +
   v*dh/dy` [m/s]. Il vento a 10 m non e' il forzante preferito: l'orografia
   e' forzata dal flusso in quota;
5. gate: quota media 3x3 >= `min_mean_elev_m` (esclude mare/pianura), umidita'
   (RH 850 hPa, fallback RH 2 m dichiarato) con rampa `rh_min`..`rh_full`, e
   STABILITA' verticale (proxy dichiarato: T850 - T500, fallback Lifted
   Index o CAPE se disponibili; se nessuno e' disponibile il gate NON viene
   applicato e il proxy e' dichiarato `null` nei metadati);
6. sottovento (downslope) decadimento MODERATO con pavimento dichiarato;
   quando i gate non sono soddisfatti il termine e' zero (nessuna crescita);
7. tetti: tasso massimo per ora, fattore massimo per passo, fattore cumulato
   massimo, pavimento sottovento e tetto di MASSA (la massa positiva aggiunta
   non supera `max_mass_growth_frac` della massa trasportata del lead).

Il campo non viene mai esteso fuori dal dominio/maschera (`domain`); il primo
lead osservato (+5) non viene toccato; il campo resta finito e non negativo.
Tutti gli input mancanti producono `applied: false` + `null_reason` esplicito
(nessuna correzione a zero spacciata per calcolata).

Formule (dichiarate, NON calibrate)
-----------------------------------
    upslope   = u*gx + v*gy                                  [m/s]
    gate_elev = 1 se media3x3(h) >= min_mean_elev_m
    gate_rh   = clip((RH - rh_min)/(rh_full - rh_min), 0, 1)
    gate_stab = clip((dT - stab_min_k)/(stab_full_k - stab_min_k), 0, 1)
                (dT = T850 - T500; fallback LI/CAPE; se assente -> 1 dichiarato)
    gate      = gate_elev * gate_rh * gate_stab
    f_up      = clip((max(upslope,0) - up_min)/(up_ref - up_min), 0, 1)
    f_lee     = clip((max(-upslope,0) - down_min)/(down_ref - down_min), 0, 1)
    r_up      = growth_rate_per_h * f_up * gate                [1/h]
    r_lee     = lee_decay_rate_per_h * f_lee * gate            [1/h]
    per ogni lead L (dt = L - lead precedente):
        inc     = clip((r_up - r_lee) * dt/60, -cap_decay*dt/5, +cap_grow*dt/5)
        F_L     = clip(F_{L-1} * exp(inc), lee_floor_frac, max_growth_factor)
                  solo dove pioggia(L) >= rain_min_mmh (altrimenti F=1)
        campo   = campo(L) * F_L  (solo nel dominio; pioggia 0 resta 0)
        tetto di massa: la crescita positiva totale <= max_mass_growth_frac
                        della massa del campo trasportato del lead.

Il modulo e' SPERIMENTALE e NON validato: `docs/NOWCAST_STAU_ORO.md` e il
report di backtest in `work_stau_oro/REPORT.md`. La produzione lo tiene spento.
"""

import datetime as _dt
import json
import math
import os

import numpy as np

from . import orography as orography_mod

SCHEMA = "meteorisk.nowcast_orographic_stau/1"
STATUS = "experimental_not_validated"

DEFAULTS = {
    "enabled": False,                # SPERIMENTALE: OFF in produzione
    "verify_ab": False,              # nowcast_verify: variante "stau" (solo misura)
    "grid_file": "data/geography/orography_it_0p05.json",
    "env_points_file": "data/latest/meteorisk-points.json",
    "env_metadata_file": "data/latest/metadata.json",
    "max_env_age_minutes": 240,
    "env_time_reference": "auto",    # auto | local_rome | utc
    "wind_level": "850",             # 925 | 850 | 700 | 10m
    "min_mean_elev_m": 20.0,
    "rh_min": 0.60,
    "rh_full": 0.80,
    "stability_min_k": 18.0,
    "stability_full_k": 26.0,
    "li_max": 4.0,
    "li_full": 0.0,
    "cape_full_jkg": 200.0,
    "upslope_min_ms": 0.02,
    "upslope_ref_ms": 0.10,
    "downslope_min_ms": 0.02,
    "downslope_ref_ms": 0.10,
    "growth_rate_per_h": 0.40,
    "lee_decay_rate_per_h": 0.12,
    "max_step_growth_frac": 0.04,    # per 5 min, scalato con dt
    "max_step_decay_frac": 0.02,     # per 5 min, scalato con dt
    "max_growth_factor": 1.5,
    "lee_floor_frac": 0.75,
    "max_mass_growth_frac": 0.15,
    "rain_min_mmh": 0.05,
    "idw_neighbors": 8,
    "idw_max_km": 200.0,
}

LIMITS = (
    "Modalita' SPERIMENTALE, OFF di default, NON validata. La correzione e' "
    "moltiplicativa sul campo trasportato e si accumula a passi lungo i lead; "
    "cresce solo dove il campo radar ha pioggia >= rain_min_mmh (nessuna "
    "pioggia creata dall'orografia). Forzante = vento NWP in quota (default "
    "850 hPa best_match, non osservato) proiettato sul gradiente del DEM "
    "0,02 deg; gate di umidita' RH 850 hPa (fallback 2 m) e stabilita' "
    "T850-T500 (fallback LI/CAPE o dichiarato non applicato). I tassi e le "
    "soglie sono SCELTE INGEGNERISTICHE, non una calibrazione: crescita max "
    "0,40/h con tetto cumulato +50% e tetto di massa +15% per lead; "
    "decadimento sottovento 0,12/h con pavimento 75%. L'ambiente NWP e' "
    "tenuto costante sull'orizzonte (come l'enhancement orografico). "
    "NON abilitare in produzione finche' il backtest non mostra un guadagno "
    "sui casi stau senza peggioramento sui controlli."
)

REFERENCE = (
    "Forzante orografico V.grad(h) e umidita' come condizioni per lo stau "
    "(stile Alpert & Shafir 1989 per il principio, NON la formula additiva); "
    "flusso in quota 850/925 hPa dalle campagne di validazione stratiforme "
    "(work_stratiform_oro) e dal protocollo work_evostau. Trasposizione "
    "ingegneristica al nowcast, NON validata."
)

PROXY_NOTE = (
    "wind_level = vento NWP Open-Meteo best_match al livello scelto "
    "(default 850 hPa); hum = RH 850 hPa con fallback RH 2 m; stability = "
    "T850-T500 con fallback lifted_index / CAPE. PWAT/TCWV e CIN sono letti e "
    "pubblicati nei metadati come diagnostica ma NON usati come gate."
)


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------
def config_for(config):
    raw = (config or {}).get("orographic_stau") or {}
    out = dict(DEFAULTS)
    for key, val in raw.items():
        out[key] = val
    return out


# ---------------------------------------------------------------------------
# tempo locale Europe/Rome (per l'indice orario di meteorisk-points.json)
# ---------------------------------------------------------------------------
def _last_sunday(year, month):
    d = _dt.date(year, month, 31)
    while d.weekday() != 6:
        d -= _dt.timedelta(days=1)
    return d


def _rome_offset_hours(utc_naive):
    """+1 (CET) o +2 (CEST) per un datetime UTC naive. Regola UE."""
    y = utc_naive.year
    start = _dt.datetime(y, 3, _last_sunday(y, 3).day, 1, 0)
    end = _dt.datetime(y, 10, _last_sunday(y, 10).day, 1, 0)
    return 2 if (start <= utc_naive < end) else 1


def _env_hour_index(meta, points, valid_ms, cfg):
    """Indice orario di `valid_ms` nella serie dei punti.

    - se esiste `metadata.time_base` (ora locale, schema produzione): si
      converte l'istante UTC in ora locale Europe/Rome (CET/CEST) e si conta
      l'ora intera;
    - altrimenti si usa `hourly.time[0]` del primo punto che ha la serie
      (formato storico GMT/UTC, un solo istante o serie oraria da 00:00).
    Ritorna (idx, reason).
    """
    mode = str((cfg or {}).get("env_time_reference") or "auto").lower()
    utc_naive = _dt.datetime.fromtimestamp(
        int(valid_ms) / 1000.0, _dt.timezone.utc).replace(tzinfo=None)
    base = (meta or {}).get("time_base") if mode != "utc" else None
    if base:
        try:
            base_dt = _dt.datetime.fromisoformat(str(base))
        except ValueError:
            return None, "env_time_base_invalid"
        local = utc_naive + _dt.timedelta(
            hours=_rome_offset_hours(utc_naive))
        idx = int(math.floor((local - base_dt).total_seconds() / 3600.0))
        return idx, None
    t0 = None
    for p in points:
        h = _hourly_of(p)
        times = (h or {}).get("time") or []
        if times:
            try:
                t0 = _dt.datetime.fromisoformat(str(times[0]))
            except ValueError:
                t0 = None
            break
    if t0 is None:
        return None, "env_time_base_missing"
    idx = int(math.floor((utc_naive - t0).total_seconds() / 3600.0))
    return idx, None


def _hourly_of(p):
    h = (p or {}).get("hourly")
    if isinstance(h, dict):
        return h
    bm = ((p or {}).get("models") or {}).get("best_match") or {}
    h = bm.get("hourly")
    return h if isinstance(h, dict) else None


def _series_from_points(points, idx, keys):
    """Serie `keys[0]` o fallback `keys[1..]`. Ritorna (vals, key, n)."""
    for key in keys:
        out = np.full(len(points), np.nan, dtype=np.float64)
        for i, p in enumerate(points):
            h = _hourly_of(p)
            if not h:
                continue
            arr = h.get(key)
            if isinstance(arr, (list, tuple)) and 0 <= idx < len(arr):
                v = arr[idx]
                if v is not None:
                    try:
                        out[i] = float(v)
                    except (TypeError, ValueError):
                        pass
        if int(np.isfinite(out).sum()) >= 8:
            return out, key
    return None, None


def _latlon_of(p):
    lat = p.get("lat")
    if lat is None:
        lat = p.get("latitude")
    if lat is None:
        lat = p.get("req_lat")
    lon = p.get("lon")
    if lon is None:
        lon = p.get("longitude")
    if lon is None:
        lon = p.get("req_lon")
    if lat is None or lon is None:
        return None
    return float(lat), float(lon)


_WIND_KEYS = {
    "925": (("wind_speed_925hPa",), ("wind_direction_925hPa",)),
    "850": (("wind_speed_850hPa",), ("wind_direction_850hPa",)),
    "800": (("wind_speed_800hPa",), ("wind_direction_800hPa",)),
    "700": (("wind_speed_700hPa",), ("wind_direction_700hPa",)),
    "10m": (("windspeed_10m", "wind_speed_10m"),
            ("winddirection_10m", "wind_direction_10m")),
}


def env_at(valid_ms, cfg):
    """Campi NWP ai punti per l'ora di `valid_ms`. None + motivo."""
    path = cfg["env_points_file"]
    meta_path = cfg["env_metadata_file"]
    if not os.path.exists(path):
        return None, "env_files_missing"
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None, "env_unreadable"
    meta = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, encoding="utf-8") as fh:
                meta = json.load(fh) or {}
        except (OSError, ValueError):
            meta = {}
    points = doc.get("points") or []
    if not points:
        return None, "env_points_missing"
    idx, reason = _env_hour_index(meta, points, int(valid_ms), cfg)
    if idx is None:
        return None, reason or "env_hour_index_missing"
    h0 = _hourly_of(points[0]) or {}
    series = h0.get("temperature_2m") or h0.get("wind_speed_850hPa") or \
        h0.get("relative_humidity_850hPa") or h0.get("time") or []
    n_hours = len(series)
    if idx < 0 or (n_hours and idx >= n_hours):
        return None, "env_slot_outside_horizon"
    # eta' del dataset (solo se il documento la dichiara)
    age_min = None
    gen = doc.get("generated_at")
    if gen:
        try:
            g = _dt.datetime.fromisoformat(str(gen).replace("Z", "+00:00"))
            if g.tzinfo is None:
                g = g.replace(tzinfo=_dt.timezone.utc)
            age_min = (_dt.datetime.now(_dt.timezone.utc) - g).total_seconds() / 60.0
        except Exception:
            age_min = None
    max_age = cfg.get("max_env_age_minutes")
    if age_min is not None and max_age is not None and \
            float(max_age) > 0 and age_min > float(max_age):
        return None, "env_stale_%dmin" % int(age_min)

    level = str(cfg.get("wind_level") or "850")
    if level not in _WIND_KEYS:
        return None, "wind_level_unsupported:%s" % level
    ws_keys, wd_keys = _WIND_KEYS[level]
    ws, _ = _series_from_points(points, idx, ws_keys)
    wd, _ = _series_from_points(points, idx, wd_keys)
    if ws is None or wd is None:
        return None, "wind_fields_missing"
    rad = np.radians(wd)
    u = -ws * np.sin(rad)
    v = -ws * np.cos(rad)

    rh850, rh_key = _series_from_points(
        points, idx, ("relative_humidity_850hPa",))
    hum_proxy = "rh850"
    if rh850 is None:
        rh850, rh_key = _series_from_points(
            points, idx, ("relativehumidity_2m", "relative_humidity_2m"))
        hum_proxy = "rh2m" if rh850 is not None else None
    if rh850 is None:
        return None, "humidity_fields_missing"

    t850, _ = _series_from_points(points, idx, ("temperature_850hPa",))
    t500, _ = _series_from_points(points, idx, ("temperature_500hPa",))
    li, _ = _series_from_points(points, idx, ("lifted_index",))
    cape, _ = _series_from_points(points, idx, ("cape",))
    pwat, _ = _series_from_points(
        points, idx,
        ("total_column_integrated_water_vapour", "pwat", "tcwv"))
    cin, _ = _series_from_points(points, idx, ("convective_inhibition",))

    lat = np.full(len(points), np.nan)
    lon = np.full(len(points), np.nan)
    for i, p in enumerate(points):
        c = _latlon_of(p)
        if c is not None:
            lat[i], lon[i] = c
    ok = np.isfinite(lat) & np.isfinite(lon) & np.isfinite(u) & \
        np.isfinite(v) & np.isfinite(rh850)
    if int(ok.sum()) < 8:
        return None, "env_fields_incomplete"
    return {
        "lat": lat[ok], "lon": lon[ok],
        "u": u[ok], "v": v[ok],
        "rh": rh850[ok] / 100.0,
        "t850": (t850[ok] if t850 is not None else np.full(int(ok.sum()), np.nan)),
        "t500": (t500[ok] if t500 is not None else np.full(int(ok.sum()), np.nan)),
        "li": (li[ok] if li is not None else np.full(int(ok.sum()), np.nan)),
        "cape": (cape[ok] if cape is not None else np.full(int(ok.sum()), np.nan)),
        "pwat": (pwat[ok] if pwat is not None else np.full(int(ok.sum()), np.nan)),
        "cin": (cin[ok] if cin is not None else np.full(int(ok.sum()), np.nan)),
        "hour_index": int(idx),
        "points_used": int(ok.sum()),
        "dataset_generated_at": doc.get("generated_at"),
        "age_min": None if age_min is None else round(float(age_min), 1),
        "time_base": (meta or {}).get("time_base"),
        "wind_level": level,
        "humidity_proxy": hum_proxy,
        "wind_variable": ws_keys[0],
    }, None


# ---------------------------------------------------------------------------
# contesto (solo grandezze fisiche: testabile senza raster radar)
# ---------------------------------------------------------------------------
def _ramp(x, lo, hi):
    x = np.asarray(x, dtype=np.float64)
    if hi <= lo:
        return np.where(np.isfinite(x) & (x >= lo), 1.0, 0.0)
    out = (x - lo) / (hi - lo)
    out = np.clip(out, 0.0, 1.0)
    return np.where(np.isfinite(out), out, 0.0)


def _nanfrac(a):
    a = np.asarray(a, dtype=np.float64)
    return float(np.isfinite(a).mean()) if a.size else 0.0


def build_context(elev, mean3, gx, gy, u, v, rh, t850=None, t500=None,
                  li=None, cape=None, pwat=None, cin=None, cfg=None,
                  meta=None):
    """Costruisce il contesto statico dello stau dalle grandezze sul griglia.

    Input 2D (o broadcastabili): quota, media 3x3, gradienti, vento [m/s],
    RH [frazione], temperature [C], LI, CAPE, PWAT, CIN.
    Ritorna dict con `applied` e, se applicato, `rate_up`, `rate_lee`, `gate`.
    """
    cfg = dict(DEFAULTS, **(cfg or {}))
    shape = np.shape(elev)
    out = {
        "schema": SCHEMA, "enabled": True, "applied": False,
        "null_reason": None, "status": STATUS,
        "params": _public_params(cfg),
        "limits": LIMITS, "reference": REFERENCE, "proxy_note": PROXY_NOTE,
    }
    shape_arr = lambda x: (np.full(shape, np.nan, np.float64) if x is None
                           else np.asarray(x, np.float64))
    elev = np.asarray(elev, np.float64)
    mean3 = shape_arr(mean3)
    gx = shape_arr(gx)
    gy = shape_arr(gy)
    u = shape_arr(u)
    v = shape_arr(v)
    rh = shape_arr(rh)
    t850 = shape_arr(t850)
    t500 = shape_arr(t500)
    li = shape_arr(li)
    cape = shape_arr(cape)
    pwat = shape_arr(pwat)
    cin = shape_arr(cin)
    if not np.isfinite(elev).any():
        out["null_reason"] = "no_land_cells_in_domain"
        return out
    if not (np.isfinite(u).any() and np.isfinite(v).any()):
        out["null_reason"] = "wind_fields_missing"
        return out
    if not np.isfinite(rh).any():
        out["null_reason"] = "humidity_fields_missing"
        return out

    upslope = u * gx + v * gy
    elev_gate = np.isfinite(mean3) & (mean3 >= float(cfg["min_mean_elev_m"]))
    rh_gate = _ramp(rh, float(cfg["rh_min"]), float(cfg["rh_full"]))

    # stabilita' verticale: proxy dichiarato, in ordine di disponibilita'
    dt = t850 - t500
    stab_proxy = None
    stab_gate = np.ones(shape, np.float64)
    stab_applied = False
    if _nanfrac(dt) >= 0.02 and np.isfinite(dt).sum() >= 16:
        stab_proxy = "t850_minus_t500"
        stab_gate = _ramp(dt, float(cfg["stability_min_k"]),
                          float(cfg["stability_full_k"]))
        stab_applied = True
    elif _nanfrac(li) >= 0.02 and np.isfinite(li).sum() >= 16:
        stab_proxy = "lifted_index"
        # LI piu' basso = piu' instabile = piu' favorevole
        stab_gate = 1.0 - _ramp(li, float(cfg["li_full"]), float(cfg["li_max"]))
        stab_applied = True
    elif _nanfrac(cape) >= 0.02 and np.isfinite(cape).sum() >= 16:
        stab_proxy = "cape"
        stab_gate = _ramp(cape, 0.0, float(cfg["cape_full_jkg"]))
        stab_applied = True
    gate = np.where(elev_gate & np.isfinite(upslope),
                    rh_gate * stab_gate, 0.0)
    gate = np.where(np.isfinite(gate), gate, 0.0)

    up_pos = np.maximum(np.where(np.isfinite(upslope), upslope, 0.0), 0.0)
    down_pos = np.maximum(np.where(np.isfinite(upslope), -upslope, 0.0), 0.0)
    f_up = _ramp(up_pos, float(cfg["upslope_min_ms"]),
                 float(cfg["upslope_ref_ms"]))
    f_lee = _ramp(down_pos, float(cfg["downslope_min_ms"]),
                  float(cfg["downslope_ref_ms"]))
    rate_up = float(cfg["growth_rate_per_h"]) * f_up * gate
    rate_lee = float(cfg["lee_decay_rate_per_h"]) * f_lee * gate

    up_f = upslope[np.isfinite(upslope) & (elev_gate)]
    spd = np.hypot(u, v)
    spd_f = spd[np.isfinite(spd)]
    pwat_f = pwat[np.isfinite(pwat)]
    cin_f = cin[np.isfinite(cin)]
    out.update({
        "applied": True,
        "elev": elev, "mean3": mean3, "gx": gx, "gy": gy,
        "u": u, "v": v, "upslope": upslope,
        "rh_gate": rh_gate, "stab_gate": stab_gate, "elev_gate": elev_gate,
        "gate": gate, "f_up": f_up, "f_lee": f_lee,
        "rate_up": rate_up.astype(np.float32),
        "rate_lee": rate_lee.astype(np.float32),
        "stability_proxy": stab_proxy,
        "stability_gate_applied": bool(stab_applied),
        "stability_note": (None if stab_applied else
                           "stability_fields_missing_gate_not_applied"),
        "humidity_proxy": (meta or {}).get("humidity_proxy") or "rh850",
        "wind_level": (meta or {}).get("wind_level") or cfg["wind_level"],
        "pwat_available": bool(pwat_f.size > 0),
        "pwat_median_mm": (round(float(np.median(pwat_f)), 2)
                           if pwat_f.size else None),
        "cin_available": bool(cin_f.size > 0),
        "pwat_used_as_gate": False,
        "cin_used_as_gate": False,
        "wind": {
            "u_mean": _r(np.nanmean(u) if np.isfinite(u).any() else None, 3),
            "v_mean": _r(np.nanmean(v) if np.isfinite(v).any() else None, 3),
            "speed_mean": _r(np.nanmean(spd_f) if spd_f.size else None, 3),
            "dir_mean_deg": _r((math.degrees(math.atan2(
                -float(np.nanmean(u)), -float(np.nanmean(v)))) + 360.0) % 360.0
                if np.isfinite(u).any() and np.isfinite(v).any() else None, 1),
        },
        "upslope_ms": {
            "mean": _r(np.mean(up_f) if up_f.size else None, 5),
            "p50": _r(np.percentile(up_f, 50) if up_f.size else None, 5),
            "p90": _r(np.percentile(up_f, 90) if up_f.size else None, 5),
            "p99": _r(np.percentile(up_f, 99) if up_f.size else None, 5),
            "max": _r(np.max(up_f) if up_f.size else None, 5),
            "min": _r(np.min(up_f) if up_f.size else None, 5),
        },
        "pixels_elevation": int(np.isfinite(elev).sum()),
        "pixels_elev_gate": int(elev_gate.sum()),
        "pixels_rh_gate": int((elev_gate & (rh_gate > 0)).sum()),
        "pixels_stab_gate": int((elev_gate & (stab_gate > 0)).sum()),
        "pixels_gated": int((gate > 0).sum()),
        "pixels_rate_up": int((rate_up > 0).sum()),
        "pixels_rate_lee": int((rate_lee > 0).sum()),
        "meta": dict(meta or {}),
    })
    return out


def _r(x, nd=4):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, nd)


def _public_params(cfg):
    keys = (
        "wind_level", "min_mean_elev_m", "rh_min", "rh_full",
        "stability_min_k", "stability_full_k", "li_max", "li_full",
        "cape_full_jkg", "upslope_min_ms", "upslope_ref_ms",
        "downslope_min_ms", "downslope_ref_ms", "growth_rate_per_h",
        "lee_decay_rate_per_h", "max_step_growth_frac",
        "max_step_decay_frac", "max_growth_factor", "lee_floor_frac",
        "max_mass_growth_frac", "rain_min_mmh", "grid_file",
        "env_points_file", "env_metadata_file", "env_time_reference",
    )
    out = {}
    for k in keys:
        v = cfg.get(k)
        if isinstance(v, float):
            out[k] = round(v, 6)
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# prepare: raster radar + DEM + ambiente NWP -> contesto statico
# ---------------------------------------------------------------------------
def prepare(rd, config, valid_ms, warnings=None):
    """Precalcola il contesto stau sul raster nativo. Ritorna dict."""
    cfg = config_for(config)
    ctx = {"schema": SCHEMA, "enabled": bool(cfg["enabled"]),
           "applied": False, "null_reason": None, "status": STATUS,
           "params": _public_params(cfg), "limits": LIMITS,
           "reference": REFERENCE, "proxy_note": PROXY_NOTE}
    if not cfg["enabled"]:
        ctx["null_reason"] = "disabled_by_config"
        return ctx
    grid = orography_mod.load_grid(cfg["grid_file"])
    if grid is None:
        ctx["null_reason"] = "orography_grid_missing"
        return ctx
    env, reason = env_at(valid_ms, cfg)
    if env is None:
        ctx["null_reason"] = reason or "env_unavailable"
        return ctx
    lon, lat = orography_mod.pixel_lonlat(rd)
    elev = orography_mod.sample_bilinear(grid, lon, lat)
    dx, dy = orography_mod.pixel_size_m(rd, lat)
    from scipy import ndimage
    fin = np.isfinite(elev)
    if not fin.any():
        ctx["null_reason"] = "no_land_cells_in_domain"
        return ctx
    filled = np.where(fin, elev, np.nanmean(elev[fin]))
    mean3 = ndimage.uniform_filter(filled, size=3, mode="nearest")
    gx = ndimage.sobel(filled, axis=1, mode="nearest") / (8.0 * dx)
    gy = ndimage.sobel(filled, axis=0, mode="nearest") / (8.0 * dy)

    def _grid(vals):
        if vals is None:
            return np.full(elev.shape, np.nan, dtype=np.float64)
        if not np.isfinite(vals).any():
            return np.full(elev.shape, np.nan, dtype=np.float64)
        idx, w = orography_mod._interp_weights(
            lat, lon, env["lat"], env["lon"], cfg["idw_neighbors"],
            cfg["idw_max_km"])
        return orography_mod._interp_field(vals, idx, w).reshape(elev.shape)

    u = _grid(env["u"])
    v = _grid(env["v"])
    rh = _grid(env["rh"])
    t850 = _grid(env["t850"])
    t500 = _grid(env["t500"])
    li = _grid(env["li"])
    cape = _grid(env["cape"])
    pwat = _grid(env["pwat"])
    cin = _grid(env["cin"])
    meta = {
        "hour_index": env["hour_index"],
        "points_used": env["points_used"],
        "dataset_generated_at": env["dataset_generated_at"],
        "age_min": env["age_min"],
        "time_base": env["time_base"],
        "wind_level": env["wind_level"],
        "wind_variable": env["wind_variable"],
        "humidity_proxy": env["humidity_proxy"],
        "env_points_file": cfg["env_points_file"],
        "env_metadata_file": cfg["env_metadata_file"],
        "grid_file": cfg["grid_file"],
    }
    out = build_context(elev=elev, mean3=mean3, gx=gx, gy=gy, u=u, v=v,
                        rh=rh, t850=t850, t500=t500, li=li, cape=cape,
                        pwat=pwat, cin=cin, cfg=cfg, meta=meta)
    out["params"] = _public_params(cfg)
    out["enabled"] = True
    return out


# ---------------------------------------------------------------------------
# applicazione a passi lungo i lead
# ---------------------------------------------------------------------------
def init_state():
    return {"factor": None, "prev_lead": None, "steps": 0}


def step(field, domain, lead_min, state, ctx, cfg, skip=False):
    """Un passo (lead) dello stau: aggiorna il fattore cumulato e il campo.

    Ritorna (nuovo_campo, statistiche_del_passo). Non modifica `field`.
    """
    cfg = dict(DEFAULTS, **(cfg or {}))
    base = np.asarray(field, dtype=np.float32)
    dom = np.asarray(domain, dtype=bool)
    if not ctx or not ctx.get("applied"):
        return field, {"applied": False,
                       "null_reason": (ctx or {}).get("null_reason")
                       or "not_applied"}
    if skip:
        if state is not None:
            state["prev_lead"] = int(lead_min)
        return field, {"applied": False, "null_reason": "first_lead_observed",
                       "lead_min": int(lead_min)}
    if base.shape != ctx["rate_up"].shape:
        return field, {"applied": False, "null_reason": "shape_mismatch",
                       "lead_min": int(lead_min)}
    prev = state.get("prev_lead") if state is not None else None
    if prev is not None and int(lead_min) > int(prev):
        dt_min = int(lead_min) - int(prev)
    else:
        dt_min = 5
    if state is not None:
        state["prev_lead"] = int(lead_min)
        state["steps"] = int(state.get("steps") or 0) + 1
    dt_h = dt_min / 60.0
    scale_dt = dt_min / 5.0

    finite = np.isfinite(base)
    rain_min = float(cfg["rain_min_mmh"])
    rain_mask = dom & finite & (base >= rain_min)
    factor = state.get("factor") if state is not None else None
    if factor is None or np.shape(factor) != base.shape:
        factor = np.ones(base.shape, dtype=np.float64)
    else:
        factor = np.asarray(factor, dtype=np.float64)

    rate_up = np.asarray(ctx["rate_up"], dtype=np.float64)
    rate_lee = np.asarray(ctx["rate_lee"], dtype=np.float64)
    inc = (rate_up - rate_lee) * dt_h
    cap_g = float(cfg["max_step_growth_frac"]) * scale_dt
    cap_d = float(cfg["max_step_decay_frac"]) * scale_dt
    step_capped = (inc > cap_g) | (inc < -cap_d)
    inc = np.clip(inc, -cap_d, cap_g)
    inc = np.where(rain_mask, inc, 0.0)
    new_factor = factor * np.exp(inc)
    new_factor = np.where(rain_mask, new_factor, 1.0)
    max_f = float(cfg["max_growth_factor"])
    floor_f = float(cfg["lee_floor_frac"])
    hit_max = rain_mask & (new_factor > max_f)
    hit_floor = rain_mask & (new_factor < floor_f)
    new_factor = np.clip(new_factor, floor_f, max_f)
    new_factor = np.where(rain_mask, new_factor, 1.0)

    out = base.astype(np.float64)
    out = np.where(rain_mask, out * new_factor, out)
    out = np.where(dom & finite, out, base)

    # tetto di massa: la crescita positiva totale non supera max_mass_growth_frac
    mass_base = float(np.sum(base[dom & finite], dtype=np.float64))
    pos = dom & finite & (out > base + 1e-9)
    extra = float(np.sum(out[pos] - base[pos], dtype=np.float64)) if pos.any() else 0.0
    allowed = float(cfg["max_mass_growth_frac"]) * mass_base
    mass_scale = 1.0
    if extra > allowed > 0.0 and extra > 0.0:
        mass_scale = allowed / extra
        grow_delta = np.where(pos, out - base, 0.0) * mass_scale
        out = np.where(pos, base + grow_delta, out)
        new_factor = np.where(pos, 1.0 + (new_factor - 1.0) * mass_scale,
                              new_factor)
        extra = float(np.sum(out[pos] - base[pos], dtype=np.float64))
    out = np.where(dom & finite, np.maximum(out, 0.0), base).astype(
        np.float32)
    if state is not None and isinstance(state, dict):
        state["factor"] = new_factor.astype(np.float32)

    changed = dom & finite & (np.abs(out.astype(np.float64) - base) > 1e-9)
    grown = dom & finite & (out.astype(np.float64) > base + 1e-9)
    decayed = dom & finite & (out.astype(np.float64) < base - 1e-9)
    mass_after = float(np.sum(out[dom & finite], dtype=np.float64))
    d = out.astype(np.float64) - base
    stats = {
        "applied": True,
        "lead_min": int(lead_min),
        "dt_min": int(dt_min),
        "pixels_rain": int(rain_mask.sum()),
        "pixels_gated_rain": int((rain_mask & (ctx["gate"] > 0)).sum()),
        "pixels_changed": int(changed.sum()),
        "pixels_grown": int(grown.sum()),
        "pixels_decayed": int(decayed.sum()),
        "pixels_capped_growth": int(hit_max.sum()),
        "pixels_step_capped": int((step_capped & rain_mask).sum()),
        "pixels_floor_lee": int(hit_floor.sum()),
        "factor_max": _r(float(new_factor[rain_mask].max())
                         if rain_mask.any() else 1.0, 4),
        "factor_min": _r(float(new_factor[rain_mask].min())
                         if rain_mask.any() else 1.0, 4),
        "factor_mean_grown": _r(float(new_factor[grown].mean())
                                if grown.any() else None, 4),
        "delta_mean_mm_h": _r(float(d[changed].mean()) if changed.any() else 0.0, 4),
        "delta_max_mm_h": _r(float(d[changed].max()) if changed.any() else 0.0, 4),
        "delta_min_mm_h": _r(float(d[changed].min()) if changed.any() else 0.0, 4),
        "mass_before": _r(mass_base, 3),
        "mass_after": _r(mass_after, 3),
        "mass_delta_frac": _r((mass_after - mass_base) / mass_base
                              if mass_base > 0 else 0.0, 5),
        "mass_cap_scale": _r(mass_scale, 5),
        "mass_cap_applied": bool(mass_scale < 1.0),
        "null_reason": None,
    }
    return out, stats


def summarize(ctx, lead_stats=None):
    """Blocco JSON da pubblicare (senza array)."""
    if not ctx:
        return {"schema": SCHEMA, "enabled": False, "applied": False,
                "null_reason": "not_prepared", "status": STATUS}
    lead_stats = dict(lead_stats or {})
    out = {
        "schema": SCHEMA,
        "status": STATUS,
        "mode": "experimental_stepwise_orographic_stau",
        "enabled": bool(ctx.get("enabled")),
        "applied": False,
        "null_reason": ctx.get("null_reason"),
        "method": ("crescita/decadimento moltiplicativi a passi lungo i lead "
                   "sul campo trasportato (fonte idrica = campo radar); "
                   "forzante = vento NWP in quota . gradiente DEM"),
        "formula": ("inc = clip((growth_rate*f_up - lee_decay*f_lee)*gate*dt, "
                    "-cap_d*dt/5, +cap_g*dt/5); F_L = clip(F_{L-1}*exp(inc), "
                    "lee_floor, max_growth); campo_L = campo_trasportato_L * F_L "
                    "solo dove pioggia_L >= rain_min_mmh; tetto di massa"),
        "proxy_note": PROXY_NOTE,
        "params": ctx.get("params"),
        "limits": ctx.get("limits") or LIMITS,
        "reference": ctx.get("reference") or REFERENCE,
        "applied_to": ("transported_field_after_hf_decay_per_lead_before_"
                       "spectral_and_ensemble"),
    }
    if ctx.get("applied"):
        out["inputs"] = {
            "wind_level": ctx.get("wind_level"),
            "wind_proxy": "nwp_best_match_wind_%shPa" % ctx.get("wind_level"),
            "humidity_proxy": ctx.get("humidity_proxy"),
            "stability_proxy": ctx.get("stability_proxy"),
            "stability_gate_applied": bool(ctx.get("stability_gate_applied")),
            "stability_note": ctx.get("stability_note"),
            "pwat_available": bool(ctx.get("pwat_available")),
            "pwat_median_mm": ctx.get("pwat_median_mm"),
            "pwat_used_as_gate": bool(ctx.get("pwat_used_as_gate")),
            "cin_available": bool(ctx.get("cin_available")),
            "cin_used_as_gate": bool(ctx.get("cin_used_as_gate")),
            "env_held_constant_over_horizon": True,
            "env": ctx.get("meta"),
        }
        out["wind"] = ctx.get("wind")
        out["upslope_ms"] = ctx.get("upslope_ms")
        out["gates"] = {
            "pixels_elevation": ctx.get("pixels_elevation"),
            "pixels_elev_gate": ctx.get("pixels_elev_gate"),
            "pixels_rh_gate": ctx.get("pixels_rh_gate"),
            "pixels_stab_gate": ctx.get("pixels_stab_gate"),
            "pixels_gated": ctx.get("pixels_gated"),
            "pixels_rate_up": ctx.get("pixels_rate_up"),
            "pixels_rate_lee": ctx.get("pixels_rate_lee"),
        }
    out["per_lead"] = {
        str(k): {kk: vv for kk, vv in v.items()}
        for k, v in sorted(lead_stats.items(), key=lambda kv: int(kv[0]))
    }
    applied_leads = [v for v in lead_stats.values() if v.get("applied")]
    out["applied"] = bool(ctx.get("applied") and applied_leads)
    if ctx.get("applied") and not applied_leads:
        out["null_reason"] = "no_lead_applied"
    off = [lead_stats[l] for l in (15, 30, 60) if l in lead_stats
           and lead_stats[l].get("applied")]
    if off:
        out["delta_mean_mm_h"] = _r(float(np.mean(
            [s["delta_mean_mm_h"] for s in off])), 4)
        out["delta_max_mm_h"] = _r(float(np.max(
            [s["delta_max_mm_h"] for s in off])), 4)
        out["pixels_changed_max"] = int(max(
            s["pixels_changed"] for s in off))
        out["cells_corrected"] = out["pixels_changed_max"]
        out["delta_mean_scope"] = (
            "media del delta sui soli pixel cambiati, mediata sui lead "
            "ufficiali 15/30/60; delta_max_mm_h = massimo sui lead ufficiali")
    return out
