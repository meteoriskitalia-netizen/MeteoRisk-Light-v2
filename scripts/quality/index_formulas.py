# -*- coding: utf-8 -*-
"""Riferimenti puri per gli indici meteorologici di MeteoRisk Light.

Intervento 3 del disciplinare (sezione 1: validazione scientifica degli indici).
Questo modulo NON sostituisce le implementazioni di produzione (client HTML,
``scripts/radar_engine/phase2/environment.py``, ``scripts/radar_engine/severe_stack.py``):
e' la specifica eseguibile usata dall'audit e dai test per verificare formule,
unita', segni, condizioni limite e differenze fra varianti.

Convenzioni adottate (le stesse del dataset ``data/latest/meteorisk-points.json``):
  - temperatura in gradi Celsius, pressione in hPa, vento in km/h (dataset) o m/s
    (funzioni esplicite), direzione in gradi meteorologici ("da cui").
  - CIN: Open-Meteo pubblica ``convective_inhibition`` come MAGNITUDINE positiva
    (misurato 2026-12-29: min 0, max 342 J/kg, 0 valori negativi su 22.032 slot
    best_match; 0 negativi su 18.798 ECMWF). Le funzioni che ricevono CIN
    accettano il segno e usano ``abs(cin)`` dove la definizione richiede la
    magnitudine (STP, CIN penalty).
  - ogni funzione restituisce ``None`` se un input obbligatorio manca o non e'
    finito: nessun valore fabbricato, nessun default silenzioso.

Fonti (riferimenti bibliografici completi in docs/INDEX_FORMULAS.md):
  Miller (1972); George (1960); Bolton (1980) MWR 108:1046 (eq. 15 e eq. 43);
  Lawrence (2005) BAMS 86:1837 (LCL ~ 125*(T-Td));
  Weisman & Klemp (1982) MWR 110:504 (BRN);
  Davies-Jones (1990) SRH; Bunkers et al. (2000) WAF 15:61 (storm motion);
  Thompson et al. (2003) WAF 18:1243 (STP); Thompson et al. (2004) (SCP/STP);
  SPC operational help pages (STP, SHIP); Witt et al. (1998) WAF 13:286 (MESH);
  Amburn & Wolf (1997) WAF 12:473 (VIL density);
  Pryor (2010) / Pryor & Ellrod (MWPI);
  Rothfusz (1990) NWS Heat Index; Masterton & Richardson (1979) Humidex;
  Osczevski & Bluestein (2005) Wind Chill.
"""
from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
def _f(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


# ---------------------------------------------------------------------------
# Umidita' / termodinamica di base
# ---------------------------------------------------------------------------
def vapor_pressure_hpa(td_c):
    """Tensione di vapore saturo (hPa) a partire dal dew point (Magnus-Tetens).

    e = 6.112 * exp(17.67 * Td / (Td + 243.5))  [hPa]
    Stesse costanti di indiciDewPointMagnus / dewpointFromRH / indiciThetaE850.
    """
    td = _f(td_c)
    if td is None:
        return None
    e = 6.112 * math.exp(17.67 * td / (td + 243.5))
    return e if math.isfinite(e) and e > 0.0 else None


def magnus_dewpoint_c(t_c, rh_pct):
    """Td (°C) da T (°C) e RH (%): inversione della formula di Magnus.

    Stesse costanti (6.112, 17.67, 243.5) di indiciDewPointMagnus (client).
    """
    t = _f(t_c)
    rh = _f(rh_pct)
    if t is None or rh is None or rh <= 0.0:
        return None
    es = 6.112 * math.exp(17.67 * t / (t + 243.5))
    e = max(es * rh / 100.0, 1e-6)
    ln = math.log(e / 6.112)
    td = 243.5 * ln / (17.67 - ln)
    return td if math.isfinite(td) else None


def mixing_ratio_gkg(td_c, p_hpa):
    """Rapporto di mescolamento (g/kg) da Td (°C) e pressione (hPa).

    w = 622 * e / (p - e)  [g/kg]  (epsilon = 0.622 kg/kg -> 622 g/kg)
    Stessa formula di mixing_ratio_gkg (environment.py) e mixingRatio (client).
    """
    e = vapor_pressure_hpa(td_c)
    p = _f(p_hpa)
    if e is None or p is None or p <= 0.0 or e >= p:
        return None
    return 622.0 * e / (p - e)


def geopotential_to_geometric_m(gph_m):
    """Geopotenziale (m) -> quota geometrica ASL (m), conversione del client.

    H = R * G / (1.00122 * R - G), R = 6371000 m (geoToMetres / indiciGeoToMetres).
    Approssimazione dichiarata: differisce dalla formula standard
    (R = 6356766 m, H = R*G/(R-G)) di pochi metri (vedi
    geopotential_to_geometric_standard_m e docs/INDEX_FORMULAS.md).
    """
    g = _f(gph_m)
    if g is None:
        return None
    r = 6371000.0
    denom = 1.00122 * r - g
    if denom <= 0.0:
        return None
    return r * g / denom


def geopotential_to_geometric_standard_m(gph_m):
    """Conversione geopotenziale -> geometrico con raggio terrestre standard
    (R = 6356766 m, lista NWS/US Standard Atmosphere): H = R*G/(R-G)."""
    g = _f(gph_m)
    if g is None:
        return None
    r = 6356766.0
    denom = r - g
    if denom <= 0.0:
        return None
    return r * g / denom


def lapse_rate_c_per_km(t_low_c, z_low_m, t_high_c, z_high_m):
    """Lapse rate = (T_bassa - T_alta) / (z_alta - z_bassa) in °C/km.

    Richiede z_high > z_low (nessuna inversione di quota). Ritorna None se manca
    un dato o se lo spessore e' <= 0.
    """
    tl, zl, th, zh = _f(t_low_c), _f(z_low_m), _f(t_high_c), _f(z_high_m)
    if None in (tl, zl, th, zh):
        return None
    dz_km = (zh - zl) / 1000.0
    if not dz_km > 0.0:
        return None
    return (tl - th) / dz_km


def lcl_lawrence_m(t_c, td_c):
    """LCL approssimato (m AGL) da T e Td a 2 m: LCL ~ 125 * (T - Td).

    Lawrence (2005) BAMS 86:1837 (approssimazione), stessa formula di
    computeLclApprox (client) e di sb_lcl in environment.py. Clamp a >= 0.
    """
    t, td = _f(t_c), _f(td_c)
    if t is None or td is None:
        return None
    return max(0.0, 125.0 * (t - td))


# ---------------------------------------------------------------------------
# Indici di instabilita' (K, Total Totals, SWEAT)
# ---------------------------------------------------------------------------
def k_index_c(t850_c, t700_c, t500_c, td850_c, td700_c):
    """K-index = (T850 - T500) + Td850 - (T700 - Td700)  [°C, indice].

    Miller (1972) AFGWC; George (1960). Stessa formula di computeIndiciSperimentali.
    """
    v = [_f(t850_c), _f(t700_c), _f(t500_c), _f(td850_c), _f(td700_c)]
    if any(x is None for x in v):
        return None
    t850, t700, t500, td850, td700 = v
    return (t850 - t500) + td850 - (t700 - td700)


def total_totals_c(t850_c, t500_c, td850_c):
    """Total Totals = T850 + Td850 - 2*T500  [°C, indice]. Miller (1972)."""
    v = [_f(t850_c), _f(t500_c), _f(td850_c)]
    if any(x is None for x in v):
        return None
    t850, t500, td850 = v
    return t850 + td850 - 2.0 * t500


def sweat_miller1972(
    td850_c,
    tt_c,
    f850_kt,
    f500_kt,
    dd850_deg,
    dd500_deg,
    *,
    enforce_15kt_gate=False,
    clamp_negative_shear_term=False,
    veering_gate=False,
):
    """SWEAT di Miller (1972) con condizioni limite selezionabili.

    SWEAT = 12*Td850 + 20*(TT - 49) + 2*f850 + f500 + 125*(sin(dd500-dd850) + 0.2)

    Condizioni limite della letteratura (varianti NON identiche fra loro):
      - Td850 < 0 °C  -> termine 12*Td850 = 0  (Miller 1972; MetPy; Haby);
      - TT < 49       -> termine 20*(TT-49) = 0 (Miller 1972; MetPy; Haby);
      - venti < 15 kt -> SWEAT = 0 (gate MetPy / letteratura operativa);
      - termine direzionale negativo -> 0 (Haby: "if any term is negative then
        that term is set to zero"); MetPy azzera S se (dd850 non in 130-250,
        dd500 non in 210-310, dd500-dd850 <= 0, venti < 15 kt);
      - "veering_gate": S=0 se dd500-dd850 <= 0 (solo termine direzionale).

    Default: variante del client (nessun gate 15 kt, nessun clamp del termine
    direzionale) -> e' la variante MISURATA dall'audit; i flag permettono di
    misurare l'effetto dei gate standard.
    """
    v = [_f(td850_c), _f(tt_c), _f(f850_kt), _f(f500_kt), _f(dd850_deg), _f(dd500_deg)]
    if any(x is None for x in v):
        return None
    td850, tt, f850, f500, dd850, dd500 = v
    if enforce_15kt_gate and (f850 < 15.0 or f500 < 15.0):
        return 0.0
    term_td = 0.0 if td850 < 0.0 else 12.0 * td850
    term_tt = 0.0 if tt < 49.0 else 20.0 * (tt - 49.0)
    diff = dd500 - dd850
    if veering_gate and diff <= 0.0:
        shear_term = 0.0
    else:
        shear_term = 125.0 * (math.sin(math.radians(diff)) + 0.2)
        if clamp_negative_shear_term and shear_term < 0.0:
            shear_term = 0.0
    return term_td + term_tt + 2.0 * f850 + f500 + shear_term


# ---------------------------------------------------------------------------
# Theta-e (Bolton 1980)
# ---------------------------------------------------------------------------
def bolton_tl_eq15_k(t_c, td_c):
    """Temperatura al LCL (K) con Bolton (1980) eq. (15):

    T_L = 55 + 2840 / (3.5 * ln(T_K) - ln(e) - 4.805)   [T_K in K, e in hPa]
    """
    t = _f(t_c)
    e = vapor_pressure_hpa(td_c)
    if t is None or e is None:
        return None
    tk = t + 273.15
    if tk <= 0.0:
        return None
    denom = 3.5 * math.log(tk) - math.log(e) - 4.805
    if denom <= 0.0:
        return None
    return 55.0 + 2840.0 / denom


def bolton_tl_td_form_k(t_c, td_c):
    """Temperatura al LCL (K) nella forma in T/Td usata dal client
    (indiciThetaE850 / ensThetaE):

    T_L = 1 / (1/(Td_K - 56) + ln(T_K/Td_K)/800) + 56

    E' una riscrittura approssimata di Bolton eq. (15) in funzione di T e Td;
    l'audit misura la differenza massima sulle coppie reali (<= 0.03 K, quindi
    effetto su theta-e <= 0.002 K).
    """
    t, td = _f(t_c), _f(td_c)
    if t is None or td is None:
        return None
    tk, tdk = t + 273.15, td + 273.15
    if tdk <= 56.0 or tk <= 0.0 or tdk <= 0.0:
        return None
    return 1.0 / (1.0 / (tdk - 56.0) + math.log(tk / tdk) / 800.0) + 56.0


def theta_e_bolton_k(t_c, td_c, p_hpa=850.0, tl_form="eq15"):
    """Theta-e (K) di Bolton (1980) eq. (43):

    theta_e = theta * exp[(3.376/T_L - 0.00254) * r * (1 + 0.81e-3 * r)]
    theta   = T_K * (1000/p)^0.2854
    r       = w * 1000  [g/kg], w = 0.622*e/(p-e) [kg/kg]

    tl_form: "eq15" (Bolton eq. 15 esatta via e) oppure "td_form" (forma del
    client). Restituisce None per e <= 0, e >= p o T_L non valido.
    """
    t, td, p = _f(t_c), _f(td_c), _f(p_hpa)
    if None in (t, td, p) or p <= 0.0:
        return None
    e = vapor_pressure_hpa(td)
    if e is None or e >= p:
        return None
    if tl_form == "td_form":
        tl = bolton_tl_td_form_k(t, td)
    elif tl_form == "eq15":
        tl = bolton_tl_eq15_k(t, td)
    else:
        raise ValueError("tl_form sconosciuto: %r" % (tl_form,))
    if tl is None or tl <= 0.0:
        return None
    tk = t + 273.15
    w = 0.622 * e / (p - e)
    wg = w * 1000.0
    theta = tk * (1000.0 / p) ** 0.2854
    te = theta * math.exp((3.376 / tl - 0.00254) * wg * (1.0 + 0.81e-3 * wg))
    return te if math.isfinite(te) else None


# ---------------------------------------------------------------------------
# Vento, shear, SRH, storm motion
# ---------------------------------------------------------------------------
def wind_to_uv_ms(speed, direction_from_deg, speed_unit="ms"):
    """Vento (direzione meteorologica DA cui, gradi) -> (u, v) m/s.

    u = -V * sin(dir), v = -V * cos(dir). speed_unit: "ms" oppure "kmh"
    (1 m/s = 3.6 km/h). Stessa convenzione di toUV / toUVkmh / wind_to_uv.
    """
    s = _f(speed)
    d = _f(direction_from_deg)
    if s is None or d is None:
        return None
    if speed_unit == "kmh":
        s = s / 3.6
    elif speed_unit != "ms":
        raise ValueError("speed_unit: 'ms' o 'kmh'")
    rad = math.radians(d)
    return (-s * math.sin(rad), -s * math.cos(rad))


def uv_to_wind_ms(u, v):
    """(u, v) m/s -> (velocita' m/s, direzione meteorologica "da" in gradi)."""
    uu, vv = _f(u), _f(v)
    if uu is None or vv is None:
        return None
    speed = math.hypot(uu, vv)
    if speed <= 1e-12:
        return (0.0, 0.0)
    # direzione "da": direzione opposta al vettore (u, v)
    toward = math.degrees(math.atan2(uu, vv))
    frm = (toward + 180.0) % 360.0
    return (speed, frm)


def bulk_shear_ms(u1, v1, u2, v2):
    """Shear bulk vettoriale fra due livelli: |V2 - V1| (m/s)."""
    v = [_f(u1), _f(v1), _f(u2), _f(v2)]
    if any(x is None for x in v):
        return None
    u1, v1, u2, v2 = v
    return math.hypot(u2 - u1, v2 - v1)


def srh_discrete_m2s2(levels_uv, cx, cy):
    """SRH (m2/s2) con l'integrale discreto di Davies-Jones:

    SRH = sum_i [ (u_{i+1}-Cx)(v_i-Cy) - (u_i-Cx)(v_{i+1}-Cy) ]
    levels_uv: sequenza [(u, v)] ordinata per quota crescente; (Cx, Cy) moto
    della tempesta (m/s). Stessa formula di srh03km / srh_discrete.
    """
    cx, cy = _f(cx), _f(cy)
    if cx is None or cy is None or not levels_uv or len(levels_uv) < 2:
        return None
    srh = 0.0
    for i in range(len(levels_uv) - 1):
        u1, v1 = levels_uv[i]
        u2, v2 = levels_uv[i + 1]
        srh += (u2 - cx) * (v1 - cy) - (u1 - cx) * (v2 - cy)
    return float(srh)


def mean_wind_strata(levels_uv, z_agl):
    """Media del vento pesata per spessore geometrico (trapezio) — stessa
    regola di meanWindStrata (client); fallback media aritmetica se quote
    assenti o non valide."""
    if not levels_uv:
        return (0.0, 0.0)
    if not z_agl or len(z_agl) != len(levels_uv):
        mu = sum(p[0] for p in levels_uv) / len(levels_uv)
        mv = sum(p[1] for p in levels_uv) / len(levels_uv)
        return (mu, mv)
    mu = mv = wsum = 0.0
    for i in range(len(levels_uv) - 1):
        z1, z2 = _f(z_agl[i]), _f(z_agl[i + 1])
        if z1 is None or z2 is None:
            continue
        dH = max(0.0, z2 - z1)
        if dH <= 0.0:
            continue
        um = (levels_uv[i][0] + levels_uv[i + 1][0]) / 2.0
        vm = (levels_uv[i][1] + levels_uv[i + 1][1]) / 2.0
        mu += um * dH
        mv += vm * dH
        wsum += dH
    if wsum <= 0.0:
        mu = sum(p[0] for p in levels_uv) / len(levels_uv)
        mv = sum(p[1] for p in levels_uv) / len(levels_uv)
        return (mu, mv)
    return (mu / wsum, mv / wsum)


def bunkers_rm(levels_uv, z_agl=None, deviation_ms=7.5):
    """Bunkers right-mover (emisfero nord), m/s: [u, v].

    Moto medio del profilo (media pesata per strato se z_agl e' fornito,
    altrimenti aritmetica) + deviazione di 7.5 m/s lungo la perpendicolare
    DESTRA dello shear (V_top - V_base): (shy, -shx)/|sh|.
    Bunkers et al. (2000) WAF 15:61. Stessa formula di bunkersRM (client).
    """
    if not levels_uv:
        return None
    if len(levels_uv) == 1:
        return (float(levels_uv[0][0]), float(levels_uv[0][1]))
    mu, mv = mean_wind_strata(levels_uv, z_agl)
    u0, v0 = levels_uv[0]
    u1, v1 = levels_uv[-1]
    shx, shy = u1 - u0, v1 - v0
    shmag = math.hypot(shx, shy)
    if shmag < 0.1:
        return (mu, mv)
    return (mu + deviation_ms * shy / shmag, mv + deviation_ms * (-shx) / shmag)


# ---------------------------------------------------------------------------
# BRN / WMAXSHEAR / EHI
# ---------------------------------------------------------------------------
def brn(cape_jkg, shear_ms):
    """Bulk Richardson Number = CAPE / (0.5 * U^2), adimensionale.

    La formula e' generica; il SIGNIFICATO dipende da U:
      - BRN standard (Weisman & Klemp 1982): U = shear bulk 0-6 km AGL;
      - proxy del client sperimentale: U = |V(500 hPa) - V(10 m)|, NON 0-6 km
        (vedi brn_proxy_shear_10m_500hpa e docs/SCIENTIFIC_INDEX_AUDIT.md §1.4).
    Ritorna None se U <= 0 (divisione per zero) o input mancante.
    """
    cape, u = _f(cape_jkg), _f(shear_ms)
    if cape is None or u is None or u <= 0.0:
        return None
    return cape / (0.5 * u * u)


def brn_proxy_shear_10m_500hpa(cape_jkg, shear_10m_500hpa_ms):
    """BRN con shear proxy 10 m -> 500 hPa. NON e' il BRN standard 0-6 km:
    etichettare sempre come proxy sperimentale."""
    return brn(cape_jkg, shear_10m_500hpa_ms)


def wmaxshear(cape_jkg, shear_ms):
    """WMAXSHEAR = sqrt(2*CAPE) * DLS  [m2/s2] (Taszarek et al. 2017).
    DLS deve essere lo shear 0-6 km; con il proxy sfc-500 hPa e' un proxy."""
    cape, shear = _f(cape_jkg), _f(shear_ms)
    if cape is None or shear is None or cape < 0.0:
        return None
    return math.sqrt(2.0 * cape) * shear


def ehi_app(cape_jkg, srh3_m2s2):
    """EHI 0-3 km nella variante del client: (CAPE/1000)*(SRH3/150), con
    gate CAPE >= 100 J/kg e SRH3 >= 20 m2/s2 -> 0 sotto soglia."""
    cape, srh = _f(cape_jkg), _f(srh3_m2s2)
    if cape is None or srh is None:
        return None
    if cape < 100.0 or srh < 20.0:
        return 0.0
    return (cape / 1000.0) * (srh / 150.0)


def ehi_canonical(cape_jkg, srh3_m2s2, denom=160000.0):
    """EHI = (CAPE * SRH) / denom; denom = 160000 nella definizione classica
    (Hart & Korotky 1989 / Rasmussen & Blanchard 1998 usano 160.000, talvolta
    150.000). Il client usa 150.000: differenza +6.7% sullo stesso input."""
    cape, srh = _f(cape_jkg), _f(srh3_m2s2)
    if cape is None or srh is None or denom <= 0.0:
        return None
    return (cape * srh) / denom


# ---------------------------------------------------------------------------
# Compositi convettivi: SCP, STP, SHIP (canonico + varianti implementate)
# ---------------------------------------------------------------------------
def scp_canonical(mucape_jkg, srh03_m2s2, shear06_ms):
    """SCP di Thompson et al. (2004):

    SCP = (MUCAPE/1000) * (SRH_0-3/50) * (SH_0-6/20)
    (termini negativi -> 0; nessun termine CIN).
    """
    cape, srh, shear = _f(mucape_jkg), _f(srh03_m2s2), _f(shear06_ms)
    if None in (cape, srh, shear):
        return None
    return max(cape, 0.0) / 1000.0 * (max(srh, 0.0) / 50.0) * (max(shear, 0.0) / 20.0)


def scp_app_modified(cape_jkg, shear06_ms, srh3_m2s2):
    """Variante del client (calcSCPimproved, dichiarata locale/non calibrata):

    (CAPE/1000) * f_shear * f_srh con
      CAPE < 100 -> 0; f_shear = 0 se shear < 10 altrimenti min(shear/20, 1);
      f_srh = 0 se SRH < 50 altrimenti min(SRH/100, 1.5).
    Differenze dalla canonica: SRH/100 invece di /50 (meta' peso), tetti e gate.
    """
    cape, shear, srh = _f(cape_jkg), _f(shear06_ms), _f(srh3_m2s2)
    if None in (cape, shear, srh):
        return None
    if cape < 100.0:
        return 0.0
    shear_term = 0.0 if shear < 10.0 else min(shear / 20.0, 1.0)
    srh_term = 0.0 if srh < 50.0 else min(srh / 100.0, 1.5)
    return (cape / 1000.0) * shear_term * srh_term


def scp_environment_variant(mu_cape_jkg, srh3_m2s2, ebwd_ms, cin_jkg):
    """Variante di scripts/radar_engine/phase2/environment.py (scp_env):

    (CAPE/1000) * (SRH/50) * (EBWD/20) * min(40/|CIN|, 4)
    con CIN mancante -> fattore neutro 1.0. Il fattore CIN NON e' nella
    definizione canonica di Thompson et al. (2004): variante dichiarata.
    """
    cape = _f(mu_cape_jkg)
    if cape is None:
        return None
    srh = _f(srh3_m2s2) or 0.0
    ebwd = _f(ebwd_ms) or 0.0
    cin = _f(cin_jkg)
    t_cin = 1.0
    if cin is not None:
        ac = abs(cin)
        t_cin = min(40.0 / ac, 4.0) if ac > 0.0 else 4.0
    return (max(cape, 0.0) / 1000.0) * (max(srh, 0.0) / 50.0) \
        * (max(ebwd, 0.0) / 20.0) * t_cin


def stp_canonical_effective(mlcape_jkg, ml_lcl_m, esrh_m2s2, ebwd_ms,
                            ml_cin_jkg, ebwd_cap=1.5, ebwd_min=12.0):
    """STP operativo SPC (pagina 'Significant Tornado Parameter (STP)'):

    STP = (mlCAPE/1500) * (ESRH/150) * (EBWD/12) * ((2000-mlLCL)/1000)
          * ((mlCIN + 200)/150)
    con EBWD limitato fra 12 m/s e 1.5*12 m/s? La pagina SPC indica: termine
    EBWD "capped at 1.5" e minimo alzato a 12 m/s; EBWD_cap e' il tetto del
    fattore EBWD/12. CIN accettata con segno o magnitudine (usa |CIN|).
    """
    cape, lcl, srh, ebwd, cin = (_f(mlcape_jkg), _f(ml_lcl_m), _f(esrh_m2s2),
                                 _f(ebwd_ms), _f(ml_cin_jkg))
    if None in (cape, lcl, srh, ebwd, cin):
        return None
    bwd = _clamp(ebwd, ebwd_min, ebwd_cap * ebwd_min)
    terms = (max(cape, 0.0) / 1500.0,
             max(srh, 0.0) / 150.0,
             max(bwd, 0.0) / ebwd_min,
             _clamp((2000.0 - lcl) / 1000.0, 0.0, 1.0),
             _clamp((200.0 - abs(cin)) / 150.0, 0.0, 1.0))
    out = 1.0
    for t in terms:
        out *= t
    return out


def stp_canonical_fixed(sb_cape_jkg, sb_lcl_m, srh1_m2s2, shear06_ms):
    """STP 'fixed' (SPC: 'mlCAPE sostituita da sbCAPE, ESRH da SRH 0-1 km,
    EBWD da 0-6 km bulk wind difference, termine CIN rimosso'):

    (sbCAPE/1500) * (SRH1/150) * (SH06/20) * ((2000-sbLCL)/1000)
    termini negativi -> 0.
    """
    cape, lcl, srh, shear = (_f(sb_cape_jkg), _f(sb_lcl_m), _f(srh1_m2s2),
                             _f(shear06_ms))
    if None in (cape, lcl, srh, shear):
        return None
    return (max(cape, 0.0) / 1500.0) * (max(srh, 0.0) / 150.0) \
        * (max(shear, 0.0) / 20.0) * _clamp((2000.0 - lcl) / 1000.0, 0.0, 1.0)


def stp_app_modified(cape_jkg, lcl_m, srh3_m2s2, shear06_ms, cin_jkg):
    """Variante del client (computeSevereIndices, 'CALCOLATO, NON CONSUMATO'):

    gate CAPE>0, shear>=10, SRH>=50;
    (CAPE/1000) * min(SRH3/50, 2) * min(shear/20, 1)
    * clamp((2000-LCL)/1000, 0, 1) * clamp((200-|CIN|)/150, 0, 1).
    """
    cape, lcl, srh, shear, cin = (_f(cape_jkg), _f(lcl_m), _f(srh3_m2s2),
                                  _f(shear06_ms), _f(cin_jkg))
    if None in (cape, lcl, srh, shear, cin):
        return None
    if cape <= 0.0 or shear < 10.0 or srh < 50.0:
        return 0.0
    lcl_term = _clamp((2000.0 - lcl) / 1000.0, 0.0, 1.0) if lcl > 0.0 else 0.5
    cin_term = _clamp((200.0 - abs(cin)) / 150.0, 0.0, 1.0)
    return (cape / 1000.0) * min(srh / 50.0, 2.0) * min(shear / 20.0, 1.0) \
        * lcl_term * cin_term


def stp_environment_variant(sb_cape_jkg, sb_lcl_m, srh1_m2s2, ebwd_ms, cin_jkg):
    """Variante di environment.py (stp_env, DOPO la correzione del segno CIN):

    (CAPE/1500) * clamp((2000-LCL)/1000, >=0) * (SRH1/150) * (EBWD/20)
    * clamp((200 - |CIN|)/150, >=0)
    (nessun tetto superiore ai termini; CIN mancante -> termine 0).
    """
    cape, lcl, srh, ebwd, cin = (_f(sb_cape_jkg), _f(sb_lcl_m), _f(srh1_m2s2),
                                 _f(ebwd_ms), _f(cin_jkg))
    if cape is None:
        return None
    lcl_term = max(0.0, (2000.0 - lcl) / 1000.0) if lcl is not None else 0.0
    cin_term = max(0.0, (200.0 - abs(cin)) / 150.0) if cin is not None else 0.0
    terms = (max(cape, 0.0) / 1500.0, lcl_term,
             max(_f(srh) or 0.0, 0.0) / 150.0,
             max(_f(ebwd) or 0.0, 0.0) / 20.0, cin_term)
    out = 1.0
    for t in terms:
        out *= t
    return out


def ship_spc_canonical(mucape_jkg, q_gkg, lr_700_500, t500_c, shear06_ms,
                       denominator=44000000.0):
    """SHIP secondo la pagina SPC 'Significant Hail Parameter (SHiP)':

    SHIP = (MUCAPE * MR * LR_700-500 * (-T500) * Shear_0-6) / 44.000.000
    con MR limitato a [11, 13.6] g/kg, shear a [7, 27] m/s, T500 portata a
    -5.5 °C se piu' calda (|T500| >= 5.5). La pagina help del mesoanalisi SPC
    riporta la stessa formula con denominatore 42.000.000: entrambi i valori
    sono documentati da SPC (vedi docs/INDEX_FORMULAS.md); questo parametro e'
    esplicito.
    """
    cape, q, lr, t500, shear = (_f(mucape_jkg), _f(q_gkg), _f(lr_700_500),
                                _f(t500_c), _f(shear06_ms))
    if None in (cape, q, lr, t500, shear):
        return None
    q_c = _clamp(q, 11.0, 13.6)
    sh_c = _clamp(shear, 7.0, 27.0)
    t500_abs = abs(min(t500, -5.5))
    ship = (max(cape, 0.0) * q_c * lr * t500_abs * sh_c) / float(denominator)
    if cape < 1300.0:
        ship *= cape / 1300.0
    if lr < 5.8:
        ship *= lr / 5.8
    return max(ship, 0.0)


def ship_app_ml_proxy(mucape_jkg, q_gkg, lr_700_500, t500_c, shear06_ms,
                      freezing_m=None):
    """Variante del client (computeHailFromParams, dichiarata 'ML-SHIP'):

    denominatore 44.000.000; caps mediterranei DICHIARATI: MR in [7, 13.6]
    g/kg (invece di [11, 13.6] US), shear in [7, 30] m/s (invece di [7, 27]);
    |T500| >= 5.5; correzioni: CAPE<1300 -> *CAPE/1300, LR<5.8 -> *LR/5.8,
    freezing<2400 m -> *freezing/2400.
    """
    cape, q, lr, t500, shear = (_f(mucape_jkg), _f(q_gkg), _f(lr_700_500),
                                _f(t500_c), _f(shear06_ms))
    if None in (cape, q, lr, t500, shear):
        return None
    q_c = _clamp(q, 7.0, 13.6)
    sh_c = _clamp(shear, 7.0, 30.0)
    t500_abs = max(abs(t500), 5.5)
    ship = (max(cape, 0.0) * q_c * lr * t500_abs * sh_c) / 44000000.0
    if cape < 1300.0:
        ship *= cape / 1300.0
    if lr < 5.8:
        ship *= lr / 5.8
    fzl = _f(freezing_m)
    if fzl is not None and fzl < 2400.0:
        ship *= fzl / 2400.0
    return max(ship, 0.0)


def ship_environment_variant(mucape_jkg, q_gkg, lr_700_500, t500_c,
                             shear06_ms, freezing_m=None):
    """Variante di environment.py (ship_env): denominatore 42.000.000
    (pagina help mesoanalisi SPC), caps US [11, 13.6] g/kg e [7, 27] m/s,
    |T500| >= 5.5, stesse correzioni secondarie del client."""
    cape, q, lr, t500, shear = (_f(mucape_jkg), _f(q_gkg), _f(lr_700_500),
                                _f(t500_c), _f(shear06_ms))
    if None in (cape, q, lr, t500, shear):
        return None
    q_c = _clamp(q, 11.0, 13.6)
    sh_c = _clamp(shear, 7.0, 27.0)
    t500_abs = abs(min(t500, -5.5))
    ship = (max(cape, 0.0) * q_c * lr * t500_abs * sh_c) / 42000000.0
    if cape < 1300.0:
        ship *= cape / 1300.0
    if lr < 5.8:
        ship *= lr / 5.8
    fzl = _f(freezing_m)
    if fzl is not None and fzl < 2400.0:
        ship *= fzl / 2400.0
    return max(ship, 0.0)


# ---------------------------------------------------------------------------
# MWPI (downburst), indici termici, nebbia, grandine radar
# ---------------------------------------------------------------------------
def mwpi_pryor2010(cape_jkg, gamma_c_per_km, t850_c, td850_c, t670_c, td670_c):
    """MWPI (Pryor 2010; Pryor & Ellrod): CAPE/100 + Gamma + (T-Td)850 - (T-Td)670
    con Gamma = lapse rate 850-670 hPa (°C/km), CAPE in J/kg."""
    cape, gamma, t8, td8, t6, td6 = (_f(cape_jkg), _f(gamma_c_per_km),
                                     _f(t850_c), _f(td850_c), _f(t670_c), _f(td670_c))
    if None in (cape, gamma, t8, td8, t6, td6):
        return None
    return cape / 100.0 + gamma + (t8 - td8) - (t6 - td6)


def mwpi_downburst_proxy(cape_jkg, lr_850_700_c_per_km, dd850_c, dd700_c):
    """Proxy MWPI usato dal client (detectDownburst): 700 hPa al posto di
    670 hPa; termine Gamma incluso SOLO se >= 5.5 °C/km; dewpoint depression
    (T-Td) a 850 meno quella a 700 hPa."""
    cape, lr, dd8, dd7 = (_f(cape_jkg), _f(lr_850_700_c_per_km),
                          _f(dd850_c), _f(dd700_c))
    if None in (cape, lr, dd8, dd7):
        return None
    lr_term = lr if lr >= 5.5 else 0.0
    return cape / 100.0 + lr_term + (dd8 - dd7)


def heat_index_rothfusz_c(t_c, rh_pct):
    """Heat Index (NOAA/NWS, Rothfusz regression, coefficienti in °C).

    Riproduce calcHeatIndex: sotto 27 °C ritorna T (formula non applicabile);
    correzioni per RH < 13% (27-44 °C) e RH > 85% (27-31 °C). Valida
    indicativamente per T >= 27 °C e RH >= 40% (NWS); NON validata per l'Italia.
    """
    t, rh = _f(t_c), _f(rh_pct)
    if t is None or rh is None:
        return None
    if t < 27.0:
        return t
    c1, c2, c3, c4 = -8.78469475556, 1.61139411, 2.33854883889, -0.14611605
    c5, c6, c7 = -0.012308094, -0.0164248277778, 2.211732e-3
    c8, c9 = 7.2546e-4, -3.582e-6
    hi = (c1 + c2 * t + c3 * rh + c4 * t * rh + c5 * t * t + c6 * rh * rh
          + c7 * t * t * rh + c8 * t * rh * rh + c9 * t * t * rh * rh)
    if rh < 13.0 and 27.0 <= t <= 44.0:
        hi -= ((13.0 - rh) / 4.0) * math.sqrt((17.0 - abs(t - 35.0)) / 17.0)
    if rh > 85.0 and 27.0 <= t <= 31.0:
        hi += ((rh - 85.0) / 10.0) * ((31.0 - t) / 5.0)
    return hi


def humidex(t_c, td_c):
    """Humidex (Masterton & Richardson 1979, Environment Canada):
    H = T + 0.5555*(e - 10), e = 6.11*exp(5417.7530*(1/273.16 - 1/(Td+273.16)))."""
    t, td = _f(t_c), _f(td_c)
    if t is None or td is None or td + 273.16 <= 0.0:
        return None
    e = 6.11 * math.exp(5417.7530 * ((1.0 / 273.16) - (1.0 / (td + 273.16))))
    return t + 0.5555 * (e - 10.0)


def wind_chill_c(t_c, wind_kmh):
    """Wind Chill (Osczevski & Bluestein 2005), T in °C, V in km/h:
    T_wc = 13.12 + 0.6215*T - 11.37*V^0.16 + 0.3965*T*V^0.16
    (valida per T <= 10 °C e V > 4.8 km/h; fuori dominio il client ritorna T)."""
    t, v = _f(t_c), _f(wind_kmh)
    if t is None or v is None:
        return None
    if t > 10.0 or v <= 4.8:
        return t
    v16 = v ** 0.16
    return 13.12 + 0.6215 * t - 11.37 * v16 + 0.3965 * t * v16


def fog_score_c(dpd_c, wind_kmh, rh_pct):
    """fogScoreC (indice ambientale euristico 0-100 del client):
    sat = clamp((4 - DPD)/(4 - 1), 0, 1); calm = clamp((22 - wind)/(22 - 4), 0, 1);
    hum = clamp((RH - 80)/(100 - 80), 0, 1);
    score = round(100*(0.55*sat + 0.25*calm + 0.20*hum)).
    Pesi e soglie: SCELTA INGEGNERISTICA dichiarata, non una probabilita'."""
    dpd, wind, rh = _f(dpd_c), _f(wind_kmh), _f(rh_pct)
    if None in (dpd, wind, rh):
        return None
    sat = _clamp((4.0 - dpd) / 3.0, 0.0, 1.0)
    calm = _clamp((22.0 - wind) / 18.0, 0.0, 1.0)
    hum = _clamp((rh - 80.0) / 20.0, 0.0, 1.0)
    return int(round(100.0 * (0.55 * sat + 0.25 * calm + 0.20 * hum)))


def vil_density_g_m3(vil_kgm2, echo_top_m):
    """VIL density (g/m3) = VIL [kg/m2] / echo_top [m] * 1000 (Amburn & Wolf
    1997 come riferimento; stessa formula di severe_stack.vil_density)."""
    vil, top = _f(vil_kgm2), _f(echo_top_m)
    if vil is None or top is None or top <= 0.0:
        return None
    return vil / top * 1000.0


def mesh_mehs_mm(shi):
    """MESH = MEHS = 2.54 * sqrt(SHI) [mm] (Witt et al. 1998 eq. 6 p. 293)."""
    s = _f(shi)
    if s is None or s < 0.0:
        return None
    return 2.54 * math.sqrt(s)

