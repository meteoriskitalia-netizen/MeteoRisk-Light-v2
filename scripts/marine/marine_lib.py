# -*- coding: utf-8 -*-
"""Logica PURA del dominio mare (nessuna rete, nessun file): usata da
`fetch_marine.py`, dai test e documentata come contratto degli output.

Contenuti:
  * schema `meteorisk.marine/1` (serie orarie di 64 punti offshore, 11
    variabili, 7 giorni, UTC con timezone di visualizzazione Europe/Rome);
  * classi Douglas/WMO (9 classi da "calmo" a "tempestoso");
  * regola episodi mareggiata (SCELTA INGEGNERISTICA, non allerta ufficiale):
      - episodio = ore contigue con Hs >= 2,5 m;
      - `mareggiata`: episodio con durata >= 6 ore;
      - `forte`:      episodio con >= 3 ore contigue con Hs >= 4,0 m;
      - `estremo`:    episodio con >= 3 ore contigue con Hs >= 6,0 m;
    la classe di un episodio e' la piu' alta raggiunta;
  * summary leggero `meteorisk.marine_summary/1` (valori correnti, max 7 gg,
    classe Douglas, episodi) con i tempi come ore da `time_start`.

Nessun valore mancante viene sostituito con zero: `None` -> `null` e la UI
mostra "n.d.".
"""
import os
import sys
from datetime import datetime, timedelta, timezone

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from quality import status_contract as _status_contract  # noqa: E402

SCHEMA = "meteorisk.marine/1"
SUMMARY_SCHEMA = "meteorisk.marine_summary/1"
MAP_SCHEMA = "meteorisk.marine_map/1"

TIMEZONE = "Europe/Rome"
SOURCE = "Open-Meteo Marine API (best_match)"
MODELS_NOTE = ("Griglia ~0,083 gradi (~8 km), modello best_match (MFWAM/SMOC via "
               "Copernicus Marine e provider associati): stima da modello, non osservazione")
ATTRIBUTION = ("Weather data by Open-Meteo.com (CC BY 4.0); modelli Météo-France "
               "MFWAM/SMOC via Copernicus Marine")
DISCLAIMER = ("Stime automatiche da modello marino a fini informativi: NON è un "
              "bollettino di allerta. Per la navigazione e l'emergenza rivolgersi "
              "alle autorità (Guardia Costiera, Protezione Civile).")

# Dichiarazione unica (pagina /mare/, manifest marine_map.json e marine_layers.json,
# docs/MARE_MAP.md): il servizio MeteoHub non pubblica il datum del livello mare
# SHYFEM ne' nella GetCapabilities ne' nel bundle; la verifica e' del 2026-12-30
# (vedi work_mare_c4/evidence e docs/MARE_MAP.md sezione 9).
DATUM_SHYFEM = "non_dichiarato_dal_servizio"
DATUM_SHYFEM_NOTE = ("Livello del mare SHYFEM: datum NON dichiarato dal servizio "
                     "(assente da GetCapabilities WMS e bundle); valori informativi, non "
                     "confrontabili con lo zero mareografico locale (es. ZMPS di Venezia) "
                     "ne' con soglie regionali di marea. Non genera episodi.")
# Limite di fonte misurato il 2026-12-30: la GetCapabilities pubblica solo 96 passi
# orari WW3 (28/12 01Z..01/01 00Z, ~23 h di passato) e 73 passi SHYFEM (30/12 00Z..
# 02/01 00Z); un TIME fuori elenco risponde HTTP 400 (GWC Error): non estendibile.
HORIZON_NOTE = ("Limite di fonte: la GetCapabilities MeteoHub pubblica solo 96 passi "
                "orari WW3 (4 giorni di calendario, ~23 h di passato) e 73 passi SHYFEM "
                "(3 giorni). Un TIME fuori elenco risponde HTTP 400 (GWC Error): "
                "l'orizzonte non e' estendibile via WMS. Le ore future residue dipendono "
                "dall'ultima run pubblicata (per-layer hours_remaining_at_generation).")

# (chiave API Open-Meteo, chiave breve nel JSON, decimali)
VARIABLES = [
    ("wave_height", "hs", 2),
    ("wave_direction", "hdir", 0),
    ("wave_period", "hp", 1),
    ("wind_wave_height", "wwh", 2),
    ("wind_wave_direction", "wwdir", 0),
    ("wind_wave_period", "wwp", 1),
    ("swell_wave_height", "swh", 2),
    ("swell_wave_direction", "swdir", 0),
    ("swell_wave_period", "swp", 1),
    ("sea_surface_temperature", "sst", 1),
    ("sea_level_height_msl", "sl", 2),
]
API_VARS = [v[0] for v in VARIABLES]
KEYS = [v[1] for v in VARIABLES]
DECIMALS = {v[1]: v[2] for v in VARIABLES}
UNITS = {
    "hs": "m", "hdir": "deg", "hp": "s",
    "wwh": "m", "wwdir": "deg", "wwp": "s",
    "swh": "m", "swdir": "deg", "swp": "s",
    "sst": "C", "sl": "m (rispetto al livello medio globale del mare)",
}

# Douglas / WMO Code Table 3700 - 9 classi [limite inferiore, limite superiore)
# Intervalli usati: [min, max). Il limite esatto cade nella classe superiore
# (2,5 m = agitato, 4,0 m = molto agitato, 6,0 m = grosso).
DOUGLAS = [
    ("calmo", 0.0, 0.1),
    ("poco mosso", 0.1, 0.5),
    ("mosso", 0.5, 1.25),
    ("molto mosso", 1.25, 2.5),
    ("agitato", 2.5, 4.0),
    ("molto agitato", 4.0, 6.0),
    ("grosso", 6.0, 9.0),
    ("molto grosso", 9.0, 14.0),
    ("tempestoso", 14.0, None),
]
DOUGLAS_NAMES = [d[0] for d in DOUGLAS]
DOUGLAS_BOUNDS = [d[1] for d in DOUGLAS]

# Soglie degli episodi: SCELTA INGEGNERISTICA dichiarata, non allerta ufficiale.
# 2,5 m = soglia indicatore ISPRA "mareggiate"; 4 m e 6 m = confini Douglas e
# soglie regionali ricorrenti (Liguria/Toscana/Emilia-Romagna). 6 h e 3 h sono
# compromessi fra rumore del modello e reattivita'; nessuna durata e' ufficiale.
THRESHOLDS = {
    "mareggiata": {"hs_m": 2.5, "min_hours": 6},
    "forte": {"hs_m": 4.0, "min_hours": 3},
    "estremo": {"hs_m": 6.0, "min_hours": 3},
}
LEVELS = ["mareggiata", "forte", "estremo"]
LEVEL_RANK = {"mareggiata": 1, "forte": 2, "estremo": 3}
LEVEL_LABELS = {
    "mareggiata": "Mareggiata",
    "forte": "Mareggiata forte",
    "estremo": "Evento estremo (stima da modello)",
}


def douglas_class(hs):
    """Indice 0..8 della classe Douglas per Hs in metri; None se hs non valido."""
    if hs is None:
        return None
    try:
        v = float(hs)
    except (TypeError, ValueError):
        return None
    if v != v or v < 0:  # NaN o negativo
        return None
    for i, (_name, _lo, hi) in enumerate(DOUGLAS):
        if hi is None or v < hi:
            return i
    return len(DOUGLAS) - 1


def douglas_name(hs):
    idx = douglas_class(hs)
    return None if idx is None else DOUGLAS_NAMES[idx]


def _round_value(v, decimals):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    if decimals == 0:
        return int(round(f))
    return round(f, decimals)


def iso_utc(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_utc(text):
    """Epoch UTC da stringa ISO (accetta 'Z', offset e frazioni di secondo)."""
    s = str(text).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _last_sunday_0100_utc(year, month):
    """Ultima domenica del mese alle 01:00 UTC (regola UE per l'ora legale)."""
    d = datetime(year, month, 31, 1, 0, 0, tzinfo=timezone.utc)
    while d.weekday() != 6:  # 6 = domenica
        d -= timedelta(days=1)
    return d


def rome_offset_hours(epoch):
    """Offset di Europe/Rome da UTC: +1 (CET) o +2 (CEST).

    Regola UE in vigore dal 1996: ora legale dall'ultima domenica di marzo
    alle 01:00 UTC all'ultima domenica di ottobre alle 01:00 UTC. Si evita
    `zoneinfo` (su Windows richiede il pacchetto `tzdata`) e il risultato e'
    deterministico e verificabile (vedi test).
    """
    dt = datetime.fromtimestamp(int(epoch), tz=timezone.utc)
    start = _last_sunday_0100_utc(dt.year, 3)
    end = _last_sunday_0100_utc(dt.year, 10)
    return 2 if start <= dt < end else 1


def rome_day_key(epoch):
    """Giorno civile Europe/Rome ('YYYY-MM-DD') di un istante epoch UTC."""
    off = rome_offset_hours(epoch) * 3600
    return datetime.fromtimestamp(int(epoch) + off, tz=timezone.utc).strftime("%Y-%m-%d")


def haversine_km(lat1, lon1, lat2, lon2):
    import math
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _longest_run(values, threshold):
    """Lunghezza massima di ore consecutive con valore >= threshold (None rompe)."""
    best = cur = 0
    for v in values:
        if v is not None and v >= threshold:
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 0
    return best


def find_episodes(hs, times, hdir=None, hp=None, sl=None, point_meta=None,
                  thresholds=None):
    """Trova gli episodi mareggiata in una serie oraria Hs.

    `hs`, `hdir`, `hp`, `sl`: liste allineate a `times` (stringhe ISO UTC) di
    float/None. Ritorna una lista di dict ordinata per ora di inizio.
    """
    th = thresholds or THRESHOLDS
    meta = point_meta or {}
    n = len(hs)
    out = []
    i = 0
    while i < n:
        v = hs[i]
        if v is None or v < th["mareggiata"]["hs_m"]:
            i += 1
            continue
        j = i
        while j < n and hs[j] is not None and hs[j] >= th["mareggiata"]["hs_m"]:
            j += 1
        # gruppo contiguo [i, j) sopra soglia 2,5 m
        seg = hs[i:j]
        hours = j - i
        level = None
        if _longest_run(seg, th["estremo"]["hs_m"]) >= th["estremo"]["min_hours"]:
            level = "estremo"
        elif _longest_run(seg, th["forte"]["hs_m"]) >= th["forte"]["min_hours"]:
            level = "forte"
        elif hours >= th["mareggiata"]["min_hours"]:
            level = "mareggiata"
        if level is not None:
            # picco: primo massimo del gruppo
            pk_rel = max(range(hours), key=lambda k: seg[k])
            pk = i + pk_rel
            out.append({
                "point_id": meta.get("id"),
                "point": meta.get("name"),
                "zone": meta.get("zone"),
                "zone_name": meta.get("zone_name"),
                "level": level,
                "start": times[i],
                "end": times[j - 1],
                "hours": hours,
                "peak_hs": seg[pk_rel],
                "peak_time": times[pk],
                "peak_dir_deg": hdir[pk] if hdir is not None else None,
                "peak_period_s": hp[pk] if hp is not None else None,
                "peak_sl_m": sl[pk] if sl is not None else None,
            })
        i = j
    return out


def _prepare_point(resp, meta, zone_name, times_expected):
    hourly = resp.get("hourly") or {}
    times_raw = hourly.get("time")
    if not isinstance(times_raw, list):
        raise ValueError("punto %s: hourly.time mancante" % meta["name"])
    times = [iso_utc(t) for t in times_raw]
    if times_expected is not None and times != times_expected:
        raise ValueError("punto %s: asse temporale diverso dagli altri punti" % meta["name"])
    gl = resp.get("latitude")
    go = resp.get("longitude")
    if gl is None or go is None:
        raise ValueError("punto %s: griglia di modello mancante" % meta["name"])
    offset = haversine_km(meta["lat"], meta["lon"], float(gl), float(go))
    pt = {
        "id": meta["id"],
        "name": meta["name"],
        "zone": meta["zone"],
        "lat": meta["lat"],
        "lon": meta["lon"],
        "grid_lat": round(float(gl), 4),
        "grid_lon": round(float(go), 4),
        "offset_km": round(offset, 2),
    }
    for api_key, key, dec in VARIABLES:
        vals = hourly.get(api_key)
        if vals is None:
            vals = [None] * len(times)
        if len(vals) != len(times):
            raise ValueError("punto %s: serie %s di lunghezza %d != %d ore"
                             % (meta["name"], api_key, len(vals), len(times)))
        pt[key] = [_round_value(v, dec) for v in vals]
    return pt, times


def build_marine(payload, generated_at, points, zones):
    """Costruisce l'oggetto `meteorisk.marine/1` dalla risposta batch Open-Meteo.

    `payload`: lista di risposte (una per punto, nello stesso ordine di `points`).
    `generated_at`: stringa ISO UTC.
    """
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list) or len(payload) != len(points):
        raise ValueError("risposta batch: attesi %d punti, ricevuti %s"
                         % (len(points), len(payload) if isinstance(payload, list) else type(payload).__name__))
    zone_names = dict(zones)
    out_points = []
    times = None
    for meta, resp in zip(points, payload):
        if not isinstance(resp, dict):
            raise ValueError("punto %s: risposta non valida" % meta["name"])
        pt, times_pt = _prepare_point(resp, meta, zone_names.get(meta["zone"], meta["zone"]), times)
        if times is None:
            times = times_pt
        out_points.append(pt)
    if not times:
        raise ValueError("nessun istante nella risposta batch")

    events = []
    for pt in out_points:
        ev = find_episodes(
            pt["hs"], times, hdir=pt["hdir"], hp=pt["hp"], sl=pt["sl"],
            point_meta={"id": pt["id"], "name": pt["name"], "zone": pt["zone"],
                        "zone_name": zone_names.get(pt["zone"], pt["zone"])},
        )
        events.extend(ev)
    events.sort(key=lambda e: (e["start"], -e["peak_hs"], e["point_id"]))
    for e in events:
        e["peak_class"] = douglas_name(e["peak_hs"])

    zone_list = []
    for zid, zname in zones:
        zone_list.append({
            "id": zid,
            "name": zname,
            "points": [p["id"] for p in out_points if p["zone"] == zid],
        })

    return {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "timezone": TIMEZONE,
        "time_start": times[0],
        "time_end": times[-1],
        "hours": len(times),
        "source": SOURCE,
        "models_note": MODELS_NOTE,
        "attribution": ATTRIBUTION,
        "disclaimer": DISCLAIMER,
        "units": UNITS,
        "thresholds": THRESHOLDS,
        "thresholds_note": ("Regola ingegneristica dichiarata, non allerta ufficiale: "
                            "mareggiata = Hs >= 2,5 m per >= 6 h; forte = Hs >= 4 m per >= 3 h; "
                            "estremo = Hs >= 6 m per >= 3 h"),
        "douglas": DOUGLAS_NAMES,
        "douglas_bounds_m": DOUGLAS_BOUNDS,
        "zones": zone_list,
        "points": out_points,
        "events": events,
        # 1.3.2.30 - G3/G4: contratto data_status + fallback (additivo).
        "fallback": _status_contract.build_fallback(False),
        "data_status": _status_contract.build_data_status(
            "marine_forecast", source_status="OK", evaluated_at=generated_at,
            fallback_active=False, source_slot=generated_at,
            reliability_doc=_status_contract.load_reliability()),
    }


def _now_index(time_start, hours, now_epoch):
    start = parse_iso_utc(time_start)
    idx = int((now_epoch - start) // 3600)
    if idx < 0:
        idx = 0
    if idx > hours - 1:
        idx = hours - 1
    return idx


def build_summary(marine, now_epoch):
    """Riepilogo leggero `meteorisk.marine_summary/1` da `meteorisk.marine/1`.

    I tempi di punti ed eventi sono indici di ora da `time_start` (0..hours-1):
    riduce il peso senza perdere informazione (l'asse e' orario continuo UTC).
    """
    zones = marine["zones"]
    points = marine["points"]
    start_iso = marine["time_start"]
    hours = int(marine["hours"])
    start_epoch = parse_iso_utc(start_iso)
    now_idx = _now_index(start_iso, hours, now_epoch)
    now_iso = iso_utc(start_epoch + now_idx * 3600)

    def hour_index(iso):
        return int((parse_iso_utc(iso) - start_epoch) // 3600)

    # Coordinate per marcare gli eventi sulla mappa (la Mappa dei rischi legge
    # SOLO marine_summary.json per gli episodi: senza lat/lon dovrebbe scaricare
    # marine.json, 555 KB). Le coordinate dell'evento sono quelle del punto
    # offshore che lo ha generato (nessuna interpolazione spaziale).
    point_by_id = {p["id"]: p for p in points}

    events = []
    for e in marine.get("events", []):
        src_pt = point_by_id.get(e["point_id"]) or {}
        # C4 (2026-12-30): rimosso `zone_name` dall'evento (ridondante: e' in
        # zones[].name, gia' nel summary; i client Pro 1.3.2.39 e /mare/
        # risolvono il nome con fallback su zones[].id -> name). Misurato:
        # 16.247 -> 14.736 B raw (-9,3%), 3.086 -> 3.010 B gzip-9.
        # Restano tutti gli eventi e le coordinate (lat/lon per ogni evento).
        events.append({
            "point_id": e["point_id"],
            "point": e["point"],
            "zone": e["zone"],
            "lat": src_pt.get("lat"),
            "lon": src_pt.get("lon"),
            "level": e["level"],
            "start_h": hour_index(e["start"]),
            "end_h": hour_index(e["end"]),
            "hours": e["hours"],
            "peak_hs": e["peak_hs"],
            "peak_time_h": hour_index(e["peak_time"]),
            "peak_dir_deg": e["peak_dir_deg"],
            "peak_period_s": e["peak_period_s"],
            "peak_sl_m": e["peak_sl_m"],
        })
    events.sort(key=lambda e: (e["start_h"], -e["peak_hs"], e["point_id"]))

    zone_rows = []
    zone_levels = {}
    for e in events:
        cur = zone_levels.get(e["zone"])
        if cur is None or LEVEL_RANK[e["level"]] > LEVEL_RANK[cur]:
            zone_levels[e["zone"]] = e["level"]
    for z in zones:
        zid = z["id"]
        zp = [p for p in points if p["zone"] == zid]
        cur_vals = [p["hs"][now_idx] for p in zp if now_idx < len(p["hs"]) and p["hs"][now_idx] is not None]
        hs_now = max(cur_vals) if cur_vals else None
        mx_entry = None
        for p in zp:
            vals = [v for v in p["hs"] if v is not None]
            if vals:
                mx = max(vals)
                if mx_entry is None or mx > mx_entry[0]:
                    mx_entry = (mx, p["hs"].index(mx), p["name"])
        ze = [e for e in events if e["zone"] == zid]
        # Centroide dei punti offshore della zona (NON il centro geografico del
        # mare): serve solo a posizionare un marker/etichetta di zona sulla mappa.
        if zp:
            z_lat = round(sum(p["lat"] for p in zp) / len(zp), 3)
            z_lon = round(sum(p["lon"] for p in zp) / len(zp), 3)
        else:
            z_lat = z_lon = None
        zone_rows.append({
            "id": zid,
            "name": z["name"],
            "lat": z_lat,
            "lon": z_lon,
            "points": len(zp),
            "hs_now": hs_now,
            "cls": douglas_class(hs_now),
            "max_hs": mx_entry[0] if mx_entry else None,
            "max_time_h": mx_entry[1] if mx_entry else None,
            "max_point": mx_entry[2] if mx_entry else None,
            "level": zone_levels.get(zid),
            "n_events": len(ze),
        })

    counts = {lvl: sum(1 for e in events if e["level"] == lvl) for lvl in LEVELS}
    counts["total"] = len(events)
    counts["in_corso"] = sum(1 for e in events if e["start_h"] <= now_idx <= e["end_h"])

    return {
        "schema": SUMMARY_SCHEMA,
        "generated_at": marine["generated_at"],
        "timezone": marine.get("timezone", TIMEZONE),
        "time_start": start_iso,
        "time_end": marine["time_end"],
        "hours": hours,
        "now_h": now_idx,
        "now_time": now_iso,
        "source": marine["source"],
        "attribution": marine["attribution"],
        "disclaimer": marine["disclaimer"],
        "thresholds": marine["thresholds"],
        "douglas": DOUGLAS_NAMES,
        "counts": counts,
        "zones": zone_rows,
        "events": events,
        # 1.3.2.30 - G3/G4: eredita il contratto da marine.json (o lo costruisce).
        "fallback": marine.get("fallback") or _status_contract.build_fallback(False),
        "data_status": marine.get("data_status") or _status_contract.build_data_status(
            "marine_forecast", source_status="OK", evaluated_at=marine.get("generated_at"),
            fallback_active=False, source_slot=start_iso,
            reliability_doc=_status_contract.load_reliability()),
    }
