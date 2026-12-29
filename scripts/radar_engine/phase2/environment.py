#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Phase 2 — environment.py (AMBIENTE NWP, EXPERIMENTAL)

Indici ambientali da Open-Meteo per il punto (lat, lon): CAPE/CIN/LI, venti a
livelli di pressione, SRH 0-3 km e 0-1 km, SCP / STP / SHIP (formule SPC).

Sorgente: Open-Meteo forecast API (stessa fonte della Fase 1/centrale dati).
Il modulo NON dipende da `requests` (non presente nel venv): l'helper di rete
usa urllib (stessa convenzione di radar_engine/source_dpc.py). Se il chiamante
passa un `openmeteo_client` (callabile url->dict o oggetto con get_json/
fetch_json), quello viene usato al posto della rete diretta — l'I/O resta
INJETTABILE e testabile.

EVIDENZA (lettera A0 + verifica live 2026-10-07):
  - `storm_relative_helicity` NON esiste nell'API Open-Meteo (400 su tutti i
    modelli, lettera A0): da qui il calcolo lato nostro del SRH dai venti di
    livello (10m/1000/925/850/700/500 hPa, tutti verificati 200);
  - tutte e 23 le variabili di HOURLY_VARS rispondono HTTP 200, 24 slot
    orari, 0 nulli (verifica live del 2026-10-07); `specific_humidity_2m` e'
    stata rifiutata (400 "invalid String value") e rimossa: q si calcola con
    Bolton da dew point + pressure_msl (flags["q_source"]).

Approssimazioni documentate (mai nascoste):
  - CAPE/CIN/LI: il tipo di parcel NON e' documentato dal fornitore per tutti
    i modelli (Open-Meteo documenta mean-layer per ICON; per gli altri non lo
    specifica; best_match non pubblica il modello sorgente). Il codice non
    distingue SB/ML/MU: non chiamarla "MUCAPE" ne' "sbCAPE" in modo assertivo.
  - SRH_0_3: integrale discrete (Davies-Jones) sul profilo [superficie 10m,
    1000, 925, 850 hPa] con storm-motion Bunkers right-mover dal profilo
    profondo disponibile (10m + 925/850/700/500). I livelli di pressione sono
    quote variabili (ASL, non AGL fissi) e il top e' 850 hPa (~1.5 km ASL in
    pianura): NON e' un vero SRH 0-3 km AGL. Dichiarato in flags
    (srh_0_3_top_hpa=850); il client JS integra invece fino a 700 hPa.
  - SRH_1km: proxy = integrale sul solo strato [10m, 1000, 925] (925 hPa
    ~0.7-1.0 km AGL in pianura), NON un vero SRH 0-1km AGL.
  - EBWD/BWD_0_6: |V(500hPa) - V(10m)| (~5.5 km): proxy del bulk 0-6 km.
  - LCL surface-based: approssimazione Lawrence 125*(T2m - Td2m) [m]
    (l'app espone la stessa: Open-Meteo non serve LCL di livello).
  - LR 700-500: spessore geometrico da geopotenziale con la conversione
    H_geo = R*G/(1.00122*R - G) della release (geoToMetres).
  - Profilo vento con quote (wind_profile_nodes): dal 2026-12-30 la radice
    `elevation` della risposta Open-Meteo viene letta e sottratta dalle quote
    dei livelli di pressione; i livelli a quota <= suolo vengono scartati.
    Prima il nodo di superficie era a 10 m AGL e i livelli a quota ASL:
    su rilievo il profilo "0-6 km" copriva in realta' meno di 6 km AGL.
    Se `elevation` manca nella risposta, il comportamento resta quello
    storico e il flag `profile_height_reference` lo dichiara.

Formule (come da specifica Fase 2, note SPC/Thompson/Gropp-Davenport/NOAA):
  SCP  = (CAPE/1000) * (ESRH/50) * (EBWD/20) * min(40/|CIN|, 4)
         [VARIANTE: il fattore CIN non e' nella definizione canonica di
          Thompson et al. (2004) (MUCAPE/1000 * SRH03/50 * SH06/20)]
  STP  = (CAPE/1500) * ((2000-LCL)/1000) * (SRH1/150) * (BWD06/20)
         * ((200-|CIN|)/150)          [ogni termine clampato a >=0]
         [CIN usata come MAGNITUDINE: Open-Meteo pubblica CIN >= 0;
          corretto il 2026-12-30, prima (200+CIN)/150 premiava l'inibizione]
  SHIP = (CAPE*qMU*LR700500*(-T500)*BWD06)/42000000 con clamp
         (BWD in [7,27] m/s, q in [11,13.6] g/kg, T500 max -5.5 C,
          correzioni: CAPE<1300 -> *CAPE/1300; LR<5.8 -> *LR/5.8;
          freezing<2400 m -> *freezing/2400)
  NOTA: la release applica SHIP/44000000 (fix 1.0.0.11): qui vale il
  denominatore 42000000 della specifica Fase 2, esplicito in
  SHIP_DENOMINATOR per rendere il disallineamento ispezionabile. Entrambi i
  denominatori compaiono in pagine SPC diverse (pagina SHIP 44e6, help
  mesoanalisi 42e6). Vedi docs/INDEX_FORMULAS.md e INDEX_VALIDATION_REPORT.md.

env_score = 100 * tanh(SCP/3) * clamp01(completeness): fuzzy su SCP con
soglie operative 1 (debole) / 3 (forte); completeness = frazione di
variabili obbligatorie disponibili -> score PARZIALE + flag se mancano dati.
"""

import math
import urllib.error
import urllib.request

# ---------------------------------------------------------------------------
# Costanti — EXPERIMENTAL DEFAULTS
# ---------------------------------------------------------------------------
OPENMETEO_URL = "https://api.open-meteo.com/v1/forecast"
# 1.2.4.20 — API di ARCHIVIO STORICO per il replay (--as-of). Endpoint diverso,
# non un parametro in piu' dell'endpoint forecast: l'archivio non risponde "il
# meteo di adesso", risponde il rianalisi ERA5 del giorno richiesto. Se le
# variabili che servono al descrittore non ci sono, l'ambiente si dichiara
# NON disponibile per quella data: non si sostituisce con il meteo corrente.
OPENMETEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
ARCHIVE_REQUIRED_VARS = (
    "cape", "convective_inhibition", "lifted_index",
    "wind_speed_500hPa", "temperature_500hPa",
    "geopotential_height_500hPa", "freezing_level_height",
)
ENV_HTTP_TIMEOUT_S = 30
ENV_CACHE_GRID_DEG = 0.1           # = config phase2.environment.cache_grid_deg
ENV_SCP_TANH_SCALE = 3.0          # tanh(SCP/3): SCP=1 -> ~31, SCP=3 -> ~76
SHIP_DENOMINATOR = 42000000.0     # specifica Fase 2 (release usa 44e6)
BUNKERS_DEV_MS = 7.5              # deviazione standard Bunkers right-mover
SRH_LOW_LEVELS_HPA = (1000, 925, 850)   # nodi per SRH_0_3
SRH1_LEVELS_HPA = (1000, 925)           # nodi per proxy SRH_0_1km
DEEP_LEVELS_HPA = (1000, 925, 850, 700, 500)  # profilo profondo/EBWD
CAPE_GATE_JKG = 100.0             # sotto questa CAPE l'ambiente e' secco
CIN_TERM_CAP = 4.0                # cap del termine -40/muCIN (SCP)
# L4 — termine CIN dello STP (SPL): (200 + CIN)/150 (std: CIN=-100 -> 0.67).
CIN_TERM_OFFSET_SB = 200.0        # offset: CIN <= -200 -> termine <= 0
CIN_TERM_DIVISOR_SB = 150.0       # denominatore del termine sbCIN
SHIP_Q_CLAMP = (11.0, 13.6)       # g/kg (caps US della specifica)
SHIP_BWD_CLAMP = (7.0, 27.0)      # m/s (caps US della specifica)
SHIP_T500_MAX_C = -5.5            # T500 usata = min(T500, -5.5)
SHIP_CAPE_CORR_JKG = 1300.0
SHIP_LR_CORR_KKM = 5.8
SHIP_FREEZING_CORR_M = 2400.0
LCL_LAWRENCE_M = 125.0            # LCL = 125 * (T2m - Td2m)

# Variabili hourly richieste (Open-Meteo; unit esplicite nella URL).
# VERIFICATE LIVE 2026-10-07: tutte e 23 rispondono HTTP 200, 24 slot, 0 nulli.
# `specific_humidity_2m` e' stata RIFIUTATA dall'API (400 "invalid String
# value", stesso errore di storm_relative_helicity nella lettera A0) ->
# rimossa: l'umidita' superficiale (q) si calcola con Bolton da dew point e
# pressione (mixing_ratio_gkg), con flags["q_source"] esplicito.
HOURLY_VARS = (
    "temperature_2m", "dew_point_2m", "pressure_msl",
    "cape", "convective_inhibition", "lifted_index",
    "wind_speed_10m", "wind_direction_10m",
    "wind_speed_1000hPa", "wind_direction_1000hPa",
    "wind_speed_925hPa", "wind_direction_925hPa",
    "wind_speed_850hPa", "wind_direction_850hPa",
    "wind_speed_700hPa", "wind_direction_700hPa",
    "wind_speed_500hPa", "wind_direction_500hPa",
    "temperature_700hPa", "temperature_500hPa",
    "geopotential_height_700hPa", "geopotential_height_500hPa",
    "freezing_level_height",
)

# 1.2.4.18 — livelli AGGIUNTIVI per l'hodografo 0-6 km (descrittore Bunkers).
# Verificati live il 2026-10-23 (HTTP 200, stessi 24 slot): 450 hPa sta a
# ~6,2-6,5 km e 600 hPa a ~4,3 km, quindi il profilo copre i 6 km che il solo
# 500 hPa (~5,5 km) NON copre. Sono OPZIONALI per costruzione: se l'API li
# rifiuta (400) si ritenta senza e il flag `optional_levels_rejected` lo dice
# (nessun layer rotto da una variabile in piu').
HOURLY_VARS_OPTIONAL = (
    "wind_speed_600hPa", "wind_direction_600hPa",
    "wind_speed_450hPa", "wind_direction_450hPa",
    "temperature_600hPa", "temperature_450hPa",
    "geopotential_height_1000hPa", "geopotential_height_925hPa",
    "geopotential_height_850hPa", "geopotential_height_600hPa",
    "geopotential_height_450hPa",
)

# Livelli di pressione usati per l'hodografo (ordine crescente di quota).
PROFILE_LEVELS_HPA = (1000, 925, 850, 700, 600, 500, 450)

# Quote ISA di riserva, usate SOLO se il geopotenziale del livello manca:
# sono una tabella standard (non una misura) e il campo `height_source` del
# nodo lo dichiara. Senza questa tabella il nodo esisterebbe senza quota.
STD_LEVEL_HEIGHT_M = {
    1000: 110.0, 925: 770.0, 850: 1450.0, 700: 3010.0,
    600: 4400.0, 500: 5570.0, 450: 6200.0,
}

REQUIRED_INPUTS = (
    "cape", "cin", "wind_10m", "wind_500hPa", "wind_low_levels",
    "temperature_2m", "dew_point_2m", "surface_humidity",
    "temperature_700hPa", "temperature_500hPa",
    "geopotential_height_700hPa", "geopotential_height_500hPa",
)


class EnvironmentFetchError(Exception):
    """Rete/Open-Meteo non raggiungibile o risposta non interpretabile.

    Allineabile a radar_engine.models.SourceError a integrazione (stessa
    politica: l'ambiente degrada, mai crash del run)."""


# ---------------------------------------------------------------------------
# Helper locali
# ---------------------------------------------------------------------------
def _clamp01(x):
    return max(0.0, min(1.0, float(x)))


def _term(x):
    """Termine di prodotto non negativo (0 se invalido/negativo)."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return 0.0
    return x if math.isfinite(x) and x > 0.0 else 0.0


# 2026-12-20 - audit E#10: contatori IN-MEMORY delle chiamate Open-Meteo di questo
# modulo (requests/successful/failed/http_429). main.py li riversa in
# data/state/api_usage.json via common.record_api_usage(environment=..., http_429=...)
# (prima queste chiamate erano escluse dal guardrail e i 429 non erano contati).
_USAGE = {"requests": 0, "successful": 0, "failed": 0, "http_429": 0}


def usage_counters():
    """Copia dei contatori di chiamate HTTP del modulo."""
    return dict(_USAGE)


def reset_usage_counters():
    for _k in _USAGE:
        _USAGE[_k] = 0


def _http_json(url, timeout_s=ENV_HTTP_TIMEOUT_S):
    """GET JSON via urllib (stessa pattern di source_dpc._http_json)."""
    req = urllib.request.Request(url, method="GET",
                                 headers={"Accept": "application/json"})
    _USAGE["requests"] += 1
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        _USAGE["failed"] += 1
        if exc.code == 429:
            _USAGE["http_429"] += 1
        raise EnvironmentFetchError(f"http_{exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        _USAGE["failed"] += 1
        raise EnvironmentFetchError(
            f"network:{exc.__class__.__name__}") from exc
    _USAGE["successful"] += 1
    import json
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise EnvironmentFetchError("invalid_json") from exc


def geo_to_metres(gph_metres):
    """Geopotential -> quota geometrica ASL (m), conversione della release.

    H_geo = R*G / (1.00122*R - G), R = 6371000 m (diff <0.3% troposfera).
    Ritorna None se il input e' None/non finito (mai quote inventate)."""
    if gph_metres is None:
        return None
    try:
        g = float(gph_metres)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(g):
        return None
    r = 6371000.0
    ratio = 1.00122
    denom = ratio * r - g
    if denom <= 0:
        return None
    return r * g / denom


def wind_to_uv(speed_ms, direction_deg):
    """Vento (m/s, direzione meteorologica DA cui, gradi) -> (u, v) m/s."""
    s = float(speed_ms)
    d = float(direction_deg)
    rad = math.radians(d)
    return -s * math.sin(rad), -s * math.cos(rad)


def mixing_ratio_gkg(dew_point_c, pressure_hpa):
    """Mixing ratio (g/kg) da dewpoint e pressione (Bolton, esatto per e).

    r = 622*e/(p-e) con e = 6.11*10^(7.5*td/(237.7+td)) hPa. Ritorna None se
    gli input non sono validi (nessuna stima fittizia)."""
    if dew_point_c is None or pressure_hpa is None:
        return None
    try:
        td = float(dew_point_c)
        p = float(pressure_hpa)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(td) and math.isfinite(p)) or p <= 0:
        return None
    e = 6.11 * 10.0 ** (7.5 * td / (237.7 + td))
    if e >= p:
        return None
    return 622.0 * e / (p - e)


def build_openmeteo_url(lat, lon, include_optional=True):
    """URL Open-Meteo deterministica per il punto (unit esplicite).

    include_optional=True aggiunge i livelli 600/450 hPa e i geopotenziali
    1000/925/850/600/450 (1.2.4.18): servono all'hodografo 0-6 km. Se l'API li
    rifiuta il chiamante ritenta senza (v. evaluate_environment)."""
    vars_ = list(HOURLY_VARS)
    if include_optional:
        vars_.extend(HOURLY_VARS_OPTIONAL)
    q = (
        f"{OPENMETEO_URL}?latitude={float(lat):.5f}&longitude={float(lon):.5f}"
        f"&hourly={','.join(vars_)}"
        "&temperature_unit=celsius&wind_speed_unit=ms"
        "&pressure_unit=hPa&timezone=GMT&forecast_days=1"
    )
    return q


def build_archive_url(lat, lon, day_iso, include_optional=True):
    """URL dell'API di ARCHIVIO per UN giorno (modalita' --as-of).

    Sostituisce `forecast_days=1` con `start_date=end_date=<giorno UTC>`: non
    si chiede "la previsione di oggi", si chiede la rianalisi del giorno
    dell'evento. Le unita' sono le stesse dell'endpoint forecast (celsius, m/s,
    hPa) e il fuso e' GMT, altrimenti il confronto con le soglie cambierebbe.
    """
    vars_ = list(HOURLY_VARS)
    if include_optional:
        vars_.extend(HOURLY_VARS_OPTIONAL)
    day = str(day_iso)[:10]
    return (
        f"{OPENMETEO_ARCHIVE_URL}?latitude={float(lat):.5f}"
        f"&longitude={float(lon):.5f}"
        f"&start_date={day}&end_date={day}"
        f"&hourly={','.join(vars_)}"
        "&temperature_unit=celsius&wind_speed_unit=ms"
        "&pressure_unit=hPa&timezone=GMT"
    )


def pick_archive_index(times_iso, as_of_ms):
    """Indice dello slot ORARIO che contiene `as_of_ms` (floor all'ora UTC).

    Diverso da `pick_current_index`: qui l'istante e' quello richiesto, non
    l'orologio. Se l'istante precede la serie si usa il primo slot, se la segue
    l'ultimo (nessun indice inventato fuori serie). None per serie vuota."""
    import datetime as _dt
    if not times_iso:
        return None
    target = _dt.datetime.fromtimestamp(int(as_of_ms) / 1000.0,
                                        _dt.timezone.utc).replace(
                                            minute=0, second=0, microsecond=0)
    chosen = 0
    for i, t in enumerate(times_iso):
        try:
            dt = _dt.datetime.strptime(str(t)[:16], "%Y-%m-%dT%H:%M").replace(
                tzinfo=_dt.timezone.utc)
        except ValueError:
            continue
        if dt <= target:
            chosen = i
        else:
            break
    return chosen


def pick_current_index(times_iso, now_ms=None):
    """Indice dello slot orario corrente nella serie hourly.time (ISO UTC).

    Primo slot >= ora (UTC); se tutta la serie e' passata, l'ultimo slot.
    Ritorna None per serie vuota (dato assente: nessun indice inventato).

    1.2.4.20: `now_ms` esplicito (replay). Con None legge l'orologio, che e'
    il comportamento storico del run operativo."""
    import datetime as _dt
    if not times_iso:
        return None
    if now_ms is None:
        now = _dt.datetime.now(_dt.timezone.utc)
    else:
        now = _dt.datetime.fromtimestamp(int(now_ms) / 1000.0,
                                        _dt.timezone.utc)
    last_idx = None
    for i, t in enumerate(times_iso):
        try:
            dt = _dt.datetime.strptime(str(t), "%Y-%m-%dT%H:%M").replace(
                tzinfo=_dt.timezone.utc)
        except ValueError:
            try:
                dt = _dt.datetime.strptime(str(t)[:16],
                                            "%Y-%m-%dT%H:%M").replace(
                    tzinfo=_dt.timezone.utc)
            except ValueError:
                continue
        last_idx = i
        if dt >= now:
            return i
    return last_idx


def wind_profile_nodes(winds, geop_heights=None, terrain_elevation_m=None):
    """Profilo vento con QUOTA: nodo di superficie (10 m) + livelli di pressione.

    winds: {"10m": (u,v), 1000: (u,v), ...} (da parse_environment).
    geop_heights: {hPa: quota_geometrica_m | None} (geo_to_metres, ASL).
    terrain_elevation_m: elevazione del suolo (m ASL) dalla risposta
    Open-Meteo (`elevation`). Se fornita, le quote dei livelli di pressione
    sono convertite in AGL (quota - elevazione) e i livelli a quota <= suolo
    vengono SCARTATI: il profilo e' coerente con il nodo di superficie a
    10 m AGL. Se None (payload senza `elevation`), il comportamento e' quello
    storico (quote ASL) e `height_reference` lo dichiara.

    Ritorna una lista ORDINATA di dict {"height_m","pressure_hpa","u_ms","v_ms",
    "height_source","height_reference"}: la quota viene dal geopotenziale del
    modello ("geopotential") oppure, SOLO se assente, dalla tabella ISA
    ("standard_atmosphere"); senza nessuna delle due il nodo NON si crea (mai
    una quota inventata). E' il profilo che serve all'hodografo 0-6 km: il
    livello piu' alto disponibile e' dichiarato (profile_top_m), non esteso."""
    geop_heights = geop_heights or {}
    terrain = None
    if terrain_elevation_m is not None:
        try:
            t = float(terrain_elevation_m)
            if math.isfinite(t):
                terrain = t
        except (TypeError, ValueError):
            terrain = None
    nodes = []
    sfc = (winds or {}).get("10m")
    if sfc is not None:
        nodes.append({"height_m": 10.0, "pressure_hpa": None,
                      "u_ms": float(sfc[0]), "v_ms": float(sfc[1]),
                      "height_source": "anemometer_10m",
                      "height_reference": "agl"})
    for pl in PROFILE_LEVELS_HPA:
        uv = (winds or {}).get(pl)
        if uv is None:
            continue
        h = geop_heights.get(pl)
        source = "geopotential"
        if h is None:
            h = STD_LEVEL_HEIGHT_M.get(pl)
            source = "standard_atmosphere"
        if h is None:
            continue
        if terrain is not None:
            h = float(h) - terrain
            if h <= 0.0:
                continue  # livello di pressione sotto (o al) suolo: fuori dal profilo AGL
            ref = "agl"
        else:
            h = float(h)
            ref = "asl"
        nodes.append({"height_m": h, "pressure_hpa": int(pl),
                      "u_ms": float(uv[0]), "v_ms": float(uv[1]),
                      "height_source": source,
                      "height_reference": ref})
    nodes.sort(key=lambda n: n["height_m"])
    return nodes


def temperature_profile_nodes(temps, geop_heights):
    """Nodi T(H) per la quota del -20 C (solo quote dal geopotenziale).

    temps: {hPa: T_degC}. Ritorna [(height_m, temp_c)] ordinata; un livello
    senza temperatura o senza quota geometrica NON entra (nessuna stima)."""
    nodes = []
    for pl, t in (temps or {}).items():
        if t is None:
            continue
        h = (geop_heights or {}).get(pl)
        if h is None:
            continue
        nodes.append((float(h), float(t)))
    nodes.sort(key=lambda n: n[0])
    return nodes


def h20_height_from_t_profile(t_nodes):
    """Quota del -20 C (m) per interpolazione lineare sulla T(H) fra due nodi.

    Serve che la temperatura ATTRAVERSI -20 C fra due quote note: sotto il
    primo nodo -20 C non c'e' e sopra l'ultimo non c'e' (profilo che non arriva
    abbastanza in alto) -> None, senza estrapolare. None anche se la quota
    risultante e' fuori da un range plausibile (> 20 km)."""
    for i in range(len(t_nodes or []) - 1):
        h1, t1 = t_nodes[i]
        h2, t2 = t_nodes[i + 1]
        if h2 <= h1:
            continue
        if t1 > -20.0 >= t2:
            f = (t1 + 20.0) / (t1 - t2)
            h20 = h1 + f * (h2 - h1)
            if 0.0 < h20 <= 20000.0:
                return float(h20)
    return None


def srh_discrete(levels_uv, storm_motion_uv):
    """SRH discrete (m^2/s^2) all' integrale di Davies-Jones usato dall'app.

    srh += (u2-Cx)*(v1-Cy) - (u1-Cx)*(v2-Cy) per strato consecutivo, con
    (Cx,Cy) = storm motion. levels_uv: lista [(u,v)] in ordine di quota."""
    if len(levels_uv) < 2:
        return 0.0
    cx, cy = storm_motion_uv
    srh = 0.0
    for i in range(len(levels_uv) - 1):
        u1, v1 = levels_uv[i]
        u2, v2 = levels_uv[i + 1]
        srh += (u2 - cx) * (v1 - cy) - (u1 - cx) * (v2 - cy)
    return float(srh)


def bunkers_right_mover(levels_uv):
    """Storm motion Bunkers right-mover (emisfero nord), m/s.

    mean wind aritmetico del profilo + deviazione 7.5 m/s a destra del vettore
    shear (superficie -> top del profilo). Se lo shear e' nullo ritorna il
    mean wind. Approssimazione: media ARITMETICA (i geopotenziali Open-Meteo
    coprono solo 850/700/500, la media pesata per spessore della release non
    e' ricostruibile a livello di punto senza tutti i livelli)."""
    if not levels_uv:
        return (0.0, 0.0)
    mu = sum(p[0] for p in levels_uv) / len(levels_uv)
    mv = sum(p[1] for p in levels_uv) / len(levels_uv)
    if len(levels_uv) < 2:
        return (mu, mv)
    u0, v0 = levels_uv[0]
    u1, v1 = levels_uv[-1]
    shx, shy = u1 - u0, v1 - v0
    shmag = math.hypot(shx, shy)
    if shmag < 0.1:
        return (mu, mv)
    return (mu + BUNKERS_DEV_MS * shy / shmag,
            mv + BUNKERS_DEV_MS * (-shx) / shmag)


# ---------------------------------------------------------------------------
# Indici (funzioni pure sui valori estratti)
# ---------------------------------------------------------------------------
def scp_env(mu_cape, esrh, ebwd_ms, mu_cin):
    """SCP = (CAPE/1000)*(ESRH/50)*(EBWD/20)*min(40/|CIN|, 4), termini >=0.

    VARIANTE DICHIARATA: il fattore CIN non e' nella definizione canonica di
    Thompson et al. (2004) (MUCAPE/1000 * SRH03/50 * SH06/20). Il chiamante
    usa `mu_cin` come magnitudine (|CIN|): Open-Meteo pubblica
    convective_inhibition >= 0 (misurato 2026-12-29: 0 valori negativi).
    Il termine vale 40/|CIN| con cap CIN_TERM_CAP (|CIN| -> 0 = termine
    esploso, troncato: nessun SCP infinito). CIN mancante -> termine neutro
    1.0 (il chiamante marca il flag). CAPE mancante -> None (score parziale)."""
    if mu_cape is None:
        return None
    try:
        cape = float(mu_cape)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(cape):
        return None
    t_cape = _term(cape) / 1000.0
    t_srh = _term(esrh) / 50.0
    t_bwd = _term(ebwd_ms) / 20.0
    if mu_cin is None:
        t_cin = 1.0
    else:
        try:
            cin = float(mu_cin)
        except (TypeError, ValueError):
            cin = None
        if cin is None or not math.isfinite(cin):
            t_cin = 1.0
        else:
            abs_cin = abs(cin)
            t_cin = (min(40.0 / abs_cin, CIN_TERM_CAP)
                     if abs_cin > 0 else CIN_TERM_CAP)
    return t_cape * t_srh * t_bwd * t_cin


def stp_env(sb_cape, sb_lcl_m, srh1, bwd06_ms, sb_cin):
    """STP (variante Fase 2) = (CAPE/1500)*((2000-LCL)/1000)*(SRH1/150)
    *(BWD06/20)*((200 - |CIN|)/150), ogni termine clampato a >=0 (0 se non
    valido o negativo: LCL >= 2000 m -> termine LCL 0; |CIN| >= 200 J/kg ->
    termine CIN 0).

    CIN: Open-Meteo pubblica `convective_inhibition` come MAGNITUDINE
    positiva (misurato 2026-12-29: min 0, max 342 J/kg, 0 negativi su
    22.032 slot best_match). Fino al 2026-12-29 il termine era
    (200 + CIN)/150 assumendo CIN negativa: con i dati reali (positivi) il
    termine CRESCEVA con l'inibizione. Ora si usa |CIN|, compatibile con
    entrambe le convenzioni di segno.
    Approssimazioni: BWD06 e' il proxy sfc-500 hPa (non 0-6 km), SRH1 e'
    il proxy 10m-1000-925 hPa; SPC operativo usa EBWD/12, qui /20.

    Ritorna None se sb_cape manca (dato assente, mai fabbricato)."""
    if sb_cape is None:
        return None
    try:
        lcl_term = _term((2000.0 - float(sb_lcl_m)) / 1000.0) \
            if sb_lcl_m is not None else 0.0
    except (TypeError, ValueError):
        lcl_term = 0.0
    try:
        cin_term = _term((CIN_TERM_OFFSET_SB - abs(float(sb_cin))) / CIN_TERM_DIVISOR_SB) \
            if sb_cin is not None else 0.0
    except (TypeError, ValueError):
        cin_term = 0.0
    terms = (
        _term(sb_cape) / 1500.0,
        lcl_term,
        _term(srh1) / 150.0,
        _term(bwd06_ms) / 20.0,
        cin_term,
    )
    out = 1.0
    for t in terms:
        out *= t
    return out


def ship_env(mu_cape, q_gkg, lr_700_500, t500_c, bwd06_ms, freezing_m):
    """SHIP (NOAA/NSHARP, specifica Fase 2: denominatore 42000000).

    Clamp: q -> [11,13.6] g/kg, BWD -> [7,27] m/s, T500 = min(T500,-5.5)
    (cioe' |T500| con floor 5.5, come da fix "T500 max -5.5" della release).
    Correzioni secondarie: CAPE<1300 -> *CAPE/1300; LR<5.8 -> *LR/5.8;
    freezing<2400 m -> *freezing/2400 (freeze mancante -> correzione saltata,
    flag a valle). Ritorna None se uno degli input obbligatori manca."""
    if mu_cape is None or q_gkg is None or lr_700_500 is None \
            or t500_c is None or bwd06_ms is None:
        return None
    try:
        cape = float(mu_cape)
        q = float(q_gkg)
        lr = float(lr_700_500)
        t500 = float(t500_c)
        bwd = float(bwd06_ms)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (cape, q, lr, t500, bwd)):
        return None

    q_c = max(SHIP_Q_CLAMP[0], min(q, SHIP_Q_CLAMP[1]))
    bwd_c = max(SHIP_BWD_CLAMP[0], min(bwd, SHIP_BWD_CLAMP[1]))
    t500_used = min(t500, SHIP_T500_MAX_C)      # floor su |T500| = 5.5
    t500_abs = abs(t500_used)

    ship = (cape * q_c * lr * t500_abs * bwd_c) / SHIP_DENOMINATOR
    if cape < SHIP_CAPE_CORR_JKG:
        ship *= cape / SHIP_CAPE_CORR_JKG
    if lr < SHIP_LR_CORR_KKM:
        ship *= lr / SHIP_LR_CORR_KKM
    if freezing_m is not None:
        try:
            fz = float(freezing_m)
        except (TypeError, ValueError):
            fz = None
        if fz is not None and math.isfinite(fz) and fz < SHIP_FREEZING_CORR_M:
            ship *= fz / SHIP_FREEZING_CORR_M
    return max(ship, 0.0)


def env_score(scp, completeness=1.0):
    """Ambiente score 0-100 = 100*tanh(SCP/ENV_SCP_TANH_SCALE)*completeness.

    SCP=None (variabili obbligatorie mancanti) -> 0.0 con score parziale
    segnalato dal chiamante tramite completeness/missing. completeness in [0,1]
    = frazione di variabili obbligatorie disponibili (0.7 -> score al 70%)."""
    if scp is None:
        return 0.0
    try:
        s = float(scp)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(s) or s <= 0.0:
        return 0.0
    base = 100.0 * math.tanh(s / ENV_SCP_TANH_SCALE)
    return round(base * _clamp01(completeness), 1)


# ---------------------------------------------------------------------------
# Parse + orchestrazione (wrapper I/O)
# ---------------------------------------------------------------------------
def _hourly_get(hourly, key, idx):
    seq = (hourly or {}).get(key)
    if not isinstance(seq, (list, tuple)) or idx is None \
            or idx >= len(seq):
        return None
    v = seq[idx]
    if v is None:
        return None
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    return fv if math.isfinite(fv) else None


def parse_environment(payload, index=None):
    """Estrae i valori ambiente dalla risposta Open-Meteo (slot corrente).

    Ritorna dict con i valori grezzi, l'indice usato e i livelli vento
    (u,v) in lista ordinata di quota. Nessun valore mancante viene riempito:
    le chiavi assenti valgono None."""
    hourly = (payload or {}).get("hourly") or {}
    idx = index if index is not None else pick_current_index(
        hourly.get("time") or [])
    # 2026-12-30: elevazione del suolo dalla radice della risposta Open-Meteo
    # (es. "elevation": 241.0). Serve per esprimere le quote dei livelli di
    # pressione in AGL (wind_profile_nodes). None se assente/non valida.
    elev_m = None
    try:
        raw_elev = (payload or {}).get("elevation")
        if raw_elev is not None:
            fe = float(raw_elev)
            if math.isfinite(fe):
                elev_m = fe
    except (TypeError, ValueError):
        elev_m = None
    out = {
        "index": idx,
        "elevation_m": elev_m,
        "time_iso": (hourly.get("time") or [None])[idx]
        if (hourly.get("time") and idx is not None
            and idx < len(hourly["time"])) else None,
        "cape": _hourly_get(hourly, "cape", idx),
        "cin": _hourly_get(hourly, "convective_inhibition", idx),
        "lifted_index": _hourly_get(hourly, "lifted_index", idx),
        "temperature_2m": _hourly_get(hourly, "temperature_2m", idx),
        "dew_point_2m": _hourly_get(hourly, "dew_point_2m", idx),
        "pressure_msl": _hourly_get(hourly, "pressure_msl", idx),
        "freezing_level_height": _hourly_get(hourly,
                                             "freezing_level_height", idx),
        "temperature_700hPa": _hourly_get(hourly, "temperature_700hPa", idx),
        "temperature_500hPa": _hourly_get(hourly, "temperature_500hPa", idx),
        "geopotential_height_700hPa": _hourly_get(
            hourly, "geopotential_height_700hPa", idx),
        "geopotential_height_500hPa": _hourly_get(
            hourly, "geopotential_height_500hPa", idx),
        "winds": {},
    }
    winds = out["winds"]
    ws10 = _hourly_get(hourly, "wind_speed_10m", idx)
    wd10 = _hourly_get(hourly, "wind_direction_10m", idx)
    if ws10 is not None and wd10 is not None:
        winds["10m"] = wind_to_uv(ws10, wd10)
    for pl in DEEP_LEVELS_HPA:
        ws = _hourly_get(hourly, f"wind_speed_{pl}hPa", idx)
        wd = _hourly_get(hourly, f"wind_direction_{pl}hPa", idx)
        if ws is not None and wd is not None:
            winds[pl] = wind_to_uv(ws, wd)
    # 1.2.4.18: livelli 600/450 hPa (opzionali) — coprono l'hodografo 0-6 km.
    for pl in (600, 450):
        ws = _hourly_get(hourly, f"wind_speed_{pl}hPa", idx)
        wd = _hourly_get(hourly, f"wind_direction_{pl}hPa", idx)
        if ws is not None and wd is not None:
            winds[pl] = wind_to_uv(ws, wd)
    out["geopotential_heights"] = {
        pl: geo_to_metres(_hourly_get(hourly,
                                      f"geopotential_height_{pl}hPa", idx))
        for pl in PROFILE_LEVELS_HPA
    }
    out["temperatures"] = {
        pl: _hourly_get(hourly, f"temperature_{pl}hPa", idx)
        for pl in PROFILE_LEVELS_HPA
    }
    return out


def fetch_environment(lat, lon, openmeteo_client=None, timeout_s=None,
                      include_optional=True, as_of_ms=None):
    """WRAPPER DI RETE: scarica l'ambiente Open-Meteo per (lat, lon).

    openmeteo_client:
      None            -> urllib diretto (default, nessuna dipendenza extra)
      callable(url)   -> deve ritornare il dict JSON
      oggetto         -> con metodo get_json/fetch_json/get (url)
    include_optional: aggiunge i livelli 600/450 hPa e i geopotenziali
    (1.2.4.18). Ritorna il payload JSON. Solleva EnvironmentFetchError su
    errori di rete/risposta (il chiamante degrada, NON crasha il run).

    as_of_ms (1.2.4.20): se presente usa l'API di ARCHIVIO per il giorno
    dell'istante richiesto. Non esiste un percorso in cui `as_of_ms` produca
    una chiamata all'endpoint forecast."""
    if as_of_ms is None:
        url = build_openmeteo_url(lat, lon, include_optional=include_optional)
    else:
        import datetime as _dt
        day = _dt.datetime.fromtimestamp(
            int(as_of_ms) / 1000.0, _dt.timezone.utc).strftime("%Y-%m-%d")
        url = build_archive_url(lat, lon, day,
                                include_optional=include_optional)
    to = ENV_HTTP_TIMEOUT_S if timeout_s is None else float(timeout_s)
    if openmeteo_client is None:
        return _http_json(url, to)
    if callable(openmeteo_client):
        fn = openmeteo_client
    else:
        fn = None
        for attr in ("get_json", "fetch_json", "get"):
            cand = getattr(openmeteo_client, attr, None)
            if callable(cand):
                fn = cand
                break
        if fn is None:
            raise EnvironmentFetchError("unsupported_client")
    try:
        return fn(url)
    except EnvironmentFetchError:
        raise
    except Exception as exc:  # il client puo' sollevare di tutto
        raise EnvironmentFetchError(
            f"client_failed:{exc.__class__.__name__}") from exc


def evaluate_environment(lat, lon, openmeteo_client=None, timeout_s=None,
                         as_of_ms=None):
    """Ambiente completo per il punto: fetch + parse + SCP/STP/SHIP + score.

    Ritorna dict con: valori grezzi, srh_0_3, srh_1km, ebwd_ms, sb_lcl_m,
    q_gkg, lr_700_500, scp, stp, ship, env_score (0-100), completeness,
    partial (bool), missing (lista), flags (dict), wind_profile (hodografo con
    quote, 1.2.4.18), profile_top_m, h20_from_profile_m. Fetch fallito ->
    solleva EnvironmentFetchError (nessun dato ambiente inventato).

    1.2.4.18: la PRIMA richiesta include i livelli opzionali (600/450 hPa +
    geopotenziali). Se l'API risponde 400 (variabile non supportata) si ritenta
    UNA volta con il set storico e il flag `optional_levels_rejected` lo dice:
    un livello in piu' non deve mai azzerare l'ambiente.

    1.2.4.20 (`as_of_ms`): sorgente = API di ARCHIVIO del giorno dell'istante
    richiesto, indice scelto con `pick_archive_index`. Se il payload non porta
    le variabili di PROFILO necessarie al descrittore
    (ARCHIVE_REQUIRED_VARS: cape, CIN, lifted index, 500 hPa vento/T/Z,
    freezing level) si solleva EnvironmentFetchError("archive_unavailable:...")
    e il chiamante pubblica il campo come null con
    `environment_unavailable_for_as_of`. L'alternativa - usare comunque il
    meteo corrente - e' l'errore che questa modalita' esiste per impedire."""
    optional_ok = True
    try:
        payload = fetch_environment(lat, lon, openmeteo_client, timeout_s,
                                    include_optional=True, as_of_ms=as_of_ms)
    except EnvironmentFetchError as exc:
        if "http_400" not in str(exc):
            raise
        payload = fetch_environment(lat, lon, openmeteo_client, timeout_s,
                                    include_optional=False, as_of_ms=as_of_ms)
        optional_ok = False
    if as_of_ms is not None:
        hourly = (payload or {}).get("hourly") or {}
        idx = pick_archive_index(hourly.get("time") or [], as_of_ms)
        absent = [v for v in ARCHIVE_REQUIRED_VARS
                  if _hourly_get(hourly, v, idx) is None]
        if absent:
            raise EnvironmentFetchError(
                "archive_unavailable:" + ",".join(absent))
        env = parse_environment(payload, index=idx)
    else:
        env = parse_environment(payload)

    winds = env["winds"]
    sfc = winds.get("10m")
    deep = [winds[pl] for pl in DEEP_LEVELS_HPA if pl in winds]
    low = [winds[pl] for pl in SRH_LOW_LEVELS_HPA if pl in winds]
    low1 = [winds[pl] for pl in SRH1_LEVELS_HPA if pl in winds]

    flags = {
        "srh_1km_approx": True,
        "srh_0_3_top_hpa": min(SRH_LOW_LEVELS_HPA),
        "srh_1km_top_hpa": min(SRH1_LEVELS_HPA),
        "srh_0_3_note": ("integrale sui livelli disponibili fino a 850 hPa "
                         "(~1.5 km ASL in pianura), NON 0-3 km AGL"),
        "srh_low_levels_used": [pl for pl in SRH_LOW_LEVELS_HPA
                                if pl in winds],
        "profile_height_reference": ("agl_from_provider_elevation"
                                      if env.get("elevation_m") is not None
                                      else "mixed_surface_agl_levels_asl"),
        "storm_motion": None,
        "cin_term_neutral": False,
        "q_source": None,
        "freezing_correction_applied": False,
        "optional_levels_rejected": not optional_ok,
    }

    # --- 1.2.4.18: HODOGRAFO CON QUOTE (0-6 km) e quota del -20 C ----------
    # Il profilo e' quello che i livelli dichiarano: nessuna estrapolazione.
    geop = env.get("geopotential_heights") or {}
    # 2026-12-30: wind_profile in AGL usando l'elevazione del fornitore (se
    # presente); t_nodes/h20 restano su quote ASL perche' i CAPPI DPC sono ASL.
    wind_profile = wind_profile_nodes(
        winds, geop, terrain_elevation_m=env.get("elevation_m"))
    t_nodes = temperature_profile_nodes(env.get("temperatures") or {}, geop)
    h20_profile = h20_height_from_t_profile(t_nodes)
    profile_top_m = wind_profile[-1]["height_m"] if wind_profile else None
    flags["wind_profile_nodes"] = len(wind_profile)
    flags["profile_height_sources"] = sorted(
        {n["height_source"] for n in wind_profile})
    flags["profile_height_references"] = sorted(
        {n["height_reference"] for n in wind_profile})
    flags["h20_source"] = ("t_profile_interpolation"
                           if h20_profile is not None else None)

    # --- SRH con storm-motion Bunkers dal profilo profondo ---
    srh_0_3 = None
    srh_1km = None
    storm = None
    srh_profile_nodes = 0
    deep_full = ([sfc] if sfc is not None else []) + deep
    if len(deep_full) >= 2:
        storm = bunkers_right_mover(deep_full)
        flags["storm_motion"] = "bunkers_rm_mean_arith"
    elif len(deep_full) >= 1:
        storm = deep_full[0]
        flags["storm_motion"] = "single_level"
    if storm is not None:
        prof03 = ([sfc] if sfc is not None else []) + low
        if len(prof03) >= 2:
            srh_0_3 = srh_discrete(prof03, storm)
            srh_profile_nodes = len(prof03)
        prof01 = ([sfc] if sfc is not None else []) + low1
        if len(prof01) >= 2:
            srh_1km = srh_discrete(prof01, storm)
    # 1.2.4.17: numero REALE di nodi dell'hodografo usato per SRH_0_3
    # (superficie + livelli di pressione effettivamente presenti). E' il gate
    # che severe_stack applica: con meno di 4 nodi l'SRH NON si pubblica.
    flags["srh_profile_nodes"] = srh_profile_nodes

    # --- EBWD proxy 0-6 km (sfc -> 500 hPa) ---
    ebwd = None
    if sfc is not None and 500 in winds:
        u0, v0 = sfc
        u1, v1 = winds[500]
        ebwd = math.hypot(u1 - u0, v1 - v0)

    # --- LCL surface-based (Lawrence) ---
    t2m = env["temperature_2m"]
    td2m = env["dew_point_2m"]
    sb_lcl = None
    if t2m is not None and td2m is not None:
        sb_lcl = max(LCL_LAWRENCE_M * (t2m - td2m), 0.0)

    # --- mixing ratio superficiale: SOLO Bolton da dew point + pressione
    #     (specific_humidity_2m rifiutata dall'API, v. HOURLY_VARS) ---
    q = mixing_ratio_gkg(td2m, env["pressure_msl"])
    flags["q_source"] = "dewpoint_pressure" if q is not None else "missing"

    # --- lapse rate 700-500 geometrico ---
    lr = None
    z700 = geo_to_metres(env["geopotential_height_700hPa"])
    z500 = geo_to_metres(env["geopotential_height_500hPa"])
    t700 = env["temperature_700hPa"]
    t500 = env["temperature_500hPa"]
    if t700 is not None and t500 is not None and z700 is not None \
            and z500 is not None:
        dh_km = (z500 - z700) / 1000.0
        if dh_km > 0.1:
            lr = (t700 - t500) / dh_km
        elif env["geopotential_height_700hPa"] is not None \
                and env["geopotential_height_500hPa"] is not None:
            dh_raw = (env["geopotential_height_500hPa"]
                      - env["geopotential_height_700hPa"]) / 1000.0
            if dh_raw > 0.1:
                lr = (t700 - t500) / dh_raw

    # --- indici compositi ---
    if env["cin"] is None:
        flags["cin_term_neutral"] = True
    scp = scp_env(env["cape"], srh_0_3, ebwd, env["cin"])
    stp = stp_env(env["cape"], sb_lcl, srh_1km, ebwd, env["cin"])
    freezing = env["freezing_level_height"]
    ship = ship_env(env["cape"], q, lr, t500, ebwd, freezing)
    # 2026-12-30: il flag riguarda la correzione SHIP, non lo SCP.
    flags["freezing_correction_applied"] = bool(
        freezing is not None and ship is not None
        and freezing < SHIP_FREEZING_CORR_M)

    # --- completeness / missing / score ---
    present = {
        "cape": env["cape"] is not None,
        "cin": env["cin"] is not None,
        "wind_10m": sfc is not None,
        "wind_500hPa": 500 in winds,
        "wind_low_levels": bool(low),
        "temperature_2m": t2m is not None,
        "dew_point_2m": td2m is not None,
        "surface_humidity": q is not None,
        "temperature_700hPa": t700 is not None,
        "temperature_500hPa": t500 is not None,
        "geopotential_height_700hPa": env["geopotential_height_700hPa"]
        is not None,
        "geopotential_height_500hPa": env["geopotential_height_500hPa"]
        is not None,
    }
    missing = [k for k in REQUIRED_INPUTS if not present.get(k, False)]
    completeness = round(len(present) - len(missing), 4) / len(REQUIRED_INPUTS)
    completeness = round(completeness, 4)
    score = env_score(scp, completeness)

    out = {
        "lat": float(lat),
        "lon": float(lon),
        "time_iso": env["time_iso"],
        "terrain_elevation_m": env.get("elevation_m"),
        "cape": env["cape"],
        "cin": env["cin"],
        "lifted_index": env["lifted_index"],
        "sb_lcl_m": round(sb_lcl, 1) if sb_lcl is not None else None,
        "q_gkg": round(q, 3) if q is not None else None,
        "lr_700_500": round(lr, 3) if lr is not None else None,
        "t500_c": t500,
        "freezing_level_m": freezing,
        "srh_0_3": round(srh_0_3, 1) if srh_0_3 is not None else None,
        "srh_1km": round(srh_1km, 1) if srh_1km is not None else None,
        "ebwd_ms": round(ebwd, 2) if ebwd is not None else None,
        "wind_profile": wind_profile,
        "profile_top_m": profile_top_m,
        "h20_from_profile_m": (round(h20_profile, 1)
                               if h20_profile is not None else None),
        "t_profile": [{"height_m": round(h, 1), "temp_c": t}
                      for h, t in t_nodes],
        "scp": round(scp, 3) if scp is not None else None,
        "stp": round(stp, 3) if stp is not None else None,
        "ship": round(ship, 3) if ship is not None else None,
        "env_score": score,
        "completeness": completeness,
        "partial": bool(missing),
        "missing": missing,
        "flags": flags,
    }
    if as_of_ms is not None:
        # Solo in replay: da dove viene il numero (una rianalisi del giorno
        # dell'evento e' un'altra sorgente rispetto all'analisi corrente).
        out["environment_source"] = "archive-api.open-meteo.com (ERA5)"
        out["as_of_ms"] = int(as_of_ms)
    return out


# ---------------------------------------------------------------------------
# Cache per-candidato (B2): dedup delle richieste Open-Meteo
# ---------------------------------------------------------------------------
def _decimals_of(grid_deg):
    """Numero di decimali di grid_deg (0.1 -> 1, 1.0 -> 0, 0.01 -> 2)."""
    v = abs(float(grid_deg))
    nd = 0
    while nd < 9 and abs(v - round(v)) > 1e-12:
        v *= 10.0
        nd += 1
    return nd


def cache_bucket(lat, lon, grid_deg=ENV_CACHE_GRID_DEG):
    """Bucket di cache per la posizione: (round(lat, nd), round(lon, nd)).

    nd = decimali di grid_deg (0.1 -> 1: bucket 0.1 gradi, ~11 km).
    Con grid_deg=0.1 il bucket e' esattamente (round(lat,1), round(lon,1)).
    Ritorna tuple di 2 float; ValueError per coordinate non numeriche (nessun
    bucket inventato)."""
    nd = _decimals_of(grid_deg)
    try:
        return (round(float(lat), nd), round(float(lon), nd))
    except (TypeError, ValueError) as exc:
        raise ValueError("cache_bucket_non_numeric") from exc


def evaluate_environment_cached(lat, lon, cache=None,
                                grid_deg=ENV_CACHE_GRID_DEG, timeout_s=None,
                                evaluator=None, as_of_ms=None, errors=None):
    """evaluate_environment con CACHE PER BUCKET (dedup fra candidati vicini).

    Ogni candidato chiama la propria posizione; i candidati nello stesso
    bucket (stesso round a `grid_deg` gradi) condividono UNA sola chiamata
    Open-Meteo. `cache` e' il dict del run, creato dal chiamante (main).
    evaluator: callabile (lat, lon, timeout_s) -> dict, default
    evaluate_environment (iniettabile per i test).

    FALLIMENTO -> None (nessun dato ambiente inventato) e la voce NON viene
    memorizzata in cache, quindi un candidato successivo sullo stesso bucket
    puo' riprovare. Ritorna il dict dettaglio oppure None.

    1.2.4.20: `as_of_ms` passa all'API di ARCHIVIO e l'ora dell'istante entra
    nella chiave di cache, altrimenti due istanti diversi dello stesso giorno
    condividerebbero lo stesso valore ambiente."""
    key = cache_bucket(lat, lon, grid_deg)
    if as_of_ms is not None:
        key = key + (int(as_of_ms) // 3600000,)
    if cache is not None and key in cache:
        return cache[key]
    fn = evaluate_environment if evaluator is None else evaluator
    try:
        if as_of_ms is None:
            detail = fn(float(lat), float(lon), timeout_s=timeout_s)
        else:
            detail = fn(float(lat), float(lon), timeout_s=timeout_s,
                        as_of_ms=int(as_of_ms))
    except Exception as exc:
        if errors is not None:
            errors[key] = "{}:{}".format(exc.__class__.__name__, exc)
        return None
    if not isinstance(detail, dict):
        return None
    if cache is not None:
        cache[key] = detail
    return detail
