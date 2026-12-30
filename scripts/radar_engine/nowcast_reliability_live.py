#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine - nowcast_reliability_live.py (dicembre 2026)

RIASSUNTO COMPATTO DELLA VERIFICA OPERATIVA DEL NOWCAST.

Perche' esiste
--------------
`data/radar/nowcast_verification.json` (schema 2, `series.rows`) e' la serie
operativa della verifica a posteriori (retention 7 giorni, ~20.000 righe,
~18 MB): per dimensione e' esclusa dall'artefatto Pages (F06). Il client non
puo' leggerla. Questo modulo ne ricava un file di pochi KB,
`data/radar/nowcast_reliability_live.json` (schema
`meteorisk.nowcast_reliability_live/1`), con le sole metriche aggregate e
dichiarate:

  - per lead ufficiale della verifica (15/30/60 min) e per soglia
    (0.5/2.0/5.0 mm/h): POD, FAR, CSI, frequency bias e i conteggi di
    contingenza (hits/misses/false_alarms/correct_negatives) del nowcast e
    della persistenza;
  - il prodotto si ferma a +60 minuti (1.3.2.38): i lead oltre +60 non
    esistono piu' nel payload e non sono riportati. Il CSI del backtest
    (`data/radar/nowcast_reliability.json`) e' CITATO a parte in
    `reliability_backtest`, senza ricalcolarlo (solo 30/60, dentro
    l'orizzonte di prodotto).

NON e' il file `data/radar/nowcast_reliability.json`: quello e' il backtest
statico (schema `meteorisk.nowcast_reliability/1`, 24 casi, 12 giornate,
orizzonti 30..180) incorporato dal motore in `nowcast.json`
(`reliability_by_lead`). I due file convivono e hanno fonti diverse: qui la
serie operativa a 7 giorni, la' il backtest del 2026-11-25.

Definizioni (le stesse del verifier, nessuna formula nuova)
-----------------------------------------------------------
- contingenze pooled sui pixel delle righe `status == "verified"`:
  H = hits, M = misses, FA = false_alarms, CN = correct_negatives;
- POD = H / (H + M)
- FAR = FA / (H + FA)
- CSI = H / (H + M + FA)          (`nowcast_verify._pooled`)
- bias = (H + FA) / (H + M)       (frequency bias, `nowcast_field.bias_by_lead`)
- persistenza = campo SRI dello slot sorgente tenuto fermo (stesse formule);
- variante primaria = `no_orog` (`orographic_enhancement.enabled = false` in
  `config.py`; la variante `orog` resta nella serie per l'A/B e non entra qui);
- soglie 0.5 / 2.0 / 5.0 mm/h (`nowcast_field.VERIFY_THRESHOLDS_MMH`);
- lead ufficiali 15/30/60 min (`nowcast_field.OFFICIAL_LEADS`).

Determinismo
------------
`generated_at` e' copiato dal documento di verifica (avanza solo quando la
serie cambia) e nessun campo dipende dall'ora di esecuzione: due esecuzioni
sullo stesso file producono byte identici, quindi il workflow non crea commit
a vuoto.
"""

import argparse
import json
import os
import sys
import tempfile

# Bootstrap identico a nowcast_verify.py: eseguibile sia come script sia come
# modulo.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar_engine import nowcast_field as nf          # noqa: E402
from radar_engine import nowcast_verify as nv         # noqa: E402

SCHEMA = "meteorisk.nowcast_reliability_live/1"
OUTPUT_NAME = "nowcast_reliability_live.json"
BACKTEST_NAME = "nowcast_reliability.json"
PRIMARY_VARIANT = "no_orog"
# Lead riportati: solo gli ufficiali del verifier (15/30/60), tutti entro
# l'orizzonte di prodotto +60 (1.3.2.38). Nessun lead oltre +60 viene
# inventato ne' riportato.
EXTRA_REPORT_LEADS = ()
BACKTEST_LEADS = (30, 60)

DEFINITIONS = {
    "POD": "H/(H+M)",
    "FAR": "FA/(H+FA)",
    "CSI": "H/(H+M+FA)",
    "bias": "(H+FA)/(H+M) (frequency bias)",
    "H": "hits", "M": "misses", "FA": "false_alarms", "CN": "correct_negatives",
    "pooling": ("contingenze sommate sui pixel di tutte le righe verified "
                "(non media di CSI con denominatori diversi)"),
    "persistence": "campo SRI dello slot sorgente tenuto fermo (stesse formule)",
}

LIMITS = [
    "Serie operativa a retention 7 giorni (finestra mobile): i numeri cambiano "
    "a ogni aggiornamento e non sono una climatologia.",
    "Lead verificati: solo i lead ufficiali 15/30/60 min "
    "(nowcast_field.OFFICIAL_LEADS). Il prodotto si ferma a +60 minuti: i "
    "lead oltre +60 non sono pubblicati ne' riportati; il backtest citato in "
    "reliability_backtest copre 30/60 min.",
    "Contingenza pooled sui pixel del dominio: i pixel non sono indipendenti; "
    "non e' una statistica per evento.",
    "Righe 'not_informative' (osservato con meno di 100 pixel >= 0.5 mm/h) e "
    "'not_verifiable' (osservato mancante o ricalcolo non coerente) sono "
    "escluse dalle metriche e contate in sample.",
    "Persistenza = campo SRI dello slot sorgente tenuto fermo: baseline "
    "dichiarata, non un modello NWP.",
    "Variante primaria no_orog (orographic_enhancement.enabled=false); la "
    "variante orog resta nella serie per l'A/B e non e' inclusa.",
    "Il riassunto schema 1 del file di verifica (49 casi, 2026-11-24) non e' "
    "ricalcolato qui: fonte unica = series.rows.",
]


def _atomic_write(path, text):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    json.loads(text)                  # validazione PRIMA della sostituzione
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".nowcast-rel-live-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load_json(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _lead_int(row):
    try:
        return int(row.get("lead_min"))
    except (TypeError, ValueError):
        return None


def _threshold_key(thr):
    return "%.1f" % float(thr)


def _variant_of(row):
    # stessa convenzione di nowcast_verify.row_key: variant assente = no_orog
    return str(row.get("variant") or PRIMARY_VARIANT)


def _threshold_cell(rows, lead, threshold, variant):
    """Metriche pooled nowcast + persistenza per una cella (lead, soglia)."""
    sel = []
    for r in rows:
        if r.get("status") != "verified":
            continue
        if _variant_of(r) != variant:
            continue
        if _lead_int(r) != int(lead):
            continue
        try:
            thr = float(r.get("threshold_mmh"))
        except (TypeError, ValueError):
            continue
        if abs(thr - float(threshold)) > 1e-6:
            continue
        sel.append(r)

    # Stesse formule del verifier (_pooled: CSI/POD/FAR + bias di frequenza).
    p = nv._pooled(sel)
    nowcast = {
        "pod": p["pod"], "far": p["far"], "csi": p["csi_nowcast"],
        "bias": p["bias"],
        "hits": p["hits"], "misses": p["misses"],
        "false_alarms": p["false_alarms"],
        "correct_negatives": p["correct_negatives"],
    }
    persistence = {
        "pod": p["pod_persistenza"], "far": p["far_persistenza"],
        "csi": p["csi_persistenza"], "bias": p["bias_persistenza"],
        "hits": p["hits_persistenza"], "misses": p["misses_persistenza"],
        "false_alarms": p["false_alarms_persistenza"],
        "correct_negatives": p["correct_negatives_persistenza"],
    }
    csi_n = nowcast["csi"]
    csi_p = persistence["csi"]
    beats = None
    if csi_n is not None and csi_p is not None:
        beats = bool(csi_n > csi_p)
    return {
        "cases": len({str(r.get("source_slot")) for r in sel
                      if r.get("source_slot") is not None}),
        "verified_rows": len(sel),
        "nowcast": nowcast,
        "persistence": persistence,
        "beats_persistence": beats,
        "null_reason": None if sel else "no_verified_rows",
    }


def _horizons(rows, variant):
    official = tuple(int(x) for x in nf.OFFICIAL_LEADS)
    leads = sorted(set(official) | set(int(x) for x in EXTRA_REPORT_LEADS))
    out = {}
    for lead in leads:
        entry = {"lead_min": int(lead), "official": lead in official,
                 "thresholds": {}}
        if lead not in official:
            entry.update({
                "cases": 0,
                "days": 0,
                "thresholds": {},
                "null_reason": "lead_not_in_official_verification_leads",
                "note": ("la verifica operativa misura solo i lead ufficiali "
                         "%s; per +%d vedi reliability_backtest"
                         % (list(official), int(lead))),
            })
            out[str(lead)] = entry
            continue
        lead_rows = [r for r in rows
                     if r.get("status") == "verified"
                     and _variant_of(r) == variant
                     and _lead_int(r) == int(lead)]
        entry["cases"] = len({str(r.get("source_slot")) for r in lead_rows
                              if r.get("source_slot") is not None})
        entry["days"] = len({str(r.get("valid_time"))[:10]
                             for r in lead_rows if r.get("valid_time")})
        for thr in nf.VERIFY_THRESHOLDS_MMH:
            entry["thresholds"][_threshold_key(thr)] = _threshold_cell(
                rows, lead, thr, variant)
        entry["null_reason"] = None if entry["cases"] else "no_verified_rows"
        out[str(lead)] = entry
    return out


def _backtest_block(backtest_doc):
    """Cita il backtest statico (CSI vs persistenza a 30/60/90) senza copiarlo
    per intero e senza ricalcolarlo."""
    if not isinstance(backtest_doc, dict) or not isinstance(
            backtest_doc.get("horizons"), dict):
        return {"by_lead": None, "null_reason": "reliability_backtest_missing"}
    horizons = backtest_doc["horizons"]
    keys = ("lead_min", "cases", "nowcast_csi", "persistence_csi",
            "csi_delta", "nowcast_fss", "persistence_fss", "fss_delta",
            "nowcast_beats_persistence", "low_reliability")
    by = {}
    for lead in BACKTEST_LEADS:
        row = horizons.get(str(lead))
        if isinstance(row, dict):
            by[str(lead)] = {k: row.get(k) for k in keys if k in row}
    return {
        "source": ("data/radar/nowcast_reliability.json "
                   "(meteorisk.nowcast_reliability/1, backtest; incorporato "
                   "in nowcast.json reliability_by_lead)"),
        "measured_on": backtest_doc.get("measured_on"),
        "cases": backtest_doc.get("cases"),
        "days": backtest_doc.get("days"),
        "method": backtest_doc.get("method"),
        "by_lead": by or None,
        "null_reason": None if by else "reliability_backtest_horizons_missing",
    }


def build_summary(doc, backtest_doc=None, variant=PRIMARY_VARIANT):
    """Costruisce il riassunto compatto (funzione pura, deterministica).

    `doc`: contenuto di `nowcast_verification.json` (schema 2; tollerante a
    file mancante/vuoto: campi null con `null_reason`, nessuna eccezione).
    `backtest_doc`: contenuto di `nowcast_reliability.json` (citato).
    """
    doc = doc if isinstance(doc, dict) else {}
    series = doc.get("series") if isinstance(doc.get("series"), dict) else {}
    rows = [r for r in (series.get("rows") or []) if isinstance(r, dict)]
    # Le righe `not_verifiable` non hanno variante (variant None): non vanno
    # attribuite alla variante primaria (solo contate in rows_not_verifiable).
    prim = [r for r in rows
            if r.get("status") != "not_verifiable"
            and _variant_of(r) == variant]
    verified = [r for r in prim if r.get("status") == "verified"]
    slots = sorted({str(r.get("source_slot")) for r in verified
                    if r.get("source_slot") is not None})
    valid_times = sorted(str(r.get("valid_time")) for r in verified
                         if r.get("valid_time"))
    days = sorted({v[:10] for v in valid_times})

    generated_at = doc.get("generated_at") or series.get("generated_at")
    measured_on = days[-1] if days else None

    sample = {
        "cases": len(slots),
        "days": len(days),
        "slots": len(slots),
        "first_valid_time": valid_times[0] if valid_times else None,
        "last_valid_time": valid_times[-1] if valid_times else None,
        "rows": len(rows),
        "rows_primary_variant": len(prim),
        "rows_verified": len(verified),
        "rows_not_informative": sum(
            1 for r in prim if r.get("status") == "not_informative"),
        "rows_not_verifiable": sum(
            1 for r in rows if r.get("status") == "not_verifiable"),
        "retention_days": series.get("retention_days"),
    }

    out = {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "measured_on": measured_on,
        "cases": len(slots),
        "days": len(days),
        "source": ("DPC SRI osservato; serie operativa "
                   "data/radar/nowcast_verification.json (schema 2, "
                   "series.rows)"),
        "method": ("contingenza pooled sui pixel delle righe verificate; "
                   "variante %s; persistenza = SRI dello slot sorgente "
                   "tenuto fermo; stesse definizioni del verifier "
                   "(nowcast_verify._pooled); bias = frequency bias di "
                   "nowcast_field.bias_by_lead" % variant),
        "definitions": dict(DEFINITIONS),
        "thresholds_mmh": [float(t) for t in nf.VERIFY_THRESHOLDS_MMH],
        "leads_official_min": [int(x) for x in nf.OFFICIAL_LEADS],
        "variant": variant,
        "sample": sample,
        "horizons": _horizons(rows, variant),
        "reliability_backtest": _backtest_block(backtest_doc),
        "limits": list(LIMITS),
    }
    if not rows:
        out["null_reason"] = "verification_series_missing"
    return out


def render(summary):
    """JSON compatto, deterministico, senza NaN/Inf, newline finale LF."""
    return json.dumps(summary, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=("Riassunto compatto della verifica operativa del "
                     "nowcast (POD/FAR/CSI/bias per lead e soglia)"))
    ap.add_argument("--verification",
                    default="data/radar/nowcast_verification.json",
                    help="file di verifica (schema 2, series.rows)")
    ap.add_argument("--out", default=None,
                    help="file di output (default: accanto a --verification, "
                         "nome %s)" % OUTPUT_NAME)
    ap.add_argument("--backtest-reliability", default=None,
                    help="backtest statico da citare (default: %s accanto a "
                         "--verification)" % BACKTEST_NAME)
    ap.add_argument("--variant", default=PRIMARY_VARIANT,
                    help="variante primaria nella serie (default %s)"
                         % PRIMARY_VARIANT)
    args = ap.parse_args(argv)

    ver_path = args.verification
    out_dir = os.path.dirname(os.path.abspath(ver_path))
    out_path = args.out or os.path.join(out_dir, OUTPUT_NAME)
    bt_path = args.backtest_reliability or os.path.join(out_dir, BACKTEST_NAME)
    doc = _load_json(ver_path)
    missing_verification = doc is None
    bt = _load_json(bt_path)
    summary = build_summary(doc or {}, bt, variant=args.variant)
    if missing_verification:
        summary["null_reason"] = "verification_file_missing"
        summary["generated_at"] = None
    text = render(summary)
    _atomic_write(out_path, text)
    print("[INFO] %s: %d B, schema %s, generated_at %s, measured_on %s, "
          "casi %d, giorni %d" % (
              out_path, len(text.encode("utf-8")), SCHEMA,
              summary.get("generated_at"), summary.get("measured_on"),
              summary.get("cases") or 0, summary.get("days") or 0))
    for lead in sorted((summary.get("horizons") or {}),
                       key=lambda x: int(x)):
        h = (summary.get("horizons") or {})[lead]
        if h.get("null_reason"):
            print("[INFO] lead +%s: null (%s)" % (lead, h["null_reason"]))
            continue
        for thr in sorted((h.get("thresholds") or {}),
                          key=lambda x: float(x)):
            t = h["thresholds"][thr]
            nc = t.get("nowcast") or {}
            print("[INFO] lead +%s soglia %s mm/h: POD %s FAR %s CSI %s "
                  "bias %s | persistenza CSI %s | casi %s" % (
                      lead, thr, nc.get("pod"), nc.get("far"),
                      nc.get("csi"), nc.get("bias"),
                      (t.get("persistence") or {}).get("csi"),
                      t.get("cases")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
