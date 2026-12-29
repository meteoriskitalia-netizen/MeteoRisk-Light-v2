# -*- coding: utf-8 -*-
"""Catalogo strutturato degli indici meteorologici di MeteoRisk Light.

Intervento 3 del disciplinare (sezione 1, §1.1 inventario e §1.2 scheda
tecnica per indice). Ogni voce e' la scheda tecnica macchina-leggibile:
nome, formula, significato fisico, unita', variabili e livelli richiesti,
fonte scientifica, approssimazioni, limiti, gestione dati mancanti,
implementazione presente (file + simbolo verificabile), disponibilita' nel
dataset, stato di validazione (§14) e correzioni/proposte.

Stati di validazione ammessi (§14): COMPLETATO E VERIFICATO,
IMPLEMENTATO MA NON VALIDATO, PARZIALMENTE IMPLEMENTATO, BLOCCATO DA DATI
MANCANTI, NON IMPLEMENTATO. In questo catalogo "COMPLETATO E VERIFICATO" e'
usato SOLO per la verifica di formula/implementazione (`formula_check`), mai
come validazione scientifica contro osservazioni: nessun indice ha oggi una
validazione di skill su dati italiani etichettati.

Uso:
  python -m scripts.quality.index_catalog
  python -m scripts.quality.index_catalog --json out.json
  python -m scripts.quality.index_catalog --verify-anchors --root .
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

SCHEMA = "meteorisk.index_catalog/1"
CATALOG_VERSION = "1.0.0"
APP_HTML_SENTINEL = "@APP_HTML@"

VALID_STATUSES = (
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
)

# Riferimenti bibliografici riutilizzati (testo breve; dettaglio in docs/).
REF_MILLER = "Miller (1972), AFGWC Tech. Rep. 72-1 (indici di instabilita')"
REF_GEORGE = "George (1960), Weather Forecasting for Aeronautics"
REF_BOLTON = "Bolton (1980), Mon. Wea. Rev. 108:1046-1053 (eq. 15, eq. 43)"
REF_LAWRENCE = "Lawrence (2005), Bull. Amer. Meteor. Soc. 86:1837 (LCL ~ 125*(T-Td))"
REF_WEISMAN = "Weisman & Klemp (1982), Mon. Wea. Rev. 110:504-520 (BRN)"
REF_DAVIES = "Davies-Jones (1990), SRH da integrale discreto dell'odografo"
REF_BUNKERS = "Bunkers et al. (2000), Wea. Forecasting 15:61-79"
REF_TASZAREK = "Taszarek et al. (2017), Mon. Wea. Rev. 145:1511-1528 (WMAXSHEAR)"
REF_THOMPSON03 = "Thompson et al. (2003), Wea. Forecasting 18:1243-1261 (STP)"
REF_THOMPSON04 = "Thompson et al. (2004), SCP/STP (effective-layer update)"
REF_SPC_STP = "SPC, Significant Tornado Parameter (STP) help page (formula operativa)"
REF_SPC_SHIP = "SPC, Significant Hail Parameter (SHiP): spc.noaa.gov/help/ship.html (44e6) e help mesoanalisi (42e6)"
REF_WITT = "Witt et al. (1998), Wea. Forecasting 13(2):286-303 (MESH, eq. 1-3, 6)"
REF_AMBURN = "Amburn & Wolf (1997), Wea. Forecasting 12(3):473-478 (VIL density 3.5 g/m3)"
REF_PRYOR = "Pryor (2010) / Pryor & Ellrod, MWPI = CAPE/100 + Gamma + (T-Td)850 - (T-Td)670"
REF_BEDKA = "Bedka et al. (2010), J. Appl. Meteor. Climatol. 49:181-202 (OT IR 10.8 um)"
REF_HEAT = "NOAA/NWS Rothfusz (1990), Heat Index regression"
REF_HUMIDEX = "Masterton & Richardson (1979), Environment Canada Humidex"
REF_WINDCHILL = "Osczevski & Bluestein (2005), Wind Chill (V in km/h)"
REF_OPENMETEO = "Open-Meteo hourly API (variabili cape, convective_inhibition, lifted_index, total_column_integrated_water_vapour)"
REF_ENG = "SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)"


def _entry(**kw):
    base = {
        "experimental": True,
        "proprietary": False,
        "status": "IMPLEMENTATO MA NON VALIDATO",
        "formula_check": None,
        "inputs": [],
        "levels": "",
        "approximations": [],
        "limits": [],
        "missing_data": "",
        "implementations": [],
        "availability": "",
        "corrections": [],
        "client_proposals": [],
        "validation_metrics": "distribuzione / sensitivita' (indice ambientale, non classificatore)",
    }
    base.update(kw)
    return base


INDEX_CATALOG = [
    # ------------------------------------------------------------------ CAPE/CIN/LI
    _entry(
        id="cape",
        name="CAPE (Convective Available Potential Energy)",
        family="termodinamico",
        formula="CAPE = integrale_g( g * (Tv_parcel - Tv_env)/Tv_env ) dz  [J/kg] — valore diretto del modello, non ricalcolato",
        meaning="Energia convettiva disponibile: lavoro di galleggiamento dell'aria sollevata fino all'EL.",
        units="J/kg",
        inputs=["hourly.cape"],
        levels="colonna intera (calcolata dal modello fornitore)",
        source=REF_OPENMETEO + " — formula non ricalcolata: nessun parcel profile nel dataset",
        approximations=["parcel NON documentato per tutti i modelli: Open-Meteo dichiara mean-layer per ICON/MeteoSwiss; per gli altri non e' specificato; il dataset points non pubblica il modello sotto best_match (null_reason: model_id_not_published_by_provider)"],
        limits=["CAPE e' un indice ambientale: descrive condizioni favorevoli, non prevede il temporale", "non confrontabile fra modelli con parcel diversi", "in inverno sul bacino padano/mediterraneo i valori sono tipicamente bassi (misurato 0-320 J/kg il 2026-12-29)"],
        missing_data="null nel dato: non calcolato; null_reason open-meteo_cape_missing nel severe_stack",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "hourly.cape", "note": "letto da computeSevereIndices / computeHailMetrics / computeDayMaxForStore"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def parse_environment(", "note": "estrazione campo cape"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "cape_jkg", "note": "S1 con null_reason"},
        ],
        availability="best_match 22.032/22.032 (100%); ecmwf_ifs 22.032/22.032 (100%) nello snapshot 2026-12-29T23:05Z; valore max 320 J/kg (BM) / 470 J/kg (ECMWF)",
        corrections=[],
        client_proposals=["Dichiarare che il tipo di parcel non e' noto e che best_match non pubblica il modello Sorgente (sezione 1.3 del disciplinare)"],
    ),
    _entry(
        id="cin",
        name="CIN (Convective Inhibition)",
        family="termodinamico",
        formula="CIN = integrale fra superficie e LFC di -g*(Tv_parcel - Tv_env)/Tv_env dz  [J/kg] — valore diretto del modello, pubblicato come magnitudine positiva",
        meaning="Energia che deve essere superata per sollevare il parcel fino al LFC.",
        units="J/kg",
        inputs=["hourly.convective_inhibition"],
        levels="strato superficie-LFC (calcolato dal fornitore)",
        source=REF_OPENMETEO,
        approximations=["parcel non documentato (vedi CAPE)", "segno: nel dataset 2026-12-29 tutti i valori sono >= 0 (magnitudine): chi somma CIN come numero negativo sbaglia (bug di segno corretto in environment.stp_env)"],
        limits=["usato come SOGLIA di inibizione (|CIN| > 150 J/kg) in piu' punti del client: e' una scelta ingegneristica, non una soglia validata"],
        missing_data="null -> nessuna penalizzazione CIN (cinPenalty=1) o null_reason open-meteo_cin_missing nel severe_stack",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "convective_inhibition", "note": "letto in computeSevereIndices, computeDayMaxForStore, computeConvectiveIndex, computeThunderProb"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def stp_env(", "note": "termine CIN STP corretto con abs(cin)"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "cin_jkg", "note": "S1 con null_reason"},
        ],
        availability="best_match 22.032/22.032 (100%, min 0 max 195, 3.824 > 0); ecmwf_ifs 18.798/22.032 (85,3%, max 342); 0 valori negativi misurati",
        corrections=["FIX 2026-12-30: scripts/radar_engine/phase2/environment.py stp_env usava (200 + CIN)/150 assumendo CIN negativa: con i dati reali (positivi) il termine CIN CRESCEVA con l'inibizione. Ora usa |CIN|: (200 - |CIN|)/150. Test aggiunto."],
        client_proposals=["Uniformare la documentazione del segno (magnitudine positiva) in tutti i moduli"],
    ),
    _entry(
        id="lifted_index",
        name="Lifted Index (LI)",
        family="termodinamico",
        formula="LI = T500_env - T500_parcel (parcel sollevato dalla superficie/strato al 500 hPa) [°C] — valore diretto del modello",
        meaning="Differenza di temperatura fra ambiente e parcel a 500 hPa; negativo = instabile.",
        units="°C",
        inputs=["hourly.lifted_index"],
        levels="superficie -> 500 hPa",
        source=REF_OPENMETEO,
        approximations=["parcel non documentato"],
        limits=["disponibile solo su best_match (ECMWF 0%); usato con soglie -3/-4/-6 nel client (di derivazione USA, non validate in Italia)"],
        missing_data="null -> li=null; i punteggi termodinamici redistribuiscono il peso sugli altri input",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "lifted_index", "note": "indici sperimentali (contesto), getRiskProfileNew, computeConvectiveIndex, computeThunderProb"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "lifted_index", "note": "estrazione campo"},
        ],
        availability="best_match 22.032/22.032 (100%, min -1,4 max 23,4 °C); ecmwf_ifs 0/22.032 (0%)",
        corrections=[],
        client_proposals=["Etichettare il LI come non disponibile su ECMWF e non usarlo come gate unico"],
    ),
    _entry(
        id="showalter",
        name="Showalter Index",
        family="termodinamico",
        status="NON IMPLEMENTATO",
        formula="SI = T500_env - T500_parcel(da 850 hPa con T850, Td850, sollevamento pseudo-adiabatico)",
        meaning="Instabilita' dello strato 850-500 hPa rispetto a un parcel a 850 hPa.",
        units="°C",
        inputs=["temperature_850hPa", "dew_point_850hPa", "temperature_500hPa"],
        levels="850 -> 500 hPa",
        source="Showalter (1953), J. Meteor. 10:264-267 (definizione classica)",
        approximations=[],
        limits=["non presente nel client ne' nei moduli Python", "calcolabile in linea di principio su best_match (T/Td 850 e T 500 presenti) ma richiede integrazione pseudo-adiabatica del parcel non implementata; su ECMWF non e' possibile (0% livelli)"],
        missing_data="non applicabile (non implementato)",
        implementations=[],
        availability="input presenti su best_match, assenti su ECMWF; indice assente dal prodotto",
        corrections=[],
        client_proposals=["Se si vuole aggiungere: implementare l'integrazione pseudo-adiabatica in un modulo Python con test e solo dopo esporlo etichettato come sperimentale"],
    ),
    # ------------------------------------------------------------------ K / TT / SWEAT
    _entry(
        id="k_index",
        name="K-index",
        family="termodinamico",
        formula="K = (T850 - T500) + Td850 - (T700 - Td700)",
        meaning="Indice di instabilita' che combina gradiente termico 850-500 hPa e umidita' a 850/700 hPa.",
        units="°C (indice)",
        inputs=["temperature_850hPa", "temperature_700hPa", "temperature_500hPa", "dew_point_850hPa", "dew_point_700hPa", "relative_humidity_850hPa", "relative_humidity_700hPa"],
        levels="850, 700, 500 hPa",
        source=REF_MILLER + "; " + REF_GEORGE,
        approximations=["Td ricavato da T e RH con Magnus (6.112, 17.67, 243.5) se dew_point_*hPa manca", "il campo sorgente k_index di Open-Meteo e' sempre null (0/22.032): il K-index esiste solo perche' calcolato dal client"],
        limits=["soglie 20/30/40 (Miller/George) sono di riferimento USA, non validate sul Mediterraneo", "dipende da livelli di pressione assenti su ECMWF"],
        missing_data="temperature_missing / dew_point_missing / ecmwf_pressure_levels_missing / pressure_levels_missing; null con null_reason in ogni item",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeIndiciSperimentali(", "note": "formula client; item k_index"},
            {"file": APP_HTML_SENTINEL, "symbol": "function riskIndiciFromHourly(", "note": "riuso nel calcolo rischi 1.3.2.15"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def k_index_c(", "note": "riferimento testato"},
        ],
        availability="calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%); sorgente k_index 0/22.032 su entrambi i modelli",
        corrections=[],
        client_proposals=["Rinominare la sorgente come 'calcolato' ovunque (gia' fatto in riskApplyIndicesToHailMetrics); verificare che nessuna UI legga hourly.k_index"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="total_totals",
        name="Total Totals (TT)",
        family="termodinamico",
        formula="TT = T850 + Td850 - 2*T500",
        meaning="Instabilita' totale: somma del gradiente termico 850-500 e dell'umidita' a 850 hPa.",
        units="°C (indice)",
        inputs=["temperature_850hPa", "temperature_500hPa", "dew_point_850hPa", "relative_humidity_850hPa"],
        levels="850, 500 hPa",
        source=REF_MILLER,
        approximations=["Td850 da Magnus se manca il dew point"],
        limits=["soglie 44/50/55 di riferimento USA, non validate in Italia", "dipende da livelli assenti su ECMWF"],
        missing_data="temperature_missing / dew_point_missing / ecmwf_pressure_levels_missing",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeIndiciSperimentali(", "note": "item total_totals"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def total_totals_c(", "note": "riferimento testato"},
        ],
        availability="calcolabile best_match 100%; ECMWF 0%",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="sweat",
        name="SWEAT (Severe Weather Threat Index)",
        family="termodinamico/cinematico",
        formula="SWEAT = 12*Td850 + 20*(TT-49) + 2*f850 + f500 + 125*[sin(dd500-dd850) + 0.2]  (venti in nodi, direzioni in gradi)",
        meaning="Combina umidita' a 850 hPa, instabilita' (TT), jet a 850/500 hPa e shear direzionale.",
        units="indice (adimensionale)",
        inputs=["dew_point_850hPa", "total_totals", "wind_speed_850hPa", "wind_speed_500hPa", "wind_direction_850hPa", "wind_direction_500hPa"],
        levels="850, 500 hPa",
        source=REF_MILLER,
        approximations=["km/h -> nodi con /1.852; sin di (dd500-dd850) in radianti", "termini 12*Td850=0 se Td850<0 °C e 20*(TT-49)=0 se TT<49 (regole Miller)", "GATE 15 nodi NON APPLICATO (dichiarato nel client)", "termine 125*(sin+0.2) NON limitato a >= 0 ne' condizionato alla veering: 4.620/22.032 slot (21,0%) hanno il termine negativo, minimo SWEAT -80,5 sul live; 9.013/22.032 (40,9%) hanno almeno un vento < 15 kt"],
        limits=["varianti di letteratura diverse sui gate (MetPy azzera S se direzioni fuori 130-250/210-310, dd500-dd850<=0, venti<15 kt; Haby azzera i termini negativi)", "soglie 250/300 di riferimento USA, non validate in Italia"],
        missing_data="wind_missing / dew_point_missing / temperature_missing / ecmwf_pressure_levels_missing",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeIndiciSperimentali(", "note": "item sweat"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def sweat_miller1972(", "note": "riferimento con flag per i gate; variante client di default"},
        ],
        availability="calcolabile best_match 100%; ECMWF 0%",
        corrections=[],
        client_proposals=["Applicare e dichiarare i gate standard: SWEAT=0 se f850 o f500 < 15 kt; clamp a 0 del termine direzionale negativo (o gate MetPy completo) — richiede modifica HTML + aggiornamento test 13214"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    # ------------------------------------------------------------------ SRH / shear
    _entry(
        id="srh_0_3",
        name="SRH 0-3 km (Storm-Relative Helicity)",
        family="cinematico",
        formula="SRH = sum_i [ (u_{i+1}-Cx)(v_i-Cy) - (u_i-Cx)(v_{i+1}-Cy) ], livelli ordinati per quota, (Cx,Cy) = storm motion",
        meaning="Elcita' dell'odografo relativa al moto della tempesta: potenziale di rotazione orizzontale.",
        units="m2/s2",
        inputs=["wind_speed/direction 10m e 1000..700 hPa", "wind_speed/direction 500 hPa per Bunkers", "geopotential_height_850/700/500hPa"],
        levels="client: 10 m + 1000/975/950/925/900/850/800/700 hPa (fino a 700 hPa ~3 km ASL, NON interpolati a 3 km AGL); environment.py: 10 m + 1000/925/850 hPa (~1,5 km ASL); severe_stack: profilo con quote, integrale fino a 3000 m",
        source=REF_DAVIES + "; moto Bunkers: " + REF_BUNKERS,
        approximations=["JS: nessuna interpolazione a 3 km AGL e nessun filtro dei livelli sotto il suolo (28/306 punti hanno 850 hPa sotto la quota del suolo ma con vento/T presenti)", "JS: nessun gate sul numero di nodi (puo' integrare con 2 nodi se 1000..800 mancano)", "JS: gate CAPE >= 100 J/kg in computeSevereIndices: sotto 100 J/kg shear/SRH/SCP sono null anche se cinematicamente calcolabili (limite per ambienti HSLC)", "Python environment.py: SRH_0_3 integrato solo fino a 850 hPa (approssimazione dichiarata nel docstring); severestack richiede >= 4 nodi e uno sopra 2 km"],
        limits=["con solo una componente di riflettivita' radar non si misura la rotazione: SRH e' solo ambientale", "soglie 80/100 m2/s2 (Ingrosso 2020/Thompson) da verificare localmente"],
        missing_data="wind_missing / pressure_levels_missing / wind_levels<4 / no_wind_level_above_2km (severe_stack) / open-meteo_srh_not_derivable",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function srh03km(", "note": "integrale discreto JS"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeSevereIndices(", "note": "livelli03 + Bunkers + gate CAPE>=100"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def srh_discrete(", "note": "variante Python (livelli 1000/925/850)"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def srh_from_hodograph(", "note": "integrale con gate >=4 nodi e quota >2 km"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def srh_discrete_m2s2(", "note": "riferimento testato"},
        ],
        availability="non e' un campo del dataset: calcolato dal client dai venti orari (best_match 100% dei livelli; ECMWF 0% livelli di pressione)",
        corrections=[],
        client_proposals=["Etichettare come 'SRH 10m-700hPa (proxy 0-3 km)' oppure interpolare a 3 km AGL e scartare i livelli sotto il suolo", "Allineare i livelli tra client (700 hPa) e environment.py (850 hPa) o dichiarare la differenza", "Gate nodi minimi come in severe_stack"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="srh_0_1",
        name="SRH 0-1 km (proxy)",
        family="cinematico",
        formula="stesso integrale SRH discreto sui livelli 10 m + 1000/975/950/925/900/850 hPa",
        meaning="Elcita' a bassa quota, discriminante per tornado significativi.",
        units="m2/s2",
        inputs=["wind_speed/direction 10m e 1000..850 hPa"],
        levels="10 m -> 850 hPa (~1,5 km ASL in pianura): NON e' 0-1 km AGL",
        source=REF_DAVIES + "; " + REF_THOMPSON03,
        approximations=["proxy dichiarato: 850 hPa ~1,5 km, non 1 km AGL", "usato solo in computeSevereIndices e detectVorticosi (stampo output non consumato in rischio); stp_env Python usa srh_1km da 1000/925 hPa"],
        limits=["non usato come gate di rischio nel client (vorticosi usa shear01/srh1 solo come output)"],
        missing_data="come srh_0_3",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "var srh1 =", "note": "livelli01 in computeSevereIndices"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "SRH1_LEVELS_HPA", "note": "proxy environment.py"},
        ],
        availability="calcolabile best_match 100%; ECMWF 0%",
        corrections=[],
        client_proposals=["Rinominare 'SRH 0-1 km proxy (10m-850hPa)' nell'output/etichette"],
    ),
    _entry(
        id="shear_0_6",
        name="DLS / shear 0-6 km (proxy sfc-500 hPa)",
        family="cinematico",
        formula="|V(500 hPa) - V(10 m)| (componenti u,v in m/s); nel client anche |V(700 hPa)-V(10m)| per dls03 e |V(850)-V(10m)| per shear01",
        meaning="Differenza vettoriale del vento nella colonna profonda: organizza updraft e downdraft.",
        units="m/s",
        inputs=["windspeed_10m", "winddirection_10m", "wind_speed_500hPa", "wind_direction_500hPa"],
        levels="10 m e 500 hPa (NON interpolato a 6 km AGL)",
        source=REF_TASZAREK,
        approximations=["il livello 500 hPa non e' a 6 km AGL: misurato sullo snapshot 2026-12-29, quota geometrica 500 hPa meno elevazione = 2.466-5.744 km AGL (mediana 5.416 km) su 306/306 punti: NESSUN punto arriva a 6 km AGL", "geopotenziale -> geometrico con 1.00122 (approssimazione < 0,1% in quota)", "severe_stack.bulk_shear interpola a 6000 m ma il profilo wind_profile_nodes mescolava 10 m AGL con quote ASL (corretto il 2026-12-30 con l'elevazione del fornitore)"],
        limits=["chiamato 'shear 0-6 km' in etichette e reference del client: non e' lo standard 0-6 km AGL", "gate CAPE>=100 in computeSevereIndices"],
        missing_data="wind_missing; pressure_levels_missing; wind_profile_incomplete_0_6km (severe_stack)",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeSevereIndices(", "note": "shear06 = bulkShearUV(sfc, wnd[500])"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeHailMetrics(", "note": "dls = sfc-500 hPa"},
            {"file": APP_HTML_SENTINEL, "symbol": "function indiciShear06(", "note": "BRN: 10 m-500 hPa"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "ebwd", "note": "EBWD proxy sfc-500 hPa"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def bulk_shear(", "note": "interpolazione a 6000 m se il profilo copre 6 km"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def bulk_shear_ms(", "note": "riferimento testato"},
        ],
        availability="calcolabile best_match 100%; ECMWF 0%",
        corrections=["FIX 2026-12-30 scripts/radar_engine/phase2/environment.py: wind_profile_nodes ora sottrae l'elevazione del fornitore (payload.elevation) e scarta i livelli sotto il suolo; prima le quote dei livelli erano ASL mentre il nodo di superficie era 10 m AGL"],
        client_proposals=["Etichettare 'shear 10 m-500 hPa (proxy, profondita' reale z500 AGL)' e mostrare z06agl; non chiamarlo 0-6 km finche' non si interpola a 6 km AGL con livelli che la coprano"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    # ------------------------------------------------------------------ BRN, WMAXSHEAR, EHI, SCP, STP, SHIP
    _entry(
        id="brn",
        name="BRN (Bulk Richardson Number) — proxy sperimentale",
        family="composito",
        formula="BRN = CAPE / (0.5 * U^2), con U = |V(500 hPa) - V(10 m)| (client, indici sperimentali)",
        meaning="Rapporto fra energia convettiva e shear del vento (equilibrio fra galleggiamento e organizzazione).",
        units="adimensionale",
        inputs=["cape", "windspeed_10m", "winddirection_10m", "wind_speed_500hPa", "wind_direction_500hPa"],
        levels="10 m e 500 hPa (proxy; NON 0-6 km AGL)",
        source=REF_WEISMAN,
        approximations=["il BRN standard usa lo shear bulk 0-6 km AGL; il dataset points non ha vento/geopotenziale sopra 500 hPa e il 500 hPa AGL e' 2,47-5,74 km (nessun punto a 6 km): il BRN standard 0-6 km NON e' calcolabile dal dataset client", "il valore mostrato e' un proxy con shear 10 m-500 hPa; la formula e' la stessa ma l'input U e' diverso -> NON presentarlo come BRN standard"],
        limits=["BRN dipendente dalla CAPE del fornitore (parcel non documentato)", "il client lo dichiara 'descrittore' nella regola indici (non e' un gate)"],
        missing_data="cape_missing / shear_missing / shear_zero (shear nulla = divisione per zero) / ecmwf_pressure_levels_missing",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function indiciShear06(", "note": "shear proxy 10m-500hPa"},
            {"file": APP_HTML_SENTINEL, "symbol": "var brnVal = null", "note": "BRN nel blocco indici sperimentali"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def brn_proxy_shear_10m_500hpa(", "note": "riferimento etichettato proxy"},
        ],
        availability="calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%)",
        corrections=["Nessuna modifica al client (HTML non toccato in questo intervento). Il catalogo e docs dichiarano il proxy e il limite di dati."],
        client_proposals=["Rinominare l'etichetta in 'BRN proxy (shear 10m-500hPa)' e la nota nel glossario; non chiamare 0-6 km lo shear", "Per il BRN standard servono livelli di vento/geopotenziale che coprano 6 km AGL (non presenti nel dataset points)"],
        validation_metrics="distribuzione / sensitivita' (non classificatore)",
    ),
    _entry(
        id="wmaxshear",
        name="WMAXSHEAR",
        family="composito",
        formula="WMAXSHEAR = sqrt(2*CAPE) * DLS  [m2/s2]; nel client DLS = sfc-500 hPa (proxy) e variante dls03 = sfc-700 hPa",
        meaning="Velocita' massima dell'updraft (WMAX) moltiplicata per lo shear profondo: miglior discriminatore europeo di ambienti severi (Taszarek 2017).",
        units="m2/s2",
        inputs=["cape", "windspeed_10m", "winddirection_10m", "wind_speed_500hPa", "wind_direction_500hPa"],
        levels="10 m e 500 hPa (proxy 0-6 km)",
        source=REF_TASZAREK,
        approximations=["DLS da sfc-500 hPa, non 0-6 km AGL (stessa limitazione dello shear)", "variante wmaxshear03 (calcolata in computeSevereIndices con dls03) NON consumata; la variante h03 non e' usata nei gate"],
        limits=["soglia 800 m2/s2 usata in assessConvOrg e nel badge temporale: e' una soglia letteraria applicata a un proxy di shear, non validata localmente"],
        missing_data="CAPE<100 o livelli mancanti -> 0/null; hailMetrics.wmaxshear=0 quando gate grandine non passa",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "var wmaxshear = wmax * dls", "note": "hailMetrics.wmaxshear (computeHailFromParams)"},
            {"file": APP_HTML_SENTINEL, "symbol": "var wmaxshear03 =", "note": "variante 0-3 calcolata e non consumata"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "wmaxshear_ms2", "note": "S1 con riferimento Taszarek"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def wmaxshear(", "note": "riferimento testato"},
        ],
        availability="calcolabile best_match 100% quando CAPE>=100; ECMWF 0% (mancano i venti a 500 hPa)",
        corrections=[],
        client_proposals=["Dichiarare nel tooltip che WMAXSHEAR usa lo shear proxy sfc-500 hPa"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="ehi",
        name="EHI (Energy-Helicity Index) 0-3 km",
        family="composito",
        formula="client: EHI = (CAPE/1000)*(SRH3/150) con gate CAPE>=100 J/kg e SRH3>=20 m2/s2 (altrimenti 0); canonico: (CAPE*SRH3)/160000",
        meaning="Combina instabilita' (CAPE) ed elicita' (SRH): ambiente favorevole a supercelle/tornado.",
        units="adimensionale",
        inputs=["cape", "srh_0_3"],
        levels="0-3 km (SRH proxy sfc-700 hPa)",
        source="Hart & Korotky (1989); Rasmussen & Blanchard (1998), Mon. Wea. Rev. 126; De Martin et al. (2020) per le soglie italiane",
        approximations=["denominatore 150.000 invece del canonico 160.000 (+6,7% sul valore)", "gate e ritorno 0 (non null) sotto soglia: 0 significa 'non calcolato', non 'EHI nullo'", "SRH proxy non interpolato a 3 km AGL"],
        limits=["EHI declassato a display (commento 1.2.4.69), ma mesocycloneEnvironment usa ancora (scp>=1 || ehi>=0.5): contraddizione codice/commento segnalata nel client_proposals"],
        missing_data="CAPE<100 o SRH mancante -> 0 (client) / null nei riferimenti",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeEHI(", "note": "variante client"},
            {"file": APP_HTML_SENTINEL, "symbol": "function mesocycloneEnvironment(", "note": "usa ehi >= 0.5 come OR con scp>=1"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def ehi_app(", "note": "riferimento variante client"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def ehi_canonical(", "note": "riferimento canonico"},
        ],
        availability="calcolabile best_match quando CAPE>=100 e livelli presenti; ECMWF 0%",
        corrections=[],
        client_proposals=["Allineare mesocycloneEnvironment al commento 1.2.4.69 (solo SCP>=1) oppure aggiornare il commento e i test se l'EHI resta gate", "Usare il denominatore canonico 160000 o dichiarare il 150000 come scelta"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="scp",
        name="SCP (Supercell Composite Parameter)",
        family="composito",
        formula="canonico Thompson 2004: (MUCAPE/1000)*(SRH_0-3/50)*(SH_0-6/20); client (calcSCPimproved): (CAPE/1000)*f_shear*f_srh con f_shear=0 se shear<10 altrimenti min(shear/20,1), f_srh=0 se SRH<50 altrimenti min(SRH/100,1.5); environment.py: (CAPE/1000)*(SRH/50)*(EBWD/20)*min(40/|CIN|,4)",
        meaning="Ingredienti di una supercella (CAPE, SRH, shear profondo); SCP>=1 usato come gate di convezione organizzata/mesociclone (Thompson 2004).",
        units="adimensionale",
        inputs=["cape", "shear_0_6 (proxy)", "srh_0_3", "cin (solo variante environment.py)"],
        levels="0-6 km e 0-3 km (proxy)",
        source=REF_THOMPSON04,
        approximations=["TRE varianti diverse nello stesso prodotto: client con SRH/100 (meta' del canonico), tetti 1 e 1,5, gate shear>=10 e SRH>=50; environment.py con fattore CIN non canonico (40/|CIN|, cap 4, neutro 1 se manca); canonico (MUCAPE/1000)*(SRH/50)*(SH/20) senza CIN"],
        limits=["il gate 'SCP>=1' del client e' tarato sulla variante locale /100: non confrontabile con SCP canonico o con letteratura", "environment.py e client non danno lo stesso numero sugli stessi input"],
        missing_data="cape/shear/srh mancanti -> 0 (client) o None (environment.py); CAPE<100 -> 0",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function calcSCPimproved(", "note": "variante client"},
            {"file": APP_HTML_SENTINEL, "symbol": "function detectMesocyclone(", "note": "gate SCP>=1 (via mesocycloneEnvironment)"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def scp_env(", "note": "variante environment.py con CIN"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def scp_canonical(", "note": "riferimento canonico"},
        ],
        availability="client: best_match quando CAPE>=100; ECMWF 0%; environment.py: dipende dal fetch Open-Meteo del radar engine",
        corrections=[],
        client_proposals=["Dichiarare che lo SCP del client e' una variante locale non canonica (SRH/100) oppure allineare a Thompson 2004 e ricalibrare il gate", "Rimuovere/etichettare il fattore CIN nella variante environment.py"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="stp",
        name="STP (Significant Tornado Parameter)",
        family="composito",
        formula="SPC (CIN): (mlCAPE/1500)*(ESRH/150)*(EBWD/12)*((2000-mlLCL)/1000)*((mlCIN+200)/150); SPC fixed: sbCAPE/1500, SRH 0-1 km/150, SH 0-6/20, senza CIN; client: (CAPE/1000)*min(SRH3/50,2)*min(shear/20,1)*clamp((2000-LCL)/1000)*clamp((200-|CIN|)/150); environment.py: (CAPE/1500)*((2000-LCL)/1000)*(SRH1/150)*(EBWD/20)*((200-|CIN|)/150)",
        meaning="Parametro per tornado significativi (F2+): combina CAPE, SRH, shear, LCL basso, CIN debole.",
        units="adimensionale",
        inputs=["cape", "lcl", "srh_0_1", "shear_0_6 (proxy)", "cin"],
        levels="0-1 km, 0-6 km, LCL (approssimato Lawrence)",
        source=REF_THOMPSON03 + "; " + REF_SPC_STP,
        approximations=["client: formula modificata (CAPE/1000 invece di 1500, SRH 0-3/50 con tetto 2 invece di SRH 0-1/150, shear/20, LCL e CIN clampati); NON e' lo STP canonico; commento 'CALCOLATO, NON CONSUMATO' — nessun riferimento a .stp nel client (non mostrato)", "environment.py: usa srh_1km proxy (10m-925hPa), EBWD sfc-500 (non 0-6 km), BWD/20 (SPC operativo usa EBWD/12), CAPE del fornitore spacciata per sbCAPE", "LCL = Lawrence 125*(T-Td) approssimato"],
        limits=["prodotto non validato; in environment.py STP era anche affetto da bug di segno CIN (corretto il 2026-12-30)", "non usare come previsione ne' come probabilita'"],
        missing_data="input mancanti -> 0/null; CIN mancante -> termine neutro (client) o 0 (environment.py)",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "var stp = 0;", "note": "computeSevereIndices, non consumato"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def stp_env(", "note": "variante Python, CIN corretta con abs"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def stp_canonical_effective(", "note": "riferimento SPC"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def stp_canonical_fixed(", "note": "riferimento SPC fixed"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def stp_app_modified(", "note": "riferimento variante client"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def stp_environment_variant(", "note": "riferimento variante environment.py"},
        ],
        availability="client: calcolato quando CAPE>=100 e livelli presenti (mai mostrato); ECMWF 0%; environment.py: dipende dal fetch",
        corrections=["FIX 2026-12-30 environment.py stp_env: CIN usata come magnitudine (|CIN|), prima (200 + CIN)/150 con CIN reale positiva faceva crescere il termine con l'inibizione; test positivi/negativi aggiunti"],
        client_proposals=["Non esporre STP; se esposto, usare la formula SPC e dichiarare il proxy", "Allineare environment.py a EBWD/12 e a un nome 'STP-like' con proxy dichiarati"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="ship",
        name="SHIP / ML-SHIP (Significant Hail Parameter)",
        family="composito",
        formula="SHIP = (CAPE*MR*LR700-500*|T500|*SHR06)/denominatore; SPC: denom 44.000.000 (pagina SHIP) o 42.000.000 (help mesoanalisi), MR in [11,13.6] g/kg, SHR in [7,27] m/s, T500 portata a -5.5 °C, correzioni CAPE<1300, LR<5.8, FZL<2400; client 'ML-SHIP': denom 44e6, MR [7,13.6], SHR [7,30]; environment.py: denom 42e6, MR [11,13.6], SHR [7,27]",
        meaning="Stima ambientale del potenziale di grandine significativa (>= ~5 cm): CAPE, umidita', lapse rate 700-500, temperatura a 500 hPa, shear 0-6 km.",
        units="adimensionale",
        inputs=["cape", "dew_point_2m", "pressure_msl", "temperature_700hPa", "temperature_500hPa", "geopotential_height_700hPa", "geopotential_height_500hPa", "shear_0_6 (proxy)", "freezing_level_height"],
        levels="2 m, 700, 500 hPa, quota di gelo",
        source=REF_SPC_SHIP + "; " + REF_THOMPSON04,
        approximations=["parcel: il client chiama CAPE 'MUCAPE' ma il fornitore non documenta il parcel; MR e' di superficie (non MU); per questo il client lo chiama ML-SHIP", "client: caps 'mediterranei' MR [7,13.6] e SHR [7,30] DICHIARATI come scelta locale al posto dei cap US [11,13.6]/[7,27]", "LR 700-500 geometrico da geopotenziale (approssimazione <0,1%)", "environment.py e client usano denominatori diversi (42e6 vs 44e6) e cap diversi: due numeri diversi per lo stesso input"],
        limits=["non e' una misura di grandine al suolo ne' una previsione: nessuna validazione italiana", "soglie categoria (300-2000 m2/s2 WMAXSHEAR, size_mm 10/20/35/50/80) sono scelte ingegneristiche dichiarate non validate"],
        missing_data="input mancanti -> ship 0 (client) o None (environment.py); gate CAPE<100 o DLS<5 -> none",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeHailFromParams(", "note": "calcolo SHIP + classi dimensione"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def ship_env(", "note": "variante 42e6 caps US"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def ship_spc_canonical(", "note": "riferimento SPC"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def ship_app_ml_proxy(", "note": "riferimento variante client"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def ship_environment_variant(", "note": "riferimento variante environment.py"},
        ],
        availability="client: best_match quando CAPE>=100 e campi presenti; ECMWF 0% (mancano T/Z 700-500 e freezing level)",
        corrections=[],
        client_proposals=["Allineare denominatore e cap fra client e environment.py o dichiarare la differenza nel pannello Fonti", "Commento client 'se SHIP > 0.8' vs codice 'ship > 1.0': allineare il commento alla soglia usata"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    # ------------------------------------------------------------------ PWAT / LCL / LFC / EL / Theta-e / Lapse
    _entry(
        id="pwat",
        name="PWAT / Acqua precipitabile (TCWV)",
        family="termodinamico/idrico",
        formula="PWAT = total_column_integrated_water_vapour (kg/m2 = mm) — valore diretto del modello",
        meaning="Vapore acqueo integrato nella colonna: indicatore di umidita' disponibile per precipitazioni intense.",
        units="mm (kg/m2)",
        inputs=["hourly.total_column_integrated_water_vapour"],
        levels="colonna intera",
        source=REF_OPENMETEO,
        approximations=["valore diretto, non calcolato"],
        limits=["soglie 20/25/30/45-50 mm e '>=25 mm' nella regola indici: indicative non validate sul Mediterraneo"],
        missing_data="pwat_missing (best_match) / ecmwf_pwat_missing (ECMWF)",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "total_column_integrated_water_vapour", "note": "item pwat; regola convIndices"},
            {"file": "scripts/common.py", "symbol": "total_column_integrated_water_vapour", "note": "fetch opzionale in coda, unita' kg/m2"},
        ],
        availability="best_match 22.032/22.032 (100%); ecmwf_ifs 22.032/22.032 (100%)",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="lcl",
        name="LCL (Lifting Condensation Level, approssimato)",
        family="termodinamico",
        formula="LCL ~ 125 * (T2m - Td2m)  [m AGL] (Lawrence 2005), clamp >= 0",
        meaning="Quota a cui il parcel satura sollevandosi: LCL basso favorisce tornado e nubi a base bassa.",
        units="m (AGL)",
        inputs=["temperature_2m", "dew_point_2m"],
        levels="2 m",
        source=REF_LAWRENCE,
        approximations=["formula lineare 125 m/°C: errore tipico di decine di m rispetto al calcolo esatto; richiede T-Td >= 0", "non e' l'LCL di un parcel mixed-layer ne' di un profilo"],
        limits=["usata come gate vorticosi (<=1500 m, 2500 m in stagione fredda) e nello STP: soglie ingegneristiche non validate"],
        missing_data="temperature_dewpoint_missing (null); T-Td<0 -> 0 per clamp",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeLclApprox(", "note": "client"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "sb_lcl = max(LCL_LAWRENCE_M", "note": "environment.py"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "lcl_m", "note": "S1"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def lcl_lawrence_m(", "note": "riferimento testato"},
        ],
        availability="best_match 100% (T/Td 2m); ECMWF 100% (T/Td 2m)",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="lfc",
        name="LFC (Level of Free Convection)",
        family="termodinamico",
        status="BLOCCATO DA DATI MANCANTI",
        formula="quota a cui il parcel sollevato diventa piu' caldo dell'ambiente (cambio di segno di Tv_parcel - Tv_env)",
        meaning="Base della convezione libera: sopra l'LFC il parcel accelera verso l'alto.",
        units="m (ASL o AGL, da dichiarare)",
        inputs=["profilo verticale di T, Td, p (e geo) su molti livelli", "parcel di riferimento"],
        levels="colonna intera",
        source="definizione standard da sounding (AMS Glossary; MetPy lfc)",
        approximations=[],
        limits=["Open-Meteo non espone LFC; il dataset points ha solo T/Td a 850/700 (e T a 500) + T/Td 2m: non basta per un parcel ascent"],
        missing_data="dato assente; nessun null_reason nel prodotto perche' non esiste il campo",
        implementations=[],
        availability="non disponibile",
        corrections=[],
        client_proposals=["Non aggiungere un LFC stimato senza profilo; se si aggiunge un provider con profilo verticale (es. sounding/ERA5 pressure levels), implementarlo come modulo testato"],
    ),
    _entry(
        id="el",
        name="EL (Equilibrium Level)",
        family="termodinamico",
        status="BLOCCATO DA DATI MANCANTI",
        formula="quota a cui Tv_parcel torna uguale a Tv_env sopra il livello di neutralita'",
        meaning="Sommita' dell'updraft (fine della spinta di galleggiamento).",
        units="m (ASL)",
        inputs=["profilo verticale T/Td/p", "parcel"],
        levels="colonna intera fino alla tropopausa",
        source="definizione standard da sounding (AMS Glossary; MetPy el)",
        approximations=[],
        limits=["non esposto da Open-Meteo e non calcolabile con i soli livelli del dataset points"],
        missing_data="dato assente",
        implementations=[],
        availability="non disponibile",
        corrections=[],
        client_proposals=[],
    ),
    _entry(
        id="theta_e_850",
        name="Theta-e 850 hPa (temperatura potenziale equivalente)",
        family="termodinamico",
        formula="theta_e = theta * exp[(3.376/T_L - 0.00254) * r * (1 + 0.81e-3*r)], theta = T_K*(1000/p)^0.2854, r = w_gkg = 1000*0.622*e/(p-e), T_L da Bolton eq. 15",
        meaning="Temperatura potenziale equivalente: combina calore e umidita' (in K); alta theta-e = aria calda e umida.",
        units="K",
        inputs=["temperature_850hPa", "dew_point_850hPa", "relative_humidity_850hPa"],
        levels="850 hPa",
        source=REF_BOLTON,
        approximations=["T_L nel client: forma in T/Td 1/(1/(TdK-56)+ln(TK/TdK)/800)+56; verificato equivalente a Bolton eq. 15 entro 0.027 K su 22.032 coppie (effetto su theta-e <= 0.0014 K)", "e con Magnus 6.112/17.67/243.5; Td da RH con Magnus se Td manca"],
        limits=["soglia 330 K nella regola indici e nel glossario: indicativa, non validata in Italia", "dipende da livelli assenti su ECMWF (0%)"],
        missing_data="dew_point_missing / temperature_missing / ecmwf_pressure_levels_missing",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function indiciThetaE850(", "note": "blocco indici sperimentali"},
            {"file": APP_HTML_SENTINEL, "symbol": "function ensThetaE(", "note": "duplicato nel modulo ensemble (stessa formula, Magnus 17.271/237.7 per Td)"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def theta_e_bolton_k(", "note": "riferimento (eq15 o td_form)"},
        ],
        availability="calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%)",
        corrections=[],
        client_proposals=["Unificare indiciThetaE850 ed ensThetaE (due costanti Magnus diverse)"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="lapse_850_700",
        name="Lapse rate 850-700 hPa",
        family="termodinamico",
        formula="LR = (T850 - T700) / (H_geo(700) - H_geo(850))  [°C/km]; H_geo da geopotenziale con R=6371000, 1.00122",
        meaning="Gradiente termico verticale nello strato 850-700 hPa: instabilita' e potenziale di downdraft (inverted-V).",
        units="°C/km",
        inputs=["temperature_850hPa", "temperature_700hPa", "geopotential_height_850hPa", "geopotential_height_700hPa"],
        levels="850-700 hPa",
        source=REF_BOLTON + " per T; conversione geo del client (approssimazione)",
        approximations=["geopotenziale->geometrico 1.00122: differisce dalla formula standard (R=6356766) di ~5,5 m a 5,5 km (~0,1% sullo spessore, ~0,01 °C/km)", "spessore <= 0,1 km rifiutato", "28/306 punti hanno 850 hPa sotto il suolo (geopotenziale < elevazione) e valori T/wind presenti: il lapse rate usa livelli sotto terra"],
        limits=["soglie 5,5/6,5/7,0 °C/km: indicative, non validate"],
        missing_data="temperature_missing / geopotential_missing / geopotential_thickness_invalid / ecmwf_pressure_levels_missing",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeIndiciSperimentali(", "note": "lapseRate() interna + item lapse_850_700"},
            {"file": APP_HTML_SENTINEL, "symbol": "function detectDownburst(", "note": "lr 850-700 (geo ASL, senza elevazione: differenza cancella la quota)"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def lapse_rate_c_per_km(", "note": "riferimento testato"},
        ],
        availability="calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%)",
        corrections=[],
        client_proposals=["Scartare i livelli di pressione sotto il suolo usando l'elevazione del punto (come ora in environment.py)", "Dichiarare la conversione approssimata"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="lapse_700_500",
        name="Lapse rate 700-500 hPa",
        family="termodinamico",
        formula="LR = (T700 - T500) / (H_geo(500) - H_geo(700))  [°C/km]",
        meaning="Gradiente termico dello strato medio; usato in SHIP e nel glossario.",
        units="°C/km",
        inputs=["temperature_700hPa", "temperature_500hPa", "geopotential_height_700hPa", "geopotential_height_500hPa"],
        levels="700-500 hPa",
        source="SPC SHIP (lapse rate 700-500); conversione geo del client",
        approximations=["stessa conversione geo approssimata; 72/22.032 righe (0,33%) hanno 700 hPa sotto il suolo (un punto)", "LR 700-500 usato in SHIP; il downburst usa invece il lapse rate 850-700"],
        limits=["soglie 6,0/7,5 °C/km indicative; correzione SHIP lr<5,8 e' scelta SPC non locale"],
        missing_data="temperature_missing / geopotential_missing / geopotential_thickness_invalid / ecmwf_pressure_levels_missing",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeIndiciSperimentali(", "note": "item lapse_700_500"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeHailFromParams(", "note": "lr 700-500 per SHIP"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "lr = (t700 - t500) / dh_km", "note": "lr_700_500 con fallback geopotenziale grezzo"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def lapse_rate_c_per_km(", "note": "riferimento testato"},
        ],
        availability="calcolabile best_match 100%; ECMWF 0%",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="mwpi",
        name="MWPI (Microburst Wind Potential Index, proxy downburst)",
        family="composito",
        formula="Pryor (2010): MWPI = CAPE/100 + Gamma + (T-Td)850 - (T-Td)670; client: CAPE/100 + Gamma(850-700, solo se >= 5.5 °C/km) + (T-Td)850 - (T-Td)700",
        meaning="Potenziale di downburst (microburst): CAPE, lapse rate ripido e aria secca in quota rispetto al basso.",
        units="adimensionale (K + J/kg/100)",
        inputs=["cape", "temperature_850hPa", "dew_point_850hPa", "temperature_700hPa", "dew_point_700hPa", "relative_humidity_850hPa", "relative_humidity_700hPa", "geopotential_height_850hPa", "geopotential_height_700hPa"],
        levels="850 e 700 hPa (700 usato come proxy di 670 hPa)",
        source=REF_PRYOR,
        approximations=["670 hPa sostituito da 700 hPa (proxy dichiarato nel codice)", "termine Gamma azzerato se < 5.5 °C/km (regola del client, non nella formula originale)", "Td da dew_point_*hPa o Magnus da RH", "se CAPE < 600 il client ritorna mwpi=0: 0 significa 'non calcolato', non 'MWPI nullo'"],
        limits=["disponibile solo con Sviluppo ON (downburst e' indice sperimentale/Dev); pesi dello score downburst (0.30/0.20/0.20/0.10/0.10/0.10) calibrati qualitativamente, non da ROC"],
        missing_data="CAPE<600 o T850/T700 mancanti -> mwpi=0 (out non null); nessun null_reason dedicato",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function detectDownburst(", "note": "mwpi + score downburst"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def mwpi_pryor2010(", "note": "riferimento"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def mwpi_downburst_proxy(", "note": "riferimento variante client"},
        ],
        availability="best_match 100% (con CAPE>=600); ECMWF 0% (T/Td livelli assenti). Snapshot 2026-12-29: CAPE max 320 J/kg (BM) -> MWPI mai attivato",
        corrections=[],
        client_proposals=["Distinguere mwpi null (non calcolato) da 0; etichettare il proxy 700 hPa e il gate Gamma>=5.5", "Aggiungere MWPI al glossario Fonti"],
        formula_check="VERIFICATO SOLO IL RIFERIMENTO (implementazione client non testata da test dedicati)",
    ),
    _entry(
        id="dcape",
        name="DCAPE (Downdraft CAPE)",
        family="termodinamico",
        status="BLOCCATO DA DATI MANCANTI",
        formula="DCAPE = integrale fra livello di partenza del downdraft (es. 600-700 hPa) e superficie di g*(Tv_env - Tv_downdraft)/Tv_env dz",
        meaning="Energia potenziale del downdraft: indicatore di raffiche discendenti.",
        units="J/kg",
        inputs=["profilo verticale T/Td/p", "parcel saturo discendente"],
        levels="colonna intera (almeno 700-1000 hPa con piu' livelli)",
        source="Gilmore & Wicker (1998), Wea. Forecasting 13:396-409",
        approximations=[],
        limits=["non implementato nel client ne' in Python; il dataset points ha solo T/Td 850/700 + T 500 + 2m: profilo insufficiente per un integrale di downdraft"],
        missing_data="dato assente",
        implementations=[],
        availability="non disponibile",
        corrections=[],
        client_proposals=[],
    ),
    # ------------------------------------------------------------------ Radar severe stack (proprietari / derivati)
    _entry(
        id="vil_density",
        name="VIL density",
        family="radar/grandine",
        formula="VIL density = VIL[kg/m2] / echo_top[m] * 1000  [g/m3]",
        meaning="Densita' della colonna d'acqua liquida integrata: indicatore di grandine (Amburn & Wolf 1997).",
        units="g/m3",
        inputs=["VIL (Radar-DPC)", "ETM (echo top)"],
        levels="colonna radar 2D (mosaico DPC)",
        source=REF_AMBURN,
        approximations=["ETM del DPC ha soglia non documentata; VMI clippata a 10 dBZ -> spessore approssimato"],
        limits=["soglia 3.5 g/m3 e' riferimento bibliografico (90% dei casi severi in USA, abstract), non validata in Italia", "non e' un prodotto del client punti ma del radar_engine (severe_stack)"],
        missing_data="no_valid_vil_or_echo_top; vil_product_missing; etm_product_missing",
        implementations=[
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def vil_density(", "note": "S2"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def vil_density_g_m3(", "note": "riferimento testato"},
        ],
        availability="radar_engine: quando VIL ed ETM sono nel bundle (run reali); snapshot repo: vedi data/radar/latest.json",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="mesh",
        name="MESH / SHI (Maximum Estimated Size of Hail)",
        family="radar/grandine",
        proprietary=True,
        formula="E(Z)=5e-6*10^(0.084*Z)*W(Z); SHI=0.1*int_{H0}^{H(-20)} W_T(H)*E(Z) dH; MESH=2.54*sqrt(SHI) [mm]",
        meaning="Stima radar della dimensione massima attesa di grandine da riflettivita' verticale (10 CAPPI DPC da 1 km).",
        units="mm",
        inputs=["CAPPI_1..10 Radar-DPC (dBZ)", "H0 = quota 0 °C (freezing_level_height)", "H(-20 °C) da profilo T Open-Meteo"],
        levels="CAPPI 1-10 km slm, passo 1 km",
        source=REF_WITT,
        approximations=["dh=1000 m fisso (Witt usa spessori adattivi 250 m-1 km)", "H0/H-20 da NWP e non da sounding; quote ASL (Witt usa ARL)", "CAPPI DPC interpolati e lisciati; nessun CAPPI sotto 1 km", "calibrazione 2.54 su 147 casi USA (75° percentile)", "MESH e' stima, non misura: sovrastima nota (Picca & Ryzhkov 2012 in Murillo & Homeyer 2019)"],
        limits=["nessuna validazione italiana; resta proxy sperimentale (sezione 3.2 del disciplinare)", "richiede >=4 livelli CAPPI in copertura, altrimenti null con cappi_levels<4"],
        missing_data="cappi_levels<4; pixel_coverage_below_4_levels; thermal_levels_missing; cappi_grid_mismatch; witt_table_unavailable",
        implementations=[
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def mesh_from_cappi(", "note": "S2 Witt et al. 1998"},
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def hail_layer(", "note": "orchestrazione + null_reason"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def mesh_mehs_mm(", "note": "riferimento eq. 6"},
        ],
        availability="radar_engine: quando il set CAPPI e' disponibile (gate grandine); non nel client punti",
        corrections=[],
        client_proposals=["Distinguere in UI segnale radar / stima MESH / osservazione verificata (sezione 3.2)"],
        formula_check="COMPLETATO E VERIFICATO (test esistenti test_mesh_overhang_bunkers.py)",
    ),
    _entry(
        id="overhang",
        name="Overhang / nucleo elevato",
        family="radar/struttura",
        proprietary=True,
        formula="dBZ6 - dBZ2 per colonna; elevated_core: dBZ(6 km)>=45 e dBZ(2 km)<45; strong: dBZ(6 km)>=50",
        meaning="Presenza di eco intensa in quota sopra eco debole al basso (struttura compatibile con grandine/updraft).",
        units="dBZ (gradiente) e conteggi di colonne",
        inputs=["CAPPI_2", "CAPPI_6"],
        levels="2 km e 6 km slm",
        source=REF_ENG,
        approximations=["soglie 45/50 dBZ e quote 2/6 km: SCELTA INGEGNERISTICA (nessuna calibrazione)", "maschera cella/tracking; fallback finestra +/-45 km dichiarato in footprint.source"],
        limits=["descrive una struttura, non prova rotazione ne' grandine al suolo"],
        missing_data="cappi_low_or_high_missing; no_overlapping_cappi_coverage; no_column_with_echo_both_levels",
        implementations=[
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def overhang_layer(", "note": "S2b"},
        ],
        availability="radar_engine quando CAPPI_2 e CAPPI_6 sono presenti",
        corrections=[],
        client_proposals=[],
    ),
    _entry(
        id="bunkers_rm_lm",
        name="Bunkers RM/LM (storm motion)",
        family="cinematico",
        proprietary=True,
        formula="moto medio 0-6 km (trapezio sulle quote) +/- 7.5 m/s lungo la perpendicolare dello shear V(6 km)-V(sup); RM = +deviazione a destra (emisfero nord), LM = -",
        meaning="Moto atteso di una supercella right-mover/left-mover; descrittore ambientale, non prova di rotazione.",
        units="m/s (u,v) + direzione verso",
        inputs=["profilo vento con quote (Open-Meteo environment.py)", "moto osservato dal tracking (opzionale, per la deviazione)"],
        levels="0-6 km AGL (richiede profilo che copra 6 km e parta da <=500 m)",
        source=REF_BUNKERS,
        approximations=["offset 7.5 m/s e' euristica Bunkers", "profilo wind_profile_nodes: fino al 2026-12-30 mescolava 10 m AGL con quote ASL (corretto con l'elevazione del fornitore e scarto livelli sotto il suolo)", "moto osservato dal tracking limitato dal gate cinematico 200 km/h"],
        limits=["non validato quantitativamente; rotation_measurable resta false"],
        missing_data="wind_profile_incomplete_0_6km; shear_below_1ms; observed_motion_missing; observed_motion_above_kinematic_gate",
        implementations=[
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def bunkers_rm_lm(", "note": "S1b"},
            {"file": "scripts/radar_engine/phase2/environment.py", "symbol": "def bunkers_right_mover(", "note": "media aritmetica (usata per SRH)"},
            {"file": APP_HTML_SENTINEL, "symbol": "function bunkersRM(", "note": "client: meanWindStrata con quote AGL"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def bunkers_rm(", "note": "riferimento testato"},
        ],
        availability="environment.py: quando il profilo orario con quote copre 6 km; dopo la correzione AGL, solo dove 6 km AGL sono realmente coperti",
        corrections=["FIX 2026-12-30 environment.py: quote del profilo vento convertite da ASL a AGL con l'elevazione del fornitore e livelli sotto il suolo scartati (prima un punto a 3000 m poteva avere un profilo '0-6 km' di soli ~3 km reali)"],
        client_proposals=["Nel client, filtrare i livelli sotto il suolo (usando store.elevation) prima di levels03/levels06/levelsAGLTable"],
        formula_check="COMPLETATO E VERIFICATO (test esistenti + nuovo test elevazione)",
    ),
    _entry(
        id="overshooting_top",
        name="Overshooting Top (OT)",
        family="satellite/convezione",
        proprietary=True,
        formula="rilevamento IR 10.8 um: gradiente/anomalia fredda di pixel rispetto all'anvil; soglie ctt/anvil/anomaly/ring in satellite_ot.py",
        meaning="Cupola fredda che supera la sommita' dell'incudine: indicatore di updraft intenso.",
        units="booleano + confidenza qualitativa (high/medium/low)",
        inputs=["IR_108 (MSG SEVIRI 10.8 um, Radar-DPC griglia TM 1 km)"],
        levels="nube (IR)",
        source=REF_BEDKA,
        approximations=["confidenza 3+ pixel high, 1-2 medium: SCELTA INGEGNERISTICA"],
        limits=["non e' una misura di rotazione ne' di grandine; dipende dalla risoluzione IR e dalla copertura del frame"],
        missing_data="ir108_frame_unavailable; no_valid_ir_pixels; ot_evaluation_failed",
        implementations=[
            {"file": "scripts/radar_engine/severe_stack.py", "symbol": "def ot_layer_from_grid(", "note": "S3 riuso phase2/satellite_ot.py"},
        ],
        availability="radar_engine quando IR_108 e' disponibile",
        corrections=[],
        client_proposals=[],
    ),
    _entry(
        id="soi",
        name="SOI (Structural Organization Index) — indice proprietario",
        family="radar/organizzazione",
        proprietary=True,
        formula="SOI = 100 * (0.25*intensity_core + 0.30*organization + 0.10*core_morphology + 0.15*persistence + 0.20*growth_sustained); SOI v2 = somma pesata di base/hook/structure/ot/lightning con rinormalizzazione sui presenti",
        meaning="Descrittore morfologico composito 0-100 dell'organizzazione delle strutture convettive radar; NON una diagnosi, NON una probabilita', NON severita'.",
        units="punteggio 0-100 (bande unorganized/organized/strong/intense)",
        inputs=["track radar (VMI DPC): dBZ max/medio, Organization Score, morfologia, persistenza, crescita; Fase 2: hook, structure, OT, fulmini"],
        levels="mosaico radar 2D (nessun Doppler: rotazione non misurabile)",
        source="indice proprietario MeteoRisk; sezione 3 del disciplinare (calibrazione SOI)",
        approximations=["pesi storici non calibrati su dataset etichettato", "soi_v2 pesa 0.00 l'ambiente NWP (rimosso il 2026-11-21); bande soi_v2 diverse da SOI"],
        limits=["rotation_measurable=false (no Doppler DPC)", "soi_v2 < soi di ~20 punti per costruzione (componenti hook/ot spesso 0)"],
        missing_data="componenti assenti -> None (esclusi e peso rinormalizzato in soi_v2); tutti assenti -> null",
        implementations=[
            {"file": "scripts/radar_engine/convective_structure.py", "symbol": "def structural_organization_index(", "note": "SOI Fase 1"},
            {"file": "scripts/radar_engine/phase2/aggregate.py", "symbol": "soi_v2", "note": "SOI v2"},
        ],
        availability="radar_engine: data/radar/convective_structures.json (quando il run radar pubblica strutture)",
        corrections=["Nessuna modifica: la calibrazione SOI/MESH e' l'oggetto della sezione 3 del disciplinare (altro intervento)"],
        client_proposals=["Mantenere etichette 'descrittore' e rotation_measurable=false"],
    ),
    _entry(
        id="hail_size_class",
        name="Classe dimensionale grandine NWP (WMAXSHEAR + SHIP)",
        family="proprio/composito",
        proprietary=True,
        formula="classi WMAXSHEAR_adj: <300 none, 300-500 small (10 mm), 500-1000 small-medium (20), 1000-1500 medium-large (35), 1500-2000 large (50), >=2000 very-large (80); WMAXSHEAR_adj = WMAXSHEAR * fzlPenalty(4000-4500 m) * codeBoost(96/99=1.2); boost small-medium->medium-large se SHIP>1; melting gate >4500 m declassa small/small-medium a none e medium-large a small-medium",
        meaning="Categoria descrittiva del potenziale di grandine da NWP (non probabilita', non misura).",
        units="categoria + mm nominali",
        inputs=["cape", "shear_0_6 (proxy)", "freezing_level_height", "weathercode", "ship"],
        levels="colonna (WMAXSHEAR) + quota di gelo AGL",
        source=REF_TASZAREK + "; " + REF_SPC_SHIP + "; soglie e penalita': " + REF_ENG,
        approximations=["soglie in WMAXSHEAR, fzlPenalty, melting gate, codeBoost e dimensioni mm: tutte SCELTE INGEGNERISTICHE non validate in Italia", "commento 'se SHIP > 0.8' vs codice 'ship > 1.0'", "fzlPenalty continua solo 4000-4500 m (oltre 4500 solo melting gate)"],
        limits=["nessuna validazione contro osservazioni di grandine", "entra nel fill dei rischi come livello L1-L4 -> da trattare come sperimentale"],
        missing_data="gate CAPE<100 o dls<5 -> none/size 0; fzl mancante -> nessuna penalita' melting (fail-open dichiarato)",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeHailFromParams(", "note": "classi + SHIP"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeHailMetrics(", "note": "estrazione parametri"},
        ],
        availability="best_match quando CAPE>=100 e campi presenti; ECMWF raramente (mancano T/Z 700-500 e freezing level)",
        corrections=[],
        client_proposals=["Etichettare nel pannello rischi come 'stima NWP non validata'; non usare come previsione di dimensione"],
    ),
    _entry(
        id="hail_prob_score",
        name="Score potenziale grandine (computeHailProb)",
        family="proprio/composito",
        proprietary=True,
        formula="env = media pesata di 0.35*min(SHIP/3,1) + 0.30*min((WMS-300)/1700,1) + 0.20*min((CAPE-100)/2400,1) + 0.15*min((shear-5)/25,1) (pesi rinormalizzati sui presenti); score = trigger*(0.45+0.55*env) con trigger da codice WMO/rovescio/pioggia; correzioni FZL>4000/4500 e CIN>150; livello 0-5 da score 0.15/0.3/0.5/0.7",
        meaning="Score euristico 0-1 del potenziale di grandine (non probabilita' calibrata).",
        units="score 0-1 + livello 0-5",
        inputs=["cape", "ship", "wmaxshear", "shear_0_6", "fzl_agl", "cin", "code", "rain", "showers"],
        levels="colonna",
        source=REF_ENG,
        approximations=["tutti i pesi e le soglie sono SCELTE INGEGNERISTICHE non calibrate; il nome 'HailProb' e i commenti parlano di probabilita' ma il valore e' uno score"],
        limits=["non e' una probabilita' calibrata; usare solo come indicatore sperimentale (Dev)"],
        missing_data="senza CAPE/SHIP/WMAXSHEAR/shear -> score 0 con reason; input mancanti esclusi dalla media pesata",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeHailProb(", "note": "metrica hail prob (Dev)"},
        ],
        availability="best_match quando CAPE>0; ECMWF limitato",
        corrections=[],
        client_proposals=["Rinominare 'score potenziale grandine' (non 'probabilita') e dichiarare i pesi non calibrati"],
    ),
    _entry(
        id="downburst_score",
        name="Score downburst (con MWPI)",
        family="proprio/composito",
        proprietary=True,
        formula="score = 0.30*sCape + 0.20*sDry + 0.20*sLr + 0.10*sDd + 0.10*sWbz + 0.10*sTrig; soglie 0.34/0.50/0.68/0.84; gate CAPE>=600, lr>=5.0; strutturato se score>=0.5 e sDry>=0.4 e lr>=6.0",
        meaning="Potenziale di raffiche convettive discendenti (microburst) in ambiente mediterraneo; include MWPI proxy.",
        units="score 0-1 + livello 0-4",
        inputs=["cape", "code", "rain", "showers", "t850/t700", "td850/td700 (o RH)", "z850/z700", "freezing_level_height"],
        levels="850-700 hPa + quota di gelo",
        source=REF_PRYOR + "; pesi: Miglietta et al. (2025) citato come contesto + " + REF_ENG,
        approximations=["caps e coefficienti dello score calibrati qualitativamente (dichiarato nel codice: non da ROC)", "sCape saturato a 2600 J/kg, sDry (dd700-3)/12, sLr (lr-5.5)/3, sDd (dd700-dd850-2)/6, sWbz finestra 2.2-4.5 km AGL", "z700/z850 fallback a 3000/1500 m se mancano (default silenzioso)"],
        limits=["solo Sviluppo (Dev); nessuna validazione empirica"],
        missing_data="CAPE<600 o T850/T700 mancanti -> level 0, mwpi 0; lr<5 -> level 0",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function detectDownburst(", "note": "downburst score + MWPI"},
        ],
        availability="best_match 100% (CAPE>=600 raro in inverno); ECMWF 0%",
        corrections=[],
        client_proposals=["Evitare default 3000/1500 m se geopotenziale manca (null + motivo)", "Dichiarare i pesi non calibrati nella legenda"],
    ),
    _entry(
        id="conv_index",
        name="Indice Convezione (score termodinamico + shear)",
        family="proprio/composito",
        proprietary=True,
        formula="termo = pesi 0.45*clamp((CAPE-250)/3750) + 0.30*clamp(-LI/9) + 0.25*clamp((K-15)/25) (pesi rinormalizzati); * cinPenalty (1 sotto 100 J/kg, 0 oltre 350); con shear: 0.55*termo + 0.45*(0.6*clamp(shear/30)+0.4*clamp(SRH/250)) + 0.05/0.05 cross-check SCP/WMAXSHEAR; livelli 0-5 da score 0.15/0.30/0.50/0.70",
        meaning="Score 0-1 del potenziale convettivo ambientale (Dev).",
        units="score 0-1 + livello 0-5",
        inputs=["cape", "li", "k_index", "cin", "shear_0_6", "srh_0_3", "wmaxshear", "scp", "code"],
        levels="colonna + livelli 850/700/500 per K",
        source=REF_ENG + "; soglie CAPE/LI/K da letteratura USA (NWS/SPC) citate nel codice, non validate in Italia",
        approximations=["saturazioni e pesi ingegneristici; K da K-index calcolato (non dal campo sorgente nullo)"],
        limits=["'probabilita' rinominata 'Potenziale' in 10.52.20.0: resta score non calibrato; visibile solo in Dev"],
        missing_data="CAPE/LI/K tutti mancanti -> noData (n/d); input mancanti esclusi dalla media pesata",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeConvectiveIndex(", "note": "metrica conv (Dev)"},
            {"file": APP_HTML_SENTINEL, "symbol": "function cinPenalty(", "note": "penalita' CIN continua"},
        ],
        availability="best_match; ECMWF solo CAPE (LI/K null)",
        corrections=[],
        client_proposals=[],
    ),
    _entry(
        id="thunder_potential",
        name="Potenziale temporalesco (computeThunderProb)",
        family="proprio/composito",
        proprietary=True,
        formula="env = pesi 0.40*clamp((CAPE-150)/3750) + 0.35*clamp(-LI/9) + 0.25*clamp((K-15)/25) (rinormalizzati); trigger da codice WMO/rovescio (0.12+0.28*env .. 1); score = clamp(trigger*(0.55+0.45*env)) * cinPenalty; livelli 0-5 da score",
        meaning="Score 0-1 del potenziale temporalesco ambientale + innesco (Dev); NON una probabilita'.",
        units="score 0-1 + livello 0-5",
        inputs=["cape", "li", "k_index", "cin", "code", "rain", "showers"],
        levels="colonna + 850/700/500",
        source=REF_ENG,
        approximations=["trigger e pesi euristici non calibrati"],
        limits=["il nome storico 'Prob. Temp.' e' stato rinominato 'Potenziale'; nessuna probabilita' calibrata"],
        missing_data="CAPE/LI/K mancanti -> n/d",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeThunderProb(", "note": "metrica thunderprob (Dev)"},
        ],
        availability="best_match; ECMWF limitato",
        corrections=[],
        client_proposals=[],
    ),
    _entry(
        id="mesocyclone_potential",
        name="Potenziale mesociclonico (computeMesocycloneProb)",
        family="proprio/composito",
        proprietary=True,
        formula="score = 0.45*rot + 0.35*cin + 0.20*termo; rot da EHI>=0.5 + SCP>=1 + WMAXSHEAR>=600 + scLevel; cin da shear>=15 + SRH; termo da CAPE>=100; dataCompleteness a parte; livelli 0-5 da score",
        meaning="Score di famiglia 0-1 di ambiente favorevole a convezione organizzata/mesociclone (Dev).",
        units="score 0-1 + livello 0-5",
        inputs=["cape", "srh_0_3", "shear_0_6", "scp", "wmaxshear", "code", "rain", "prob", "scLevel"],
        levels="colonna + 0-3/0-6 km",
        source=REF_ENG,
        approximations=["pesi 0.45/0.35/0.20 e rampe: SCELTE INGEGNERISTICHE non calibrate; campo 'prob' nel risultato non e' una probabilita' (confidenceType='non calibrata')"],
        limits=["solo Dev; usare come potenziale, non come previsione"],
        missing_data="tutti i campi mancanti -> n/d; confidence null con confidenceType non calibrata",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function computeMesocycloneProb(", "note": "metrica mesocicloni (Dev)"},
        ],
        availability="best_match; ECMWF parziale (CAPE si', shear/SRH no)",
        corrections=[],
        client_proposals=["Rinominare il campo 'prob' in 'score' per evitare di attribuire probabilita'"],
    ),
    _entry(
        id="vorticosi_potential",
        name="Ambiente favorevole a vortici (detectVorticosi + score)",
        family="proprio/composito",
        proprietary=True,
        formula="gate: CAPE>=150, shear_0_6>=15 m/s, SRH_0-3>=80, LCL<=1500 m (2500 m nov-feb), codice WMO 95-99 -> livello 1; score 0-1 dalla mappa del livello",
        meaning="Indicatore ambientale (non osservazione) di condizioni compatibili con vortici/trombe; non prova di rotazione.",
        units="livello 0-1 + score 0-1",
        inputs=["cape", "shear_0_6", "srh_0_3", "lcl", "code", "temperature_2m", "dew_point_2m"],
        levels="0-3/0-6 km proxy + LCL",
        source="Pucik et al. (2015); Taszarek et al. (2017/2020); Ingrosso et al. (2020) citati nel codice; soglie: " + REF_ENG,
        approximations=["proxy di shear/SRH non 0-3/0-6 km AGL", "stagionalita' hslcFactor mese: 0.5/1.0 empirica"],
        limits=["solo Dev; nessuna validazione"],
        missing_data="gate falliti -> level 0",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function detectVorticosi(", "note": "gate ambiente vortici"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeVorticosiProb(", "note": "score potenziale (Dev)"},
        ],
        availability="best_match; ECMWF 0% (mancano shear/SRH)",
        corrections=[],
        client_proposals=[],
    ),
    _entry(
        id="prob_tornado_ingrosso",
        name="Occorrenza climatologica condizionata (Ingrosso 2023, Eq. 3)",
        family="proprio/composito",
        proprietary=True,
        formula="log10(P) = -6.6 + WMAX / (3.1 + 5.2*WMAX/WS700), WMAX = sqrt(2*CAPE), WS700 = dls03 (shear sfc-700 hPa)",
        meaning="Stima empirica di occorrenza climatologica condizionata da Ingrosso (2023); dominio atteso 1e-7..1e-3, NON 0-1.",
        units="occorrenza (10^logP), non probabilita' 0-1",
        inputs=["cape", "shear_0_3 (dls03 proxy)"],
        levels="sfc-700 hPa",
        source="Ingrosso et al. (2023) Eq. 3 (citato nel codice)",
        approximations=["WS700 = dls03 sfc-700 hPa (proxy); formula originale su sounding"],
        limits=["calcolato e NON consumato ne' mostrato (solo Dev, commento 'non validata su dati italiani — NON e' un rischio 0-1')", "§0 regola 11: non attribuire probabilita' a prodotti non calibrati"],
        missing_data="CAPE<=0 o dls03<=0 -> null",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "var probTornado = null;", "note": "computeSevereIndices, non consumato"},
        ],
        availability="calcolabile best_match quando CAPE>=100 e livelli presenti; non esposto",
        corrections=[],
        client_proposals=["Mantenere non esposto; se esposto, etichettare come occorrenza climatologica non validata e senza campi 'prob'"],
    ),
    _entry(
        id="craven_brooks",
        name="CAPE x DLS (Craven & Brooks 2004)",
        family="composito",
        formula="CAPE * DLS (J/kg * m/s)",
        meaning="Prodotto CAPE x shear profondo: combinazione di instabilita' e organizzazione.",
        units="J/kg * m/s",
        inputs=["cape", "shear_0_6 (proxy)"],
        levels="0-6 km (proxy sfc-500)",
        source="Craven & Brooks (2004), Wea. Forecasting 19:1046-1055 (citato nel codice)",
        approximations=["DLS proxy sfc-500 hPa"],
        limits=["calcolato e NON consumato (computeSevereIndices, 'CALCOLATO, NON CONSUMATO')"],
        missing_data="cape o shear null -> null",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "var craven =", "note": "computeSevereIndices, non consumato"},
        ],
        availability="calcolabile best_match quando CAPE>=100; non esposto",
        corrections=[],
        client_proposals=[],
    ),
    # ------------------------------------------------------------------ Indici termici e nebbia
    _entry(
        id="heat_index",
        name="Heat Index (NOAA/NWS Rothfusz)",
        family="termico/biometeorologico",
        formula="HI = polinomio di Rothfusz in T (°C) e RH (%) con correzioni RH<13% (27-44 °C) e RH>85% (27-31 °C); sotto 27 °C ritorna T",
        meaning="Temperatura percepita per caldo umido.",
        units="°C",
        inputs=["temperature_2m (singleTemp)", "relativehumidity_2m"],
        levels="2 m",
        source=REF_HEAT,
        approximations=["coefficienti Celsius derivati dalla regressione °F; correttezza verificata su esempio NWS 90 °F/70% -> 105,9 °F (41,1 °C)", "sotto 27 °C ritorna T: non distingue 'non applicabile' da 'valore'"],
        limits=["sviluppato per clima USA, non validato in Italia; soglie 27/32/41/54 °C = categorie NWS (non soglie di allerta italiane)", "usato solo nella metrica termica Dev, non nel badge caldo (che usa Tmax secca)"],
        missing_data="T o RH null -> null",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function calcHeatIndex(", "note": "formula"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeThermalRisk(", "note": "livelli 1-5"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def heat_index_rothfusz_c(", "note": "riferimento testato"},
        ],
        availability="best_match/ECMWF 100% T/RH; snapshot invernale 2026-12-29: T max quasi sempre <27 °C -> heat index = T (non applicabile)",
        corrections=[],
        client_proposals=["Restituire null sotto 27 °C invece della temperatura, per non ambiguita'"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="humidex",
        name="Humidex (Masterton & Richardson 1979)",
        family="termico/biometeorologico",
        formula="H = T + 0.5555*(e - 10), e = 6.11*exp(5417.7530*(1/273.16 - 1/(Td+273.16)))",
        meaning="Temperatura di disagio percepito (aria umida).",
        units="°C (indice)",
        inputs=["temperature_2m", "dew_point_2m (o RH -> Magnus se manca)"],
        levels="2 m",
        source=REF_HUMIDEX,
        approximations=["formula Environment Canada; Td da Magnus (17.625/243.04) se manca il dew point"],
        limits=["categorie 30/35/40/46 = riferimento canadese, non validato in Italia"],
        missing_data="T o Td null -> null",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function calcHumidex(", "note": "formula"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeThermalRisk(", "note": "livelli 1-5"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def humidex(", "note": "riferimento testato"},
        ],
        availability="best_match/ECMWF 100%",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="wind_chill",
        name="Wind Chill (Osczevski & Bluestein 2005)",
        family="termico/biometeorologico",
        formula="T_wc = 13.12 + 0.6215*T - 11.37*V^0.16 + 0.3965*T*V^0.16  (T °C, V km/h); ritorna T se T>10 °C o V<=4.8 km/h",
        meaning="Temperatura percepita per vento e freddo.",
        units="°C",
        inputs=["temperature_2m (o tempMin)", "windspeed_10m"],
        levels="2 m / 10 m",
        source=REF_WINDCHILL,
        approximations=["valida per T<=10 °C e V>4.8 km/h; fuori dominio ritorna T (il livello puo' risultare 'Basso rischio' con T<0 e vento debole)"],
        limits=["soglie -27/-39/-47/-55 °C = riferimento canadese; non validate in Italia"],
        missing_data="T o vento null -> null",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function calcWindChill(", "note": "formula"},
            {"file": APP_HTML_SENTINEL, "symbol": "function computeThermalRisk(", "note": "livelli 0-5"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def wind_chill_c(", "note": "riferimento testato"},
        ],
        availability="best_match/ECMWF 100%; snapshot 2026-12-29: applicabile su ore fredde/ventose",
        corrections=[],
        client_proposals=[],
        formula_check="COMPLETATO E VERIFICATO",
    ),
    _entry(
        id="fog_score",
        name="fogScoreC (indice ambientale nebbia 0-100)",
        family="proprio/visibilita",
        proprietary=True,
        formula="score = round(100*(0.55*sat + 0.25*calm + 0.20*hum)); sat=clamp((4-DPD)/3), calm=clamp((22-V)/(18)), hum=clamp((RH-80)/20); colorazione solo se score>=75 e V<=4 km/h e RH>=95% nella stessa ora",
        meaning="Punteggio euristico di condizioni favorevoli alla nebbia (non la visibilita' osservata, non una probabilita').",
        units="punti 0-100",
        inputs=["temperature_2m", "dew_point_2m", "windspeed_10m", "relativehumidity_2m"],
        levels="2 m / 10 m",
        source=REF_ENG,
        approximations=["soglie e pesi 0.55/0.25/0.20: SCELTA INGEGNERISTICA dichiarata; definizione fogScoreC duplicata due volte identica nel client (una sola usata); fasce 25-49/50-74 di fatto irraggiungibili perche' il valore e' pubblicato solo se >=75"],
        limits=["non e' un indice validato: il campione METAR 43 stazioni/1.649 bollettini non basta per tarare (dichiarato nel codice)", "il badge/fill nebbia usa la visibilita' prevista, non fogScoreC"],
        missing_data="T/Td/vento/RH null -> null",
        implementations=[
            {"file": APP_HTML_SENTINEL, "symbol": "function fogScoreC(", "note": "definizione duplicata (identica)"},
            {"file": "scripts/quality/index_formulas.py", "symbol": "def fog_score_c(", "note": "riferimento testato"},
        ],
        availability="best_match/ECMWF 100%",
        corrections=[],
        client_proposals=["Rimuovere la seconda definizione duplicata di fogScoreC", "Etichettare come indice ambientale euristico nel tooltip"],
        formula_check="COMPLETATO E VERIFICATO",
    ),
]

_BY_ID = {e["id"]: e for e in INDEX_CATALOG}


def catalog():
    """Copia superficiale del catalogo (lista di dict)."""
    return [dict(e) for e in INDEX_CATALOG]


def by_id(index_id):
    return _BY_ID.get(index_id)


def ids():
    return [e["id"] for e in INDEX_CATALOG]


def validate_catalog():
    """Validazione strutturale del catalogo. Ritorna lista di errori (vuota = ok)."""
    errors = []
    seen = set()
    required = ("id", "name", "family", "status", "formula", "meaning", "units",
                "inputs", "levels", "source", "approximations", "limits",
                "missing_data", "implementations", "availability", "corrections",
                "client_proposals", "validation_metrics")
    for e in INDEX_CATALOG:
        eid = e.get("id")
        if not eid:
            errors.append("voce senza id: %r" % (e,))
            continue
        if eid in seen:
            errors.append("id duplicato: %s" % eid)
        seen.add(eid)
        for k in required:
            if k not in e:
                errors.append("%s: campo mancante %s" % (eid, k))
        if e.get("status") not in VALID_STATUSES:
            errors.append("%s: status non ammesso %r" % (eid, e.get("status")))
        if not isinstance(e.get("implementations"), list):
            errors.append("%s: implementations non lista" % eid)
        if e.get("status") == "NON IMPLEMENTATO" and e.get("implementations"):
            errors.append("%s: NON IMPLEMENTATO ma ha implementazioni" % eid)
    return errors


def verify_anchors(root="."):
    """Verifica che ogni simbolo dichiarato esista davvero nel file indicato.

    Ritorna (checked, missing): lista di stringhe mancanti. Per il client HTML
    il file viene risolto con glob mri-light-*.html nella radice del repo
    (cosi' il controllo sopravvive al bump di versione)."""
    root = os.path.abspath(root)
    app_files = sorted(glob.glob(os.path.join(root, "mri-light-*.html")))
    cache = {}
    checked = 0
    missing = []
    for e in INDEX_CATALOG:
        for imp in e.get("implementations") or []:
            f = imp.get("file")
            sym = imp.get("symbol")
            if not f or not sym:
                missing.append("%s: implementazione senza file/symbol" % e["id"])
                continue
            if f == APP_HTML_SENTINEL:
                if not app_files:
                    missing.append("%s: nessun mri-light-*.html in %s" % (e["id"], root))
                    continue
                path = app_files[-1]
            else:
                path = os.path.join(root, f.replace("/", os.sep))
            if path not in cache:
                try:
                    with open(path, "r", encoding="utf-8", errors="replace") as fh:
                        cache[path] = fh.read()
                except OSError:
                    cache[path] = None
            txt = cache[path]
            checked += 1
            if txt is None:
                missing.append("%s: file assente %s" % (e["id"], f))
            elif sym not in txt:
                missing.append("%s: simbolo %r assente in %s" % (e["id"], sym, os.path.basename(path)))
    return checked, missing


def summary():
    by_status = {}
    by_family = {}
    for e in INDEX_CATALOG:
        by_status[e["status"]] = by_status.get(e["status"], 0) + 1
        by_family[e["family"]] = by_family.get(e["family"], 0) + 1
    return {
        "schema": SCHEMA,
        "catalog_version": CATALOG_VERSION,
        "total": len(INDEX_CATALOG),
        "by_status": by_status,
        "by_family": by_family,
        "proprietary": sum(1 for e in INDEX_CATALOG if e.get("proprietary")),
        "experimental": sum(1 for e in INDEX_CATALOG if e.get("experimental")),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Catalogo indici MeteoRisk Light")
    ap.add_argument("--json", default=None, help="scrive il catalogo completo in JSON")
    ap.add_argument("--verify-anchors", action="store_true", help="verifica i simboli nel repo")
    ap.add_argument("--root", default=".", help="radice del repo per --verify-anchors")
    args = ap.parse_args(argv)
    errors = validate_catalog()
    if errors:
        for err in errors:
            print("ERRORE:", err, file=sys.stderr)
        return 1
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"schema": SCHEMA, "catalog_version": CATALOG_VERSION,
                       "summary": summary(), "indices": INDEX_CATALOG},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("scritto", args.json)
    if args.verify_anchors:
        checked, missing = verify_anchors(args.root)
        print("anchor verificati:", checked, "mancanti:", len(missing))
        for m in missing:
            print(" MANCA:", m)
        if missing:
            return 2
    s = summary()
    print("indici in catalogo:", s["total"], "| per stato:", s["by_status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
