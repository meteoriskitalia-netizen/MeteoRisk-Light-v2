# -*- coding: utf-8 -*-
"""Check pilota: confronto Hs Open-Meteo Marine (best_match) vs boe ISPRA RON.

Fonte osservativa (accesso pubblico verificato il 2026-12-30):
  * ISPRA RON Linked Open Data - endpoint SPARQL https://dati.isprambiente.it/sparql
    (16 stazioni con coordinate; 314 mesi 1989-07..2023-10; licenza CC BY 4.0);
  * file mensili CSV semicolon: https://rep.isprambiente.it/file/ron/<slug>_wave_<YYYYMM>.csv
    colonne UTC;Hm0;Dir;Tm;Tp (Hm0 = altezza significativa Hs in metri, passo 30 min).
  * Modello: Open-Meteo Marine historical API
    https://marine-api.open-meteo.com/v1/marine (CC BY 4.0), modello best_match,
    `start_date`/`end_date`, `cell_selection=sea`.

Metodo dichiarato:
  * la cella del modello e' quella restituita da Open-Meteo per le coordinate
    della boa (lat/lon della risposta, non del punto richiesto);
  * le osservazioni a 30 min sono medie orarie su HH:00 e HH:30 (se una manca
    si usa l'altra; nessun nullo diventa zero);
  * confronto appaiato per ora UTC; metriche: n, bias (modello - boa), MAE,
    RMSE, correlazione di Pearson, medie, massimi.
  * NON e' una validazione operativa del forecast in tempo reale: e' un check
    pilota su dati storici (il modello Open-Meteo storico puo' differire dalla
    run operativa; la RON LOD si ferma a 2023-10).

Solo stdlib. Uso:
  python scripts/marine/validate_ron.py \
      --stations "La Spezia,Monopoli,Ponza,Alghero" \
      --months 2023-01,2023-10 --out docs/MARE_VALIDAZIONE_RON.json
"""
import argparse
import calendar
import csv
import io
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

USER_AGENT = "MeteoRisk-Light-v2/1.0 (marine validation pilot; Open-Meteo CC BY 4.0; ISPRA RON CC BY 4.0)"
RON_BASE = "https://rep.isprambiente.it/file/ron/"
OPEN_METEO_URL = "https://marine-api.open-meteo.com/v1/marine"

# 16 stazioni RON: nome -> (slug URL file CSV, lat, lon).
# Coordinate dalle istanze Platform della RON LOD (SPARQL, 2026-12-30); lo slug
# e' quello dei file rep.isprambiente.it (La Spezia e Mazara del Vallo con '-').
RON_STATIONS = {
    "Alghero": ("alghero", 40.549, 8.107),
    "Ancona": ("ancona", 43.832, 13.71),
    "Cagliari": ("cagliari", 39.115, 9.405),
    "Catania": ("catania", 37.44, 15.147),
    "Cetraro": ("cetraro", 39.453, 15.918),
    "Civitavecchia": ("civitavecchia", 42.0, 11.777),
    "Crotone": ("crotone", 39.024, 17.22),
    "La Spezia": ("la-spezia", 43.929, 9.828),
    "Mazara del Vallo": ("mazara-del-vallo", 37.518, 12.533),
    "Monopoli": ("monopoli", 40.975, 17.378),
    "Ortona": ("ortona", 42.407, 14.537),
    "Palermo": ("palermo", 38.258, 13.333),
    "Ponza": ("ponza", 40.867, 12.95),
    "Ragusa": ("ragusa", 36.7224, 14.5239),
    "Siniscola": ("siniscola", 40.617, 9.892),
    "Venezia": ("venezia", 44.967, 12.633),
}


def ron_csv_url(station, month):
    """URL del CSV mensile RON. `month` = 'YYYY-MM'."""
    if station not in RON_STATIONS:
        raise KeyError("stazione RON sconosciuta: %s" % station)
    slug = RON_STATIONS[station][0]
    return "%s%s_wave_%s.csv" % (RON_BASE, slug, month.replace("-", ""))


def parse_ron_csv(text):
    """Ritorna lista di dict {t: 'YYYY-MM-DDTHH:MM:SSZ', hs: float|None, dir, tm, tp}."""
    out = []
    rd = csv.reader(io.StringIO(text), delimiter=";")
    header = next(rd, None)
    if not header or len(header) < 2:
        raise ValueError("CSV RON senza intestazione attesa UTC;Hm0;Dir;Tm;Tp")
    for row in rd:
        if len(row) < 2:
            continue
        if len(row) < 5:
            row = row + [""] * (5 - len(row))
        try:
            dt = datetime.strptime(row[0].strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue

        def num(s):
            s = s.strip()
            if s == "" or s.lower() in ("nan", "na", "n.d.", "null"):
                return None
            try:
                v = float(s)
            except ValueError:
                return None
            return None if (v != v or math.isinf(v)) else v

        out.append({
            "t": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ts": dt.timestamp(),
            "hs": num(row[1]),
            "dir": num(row[2]),
            "tm": num(row[3]),
            "tp": num(row[4]),
        })
    return out


def hourly_obs(observations):
    """Medie orarie (HH:00, HH:30) delle osservazioni a 30 min; chiave 'YYYY-MM-DDTHH:00'."""
    by = {}
    for o in observations:
        if o.get("hs") is None:
            continue
        t = o["t"]
        if t.endswith(":30:00Z"):
            key = t[:13] + ":00"
            by.setdefault(key, {}).setdefault("half", []).append(o["hs"])
        elif t.endswith(":00:00Z"):
            key = t[:13] + ":00"
            by.setdefault(key, {}).setdefault("hour", []).append(o["hs"])
    out = {}
    for key, d in by.items():
        vals = (d.get("hour") or []) + (d.get("half") or [])
        if vals:
            out[key] = sum(vals) / len(vals)
    return out


def metrics(pairs):
    """pairs = lista di (modello, osservazione). Ritorna dict metriche (None se n==0)."""
    n = len(pairs)
    if n == 0:
        return {"n": 0}
    diffs = [m - o for m, o in pairs]
    mo = sum(o for _, o in pairs) / n
    mm = sum(m for m, _ in pairs) / n
    bias = sum(diffs) / n
    mae = sum(abs(d) for d in diffs) / n
    rmse = math.sqrt(sum(d * d for d in diffs) / n)
    cov = sum((m - mm) * (o - mo) for m, o in pairs)
    vm = sum((m - mm) ** 2 for m, _ in pairs)
    vo = sum((o - mo) ** 2 for _, o in pairs)
    r = cov / math.sqrt(vm * vo) if vm > 0 and vo > 0 else None
    return {
        "n": n,
        "bias_m": round(bias, 3),
        "mae_m": round(mae, 3),
        "rmse_m": round(rmse, 3),
        "r": round(r, 3) if r is not None else None,
        "obs_mean_m": round(mo, 3),
        "mod_mean_m": round(mm, 3),
        "obs_max_m": round(max(o for _, o in pairs), 3),
        "mod_max_m": round(max(m for m, _ in pairs), 3),
    }


def align(observations, om_times, om_values):
    """Coppie (modello, boa) ora per ora sui timestamp comuni non nulli."""
    obs_h = hourly_obs(observations)
    pairs = []
    for t, v in zip(om_times, om_values):
        if v is None:
            continue
        key = t[:13] + ":00"
        if key in obs_h:
            pairs.append((float(v), float(obs_h[key])))
    return pairs


def _get(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_ron(station, month, timeout=90):
    url = ron_csv_url(station, month)
    return url, parse_ron_csv(_get(url, timeout).decode("utf-8", "replace"))


def fetch_openmeteo(lat, lon, start_date, end_date, model="best_match", timeout=90):
    params = {
        "latitude": "%.4f" % lat, "longitude": "%.4f" % lon,
        "hourly": "wave_height", "start_date": start_date, "end_date": end_date,
        "timezone": "UTC", "cell_selection": "sea", "models": model,
    }
    url = OPEN_METEO_URL + "?" + urllib.parse.urlencode(params)
    d = json.loads(_get(url, timeout).decode("utf-8"))
    h = d.get("hourly") or {}
    return url, d.get("latitude"), d.get("longitude"), h.get("time") or [], h.get("wave_height") or []


def compare_station_month(station, month, timeout=90, model="best_match"):
    """Confronto reale per stazione+mese (rete). Ritorna dict esito o errore."""
    if station not in RON_STATIONS:
        raise KeyError(station)
    lat, lon = RON_STATIONS[station][1], RON_STATIONS[station][2]
    y, m = month.split("-")
    last = calendar.monthrange(int(y), int(m))[1]
    out = {"station": station, "month": month, "station_lat": lat, "station_lon": lon,
           "model": model, "ron_url": ron_csv_url(station, month)}
    try:
        url, obs = fetch_ron(station, month, timeout)
        out["ron_url"] = url
        out["ron_rows"] = len(obs)
        out["ron_valid_hs"] = sum(1 for o in obs if o["hs"] is not None)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as exc:
        out["error"] = "ron: %s" % str(exc)[:160]
        return out
    try:
        om_url, glat, glon, times, vals = fetch_openmeteo(
            lat, lon, "%s-01" % month, "%s-%02d" % (month, last), model=model, timeout=timeout)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as exc:
        out["error"] = "open-meteo: %s" % str(exc)[:160]
        return out
    out["om_url"] = om_url
    out["om_grid"] = [glat, glon]
    out["om_hours"] = len(times)
    pairs = align(obs, times, vals)
    out["metrics"] = metrics(pairs)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check pilota Hs modello vs boa ISPRA RON")
    ap.add_argument("--stations", default="La Spezia,Monopoli,Ponza,Alghero")
    ap.add_argument("--months", default="2023-01,2023-10")
    ap.add_argument("--out", default="")
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--model", default="best_match")
    args = ap.parse_args(argv)
    stations = [s.strip() for s in args.stations.split(",") if s.strip()]
    months = [m.strip() for m in args.months.split(",") if m.strip()]
    results = []
    for name in stations:
        if name not in RON_STATIONS:
            print("[ERRORE] stazione sconosciuta: %s" % name, file=sys.stderr)
            return 2
    for month in months:
        for name in stations:
            r = compare_station_month(name, month, timeout=args.timeout, model=args.model)
            results.append(r)
            mm = r.get("metrics") or {}
            if r.get("error"):
                print("[ERR] %-16s %s: %s" % (name, month, r["error"]))
            else:
                print("[OK] %-16s %s: n=%d bias=%+.3f MAE=%.3f RMSE=%.3f r=%s (boa %.3f m, modello %.3f m)"
                      % (name, month, mm.get("n", 0), mm.get("bias_m", 0), mm.get("mae_m", 0),
                         mm.get("rmse_m", 0), mm.get("r"), mm.get("obs_mean_m", 0), mm.get("mod_mean_m", 0)))
    ok_n = sum(1 for r in results if "error" not in r)
    print("[RIEPILOGO] %d/%d confronti riusciti" % (ok_n, len(results)))
    if args.out:
        doc = {
            "schema": "meteorisk.marine_ron_validation/1",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "method": ("confronto appaiato orario UTC: Open-Meteo Marine historical API "
                       "(best_match) vs boa ISPRA RON (Hm0, medie orarie da HH:00 e HH:30)"),
            "sources": {
                "ron": "ISPRA RON Linked Open Data - https://dati.isprambiente.it/sparql - CC BY 4.0",
                "model": "Open-Meteo Marine API - https://open-meteo.com/ - CC BY 4.0",
            },
            "results": results,
        }
        d = os.path.dirname(os.path.abspath(args.out))
        if d:
            os.makedirs(d, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print("[OK] scritto %s" % args.out)
    return 0 if ok_n else 2


if __name__ == "__main__":
    sys.exit(main())
