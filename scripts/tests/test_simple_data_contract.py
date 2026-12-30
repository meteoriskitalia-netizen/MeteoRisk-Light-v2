# -*- coding: utf-8 -*-
"""Contratto DATI della vista Simple (`simple/index.html`).

Verifica sui JSON REALI del working tree che i campi usati dalla pagina
esistano e abbiano i tipi attesi. Non simula: se un file manca, il test e'
SALTATO con motivo dichiarato (non un verde finto) — tranne `province` e
`geography`, che sono il minimo indispensabile della pagina e quindi
obbligatori.

Copre:
  - 107 province, 3 giorni, 20 campi per giorno, `selected_point` presente;
  - weekly.json: 107 province x 7 giorni, stesso punto della scheda Provincia
    (selected_point, worst-point best_match); campi sempre presenti: tmax, tmin,
    prcp, pprob, wind, code; gust solo giorni 1-3 (assente in hourly_extended);
    et0 non e' nel dataset a punti (dichiarato in unavailable_fields di weekly);
  - simple_hourly.json: 107 x 168 x 5 (t,p,pp,w,c) quando l'estensione
    `hourly_extended.json` e' pubblicata; 107 x 72 x 5 se il dataset e' ancora
    a 72 ore (skip dichiarato se il file non c'e');
  - criticality.json: 187 zone, 4 codici di livello, disclaimer e licenza;
  - radar/latest.json: stato, timestamp, celle (per il layer Radar);
  - radar/convective_structures.json + storm_tracks.json: overlay celle/tracce
    (Simple 2.1 Fase 2A, caricato solo nel layer Radar);
  - stations/index.json: fonte primaria delle centraline (schema
    stations-index/1, stesse stazioni di latest.json) + daily_summary.json;
  - stations/latest.json: fallback dichiarato e campi per le variabili;
  - Simple 2.1 Fase 2B (layer LIVE, caricato solo aprendo «In Italia ora»):
    radar/nowcast.json (lead ufficiali 15/30/60, max_lead_min 60, limiti),
    radar/rain_intense.json (aree SRI), radar/convective_structures.json
    (grandine hail.mesh_mm), radar/snow_est.json + latest/snow_metar.json
    (neve), satellite/manifest.json (IR + Geo Colour RGB da satellite-cache);
  - province_italiane.geojson: 107 feature con SIGLA e geometria.
"""
import io
import json
import os

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LATEST = os.path.join(ROOT, "data", "latest")
SIMPLE_HTML = os.path.join(ROOT, "simple", "index.html")

PROVINCES = os.path.join(LATEST, "meteorisk-provinces.json")
WEEKLY = os.path.join(LATEST, "weekly.json")
HOURLY = os.path.join(LATEST, "simple_hourly.json")
EXTENDED = os.path.join(LATEST, "hourly_extended.json")
HYDRO = os.path.join(ROOT, "data", "hydro", "criticality.json")
RADAR = os.path.join(ROOT, "data", "radar", "latest.json")
RADAR_STRUCTURES = os.path.join(ROOT, "data", "radar", "convective_structures.json")
RADAR_TRACKS = os.path.join(ROOT, "data", "radar", "storm_tracks.json")
NOWCAST = os.path.join(ROOT, "data", "radar", "nowcast.json")
RAIN_INTENSE = os.path.join(ROOT, "data", "radar", "rain_intense.json")
SNOW_EST = os.path.join(ROOT, "data", "radar", "snow_est.json")
SNOW_METAR = os.path.join(LATEST, "snow_metar.json")
SATELLITE_MANIFEST = os.path.join(ROOT, "satellite", "manifest.json")
STATIONS = os.path.join(ROOT, "data", "stations", "latest.json")
STATIONS_INDEX = os.path.join(ROOT, "data", "stations", "index.json")
DAILY_SUMMARY = os.path.join(ROOT, "data", "stations", "daily_summary.json")
GEO = os.path.join(ROOT, "data", "geography", "province_italiane.geojson")

DAY_FIELDS = (
    "day", "temp_max", "temp_min", "precip_sum", "prob_max", "wind_max",
    "weathercode", "humidity", "pressure", "precip_hourly", "showers", "gusts",
    "wind_avg", "wind100_max", "cape_max", "freezing_max", "rain_intensity_max",
    "thunder_hours", "hail_hours", "snow_hours",
)


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_simple_html_exists_and_loads_the_expected_files():
    with io.open(SIMPLE_HTML, encoding="utf-8") as fh:
        html = fh.read()
    for name in ("meteorisk-provinces.json", "province_italiane.geojson",
                 "weekly.json", "simple_hourly.json", "criticality.json",
                 "radar/latest.json", "radar/history/index.json",
                 "radar/convective_structures.json", "radar/storm_tracks.json",
                 "radar/nowcast.json", "radar/rain_intense.json", "radar/snow_est.json",
                 "latest/snow_metar.json", "satellite/manifest.json",
                 "stations/index.json", "stations/latest.json",
                 "data/stations/daily_summary.json"):
        assert name in html, "simple/index.html non referenzia %s" % name
    assert "daily_series.json" not in html, "la Simple non deve più chiedere il blob daily_series (16 MB)"


def test_required_provinces_contract():
    data = _load(PROVINCES)
    provs = data["provinces"]
    assert len(provs) == 107
    sigle = set()
    for p in provs:
        assert p["sigla"] and p["prov"] and p["region"]
        assert "selected_point" in p and p["selected_point"]
        assert isinstance(p["selected_point"]["id"], int)
        assert len(p["days"]) == 3
        for day in p["days"]:
            for field in DAY_FIELDS:
                assert field in day, "%s senza %s" % (p["sigla"], field)
            for field in ("temp_max", "temp_min", "precip_sum", "wind_max", "gusts"):
                assert day[field] is None or isinstance(day[field], (int, float))
            for field in ("thunder_hours", "hail_hours", "snow_hours"):
                assert day[field] is None or isinstance(day[field], (int, float))
        sigle.add(p["sigla"])
    assert len(sigle) == 107


def test_required_geojson_contract():
    geo = _load(GEO)
    assert geo["type"] == "FeatureCollection"
    feats = geo["features"]
    assert len(feats) == 107
    for f in feats:
        props = f["properties"]
        assert props.get("SIGLA"), "feature senza SIGLA"
        assert f["geometry"]["type"] in ("Polygon", "MultiPolygon")


@pytest.mark.skipif(not os.path.exists(WEEKLY), reason="weekly.json assente")
def test_weekly_contract():
    w = _load(WEEKLY)
    assert w["version"] == "meteorisk.weekly/1"
    assert w["forecast_days"] == 7
    assert len(w["days"]) == 7
    assert len(w["provinces"]) == 107
    if "point_rule" not in w:
        pytest.skip("weekly.json in formato precedente (in attesa di rigenerazione dal workflow)")
    assert w["source"] == "best_match"
    assert "selected_point.id" in w["point_rule"]
    assert len(w.get("point_ids") or {}) == 107
    assert "et0" in (w.get("unavailable_fields") or {})
    expected = ("tmax", "tmin", "prcp", "pprob", "wind", "code")
    for sigla, recs in w["provinces"]:
        assert isinstance(sigla, str) and len(sigla) <= 3
        assert len(recs) == 7
        for d, r in enumerate(recs):
            for k in expected:
                assert k in r, "%s: manca %s" % (sigla, k)
            assert "et0" not in r, "%s: et0 non e' nel dataset a punti" % sigla
            if d < 3:
                assert "gust" in r, "%s giorno %d: manca gust" % (sigla, d)
            else:
                assert "gust" not in r, "%s giorno %d: gust assente nell'estensione" % (sigla, d)


@pytest.mark.skipif(not os.path.exists(HOURLY), reason="simple_hourly.json non pubblicato")
def test_simple_hourly_contract():
    h = _load(HOURLY)
    assert h["schema"] == "simple-hourly/1"
    assert h["fields"] == ["t", "p", "pp", "w", "c"]
    # 168 ore (7 giorni) SOLO con l'estensione pubblicata; altrimenti 72 ore
    # reali (nessuna cucitura inventata dal builder).
    extended = os.path.exists(EXTENDED)
    assert len(h["hours"]) == (168 if extended else 72)
    assert h["hours"][0].endswith("T00:00")
    assert len(h["provinces"]) == 107
    for sigla, entry in h["provinces"].items():
        assert isinstance(entry["id"], int)
        assert len(entry["h"]) == len(h["hours"])
        if extended and len(h["hours"]) == 168:
            assert h["hours"][71].endswith("T23:00")
            assert h["hours"][72].endswith("T00:00")
        for row in entry["h"]:
            assert len(row) == 5
            assert row[2] is None or isinstance(row[2], int)
            assert row[4] is None or isinstance(row[4], int)


@pytest.mark.skipif(not os.path.exists(HYDRO), reason="criticality.json assente")
def test_hydro_contract():
    h = _load(HYDRO)
    assert h["schema"].startswith("meteorisk.hydro.criticality/")
    assert h["licence"] and h["attribution"] and h["disclaimer"]
    assert len(h["zones"]) == 187
    codes = set(h["levels_legend"]["codes"])
    assert codes == {"none", "yellow", "orange", "red"}
    for z in h["zones"]:
        assert z["name"] and "polygons" in z
        assert z["dpc_map_class"] in codes | {"unknown"}
        assert isinstance(z["polygons"], list)
        for poly in z["polygons"]:
            for ring in poly:
                assert len(ring) >= 6 and len(ring) % 2 == 0
    assert len(h["days"]) >= 1
    assert h["days"][0]["levels_by_zone"]


@pytest.mark.skipif(not os.path.exists(RADAR), reason="radar/latest.json assente")
def test_radar_contract():
    r = _load(RADAR)
    for key in ("status", "radar_timestamp", "data_latency_minutes", "cells_count"):
        assert key in r
    if r.get("radar_timestamp"):
        assert r["radar_timestamp"].endswith("Z")


@pytest.mark.skipif(not os.path.exists(STATIONS), reason="stations/latest.json assente")
def test_stations_contract_for_simple_variables():
    s = _load(STATIONS)
    assert len(s["stations"]) > 0
    # I campi usati dalla Simple esistono (almeno come chiave) e sono numerici
    # o null. Se un campo non ci fosse affatto, la pagina mostrerebbe 0 stazioni.
    fields = ("temperature_2m", "rain_3h_mm", "wind_mean_1h_ms",
              "gust_max_1h_ms", "wind_speed_10m", "wind_gust_10m")
    present = {f: 0 for f in fields}
    for st in s["stations"]:
        for f in fields:
            v = st.get(f)
            if isinstance(v, (int, float)):
                present[f] += 1
    for f in ("temperature_2m", "wind_speed_10m"):
        assert present[f] > 0, "nessuna stazione con %s" % f
    # Almeno una delle variabili "derivate" deve avere copertura, altrimenti
    # le opzioni Pioggia 3h / Vento / Raffica sarebbero sempre vuote.
    assert any(present[f] > 0 for f in ("rain_3h_mm", "wind_mean_1h_ms", "gust_max_1h_ms"))


@pytest.mark.skipif(not os.path.exists(STATIONS_INDEX), reason="stations/index.json assente")
def test_stations_index_contract_simple_primary_source():
    """Simple 2.1 Fase 2A: index.json e' la fonte primaria (senza serie orarie,
    valori identici a latest.json per gli stessi id)."""
    idx = _load(STATIONS_INDEX)
    assert idx["schema"] == "stations-index/1"
    fields = idx["station_fields"]
    assert isinstance(fields, list) and len(fields) == 65
    for need in ("id", "lat", "lon", "name", "network", "obs_time", "temperature_2m",
                 "relative_humidity_2m", "rain_1h_mm", "rain_3h_mm", "wind_mean_1h_ms",
                 "wind_mean_3h_ms", "gust_max_1h_ms", "gust_max_3h_ms"):
        assert need in fields, "index.json senza campo %s" % need
    assert idx["count"] == len(idx["stations"]) and idx["count"] > 1000
    assert all(isinstance(row, list) and len(row) == len(fields) for row in idx["stations"][:500])
    if os.path.exists(STATIONS):
        latest = _load(STATIONS)
        assert idx["count"] == len(latest["stations"])
        raw_ratio = os.path.getsize(STATIONS_INDEX) / max(1, os.path.getsize(STATIONS))
        assert raw_ratio < 0.5, "index.json troppo pesante vs latest.json: %.3f" % raw_ratio


@pytest.mark.skipif(not (os.path.exists(RADAR_STRUCTURES) and os.path.exists(RADAR_TRACKS)),
                    reason="overlay celle/tracce non pubblicato")
def test_radar_cells_overlay_contract():
    cs = _load(RADAR_STRUCTURES)
    st = _load(RADAR_TRACKS)
    assert isinstance(cs.get("structures"), list)
    assert cs["summary"]["structures"] == len(cs["structures"])
    for s in cs["structures"]:
        pos = s.get("position")
        assert isinstance(pos, list) and len(pos) == 2
        assert isinstance(s.get("soi"), (int, float))
        assert "intensity" in s and "motion" in s
    tracks = st.get("tracks") or []
    assert isinstance(tracks, list)
    ids = {t.get("track_id") for t in tracks}
    for s in cs["structures"]:
        # la traccia puo' mancare (struttura senza track corrispondente): si
        # verifica solo che l'id, se presente nei track, abbia punti validi.
        if s.get("track_id") in ids:
            t = next(x for x in tracks if x.get("track_id") == s["track_id"])
            assert isinstance(t.get("points"), list)


@pytest.mark.skipif(not os.path.exists(DAILY_SUMMARY), reason="daily_summary.json non pubblicato")
def test_daily_summary_contract_lightweight():
    s = _load(DAILY_SUMMARY)
    assert s["schema"] == "stations-daily-summary/1"
    assert s["generated_at"] and s["day"]
    assert s["fields"] == ["temp_max_day_c", "temp_min_day_c", "temp_max_day_hour",
                           "temp_min_day_hour", "temp_day_coverage_frac", "temp_day_partial"]
    stations = s["stations"]
    assert isinstance(stations, dict) and s["count"] == len(stations)
    for sid, row in stations.items():
        assert isinstance(sid, str) and sid
        assert isinstance(row, list) and len(row) == 6
        assert row[0] is not None or row[1] is not None
        assert row[5] in (None, 0, 1)
    raw = os.path.getsize(DAILY_SUMMARY)
    assert raw <= 300 * 1024, "daily_summary.json %d byte: troppo pesante per la Simple" % raw


@pytest.mark.skipif(not os.path.exists(NOWCAST), reason="nowcast.json assente")
def test_live_nowcast_contract_phase2b():
    """Simple 2.1 Fase 2B: lead ufficiali +15/+30/+60, orizzonte di prodotto
    +60 min (1.3.2.40), limiti dichiarati; il client usa lead_min, valid_time,
    image, official, stats.max_mmh e stats.area_by_threshold_km2['0.5']."""
    n = _load(NOWCAST)
    assert n["schema"] == "meteorisk.nowcast_field/1"
    if n.get("available") is not True:
        assert n.get("null_reason")
        return
    assert n["source_slot"].endswith("Z") and n["lead_origin"] == "source_slot"
    assert n["truncation"]["max_lead_min"] == 60 and isinstance(n["limits"], str) and "Trasporto puro" in n["limits"]
    assert n["official_leads"] == [15, 30, 60]
    by_lead = {l["lead_min"]: l for l in n["leads"]}
    for lead in (15, 30, 60):
        assert lead in by_lead, "lead ufficiale +%d mancante" % lead
        f = by_lead[lead]
        assert f["official"] is True and f["image"].endswith(".webp")
        assert f["valid_time"].endswith("Z") and isinstance(f["stats"]["max_mmh"], (int, float))
        assert isinstance(f["stats"]["area_by_threshold_km2"]["0.5"], (int, float))


@pytest.mark.skipif(not os.path.exists(RAIN_INTENSE), reason="rain_intense.json assente")
def test_live_rain_intense_contract_phase2b():
    d = _load(RAIN_INTENSE)
    assert d["schema"] == "meteorisk.rain_intense/1"
    assert isinstance(d["available"], bool) and isinstance(d["events"], list)
    assert d["threshold_mmh"] > 0 and isinstance(d["disclaimer"], str) and "NON osservazione" in d["disclaimer"]
    if d["available"]:
        assert len(d["events"]) == d["count"]
        for e in d["events"]:
            assert len(e["centroid"]) == 2 and isinstance(e["max_mmh"], (int, float))
    else:
        assert d["null_reason"]


@pytest.mark.skipif(not os.path.exists(RADAR_STRUCTURES), reason="convective_structures.json assente")
def test_live_hail_mesh_contract_phase2b():
    d = _load(RADAR_STRUCTURES)
    assert isinstance(d["structures"], list)
    for s in d["structures"]:
        h = s.get("hail") or {}
        assert "mesh_mm" in h, "struttura senza hail.mesh_mm"
        m = h["mesh_mm"]
        assert isinstance(m, dict) and ("value" in m and "null_reason" in m)
        assert m["value"] is None or isinstance(m["value"], (int, float))


@pytest.mark.skipif(not (os.path.exists(SNOW_EST) and os.path.exists(SNOW_METAR)),
                    reason="snow_est/snow_metar assenti")
def test_live_snow_contract_phase2b():
    e = _load(SNOW_EST)
    m = _load(SNOW_METAR)
    assert e["schema"] == "meteorisk.snow_estimate/1" and isinstance(e["available"], bool)
    for k in ("snow_pixels", "mixed_pixels", "precip_pixels", "snow_area_km2",
              "mixed_area_km2", "snow_pct_of_precip"):
        assert k in e["counts"], "snow_est.counts senza %s" % k
    assert m["schema"] == "meteorisk.snow_metar/1"
    for k in ("stations_total", "stations_fresh", "stations_snow", "max_age_min", "stations"):
        assert k in m, "snow_metar senza %s" % k
    assert isinstance(m["stations"], list) and m["stations_snow"] >= 0


@pytest.mark.skipif(not os.path.exists(SATELLITE_MANIFEST),
                    reason="satellite/manifest.json vive sul branch satellite-cache: skip dichiarato")
def test_live_satellite_manifest_contract_phase2b():
    m = _load(SATELLITE_MANIFEST)
    for src in ("eumetsat_italy", "eumetsat_geocolour_italy"):
        slots = m["sources"].get(src) or []
        assert slots, "manifest senza slot per %s" % src
        assert slots[-1].endswith("Z") and len(slots[-1]) == 20
        f = os.path.join(ROOT, "satellite", src, slots[-1] + ".webp")
        assert os.path.exists(f), "file satellite mancante: %s" % f
        raw = open(f, "rb").read()
        assert raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
        assert len(raw) <= 200 * 1024, "%s troppo pesante: %d B" % (f, len(raw))


@pytest.mark.skipif(not (os.path.exists(WEEKLY) and os.path.exists(PROVINCES)),
                    reason="weekly/provinces assenti")
def test_temperature_metric_coherent_with_weekly():
    """Fase 1 Simple (B2): temp_max/temp_min delle province = max/min della
    stessa serie oraria di weekly.json (1 decimale), giorni 0..2. Prima si
    leggeva temperature_2m_max/min del daily Open-Meteo: mismatch misurati."""
    provs = _load(PROVINCES)["provinces"]
    weekly = dict(_load(WEEKLY)["provinces"])
    mismatches_max = mismatches_min = 0
    for p in provs:
        recs = weekly[p["sigla"]]
        for d in range(3):
            day = p["days"][d]
            w = recs[d]
            if day["temp_max"] != w.get("tmax"):
                mismatches_max += 1
            if day["temp_min"] != w.get("tmin"):
                mismatches_min += 1
    assert (mismatches_max, mismatches_min) == (0, 0), \
        "temperature disallineate da weekly: tmax=%d tmin=%d su %d" % (
            mismatches_max, mismatches_min, len(provs) * 3)


# ---------------------------------------------------------------------------
# Simple 2.1 Fase 3: asset locali (Leaflet vendor, SW/offline), rischi
# semplificati (soglie e campi gia' nel contratto provinces), permalink.
# ---------------------------------------------------------------------------
def test_simple_phase3_assets_and_risks_contract():
    """Fase 3: nessun CDN esterno (Leaflet in simple/vendor), Service Worker
    dedicato con cache allineata, offline.html, licenza Leaflet, e i campi
    usati dalla mappa dei rischi sono gli stessi del contratto provinces."""
    simple_dir = os.path.join(ROOT, "simple")
    html = io.open(SIMPLE_HTML, encoding="utf-8").read()
    for rel in ("sw.js", "offline.html", "vendor/leaflet/leaflet.js",
                "vendor/leaflet/leaflet.css", "vendor/leaflet/LICENSE"):
        p = os.path.join(simple_dir, rel.replace("/", os.sep))
        assert os.path.exists(p) and os.path.getsize(p) > 0, "asset Fase 3 mancante: " + rel
        raw = open(p, "rb").read()
        assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw, "EOL/BOM in " + rel
    assert "unpkg.com" not in html and "cdn.jsdelivr.net" not in html
    assert '<script src="vendor/leaflet/leaflet.js">' in html
    assert '<link rel="stylesheet" href="vendor/leaflet/leaflet.css">' in html
    sw = io.open(os.path.join(simple_dir, "sw.js"), encoding="utf-8").read()
    import re
    mh = re.search(r'SIMPLE_SW_CACHE = "([^"]+)"', html)
    ms = re.search(r"var CACHE_NAME = '([^']+)'", sw)
    assert mh and ms and mh.group(1) == ms.group(1)
    assert "mri-simple-" in sw
    # la mappa dei rischi legge solo campi daily gia' garantiti dal contratto
    # provinces (precip_sum, gusts, wind_max, thunder_hours, snow_hours,
    # temp_max, temp_min): il test non richiede file aggiuntivi.
    provs = _load(PROVINCES)["provinces"]
    assert len(provs) == 107
    for p in provs[:10]:
        for day in p["days"]:
            assert "precip_sum" in day and "gusts" in day and "wind_max" in day
            assert "thunder_hours" in day and "snow_hours" in day
            assert "temp_max" in day and "temp_min" in day
    assert 'value="risks"' in html and 'id="risk-day-select"' in html
    assert 'id="simple-intro"' in html and 'mri.simpleIntro.v1' in html
    assert 'id="simple-intro-reopen"' in html
