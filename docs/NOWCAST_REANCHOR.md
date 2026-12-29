# Nowcast: reset a +30 minuti (ri-ancoraggio) — 1.3.2.22

## Regola operativa

La timeline del nowcast resta piena (18 lead, 5..90 min, passo 5) ma il
significato di un frame dipende dal lead rispetto all'ancora
(`source_slot` del payload server oppure slot del risultato N1 del browser):

| lead | regime | campo mostrato |
| ---: | :--- | :--- |
| 5..30 | **previsione** | campo del run corrente (ancora = `source_slot`) |
| 35..90 | **ri-ancorato** | aggiornamento dell'**osservazione piu' recente disponibile** (<= `valid_time` - 30): a ogni nuovo slot SRI (5 min) il nowcast viene ricalcolato e il lead effettivo per lo stesso `valid_time` scende (es. +60 -> +55 -> ... -> +30), non resta una previsione a 60/90 min lasciata invecchiare |

L'etichetta del frame oltre +30 e' **«ri-ancorato HH:MM UTC»**, dove HH:MM
e' l'ora UTC dell'ancora del campo mostrato (`anchored_at`):
- frame server: `source_slot`;
- frame N1 del browser: slot del risultato N1;
- frame del payload server rimappati sulla timeline N1 (valid_time > L+60):
  `source_slot` del server (l'ancora dell'immagine mostrata).

Il payload pubblica per ogni lead (`reanchor` + `leads[]`):
- `reanchor.window_min = 30`, `reanchor.standard_leads` (5..30),
  `reanchor.reanchored_leads` (35..90), `reanchor.measured`, `reference`;
- `leads[i].reanchored` (`true` se lead > 30);
- `leads[i].anchored_at` (ISO UTC dell'ancora del campo, `null` se <= 30);
- `leads[i].reset_anchor_at` = `valid_time` - 30 min: l'osservazione a cui
  l'orario sara' ri-ancorato quando arrivera' (per i lead > 30 e' futura
  rispetto a `source_slot`).

Il client (1.3.2.22):
- etichetta il frame `sync-nowcast-label` / `#nc-view-label` con
  «ri-ancorato HH:MM UTC — aggiornamento sull'ultima osservazione, non una
  previsione a 60/90 min» (intensita' e frequenza ensemble);
- mostra il badge `#nowcast-reanchor-badge` (regime del frame corrente) e la
  nota di legenda `#nowcast-reanchor-note` con le misure;
- al refresh del payload **conserva il `valid_time`** del frame selezionato
  (non il lead): lo stesso orario viene ri-ancorato alla nuova osservazione
  con lead piu' corto (reset = refresh, non previsione).

## Perche': la misura

Fonte: `work_smallwins/PROTOCOL.md` e `work_smallwins/REPORT_SMALLWINS.md`
(protocollo dichiarato 2026-12-12, punto 2), codice di riferimento release
1.3.1.7 (`sm20`), verita' = mosaico SRI DPC. **20 ancore** (1 per giornata,
12:00 UTC), **19 informative** (2026-05-22 senza pioggia osservata).
Bracci: `continuous` = nowcast emesso a t0, campo a +L; `reset` = nowcast
ricalcolato a t0+30 sui 6 frame t0+5..t0+30, campo al lead L-30
(15/30/45/60); stessi frame/maschera/osservato.

CSI a 0,5 mm/h (produzione `sm20`):

| target | continuous | reset | delta | IC90 | fraz. > 0 | sign +/-/pari |
| ---: | ---: | ---: | ---: | :--- | ---: | :--- |
| +45 | 0.4019 | 0.6308 | +0.2289 | [0.2057; 0.2585] | 1.000 | +19/-0/0 |
| +60 | 0.3148 | 0.4641 | +0.1493 | [0.1317; 0.1678] | 1.000 | +18/-0/1 |
| +75 | 0.2531 | 0.3748 | +0.1217 | [0.1019; 0.1470] | 1.000 | +17/-1/1 |
| +90 | 0.2509 | 0.3420 | +0.0911 | [0.0741; 0.1149] | 1.000 | +18/-0/1 |

Stesse conclusioni a 2 e 5 mm/h e nel controllo a moto denso (`off`:
+0.2313 / +0.1454 / +0.1072 / +0.0793). La regola del prodotto traduce la
misura: **per un `valid_time` T, il campo utile e' quello del run emesso a
T-30 (lead <= 30)**, non quello emesso a T-90 (lead 60). In produzione il
nowcast e' ricalcolato a ogni slot SRI (5 min): la timeline e' ancorata
all'ultima osservazione e i lead oltre +30 sono etichettati come
ri-ancorati (aggiornamento dell'ultima osservazione) perche' e' quello che
accadra' a ogni refresh fino a T-30.

## Limiti dichiarati

- La misura e' su 20 ancore (19 informative), 1 archivio (SRI DPC), 1
  giornata per ancora: non e' una climatologia; il bootstrap tiene conto
  della variabilita' fra giornate, non della dipendenza spaziale.
- Nel payload di un singolo run, per un lead > 30 il campo disponibile e'
  quello dell'ancora corrente (`source_slot`, lead effettivo > 30): il campo
  del run a T-30 esiste solo quando l'osservazione a T-30 arriva. Il client
  lo dichiara nell'etichetta (ancora del campo mostrato) e nel tooltip del
  badge (`reset_anchor_at`).
- La reliabilita' per lead pubblicata in `reliability_by_lead` resta quella
  del nowcast deterministico continuo (non modificata da questa release).
- I frame del payload server rimappati sulla timeline N1 (valid_time > L+60)
  hanno ancora server (`source_slot`) diversa dall'ancora della timeline
  (slot N1): l'etichetta «ri-ancorato» mostra l'ancora dell'immagine.
- Il nowcast e' trasporto (nessuna crescita fisica): il reset cambia
  l'ancora, non il modello.
