# V_cold — volume radar nello strato 0 … −20 °C

**Schema**: `meteorisk.v_cold/1` · **Modulo**: `scripts/radar_engine/v_cold.py` ·
**Integrazione**: `severe_stack.hail_layer()` → `severe_stack.combine()` →
`convective_structures.json` / `latest.json` · **Rilascio**: modifica motore
additiva su **1.3.0.92**, senza bump di HTML/VERSION (nessuna modifica UI).

## 1. Perché

Il top radar è **censurato a 10 km**: una parte delle colonne convettive arriva
al tetto del prodotto CAPPI senza che il volume sia finito. `V_cold` non usa il
top: usa **tutti i CAPPI che cadono nello strato termico 0 … −20 °C**, cioè il
serbatoio del mixed-phase (dove si forma il graupel e dove si separa la carica).
Non sostituisce MESH e non è una diagnosi di grandine.

## 2. Formula

```
V_cold(t) = Σ_h N_h(t) · 1 km² · 1 km          h ∈ [H0, H−20]
N_h       = pixel con Z ≥ 40 dBZ (seconda soglia: 45 dBZ) al livello h
```

Versione mass-weighted (VIL standard, Greene & Clark 1972):

```
VIL_cold = 3.44e-6 · Σ_h Z_lin^(4/7) · dh
Z_lin    = 10^(dBZ/10)   [mm⁶/m³]
dh       = 1000 m        (passo verticale reale dei CAPPI DPC)
```

`v_cold_40_km3` e `v_cold_45_km3` sono il **totale** sul footprint della cella;
`vil_cold_kg_m2` è il **massimo per colonna** (più `mean_kg_m2`). Un voxel
(1 pixel × 1 livello) vale 1 km³.

### Discretizzazione dichiarata

- I CAPPI DPC sono a 1, 2, …, 10 km s.l.m. Ogni livello dentro lo strato vale
  1 km di spessore.
- Se H0 o H−20 non coincidono con una quota CAPPI, il bordo dello strato **non
  è campionato**: `sampled_fraction`, `layer_truncated_below_km`,
  `layer_truncated_above_km` lo dichiarano. Non si interpola verticalmente.
- `levels_in_layer` elenca **quali** dei 10 livelli cadono nello strato.

## 3. Null: mai 0 al posto di null

| `null_reason` | Significato |
| :--- | :--- |
| `cappi_levels_lt_4` | meno di 4 quote CAPPI nel run (gate identico a MESH) |
| `thermal_levels_missing` | H0 o H−20 assenti dal NWP: nessuna quota inventata |
| `thermal_levels_invalid` | quote non finite, H0 < 0 o H−20 ≤ H0 |
| `h0_above_10km` | H0 sopra il tetto dei CAPPI: nessun livello nello strato |
| `no_levels_in_mixed_layer` | nessuna quota CAPPI dentro [H0, H−20] |
| `no_cappi_coverage_in_window` | footprint senza copertura radar a nessuna quota |
| `cappi_grid_mismatch` | griglie non allineate |

`0.0` è pubblicato **solo** quando c'è copertura radar e nessun pixel supera la
soglia (misura reale di assenza di eco convettivo). Le sentinelle DPC:
`−9999` = fuori copertura (pixel non valutabile), `−9998` = in copertura senza
eco (contributo 0, ma pixel contato nella copertura).

## 4. Campo pubblicato

Blocco completo in `structures[*].v_cold`:

`v_cold_40_km3`, `v_cold_45_km3`, `vil_cold_kg_m2` (campi con
`value`/`null_reason`/`source`/`reference`), `h0_km`, `h_minus20_km`,
`levels_in_layer`, `levels_in_layer_count`, `levels_with_coverage`,
`layer_thickness_km`, `sampled_thickness_km`, `sampled_fraction`,
`layer_truncated_below_km`, `layer_truncated_above_km`, `pixels_in_coverage`,
`echo_pixels`, `partial_coverage_pixels`, `per_level`, `slot_iso`,
`slot_offset_s`, `null_reason`.

Campi scalari allo stesso livello della struttura:
`v_cold_40_km3`, `v_cold_45_km3`, `vil_cold_kg_m2`, `h0_km`,
`h_minus20_km`, `levels_in_layer`, `v_cold_null_reason`,
`v_cold_trend_km3_min`.

`latest.json` porta un blocco `v_cold` con conteggi, massimi, range H0/H−20,
motivi dei null e riepilogo del trend. Il registro
`data/state/severe_predictions.jsonl` porta gli stessi valori per la futura
validazione.

## 5. Trend

`v_cold_trend_km3_min = (V_cold(t) − V_cold(t−1)) / minuti reali fra i due
last_seen`. Il run corrente legge il `convective_structures.json` del run
precedente **prima** che `write_outputs` lo sovrascriva. L'abbinamento è per
`track_id` (se disponibile) oppure per posizione entro 30 km; la finestra
massima è 30 min. Se il file precedente non c'è, se la struttura non è
abbinabile o se uno dei due V_cold è null, il trend è null con motivo
(`previous_structures_unavailable`, `no_previous_structure_within_radius`,
`previous_v_cold_missing`, `current_v_cold_missing`, `non_positive_window`).
In replay (`--as-of`) il file precedente è di oggi e **non si usa**:
`replay_trend_unavailable`.

**Primo run dopo il deploy**: il `convective_structures.json` precedente non
ha ancora `v_cold`, quindi il trend è null con `previous_v_cold_missing`. Dal
secondo run in poi il trend è reale. Non è un difetto: è l'assenza del valore
precedente, dichiarata.

## 6. Misura su 3 volumi reali (2026-11-25 / 27 / 29)

Protocollo: 10 CAPPI DPC scaricati allo **stesso** `productDate`
(`scripts/validation/measure_v_cold.py`), oggetti 3D con `Z ≥ 40 dBZ` dentro lo
strato, centroide dell'oggetto più grande, H0/H−20 da Open-Meteo forecast
`past_days` **per quel punto e quell'ora** (nessuna quota assunta). Report
completo: `vcold_measurement.json`.

| caso | slot UTC | H0 km | H−20 km | livelli | V_cold 40 km³ | V_cold 45 km³ | VIL_cold kg/m² | oggetti 40 |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| convettivo | 2026-11-25T12:00Z | 2,890 | 5,799 | 3, 4, 5 | **173** | **16** | **5,474** | 14 |
| stratiforme | 2026-11-27T12:00Z | 2,570 | 5,809 | 3, 4, 5 | **0** | **0** | **1,075** | 0 |
| senza eco | 2026-11-29T12:00Z | 1,520 | 5,363 | 2, 3, 4, 5 | **0** | **0** | **0,038** | 0 |

- **Convettivo**: 173 km³ totali, massimo per oggetto **45 km³**, media
  **12,36**, mediana **6**, 110 colonne; 16 km³ a 45 dBZ (3 oggetti).
- **Stratiforme**: copertura presente a tutti i livelli dello strato
  (2.498.067 pixel-copertura), ma **nessun** pixel ≥40 dBZ dentro
  [2,57; 5,81] km: `V_cold = 0` è una **misura**, non un null. Il massimo
  dell'intero volume (44 dBZ) è a 2 km, sotto H0.
- **Senza eco**: 0 km³ a 40 e 45 dBZ; `VIL_cold = 0,038 kg/m²` dal debole eco
  residuo (max 13 dBZ). Copertura 3.225.109 pixel-copertura.
- **Trend convettivo**: 173 → 189 km³ in 5 min reali = **+3,2 km³/min**
  (`v_cold_trend_km3_min`, nessun null).

### Coerenza fisica MESH ↔ V_cold

Sui **14 oggetti** del volume convettivo, V_cold e MESH calcolati sulla
**stessa impronta 2D** dell'oggetto: **Spearman 0,887** (14/14 coppie
presenti). Non è monotono: l'oggetto con V_cold 45 km³ ha MESH 0,85–2,71 mm,
mentre un oggetto compatto da 21 km³ ha MESH 5,12 mm. La correlazione di rango
è positiva; la relazione puntuale non è una calibrazione.

## 7. Disponibilità di H0 / H−20 (misurata)

- **Archivio Open-Meteo** (`archive-api.open-meteo.com`) per 2026-07-01:
  `freezing_level_height`, `temperature_500hPa`, `temperature_700hPa` =
  **0/24 valori** (tutti null). Confermata la nota di progetto.
- **API forecast con `past_days`** (usata dalla misura): valori presenti per
  gli stessi campi. Le 3 misure hanno **3/3** slot con H0/H−20; **0 slot**
  senza quote.
- **Produzione live** (2026-12-02T08:35Z): tutte le strutture nel payload
  pubblico hanno `h0_m = 2080`, `h20_m = 5099.1` dai campi Open-Meteo.
- **Replay storico** (`--as-of` su date fuori dalla finestra forecast): le
  quote mancano → `thermal_levels_missing`, come previsto. Per una validazione
  storica completa serve una rianalisi (ERA5/CDS), **sorgente diversa** da
  quella operativa, da dichiarare.

## 8. Limiti dichiarati

- Nessuna validazione italiana contro grandine osservata: il confronto MESH ↔
  V_cold è di rango su **un** volume, non una calibrazione.
- La soglia 40/45 dBZ è una **scelta**, non una soglia validata per l'Italia.
- H0/H−20 vengono dal NWP (freezing level + profilo T), non da un sounding:
  Witt li vorrebbe ARL da sounding.
- Il bordo dello strato non allineato a una quota CAPPI non è campionato.
- Il conteggio dei pixel ≥ soglia è un **limite inferiore** dove la copertura
  CAPPI è parziale (`partial_coverage_pixels`).
- La misura usa 3 volumi di **una** finestra di 5 giorni; non è una
  climatologia.

## 9. Riproduzione

```powershell
$env:PYTHONIOENCODING='utf-8'
python -m pytest scripts\tests\radar_engine\test_v_cold.py -q --capture=sys
python scripts\validation\measure_v_cold.py --out vcold_measurement.json
```

Il misuratore scarica i GeoTIFF DPC in `%TEMP%\opencode\vcold_measure` e non
scrive nulla nel repo.
