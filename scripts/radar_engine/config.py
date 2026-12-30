#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — config.py

Configurazione centralizzata del motore. Le soglie e i pesi sono espliciti e
marcati come EXPERIMENTAL DEFAULTS (non calibrati su dataset reali): vanno
validati retrospettivamente prima di qualunque uso operativo.

Il file può essere sovrascritto parzialmente con un JSON (opzione --config /
variabile RADAR_ENGINE_CONFIG): l'override è un merge RICORSIVO (i dict si
fondono a ogni profondità; scalari/liste sostituiti) sui blocchi (source,
preprocess, detect, tracking, storm, scoring, convective_structure, phase2,
output).
"""

import json
import os
import warnings as warnings_mod
from pathlib import Path

# FONTE UNICA del gate di continuita' degli storm object: la stessa tupla che
# usa il layer celle (forecast.SPEED_RANGE_KMH[1] = 110 km/h). Importarla qui
# evita una seconda copia del valore che potrebbe divergere.
from .forecast import SPEED_RANGE_KMH as _SPEED_RANGE_KMH

# ---------------------------------------------------------------------------
# Defaults — EXPERIMENTAL (valori iniziali di progetto, nessuna calibrazione)
# ---------------------------------------------------------------------------
EXPERIMENTAL = "EXPERIMENTAL DEFAULT — non calibrato su dati reali"

CONFIG = {
    "source": {
        # Unico punto a conoscenza degli endpoint DPC (v. source_dpc.py).
        "api_base": "https://radar-api.protezionecivile.it",
        "origin_header": "https://radar.protezionecivile.it",
        "product_type": "VMI",
        "history_frames": 6,        # finestra candidata: T-25m..T0 (VMI PT5M)
        # 1.2.4.26 — FETCH INCREMENTALE: i frame gia' processati dal run
        # precedente si ricostruiscono dalle CELLE archiviate in
        # data/radar/history/cells/ (branch radar-history) invece di essere
        # riscaricati. MISURATO (slot reale 2026-10-24T12:40Z): 6 frame = 3,09
        # MB, dei quali solo 2 nuovi (1,03 MB); celle ricostruite IDENTICHE
        # campo per campo (0 differenze su 183 celle) e stessi conteggi
        # (183 celle, 33 track, 111 storm object, 8 strutture).
        # `phase2_lookback_frames` = quanti slot recenti restano raster VERI:
        # `_hook_for_candidate` legge le ultime 3 griglie continue e con celle
        # ricostruite darebbe un valore diverso. Con 3: 3 frame scaricati, 3
        # riusati. `enabled=false` = comportamento storico (6 download).
        # Archivio assente -> scarica tutto comunque (nessun errore).
        "incremental_fetch": {
            "enabled": True,
            "phase2_lookback_frames": 3,
        },
        # 1.2.4.20 — cadenza del prodotto, usata SOLO dal replay (--as-of):
        # in modalita' live il passo arriva da `findLastProductByType`.
        # 300 s = cadenza PT5M misurata; nessun istante inventato.
        "period_s": 300,
        "http_timeout_s": 30,
        "download_timeout_s": 60,
        "max_download_retries": 2,
        # 2026-12-28/29 — freschezza dell'ancora + fallback discovery bucket
        # webp DPC: findLastProductByType puo' restare stale (cache Akamai,
        # misurato 24-27/12) o rispondere 503 sull'URL con cache-buster
        # (misurato 28-29/12, ancora ferma a 2026-12-28T10:10Z). Oltre
        # `latest_product_max_age_min` l'ancora HTTP e' rifiutata; per
        # SRI/VMI/SRT1 lo slot si cerca allora sul bucket webp pubblico con
        # HEAD sul tile deterministico 6/34/23 (ListObjectsV2 = 403).
        "latest_product_max_age_min": 120.0,
        "s3_fallback_enabled": True,
        "s3_probe_timeout_s": 8.0,
        "s3_max_probes": 24,
        # 1.2.4.26 — download PARALLELI. Misurato il 2026-10-25 sul motore
        # reale: 6 VMI 50,15 s -> 14,12 s (3,55x), 10 CAPPI 69,97 s -> 9,75 s
        # (7,17x), zero HTTP 429 a 6 connessioni. 1 = percorso seriale storico
        # (leva di rollback senza toccare il codice). Tetto duro nel modulo:
        # fetch.FETCH_WORKERS_MAX = 8.
        "fetch_workers": 6,
        "cache_dir": None,          # None -> scripts/radar_engine/temp
        "keep_raw_frames": False,   # esclude sempre il raw dal repo (gitignore)
    },
    # -----------------------------------------------------------------
    # 1.2.4.27 — MOSAICO MULTI-SORGENTE: OPERA CIRRUS (EUMETNET) come
    # SECONDA fonte accanto alla VMI Radar-DPC. Merge con provenienza per
    # pixel, nessun blend (v. mosaic.py). `enabled=false` = percorso storico
    # a sola sorgente DPC, byte-identico alla 1.2.4.26.
    # COSTO MISURATO il 2026-11-10 su 6 frame (slot reali 00Z..12Z):
    # vedi docs/OPERA_MOSAIC.md — 5 richieste Range e ~771 kB per frame,
    # ~1,6 s di apertura+lettura, ~0,15 s di riproiezione.
    "opera": {
        "enabled": True,
        "s3_base": "https://s3.waw3-1.cloudferro.com/openradar-24h/",
        # 2026-11-13 — ENDPOINT DI BACKUP, DOCUMENTATO DAL PRODUTTORE.
        # MISURATO: dal 12/11 il primario risponde 200 con 0 chiavi (l'intero
        # bucket ha 2 oggetti di ottobre); il backup dichiarato da EUMETNET
        # ("ORD Backup") ha 197 DBZH.tiff/13-11 a cadenza 5 min. Si prova il
        # primario e, se elenca 0 chiavi, il backup: nessun merge fra i due.
        "s3_fallback_bases": [
            "https://object-store.os-api.cci1.ecmwf.int/openradar-24h-backup/",
        ],
        "product": "DBZH",
        "extension": "tiff",
        # Finestra letta dal COG (Italia + Adriatico + Tirreno): 1.294x1.486
        # px su 3.800x4.400 invece del file intero.
        "bbox_wgs84": [6.0, 35.0, 20.0, 48.0],
        # Priorita' STATICA: numero piu' basso = vince. DPC dove ha un eco,
        # OPERA altrove.
        "priority": {"dpc": 10, "opera": 20},
        # Freschezza: oltre questa eta' il vincitore viene sostituito
        # dall'altro se fresco (substituted=true + motivo).
        "max_age_min": 20,
        # Tolleranza fra slot VMI e slot composito (entrambi a 5 minuti).
        "slot_tolerance_s": 300,
        "lookback_days": 2,
        "timeout_s": 60,
        # Fascia di confine fra sorgenti esclusa da detect/tracking.
        "seam_width_px": 2,
        # Clamp fisico dBZ (OPERA dichiara -31,5..95,5).
        "clamp_dbz": [-32.0, 95.0],
        # Lettura COG via /vsicurl/ (Range). False = download integrale.
        "use_vsicurl": True,
        # Misura dei byte Range (CPL_CURL_VERBOSE su fd 2). Costo ~0.
        # ATTENZIONE: su Windows la cattura in-process non funziona (CRT
        # diverso) e la misura richiede un SOTTOPROCESSO che RIPETE la
        # lettura: ~3,4 s per frame. In produzione OFF (default).
        "measure_bytes": False,
        # Dump opzionale degli array di provenienza (.npz, ~15 MB/frame):
        # None = non scritto (il dettaglio aggregato va in latest.json).
        "provenance_out": None,
    },
    # -----------------------------------------------------------------
    # 1.2.4.84 - DOPPLER FRANCESE (OPERA FR): shear azimutale osservato.
    # Il prodotto DPC VMI e' un mosaico 2D a singola riflettivita' e NON
    # contiene velocita' radiale: l'unico Doppler disponibile per l'Italia
    # centro-settentrionale e' quello dei due radar francesi che coprono la
    # Corsica e il Tirreno (frale = Aleria, fraja = Ajaccio).
    # GEOMETRIA MISURATA il 2026-11-11 sui file OPERA SCAN:
    #   360 raggi x 267 bin, rscale 960 m, rstart 0 -> 256.32 km,
    #   gain +0.5, offset -60, nodata 255, undetect 254, how/NI = 62.0555 m/s
    #   (il PVOL nativo MÃ©tÃ©o-France/iRadar e' 360x256 @ 1000 m, gain -0.5,
    #   offset 60: codifica speculare, stesso valore fisico).
    # COPERTURA: Roma e' a 247.9 km da Aleria (dentro i 250 km) ma la 0.6
    # gradi a 248 km e' a 6.2 km di altezza: il Doppler c'e' solo se la
    # precipitazione arriva a quella quota (misurato: 13/243 volumi del
    # 2026-11-11 con almeno un gate valido nella finestra di Roma).
    # COSTO: 4 file per sito (~250 kB) + 2 per la finestra di copertura,
    # ~1.5-3 s per run (misurato); nessun download se il bucket non ha il
    # giorno corrente (lookback_days).
    "doppler": {
        "enabled": True,
        "sites": ["frale", "fraja"],
        "country": "FR",
        # Gate fisici. `max_range_km` 250 (Roma a 247.9): il taglio e' sulla
        # DISTANZA, l'altezza del fascio e' un gate separato a 8 km.
        # `min_range_km` 30: sotto, 1 grado di azimuth vale meno del gate
        # radiale (0.52 km a 30 km contro 0.96 km) e lo "shear azimutale"
        # misura il rumore lungo il raggio, non la struttura azimutale
        # (misurato: |shear| p99 8-10 m/s/km a 30-100 km contro 1-3 a
        # 100-250 km).
        "max_range_km": 250.0,
        "min_range_km": 30.0,
        "max_beam_height_km": 8.0,
        "high_beam_height_km": 3.0,     # confidenza high sotto 3 km
        "medium_beam_height_km": 6.0,   # medium sotto 6, low sopra
        # SCELTA INGEGNERISTICA (nessuna calibrazione): 4 m/s/km su 2 gradi
        # a 100 km = 14 m/s di differenza fra raggi adiacenti.
        "shear_threshold_ms_km": 4.0,
        "shear_window_rays": 1,         # 1 -> 3 raggi (i-1, i, i+1)
        "persistence_scans": 2,
        "persistence_factor": 0.5,
        "vertical_tolerance_rays": 2,
        "vertical_tolerance_gates": 2,
        "vertical_factor": 0.5,
        # Ingestione: 2 elevazioni per lo shear (0.6 + 1.01 per frale,
        # 0.4 + 0.8 per fraja), 4 per la copertura.
        "max_elevations_shear": 2,
        "max_elevations_coverage": 3,
        "lookback_days": 2,
        "timeout_s": 60,
        # Accoppiamento struttura <-> candidato.
        "match_radius_km": 15.0,
        "match_window_min": 5.0,
        # Copertura misurata (non un cerchio): merge dei range massimi per
        # azimuth nella finestra.
        "coverage_out": "data/radar/doppler_coverage.geojson",
        "coverage_window_min": 30.0,
        "coverage_max_volumes": 3,
        "coverage_min_range_km": 5.0,
        # -----------------------------------------------------------------
        # 1.3 — DOPPLER ANALYSIS ENGINE (velocity couplets) — ADDITIVO.
        # Tutte le soglie sotto sono SCELTA INGEGNERISTICA (nessuna
        # calibrazione locale): sono dichiarate nel campo `reference` di ogni
        # diagnostica. La rotazione si misura SOLO da VRADH; nessuna soglia
        # dipende da CAPE/SRH/DLS/SCP (contesto ambientale separato).
        # Finestra locale per la coppia inbound/outbound (raggi x gate).
        "couplet_window_rays": 2,       # +-2 raggi (5 azimut a 1 deg)
        "couplet_window_gates": 3,      # +-3 gate (~2.9 km a 960 m)
        "couplet_inbound_min_ms": 7.0,  # |v_inbound| minima (SCELTA ING.)
        "couplet_outbound_min_ms": 7.0, # v_outbound minima (SCELTA ING.)
        "couplet_delta_v_min_ms": 15.0, # delta V minimo della coppia (SCELTA ING.)
        "couplet_max_distance_km": 12.0, # distanza max fra i due massimi
        "couplet_min_support_gates": 3, # gate di supporto (non singolo gate)
        "couplet_support_v_ms": 5.0,    # |v| per contare un gate di supporto
        "couplet_min_continuity": 0.6,  # frazione gate validi fra i massimi
        "couplet_dedup_rays": 3,
        "couplet_dedup_gates": 6,
        # Larghezza del fascio del radar (gradi): OPERA FR ~1 deg (SCELTA ING.,
        # dichiarata). Usata per BEAM_WIDTH = 2*r*tan(half-beamwidth).
        "radar_beamwidth_deg": 1.0,
        # -----------------------------------------------------------------
        # 1.3 — ROTAZIONE VERTICALE e 4 STATI — ADDITIVO.
        "rotation_match_radius_km": 12.0,   # associazione fra elevazioni
        "rotation_min_elevations": 2,       # min elevazioni per verticale
        "rotation_sign_consistent": True,   # stesso segno fra elevazioni
        "rotation_min_depth_km": 1.5,       # MESO_CANDIDATE: profondita' min
        "rotation_min_continuity": 0.66,    # MESO_CANDIDATE: continuita' min
        "rotation_min_quality": 0.45,       # qualita' min per DETECTED
        "meso_min_persistence_scans": 3,    # MESO_CANDIDATE: scan consecutive
        "meso_cell_radius_km": 10.0,        # coerenza con la cella (SCELTA ING.)
        # Qualita' osservativa: pesi della quality_score (0-1), formulata in
        # observation_quality() e dichiarata nel campo `reference`.
        "quality_beam_h_km": 4.0,
        "quality_beam_width_km": 4.0,
        "quality_max_age_min": 15.0,
        # Tracking struttura rotante (Fase 4).
        "track_match_radius_km": 15.0,
        "track_match_window_min": 15.0,
        "track_intensify_pct": 0.25,
        "track_displacement_km": 10.0,
        "track_dissipate_scans": 2,
    },
    # Collimazione DPC <-> OPERA (harness, non UI): disattivata in produzione,
    # si esegue dal workflow radar-collimation.yml o da CLI.
    "collimation": {
        "enabled": False,
        "out": "data/radar/collimation.json",
        "presence_threshold_dbz": 20.0,
        "ring_edges_km": [0.0, 50.0, 100.0, 150.0, 200.0, None],
        "sites_file": None,
    },
    "preprocess": {
        # DATA VALIDITY (nodata/espliciti) — distinta dalla soglia meteorologica.
        "nodata_values": [-9999.0, -9998.0],
        "declared_nodata_from_tiff": True,   # aggiunge ds.nodata del GeoTIFF
        # Plausibility check geografica (FAIL SAFE): fuori bbox Italia -> errore.
        "geo_plausible_bbox": {"lon": [4.0, 21.0], "lat": [34.0, 48.0]},
    },
    "detect": {
        # METEOROLOGICAL THRESHOLD — separato dalla validità del dato.
        "dbz_threshold": 20.0,             # EXPERIMENTAL
        "min_area_km2": 30.0,              # EXPERIMENTAL (celle piccole scartate)
        "max_area_km2": 40000.0,           # EXPERIMENTAL (cap anti-mosaico)
        "morph_radius_px": 1,              # EXPERIMENTAL (SE quadrato 2r+1)
        "connectivity_8": True,            # labelling 8-connesso (np.ones(3,3))
    },
    # -----------------------------------------------------------------
    # SEGMENTAZIONE MULTI-SOGLIA ADDITIVA (scripts/radar_engine/multiscale.py).
    # LAYER OPZIONALE, DISABILITATO di default: nessun derivato di produzione
    # lo richiama e `detect`/`config['detect']` restano byte-identici.
    # Le soglie sono MISURATE su 1 crop CAPPI/VMI reale 64x64
    # (slot 2026-11-15T16:15:00Z, 982 px validi): vedi REPORT.md.
    # Il reference di ogni campo e' in multiscale.REFERENCE.
    "multiscale": {
        "enabled": False,                  # SCELTA INGEGNERISTICA: default OFF
        # Flag SEPARATO da `enabled`: pubblica i descrittori di forma/scala sui
        # componenti GIA' noti (footprint delle celle), SENZA watershed e senza
        # attivare alcuna classe. Default OFF (SCELTA INGEGNERISTICA). Indipendente
        # da `enabled`: se True con enabled=False i descrittori vengono comunque
        # calcolati sui footprint noti.
        "publish_descriptors": False,      # SCELTA INGEGNERISTICA: default OFF
        "envelope_dbz": 20.0,              # = detect.dbz_threshold
        "peak_levels_dbz": [20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0],
        "marker_dbz": 30.0,                # plateau nucleo per i marker watershed
        "prominence_min_dbz": 5.0,         # p75 prominenza misurata (23 plateau)
        "min_sep_km": 5.0,                 # ~p10 distanza NN fra picchi prominenti
        "min_nucleus_area_km2": 4.0,       # = min_area_px volume_publisher
        "coverage_min_fraction": 0.60,     # inviluppo reale osservato al 67,8%
        "peak_filter_px": 3,
        "reference": (
            "SCELTA INGEGNERISTICA: layer additivo disabilitato di default; "
            "soglie tarate su 1 frame reale (prominenza p75=5 dB, distanza "
            "NN p10=5 km). Nessuna calibrazione su etichette, nessun "
            "derivato di produzione toccato. `publish_descriptors` e' un flag "
            "SEPARATO (default OFF): pubblica descrittori numerici di "
            "forma/scala senza watershed e senza classi."),
    },
    "tracking": {
        # Cost function combinata (Hungarian / linear_sum_assignment):
        #   cost = w_distance*d[km] + w_area*Δarea_norm + w_intensity*ΔdBZ
        #          + w_overlap*(1 - IoU_circle)
        "w_distance": 1.0,                 # EXPERIMENTAL
        "w_area": 6.0,                     # EXPERIMENTAL (Δarea normalizzata 0-1)
        "w_intensity": 0.25,               # EXPERIMENTAL (ΔdBZ)
        "w_overlap": 8.0,                  # EXPERIMENTAL (1-IoU in 0-1)
        "max_assignment_cost": 400.0,      # EXPERIMENTAL (sopra soglia -> birth)
        "min_frames_track": 2,             # track minima (2+ frame)
        "full_confidence_frames": 5,       # >=5 frame -> tracking_confidence=full
        # ---- Fase 1.6 (STABILIZATION) — 1.3.2.3: PRODUZIONE = improved ----
        # Il costo legacy ignorava la predizione (`w_prediction`) e usava solo
        # l'ultimo punto; ora il costo normalizzato include l'errore di
        # predizione del moto (match_cost_improved).
        "cost_formula": "improved",        # 'improved' (1.6, produzione) | 'legacy' (Fase 1)
        "w_prediction": 1.0,               # peso errore predizione (improved)
        "distance_ref_km": 100.0,          # normalizzazione distanza (0-1)
        "prediction_ref_km": 50.0,         # normalizzazione errore predizione
        "intensity_ref_dbz_cost": 35.0,    # normalizzazione ΔdBZ (0-1)
        "memory_frames": 3,                # media recente area/intensità (matching)
        # 1.3.2.3 — GATE FISICO ESPLICITO (prima None ma il gate 110 km/h era
        # comunque applicato in update(): ora e' dichiarato con la stessa fonte
        # unica di forecast.py / storm.tracking).
        "max_storm_speed_kmh": _SPEED_RANGE_KMH[1],
        "prediction_gate_km": None,        # None -> = step gate da max_storm_speed
        # 1.3.2.3 — guardia overlap-kept: l'ID resta su un salto di centroide
        # tenuto per sovrapposizione dei dischi SOLO se l'area resta nello
        # stesso ordine di grandezza (0,5-2x). Stessa regola storm object.
        "overlap_kept_min_area_ratio": 0.5,
        "overlap_kept_max_area_ratio": 2.0,
        # Punti minimi per pubblicare una track (2 = storico; 1 = pubblica i
        # singleton da 1 frame, dichiarati con `singleton: true`).
        "min_hits_publish": 2,
        "diagnostics": False,              # per-match diag (Mai nel dataset pubbl.)
        # ---- Fase 1.8 (M1) — GRACE/COASTING — EXPERIMENTAL ----
        # VALORE STORICO 0, INVARIATO per retrocompatibilita' delle firme
        # Tracker(cfg_tracking)/StormObjectTracker(cfg_storm). Il coasting di
        # produzione e' attivato SOLO dal blocco `coasting` qui sotto, passato
        # esplicitamente da main.py. NON toccare il gate 110 km/h.
        "max_coast_frames": 0,             # 0=OFF: frame senza celle -> morte
                                           # immediata; N>0: sopravvive N frame
                                           # consecutivi privi di celle.
    },
    # -----------------------------------------------------------------
    # COASTING DI 2 FRAME (aggiuntivo, 2026-11-21).
    # Il valore vecchio resta in `tracking.max_coast_frames` e
    # `storm.tracking.max_coast_frames` (= 0) per retrocompatibilita'; solo
    # questo blocco, passato esplicitamente ai tracker da main.py, attiva il
    # comportamento di produzione. Un punto coasted e' una POSIZIONE STIMATA
    # dall'ultimo moto OSSERVATO: non e' un'osservazione, non entra nel fit del
    # moto, non allunga duration_observed_min e non puo' mascherare un buco
    # di dato (frame invalido / copertura insufficiente / dato stale).
    #
    # 2026-11-21 — A/B SU REPLAY REALE (scripts/validation/coast_acceptance.py,
    # JSON pubblicati in data/radar, nessun dato sintetico nel prodotto):
    #   max_coast_frames 1 -> 2:
    #     re-ID 5 -> 1, id_switch_rate 0.071 -> 0.014,
    #     durata mediana TUTTE le track 10 -> 15 min,
    #     durata OSSERVATA (duration_observed_min) INVARIATA a 10 min,
    #     punti coasted 57 -> 95, salti >110 km/h 0 -> 0.
    # La durata mediana "tutte" sale SOLO perche' i punti extra sono STIMATI
    # (position_source='coasted', observed=False): NON e' nuova evidenza
    # osservativa. duration_observed_min resta la misura onesta della durata.
    # Il gate di continuita' 110 km/h e' INVARIATO e si misura sempre
    # dall'ultima osservazione: i punti stimati non lo alterano.
    "coasting": {
        # 1.3.2.3 — COASTING SOLO SU BUCHI DI DATO. Su un frame valido la
        # mancata associazione e' una dissipazione (nessun punto stimato; morte
        # `dissipated`, non `coasting_expired`). Max 1 frame di stima.
        "max_coast_frames": 1,
        "policy": "gap_only",
        "allow_on_valid_frame": False,
        "legacy_max_coast_frames": 0,      # valore vecchio, solo dichiarazione
        "min_coverage_fraction": 0.05,     # sotto -> buco di dato (coverage)
        "max_data_latency_min": 30.0,      # oltre -> nessun coasting (stale)
        "reference": (
            "SCELTA INGEGNERISTICA (1.3.2.3): coasting SOLO su un buco di dato "
            "(frame non valido o copertura < min_coverage_fraction), massimo 1 "
            "frame; su un frame valido senza associazione la track muore "
            "`dissipated` (prima 2 frame di stima su qualunque frame senza "
            "match: 408/1674 punti stimati, 24,4%, e 87/105 morti "
            "`coasting_expired` nel run 2026-12-17T17:55Z). Il punto stimato "
            "propaga l'ultimo moto osservato ed e' marcato position_source="
            "coasted / observed=false: NON entra nel fit del moto, NON allunga "
            "duration_observed_min, NON e' pubblicato come osservato. Dato "
            "stale o contesto assente: coasting vietato con null_reason "
            "esplicito. Il gate di continuita' 110 km/h resta invariato e si "
            "misura sempre dall'ultima osservazione. Il valore storico 0 resta "
            "nelle chiavi legacy per retrocompatibilita'."),
    },
    "storm": {
        # Fase 1.7 — LAYER MULTISCALA (CELL -> STORM OBJECT -> STORM SYSTEM).
        # Il CellTracker NON viene sostituito: resta il layer locale. Sotto il
        # tracker, lo storm object è l'unità di identità principale.
        "enabled": True,               # abilita aggregazione + storm tracking
        "aggregation": {
            # Metodo di raggruppamento celle in storm object (EXPERIMENTAL):
            #   'distance_cc'     - componenti connesse su distanza centroide
            #   'dbscan'          - DBSCAN di riferimento (cell centroids)
            #   'dilation_overlap'- (DEFAULT) unione se gap-cerchio <= merge_gap
            #                       OPPURE cerchi dilatati di dilate_km si sovrapp.
            "method": "dilation_overlap",
            "merge_gap_km": 5.0,       # gap (d - r1 - r2) per l'unione (>=0)
            "dilate_km": 8.0,          # raggio di dilatazione per l'overlap test
            "dbscan_eps_km": 15.0,     # riferimento: eps DBSCAN (centroids)
            "dbscan_min_cells": 2,     # riferimento: min_samples DBSCAN
            "min_cells": 1,            # storm object con >= n celle
            "hull": True,              # incluso convex hull centroids nei props
            "density_radius_km": 25.0, # raggio per la local cell density
        },
        "tracking": {
            # Cost function NORMALIZZATA (0-1 per termine), pesi configurabili:
            #   cost = w_distance * d/distance_ref + w_iou * (1-IoU_circle)
            #        + w_area * |ΔA|/max(A) + w_intensity * |ΔdBZ|/int_ref
            #        + w_cells * min(1, |Δcount|/cell_count_ref)
            # PRIORITÀ: geometry overlap (w_iou) > centroid continuity
            # (w_distance) > motion continuity (predizione, NON Kalman).
            "w_distance": 1.0,
            "w_iou": 6.0,
            "w_area": 2.0,
            "w_intensity": 0.5,
            "w_cells": 1.0,
            "cell_count_ref": 10.0,
            "distance_ref_km": 100.0,
            "intensity_ref_dbz": 35.0,
            "w_prediction": 1.0,       # errore predizione (come tracking 1.6)
            "prediction_ref_km": 50.0,
            "max_assignment_cost": 400.0,
            "min_frames_track": 2,
            "full_confidence_frames": 5,
            # GATE DI CONTINUITA' degli storm object (2026-11-11). Stesso
            # valore/semantica del gate delle CELLE (forecast.SPEED_RANGE_KMH[1]
            # = 110 km/h): se la velocita' implicita fra due associazioni supera
            # la soglia, l'associazione viene RIFIUTATA e nasce un nuovo storm
            # object. Misurato sul run 2026-11-10T22:55:36Z prima del gate:
            # 20 storm track su 37 con almeno un segmento >110 km/h
            # (41 segmenti, massimo 12.703 km/h) e 5 delle 7 strutture
            # pubblicate costruite su quei salti.
            "max_storm_speed_kmh": _SPEED_RANGE_KMH[1],
            "prediction_gate_km": None,
            # 1.3.2.3 — stessa guardia overlap-kept e min_hits del layer cella.
            "overlap_kept_min_area_ratio": 0.5,
            "overlap_kept_max_area_ratio": 2.0,
            "min_hits_publish": 2,
            "diagnostics": False,
            "max_coast_frames": 0,          # 0=OFF, storico (v. blocco `coasting`)
        },
        "ambiguity": {
            # metrica DIAGNOSTICA di qualità dell'identificazione (non meteo):
            # competing candidates + cell density locale + merge/split + cost sep.
            "density_radius_km": 25.0,
            "gate_radius_km": 50.0,       # candidati competitor entro il raggio
            "density_medium": 5,          # celle entro raggio -> soglie
            "density_high": 10,
            "competing_high": 3,          # n candidati finiti -> soglia high
            "cost_sep_high": 0.12,        # sep_ratio sotto -> high
            "cost_sep_medium": 0.30,      # sotto -> medium
        },
        "motion": {
            # Risoluzione motion_confidence (low/medium/high): age, osservazioni,
            # continuità geometrica, coerenza spostamento, ambiguità residua.
            "min_frames_clock": 3,       # frame per motion (oltre il minimo 2)
            "geom_iou_high": 0.35,       # media IoU consecutiva
            "geom_iou_medium": 0.20,
            "cv_speed_high": 0.40,       # CV velocità tra segmenti
            "turn_high_deg": 15.0,       # std circolare heading tra segmenti
            "max_validated_velocity_kmh": 200.0,  # GATE di VALIDAZIONE cinematica
                                 # (Fase 1.9, Parte B): rifiuta la velocity_kmh
                                 # pubblicata se il robust median è impossibile
                                 # (>200 km/h). CALIBRATO su 25 casi reali
                                 # (PHASE19 report): p99 velocità vera ~181 km/h,
                                 # tracking invariato (continuità 0.585). NON
                                 # tocca il matching (max_storm_speed_kmh resta
                                 # il solo step-gate Fase 1.6, default None).
        },
    },
    "scoring": {
        # Organization Score (0-100), pesi in somma 1.0. EXPERIMENTAL.
        "weights": {
            "persistence": 0.20,
            "intensity": 0.20,
            "intensity_consistency": 0.15,
            "spatial_coherence": 0.15,
            "motion_consistency": 0.15,
            "growth_sustained": 0.15,
        },
        # Scale di riferimento per la normalizzazione (valori fisici plausibili).
        "intensity_ref_dbz": [20.0, 55.0], # floor/ceiling normalizzazione dBZ
        "persistence_ref_frames": 5,       # track "piena" a 5 frame (T0..T-20)
        "bands": [
            (0.0, 30.0, "Weak Convective Cell"),
            (31.0, 55.0, "Convective Cell"),
            (56.0, 75.0, "Organized Convective Cell"),
            (76.0, 100.0, "Highly Organized Convective Cell"),
        ],
    },
    "convective_structure": {
        # 1.2.4.17 — DESCRITTORE di struttura convettiva (blocco ex-SSI).
        # Layer ADDITIVO: stessi dati Fase 1 (celle+track+Organization Score),
        # nessuna richiesta rete aggiuntiva. Nessun Doppler nel prodotto VMI:
        # la rotazione NON e' misurabile (rotation_measurable=false in output) e
        # nessun campo dichiara mesocicloni o diagnosi che il dato non contiene.
        "enabled": True,
        # 1.3.1.12 — outline/elongazione per TUTTE le strutture candidate:
        # con il fetch incrementale i frame vecchi hanno solo celle archiviate;
        # il motore scarica il solo raster VMI dello slot dell'ultima
        # osservazione candidata mancante dalla mappa raster_by_frame_index.
        # False = rollback al solo lookback (outline null con motivo).
        "on_demand_outline_frames": True,
        "weights": {
            "intensity_core": 0.25,
            "organization": 0.30,
            "core_morphology": 0.10,
            "persistence": 0.15,
            "growth_sustained": 0.20,
        },
        "intensity_core_dbz": 45.0,   # GATE: core convettivo reale per il record
        "intensity_ref_dbz": [35.0, 55.0],
        "persistence_ref_frames": 5,
        "compactness_ref": 8.0,
        "candidate_soi": 65.0,        # SOI minimo per emettere un record
        "birth_frames": 3,            # candidati con <=n frame -> phase 'birth'
        "min_frames": 2,
        # Livelli DESCRITTIVI (0-49 non e' un'assenza: e' SOI sotto 50).
        "bands": [
            (0.0, 49.0, "unorganized"),
            (50.0, 64.0, "organized"),
            (65.0, 79.0, "strong"),
            (80.0, 100.0, "intense"),
        ],
    },
    # -----------------------------------------------------------------
    # 1.3.0.87 — GEOMETRIA PUBBLICATA DELLA STRUTTURA (sweep 2026-11-27).
    # Il poligono NON e' piu' l'inviluppo 20 dBZ (che copriva il 41-63% del
    # dominio radar) e NON e' un solo nucleo scelto dal centroide (che perdeva
    # le celle severe lontane). Sono TUTTI i nuclei >= core_dbz, in un
    # MultiPolygon, con cap max_cores. Misure (screening 7 eventi + final 8
    # eventi, docs/evidence/structure_sweep_20261127):
    #   baseline inviluppo: POD 0,571/0,375, area 43,97%/41,93%, trans 0,121/0,131
    #   nuclei >=35 all:    POD 0,571/0,375, area  7,33%/ 3,53%, trans 0,035/0,037
    # Stesso POD, area ~6-12x minore, classi ~3,5x piu' stabili. Nessuna
    # soglia di detection/SOI cambiata. `buffer_km=0` perche' il buffer
    # 5/10/15 km non ha aggiunto POD e ha aumentato l'area.
    "structure_geometry": {
        "enabled": True,
        "mode": "all",              # "all" | "nearest" (A/B del fix 1.3.0.80)
        "core_dbz": 35.0,           # componente connessa del nucleo
        "buffer_km": 0.0,           # dilatazione euclidea del nucleo
        "min_core_area_km2": 4.0,   # 4 px a 1 km (stesso minimo di multiscale)
        "max_cores": 8,             # cap per struttura (MultiPolygon)
        "reference": (
            "SCELTA MISURATA il 2026-11-27 su 15 eventi METAR/SPECI A/B "
            "(6 giornate screening, 8 finali, archivio DPC dal 2026-05-20): "
            "nuclei >=35 dBZ, TUTTI (cap 8), senza buffer. Stesso POD "
            "dell'inviluppo 20 dBZ (4/7 screening, 3/8 finali), area severa "
            "mediana 7,3%/3,5% del dominio contro 44,0%/41,9%, transizioni "
            "di classe 0,035/0,037 contro 0,121/0,131. Non e' una taratura "
            "su etichette morfologiche (non esistono): e' un A/B su POD e "
            "area. Il buffer 5/10/15 km e' stato testato e scartato: nessun "
            "POD aggiunto, area maggiore."),
    },
    "advanced": {
        # 1.3.0.87 — isteresi della classe morfologica: un cambio vale solo
        # dopo N frame consecutivi. Misurata: transizioni/frame 0,121 -> 0,035
        # (screening) e 0,131 -> 0,037 (finale), stesso POD.
        "morphology_hysteresis_frames": 3,
        # 1.3.1.12 — MCS ha gia' un gate persistente (durata >=60 min, area
        # >=5000 km2, >=4 celle, echo top >=6000 m): 2 frame consecutivi
        # bastano, altrimenti un MCS reale nato negli ultimi 2 frame della
        # traccia resta soppresso dall'isteresi a 3. SCELTA INGEGNERISTICA.
        "mcs_hysteresis_frames": 2,
    },
    # -----------------------------------------------------------------
    # 2026-11-21 — TASSONOMIA MULTI-ASSE AGGIUNTIVA (script/radar_engine/
    # taxonomy.py). ATTIVA dalla 1.3.1.12 (BUILD 250): ogni record
    # convective_structures riceve chiavi nuove (`taxonomy`, schema
    # meteorisk.taxonomy/1, e `system_type` sintetico per il pannello).
    # Nessun campo esistente e' toccato, nessuna classe e' mai promossa a
    # "confirmed" e il contesto NWP resta separato. Le soglie 75/100 km,
    # ratio 3 e 3 frame sono SCELTA INGEGNERISTICA NON validata su casi
    # italiani (fonti e motivi in taxonomy.REFERENCE).
    "taxonomy": {
        "enabled": True,
        "schema": "meteorisk.taxonomy/1",
        "hysteresis_consecutive_frames": 2,
        "reference": (
            "SCELTA INGEGNERISTICA non validata su casi italiani: gate "
            "linea >=75 km / ratio 3 / 3 frame e MCS >=100 km / ratio 3 / "
            "3 frame (Gallus et al. 2008 WAF 23(1); BAMS 105(8) E1619; "
            "Ashley et al. 2019 WAF 34(6)). Tutti i valori restano "
            "CANDIDATI, rule_support e' supporto di regole NON probabilita'; "
            "il contesto NWP non entra nella confidenza."),
    },
    "phase2": {
        # Fase 2 (EXPERIMENTAL): layer additivi A1 -> indice v2 del descrittore.
        # Policy: ogni sotto-layer e' OPZIONALE; errore/dato assente ->
        # warning + sub-score None (mai crash del run, stessa politica dei
        # layer storm/descrittore della Fase 1). Nessun dato inventato.
        "enabled": True,
        "hook": {
            # Hook echo morfologico da griglia VMI (nessun Doppler):
            # soglia dBZ del core + persistenza sulle ultime N griglie.
            # B2: calcolo sul FOOTPRINT locale di ogni candidato.
            "dbz_threshold": 45.0,     # = hook.HOOK_DBZ_THRESHOLD (A1)
            "history_frames": 3,       # frame per hook.filter_persistence
            "footprint_radius_km": 45.0,  # finestra ±km attorno al candidato
        },
        "structure": {
            # Prodotti DPC addizionali (griglie devono allinearsi alla VMI).
            # None = product type non configurato -> descrittore ASSENTE
            # (membership 0, mai un valore fabbricato).
            # B2: ritaglio PER CANDIDATO della finestra ±local_radius_km
            # (ETM metri -> km, POH frazione -> % convertiti al ritaglio).
            "product_vil": "VIL",      # prodotto DPC verificato (A0)
            "product_etm": "ETM",      # prodotto DPC verificato (A0)
            "product_poh": "POH",      # prodotto DPC verificato (A0)
            # 2026-11-12 — SRI: Quantitative Precipitation Estimate (mm/h).
            # Product type DPC "SRI" (findLastProductByType?type=SRI -> 200,
            # PT5M; file servito SRI/<DD-MM-YYYY-HH-MM>.tif). La sonda del
            # 2026-11-12 misura 0.01..72.43 mm/h, 0.0 = assenza valida e
            # -9999 = fuori copertura (NESSUN -9998). Etichetta di fonte
            # richiesta: "SRI_adj" (radar + pluviometri); l'API espone solo il
            # product type SRI (SRI_adj/SRI_ADJ/SRIadj -> 404, misurato).
            "product_sri": "SRI",
            # 2026-11-12 — BUNDLE ALLINEATO: VIL/ETM/POH/SRI chiesti allo
            # STESSO productDate di OGNI frame (non piu' "l'ultimo prodotto").
            # Costo misurato sullo slot 2026-11-12T15:15Z: VIL 430 kB,
            # ETM 745 kB, POH 335 kB, SRI 1.168 kB = 2,68 MB/slot; 6 slot =
            # ~16 MB/run (rete, nessun file committato). `retain_non_reference`
            # tiene in memoria solo POH/SRI su tutti gli slot (servono a
            # feature e accumulo); VIL/ETM sono usati solo sul frame di
            # riferimento e vengono rilasciati dopo il QC.
            "bundle": {
                "enabled": True,
                "products": ["vil", "etm", "poh", "sri"],
                "stale_after_s": 300,      # una cadenza PT5M
                "accum_step_s": 300,       # passo dell'accumulo stimato
                "poh_threshold": 0.5,      # POH e' una FRAZIONE 0-1
                "retain_non_reference": ["poh", "sri"],
            },
            "product_low": "CAPPI_2",  # CAPPI 2 km: verificato live (findLastProductByType)
            "product_high": "CAPPI_6", # CAPPI 6 km: verificato live -> overhang attivo
            "local_radius_km": 45.0,   # finestra ±km attorno al candidato
            # 1.2.4.18 — MESH (Witt et al. 1998) e OVERHANG hanno bisogno del
            # PROFILO dBZ(H): la sonda CAPPI del 2026-10-23 ha verificato che
            # esistono ESATTAMENTE 10 livelli (CAPPI_1..CAPPI_10 = 1000..10000 m
            # slm, passo 1000 m, griglia 1200x1400 identica alla VMI). Qui la
            # mappa quota_km -> product type: il fetcher li chiede TUTTI allo
            # STESSO productDate della VMI (fetch.fetch_cappi_set).
            "cappi_products": {
                "1.0": "CAPPI_1", "2.0": "CAPPI_2", "3.0": "CAPPI_3",
                "4.0": "CAPPI_4", "5.0": "CAPPI_5", "6.0": "CAPPI_6",
                "7.0": "CAPPI_7", "8.0": "CAPPI_8", "9.0": "CAPPI_9",
                "10.0": "CAPPI_10",
            },
            # Interruttore ESPLICITO del profilo completo: OFF -> si scaricano
            # solo product_low/product_high (2 livelli -> MESH null con
            # motivo) e il costo per run torna quello della 1.2.4.17.
            "mesh_levels_enabled": True,
            "mesh_min_levels": 4,      # gate piu' restrittivo di Witt (>=2)
            "mesh_dh_m": 1000.0,       # passo verticale REALE dei CAPPI DPC
            # Costo dichiarato: 10 file = 5,00-6,31 MB per run (misurato),
            # cioe' ~4-5x il volume VMI+VIL+ETM. 1.2.4.26: download in
            # parallelo (source.fetch_workers, misurato 69,97 s -> 9,75 s);
            # con il gate hail_gate il set completo si scarica solo nei run
            # plausibili.
            "cappi_fetch": {
                "period_s": 300,           # cadenza misurata PT5M
                # 2026-11-12 — INTERRUTTORE del retry (0 = nessun retry).
                # NON e' piu' il numero di tentativi: con il polling il numero
                # di round lo decide `ceil(retry_wait_s / poll_interval_s)`,
                # cioe' 12 con i valori qui sotto. Il tetto resta `retry_wait_s`.
                "retry_attempts": 1,
                # Ritardo di pubblicazione MISURATO: VMI +6m53s, CAPPI +9m03s
                # sullo stesso slot => ~2m10s fra i due. 120 s di attesa UNICA
                # (condivisa dai 10 livelli) coprono quel divario; senza di
                # essa lo slot allineato alla VMI sarebbe spesso assente.
                "retry_wait_s": 120.0,
                # 2026-11-12 — GRANULARITA' DELL'ATTESA (fetch.CAPPI_POLL_INTERVAL_S).
                # Il tetto resta `retry_wait_s`; cambia solo che si riprova ogni
                # `poll_interval_s` e si esce al PRIMO successo, invece di
                # dormire 120 s e riprovare una volta sola. MISURA di produzione
                # (40 run del 2026-11-12, data/radar/latest.json):
                # `cappi_fetch.seconds` = 121,456 / 121,985 / 122,294 s in 3 run
                # su 40 (motore 148,5-159,5 s) contro 1,05-2,01 s negli altri 37
                # (motore 21,3-43,3 s). Con 10 s il caso "prodotto arrivato
                # pochi secondi dopo il primo 500" costa <=10 s invece di 120.
                # 0 o negativo = attesa unica storica (rollback senza codice).
                "poll_interval_s": 10.0,
                "allow_previous_slot": True,  # fallback t-5min se resta 5xx
            },
            "overhang": {
                # SCELTA INGEGNERISTICA: dBZ(6 km) >= 45 e dBZ(2 km) < 45
                # (il probe misura 381 colonne cosi' e 583 con dBZ6>=50).
                "low_km": 2.0,
                "high_km": 6.0,
                "core_dbz": 45.0,
                "strong_core_dbz": 50.0,
            },
            # 1.2.4.26 — GATE DI PLAUSIBILITA' GRANDINE prima dei 10 CAPPI.
            # Il criterio ESISTEVA gia' nel prodotto: VIL density >= 3.5 g/m3
            # (Amburn & Wolf 1997, severe_stack.VIL_DENSITY_THRESHOLD_G_M3).
            # MISURA sul registro data/state/severe_predictions.jsonl del
            # 2026-10-25 (177 run con candidati, 23-25/10): 26 run (14,7%)
            # avevano almeno una cella sopra soglia; 151 (85,3%) no. Quindi il
            # set completo da 10 livelli serve in ~1 run su 7: negli altri si
            # scaricano solo CAPPI_2/CAPPI_6 (2 livelli: overhang e struttura
            # restano, MESH esce null con "cappi_levels<4").
            # CONSERVATIVO: se VIL o ETM mancano il gate NON e' valutabile e si
            # scarica il set completo (l'assenza del dato non e' evidenza di
            # assenza di grandine). Il criterio e' GLOBALE sulla griglia, non
            # per cella: il massimo globale e' >= quello per candidato, quindi
            # il gate non scarta mai un run che il criterio per cella terrebbe
            # (la misura 14,7% e' un LIMITE INFERIORE di selettivita').
            "hail_gate": {
                # DECISIONE UTENTE 2026-11-21: set completo sempre; costo 703,9 MB/giorno accettato
                "enabled": False,
                "vil_density_threshold_g_m3": 3.5,
                # Livelli scaricati quando il gate dice "non plausibile":
                # "low_high" = product_low + product_high (2 CAPPI).
                "levels_when_implausible": "full",
            },
            # -------------------------------------------------------------
            # 1.3-CAPPI-SELETTIVO — trigger ADDITIVO e OPT-IN: quando il gate
            # grandine esclude il set da 10 ma esiste una cella convettiva
            # candidata FORTE, si scaricano 4 CAPPI invece di 2. NON tocca
            # `hail_gate`: se il gate grandine passa restano 10 CAPPI come
            # prima. I 4 livelli alimentano SOLO il volume 3D / morfologia:
            # lo stack severo (MESH/overhang) continua a vedere i soli
            # low/high (2 livelli), quindi soi/soi_v2/severita' restano
            # byte-identici.
            # MISURA (severe_predictions.jsonl, 2366 snapshot reali
            # 2026-10-23..2026-11-20, vedi REPORT.md): max_soi>=65
            # (candidate_soi DI PRODOTTO) = 100% dei candidati -> NESSUNA
            # selettivita'; max_soi>=77 = 35,5%; max_soi>=80 = 23,9%.
            # Soglia 77 = banda alta "strong" di convective_structure:
            # SCELTA INGEGNERISTICA, nessuna calibrazione su etichette.
            # I livelli 2/4/6/8 km sono il MINIMO accettato da volume3d
            # (>=4) con copertura della colonna convettiva: anch'essi
            # SCELTA INGEGNERISTICA dichiarata.
            "candidate_cappi_trigger": {
                "enabled": True,           # 2026-11-20: attivo, derivati byte-identici (726 test)
                "min_soi": 77.0,
                "levels_km": [2.0, 4.0, 6.0, 8.0],
                "reference": (
                    "SCELTA INGEGNERISTICA: trigger opt-in con SOI>=77 "
                    "(banda strong di convective_structure; la soglia di "
                    "prodotto candidate_soi=65 e' MISURATA al 100% dei "
                    "candidati, quindi non selettiva). 4 livelli 2/4/6/8 km "
                    "= minimo volume3d (>=4). Nessuna calibrazione locale."),
            },
            # -------------------------------------------------------------
            # 1.3-VAL3D — MODALITA' DI VALIDAZIONE (solo flag --validate-3d).
            # Default False = gate grandine invariato, output operativo
            # identico. Con True = SEMPRE i 10 CAPPI in ogni run e DIVIETO
            # di fallback a t-5min: il set deve venire dallo STESSO
            # productDate della VMI, altrimenti un campo 3D mescola due
            # volumi e non e' un'osservazione. Nessun dato simulato: se uno
            # slot non e' pubblicato il livello resta null con motivo.
            # Serve solo a costruire il dataset che verra' usato per dire se
            # morphology_organization discrimina davvero le strutture
            # convettive organizzate; non abilita diagnosi di rotazione.
            "validate_3d": {
                "enabled": False,
                "force_full_cappi": True,
                "strict_product_date": True,
            },
        },
        "environment": {
            # Open-Meteo sul punto di OGNI candidato (urllib diretto,
            # nessuna dipendenza extra): SCP/STP/SHIP + env_score 0-100.
            # B2: cache per bucket a cache_grid_deg gradi -> i candidati
            # nello stesso bucket condividono UNA sola richiesta.
            "enabled": True,
            "timeout_s": 30,           # = environment.ENV_HTTP_TIMEOUT_S
            "cache_grid_deg": 0.1,     # bucket = (round(lat,1), round(lon,1))
        },
        "lightning": {
            # ATTENZIONE (2026-11-11): il vecchio feed Blitz v2 DPC e' MORTO
            # (403 su 12/12 slot). La sorgente primaria e' il blocco "afa"
            # qui sotto; le chiavi window_slots / max_backoff_steps /
            # max_failed_attempts / max_unexpected_failures /
            # publication_grace_steps / max_consecutive_failures restano solo
            # come documentazione storica e per config esterne: main.py non le
            # legge piu' (il vecchio feed fa UNA sonda, senza backoff).
            # Blitz v2 S3 DPC: finestra del rate in slot da 5 minuti.
            # B2: conteggio spaziale PER CANDIDATO entro radius_km (haversine)
            # con fetch dello slot in cache condiviso fra i candidati.
            "window_slots": 4,         # = lightning.LIGHTNING_TREND_WINDOW
            "radius_km": 30.0,         # = lightning.LIGHTNING_RADIUS_KM
            "min_strikes": 1,          # rate < min_strikes -> componente None
            # 1.2.4.17 — E: il vecchio valore 36 non arrivava mai al modulo
            # (LTG_MAX_BACKOFF_STEPS = 12) e un run senza dati produceva 37
            # richieste HTTP 403 (STUDIO_SUPERCELLE_RADAR sez. 6.4). Ora il
            # valore e' ALLINEATO al modulo (12) e main.py applica comunque il
            # minimo fra config e costante del modulo: un tentativo per slot.
            "max_backoff_steps": 12,       # = lightning.LTG_MAX_BACKOFF_STEPS
            # 1.2.4.26 — TETTO DEI TENTATIVI FALLITI PER RUN (12), il valore
            # della 1.2.4.17. MISURA del 2026-10-25 sulle 72h precedenti
            # (435 run, 267 con candidati, fonte data/radar/latest.json a ogni
            # commit): 58 run con almeno un dato fulmini; 43 di quelle 58
            # avevano >=3 fallimenti INIZIALI (con un tetto a 3 avrebbero perso
            # il layer, 74%); mediana 10 richieste per run con dato (~6 slot
            # in 403 prima del primo pubblicato); nessuna run con dato ha avuto
            # bisogno di k>=9, ma il k=9 e' il caso MISURATO il 2026-10-07 e
            # con 12 richieste non si perde. Il conteggio si azzera a ogni slot
            # trovato: la finestra di trend (4 slot) non viene ridotta.
            # Costo: 12 richieste/run solo quando NESSUNO slot e' pubblicato
            # (403, risposta piccola); con la sorgente viva si ferma prima.
            "max_failed_attempts": 12,
            # Tetto SEPARATO sui fallimenti che NON sono "non ancora
            # pubblicato" (rete, 5xx, payload non decodificabile): 3, perche'
            # ritentare 12 volte una sorgente rotta non produce dati. Un 403
            # non incrementa questo contatore.
            "max_unexpected_failures": 3,
            # Stop dopo N errori CONSECUTIVI: superseded da max_failed_attempts
            # (resta come documentazione storica, non piu' letto da main.py).
            "publication_grace_steps": 9,  # = lightning.LTG_PUBLICATION_DELAY_STEPS
            "max_consecutive_failures": 3, # stop dopo 3 errori consecutivi
            # 2026-11-11 - SORGENTE PRIMARIA: AFA di MTG-I (EUMETSAT EUMETView
            # WMS, layer mtg_fd:li_afa). HTTP 200 senza token, archivio dal
            # 2025-05-30, passo 5 minuti, griglia 0,01 gradi. Il vecchio feed
            # DPC risponde 403 su 12/12 slot: resta SOLO come sonda singola
            # (legacy_fallback) quando l'AFA non e' disponibile.
            # MISURA: 1 richiesta per run (28 KB, decodifica 0,3 s) contro le
            # 12 richieste 403 del vecchio percorso.
            "afa": {
                "enabled": True,
                "wms_url": "https://view.eumetsat.int/geoserver/wms",
                "layer": "mtg_fd:li_afa",
                "bbox": [6.0, 35.0, 19.0, 48.0],   # Italia (lon/lat, CRS:84)
                "grid_px": 1300,                   # 0,01 gradi
                "max_backoff_steps": 3,            # 15 min indietro
                "throttle_s": 3.0,                 # >= 3 s fra richieste
                "timeout_s": 30,
                "cache_dir": "data/cache/lightning_afa",
                "legacy_fallback": True,           # vecchio feed: 1 sonda
                # SCELTA INGEGNERISTICA NON TARATA; frame reale 14:35Z = 582 px
                "activity_ref_px": 600,
            },
        },
        "severe_stack": {
            # 1.2.4.17 — S1 (ambiente) + S2 (grandine) + S3 (overshooting top)
            # e registro delle predizioni per la futura validazione POD/FAR.
            # 1.2.4.18 — aggiunge S2b (overhang da CAPPI_2/CAPPI_6) e S1b
            # (Bunkers RM/LM come DESCRITTORE del moto atteso, non rotazione).
            "enabled": True,
            "predictions_enabled": True,
            "predictions_retention_days": 30,
            "overhang_enabled": True,
            # Bunkers: 0-6 km con offset 7.5 m/s. Se il profilo vento non
            # arriva a 6 km il campo e' null con motivo (nessuna estrapolazione).
            "bunkers_top_m": 6000.0,
            "bunkers_deviation_ms": 7.5,
            # La tabella W(Z)/E(Z) di Witt e la costante 2.54 sono state
            # TRASCRITTE dal paper (eq. 1-3 p.288, eq. 6 p.293). Se un domani
            # la verifica decadesse, portare questa a false produce
            # mesh null con null_reason "witt_table_unavailable" invece di un
            # numero non verificato.
            "mesh_table_verified": True,
            "mesh_dh_m": 1000.0,
            # 1.3.0.93 -- V_cold: volume >=40/45 dBZ nello strato 0..-20 C.
            # H0/H-20 vengono SOLO dal NWP; se mancano il campo e' null con
            # `thermal_levels_missing`. Il trend confronta il run corrente con
            # il `convective_structures.json` precedente (letto prima che
            # write_outputs lo sovrascriva): stessa track o posizione entro il
            # raggio, finestra <= max_age_min. Nessun valore inventato.
            "v_cold": {
                "enabled": True,
                "thresholds_dbz": [40.0, 45.0],
                "dh_m": 1000.0,
                "min_levels": 4,
                "trend_max_distance_km": 30.0,
                "trend_max_age_min": 30.0,
            },
        },
        "ot": {
            # IR_108 DPC (MSG SEVIRI 10.8 um, GeoTIFF Float32 in °C, PT5M,
            # STESSA griglia TM della VMI): overshooting top via proxy
            # IRW-texture (Bedka et al. 2010). Il BTD WV-IR di overshoot.py NON
            # e' calcolabile (il canale WV 6.2 non e' tra i prodotti DPC): si
            # usa SOLO l'IR 10.8. dn_to_kelvin non serve piu' (IR_108 e' gia'
            # in °C, non un PNG grayscale non tarato). Soglie EXPERIMENTAL.
            "product_ir108": "IR_108",   # prodotto DPC (docs/RADAR_SOURCE_VERIFICATION.md)
            "footprint_radius_km": 45.0, # finestra ±km attorno al candidato
            "ctt_threshold_c": -58.0,    # = satellite_ot.IR_CTT_THRESHOLD_C (215 K)
            "anvil_threshold_c": -48.0,  # = satellite_ot.IR_ANVIL_THRESHOLD_C (225 K)
            "anomaly_threshold_c": 6.5,  # = satellite_ot.IR_ANOMALY_THRESHOLD_C
            "ring_radius_px": 8,         # raggio di campionamento ~8 km a 1 km/px
            "ring_directions": 16,       # 16 direzioni (Bedka 2010)
            "min_anvil_samples": 5,      # >= 5/16 campioni d'anvillo validi
            "erosion_kernel": 3,         # erosione 3x3 (rimuove pixel isolati)
            # Legacy BTD WV-IR (overshoot.py): mantenuto per retro-compatibilita'
            # della config, non piu' usato dal pipeline OT (canale WV assente).
            "btd_threshold_k": 12.0,     # = overshoot.OT_BTD_THRESHOLD_K
            "ir_threshold_k": 215.0,     # = overshoot.OT_IR_THRESHOLD_K
        },
        "aggregate": {
            # Pesi indice v2: SOMMA ESATTAMENTE 1.00 (aggregate.DEFAULT_WEIGHTS).
            # Somma > 1.0 -> ValueError -> warning + nessun soi_v2 (v. A2-2).
            # B2: i componenti None per candidato vengono ESCLUSI e i pesi
            # RINORMALIZZATI sui presenti (somma 1.0); tutti None -> soi_v2 None.
            # 2026-11-12: un 0.0 FINITO e' un valore MISURATO e conta con il
            # suo peso (non viene escluso). NaN/inf/non numerici sono ASSENTI
            # (prima diventavano 0.0 e contavano: dato mancante -> zero finto).
            # 2026-12-30 (intervento 5, sez. 3): questo blocco e' passato a
            # main.py via `weights=` e DEVE combaciare con
            # aggregate.DEFAULT_WEIGHTS. Il peso `env` era rimasto 0.08 qui
            # mentre DEFAULT_WEIGHTS (e il test test_soi_v2_env_removed.py)
            # lo avevano portato a 0.00 il 2026-11-21: la produzione pesava
            # ancora env. Allineato a 0.00 (coerenza, non calibrazione).
            "weights": {
                "base": 0.60,          # SOI Fase 1 (convective_structure) — base
                "hook": 0.15,
                "structure": 0.10,
                "env": 0.00,
                "ot": 0.04,
                "lightning": 0.03,
            },
            # MISURA del 2026-11-12 (34 record, 15 run osservati, 14 con almeno
            # una struttura) — perche' soi_v2 sta ~20.7 punti sotto soi
            # (media; 17-25):
            #   hook 0.0 su 34/34: il descrittore e' stato VALUTATO (non null)
            #     e il gate morfologico (core >= 25 px E bay_wrap >= 150 gradi)
            #     non e' scattato. Quale dei due sotto-gate fallisca NON e'
            #     attribuibile dai record pubblicati (hook_features non c'e').
            #   ot 0.0 su 34/34 (ctt_min_c max -38.5 C contro soglia -58 C:
            #     nessun overshooting top, novembre),
            #   lightning null su 34/34 (AFA 504/timeout, feed legacy 403):
            #     ESCLUSO dalla rinormalizzazione (questo e' il caso "assente"),
            #   structure 0.0-5.8 (m_poh e m_overhang = 0 su 34/34, m_vil > 0
            #     su 1/34: contribuisce solo ETM), env 2.2-42.1.
            # Il 19% di peso di hook+ot resta quindi una costante negativa:
            # NON si compensa abbassando i pesi (sarebbe una toppa): la
            # correzione e' nei descrittori. I pesi usati per record sono
            # pubblicati in aggregate_ssi_v2()['weights_used'].
            # Livelli DESCRITTIVI di soi_v2 (0-100): stesse parole dei livelli
            # SOI ma soglie DIVERSE (SOI: 50/65/80) e valori NON comparabili.
            # = aggregate.DEFAULT_LEVELS_V2 (il valore EFFETTIVO: main.py non
            # passa cfg a aggregate_ssi_v2). Un test verifica la coincidenza.
            "levels_v2": [
                [0.0, 49.0, "unorganized"],
                [50.0, 69.0, "organized"],
                [70.0, 84.0, "strong"],
                [85.0, 100.0, "intense"],
            ],
        },
    },
    # ENHANCEMENT OROGRAFICO DEL NOWCAST (novembre 2026). SPENTO DAL BUILD=220
    # PER MISURA, non per preferenza: A/B appaiato rilanciato DOPO il fix del
    # moto su 42 slot reali -> CSI pooled 0,4915 (orog) contro 0,5198
    # (no_orog), no_orog vince 42 slot su 42, FAR 0,3614 contro 0,2562.
    # La misura e' nella NOTE del BUILD=220 e in docs/OROGRAFIA_NOWCAST.md.
    # `nowcast_verify` continua a ricalcolare ogni slot con il flag ON e OFF:
    # riaccenderlo costa una riga e la misura si aggiorna da sola.
    "orographic_enhancement": {
        "enabled": False,
        # Dal BUILD=228 la griglia e' 0,02 deg (520.000 celle, uint8
        # quantizzato a 20 m + LZMA2, 139.772 B gzip). Il path resta quello
        # storico del prodotto: il loader accetta sia il nuovo formato sia
        # il vecchio vettore int16. Il flag resta False per l'A/B del
        # BUILD=220 (orog CSI 0,4915 contro 0,5198 senza orografia): il
        # DEM piu' fine riduce l'errore del descrittore, non ribalta l'A/B.
        "grid_file": "data/geography/orography_it_0p05.json",
        "env_points_file": "data/latest/meteorisk-points.json",
        "env_metadata_file": "data/latest/metadata.json",
        "max_env_age_minutes": 240,
        "min_mean_elev_m": 20.0,
        "rh_threshold": 0.80,
        "min_upslope_ms": 0.0005,
        "upwind_km": 15.0,
        "upwind_steps": 4,
        "lee_floor_frac": 0.50,
        "max_relative_increase": 1.0,
        "rain_min_mmh": 0.05,
        "wind_level": "10m",
        "wind_level_weights": {"850_700": [150.0, 125.0]},
        "idw_neighbors": 8,
        "idw_max_km": 200.0,
        "rv": 461.5,
    },
    # STAU OROGRAFICO SPERIMENTALE A PASSI (dicembre 2026) - OFF DI DEFAULT.
    # NON e' l'enhancement additivo qui sopra (che resta spento): e'
    # `nowcast_stau.py`, termine MOLTIPLICATIVO sul campo trasportato,
    # accumulato passo dopo passo lungo i lead, con vento NWP in quota
    # (default 850 hPa) . gradiente DEM, gate di umidita' (RH 850 hPa) e
    # stabilita' (T850-T500 / LI / CAPE), crescita solo dove il campo radar
    # ha pioggia >= rain_min_mmh, decadimento sottovento moderato e tetti
    # per passo / cumulato / massa. Documentazione: docs/NOWCAST_STAU_ORO.md.
    # `enabled` resta False in produzione: si accende solo per test/backtest
    # (A/B di `nowcast_verify` tramite `verify_ab` o `--stau-ab`).
    "orographic_stau": {
        "enabled": False,
        "verify_ab": False,
        "grid_file": "data/geography/orography_it_0p05.json",
        "env_points_file": "data/latest/meteorisk-points.json",
        "env_metadata_file": "data/latest/metadata.json",
        "max_env_age_minutes": 240,
        "env_time_reference": "auto",
        "wind_level": "850",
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
        "max_step_growth_frac": 0.04,
        "max_step_decay_frac": 0.02,
        "max_growth_factor": 1.5,
        "lee_floor_frac": 0.75,
        "max_mass_growth_frac": 0.15,
        "rain_min_mmh": 0.05,
        "idw_neighbors": 8,
        "idw_max_km": 200.0,
    },
    "ensemble": {
        "enabled": True,                   # ACCESO 2026-11-26: conferma 12 giorni OK
        "members": 20,
        "motion_parallel_ms": 10.88,       # STEPS/BPS, citato
        "motion_perpendicular_ms": 5.76,   # STEPS/BPS, citato
        "advection_mode": "composite",     # "composite" (default) | "advect"
        "motion_mode": "field",            # "field" (blocchi+deformazione) | "rigid"
        "integration": "single",           # "single" (1 warp) | "steps" (esatto)
        "motion_block_km": 100.0,          # lato del blocco di errore del moto
        "deformation_fraction": 0.0,       # SPENTA 2026-11-26: raggiera (elong 1581)
        "motion_inflation": 1.5,           # CALIBRATO 2026-11-26 (A/B visivo)
        "noise_inflation": 1.0,            # CALIBRATO: 1,0 (bias piu' vicino a 1)
        "expose_inputs": False,            # solo backtest/calibrazione
        "mass_conservation": True,         # membri con la massa del deterministico
        "intensity_sigma": 0.3,            # CALIBRATO (0,3: coda senza corpo)
        "intensity_block_km": 20.0,
        "occurrence_scale": 2.0,           # CALIBRATO: bias 0,5 = 1,09 (confirm)
        "occurrence_block_km": 10.0,
        "occurrence_max_intensity": 1.0,   # rasatura solo dell'eco debole
        # MISURATA su 12 giornate di sviluppo (audit/occurrence_curve.json):
        # P(>=0,5 mm/h | I) per bin di intensita' prevista.
        "occurrence_curve": [
            [0.0, 0.0], [0.025, 0.008936], [0.070711, 0.032535],
            [0.141421, 0.07778], [0.264575, 0.194142], [0.41833, 0.346768],
            [0.612372, 0.485916], [0.866025, 0.60353],
            [1.224745, 0.701401], [1.732051, 0.76144],
            [2.44949, 0.82504], [3.872983, 0.901925],
            [6.324555, 0.926457], [9.797959, 0.9517],
            [15.491933, 0.97287], [30.0, 0.982343],
            [1e9, 0.982343],
        ],
        "tail_factor": 1.8,                 # CALIBRATO: bias 5 da 0,44 a 0,85
        # SPENTO dalla 1.3.1.14 (2026-12-17, 60 ancore work_enscal): la
        # dispersione fra membri del fattore di coda e' piatta (0 / 0,05 /
        # 0,15: delta reliability <= 0,001, CRPS <= 2,2e-5, BSS <= 4e-4).
        # Valore 0.0 AMMESSO: il getter non usa piu' il fallback a 0.15 (bug corretto).
        "tail_dispersion": 0.0,
        "tail_percentile": 90.0,
        "noise_method": "nonparametric",
        "thresholds_mmh": [0.5, 2.0, 5.0, 10.0, 20.0],
        "prob_decimals": 2,
        # 1.3.0.93 - VISTA PRIMARIA DELLA PROBABILITA': soglia 0,5 mm/h
        # ("piove / non piove") e un'immagine per OGNI lead del player.
        # 1.3.2.38 - orizzonte di prodotto +60: 12 lead (5..60) x 5 soglie =
        # 60 WebP: nome nudo per lo 0,5 (`nowcast_prob030.webp`), suffisso
        # per 2/5/10/20 (`nowcast_prob030_t5.webp`). Prima erano 18 lead x 5
        # soglie = 90 WebP (fino a +90).
        "prob_image_threshold_mmh": 0.5,
        "image_thresholds_mmh": [0.5, 2.0, 5.0, 10.0, 20.0],
        "image_leads": [5, 10, 15, 20, 25, 30, 35, 40, 45,
                        50, 55, 60],
        # L'ensemble gira sugli STESSI lead delle immagini: `leads_min`
        # decide quanti campi prob_* finiscono in nowcast.json, non cambia
        # la fisica del modulo (membri, moto, rumore, soglie).
        "leads_min": [5, 10, 15, 20, 25, 30, 35, 40, 45,
                      50, 55, 60],
        "noise_support": "echo",           # "echo" | "domain" (A/B)
        # 1.3.1.14 - RINORMALIZZAZIONE DEL SUPPORTO del rumore di banda:
        # dopo la maschera echo il rumore e' riscalato 1/sqrt(f) (f = pixel
        # supporto / pixel dominio) per conservare la varianza per banda
        # (misurata su 60 ancore, work_enscal 2026-12-17: spread-skill reale
        # @+60 dev 2,99 -> 1,91, confirm 2,65 -> 1,83; BSS5@+60 +0,0312 in
        # conferma). False = comportamento storico senza rinormalizzazione.
        "noise_support_renorm": True,
        # 1.3.0.91 — rumore di banda (non parametrico, varianza per banda
        # conservata) con guadagni g_b(n)=rho_b(n) dalla tabella MISURATA:
        # non richiede la cascata dyadica. False = ensemble di solo moto.
        "band_noise": True,
        "fft_workers": 1,                  # 1 = replay deterministico
    },
    # TRASPORTO DEL CAMPO DETERMINISTICO (2026-11-26).
    # "single" = spostamento COMPOSTO: una sola interpolazione per lead
    # (campo iniziale campionato in x - v*lead), come Germann & Zawadzki
    # 2002/2003 ("interpolate once"). "steps" = vecchio schema
    # semi-Lagrangiano a passi di 5 minuti, tenuto solo per l'A/B: ripete il
    # filtro 6 volte a +30 e 12 a +60 e degrada lo spettro a catena
    # (HF residua 0,18/0,13 contro 0,88/0,71 del warp unico cubico, misurata
    # il 2026-11-26 su un campo sintetico a banda limitata).
    # `order` = 1 bilineare (nessun overshoot), 3 cubico (raccomandato: e'
    # l'interpolazione di ordine superiore citata dalla letteratura e
    # conserva la texture; nessuna deriva di posizione: 0,00 px misurati).
    "nowcast_transport_mode": "single",
    "nowcast_transport_order": 3,
    # Regolarizzazione divergence-free del moto (2026-11-26): rimuove la
    # divergenza sotto 100 km, che deformava le celle in "comete" (A/B su 3
    # ancore: aspetto@60 3,22 -> 2,25 contro 2,31 osservato; cometa del
    # 17:35Z 5,98 -> 3,23; CSI quasi invariato). 0 = disattivata (A/B).
    # Vedi `regularize_motion`.
    "nowcast_motion_divergence_sigma_km": 100.0,
    # MOTO A SCALA GRANDE (C3, 1.3.1.7): `sm20` = gaussiana sigma 8 px
    # (livello 20 px) normalizzata sulla maschera di pioggia, applicata ai
    # lead <= +60; oltre resta il moto denso (a +90 l'ablazione perde CSI5).
    # `off` riproduce la 1.3.1.6 e serve solo all'A/B appaiato.
    "nowcast_motion_scale": "sm20",
    "nowcast_motion_scale_blend_leads": [60.0, 80.0],
    # Proiezione divergence-free del campo a scala grande: 20 km, non 100.
    # Il filtro a 100 km (tarato sul moto denso) cancellava il segnale a
    # 20 px; a 20 km la divergenza di cella sparisce e il moto resta.
    "nowcast_motion_scale_divergence_sigma_km": 35.0,
    # TRASPORTO A 3 KM (2026-11-26): media a blocchi 3x3 del campo e del
    # moto, warp a 3 km, upsample bilineare a 1 km. Elimina i bordi
    # frastagliati e le strutture a nastro del trasporto per pixel.
    # A/B sullo stesso caso: CSI@30 0,5718 -> 0,5871, CSI@60 0,4517 ->
    # 0,4596, aspetto p90@60 4,58 -> 3,30 (osservato 3,45). 0 = spento.
    # DETTAGLIO (A/B 2026-11-28): coarse 1 + nessuno smoothing = C.
    # HF 1,15-1,24x osservato, Nyquist 0,79-0,85x, CSI +0,013..+0,015 vs A.
    "nowcast_transport_coarse": 3,
    # RIPRISTINO HF (2026-11-26): il trasporto a 3 km perde dettaglio fine.
    # Unsharp DETERMINISTICO (nessun rumore) che riporta la varianza
    # alto-pass (<~4 px) al 70% di quella dell'analisi, con crescita 20%
    # su 90 min. Misurato sul caso 2026-11-26T13:25Z con il codice di
    # produzione: HF 0,108/0,109/0,111/0,114 a +15/+30/+60/+90, CSI@30
    # 0,5517, CSI@60 0,4332. La variante stocastica (STEPS) e' stata
    # scartata: produceva un retino da Nyquist visibile.
    # Il primo frame (+5) e' l'osservato esatto: nessun coarse/HF/erosione.
    # Evita il salto di dettaglio fra ultimo radar e primo nowcast.
    # NEVE: stima da T2m (257 punti NWP, IDW ~30 km), non classificazione
    # di fase. Soglia 1,5 °C = scelta ingegneristica, non calibrata; le
    # soglie 1,0/2,0 sono misurate nel payload per confronto.
    # SFONDO DI GIORNO: Geo Colour RGB opaco, bbox ESATTO della griglia
    # nowcast, 512 px (misurato 584.569 B / 1,8 s; 768 = 1.021.178 B /
    # 8,4 s; 1024 = 2.029.147 B / 78,2 s). Di notte resta l'IR.
    # CLOUD TYPE RGB EUMETSAT: prodotto gia' composto, alpha = luminanza.
    # Misurato sul bbox nowcast 512x551: 651.405 B / 2,97 s.
    "nowcast_cloudtype": {
        # ROLLBACK: Cloud Type non usato per la resa.
        "enabled": False,
        "width": 512,
        "timeout_s": 45,
    },
    "nowcast_background": {
        # ELIMINATO come percorso: un solo modulo (nowcast_clouds) fa
        # giorno e notte. Resta spento per non sovrapporre due layer.
        "enabled": False,
        "width": 768,
        "opacity": 1.0,
        "timeout_s": 45,
    },
    "nowcast_snow": {
        "enabled": True,
        "threshold_c": 1.5,
        "t2m_path": "data/latest/meteorisk-points.json",
    },
    "nowcast_first_lead_observed": True,
    # RESET A +30 (B3, 1.3.2.22): lead <= 30 = previsione del run corrente;
    # oltre = aggiornamento ri-ancorato all'osservazione piu' recente
    # disponibile (docs/NOWCAST_REANCHOR.md).
    "nowcast_reanchor_window_min": 30,
    "nowcast_hf_restore": {
        "enabled": True,
        "sigma_px": 4.0,
        "level": 0.70,
        "growth_per_90min": 0.20,
    },
    # INTERVALLI REALI (2026-11-27): il moto e' normalizzato al dt REALE di
    # ogni coppia; le coppie fuori da questa banda sono SCARTATE (non
    # riscalate). Default 4-6 min. Se un fornitore cambia cadenza, si
    # dichiara qui la nuova banda: il payload pubblica `motion_pair_dt_band_s`.
    "nowcast_pair_dt_band_s": [240.0, 360.0],
    # EVOLUZIONE SPETTRALE LOGNORMALE (2026-11-27). DEFAULT OFF finche' il
    # backtest >=200 casi non mostra FSS/CRPS/spread-skill migliori.
    # m_area = 0 per costruzione (il trend d'area e' anti-correlato);
    # m_intensity e' il trend recente con shrinkage r^2, fornito per lead
    # dal chiamante (nessun valore inventato qui).
    "nowcast_spectral": {
        "enabled": False,
        "sigma_model": 0.0,
        "epsilon_corr_mult": 3.0,
        "m_intensity": 0.0,
        "m_intensity_by_lead": {},
        "rho": {},
        "bands_km": [[2, 4], [4, 8], [8, 16], [16, 32], [32, 64],
                     [64, None]],
    },
    # TREND PER CELLE CONVETTIVE (V-a) — SPENTO IL 2026-12-01. NON
    # RIACCENDERLO senza una nuova misura. I rho positivi che lo avevano
    # giustificato (int@30 0,597 / int@60 0,531) erano un ARTEFATTO: il campo
    # passava per 36 riscritture bilineari per frame (`semi_lagrangian`), che
    # allargano la maschera e abbassano i picchi fabbricando un trend d'area.
    # Con UNA sola interpolazione per frame (7 ancore, 207 regioni
    # stratiformi / 168 convettive) il rho d'area e' NEGATIVO nel regime
    # stratiforme a 3 h (-0,205 a +30, -0,335 a +60) e nullo nel convettivo a
    # 90 min (+0,038 / -0,052); l'intensita' non supera +0,016. Con rho
    # negativo applicarlo PEGGIORA il prodotto, quindi restano spenti sia
    # l'area sia l'intensita', in tutti i regimi.
    "nowcast_trend": {
        "enabled": False,
        "disabled_reason": "trend_not_predictive_measured",
        "rejected_components": ["area", "intensity"],
        "reenable_condition": (
            "una sola interpolazione per frame, rho >= +0,3 misurato e "
            "consistente per ancora; senza, resta spento"),
        "variant": "V-a_convective_intensity_linear_w90",
        "class_threshold_mmh": 12.0,
        "min_region_px": 200,
        "min_history": 9,
        "max_gain": 0.30,
        "apply_until_min": 60,
        "fade_until_min": 90,
        "min_rho": 0.20,
        "calibration": {
            "status": "rejected",
            "measured_on": "2026-12-01",
            "method": "single_interpolation_per_frame",
            "n_anchors": 7,
            "regime_rho": {
                "stratiform_180min": {
                    "n_regions": 207,
                    "area_linear": {"30": -0.205, "60": -0.335},
                    "area_logistic": {"30": -0.148, "60": -0.060},
                    "intensity": {"30": -0.151, "60": -0.232},
                },
                "convective_90min": {
                    "n_regions": 168,
                    "area_linear": {"30": 0.038, "60": -0.052},
                    "area_logistic": {"30": -0.047, "60": -0.021},
                    "intensity": {"30": 0.016, "60": -0.155},
                },
            },
            "consistency": (
                "area lineare stratiforme negativa a +60 su 6 ancore su 6; "
                "la settima ha 3 regioni e non e' calcolabile"),
            "area_ge_50px_linear_60": -0.453,
            "sensitivity_single_interpolation_1126": {
                "n_regions": 164,
                "area_linear": {"30": 0.020, "60": -0.209},
                "area_logistic": {"30": 0.231, "60": -0.091},
            },
            "superseded": {
                "rho_int_30": 0.597,
                "rho_int_60": 0.531,
                "pearson_int_30": 0.377,
                "pearson_int_60": 0.212,
                "why_invalid": (
                    "campo passato per 36 riscritture bilineari per frame; "
                    "la diffusione numerica allarga la maschera e abbassa i "
                    "picchi, quindi il trend misurava la diffusione"),
            },
        },
    },
    # NUVOLE IR (CONTESTO, 2026-11-27): DPC IR_108, °C, 1 km, stessa griglia
    # SRI. Soglie: -20 °C nube alta, -32 nube fredda, -44 nube molto fredda.
    # Ruolo `context`: non e' una previsione di pioggia. Latenza misurata:
    # slot 15:45Z disponibile alle 15:53Z = 8,1 min.
    "nowcast_clouds": {
        # RIPRISTINO: IR 10.8 continuo, alpha 200-255, opacita 0,85.
        # La maschera del dominio e' una SFUMATURA di 27 km, non un taglio.
        "enabled": True,
        "mode": "ir_gray_continuous",
        # 2026-12-19: layer "Nuvole IR" in evoluzione come la pioggia.
        # `day_mode: "ir"` usa IR_108 anche di giorno (la GeoColour RGB
        # resta solo legacy opt-in `day_mode: "geocolour"`, una immagine
        # ferma, e non e' fallback automatico se IR manca); `per_lead: true`
        # produce 12 `nowcast_clouds_leadNNN.webp` advetti col moto del
        # nowcast + `images_by_lead` (5..60, 1.3.2.38).
        "day_mode": "ir",
        "per_lead": True,
        "thresholds_c": [-20.0, -32.0, -44.0],
        "opacity": 1.0,
        "t_range_c": [-70.0, 30.0],
        "domain_feather_km": 27.0,
        "nwp_mask": False,
        "history_enabled": False,
        "phase_correlation": False,
        # SLOT PRECEDENTE (2026-12-01): l'IR DPC arriva 7,7-9,7 min dopo lo
        # slot, la SRI prima. Se lo slot esatto non e' pubblicato si usa il
        # precedente piu' recente entro 30 min (passo 5). Dopo 30 min:
        # `ir108_unavailable_30min`, mai un'eta' inventata.
        "fallback_max_age_min": 30,
        "fallback_step_min": 5,
        # RESA MORBIDA (2026-11-27): temperatura continua + bilineare,
        # alpha smoothstep 2 °C + blur 0,7 px, downsample 2 (layer ~3 km,
        # il client lo stira). Tutto SOLO sulle nuvole.
        "blend_c": 2.0,
        "blur_px": 0.7,
        # 2026-12-19 (riferito al vecchio orizzonte +90: 18 lead + base;
        # dal 1.3.2.38 i lead per-cloud sono 12, 5..60): con il per-lead la
        # scala continua completa (243 alpha
        # x 52 toni) pesava 84-90 kB per file (19 file = 1,6 MB) e il
        # lossless impiegava ~25 s CPU; MISURATO sullo slot reale
        # 2026-12-19T10:30Z: downsample 4 (295x318) + alpha a passi di 112
        # (0/112/224) + tono bianco fisso -> ~5,8 kB/file, 18 lead + base
        # 111.304 B totali, 18,5 s CPU di tutta la fase nuvole (~0,05-0,1 s
        # per file di encode). Quantizzazione dichiarata nel payload
        # (`clouds.webp`); la temperatura e la scala restano le stesse.
        "downsample": 4,
        "alpha_step": 112,
        "tone_levels": 1,
    },
    # EROSIONE DEL NUCLEO (V4, 2026-11-27): A/B su 8 ancore pesanti.
    # Contrazione del solo >5 mm/h dal RETRO (lato opposto al moto), con
    # spessore round(lead/30) px. Area 5/10/20 a +30 1,012/1,075/1,003 e a
    # +60 0,912/1,001/0,910; area 0,5 invariata; CSI5 +0,0004/+0,0005;
    # FSS5 -0,0005/-0,0027. V2 (globale) e V3 (solo >5 con fattore) respinti:
    # area 5 a +60 0,46. Applicata DOPO HF (altrimenti HF la annulla).
    "nowcast_decay": {
        "enabled": True,
        "method": "rear_erosion_strong_core",
        "threshold_mmh": 5.0,
        "min_region_px": 20,
        "px_per_30min": 1.0,
    },
    # TRONCAMENTO (1.3.2.38, 2026-12-30): il prodotto si ferma a +60 minuti
    # per usabilita' (oltre +60 il nowcast non e' utilizzabile). La 1.3.2.37
    # arrivava a +90; prima ancora il rapporto d'aspetto p90 delle strutture
    # previste aveva rimosso +120/+150/+180 (1,65x l'osservato a +120 con il
    # trasporto a 3 km: p90 5,81 contro 3,53; 1,91x a +180; 1,09x a +90).
    "nowcast_truncation": {
        "enabled": True,
        "max_lead_min": 60,
        "aspect_limit": 1.5,
    },
    "output": {
        "out_dir": "data/radar",
        "files": ["latest.json", "storms.geojson", "tracks.json",
                  "storm_objects.geojson", "storm_tracks.json",
                  "convective_structures.json"],
        # 1.2.4.17 — registro delle PREDIZIONI (JSONL, append, rotazione 30 gg).
        # Percorso relativo alla radice del repo: data/state/, non data/radar/.
        "predictions_file": "data/state/severe_predictions.jsonl",
        "predictions_retention_days": 30,
    },
}


def _deep_merge(base, overrides):
    """Merge ricorsivo: i dict si fondono a ogni profondità, gli altri tipi
    (scalari, liste, tuple) vengono SOSTITUITI."""
    out = dict(base)
    for key, value in (overrides or {}).items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def merge_config(base, overrides):
    """Merge ricorsivo: overrides (dict) si fonde su base a ogni profondità.

    R3: la precedente versione 1-livello sostituiva un intero sotto-blocco non
    nominato (es. override di 'storm.tracking' perdeva 'aggregation',
    'ambiguity'; idem per i sotto-blocchi di 'phase2')."""
    return _deep_merge(base, overrides)


def load_config(path=None):
    """Carica la configurazione con eventuale override JSON (merge ricorsivo).

    1.2.4.17: il blocco `supercell` e' stato rinominato `convective_structure`.
    Un override JSON che usa ancora la chiave storica viene RIMAPPATO (con
    DeprecationWarning): nessuna configurazione silenziosamente ignorata."""
    cfg = merge_config(CONFIG, {})
    path = path or os.environ.get("RADAR_ENGINE_CONFIG")
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            overrides = json.load(fh)
        if isinstance(overrides, dict) and "supercell" in overrides:
            # nome storico, non usare in output (solo chiave JSON legacy)
            warnings_mod.warn(
                "config key 'supercell' is deprecated: use "
                "'convective_structure' (1.2.4.17)", DeprecationWarning,
                stacklevel=2)
            legacy = overrides.pop("supercell")
            conv = overrides.setdefault("convective_structure", {})
            if isinstance(legacy, dict) and isinstance(conv, dict):
                overrides["convective_structure"] = merge_config(legacy, conv)
            else:                                    # pragma: no cover
                overrides["convective_structure"] = legacy
        cfg = merge_config(CONFIG, overrides)
    if cfg["source"].get("cache_dir") is None:
        cfg["source"]["cache_dir"] = str(
            Path(__file__).resolve().parent / "temp"
        )
    return cfg
