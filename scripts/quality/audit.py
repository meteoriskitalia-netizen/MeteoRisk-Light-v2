#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit centralizzato della qualita' dei dataset MeteoRisk (sola lettura).

Produce docs/DATA_SOURCE_STATUS.json con lo stato di TUTTE le sorgenti del
catalogo (scripts/quality/catalog.py). Non modifica nessun dato: legge gli
artefatti pubblicati e applica controlli temporali, fisici, spaziali, di
unita', completezza e fallback.

Uso:
  python -m scripts.quality.audit
  python -m scripts.quality.audit --root . --out docs/DATA_SOURCE_STATUS.json
  python -m scripts.quality.audit --now 2026-12-29T22:40:00Z --satellite-manifest path/manifest.json
  python -m scripts.quality.audit --strict   # exit 2 se INVALID o MISSING

Exit code:
  0  audit eseguito e file scritto (anche con WARN/STALE/INVALID: lo stato e'
     il contenuto del file, non l'esito del processo)
  1  errore d'uso o scrittura
  2  con --strict: almeno una sorgente INVALID o MISSING
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from typing import Any

from . import checks as C
from . import catalog
from . import reliability
from .temporal import parse_timestamp


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="MeteoRisk Data Quality Engine - audit sorgenti (sola lettura)",
    )
    parser.add_argument("--root", default=".", help="radice del repo (default: cwd)")
    parser.add_argument(
        "--out",
        default="docs/DATA_SOURCE_STATUS.json",
        help="file JSON di output (default: docs/DATA_SOURCE_STATUS.json)",
    )
    parser.add_argument(
        "--reliability-out",
        default=None,
        help="file JSON del documento completo di affidabilita' (es. docs/DATA_RELIABILITY_STATUS.json; opzionale)",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="istante di valutazione ISO UTC (default: adesso, troncato al secondo)",
    )
    parser.add_argument(
        "--satellite-manifest",
        default=None,
        help="percorso del manifest.json scaricato dal branch satellite-cache (opzionale)",
    )
    parser.add_argument(
        "--satellite-ref",
        default=None,
        help="commit del branch satellite-cache da cui viene il manifest (metadato)",
    )
    parser.add_argument("--snapshot-commit", default=None, help="commit dello snapshot main valutato")
    parser.add_argument("--snapshot-fetched-at", default=None, help="istante di download dello snapshot main")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 2 se almeno una sorgente e' INVALID o MISSING",
    )
    parser.add_argument("--quiet", action="store_true", help="non stampare la tabella di riepilogo")
    return parser


def _resolve_now(raw: str | None) -> dt.datetime:
    if not raw:
        return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    parsed = parse_timestamp(raw)
    if parsed is None:
        raise SystemExit("--now non interpretabile: %r" % (raw,))
    return parsed


def _write_json(path: str, doc: dict) -> None:
    abs_out = os.path.abspath(path)
    os.makedirs(os.path.dirname(abs_out), exist_ok=True)
    tmp = abs_out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(doc, handle, ensure_ascii=False, indent=1, allow_nan=False)
        handle.write("\n")
    os.replace(tmp, abs_out)


def run_audit(
    root: str,
    *,
    now: dt.datetime,
    out_path: str | None,
    satellite_manifest: str | None = None,
    satellite_ref: str | None = None,
    snapshot_meta: dict[str, Any] | None = None,
    reliability_out_path: str | None = None,
) -> dict:
    """Esegue l'audit, opzionalmente scrive i JSON e ritorna il documento."""
    ctx = catalog.Context(
        root,
        now,
        satellite_manifest=satellite_manifest,
        satellite_ref=satellite_ref,
        snapshot_meta=snapshot_meta or {},
    )
    sources = catalog.evaluate_all(ctx)
    doc = catalog.build_status_document(ctx, sources)
    doc["snapshot"].setdefault("sources", len(catalog.SOURCES))
    # Indicatore di affidabilita' (§5): sezione compatta nello status QC e,
    # opzionalmente, documento completo separato. Stesso codice, stessi dati.
    rel_doc = reliability.build_reliability_document(doc)
    doc["reliability"] = reliability.build_status_section(rel_doc)
    if out_path:
        abs_out = out_path if os.path.isabs(out_path) else os.path.join(os.path.abspath(root), out_path)
        _write_json(abs_out, doc)
    if reliability_out_path:
        abs_rel = (
            reliability_out_path
            if os.path.isabs(reliability_out_path)
            else os.path.join(os.path.abspath(root), reliability_out_path)
        )
        _write_json(abs_rel, rel_doc)
    return doc


def _summary_lines(doc: dict) -> list[str]:
    lines = []
    lines.append(
        "DATA QUALITY AUDIT  %s  sorgenti=%d  check=%d  PASS=%d INFO=%d WARN=%d FAIL=%d N/A=%d"
        % (
            doc["evaluated_at"],
            doc["summary"]["sources_total"],
            doc["summary"]["checks_total"],
            doc["summary"]["checks_by_status"].get("PASS", 0),
            doc["summary"]["checks_by_status"].get("INFO", 0),
            doc["summary"]["checks_by_status"].get("WARN", 0),
            doc["summary"]["checks_by_status"].get("FAIL", 0),
            doc["summary"]["checks_by_status"].get("N/A", 0),
        )
    )
    rel = doc.get("reliability") or {}
    rel_summary = (rel.get("summary") or {}).get("by_level") or {}
    if rel_summary:
        lines.append(
            "  AFFIDABILITA': OTTIMA=%d BUONA=%d LIMITATA=%d INSUFFICIENTE=%d NON_DISPONIBILE=%d"
            % (
                rel_summary.get("OTTIMA", 0),
                rel_summary.get("BUONA", 0),
                rel_summary.get("LIMITATA", 0),
                rel_summary.get("INSUFFICIENTE", 0),
                rel_summary.get("NON DISPONIBILE", 0),
            )
        )
    for src in doc["sources"]:
        cs = src["check_summary"]
        age = src.get("age_min")
        age_txt = "age=%s min" % age if age is not None else "age=n/d"
        lines.append(
            "  %-26s %-13s checks=%d pass=%d warn=%d fail=%d info=%d na=%d  %s  fallback=%s"
            % (
                src["id"],
                src["status"],
                cs["total"],
                cs["PASS"],
                cs["WARN"],
                cs["FAIL"],
                cs["INFO"],
                cs["N/A"],
                age_txt,
                "attivo" if src["fallback"]["active"] else "no",
            )
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = _resolve_now(args.now)
    snapshot: dict[str, Any] = {}
    if args.snapshot_commit:
        snapshot["commit"] = args.snapshot_commit
    if args.snapshot_fetched_at:
        snapshot["fetched_at"] = args.snapshot_fetched_at
    if args.satellite_manifest:
        # Riferimento logico, mai un path locale del runner/disco.
        snapshot["satellite_manifest"] = "satellite-cache:satellite/manifest.json"
    if args.satellite_ref:
        snapshot["satellite_ref"] = args.satellite_ref
    root = os.path.abspath(args.root)
    out_path = args.out
    if out_path and not os.path.isabs(out_path):
        out_path = os.path.join(root, out_path)
    reliability_out_path = args.reliability_out
    if reliability_out_path and not os.path.isabs(reliability_out_path):
        reliability_out_path = os.path.join(root, reliability_out_path)
    try:
        doc = run_audit(
            root,
            now=now,
            out_path=out_path,
            satellite_manifest=args.satellite_manifest,
            satellite_ref=args.satellite_ref,
            snapshot_meta=snapshot,
            reliability_out_path=reliability_out_path,
        )
    except Exception as exc:  # pragma: no cover - errore I/O imprevisto
        print("[quality] errore: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    if not args.quiet:
        for line in _summary_lines(doc):
            print(line)
    if args.strict:
        bad = [s for s in doc["sources"] if s["status"] in (C.SOURCE_INVALID, C.SOURCE_MISSING)]
        if bad:
            print(
                "[quality] --strict: %d sorgenti INVALID/MISSING: %s"
                % (len(bad), ", ".join(s["id"] for s in bad)),
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
