#!/usr/bin/env bash
# Build CANONICO dell'artefatto GitHub Pages (_site) — unica fonte di verita'.
#
# PERCHE' ESISTE (fix race Pages, 2026-12-30):
# prima la lista dei file copiati in _site/ stava INLINE nei 4 workflow che
# pubblicano Pages (deploy-pages.yml, radar-engine.yml, update-weather-data.yml,
# nowcast-frame.yml). Una run partita PRIMA di una release eseguiva la vecchia
# definizione del workflow (quella del commit dell'evento): anche allineando
# il working tree a main HEAD, la vecchia lista di `cp` non copiava i file
# aggiunti dalla release (es. docs/MODEL_COMPARISON.json in 1.3.2.29, i JSON
# di affidabilita' in 1.3.2.28) e il deploy sovrascriveva Pages con un _site
# incompleto.
# Ora i 4 workflow, DENTRO il job serializzato dal concurrency group
# `pages-deploy-2`, fanno checkout di `main` (ref: main + reset a origin/main)
# e invocano QUESTO script dal main corrente: il build usa sempre l'albero E
# la lista di copia aggiornati. Le release che aggiungono file a _site/
# modificano solo questo script, non i 4 workflow.
#
# Uso: bash scripts/deploy/build_pages_site.sh   (dalla root del repo)
# Richiede: git, curl, un checkout di main (anche shallow) con remote origin.
# Tollerante ai branch dedicati mancanti (radar-history / satellite-cache /
# mare-map / stations-daily): warning e deploy senza quella parte, come prima.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$ROOT"

rm -rf _site
mkdir -p _site/data
mkdir -p _site/data/latest

# ---------------------------------------------------------------------------
# 1.3.0.8 / daily-series-cache: la serie giornaliera vive SOLO sul branch
# orphan stations-daily (NON su main: ~2,9 GB/giorno di blob in piu' nella
# storia). La scarichiamo qui, PRIMA del build; il file resta nel working tree
# e viene copiato in _site/data/stations/daily_series.json dal consueto
# `cp -R data/stations _site/data/stations`. Se tutte le sorgenti falliscono:
# ::warning:: e deploy prosegue (il client ha il fallback locale etichettato).
# ---------------------------------------------------------------------------
mkdir -p data/stations
ds_ok=0
REPO_SLUG="${GITHUB_REPOSITORY:-meteoriskitalia-netizen/MeteoRisk-Light-v2}"
# 1.3.0.66 - --compressed: il blob e' ~17,8 MB in chiaro e servito in gzip.
if curl -fsSL --compressed --max-time 90 \
     "https://raw.githubusercontent.com/${REPO_SLUG}/stations-daily/data/stations/daily_series.json" \
     -o data/stations/daily_series.json; then
  ds_ok=1
fi
if [ "$ds_ok" -ne 1 ] && [ -n "${GH_TOKEN:-}" ]; then
  if curl -fsSL --compressed --max-time 90 -H "Authorization: Bearer $GH_TOKEN" \
       -H "Accept: application/vnd.github.raw+json" \
       "https://api.github.com/repos/${REPO_SLUG}/contents/data/stations/daily_series.json?ref=stations-daily" \
       -o data/stations/daily_series.json; then
    ds_ok=1
  fi
fi
if [ "$ds_ok" -ne 1 ]; then
  if git fetch --depth 1 origin "+stations-daily:refs/heads/stations-daily-base" 2>/dev/null && \
     git show "stations-daily-base:data/stations/daily_series.json" > data/stations/daily_series.json 2>/dev/null; then
    ds_ok=1
  fi
fi
if [ "$ds_ok" -eq 1 ] && [ -s data/stations/daily_series.json ]; then
  echo "[INFO] daily_series.json recuperato da stations-daily: $(wc -c < data/stations/daily_series.json) byte."
else
  rm -f data/stations/daily_series.json
  echo "::warning::daily_series non recuperato (tutte e 3 le sorgenti hanno fallito): il sito andra' online SENZA data/stations/daily_series.json; il client usera' il fallback locale etichettato."
  echo "[WARN] daily_series.json non disponibile su stations-daily: fallback locale etichettato."
fi

# ---------------------------------------------------------------------------
# App + asset statici (APP_FILE letto da VERSION: mai un nome scritto a mano).
# ---------------------------------------------------------------------------
APP_FILE="$(grep -m1 '^APP_FILE=' VERSION | cut -d= -f2)"
if [ -z "$APP_FILE" ] || [ ! -f "$APP_FILE" ]; then
  echo "::error::APP_FILE non trovato in VERSION"
  exit 1
fi
cp "$APP_FILE" _site/index.html
cp sw.js _site/sw.js                                      # Service Worker (cache applicativa)
cp manifest.webmanifest _site/manifest.webmanifest        # PWA installabile
cp offline.html _site/offline.html                        # fallback offline
# 1.3.2.0 - nowcast lato client (N1 nel browser): worker classico + core UMD.
mkdir -p _site/client
cp client/nowcast-core.js _site/client/nowcast-core.js
cp client/nowcast-worker.js _site/client/nowcast-worker.js
# 1.3.0.59 - VISTA SIMPLE: unico file servito su /simple/.
mkdir -p _site/simple
if [ -f simple/index.html ]; then cp simple/index.html _site/simple/index.html; fi
# Simple 2.1 Fase 3 - Service Worker dedicato, pagina offline e Leaflet locale.
if [ -f simple/sw.js ]; then cp simple/sw.js _site/simple/sw.js; fi
if [ -f simple/offline.html ]; then cp simple/offline.html _site/simple/offline.html; fi
if [ -d simple/vendor ]; then cp -R simple/vendor _site/simple/vendor; fi
# Dominio MARE: pagina statica /mare/ (dati marine*.json in data/latest).
mkdir -p _site/mare
if [ -f mare/index.html ]; then cp mare/index.html _site/mare/index.html; fi
mkdir -p _site/icons
cp icons/icon-192.png _site/icons/icon-192.png            # icone PWA
cp icons/icon-512.png _site/icons/icon-512.png

# ---------------------------------------------------------------------------
# Dati da main + JSON di stato (affidabilita', sorgenti, confronto modelli).
# ---------------------------------------------------------------------------
# 1.3.2.30 - FIX: _site/data/latest e' gia' creato sopra (mkdir -p) per i JSON di
# stato; `cp -R data/latest _site/data/latest` copiava in _site/data/latest/latest/
# (annidato) e TUTTI i data/latest/* di main sparivano da Pages (404 misurati il
# 2026-12-30 dopo il primo deploy con lo script canonico). Con `data/latest/.` il
# contenuto viene copiato direttamente nella cartella di destinazione.
if [ -d data/latest ]; then cp -R data/latest/. _site/data/latest/; fi
# P1 server (asset client colonnare meteorisk-points-client.json, formato
# mri-points-client/1): vive in data/latest ed e' copiato dal `cp -R
# data/latest/.` qui sopra (copia TUTTO il contenuto della cartella). Guardia:
# se il file esiste su main DEVE essere nell'artifact Pages; un artefatto
# incompleto va fermato (fin qui il deploy non e' ancora partito).
if [ -f data/latest/meteorisk-points-client.json ] && [ ! -f _site/data/latest/meteorisk-points-client.json ]; then
  echo "::error::meteorisk-points-client.json presente in data/latest ma mancante in _site/data/latest"
  exit 1
fi
# 1.3.2.28 - affidabilita' del dato (G1/G9): JSON di stato pubblicati su Pages.
if [ -f docs/DATA_RELIABILITY_STATUS.json ]; then
  mkdir -p _site/data/latest
  cp docs/DATA_RELIABILITY_STATUS.json _site/data/latest/data_reliability.json
fi
if [ -f docs/DATA_SOURCE_STATUS.json ]; then
  mkdir -p _site/data/latest
  cp docs/DATA_SOURCE_STATUS.json _site/data/latest/data_source_status.json
fi
# 1.3.2.41 - legenda L1 Debole e nebbia ricalibrata [1000,200,50,20]
# (solo client html/sw/version: nessuna nuova copia _site).
# 1.3.2.40 - chiusura 4 finding client (C F11 rimozione dpc_zones_module.js stale,
# C F14 test dedup fogScoreC, D F3 motionScale 0.8 nel worker N1, D F12 selettore run
# visibile con timeline): solo client html/sw/version/client JS, nessuna nuova copia _site.
# 1.3.2.39 - GFS 0.013 quota neve da flag manifest + P2 Fase 1 client colonnare
# (solo client html/sw/version, nessuna nuova copia _site).
# 1.3.2.38 - Nowcast fino a +60 (motore/config/client) e NCEP GFS 0.013 in Piogge previste
# (solo client, nessuna nuova copia _site).
# 1.3.2.37 - Trattamento nowcast (solo nowcast_field.py/config.py, client core/HTML):
# nessuna nuova copia _site.
# 1.3.2.36 - Resa nowcast (client + client/nowcast-core.js e nowcast-worker.js
# gia' copiati in _site/client/): nessuna nuova copia _site.
# 1.3.2.35 - Diagnostica scientifica (§15): nuove copie docs/ -> _site/data/latest/
# (scientific_validation_status.json, soi_mesh_audit.json, tracking_audit.json,
# nowcast_performance.json) con guardia "se esiste".
# 1.3.2.32 - badge #product-data-status cliccabile con popover (solo client, nessuna copia _site).
# 1.3.2.34 - Piogge previste multimodello (client): selettore modello nel preset, nessuna
# nuova copia _site (stesso index.html, dati fm2-rendered sul branch dati).
# 1.3.2.33 - staleness globale: MRIStale rilegge nowcast/latest/metadata ogni 5 min
# (visibilitychange) ed eta nowcast da generated_at. Nessuna nuova copia _site.
# 1.3.2.32 - P2 Fase 0: applyStaticDataset non chiama piu renderContinuousOverlay()
# (lo fa updateMapColors quando Sfuma e ON) e riusa i 39 virtuali del dual da best_match.
# Nessuna nuova copia in _site e nessuna modifica alla lista canonica di questo script.
# 1.3.2.31 - fix desktop: le regole P1 touch/font di 1.3.2.28/29 valgono solo <=767px;
# #product-data-status diventa una pillola compatta con dettagli in title/aria-label.
# Nessuna nuova copia in _site e nessuna modifica alla lista canonica di questo script.
# 1.3.2.30 - G3/G4: data_status + fallback viaggiano dentro i payload dei produttori
# (satellite manifest, marine*.json, teleconnessioni, meteorisk-points.json); nessuna
# nuova copia in _site e nessuna modifica alla lista canonica di questo script.
# 1.3.2.29 - confronto modelli (P8): accordo fra modelli su Pages.
if [ -f docs/MODEL_COMPARISON.json ]; then
  mkdir -p _site/data/latest
  cp docs/MODEL_COMPARISON.json _site/data/latest/model_comparison.json
fi
# 1.3.2.35 - Diagnostica scientifica (§15): stato di validazione e audit su Pages,
# con guardia "se esiste" (un documento assente non rompe il deploy: il client mostra n.d.).
if [ -f docs/SCIENTIFIC_VALIDATION_STATUS.json ]; then
  mkdir -p _site/data/latest
  cp docs/SCIENTIFIC_VALIDATION_STATUS.json _site/data/latest/scientific_validation_status.json
fi
if [ -f docs/SOI_MESH_AUDIT.json ]; then
  mkdir -p _site/data/latest
  cp docs/SOI_MESH_AUDIT.json _site/data/latest/soi_mesh_audit.json
fi
if [ -f docs/TRACKING_AUDIT.json ]; then
  mkdir -p _site/data/latest
  cp docs/TRACKING_AUDIT.json _site/data/latest/tracking_audit.json
fi
if [ -f docs/NOWCAST_PERFORMANCE.json ]; then
  mkdir -p _site/data/latest
  cp docs/NOWCAST_PERFORMANCE.json _site/data/latest/nowcast_performance.json
fi
if [ -d data/geography ]; then cp -R data/geography _site/data/geography; fi
if [ -d data/climate ]; then cp -R data/climate _site/data/climate; fi
if [ -d data/stations ]; then cp -R data/stations _site/data/stations; fi
# 1.3.0.59 - bollettino di criticita' DPC letto dal layer omonimo della Simple.
if [ -d data/hydro ]; then cp -R data/hydro _site/data/hydro; fi

# Archivio rolling radar (branch radar-history): senza questo restore il
# deploy cancellerebbe da Pages data/radar/history/* (Traccia 2h del client).
RADAR_HISTORY_OK=0
if git fetch --depth 1 origin "+radar-history:refs/heads/radar-history-base" 2>/dev/null && \
   git restore --source radar-history-base --worktree -- data/radar/history 2>/dev/null; then
  RADAR_HISTORY_OK=1
  echo "[INFO] Archivio rolling radar-history ripristinato per l'artifact."
fi
if [ -d data/radar ]; then cp -R data/radar _site/data/radar; fi
if [ "$RADAR_HISTORY_OK" = "1" ] && [ ! -f _site/data/radar/history/index.json ]; then
  echo "::error::radar-history presente ma _site/data/radar/history/index.json mancante nell'artifact"
  exit 1
fi
# F06: la serie di verifica nowcast (7 gg, decine di MB) non e' letta dal
# client: fuori dall'artifact Pages (resta su main per workflow/audit).
rm -f _site/data/radar/nowcast_verification.json

if [ -d data/phenomena ]; then cp -R data/phenomena _site/data/phenomena; fi

# Finestra rolling satellite/ (branch satellite-cache).
if git fetch --depth 1 origin "+satellite-cache:refs/heads/satellite-cache-base" 2>/dev/null && \
   git restore --source satellite-cache-base --worktree -- satellite 2>/dev/null; then
  echo "[INFO] Finestra satellite/ ripristinata da satellite-cache per l'artifact."
fi
if [ -d satellite ]; then cp -R satellite _site/satellite; fi

# Dominio MARE - mappa onde pre-renderizzata WebP (branch orphan mare-map,
# ~2,7 MB): senza questo restore un deploy senza data/mare cancellerebbe da
# Pages i layer pubblicati da marine-map.yml. Tollerante al branch mancante.
if git fetch --depth 1 origin "+mare-map:refs/heads/mare-map-base" 2>/dev/null && \
   git restore --source mare-map-base --worktree -- data/mare 2>/dev/null; then
  echo "[INFO] Mappa mare WebP (data/mare) ripristinata da mare-map per l'artifact."
else
  echo "[WARN] branch mare-map assente o non ripristinabile: il deploy prosegue senza data/mare (tollerante al branch mancante)."
fi
if [ -d data/mare ]; then cp -R data/mare _site/data/mare; fi

echo "[INFO] _site pronto: $(find _site -type f | wc -l) file, $(du -sh _site | cut -f1) (APP_FILE=$APP_FILE)"
