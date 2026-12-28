# -*- coding: utf-8 -*-
"""Punti offshore italiani per il bollettino mare (Open-Meteo Marine API).

64 punti in mare aperto, 12 zone mare, 5-6 punti per zona. Le coordinate sono
state VALIDATE il 2026-12-28 contro `marine-api.open-meteo.com/v1/marine` con
`cell_selection=sea`, 11 variabili orarie e 7 giorni: 64/64 punti con
10.752/10.752 valori non nulli per ogni variabile, cella di griglia restituita
a offset medio 3,46 km (max 9,64 km, La Spezia offshore).

Regole:
  * coordinate in mare (non citta' costiere, non spiagge): il nome e' un
    riferimento geografico offshore ("La Spezia offshore"), non "mare davanti
    alla spiaggia X";
  * `cell_selection=sea` SEMPRE (con `nearest` 7 citta' costiere su 8 davano
    tutti null);
  * l'offset fra punto richiesto e cella del modello (~0,083 gradi, ~8 km) e'
    calcolato dal fetcher e pubblicato in `marine.json` (`grid_lat`, `grid_lon`,
    `offset_km`).

Se si modifica un punto, RI-VALIDARLO con una chiamata batch reale e verificare
che `scripts/tests/test_marine_builder.py` (numero punti, zone, copertura)
resti verde.
"""

# (id, nome, zona)
ZONES = [
    ("ligure", "Mar Ligure"),
    ("tirreno_nord", "Tirreno settentrionale"),
    ("tirreno_centro", "Tirreno centrale"),
    ("tirreno_sud", "Tirreno meridionale"),
    ("adriatico_nord", "Adriatico settentrionale"),
    ("adriatico_centro", "Adriatico centrale"),
    ("adriatico_sud", "Adriatico meridionale"),
    ("ionio", "Mar Ionio"),
    ("sardegna_ovest", "Sardegna ovest"),
    ("sardegna_est", "Sardegna est e sud"),
    ("sicilia_nord", "Sicilia nord"),
    ("sicilia_sud", "Sicilia sud e Canale di Sicilia"),
]

ZONE_NAMES = dict(ZONES)

# (nome, zona, lat, lon) - ordine = id punto (0..63)
_RAW_POINTS = [
    # --- Mar Ligure (6) ---
    ("Sanremo offshore", "ligure", 43.72, 7.98),
    ("Savona offshore", "ligure", 44.20, 8.58),
    ("Genova offshore", "ligure", 44.30, 8.85),
    ("Chiavari offshore", "ligure", 44.20, 9.40),
    ("La Spezia offshore", "ligure", 44.00, 9.95),
    ("Capraia nord", "ligure", 43.12, 9.72),
    # --- Tirreno settentrionale (5) ---
    ("Livorno offshore", "tirreno_nord", 43.35, 10.10),
    ("Piombino offshore", "tirreno_nord", 42.90, 10.35),
    ("Elba ovest", "tirreno_nord", 42.75, 10.05),
    ("Elba sud", "tirreno_nord", 42.65, 10.35),
    ("Argentario sud", "tirreno_nord", 42.32, 11.05),
    # --- Tirreno centrale (5) ---
    ("Civitavecchia offshore", "tirreno_centro", 41.95, 11.65),
    ("Fiumicino offshore", "tirreno_centro", 41.68, 12.10),
    ("Anzio offshore", "tirreno_centro", 41.35, 12.55),
    ("Gaeta offshore", "tirreno_centro", 41.08, 13.45),
    ("Ponza ovest", "tirreno_centro", 40.88, 12.72),
    # --- Tirreno meridionale (6) ---
    ("Napoli offshore", "tirreno_sud", 40.65, 14.05),
    ("Ischia sud", "tirreno_sud", 40.62, 13.85),
    ("Capri offshore", "tirreno_sud", 40.48, 14.20),
    ("Salerno offshore", "tirreno_sud", 40.52, 14.72),
    ("Palinuro offshore", "tirreno_sud", 39.98, 15.15),
    ("Stromboli nord", "tirreno_sud", 38.95, 15.25),
    # --- Adriatico settentrionale (6) ---
    ("Venezia offshore", "adriatico_nord", 45.25, 12.60),
    ("Chioggia offshore", "adriatico_nord", 45.05, 12.60),
    ("Ravenna offshore", "adriatico_nord", 44.35, 12.50),
    ("Rimini offshore", "adriatico_nord", 44.10, 12.75),
    ("Pesaro offshore", "adriatico_nord", 43.95, 13.05),
    ("Trieste offshore", "adriatico_nord", 45.62, 13.55),
    # --- Adriatico centrale (5) ---
    ("Ancona offshore", "adriatico_centro", 43.65, 13.90),
    ("San Benedetto offshore", "adriatico_centro", 42.92, 14.05),
    ("Pescara offshore", "adriatico_centro", 42.44, 14.40),
    ("Ortona offshore", "adriatico_centro", 42.32, 14.60),
    ("Gargano nord", "adriatico_centro", 42.05, 15.85),
    # --- Adriatico meridionale (5) ---
    ("Manfredonia offshore", "adriatico_sud", 41.60, 16.15),
    ("Bari offshore", "adriatico_sud", 41.15, 17.30),
    ("Monopoli offshore", "adriatico_sud", 40.92, 17.50),
    ("Brindisi offshore", "adriatico_sud", 40.62, 18.15),
    ("Otranto offshore", "adriatico_sud", 40.08, 18.75),
    # --- Mar Ionio (6) ---
    ("Gallipoli offshore", "ionio", 39.95, 17.90),
    ("Taranto offshore", "ionio", 40.30, 17.30),
    ("Punta Alice offshore", "ionio", 39.38, 17.35),
    ("Crotone offshore", "ionio", 39.00, 17.25),
    ("Roccella Ionica offshore", "ionio", 38.28, 16.65),
    ("Reggio Calabria offshore", "ionio", 37.85, 16.20),
    # --- Sardegna ovest (5) ---
    ("Asinara ovest", "sardegna_ovest", 41.08, 8.05),
    ("Alghero ovest", "sardegna_ovest", 40.50, 8.05),
    ("Bosa offshore", "sardegna_ovest", 40.28, 8.25),
    ("Oristano ovest", "sardegna_ovest", 39.85, 8.20),
    ("Iglesiente offshore", "sardegna_ovest", 39.15, 8.15),
    # --- Sardegna est e sud (5) ---
    ("Olbia est", "sardegna_est", 40.95, 9.95),
    ("Golfo di Orosei", "sardegna_est", 40.22, 9.95),
    ("Arbatax offshore", "sardegna_est", 39.90, 9.95),
    ("Villasimius offshore", "sardegna_est", 39.08, 9.72),
    ("Cagliari sud", "sardegna_est", 38.90, 9.30),
    # --- Sicilia nord (5) ---
    ("Palermo offshore", "sicilia_nord", 38.25, 13.60),
    ("Cefalu offshore", "sicilia_nord", 38.15, 14.05),
    ("Capo d'Orlando offshore", "sicilia_nord", 38.28, 15.25),
    ("Isole Eolie nord", "sicilia_nord", 38.55, 14.95),
    ("Ustica nord", "sicilia_nord", 38.80, 13.10),
    # --- Sicilia sud e Canale di Sicilia (5) ---
    ("Trapani ovest", "sicilia_sud", 37.95, 12.15),
    ("Mazara offshore", "sicilia_sud", 37.55, 12.35),
    ("Sciacca offshore", "sicilia_sud", 37.38, 13.05),
    ("Gela offshore", "sicilia_sud", 36.92, 14.20),
    ("Pozzallo offshore", "sicilia_sud", 36.65, 15.05),
]

POINTS = [
    {"id": i, "name": name, "zone": zone, "lat": lat, "lon": lon}
    for i, (name, zone, lat, lon) in enumerate(_RAW_POINTS)
]

if len(POINTS) != 64:  # pragma: no cover - guardia di manutenzione
    raise RuntimeError("attesi 64 punti mare, trovati %d" % len(POINTS))
