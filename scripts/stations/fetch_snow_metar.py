#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Snapshot batch delle stazioni METAR/SPECI italiane che riportano NEVE IN ATTO.

Perche' esiste
--------------
Le uniche osservazioni dirette di "sta nevicando" sono i bollettini METAR/SPECI
(tempo presente WMO). Il client non puo' interrogare 70 stazioni una per una
a ogni refresh (IEM ha un rate limit: misurato il 17/12/2026, dopo richieste
bulk ravvicinate risponde "Too many requests from your IP address, slow down").
Questo script fa UNA richiesta batch all'API IEM currents per la rete
`IT__ASOS` e pubblica `data/latest/snow_metar.json`, compatto e con QC.

Costo dichiarato: 1 richiesta HTTP per esecuzione (piu' il file statico
`iem_it_asos_stations.json` per le quote, letto da disco: nessuna richiesta).
Cadenza: ogni 10 minuti (step nel workflow `stations.yml`).

Parsing
-------
Il tempo presente e' estratto dal CORPO del METAR prima di `RMK` con la
grammatica WMO dei gruppi di tempo presente (stessa regex del client 1.3.1.13):
niente `raw.indexOf('SN')`, che matcha `RESN` (neve recente) e legge `RASN`
come pioggia. I gruppi recenti `RE*` sono esclusi. `BLSN` (neve sollevata)
NON e' neve in caduta e non entra nel layer; `RASN`/`SHRASN` sono `mixed`.

QC fisico (wet-bulb)
--------------------
Tw = Stull 2011 da T e RH. IEM da' tmpf/dwpf in F e relh in %; se mancano si
parsano T/Td dal gruppo `TT/DD` del METAR (M = meno) e si deriva RH con
Magnus (17.625/243.04).
  * Tw <= 2,5 C  -> report tenuto (qc "ok", oppure "partial" se manca
    l'umidita' ma T <= 2 C);
  * Tw >  2,5 C  -> SCARTATO (`wet_bulb_gt_2.5`): e' il gate che elimina i
    falsi positivi di pianura (LIRQ `-SN` a 10-12 C, LIPE, LIMZ).
  * eta' > 90 min -> scartato (`stale_gt_90min`);
  * nessuna temperatura -> scartato (`no_temperature`).
I report con neve scartati dal QC sono elencati in `qc_rejected` con il
motivo (auditabile, non spariscono in silenzio). La visibilita' e' riportata
ma NON e' usata come gate (dichiarato).

Uscita: `data/latest/snow_metar.json` (schema `meteorisk.snow_metar/1`).
Se nessuna stazione riporta neve il file e' scritto lo stesso con
`stations_snow: 0` e `stations: []` (il client scrive "0 stazioni in questo
momento", non nasconde il layer). Su errore di rete/JSON lo script esce 2
SENZA sovrascrivere il file: resta l'ultimo snapshot valido.
"""

import argparse
import datetime as _dt
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request

SCHEMA = "meteorisk.snow_metar/1"
NETWORK = "IT__ASOS"
DEFAULT_URL = "https://mesonet.agron.iastate.edu/api/1/currents.json?network=IT__ASOS"
SOURCE = "Iowa Environmental Mesonet (Iowa State University) — METAR/SPECI NOAA/NWS"
MAX_AGE_MIN = 90
TW_MAX_C = 2.5
T_PARTIAL_MAX_C = 2.0

HERE = os.path.dirname(os.path.abspath(__file__))
ELEV_FILE = os.path.join(HERE, "iem_it_asos_stations.json")

_UTC = _dt.timezone.utc
_ISO = "%Y-%m-%dT%H:%M:%SZ"

# Grammatica WMO del tempo presente (identica al client //#metar13113#).
WX_PHENOMENA = ("DZ", "RA", "SN", "SG", "IC", "PL", "GR", "GS", "UP",
                "BR", "FG", "FU", "VA", "DU", "SA", "HZ", "PY", "PO",
                "SQ", "FC", "SS", "DS")
WX_GROUP_RE = re.compile(
    r"^([-+]|VC)?(?:(MI|PR|BC|DR|BL|SH|TS|FZ)?"
    r"((?:" + "|".join(WX_PHENOMENA) + r")+)|(TS|SH))$")
RECENT_RE = re.compile(
    r"^RE(?:" + "|".join(["DZ", "RA", "SN", "SG", "IC", "PL", "GR", "GS",
                            "UP", "SH", "TS", "FZ", "FG", "BR", "HZ", "PO",
                            "SQ", "FC", "SS", "DS"]) + r")+$")
PURE_SNOW_RE = re.compile(r"^([-+]?)(SH)?(SN|SG)$")
MIXED_RE = re.compile(
    r"^([-+]?)(SH)?((?:DZ|RA|SN|SG|PL|GR|GS)+)$")
TEMP_GROUP_RE = re.compile(r"\b(M?\d{2})/(M?\d{2})\b")


def _utcnow(now=None):
    if now is None:
        return _dt.datetime.now(_UTC)
    if isinstance(now, _dt.datetime):
        return now.astimezone(_UTC)
    txt = str(now).strip()
    if txt.endswith("Z"):
        txt = txt[:-1]
    dt = _dt.datetime.fromisoformat(txt[:19])
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_UTC)
    return dt.astimezone(_UTC)


def _iso(dt):
    return dt.astimezone(_UTC).strftime(_ISO)


def parse_iso(s):
    if not s:
        return None
    txt = str(s).strip().replace(" ", "T")
    if txt.endswith("Z"):
        txt = txt[:-1]
    try:
        dt = _dt.datetime.fromisoformat(txt)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_UTC)
    return dt.astimezone(_UTC)


# ---------------------------------------------------------------------------
# Fisica (stesse formule del modulo radar snow_estimate.py)
# ---------------------------------------------------------------------------
def stull_wet_bulb(t_c, rh_pct):
    """Stull 2011 (scalare). None se T o RH mancano."""
    if t_c is None or rh_pct is None:
        return None
    try:
        t = float(t_c)
        rh = max(0.0, min(100.0, float(rh_pct)))
    except (TypeError, ValueError):
        return None
    tw = (t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
          + math.atan(t + rh)
          - math.atan(rh - 1.676331)
          + 0.00391838 * (rh ** 1.5) * math.atan(0.023101 * rh)
          - 4.686035)
    return round(tw, 2)


def relative_humidity_from_t_td(t_c, td_c):
    """RH % da T e Td (Magnus 17.625/243.04). None se mancano."""
    if t_c is None or td_c is None:
        return None
    t = float(t_c)
    td = float(td_c)
    try:
        es_td = math.exp(17.625 * td / (243.04 + td))
        es_t = math.exp(17.625 * t / (243.04 + t))
        return max(0.0, min(100.0, 100.0 * es_td / es_t))
    except (OverflowError, ZeroDivisionError, ValueError):
        return None


def _c_from_f(v):
    if v is None or v == "":
        return None
    try:
        return round((float(v) - 32.0) * 5.0 / 9.0, 2)
    except (TypeError, ValueError):
        return None


def _parse_metar_temp_group(raw):
    """T/Td dal gruppo TT/DD (M = meno) del METAR; (t, td) o (None, None)."""
    if not raw:
        return None, None
    body = str(raw).split(" RMK ")[0]
    # escludiamo i gruppi che sono chiaramente ora/visibilita': il gruppo
    # temperatura segue la visibilita'/tempo presente; la regex cerca M?NN/M?NN
    # e scarta se il valore non e' plausibile (-70..60 C).
    for m in TEMP_GROUP_RE.finditer(body):
        def cv(tok):
            neg = tok.startswith("M")
            num = int(tok[1:] if neg else tok)
            return -num if neg else num
        t = cv(m.group(1))
        td = cv(m.group(2))
        if -70 <= t <= 60 and -80 <= td <= 60:
            return float(t), float(td)
    return None, None


def _parse_visibility_m(raw):
    if not raw:
        return None
    body = str(raw).split(" RMK ")[0]
    if " CAVOK " in (" " + body + " "):
        return 9999
    for tok in body.split():
        if re.fullmatch(r"\d{4}", tok) and tok not in ("0000",):
            try:
                v = int(tok)
            except ValueError:
                continue
            if v <= 9999:
                return v
        m = re.fullmatch(r"(\d)SM", tok)
        if m:
            return int(float(m.group(1)) * 1609.344)
    return None


# ---------------------------------------------------------------------------
# Parsing tempo presente WMO
# ---------------------------------------------------------------------------
def metar_present_wx(raw_or_wxcodes):
    """Token del tempo presente WMO (esclude RE* recenti e non-meteo)."""
    if not raw_or_wxcodes:
        return []
    text = str(raw_or_wxcodes).strip()
    if not text:
        return []
    body = re.split(r"\s+RMK\b", text, maxsplit=1)[0]
    out = []
    for tok in body.split():
        tok = tok.strip("=;,")
        if not tok or RECENT_RE.match(tok):
            continue
        if WX_GROUP_RE.match(tok):
            out.append(tok)
    return out


def _intensity(prefix):
    if prefix == "-":
        return "light"
    if prefix == "+":
        return "heavy"
    return "moderate"


def classify_snow_tokens(tokens):
    """Estrae i candidati neve/mista dai token di tempo presente.

    Ritorna lista di dict: {phenomenon, kind, intensity, label}.
    """
    out = []
    for tok in tokens or []:
        s = str(tok)
        if s.startswith("VC"):
            continue  # in vicinanza, non sulla stazione
        m_pure = PURE_SNOW_RE.match(s)
        if m_pure:
            prefix, sh, ph = m_pure.groups()
            if ph == "SG":
                label = "Neve tonda" if prefix != "-" and prefix != "+" else (
                    "Neve tonda debole" if prefix == "-" else "Neve tonda forte")
            elif sh:
                label = {
                    "-": "Rovescio di neve debole",
                    "": "Rovescio di neve",
                    "+": "Rovescio di neve forte",
                }[prefix]
            else:
                label = {"-": "Neve debole", "": "Neve", "+": "Neve forte"}[prefix]
            out.append({"phenomenon": s, "kind": "pure",
                        "intensity": _intensity(prefix), "label": label})
            continue
        m_mix = MIXED_RE.match(s)
        if m_mix:
            prefix, sh, phen = m_mix.groups()
            text = phen
            # deve contenere SN e RA (pioggia e neve); SN+PL/GS da soli non
            # sono "mista pioggia+neve" e restano fuori.
            if "SN" in text and "RA" in text and "PL" not in text and "GR" not in text and "GS" not in text:
                label = {"-": "Pioggia e neve debole",
                         "": "Pioggia e neve",
                         "+": "Pioggia e neve forte"}[prefix]
                out.append({"phenomenon": s, "kind": "mixed",
                            "intensity": _intensity(prefix), "label": label})
    # priorita': intensita' piu' alta, poi ordine originale
    rank = {"heavy": 0, "moderate": 1, "light": 2}
    out.sort(key=lambda c: rank.get(c["intensity"], 9))
    return out


# ---------------------------------------------------------------------------
# Anagrafica quote
# ---------------------------------------------------------------------------
def load_elevations(path=ELEV_FILE):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        st = doc.get("stations") or {}
        return {k: v for k, v in st.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------------------
# QC e record
# ---------------------------------------------------------------------------
def build_station_record(row, elevations, now, max_age_min=MAX_AGE_MIN,
                         tw_max_c=TW_MAX_C):
    """Da una riga currents IEM -> (accepted_record|None, rejected|None, skip).

    skip=True se il bollettino non riporta neve/mista (fuori dal layer).
    """
    raw = row.get("raw") or ""
    wxcodes = row.get("wxcodes") or ""
    if isinstance(wxcodes, (list, tuple)):
        wxcodes = " ".join(str(x) for x in wxcodes)
    wx_src = raw if raw else wxcodes
    tokens = metar_present_wx(wx_src)
    cands = classify_snow_tokens(tokens)
    if not cands:
        return None, None, True
    cand = cands[0]
    sid = str(row.get("station") or "").strip().upper()
    meta = elevations.get(sid) or {}
    name = row.get("name") or meta.get("name") or sid

    lat = row.get("lat")
    lon = row.get("lon")
    if lat is None:
        lat = meta.get("lat")
    if lon is None:
        lon = meta.get("lon")
    elev = meta.get("elev_m")
    try:
        elev = int(round(float(elev))) if elev is not None else None
    except (TypeError, ValueError):
        elev = None

    valid_dt = parse_iso(row.get("utc_valid"))
    if valid_dt is None:
        return None, {"id": sid, "name": name, "phenomenon": cand["phenomenon"],
                      "kind": cand["kind"], "label": cand["label"],
                      "valid_utc": row.get("utc_valid"), "age_min": None,
                      "reason": "invalid_timestamp"}, False
    age_min = round((now - valid_dt).total_seconds() / 60.0, 1)

    t_c = _c_from_f(row.get("tmpf"))
    td_c = _c_from_f(row.get("dwpf"))
    if t_c is None and td_c is None:
        t_raw, td_raw = _parse_metar_temp_group(raw)
        if t_c is None:
            t_c = t_raw
        if td_c is None:
            td_c = td_raw
    rh = row.get("relh")
    try:
        rh = float(rh) if rh is not None and rh != "" else None
    except (TypeError, ValueError):
        rh = None
    if rh is None and t_c is not None and td_c is not None:
        rh = relative_humidity_from_t_td(t_c, td_c)
    tw_c = stull_wet_bulb(t_c, rh) if t_c is not None and rh is not None else None

    vis = _parse_visibility_m(raw)
    if vis is None and row.get("vsby") is not None:
        try:
            vis = int(round(float(row.get("vsby")) * 1609.344))
        except (TypeError, ValueError):
            vis = None

    rec = {
        "id": sid,
        "name": name,
        "lat": round(float(lat), 4) if lat is not None else None,
        "lon": round(float(lon), 4) if lon is not None else None,
        "elevation_m": elev,
        "phenomenon": cand["phenomenon"],
        "label": cand["label"],
        "kind": cand["kind"],
        "intensity": cand["intensity"],
        "visibility_m": vis,
        "temp_c": t_c,
        "dewpoint_c": td_c,
        "rh_pct": round(float(rh), 1) if rh is not None else None,
        "tw_c": tw_c,
        "valid_utc": _iso(valid_dt),
        "age_min": age_min,
        "qc": "ok",
        "qc_reason": None,
        "raw": raw or None,
    }

    qc = "ok"
    reason = None
    if age_min < -10:
        reason = "timestamp_in_future"
    elif age_min > float(max_age_min):
        reason = "stale_gt_%dmin" % int(max_age_min)
    elif tw_c is not None:
        if tw_c > float(tw_max_c):
            reason = "wet_bulb_gt_%s" % str(tw_max_c).replace(".", ",")
    else:
        if t_c is None:
            reason = "no_temperature"
        elif t_c <= T_PARTIAL_MAX_C:
            qc = "partial"
            rec["qc_reason"] = "no_humidity_t_le_2"
        else:
            reason = "no_humidity_t_gt_2"
    if reason:
        rej = dict(rec)
        rej["qc"] = "rejected"
        rej["qc_reason"] = reason
        return None, rej, False
    rec["qc"] = qc
    return rec, None, False


def build_snapshot(doc, elevations, now, max_age_min=MAX_AGE_MIN,
                   tw_max_c=TW_MAX_C):
    """Documento IEM currents -> payload snapshot."""
    rows = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError("iem_currents_schema_invalid")
    accepted = []
    rejected = []
    fresh = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        rec, rej, skip = build_station_record(
            row, elevations, now, max_age_min=max_age_min, tw_max_c=tw_max_c)
        if rec is not None:
            accepted.append(rec)
        if rej is not None:
            rejected.append(rej)
        vdt = parse_iso(row.get("utc_valid"))
        if vdt is not None:
            age = (now - vdt).total_seconds() / 60.0
            if -10 <= age <= float(max_age_min):
                fresh += 1
    accepted.sort(key=lambda r: (r.get("age_min") is None, r.get("age_min") or 0, r["id"]))
    rejected.sort(key=lambda r: (r.get("age_min") is None, r.get("age_min") or 0, r["id"]))
    return {
        "schema": SCHEMA,
        "generated_at": _iso(now),
        "source": SOURCE,
        "source_url": DEFAULT_URL,
        "attribution": "Dati METAR/SPECI: NOAA/NWS via Iowa Environmental Mesonet (Iowa State University), rete IT__ASOS",
        "network": NETWORK,
        "max_age_min": int(max_age_min),
        "qc_tw_max_c": float(tw_max_c),
        "stations_total": len(rows),
        "stations_fresh": fresh,
        "stations_snow": len(accepted),
        "stations_pure": sum(1 for r in accepted if r["kind"] == "pure"),
        "stations_mixed": sum(1 for r in accepted if r["kind"] == "mixed"),
        "stations_rejected_qc": len(rejected),
        "elevation_table": "scripts/stations/iem_it_asos_stations.json (IEM geojson/network/IT__ASOS, 2026-12-18)",
        "notes": [
            "OSSERVAZIONE diretta (tempo presente WMO), non stima.",
            "Parsing per token del corpo METAR prima di RMK: RESN/RERA esclusi; RASN = mista.",
            "QC: wet-bulb (Stull 2011) <= %s C; scarta falsi positivi di pianura (es. LIRQ -SN a 10-12 C)." % str(tw_max_c).replace(".", ","),
            "Visibilita' riportata ma NON usata come gate.",
            "Rete rada: ~70 stazioni, solo ~2 sopra 1000 m nei giorni ordinari; 0 stazioni non significa 'non nevica'.",
        ],
        "stations": accepted,
        "qc_rejected": rejected,
    }


# ---------------------------------------------------------------------------
# Fetch / scrittura
# ---------------------------------------------------------------------------
def fetch_currents(url=DEFAULT_URL, timeout_s=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": "MeteoRisk-Light/1.3.1.16 (+https://github.com/meteoriskitalia-netizen/MeteoRisk-Light-v2)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def _atomic_write_json(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Snapshot METAR/SPECI neve in atto (rete IEM IT__ASOS, 1 richiesta)")
    ap.add_argument("--out", default="data/latest/snow_metar.json")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--timeout-s", type=int, default=30)
    ap.add_argument("--now", default=None, help="istante UTC (default: adesso)")
    ap.add_argument("--max-age-min", type=int, default=MAX_AGE_MIN)
    ap.add_argument("--tw-max-c", type=float, default=TW_MAX_C)
    ap.add_argument("--elevations", default=ELEV_FILE)
    args = ap.parse_args(argv)
    now = _utcnow(args.now)
    try:
        doc = fetch_currents(args.url, timeout_s=args.timeout_s)
        elevations = load_elevations(args.elevations)
        payload = build_snapshot(doc, elevations, now,
                                 max_age_min=args.max_age_min,
                                 tw_max_c=args.tw_max_c)
        if payload["stations_total"] <= 0:
            raise ValueError("iem_currents_empty")
    except Exception as exc:  # ultimo snapshot valido conservato
        print("[ERROR] snow_metar non aggiornato (%s: %s); file invariato." % (
            exc.__class__.__name__, str(exc)[:200]), file=sys.stderr)
        return 2
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    _atomic_write_json(out, payload)
    print("[INFO] snow_metar: %d stazioni (%d fresche <=%d min), neve=%d (pure=%d mixed=%d), scartate QC=%d -> %s" % (
        payload["stations_total"], payload["stations_fresh"], payload["max_age_min"],
        payload["stations_snow"], payload["stations_pure"],
        payload["stations_mixed"], payload["stations_rejected_qc"], args.out))
    for r in payload["stations"]:
        print("  [NEVE] %s %s %s Tw=%s T=%s vis=%s eta=%s min" % (
            r["id"], r["phenomenon"], r["label"], r["tw_c"], r["temp_c"],
            r["visibility_m"], r["age_min"]))
    for r in payload["qc_rejected"]:
        print("  [QC-] %s %s Tw=%s T=%s motivo=%s" % (
            r["id"], r["phenomenon"], r["tw_c"], r["temp_c"], r["qc_reason"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
