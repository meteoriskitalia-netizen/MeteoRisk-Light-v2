#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Server-side pre-render of forecast-v2 (.om) frames to WebP.

Reads the engine output layout ``<in>/<domain>/latest.json`` plus the
per-frame ``<VALID>.om`` files, dequantizes each requested variable with the
omfiles reader, remaps rows into Web Mercator vertical spacing, colors every
pixel with the exact client scale (``color_scales.json``, WML v0.2.2) and
writes, for every requested REGION, ``<out>/<region>/<domain>/<var>/<VALID>.webp``
together with a per-variable ``latest.json`` and a per-region ``index.json``
consumable by the client's WebP path.

1.2.4.13 changes:
  * The DARK theme has been REMOVED: only ``light`` is rendered and the
    legacy ``<var>/dark/`` subtrees are pruned from the published tree.
  * The isolines (with the VALUE written on the image) and the WIND ARROWS
    are baked into the WebP: they are drawn on a separate, supersampled RGBA
    layer and alpha-composited over the base raster, which is NEVER
    resampled (the pixels where the overlay is transparent stay
    byte-identical to the base raster).

Solid phase inside the precipitation maps (1.2.4.32)
---------------------------------------------------
``precipitation`` and ``precipitation_6h`` also read ``snow_fraction`` /
``snow_fraction_6h`` from the SAME frame (``SNOW_HATCH_SOURCE``) and bake a
hatch into the WebP: a single dashed family for 50-80% of the precipitation
falling as snow, a cross (dashed + continuous diagonals) above 80%. The hatch
is drawn on the raster and UNDER the isolines/arrows, so the phase is read on
the precipitation map itself, not on a second map to compare by eye. Every
other variable is untouched: with no snow source in the frame the variable is
rendered exactly as before (one warning per (domain, variable), not per
frame). The thresholds are a PRODUCT choice, not a model field: the engine
publishes the fraction, not a phase class.

Regions
-------
The raster fast-path only ships two overlapping areas (``italia`` and
``europa``), NOT the whole globe. For each (region, domain) pair the rendered
extent is the intersection of the domain coverage ``bbox`` (engine-written,
manifest key ``bbox``) with the region bbox; pairs that do not intersect are
skipped. The raw frame array is cropped to that intersection on the domain grid
and only THEN resampled to Mercator, so each WebP spans exactly its own
``imageOverlay`` bounds.

Atlantic extent (1.2.4.52)
--------------------------
``europa`` used to stop at 25 W: the Labrador (60 W), southern Greenland and the
Azores were outside the image even though every global model has them (the
product reference is Meteociel, which reaches the Labrador). The region is now
``30..75 N / 70 W..45 E``. It is a MAXIMUM, not a crop: ``region_crop``
intersects it with the DOMAIN coverage, so the three regional domains
(``dwd_icon_eu``, ``dwd_icon_d2``, ``ncep_gfs013``) keep exactly the crop they
had -- the renderer never invents a pixel where the model has no data.
Cost, measured on real frames (``ecmwf_ifs025`` 2026-10-26T00Z and ``dwd_icon``
2026-10-26T12Z, whole frame, serial): the automatic factor would have produced
1841x1356 px on the 0,125-degree global domain (dwd_icon), i.e. +100% pixels vs
today's 1121x1111, so ``REGION_MAX_OUT_W`` caps the WIDTH for GLOBAL domains.
The rows are untouched by the cap: they stay derived in Mercator
(``mercator_out_rows``), so the image aspect still equals the bounds box and the
client stretches nothing.

Output shape: one integer upsampling factor ``ceil(512 / shorter side)`` on BOTH
axes, i.e. ``(nx-1)*scale+1`` by ``(ny-1)*scale+1`` -- except ``europa``, whose
height is DERIVED from the Mercator span of its own crop (``REGION_PIXEL_ASPECT``
with ``mercator_out_rows``). The plain integer factor made the SAME region come
out at 1.8407 (ecmwf_ifs025) or 1.9632 (dwd_icon_eu); since ``imageOverlay``
always fills the Mercator box (1.0088 and 1.2675) the CONTENT was stretched
vertically by 1.83x and 1.55x. The 1.6:1 constant added on 2026-10-26 (commit
87c6c075, not in a release yet) only brought that to 1.59x and 1.26x, because a
single constant cannot fit two crops whose true aspect differs by 26%. The
derived value makes it 1.000 on both by construction.
``italia``, ``north`` and ``domain`` are not in the table and keep the historical
bytes.

Anomalies against the 1991-2020 climatology
-------------------------------------------
Three DERIVED variables are published next to the raw fields:
``temperature_850hPa_anomaly``, ``geopotential_height_500hPa_anomaly`` and
``pressure_msl_anomaly``. They are ``field - normals(month)`` computed on the
SOURCE grid, before any crop/resample, from ``data/climate/normals_1991_2020.json``
(bilinear on the 5-degree grid, ``None`` outside it -> transparent pixels: a
colour there would be invented). They exist only for ``europa`` and ``north``
and carry no isolines. The normals file is read and validated ONCE per domain;
if it is missing or malformed the anomalies are skipped with a clear log and the
rest of the frame renders exactly as before.

Temperature is at 850 hPa, not 2 m, on purpose: the NCEP climatology carries its
own orography (770 m at 45N/10E against ~40 m of the model), which at 2 m turns
into a fake anomaly over every plain. At 850 hPa the level is above the terrain
and the orography does not enter. Measured on the file: 0.1 C at 850 hPa vs
1.9 C at 2 m (January, 45N/10E); in 22-111 cells per month the two fields differ
by more than +10 K (Greenland, relief), which is exactly the defect the 2 m
anomaly would inherit.

Palette fingerprint PER VARIABLE
--------------------------------
``palette_sha256`` (whole file) stays, for information. The incremental path now
compares ``palette_var_sha256`` -- the digest of the ONE scale that paints the
variable (``scale_sha256``) -- so changing a single scale re-renders only the
variables that use it instead of everything. Manifests written before this field
existed carry only the file digest and are compared the historical way.

Design notes (empirically confirmed against the live engine output):
  * ``OmFileReader.read_array`` returns values already in real units
    (precip mm, temperaure degC, cloud %) -- no manual scale/offset.
  * Frame arrays are 2D ``(ny, nx)`` float32 with row 0 = south (ascending
    latitude); scalar children carry ``crs_wkt``/``coordinates``/times.
  * The grid used for reprojection comes from the manifest ``grid`` block
    (already the domain's cropped ``out_grid``), NOT from the source ``crs_wkt``.
  * Color lookup is the DISCRETE "breakpoint" step used by the WML worker:
    ``colors[max(0, last_index_with_breakpoint <= value)]`` with raster alpha
    scaled to 0..255 and NaN forced transparent.

This script is standalone: the RENDER path only needs ``numpy``, ``omfiles`` and
``Pillow``. The heavy deps are captured lazily at import time (the ImportError is
stored, not raised) so the ``--index-only`` mode (pure JSON/filesystem) works even
in a bare Python env; the render path re-FATALS them on first use via
``_require_render_deps()`` with the same messages as before.

Label font per region (1.2.4.26)
--------------------------------
``LABEL_FONT_PX`` (12 px) remains the historical size and the size still used
by every region that is already legible at the client's scale. The NORTH strip
is not: it is 2879x521 px (ncep_gfs025, 0.25 deg, upsampling x2), while the
client map pane is 560 px tall (``#leaflet-map`` CSS). With Leaflet
``fitBounds`` the displayed scale is ``min(panel_w / out_w, panel_h / out_h)``;
for the strip the width binds (521 * (1008/2879) = 182 px < 560), so the scale
is ``panel_w / out_w``. The measured desktop pane width is 1008-1382 px
(fit factor 0.35-0.48 of the strip width); 0.35 is the WORST case and is the
one used here. The Pillow default font has 9 px-high digits at 12 px
(``getbbox("0123456789")`` -> height 9); the readability target is 7 px on
screen, i.e. ``7 / 0.35 = 20`` px in the image, i.e.
``12 * 20 / 9 = 26.7`` -> ~26 px (the value quoted by the study).  The size is
NOT hard-coded: ``label_font_px`` inverts the metrics measured on THIS host
(Pillow 12.3 gives 18 px digits at 26 px, ratio 0.69, not 0.75, and 20 px only
at 29 px), so the empirical search lands on 29 px: with the same formula the
result is the SMALLEST size that actually reaches 7.0 px on screen.  The
hypothesis is a pane without padding that fits the image by its width (the
vertical fit is not binding for the 2879x521 strip).  ``--label-font-px``
forces one global size (0 = per-region auto); ``--label-font-px 12``
reproduces the historical bytes.  Labels are kept inside the image (and inside
the disc when enabled); the bound is enforced only when the font is enlarged,
so the 12-px regions keep their historical output byte-for-byte.

Polar disc for ``north`` (1.2.4.26, published since 1.2.4.30)
-------------------------------------------------------------
``--north-projection disc`` renders the north region with a north-polar
stereographic projection (edge at 20 N, circular alpha mask) instead of the
Mercator strip. The DEFAULT stays ``strip``, so a render without the flag is
byte-identical to the historical one; the five ``forecast-maps-*.yml``
workflows pass the flag explicitly. The client (>= 1.2.4.27,
``fmPolarPaintProjectedDisc``) draws the published square inside the clipped
20 N circle without sampling a single pixel. The disc is sampled from the real
domain data up to 90 N (the engine bbox reaches 90 N even though the Mercator
strip stops at 85.0511 N), is ``--north-disc-size`` px wide (default 1000) and
keeps Greenwich at the BOTTOM (same orientation as the client's polar canvas).

The manifests carry ``"projection": "stereographic"`` as a STRING -- that is
what ``fmRegionProjection`` reads; anything that is not a string is normalised
to ``mercator`` and the client would reproject the already projected disc
(measured: 4.23% agreement instead of 99.96%). The full geometry (centre,
standard parallel, formula, orientation) lives in a separate
``projection_meta`` object. With ``--north-projection strip`` neither key is
written, i.e. the historical manifests are unchanged.

Label font on the disc (1.2.4.45). The disc is NOT fitted like the Mercator
strip: ``fmPolarPaintProjectedDisc`` paints the square with side
``2*0.48*min(w, h)*N/(N-1)``, i.e. 0,53814 px of screen per image px with the
measured 754x560 pane and N=1000. The old model (0,56) produced 18 px of font =
13 px of ink = 6,99 px on screen, which is why the values on the polar map were
the least readable ones. ``DISC_MIN_SCREEN_DIGIT_PX`` = 10,5 px and the search
lands on 29 px of font (20 px of ink, 10,76 px on screen). Only the disc takes
this branch: ``--north-projection strip`` and every other region keep the
historical sizes, and their output stays byte-identical.

Style of the COMPOSITE on the disc (1.2.4.49). The composite
(``__pressure_geopot``) on the polar disc is the one chart the user compared
with Meteociel: there the labels were 20 px of ink = 2,0% of the diameter (the
reference is 1,42-1,55%), the isobars were WHITE on a palette that goes from
black to (255,255,134), and the labels inverted to white ink over the dark
bands -- i.e. two light families (isobars and coastlines) plus white numbers.
``COMPOSITE_DISC_STYLE`` therefore applies, ONLY to ``polar=True``: black
isobars (17,17,17) 1,2 px over a white casing 2,5 px at alpha 150, a NON
adaptive black label (17,17,17) with a 2,5 px white halo drawn as a real stroke,
a gap erased under each label so the value is never crossed by the lines, and
``composite_disc_font_px`` = 20 px (14 px of ink = 1,40% of a 1000 px disc, 8,6
px of ink at the 614 px diameter the product measures on screen). The strip
composite (``italia``/``europa``/``domain``) keeps the historical white isobars
and the adaptive ink, so those files stay byte-identical.

Incremental render
------------------
``--existing-list <file>`` skips the (frame, variable) units that are ALREADY
published on the branch. It is a list of published paths, one per line, relative
to the branch root
(``data/fm2-rendered/<region>/<domain>/runs/<run_id>/<var>/<VALID>.webp``); only
the trailing six components are significant
(``<region>/<domain>/runs/<run_id>/<var>/<file>``), so the caller may prepend
whatever checkout prefix it uses. The renderer never derives this from the
filesystem: on a CI shard the published WebP live on the branch, NOT in the
artifact.

Five things MUST agree, or the published tree silently loses files:
  * the payload construction excludes the frames already published FOR THAT
    ``run_id`` (the output is run-scoped, so a frame of another run can never
    collide);
  * ``keep`` of ``prune_dir`` is the UNION of the listed names and the names
    written now -- a keep-set built from the delta alone would make the delta the
    whole directory, which is the trap;
  * the per-variable ``latest.json`` is the UNION of the frames already listed
    and the frames just rendered (the client reads ``valid_times`` from it);
  * ``expected_frames`` stays the HORIZON (``len(manifest.valid_times)``), never
    the delta, or ``completion_pct`` in the region index would be invented;
  * every manifest carries ``palette_sha256`` (whole file) and
    ``palette_var_sha256`` (that variable's own scale): when the per-variable
    digest differs from the value found on disk the variable is RE-RENDERED
    instead of skipped, because the published pixels would otherwise keep the
    old colors with nothing saying so. Declared cost: a change to ONE scale now
    costs only the variables that use it; a ``WEBP_VERSION`` change still makes
    ONE cycle cost the full render again.

Without ``--existing-list`` (or with an EMPTY list) nothing changes: every frame
is rendered and the prune keeps exactly what this run wrote. The skip is gated on
PROOF -- the on-disk ``latest.json`` stating the same ``version`` and the same
palette, or an explicit ``--existing-palette-sha`` for a shard without manifests:
a list alone cannot prove which colors the published pixels have, so it buys the
manifest union and the prune protection, not the skip.
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import datetime as _dt
import functools
import hashlib
import json
import lzma
import math
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

# Heavy deps (numpy/PIL/omfiles): capture ImportError at import time WITHOUT
# raising, so `--index-only` (no rendering) imports cleanly in a bare env.
# The render path calls _require_render_deps() and gets the original FATAL.
_IMPORT_ERRORS: dict = {}

try:
    import numpy as np
except Exception as exc:  # pragma: no cover
    np = None
    _IMPORT_ERRORS["numpy"] = exc

try:
    from PIL import Image
except Exception as exc:  # pragma: no cover
    Image = None
    _IMPORT_ERRORS["PIL"] = exc

try:
    from PIL import ImageDraw
except Exception as exc:  # pragma: no cover
    ImageDraw = None
    _IMPORT_ERRORS["PIL"] = exc

try:
    from PIL import ImageFont
except Exception as exc:  # pragma: no cover
    ImageFont = None
    _IMPORT_ERRORS["PIL"] = exc

try:
    from omfiles import OmFileReader
except Exception as exc:  # pragma: no cover
    OmFileReader = None
    _IMPORT_ERRORS["omfiles"] = exc

# Orizzonte del modello condiviso con motore/timeline/check. Modulo leggero
# (solo stdlib): importarlo anche in `--index-only` non tira dentro numpy/PIL.
# La directory dello script va su sys.path anche quando il modulo e' caricato
# via importlib dai test (non come `__main__`).
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from model_horizon import model_horizon_frames


def _require_render_deps() -> None:
    """FATAL (same messages as the old eager import) if a render dep is missing."""
    if not _IMPORT_ERRORS:
        return
    for name, exc in _IMPORT_ERRORS.items():
        if name == "PIL":
            print("FATAL: Pillow (PIL) is required: %s" % exc, file=sys.stderr)
        elif name == "omfiles":
            print("FATAL: omfiles is required: %s" % exc, file=sys.stderr)
        else:
            print("FATAL: %s is required: %s" % (name, exc), file=sys.stderr)
    raise next(iter(_IMPORT_ERRORS.values()))


HERE = os.path.dirname(os.path.abspath(__file__))
COLOR_SCALES_PATH = os.path.join(HERE, "color_scales.json")

WEBP_VERSION = "fm2-webp-2"
MERC_LAT_LIMIT = 85.05112878
UPSAMPLE_TARGET = 512
UPSCALE_MAX_DEFAULT = 8

# Published tree layout, relative to the branch root:
#   data/fm2-rendered/<region>/<domain>/runs/<run_id>/<var>/<VALID>.webp
# The incremental list is parsed from the TAIL of each path (see
# ``existing_key_from_path``), so this constant only documents the shape.
EXISTING_LIST_RUNS_COMPONENT = "runs"
_VALID_STEM_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2})(\d{2})$")

# Rendered regions, keyed by region id. Tuple is (lat_min, lon_min, lat_max,
# lon_max) -- the SAME ordering convention used by the engine (V2_BBOX /
# DOMAIN_BBOX). ``None`` is the "domain" sentinel: the region spans the whole
# engine manifest bbox (the domain's own coverage), NOT a fixed window.
REGIONS = {
    "italia": (36.5, 6.5, 47.2, 18.6),
    # 1.2.4.52 - LA REGIONE EUROPA ARRIVA IN ATLANTICO. Prima fermava a 25W:
    # il Labrador (60W), la Groenlandia meridionale e le Azzorre restavano fuori
    # dall'immagine pur essendo in TUTTI i modelli globali (riferimento di
    # prodotto: le carte Meteociel, che arrivano al Labrador). Ora il bordo ovest
    # e' 70W e il nord sale a 75N.
    # Il bbox e' un limite di MASSIMA: ``region_crop`` lo INTERSECA con la
    # copertura del dominio, quindi i 3 domini regionali NON guadagnano pixel
    # fuori dal modello (dwd_icon_eu resta 34..62N / 15W..40E, dwd_icon_d2
    # 43,18..58,08N / 3,94W..20,34E, ncep_gfs013 34,03..61,91N / 14,88W..39,96E)
    # e i 4 globali arrivano a 70W perche' il loro dato c'e'.
    "europa": (30.0, -70.0, 75.0, 45.0),
    # Vista globale dei modelli tagliati sul Nord (dai 20°N al limite Mercator).
    # L'immagine resta in EPSG:3857, quindi si apre direttamente in Leaflet.
    "north": (20.0, -180.0, 85.05112878, 180.0),
    "domain": None,
}

# The 'domain' sentinel region is rendered only for NON-global domains: a global
# domain's "whole domain" is the globe, which the client already reaches through
# its other regions and which is far too large to publish as a single WebP.
# "Global" is decided by _is_global_bbox, whose thresholds are ALIGNED to the
# client predicate fmIsGlobalDomain (mri-light-1.2.4.11.html:
# lon_span > 300 || lat_span > 120) -- the same classification on both sides.
DOMAIN_REGION = "domain"
DOMAIN_REGION_SKIP_GLOBAL = True
NORTH_REGION = "north"
NORTH_REGION_SKIP_NON_GLOBAL = True

# Pixel aspect of a region's published raster: ``"mercator"`` = square pixels in
# EPSG:3857 with the columns the data grid produced. Regions missing here keep
# the historical rule -- one integer factor on BOTH axes, ``out_w = (nx-1)*scale+1``
# and ``out_h = (ny-1)*scale+1`` -- and therefore stay byte-identical.
#
# Perche' serve: il raster e' GIA' verticalmente in Mercatore (le righe sono
# spaziate in ``log(tan(pi/4+lat/2))``), ma il NUMERO di righe restava quello
# del dato: ``(ny-1)*scale+1`` righe su ``(nx-1)*scale+1`` colonne significa un
# passo di ``dy/scale`` per riga contro ``dx/scale`` per colonna, cioe' un pixel
# ANISOTROPO di ``dmerc/dlat``. Le righe extra non aggiungono dettaglio: sono lo
# stesso dato ripetuto ~1,55 volte, e Leaflet lo stira comunque sulle ``bounds``.
#
# ``europa`` only, MISURATO il 2026-10-26 sui frame reali del branch:
#   * ecmwf_ifs025 2026-10-26T00Z, crop 281x153 a 0,25 gradi, x4 -> 1121x609
#     (rapporto 1,8407);
#   * dwd_icon_eu 2026-10-26T09Z, crop 881x449 a 0,0625 gradi, x2 -> 1761x897
#     (rapporto 1,9632).
# La STESSA regione usciva quindi con due forme diverse a seconda del dominio,
# perche' il rapporto era un effetto collaterale del fattore di upsampling
# (``ceil(512 / lato corto)``) e non una scelta.
#
# Il rapporto giusto NON e' una costante di prodotto: e' quello della scatola
# Mercatore che l'immagine deve riempire, e dipende dal CROP. ``mercator_out_rows``
# lo ricava dal dato, quindi la forma e' dedotta e non scelta:
#   * crop dwd_icon_eu 34..62N / 15W..40E -> 1,26752 -> 1761x1390 (1,26691);
#   * crop ecmwf_ifs025 34..72N / 25W..45E -> 1,00880 -> 1121x1111 (1,00899).
# Il costante 1,6 introdotto il 2026-10-26 (commit 87c6c075, non ancora in una
# release) non poteva funzionare per entrambi i crop: il valore vero differisce
# del 26% (1,0088 contro 1,2675) e la costante lasciava 1,59x di stiramento
# verticale su ecmwf e 1,26x su dwd_icon_eu. Con il valore dedotto lo stiramento
# e' 1,000 su entrambi (misurato: 1,00899/1,00880 = 1,0002 e 1,26691/1,26752 =
# 0,9995, cioe' l'arrotondamento di 1 riga su 1390).
#
# MISURATO il 2026-10-26: TUTTE e tre le regioni erano stirate, non solo
# ``europa``. Il rapporto lo decide il crop, non la regione:
#   * ``italia`` (36,5..47,1875N / 6,5..18,5625E) ha un rapporto Mercatore di
#     0,8353 (piu' alta che larga) e veniva pubblicata a 1,1284 -> 1,35x;
#   * ``domain`` su dwd_icon_eu copre ESATTAMENTE la stessa scatola di
#     ``europa`` (34..62N / 15W..40E) e restava a 1,9632 -> 1,55x;
#   * ``europa`` (chiudeva il primo giro) 1,2675 dwd / 1,0088 ecmwf.
# Una regione con rapporto < 1 non e' un caso speciale: ``mercator_out_rows``
# deduce il numero di righe da ``step_rad = radians(dx)/scale``, quindi
# funziona identico sopra e sotto 1. Il verso non viene mai assunto.
REGION_PIXEL_ASPECT = {"europa": "mercator", "italia": "mercator",
                       "domain": "mercator"}

# Larghezza di output MASSIMA per regione (px), applicata SOLO ai domini GLOBALI.
# La larghezza e' la variabile che governa il peso del file: a parita' di fattore
# di upsampling raddoppiare la larghezza quadruplica i pixel, e il WebP cresce
# quasi con essi. Con il bbox nuovo (30..75N / 70W..45E) il fattore "auto" del
# dominio a 0,125 gradi (dwd_icon) salirebbe a 1841 px, cioe' il doppio dei pixel
# di oggi: qui la larghezza viene tenuta sotto il tetto scegliendo il fattore
# intero piu' grande che ci sta (``fit_scale_to_width``). I 3 domini REGIONALI
# non sono toccati: il loro crop non cambia (il bbox nuovo e' un limite di
# massima e loro si fermano prima), quindi la loro larghezza pubblicata resta
# quella di oggi e il tetto non deve accorciarla (dwd_icon_eu e' 1761 px, sopra
# il tetto di 1000, e senza questa condizione perderebbe meta' risoluzione).
# Il rapporto dell'immagine NON cambia: le righe restano dedotte in Mercatore da
# ``mercator_out_rows``, quindi lo stiramento del client resta 1,000 a qualunque
# larghezza. MISURATO su un frame intero ecmwf a 32 variabili: 1121x1111 di oggi
# = 5.620.428 B, 921x679 = 4.089.440 B (-27,2%), 1381x1017 = 7.452.438 B
# (+32,6%, scartato), 1841x1356 = 12.240.162 B (+117,8%, scartato).
REGION_MAX_OUT_W = {"europa": 1000}


# --------------------------------------------------------------------------- #
# Color scales
# --------------------------------------------------------------------------- #
def load_color_scales(path: str = COLOR_SCALES_PATH) -> dict:
    """Load the WML v0.2.2 color scales (tolerates a UTF-8 BOM)."""
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    scales = data.get("scales")
    if not isinstance(scales, dict) or not scales:
        raise ValueError("color_scales.json: missing/empty 'scales' map")
    return scales


def palette_sha256(path: str | None = None) -> str:
    """sha256 of the palette file the pixels are computed with.

    ``WEBP_VERSION`` is a hand-maintained constant: it cannot notice a change in
    ``color_scales.json``. This digest can, so every per-variable manifest
    records it and the incremental path refuses to skip a variable whose
    published manifest was produced with a different palette.
    """
    h = hashlib.sha256()
    with open(path or COLOR_SCALES_PATH, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def scale_sha256(scales: dict, var: str, theme: str = "light"):
    """sha256 of the ONE scale that paints ``var`` (its ``theme`` block).

    ``palette_sha256`` digests the whole file, so touching any scale says
    "palette changed" for EVERY variable of EVERY domain and the incremental
    path re-renders everything: a full cycle for a colour nobody asked for.
    This digest is computed on the canonical JSON of the variable's own block
    (``palette_var`` resolves composites to their raster's scale), so a change
    to ``temperature_850hPa_anomaly`` cannot invalidate ``pressure_msl_anomaly``
    and an unchanged scale keeps being reused.

    The theme NAME is part of the digest: switching theme can never produce the
    same digest as the current one, so the pixels can never be silently reused
    with a scale of another theme.
    """
    comp = composite_def(var)
    if comp and comp.get("extra_scales"):
        variant = _scale_variant(scales, palette_var(var), theme)
        if variant is None:
            return None
        extra = {}
        for name in comp["extra_scales"]:
            ev = _scale_variant(scales, name, theme)
            if ev is None:
                return None
            extra[name] = ev
        doc = {"theme": theme, "scale": variant, "extra_scales": extra}
        if comp.get("digest_style"):
            doc["style"] = comp["digest_style"]
        text = json.dumps(doc, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    variant = _scale_variant(scales, palette_var(var), theme)
    if variant is None:
        return None
    text = json.dumps({"theme": theme, "scale": variant}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_palette_sha(value) -> str | None:
    """Normalise ``--existing-palette-sha`` (lowercase hex) or return None."""
    if not value:
        return None
    s = str(value).strip().lower()
    if len(s) == 64 and all(c in "0123456789abcdef" for c in s):
        return s
    print("  ! --existing-palette-sha non e' uno sha256 esadecimale: ignorato (%r)"
          % value, file=sys.stderr)
    return None


def _scale_variant(scales: dict, var: str, theme: str):
    """Return the {breakpoints, colors, unit} dict for var/theme, or None.

    Every shipped scale is nested ``{dark:{...}, light:{...}}``; a flat scale
    (no variants) is also tolerated defensively.
    """
    entry = scales.get(var)
    if entry is None:
        return None
    if "breakpoints" in entry and "colors" in entry:
        return entry  # already flat
    variant = entry.get(theme) or entry.get("light") or entry.get("dark")
    if variant is None or "breakpoints" not in variant or "colors" not in variant:
        return None
    return variant


def make_lookup(scales: dict, var: str, theme: str):
    """Build a vectorized RGBA lookup for one variable/theme.

    Returns ``None`` when no scale exists for the variable.
    """
    variant = _scale_variant(scales, var, theme)
    if variant is None:
        return None

    bps = np.asarray(variant["breakpoints"], dtype=np.float64)
    cols = np.asarray(variant["colors"], dtype=np.float64)
    if bps.ndim != 1 or cols.ndim != 2 or cols.shape[1] < 4 or cols.shape[0] != bps.shape[0]:
        raise ValueError("color_scales.json: malformed scale for %r" % var)

    rgb = np.clip(cols[:, 0:3], 0.0, 255.0).astype(np.uint8)
    alpha = np.clip(np.rint(cols[:, 3] * 255.0), 0.0, 255.0).astype(np.uint8)
    n = bps.shape[0]

    def lookup(values: np.ndarray) -> np.ndarray:
        """values: 2D float array -> RGBA uint8 (h, w, 4), NaN transparent."""
        flat = np.asarray(values, dtype=np.float64).reshape(-1)
        idx = np.searchsorted(bps, flat, side="right") - 1
        np.clip(idx, 0, n - 1, out=idx)
        out = np.empty((flat.size, 4), dtype=np.uint8)
        out[:, 0:3] = rgb[idx]
        out[:, 3] = alpha[idx]
        bad = ~np.isfinite(flat)
        if bad.any():
            out[bad, :] = 0
        return out.reshape(values.shape[0], values.shape[1], 4)

    return lookup


# --------------------------------------------------------------------------- #
# VARIABILI COMPOSITE (helper)
# --------------------------------------------------------------------------- #
def composite_def(var):
    """Definition of a composite variable (``COMPOSITE_VARS`` entry) or None."""
    try:
        return COMPOSITE_VARS.get(var)
    except NameError:            # pragma: no cover - modulo incompleto
        return None


def palette_var(var: str) -> str:
    """Variable whose COLOR SCALE paints ``var``.

    A composite borrows the palette of its raster field (``__pressure_geopot``
    is coloured like ``geopotential_height_500hPa``), so every place that asks
    ``color_scales.json`` about a variable must go through this: the manifest
    keeps carrying the palette sha of the WHOLE file, but the lookup, the unit
    and the incremental reuse test are the raster's.
    """
    comp = composite_def(var)
    if not comp:
        return var
    # ``palette`` (opzionale) dichiara una scala DIVERSA dal campo raster: il
    # composito giornaliero legge ``precipitation`` dal frame ma si colora con
    # ``precipitation_24h`` (mm/24h).
    return comp.get("palette") or comp["raster"]


def composite_ready(var: str, present) -> bool:
    """True when a composite can be drawn: BOTH its fields are in the frame.

    ``present`` is the set/list of the frame's child names. A composite is
    never a child of the frame, so the plain ``name in present`` test would
    drop it; a frame missing one of the two fields must NOT be drawn (a Z500
    raster with no isobars is not this product).
    """
    comp = composite_def(var)
    if not comp:
        return False
    try:
        names = set(present)
    except TypeError:
        return False
    fields = comp.get("fields")
    if fields:
        return all(f in names for f in fields)
    return comp["raster"] in names and comp["isobars"] in names


def contour_interval_for(var: str, region: str | None = None):
    """Isobar/isoline interval (data units) of ``var`` on ``region``.

    Composites declare an interval per region (``isobar_interval``); every
    other variable keeps the single value of ``CONTOUR_INTERVALS``, so the
    call is region-independent for them and their output is unchanged.
    """
    comp = composite_def(var)
    if not comp:
        return CONTOUR_INTERVALS.get(var)
    table = comp.get("isobar_interval") or {}
    if region is not None and region in table:
        return table[region]
    return table.get("default")


# --------------------------------------------------------------------------- #
# GATE DEI COMPOSITI "PIOGGE PREVISTE" (1.3.1.15; multimodello 2026-12-30;
# GFS 0.013 con quota da GFS 0.025 dal 2026-12-30)
#
# ``__precip_snowlevel`` (orario) e ``__precip_snow_daily`` (accumulo 24 h +
# WebP + sectors.json) si producono per i domini che hanno TUTTI gli 8 campi
# (precipitation, snowfall_water_equivalent, snow_fraction,
# temperature_850hPa, temperature_500hPa, geopotential_height_1000/850/500hPa)
# e SOLO per la regione Italia: le altre regioni non sono previste dal
# prodotto.
# Verifica sui manifest live dei branch fm2-* (2026-12-30, 8/8 campi e passo
# reale per dominio):
#   ecmwf_ifs025                85 frame  3 h -> 6 h (dopo T+144)
#   dwd_icon_eu                 93 frame  1 h fino a T+78, poi 3 h (fino a 120)
#   dwd_icon                    71 frame  1 h (T+1..T+70)
#   meteofrance_arpege_world025 57 frame  1 h fino a T+48, poi 3 h (51..72)
#   dwd_icon_d2                 49 frame  1 h (T+1..T+48): griglia nativa a
#       rombo -> celle NaN fuori dominio (crop italia 15,6% NaN) gestite da
#       copertura/flag in sectors.json, mai contate come "nessuna neve"
#   ncep_gfs013                 209 frame  1 h fino a T+120, poi 3 h:
#       3 campi di superficie propri + i 5 campi di pressione PRESI DA
#       ncep_gfs025 (stesso modello NOAA GFS, stesso run/valid_time,
#       riproiettati BILINEARI 0.25 -> 0.117 sulla griglia di output) e
#       scritti come child del frame .om dal MOTORE (forecast_v2_engine.py).
#       Quota calcolata con la STESSA formula FL-500 (snow_level_grid) ->
#       __precip_snowlevel + __precip_snow_daily + isolinee + sl_* settori.
#   ncep_gfs025                 nessun campo di superficie      -> ESCLUSO
# Il gate e' esplicito (dominio + regione) e vale sia per l'aggiunta automatica
# del composito nel ciclo di render sia dentro il worker (seconda serratura).
#
# QUOTA GFS013: fonte e limiti dichiarati (misure in work_snow_gfs/evidence/):
#   * i 5 campi di ncep_gfs025 esistono (frame live 22 child) e la griglia
#     0.25 (1440x721 globale) copre il 100% della 0.117 di gfs013
#     (112.330/112.330 punti; bilineare esatto su campo lineare, err 6,8e-13);
#   * il motore legge i 5 campi dal frame SORGENTE gfs025 via HTTP Range
#     (74 KB/frame, non 112 MB ne' il checkout del dominio fratello) e li
#     regrida sulla griglia di output; `snow_level_source: ncep_gfs025`,
#     `snow_level_resolution_deg: 0.25`, `snow_level_regridded: true`;
#   * LAG gfs025: se un frame gfs025 dello stesso valid_time non c'e' ancora
#     (o la lettura fallisce) il frame gfs013 resta a 17 var (senza quota):
#     il giornaliero accumula COMUNQUE pioggia/neve da quel frame (campi di
#     superficie sempre richiesti) e calcola la quota solo sui passi che ce
#     l'hanno, dichiarando `snow_level_partial`, `snow_level_missing_valid_times`,
#     `snow_level_missing_days`, `snow_level_days_without_data`; una riga di un
#     giorno senza quota ha `snow_level_available: false` e
#     `snow_level_null_reason: "gfs025_frame_missing"`. Il motore fa BACKFILL
#     dei frame mancanti ai giri successivi (il gate `check_source` risveglia
#     finche' `quota_missing_frames > 0`, tetto 3 tentativi) e il render
#     incrementale rigenera le celle orarie mancanti + il giornaliero;
#   * la quota e' a 0.25 gradi (orografia piu' grossolana della griglia
#     precip 0.117): dichiarato in manifest/sectors (`snow_level_source`).
# --------------------------------------------------------------------------- #
# Domini con gli 8/8 campi (stesso frame, oppure quota proxy dal motore):
# __precip_snowlevel + daily completo.
PRECIP_SNOW_LEVEL_DOMAINS = frozenset({
    "ecmwf_ifs025",
    "dwd_icon_eu",
    "dwd_icon",
    "meteofrance_arpege_world025",
    "dwd_icon_d2",
    "ncep_gfs013",
})
# Alias storico: e' il gate del composito ORARIO (8/8 campi nel frame).
PRECIP_SNOW_COMPOSITE_DOMAINS = PRECIP_SNOW_LEVEL_DOMAINS
# Giornaliero: stessi domini (storico: nessun dominio "senza quota").
PRECIP_SNOW_DAILY_NO_SNOW_LEVEL_DOMAINS = frozenset()
PRECIP_SNOW_DAILY_DOMAINS = PRECIP_SNOW_LEVEL_DOMAINS
COMPOSITE_DOMAINS = {
    "__precip_snowlevel": PRECIP_SNOW_LEVEL_DOMAINS,
    "__precip_snow_daily": PRECIP_SNOW_DAILY_DOMAINS,
}
COMPOSITE_REGIONS = {
    "__precip_snowlevel": frozenset({"italia"}),
    "__precip_snow_daily": frozenset({"italia"}),
}
# Campi di superficie sempre richiesti dal giornaliero.
PRECIP_SNOW_DAILY_SURFACE_FIELDS = (
    "precipitation",
    "snowfall_water_equivalent",
    "snow_fraction",
)
# I 5 campi di pressione che servono per FL-500 (quota neve).
PRECIP_SNOW_DAILY_LEVEL_FIELDS = (
    "temperature_850hPa",
    "temperature_500hPa",
    "geopotential_height_1000hPa",
    "geopotential_height_850hPa",
    "geopotential_height_500hPa",
)
PRECIP_SNOW_NO_LEVEL_REASON = "no_pressure_level_fields"
# Motivo quando la sorgente quota companion (es. gfs025) non ha il frame:
PRECIP_SNOW_QUOTA_MISSING_REASON = "gfs025_frame_missing"
# Domini la cui quota viene da un DOMINIO COMPANION (stesso modello, regrid
# bilineare dal motore) e puo' mancare frame per frame (lag di pubblicazione):
# il giornaliero li accetta anche senza i 5 campi in un frame, dichiarando la
# copertura parziale (per gli altri 5 gli 8 campi servono in OGNI frame).
PRECIP_SNOW_QUOTA_OPTIONAL_DOMAINS = frozenset({"ncep_gfs013"})
SNOW_LEVEL_SOURCES = {
    "ncep_gfs013": {
        "source_domain": "ncep_gfs025",
        "resolution_deg": 0.25,
        "regridded": True,
        "regrid": "bilinear",
    },
}


def snow_level_source_info(domain) -> dict:
    """Provenienza della quota neve per il dominio (manifest/sectors).

    * ``ncep_gfs013``: ``source_domain='ncep_gfs025'``, ``resolution_deg=0.25``,
      ``regridded=True`` (bilineare, dal motore);
    * gli altri 5: ``source_domain='same_frame'`` (5 campi di pressione dello
      stesso frame), ``resolution_deg=None``, ``regridded=False``.
    """
    src = SNOW_LEVEL_SOURCES.get(domain)
    if src:
        return {"source_domain": src["source_domain"],
                "resolution_deg": float(src["resolution_deg"]),
                "regridded": bool(src["regridded"]),
                "regrid": src.get("regrid", "bilinear")}
    return {"source_domain": "same_frame", "resolution_deg": None,
            "regridded": False, "regrid": None}


def precip_snow_snow_level_available(domain) -> bool:
    """True se il dominio ha una sorgente quota (propria o companion).

    Positivo (allowlist): i 5 domini con gli 8 campi piu' ncep_gfs013 (quota
    da ncep_gfs025 via motore). Un dominio fuori elenco -> False: il
    giornaliero resta accumulo-only con ``no_pressure_level_fields``.
    """
    return domain in PRECIP_SNOW_LEVEL_DOMAINS


def precip_snow_quota_optional(domain) -> bool:
    """True se la quota puo' mancare in singoli frame (dominio companion)."""
    return domain in PRECIP_SNOW_QUOTA_OPTIONAL_DOMAINS


def precip_snow_daily_fields(domain):
    """Campi .om ``(precip, SWE, snow_fraction, 5 campi di pressione)`` usati
    dal giornaliero: 8 per i domini di ``PRECIP_SNOW_LEVEL_DOMAINS`` (per
    ncep_gfs013 i 5 sono i proxy scritti dal motore); i soli 3 di superficie
    per un eventuale dominio senza sorgente quota (non previsto)."""
    comp = COMPOSITE_VARS[PRECIP_SNOW_DAILY_ID] or {}
    if precip_snow_snow_level_available(domain):
        return tuple(comp.get("fields") or ())
    return PRECIP_SNOW_DAILY_SURFACE_FIELDS


def composite_allowed(var, domain, region=None) -> bool:
    """True when the composite ``var`` may be produced for domain/region."""
    if not composite_def(var):
        return False
    doms = COMPOSITE_DOMAINS.get(var)
    if doms is not None and domain not in doms:
        return False
    regs = COMPOSITE_REGIONS.get(var)
    if regs is not None and region is not None and region not in regs:
        return False
    return True


def snow_level_grid(t850, t500, z1000, z850, z500, offset_m=500.0):
    """Snow-level estimate ``FL - offset_m`` (metres) from pressure levels.

    FL = first >0 -> <=0 degC crossing of the linear profile
    [(Z1000, T1000*), (Z850, T850), (Z500, T500)], with
    ``T1000* = T850 + 6.5 * (Z850 - Z1000) / 1000`` used ONLY in the cold
    branch (``T850 <= 0``). In the warm branch (``T850 > 0``) the crossing is
    between 850 and 500 hPa. Returns NaN where FL is undefined: no crossing
    (e.g. ``T500 > 0``) or ``T1000* <= 0`` (freezing level below the 1000 hPa
    level: snow level <= 0 m, no positive contour).
    """
    t850 = np.asarray(t850, dtype=np.float64)
    t500 = np.asarray(t500, dtype=np.float64)
    z1000 = np.asarray(z1000, dtype=np.float64)
    z850 = np.asarray(z850, dtype=np.float64)
    z500 = np.asarray(z500, dtype=np.float64)
    out = np.full(t850.shape, np.nan, dtype=np.float64)
    fin = (np.isfinite(t850) & np.isfinite(t500)
           & np.isfinite(z850) & np.isfinite(z500))
    warm = fin & (t850 > 0.0) & (t500 <= 0.0) & (t500 < t850)
    with np.errstate(divide="ignore", invalid="ignore"):
        fl_warm = z850 + (0.0 - t850) * (z500 - z850) / (t500 - t850)
    out = np.where(warm, fl_warm, out)
    t1000s = t850 + 6.5 * (z850 - z1000) / 1000.0
    cold = (np.isfinite(t850) & np.isfinite(z850) & np.isfinite(z1000)
            & np.isfinite(t1000s) & (t850 <= 0.0) & (t1000s > 0.0)
            & (t1000s > t850) & (z850 > z1000))
    with np.errstate(divide="ignore", invalid="ignore"):
        fl_cold = z1000 + (0.0 - t1000s) * (z850 - z1000) / (t850 - t1000s)
    out = np.where(cold, fl_cold, out)
    out = out - float(offset_m)
    out[~np.isfinite(out)] = np.nan
    return out


def precip_snow_fields(precip, swe, snow_fraction, t850, t500, z1000,
                       z850, z500, threshold=0.5, offset_m=500.0):
    """Rain, solid-snow and snow-level fields of ``__precip_snowlevel``.

    * snow mask = ``snow_fraction >= threshold`` AND ``SWE > 0`` (NaN -> 0);
    * snow (mm water equivalent) = SWE where the mask is true, else 0;
    * rain (mm) = ``max(precipitation - SWE, 0)`` outside the mask, else 0
      (ECMWF SWE can slightly exceed precipitation: clip at 0, never invent rain);
    * snow level (m) = ``snow_level_grid(...)`` (NaN where undefined).
    """
    precip = np.asarray(precip, dtype=np.float64)
    swe = np.asarray(swe, dtype=np.float64)
    sf = np.asarray(snow_fraction, dtype=np.float64)
    precip = np.where(np.isfinite(precip) & (precip > 0.0), precip, 0.0)
    swe = np.where(np.isfinite(swe) & (swe > 0.0), swe, 0.0)
    sf = np.where(np.isfinite(sf), sf, 0.0)
    snow_mask = (sf >= float(threshold)) & (swe > 0.0)
    rain = np.where(snow_mask, 0.0, np.maximum(precip - swe, 0.0))
    snow = np.where(snow_mask, swe, 0.0)
    snow_level = snow_level_grid(t850, t500, z1000, z850, z500, offset_m)
    return rain, snow, snow_mask.astype(np.float64), snow_level


# --------------------------------------------------------------------------- #
# "PIOGGE PREVISTE": isolinee di quota neve ogni 100 m (maggiori ogni 500 m)
#
# PERCHE' (misure 29/12/2026 sul run ECMWF 2026-12-29T00Z): con
# ``isobar_interval=500`` e ``contour_levels`` (soli multipli di 500) una quota
# minima di 654 m non aveva l'isolinea 500 e l'etichetta piu' bassa restava
# 1000/1500 m; inoltre ``strict_labels`` non aveva ripiego e 20 frame su 71
# restavano senza etichetta sotto 1000 m.
#
# POLITICA (scelta di prodotto, dichiarata):
#   * livelli ogni 100 m da 0 al massimo del campo, clamp >= 0: "0 m" = neve
#     fino al livello del mare, nessuna etichetta negativa. Il 50 m sotto
#     1000 m e' stato prototipato ma affolla i pendii alpini -> NON usato;
#   * maggiori = multipli di 500 m (linea 1.5 px alpha 0.95, etichetta 16 px),
#     minori = gli altri multipli di 100 m (linea 0.85 px alpha 0.65,
#     etichetta 13 px); prima le linee minori, poi le maggiori sopra;
#   * etichette in due fasi: prima i maggiori (spaziatura 110 px), poi i
#     minori (75 px). Per ogni livello che resta senza etichette si fa una
#     ricerca esaustiva ogni 3 px lungo le polilinee per il primo riquadro
#     libero (dentro il raster, senza sovrapposizioni con box gia' messi). Solo
#     se non esiste spazio il livello resta senza etichetta (``missing_levels``);
#   * testo "NNNN m", inchiostro adattivo rispetto al raster sotto (come il
#     composito del disco).
# Solo ``__precip_snowlevel`` e il giornaliero ``__precip_snow_daily`` usano
# questa funzione: le altre variabili restano su ``_draw_contours`` e i loro
# byte non cambiano.
# --------------------------------------------------------------------------- #
SNOW_LEVEL_STEP_M = 100.0
SNOW_LEVEL_MAJOR_INTERVAL_M = 500.0
SNOW_LEVEL_MIN_M = 0.0
SNOW_LEVEL_FONT_MAJOR_PX = 16
SNOW_LEVEL_FONT_MINOR_PX = 13
SNOW_LEVEL_MAJOR_LINE_PX = 1.5
SNOW_LEVEL_MINOR_LINE_PX = 0.85
SNOW_LEVEL_MAJOR_ALPHA = 0.95
SNOW_LEVEL_MINOR_ALPHA = 0.65
SNOW_LEVEL_MAJOR_CASING_ALPHA = 150
SNOW_LEVEL_MINOR_CASING_ALPHA = 95
SNOW_LEVEL_SPACING_MAJOR_PX = 110.0
SNOW_LEVEL_SPACING_MINOR_PX = 75.0
SNOW_LEVEL_EXHAUSTIVE_STEP_PX = 3.0
SNOW_LEVEL_LINE_RGB = (255, 255, 255)
SNOW_LEVEL_CASING_RGB = (15, 23, 42)
SNOW_LEVEL_LABEL_INK = (15, 23, 42, 255)
SNOW_LEVEL_LABEL_HALO = (255, 255, 255, 235)
SNOW_LEVEL_MAJOR_HALO_STROKE_PX = 2.0
SNOW_LEVEL_MINOR_HALO_STROKE_PX = 1.6
SNOW_LEVEL_POLICY = ("livelli ogni 100 m da 0 al massimo (0 = neve al livello "
                     "del mare); maggiori ogni 500 m; etichette priority "
                     "maggiori->minori + ricerca esaustiva ogni 3 px")


def is_snow_major_level(level, major=SNOW_LEVEL_MAJOR_INTERVAL_M) -> bool:
    """True when ``level`` is a major snow-level contour (multiple of 500 m)."""
    try:
        m = float(major)
        v = float(level)
    except (TypeError, ValueError):
        return False
    if not (np.isfinite(m) and m > 0.0 and np.isfinite(v)):
        return False
    return abs(v / m - round(v / m)) < 1e-6


def snow_level_levels(data_min, data_max, step=SNOW_LEVEL_STEP_M,
                      min_level=SNOW_LEVEL_MIN_M,
                      max_levels=None):
    """Livelli delle isolinee di quota neve: multipli di ``step`` (100 m) da
    ``min_level`` (0) a ``data_max``.

    Clamp >= 0: un campo che scende sotto zero parte da 0 ("0 m = neve al
    livello del mare"), nessuna etichetta negativa. Come ``contour_levels``, se
    i livelli superano ``max_levels`` (default ``MAX_CONTOUR_LEVELS``, letto a
    chiamata perche' definito piu' sotto) il passo raddoppia (protezione su
    campi patologici; la quota neve reale arriva a ~2900 m = 30 livelli).
    """
    if max_levels is None:
        max_levels = MAX_CONTOUR_LEVELS
    try:
        stp = float(step)
        dmin = float(data_min)
        dmax = float(data_max)
        lo_min = float(min_level)
    except (TypeError, ValueError):
        return []
    if not (np.isfinite(stp) and stp > 0.0):
        return []
    if not (np.isfinite(dmin) and np.isfinite(dmax)) or dmax < dmin:
        return []
    if dmax < lo_min - 1e-9:
        return []
    for _ in range(32):
        if dmin <= lo_min + 1e-9:
            first = lo_min
        else:
            first = math.ceil((dmin - lo_min) / stp - 1e-9) * stp + lo_min
        levels = []
        v = first
        while v <= dmax + 1e-9 and len(levels) <= max_levels + 1:
            levels.append(float(round(v, 6)))
            v += stp
        if len(levels) <= max_levels:
            return levels
        stp *= 2.0
        if not np.isfinite(stp) or stp > 1e12:
            return []
    return []


def _draw_snow_level_contours(draw, sub, cgrid, scale, variant=None,
                              interval=SNOW_LEVEL_STEP_M, ss=1.0, placed=None,
                              font_px=None, clip_circle=None, bg_rgba=None,
                              label_unit=" m", stats=None, major=None,
                              **_ignored):
    """Disegna le isolinee di quota neve a 100 m (maggiori 500 m) con etichette
    prioritarie e ricerca esaustiva di ripiego.

    ``draw`` e' l'ImageDraw del layer sovracampionato (coordinate x ``ss``).
    Ritorna (e aggiorna ``stats``) un dict con ``levels`` (livelli con linea),
    ``labels`` ((livello, x, y) in px di output), ``labeled_levels``,
    ``missing_levels``, ``label_counts``, ``overlaps`` (sempre 0: i box non si
    sovrappongono per costruzione).
    """
    empty = {"levels": [], "labels": [], "labeled_levels": [],
             "missing_levels": [], "label_counts": {}, "overlaps": 0}
    if sub is None:
        if stats is not None:
            stats.update(empty)
        return empty
    z = np.asarray(sub, dtype=np.float64)
    if z.ndim != 2 or z.size == 0:
        if stats is not None:
            stats.update(empty)
        return empty
    finite = np.isfinite(z)
    if not finite.any():
        if stats is not None:
            stats.update(empty)
        return empty
    dmin = float(z[finite].min())
    dmax = float(z[finite].max())
    levels = snow_level_levels(dmin, dmax, step=interval)
    if not levels:
        if stats is not None:
            stats.update(empty)
        return empty
    row_of, col_of, H, W = _grid_to_pixel(cgrid, scale)
    if placed is None:
        placed = []
    placed_boxes = []
    placed_anchors = []
    ss = max(1.0, float(ss or 1.0))
    major_v = SNOW_LEVEL_MAJOR_INTERVAL_M if major is None else float(major)
    # Geometria per livello: segmenti -> polilinee in px di output.
    geoms = []
    for level in levels:
        segs = contour_segments(z, level)
        if len(segs) < 2:
            continue
        if cgrid.get("map") == "polar":
            px0, py0 = _project_polar(cgrid, segs[:, 0], segs[:, 1])
            px1, py1 = _project_polar(cgrid, segs[:, 2], segs[:, 3])
        else:
            px0, py0 = _data_to_pixel(row_of, col_of, scale, segs[:, 0],
                                      segs[:, 1])
            px1, py1 = _data_to_pixel(row_of, col_of, scale, segs[:, 2],
                                      segs[:, 3])
        seg_px = np.stack([px0, py0, px1, py1], axis=1)
        lines = _chain_segments(seg_px)
        if not lines:
            continue
        geoms.append((float(level), lines))
    if not geoms:
        if stats is not None:
            stats.update(empty)
        return empty
    # Luminanza del raster sotto il layer (RGBA compositato su bianco: i pixel
    # trasparenti non devono far scegliere inchiostro chiaro su fondo bianco).
    lum = None
    if bg_rgba is not None:
        try:
            _bg = np.asarray(bg_rgba, dtype=np.float32)
            _al = _bg[:, :, 3:4] / 255.0
            _rgb = _bg[:, :, :3] * _al + 255.0 * (1.0 - _al)
            lum = (0.2126 * _rgb[:, :, 0] + 0.7152 * _rgb[:, :, 1]
                   + 0.0722 * _rgb[:, :, 2])
        except (IndexError, TypeError, ValueError):
            lum = None
    # Linee: prima TUTTE le minori, poi TUTTE le maggiori sopra.
    for want_major in (False, True):
        for level, lines in geoms:
            if is_snow_major_level(level, major_v) != want_major:
                continue
            if want_major:
                w = SNOW_LEVEL_MAJOR_LINE_PX * ss
                alpha = SNOW_LEVEL_MAJOR_ALPHA
                casing_a = SNOW_LEVEL_MAJOR_CASING_ALPHA
            else:
                w = SNOW_LEVEL_MINOR_LINE_PX * ss
                alpha = SNOW_LEVEL_MINOR_ALPHA
                casing_a = SNOW_LEVEL_MINOR_CASING_ALPHA
            iw = max(1, int(round(w)))
            cw = max(iw + 2, int(round(w * 1.8)))
            line_col = SNOW_LEVEL_LINE_RGB + (int(round(alpha * 255.0)),)
            casing_col = SNOW_LEVEL_CASING_RGB + (int(casing_a),)
            for line in lines:
                poly = [(x * ss, y * ss) for (x, y) in line]
                if len(poly) >= 2:
                    draw.line(poly, fill=casing_col, width=cw, joint="curve")
            for line in lines:
                poly = [(x * ss, y * ss) for (x, y) in line]
                if len(poly) >= 2:
                    draw.line(poly, fill=line_col, width=iw, joint="curve")
    # Etichette: prima i maggiori (font 16, spaziatura 110), poi i minori
    # (font 13, spaziatura 75). Per ogni livello, se nessun candidato regolare
    # trova posto, ricerca esaustiva ogni 3 px lungo le polilinee.
    labels = []
    per_level = {}
    base_major = int(font_px or SNOW_LEVEL_FONT_MAJOR_PX)
    base_minor = max(1, int(round(base_major * SNOW_LEVEL_FONT_MINOR_PX
                                  / float(SNOW_LEVEL_FONT_MAJOR_PX))))
    off_unit = "" if label_unit is None else str(label_unit)

    def _fits(cx, cy, box, spacing, check_anchor):
        if not _label_fits(cx, cy, box, W, H, clip_circle):
            return None
        x0 = cx + box[0]
        y0 = cy + box[1]
        x1 = cx + box[2]
        y1 = cy + box[3]
        if _boxes_hit(placed_boxes, x0, y0, x1, y1):
            return None
        if check_anchor and spacing > 0.0:
            for p in placed_anchors:
                if math.hypot(p[0] - cx, p[1] - cy) < spacing:
                    return None
        return (x0, y0, x1, y1)

    def _commit(level, cx, cy, text, font, box4, is_major):
        placed_boxes.append(box4)
        placed_anchors.append((cx, cy))
        placed.append((cx, cy))
        ink = halo = None
        # Inchiostro adattivo: luminanza media del raster sotto il riquadro
        # (box4 e' in coordinate assolute del raster di output).
        if lum is not None:
            ix0 = max(0, int(round(box4[0])) - 1)
            ix1 = min(int(lum.shape[1]), int(round(box4[2])) + 1)
            iy0 = max(0, int(round(box4[1])) - 1)
            iy1 = min(int(lum.shape[0]), int(round(box4[3])) + 1)
            if ix1 > ix0 and iy1 > iy0:
                if float(lum[iy0:iy1, ix0:ix1].mean()) < COMPOSITE_LABEL_DARK_BG_LUM:
                    ink = COMPOSITE_LABEL_INK_ON_DARK
                    halo = COMPOSITE_LABEL_HALO_ON_DARK
                else:
                    ink = SNOW_LEVEL_LABEL_INK
                    halo = SNOW_LEVEL_LABEL_HALO
        _draw_label(draw, cx * ss, cy * ss, text, font, ink=ink, halo=halo,
                    halo_stroke=(SNOW_LEVEL_MAJOR_HALO_STROKE_PX if is_major
                                 else SNOW_LEVEL_MINOR_HALO_STROKE_PX))
        labels.append((level, cx, cy))

    for phase in ("major", "minor"):
        for level, lines in geoms:
            want_major = (phase == "major")
            if is_snow_major_level(level, major_v) != want_major:
                continue
            fpx = base_major if want_major else base_minor
            spacing = (SNOW_LEVEL_SPACING_MAJOR_PX if want_major
                       else SNOW_LEVEL_SPACING_MINOR_PX)
            font = _font(max(1, int(round(fpx * ss))))
            text = _format_level(level, SNOW_LEVEL_STEP_M) + off_unit
            box = _label_bbox_px(font, text, ss)
            cands = _label_candidates(lines, spacing)
            placed_here = 0
            for (cx, cy) in cands:
                b4 = _fits(cx, cy, box, spacing, True)
                if b4 is None:
                    continue
                _commit(level, cx, cy, text, font, b4, want_major)
                placed_here += 1
            if placed_here == 0:
                # Ripiego esaustivo: ogni 3 px lungo le polilinee, primo box
                # libero (solo sovrapposizione: la spaziatura non si applica).
                best = None
                for line in lines:
                    for k in range(len(line) - 1):
                        x0l, y0l = line[k]
                        x1l, y1l = line[k + 1]
                        seg = math.hypot(x1l - x0l, y1l - y0l)
                        if seg <= 0.0:
                            continue
                        n = max(1, int(math.ceil(seg
                                                 / SNOW_LEVEL_EXHAUSTIVE_STEP_PX)))
                        for q in range(n):
                            f = (q + 0.5) / n
                            cx = x0l + (x1l - x0l) * f
                            cy = y0l + (y1l - y0l) * f
                            b4 = _fits(cx, cy, box, 0.0, False)
                            if b4 is not None:
                                best = (cx, cy, b4)
                                break
                        if best is not None:
                            break
                    if best is not None:
                        break
                if best is not None:
                    cx, cy, b4 = best
                    _commit(level, cx, cy, text, font, b4, want_major)
                    placed_here += 1
            per_level[level] = placed_here
    # overlap check (diagnostica: per costruzione 0)
    overlaps = 0
    for a in range(len(placed_boxes)):
        for b in range(a + 1, len(placed_boxes)):
            if _boxes_hit([placed_boxes[b]], *placed_boxes[a]):
                overlaps += 1
    labeled = [lv for lv, _ in geoms if per_level.get(lv, 0) > 0]
    missing = [lv for lv, _ in geoms if per_level.get(lv, 0) == 0]
    result = {
        "levels": [lv for lv, _ in geoms],
        "labels": labels,
        "labeled_levels": labeled,
        "missing_levels": missing,
        "label_counts": {str(k): v for k, v in per_level.items()},
        "overlaps": overlaps,
    }
    if stats is not None:
        stats.update(result)
    return result


# --------------------------------------------------------------------------- #
# "PIOGGE PREVISTE": accumulo giornaliero __precip_snow_daily
#
# Un WebP per GIORNO CIVILE Europe/Rome (385x453, regione italia) con pioggia
# accumulata (palette precipitation_24h, mm/24h) e neve accumulata (palette
# snow_solid, mm SWE) + isolinee della quota neve minima del giorno.
#
# FATTI VERIFICATI (run ECMWF 2026-12-29T00Z, 71 frame con precipitazione):
#   * ``precipitation`` e' l'accumulo DEL PASSO che termina al valid_time
#     (3 h fino a T+144 = 04/01 00Z, poi 6 h); ``precipitation_6h`` = somma
#     esatta degli ultimi 6 h (diff max 0.0000);
#   * il giorno civile Europe/Rome non e' allineato ai passi (21-24Z = 22-01
#     locali): l'intervallo [t-dt, t] si ripartisce per SOVRAPPOSIZIONE ORARIA;
#   * fase conservativa: neve = SWE dove snow_fraction >= 0.5 e SWE > 0;
#     pioggia = P - neve (la regola del composito orario, max(P-SWE,0) fuori
#     dalla maschera, perde il 3,57% del totale in celle miste);
#   * 85 frame -> 15 giorni utili (29/12 23 h, 30/12-12/01 pieni, 13/01 1 h
#     omesso perche' < 6 h).
#
# Il WebP giornaliero usa il token ``YYYY-MM-DDT00:00Z`` come ETICHETTA del
# giorno locale (NON e' l'inizio della finestra: la finestra e' 00-24 locali,
# cioe' giorno-1 23Z -> giorno 23Z). Il manifest della variabile e sectors.json
# dichiarano finestra, ore coperte e giorni parziali.
# --------------------------------------------------------------------------- #
PRECIP_SNOW_DAILY_ID = "__precip_snow_daily"
PRECIP_SNOW_DAILY_TZ = "Europe/Rome"
PRECIP_SNOW_DAILY_SCHEMA = "meteorisk.precip_snow_daily/1"
PRECIP_SNOW_DAILY_RAIN_SCALE = "precipitation_24h"
PRECIP_SNOW_DAILY_SNOW_SCALE = "snow_solid"
PRECIP_SNOW_DAILY_SNOW_MIN_MM = 0.05
PRECIP_SNOW_DAILY_MIN_HOURS = 6.0
PRECIP_SNOW_DAILY_STEP_EARLY_H = 3.0
PRECIP_SNOW_DAILY_STEP_LATE_H = 6.0
PRECIP_SNOW_DAILY_STEP_SWITCH_LEAD_H = 144.0
DAILY_SECTORS = ("Nord", "Centro Tirreno", "Centro Adriatico", "Sud",
                 "Sicilia", "Sardegna")
DAILY_SECTOR_REGIONS = {
    "Nord": frozenset({"Valle d'Aosta", "Piemonte", "Lombardia",
                       "Trentino-Alto Adige", "Veneto",
                       "Friuli-Venezia Giulia", "Liguria", "Emilia-Romagna"}),
    "Centro Tirreno": frozenset({"Toscana", "Umbria", "Lazio"}),
    "Centro Adriatico": frozenset({"Marche", "Abruzzo", "Molise"}),
    "Sud": frozenset({"Campania", "Puglia", "Basilicata", "Calabria"}),
    "Sicilia": frozenset({"Sicilia"}),
    "Sardegna": frozenset({"Sardegna"}),
}
GEOGRAPHY_DIR = os.path.normpath(os.path.join(HERE, os.pardir, os.pardir,
                                              "data", "geography"))
_GEO_CACHE: dict = {}


def is_daily_composite(var) -> bool:
    """True for the daily-accumulation composite: rendered by the post-pass,
    NEVER per frame."""
    comp = composite_def(var)
    return bool(comp and comp.get("kind") == "precip_snow_daily")


def _tzinfo(name=PRECIP_SNOW_DAILY_TZ):
    """ZoneInfo del fuso; ripiego dichiarato UTC+1 se manca tzdata."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(str(name))
    except Exception:
        return _dt.timezone(_dt.timedelta(hours=1),
                            "%s-fallback" % name)


def _aware_elapsed_hours(a, b) -> float:
    """Ore reali fra due datetime aware (converte in UTC: con lo stesso
    tzinfo Python sottrarrebbe i wall-clock)."""
    return ((b.astimezone(_dt.timezone.utc)
             - a.astimezone(_dt.timezone.utc)).total_seconds() / 3600.0)


def parse_valid_time_utc(value):
    """``2026-12-29T03:00Z`` -> datetime UTC (None se non parsabile)."""
    s = str(value or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        t = _dt.datetime.fromisoformat(s)
        if t.tzinfo is None:
            t = t.replace(tzinfo=_dt.timezone.utc)
        return t.astimezone(_dt.timezone.utc)
    except ValueError:
        return None


def local_day_overlaps(start_utc, end_utc, tz_name=PRECIP_SNOW_DAILY_TZ):
    """Ripartisce ``[start_utc, end_utc)`` fra i giorni civili locali.

    Ritorna ``[(date_iso, overlap_hours)]`` in ordine cronologico; le ore sono
    REALI (conversione UTC, giorni DST da 23/25 h corretti).
    """
    if start_utc is None or end_utc is None or end_utc <= start_utc:
        return []
    tz = _tzinfo(tz_name)
    cur = start_utc.astimezone(tz)
    end = end_utc.astimezone(tz)
    parts = []
    guard = 0
    while cur < end and guard < 1000:
        guard += 1
        nxt = _dt.datetime.combine(cur.date() + _dt.timedelta(days=1),
                                   _dt.time(0, 0), tzinfo=tz)
        seg_end = end if end < nxt else nxt
        hours = _aware_elapsed_hours(cur, seg_end)
        if hours > 0.0:
            parts.append((cur.date().isoformat(), hours))
        cur = seg_end
    return parts


def local_day_hours(date_iso, tz_name=PRECIP_SNOW_DAILY_TZ) -> float:
    """Ore reali del giorno civile locale (24, 23 o 25 ai cambi d'ora)."""
    tz = _tzinfo(tz_name)
    d = _dt.date.fromisoformat(str(date_iso))
    a = _dt.datetime.combine(d, _dt.time(0, 0), tzinfo=tz)
    b = _dt.datetime.combine(d + _dt.timedelta(days=1), _dt.time(0, 0),
                             tzinfo=tz)
    return _aware_elapsed_hours(a, b)


def ecmwf_step_hours(t_utc, ref_utc=None, prev_utc=None) -> float:
    """Durata del passo ECMWF IFS che termina a ``t_utc``: 3 h fino a T+144,
    poi 6 h (verificato: ``precipitation_6h`` = somma esatta degli ultimi 6 h).
    Senza ``ref_utc`` ricade sulla differenza dal frame precedente."""
    if t_utc is None:
        return 0.0
    if ref_utc is not None:
        lead = (t_utc - ref_utc).total_seconds() / 3600.0
        if lead > 0.0 and abs(lead - round(lead)) < 1e-6:
            if lead <= PRECIP_SNOW_DAILY_STEP_SWITCH_LEAD_H + 1e-9:
                return PRECIP_SNOW_DAILY_STEP_EARLY_H
            return PRECIP_SNOW_DAILY_STEP_LATE_H
    if prev_utc is not None:
        d = (t_utc - prev_utc).total_seconds() / 3600.0
        if d > 0.0:
            return d
    return 0.0


def precip_snow_step_hours(t_utc, ref_utc=None, prev_utc=None,
                           domain=None) -> float:
    """Durata del passo che termina a ``t_utc`` per il dominio ``domain``.

    * ``ecmwf_ifs025``: regola storica ``ecmwf_step_hours`` (3 h fino a T+144,
      poi 6 h; verificata sul manifest live 2026-12-30: 3 h a 3..144 h, 6 h da
      150 a 360 h);
    * gli altri domini: la differenza REALE fra il ``valid_time`` corrente e il
      precedente del manifest (la precipitazione del frame e' l'accumulo di
      quell'intervallo). Misurato sui manifest live 2026-12-30:
      dwd_icon_eu 1 h fino a T+78 poi 3 h (81..120); dwd_icon 1 h (1..70);
      dwd_icon_d2 1 h (1..48); meteofrance_arpege_world025 1 h fino a T+48 poi
      3 h (51..72). Applicare la tabella ECMWF darebbe 3 h a ogni passo 1 h
      (accumulo triplo, errato).
    Senza frame precedente (manifest che non parte da T+0) e dominio non ECMWF
    il passo non e' deducibile: ritorna 0 -> il frame viene saltato, nessun
    accumulo inventato.
    """
    if t_utc is None:
        return 0.0
    dom = str(domain or "").strip()
    if dom == "ecmwf_ifs025":
        return ecmwf_step_hours(t_utc, ref_utc, prev_utc)
    if prev_utc is not None:
        d = (t_utc - prev_utc).total_seconds() / 3600.0
        if d > 0.0:
            return d
    return 0.0


def precip_snow_daily_step(precip, swe, snow_fraction, t850=None, t500=None,
                           z1000=None, z850=None, z500=None, threshold=0.5,
                           offset_m=500.0):
    """Campi di UN PASSO per l'accumulo giornaliero (griglia sorgente).

    * ``valid`` booleana: cella con ``precipitation`` finita. Fuori dominio
      (NaN) -> False: la cella NON entra negli accumuli ne' nei settori come
      "0 mm" (per DWD ICON-D2 la griglia nativa a rombo lascia NaN fuori
      dominio, ~15,6% del crop italia; misurato: maschera NaN identica per
      tutti gli 8 campi). Una cella con P valida e SWE NaN resta valida come
      prima (SWE -> 0, niente neve, P tutta pioggia);
    * ``precip`` = precipitazione del passo (mm), NaN/negativi -> 0;
    * ``snow_step`` = SWE dove ``snow_fraction >= threshold`` e SWE > 0;
    * ``rain_step`` = ``precip - snow_step`` (conservativa: rain+snow = P);
    * ``snow_mask`` booleana; ``snow_level`` = FL - offset (NaN se indefinita
      o se la cella non e' valida).

    I 5 campi di pressione (``t850, t500, z1000, z850, z500``) sono
    OPZIONALI: se uno manca (None) la quota neve non e' calcolabile e
    ``snow_level`` e' NaN su tutte le celle, mentre pioggia/neve/maschera
    restano invariati (caso ncep_gfs013: "solo accumulo, senza quota").
    """
    p_raw = np.asarray(precip, dtype=np.float64)
    sw_raw = np.asarray(swe, dtype=np.float64)
    valid = np.isfinite(p_raw)
    p = np.where(valid & (p_raw > 0.0), p_raw, 0.0)
    sw = np.where(valid & (sw_raw > 0.0), sw_raw, 0.0)
    sf = np.asarray(snow_fraction, dtype=np.float64)
    sf = np.where(valid & np.isfinite(sf), sf, 0.0)
    mask = valid & (sf >= float(threshold)) & (sw > 0.0)
    snow = np.where(mask, sw, 0.0)
    rain = p - snow
    has_levels = not any(x is None for x in (t850, t500, z1000, z850, z500))
    if not has_levels:
        snow_level = np.full(p_raw.shape, np.nan, dtype=np.float64)
    else:
        snow_level = snow_level_grid(t850, t500, z1000, z850, z500, offset_m)
        snow_level = np.where(valid, snow_level, np.nan)
    return {"precip": p, "snow_step": snow, "rain_step": rain,
            "snow_mask": mask, "snow_level": snow_level, "valid": valid,
            # True = i 5 campi di pressione c'erano in QUESTO passo (anche se
            # la formula puo' dare NaN cella per cella); False = frame senza
            # quota (proxy companion mancante): livello non calcolabile.
            "has_snow_level": bool(has_levels)}


def _new_day_accumulator(shape):
    inf = np.full(shape, np.inf, dtype=np.float64)
    return {
        "rain": np.zeros(shape, dtype=np.float64),
        "snow": np.zeros(shape, dtype=np.float64),
        "ptotal": np.zeros(shape, dtype=np.float64),
        "hours": 0.0,
        # Ore del giorno con dato VALIDO per cella (celle NaN/fuori dominio
        # restano a 0: non diventano "nessuna neve").
        "hours_valid": np.zeros(shape, dtype=np.float64),
        "steps": [],
        "snow_mask": np.zeros(shape, dtype=bool),
        "snow_min_sl": inf.copy(),
        "snow_sl_undefined": np.zeros(shape, dtype=bool),
        "sl_min": inf.copy(),
        "max_rate": np.zeros(shape, dtype=np.float64),
        "max_snow_rate": np.zeros(shape, dtype=np.float64),
        # Copertura quota neve dei passi di QUESTO giorno (dominio con quota
        # companion, es. GFS013 da GFS025): quanti passi avevano i 5 campi e
        # quali valid_times ne erano privi.
        "steps_quota_ok": 0,
        "steps_quota_missing": 0,
        "no_quota_steps": [],
    }


def accumulate_precip_snow_daily(steps, tz_name=PRECIP_SNOW_DAILY_TZ,
                                 min_day_hours=PRECIP_SNOW_DAILY_MIN_HOURS):
    """Accumula i passi ``(valid_time, step_h, campi_di_precip_snow_daily_step)``
    per giorno civile ``tz_name`` con ripartizione a sovrapposizione oraria.

    Ritorna ``{"tz", "days": {date: accumulatore}, "omitted": [...]}``. I giorni
    con meno di ``min_day_hours`` ore coperte (es. l'1 h finale del 13/01 nel run
    completo) sono OMESSI e dichiarati in ``omitted``.

    Per i domini con quota companion (frame senza i 5 campi di pressione) i
    passi con ``has_snow_level: False`` restano nell'accumulo pioggia/neve ma
    NON contribuiscono alla quota: ``days[d]["steps_quota_ok"]``,
    ``steps_quota_missing``, ``no_quota_steps`` e in cima
    ``snow_level_missing_valid_times`` / ``steps_with_snow_level`` /
    ``steps_without_snow_level`` dichiarano la copertura. I passi sintetici
    senza la chiave ``has_snow_level`` valgono come quota presente (storico).
    """
    days = {}
    missing_vts = []
    n_steps_sl = 0
    n_steps_no_sl = 0
    for item in steps:
        vt, step_h, f = item
        t = parse_valid_time_utc(vt)
        try:
            sh = float(step_h)
        except (TypeError, ValueError):
            continue
        if t is None or not np.isfinite(sh) or sh <= 0.0:
            continue
        has_sl = bool(f.get("has_snow_level", True))
        if has_sl:
            n_steps_sl += 1
        else:
            n_steps_no_sl += 1
            if vt not in missing_vts:
                missing_vts.append(vt)
        t0 = t - _dt.timedelta(hours=sh)
        for day, ov in local_day_overlaps(t0, t, tz_name):
            w = ov / sh
            if w <= 0.0:
                continue
            D = days.get(day)
            if D is None:
                shape = np.asarray(f["precip"]).shape
                D = days[day] = _new_day_accumulator(shape)
            if has_sl:
                D["steps_quota_ok"] += 1
            else:
                D["steps_quota_missing"] += 1
                if vt not in D["no_quota_steps"]:
                    D["no_quota_steps"].append(vt)
            p = np.asarray(f["precip"], dtype=np.float64)
            snow_step = np.asarray(f["snow_step"], dtype=np.float64)
            sl = np.asarray(f["snow_level"], dtype=np.float64)
            mask = np.asarray(f["snow_mask"], dtype=bool)
            # ``valid`` assente (passi sintetici storici) = tutte le celle valide.
            v_raw = f.get("valid")
            vmask = None if v_raw is None else np.asarray(v_raw, dtype=bool)
            fin = np.isfinite(sl)
            rain_step = np.asarray(f["rain_step"], dtype=np.float64)
            if vmask is None:
                D["hours_valid"] += ov
            else:
                D["hours_valid"] += ov * vmask
                p = np.where(vmask, p, 0.0)
                snow_step = np.where(vmask, snow_step, 0.0)
                rain_step = np.where(vmask, rain_step, 0.0)
                mask = vmask & mask
                fin = fin & vmask
            D["rain"] += w * rain_step
            D["snow"] += w * snow_step
            D["ptotal"] += w * p
            D["hours"] += ov
            D["steps"].append([vt, round(ov, 3)])
            D["snow_mask"] |= mask
            D["snow_min_sl"] = np.minimum(
                D["snow_min_sl"], np.where(mask & fin, sl, np.inf))
            D["snow_sl_undefined"] |= (mask & ~fin)
            D["sl_min"] = np.minimum(D["sl_min"],
                                     np.where(fin, sl, np.inf))
            D["max_rate"] = np.maximum(D["max_rate"],
                                       np.where(p > 0.0, p / sh, 0.0))
            D["max_snow_rate"] = np.maximum(
                D["max_snow_rate"], np.where(snow_step > 0.0, snow_step / sh, 0.0))
    kept = {}
    omitted = []
    for day in sorted(days):
        D = days[day]
        exp = local_day_hours(day, tz_name)
        D["expected_hours"] = exp
        D["complete"] = bool(D["hours"] >= exp - 1e-6)
        D["partial"] = not D["complete"]
        if D["hours"] < float(min_day_hours) - 1e-9:
            omitted.append({"date": day,
                            "hours_covered": round(float(D["hours"]), 3),
                            "reason": "hours_covered<%g" % float(min_day_hours)})
            continue
        kept[day] = D
    return {"tz": tz_name, "days": kept, "omitted": omitted,
            "snow_level_missing_valid_times": sorted(missing_vts),
            "steps_with_snow_level": n_steps_sl,
            "steps_without_snow_level": n_steps_no_sl}


# --- geografia per i settori (stesse 6 macro-aree ITALIA_AREAS del client) --- #
def _ring_contains(ring, x, y):
    c = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > y) != (yj > y)) and (
                x < (xj - xi) * (y - yi) / (yj - yi + 1e-30) + xi):
            c = not c
        j = i
    return c


def _poly_contains(part, x, y):
    if not part:
        return False
    if not _ring_contains(part[0], x, y):
        return False
    for hole in part[1:]:
        if _ring_contains(hole, x, y):
            return False
    return True


def _load_dem():
    """DEM 0,02 gradi (orography_it_0p05.json): (array metri, grid)."""
    if "dem" in _GEO_CACHE:
        return _GEO_CACHE["dem"]
    path = os.path.join(GEOGRAPHY_DIR, "orography_it_0p05.json")
    with open(path, "r", encoding="utf-8-sig") as fh:
        o = json.load(fh)
    g = o["grid"]
    enc = o["encoding"]
    raw = lzma.decompress(base64.b64decode(o["elevations_m"]))
    arr = (np.frombuffer(raw, dtype=np.uint8)
           .reshape(int(g["ny"]), int(g["nx"])).astype(np.float64)
           * float(enc.get("scale_m", 1.0)))
    _GEO_CACHE["dem"] = (arr, g)
    return _GEO_CACHE["dem"]


def _italy_geography():
    """Poligoni provinciali con bbox -> indice settore; caricati una volta."""
    if "sectors" in _GEO_CACHE:
        return _GEO_CACHE["sectors"]
    regions_path = os.path.join(GEOGRAPHY_DIR, "regions_data.json")
    geo_path = os.path.join(GEOGRAPHY_DIR, "province_italiane.geojson")
    with open(regions_path, "r", encoding="utf-8-sig") as fh:
        regions = json.load(fh)
    with open(geo_path, "r", encoding="utf-8-sig") as fh:
        gj = json.load(fh)
    region_to_sector = {}
    for sec in DAILY_SECTORS:
        for reg in DAILY_SECTOR_REGIONS[sec]:
            region_to_sector[reg] = DAILY_SECTORS.index(sec)
    sig_to_sector = {}
    for item in regions or []:
        if isinstance(item, dict) and item.get("sigla"):
            sig_to_sector[item["sigla"]] = region_to_sector.get(item.get("region"))
    polys = []
    for feat in (gj.get("features") or []):
        props = feat.get("properties") or {}
        sec_idx = sig_to_sector.get(props.get("SIGLA"))
        if sec_idx is None:
            continue
        geom = feat.get("geometry") or {}
        t = geom.get("type")
        c = geom.get("coordinates") or []
        parts = [c] if t == "Polygon" else (c if t == "MultiPolygon" else [])
        for part in parts:
            if not part or not part[0]:
                continue
            ring = part[0]
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            polys.append(((min(xs), min(ys), max(xs), max(ys)), part, sec_idx))
    _GEO_CACHE["sectors"] = polys
    return polys


def _ring_contains_vec(ring, xs, ys):
    """Versione vettoriale di ``_ring_contains`` su vettori di punti.

    Stessa formula, stesso verso, stesso epsilon (+1e-30 sul denominatore):
    risultati identici alla versione per-punto, ~50x piu' veloce.
    """
    c = np.zeros(xs.shape, dtype=bool)
    if not ring:
        return c
    xj, yj = float(ring[-1][0]), float(ring[-1][1])
    for p in ring:
        xi, yi = float(p[0]), float(p[1])
        if yi != yj:
            m = (yi > ys) != (yj > ys)
            if m.any():
                c ^= m & (xs < (xj - xi) * (ys - yi)
                          / (yj - yi + 1e-30) + xi)
        xj, yj = xi, yi
    return c


def _poly_contains_vec(part, xs, ys):
    """Versione vettoriale di ``_poly_contains`` (anello esterno meno buchi)."""
    if not part:
        return np.zeros(xs.shape, dtype=bool)
    inside = _ring_contains_vec(part[0], xs, ys)
    for hole in part[1:]:
        inside &= ~_ring_contains_vec(hole, xs, ys)
    return inside


def italy_sector_geometry(cgrid, with_dem=True):
    """Griglia settori (int16, -1 = non Italia) + DEM media per cella.

    Il punto di ogni cella e' il centro (lat, lon) del grid del crop ``italia``;
    dentro i poligoni delle province italiane -> provincia -> regione -> macro-area
    (le stesse 6 di ``ITALIA_AREAS`` nel client: 220/87/44/96/44/42 = 533 celle
    sul crop ECMWF 0.25).

    Implementazione VETTORIALE (2026-12-30, per il multimodello): stessa logica
    (primo poligono che contiene il punto, buchi esclusi) e stessi numeri della
    versione per-cella (verificato: griglia int16 e DEM bit-identiche su
    ecmwf 49x43, icon_eu 194x172, icon 97x86, D2 crop 606x202 e D2 completa
    606x536; DEM: immagine integrale su valori uint8*20 esatti), ma ~50x piu'
    veloce: D2 completa 536x606 = 325.000 celle in ~1,3 s contro ~66 s.
    ``with_dem=False`` salta la DEM (serve solo ai totali di copertura).
    """
    key = (int(cgrid["nx"]), int(cgrid["ny"]),
           round(float(cgrid["latMin"]), 4), round(float(cgrid["lonMin"]), 4),
           round(float(cgrid["dx"]), 4), round(float(cgrid["dy"]), 4),
           bool(with_dem))
    cached = _GEO_CACHE.get("grid", {}).get(key)
    if cached is not None:
        return cached
    polys = _italy_geography()
    ny, nx = int(cgrid["ny"]), int(cgrid["nx"])
    dy, dx = float(cgrid["dy"]), float(cgrid["dx"])
    lats = float(cgrid["latMin"]) + np.arange(ny, dtype=np.float64) * dy
    lons = float(cgrid["lonMin"]) + np.arange(nx, dtype=np.float64) * dx
    grid = np.full((ny, nx), -1, dtype=np.int16)
    for (x0, y0, x1, y1), part, sec in polys:
        i0 = int(np.searchsorted(lons, x0, side="left"))
        i1 = int(np.searchsorted(lons, x1, side="right"))
        j0 = int(np.searchsorted(lats, y0, side="left"))
        j1 = int(np.searchsorted(lats, y1, side="right"))
        if i1 <= i0 or j1 <= j0:
            continue
        sub = grid[j0:j1, i0:i1]
        un = sub == -1
        if not un.any():
            continue
        jj, ii = np.nonzero(un)
        inside = _poly_contains_vec(part, lons[i0 + ii], lats[j0 + jj])
        if inside.any():
            sub[jj[inside], ii[inside]] = sec
    zmean = None
    if with_dem:
        dem, g = _load_dem()
        dny, dnx = int(g["ny"]), int(g["nx"])
        lat0 = float(g["lat0"])
        lon0 = float(g["lon0"])
        dlat = float(g["dlat"])
        dlon = float(g["dlon"])
        ii_sum = np.zeros((dny + 1, dnx + 1), dtype=np.float64)
        ii_sum[1:, 1:] = np.cumsum(np.cumsum(dem, axis=0), axis=1)
        iy0 = np.maximum(0, np.rint((lats - 0.125 - lat0)
                                    / dlat).astype(np.int64))
        iy1 = np.minimum(dny, np.rint((lats + 0.125 - lat0)
                                      / dlat).astype(np.int64))
        ix0 = np.maximum(0, np.rint((lons - 0.125 - lon0)
                                    / dlon).astype(np.int64))
        ix1 = np.minimum(dnx, np.rint((lons + 0.125 - lon0)
                                      / dlon).astype(np.int64))
        Y0 = np.clip(iy0, 0, dny)[:, None]
        Y1 = np.clip(iy1, 0, dny)[:, None]
        X0 = np.clip(ix0, 0, dnx)[None, :]
        X1 = np.clip(ix1, 0, dnx)[None, :]
        ok = (iy1[:, None] > iy0[:, None]) & (ix1[None, :] > ix0[None, :])
        sums = (ii_sum[Y1, X1] - ii_sum[Y0, X1]
                - ii_sum[Y1, X0] + ii_sum[Y0, X0])
        cnt = (Y1 - Y0) * (X1 - X0)
        zmean = np.where(ok, sums / np.where(cnt > 0, cnt, 1), 0.0)
    out = (grid, zmean, lats, lons)
    _GEO_CACHE.setdefault("grid", {})[key] = out
    return out


def _round_or_none(value, nd=1):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return round(f, nd)


ITALIA_REGION_BBOX = REGIONS["italia"]


def _grid_covers_italia(cgrid, tol=1e-6):
    """True se la griglia del crop copre TUTTO il bbox della regione italia."""
    lat_min = float(cgrid["latMin"])
    lon_min = float(cgrid["lonMin"])
    dy = float(cgrid["dy"])
    dx = float(cgrid["dx"])
    ny = int(cgrid["ny"])
    nx = int(cgrid["nx"])
    lat_max = lat_min + (ny - 1) * dy
    lon_max = lon_min + (nx - 1) * dx
    r_lat_min, r_lon_min, r_lat_max, r_lon_max = ITALIA_REGION_BBOX
    # Il bordo del bbox regionale cade fra due pixel-centri (es. 47.2 con
    # dy=0.0625 -> ultimo centro 47.1875): "copre" se il centro successivo
    # (lat_max + dy) supera gia' il bordo, cioe' non esiste una riga/colonna
    # della regione fuori dal crop. Vale nei DUE versi: anche sotto il bordo
    # inferiore il primo centro del crop puo' cadere fino a dy sopra il bordo
    # purche' il centro precedente (lat_min - dy) sia gia' fuori regione
    # (es. ncep_gfs013 dx/dy 0.117: primo centro 36.6092, precedente 36.4920
    # < 36.5; con la vecchia regola asimmetrica il crop GFS013 risultava
    # incomplete pur contenendo TUTTE le righe/colonne della regione, e la
    # griglia "completa" ricalcolata era identica al crop).
    return (lat_min - dy <= r_lat_min + tol
            and lon_min - dx <= r_lon_min + tol
            and lat_max + dy >= r_lat_max - tol
            and lon_max + dx >= r_lon_max - tol)


def daily_domain_coverage(cgrid, sector_grid):
    """Copertura del dominio sulla regione italia, alla SUA risoluzione.

    Blocco ``domain_coverage`` di sectors.json:
      * ``complete`` True se il crop copre l'intero bbox italia (ecmwf_ifs025,
        dwd_icon_eu, dwd_icon, meteofrance_arpege_world025): i totali per
        settore sono quelli del crop;
      * ``complete`` False (dwd_icon_d2: il crop italia si ferma a 43,18N e la
        griglia nativa a rombo lascia NaN fuori dominio): i totali per settore
        sono calcolati sulla griglia italia COMPLETA (36.5..47.2N /
        6.5..18.6E) alla STESSA risoluzione del dominio, e
        ``sector_cells_outside_bbox`` dice quante celle del settore sono fuori
        dal crop. Le celle fuori dominio / NaN non vengono mai lette come
        "nessuna neve": le righe senza celle osservate hanno ``outside_domain``
        e statistiche ``null``.
    """
    counts = {s: int((sector_grid == i).sum())
              for i, s in enumerate(DAILY_SECTORS)}
    out = {
        "complete": bool(_grid_covers_italia(cgrid)),
        "grid": {"nx": int(cgrid["nx"]), "ny": int(cgrid["ny"]),
                 "latMin": float(cgrid["latMin"]),
                 "lonMin": float(cgrid["lonMin"]),
                 "dx": float(cgrid["dx"]), "dy": float(cgrid["dy"])},
        "sector_cells_in_region": dict(counts),
    }
    if out["complete"]:
        out["sector_cells_total"] = dict(counts)
        out["sector_cells_outside_bbox"] = {s: 0 for s in DAILY_SECTORS}
    else:
        lat_min = float(cgrid["latMin"])
        lon_min = float(cgrid["lonMin"])
        dy = float(cgrid["dy"])
        dx = float(cgrid["dx"])
        r_lat_min, r_lon_min, r_lat_max, r_lon_max = ITALIA_REGION_BBOX
        full_lat_min = lat_min - math.floor(
            (lat_min - r_lat_min) / dy + 1e-6) * dy
        full_ny = int(math.floor(
            (r_lat_max - full_lat_min) / dy + 1e-6)) + 1
        full_lon_min = lon_min - math.floor(
            (lon_min - r_lon_min) / dx + 1e-6) * dx
        full_nx = int(math.floor(
            (r_lon_max - full_lon_min) / dx + 1e-6)) + 1
        full_cg = {"nx": full_nx, "ny": full_ny,
                   "latMin": round(full_lat_min, 10),
                   "lonMin": round(full_lon_min, 10),
                   "dx": dx, "dy": dy}
        full_grid, _z, _la, _lo = italy_sector_geometry(full_cg,
                                                        with_dem=False)
        totals = {s: int((full_grid == i).sum())
                  for i, s in enumerate(DAILY_SECTORS)}
        out["full_grid"] = full_cg
        out["sector_cells_total"] = totals
        out["sector_cells_outside_bbox"] = {
            s: max(0, totals[s] - counts[s]) for s in DAILY_SECTORS}
    out["sectors_outside_bbox"] = [
        s for s in DAILY_SECTORS
        if out["sector_cells_total"][s] > 0
        and out["sector_cells_in_region"][s] == 0]
    out["sectors_partial_bbox"] = [
        s for s in DAILY_SECTORS
        if 0 < out["sector_cells_outside_bbox"][s]
        < out["sector_cells_total"][s]]
    out["rule"] = (
        "celle_totali = griglia italia completa (36.5..47.2N, 6.5..18.6E) alla "
        "risoluzione del dominio; celle_in_regione = celle nel crop del "
        "dominio; cells_observed = celle con dato valido (non NaN); "
        "coverage_fraction = cells_observed / cells_total; outside_domain = "
        "nessuna cella osservata nel settore (statistiche null, mai 0 = "
        "nessuna neve)")
    return out


def build_daily_sector_document(acc, sector_grid, dem_mean, lats, lons,
                                reference_time=None, run_id=None, domain=None,
                                region="italia", tz_name=PRECIP_SNOW_DAILY_TZ,
                                files=None, snow_threshold=0.5,
                                offset_m=500.0, coverage=None,
                                snow_level_available=True,
                                snow_level_source="same_frame",
                                snow_level_resolution_deg=None,
                                snow_level_regridded=False):
    """Documento ``sectors.json``: per ogni giorno e ciascuna delle 6 aree, la
    quota neve piu' bassa dove il modello da' neve (alt. DEM della cella piu'
    bassa con neve + quota FL-500 li'), neve/pioggia accumulate, intensita' max.

    Righe per TUTTI i giorni x 6 settori (campi neve null se non nevica).
    ``coverage`` (da ``daily_domain_coverage``) dichiara la copertura del
    dominio: celle fuori dominio/NaN (D2) NON sono "nessuna neve" -> la riga
    ha ``outside_domain: true`` e statistiche ``null``; le celle con dato
    valido (``hours_valid > 0``) sono l'unica base delle statistiche.

    Quota neve per-giorno (domini con quota companion, es. ncep_gfs013 da
    ncep_gfs025): se il giorno ha almeno un passo con i 5 campi di pressione
    (``D["steps_quota_ok"] > 0``) la quota si calcola su quei passi; la riga
    porta ``snow_level_available``, ``snow_level_partial`` (true se qualche
    passo del giorno era senza quota) e ``snow_level_null_reason``
    (``None``, oppure ``"gfs025_frame_missing"`` se NESSUN passo del giorno
    aveva la quota, oppure ``"no_pressure_level_fields"`` se il dominio non
    ha proprio una sorgente quota). In cima al documento:
    ``snow_level_available`` (almeno un giorno con quota),
    ``snow_level_source`` (``"same_frame"`` o ``"ncep_gfs025"``),
    ``snow_level_resolution_deg``, ``snow_level_regridded``,
    ``snow_level_partial``, ``snow_level_missing_valid_times``,
    ``snow_level_missing_days``, ``snow_level_days_without_data``,
    ``snow_level_steps_with_quota`` / ``snow_level_steps_without_quota``.
    ``snow_level_available=False`` (capability) mantiene il caso storico
    "nessuna sorgente quota": null_reason ``no_pressure_level_fields``.
    Accumuli, celle, ``max_*`` e ``snow_min_altitude_m`` (DEM della cella
    piu' bassa con neve, NON deriva dai livelli di pressione) sono sempre
    calcolati; i campi ``sl_*`` e ``snow_cells_sl_undefined`` sono ``null``
    quando il giorno non ha quota (mai 0 = "nessuna neve"/"quota definita").
    """
    capability = bool(snow_level_available)
    days_sorted = sorted(acc["days"])
    doc_days = []
    rows = []
    day_flags = {}
    files = files or {}
    counts = {s: int((sector_grid == i).sum())
              for i, s in enumerate(DAILY_SECTORS)}
    if coverage is None:
        coverage = {
            "complete": True,
            "sector_cells_in_region": dict(counts),
            "sector_cells_total": dict(counts),
            "sector_cells_outside_bbox": {s: 0 for s in DAILY_SECTORS},
            "sectors_outside_bbox": [],
            "sectors_partial_bbox": [],
            "rule": "griglia del crop (nessuna informazione di copertura)",
        }
    totals = coverage.get("sector_cells_total") or counts
    outside_bbox = coverage.get("sector_cells_outside_bbox") or {}
    for day in days_sorted:
        D = acc["days"][day]
        exp = float(D.get("expected_hours") or local_day_hours(day, tz_name))
        finfo = files.get(day) or {}
        # Copertura quota del giorno: le chiavi steps_quota_ok/missing esistono
        # per gli accumulatori reali; in quelli sintetici storici (assenti) il
        # giorno vale come "quota presente" se il dominio ha capability.
        _q_ok = D.get("steps_quota_ok")
        _q_miss = D.get("steps_quota_missing")
        if _q_ok is None and _q_miss is None:
            day_sl_avail = capability
            day_sl_partial = False
            day_missing_steps = []
        else:
            _q_ok = int(_q_ok or 0)
            _q_miss = int(_q_miss or 0)
            day_sl_avail = bool(capability and _q_ok > 0)
            day_sl_partial = bool(capability and _q_ok > 0 and _q_miss > 0)
            day_missing_steps = list(D.get("no_quota_steps") or [])
        day_reason = (None if day_sl_avail else
                      (PRECIP_SNOW_NO_LEVEL_REASON if not capability
                       else PRECIP_SNOW_QUOTA_MISSING_REASON))
        day_flags[day] = (day_sl_avail, day_sl_partial, day_missing_steps)
        doc_days.append({
            "date": day,
            "token": finfo.get("valid_time") or ("%sT00:00Z" % day),
            "file": finfo.get("file") or ("%sT0000.webp" % day),
            "hours_covered": round(float(D["hours"]), 2),
            "expected_hours": round(exp, 2),
            "partial": bool(D["partial"]),
            "steps": list(D["steps"]),
            "snow_level_available": day_sl_avail,
            "snow_level_partial": day_sl_partial,
            "snow_level_missing_steps": day_missing_steps,
        })
        rain = np.maximum(D["rain"], 0.0)
        snow = D["snow"]
        sl_snow = D["snow_min_sl"]
        hours_day = float(D["hours"])
        hv = D.get("hours_valid")
        if hv is None:
            full_mask = np.ones(snow.shape, dtype=bool)
            obs_mask = full_mask
        else:
            hv = np.asarray(hv, dtype=np.float64)
            full_mask = hv >= hours_day - 1e-6
            obs_mask = hv > 1e-6
        for si, sector in enumerate(DAILY_SECTORS):
            m = (sector_grid == si)
            n_cells = int(m.sum())
            total = int(totals[sector]) if sector in totals else n_cells
            out_bbox = int(outside_bbox.get(sector, max(0, total - n_cells)))
            observed_mask = m & obs_mask
            n_obs = int(observed_mask.sum())
            n_full = int((m & full_mask).sum())
            n_partial = int((observed_mask & ~full_mask).sum())
            outside = bool(total > 0 and n_obs == 0)
            row = {
                "date": day,
                "sector": sector,
                "hours_covered": round(hours_day, 2),
                "partial": bool(D["partial"]),
                "cells": n_cells,
                "cells_total": total,
                "cells_observed": n_obs,
                "cells_observed_full": n_full,
                "cells_partial_data": n_partial,
                "cells_no_data": n_cells - n_obs,
                "cells_outside_domain": out_bbox,
                "coverage_fraction": (round(n_obs / float(total), 4)
                                      if total > 0 else None),
                "outside_domain": outside,
                "partial_domain": bool(total > 0 and 0 < n_obs < total),
                "null_reason": (("outside_domain" if n_cells == 0
                                 else "no_data") if outside else None),
                # Quota neve (FL-500) del giorno: flag per riga, distinto da
                # null_reason (che riguarda la copertura della riga).
                "snow_level_available": day_sl_avail,
                "snow_level_null_reason": day_reason,
                "snow_level_partial": day_sl_partial,
                "snow_cells": None,
                "rain_cells": None,
                "rain_mean_mm": None,
                "rain_mm_area_total": None,
                "snow_mm_area_total": None,
                "max_snow_mm": None,
                "max_rain_mm": None,
                "max_rate_mm_h": None,
                "max_snow_rate_mm_h": None,
                "snow_min_altitude_m": None,
                "snow_min_alt_lat": None,
                "snow_min_alt_lon": None,
                "sl_min_on_snow_m": None,
                "sl_med_on_snow_m": None,
                "sl_min_at_lowest_snow_cell_m": None,
                "lowest_snow_cell_dz_sl_minus_alt": None,
                "snow_cells_sl_undefined": None,
                "sl_min_sector_all_m": None,
            }
            if not outside:
                snow_here = observed_mask & (snow > 1e-6)
                rain_here = observed_mask & (rain > 1e-6)
                row["snow_cells"] = int(snow_here.sum())
                row["rain_cells"] = int(rain_here.sum())
                if day_sl_avail:
                    row["snow_cells_sl_undefined"] = 0
                if n_obs:
                    row["rain_mean_mm"] = _round_or_none(
                        float(rain[observed_mask].mean()), 2)
                    row["rain_mm_area_total"] = _round_or_none(
                        float(rain[observed_mask].sum()), 1)
                    row["snow_mm_area_total"] = _round_or_none(
                        float(snow[observed_mask].sum()), 1)
                    row["max_snow_mm"] = _round_or_none(
                        float(snow[observed_mask].max()), 1)
                    row["max_rain_mm"] = _round_or_none(
                        float(rain[observed_mask].max()), 1)
                    row["max_rate_mm_h"] = _round_or_none(
                        float(D["max_rate"][observed_mask].max()), 2)
                    row["max_snow_rate_mm_h"] = _round_or_none(
                        float(D["max_snow_rate"][observed_mask].max()), 2)
                    if day_sl_avail:
                        sla = D["sl_min"][observed_mask]
                        sla = sla[np.isfinite(sla)]
                        if sla.size:
                            row["sl_min_sector_all_m"] = int(
                                round(float(sla.min())))
                        row["snow_cells_sl_undefined"] = int(
                            (D["snow_sl_undefined"] & snow_here).sum())
                else:
                    # settore senza celle sulla griglia del crop (nessuna
                    # copertura nota: comportamento storico, totali a 0)
                    row["rain_mean_mm"] = 0.0
                    row["rain_mm_area_total"] = 0.0
                    row["snow_mm_area_total"] = 0.0
                    row["max_snow_mm"] = 0.0
                    row["max_rain_mm"] = 0.0
                    row["max_rate_mm_h"] = 0.0
                    row["max_snow_rate_mm_h"] = 0.0
                if snow_here.any():
                    zm = np.where(snow_here, dem_mean, np.inf)
                    jmin, imin = np.unravel_index(int(np.argmin(zm)),
                                                  zm.shape)
                    alt = float(dem_mean[jmin, imin])
                    row["snow_min_altitude_m"] = int(round(alt))
                    row["snow_min_alt_lat"] = round(float(lats[jmin]), 2)
                    row["snow_min_alt_lon"] = round(float(lons[imin]), 2)
                    if day_sl_avail:
                        vals = sl_snow[snow_here]
                        vals = vals[np.isfinite(vals)]
                        if vals.size:
                            row["sl_min_on_snow_m"] = int(
                                round(float(vals.min())))
                            row["sl_med_on_snow_m"] = int(
                                round(float(np.median(vals))))
                        vlow = float(sl_snow[jmin, imin])
                        if np.isfinite(vlow):
                            row["sl_min_at_lowest_snow_cell_m"] = int(
                                round(vlow))
                            row["lowest_snow_cell_dz_sl_minus_alt"] = int(
                                round(vlow - alt))
            rows.append(row)

    # Aggregati di documento sulla quota.
    avail_days = [d for d in days_sorted if day_flags[d][0]]
    partial_days = [d for d in days_sorted if day_flags[d][1]]
    missing_days = ([d for d in days_sorted if not day_flags[d][0]]
                    if capability else [])
    doc_sl_avail = bool(capability and avail_days)
    doc_reason = (None if doc_sl_avail else
                  (PRECIP_SNOW_NO_LEVEL_REASON if not capability
                   else PRECIP_SNOW_QUOTA_MISSING_REASON))
    has_gap = any(day_flags[d][1] or (capability and not day_flags[d][0])
                  for d in days_sorted)
    doc_sl_partial = bool(doc_sl_avail and has_gap)
    missing_vts = []
    if capability:
        _mv = set(acc.get("snow_level_missing_valid_times") or [])
        for d in days_sorted:
            _mv.update(day_flags[d][2])
        missing_vts = sorted(_mv)
    steps_ok = acc.get("steps_with_snow_level")
    steps_miss = acc.get("steps_without_snow_level")
    rule_txt = ("FL - %.0f m; per cella minimo fra i passi con neve del giorno; "
                "indefinita se T1000* <= 0 o nessun passaggio >0-><=0"
                % float(offset_m))
    if capability and snow_level_source and snow_level_source != "same_frame":
        rule_txt += ("; fonte: 5 campi di pressione %s (stesso modello, run e "
                     "valid_time corrispondenti) riproiettati bilineari %s "
                     "gradi sulla griglia del dominio"
                     % (snow_level_source,
                        ("%g" % float(snow_level_resolution_deg))
                        if snow_level_resolution_deg is not None else "?"))
    no_level_txt = (
        "non calcolabile: il dominio non pubblica i 5 campi di pressione "
        "(temperature_850/500hPa, geopotential_height_1000/850/500hPa); "
        "nessuna isolinea di quota neve e campi sl_* null "
        "(snow_level_null_reason=%s)" % PRECIP_SNOW_NO_LEVEL_REASON)
    doc = {
        "schema": PRECIP_SNOW_DAILY_SCHEMA,
        "generated_at": _utcnow_iso(),
        "timezone": tz_name,
        "window": "local_day",
        "snow_fraction_threshold": float(snow_threshold),
        "snow_level_offset_m": float(offset_m),
        "phase_rule": ("neve = SWE dove snow_fraction >= %.2f e SWE > 0; "
                       "pioggia = precipitation - neve (conservativa); "
                       "accumulo per sovrapposizione oraria del passo"
                       % float(snow_threshold)),
        "snow_level_available": doc_sl_avail,
        "snow_level_null_reason": doc_reason,
        "snow_level_source": snow_level_source,
        "snow_level_resolution_deg": snow_level_resolution_deg,
        "snow_level_regridded": bool(snow_level_regridded),
        "snow_level_partial": doc_sl_partial,
        "snow_level_missing_valid_times": missing_vts,
        "snow_level_missing_days": partial_days,
        "snow_level_days_without_data": missing_days,
        "snow_level_steps_with_quota": (
            int(steps_ok) if steps_ok is not None else None),
        "snow_level_steps_without_quota": (
            int(steps_miss) if steps_miss is not None else None),
        "snow_level_rule": rule_txt if capability else no_level_txt,
        "snow_min_altitude_rule": (
            "DEM media (orography_it_0p05.json) della cella piu' bassa con "
            "neve nel modello"
            + ("" if capability
               else " (non richiede i livelli di pressione)")),
        "domain_coverage": coverage,
        "sectors": list(DAILY_SECTORS),
        "sector_cell_counts": counts,
        "days": doc_days,
        "omitted_days": list(acc.get("omitted") or []),
        "rows": rows,
    }
    if reference_time:
        doc["reference_time"] = reference_time
    if run_id:
        doc["run_id"] = run_id
    if domain:
        doc["domain"] = domain
    if region:
        doc["region"] = region
    return doc


def read_daily_steps_from_frames(domain_dir, frames, crop, reference_time=None,
                                 threshold=0.5, offset_m=500.0,
                                 fields=None, domain=None):
    """Legge i frame ``.om`` del manifest (solo il crop Italia) e prepara i
    passi per ``accumulate_precip_snow_daily``.

    Il passo e' quello del modello: ``precip_snow_step_hours`` (ECMWF 3 h fino
    a T+144 poi 6 h; gli altri domini la differenza reale fra valid_time
    consecutivi del manifest: DWD 1 h, ICON-EU 1 h->3 h a T+78, ARPEGE 1 h->3 h
    a T+48). Un frame senza i campi (T+0) viene saltato ma la sua posizione
    temporale resta (lo step successivo e' calcolato dal frame precedente).

    Campi richiesti:
      * i 5 domini storici: TUTTI gli 8 campi (frame senza quota saltato);
      * ``ncep_gfs013`` (quota companion da ncep_gfs025, ``PRECIP_SNOW_QUOTA_
        OPTIONAL_DOMAINS``): SEMPRE i 3 campi di superficie; i 5 di pressione
        sono OPZIONALI per frame: se presenti si calcola la quota, altrimenti
        ``snow_level`` = NaN e il passo porta ``has_snow_level: False`` (la
        pioggia/neve del passo resta nell'accumulo, la copertura quota e'
        dichiarata a valle);
      * ``fields`` esplicito vince (required = fld).
    """
    comp = composite_def(PRECIP_SNOW_DAILY_ID) or {}
    if fields:
        fld = tuple(fields)
        required = fld
    elif domain is not None and precip_snow_quota_optional(domain):
        fld = tuple(comp.get("fields") or ()) or (
            PRECIP_SNOW_DAILY_SURFACE_FIELDS + PRECIP_SNOW_DAILY_LEVEL_FIELDS)
        required = PRECIP_SNOW_DAILY_SURFACE_FIELDS
    elif domain is not None:
        fld = precip_snow_daily_fields(domain)
        required = fld
    else:
        fld = tuple(comp.get("fields") or ())
        required = fld
    row0, row1 = int(crop["row0"]), int(crop["row1"])
    col0, col1 = int(crop["col0"]), int(crop["col1"])
    sl = (slice(row0, row1), slice(col0, col1))
    ref_utc = parse_valid_time_utc(reference_time) if reference_time else None
    ordered = sorted(
        [fr for fr in (frames or [])
         if isinstance(fr, dict) and fr.get("valid_time") and fr.get("file")],
        key=lambda fr: str(fr["valid_time"]))
    steps = []
    prev_utc = None
    for fr in ordered:
        vt = str(fr["valid_time"])
        t = parse_valid_time_utc(vt)
        if t is None:
            continue
        step_h = precip_snow_step_hours(t, ref_utc, prev_utc, domain=domain)
        prev_utc = t
        if step_h <= 0.0:
            continue
        path = os.path.join(domain_dir, str(fr["file"]))
        if not os.path.isfile(path):
            continue
        reader = OmFileReader(path)
        try:
            names = set(frame_array_names(reader))
            if not all(f in names for f in required):
                continue
            has_levels = all(f in names for f in PRECIP_SNOW_DAILY_LEVEL_FIELDS)
            arrs = {}
            read_names = list(required)
            if has_levels:
                for f in PRECIP_SNOW_DAILY_LEVEL_FIELDS:
                    if f not in read_names:
                        read_names.append(f)
            for f in read_names:
                child = reader.get_child_by_name(f)
                arrs[f] = np.asarray(child.read_array(sl), dtype=np.float64)
        finally:
            try:
                reader.close()
            except Exception:
                pass
        f = precip_snow_daily_step(
            arrs["precipitation"], arrs["snowfall_water_equivalent"],
            arrs["snow_fraction"],
            arrs.get("temperature_850hPa") if has_levels else None,
            arrs.get("temperature_500hPa") if has_levels else None,
            arrs.get("geopotential_height_1000hPa") if has_levels else None,
            arrs.get("geopotential_height_850hPa") if has_levels else None,
            arrs.get("geopotential_height_500hPa") if has_levels else None,
            threshold=threshold, offset_m=offset_m)
        steps.append((vt, step_h, f))
    return steps


def render_precip_snow_daily_pass(domain_dir, out_root, region, domain, run_id,
                                  frames, crop, scales, quality, lossless,
                                  method, reference_time=None, font_px=None,
                                  min_day_hours=PRECIP_SNOW_DAILY_MIN_HOURS,
                                  tz_name=PRECIP_SNOW_DAILY_TZ):
    """Post-pass del composito giornaliero ``__precip_snow_daily``.

    Scrive ``<out>/<region>/<domain>/runs/<run>/__precip_snow_daily/``:
    un WebP per giorno civile Europe/Rome (token ``YYYY-MM-DDT0000``),
    ``sectors.json`` (schema ``meteorisk.precip_snow_daily/1``) e ritorna i
    record per il manifest della variabile. Non scrive ``latest.json``: lo fa
    ``emit_manifests`` con l'unione dei record.

    Quota neve: per i domini con sorgente quota (i 5 storici con gli 8 campi
    nello stesso frame + ncep_gfs013 con i 5 campi proxy da ncep_gfs025) si
    disegnano le isolinee del giorno dove il giorno ha almeno un passo con
    quota. Per ncep_gfs013 la quota puo' essere PARZIALE (frame gfs025 in
    ritardo): ``snow_level_partial`` e ``snow_level_missing_valid_times``
    dichiarano i passi senza quota; un giorno senza quota non ha isolinee,
    ``sl_*`` null e ``snow_level_null_reason: "gfs025_frame_missing"``.
    """
    comp = COMPOSITE_VARS[PRECIP_SNOW_DAILY_ID]
    snow_cap = precip_snow_snow_level_available(domain)
    src_info = snow_level_source_info(domain)
    t0 = time.perf_counter()
    threshold = float(comp.get("snow_fraction_threshold", 0.5))
    offset_m = float(comp.get("snow_level_offset_m", 500.0))
    steps = read_daily_steps_from_frames(
        domain_dir, frames, crop, reference_time=reference_time,
        threshold=threshold, offset_m=offset_m, domain=domain)
    t_read = time.perf_counter()
    acc = accumulate_precip_snow_daily(steps, tz_name=tz_name,
                                       min_day_hours=min_day_hours)
    t_acc = time.perf_counter()
    _steps_ok = int(acc.get("steps_with_snow_level") or 0)
    _steps_miss = int(acc.get("steps_without_snow_level") or 0)
    _avail_any = bool(snow_cap and _steps_ok > 0)
    _null_reason = (None if _avail_any else
                    (PRECIP_SNOW_NO_LEVEL_REASON if not snow_cap
                     else PRECIP_SNOW_QUOTA_MISSING_REASON))
    base = {"records": [], "omitted": list(acc.get("omitted") or []),
            "sectors_doc": None, "sectors_bytes": 0, "webp_bytes": 0,
            "coverage": None, "steps": len(steps), "contour": {},
            "snow_level_available": _avail_any,
            "snow_level_null_reason": _null_reason,
            "snow_level_partial": bool(_avail_any and _steps_miss > 0),
            "snow_level_source": src_info["source_domain"],
            "snow_level_resolution_deg": src_info["resolution_deg"],
            "snow_level_regridded": src_info["regridded"],
            "snow_level_missing_valid_times": list(
                acc.get("snow_level_missing_valid_times") or []),
            "timings": {"read_s": round(t_read - t0, 3),
                        "accumulate_s": round(t_acc - t_read, 3),
                        "render_s": 0.0, "sectors_s": 0.0,
                        "total_s": round(t_acc - t0, 3)}}
    if not acc["days"]:
        return base
    lk_rain = make_lookup(scales, comp.get("palette") or comp["raster"],
                          "light")
    lk_snow = make_lookup(scales, comp["snow_scale"], "light")
    if lk_rain is None or lk_snow is None:
        raise RuntimeError(
            "scale mancanti per %s: %r / %r"
            % (PRECIP_SNOW_DAILY_ID, comp.get("palette"), comp["snow_scale"]))
    vdir = _theme_var_dir(out_root, region, domain, PRECIP_SNOW_DAILY_ID,
                          "light", run_id)
    os.makedirs(vdir, exist_ok=True)
    _prune_legacy_theme_dirs(out_root, region, domain, PRECIP_SNOW_DAILY_ID)
    resample = crop["resample"]
    cgrid = crop["grid"]
    cscale = crop["scale"]
    base_font = int(font_px or COMPOSITE_LABEL_FONT_PX)
    label_unit = str(comp.get("label_unit") or " m")
    records = []
    files_map = {}
    contour_tel = {}
    total_bytes = 0
    for day in sorted(acc["days"]):
        D = acc["days"][day]
        rain = np.maximum(D["rain"], 0.0).astype(np.float32)
        snow = np.maximum(D["snow"], 0.0).astype(np.float32)
        mask = (snow > PRECIP_SNOW_DAILY_SNOW_MIN_MM).astype(np.float32)
        r_out = resample(rain)
        s_out = resample(snow)
        m_out = resample(mask)
        rgba = np.where((m_out >= 0.5)[:, :, None], lk_snow(s_out),
                        lk_rain(r_out)).astype(np.uint8)
        day_stats = {}
        _dq_ok = D.get("steps_quota_ok")
        day_sl_avail = bool(snow_cap and (_dq_ok is None or int(_dq_ok) > 0))
        if day_sl_avail:
            sl_field = np.where(np.isfinite(D["sl_min"]), D["sl_min"], np.nan)
            if np.isfinite(sl_field).any():
                def _draw_ov(draw, ss, _sl=sl_field, _rgba=rgba, _st=day_stats):
                    _draw_snow_level_contours(
                        draw, _sl, cgrid, cscale, ss=ss, font_px=base_font,
                        bg_rgba=_rgba, label_unit=label_unit, stats=_st)

                rgba = _apply_overlay(rgba, _draw_ov)
        # Giorno senza quota (frame gfs025 mancanti): NESSUNA isolinea, il
        # raster pioggia/neve resta identico (stesse palette e soglie).
        token = "%sT00:00Z" % day
        fname = valid_time_to_filename(token) + ".webp"
        wpath = os.path.join(vdir, fname)
        size = save_webp(rgba, wpath, quality, lossless, method)
        total_bytes += size
        rec = {"file": fname, "valid_time": token, "bytes": size,
               "date": day,
               "hours_covered": round(float(D["hours"]), 2),
               "expected_hours": round(float(D["expected_hours"]), 2),
               "partial": bool(D["partial"])}
        records.append(rec)
        files_map[day] = rec
        contour_tel[day] = {
            "levels": len(day_stats.get("levels") or []),
            "labels": len(day_stats.get("labels") or []),
            "missing_levels": [int(x) for x in
                               (day_stats.get("missing_levels") or [])],
        }
    t_webp = time.perf_counter()
    sectors_doc = None
    sectors_bytes = 0
    coverage = None
    try:
        sector_grid, dem_mean, lats, lons = italy_sector_geometry(cgrid)
        coverage = daily_domain_coverage(cgrid, sector_grid)
        sectors_doc = build_daily_sector_document(
            acc, sector_grid, dem_mean, lats, lons,
            reference_time=reference_time, run_id=run_id, domain=domain,
            region=region, tz_name=tz_name, files=files_map,
            snow_threshold=threshold, offset_m=offset_m, coverage=coverage,
            snow_level_available=snow_cap,
            snow_level_source=src_info["source_domain"],
            snow_level_resolution_deg=src_info["resolution_deg"],
            snow_level_regridded=src_info["regridded"])
        write_json(os.path.join(vdir, "sectors.json"), sectors_doc)
        sectors_bytes = os.path.getsize(os.path.join(vdir, "sectors.json"))
    except Exception as exc:
        print("  ! %s: sectors.json non calcolato (%s)"
              % (PRECIP_SNOW_DAILY_ID, exc), file=sys.stderr)
        sectors_doc = None
    t_end = time.perf_counter()
    if sectors_doc is not None:
        sl_flags = {k: sectors_doc.get(k) for k in (
            "snow_level_available", "snow_level_null_reason",
            "snow_level_partial", "snow_level_missing_valid_times",
            "snow_level_missing_days", "snow_level_days_without_data",
            "snow_level_steps_with_quota", "snow_level_steps_without_quota")}
    else:
        sl_flags = {
            "snow_level_available": _avail_any,
            "snow_level_null_reason": _null_reason,
            "snow_level_partial": bool(_avail_any and _steps_miss > 0),
            "snow_level_missing_valid_times": list(
                acc.get("snow_level_missing_valid_times") or []),
            "snow_level_missing_days": [], "snow_level_days_without_data": [],
            "snow_level_steps_with_quota": _steps_ok,
            "snow_level_steps_without_quota": _steps_miss,
        }
    return {"records": records, "omitted": list(acc.get("omitted") or []),
            "sectors_doc": sectors_doc, "sectors_bytes": sectors_bytes,
            "webp_bytes": total_bytes, "coverage": coverage,
            "steps": len(steps), "contour": contour_tel,
            "snow_level_source": src_info["source_domain"],
            "snow_level_resolution_deg": src_info["resolution_deg"],
            "snow_level_regridded": src_info["regridded"],
            "timings": {"read_s": round(t_read - t0, 3),
                        "accumulate_s": round(t_acc - t_read, 3),
                        "render_s": round(t_webp - t_acc, 3),
                        "sectors_s": round(t_end - t_webp, 3),
                        "total_s": round(t_end - t0, 3)},
            **sl_flags}


# --------------------------------------------------------------------------- #
# Anomalie rispetto alla climatologia 1991-2020
#
# Tre variabili DERIVATE, come i compositi: non sono campi del frame, sono il
# campo del frame meno la norma del mese a cui il frame appartiene. Si calcolano
# sulla griglia SORGENTE, prima di ogni crop/resample, cosi' isolinee ed
# etichette (che qui non ci sono, vedi sotto) e pixels restano coerenti con il
# dato; il resample lavora su un'anomalia, non su due campi diversi.
#
# PERCHE' A 850 hPa E NON A 2 m (deciso, non ridiscutibile): a 2 m la
# climatologia eredita l'orografia del modello che l'ha prodotta (nodo NCEP a
# 45N/10E a ~770 m contro ~40 m del modello), e confrontare due temperature a 2
# m misura la differenza di quota. A 850 hPa il livello e' sopra il terreno in
# tutto il dominio e l'orografia non entra. MISURATO sul file: a 45N/10E
# gennaio 0,1 C a 850 hPa contro 1,9 C a 2 m; in 22-111 celle per mese i due
# campi differiscono di oltre +10 K (Groenlandia, rilievi), che e' esattamente
# il difetto che l'anomalia a 2 m erediterebbe.
#
# NIENTE ISOLINEE su queste mappe: le bande della scala divergente raccontano
# gia' la struttura (dove sta lo zero, quanto e' forte il lato caldo/freddo) e
# un'isolinea ogni N unita' su un campo rumoroso come l'anomalia a 850 hPa
# aggiunge inchiostro senza aggiungere informazione. ``ANOMALY_VARS`` non
# compare in ``CONTOUR_INTERVALS``, quindi il percorso delle isolinee non parte.
#
# SOLO ``europa`` e ``north``: la climatologia copre 20..90N / 70W..45E, che e'
# esattamente il bbox di ``europa`` e una parte di ``north``. Su ``italia`` e
# ``domain`` l'anomalia non si produce; se una regione fuori elenco la chiede,
# viene saltata senza errore (una riga di log per dominio, non per frame).
# Fuori dalla griglia della norma ``norm()`` restituisce None/NaN: quei pixel
# restano TRASPARENTI, perche' un colore li' sarebbe inventato.
# --------------------------------------------------------------------------- #
NORMALS_PATH = os.path.normpath(os.path.join(
    HERE, os.pardir, os.pardir, "data", "climate", "normals_1991_2020.json"))
NORMALS_SCHEMA = "meteorisk.climate.normals/1"
NORMALS_PERIOD = "1991-2020"

# ``palette_scale``: fattore applicato al valore SOLO per indicizzare la palette.
# L'anomalia di Z500 si calcola in METRI (il campo del frame e' in m) ma la scala
# ``geopotential_height_500hPa_anomaly`` e' in DAM (-24..+24): senza il fattore
# 0,1 tutte le anomalie oltre +-24 m finirebbero nell'ultima banda.
ANOMALY_VARS = {
    "temperature_850hPa_anomaly": {
        "source": "temperature_850hPa",
        "normals": "temperature_850hPa",
        "units": "degC",
        "palette_scale": 1.0,
    },
    "geopotential_height_500hPa_anomaly": {
        "source": "geopotential_height_500hPa",
        "normals": "geopotential_height_500hPa",
        "units": "m",
        "palette_scale": 0.1,
    },
    "pressure_msl_anomaly": {
        "source": "pressure_msl",
        "normals": "pressure_msl",
        "units": "hPa",
        "palette_scale": 1.0,
    },
}

# Regioni in cui l'anomalia si produce. ``italia`` e ``domain`` sono escluse per
# decisione di prodotto: la climatologia e' a 5 gradi, e a quella scala una
# mappa sull'Italia mostra piu' il rumore dell'interpolazione che il segnale.
ANOMALY_REGIONS = frozenset({"europa", "north"})


def anomaly_def(var):
    """Definition of an anomaly variable (``ANOMALY_VARS`` entry) or None."""
    try:
        return ANOMALY_VARS.get(var)
    except NameError:            # pragma: no cover - modulo incompleto
        return None


def anomaly_ready(var, present) -> bool:
    """True when the anomaly can be computed: its SOURCE field is in the frame.

    The anomaly variable is never a child of the frame (it is the frame's field
    minus the climatology), so a plain ``name in present`` test would drop it.
    """
    d = anomaly_def(var)
    if not d:
        return False
    try:
        names = set(present)
    except TypeError:
        return False
    return d["source"] in names


def load_normals(path: str | None = None) -> dict:
    """Read and VALIDATE ``normals_1991_2020.json`` once; return a spec dict.

    The spec is picklable on purpose (plain floats + numpy arrays): a worker
    process rebuilds the closure from it, exactly like ``_crop_spec`` does for
    the resamplers. Raises ``ValueError`` on anything that would make the norm
    meaningless (wrong schema, wrong cell count, a row that is not 12 months, a
    field with no values at all); a single ``null`` is NOT fatal -- it becomes
    NaN, i.e. that cell produces no anomaly (``null_reason`` in spirit) and the
    pixel stays transparent, which is the honest rendering of a missing norm.
    """
    p = path or NORMALS_PATH
    with open(p, "r", encoding="utf-8-sig") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict):
        raise ValueError("normals: radice non e' un oggetto")
    if doc.get("schema") != NORMALS_SCHEMA:
        raise ValueError("normals: schema %r (atteso %r)"
                         % (doc.get("schema"), NORMALS_SCHEMA))
    if doc.get("monthly") is not True or int(doc.get("months") or 0) != 12:
        raise ValueError("normals: attese 12 medie mensili (monthly=true, months=12)")
    grid = doc.get("grid")
    if not isinstance(grid, dict):
        raise ValueError("normals: blocco 'grid' mancante")
    try:
        lat0 = float(grid["lat0"])
        lon0 = float(grid["lon0"])
        step = float(grid["step"])
        n_lat = int(grid["n_lat"])
        n_lon = int(grid["n_lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("normals: griglia incompleta (%s)" % exc)
    if step <= 0.0 or n_lat < 2 or n_lon < 2:
        raise ValueError("normals: griglia non interpolabile (step=%r, %dx%d)"
                         % (step, n_lat, n_lon))
    n_cells = n_lat * n_lon
    if int(grid.get("n_cells", n_cells)) != n_cells:
        raise ValueError("normals: n_cells %r != %dx%d"
                         % (grid.get("n_cells"), n_lat, n_lon))
    fields = doc.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError("normals: 'fields' mancante o vuoto")
    out = {}
    holes = 0
    for name, entry in fields.items():
        rows = entry.get("values") if isinstance(entry, dict) else None
        if not isinstance(rows, list) or len(rows) != n_cells:
            raise ValueError("normals: %r ha %r righe (attese %d)"
                             % (name, len(rows) if isinstance(rows, list)
                                else type(rows).__name__, n_cells))
        arr = np.full((n_lat, n_lon, 12), np.nan, dtype=np.float64)
        for idx, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != 12:
                raise ValueError("normals: %r cella %d non ha 12 mesi"
                                 % (name, idx))
            i_lat, i_lon = divmod(idx, n_lon)
            for month, value in enumerate(row):
                if value is None:
                    holes += 1
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("normals: %r cella %d mese %d = %r"
                                     % (name, idx, month + 1, value))
                arr[i_lat, i_lon, month] = float(value)
        if not np.isfinite(arr).any():
            raise ValueError("normals: %r non ha nessun valore" % name)
        out[name] = arr
    return {
        "path": p,
        "schema": doc["schema"],
        "period": doc.get("period") or NORMALS_PERIOD,
        "lat0": lat0,
        "lon0": lon0,
        "step": step,
        "n_lat": n_lat,
        "n_lon": n_lon,
        "fields": out,
        "holes": holes,
    }


def normals_norm(spec: dict, field: str):
    """Bilinear ``norm(lat, lon, month)`` over the 5-degree climatology grid.

    Returns a callable: scalars in -> ``float`` (``None`` outside the grid),
    arrays in -> ``ndarray`` broadcast to the input shape with NaN outside.
    Outside the grid the answer is NOT extrapolated: the norm does not exist
    there, and a nearest-neighbour fill would paint a climatology the file does
    not contain.
    """
    values = spec["fields"][field]
    lat0, lon0, step = spec["lat0"], spec["lon0"], spec["step"]
    n_lat, n_lon = values.shape[0], values.shape[1]

    def norm(lat, lon, month):
        m = int(month) - 1
        if not 0 <= m < 12:
            raise ValueError("mese fuori 1..12: %r" % (month,))
        lat_arr = np.asarray(lat, dtype=np.float64)
        lon_arr = np.asarray(lon, dtype=np.float64)
        fy = (lat_arr - lat0) / step
        fx = (lon_arr - lon0) / step
        inside = ((fy >= 0.0) & (fy <= n_lat - 1)
                  & (fx >= 0.0) & (fx <= n_lon - 1))
        # [-2] perche' all'ultima riga l'interpolazione usa (i, i+1): sul bordo
        # alto ty=0 e il peso della riga fuori griglia e' nullo.
        iy = np.clip(np.floor(fy).astype(np.int64), 0, n_lat - 2)
        ix = np.clip(np.floor(fx).astype(np.int64), 0, n_lon - 2)
        ty = fy - iy
        tx = fx - ix
        out = ((1.0 - ty) * (1.0 - tx) * values[iy, ix, m]
               + ty * (1.0 - tx) * values[iy + 1, ix, m]
               + (1.0 - ty) * tx * values[iy, ix + 1, m]
               + ty * tx * values[iy + 1, ix + 1, m])
        out = np.where(inside, out, np.nan)
        if np.ndim(out) == 0:
            value = float(out)
            return value if np.isfinite(value) else None
        return out

    return norm


def anomaly_grid(arr, norm, grid: dict, month: int):
    """``field - climatology`` cell by cell on the SOURCE grid.

    ``grid`` is the engine ``out_grid`` of the frame (``latMin``/``lonMin`` are
    the CENTRES of the first row/column, row 0 = south), so the norm is
    evaluated exactly where the array's pixels are -- no half-cell shift.
    Returns float32 with NaN where the field or the norm is missing.
    """
    ny = int(grid["ny"])
    nx = int(grid["nx"])
    lats = float(grid["latMin"]) + np.arange(ny, dtype=np.float64) * float(grid["dy"])
    lons = float(grid["lonMin"]) + np.arange(nx, dtype=np.float64) * float(grid["dx"])
    base = norm(lats[:, None], lons[None, :], month)
    field = np.asarray(arr, dtype=np.float64)
    return (field - base).astype(np.float32)


def valid_time_month(valid_time) -> int:
    """Calendar month (1..12) of an ISO valid time ``YYYY-MM-DDTHH:MMZ``."""
    text = str(valid_time)
    try:
        month = int(text[5:7])
    except (TypeError, ValueError):
        raise ValueError("valid_time non interpretabile: %r" % (valid_time,))
    if not 1 <= month <= 12:
        raise ValueError("mese fuori 1..12 in valid_time %r" % (valid_time,))
    return month


# --------------------------------------------------------------------------- #
# Reprojection (latitude -> Web Mercator vertical spacing)
# --------------------------------------------------------------------------- #
def _merc_y(lat_deg: float) -> float:
    lat = max(-MERC_LAT_LIMIT, min(MERC_LAT_LIMIT, float(lat_deg)))
    return math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))


def _inv_merc_y(y: float) -> float:
    return math.degrees(2.0 * math.atan(math.exp(y)) - math.pi / 2.0)


def _upsample_factor(nx: int, ny: int, target: int, max_scale: int) -> int:
    """Integer upsampling factor for a grid, clamped to [1, max_scale]."""
    shorter = min(int(nx), int(ny))
    if shorter < 1 or target <= 0:
        return 1
    return max(1, min(int(max_scale), int(math.ceil(target / shorter))))


def fit_scale_to_width(nx: int, scale: int, max_w: int) -> int:
    """Fattore di upsampling piu' grande che tiene la larghezza <= ``max_w``.

    La larghezza di una regione e' ``(nx-1)*scale+1``: il fattore e' intero,
    quindi i valori ottenibili sono a scalini. Si scende di uno finche' la
    larghezza rientra, e MAI sotto 1 (sotto 1 si perderebbe il dato: la griglia
    sorgente e' il minimo, non un parametro). Un ``max_w`` piu' piccolo della
    larghezza a scala 1 viene quindi ignorato, e il chiamante puo' misurarlo.
    """
    scale = max(1, int(scale))
    if nx <= 1 or int(max_w) <= 0:
        return scale
    while scale > 1 and (int(nx) - 1) * scale + 1 > int(max_w):
        scale -= 1
    return scale


def resolve_upsample(args, nx: int, ny: int) -> int:
    """Resolve the per-crop upsampling factor from the parsed CLI arguments."""
    up = getattr(args, "upsample", "auto")
    if isinstance(up, str) and up.strip().lower() == "auto":
        return _upsample_factor(nx, ny, UPSAMPLE_TARGET,
                                int(getattr(args, "upsample_max", UPSCALE_MAX_DEFAULT)))
    try:
        return max(1, int(up))
    except (TypeError, ValueError):
        return 1


def mercator_out_rows(cgrid: dict, scale: int) -> int:
    """Rows of a SQUARE-PIXEL (Web Mercator) raster, columns unchanged.

    The columns are ``(nx-1)*scale+1`` and one column step spans
    ``radians(dx)/scale`` of Mercator x (longitude). The rows are the count that
    makes a row step span the SAME Mercator length, i.e. the output pixel is
    square in EPSG:3857 -- the aspect ``imageOverlay`` asks for. See
    ``REGION_PIXEL_ASPECT``.

    Returns ``(ny-1)*scale+1`` (the historical count) when the Mercator span
    cannot be computed, so a degenerate grid degrades to the old geometry
    instead of raising inside a render worker.
    """
    ny = int(cgrid["ny"])
    nx = int(cgrid["nx"])
    dx = float(cgrid["dx"])
    dy = float(cgrid["dy"])
    lat_min = float(cgrid["latMin"])
    lat_max = lat_min + (ny - 1) * dy
    scale = max(1, int(scale))
    historical = (ny - 1) * scale + 1
    if nx <= 1 or ny <= 1 or not (dx > 0.0) or not (dy > 0.0):
        return historical
    step_rad = math.radians(dx) / float(scale)
    try:
        span = _merc_y(lat_max) - _merc_y(lat_min)
    except ValueError:      # lat >= 90: Mercatore non definito (grid degenere)
        return historical
    if not (step_rad > 0.0) or not (span > 0.0) or not math.isfinite(span):
        return historical
    # Stesso passo verticale per colonna, in unita' Mercatore: si arrotonda una
    # volta sola (nessun accumulo di errore su migliaia di righe).
    return int(round(span / step_rad)) + 1


def build_row_resampler(grid: dict, scale: int = 1):
    """Return f(arr, categorical=False)->arr remapping rows to Mercator spacing.

    ``scale == 1`` is the historical row-only resampler: width stays ``nx``,
    height stays ``ny`` and the result is byte-identical. ``scale > 1``
    BILINEARLY interpolates the DATA VALUES onto an
    ``((nx-1)*scale+1, (ny-1)*scale+1)`` grid (Mercator rows, linear-lon
    columns) BEFORE the discrete breakpoint lookup, so band edges become smooth
    while every pixel still wears an EXACT palette color (never a blend). Fully
    vectorized with numpy.

    ``categorical=True`` switches BOTH axes (the row remap AND the ``scale``
    upsample) to NEAREST-NEIGHBOUR. Averaging is meaningless on a CODE: 3 and
    45 average to 24, a WMO code nobody issued, which the discrete breakpoint
    lookup then paints with the "undefined" gray -- the measured gray seams
    between two coloured zones. See ``CATEGORICAL_VARS``.

    NaN policy: a non-finite sample never gains a color. At ``scale > 1`` a
    pixel is emitted only when ALL of its bilinear source corners are finite;
    otherwise it is NaN (transparent). At ``scale == 1`` the historical two-tap
    rule is kept verbatim. On the categorical path a pixel is emitted only when
    its NEAREST source sample is finite.
    """
    ny = int(grid["ny"])
    nx = int(grid["nx"])
    dy = float(grid["dy"])
    lat_min = float(grid["latMin"])
    lat_north = lat_min + (ny - 1) * dy
    scale = max(1, int(scale))
    # Output row count. The historical value is ``(ny-1)*scale+1`` (one integer
    # factor on both axes). A region with a SQUARE-PIXEL aspect (``REGION_PIXEL_ASPECT``)
    # carries its own ``out_ny`` in the crop grid: the COLUMNS keep the exact
    # ``i*scale`` mapping (no horizontal interpolation is added) and only the
    # rows are redistributed on the Mercator axis, which is already a per-row
    # position lookup and therefore supports ANY row count.
    out_ny = max(1, int(grid.get("out_ny") or ((ny - 1) * scale + 1)))
    out_nx = (nx - 1) * scale + 1

    if scale <= 1:
        if ny <= 1 or out_ny <= 1:
            def resample_1_flat(arr: np.ndarray, categorical: bool = False) -> np.ndarray:
                return np.asarray(arr, dtype=np.float32).copy()
            return resample_1_flat
        my_south = _merc_y(lat_min)
        my_north = _merc_y(lat_north)
        span = my_north - my_south
        positions = np.empty(out_ny, dtype=np.float64)
        for r in range(out_ny):
            t = r / (out_ny - 1)
            lat = _inv_merc_y(my_north - t * span)
            positions[r] = (lat - lat_min) / dy
        r0 = np.clip(np.floor(positions).astype(np.int64), 0, ny - 1)
        r1 = np.clip(r0 + 1, 0, ny - 1)
        # Nearest source row: round-half-up, then clamp. Same pixel grid as the
        # two-tap remap (the output row centres do not move).
        nr = np.clip(np.floor(positions + 0.5).astype(np.int64), 0, ny - 1)
        w = (positions - r0)[:, None]

        def resample_1(arr: np.ndarray, categorical: bool = False) -> np.ndarray:
            a = np.asarray(arr, dtype=np.float32)
            if a.shape[0] != ny:
                raise ValueError("row count %d != grid ny %d" % (a.shape[0], ny))
            if categorical:
                return a[nr, :].astype(np.float32)
            top = a[r0, :]
            bot = a[r1, :]
            out = top * (1.0 - w) + bot * w
            fa = np.isfinite(top)
            fb = np.isfinite(bot)
            out = np.where(~fa & fb, bot, out)
            out = np.where(fa & ~fb, top, out)
            out = np.where(~fa & ~fb, np.float32(np.nan), out)
            return out.astype(np.float32)

        return resample_1

    out_nx = (nx - 1) * scale + 1
    col_pos = np.arange(out_nx, dtype=np.float64) / scale
    c0 = np.clip(col_pos.astype(np.int64), 0, nx - 1)
    c1 = np.clip(c0 + 1, 0, nx - 1)
    # Nearest source column/row for the categorical path (both axes).
    nc = np.clip(np.floor(col_pos + 0.5).astype(np.int64), 0, nx - 1)
    wc = (col_pos - c0).astype(np.float32)
    my_south = _merc_y(lat_min)
    my_north = _merc_y(lat_north)
    span = my_north - my_south
    row_pos = np.empty(out_ny, dtype=np.float64)
    for r in range(out_ny):
        t = r / (out_ny - 1)
        lat = _inv_merc_y(my_north - t * span)
        row_pos[r] = (lat - lat_min) / dy
    r0 = np.clip(np.floor(row_pos).astype(np.int64), 0, ny - 1)
    r1 = np.clip(r0 + 1, 0, ny - 1)
    nr = np.clip(np.floor(row_pos + 0.5).astype(np.int64), 0, ny - 1)
    wr = (row_pos - r0).astype(np.float32)
    wR0 = (1.0 - wr)[:, None]
    wR1 = wr[:, None]
    wC0 = (1.0 - wc)[None, :]
    wC1 = wc[None, :]
    one = np.float32(1.0)
    cover_eps = np.float32(1e-6)

    def resample_up(arr: np.ndarray, categorical: bool = False) -> np.ndarray:
        a = np.asarray(arr, dtype=np.float32)
        if a.shape[0] != ny or a.shape[1] != nx:
            raise ValueError("shape %r != grid (ny=%d, nx=%d)"
                             % (tuple(a.shape), ny, nx))
        if categorical:
            # NEAREST-NEIGHBOUR on both axes: a code is copied, never averaged.
            # The pixel is emitted only when that exact source sample is finite.
            return a[nr][:, nc].astype(np.float32)
        finite = np.isfinite(a)
        af = np.where(finite, a, np.float32(0.0))
        v00 = af[r0][:, c0]; v01 = af[r0][:, c1]
        v10 = af[r1][:, c0]; v11 = af[r1][:, c1]
        m00 = finite[r0][:, c0]; m01 = finite[r0][:, c1]
        m10 = finite[r1][:, c0]; m11 = finite[r1][:, c1]
        num = (v00 * wC0 + v01 * wC1) * wR0 + (v10 * wC0 + v11 * wC1) * wR1
        den = (m00 * wC0 + m01 * wC1) * wR0 + (m10 * wC0 + m11 * wC1) * wR1
        ok = den >= (one - cover_eps)
        safe = np.where(den > 0, den, one)
        out = np.where(ok, num / safe, np.float32(np.nan))
        return out.astype(np.float32)

    return resample_up


# --------------------------------------------------------------------------- #
# North-polar stereographic disc (optional `north` projection, 1.2.4.26)
#
# Used ONLY with ``--north-projection disc`` (default: the Mercator strip).
# The client's dedicated path does not exist yet, so the strip remains the
# published default; the disc is an opt-in experiment whose manifests carry
# explicit ``projection`` metadata.
#
# Convention: x = rho*sin(lon), y = rho*cos(lon) with row 0 at the TOP and
# y growing downwards -> Greenwich (0 deg) at the BOTTOM, east to the RIGHT,
# exactly like the client polar canvas (``fmPolarDrawOverlays`` uses
# ``point(lat, lon) = [cx + R*rho*sin(lon), cy + R*rho*cos(lon)]``).
# --------------------------------------------------------------------------- #
NORTH_DISC_EDGE_LAT = 20.0        # bordo del disco (lat del raggio massimo)
# The value the CLIENT reads: `fmRegionProjection` accepts only a STRING and
# normalises anything else to 'mercator' (which would reproject the already
# projected disc). The geometry lives in a separate `projection_meta` key.
POLAR_PROJECTION = "stereographic"


def polar_disc_geometry(size: int, edge_lat: float = NORTH_DISC_EDGE_LAT) -> dict:
    """Pixel -> (lat, lon) for a north-polar stereographic disc of ``size`` px.

    ``rho = tan((90-lat)/2) / tan((90-edge_lat)/2)`` is the stereographic radius
    normalised at the ``edge_lat`` circle (rho=1 on the border, rho=0 at the
    Pole). The mask is a HARD circle (alpha 0 outside; it is what the measured
    encode cost refers to). Returns arrays of shape ``(size, size)``.
    """
    size = max(2, int(size))
    c = (size - 1) * 0.5
    jj, ii = np.mgrid[0:size, 0:size]
    px = (ii - c) / c
    py = (jj - c) / c
    rho = np.hypot(px, py)
    cap = math.tan(math.radians((90.0 - float(edge_lat)) * 0.5))
    lat = 90.0 - 2.0 * np.degrees(np.arctan(rho * cap))
    lon = np.degrees(np.arctan2(px, py))
    return {
        "size": size,
        "center": c,
        "radius": c,
        "lat": lat,
        "lon": lon,
        "mask": rho <= 1.0 + 1e-9,
        "cap": cap,
    }


def polar_overlay_grid(size: int) -> dict:
    """``cgrid`` sentinel for the disc: sampled field and output are 1:1."""
    size = int(size)
    return {"nx": size, "ny": size, "dx": 1.0, "dy": 1.0,
            "latMin": 0.0, "lonMin": 0.0, "map": "identity"}


def polar_contour_grid(grid: dict, size: int, edge_lat: float) -> dict:
    """``cgrid`` for the disc isolines: SOURCE grid + polar projection metadata.

    Computing the contours on the source grid (e.g. 1440x281) instead of on the
    1000x1000 disc raster keeps the marching-squares cost identical to the
    strip (376k cells vs 1M) and projects every vertex with the exact
    stereographic formula, so the isolines stay the real model isolines.
    """
    cg = dict(grid)
    cg.update({"map": "polar", "size": int(size),
               "edge_lat": float(edge_lat)})
    return cg


def _project_polar(cgrid: dict, x, y):
    """Data-grid (col, row) -> disc pixel (px, py), stereographic projection."""
    size = int(cgrid["size"])
    c = (size - 1) * 0.5
    cap = math.tan(math.radians((90.0 - float(cgrid["edge_lat"])) * 0.5))
    lon = np.radians(float(cgrid["lonMin"]) + np.asarray(x) * float(cgrid["dx"]))
    lat = float(cgrid["latMin"]) + np.asarray(y) * float(cgrid["dy"])
    rho = np.tan(np.radians(np.clip(90.0 - lat, 0.0, 180.0)) * 0.5) / cap
    return c + c * rho * np.sin(lon), c + c * rho * np.cos(lon)


def polar_projection_meta(size: int, edge_lat: float, max_lat: float) -> dict:
    """Serialisable description of the disc published in ``latest.json``."""
    return {
        "type": "polar_stereographic",
        "center_lat": 90.0,
        "central_lon": 0.0,
        "lon_zero": "bottom",
        "lon_positive": "east",
        "edge_lat": float(edge_lat),
        "max_lat": float(max_lat),
        "size": int(size),
        "radius_px": (int(size) - 1) * 0.5,
        "formula": "rho = tan((90-lat)/2) / tan((90-edge_lat)/2)",
        "client_orientation": "Greenwich at bottom, east to the right "
                              "(fmPolarDrawOverlays canvas)",
    }


def projection_parts(value):
    """Return ``(projection_string, projection_meta)`` for a manifest value.

    The published shape (>= 1.2.4.30) is the STRING ``"stereographic"`` under
    ``projection`` plus the geometry under ``projection_meta``. The dict that
    the first disc builds wrote under ``projection`` is still accepted and
    split here, so ``--index-only`` heals such a branch instead of republishing
    an object the client silently ignores.
    """
    if isinstance(value, str):
        text = value.strip().lower()
        return (text or None), None
    if isinstance(value, dict):
        kind = str(value.get("type") or "").strip().lower()
        name = POLAR_PROJECTION if kind == "polar_stereographic" else None
        return name, dict(value)
    return None, None


def consensus_projection(entries):
    """``(projection, projection_meta)`` if EVERY entry declares the same value.

    This is the ``09f8158b`` rule, applied to the two lists the client covers as
    a block:

    * the DOMAINS of a region -- the region-level key is applied by
      ``fmRegionProjection`` to every domain of that region;
    * the RUNS of a domain -- ``domains.<dominio>.projection`` is used for EVERY
      run when the frame itself does not carry one, so a disc published from the
      newest run would paint the older Mercator strip as a disc.

    An entry that declares NOTHING does not agree: a missing value means
    ``"mercator"`` (the client default) and extending it to the other entries
    would be an invention. That is why an all-Mercator list produces no key at
    all -- the default is already ``mercator``. Only STRINGS count: an object
    (shape of the first disc builds) is not a value the client accepts.
    """
    values = set()
    metas = {}
    for entry in entries or ():
        if not isinstance(entry, dict):
            return None, None
        value = entry.get("projection")
        if not isinstance(value, str) or not value:
            return None, None
        values.add(value)
        meta = entry.get("projection_meta")
        if value not in metas and isinstance(meta, dict):
            metas[value] = meta
    if len(values) != 1:
        return None, None
    value = next(iter(values))
    return value, metas.get(value)


def build_polar_resampler(grid: dict, size: int,
                          edge_lat: float = NORTH_DISC_EDGE_LAT):
    """Return ``f(arr) -> (disc_field, mask)`` for the polar stereo disc.

    ``arr`` is the cropped source frame ``(ny, nx)`` (row 0 = south) on the
    domain grid; the output is ``(size, size)`` float32 with NaN outside the
    data coverage. Bilinear weights are precomputed once (the disc does not
    move); a pixel is emitted only when its four source corners are finite,
    the same NaN policy as the Mercator upsampler. ``categorical=True`` samples
    the NEAREST source pixel instead (a code must not be averaged). Longitudes
    are wrapped on global grids so the 180 deg seam is sampled from the
    opposite edge.
    """
    ny = int(grid["ny"])
    nx = int(grid["nx"])
    dxg = float(grid["dx"])
    dyg = float(grid["dy"])
    lat0 = float(grid["latMin"])
    lon0 = float(grid["lonMin"])
    lat_n = lat0 + (ny - 1) * dyg
    lon_e = lon0 + (nx - 1) * dxg

    geo = polar_disc_geometry(size, edge_lat)
    lat = geo["lat"]
    lon = geo["lon"]
    mask = geo["mask"]
    row = (lat - lat0) / dyg
    col = (lon - lon0) / dxg
    if (lon_e - lon0) > 359.0:
        # Global grid: 1440 columns (-180..179.75) need mod(nx); a 1441-column
        # grid (-180..180, duplicated endpoint) needs mod(nx-1).
        period = float(nx) if (nx - 1) * dxg < 360.0 - 1e-9 else float(nx - 1)
        col = np.mod(col, period)
    else:
        period = None
    row_ok = (row >= 0.0) & (row <= ny - 1 + 1e-9)
    if period is not None:
        # After mod() the column is ALWAYS inside [0, period): the historical
        # ``col <= nx-1`` test would reject the last cell strip (lon 179.75..
        # 180) and draw a transparent seam at the antimeridian.
        col_ok = np.ones(col.shape, dtype=bool)
    else:
        col_ok = (col >= 0.0) & (col <= nx - 1 + 1e-9)
    valid = mask & row_ok & col_ok
    r0 = np.clip(np.floor(row).astype(np.int64), 0, ny - 1)
    c0 = np.clip(np.floor(col).astype(np.int64), 0, nx - 1)
    r1 = np.clip(r0 + 1, 0, ny - 1)
    if period is not None:
        # The 180 deg seam must interpolate between the last and the first
        # column; clipping c1 to nx-1 would publish a visible 1-px seam.
        c1 = np.mod(c0 + 1, int(period)).astype(np.int64)
    else:
        c1 = np.clip(c0 + 1, 0, nx - 1)
    wr = (row - r0).astype(np.float32)
    wc = (col - c0).astype(np.float32)
    # Nearest sample for the CATEGORICAL path: a code is copied, never mixed.
    nr = np.clip(np.floor(row + 0.5).astype(np.int64), 0, ny - 1)
    if period is not None:
        nc = np.mod(np.floor(col + 0.5).astype(np.int64),
                    int(period)).astype(np.int64)
    else:
        nc = np.clip(np.floor(col + 0.5).astype(np.int64), 0, nx - 1)
    idx_nn = (nr * nx + nc).ravel()
    idx00 = (r0 * nx + c0).ravel()
    idx01 = (r0 * nx + c1).ravel()
    idx10 = (r1 * nx + c0).ravel()
    idx11 = (r1 * nx + c1).ravel()
    w00 = ((1.0 - wr) * (1.0 - wc)).ravel().astype(np.float32)
    w01 = ((1.0 - wr) * wc).ravel().astype(np.float32)
    w10 = (wr * (1.0 - wc)).ravel().astype(np.float32)
    w11 = (wr * wc).ravel().astype(np.float32)
    inside = valid.ravel()
    out_shape = (int(geo["size"]), int(geo["size"]))

    def resample_polar(arr, categorical: bool = False):
        a = np.asarray(arr)
        if a.shape[0] != ny or a.shape[1] != nx:
            raise ValueError("shape %r != grid (ny=%d, nx=%d)"
                             % (tuple(a.shape), ny, nx))
        flat = np.ascontiguousarray(a, dtype=np.float32).ravel()
        if categorical:
            # NEAREST-NEIGHBOUR (see build_row_resampler): the disc has the same
            # "code averaged into a nonexistent value" failure as the strip.
            vnn = flat[idx_nn]
            ok = inside & np.isfinite(vnn)
            out = np.where(ok, vnn, np.float32(np.nan))
            return out.astype(np.float32).reshape(out_shape), mask
        v00 = flat[idx00]
        v01 = flat[idx01]
        v10 = flat[idx10]
        v11 = flat[idx11]
        ok = (inside & np.isfinite(v00) & np.isfinite(v01)
              & np.isfinite(v10) & np.isfinite(v11))
        out = v00 * w00 + v01 * w01 + v10 * w10 + v11 * w11
        out = np.where(ok, out, np.float32(np.nan)).astype(np.float32)
        return out.reshape(out_shape), mask

    return resample_polar


# --------------------------------------------------------------------------- #
# Isolines (contours) and wind arrows baked into the WebP
#
# 1.2.4.13: il WebP pre-renderizzato non e' piu' "solo raster a bande": le
# isolinee (con il VALORE scritto sopra) e le frecce del vento sono
# INCAPSULATE nel WebP stesso. Il raster base NON viene mai risamplato: le
# isolinee/frecce sono disegnate su un layer RGBA separato (sovracampionato
# 2x, ridimensionato con LANCZOS) e poi composte per alpha: i pixel dove il
# layer e' completamente trasparente restano byte-identici al raster base.
# --------------------------------------------------------------------------- #
# Intervallo delle isolinee per variabile (unita' native). Tabella ALLINEATA
# alla densita' "fitta" del client (fmContourInterval): solo le variabili per
# le quali l'isolinea da' informazione (gradiente termico, umidita',
# pressione, geopotenziale, vento) ne ricevono. Le altre (nubi,
# precipitazioni, neve, weather_code, cape, freezing level) restano "raster a
# bande": le isolinee aggiungerebbero solo rumore.
CONTOUR_INTERVALS = {
    "temperature_2m": 1.0,
    "dew_point_2m": 1.0,
    # Etichette ogni 4°C come la carta T850 di Meteociel; mantiene una densità
    # leggibile sull'intero emisfero nord.
    "temperature_850hPa": 4.0,
    "temperature_500hPa": 2.0,
    "relative_humidity_2m": 5.0,
    "relative_humidity_850hPa": 5.0,
    "relative_humidity_700hPa": 5.0,
    "pressure_msl": 5.0,
    "surface_pressure": 5.0,
    "geopotential_height_500hPa": 40.0,
    "geopotential_height_850hPa": 40.0,
    "geopotential_height_1000hPa": 40.0,
    "wind_speed_10m": 2.0,
    "wind_speed_850hPa": 2.0,
    "wind_speed_300hPa": 2.0,
    "wind_gusts_10m": 2.0,
    # --- livello 10 hPa (~30-32 km; scale in color_scales.json) -------------
    # Scelte INGEGNERISTICHE dichiarate, non tarature: 4 degC separano le
    # isoterme della bassa stratosfera (T fra -95 e -20 degC), 80 m il
    # geopotenziale (Z10 fra ~29500 e ~33700 m), 5 m/s il getto (0..120 m/s).
    "temperature_10hPa": 4.0,
    "geopotential_height_10hPa": 80.0,
    "wind_speed_10hPa": 5.0,
}
CONTOUR_VARS = frozenset(CONTOUR_INTERVALS.keys())

# --------------------------------------------------------------------------- #
# CAMPI CATEGORICI (nessuna interpolazione: NEAREST-NEIGHBOUR)
#
# Un CODICE non e' una grandezza: la media di 3 e 45 e' 24, un codice WMO che
# nessun modello ha emesso. Il lookup a breakpoint dipinto con quella media
# finisce nella banda "non definito" (148,148,148) e produce le righe GRIGIE fra
# due zone di colore. MISURATO il 2026-10-26 sul frame reale dwd_icon_d2
# 2026-10-26T06Z: weather_code con la sola interpolazione dei valori aveva il
# 9,98 % di pixel non interi in `europa` (x1) e il 19,80 % in `italia` (x3), e
# 63.395 pixel grigi generati da un valore interpolato in Italia.
#
# PERCHE' UN ELENCO QUI E NON IN color_scales.json: il JSON NON dichiara la
# categoricita'. Tutte e 35 le scale hanno ``type: "breakpoint"``, compresa
# weather_code (45 bande discrete 0..99): il tipo descrive il LOOKUP, non la
# natura del campo. Quindi la lista e' esplicita qui, dichiarata, e una nuova
# variabile categorica si aggiunge con UNA riga. Chi aggiunge un nome deve
# verificare che la sua scala sia fatta di codici discreti: interpolarlo
# inventerebbe valori.
# --------------------------------------------------------------------------- #
CATEGORICAL_VARS = frozenset({
    "weather_code",   # codice WMO 0..99 (weather_code.light: 45 bande)
})


def is_categorical(var: str) -> bool:
    """True when ``var`` holds CODES: its resampling must be nearest-neighbour."""
    return var in CATEGORICAL_VARS

# Variabili di VELOCITA' del vento -> variabile di DIREZIONE (gradi, "da cui
# soffia") letta dallo STESSO frame .om. Le direzioni NON hanno color scale
# (quindi non generano un WebP proprio): servono solo alle frecce.
ARROW_VARS = {
    "wind_speed_10m": "wind_direction_10m",
    "wind_speed_850hPa": "wind_direction_850hPa",
    "wind_speed_300hPa": "wind_direction_300hPa",
    "wind_speed_10hPa": "wind_direction_10hPa",
}

# --------------------------------------------------------------------------- #
# TRATTEGGIO DELLA FASE SOLIDA DENTRO LE PRECIPITAZIONI
#
# La neve NON e' una mappa separata da confrontare a occhio con la pioggia: la
# fase solida e' un campo 0..1 che il motore gia' calcola e pubblica nello
# STESSO frame ``.om`` della precipitazione (``snow_fraction``,
# ``snow_fraction_6h`` = somma swe / somma precipitazione sulla finestra 6 h).
# Quando si rende una delle due variabili di precipitazione il renderer legge
# ANCHE quell'array dallo stesso frame e disegna un tratteggio SOPRA il raster
# e SOTTO isolinee/frecce (ordine: raster -> tratteggio -> isolinee -> frecce).
#
# Le soglie 0,5 e 0,8 sono una SCELTA DI PRODOTTO, non un dato del modello: il
# modello pubblica la FRAZIONE, non una classe di fase. Due livelli, diversi per
# COSTRUZIONE e non per densita': una sola famiglia di tratti ``/`` (50-80%) e
# un INCROCIO ``/`` + ``\`` (>= 80%). A 1,2 px di tratto un tratteggio singolo
# e una retina restano distinguibili anche dopo il fit a 560 px; due densita'
# della stessa famiglia no (diventano la stessa trama piu' o meno fitta).
#
# La spaziatura e' dichiarata in px SCHERMO e convertita in px IMMAGINE con il
# fattore di fit del pannello (``snow_hatch_geometry``): con una spaziatura
# fissa in px immagine la trama su una striscia larga (``north``, 2879 px
# mostrati a 0,26x) sarebbe ~2,7x troppo fitta e diventerebbe un velo grigio.
# --------------------------------------------------------------------------- #
SNOW_HATCH_SOURCE = {
    "precipitation": "snow_fraction",
    "precipitation_6h": "snow_fraction_6h",
}
SNOW_HATCH_LEVEL_LOW = 0.5         # f fra 0,5 e 0,8 -> una famiglia di tratti
SNOW_HATCH_LEVEL_HIGH = 0.8        # f >= 0,8 -> incrocio
SNOW_HATCH_SCREEN_SPACING_LOW = 11.0    # px SCHERMO, distanza perpendicolare
SNOW_HATCH_SCREEN_SPACING_HIGH = 12.0   # px SCHERMO (per famiglia dell'incrocio)
SNOW_HATCH_SCREEN_DASH_ON = 7.0    # px SCHERMO di tratto
SNOW_HATCH_SCREEN_DASH_OFF = 5.0   # px SCHERMO di vuoto (periodo 12 px)
SNOW_HATCH_SCREEN_WIDTH = 1.2      # px SCHERMO di larghezza del tratto
# Due tonalita' di inchiostro: quella scura e' la scelta di prodotto
# (rgb(15,23,42) alpha 150/255). Su un fondo SCURO (le bande blu della scala di
# precipitazione, che coprono la maggior parte delle celle bagnate) lo stesso
# inchiostro sparisce: li' si usa la tonalita' CHIARA con alpha piu' alto.
# MISURATO: con alpha 150/255 nessun colore raggiunge 3:1 sulle bande blu
# (massimo 2,65:1 con il bianco puro), che e' il motivo dell'alpha asimmetrico.
SNOW_HATCH_INK_DARK = (15, 23, 42)
SNOW_HATCH_INK_LIGHT = (241, 245, 249)
SNOW_HATCH_ALPHA_DARK = 150        # /255 (scelta di prodotto)
SNOW_HATCH_ALPHA_LIGHT = 190       # /255 (necessario per >= 3:1 sul blu scuro)
SNOW_HATCH_CONTRAST_TARGET = 3.0   # rapporto WCAG minimo fra tratto e fondo
# Scaletta di priorita' (ink, alpha): vince la PRIMA che raggiunge il target.
# L'alpha di prodotto 150/255 resta dove basta; sui toni medi saturi (ciano,
# verdi) nessun colore al 59% arriva a 3:1 e l'alpha scuro sale per gradi.
SNOW_HATCH_ALPHA_STEPS = (150, 190, 210, 235)
SNOW_HATCH_CONTRAST_LADDER = (
    (SNOW_HATCH_INK_DARK, SNOW_HATCH_ALPHA_DARK),
    (SNOW_HATCH_INK_LIGHT, SNOW_HATCH_ALPHA_LIGHT),
    (SNOW_HATCH_INK_DARK, SNOW_HATCH_ALPHA_STEPS[1]),
    (SNOW_HATCH_INK_DARK, SNOW_HATCH_ALPHA_STEPS[2]),
    (SNOW_HATCH_INK_DARK, SNOW_HATCH_ALPHA_STEPS[3]),
)
SNOW_HATCH_CHUNK_ROWS = 256        # righe per blocco (memoria di picco del pattern)

MAX_CONTOUR_LEVELS = 64           # cap sui livelli per variabile
LABEL_MIN_SPACING_PX = 110.0      # spaziatura minima fra le etichette
LABEL_FONT_PX = 12                # altezza del carattere (px di output), storico
LABEL_MIN_POLYLINE_PX = 60.0      # sotto questa lunghezza il livello non e' etichettato

# --- leggibilita' delle etichette a schermo (1.2.4.26) ---------------------
# Pannello mappa del client: #leaflet-map { height: 560px } e larghezza desktop
# misurata 1008-1382 px (fattore di visualizzazione 0.35-0.48 sulla striscia
# north di 2879 px). Si usa il caso PEGGIORE (0.35) per dimensionare il font.
PANEL_HEIGHT_PX = 560.0           # altezza CSS del pannello mappa
PANEL_WIDTH_PX_MIN = 1008.0       # 0.35 * 2879 (fit factor misurato, caso peggiore)
# Larghezza in px CSS del pannello mappa (1.2.4.32, per il tratteggio neve).
# MISURATA dal layout, non assunta: ``.container { max-width: 1200px;
# grid-template-columns: 1fr 400px; gap: 16px }`` -> colonna mappa 784 px, meno
# il padding di ``.map-card`` (14 px per lato) = 756 px; il pannello misura 754
# px (2 px di scrollbar). NON e' 1008 (quella e' la larghezza MINIMA desktop
# usata per il font delle etichette: 0,35 * 2879) ne' 1120 (valore usato in una
# misura precedente del tratteggio, che su ``europa`` e ``north`` dava una
# spaziatura a schermo di 7,4-7,5 px invece di 11, cioe' 1,5x troppo fitta).
PANEL_WIDTH_PX = 754.0            # px CSS del pannello mappa (fitBounds)

# Target di leggibilita' PROPRIO di una regione: (px di cifra a schermo, larghezza
# del pannello in px CSS). ``europa`` e' la regione la cui immagine e' cosi'
# larga da non stare nel pannello: il pannello MISURATO e' 754 px CSS
# (``PANEL_WIDTH_PX``) e il target di prodotto e' 8 px di cifra, non i 7 px
# storici che il modello assumeva su un pannello da 1008 px
# (``PANEL_WIDTH_PX_MIN`` = 0,35 * 2879, il caso peggiore della striscia north).
# Senza questa voce ``europa`` usciva a 7,06-7,10 px sul pannello reale.
REGION_LABEL_SCREEN = {"europa": (8.0, PANEL_WIDTH_PX)}
MIN_SCREEN_DIGIT_PX = 7.0         # altezza minima delle cifre a schermo
DIGIT_PROBE = "0123456789"        # testo di calibrazione (stesse cifre delle etichette)
LABEL_FONT_MAX_PX = 48            # tetto di sicurezza della ricerca del font

# --- cifre del DISCO polare (1.2.4.45) -------------------------------------
# Il disco non si legge con il modello dello strip: il client
# (``fmPolarPaintProjectedDisc``) lo dipinge con raggio ``0.48 * min(w, h)``
# del pannello e lato ``2*raggio*N/(N-1)`` (il cerchio rho=1 arriva a (N-1)/2
# dal centro, non a N/2). Con il pannello desktop MISURATO (754x560, quindi
# min = 560) e N=1000 il fattore immagine->schermo e'
# ``0.96 * 560 / 999 = 0,53814``. NON e' 0,56 (quello e' ``min(1008/N,
# 560/N)``, il fit dello strip Mercator) ne' 0,5376 (0,96*560/1000, che
# trascura il fattore N/(N-1)).
# Il modello storico portava il disco a 18 px: 13 px d'inchiostro x 0,53814 =
# 6,99 px a schermo (misurato sul WebP pubblicato, north/dwd_icon
# 2026-10-26T1200Z). Il minimo richiesto e' 10 px; la costante e' 10,5 perche'
# sul frame reale 29 px (20 px d'inchiostro -> 10,76 px) NON costa nemmeno una
# etichetta rispetto a 27 px (19 px -> 10,22 px): MISURATO 51 etichette e 0
# sovrapposizioni a 27, 29 e 51 a 29 (58 con 18 px, cioe' -7 = -12%), e 10,76
# px e' piu' vicino al riferimento di prodotto (Meteociel 11-12 px). Le altre
# regioni NON passano da qui.
DISC_SCREEN_FIT = 0.96            # lato del disco / min(pannello) = 2*0.48
DISC_MIN_SCREEN_DIGIT_PX = 10.5   # altezza minima delle cifre del disco a schermo
CONTOUR_LINE_WIDTH = 1.2          # px (come lo strokeStyle del client)
CONTOUR_ALPHA = 0.95              # opacita' delle isolinee (client: globalAlpha 0.95)
CONTOUR_FALLBACK_COLOR = (15, 23, 42, 191)    # rgba(15,23,42,0.75) - inchiostro
INK_COLOR = (15, 23, 42, 242)                 # rgba(15,23,42,0.95) - testo
HALO_COLOR = (255, 255, 255, 217)             # bianco alpha 0.85 - alone
ARROW_COLOR = (15, 23, 42, 191)               # rgba(15,23,42,0.75) - frecce
ARROW_STEP_PX = 26.0              # passo del reticolo delle frecce (px output)
ARROW_LEN_MIN = 7.0               # lunghezza minima della freccia (px)
ARROW_LEN_MAX = 20.0              # lunghezza massima della freccia (px)
ARROW_MIN_SPEED = 0.5             # sotto questa velocita' (m/s) nessuna freccia
ARROW_LINE_WIDTH = 1.4            # px (come lo strokeStyle del client)
ARROW_HEAD_RATIO = 0.45           # lunghezza della punta / lunghezza freccia
ARROW_HEAD_HALF_WIDTH_RATIO = 0.22
OVERLAY_SIZE_LIMIT = 1600         # sopra questo lato l'overlay non e' piu' 2x
OVERLAY_SIZE_LIMIT_LARGE = 3200
OVERLAY_SUPERSAMPLE_SMALL = 2.0
OVERLAY_SUPERSAMPLE_MEDIUM = 1.5
OVERLAY_SUPERSAMPLE_LARGE = 1.0
POLAR_OVERLAY_SUPERSAMPLE = 1.5   # disco 1000^2: 1.5x basta e costa 2,25 MP

# --------------------------------------------------------------------------- #
# VARIABILI COMPOSITE: una sola immagine da DUE campi dello stesso frame
#
# Il client chiedeva `__pressure_geopot` (FM_SYNTH_PRESSURE_GEOPOT) come raster
# Z500 con le isobare di MSL disegnate NEL BROWSER: per farlo scaricava il
# `.om` del frame. Qui la stessa carta si disegna una volta lato server e si
# pubblica come variabile a se', nella stessa cartella per-variabile del resto
# (`<regione>/<dominio>/runs/<run>/<var>/<VALID>.webp`), quindi passa dal
# percorso incrementale esistente con la chiave (regione, variabile, frame).
#
# Cosa disegna `__pressure_geopot`:
#   * raster  = `geopotential_height_500hPa` a colori (palette della variabile,
#     NESSUN valore scritto sopra: i colori bastano, richiesta di prodotto);
#   * sopra   = isobare di `pressure_msl` BIANCHE con il valore (995, 1000,
#     1005...) — bianche perche' il raster e' gia' colorato e l'inchiostro
#     notturno ci si perde dentro;
#   * intervallo 5 hPa su TUTTE le regioni, disco `north` compreso.
#
# Perche' 5 hPa anche sul disco (decisione di prodotto del 2026-10-26): la
# stessa carta deve leggersi allo stesso modo ovunque, e sul disco il colore
# del raster resta leggibile perche' le etichette del composito sono `strict`
# (nessun numero sopra un altro), non c'e' piu' il doppio strato disegnato dal
# client. Costo MISURATO sullo stesso frame (ecmwf_ifs025 2026-10-26T06Z, disco
# 1000 px, anelli contati con `contour_segments` + `_chain_segments`): 5 hPa ->
# 16 livelli, 1489 anelli; 8 hPa -> 9 livelli, 999 anelli; 10 hPa -> 8 livelli,
# 711 anelli. Il 10 hPa resta qui documentato perche' e' l'alternativa
# scartata: meno inchiostro, ma la carta perde 8 valori (restano 970..1040).
COMPOSITE_VARS = {
    "__pressure_geopot": {
        "raster": "geopotential_height_500hPa",
        "isobars": "pressure_msl",
        # Colori d'immagine (RGBA): bianco pieno con l'alpha storico delle isolinee.
        "isobar_color": (255, 255, 255, int(round(CONTOUR_ALPHA * 255.0))),
        # Contorno scuro sotto la linea bianca: senza, le isobare spariscono
        # sulle bande chiare della palette Z500 (255,255,134 -> luminanza 246
        # contro 255 del bianco). Il nucleo resta BIANCO.
        "isobar_casing": (15, 23, 42, 150),
        # Intervallo per regione (chiave `default` = tutte le altre).
        "isobar_interval": {"default": 5.0},
        # Le etichette del composito NON si accavallano: se un livello non ha
        # spazio, quel valore resta scritto dove c'e' posto invece di essere
        # incollato addosso a un altro numero (vedi `strict_labels`).
        "strict_labels": True,
    },
    # 1.3.1.15 - "Piogge previste": pioggia liquida (palette precipitation) +
    # neve solida (palette snow_solid, viola/lavanda) + isolinee di quota neve
    # (FL - 500 m) ogni 100 m (maggiori ogni 500 m, etichette garantite; fino
    # alla 1.3.2.16 erano ogni 500 m senza ripiego: l'etichetta piu' bassa
    # restava 1000/1500 m anche con quota 654 m) con etichette "NNNN m". Legge
    # gli 8 campi dallo stesso frame .om; domini in COMPOSITE_DOMAINS
    # (PRECIP_SNOW_COMPOSITE_DOMAINS, multimodello dal 2026-12-30), solo
    # regione italia.
    "__precip_snowlevel": {
        "kind": "precip_snowlevel",
        "raster": "precipitation",
        "fields": (
            "precipitation",
            "snowfall_water_equivalent",
            "snow_fraction",
            "temperature_850hPa",
            "temperature_500hPa",
            "geopotential_height_1000hPa",
            "geopotential_height_850hPa",
            "geopotential_height_500hPa",
        ),
        "snow_scale": "snow_solid",
        "snow_fraction_threshold": 0.5,
        "snow_level_offset_m": 500.0,
        "isobar_color": (255, 255, 255, int(round(CONTOUR_ALPHA * 255.0))),
        "isobar_casing": (15, 23, 42, 150),
        "isobar_interval": {"default": SNOW_LEVEL_STEP_M},
        "isobar_major_interval": SNOW_LEVEL_MAJOR_INTERVAL_M,
        "isobar_min_level": SNOW_LEVEL_MIN_M,
        "isobar_unit": "m",
        "label_unit": " m",
        "strict_labels": True,
        "level_rule": SNOW_LEVEL_POLICY,
        "extra_scales": ("snow_solid",),
        "digest_style": {
            "snow_fraction_threshold": 0.5,
            "snow_level_offset_m": 500.0,
            "isobar_interval": SNOW_LEVEL_STEP_M,
            "isobar_major_interval": SNOW_LEVEL_MAJOR_INTERVAL_M,
            "isobar_min_level": SNOW_LEVEL_MIN_M,
            "label_minor_font_px": SNOW_LEVEL_FONT_MINOR_PX,
            "label_major_font_px": SNOW_LEVEL_FONT_MAJOR_PX,
            "label_policy": SNOW_LEVEL_POLICY,
            "isobar_color": [255, 255, 255],
            "isobar_casing": [15, 23, 42, 150],
            "label_unit": " m",
        },
    },
    # 1.3.2.x - "Piogge previste" GIORNALIERO: un WebP per giorno civile
    # Europe/Rome (pioggia accumulata mm/24h con palette precipitation_24h,
    # neve accumulata mm con snow_solid, isolinee della quota neve minima del
    # giorno) + sectors.json (quota neve minima per le 6 macro-aree). NON si
    # disegna per frame: e' un post-pass (render_precip_snow_daily_pass) dopo
    # il ciclo dei frame; gate COMPOSITE_DOMAINS (PRECIP_SNOW_COMPOSITE_DOMAINS)
    # + regione italia. Percorso per dominio: <out>/<region>/<domain>/runs/
    # <run>/__precip_snow_daily/ (nessuna collisione fra domini).
    "__precip_snow_daily": {
        "kind": "precip_snow_daily",
        "raster": "precipitation",
        "palette": PRECIP_SNOW_DAILY_RAIN_SCALE,
        "fields": (
            "precipitation",
            "snowfall_water_equivalent",
            "snow_fraction",
            "temperature_850hPa",
            "temperature_500hPa",
            "geopotential_height_1000hPa",
            "geopotential_height_850hPa",
            "geopotential_height_500hPa",
        ),
        "snow_scale": PRECIP_SNOW_DAILY_SNOW_SCALE,
        "snow_fraction_threshold": 0.5,
        "snow_level_offset_m": 500.0,
        "isobar_color": (255, 255, 255, int(round(CONTOUR_ALPHA * 255.0))),
        "isobar_casing": (15, 23, 42, 150),
        "isobar_interval": {"default": SNOW_LEVEL_STEP_M},
        "isobar_major_interval": SNOW_LEVEL_MAJOR_INTERVAL_M,
        "isobar_min_level": SNOW_LEVEL_MIN_M,
        "isobar_unit": "m",
        "label_unit": " m",
        "strict_labels": True,
        "level_rule": SNOW_LEVEL_POLICY,
        "daily_timezone": PRECIP_SNOW_DAILY_TZ,
        "daily_window": "local_day",
        "daily_min_hours": PRECIP_SNOW_DAILY_MIN_HOURS,
        "daily_snow_min_mm": PRECIP_SNOW_DAILY_SNOW_MIN_MM,
        "extra_scales": ("snow_solid",),
        "digest_style": {
            "kind": "precip_snow_daily",
            "snow_fraction_threshold": 0.5,
            "snow_level_offset_m": 500.0,
            "rain_scale": PRECIP_SNOW_DAILY_RAIN_SCALE,
            "snow_scale": PRECIP_SNOW_DAILY_SNOW_SCALE,
            "snow_min_mm": PRECIP_SNOW_DAILY_SNOW_MIN_MM,
            "timezone": PRECIP_SNOW_DAILY_TZ,
            "isobar_interval": SNOW_LEVEL_STEP_M,
            "isobar_major_interval": SNOW_LEVEL_MAJOR_INTERVAL_M,
            "label_unit": " m",
            "phase_rule": "snow=SWE if sf>=0.5; rain=P-snow",
        },
    },
}

# Font delle etichette del composito (px di output). Il composito e' UNA sola
# carta: le isobare non le ridisegna piu' il client sopra il raster, quindi non
# c'e' piu' il doppio strato di numeri che imponeva i 12 px storici. Il minimo
# richiesto e' 7 px a schermo. MISURATO su questo host (`_font_digit_height`,
# Pillow del host): l'inchiostro delle cifre e' 0,667 x la dimensione nominale
# (12 -> 8 px, 15 -> 10 px, 16 -> 11 px, 18 -> 13 px).
#   * `europa` nel pannello vero (754 px CSS su 1121 px di immagine, fattore
#     0,673): 16 px nominali danno 11 px di inchiostro = 7,2 px a schermo ->
#     il minimo e' rispettato con 16 (con 12 storici erano 5,4 px, sotto).
#   * Il disco `north` resta al valore automatico (18), che a 538 px di
#     visualizzazione da' 12,7 px di inchiostro x 0,538 = 6,8 px: e' il valore
#     che il modello di `label_font_px` sceglie per stare sopra i 7 px, e 16 lo
#     abbasserebbe a 6,0 px.
COMPOSITE_LABEL_FONT_PX = 16
# Inversione dell'inchiostro delle etichette del composito: sotto
# `COMPOSITE_LABEL_DARK_BG_LUM` (luminanza media del raster sotto l'etichetta,
# scala 0-255) il testo diventa chiaro con alone scuro. Senza, i valori scritti
# sulle bande blu scure della palette Z500 restavano illeggibili (misurato il
# 2026-10-26 sull'immagine `europa` ridotta a 560 px: 970/980/985 non si
# leggevano, gli altri 8 valori si).
COMPOSITE_LABEL_DARK_BG_LUM = 110.0
COMPOSITE_LABEL_INK_ON_DARK = (250, 250, 250, 240)
COMPOSITE_LABEL_HALO_ON_DARK = (12, 18, 32, 220)
# Unita' delle isolinee del composito, scritta nel manifest della variabile.
COMPOSITE_ISOBAR_UNIT = "hPa"

# --------------------------------------------------------------------------- #
# PRIORITA' DELLA VISTA INIZIALE (solo ORDINE di lavoro, non contenuto)
#
# Il client apre le mappe su `temperature_2m` (`fmVariable` e
# `fmPickDefaultVar` in mri-light-*.html). Le variabili che la vista iniziale
# usa per prima sono le preferenze dichiarate DAL CLIENT:
#   ['temperature_2m', 'pressure_msl', 'precipitation', 'cloud_cover',
#    'geopotential_height_500hPa']
# piu' la voce composita "Pressione / Geopotenziale" (`__pressure_geopot`,
# raster Z500 + isobare MSL), che nella UI e' l'entry della pressione.
# Sono sei: T2m, precipitazione e pressione (le tre nominate dal prodotto) +
# nuvolosita', geopotenziale 500 hPa e composito.
#
# PERCHE' ESISTE: il renderer e' frame-major; senza questa lista i sei file
# della vista iniziale di un frame arrivano solo dopo TUTTE le variabili di
# quel frame. Qui i sei si renderizzano PRIMA, su tutti i frame disponibili,
# e vengono pubblicati subito (--priority-publish-seconds), poi il resto.
# L'ordine di scrittura non cambia un pixel: i nomi dei file sono deterministici
# e la verifica e' byte-identica (vedi REPORT.md).
INITIAL_VIEW_VARS = (
    "temperature_2m",
    "precipitation",
    "pressure_msl",
    "cloud_cover",
    "geopotential_height_500hPa",
    "__pressure_geopot",
)

# --------------------------------------------------------------------------- #
# STILE DEL COMPOSITO SUL DISCO POLARE (1.2.4.49) - nero su bianco
#
# Il disco emisferico era l'unica carta in cui etichette e isobare erano ENTRAMBE
# chiare: l'isobara bianca e il suo casing scuro, l'etichetta chiara con alone
# scuro sulle bande scure (inchiostro adattivo). Il risultato, a confronto con la
# carta emisferica di riferimento (Meteociel, disco ~772 px), era una carta in
# cui i numeri "si fondono" con il colore e le isobare con le coste.
#
# MISURE che hanno deciso i valori (frame reale dwd_icon 2026-10-27T12Z, disco
# 1000 px, composito __pressure_geopot, 49 etichette):
#   * etichette: 29 px di font = 20 px d'inchiostro = 2,0% del diametro; il
#     riferimento sta a 11-12 px su 772 px = 1,42-1,55%. Qui il target e' 1,40%
#     del diametro (-> 20 px di font = 14 px d'inchiostro su 1000 px), che a
#     614 px di diametro misurati a schermo da' 8,6 px d'inchiostro: sopra la
#     soglia di 8 px chiesta dal prodotto (sotto, si resta a 20 px). Il font del
#     disco per le ALTRE variabili (label_font_px(disc=True) = 29 px) non cambia,
#     e DISC_MIN_SCREEN_DIGIT_PX resta il minimo di quelle.
#   * inchiostro nero (17,17,17) e alone BIANCO di 2,5 px, sempre uguali: niente
#     inversione adattiva. L'alone e' un vero stroke di Pillow, non 8 copie
#     offsettate: a 2,5 px gli 8 offset lasciano buchi sui vertici.
#   * isobare NERE (17,17,17) 1,2 px su casing BIANCO 2,5 px alpha 150/255.
#     MISURATO sulle 31 bande della scala Z500: nessun inchiostro singolo puo'
#     stare sopra 4,5:1 su tutte (la scala va da (0,0,0) a (255,255,134)), quindi
#     il contrasto lo garantisce il casing: con alpha 150 il minimo locale
#     (max fra contrasto linea/fondo e linea/casing) e' 6,38:1 contro 5,02:1
#     della coppia precedente (bianco + casing scuro 150). Con alpha 0,5 il
#     minimo sarebbe 4,75 (sotto il 5,02 di partenza); a 0,588 e' 6,38.
#   * il tratteggio neve, le scale di colore, la proiezione e la geometria del
#     disco NON cambiano; italia/europa/domain e il composito in forma strip
#     restano byte-identici (lo stile nuovo e' scelto da `composite_style` solo
#     per `polar=True`).
# --------------------------------------------------------------------------- #
COMPOSITE_ISOBAR_INK = (17, 17, 17, 255)          # nero quasi pieno (isobare)
COMPOSITE_ISOBAR_CASING = (255, 255, 255, 150)    # bianco alpha 0,588 (misurato)
COMPOSITE_ISOBAR_CASING_PX = 2.5                  # larghezza TOTALE del casing
COMPOSITE_LABEL_INK = (17, 17, 17, 255)           # stesso nero delle isobare
COMPOSITE_LABEL_HALO = (255, 255, 255, 255)       # alone bianco pieno
COMPOSITE_LABEL_HALO_PX = 2.5                     # spessore dell'alone (px output)
COMPOSITE_DISC_INK_RATIO = 0.0140                 # inchiostro / diametro (Meteociel 1,42%)
COMPOSITE_DISC_SCREEN_REF_PX = 614.0              # diametro a schermo di riferimento
COMPOSITE_DISC_MIN_SCREEN_PX = 8.0                # minimo d'inchiostro a 614 px
# Stile applicato SOLO al composito del disco polare: le altre regioni
# (composito in forma strip compreso) usano ancora ``COMPOSITE_VARS``.
COMPOSITE_DISC_STYLE = {
    "isobar_color": COMPOSITE_ISOBAR_INK,
    "isobar_casing": COMPOSITE_ISOBAR_CASING,
    "isobar_casing_px": COMPOSITE_ISOBAR_CASING_PX,
    "label_ink": COMPOSITE_LABEL_INK,
    "label_halo": COMPOSITE_LABEL_HALO,
    "label_halo_px": COMPOSITE_LABEL_HALO_PX,
    "adaptive_labels": False,
    "smooth_joins": True,
    "label_pad_px": 2.0,
    "label_gap_px": 4.0,
}


def composite_style(polar: bool):
    """Stile del composito: disco polare -> ``COMPOSITE_DISC_STYLE``, else None.

    ``None`` means "keep the historical behaviour", i.e. the composite keeps the
    white isobars with the dark casing, the adaptive label ink, the per-segment
    joins and the strip font: that is what makes ``italia``/``europa``/``domain``
    byte-identical.
    """
    return dict(COMPOSITE_DISC_STYLE) if polar else None


def composite_disc_font_px(side: int, forced: int = 0) -> int:
    """Font (px output) del composito sul disco: inchiostro = 1,4% del diametro.

    Il minimo e' ``max(COMPOSITE_DISC_INK_RATIO * side, COMPOSITE_DISC_MIN_SCREEN_PX
    * side / COMPOSITE_DISC_SCREEN_REF_PX)`` px d'inchiostro: a 1000 px sono 14
    px (1,40% del diametro, 8,6 px a 614), cioe' 20 px di font misurati con
    ``_font_digit_height`` (14 px). Un ``forced`` positivo (``--label-font-px``)
    vince, come nel resto del renderer.
    """
    try:
        forced = int(forced or 0)
    except (TypeError, ValueError):
        forced = 0
    if forced > 0:
        return forced
    side = max(1, int(side))
    need = max(float(COMPOSITE_DISC_INK_RATIO) * side,
               float(COMPOSITE_DISC_MIN_SCREEN_PX) * side
               / float(COMPOSITE_DISC_SCREEN_REF_PX))
    for px in range(1, LABEL_FONT_MAX_PX + 1):
        if float(_font_digit_height(px)) >= need - 1e-9:
            return px
    return LABEL_FONT_MAX_PX

# Tabella dei 16 casi di marching squares: coppie di LATI da collegare.
# Lati: 0 = ovest (fra z00 e z10), 1 = nord (fra z10 e z11), 2 = est (fra z01 e
# z11), 3 = sud (fra z00 e z01). Bit degli angoli: b00 (SO) = 1, b10 (NO) = 2,
# b11 (NE) = 4, b01 (SE) = 8. None = caso ambiguo (5 e 10: risolto con il
# decider asintotico sul centro bilineare).
_MS_CASE_PAIRS = {
    0: (),
    1: ((0, 3),),
    2: ((0, 1),),
    3: ((1, 3),),
    4: ((1, 2),),
    5: None,
    6: ((0, 2),),
    7: ((2, 3),),
    8: ((2, 3),),
    9: ((0, 2),),
    10: None,
    11: ((1, 2),),
    12: ((1, 3),),
    13: ((0, 1),),
    14: ((0, 3),),
    15: (),
}
# Casi ambigui: chiave = centro DENTRO il livello (i due angoli "inside" sono
# collegati fra loro -> i due angoli "outside" restano separati) oppure centro
# FUORI (gli "outside" sono collegati -> gli "inside" restano separati).
_MS_AMBIGUOUS = {
    5: {True: ((0, 1), (2, 3)), False: ((0, 3), (1, 2))},
    10: {True: ((0, 3), (1, 2)), False: ((0, 1), (2, 3))},
}


def contour_segments(z, level):
    """Segments of the iso-line ``level`` over the field ``z`` (marching squares).

    ``z`` is a 2D array of REAL units with row 0 = SOUTH. The result is an
    (N, 4) float64 array of segments ``(x0, y0, x1, y1)`` in DATA-GRID
    coordinates (x = column index, y = row index). Fully vectorized: the loop
    runs over the 16 marching-squares CASES, never over the cells.

    Cells with a non-finite corner are discarded; a crossing whose
    interpolation is degenerate (0/0, t non finito o fuori [0, 1]) is discarded
    too. The ambiguous cases (5 and 10) are resolved with the asymptotic
    decider: the bilinear centre ``(z00+z01+z10+z11)/4`` is compared with the
    level.
    """
    z = np.asarray(z)
    if z.ndim != 2 or z.shape[0] < 2 or z.shape[1] < 2:
        return np.zeros((0, 4), dtype=np.float64)
    level = float(level)
    z00 = z[:-1, :-1]
    z01 = z[:-1, 1:]
    z11 = z[1:, 1:]
    z10 = z[1:, :-1]
    fin = np.isfinite(z)
    v00 = fin[:-1, :-1]
    v01 = fin[:-1, 1:]
    v11 = fin[1:, 1:]
    v10 = fin[1:, :-1]
    b00 = (z00 >= level) & v00
    b01 = (z01 >= level) & v01
    b11 = (z11 >= level) & v11
    b10 = (z10 >= level) & v10
    case = (b00.astype(np.int16)
            | (b10.astype(np.int16) << 1)
            | (b11.astype(np.int16) << 2)
            | (b01.astype(np.int16) << 3))
    ok = v00 & v01 & v11 & v10
    case = np.where(ok, case, 16).astype(np.int16)

    out = []
    # Una sola scansione della griglia: i casi 0/15 non hanno coppie e il 16
    # segna celle non finiti, quindi 1..14 e' esattamente l'insieme originale.
    cross = (case > 0) & (case < 15)
    cross_rows, cross_cols = np.nonzero(cross)
    if cross_rows.size:
        cross_case = case[cross_rows, cross_cols]
        for c in range(1, 15):
            sel = (cross_case == c)
            if not sel.any():
                continue
            rows = cross_rows[sel]
            cols = cross_cols[sel]
            a00 = z00[rows, cols].astype(np.float64)
            a01 = z01[rows, cols].astype(np.float64)
            a11 = z11[rows, cols].astype(np.float64)
            a10 = z10[rows, cols].astype(np.float64)
            with np.errstate(divide="ignore", invalid="ignore"):
                tL = (level - a00) / (a10 - a00)
                tT = (level - a10) / (a11 - a10)
                tR = (level - a01) / (a11 - a01)
                tB = (level - a00) / (a01 - a00)
            okL = np.isfinite(tL) & (tL >= 0.0) & (tL <= 1.0)
            okT = np.isfinite(tT) & (tT >= 0.0) & (tT <= 1.0)
            okR = np.isfinite(tR) & (tR >= 0.0) & (tR <= 1.0)
            okB = np.isfinite(tB) & (tB >= 0.0) & (tB <= 1.0)
            r = rows.astype(np.float64)
            cc = cols.astype(np.float64)
            # Punto di attraversamento di ogni lato (coordinate del grid dati).
            pts = {
                0: (cc, r + tL),          # ovest: fra z00 (SO) e z10 (NO)
                1: (cc + tT, r + 1.0),    # nord:  fra z10 (NO) e z11 (NE)
                2: (cc + 1.0, r + tR),    # est:   fra z01 (SE) e z11 (NE)
                3: (cc + tB, r),          # sud:   fra z00 (SO) e z01 (SE)
            }
            good = {0: okL, 1: okT, 2: okR, 3: okB}
            base_pairs = _MS_CASE_PAIRS[c]
            if base_pairs is None:
                centre = (a00 + a01 + a10 + a11) * 0.25
                inside = centre >= level
                groups = []
                for flag in (True, False):
                    m = (inside == flag)
                    if m.any():
                        groups.append((m, _MS_AMBIGUOUS[c][flag]))
            else:
                groups = [(None, base_pairs)]
            for mask, pairs in groups:
                for ea, eb in pairs:
                    m = good[ea] & good[eb]
                    if mask is not None:
                        m = m & mask
                    if not m.any():
                        continue
                    x0, y0 = pts[ea]
                    x1, y1 = pts[eb]
                    out.append(np.stack([x0[m], y0[m], x1[m], y1[m]], axis=1))
    if not out:
        return np.zeros((0, 4), dtype=np.float64)
    segs = np.concatenate(out, axis=0)
    # Scarta i segmenti DEGENERI (entrambi gli estremi sullo stesso punto:
    # capita quando il livello passa esattamente per un vertice della cella).
    # Non portano informazione e inquinerebbero il concatenamento.
    length = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    segs = segs[length > 1e-12]
    if segs.shape[0] == 0:
        return np.zeros((0, 4), dtype=np.float64)
    return segs


def contour_levels(interval, data_min, data_max):
    """Levels (multiples of ``interval``) inside ``[data_min, data_max]``.

    The levels are the "clean" values (12.0, not 11.999999) because they are
    written as labels on the image. If more than ``MAX_CONTOUR_LEVELS`` levels
    would be needed, the interval is DOUBLED (and the levels recomputed) until
    the count fits: the contour density stays bounded on any field.
    """
    try:
        step = float(interval)
        dmin = float(data_min)
        dmax = float(data_max)
    except (TypeError, ValueError):
        return []
    if not (np.isfinite(step) and step > 0.0):
        return []
    if not (np.isfinite(dmin) and np.isfinite(dmax)) or dmax < dmin:
        return []
    for _ in range(32):
        lo = int(math.ceil(dmin / step - 1e-9))
        hi = int(math.floor(dmax / step + 1e-9))
        if hi < lo:
            return []
        count = hi - lo + 1
        if count <= MAX_CONTOUR_LEVELS:
            return [round((lo + k) * step, 6) for k in range(count)]
        step *= 2.0
        if not np.isfinite(step) or step > 1e12:
            return []
    return []


def _grid_to_pixel(cgrid: dict, scale: int):
    """Map DATA-grid coordinates -> OUTPUT-raster pixels.

    Returns ``(row_of, col_of, H, W)``:
      * ``row_of[j]`` = output row (0 = NORD) of the data row j (0 = SUD);
      * ``col_of[i]`` = output column of the data column i;
      * ``H``/``W`` = output raster size.

    The vertical mapping is the SAME Mercator remap used by
    ``build_row_resampler``: the output raster has ``(ny-1)*scale+1`` rows,
    row 0 = north, UNLESS the crop grid carries an explicit ``out_ny`` (a
    region in ``REGION_PIXEL_ASPECT``): in that case the row count is that
    one and the Mercator positions are redistributed over it, exactly like the
    resampler does. Both read the SAME key, so isolines, labels and wind arrows
    cannot drift from the raster: they are computed from ``row_of``/``col_of``,
    never from a size of their own.
    """
    ny = int(cgrid["ny"])
    nx = int(cgrid["nx"])
    dy = float(cgrid["dy"])
    lat_min = float(cgrid["latMin"])
    scale = max(1, int(scale))
    if cgrid.get("map") == "identity":
        # Polar disc: the sampled field is already in output pixels with a
        # uniform (stereographic) spacing on BOTH axes -- no Mercator remap.
        return (np.arange(ny, dtype=np.float64),
                np.arange(nx, dtype=np.float64), ny, nx)
    if cgrid.get("map") == "polar":
        # Disc isolines: SOURCE grid, projected vertex by vertex; only the
        # output size comes from the disc.
        size = int(cgrid["size"])
        return (np.arange(ny, dtype=np.float64),
                np.arange(nx, dtype=np.float64), size, size)
    H = int(cgrid.get("out_ny") or ((ny - 1) * scale + 1))
    W = (nx - 1) * scale + 1
    my_s = _merc_y(lat_min)
    my_n = _merc_y(lat_min + (ny - 1) * dy)
    span = my_n - my_s
    lats = lat_min + np.arange(ny, dtype=np.float64) * dy
    mys = np.array([_merc_y(float(v)) for v in lats], dtype=np.float64)
    if span > 0:
        row_of = (H - 1) * (my_n - mys) / span
    else:
        row_of = np.arange(ny, dtype=np.float64) * (H - 1) / max(ny - 1, 1)
    col_of = np.arange(nx, dtype=np.float64) * float(scale)
    return row_of, col_of, H, W


def _data_to_pixel(row_of, col_of, scale, x, y):
    """``(x, y)`` in DATA-grid coords -> ``(px, py)`` in OUTPUT-raster pixels."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    px = x * float(scale)
    py = np.interp(y, np.arange(row_of.shape[0], dtype=np.float64), row_of)
    return px, py


def _level_color(variant, level):
    """RGBA of the scale band containing ``level``.

    Same logic as the client (``fmContourColor`` -> ``searchsorted`` on the
    breakpoints). Only the RGB of the band is used and the alpha is forced to
    0.95: many scales have ``colors[0]`` fully transparent, and the alpha of
    the scale would make the isoline invisible.
    """
    if not variant:
        return CONTOUR_FALLBACK_COLOR
    try:
        bps = np.asarray(variant["breakpoints"], dtype=np.float64)
        cols = np.asarray(variant["colors"], dtype=np.float64)
    except Exception:
        return CONTOUR_FALLBACK_COLOR
    if (bps.ndim != 1 or cols.ndim != 2 or bps.size == 0
            or cols.shape[0] != bps.shape[0] or cols.shape[1] < 3):
        return CONTOUR_FALLBACK_COLOR
    idx = int(np.searchsorted(bps, float(level), side="right") - 1)
    idx = max(0, min(int(bps.size) - 1, idx))
    rgb = np.clip(cols[idx, 0:3], 0.0, 255.0).astype(np.uint8)
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]),
            int(round(CONTOUR_ALPHA * 255.0)))


def _font(px):
    """Pillow font of the requested pixel size (Pillow >= 10.1 supports ``size=``)."""
    try:
        return ImageFont.load_default(size=px)
    except (TypeError, AttributeError, ValueError):
        return ImageFont.load_default()


@functools.lru_cache(maxsize=128)
def _font_digit_height(px: int) -> int:
    """Ink height (px) of the digit probe at font size ``px`` (measured, cached)."""
    px = max(1, int(px))
    bb = _font(px).getbbox(DIGIT_PROBE)
    if not bb:
        return px
    return max(1, int(bb[3] - bb[1]))


def disc_screen_factor(disc_size: int) -> float:
    """Fattore immagine->schermo del disco polare nel client (misurato).

    ``fmPolarPaintProjectedDisc`` disegna il quadrato con lato
    ``2*0.48*min(w, h)*N/(N-1)``, quindi un pixel del file vale
    ``0.96*min(w, h)/(N-1)`` px CSS. Con 754x560 e N=1000: 0,53814.
    """
    n = float(max(1, int(disc_size)))
    if n <= 1.0:
        return 0.0
    return (DISC_SCREEN_FIT * min(PANEL_WIDTH_PX, PANEL_HEIGHT_PX)) / (n - 1.0)


def label_font_px(out_w: int, out_h: int, forced: int = 0, region: str | None = None,
                  disc: bool = False) -> int:
    """Font size (px) that keeps the digits >= ``MIN_SCREEN_DIGIT_PX`` on screen.

    The client shows the WebP inside a 560-px-tall map pane with Leaflet
    ``fitBounds``: the displayed scale is ``min(panel_w/out_w, panel_h/out_h)``.
    For each rendered image the factor is computed from its OWN size, using the
    worst-case pane width (``PANEL_WIDTH_PX_MIN``); then the smallest font whose
    MEASURED digit height reaches ``MIN_SCREEN_DIGIT_PX / factor`` is chosen.
    A forced positive value (``--label-font-px``) bypasses the computation and
    reproduces the historical output when it is 12.

    ``disc=True`` switches to the POLAR DISC model, which is a different
    projection of the same pane: the client paints the disc with
    ``0.48*min(w, h)`` radius (``disc_screen_factor``), the target is
    ``DISC_MIN_SCREEN_DIGIT_PX`` and the font chosen is the smallest that
    reaches it (29 px with Pillow 12.3, i.e. 20 px of ink = 10,76 px on
    screen). The Mercator strip keeps its own model, so ``strip`` output is
    unchanged; ``italia``/``europa``/``domain``/``north``-strip never take this
    branch (they keep 12 px or their ``REGION_PIXEL_ASPECT`` model).

    Only ``north`` and the regions of ``REGION_PIXEL_ASPECT`` (``europa``,
    ``italia``, ``domain``) are auto-scaled. The other regions are not: they
    keep the historical 12 px, and with their historical shape that value is
    already above the target.

    ``europa`` used to ride along at 12 px when its shape was 1121x609/1121x701
    or 1761x897/1761x1101. Measured factors (``min(1008/W, 560/H)``): 0.7989 for
    1121x701 (9-px digits at 7.19 px, just above the target) but 0.5086 for
    1761x1101 (4.58 px, already below). With square Mercator pixels the image is
    1121x1111 or 1761x1390, the HEIGHT binds and the factor drops to 0.5041 /
    0.4029: 12 px would put the digits at 4.54 / 3.63 px. The value is therefore
    computed from the real size like ``north``, not hard-coded. When ``region``
    is None the formula is applied to any size (used by tests).

    This is the inverse of the formula quoted in the module docstring
    (7 px / 0.35 = 20 px of digits, i.e. ~26 px with the nominal 9/12 ratio);
    the search uses the real font metrics of the host instead of an assumed
    ratio, so it returns 29 px with Pillow 12.3 (18 px digits at 26 px, 20 px
    only at 29 px).
    """
    try:
        forced = int(forced or 0)
    except (TypeError, ValueError):
        forced = 0
    if forced > 0:
        return forced
    if disc:
        # Disco polare: modello SUO (vedi disc_screen_factor), non quello dello
        # strip. Il target e' 10,5 px, piu' alto dei 7 px storici perche' il
        # riferimento di prodotto (carta emisferica Meteociel) sta a 11-12 px.
        side = float(max(int(out_w), int(out_h)))
        factor = disc_screen_factor(side)
        if not (factor > 0.0):
            return LABEL_FONT_PX
        need = float(DISC_MIN_SCREEN_DIGIT_PX) / factor
        if need <= float(_font_digit_height(LABEL_FONT_PX)):
            return LABEL_FONT_PX
        for px in range(LABEL_FONT_PX + 1, LABEL_FONT_MAX_PX + 1):
            if float(_font_digit_height(px)) >= need - 1e-9:
                return px
        return LABEL_FONT_MAX_PX
    if region is not None and region != NORTH_REGION and region not in REGION_PIXEL_ASPECT:
        return LABEL_FONT_PX
    out_w = int(out_w)
    out_h = int(out_h)
    if out_w <= 0 or out_h <= 0:
        return LABEL_FONT_PX
    _target, _panel_w = REGION_LABEL_SCREEN.get(
        region, (MIN_SCREEN_DIGIT_PX, PANEL_WIDTH_PX_MIN))
    factor = min(float(_panel_w) / float(out_w),
                 float(PANEL_HEIGHT_PX) / float(out_h))
    if not (factor > 0.0):
        return LABEL_FONT_PX
    need = float(_target) / factor
    if need <= float(_font_digit_height(LABEL_FONT_PX)):
        return LABEL_FONT_PX
    for px in range(LABEL_FONT_PX + 1, LABEL_FONT_MAX_PX + 1):
        if float(_font_digit_height(px)) >= need - 1e-9:
            return px
    return LABEL_FONT_MAX_PX


def _draw_label(draw, x, y, text, font, halo_r=1, ink=None, halo=None,
                halo_stroke=None):
    """Text with a halo and ink on top (orizzontale: no rotation).

    ``ink``/``halo`` override the defaults (dark ink, white halo). The composite
    uses them to INVERT the pair over the dark bands of the Z500 palette, where
    dark ink on dark blue is barely legible even with the white halo.

    ``halo_stroke`` (px of the SUPERSAMPLED layer) switches the halo to a real
    Pillow stroke around the glyph instead of the historical 8 offset copies.
    At 2-3 px the 8 offsets leave holes at the glyph corners (the diagonals are
    sampled at distance 1 only), which is why the disc composite asks for the
    stroke; every caller that does not pass it stays byte-identical.
    """
    ink = INK_COLOR if ink is None else ink
    halo = HALO_COLOR if halo is None else halo
    if halo_stroke is not None and float(halo_stroke) > 0.0:
        draw.text((x, y), text, font=font, fill=ink,
                  stroke_width=max(1, int(round(float(halo_stroke)))),
                  stroke_fill=halo)
        return
    for dx in (-halo_r, 0, halo_r):
        for dy in (-halo_r, 0, halo_r):
            if dx == 0 and dy == 0:
                continue
            draw.text((x + dx, y + dy), text, font=font, fill=halo)
    draw.text((x, y), text, font=font, fill=ink)


def _format_level(level, interval):
    """Label text of a level: integer if the interval is integer, else 1 decimal."""
    if float(interval).is_integer():
        return "%d" % int(round(level))
    return "%.1f" % float(level)


def _chain_segments(segs):
    """Chain marching-squares segments into polylines.

    ``segs`` is an (N, 4) sequence of ``(x0, y0, x1, y1)``. Two segments
    that share an edge compute the SAME crossing (same corner values, same
    formula), so the chaining is exact. Returns a list of polylines (lists of
    ``(x, y)``).
    """
    if segs is None or len(segs) == 0:
        return []

    # Shared endpoints are the SAME float pair by construction: both
    # segments compute the crossing with the same corner values and the same
    # formula. Keying on the exact floats is therefore exact (and was verified
    # byte-identical on real frames); rounding 7M coordinates per frame was
    # pure overhead. `tolist()` converts the (N,4) array in C, avoiding one
    # Python-level tuple per segment.
    items = segs.tolist() if hasattr(segs, "tolist") else [
        (float(s[0]), float(s[1]), float(s[2]), float(s[3])) for s in segs]
    adj = {}
    adj_get = adj.get
    for idx, (x0, y0, x1, y1) in enumerate(items):
        k0 = (x0, y0)
        k1 = (x1, y1)
        lst = adj_get(k0)
        if lst is None:
            adj[k0] = [(idx, True)]
        else:
            lst.append((idx, True))
        lst = adj_get(k1)
        if lst is None:
            adj[k1] = [(idx, False)]
        else:
            lst.append((idx, False))
    used = [False] * len(items)
    lines = []
    for i in range(len(items)):
        if used[i]:
            continue
        used[i] = True
        x0, y0, x1, y1 = items[i]
        # The endpoint tuple IS the adjacency key (exact floats), so `pts`
        # doubles as the walk state: no parallel `pkeys` list.
        pts = [(x0, y0), (x1, y1)]
        while True:
            nxt = None
            for idx, from_start in adj_get(pts[-1], ()):
                if not used[idx]:
                    nxt = (idx, from_start)
                    break
            if nxt is None:
                break
            idx, from_start = nxt
            used[idx] = True
            a, b, c, d = items[idx]
            pts.append((c, d) if from_start else (a, b))
        lines.append(pts)
    return lines


def _polyline_length(line):
    """Lenght of a polyline (sum of the segment lengths)."""
    total = 0.0
    for i in range(len(line) - 1):
        x0, y0 = line[i]
        x1, y1 = line[i + 1]
        total += math.hypot(x1 - x0, y1 - y0)
    return total


def _label_candidates(lines, spacing):
    """Anchor positions (px) along the polylines, one every ``spacing`` px."""
    out = []
    for line in lines:
        acc = 0.0
        nxt = spacing * 0.5
        for i in range(len(line) - 1):
            x0, y0 = line[i]
            x1, y1 = line[i + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg <= 0.0:
                continue
            while nxt <= acc + seg:
                f = (nxt - acc) / seg
                out.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f))
                nxt += spacing
            acc += seg
    return out


def _min_distance(placed, c):
    """Distance from ``c`` to the closest already placed label (inf if none)."""
    if not placed:
        return float("inf")
    best = float("inf")
    for p in placed:
        d = math.hypot(p[0] - c[0], p[1] - c[1])
        if d < best:
            best = d
    return best


def _label_bbox_px(font, text, ss):
    """Text bbox in OUTPUT pixels (the font is built at ``font_px * ss``)."""
    bb = font.getbbox(text)
    if not bb:
        return (0.0, 0.0, 0.0, 0.0)
    return (bb[0] / ss, bb[1] / ss, bb[2] / ss, bb[3] / ss)


def _label_fits(x, y, bb, W, H, clip_circle=None):
    """True when the text bbox drawn at ``(x, y)`` stays inside the raster.

    ``bb`` is in output pixels and already includes the glyph bearings; the
    anchor is the Pillow default top-left anchor (``la``). ``clip_circle`` is
    ``(cx, cy, radius)`` in output pixels for the polar disc.
    """
    x0 = x + bb[0]
    x1 = x + bb[2]
    y0 = y + bb[1]
    y1 = y + bb[3]
    if x0 < 0.0 or y0 < 0.0 or x1 > float(W) or y1 > float(H):
        return False
    if clip_circle is not None:
        cx, cy, r = clip_circle
        for px, py in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            if math.hypot(px - cx, py - cy) > r:
                return False
    return True


def _boxes_hit(boxes, x0, y0, x1, y1):
    """True when ``(x0,y0,x1,y1)`` overlaps any box of ``boxes`` (rectangles)."""
    for bx0, by0, bx1, by1 in boxes:
        if x0 < bx1 and bx0 < x1 and y0 < by1 and by0 < y1:
            return True
    return False


def _draw_contours(draw, sub, cgrid, scale, variant, interval, ss=1.0, placed=None,
                   force_labels=False, font_px=None, clip_circle=None,
                   color=None, strict_labels=False, casing_color=None,
                   bg_rgba=None, casing_px=None, label_ink=None, label_halo=None,
                   label_halo_px=None, smooth_joins=False, label_pad_px=None,
                   label_gap_px=None, label_unit=None):
    """Draw the isolines of ``sub`` (and their VALUE labels) on ``draw``.

    ``draw`` is an ImageDraw on the SUPERSAMPLED overlay: every coordinate is
    multiplied by ``ss``. Returns ``{"levels": [...], "labels": [...]}`` with the
    levels actually drawn and the ``(level, x, y)`` anchors of the labels (in
    OUTPUT pixel coordinates).

    ``font_px`` is the per-region label size (``None`` = historical 12 px);
    ``clip_circle`` is ``(cx, cy, radius)`` in OUTPUT pixels for the polar disc.
    When the font is enlarged the anchor is constrained so the text stays
    inside the image; at 12 px (and without a disc) the historical placement is
    left untouched (byte-identical output).

    ``color`` overrides the isoline RGBA (the composites draw WHITE isobars on a
    coloured raster); ``None`` keeps the historical per-band colour of the scale.
    ``casing_color`` draws the same lines FIRST, 2 overlay px wider, under the
    isoline: a white line over the bright yellow bands of the Z500 palette
    (255,255,134 -> luminance 246 vs 255) would otherwise disappear. MISURATO il
    2026-10-26: le bande con luminanza > 210 coprono il 38,2% di `europa`, il
    58,5% di `italia` e il 17,7% di `north` (conta dei pixel del raster Z500).
    ``strict_labels`` makes the label placement non-overlapping: a candidate
    must clear ``LABEL_MIN_SPACING_PX`` AND its ink box must not touch an
    already placed label, and the two "at any cost" fallbacks below are
    DISABLED (a level can end up with no label instead of a number printed on
    top of another one). ``bg_rgba`` is the composed raster UNDER the overlay:
    when given, the label inverts its ink (white text, dark halo) on a dark
    background, so the value stays readable on both ends of the palette instead
    of only on the bright bands. All of them default to the historical
    behaviour, so every variable that does not ask for them is byte-identical.

    ``casing_px`` is the TOTAL casing width in OUTPUT px (``None`` = historical
    ``width + 2*ss``), ``smooth_joins`` draws every chained polyline in ONE call
    with ``joint="curve"`` instead of one call per marching-squares segment (the
    only difference is that the joints are filled), and ``label_ink``/
    ``label_halo``/``label_halo_px`` force a NON-adaptive label (same ink on
    every band, halo of ``label_halo_px`` output px drawn as a real stroke):
    when ``label_ink`` is given, ``bg_rgba`` is ignored for the ink choice.
    ``label_pad_px`` (= ``None`` = historical) defers EVERY label to the end of
    the level loop, erases a rounded hole of that many px around the ink box and
    only then draws the text: the isobar has a GAP under the value instead of
    running through the digits (the Meteociel convention). Without it a label
    placed inside a tight low is crossed by 3-5 black isobars and cannot be read
    (measured on the disc, dwd_icon 2026-10-27T12Z, south-Atlantic 970 hPa).
    """
    empty = {"levels": [], "labels": []}
    if sub is None:
        return empty
    z = np.asarray(sub)
    if z.ndim != 2 or z.size == 0:
        return empty
    finite = np.isfinite(z)
    if not finite.any():
        return empty
    dmin = float(z[finite].min())
    dmax = float(z[finite].max())
    levels = contour_levels(interval, dmin, dmax)
    if not levels:
        return empty
    row_of, col_of, H, W = _grid_to_pixel(cgrid, scale)
    if placed is None:
        placed = []
    placed_boxes = []
    font_out = max(1, int(font_px or LABEL_FONT_PX))
    font = _font(max(1, int(round(font_out * ss))))
    enforce_bounds = clip_circle is not None or font_out > LABEL_FONT_PX
    width = max(1, int(round(CONTOUR_LINE_WIDTH * ss)))
    bg_lum = None
    if bg_rgba is not None:
        try:
            _bg = np.asarray(bg_rgba)
            bg_lum = (0.2126 * _bg[:, :, 0].astype(np.float32)
                      + 0.7152 * _bg[:, :, 1].astype(np.float32)
                      + 0.0722 * _bg[:, :, 2].astype(np.float32))
        except (IndexError, TypeError, ValueError):
            bg_lum = None
    drawn_levels = []
    drawn_labels = []
    pending = []
    for level in levels:
        segs = contour_segments(z, level)
        if len(segs) < 2:
            continue
        if cgrid.get("map") == "polar":
            px0, py0 = _project_polar(cgrid, segs[:, 0], segs[:, 1])
            px1, py1 = _project_polar(cgrid, segs[:, 2], segs[:, 3])
        else:
            px0, py0 = _data_to_pixel(row_of, col_of, scale, segs[:, 0], segs[:, 1])
            px1, py1 = _data_to_pixel(row_of, col_of, scale, segs[:, 2], segs[:, 3])
        seg_px = np.stack([px0, py0, px1, py1], axis=1)
        lines = _chain_segments(seg_px)
        if not lines:
            continue
        band_color = _level_color(variant, level) if color is None else color
        # Per-segment drawing (the historical pixel-exact path), but through
        # the low-level C call with the ink resolved ONCE per level:
        # `draw.line` re-resolves the fill and allocates a 2-point list for
        # every one of the ~millions of segments. `draw_lines` with a flat
        # [x0,y0,x1,y1] draws the exact same pixels (verified byte-identical
        # on real frames); only the Python overhead changes.
        seg_list = seg_px.tolist()
        band_ink = draw._getink(band_color)[0]
        if casing_color is not None:
            if casing_px is not None and float(casing_px) > 0.0:
                cwidth = max(width + 1, int(round(float(casing_px) * ss)))
            else:
                cwidth = width + max(2, int(round(2.0 * ss)))
            casing_ink = draw._getink(casing_color)[0]
            if smooth_joins:
                for line in lines:
                    poly = [(x * ss, y * ss) for (x, y) in line]
                    if len(poly) >= 2:
                        draw.line(poly, fill=casing_color, width=cwidth,
                                  joint="curve")
            else:
                for (x0, y0, x1, y1) in seg_list:
                    draw.draw.draw_lines(
                        [x0 * ss, y0 * ss, x1 * ss, y1 * ss], casing_ink,
                        cwidth)
        if smooth_joins:
            for line in lines:
                poly = [(x * ss, y * ss) for (x, y) in line]
                if len(poly) >= 2:
                    draw.line(poly, fill=band_color, width=width,
                              joint="curve")
        else:
            for (x0, y0, x1, y1) in seg_list:
                draw.draw.draw_lines(
                    [x0 * ss, y0 * ss, x1 * ss, y1 * ss], band_ink, width)
        drawn_levels.append(level)
        total = 0.0
        for line in lines:
            total += _polyline_length(line)
        if total < LABEL_MIN_POLYLINE_PX and not force_labels:
            continue
        text = _format_level(level, interval) + (
            "" if not label_unit else str(label_unit))
        candidates = _label_candidates(lines, LABEL_MIN_SPACING_PX)
        if force_labels and not candidates and lines and not strict_labels:
            # Pressione e geopotenziale devono mantenere il valore anche sui
            # nuclei chiusi (minimi/massimi), spesso piu' corti della spaziatura
            # standard. Ancora l'etichetta al centro della linea piu' lunga.
            line = max(lines, key=_polyline_length)
            half = _polyline_length(line) * 0.5
            walked = 0.0
            for i in range(len(line) - 1):
                x0, y0 = line[i]
                x1, y1 = line[i + 1]
                seg = math.hypot(x1 - x0, y1 - y0)
                if seg > 0 and walked + seg >= half:
                    f = (half - walked) / seg
                    candidates = [(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f)]
                    break
                walked += seg
        chosen = [c for c in candidates
                  if _min_distance(placed, c) >= LABEL_MIN_SPACING_PX]
        if strict_labels:
            # Nessun ripiego "a ogni costo": l'etichetta si scrive solo dove il
            # suo rettangolo d'inchiostro non tocca un'altra etichetta gia'
            # messa. Il valore mancante e' visibile sulla linea, un numero
            # stampato sopra un altro numero non e' leggibile.
            bb_s = _label_bbox_px(font, text, ss)
            # `label_gap_px` (0 = storico) impone una DISTANZA minima fra i
            # riquadri, non solo l'assenza di sovrapposizione: con il font
            # piccolo due "1015" su anelli paralleli finivano a 1,3 px (misurato
            # sul disco, dwd_icon 2026-10-27T12Z) e i due aloni bianchi si
            # fondevano in una macchia sola.
            gap = max(0.0, float(label_gap_px or 0.0)) * 0.5
            free = []
            for c in chosen:
                if enforce_bounds and not _label_fits(c[0], c[1], bb_s, W, H,
                                                     clip_circle):
                    continue
                x0 = c[0] + bb_s[0] - gap
                y0 = c[1] + bb_s[1] - gap
                x1 = c[0] + bb_s[2] + gap
                y1 = c[1] + bb_s[3] + gap
                if _boxes_hit(placed_boxes, x0, y0, x1, y1):
                    continue
                placed_boxes.append((x0, y0, x1, y1))
                free.append(c)
            chosen = free
        else:
            if not chosen and candidates:
                # Ogni livello DEVE avere il valore scritto sull'immagine: se la
                # spaziatura lo impedisce, si tiene il candidato piu' lontano.
                chosen = [max(candidates, key=lambda c: _min_distance(placed, c))]
            if enforce_bounds and chosen:
                bb = _label_bbox_px(font, text, ss)
                inside = [c for c in chosen
                          if _label_fits(c[0], c[1], bb, W, H, clip_circle)]
                if not inside:
                    # No anchor of the "spacing" subset fits: fall back to ANY
                    # anchor of the level that fits (still ON its own isoline) and
                    # drop the label only when the whole line runs outside the
                    # raster/disc.
                    fit_any = [c for c in candidates
                               if _label_fits(c[0], c[1], bb, W, H, clip_circle)]
                    if fit_any:
                        inside = [max(fit_any,
                                      key=lambda c: _min_distance(placed, c))]
                chosen = inside
        for c in chosen:
            placed.append(c)
            drawn_labels.append((level, c[0], c[1]))
            ink = halo = None
            stroke = None
            if label_ink is not None:
                # Inchiostro FISSO (composito del disco): niente inversione
                # adattiva, l'alone e' uno stroke del font di ``label_halo_px``
                # px di output. ``bg_rgba`` viene ignorato di proposito.
                ink = label_ink
                halo = label_halo
                if label_halo_px is not None and float(label_halo_px) > 0.0:
                    stroke = float(label_halo_px) * ss
            elif bg_lum is not None:
                bb = _label_bbox_px(font, text, ss)
                x0 = max(0, int(round(c[0] + bb[0])) - 1)
                x1 = min(bg_lum.shape[1], int(round(c[0] + bb[2])) + 1)
                y0 = max(0, int(round(c[1] + bb[1])) - 1)
                y1 = min(bg_lum.shape[0], int(round(c[1] + bb[3])) + 1)
                if x1 > x0 and y1 > y0:
                    if float(bg_lum[y0:y1, x0:x1].mean()) < COMPOSITE_LABEL_DARK_BG_LUM:
                        ink, halo = COMPOSITE_LABEL_INK_ON_DARK, COMPOSITE_LABEL_HALO_ON_DARK
            if label_pad_px is not None:
                pending.append((text, c, ink, halo, stroke))
                continue
            _draw_label(draw, c[0] * ss, c[1] * ss, text, font,
                        ink=ink, halo=halo, halo_stroke=stroke)
    if pending:
        # Fase 2 (solo disco/composito): buco tondo sotto OGNI etichetta, poi il
        # testo. Il buco e' fatto con un fill (0,0,0,0): su un layer RGBA
        # ImageDraw SCRIVE il pixel invece di comporlo, quindi cancella davvero
        # (verificato: pixel (0,0,0,255) -> (0,0,0,0)). Prima tutti i buchi,
        # poi tutti i testi: nessuna etichetta puo' finire tagliata da un buco
        # successivo.
        pad = float(label_pad_px)
        rad = max(1, int(round(2.0 * ss)))
        for text, c, ink, halo, stroke in pending:
            bb = _label_bbox_px(font, text, ss)
            x0 = int(math.floor((c[0] + bb[0] - pad) * ss))
            y0 = int(math.floor((c[1] + bb[1] - pad) * ss))
            x1 = int(math.ceil((c[0] + bb[2] + pad) * ss))
            y1 = int(math.ceil((c[1] + bb[3] + pad) * ss))
            draw.rounded_rectangle([x0, y0, x1, y1], radius=rad,
                                   fill=(0, 0, 0, 0))
        for text, c, ink, halo, stroke in pending:
            _draw_label(draw, c[0] * ss, c[1] * ss, text, font,
                        ink=ink, halo=halo, halo_stroke=stroke)
    return {"levels": drawn_levels, "labels": drawn_labels}


def _wind_flow_vector(direction_deg):
    """Unit vector of the FLOW (where the wind blows TO) in pixel axes.

    ``direction_deg`` is the meteorological direction "FROM which the wind
    blows" (0 = nord, 90 = est, 180 = sud, 270 = ovest): the convention of the
    engine (``wind_direction_from_uv``). The flow is the opposite direction.
    In pixel axes +x = EST and +y = SUD (the raster rows grow downwards), so::

        dir = 0   (da nord) -> la freccia punta a SUD   (dy > 0)
        dir = 180 (da sud)  -> la freccia punta a NORD   (dy < 0)
        dir = 90  (da est)  -> la freccia punta a OVEST  (dx < 0)
    """
    b = (np.asarray(direction_deg, dtype=np.float64) + 180.0) % 360.0
    rad = np.radians(b)
    return np.sin(rad), -np.cos(rad)


def _unwrap_direction(deg):
    """Unwrap the 0/360 discontinuity of the wind direction.

    Without this the bilinear resampler would average 350 deg with 10 deg and
    produce 180 deg (a wrong arrow) along the discontinuity. The unwrapped
    field is the SAME field on a continuous branch: sin/cos of the flow
    direction are unchanged.
    """
    rad = np.radians(np.asarray(deg, dtype=np.float64))
    rad = np.unwrap(rad, axis=1)
    rad = np.unwrap(rad.T, axis=1).T
    return np.degrees(rad)


def _draw_wind_arrows(draw, speed_px, dir_px, cgrid, scale, speed_ref, ss=1.0,
                      polar=False):
    """Draw the wind arrows on ``draw`` (supersampled overlay).

    ``speed_px``/``dir_px`` are the resampled fields in OUTPUT pixel space
    (same shape as the rendered raster); ``dir_px`` is the meteorological
    direction "from". The arrows are sampled on a coarse lattice (every
    ``ARROW_STEP_PX`` output pixels, at least 3 data cells). Returns the number
    of arrows drawn.

    ``polar`` rotates the flow into the north-polar stereographic frame used by
    the disc: north points towards the pole (radially inward) and east runs
    counter-clockwise, so the pixel flow is ``(sin(lon - dir), cos(lon - dir))``
    with Greenwich at the BOTTOM (same convention as the client polar canvas).
    """
    if speed_px is None or dir_px is None:
        return 0
    speed = np.asarray(speed_px, dtype=np.float64)
    dirs = np.asarray(dir_px, dtype=np.float64)
    if speed.ndim != 2 or speed.shape != dirs.shape:
        return 0
    row_of, col_of, H, W = _grid_to_pixel(cgrid, scale)
    ny = int(cgrid["ny"])
    nx = int(cgrid["nx"])
    step = max(ARROW_STEP_PX / float(scale), 3.0)
    idx_i = np.unique(np.arange(0, nx, step).astype(np.int64))
    idx_j = np.unique(np.arange(0, ny, step).astype(np.int64))
    col_px = np.rint(idx_i * float(scale)).astype(np.int64)
    row_px = np.rint(row_of[idx_j]).astype(np.int64)
    np.clip(col_px, 0, W - 1, out=col_px)
    np.clip(row_px, 0, H - 1, out=row_px)
    sp = speed[np.ix_(row_px, col_px)]
    dd = dirs[np.ix_(row_px, col_px)]
    ok = np.isfinite(sp) & np.isfinite(dd) & (sp >= ARROW_MIN_SPEED)
    if not ok.any():
        return 0
    ref = float(speed_ref) if speed_ref else 40.0
    if not (ref > 0.0):
        ref = 40.0
    if polar:
        cx = (W - 1) * 0.5
        cy = (H - 1) * 0.5
        lam = np.degrees(np.arctan2(col_px[None, :] - cx, row_px[:, None] - cy))
        ang = np.radians(lam - dd)
        ux, uy = np.sin(ang), np.cos(ang)
    else:
        ux, uy = _wind_flow_vector(dd)
    ratio = np.clip(sp / ref, 0.0, 1.0)
    length = ARROW_LEN_MIN + (ARROW_LEN_MAX - ARROW_LEN_MIN) * ratio
    head_len = ARROW_HEAD_RATIO * length
    half_w = ARROW_HEAD_HALF_WIDTH_RATIO * length
    width = max(1, int(round(ARROW_LINE_WIDTH * ss)))
    count = 0
    r_idx, c_idx = np.nonzero(ok)
    for r, c in zip(r_idx, c_idx):
        L = float(length[r, c])
        if L <= 0.0:
            continue
        dx = float(ux[r, c])
        dy = float(uy[r, c])
        cx = float(col_px[c])
        cy = float(row_px[r])
        tipx = cx + dx * (L * 0.5)
        tipy = cy + dy * (L * 0.5)
        tailx = cx - dx * (L * 0.5)
        taily = cy - dy * (L * 0.5)
        basex = tipx - dx * float(head_len[r, c])
        basey = tipy - dy * float(head_len[r, c])
        ppx = -dy
        ppy = dx
        c1x = basex + ppx * float(half_w[r, c])
        c1y = basey + ppy * float(half_w[r, c])
        c2x = basex - ppx * float(half_w[r, c])
        c2y = basey - ppy * float(half_w[r, c])
        draw.line([(tailx * ss, taily * ss), (basex * ss, basey * ss)],
                  fill=ARROW_COLOR, width=width)
        draw.polygon([(tipx * ss, tipy * ss),
                      (c1x * ss, c1y * ss),
                      (c2x * ss, c2y * ss)],
                     fill=ARROW_COLOR)
        count += 1
    return count


def _overlay_scale(h, w):
    """Supersampling factor of the overlay layer (anti-aliasing)."""
    m = max(int(h), int(w))
    if m <= OVERLAY_SIZE_LIMIT:
        return OVERLAY_SUPERSAMPLE_SMALL
    if m <= OVERLAY_SIZE_LIMIT_LARGE:
        return OVERLAY_SUPERSAMPLE_MEDIUM
    return OVERLAY_SUPERSAMPLE_LARGE


def _make_overlay(h, w, ss, draw_fn):
    """Build the (already resized) RGBA overlay layer for a base of (h, w)."""
    ow = max(1, int(math.ceil(w * ss)))
    oh = max(1, int(math.ceil(h * ss)))
    layer = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw_fn(draw, ss)
    if (ow, oh) != (w, h):
        layer = layer.resize((w, h), Image.LANCZOS)
    return layer


def mask_rgba_to_disc(rgba, mask):
    """Zero every pixel OUTSIDE a hard circular mask (alpha cut at rho = 1).

    Used twice on the polar path: once on the colored raster and once AFTER the
    isoline/label overlay has been alpha-composited. The overlay is drawn on the
    full square with no circular clip, so without the second pass its pixels
    survive up to a few px beyond the rim (measured on the 1.000 px disc: 224 px
    for pressure_msl, 576 for temperature_850hPa, 2.237 for wind_speed_850hPa,
    up to rho = 1.0118). A consumer that does not clip (the client does, a plain
    <img> does not) would see an alpha ring. Pixels inside the mask are returned
    byte-identical.
    """
    out = np.array(rgba, dtype=np.uint8, copy=True)
    out[~np.asarray(mask, dtype=bool)] = 0
    return out


def _apply_overlay(base_rgba, draw_fn, ss=None):
    """Composite the overlay on the base raster (the base is NEVER resampled).

    The overlay is drawn on a separate RGBA layer (supersampled), resized with
    LANCZOS to the base size and alpha-composited: the pixels where the layer
    is completely transparent stay byte-identical to the base raster.
    ``ss`` overrides the automatic supersampling factor (the polar disc uses
    1.5x: its 1000x1000 raster with a 2x layer would cost 4 MP per variable,
    more than the 2879x521 strip at 1.5x).
    """
    arr = np.asarray(base_rgba)
    h = int(arr.shape[0])
    w = int(arr.shape[1])
    if ss is None:
        ss = _overlay_scale(h, w)
    else:
        ss = max(1.0, float(ss))
    layer = _make_overlay(h, w, ss, draw_fn)
    base = Image.fromarray(arr, "RGBA")
    return np.asarray(Image.alpha_composite(base, layer))


# --------------------------------------------------------------------------- #
# Tratteggio della fase solida (neve) dentro le precipitazioni
# --------------------------------------------------------------------------- #
def snow_hatch_geometry(h, w):
    """Metriche del tratteggio in px IMMAGINE, derivate dai px SCHERMO.

    ``r`` e' il fattore di fit del pannello mappa del client: con Leaflet
    ``fitBounds`` l'immagine e' mostrata a ``min(panel_w / W, panel_h / H)``
    (nessun ritaglio, nessuna distorsione). La spaziatura e il tratto sono
    dichiarati in px schermo e divisi per ``r``: cosi' la trama ha la STESSA
    densita' percepita su ``italia`` (613x541, r 1,035), ``europa``
    (1405x715, r 0,537) e ``north`` (2879x521, r 0,262).
    """
    h = max(1, int(h))
    w = max(1, int(w))
    r = min(PANEL_HEIGHT_PX / float(h), PANEL_WIDTH_PX / float(w))
    r = max(r, 1e-6)
    width = SNOW_HATCH_SCREEN_WIDTH / r
    # TETTO INFERIORE a 1 px di immagine: su ``italia`` dei domini a 0,25/0,125
    # gradi l'immagine (385x337, r 1,66) e' PIU' PICCOLA del pannello, quindi
    # 1,2 px schermo = 0,72 px immagine. Sotto 1 px il tratto non arriva mai a
    # copertura piena (misurato: cov_max 0,861) e il contrasto scende sotto
    # 3:1 anche su un fondo dove il colore scelto lo raggiungerebbe. Con il
    # tetto il tratto e' 1 px immagine -> 1,66 px a schermo (piu' spesso del
    # nominale, ma l'inchiostro e' pieno e la trama resta leggibile).
    width = max(1.0, width)
    return {
        "r": r,
        "spacing_low": SNOW_HATCH_SCREEN_SPACING_LOW / r,
        "spacing_high": SNOW_HATCH_SCREEN_SPACING_HIGH / r,
        "dash_on": SNOW_HATCH_SCREEN_DASH_ON / r,
        "dash_off": SNOW_HATCH_SCREEN_DASH_OFF / r,
        "width": width,
    }


def _hatch_line_coverage(s, t, spacing, dash_on, period, half_width,
                         dashed=True):
    """Coverage in [0,1] of one family of diagonal lines.

    ``s`` is the coordinate perpendicular to the lines, ``t`` the one along
    them (both in image px, already divided by sqrt(2) by the caller). The
    anti-aliasing is ANALYTIC: the profile is a 1 px ramp around the exact
    geometry, so the integrated width of a line is ``~= half_width * 2``
    without any supersampled layer (the pattern is a full-image field, a
    2x-4x layer would cost tens of MB per frame).
    """
    ph = np.mod(s, spacing)
    dist = np.minimum(ph, spacing - ph)
    if half_width <= 0.5:
        # Tratto da 1 px: NESSUN antialiasing possibile (sotto il pixel). Una
        # rampa qui darebbe un tratto sempre semitrasparente, che sul fondo
        # scuro scende sotto 3:1. Linea piena, 1 px esatto.
        line = (dist <= 0.5).astype(np.float32)
    else:
        line = np.clip(0.5 + (half_width - dist), 0.0, 1.0)
    if not dashed:
        return line
    if line.max() <= 0.0:
        return line
    return line * _dash_coverage(t, dash_on, period)


def _dash_coverage(t, dash_on, period):
    """Coverage of the on/off dashes along the line (1 px ramp at the ends)."""
    v = np.mod(t, period)
    return np.clip(0.5 + (0.5 * dash_on - np.abs(v - 0.5 * dash_on)), 0.0, 1.0)


def _hatch_family(h, w, spacing, dash_on, dash_off, width, cross=False,
                  rows=None):
    """Coverage of a family (``cross`` = second family) over ``rows``."""
    h = int(h)
    w = int(w)
    spacing = float(spacing)
    if w < 1 or h < 1 or spacing <= 0.0:
        return None
    half = 0.5 * max(0.35, float(width))
    period = max(1e-3, float(dash_on) + float(dash_off))
    on = max(0.05, float(dash_on))
    inv = 1.0 / math.sqrt(2.0)
    y0, y1 = rows if rows else (0, h)
    y0 = max(0, int(y0))
    y1 = min(h, int(y1))
    out = np.zeros((h, w), dtype=np.float32)
    if y1 <= y0:
        return out
    xs = np.arange(w, dtype=np.float32)
    ny = max(1, min(y1 - y0, int(SNOW_HATCH_CHUNK_ROWS)))
    for ys in range(y0, y1, ny):
        ye = min(y1, ys + ny)
        yy = np.arange(ys, ye, dtype=np.float32)[:, None]
        cov = _hatch_line_coverage((xs[None, :] + yy) * inv,
                                   (xs[None, :] - yy) * inv,
                                   spacing, on, period, half)
        if cross:
            # Seconda famiglia CONTINUA (non tratteggiata): incrociata con la
            # prima da' un reticolo di rombi che si legge come "incrocio" a
            # qualunque scala. Le due famiglie tratteggiate provate prima
            # (stesso 7/5, fase sfalsata) producevano invece una fila di
            # CHEVRON ``«««`` - misurato sulle due scale, vedi il report -
            # che su una mappa con le frecce del vento e' un simbolo ambiguo.
            alt = _hatch_line_coverage((xs[None, :] - yy) * inv,
                                       (xs[None, :] + yy) * inv,
                                       spacing, 0.0, 1.0, half, dashed=False)
            np.maximum(cov, alt, out=cov)
        out[ys:ye] = cov
    return out


def snow_hatch_level_mask(snow, visible=None):
    """0 = nessun tratteggio, 1 = 50-80 %, 2 = >= 80 %.

    NaN (frazione non definita: precipitazione 0 o dato assente) -> 0, cioe'
    NESSUN tratteggio: uno zero dipinto sarebbe una fase dichiarata che il
    modello non ha detto. ``visible`` (alpha del raster > 0) esclude le celle
    la cui precipitazione e' sotto la prima banda opaca: li' non c'e' colore e
    un tratteggio resterebbe appeso sul fondo della mappa.
    """
    s = np.asarray(snow, dtype=np.float32)
    lvl = np.zeros(s.shape, dtype=np.uint8)
    lvl[s >= SNOW_HATCH_LEVEL_HIGH] = 2
    lvl[(s >= SNOW_HATCH_LEVEL_LOW) & (s < SNOW_HATCH_LEVEL_HIGH)] = 1
    if visible is not None:
        lvl[~np.asarray(visible, dtype=bool)] = 0
    return lvl


def snow_hatch_coverage(h, w, level_mask, geometry=None):
    """Alpha coverage (float32, 0..1) of the hatch for a level mask."""
    geo = geometry or snow_hatch_geometry(h, w)
    cov = np.zeros((int(h), int(w)), dtype=np.float32)
    for level, spacing, cross in ((1, geo["spacing_low"], False),
                                  (2, geo["spacing_high"], True)):
        sel = level_mask == level
        if not sel.any():
            continue
        rr = np.flatnonzero(sel.any(axis=1))
        cc = np.flatnonzero(sel.any(axis=0))
        r0 = max(0, int(rr[0]) - 2)
        r1 = min(int(h), int(rr[-1]) + 3)
        c0 = max(0, int(cc[0]) - 2)
        c1 = min(int(w), int(cc[-1]) + 3)
        fam = _hatch_family(h, w, spacing, geo["dash_on"], geo["dash_off"],
                            geo["width"], cross=cross, rows=(r0, r1))
        if fam is None:
            continue
        sub = np.where(sel[r0:r1, c0:c1], fam[r0:r1, c0:c1], 0.0)
        np.maximum(cov[r0:r1, c0:c1], sub, out=cov[r0:r1, c0:c1])
    return cov


def srgb_luminance(rgb):
    """WCAG relative luminance of sRGB values in 0..255 (linearised)."""
    c = np.asarray(rgb, dtype=np.float32) / 255.0
    c = np.where(c <= 0.03928, c / 12.92,
                 ((c + 0.055) / 1.055) ** np.float32(2.4))
    return (0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2])


def contrast_ratio(lum_a, lum_b):
    """WCAG contrast ratio between two relative luminances."""
    hi = np.maximum(lum_a, lum_b)
    lo = np.minimum(lum_a, lum_b)
    return (hi + 0.05) / np.maximum(lo + 0.05, 1e-6)


def apply_snow_hatch(rgba, snow):
    """Composite the solid-phase hatch on the coloured raster.

    ``snow`` is the snow fraction of the SAME frame, already cropped and
    resampled to the output raster (NaN where undefined). Returns a NEW RGBA
    array; pixels outside the hatch mask are byte-identical to ``rgba``.

    Ink and opacity are chosen PER PIXEL with a PRIORITY LADDER against the
    WCAG contrast ratio of the stroke on its own background:

    1. ``rgb(15,23,42)`` alpha 150/255 -> the product choice, used wherever
       it already reaches 3:1 (pale and warm bands);
    2. the same ink in the LIGHT tone (slate-50) alpha 190/255 -> for the dark
       blue bands, where the dark tone disappears (measured 2,28:1 at 150);
    3. the dark tone at 190/210/235 -> for the saturated mid-tones (cyan,
       greens), where NEITHER tone reaches 3:1 at the product alpha.

    The first candidate that reaches ``SNOW_HATCH_CONTRAST_TARGET`` wins; if
    none does, the one with the highest ratio is used (and the measurement
    reports it). This is why the alpha is not a single constant: on a
    mid-luminance background no colour at 59% opacity can reach 3:1.
    """
    base = np.asarray(rgba)
    if base.ndim != 3 or base.shape[2] < 4 or snow is None:
        return rgba
    h = int(base.shape[0])
    w = int(base.shape[1])
    if tuple(np.shape(snow)) != (h, w):
        raise ValueError("snow hatch: snow %r vs raster %r"
                         % (tuple(np.shape(snow)), (h, w)))
    lvl = snow_hatch_level_mask(snow, base[..., 3] > 0)
    if not lvl.any():
        return rgba
    cov = snow_hatch_coverage(h, w, lvl)
    rows = np.flatnonzero((cov > 0.0).any(axis=1))
    if not rows.size:
        return rgba
    cols = np.flatnonzero((cov > 0.0).any(axis=0))
    r0, r1 = int(rows[0]), int(rows[-1]) + 1
    c0, c1 = int(cols[0]), int(cols[-1]) + 1

    out = np.array(base, dtype=np.uint8, copy=True)
    bg = base[r0:r1, c0:c1, :3].astype(np.float32)
    cov_s = cov[r0:r1, c0:c1]
    # Only the pixels that carry ink are evaluated: the choice depends on the
    # BACKGROUND, and the background under a transparent pixel is irrelevant.
    idx = np.flatnonzero(cov_s >= 0.01)
    if not idx.size:
        return rgba
    flat = cov_s.reshape(-1)
    bgp = bg.reshape(-1, 3)[idx]
    bgp_lum = srgb_luminance(bgp)

    chosen_alpha = np.full(idx.size, SNOW_HATCH_ALPHA_STEPS[-1],
                           dtype=np.float32) / np.float32(255.0)
    chosen_ink = np.empty((idx.size, 3), dtype=np.float32)
    chosen_ink[...] = np.asarray(SNOW_HATCH_INK_DARK, np.float32)
    for ink, alpha in reversed(SNOW_HATCH_CONTRAST_LADDER):
        a = np.float32(alpha) / np.float32(255.0)
        eff = bgp * (np.float32(1.0) - a) + np.asarray(ink, np.float32) * a
        cr = contrast_ratio(bgp_lum, srgb_luminance(eff))
        ok = cr >= np.float32(SNOW_HATCH_CONTRAST_TARGET)
        chosen_alpha = np.where(ok, a, chosen_alpha)
        chosen_ink[ok] = np.asarray(ink, np.float32)

    eff_alpha = chosen_alpha * flat[idx]
    blend = bgp * (np.float32(1.0) - eff_alpha[:, None]) \
        + chosen_ink * eff_alpha[:, None]
    sub = out[r0:r1, c0:c1, :3].reshape(-1, 3)
    sub[idx] = np.clip(np.rint(blend), 0, 255).astype(np.uint8)
    out[r0:r1, c0:c1, :3] = sub.reshape(r1 - r0, c1 - c0, 3)
    return out


def _overlay_drawer(sub, cgrid, scale, variant, interval, placed,
                    force_labels=False,
                    speed_out=None, dir_out=None, speed_ref=0.0,
                    font_px=None, clip_circle=None, polar=False,
                    arrow_grid=None, arrow_scale=None,
                    contour_color=None, strict_labels=False,
                    contour_casing=None, contour_bg=None, contour_casing_px=None,
                    label_ink=None, label_halo=None, label_halo_px=None,
                    smooth_joins=False, label_pad_px=None, label_gap_px=None,
                    label_unit=None, snow_levels=False, snow_stats=None):
    """Build the draw callback of the overlay (isolines + wind arrows).

    ``sub`` is the data-grid field (for the isolines), ``speed_out``/
    ``dir_out`` are the OUTPUT-raster fields (for the arrows). The callback
    receives the ImageDraw of the supersampled layer and the supersampling
    factor. ``font_px``/``clip_circle`` are forwarded to the label drawing;
    ``polar`` switches the arrow rotation to the polar-stereographic frame.
    ``arrow_grid``/``arrow_scale`` decouple the arrow sampling grid from the
    isoline grid (the disc contours use the SOURCE grid, the arrows use the
    1000x1000 sampled raster). ``contour_color``/``strict_labels``/``
    contour_casing`` are the composite options of ``_draw_contours`` and default
    to the historical behaviour; ``contour_casing_px``/``label_ink``/
    ``label_halo``/``label_halo_px``/``smooth_joins`` are the disc-composite
    overrides (see ``COMPOSITE_DISC_STYLE``).
    """
    def _draw(draw, ss):
        if interval is not None and snow_levels:
            # "Piogge previste": isolinee quota neve ogni 100 m (maggiori 500)
            # con etichette prioritarie + ripiego esaustivo. Solo questo ramo:
            # le altre variabili restano su _draw_contours (byte identici).
            _draw_snow_level_contours(
                draw, sub, cgrid, scale, variant, interval, ss=ss,
                placed=placed, font_px=font_px, clip_circle=clip_circle,
                bg_rgba=contour_bg, label_unit=label_unit or " m",
                stats=snow_stats)
        elif interval is not None:
            _draw_contours(draw, sub, cgrid, scale, variant, interval,
                           ss=ss, placed=placed, force_labels=force_labels,
                           font_px=font_px, clip_circle=clip_circle,
                           color=contour_color, strict_labels=strict_labels,
                           casing_color=contour_casing, bg_rgba=contour_bg,
                           casing_px=contour_casing_px, label_ink=label_ink,
                           label_halo=label_halo, label_halo_px=label_halo_px,
                           smooth_joins=smooth_joins, label_pad_px=label_pad_px,
                           label_gap_px=label_gap_px, label_unit=label_unit)
        if speed_out is not None and dir_out is not None:
            _draw_wind_arrows(draw, speed_out, dir_out,
                              arrow_grid if arrow_grid is not None else cgrid,
                              arrow_scale if arrow_scale is not None else scale,
                              speed_ref, ss=ss, polar=polar)
    return _draw


def _speed_reference(variant, default=40.0):
    """Reference speed (m/s) of a wind speed scale: its last breakpoint."""
    if not variant:
        return default
    try:
        bps = variant.get("breakpoints") or []
    except AttributeError:
        return default
    if not len(bps):
        return default
    try:
        return float(bps[-1])
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------- #
# Region cropping
# --------------------------------------------------------------------------- #
def region_crop(bbox: dict, grid: dict, region):
    """Intersect a domain coverage bbox with a region bbox on the domain grid.

    ``bbox`` is the engine manifest object ``{lat_min,lon_min,lat_max,lon_max}``;
    ``grid`` is the engine ``out_grid`` ``{nx,ny,lonMin,latMin,dx,dy}`` (already
    the domain's crop, matching the frame array shape). ``region`` is a
    ``(lat_min, lon_min, lat_max, lon_max)`` tuple.

    Returns ``(row0, row1, col0, col1, cropped_grid)`` (half-open slices on the
    raw ``(ny, nx)`` array, row 0 = south) or ``None`` when the two boxes do not
    intersect. The cropped grid keeps the SAME ``dx``/``dy`` and snaps to grid
    columns/rows so the result is an exact sub-grid of the domain frame.
    """
    lat_min = max(float(bbox["lat_min"]), float(region[0]))
    lon_min = max(float(bbox["lon_min"]), float(region[1]))
    lat_max = min(float(bbox["lat_max"]), float(region[2]))
    lon_max = min(float(bbox["lon_max"]), float(region[3]))
    if lat_max <= lat_min or lon_max <= lon_min:
        return None

    ny = int(grid["ny"])
    nx = int(grid["nx"])
    dy = float(grid["dy"])
    dx = float(grid["dx"])
    g_lat0 = float(grid["latMin"])
    g_lon0 = float(grid["lonMin"])
    if dx <= 0 or dy <= 0 or nx < 1 or ny < 1:
        return None

    eps = 1e-9
    row0 = int(math.ceil((lat_min - g_lat0) / dy - eps))
    row1 = int(math.floor((lat_max - g_lat0) / dy + eps)) + 1
    col0 = int(math.ceil((lon_min - g_lon0) / dx - eps))
    col1 = int(math.floor((lon_max - g_lon0) / dx + eps)) + 1

    row0 = max(0, min(row0, ny))
    row1 = max(0, min(row1, ny))
    col0 = max(0, min(col0, nx))
    col1 = max(0, min(col1, nx))
    if row1 <= row0 or col1 <= col0:
        return None

    cropped = {
        "nx": col1 - col0,
        "ny": row1 - row0,
        "latMin": round(g_lat0 + row0 * dy, 10),
        "lonMin": round(g_lon0 + col0 * dx, 10),
        "dx": dx,
        "dy": dy,
    }
    return row0, row1, col0, col1, cropped


def resolve_region_bbox(region_value, domain_bbox):
    """Resolve a REGIONS entry to a bbox tuple.

    ``None`` is the 'domain' sentinel: it maps to the engine manifest bbox (the
    whole domain grid). Any other value is already a ``(lat_min, lon_min,
    lat_max, lon_max)`` tuple and is returned unchanged.
    """
    if region_value is None:
        return (float(domain_bbox["lat_min"]), float(domain_bbox["lon_min"]),
                float(domain_bbox["lat_max"]), float(domain_bbox["lon_max"]))
    return region_value


def _is_global_bbox(bbox: dict) -> bool:
    """True when the domain spans (near) the whole globe.

    Thresholds ALIGNED to the client predicate ``fmIsGlobalDomain``
    (``mri-light-1.2.4.11.html``): ``lon_span > 300 || lat_span > 120``.
    """
    return ((float(bbox["lon_max"]) - float(bbox["lon_min"])) > 300.0
            or (float(bbox["lat_max"]) - float(bbox["lat_min"])) > 120.0)


def cropped_bbox(cropped_grid: dict) -> dict:
    """Grid-aligned bbox object for a cropped grid (pixel-centre extremes)."""
    ny = int(cropped_grid["ny"])
    nx = int(cropped_grid["nx"])
    dy = float(cropped_grid["dy"])
    dx = float(cropped_grid["dx"])
    lat_min = float(cropped_grid["latMin"])
    lon_min = float(cropped_grid["lonMin"])
    return {
        "lat_min": round(lat_min, 10),
        "lon_min": round(lon_min, 10),
        "lat_max": round(lat_min + (ny - 1) * dy, 10),
        "lon_max": round(lon_min + (nx - 1) * dx, 10),
    }


def image_bounds(bbox: dict) -> list:
    """Leaflet ``imageOverlay`` bounds ``[[south, west], [north, east]]``."""
    return [
        [float(bbox["lat_min"]), float(bbox["lon_min"])],
        [float(bbox["lat_max"]), float(bbox["lon_max"])],
    ]


# --------------------------------------------------------------------------- #
# Manifest / frame helpers
# --------------------------------------------------------------------------- #
def valid_time_to_filename(valid_time: str) -> str:
    """``2026-10-14T16:00Z`` -> ``2026-10-14T1600`` (matche engine naming)."""
    return str(valid_time).replace(":", "").replace("Z", "")


def read_manifest(path: str) -> dict:
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def frame_array_names(reader) -> list:
    names = []
    for i in range(int(reader.num_children)):
        child = reader.get_child_by_index(i)
        if not child.is_scalar:
            names.append(child.name)
    return names


def read_frame_array(reader, name: str) -> np.ndarray:
    child = reader.get_child_by_name(name)
    if child is None:
        raise KeyError(name)
    arr = child.read_array((slice(None), slice(None)))
    return np.ascontiguousarray(np.asarray(arr, dtype=np.float32))


def write_json(path: str, obj: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def save_webp(rgba: np.ndarray, path: str, quality: int, lossless: bool,
              method: int = 6) -> int:
    img = Image.fromarray(rgba, mode="RGBA")
    # method=6 (default) keeps the historical output byte-compatible; CI passes 4.
    kwargs = {"format": "WEBP", "method": int(method)}
    if lossless:
        kwargs["lossless"] = True
    else:
        kwargs["quality"] = int(quality)
    img.save(path, **kwargs)
    return os.path.getsize(path)


def prune_dir(dir_path: str, keep_files: set) -> int:
    """Delete stale ``*.webp`` in ``dir_path`` that are not in ``keep_files``.

    Returns the number of removed files. Mirrors the engine prune concept so the
    published tree does not grow without bound.
    """
    removed = 0
    try:
        entries = os.listdir(dir_path)
    except OSError:
        return 0
    for name in entries:
        if not name.lower().endswith(".webp"):
            continue
        if name in keep_files:
            continue
        try:
            os.remove(os.path.join(dir_path, name))
            removed += 1
        except OSError:
            pass
    return removed


# --------------------------------------------------------------------------- #
# Incremental render: the list of paths already published on the branch
#
# The workflow already has the branch state cheaply (``git fetch --depth=1
# --filter=blob:none`` + ``git ls-tree -r``: measured 3.6 s / 2.5 MiB for 118.587
# paths, no WebP blob downloaded). It hands that list over as a FILE, one path per
# line, because the renderer runs on the shard, where the published frames are
# NOT on disk -- an ``os.listdir`` here would see the delta and nothing else.
# --------------------------------------------------------------------------- #
def normalize_branch_path(path) -> str:
    """``data\\fm2-rendered/x`` -> ``data/fm2-rendered/x`` (no ``./``, no leading /)."""
    s = str(path or "").strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def existing_key_from_path(path):
    """``((region, domain, run_id, var), file)`` from one published WebP path.

    The published layout is
    ``<prefix>/<region>/<domain>/runs/<run_id>/<var>/<file>.webp`` and the key is
    built from the TAIL, so the branch-root prefix the caller prepends
    (``data/fm2-rendered`` in CI, an absolute checkout locally) is irrelevant.
    Returns ``None`` for a line that does not have that shape.
    """
    parts = normalize_branch_path(path).split("/")
    if len(parts) < 6 or parts[-4] != EXISTING_LIST_RUNS_COMPONENT:
        return None
    region, domain, run_id, var, name = (parts[-6], parts[-5], parts[-3],
                                         parts[-2], parts[-1])
    if not (region and domain and run_id and var and name):
        return None
    return (region, domain, run_id, var), name


def load_existing_list(path: str):
    """Read a published-path list: ``({(region, domain, run_id, var): {file}}, stats)``.

    Blank lines and ``#`` comments are skipped. Lines that do not parse as a
    published WebP path are counted in ``stats["ignored"]`` and dropped: they can
    protect nothing from the prune, so the caller prints the count instead of
    pretending the list was understood.
    """
    table: dict = {}
    stats = {"lines": 0, "kept": 0, "ignored": 0, "sample": []}
    with open(path, "r", encoding="utf-8-sig") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            stats["lines"] += 1
            parsed = existing_key_from_path(line)
            if parsed is None:
                stats["ignored"] += 1
                if len(stats["sample"]) < 5:
                    stats["sample"].append(line)
                continue
            key, name = parsed
            table.setdefault(key, set()).add(name)
            stats["kept"] += 1
    return table, stats


def valid_time_from_webp_name(name: str):
    """``2026-10-14T1600.webp`` -> ``2026-10-14T16:00Z`` (inverse of the writer)."""
    stem = str(name or "")
    if stem.lower().endswith(".webp"):
        stem = stem[:-5]
    m = _VALID_STEM_RE.match(stem)
    if not m:
        return None
    return "%s-%s-%sT%s:%sZ" % m.groups()


def frames_from_names(names) -> list:
    """Manifest frame records rebuilt from file NAMES alone (``bytes`` unknown).

    Used when the shard has no per-variable manifest: the branch list is the only
    source of "which frames are published", so the file name gives the
    ``valid_time`` and ``bytes`` stays ``None`` -- the size is not in the list and
    a zero would be a lie. The client builds the WebP URLs from ``dir`` +
    ``valid_times`` and never reads ``bytes``.
    """
    recs = []
    for name in sorted(names):
        vt = valid_time_from_webp_name(name)
        if vt is None:
            continue
        recs.append({"file": name, "valid_time": vt, "bytes": None})
    return recs


def merge_frame_records(seed_records, fresh_records):
    """UNION of the already published records and the ones just rendered.

    Returns ``(records, keep_names)``. Keyed by ``file`` and a freshly rendered
    record WINS (its ``bytes`` is measured, not the ``None`` of a record rebuilt
    from a file name). ``records`` is sorted by ``valid_time`` and excludes the
    entries without a string time (the client reads ``valid_times``); their file
    names stay in ``keep_names`` so an unparseable name is never pruned.
    """
    merged = {}
    for rec in list(seed_records or ()):
        if isinstance(rec, dict) and rec.get("file"):
            merged[rec["file"]] = rec
    for rec in list(fresh_records or ()):
        if isinstance(rec, dict) and rec.get("file"):
            merged[rec["file"]] = rec
    records = [r for r in merged.values() if isinstance(r.get("valid_time"), str)]
    records.sort(key=lambda r: r["valid_time"])
    return records, set(merged)


def var_publish_state(vdir: str, known_files, palette_sha: str,
                      declared_palette: str | None = None,
                      expected_version: str = WEBP_VERSION,
                      scale_sha: str | None = None) -> dict:
    """What of one published ``<region>/<domain>/runs/<run>/<var>`` dir is reusable.

    ``known_files`` are the names the branch list says are published in that
    directory; ``vdir`` is where they would live. Returns
    ``{"files": set, "listed": set, "frames": [rec], "reuse": bool, "reason": str}``
    where

      * ``files``  = every name we must NOT prune (list union manifest), i.e. the
        seed of the prune keep-set;
      * ``listed`` = the names the BRANCH LIST alone proves published. This -- not
        ``files`` -- is what the incremental skip may trust: a per-variable
        ``latest.json`` can name frames whose WebP are gone (interrupted render,
        failed push) and skipping those would publish a 404;
      * ``frames`` = the manifest records to carry over (from ``latest.json`` when
        it exists, rebuilt from the file names otherwise), so the union manifest
        always covers every file we keep;
      * ``reuse``  = True ONLY when the on-disk manifest proves the pixels were
        produced by THIS ``WEBP_VERSION`` and THIS palette. A missing manifest, a
        version change and a palette change all mean "render the whole variable":
        the list alone cannot prove which colours the published pixels have.

    ``scale_sha`` is the digest of the variable's OWN scale (``scale_sha256``).
    When the manifest carries ``palette_var_sha256`` that is the proof used, so a
    colour change in one scale re-renders only that variable; manifests written
    before that field existed carry only the whole-file ``palette_sha256`` and
    are compared the historical way.
    """
    files = set(known_files or ())
    state = {"files": files, "listed": set(files), "frames": [], "reuse": False,
             "reason": "no_manifest"}
    mpath = os.path.join(vdir, "latest.json")
    manifest = None
    if os.path.isfile(mpath):
        try:
            manifest = read_manifest(mpath)
        except Exception as exc:
            print("  ! %s: manifest illeggibile (%s)" % (mpath, exc), file=sys.stderr)
            manifest = None
    if isinstance(manifest, dict):
        if manifest.get("version") != expected_version:
            state["reason"] = "version_changed"
        else:
            # Impronta PER VARIABILE: quando il manifest la porta si confronta
            # SOLO quella (una scala cambiata non invalida le altre variabili).
            var_proof = _clean_palette_sha(manifest.get("palette_var_sha256"))
            if var_proof is not None:
                if not scale_sha:
                    state["reason"] = "scale_unknown"
                elif var_proof != scale_sha:
                    state["reason"] = "scale_changed"
                else:
                    state["reuse"] = True
                    state["reason"] = "manifest"
            else:
                proof = manifest.get("palette_sha256") or declared_palette
                if not proof:
                    state["reason"] = "palette_unknown"
                elif proof != palette_sha:
                    state["reason"] = "palette_changed"
                else:
                    state["reuse"] = True
                    state["reason"] = "manifest"
    elif declared_palette and files:
        # Nessun manifest (shard senza checkout): l'unica prova disponibile e'
        # l'asserzione esplicita dell'operatore sulla palette gia' pubblicata.
        state["reuse"] = declared_palette == palette_sha
        state["reason"] = "declared" if state["reuse"] else "palette_changed"
    frames = []
    if isinstance(manifest, dict):
        for rec in (manifest.get("frames") or []):
            if isinstance(rec, dict) and rec.get("file"):
                frames.append(rec)
                files.add(rec["file"])
    # Elenco e manifest devono raccontare la stessa cosa: un file elencato ma
    # assente dal manifest non puo' sparire dal manifest (resterebbe pubblicato
    # senza entry) ne' essere potato (e' pubblicato). Si ricostruisce la entry.
    if frames:
        known_in_frames = {rec["file"] for rec in frames}
        frames.extend(frames_from_names(files - known_in_frames))
    else:
        frames = frames_from_names(files)
    state["frames"] = frames
    return state


def prune_published_dir(vdir: str, keep: set, incremental: bool, known: set,
                        label: str = "") -> int:
    """``prune_dir`` with the incremental guard rail; returns the removed count.

    With ``--existing-list`` an EMPTY known set for a directory that is not empty
    on disk is the signature of the trap (a list that says "nothing published"
    while the artifact holds WebP because the ENTRY does not match the layout).
    Deleting a whole directory of published images is never the intent of an
    incremental render, so in that case the prune is SKIPPED and reported.
    """
    if incremental and not known:
        try:
            present = [n for n in os.listdir(vdir) if n.lower().endswith(".webp")]
        except OSError:
            present = []
        if present:
            print("  ! prune saltato per %s: nessun path pubblicato nell'elenco ma "
                  "%d WebP presenti (elenco non corrispondente?)"
                  % (label or vdir, len(present)), file=sys.stderr)
            return 0
    removed = prune_dir(vdir, keep)
    if incremental and removed:
        print("  [prune] %s: %d WebP rimossi (%d tenuti)"
              % (label or vdir, removed, len(keep)))
    return removed


# --------------------------------------------------------------------------- #
# Parallel render workers
#
# The heavy part of a frame is PER (frame, variable): the .om array read, the
# Mercator row resampling, the palette lookup, the (optional) isoline/arrow
# overlay and the WebP encode. All of it scales with PIXELS, so threads would
# contend on the GIL for numpy/python work and on libwebp for the encode:
# separate PROCESSES are the only way to use the 4 vCPUs of the runner.
#
# Unit of work = one (frame, variable) across ALL regions: the frame array is
# read once in the worker (OmFileReader is not picklable), then every region is
# rendered from that same array. The parent keeps only metadata, so the task
# order cannot change the output: workers write the deterministic
# ``<region>/<domain>/<var>/<VALID>.webp`` names and return sizes.
# --------------------------------------------------------------------------- #
DEFAULT_MAX_WORKERS = 4


def default_workers() -> int:
    """Default worker count: min(4, cpu_count) -- the runner has 4 vCPU."""
    return max(1, min(DEFAULT_MAX_WORKERS, os.cpu_count() or 1))


def _crop_spec(crops: dict) -> dict:
    """Picklable crop descriptors (the resampler closure is rebuilt per worker)."""
    spec = {}
    for rname, crop in crops.items():
        spec[rname] = {
            "row0": crop["row0"],
            "row1": crop["row1"],
            "col0": crop["col0"],
            "col1": crop["col1"],
            "grid": crop["grid"],
            "scale": crop["scale"],
            "font_px": int(crop.get("font_px") or 0),
        }
        if crop.get("kind") == "polar":
            spec[rname].update({
                "kind": "polar",
                "disc_size": int(crop["disc_size"]),
                "edge_lat": float(crop["edge_lat"]),
                "max_lat": float(crop["max_lat"]),
                "font_forced": bool(crop.get("font_forced")),
            })
    return spec


def _finalise_crop(item: dict) -> dict:
    """Build the unpicklable parts of a crop (resampler + overlay geometry)."""
    if item.get("kind") == "polar":
        size = int(item["disc_size"])
        item["resample"] = build_polar_resampler(item["grid"], size,
                                                 item["edge_lat"])
        # Isolines: SOURCE grid projected vertex by vertex (same cost as the
        # strip). Arrows: 1000x1000 sampled raster with an identity grid.
        item["overlay_grid"] = polar_contour_grid(item["grid"], size,
                                                  item["edge_lat"])
        item["arrow_grid"] = polar_overlay_grid(size)
        item["center"] = (size - 1) * 0.5
        item["radius"] = item["center"]
        # `projection` MUST be the string the client accepts; the geometry is
        # published separately in `projection_meta`.
        item["projection"] = POLAR_PROJECTION
        item["projection_meta"] = polar_projection_meta(size, item["edge_lat"],
                                                        item["max_lat"])
    else:
        item["resample"] = build_row_resampler(item["grid"], item["scale"])
    return item


def _crops_from_spec(spec: dict) -> dict:
    crops = {}
    for rname, crop in spec.items():
        crops[rname] = _finalise_crop(dict(crop))
    return crops


_WORKER_STATE: dict = {}


def _worker_state_init(scales, out_root, domain, run_id, crops, quality,
                       lossless, method, grid=None, normals=None):
    """Populate the per-process render state (pool initializer or serial path).

    ``grid`` is the frame's engine ``out_grid`` and ``normals`` the validated
    climatology spec (``load_normals``): both are needed to build an anomaly on
    the SOURCE grid inside the worker. ``None`` disables the anomaly path, so a
    call without them behaves exactly like before.
    """
    _WORKER_STATE.clear()
    _WORKER_STATE.update({
        "scales": scales,
        "out_root": out_root,
        "domain": domain,
        "run_id": run_id,
        "crops": crops,
        "quality": quality,
        "lossless": lossless,
        "method": method,
        "lookups": {},
        "variants": {},
        "grid": grid,
        "normals": normals,
        # var -> norm(clat, clon, month), built once per worker process: the
        # closure is not picklable, the spec it comes from is.
        "anom_norms": {},
    })


def _worker_pid(_ignored=None):
    """Pool probe: forces spawn + initializer and returns the worker pid."""
    return os.getpid()


def _worker_state_init_spec(scales, out_root, domain, run_id, crop_spec,
                            quality, lossless, method, grid=None, normals=None):
    """Pool initializer: rebuild the (unpicklable) resamplers in the worker."""
    _worker_state_init(scales, out_root, domain, run_id,
                       _crops_from_spec(crop_spec), quality, lossless, method,
                       grid=grid, normals=normals)


def _render_var_task(payload) -> dict:
    """Render one (frame, variable) for the regions that still miss it.

    Runs inside a worker process (or in-process when ``--workers 1``). Only
    whole-frame array reads are done here; a read failure is RETURNED (the
    parent prints the same ``! <valid>/<var> read failed`` line the serial
    loop printed) while write/encode errors propagate and abort the domain.

    ``payload`` = ``(frame_path, var, valid_time, base_name, regions)`` where
    ``regions`` is the list of regions whose WebP is missing (``None`` = all of
    them, the historical full render). The array is read ONCE and cropped per
    requested region: skipping a published region saves the encode + the write,
    never the read.

    A COMPOSITE variable (``COMPOSITE_VARS``) reads TWO arrays of the frame: its
    raster paints the image and its second field draws the isolines. Everything
    else — crop, resampler, font, output path — is the same code, so a composite
    lands in the same per-variable directory and the incremental path sees it as
    one more (region, variable, frame) cell.

    An ANOMALY variable (``ANOMALY_VARS``) reads ONE array (its ``source``) and
    subtracts the normals of the frame's month ON THE SOURCE GRID, right after
    the read: every crop below is then a crop of the anomaly, never a crop of a
    field whose normal is applied later (which would shift the isoline grid).
    They are rendered only for ``ANOMALY_REGIONS`` (the parent already restricts
    the region list; the guard here is the second lock).
    """
    frame_path, var, valid_time, base_name, regions = payload
    st = _WORKER_STATE
    scales = st["scales"]
    comp = composite_def(var)
    anom = anomaly_def(var)
    palette = palette_var(var)
    snow_telemetry = {}

    # Il composito giornaliero NON e' per-frame: lo produce il post-pass
    # (render_precip_snow_daily_pass) con l'accumulo su tutti i frame.
    if is_daily_composite(var):
        return {"var": var, "valid_time": valid_time,
                "skip": "daily_post_pass"}

    if var not in st["lookups"]:
        st["lookups"][var] = make_lookup(scales, palette, "light")
    lk = st["lookups"][var]
    if lk is None:
        return {"var": var, "valid_time": valid_time, "skip": "no_scale"}

    if var not in st["variants"]:
        st["variants"][var] = _scale_variant(scales, palette, "light")
    variant = st["variants"][var]
    unit = variant.get("unit") if variant else None

    interval = contour_interval_for(var)     # region-independent fallback
    dir_name = ARROW_VARS.get(var)
    speed_ref = _speed_reference(variant) if dir_name else 0.0
    # A CODE (weather_code) is resampled NEAREST-NEIGHBOUR on every axis: the
    # bilinear/2-tap paths are for magnitudes. See CATEGORICAL_VARS.
    categorical = is_categorical(var)
    force_labels = var in {"pressure_msl", "surface_pressure",
                           "geopotential_height_500hPa",
                           "geopotential_height_850hPa",
                           "geopotential_height_1000hPa"}
    if comp:
        # Il raster del composito non porta valori scritti (i colori bastano) e
        # le sue isolinee SONO il secondo campo: sempre etichettate e senza
        # frecce.
        force_labels = True

    try:
        reader = OmFileReader(frame_path)
    except Exception as exc:
        return {"var": var, "valid_time": valid_time,
                "error": "cannot open %s: %s" % (frame_path, exc)}
    try:
        try:
            arr = read_frame_array(reader, anom["source"] if anom
                                   else (palette if comp else var))
        except Exception as exc:
            return {"var": var, "valid_time": valid_time,
                    "error": "%s/%s read failed: %s" % (valid_time, var, exc)}

        # Composito: il secondo campo dello stesso frame disegna le isolinee.
        iso_arr = None
        if comp and comp.get("isobars"):
            try:
                iso_arr = read_frame_array(reader, comp["isobars"])
            except Exception as exc:
                return {"var": var, "valid_time": valid_time,
                        "error": "%s/%s read failed: %s"
                                 % (valid_time, comp["isobars"], exc)}
        # 1.3.1.15 - composito "Piogge previste": gli altri campi dello STESSO
        # frame (neve, frazione neve, temperature e geopotenziali per la quota).
        comp_fields_arr = None
        if comp and comp.get("kind") == "precip_snowlevel":
            try:
                comp_fields_arr = {}
                for _fn in comp["fields"]:
                    if _fn == comp["raster"]:
                        continue        # gia' letto in `arr`
                    comp_fields_arr[_fn] = read_frame_array(reader, _fn)
            except Exception as exc:
                return {"var": var, "valid_time": valid_time,
                        "error": "%s/%s read failed: %s"
                                 % (valid_time, var, exc)}

        # Wind arrows: the direction array has no color scale of its own; it
        # is read explicitly from the SAME frame (one read per direction var,
        # exactly like the per-frame dir_cache of the serial loop).
        dir_arr = None
        dir_error = None
        if dir_name:
            try:
                dir_arr = _unwrap_direction(read_frame_array(reader, dir_name))
            except Exception as exc:
                dir_error = "%s/%s read failed: %s" % (valid_time, dir_name, exc)

        # Fase solida: `snow_fraction` / `snow_fraction_6h` sta nello STESSO
        # frame della precipitazione (SNOW_HATCH_SOURCE). La lettura e'
        # opzionale: se l'array non c'e' la variabile si rende senza tratteggio.
        snow_arr = None
        snow_name = SNOW_HATCH_SOURCE.get(var)
        if snow_name:
            try:
                snow_arr = read_frame_array(reader, snow_name)
            except Exception:
                snow_arr = None
    finally:
        try:
            reader.close()
        except Exception:
            pass

    # Anomalia: campo - norma del mese, calcolata SULLA GRIGLIA SORGENTE e prima
    # di ogni crop/resample, cosi' il resample lavora gia' su un'anomalia (non su
    # due campi con griglie e norme diverse).
    palette_scale = 1.0
    if anom:
        spec = st.get("normals")
        grid = st.get("grid")
        if not spec or not isinstance(grid, dict):
            return {"var": var, "valid_time": valid_time,
                    "error": "%s/%s: climatologia non caricata" % (valid_time, var)}
        if anom["normals"] not in spec["fields"]:
            return {"var": var, "valid_time": valid_time,
                    "error": "%s/%s: la climatologia non ha il campo %r"
                             % (valid_time, var, anom["normals"])}
        if var not in st["anom_norms"]:
            st["anom_norms"][var] = normals_norm(spec, anom["normals"])
        try:
            month = valid_time_month(valid_time)
            arr = anomaly_grid(arr, st["anom_norms"][var], grid, month)
        except Exception as exc:
            return {"var": var, "valid_time": valid_time,
                    "error": "%s/%s: anomalia non calcolabile (%s)"
                             % (valid_time, var, exc)}
        palette_scale = float(anom.get("palette_scale") or 1.0)

    comp_kind = comp.get("kind") if comp else None
    snow_lookup = None
    rain_arr = snow_val_arr = snow_mask_arr = snow_level_arr = None
    if comp_kind == "precip_snowlevel":
        # Campi calcolati sulla griglia SORGENTE, prima di crop/resample: la
        # maschera neve, i due raster (pioggia/neve) e la quota neve (isolinee).
        if comp_fields_arr is None or any(
                _fn not in comp_fields_arr for _fn in comp["fields"]
                if _fn != comp["raster"]):
            return {"var": var, "valid_time": valid_time,
                    "error": "%s/%s: campi del composito mancanti"
                             % (valid_time, var)}
        snow_scale = comp["snow_scale"]
        if snow_scale not in st["lookups"]:
            st["lookups"][snow_scale] = make_lookup(scales, snow_scale, "light")
        snow_lookup = st["lookups"][snow_scale]
        if snow_lookup is None:
            return {"var": var, "valid_time": valid_time, "skip": "no_scale"}
        rain_arr, snow_val_arr, snow_mask_arr, snow_level_arr = \
            precip_snow_fields(
                arr,
                comp_fields_arr["snowfall_water_equivalent"],
                comp_fields_arr["snow_fraction"],
                comp_fields_arr["temperature_850hPa"],
                comp_fields_arr["temperature_500hPa"],
                comp_fields_arr["geopotential_height_1000hPa"],
                comp_fields_arr["geopotential_height_850hPa"],
                comp_fields_arr["geopotential_height_500hPa"],
                threshold=comp["snow_fraction_threshold"],
                offset_m=comp["snow_level_offset_m"])

    files = []
    for rname, crop in st["crops"].items():
        if regions is not None and rname not in regions:
            continue          # cella gia' pubblicata: ne' encode ne' scrittura
        if anom and rname not in ANOMALY_REGIONS:
            # Seconda serratura: le anomalie esistono solo su europa/north.
            continue
        if comp and not composite_allowed(var, st["domain"], rname):
            # Seconda serratura: composito ristretto a dominio/regione (Italia).
            continue
        sub = arr[crop["row0"]:crop["row1"], crop["col0"]:crop["col1"]]
        polar = crop.get("kind") == "polar"
        mask = None
        if comp_kind == "precip_snowlevel":
            if polar:
                continue          # composito solo Mercatore (regione italia)
            _r0, _r1 = crop["row0"], crop["row1"]
            _c0, _c1 = crop["col0"], crop["col1"]
            r_out = crop["resample"](rain_arr[_r0:_r1, _c0:_c1])
            s_out = crop["resample"](snow_val_arr[_r0:_r1, _c0:_c1])
            m_out = crop["resample"](snow_mask_arr[_r0:_r1, _c0:_c1])
            rgba_rain = lk(r_out)
            rgba_snow = snow_lookup(s_out)
            snow_sel = m_out >= float(comp["snow_fraction_threshold"])
            rgba = np.where(snow_sel[:, :, None], rgba_snow,
                            rgba_rain).astype(np.uint8)
            arr_out = r_out
            overlay_grid = crop["grid"]
            overlay_scale = crop["scale"]
            clip_circle = None
        elif polar:
            arr_out, mask = crop["resample"](sub, categorical=categorical)
            overlay_grid = crop["overlay_grid"]
            overlay_scale = 1
            clip_circle = (crop["center"], crop["center"], crop["radius"])
        else:
            arr_out = crop["resample"](sub, categorical=categorical)
            overlay_grid = crop["grid"]
            overlay_scale = crop["scale"]
            clip_circle = None
        if comp_kind != "precip_snowlevel":
            rgba = lk(arr_out if palette_scale == 1.0 else arr_out * palette_scale)
            if mask is not None:
                # Polar disc: HARD circular alpha mask (0 outside the 20N circle).
                rgba = mask_rgba_to_disc(rgba, mask)

        # Tratteggio della fase solida: sopra il raster, sotto le isolinee.
        if snow_arr is not None:
            ssub = snow_arr[crop["row0"]:crop["row1"],
                            crop["col0"]:crop["col1"]]
            if polar:
                snow_out = crop["resample"](ssub)[0]
            else:
                snow_out = crop["resample"](ssub)
            rgba = apply_snow_hatch(rgba, snow_out)

        # Isolines (with values) and wind arrows are drawn on a separate RGBA
        # layer and alpha-composited: the base raster is NEVER resampled.
        if interval is not None or dir_arr is not None or iso_arr is not None:
            iso_sub = sub
            if comp_kind == "precip_snowlevel":
                iso_sub = snow_level_arr[crop["row0"]:crop["row1"],
                                         crop["col0"]:crop["col1"]]
            elif iso_arr is not None:
                iso_sub = iso_arr[crop["row0"]:crop["row1"],
                                  crop["col0"]:crop["col1"]]
            dir_out = None
            if dir_arr is not None:
                dsub = dir_arr[crop["row0"]:crop["row1"],
                               crop["col0"]:crop["col1"]]
                # The direction is DEGREES (a magnitude): always continuous.
                if polar:
                    dir_out = crop["resample"](dsub)[0]
                else:
                    dir_out = crop["resample"](dsub)
            interval_r = (contour_interval_for(var, rname)
                          if comp else interval)
            # Stile del composito: SOLO il disco polare prende il nero su bianco
            # (COMPOSITE_DISC_STYLE). ``style`` None = comportamento storico, che
            # e' quello che tiene byte-identiche le altre regioni.
            style = composite_style(polar) if comp else None
            font_r = crop.get("font_px")
            if comp:
                if style is not None:
                    forced = int(crop.get("font_px") or 0) \
                        if crop.get("font_forced") else 0
                    font_r = composite_disc_font_px(
                        int(crop.get("disc_size") or 0), forced)
                else:
                    font_r = max(int(font_r or LABEL_FONT_PX),
                                 COMPOSITE_LABEL_FONT_PX)
            snow_stats = {} if comp_kind == "precip_snowlevel" else None
            rgba = _apply_overlay(rgba, _overlay_drawer(
                iso_sub, overlay_grid, overlay_scale,
                variant, interval_r, [], force_labels=force_labels,
                speed_out=arr_out if dir_out is not None else None,
                dir_out=dir_out, speed_ref=speed_ref,
                font_px=font_r, clip_circle=clip_circle,
                polar=polar, arrow_grid=crop.get("arrow_grid"),
                arrow_scale=1 if polar else None,
                contour_color=(style or comp)["isobar_color"] if comp else None,
                strict_labels=bool(comp and comp.get("strict_labels")),
                contour_casing=((style or comp).get("isobar_casing")
                                if comp else None),
                contour_casing_px=(style or {}).get("isobar_casing_px"),
                label_ink=(style or {}).get("label_ink"),
                label_halo=(style or {}).get("label_halo"),
                label_halo_px=(style or {}).get("label_halo_px"),
                smooth_joins=bool((style or {}).get("smooth_joins")),
                label_pad_px=(style or {}).get("label_pad_px"),
                label_gap_px=(style or {}).get("label_gap_px"),
                # L'adattivo resta acceso SOLO fuori dal disco: nel disco
                # l'inchiostro e' fisso e ``bg_rgba`` viene ignorato comunque.
                contour_bg=(rgba if (comp and (style is None or bool(
                    style.get("adaptive_labels")))) else None),
                label_unit=((style or comp).get("label_unit")
                            if comp else None),
                snow_levels=(comp_kind == "precip_snowlevel"),
                snow_stats=snow_stats),
                ss=POLAR_OVERLAY_SUPERSAMPLE if polar else None)
            if snow_stats is not None:
                snow_telemetry[rname] = {
                    "levels": len(snow_stats.get("levels") or []),
                    "labels": len(snow_stats.get("labels") or []),
                    "missing_levels": [int(x) for x in
                                       (snow_stats.get("missing_levels") or [])],
                    "overlaps": int(snow_stats.get("overlaps") or 0),
                }
            if mask is not None:
                # The overlay (isolines/labels/arrows) is composited on the full
                # square: reapply the disc mask so alpha stays EXACTLY 0 outside
                # the 20N circle. Inside the circle the composite is untouched.
                rgba = mask_rgba_to_disc(rgba, mask)

        vdir = _theme_var_dir(st["out_root"], rname, st["domain"], var, "light",
                              st["run_id"])
        os.makedirs(vdir, exist_ok=True)
        _prune_legacy_theme_dirs(st["out_root"], rname, st["domain"], var)
        wpath = os.path.join(vdir, base_name + ".webp")
        size = save_webp(rgba, wpath, st["quality"], st["lossless"],
                         st["method"])
        files.append({"region": rname, "file": base_name + ".webp",
                      "bytes": size})

    result = {"var": var, "valid_time": valid_time, "unit": unit,
              "files": files, "dir_error": dir_error}
    if snow_telemetry:
        result["snow_telemetry"] = snow_telemetry
    return result


def _run_var_tasks(executor, payloads: list):
    """Run one frame's per-variable tasks; return ``(results, executor)``.

    ``executor`` is ``None`` on the serial path. A dead pool (e.g. the runner's
    OOM killer) is reported once and the frame is retried SERIALLY: file names
    are deterministic, so the retry overwrites the same WebPs and the final
    output is identical.
    """
    if executor is None:
        return [_render_var_task(p) for p in payloads], None
    futures = [executor.submit(_render_var_task, p) for p in payloads]
    try:
        return [f.result() for f in futures], executor
    except concurrent.futures.process.BrokenProcessPool as exc:
        print("  ! pool di render morto (%s): degrado a 1 worker" % exc,
              file=sys.stderr)
        executor.shutdown(wait=False, cancel_futures=True)
        return [_render_var_task(p) for p in payloads], None


# --------------------------------------------------------------------------- #
# Core render loop
# --------------------------------------------------------------------------- #
def _utcnow_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _run_id(reference_time: str | None) -> str:
    """Stable, path-safe identifier ordered chronologically for a model run."""
    cleaned = re.sub(r"[^0-9A-Za-z]", "", str(reference_time or ""))
    return cleaned or _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _theme_var_dir(out_root: str, region: str, domain: str, var: str, theme: str,
                   run_id: str | None = None) -> str:
    """Output directory for one region/domain/run/var/theme.

    1.2.4.13: the dark theme has been REMOVED (light only), so the output
    directory is ALWAYS the plain ``<region>/<domain>/<var>`` path: there is no
    ``dark/`` subdirectory any more.
    """
    if run_id:
        return os.path.join(out_root, region, domain, "runs", run_id, var)
    return os.path.join(out_root, region, domain, var)


def _prune_legacy_theme_dirs(out_root: str, region: str, domain: str, var: str) -> None:
    """Remove the legacy ``<var>/dark/`` subtree published by 1.2.4.12.

    ``prune_dir`` only deletes the stale ``*.webp`` files, so without this the
    dark subtree would stay in the published tree forever.
    """
    vdir = os.path.join(out_root, region, domain, var)
    shutil.rmtree(os.path.join(vdir, "dark"), ignore_errors=True)


def render_domain(domain_dir: str, out_root: str, scales: dict, args, regions: dict) -> tuple:
    """Render one domain into every intersecting region, for every requested theme.

    Returns ``(ok_frames, skipped, err, contrib, frames_done, bytes_written)``
    where ``contrib`` is a dict
    ``{region: {"bbox":..., "grid":..., "bounds":..., "variables": {...}}}``
    used by the caller to assemble each region ``index.json``, ``frames_done``
    is the number of ``.om`` frames actually opened/processed and
    ``bytes_written`` the total size of the WebP files produced (observability).
    """
    manifest_path = (args.watch_manifest or
                     os.path.join(domain_dir, "latest.json"))
    if args.watch_manifest:
        while True:
            try:
                manifest = read_manifest(manifest_path)
                break
            except (OSError, ValueError):
                time.sleep(0.25)
    else:
        if not os.path.isfile(manifest_path):
            return 0, 0, "no latest.json", {}, 0, 0
        manifest = read_manifest(manifest_path)
    if manifest.get("noop"):
        domain = os.path.basename(os.path.normpath(domain_dir))
        print("  [noop] %s: manifest invariato, nessun WebP da rigenerare" % domain)
        return 0, 0, "noop", {}, 0, 0
    grid = manifest.get("grid")
    bbox = manifest.get("bbox")
    frames = manifest.get("frames") or []
    domain = os.path.basename(os.path.normpath(domain_dir))
    reference_time = manifest.get("reference_time")
    run_id = _run_id(reference_time)
    # ORIZZONTE: il manifest del motore porta `expected_frames` (orizzonte del
    # MODELLO, es. 85 per ECMWF); per i manifest scritti prima del fix si usa
    # la tabella condivisa; `len(valid_times)` resta il minimo (un run piu'
    # lungo della tabella non va mai sottostimato). PRIMA il valore era
    # `len(valid_times)`, cioe' il prefisso trovato: 50/85 veniva scritto
    # "100%" nell'indice (difetto misurato il 2026-12-01).
    try:
        declared_expected = int(manifest.get("expected_frames") or 0)
    except (TypeError, ValueError):
        declared_expected = 0
    valid_times = manifest.get("valid_times") or frames
    # Un run DICHIARATO COMPLETO dalla sorgente vale il suo orizzonte (anche se
    # corto); solo per un run in pubblicazione si applica il pavimento del
    # modello. Il flag arriva dal manifest del motore (`run_source.completed`).
    source_completed = (manifest.get("run_source") or {}).get("completed") is True
    expected_frames = max(declared_expected, len(valid_times) or 0)
    if not source_completed:
        expected_frames = max(expected_frames,
                              int(model_horizon_frames(domain) or 0))
    if (not isinstance(grid, dict) or not isinstance(bbox, dict)
            or (not frames and not args.watch_manifest)):
        return 0, 0, "manifest missing grid/bbox/frames", {}, 0, 0

    if args.limit_frames and args.limit_frames > 0:
        frames = frames[:args.limit_frames]

    domain = os.path.basename(os.path.normpath(domain_dir))
    if args.domains and domain not in args.domains:
        return 0, 0, None, {}, 0, 0

    # Pre-compute the per-region crop + Mercator resampler for this domain.
    forced_font = int(getattr(args, "label_font_px", 0) or 0)
    north_projection = str(getattr(args, "north_projection", "strip") or "strip")
    try:
        disc_size = int(getattr(args, "north_disc_size", 1000) or 1000)
    except (TypeError, ValueError):
        disc_size = 1000
    disc_size = max(64, min(disc_size, 4000))
    crops = {}
    for rname in regions:
        if (rname == DOMAIN_REGION and DOMAIN_REGION_SKIP_GLOBAL
                and _is_global_bbox(bbox)):
            continue
        if (rname == NORTH_REGION and NORTH_REGION_SKIP_NON_GLOBAL
                and not _is_global_bbox(bbox)):
            continue
        rbbox = resolve_region_bbox(regions[rname], bbox)
        cr = region_crop(bbox, grid, rbbox)
        if cr is None:
            continue
        row0, row1, col0, col1, cgrid = cr
        if rname == NORTH_REGION and north_projection == "disc":
            max_lat = (float(cgrid["latMin"])
                       + (int(cgrid["ny"]) - 1) * float(cgrid["dy"]))
            if max_lat < 89.9:
                print("  ! north disc: il dominio arriva a %.3fN, il polo "
                      "(90N) resta trasparente" % max_lat, file=sys.stderr)
            crops[rname] = _finalise_crop({
                "kind": "polar",
                "row0": row0, "row1": row1, "col0": col0, "col1": col1,
                "grid": cgrid,
                "scale": 1,
                "disc_size": disc_size,
                "edge_lat": NORTH_DISC_EDGE_LAT,
                "max_lat": min(90.0, max_lat),
                "font_px": label_font_px(disc_size, disc_size, forced_font,
                                         region=rname, disc=True),
                # Un font FORZATO da riga di comando deve vincere anche sul
                # composito (che altrimenti usa composite_disc_font_px): senza
                # questo flag i due casi "29 automatico" e "29 forzato" sarebbero
                # indistinguibili nel crop.
                "font_forced": bool(forced_font),
            })
            continue
        scale = resolve_upsample(args, cgrid["nx"], cgrid["ny"])
        _max_w = REGION_MAX_OUT_W.get(rname) if _is_global_bbox(bbox) else None
        if _max_w:
            scale = fit_scale_to_width(int(cgrid["nx"]), scale, int(_max_w))
        out_w = (int(cgrid["nx"]) - 1) * scale + 1
        out_h = (int(cgrid["ny"]) - 1) * scale + 1
        # Pixel quadrato in Mercatore (``REGION_PIXEL_ASPECT``): la larghezza
        # resta quella prodotta dal dato, il NUMERO DI RIGHE viene dedotto
        # dall'estensione in Mercatore del crop. Solo una regione in tabella
        # riceve la chiave ``out_ny``, quindi tutte le altre tengono il grid
        # dict storico -> byte identici.
        out_h_asp = out_h
        crop_grid = cgrid
        if REGION_PIXEL_ASPECT.get(rname) == "mercator":
            rows = mercator_out_rows(cgrid, scale)
            if rows > 0 and rows != out_h:
                out_h_asp = rows
                crop_grid = dict(cgrid)
                crop_grid["out_ny"] = rows
        crops[rname] = _finalise_crop({
            "row0": row0, "row1": row1, "col0": col0, "col1": col1,
            "grid": crop_grid,
            "scale": scale,
            "font_px": label_font_px(out_w, out_h_asp, forced_font, region=rname),
        })
    if not crops:
        return 0, 0, "no region intersection", {}, 0, 0

    # --defer-regions (es. north): le regioni indicate si rendono DOPO tutte
    # le altre, cosi' i blocchi pubblicati durante il render contengono solo
    # la vista iniziale (europa/italia: ~39% dei byte) e il disco polare
    # (~61% dei byte del run) non la ritarda. Stessi file, stessi pixel:
    # cambia solo l'ordine di scrittura (verificato byte-identico nei test).
    _defer_names = [r for r in (_split_csv(getattr(args, "defer_regions", "")) or [])
                    if r in crops]
    deferred = []
    if _defer_names and len(_defer_names) < len(crops):
        _defer_set = set(_defer_names)
        deferred = [r for r in crops if r in _defer_set]
        active = [r for r in crops if r not in _defer_set]
        print("  [defer] regioni dopo le altre: %s (prima: %s)"
              % (",".join(deferred), ",".join(active)))
    else:
        active = list(crops)

    def _crop_label(name):
        crop = crops[name]
        if crop.get("kind") == "polar":
            return "%s disc %d" % (name, crop["disc_size"])
        cg = crop["grid"]
        grid_nx = int(cg["nx"])
        grid_ny = int(cg["ny"])
        out_w = (grid_nx - 1) * int(crop["scale"]) + 1
        out_h = int(cg.get("out_ny") or ((grid_ny - 1) * int(crop["scale"]) + 1))
        label = "%s x%d %dx%d" % (name, crop["scale"], out_w, out_h)
        if crop.get("grid", {}).get("out_ny"):
            label += " (Mercatore, pixel quadrato %.4f)" % (out_w / float(out_h))
        return label

    print("  [upsample] %s"
          % ", ".join(_crop_label(r) for r in crops))

    # Anomalie: la climatologia si carica UNA volta per dominio, e solo se c'e'
    # almeno una regione consentita (europa/north). Un file mancante o invalido
    # NON fa fallire il render: le anomalie si saltano con un log chiaro e tutto
    # il resto del frame si rende come sempre.
    anom_regions = [r for r in crops if r in ANOMALY_REGIONS]
    normals_spec = None
    if anom_regions:
        try:
            normals_spec = load_normals()
            print("  [normals] %s: %s %s, griglia %g gradi (%dx%d), %d valori "
                  "nulli" % (domain, os.path.basename(normals_spec["path"]),
                             normals_spec["period"], normals_spec["step"],
                             normals_spec["n_lat"], normals_spec["n_lon"],
                             normals_spec["holes"]))
        except Exception as exc:
            normals_spec = None
            print("  ! %s: climatologia non utilizzabile (%s): anomalie saltate"
                  % (domain, exc), file=sys.stderr)

    # Worker pool (processes). The state is initialised in the parent too so
    # the serial path and the BrokenProcessPool fallback can run the EXACT
    # same task function; the initializer builds it once per worker process.
    workers = max(1, int(getattr(args, "workers", 1) or 1))
    _worker_state_init(scales, out_root, domain, run_id, crops,
                       args.quality, args.lossless, args.method,
                       grid=grid, normals=normals_spec)
    executor = None
    if workers > 1:
        try:
            mp_ctx = multiprocessing.get_context("spawn")
            executor = concurrent.futures.ProcessPoolExecutor(
                max_workers=workers,
                mp_context=mp_ctx,
                initializer=_worker_state_init_spec,
                initargs=(scales, out_root, domain, run_id, _crop_spec(crops),
                          args.quality, args.lossless, args.method,
                          grid, normals_spec),
            )
            # Probe NOW: a host that forbids process creation must degrade to
            # serial here, not blow up at the first frame with work half-done.
            pids = list(executor.map(_worker_pid, range(workers), chunksize=1))
            print("  [workers] %d processi (pid %s)"
                  % (workers, ",".join(str(p) for p in sorted(set(pids)))))
        except Exception as exc:
            print("  ! workers=%d non disponibile (%s): degrado a 1 worker"
                  % (workers, exc), file=sys.stderr)
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=True)
            executor = None
            workers = 1
    if executor is None:
        print("  [workers] 1 (seriale)")

    # Decide variable set: CLI filter, else manifest var_order print-safe.
    var_order = [v for v in (manifest.get("var_order") or []) if isinstance(v, str)]
    requested = args.vars if args.vars else var_order

    # Anomalie producibili QUI: serve una regione consentita, la climatologia
    # caricata e il campo della norma presente nel file. Il set e' per DOMINIO;
    # la disponibilita' della fonte si controlla frame per frame con
    # ``anomaly_ready``.
    anom_here = {}
    if normals_spec is not None and anom_regions:
        for _av, _ad in ANOMALY_VARS.items():
            if _ad["normals"] in normals_spec["fields"]:
                anom_here[_av] = _ad
    for _av in ANOMALY_VARS:
        if requested and _av in requested and _av not in anom_here:
            # UNA riga per dominio (mai per frame) e nessun errore: la variabile
            # e' richiesta dove non si produce.
            print("  ~ %s: %s non prodotta (regioni consentite: %s; qui: %s; "
                  "climatologia: %s)"
                  % (domain, _av, ",".join(sorted(ANOMALY_REGIONS)),
                     ",".join(sorted(crops)) or "-",
                     "caricata" if normals_spec else "non disponibile"),
                  file=sys.stderr)

    def _allowed_regions(var, missing=None):
        """Regions where ``var`` may be published (anomalies: europe/north only).

        ``missing`` is the caller's own subset (the incremental delta); ``None``
        means "the whole region set of this domain".
        """
        base = list(crops) if missing is None else list(missing)
        if var in COMPOSITE_REGIONS:
            allowed = COMPOSITE_REGIONS[var]
            return [r for r in base if r in allowed]
        if var not in ANOMALY_VARS:
            return missing if missing is not None else base
        return [r for r in base if r in ANOMALY_REGIONS]

    # Fingerprint of the palette the pixels are computed with. It goes into EVERY
    # per-variable manifest (so a colour change can never be silent again) and it
    # is the value the incremental path compares before skipping a variable.
    try:
        palette_sha = palette_sha256()
    except OSError as exc:
        print("  ! palette_sha256 non calcolabile (%s): skip incrementale "
              "disabilitato" % exc, file=sys.stderr)
        palette_sha = None

    rendered = 0
    skipped = 0
    already = 0
    frames_done = 0
    hatch_missing = set()   # (dominio, variabile) gia' segnalate: log una volta
    # Telemetria delle etichette del composito quota neve (per-frame, sommata).
    _snow_tel = {"frames": 0, "levels": 0, "labels": 0, "missing": 0,
                 "overlaps": 0, "missing_frames": 0, "examples": []}
    bytes_written = 0
    # Contatori del lavoro incrementale, nella chiave (regione, variabile,
    # frame): una "cella" e' un file potenzialmente da scrivere. Servono a
    # distinguere "frame resi" (frame con almeno una cella mancante) da
    # "frame gia' pubblicati" (tutte le celle presenti), che e' la lettura che
    # conta quando si guarda il costo di una run.
    var_tasks = 0      # coppie (variabile, frame) con almeno una cella mancante
    cell_total = 0     # celle (regione, variabile, frame) valutate
    cell_done = 0      # celle gia' pubblicate (elenco del branch o file su disco)
    themes = ["light"]
    # rname -> var -> theme -> [frame records]
    var_frames = {rname: {} for rname in crops}
    var_meta = {}                                # var -> unit

    # Incremental state: what the branch list says is already published for THIS
    # (region, var) of THIS run_id, plus the manifest records to carry over.
    # Without --existing-list (or with an empty one) both stay empty and this
    # block does nothing: the render path is the historical one.
    existing_map = getattr(args, "existing_map", None) or {}
    incremental = bool(existing_map)
    declared_palette = _clean_palette_sha(getattr(args, "existing_palette_sha", None))
    var_state: dict = {}
    if incremental:
        reuse_dirs = 0
        for rname in crops:
            if requested:
                vars_here = requested
                if not args.vars:
                    # `requested` viene dal `var_order` del manifest, che non
                    # conosce i compositi (non sono campi del frame): senza
                    # questa aggiunta il composito resterebbe fuori dallo stato
                    # incrementale e verrebbe riscritto a ogni run.
                    vars_here = list(requested) + [
                        c for c in COMPOSITE_VARS
                        if c not in requested
                        and composite_allowed(c, domain, rname)]
            else:
                vars_here = sorted({k[3] for k in existing_map
                                    if k[0] == rname and k[1] == domain
                                    and k[2] == run_id})
            for var in vars_here:
                if _scale_variant(scales, palette_var(var), "light") is None:
                    continue  # nessuna scala: la variabile non e' mai resa
                if var in COMPOSITE_VARS and not composite_allowed(var, domain, rname):
                    continue  # composito ristretto ad altro dominio/regione
                if var in ANOMALY_VARS and var not in anom_here:
                    continue  # qui l'anomalia non si produce: niente stato
                stt = var_publish_state(
                    _theme_var_dir(out_root, rname, domain, var, "light", run_id),
                    existing_map.get((rname, domain, run_id, var)),
                    palette_sha, declared_palette,
                    scale_sha=scale_sha256(scales, var, "light"))
                if not stt["files"] and not stt["frames"]:
                    continue
                var_state[(rname, var)] = stt
                if stt["reuse"]:
                    reuse_dirs += 1
                    if var not in var_meta:
                        variant = _scale_variant(scales, palette_var(var), "light")
                        if variant is not None:
                            var_meta[var] = variant.get("unit")
                    # Il manifest per-variabile e' l'UNIONE: qui si semina con i
                    # frame gia' pubblicati, poi il render vi aggiunge (e
                    # sovrascrive, a parita' di file) i frame nuovi.
                    var_frames[rname].setdefault(var, {}).setdefault(
                        "light", []).extend(stt["frames"])
        reasons: dict = {}
        for stt in var_state.values():
            if not stt["reuse"]:
                reasons[stt["reason"]] = reasons.get(stt["reason"], 0) + 1
        print("  [incremental] %d/%d directory (regione,var) riusabili, %d file "
              "elencati%s"
              % (reuse_dirs, len(var_state),
                 sum(len(v) for v in existing_map.values()),
                 ("; non riusabili: " + ", ".join("%s=%d" % kv
                                                  for kv in sorted(reasons.items())))
                 if reasons else ""))

    _scale_cache: dict = {}

    def _has_scale(var):
        """True when the palette can color this variable at all (else no file)."""
        if var not in _scale_cache:
            _scale_cache[var] = _scale_variant(scales, palette_var(var),
                                               "light") is not None
        return _scale_cache[var]

    def _published_regions(var, base_name):
        """Regions where THIS ``(variable, valid_time)`` is already published.

        The unit of work is one cell of the key the published paths have --
        ``<region>/<domain>/runs/<run>/<var>/<VALID>.webp`` -- i.e.
        ``(region, variable, valid_time)``. A variable published in two regions
        of three is written ONLY in the third: the missing part is what costs
        files, not the frame. The returned list is empty when the variable is
        published everywhere (the task is skipped) and equal to the variable's
        OWN region set (``_allowed_regions``: for an anomaly, europe/north only)
        when nothing is published.

        "Published" is proven by the BRANCH LIST (``listed``) or by the file
        already on disk; a per-variable manifest is NOT proof, because it can
        name frames whose WebP are gone (interrupted render, failed push) and
        skipping those would publish a 404. ``reuse`` still gates everything: a
        palette or WEBP_VERSION change re-renders the cell even when the file is
        listed, because the published pixels would have different colours.
        """
        name = base_name + ".webp"
        done = []
        for _rname in _allowed_regions(var):
            stt = var_state.get((_rname, var))
            if not stt or not stt.get("reuse"):
                continue
            if name in stt.get("listed", ()):
                done.append(_rname)
                continue
            if os.path.isfile(os.path.join(
                    _theme_var_dir(out_root, _rname, domain, var, "light",
                                   run_id), name)):
                done.append(_rname)
        return done

    # ------------------------------------------------------------------
    # MANIFEST PER-VARIABILE A BLOCCHI (renderer incrementale)
    #
    # PERCHE': fino al 2026-12-01 i manifest venivano scritti SOLO dopo il
    # ciclo dei frame. Il client costruisce l'elenco dei frame da
    # data/fm2-rendered/<regione>/index.json (runs[].frames_available) e la
    # timeline da <regione>/timeline.json, quindi fino alla fine del render
    # vedeva la run precedente. Qui i manifest del PREFISSO reso vengono
    # riscritti ogni `--publish-every` frame e il comando di pubblicazione
    # (publish_fm2_render_block.py) li porta sul branch insieme ai WebP.
    #
    # INVARIANTE: il manifest e' l'UNIONE dei frame gia' pubblicati (stato
    # incrementale) con quelli resi in questo giro; un blocco non cancella
    # mai un frame precedente. La scrittura e' atomica (write_json).
    # ------------------------------------------------------------------
    daily_meta = None      # esito del post-pass __precip_snow_daily (sotto)

    def emit_manifests(is_final=True):
        """Scrive i manifest per-variabile per i frame resi FINO A ORA."""
        generated_at = _utcnow_iso()

        contrib = {}
        for rname, frames_by_var in var_frames.items():
            if not frames_by_var:
                continue
            cgrid = crops[rname]["grid"]
            cbbox = cropped_bbox(cgrid)
            projection = crops[rname].get("projection")
            projection_meta = crops[rname].get("projection_meta")
            if projection:
                # Polar disc: the image covers the FULL circle. The resampler wraps
                # the 180 deg seam (``np.mod`` on the column), so the geographic
                # extent is -180..180, NOT the last grid column (179.75 on a 0.25
                # deg grid). Publishing 179.75 would describe a 359.75 deg disc and
                # disagree with the region index bbox.
                cbbox = dict(cbbox)
                cbbox["lon_max"] = 180.0
            grid_summary = {"nx": int(cgrid["nx"]), "ny": int(cgrid["ny"])}
            bounds = image_bounds(cbbox)
            variables = {}
            for var, recs_by_theme in frames_by_var.items():
                unit = var_meta.get(var)
                entry = {
                    "unit": unit,
                    "dir": "%s/runs/%s/%s" % (domain, run_id, var),
                    "themes": {},
                }
                stt = var_state.get((rname, var)) or {}
                known = set(stt.get("files") or ())
                for theme, recs in recs_by_theme.items():
                    # UNIONE: i frame gia' elencati dal branch + quelli resi adesso.
                    # Riscrivere solo il delta cancellerebbe i valid_times vecchi dal
                    # manifest, che e' esattamente il percorso che il client legge.
                    merged_recs, keep = merge_frame_records(stt.get("frames"), recs)
                    keep |= known
                    vdir = _theme_var_dir(out_root, rname, domain, var, theme, run_id)
                    prune_published_dir(vdir, keep, incremental, known,
                                        label="%s/%s/%s/%s" % (rname, domain, var, theme))
                    shutil.rmtree(os.path.join(vdir, "dark"), ignore_errors=True)
                    vmanifest = {
                        "version": WEBP_VERSION,
                        "palette_sha256": palette_sha,
                        # Impronta della SINGOLA scala: e' quella che il percorso
                        # incrementale confronta, cosi' cambiare una scala ri-renderizza
                        # solo le variabili che la usano (vedi scale_sha256).
                        "palette_var_sha256": scale_sha256(scales, var, theme),
                        "generated_at": generated_at,
                        "reference_time": reference_time,
                        "run_id": run_id,
                        "expected_frames": expected_frames,
                        "complete": bool(expected_frames and len(merged_recs) >= expected_frames),
                        # Provenienza: se la sorgente ha dichiarato il run completo,
                        # l'index-only NON deve applicare il pavimento dell'orizzonte
                        # del modello a un run corto legittimo.
                        "source_completed": bool(source_completed),
                        "region": rname,
                        "domain": domain,
                        "variable": var,
                        "theme": theme,
                        "unit": unit,
                        "bbox": cbbox,
                        "bounds": bounds,
                        "grid": grid_summary,
                        "frames": merged_recs,
                        "valid_times": [r["valid_time"] for r in merged_recs],
                    }
                    _comp = composite_def(var)
                    if _comp:
                        # Il manifest dichiara cosa e' composto: il raster e'
                        # `unit`, le isolinee sono un'altra grandezza con la sua
                        # unita' e il suo passo. Senza questi campi chi legge il
                        # manifest vedrebbe solo "m" e non saprebbe che le linee
                        # bianche sono hPa.
                        _comp_label_font = max(
                            int(crops[rname].get("font_px") or LABEL_FONT_PX),
                            COMPOSITE_LABEL_FONT_PX)
                        if _comp.get("kind") == "precip_snowlevel":
                            _src_h = snow_level_source_info(domain)
                            vmanifest["composite"] = {
                                "kind": "precip_snowlevel",
                                "raster": _comp["raster"],
                                "rain_scale": palette_var(var),
                                "snow_scale": _comp["snow_scale"],
                                "snow_fraction_threshold":
                                    _comp["snow_fraction_threshold"],
                                "snow_level_offset_m":
                                    _comp["snow_level_offset_m"],
                                "snow_level_available": True,
                                "snow_level_null_reason": None,
                                "snow_level_source": _src_h["source_domain"],
                                "snow_level_resolution_deg":
                                    _src_h["resolution_deg"],
                                "snow_level_regridded": _src_h["regridded"],
                                "snow_level_fields":
                                    list(PRECIP_SNOW_DAILY_LEVEL_FIELDS),
                                "snow_level_formula": (
                                    "T1000*=T850+6.5*(Z850-Z1000)/1000 "
                                    "(ramo T850<=0); FL=primo passaggio "
                                    ">0-><=0 tra (Z1000,T1000*),(Z850,T850),"
                                    "(Z500,T500); quota_neve=FL-500 m "
                                    "(stima +/-300 m)"),
                                "fields": list(_comp["fields"]),
                                "isobar_unit": _comp.get("isobar_unit", "m"),
                                "isobar_interval":
                                    contour_interval_for(var, rname),
                                "isobar_major_interval":
                                    _comp.get("isobar_major_interval",
                                              SNOW_LEVEL_MAJOR_INTERVAL_M),
                                "isobar_min_level":
                                    _comp.get("isobar_min_level",
                                              SNOW_LEVEL_MIN_M),
                                "level_rule": _comp.get("level_rule",
                                                        SNOW_LEVEL_POLICY),
                                "label_unit": str(
                                    _comp.get("label_unit") or "").strip(),
                                "raster_labels": False,
                                "label_font_px": _comp_label_font,
                                "label_minor_font_px":
                                    SNOW_LEVEL_FONT_MINOR_PX,
                                "regions": sorted(
                                    COMPOSITE_REGIONS.get(var, ())),
                                "domains": sorted(
                                    COMPOSITE_DOMAINS.get(var, ())),
                            }
                        elif _comp.get("kind") == "precip_snow_daily":
                            _dmeta = daily_meta or {}
                            _src_d = snow_level_source_info(domain)
                            _snow_cap = precip_snow_snow_level_available(domain)
                            _snow_avail = bool(_dmeta.get(
                                "snow_level_available", _snow_cap))
                            _snow_reason = _dmeta.get("snow_level_null_reason")
                            if _snow_avail:
                                _snow_reason = None
                            elif _snow_reason is None:
                                _snow_reason = (
                                    PRECIP_SNOW_NO_LEVEL_REASON if not _snow_cap
                                    else PRECIP_SNOW_QUOTA_MISSING_REASON)
                            _snow_partial = bool(_dmeta.get(
                                "snow_level_partial", False))
                            _snow_mvts = list(_dmeta.get(
                                "snow_level_missing_valid_times") or [])
                            _snow_mdays = list(_dmeta.get(
                                "snow_level_missing_days") or [])
                            _snow_wo = list(_dmeta.get(
                                "snow_level_days_without_data") or [])
                            _partial = [r.get("date") or r.get("valid_time")
                                        for r in merged_recs
                                        if r.get("partial")]
                            vmanifest["composite"] = {
                                "kind": "precip_snow_daily",
                                "raster": _comp["raster"],
                                "rain_scale": _comp.get("palette")
                                              or _comp["raster"],
                                "snow_scale": _comp["snow_scale"],
                                "snow_fraction_threshold":
                                    _comp["snow_fraction_threshold"],
                                "snow_level_offset_m":
                                    _comp["snow_level_offset_m"],
                                "snow_min_mm":
                                    _comp.get("daily_snow_min_mm",
                                              PRECIP_SNOW_DAILY_SNOW_MIN_MM),
                                # Campi .om usati: 8 (per ncep_gfs013 i 5 di
                                # pressione sono i proxy da ncep_gfs025).
                                "fields": list(
                                    precip_snow_daily_fields(domain)),
                                # Quota neve (FL-500): disponibilita', fonte,
                                # regrid e copertura parziale dei frame.
                                "snow_level_available": _snow_avail,
                                "snow_level_null_reason": _snow_reason,
                                "snow_level_partial": _snow_partial,
                                "snow_level_source": _src_d["source_domain"],
                                "snow_level_resolution_deg":
                                    _src_d["resolution_deg"],
                                "snow_level_regridded": _src_d["regridded"],
                                "snow_level_missing_valid_times": _snow_mvts,
                                "snow_level_missing_days": _snow_mdays,
                                "snow_level_days_without_data": _snow_wo,
                                "snow_level_fields": (
                                    list(PRECIP_SNOW_DAILY_LEVEL_FIELDS)
                                    if _snow_cap else []),
                                "isobar_unit": (_comp.get("isobar_unit", "m")
                                                if _snow_avail else None),
                                "isobar_interval": (
                                    contour_interval_for(var, rname)
                                    if _snow_avail else None),
                                "isobar_major_interval": (
                                    _comp.get("isobar_major_interval",
                                              SNOW_LEVEL_MAJOR_INTERVAL_M)
                                    if _snow_avail else None),
                                "level_rule": (_comp.get("level_rule",
                                                         SNOW_LEVEL_POLICY)
                                               if _snow_avail else None),
                                "label_unit": (
                                    str(_comp.get("label_unit") or "").strip()
                                    if _snow_avail else None),
                                "raster_labels": False,
                                "label_font_px": _comp_label_font,
                                "regions": sorted(
                                    COMPOSITE_REGIONS.get(var, ())),
                                "domains": sorted(
                                    COMPOSITE_DOMAINS.get(var, ())),
                            }
                            # Per il giornaliero il conteggio e' in GIORNI:
                            # expected_frames = giorni pubblicati; complete =
                            # nessun giorno DOPO il primo e' partial (il primo
                            # giorno di una run e' parziale per costruzione:
                            # un run 00Z copre dalle 00Z, cioe' manca la prima
                            # ora locale). I manifest orari restano gli 85 frame.
                            _sorted_recs = sorted(
                                merged_recs,
                                key=lambda r: str(r.get("valid_time") or ""))
                            _later_partial = [
                                r.get("date") or r.get("valid_time")
                                for _i, r in enumerate(_sorted_recs)
                                if _i > 0 and r.get("partial")]
                            vmanifest["expected_frames"] = len(merged_recs)
                            vmanifest["complete"] = (bool(_sorted_recs)
                                                     and not _later_partial)
                            _sectors_ok = bool(_dmeta.get("sectors_ok"))
                            _dmeta_cov = _dmeta.get("domain_coverage") or {}
                            vmanifest["daily"] = {
                                "schema": PRECIP_SNOW_DAILY_SCHEMA,
                                "timezone": _comp.get("daily_timezone",
                                                      PRECIP_SNOW_DAILY_TZ),
                                "window": _comp.get("daily_window",
                                                    "local_day"),
                                # null se sectors.json non e' stato prodotto
                                # (es. geografia assente sul runner): il
                                # manifest non promette un file che non c'e'.
                                "sectors_file": ("sectors.json"
                                                 if _sectors_ok else None),
                                "sectors_available": _sectors_ok,
                                # Quota neve: disponibilita', fonte (per
                                # ncep_gfs013: ncep_gfs025, 0.25, bilineare),
                                # copertura parziale dei passi/giorni.
                                "snow_level_available": _snow_avail,
                                "snow_level_null_reason": _snow_reason,
                                "snow_level_partial": _snow_partial,
                                "snow_level_source": _src_d["source_domain"],
                                "snow_level_resolution_deg":
                                    _src_d["resolution_deg"],
                                "snow_level_regridded": _src_d["regridded"],
                                "snow_level_missing_valid_times": _snow_mvts,
                                "snow_level_missing_days": _snow_mdays,
                                "snow_level_days_without_data": _snow_wo,
                                "days": len(merged_recs),
                                "days_partial": _partial,
                                "omitted_days": list(_dmeta.get("omitted")
                                                     or []),
                                "phase_rule": (
                                    "neve = SWE dove snow_fraction >= 0.5 e "
                                    "SWE > 0; pioggia = precipitation - neve "
                                    "(conservativa); accumulo per "
                                    "sovrapposizione oraria del passo"),
                                "token_rule": (
                                    "valid_time = YYYY-MM-DDT00:00Z e' "
                                    "l'etichetta del giorno civile locale "
                                    "(finestra 00-24 Europe/Rome)"),
                                "step_rule": (
                                    "durata del passo: ECMWF 3 h fino a T+144 "
                                    "poi 6 h; altri domini = differenza reale "
                                    "fra valid_time consecutivi del manifest"),
                                "rain_scale": _comp.get("palette")
                                              or _comp["raster"],
                                "snow_scale": _comp["snow_scale"],
                                "sector_areas": list(DAILY_SECTORS),
                                "sectors_cells": (
                                    _dmeta.get("sector_cell_counts") or {}),
                                "sectors_cells_total": (
                                    _dmeta_cov.get("sector_cells_total") or {}),
                                "coverage_complete": bool(
                                    _dmeta_cov.get("complete", True)),
                                "sectors_outside_domain": list(
                                    _dmeta_cov.get("sectors_outside_bbox")
                                    or []),
                                "sectors_partial_domain": list(
                                    _dmeta_cov.get("sectors_partial_bbox")
                                    or []),
                                "domain_coverage": _dmeta_cov,
                            }
                        else:
                            vmanifest["composite"] = {
                                "raster": _comp["raster"],
                                "isobars": _comp["isobars"],
                                "isobar_unit": COMPOSITE_ISOBAR_UNIT,
                                "isobar_interval":
                                    contour_interval_for(var, rname),
                                "raster_labels": False,
                                "label_font_px": _comp_label_font,
                            }
                    if projection:
                        vmanifest["projection"] = projection
                    if projection_meta:
                        vmanifest["projection_meta"] = projection_meta
                    _anom = anomaly_def(var)
                    if _anom:
                        # L'anomalia dichiara contro cosa e' stata calcolata: fonte,
                        # campo e periodo della norma, unita' del valore e unita'
                        # della PALETTE (diverse per Z500: m -> dam), e il fatto che
                        # i pixel fuori dalla griglia della norma restano trasparenti.
                        _anom_variant = _scale_variant(scales, palette_var(var), theme)
                        vmanifest["anomaly"] = {
                            "source": _anom["source"],
                            "normals_field": _anom["normals"],
                            "normals_schema": NORMALS_SCHEMA,
                            "normals_period": NORMALS_PERIOD,
                            "normals_grid_deg": (float(normals_spec["step"])
                                                 if normals_spec else None),
                            "interpolation": "bilineare",
                            "units": _anom["units"],
                            "palette_units": (_anom_variant.get("unit")
                                              if _anom_variant else None),
                            "palette_scale": _anom["palette_scale"],
                            "outside_normals": "trasparente (colore non inventato)",
                            "isolines": False,
                            "regions": sorted(ANOMALY_REGIONS),
                        }
                    # La directory puo' NON esistere: quando una variabile e'
                    # interamente riusata dal branch (nessun frame nuovo da
                    # renderizzare, es. `snowfall_water_equivalent` assente in
                    # tutti i frame nuovi) il worker non l'ha mai creata. Il crash
                    # misurato e' `FileNotFoundError .../snowfall_water_equivalent/
                    # latest.json.tmp` nei run ECMWF 2026-11-30 20:40/21:47 e
                    # 2026-12-01 08:40. `makedirs` prima della scrittura.
                    os.makedirs(vdir, exist_ok=True)
                    write_json(os.path.join(vdir, "latest.json"), vmanifest)
                    sub = "%s/runs/%s/%s" % (domain, run_id, var)
                    entry["themes"][theme] = {
                        "count": len(merged_recs),
                        "valid_times": [r["valid_time"] for r in merged_recs],
                        "dir": sub,
                        "manifest": "%s/latest.json" % sub,
                    }
                variables[var] = entry
            run_rec = {
                "id": run_id,
                "reference_time": reference_time,
                "generated_at": generated_at,
                "expected_frames": expected_frames,
                "variables": variables,
            }
            if projection:
                run_rec["projection"] = projection
            if projection_meta:
                run_rec["projection_meta"] = projection_meta
            contrib[rname] = {
                "bbox": cbbox,
                "bounds": bounds,
                "grid": grid_summary,
                "reference_time": reference_time,
                "current_run": run_id,
                "runs": [run_rec],
                "variables": variables,
            }
            # Polar disc: the geographic bbox is NOT a Mercator image extent. The
            # client must switch to the dedicated polar path when this key is
            # present (the default strip path never writes it). The value is the
            # STRING 'stereographic' (see POLAR_PROJECTION); the geometry is in
            # `projection_meta`.
            #
            # This index lists ONE run (the one just rendered) and the multi-run
            # index is rebuilt by --index-only, which applies the same rule to the
            # runs it finds on the branch. The domain-level key goes through the
            # same `consensus_projection` used there, so the two writers cannot
            # diverge: a domain whose indexed runs disagree publishes no key.
            dom_projection, dom_projection_meta = consensus_projection([run_rec])
            if dom_projection:
                contrib[rname]["projection"] = dom_projection
            if dom_projection_meta:
                contrib[rname]["projection_meta"] = dom_projection_meta


        return contrib

    # PUBBLICAZIONE INCREMENTALE: il comando esce dalla macchina (git).
    # Un errore NON ferma il renderer: il blocco successivo ripubblica il
    # prefisso completo e il merge finale del workflow resta la rete di
    # sicurezza. Il comando riceve l'indice del blocco e il numero di frame
    # resi; con FM2_RENDER_BLOCK_LAST=1 puo' aggiornare l'indice aggregato.
    publish_every = max(0, int(getattr(args, "publish_every", 0) or 0))
    publish_first = max(0, int(getattr(args, "publish_first", 0) or 0))
    publish_command = (getattr(args, "publish_command", "") or "").strip()
    publish_timeout = max(60, int(getattr(args, "publish_timeout", 900) or 900))
    block_state = {"index": 0, "published": 0}
    next_publish_at = publish_first if (publish_every and publish_first) else publish_every
    # File WebP scritti dopo l'ultima pubblicazione RIUSCITA. Passarli al
    # publisher evita che ogni blocco ri-hashi l'intero prefisso (che cresce
    # fino a ~8.700 file): il tree di base ha gia' i file dei blocchi
    # precedenti, qui si stagia solo il delta. In caso di errore la lista NON
    # si svuota: il blocco successivo ripubblica anche i file rimasti indietro.
    block_files = set()
    priority_frames_done = 0
    last_publish_at = 0.0

    def publish_render_block(is_final, frames_value=None):
        nonlocal last_publish_at
        if not publish_command:
            return True
        block_state["index"] += 1
        # Throttle anche in caso di FALLIMENTO: senza, un publisher che
        # fallisce verrebbe ritentato a ogni drain (ogni frame), non ogni
        # --priority-publish-seconds.
        last_publish_at = time.monotonic()
        if frames_value is None:
            frames_value = frames_done
        env = os.environ.copy()
        env["FM2_RENDER_BLOCK_INDEX"] = str(block_state["index"])
        env["FM2_RENDER_BLOCK_FRAMES"] = str(frames_value)
        env["FM2_RENDER_BLOCK_LAST"] = "1" if is_final else "0"
        changes_path = None
        # Il PRIMO blocco di questo processo elenca TUTTI i WebP dello shard:
        # puo' contenere file scritti prima del processo (render incrementale,
        # self-healing) che non sono in block_files. Dopo il primo push
        # riuscito il tree di base li ha, quindi i blocchi seguenti passano
        # solo il delta. La lista viaggia sempre in FM2_RENDER_BLOCK_FILES: il
        # publisher non deve ri-scandire l'intero shard per sapere cosa stage.
        publish_list = []
        if block_state["published"]:
            publish_list = sorted(block_files)
        else:
            # Tutte le regioni RICHIESTE, non solo quelle con un crop: lo
            # staging completo storico includeva anche eventuali file di una
            # regione non intersecante (es. `domain` di un dominio globale).
            for _rname in regions:
                _base = os.path.join(out_root, _rname, domain)
                for _dirpath, _dirnames, _filenames in os.walk(_base):
                    for _name in _filenames:
                        # Anche i .json di variabile (sectors.json del
                        # giornaliero): i latest.json sono comunque sempre
                        # staggiati dal publisher, gli altri JSON no.
                        if _name.lower().endswith((".webp", ".json")):
                            publish_list.append(os.path.join(_dirpath, _name))
            publish_list.sort()
        if publish_list:
            fd, changes_path = tempfile.mkstemp(prefix="fm2-block-",
                                                suffix=".txt")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    for full in publish_list:
                        fh.write(os.path.relpath(full, os.getcwd())
                                 .replace(os.sep, "/") + "\n")
                env["FM2_RENDER_BLOCK_FILES"] = changes_path
            except Exception:  # noqa: BLE001 - il publisher fa il fallback
                try:
                    os.unlink(changes_path)
                except OSError:
                    pass
                changes_path = None
        print("  [blocco %d] pubblicazione: %d frame resi, %d WebP nella lista (finale=%s)"
              % (block_state["index"], frames_value, len(publish_list), is_final),
              file=sys.stderr)
        try:
            proc = subprocess.run(publish_command, shell=True, cwd=os.getcwd(),
                                  env=env, timeout=publish_timeout)
        except subprocess.TimeoutExpired:
            print("  ! [blocco %d] pubblicazione oltre %ds: il blocco successivo ripubblica il prefisso"
                  % (block_state["index"], publish_timeout), file=sys.stderr)
            return False
        except Exception as exc:  # noqa: BLE001
            print("  ! [blocco %d] pubblicazione fallita: %s" % (block_state["index"], exc),
                  file=sys.stderr)
            return False
        finally:
            if changes_path:
                try:
                    os.unlink(changes_path)
                except OSError:
                    pass
        if proc.returncode != 0:
            print("  ! [blocco %d] pubblicazione rc=%d (non fatale)"
                  % (block_state["index"], proc.returncode), file=sys.stderr)
            return False
        block_files.clear()
        block_state["published"] = 1
        last_publish_at = time.monotonic()
        return True

    seen_frames = set()
    all_prepared = []          # tutti i frame visti (per la fase --defer-regions)
    watch_complete = not bool(args.watch_manifest)
    priority_set = set()
    if not getattr(args, "no_priority_first", False):
        priority_set = set(_split_csv(getattr(args, "priority_vars", "")) or [])
    priority_publish_seconds = max(
        0, int(getattr(args, "priority_publish_seconds", 0) or 0))
    try:
      while True:
        if args.watch_manifest:
            try:
                manifest = read_manifest(manifest_path)
            except (OSError, ValueError):
                time.sleep(0.25)
                continue
            if manifest.get("noop"):
                print("  [noop] %s: manifest invariato, nessun WebP da rigenerare" % domain)
                return 0, 0, "noop", {}, 0, 0
            available = manifest.get("frames") or []
            pending = []
            for candidate in available:
                key = (candidate.get("file"), candidate.get("valid_time"))
                if key not in seen_frames:
                    seen_frames.add(key)
                    pending.append(candidate)
            watch_complete = bool(manifest.get("complete"))
        else:
            pending = frames
            frames = []

        # ------------------------------------------------------------------
        # PREPARAZIONE DEL DRENAGGIO: i metadati del frame si leggono UNA volta
        # (apertura .om + elenco dei campi), poi il frame si puo' renderizzare
        # in DUE fasi: prima le variabili della vista iniziale, poi le altre.
        # ------------------------------------------------------------------
        prepared = []
        for frame in pending:
            fname = frame.get("file")
            valid_time = frame.get("valid_time")
            if not fname or not valid_time:
                skipped += 1
                continue
            frame_path = os.path.join(domain_dir, fname)
            if not os.path.isfile(frame_path):
                print("  ! missing frame %s" % frame_path, file=sys.stderr)
                skipped += 1
                continue

            # Enumerate the frame's children ONCE in the parent (metadata
            # only): the worker tasks read the arrays themselves because
            # OmFileReader is not picklable.
            try:
                reader = OmFileReader(frame_path)
            except Exception as exc:
                print("  ! cannot open %s: %s" % (frame_path, exc), file=sys.stderr)
                skipped += 1
                continue
            try:
                present = frame_array_names(reader)
            except Exception as exc:
                print("  ! cannot read %s: %s" % (frame_path, exc), file=sys.stderr)
                skipped += 1
                continue
            finally:
                try:
                    reader.close()
                except Exception:
                    pass

            names = [v for v in requested
                     if not is_daily_composite(v)
                     and (v in present
                          or (composite_ready(v, present)
                              and composite_allowed(v, domain))
                          or (v in anom_here and anomaly_ready(v, present)))] \
                if requested else present
            # I compositi NON esistono nel frame: sono il prodotto di due campi
            # dello stesso frame. Quando `--vars` non e' passato (la pipeline
            # reale non lo passa: i nomi vengono da `present` o da `var_order`)
            # senza questa riga `__pressure_geopot` non sarebbe MAI pubblicato.
            # Con `--vars` esplicito resta opt-in, come una variabile normale:
            # un re-render mirato non deve produrre altri 3 file per frame.
            # Le ANOMALIE seguono la stessa regola, ma in piu' devono avere una
            # regione consentita (`anom_here`, che vale vuoto se qui non si
            # produce): cosi' non finiscono mai su italia/domain.
            names = list(names)
            if not args.vars:
                for _cid in COMPOSITE_VARS:
                    # Il giornaliero NON e' un file per frame: lo produce il
                    # post-pass dopo il ciclo (is_daily_composite).
                    if is_daily_composite(_cid):
                        continue
                    if (_cid not in names and composite_ready(_cid, present)
                            and composite_allowed(_cid, domain)
                            and _allowed_regions(_cid)):
                        names.append(_cid)
                for _aid in anom_here:
                    if _aid not in names and anomaly_ready(_aid, present):
                        names.append(_aid)
            # Tratteggio neve: se la sorgente (frazione neve) non e' in QUESTO
            # dominio, la variabile si rende SENZA tratteggio. Una riga per
            # (dominio, variabile) - non una per frame (100 volte).
            for _hv in names:
                _hsrc = SNOW_HATCH_SOURCE.get(_hv)
                if _hsrc and _hsrc not in present and (domain, _hv) not in hatch_missing:
                    hatch_missing.add((domain, _hv))
                    print("  ~ %s: %s senza %s nel frame -> nessun tratteggio"
                          % (domain, _hv, _hsrc), file=sys.stderr)
            if args.vars:
                missing = [v for v in requested
                           if v not in present
                           and not (composite_ready(v, present)
                                    and composite_allowed(v, domain))
                           and not (v in anom_here and anomaly_ready(v, present))]
                if missing:
                    print("  ~ %s: vars absent in frame: %s"
                          % (valid_time, ",".join(missing)), file=sys.stderr)

            prepared.append({
                "frame_path": frame_path,
                "valid_time": valid_time,
                "base_name": valid_time_to_filename(valid_time),
                "names": names,
            })
        if deferred:
            all_prepared.extend(prepared)

        def _render_frame_vars(item, keep, mark_key=None, region_filter=None):
            """Render one frame's variables selected by ``keep`` (None = all).

            Returns ``(webp_written, had_todo)``. The counters and the
            ``executor`` are shared with the historical one-pass loop.
            ``mark_key`` records the variables handled without error, so the
            second phase retries a priority variable that FAILED in the first
            one instead of dropping it. ``region_filter`` (set of region names)
            restricts this call to a subset of the frame's regions: it is the
            only difference between the active pass and the deferred pass.
            """
            nonlocal rendered, already, var_tasks, cell_total, cell_done
            nonlocal bytes_written, executor
            names = item["names"]
            if keep is not None:
                names = [v for v in names if keep(v)]
            if not names:
                return 0, False
            _fset = set(region_filter) if region_filter is not None else None
            todo = names
            todo_regions = None
            if incremental:
                # Ogni cella (regione, variabile, frame) e' gia' pubblicata se
                # l'elenco del branch (o il file su disco) la prova. Si rende
                # SOLO cio' che manca: una variabile nuova su un frame gia'
                # pubblicato costa 1 file per regione, non l'intero frame.
                todo = []
                todo_regions = {}
                for _v in names:
                    if not _has_scale(_v):
                        continue          # nessuna scala: non produce file
                    _regions_v = _allowed_regions(_v)
                    if _fset is not None:
                        _regions_v = [r for r in _regions_v if r in _fset]
                    if not _regions_v:
                        continue          # qui la variabile non si produce
                    _done = _published_regions(_v, item["base_name"])
                    if _fset is not None:
                        _done = [r for r in _done if r in _fset]
                    cell_total += len(_regions_v)
                    cell_done += len(_done)
                    if len(_done) < len(_regions_v):
                        todo.append(_v)
                        todo_regions[_v] = [r for r in _regions_v if r not in _done]
                if not todo:
                    if mark_key:
                        item.setdefault(mark_key, set()).update(names)
                    return 0, False
                var_tasks += len(todo)
            payloads = []
            for var in todo:
                if todo_regions is not None:
                    var_regions = todo_regions[var]
                else:
                    # Anche a render completo l'anomalia esiste solo qui: passare
                    # None ("tutte le regioni") la farebbe scrivere su italia e
                    # domain, che e' esattamente cio' che la decisione vieta.
                    var_regions = _allowed_regions(var)
                if _fset is not None:
                    var_regions = [r for r in var_regions if r in _fset]
                if not var_regions:
                    continue
                payloads.append((item["frame_path"], var, item["valid_time"],
                                 item["base_name"], var_regions))
            if not payloads:
                if mark_key:
                    item.setdefault(mark_key, set()).update(names)
                return 0, False
            # One frame at a time (arrival order preserved in --watch-manifest
            # mode); the variables of THAT frame are rendered in parallel.
            results, executor = _run_var_tasks(executor, payloads)
            written = 0
            handled = set()
            for res in results:
                var = res["var"]
                if res.get("skip") == "no_scale":
                    handled.add(var)
                    print("  ~ no color scale for %r (skip)" % var,
                          file=sys.stderr)
                    continue
                if res.get("error"):
                    print("  ! %s" % res["error"], file=sys.stderr)
                    continue
                handled.add(var)
                if res.get("dir_error"):
                    print("  ! %s" % res["dir_error"], file=sys.stderr)
                if res.get("snow_telemetry"):
                    for _tel in res["snow_telemetry"].values():
                        _snow_tel["frames"] += 1
                        _snow_tel["levels"] += int(_tel.get("levels") or 0)
                        _snow_tel["labels"] += int(_tel.get("labels") or 0)
                        _snow_tel["overlaps"] += int(_tel.get("overlaps") or 0)
                        _miss = _tel.get("missing_levels") or []
                        _snow_tel["missing"] += len(_miss)
                        if _miss:
                            _snow_tel["missing_frames"] += 1
                            if len(_snow_tel["examples"]) < 10:
                                _snow_tel["examples"].append(
                                    [item["valid_time"], _miss])
                if var not in var_meta:
                    var_meta[var] = res.get("unit")
                for rec in res["files"]:
                    rendered += 1
                    written += 1
                    bytes_written += rec["bytes"]
                    record = {
                        "file": rec["file"],
                        "valid_time": item["valid_time"],
                        "bytes": rec["bytes"],
                    }
                    if var in ANOMALY_VARS:
                        # Il mese usato per la norma e' parte del dato: senza
                        # questo campo chi legge il manifest non sa CONTRO COSA
                        # e' stata calcolata l'anomalia di quel frame.
                        record["month"] = valid_time_month(item["valid_time"])
                    var_frames[rec["region"]].setdefault(var, {}).setdefault(
                        "light", []).append(record)
                    block_files.add(os.path.join(
                        _theme_var_dir(out_root, rec["region"], domain, var,
                                       "light", run_id),
                        rec["file"]))
            if mark_key:
                item.setdefault(mark_key, set()).update(handled)
            return written, True

        priority_phase = bool(priority_set)
        if priority_phase and requested:
            # Se TUTTE le variabili richieste sono gia' prioritarie non c'e'
            # una "seconda fase": si torna al ciclo storico a una passata
            # (stessi blocchi, stesso ordine), senza un blocco in piu'.
            priority_phase = bool(set(requested) - priority_set)
        if priority_phase:
            for item in prepared:
                wrote, _had = _render_frame_vars(
                    item, lambda v: v in priority_set,
                    mark_key="priority_ok",
                    region_filter=(active if deferred else None))
                if wrote:
                    item["priority_wrote"] = True
                priority_frames_done += 1
            # Pubblicazione PRIORITARIA: i sei WebP della vista iniziale (tutti
            # i frame disponibili) non aspettano il blocco dei 30 frame.
            if (publish_command and priority_publish_seconds > 0
                    and block_files
                    and time.monotonic() - last_publish_at
                    >= priority_publish_seconds):
                emit_manifests(is_final=False)
                publish_render_block(is_final=False,
                                     frames_value=priority_frames_done)

        for item in prepared:
            if priority_phase:
                _ok = item.get("priority_ok") or ()
                _keep = (lambda v, _ok=_ok: v not in priority_set
                         or v not in _ok)
            else:
                _keep = None
            wrote, had_todo = _render_frame_vars(
                item, _keep, region_filter=(active if deferred else None))
            if (incremental and not had_todo and not item.get("priority_wrote")
                    and item["names"] and not deferred):
                # Frame interamente gia' pubblicato: come il `continue`
                # storico, NON conta come frame reso.
                already += 1
                continue
            if deferred and not had_todo:
                # Con regioni rinviate il frame puo' non avere lavoro attivo
                # (solo north mancante): lo gestira' la fase rinviata.
                continue
            frames_done += 1
            # BLOCCO: ogni N frame si riscrivono i manifest del prefisso e si
            # pubblicano WebP + manifest + indici. Il primo blocco puo' essere
            # piu' corto (--publish-first) per rendere visibile la run prima.
            if (publish_every and publish_command
                    and frames_done >= next_publish_at):
                emit_manifests(is_final=False)
                publish_render_block(is_final=False)
                while next_publish_at <= frames_done:
                    next_publish_at += publish_every

        if watch_complete:
            break
        time.sleep(0.25)

      # ------------------------------------------------------------------
      # FASE RINVIATA (--defer-regions, es. north): DOPO tutte le altre regioni
      # (e dopo che il motore ha finito di pubblicare i frame) si rendono le
      # regioni indicate, con gli stessi due passaggi (prioritarie, poi resto)
      # e gli stessi blocchi di pubblicazione. I file sono gli stessi: cambia
      # solo QUANDO vengono scritti/pubblicati (prima la vista iniziale).
      # ------------------------------------------------------------------
      if deferred and all_prepared:
          d_next = (publish_first if (publish_every and publish_first)
                    else publish_every)
          d_priority = bool(priority_set)
          if d_priority and requested:
              d_priority = bool(set(requested) - priority_set)
          if d_priority:
              for item in all_prepared:
                  wrote, _had = _render_frame_vars(
                      item, lambda v: v in priority_set,
                      mark_key="deferred_priority_ok",
                      region_filter=deferred)
                  if wrote:
                      item["deferred_priority_wrote"] = True
              if (publish_command and priority_publish_seconds > 0
                      and block_files
                      and time.monotonic() - last_publish_at
                      >= priority_publish_seconds):
                  emit_manifests(is_final=False)
                  publish_render_block(is_final=False,
                                       frames_value=frames_done)
          d_frames_done = 0
          for item in all_prepared:
              if d_priority:
                  _ok = item.get("deferred_priority_ok") or ()
                  _keep = (lambda v, _ok=_ok: v not in priority_set
                           or v not in _ok)
              else:
                  _keep = None
              wrote, had_todo = _render_frame_vars(
                  item, _keep, region_filter=deferred)
              if not had_todo:
                  continue
              d_frames_done += 1
              if (publish_every and publish_command
                      and d_frames_done >= d_next):
                  emit_manifests(is_final=False)
                  publish_render_block(is_final=False,
                                       frames_value=frames_done)
                  while d_next <= d_frames_done:
                      d_next += publish_every
          print("  [defer] %s: %d frame" % (",".join(deferred), d_frames_done))

    finally:
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)
            executor = None

    # ------------------------------------------------------------------
    # POST-PASS __precip_snow_daily: accumulo giornaliero Europe/Rome,
    # WebP per giorno + sectors.json (quota neve minima per macro-area).
    # Gira DOPO il ciclo dei frame (l'accumulo e' cross-frame) e prima
    # dell'emit_manifests finale, cosi' i record entrano nel manifest.
    # Incrementale: si salta SOLO se nessun frame orario e' stato reso in
    # questo giro e i giornalieri pubblicati sono gia' riusabili (stesso
    # digest/palette); altrimenti si ricalcola tutto (~5 s per 12-15 giorni).
    # ------------------------------------------------------------------
    _daily_reuse = False
    if incremental:
        _dstate = var_state.get(("italia", PRECIP_SNOW_DAILY_ID)) or {}
        _daily_reuse = bool(_dstate.get("reuse"))
    _want_daily = (not args.vars) or (PRECIP_SNOW_DAILY_ID in args.vars)
    if (incremental and _daily_reuse and frames_done == 0 and not args.vars):
        _want_daily = False
    if _want_daily:
        _daily_comp = composite_def(PRECIP_SNOW_DAILY_ID) or {}
        _daily_crop = crops.get("italia")
        if (_daily_comp and _daily_crop is not None
                and _daily_crop.get("kind") != "polar"
                and composite_allowed(PRECIP_SNOW_DAILY_ID, domain, "italia")
                and _scale_variant(scales, palette_var(PRECIP_SNOW_DAILY_ID),
                                   "light") is not None
                and _scale_variant(scales, _daily_comp.get("snow_scale"),
                                   "light") is not None):
            _all_frames = manifest.get("frames") or []
            try:
                _dres = render_precip_snow_daily_pass(
                    domain_dir, out_root, "italia", domain, run_id,
                    _all_frames, _daily_crop, scales, args.quality,
                    args.lossless, args.method,
                    reference_time=reference_time,
                    font_px=max(int(_daily_crop.get("font_px") or LABEL_FONT_PX),
                                COMPOSITE_LABEL_FONT_PX))
                _daily_vdir = _theme_var_dir(out_root, "italia", domain,
                                             PRECIP_SNOW_DAILY_ID, "light",
                                             run_id)
                _records = _dres.get("records") or []
                for _rec in _records:
                    var_frames["italia"].setdefault(
                        PRECIP_SNOW_DAILY_ID, {}).setdefault(
                            "light", []).append(_rec)
                    block_files.add(os.path.join(_daily_vdir, _rec["file"]))
                if _dres.get("sectors_doc") is not None:
                    block_files.add(os.path.join(_daily_vdir, "sectors.json"))
                var_meta[PRECIP_SNOW_DAILY_ID] = "mm"
                daily_meta = {
                    "records": _records,
                    "omitted": _dres.get("omitted") or [],
                    "sectors_ok": _dres.get("sectors_doc") is not None,
                    "sector_cell_counts": (
                        (_dres.get("sectors_doc") or {}).get(
                            "sector_cell_counts") or {}),
                    "domain_coverage": (
                        (_dres.get("sectors_doc") or {}).get(
                            "domain_coverage") or _dres.get("coverage") or {}),
                    "snow_level_available": bool(
                        _dres.get("snow_level_available")),
                    "snow_level_null_reason": _dres.get(
                        "snow_level_null_reason"),
                    "snow_level_partial": bool(
                        _dres.get("snow_level_partial")),
                    "snow_level_source": _dres.get("snow_level_source"),
                    "snow_level_resolution_deg": _dres.get(
                        "snow_level_resolution_deg"),
                    "snow_level_regridded": bool(
                        _dres.get("snow_level_regridded")),
                    "snow_level_missing_valid_times": list(
                        _dres.get("snow_level_missing_valid_times") or []),
                    "snow_level_missing_days": list(
                        _dres.get("snow_level_missing_days") or []),
                    "snow_level_days_without_data": list(
                        _dres.get("snow_level_days_without_data") or []),
                }
                if _records:
                    _n_part = sum(1 for r in _records if r.get("partial"))
                    print("  [daily] %s: %d giorni (%d parziali), %d B webp, "
                          "%d B sectors.json, %d passi, tempi %s"
                          % (PRECIP_SNOW_DAILY_ID, len(_records), _n_part,
                             int(_dres.get("webp_bytes") or 0),
                             int(_dres.get("sectors_bytes") or 0),
                             int(_dres.get("steps") or 0),
                             _dres.get("timings")))
                    if _dres.get("snow_level_available"):
                        _ctel = _dres.get("contour") or {}
                        _n_lab = sum(1 for v in _ctel.values()
                                     if v.get("labels"))
                        _miss = sorted({int(m) for v in _ctel.values()
                                        for m in (v.get("missing_levels") or [])})
                        print("  [daily] isolinee quota neve: %d/%d giorni con "
                              "etichette, livelli mancanti %s (fonte=%s)"
                              % (_n_lab, len(_records), _miss or "-",
                                 _dres.get("snow_level_source")))
                        if _dres.get("snow_level_partial"):
                            print("  [daily] quota neve PARZIALE: %d passi "
                                  "senza quota, giorni senza dati %s"
                                  % (len(_dres.get(
                                      "snow_level_missing_valid_times") or []),
                                     _dres.get("snow_level_days_without_data")
                                     or "-"))
                    else:
                        print("  [daily] quota neve: NON disponibile (%s) - "
                              "nessuna isolinea"
                              % _dres.get("snow_level_null_reason"))
                    bytes_written += int(_dres.get("webp_bytes") or 0) + int(
                        _dres.get("sectors_bytes") or 0)
            except Exception:
                print("  ! %s: post-pass giornaliero fallito (i WebP orari "
                      "restano validi):" % PRECIP_SNOW_DAILY_ID,
                      file=sys.stderr)
                traceback.print_exc()

    if _snow_tel["frames"]:
        print("  [snowlevel] __precip_snowlevel: %d frame, %d livelli, %d "
              "etichette (%.1f/frame), %d livelli senza etichetta in %d frame, "
              "%d sovrapposizioni%s"
              % (_snow_tel["frames"], _snow_tel["levels"],
                 _snow_tel["labels"],
                 _snow_tel["labels"] / float(_snow_tel["frames"]),
                 _snow_tel["missing"], _snow_tel["missing_frames"],
                 _snow_tel["overlaps"],
                 ("; es. " + str(_snow_tel["examples"][:5]))
                 if _snow_tel["examples"] else ""))

    if not any(var_frames[r] for r in var_frames):
        if incremental and not skipped:
            # Nulla pubblicato e nulla da pubblicare: il dominio ha fatto il suo
            # lavoro (exit 0) ma non c'e' nessun manifest da riscrivere.
            return rendered, skipped, "up-to-date", {}, frames_done, bytes_written
        return rendered, skipped, "nothing rendered", {}, frames_done, bytes_written

    contrib = emit_manifests(is_final=True)
    if publish_every and publish_command:
        # Blocco FINALE: pubblica il resto (frame dopo l'ultimo multiplo) e,
        # con LAST=1, fa aggiornare l'indice aggregato canonico.
        publish_render_block(is_final=True)
    if incremental:
        print("  [incremental] %s: %d frame gia' pubblicati (saltati), %d frame "
              "resi, %d WebP scritti" % (domain, already, frames_done, rendered))
        # Seconda riga nella chiave REALE del lavoro: senza questa, "107 frame
        # resi" si legge come "107 frame gia' pubblicati da rifare" (successo in
        # produzione il 2026-10-26), mentre le celle dicono quante variabili per
        # regione erano davvero mancanti.
        print("  [incremental] %s: celle (regione,variabile,frame) gia' "
              "pubblicate %d su %d, %d variabili x frame da rendere"
              % (domain, cell_done, cell_total, var_tasks))
        if not rendered:
            return rendered, skipped, "up-to-date", contrib, frames_done, bytes_written
    return rendered, skipped, None, contrib, frames_done, bytes_written


def write_region_index(out_root: str, region_name: str, region_bbox, domains: dict,
                       themes, projection=None, projection_meta=None) -> None:
    """Write ``<out>/<region>/index.json`` summarising the published domains."""
    if region_bbox is None:
        # 'domain' sentinel: there is no single fixed region bbox -> use the
        # union of the indexed domains' own bboxes (fallback: the whole globe).
        lat_min = lon_min = lat_max = lon_max = None
        for d in domains.values():
            bb = (d or {}).get("bbox") or {}
            if bb.get("lat_min") is None:
                continue
            lat_min = bb["lat_min"] if lat_min is None else min(lat_min, bb["lat_min"])
            lon_min = bb["lon_min"] if lon_min is None else min(lon_min, bb["lon_min"])
            lat_max = bb["lat_max"] if lat_max is None else max(lat_max, bb["lat_max"])
            lon_max = bb["lon_max"] if lon_max is None else max(lon_max, bb["lon_max"])
        if lat_min is None:
            lat_min, lon_min, lat_max, lon_max = -90.0, -180.0, 90.0, 180.0
        region_bbox = (lat_min, lon_min, lat_max, lon_max)
    theme_list = list(themes)
    # The region-level `projection` is only a FALLBACK for the client when the
    # per-domain entry has none -- but `fmRegionProjection` applies it to EVERY
    # domain of the region. Publishing it while some domains are still Mercator
    # strips makes the client draw a 2879x521 strip as if it were a disc
    # (measured in production on 2026-10-26: dwd_icon -> projection
    # 'stereographic' with source 2879x521). So it is written ONLY when every
    # indexed domain declares the SAME projection: `consensus_projection` is the
    # `09f8158b` rule, the same one used for the runs of a domain below.
    agreed, agreed_meta = consensus_projection((domains or {}).values())
    if not projection or agreed != projection:
        projection = None
        projection_meta = None
    elif projection_meta is None:
        projection_meta = agreed_meta
    index = {
        "version": WEBP_VERSION,
        "generated_at": _utcnow_iso(),
        "region": region_name,
        "theme": theme_list[0] if theme_list else "light",
        "themes": theme_list,
        "bbox": {
            "lat_min": float(region_bbox[0]),
            "lon_min": float(region_bbox[1]),
            "lat_max": float(region_bbox[2]),
            "lon_max": float(region_bbox[3]),
        },
        "domains": domains,
    }
    if projection:
        index["projection"] = projection
    if projection_meta:
        index["projection_meta"] = projection_meta
    rdir = os.path.join(out_root, region_name)
    os.makedirs(rdir, exist_ok=True)
    write_json(os.path.join(rdir, "index.json"), index)


def copy_color_scales(out_dir: str) -> None:
    """Publish the exact color scales the renderer used (single source of truth).

    Shared by the render path and the ``--index-only`` path so both publish the
    identical file with the identical code.
    """
    if os.path.isfile(COLOR_SCALES_PATH):
        try:
            shutil.copyfile(COLOR_SCALES_PATH, os.path.join(out_dir, "color_scales.json"))
        except OSError as exc:
            print("  ! could not copy color_scales.json: %s" % exc, file=sys.stderr)


# --------------------------------------------------------------------------- #
# --index-only: rebuild region indexes from the existing per-var manifests
# --------------------------------------------------------------------------- #
def _valid_var_manifest(obj) -> bool:
    """Structural validation of a per-var WebP ``latest.json`` (index-only)."""
    if not isinstance(obj, dict):
        return False
    valid_times = obj.get("valid_times")
    frames = obj.get("frames")
    if not isinstance(valid_times, list) or not valid_times:
        return False
    if not isinstance(frames, list) or not frames:
        return False
    if not all(isinstance(f, dict) and f.get("file") for f in frames):
        return False
    if obj.get("bounds") is None or obj.get("grid") is None:
        return False
    return True


def _collect_index_run(run_root: str, out_dir: str, region: str, domain: str,
                       run_id: str, themes, legacy: bool = False):
    """Read manifests for one archived/current run and shape its index entry."""
    variables = {}
    ref_time = generated_at = None
    expected = 0
    # Provenienza del completamento: se OGNI manifest per-variabile dichiara
    # `source_completed: true`, il run e' completo per la sorgente e il suo
    # orizzonte e' quello reale (anche corto): niente pavimento di modello.
    source_completed_proven = True
    bbox = bounds = grid = projection = projection_meta = None
    for var in sorted(os.listdir(run_root)):
        var_dir = os.path.join(run_root, var)
        if not os.path.isdir(var_dir):
            continue
        theme_manifests = {}
        invalid = False
        for theme in themes:
            tdir = var_dir if legacy else _theme_var_dir(
                out_dir, region, domain, var, theme, run_id)
            mpath = os.path.join(tdir, "latest.json")
            if not os.path.isfile(mpath):
                continue
            try:
                vman = read_manifest(mpath)
            except Exception as exc:
                print("  ! %s/%s/%s/%s: manifest illeggibile (%s): skip"
                      % (region, domain, run_id, var, exc), file=sys.stderr)
                invalid = True
                break
            if not _valid_var_manifest(vman):
                invalid = True
                break
            theme_manifests[theme] = (tdir, vman)
        if invalid or not theme_manifests:
            continue

        entry = {"unit": None, "dir": "%s/%s" % (domain, var), "themes": {}}
        for theme, (tdir, vman) in sorted(theme_manifests.items()):
            keep = {f["file"] for f in vman["frames"]}
            prune_dir(tdir, keep)
            if entry["unit"] is None:
                entry["unit"] = vman.get("unit")
            ref_time = ref_time or vman.get("reference_time")
            generated_at = generated_at or vman.get("generated_at")
            expected = max(expected, int(vman.get("expected_frames") or len(vman["valid_times"])))
            source_completed_proven = (source_completed_proven
                                       and vman.get("source_completed") is True)
            bbox = bbox or vman.get("bbox")
            bounds = bounds or vman.get("bounds")
            grid = grid or vman.get("grid")
            # `projection` is the STRING the client reads (>= 1.2.4.30); the
            # geometry is under `projection_meta`. A legacy object written under
            # `projection` by the first disc builds is SPLIT here, so an
            # --index-only pass heals it instead of republishing the object.
            if projection is None:
                projection, legacy_meta = projection_parts(vman.get("projection"))
                projection_meta = (projection_meta or vman.get("projection_meta")
                                   or legacy_meta)
            elif projection_meta is None:
                projection_meta = vman.get("projection_meta")
            sub = ("%s/%s" % (domain, var) if legacy else
                   "%s/runs/%s/%s" % (domain, run_id, var))
            entry["dir"] = sub
            entry["themes"][theme] = {
                "count": len(vman["valid_times"]),
                "valid_times": list(vman["valid_times"]),
                "dir": sub,
                "manifest": "%s/latest.json" % sub,
            }
        variables[var] = entry

    if not variables:
        return None
    if legacy:
        ref_time = ref_time or generated_at
        run_id = "legacy-" + _run_id(ref_time)
    counts = [max((len(t.get("valid_times", [])) for t in v.get("themes", {}).values()), default=0)
              for v in variables.values()]
    actual = max(counts) if counts else 0
    # PAVIMENTO DELL'ORIZZONTE DEL MODELLO: vale anche per i manifest scritti
    # prima del fix (che dichiarano `expected_frames` = prefisso trovato). Senza
    # questo, un `--index-only` sui run gia' pubblicati continuerebbe a dire
    # 100% (es. ECMWF 2026-11-30T12Z: 50/85 = 58,8%, non 100%). NON si applica
    # quando la sorgente ha dichiarato il run completo (run corto legittimo).
    expected = max(expected, actual)
    if not source_completed_proven:
        expected = max(expected, int(model_horizon_frames(domain) or 0))
    pct = round(100.0 * min(actual, expected) / expected, 1) if expected else 100.0
    rec = {
        "id": run_id,
        "reference_time": ref_time,
        "generated_at": generated_at,
        "expected_frames": expected or actual,
        "frames_available": actual,
        "completion_pct": pct,
        "complete": bool(expected and actual >= expected),
        "variables": variables,
        "bbox": bbox,
        "bounds": bounds,
        "grid": grid,
    }
    if projection:
        rec["projection"] = projection
    if projection_meta:
        rec["projection_meta"] = projection_meta
    return rec


def rebuild_index(in_dir: str, out_dir: str, domain_list, region_names, themes,
                  region_bboxes=None) -> int:
    """Rebuild ``<out>/<region>/index.json`` from the existing per-var manifests.

    ``--index-only`` mode (single-writer merge job): NO rendering, pure
    JSON/filesystem (works without numpy/Pillow/omfiles). ``domain_list`` is the
    EXPLICIT list of successfully rendered shard domains. For every region only
    the domains that (a) are present under ``in_dir`` (engine tree:
    ``<in>/<domain>/latest.json``) and (b) have at least ONE structurally valid
    var manifest are indexed; every valid theme dir is PRUNED against the
    keep-set of its OWN manifest (only ``*.webp``, by file name). Invalid var
    manifests are skipped ENTIRELY (NO prune, NO index entry). The index schema
    and writer are the render path's ones (``write_region_index``) to avoid any
    schema drift. Returns the number of region indexes written (0 = publish
    nothing).
    """
    written = 0
    for rname in region_names:
        region_bbox = (region_bboxes or REGIONS)[rname]
        index_domains = {}
        region_themes = set()
        for domain in domain_list:
            if not os.path.isfile(os.path.join(in_dir, domain, "latest.json")):
                print("[index] %s/%s: escluso: non presente in --in" % (rname, domain))
                continue
            region_var_root = os.path.join(out_dir, rname, domain)
            if not os.path.isdir(region_var_root):
                print("[index] %s/%s: escluso: nessun output renderizzato"
                      % (rname, domain))
                continue

            runs_root = os.path.join(region_var_root, "runs")
            runs = []
            if os.path.isdir(runs_root):
                for run_id in os.listdir(runs_root):
                    rr = os.path.join(runs_root, run_id)
                    if os.path.isdir(rr):
                        rec = _collect_index_run(rr, out_dir, rname, domain,
                                                 run_id, themes)
                        if rec:
                            runs.append(rec)
            # Migrazione compatibile: la vecchia struttura <domain>/<var> resta
            # leggibile come una run finché il branch non ha tre run versionate.
            legacy_dirs = [n for n in os.listdir(region_var_root)
                           if n != "runs" and os.path.isdir(os.path.join(region_var_root, n))]
            if legacy_dirs:
                legacy_root = os.path.join(region_var_root, "__legacy_scan")
                # Legge le variabili una per una senza spostare i file del branch.
                legacy_vars = {}
                legacy_ref = legacy_generated = None
                legacy_expected = 0
                legacy_bbox = legacy_bounds = legacy_grid = None
                legacy_projection = None
                legacy_projection_meta = None
                for var in legacy_dirs:
                    var_dir = os.path.join(region_var_root, var)
                    valid_manifests = []
                    for theme in themes:
                        mp = os.path.join(var_dir, "latest.json")
                        if os.path.isfile(mp):
                            try:
                                vm = read_manifest(mp)
                            except Exception:
                                continue
                            if _valid_var_manifest(vm):
                                valid_manifests.append((theme, vm))
                    if not valid_manifests:
                        continue
                    vm = valid_manifests[0][1]
                    legacy_ref = legacy_ref or vm.get("reference_time")
                    legacy_generated = legacy_generated or vm.get("generated_at")
                    legacy_expected = max(legacy_expected, int(vm.get("expected_frames") or len(vm["valid_times"])))
                    legacy_bbox = legacy_bbox or vm.get("bbox")
                    legacy_bounds = legacy_bounds or vm.get("bounds")
                    legacy_grid = legacy_grid or vm.get("grid")
                    if legacy_projection is None:
                        legacy_projection, legacy_vm_meta = projection_parts(
                            vm.get("projection"))
                        legacy_projection_meta = (legacy_projection_meta
                                                  or vm.get("projection_meta")
                                                  or legacy_vm_meta)
                    elif legacy_projection_meta is None:
                        legacy_projection_meta = vm.get("projection_meta")
                    var_entry = {"unit": vm.get("unit"), "dir": "%s/%s" % (domain, var), "themes": {}}
                    for theme, tman in valid_manifests:
                        var_entry["themes"][theme] = {
                            "count": len(tman["valid_times"]),
                            "valid_times": list(tman["valid_times"]),
                            "dir": "%s/%s" % (domain, var),
                            "manifest": "%s/latest.json" % (domain + "/" + var),
                        }
                    legacy_vars[var] = var_entry
                if legacy_vars:
                    legacy_counts = [max((len(t.get("valid_times", [])) for t in v.get("themes", {}).values()), default=0)
                                     for v in legacy_vars.values()]
                    legacy_actual = max(legacy_counts) if legacy_counts else 0
                    legacy_expected = max(legacy_expected,
                                          int(model_horizon_frames(domain) or 0),
                                          legacy_actual)
                    legacy_ref = legacy_ref or legacy_generated
                    legacy_run = {
                        "id": "legacy-" + _run_id(legacy_ref),
                        "reference_time": legacy_ref,
                        "generated_at": legacy_generated,
                        "expected_frames": legacy_expected or legacy_actual,
                        "frames_available": legacy_actual,
                        "completion_pct": round(100.0 * min(legacy_actual, legacy_expected) / legacy_expected, 1) if legacy_expected else 100.0,
                        "complete": bool(legacy_expected and legacy_actual >= legacy_expected),
                        "variables": legacy_vars,
                        "bbox": legacy_bbox, "bounds": legacy_bounds, "grid": legacy_grid,
                    }
                    if legacy_projection:
                        legacy_run["projection"] = legacy_projection
                    if legacy_projection_meta:
                        legacy_run["projection_meta"] = legacy_projection_meta
                    runs.append(legacy_run)
            runs.sort(key=lambda r: str(r.get("reference_time") or r.get("id") or ""), reverse=True)
            runs = runs[:3]
            if not runs:
                print("[index] %s/%s: escluso: nessun manifest variabile valido"
                      % (rname, domain), file=sys.stderr)
                continue
            latest_run = runs[0]
            variables = latest_run["variables"]
            dom_bbox, dom_bounds, dom_grid = latest_run.get("bbox"), latest_run.get("bounds"), latest_run.get("grid")
            for run in runs:
                for variable in run["variables"].values():
                    region_themes.update(variable.get("themes", {}).keys())
            index_domains[domain] = {
                "bbox": dom_bbox,
                "bounds": dom_bounds,
                "grid": dom_grid,
                "variables": variables,
                "current_run": latest_run["id"],
                "runs": runs,
            }
            # `projection` at DOMAIN level is a fallback the client applies to
            # EVERY run of the domain (and to the frames of the timeline that do
            # not carry their own). Runs of one domain can disagree -- measured
            # in production on 2026-10-26 on ecmwf_ifs025/north: the newest run
            # is the 1000x1000 stereographic disc while the previous one is the
            # 2879x521 Mercator strip. So the key is written ONLY when ALL the
            # indexed runs declare the SAME projection (`09f8158b` rule via
            # `consensus_projection`); otherwise it is omitted and each run
            # keeps its own `projection` in `runs[]`.
            dom_projection, dom_projection_meta = consensus_projection(runs)
            if dom_projection:
                index_domains[domain]["projection"] = dom_projection
            if dom_projection_meta:
                index_domains[domain]["projection_meta"] = dom_projection_meta

        if not index_domains:
            print("[index] %s: NESSUN dominio valido -> index.json NON scritto"
                  % rname)
            continue
        theme_list = [t for t in themes if t in region_themes]
        # The north bbox reaches the Pole when a domain's CURRENT run is the disc,
        # even if the older runs of the same domain are still strips -- in which
        # case the domain key is omitted by the consensus rule above. Deriving
        # this from the current run keeps the bbox byte-identical to the one
        # written before the per-run rule (there, the domain key WAS the latest
        # run's projection).
        region_projection = None
        region_projection_meta = None
        for dom_entry in index_domains.values():
            proj = meta = None
            current = dom_entry.get("current_run")
            for run in dom_entry.get("runs") or []:
                if run.get("id") == current:
                    proj = run.get("projection")
                    meta = run.get("projection_meta")
                    break
            if not proj:
                proj = dom_entry.get("projection")
                meta = dom_entry.get("projection_meta")
            if proj:
                region_projection = proj
                region_projection_meta = meta
                break
        if (rname == NORTH_REGION
                and region_projection == POLAR_PROJECTION):
            # The region really reaches the Pole when a disc domain is indexed:
            # REGIONS['north'] is the Mercator strip (85.0511 N) and would
            # contradict the manifests. Keeps --index-only self-consistent
            # WITHOUT passing --north-projection to the index workflow.
            region_bbox = (NORTH_DISC_EDGE_LAT, -180.0, 90.0, 180.0)
        write_region_index(out_dir, rname, region_bbox, index_domains, theme_list,
                           projection=region_projection,
                           projection_meta=region_projection_meta)
        print("[index] %s: index.json scritto (%d domini: %s)"
              % (rname, len(index_domains), ", ".join(sorted(index_domains))))
        written += 1
    return written


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _split_csv(value):
    if not value:
        return None
    items = [p.strip() for p in str(value).split(",") if p.strip()]
    return items or None


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Pre-render forecast-v2 .om frames to colored WebP per region."
    )
    ap.add_argument("--in", dest="in_dir", default="data/fm2",
                    help="engine output root containing <domain>/latest.json")
    ap.add_argument("--out", dest="out_dir", default="data/fm2-rendered",
                    help="output root (client default base is fm2-rendered/)")
    ap.add_argument("--regions", default=None,
                    help="comma-separated region allow-list (default: "
                         "italia,europa,domain)")
    ap.add_argument("--domains", default=None,
                    help="comma-separated domain allow-list (default: all found)")
    ap.add_argument("--vars", default=None,
                    help="comma-separated variable allow-list (default: manifest order)")
    ap.add_argument("--themes", default="light",
                    help="comma-separated color-scale themes (default: light; "
                         "the dark theme has been REMOVED in 1.2.4.13)")
    ap.add_argument("--quality", type=int, default=90, help="WebP quality (lossy)")
    ap.add_argument("--lossless", action="store_true", help="write lossless WebP")
    ap.add_argument("--publish-every", type=int, default=0,
                    help="ogni N frame scrive i manifest del prefisso e invoca --publish-command (0 = solo alla fine, storico)")
    ap.add_argument("--publish-first", type=int, default=0,
                    help="frame del PRIMO blocco (0 = come --publish-every)")
    ap.add_argument("--publish-command", default="",
                    help="comando shell che pubblica il blocco (riceve FM2_RENDER_BLOCK_INDEX/FRAMES/LAST)")
    ap.add_argument("--publish-timeout", type=int, default=900,
                    help="timeout (s) del comando di pubblicazione")
    ap.add_argument("--priority-vars", default=",".join(INITIAL_VIEW_VARS),
                    help="comma-separated variables rendered BEFORE the others on "
                         "every available frame (default: the client initial view: "
                         + ",".join(INITIAL_VIEW_VARS) + "); '' disables")
    ap.add_argument("--no-priority-first", action="store_true",
                    help="historical frame-major order (one pass, no priority phase)")
    ap.add_argument("--priority-publish-seconds", type=int, default=120,
                    help="during/before the rest, republish at most every N seconds "
                         "when the priority phase wrote new WebP (0 = only the "
                         "frame blocks of --publish-every)")
    ap.add_argument("--limit-frames", type=int, default=0,
                    help="render at most N frames per domain (debug)")
    ap.add_argument("--method", type=int, default=6,
                    help="Pillow WebP encode method (0-6; 6=max compression/slowest)")
    ap.add_argument("--workers", type=int, default=0,
                    help="render worker PROCESSES: 0=auto (min(%d, cpu_count)), "
                         "1=serial/historical. One worker renders one "
                         "(frame, variable) across all regions."
                         % DEFAULT_MAX_WORKERS)
    ap.add_argument("--upsample", default="auto",
                    help="image upsampling: 'auto' targets ~%d px on the shorter axis "
                         "(capped by --upsample-max) or an integer factor >=1 "
                         "(1 = no upsampling, historical output)" % UPSAMPLE_TARGET)
    ap.add_argument("--upsample-max", type=int, default=UPSCALE_MAX_DEFAULT,
                    help="upper bound for the 'auto' upsampling factor "
                         "(default: %d)" % UPSCALE_MAX_DEFAULT)
    ap.add_argument("--index-only", action="store_true",
                    help="rebuild region index.json from existing per-var latest.json "
                         "manifests; no rendering (works without numpy/Pillow/omfiles)")
    ap.add_argument("--watch-manifest", default=None,
                    help="wait for atomically announced .om frames in an engine progress manifest")
    ap.add_argument("--existing-list", default=None,
                    help="file with ONE published path per line, relative to the branch "
                         "root (data/fm2-rendered/<region>/<domain>/runs/<run_id>/"
                         "<var>/<VALID>.webp): the (frame, variable) units already "
                         "published for that run are NOT re-rendered. Absent or empty "
                         "file = full render (historical behaviour). The skip also "
                         "requires the per-variable latest.json (palette proof) or "
                         "--existing-palette-sha")
    ap.add_argument("--existing-palette-sha", default=None,
                    help="sha256 of the palette the files in --existing-list were "
                         "rendered with, for a shard that has no per-variable manifest "
                         "(default: read from the manifest; with neither, the skip is "
                         "disabled and everything is rendered again)")
    ap.add_argument("--label-font-px", type=int, default=0,
                    help="force ONE label font size in output pixels (0 = per-region "
                         "auto: the north strip is enlarged so the digits stay >= "
                         "%.0f px in the client pane; 12 = historical bytes)"
                         % MIN_SCREEN_DIGIT_PX)
    ap.add_argument("--defer-regions", default="",
                    help="comma-separated regions rendered AFTER all the other "
                         "regions (e.g. north: it is ~61%% of the WebP bytes of "
                         "a global run while the client opens on europa/italia; "
                         "the default views are published first and north "
                         "follows, byte-identical output). '' = historical "
                         "order, no deferral")
    ap.add_argument("--north-projection", choices=("strip", "disc"), default="strip",
                    help="projection of the 'north' region: 'strip' = historical Web "
                         "Mercator strip (default, byte-identical to the pre-1.2.4.26 "
                         "output), 'disc' = north-polar stereographic disc with a 20N "
                         "circular mask, published with \"projection\": "
                         "\"stereographic\" (string, what the client reads) plus the "
                         "geometry in projection_meta")
    ap.add_argument("--north-disc-size", type=int, default=1000,
                    help="side in px of the north polar disc (default 1000; clamped "
                         "to 64..4000)")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    args.domains = _split_csv(args.domains)
    args.vars = _split_csv(args.vars)

    # Incremental render: the published-path list is read ONCE and handed to every
    # domain as a {(region, domain, run_id, var): {file}} table. Cost measured on
    # a list of 124.992 paths (11,8 MiB of text, the size `git ls-tree -r` prints
    # for the real branch): 0,133 s for the whole parse.
    args.existing_map = {}
    if args.existing_list:
        t0 = time.perf_counter()
        try:
            args.existing_map, ex_stats = load_existing_list(args.existing_list)
        except OSError as exc:
            # FATAL, not a silent fallback: the operator asked for incremental and
            # silently rendering everything would cost the full render (30+ h/day).
            print("FATAL: --existing-list illeggibile (%s): %s"
                  % (args.existing_list, exc), file=sys.stderr)
            return 2
        n_dir = len(args.existing_map)
        n_file = sum(len(v) for v in args.existing_map.values())
        print("[incremental] elenco esistente: %d path in %d directory letti in %.3f s"
              % (n_file, n_dir, time.perf_counter() - t0))
        if ex_stats["ignored"]:
            print("[incremental] ATTENZIONE: %d righe su %d non sono path pubblicati "
                  "e sono state ignorate (es. %s)"
                  % (ex_stats["ignored"], ex_stats["lines"],
                     "; ".join(ex_stats["sample"][:3])), file=sys.stderr)
        if not n_dir:
            print("[incremental] elenco vuoto: nessun frame risulta pubblicato, "
                  "render completo")

    # 0 = auto (4 on the 4-vCPU runner, 1 on a single-core host); hard cap 32
    # so a typo cannot spawn hundreds of processes. --index-only ignores it.
    if args.workers is None or int(args.workers) <= 0:
        args.workers = default_workers()
    args.workers = max(1, min(int(args.workers), 32))

    themes = _split_csv(args.themes) or ["light"]
    bad = [t for t in themes if t != "light"]
    if bad:
        print("FATAL: dark theme removed in 1.2.4.13 (only 'light' is allowed; "
              "requested: %s)" % ",".join(bad), file=sys.stderr)
        return 2
    args.themes = themes

    region_names = _split_csv(args.regions) or list(REGIONS.keys())
    regions = {}
    for name in region_names:
        if name not in REGIONS:
            print("FATAL: unknown region %r (known: %s)"
                  % (name, ",".join(REGIONS)), file=sys.stderr)
            return 2
        regions[name] = REGIONS[name]

    # The polar disc spans the real data up to 90 N (the engine bbox reaches the
    # Pole); the Mercator strip stops at 85.0511 N by definition. The same bbox
    # is used by the renderer, the region index and --index-only.
    region_bboxes = dict(regions)
    if args.north_projection == "disc" and NORTH_REGION in region_bboxes:
        region_bboxes[NORTH_REGION] = (NORTH_DISC_EDGE_LAT, -180.0, 90.0, 180.0)

    in_dir = os.path.abspath(args.in_dir)
    out_dir = os.path.abspath(args.out_dir)

    if not os.path.isdir(in_dir):
        print("FATAL: --in not a directory: %s" % in_dir, file=sys.stderr)
        return 2

    # Domain dirs carrying an engine manifest (the --in gate, both modes).
    in_domains = []
    for name in sorted(os.listdir(in_dir)):
        ddir = os.path.join(in_dir, name)
        if os.path.isdir(ddir) and os.path.isfile(os.path.join(ddir, "latest.json")):
            in_domains.append(name)
    if args.watch_manifest and args.domains:
        for name in args.domains:
            os.makedirs(os.path.join(in_dir, name), exist_ok=True)
            if name not in in_domains:
                in_domains.append(name)

    if args.index_only:
        # --index-only: rebuild the region indexes ONLY (no rendering, no heavy
        # deps). --domains is the EXPLICIT list of successfully rendered shard
        # domains; an empty list publishes nothing (exit 1).
        if not in_domains:
            print("FATAL: no domain dirs with latest.json under %s" % in_dir,
                  file=sys.stderr)
            return 2
        if not args.domains:
            print("FATAL: --index-only requires a non-empty --domains "
                  "(comma-separated rendered shard domains)", file=sys.stderr)
            return 2
        os.makedirs(out_dir, exist_ok=True)
        written = rebuild_index(in_dir, out_dir, args.domains, region_names, themes,
                                region_bboxes=region_bboxes)
        if not written:
            print("[index] nessuna regione ha un dominio valido: nulla pubblicato.",
                  file=sys.stderr)
            return 1
        copy_color_scales(out_dir)
        print("[done] region index written: %d -> %s" % (written, out_dir))
        return 0

    _require_render_deps()

    try:
        scales = load_color_scales()
    except Exception as exc:
        print("FATAL: cannot load color scales: %s" % exc, file=sys.stderr)
        return 2

    domains = [os.path.join(in_dir, name) for name in in_domains]
    if args.domains:
        domains = [d for d in domains if os.path.basename(os.path.normpath(d)) in args.domains]
    if not domains:
        print("FATAL: no domain dirs with latest.json under %s" % in_dir, file=sys.stderr)
        return 2

    os.makedirs(out_dir, exist_ok=True)

    total_ok = 0
    any_domain_ok = False
    up_to_date = False
    index_domains = {rname: {} for rname in regions}

    for ddir in domains:
        domain = os.path.basename(os.path.normpath(ddir))
        print("[domain] %s" % domain)
        t0 = time.perf_counter()
        try:
            ok, skipped, err, contrib, nframes, nbytes = render_domain(
                ddir, out_dir, scales, args, region_bboxes)
        except Exception:
            print("  ! domain %s crashed:" % domain, file=sys.stderr)
            traceback.print_exc()
            continue
        # Observability: per-domain timing/size (no frame caps anywhere).
        print("[render] %s: %d frame, %d webp, %d bytes, %.1fs"
              % (domain, nframes, ok, nbytes, time.perf_counter() - t0))
        if ok:
            any_domain_ok = True
            total_ok += ok
            print("  ok=%d skipped=%d%s"
                  % (ok, skipped, (" (%s)" % err) if err else ""))
        elif err == "noop":
            any_domain_ok = True
            print("  noop (manifest invariato)")
        elif err == "up-to-date":
            # Incrementale: nessun frame nuovo, ma i manifest sono stati
            # riscritti in unione e contrib e' valido -> il dominio ha lavorato.
            any_domain_ok = True
            up_to_date = True
            print("  up-to-date (0 frame nuovi: WebP gia' pubblicati)")
        else:
            print("  ok=0 skipped=%d (%s)" % (skipped, err or "empty"))
        for rname, entry in contrib.items():
            index_domains[rname][domain] = entry

    if total_ok > 0 or up_to_date:
        for rname in regions:
            region_projection = None
            region_projection_meta = None
            for dom_entry in index_domains[rname].values():
                if dom_entry.get("projection"):
                    region_projection = dom_entry["projection"]
                    region_projection_meta = dom_entry.get("projection_meta")
                    break
            write_region_index(out_dir, rname, region_bboxes[rname],
                               index_domains[rname], args.themes,
                               projection=region_projection,
                               projection_meta=region_projection_meta)

        # Publish the exact color scales the renderer used so the client legend and
        # the raster agree (single source of truth in the cache root).
        copy_color_scales(out_dir)

    print("[done] frames written: %d -> %s" % (total_ok, out_dir))
    return 0 if any_domain_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
