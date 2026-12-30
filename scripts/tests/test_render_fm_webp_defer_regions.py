# -*- coding: utf-8 -*-
"""Test di ``--defer-regions`` (es. north) nel renderer FM2.

PERCHE' ESISTE: `north` e' il disco polare (~61% dei byte WebP di un run
globale), mentre il client apre i modelli globali su `europa` (e i regionali su
`italia`). Con `--defer-regions north` le regioni non rinviate si rendono e si
PUBBLICANO prima, e solo dopo tutte le altre si rende `north`.

Si verifica che:
  1. i blocchi pubblicati PRIMA del primo file `north` contengono solo le
     altre regioni (italia/europa), e tutti i file di quelle regioni sono resi
     prima che compaia il primo file `north`;
  2. il risultato e' BYTE-IDENTICO (WebP e manifest, a meno di generated_at)
     con e senza `--defer-regions north`;
  3. in modalita' incrementale, con le altre regioni gia' pubblicate e solo
     `north` mancante, si rendono SOLO le celle di `north` (stessi byte);
  4. con `--defer-regions` che non lascia regioni attive (es. una sola regione
     rinviata) si torna all'ordine storico senza errore.

I frame sono .om VERI scritti con OmFileWriter (nessun mock del formato).
"""
import hashlib
import importlib.util
import json
import os
import shutil
import sys

import numpy as np
import pytest

pytest.importorskip("PIL")
pytest.importorskip("omfiles")
from omfiles import OmFileWriter  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MODULE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2", "render_fm_webp.py")

DOMAIN = "testglobal"
REF_TIME = "2026-01-01T00:00:00Z"
RUN_ID = "20260101T000000Z"
VALID_TIMES = ["2026-01-01T00:00Z", "2026-01-01T01:00Z"]
VARS = ["temperature_2m", "pressure_msl", "cloud_cover"]
PRIORITY = ["temperature_2m", "pressure_msl"]
REGIONS = ["italia", "europa", "north"]
# Griglia "globale" (lon span 360 > 300 => _is_global_bbox True): il crop
# `domain` viene saltato dal renderer, restano italia/europa/north.
GRID = {"nx": 49, "ny": 49, "lonMin": -180.0, "latMin": 20.0,
        "dx": 7.5, "dy": 1.4583333333333333}
BBOX = {"lat_min": 20.0, "lon_min": -180.0, "lat_max": 90.0, "lon_max": 180.0}


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "render_fm_webp_defer_test", MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load_module()
assert R._is_global_bbox(BBOX)


def _write_om(path, fields, valid_time):
    import datetime as _dt

    def epoch(iso):
        return int(_dt.datetime.fromisoformat(
            str(iso).replace("Z", "+00:00")).timestamp())

    w = OmFileWriter.at_path(str(path))
    children = []
    for name, arr in fields.items():
        arr = np.ascontiguousarray(np.asarray(arr, dtype=np.float32))
        children.append(w.write_array(
            arr, chunks=[min(32, arr.shape[0]), min(32, arr.shape[1])],
            scale_factor=10.0, add_offset=0.0,
            compression="pfor_delta_2d_int16", name=name))
    children.append(w.write_scalar("GEOGCRS[test]", name="crs_wkt"))
    children.append(w.write_scalar("latitude longitude", name="coordinates"))
    children.append(w.write_scalar(epoch(valid_time), name="valid_time"))
    children.append(w.write_scalar(epoch(REF_TIME),
                                   name="forecast_reference_time"))
    w.close(w.write_group(name="", children=children))


@pytest.fixture()
def domain_tree(tmp_path):
    in_root = tmp_path / "in"
    ddir = in_root / DOMAIN
    ddir.mkdir(parents=True)
    yy, xx = np.mgrid[0:GRID["ny"], 0:GRID["nx"]]
    frames = []
    for i, vt in enumerate(VALID_TIMES):
        temp = np.full((GRID["ny"], GRID["nx"]), -8.0 + i, dtype=np.float32)
        temp += xx * 0.05
        pres = np.full((GRID["ny"], GRID["nx"]), 1008.0 + i, dtype=np.float32)
        pres += yy * 0.1
        cloud = np.full((GRID["ny"], GRID["nx"]), 40.0 + i, dtype=np.float32)
        name = R.valid_time_to_filename(vt) + ".om"
        _write_om(ddir / name, {"temperature_2m": temp, "pressure_msl": pres,
                                "cloud_cover": cloud}, vt)
        frames.append({"file": name, "valid_time": vt,
                       "bytes": os.path.getsize(ddir / name)})
    manifest = {
        "domain": DOMAIN,
        "reference_time": REF_TIME,
        "valid_times": list(VALID_TIMES),
        "frames": frames,
        "grid": dict(GRID),
        "bbox": dict(BBOX),
        "var_order": list(VARS),
    }
    (ddir / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {"in_root": str(in_root), "domain_dir": str(ddir)}


def _run(in_root, out_dir, extra=()):
    argv = ["--in", str(in_root), "--out", str(out_dir), "--domains", DOMAIN,
            "--regions", ",".join(REGIONS), "--vars", ",".join(VARS),
            "--priority-vars", ",".join(PRIORITY),
            "--north-projection", "disc", "--north-disc-size", "64",
            "--upsample", "1", "--workers", "1", "--method", "4",
            "--quality", "80"] + list(extra)
    return R.main(argv)


def _webps(out_dir):
    res = {}
    for root, _dirs, files in os.walk(str(out_dir)):
        for name in files:
            if not name.lower().endswith(".webp"):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, str(out_dir)).replace("\\", "/")
            with open(path, "rb") as fh:
                res[rel] = hashlib.sha256(fh.read()).hexdigest()
    return res


def _manifests_no_ts(out_dir):
    res = {}
    for root, _dirs, files in os.walk(str(out_dir)):
        for name in files:
            if name != "latest.json":
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, str(out_dir)).replace("\\", "/")
            with open(path, "r", encoding="utf-8") as fh:
                obj = json.load(fh)
            obj.pop("generated_at", None)
            res[rel] = obj
    return res


def _recorder(tmp_path):
    helper = tmp_path / "record.py"
    record = tmp_path / "blocks.jsonl"
    helper.write_text(
        "import json, os, sys\n"
        "files = []\n"
        "p = os.environ.get('FM2_RENDER_BLOCK_FILES') or ''\n"
        "if p and os.path.isfile(p):\n"
        "    files = [l.strip() for l in open(p, encoding='utf-8-sig') if l.strip()]\n"
        "with open(sys.argv[1], 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps({'block': int(os.environ['FM2_RENDER_BLOCK_INDEX']),\n"
        "                         'frames': int(os.environ['FM2_RENDER_BLOCK_FRAMES']),\n"
        "                         'files': files}) + '\\n')\n",
        encoding="utf-8")
    cmd = '"%s" "%s" "%s"' % (sys.executable, helper, record)
    return cmd, record


def _region_of(path):
    parts = path.replace("\\", "/").split("/")
    for r in REGIONS:
        if r in parts:
            return r
    return None


def _write_list(path, rels, prefix="data/fm2-rendered"):
    with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
        for rel in sorted(rels):
            fh.write("%s/%s\n" % (prefix, rel))
    return str(path)


def test_defer_north_pubblica_prima_le_altre_regioni(domain_tree, tmp_path):
    out = tmp_path / "out"
    cmd, record = _recorder(tmp_path)
    rc = _run(domain_tree["in_root"], out,
              ["--defer-regions", "north", "--publish-every", "1",
               "--publish-first", "1", "--priority-publish-seconds", "0",
               "--publish-command", cmd])
    assert rc == 0
    rows = [json.loads(line) for line in
            record.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows, "nessuna pubblicazione"
    webp_rows = []
    for row in rows:
        regs = [_region_of(f) for f in row["files"]
                if f.lower().endswith(".webp")]
        webp_rows.append((row["block"], regs))
    # Tutte e 3 le regioni sono state pubblicate.
    all_regs = {r for _b, regs in webp_rows for r in regs}
    assert all_regs == set(REGIONS), all_regs
    # Il primo file north compare DOPO che tutti i file di italia/europa sono
    # gia' stati pubblicati.
    first_north = min(b for b, regs in webp_rows if "north" in regs)
    before = [r for b, regs in webp_rows if b < first_north for r in regs]
    assert before and set(before) <= {"italia", "europa"}, before
    after_only_north = [r for b, regs in webp_rows if b >= first_north
                        for r in regs]
    # Nessun file attivo viene pubblicato DOPO il primo blocco con north.
    assert not (set(after_only_north) & {"italia", "europa"}), after_only_north
    # E prima di north ci sono TUTTI i file WebP di italia+europa.
    full = _webps(out)
    active_total = sum(1 for k in full
                       if k.split("/")[0] in ("italia", "europa"))
    assert len(before) == active_total, (len(before), active_total)


def test_defer_north_byte_identico(domain_tree, tmp_path):
    out_a = tmp_path / "nof"
    out_b = tmp_path / "def"
    assert _run(domain_tree["in_root"], out_a) == 0
    assert _run(domain_tree["in_root"], out_b,
                ["--defer-regions", "north"]) == 0
    assert _webps(out_a) == _webps(out_b)
    assert _manifests_no_ts(out_a) == _manifests_no_ts(out_b)


def test_defer_north_incrementale_rende_solo_le_celle_rinviate(
        domain_tree, tmp_path, monkeypatch, capsys):
    out_full = tmp_path / "full"
    assert _run(domain_tree["in_root"], out_full) == 0
    full = _webps(out_full)
    # Shard con le sole regioni attive pubblicate (north assente).
    out = tmp_path / "shard"
    shutil.copytree(str(out_full), str(out))
    shutil.rmtree(str(out / "north"))
    published = {k for k in full if not k.startswith("north/")}
    lst = _write_list(tmp_path / "pub.txt", published)

    calls = []
    real_save = R.save_webp

    def counting_save(rgba, path, *args, **kwargs):
        calls.append(path)
        return real_save(rgba, path, *args, **kwargs)

    monkeypatch.setattr(R, "save_webp", counting_save)
    capsys.readouterr()
    rc = _run(domain_tree["in_root"], out,
              ["--existing-list", lst,
               "--existing-palette-sha", R.palette_sha256(),
               "--defer-regions", "north"])
    assert rc == 0
    out_txt = capsys.readouterr().out
    assert "[defer] regioni dopo le altre: north" in out_txt, out_txt[-1200:]
    north_total = sum(1 for k in full if k.startswith("north/"))
    assert len(calls) == north_total, (len(calls), north_total)
    assert all("/north/" in c.replace("\\", "/") for c in calls), calls
    assert _webps(out) == full


def test_defer_senza_regioni_attive_torna_ordine_storico(domain_tree, tmp_path):
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    assert _run(domain_tree["in_root"], out_a) == 0
    # Una sola regione (= 100% rinviata): nessuna fase rinviata separata.
    argv_b = ["--in", str(domain_tree["in_root"]), "--out", str(out_b),
              "--domains", DOMAIN, "--regions", "north",
              "--vars", ",".join(VARS), "--north-projection", "disc",
              "--north-disc-size", "64", "--upsample", "1", "--workers", "1",
              "--method", "4", "--quality", "80", "--defer-regions", "north"]
    assert R.main(argv_b) == 0
    only_north = {k: v for k, v in _webps(out_a).items()
                  if k.startswith("north/")}
    assert _webps(out_b) == only_north
