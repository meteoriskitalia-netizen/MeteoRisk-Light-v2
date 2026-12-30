#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_points_client.py — asset client COLONNARE derivato da meteorisk-points.json.

Formato: `mri-points-client/1` (variante v4 dello studio work_p2_perf/REPORT.md).
Il file canonico `meteorisk-points.json` NON viene modificato: questo script
produce un asset DERIVATO (`meteorisk-points-client.json`) nella stessa
directory dello staging, consumato dal client (che ricade sul canonico se
assente o con `client_format` non valido).

SCHEMA JSON (deterministico, nessun timestamp di esecuzione)
------------------------------------------------------------
{
  "client_format": "mri-points-client/1",
  "schema_version": 4,
  "status": "live",
  "generated_at": "<uguale al canonico>",
  "source_generated_at": "<copia esplicita di generated_at>",
  "forecast_days": 3,
  "hours": 72,                       // lunghezza serie orarie (calcolata/verificata)
  "days": 3,                         // lunghezza serie daily (calcolata/verificata)
  "timezone": "Europe/Rome",
  "models": ["best_match", "ecmwf_ifs"],
  "day0": "YYYY-MM-DD",
  "hourly_optional": {...},          // copiato dal canonico
  ...                                // ogni altra chiave di testa del canonico
                                     // (es. fallback, data_status), invariata
  "field_catalog": {                 // unione DINAMICA dei campi, ordine primo visto
    "hourly": ["...", ...],          // (nessuna lista hardcodata)
    "daily": ["...", ...]
  },
  "coverage": {                      // calcolata a ogni run, per modello (orari)
    "<model>": {
      "fields_total": 52,
      "fields_full": 51,
      "fields_partial": 0,
      "fields_null": 1,
      "fields_covered": 51,          // fields_full + fields_partial
      "cells_total": 1145664,        // punti * ore * fields_total
      "cells_null": 22032,
      "null_pct": 1.9,               // percentuale arrotondata a 1 decimale
      "missing_fields": ["k_index"], // campi tutti-null/assenti (omessi)
      "partial_fields": [],          // campi con almeno un null e almeno un valore
      "absent_fields": []            // sottoinsieme di missing_fields mai presenti
    },                               // come chiave in nessun punto del modello
    ...
  },
  "points_meta": [{                  // ogni chiave del punto tranne models/summary
    "id": 0, "provinceIdx": 101, "sigla": "VC", "coordIdx": 0,
    "lat": 45.555383, "lon": 8.346284, "elevation": 241
  }, ...],
  "summary": [[...], ...],           // solo se il canonico ha `summary` nei punti
  "models_columnar": {
    "<model>": {
      "daily":  {"<field>": [[valore_giorno_0, ...] per ogni punto, ...]},
      "hourly": {"<field>": [[valore_ora_0, ...] per ogni punto, ...]}
    }
  }
}

SEMANTICA null/missing
----------------------
- Un campo ORARIO con tutte le celle null/assenti per un modello viene OMESSO
  da `models_columnar[model].hourly` ed elencato in `coverage[model].missing_fields`.
- Un campo presente come chiave in nessun punto del modello finisce anche in
  `absent_fields` (assenza di chiave) oltre che in `missing_fields`.
- Un campo presente in alcuni punti e assente in altri resta colonnato: per i
  punti senza chiave la colonna contiene `[None] * hours` e quelle celle contano
  in `cells_null` (diventa `partial_fields`).
- I campi daily restano sempre in colonna (nessuna omissione): il catalogo daily
  e' completo e il round-trip e' esatto.
- Per il client un campo omesso equivale a null; la ricostruzione dei valori
  canonici e' verificata PRIMA di scrivere (`verify_roundtrip`).

GUARDIA / ATOMICITA' / DETERMINISMO
-----------------------------------
- Canonico mancante, JSON non valido o struttura non valida -> NESSUNA
  scrittura, il file esistente non viene toccato. Default NON bloccante:
  exit 0 (con `--strict` exit 2/3 per test e diagnostica).
- Scrittura atomica: file temporaneo nella stessa directory + os.replace.
- Deterministico: stesso canonico -> stessi byte (JSON compatto, UTF-8, ordine
  preservato dal canonico). Idempotente: se il file esiste con gli stessi byte
  non viene riscritto (mtime invariato).

Uso (pipeline, dopo build_meteorisk_dataset.py):
  python scripts/build_points_client.py
  python scripts/build_points_client.py --src data/_staging/meteorisk-points.json \
      --out data/_staging/meteorisk-points-client.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

CLIENT_FORMAT = "mri-points-client/1"

# Chiavi presenti SOLO nel documento client (non nel canonico): escluse dalla
# ricostruzione del canonico.
CLIENT_ONLY_KEYS = frozenset({
    "client_format", "source_generated_at", "hours", "days",
    "field_catalog", "coverage", "points_meta", "summary", "models_columnar",
})

_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = _REPO_ROOT / "data" / "_staging" / "meteorisk-points.json"
DEFAULT_OUT = _REPO_ROOT / "data" / "_staging" / "meteorisk-points-client.json"


class CanonicalError(ValueError):
    """Canonico non valido per la derivazione client."""


def _dump_bytes(doc):
    """Serializzazione canonica dell'asset: compatta, UTF-8, ordine preservato."""
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _models_order(canonical, points):
    """Ordine modelli: lista `models` del canonico + eventuali modelli extra nei punti."""
    models = []
    seen = set()
    declared = canonical.get("models")
    if isinstance(declared, list):
        for m in declared:
            if isinstance(m, str) and m not in seen:
                models.append(m)
                seen.add(m)
    for p in points:
        pm = p.get("models")
        if isinstance(pm, dict):
            for m in pm:
                if isinstance(m, str) and m not in seen:
                    models.append(m)
                    seen.add(m)
    return models


def build_client_document(canonical):
    """Deriva il documento `mri-points-client/1` dal canonico (in memoria).

    Solleva CanonicalError se il canonico manca dei requisiti minimi o ha
    lunghezze serie incoerenti. Non hardcoda ne' modelli ne' campi: tutto e'
    calcolato dai dati del canonico.
    """
    if not isinstance(canonical, dict):
        raise CanonicalError("canonico non e' un oggetto JSON")
    points = canonical.get("points")
    if not isinstance(points, list) or not points:
        raise CanonicalError("canonico senza punti (points vuoto/assente)")
    gen = canonical.get("generated_at")
    if not isinstance(gen, str) or not gen.strip():
        raise CanonicalError("generated_at assente/vuoto")
    for i, p in enumerate(points):
        if not isinstance(p, dict):
            raise CanonicalError("punto %d non e' un oggetto" % i)
        if not isinstance(p.get("models"), dict):
            raise CanonicalError("punto %d senza models" % i)
    models = _models_order(canonical, points)
    if not models:
        raise CanonicalError("nessun modello nei punti")

    # Lunghezze serie: devono essere uniformi in tutto il canonico.
    hours = None
    days = None
    for i, p in enumerate(points):
        for m in models:
            mod = p["models"].get(m)
            if mod is None:
                continue
            if not isinstance(mod, dict):
                raise CanonicalError("punto %d modello %s non e' un oggetto" % (i, m))
            for grp in ("hourly", "daily"):
                block = mod.get(grp)
                if block is None:
                    continue
                if not isinstance(block, dict):
                    raise CanonicalError("punto %d modello %s.%s non e' un oggetto" % (i, m, grp))
                for f, arr in block.items():
                    if not isinstance(arr, list):
                        raise CanonicalError("punto %d %s.%s.%s non e' una lista" % (i, m, grp, f))
                    length = len(arr)
                    if grp == "hourly":
                        if hours is None:
                            hours = length
                        elif hours != length:
                            raise CanonicalError(
                                "lunghezze hourly incoerenti: %d vs %d (punto %d %s.%s)"
                                % (hours, length, i, m, f))
                    else:
                        if days is None:
                            days = length
                        elif days != length:
                            raise CanonicalError(
                                "lunghezze daily incoerenti: %d vs %d (punto %d %s.%s)"
                                % (days, length, i, m, f))
    if not hours or hours <= 0:
        raise CanonicalError("nessuna serie oraria nel canonico")
    if not days or days <= 0:
        raise CanonicalError("nessuna serie daily nel canonico")

    # Catalogo campi: unione dinamica in ordine di primo incontro (modelli ->
    # punti -> chiavi). Nessuna lista hardcodata.
    hourly_fields = []
    daily_fields = []
    hseen = set()
    dseen = set()
    for m in models:
        for p in points:
            mod = p["models"].get(m)
            if not isinstance(mod, dict):
                continue
            hb = mod.get("hourly")
            if isinstance(hb, dict):
                for f in hb:
                    if f not in hseen:
                        hourly_fields.append(f)
                        hseen.add(f)
            db = mod.get("daily")
            if isinstance(db, dict):
                for f in db:
                    if f not in dseen:
                        daily_fields.append(f)
                        dseen.add(f)
    if not hourly_fields:
        raise CanonicalError("nessun campo orario nel canonico")

    # Meta punti (tutte le chiavi tranne models/summary) + summary allineato.
    points_meta = []
    summary_rows = []
    has_summary = False
    for p in points:
        points_meta.append({k: v for k, v in p.items() if k not in ("models", "summary")})
        if "summary" in p:
            has_summary = True
            summary_rows.append(p.get("summary"))
        else:
            summary_rows.append(None)

    n_points = len(points)
    models_columnar = {}
    coverage = {}
    for m in models:
        # daily: sempre colonnato (nessuna omissione).
        daily_cols = {}
        for f in daily_fields:
            col = []
            for p in points:
                mod = p["models"].get(m)
                db = mod.get("daily") if isinstance(mod, dict) else None
                arr = db.get(f) if isinstance(db, dict) else None
                col.append(arr if isinstance(arr, list) else [None] * days)
            daily_cols[f] = col

        # hourly: colonnato con omissione dei campi tutti-null/assenti.
        hourly_cols = {}
        full_fields = []
        partial_fields = []
        missing_fields = []
        absent_fields = []
        cells_null = 0
        for f in hourly_fields:
            col = []
            nulls = 0
            nonnull = 0
            present_any = False
            for p in points:
                mod = p["models"].get(m)
                hb = mod.get("hourly") if isinstance(mod, dict) else None
                arr = hb.get(f) if isinstance(hb, dict) else None
                if isinstance(arr, list):
                    present_any = True
                    n_null = sum(1 for v in arr if v is None)
                    nulls += n_null
                    nonnull += len(arr) - n_null
                    col.append(arr)
                else:
                    col.append([None] * hours)
                    nulls += hours
            cells_null += nulls
            if nonnull == 0:
                missing_fields.append(f)
                if not present_any:
                    absent_fields.append(f)
            else:
                hourly_cols[f] = col
                if nulls == 0:
                    full_fields.append(f)
                else:
                    partial_fields.append(f)
        cells_total = n_points * hours * len(hourly_fields)
        coverage[m] = {
            "fields_total": len(hourly_fields),
            "fields_full": len(full_fields),
            "fields_partial": len(partial_fields),
            "fields_null": len(missing_fields),
            "fields_covered": len(full_fields) + len(partial_fields),
            "cells_total": cells_total,
            "cells_null": cells_null,
            "null_pct": round(100.0 * cells_null / cells_total, 1) if cells_total else 0.0,
            "missing_fields": missing_fields,
            "partial_fields": partial_fields,
            "absent_fields": absent_fields,
        }
        models_columnar[m] = {"daily": daily_cols, "hourly": hourly_cols}

    # Testa: ordine leggibile e deterministico; tutte le altre chiavi del
    # canonico (fallback, data_status, ...) sono copiate invariate.
    doc = {"client_format": CLIENT_FORMAT}
    for k in ("schema_version", "status", "generated_at"):
        if k in canonical:
            doc[k] = canonical[k]
    doc["source_generated_at"] = canonical.get("generated_at")
    if "forecast_days" in canonical:
        doc["forecast_days"] = canonical["forecast_days"]
    doc["hours"] = hours
    doc["days"] = days
    for k in ("timezone",):
        if k in canonical:
            doc[k] = canonical[k]
    doc["models"] = models
    for k in ("day0", "hourly_optional"):
        if k in canonical:
            doc[k] = canonical[k]
    reserved = set(doc.keys()) | CLIENT_ONLY_KEYS | {"points"}
    for k, v in canonical.items():
        if k in reserved:
            continue
        doc[k] = v
    doc["field_catalog"] = {"hourly": hourly_fields, "daily": daily_fields}
    doc["coverage"] = coverage
    doc["points_meta"] = points_meta
    if has_summary:
        doc["summary"] = summary_rows
    doc["models_columnar"] = models_columnar
    return doc


def reconstruct_canonical(doc):
    """Ricostruisce la forma canonica (punti) dal documento client.

    I campi orari omessi in `missing_fields` vengono ripristinati come
    `[None] * hours`, tranne quelli in `absent_fields` (mai presenti come chiave
    nel canonico). Funzione usata dalla verifica di round-trip e dai test.
    """
    if not isinstance(doc, dict) or doc.get("client_format") != CLIENT_FORMAT:
        raise ValueError("client_format non valido")
    canon = {k: v for k, v in doc.items() if k not in CLIENT_ONLY_KEYS}
    hours = int(doc.get("hours") or 0)
    days = int(doc.get("days") or 0)
    cm = doc.get("models_columnar") or {}
    cov = doc.get("coverage") or {}
    models = doc.get("models") or list(cm.keys())
    hcat = (doc.get("field_catalog") or {}).get("hourly") or []
    dcat = (doc.get("field_catalog") or {}).get("daily") or []
    pts = []
    for i, pm in enumerate(doc.get("points_meta") or []):
        p = dict(pm)
        pmodels = {}
        for m in models:
            mcols = cm.get(m) or {}
            dc = mcols.get("daily") or {}
            hc = mcols.get("hourly") or {}
            daily = {}
            for f in dcat:
                cols = dc.get(f)
                daily[f] = cols[i] if isinstance(cols, list) and i < len(cols) else [None] * days
            hourly = {}
            for f in hcat:
                cols = hc.get(f)
                if isinstance(cols, list) and i < len(cols):
                    hourly[f] = cols[i]
            mcov = cov.get(m) or {}
            absent = set(mcov.get("absent_fields") or [])
            for f in mcov.get("missing_fields") or []:
                if f in absent:
                    continue
                if f not in hourly:
                    hourly[f] = [None] * hours
            # Campi presenti in colonna ma non nel catalogo (robustezza).
            for f, cols in hc.items():
                if f not in hourly and isinstance(cols, list) and i < len(cols):
                    hourly[f] = cols[i]
            for f, cols in dc.items():
                if f not in daily and isinstance(cols, list) and i < len(cols):
                    daily[f] = cols[i]
            pmodels[m] = {"daily": daily, "hourly": hourly}
        p["models"] = pmodels
        if "summary" in doc:
            p["summary"] = doc["summary"][i] if i < len(doc["summary"]) else None
        pts.append(p)
    canon["points"] = pts
    return canon


def verify_roundtrip(doc, canonical):
    """Verifica che ogni valore del canonico sia ricostruibile identico.

    Ritorna (ok, dettaglio). Confronta i metadati di testa (esatti), i meta dei
    punti (esatti) e ogni cella daily/hourly per punto/modello/campo; una chiave
    assente equivale a una serie di null (semantica dichiarata del client).
    """
    if not isinstance(canonical, dict):
        return False, "canonico non e' un oggetto"
    try:
        recon = reconstruct_canonical(doc)
    except Exception as exc:  # noqa: BLE001
        return False, "ricostruzione fallita: %s" % exc
    rtop = {k: v for k, v in recon.items() if k != "points"}
    ctop = {k: v for k, v in canonical.items() if k != "points"}
    if rtop != ctop:
        return False, "metadati di testa diversi"
    rpts = recon.get("points") or []
    cpts = canonical.get("points") or []
    if len(rpts) != len(cpts):
        return False, "numero punti diverso (%d vs %d)" % (len(rpts), len(cpts))
    hours = int(doc.get("hours") or 0)
    days = int(doc.get("days") or 0)
    for i, (rp, cp) in enumerate(zip(rpts, cpts)):
        rm = {k: v for k, v in rp.items() if k != "models"}
        cmta = {k: v for k, v in cp.items() if k != "models"}
        if rm != cmta:
            return False, "meta punto %d diverso" % i
        rmods = rp.get("models") or {}
        cmods = cp.get("models") or {}
        for m in set(rmods) | set(cmods):
            rg = rmods.get(m) or {}
            cg = cmods.get(m) or {}
            for grp, default_len in (("daily", days), ("hourly", hours)):
                rvals = rg.get(grp) or {}
                cvals = cg.get(grp) or {}
                for f in set(rvals) | set(cvals):
                    rv = rvals.get(f)
                    cv = cvals.get(f)
                    if rv is None:
                        rv = [None] * default_len
                    if cv is None:
                        cv = [None] * default_len
                    if rv != cv:
                        return False, "valore punto %d %s.%s.%s diverso" % (i, m, grp, f)
    return True, "ok"


def _atomic_write_bytes(path, blob):
    """Scrittura atomica: tmp nella stessa directory + os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp",
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
            fh.flush()
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def run(src=DEFAULT_SRC, out=DEFAULT_OUT, quiet=False):
    """Genera l'asset client. Ritorna (exit_code, info).

    exit_code: 0 = scritto/invariato; 2 = canonico mancante/non valido
    (nessuna scrittura, guardia non bloccante); 3 = round-trip fallito
    (nessuna scrittura). Non solleva per i casi di guardia.
    """
    t0 = time.perf_counter()
    src = Path(src)
    out = Path(out)
    info = {"ok": False, "written": False, "unchanged": False, "reason": None}
    if not src.exists():
        info["reason"] = "canonical_missing"
        if not quiet:
            print("[points-client] canonico assente (%s): nessuna scrittura (non bloccante)." % src)
        return 2, info
    try:
        raw = src.read_bytes()
        canonical = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        info["reason"] = "invalid_json"
        if not quiet:
            print("[points-client] canonico non valido (%s): %s -> nessuna scrittura." % (src, exc))
        return 2, info
    try:
        doc = build_client_document(canonical)
    except CanonicalError as exc:
        info["reason"] = "invalid_canonical: %s" % exc
        if not quiet:
            print("[points-client] canonico non valido: %s -> nessuna scrittura." % exc)
        return 2, info
    ok, detail = verify_roundtrip(doc, canonical)
    if not ok:
        info["reason"] = "roundtrip_failed: %s" % detail
        if not quiet:
            print("[points-client] VERIFICA ROUND-TRIP FALLITA (%s): nessuna scrittura." % detail)
        return 3, info
    blob = _dump_bytes(doc)
    unchanged = False
    if out.exists():
        try:
            unchanged = out.read_bytes() == blob
        except OSError:
            unchanged = False
    if not unchanged:
        _atomic_write_bytes(out, blob)
    sha = hashlib.sha256(blob).hexdigest()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    info.update({
        "ok": True,
        "written": not unchanged,
        "unchanged": unchanged,
        "reason": None,
        "src": str(src),
        "out": str(out),
        "canonical_bytes": len(raw),
        "client_bytes": len(blob),
        "sha256": sha,
        "elapsed_ms": round(elapsed_ms, 1),
        "hours": doc.get("hours"),
        "days": doc.get("days"),
        "coverage": doc.get("coverage"),
        "field_catalog": doc.get("field_catalog"),
        "client": doc,
    })
    if not quiet:
        reduction = 100.0 * (1.0 - len(blob) / len(raw)) if raw else 0.0
        cov_bits = []
        for m, cov in doc["coverage"].items():
            cov_bits.append("%s %d/%d campi (%d null, %.1f%%)" % (
                m, cov["fields_covered"], cov["fields_total"],
                cov["cells_null"], cov["null_pct"]))
        print("[points-client] %s %s · %d B (canonico %d B, %+.1f%%) · "
              "sha256 %s · %s · %.0f ms"
              % ("invariato" if unchanged else "scritto", out, len(blob), len(raw),
                 -reduction, sha[:16], " | ".join(cov_bits), elapsed_ms))
    return 0, info


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Genera l'asset client colonnare meteorisk-points-client.json (mri-points-client/1).")
    parser.add_argument("--src", default=str(DEFAULT_SRC),
                        help="canonico meteorisk-points.json (default: data/_staging/meteorisk-points.json)")
    parser.add_argument("--out", default=str(DEFAULT_OUT),
                        help="asset client di output (default: data/_staging/meteorisk-points-client.json)")
    parser.add_argument("--strict", action="store_true",
                        help="propaga gli exit code di guardia (2/3) invece di uscire sempre 0")
    parser.add_argument("--quiet", action="store_true", help="nessun output su stdout")
    args = parser.parse_args(argv)
    try:
        rc, _ = run(args.src, args.out, quiet=args.quiet)
    except Exception as exc:  # noqa: BLE001
        if not args.quiet:
            print("[points-client] errore interno: %s" % exc)
        rc = 1
    if args.strict:
        return rc
    # In pipeline NON bloccante: qualunque esito lascia proseguire la pipeline.
    return 0


if __name__ == "__main__":
    sys.exit(main())
