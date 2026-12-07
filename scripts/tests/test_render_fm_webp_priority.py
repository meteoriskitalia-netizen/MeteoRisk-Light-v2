# -*- coding: utf-8 -*-
"""Test della PRIORITA' della vista iniziale nel renderer.

PERCHE' ESISTE: il renderer e' frame-major. Senza priorita' i sei WebP della
vista iniziale di un frame arrivano dopo TUTTE le variabili di quel frame. Qui
si verifica che:
  1. i WebP delle variabili prioritarie si scrivano PRIMA delle altre su tutti
     i frame disponibili (il primo blocco pubblicato contiene solo quelle);
  2. l'ordine di scrittura non cambi un pixel: hash identici con e senza
     --no-priority-first;
  3. con --priority-publish-seconds 0 non ci sia nessun blocco prioritario
     (comportamento storico dei blocchi);
  4. se tutte le variabili richieste sono prioritarie non si aggiunga un
     blocco in piu' (una sola passata, blocchi storici).

I frame sono .om VERI scritti con OmFileWriter (nessun mock del formato), come
nel test incrementale.
"""
import hashlib
import importlib.util
import json
import os
import sys

import numpy as np
import pytest

pytest.importorskip("PIL")
pytest.importorskip("omfiles")
from omfiles import OmFileWriter  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MODULE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2", "render_fm_webp.py")

DOMAIN = "testdom"
REGION = "italia"
REF_TIME = "2026-01-01T00:00:00Z"
RUN_ID = "20260101T000000Z"
VALID_TIMES = ["2026-01-01T00:00Z", "2026-01-01T01:00Z"]
VARS = ["temperature_2m", "pressure_msl", "cloud_cover"]
PRIORITY = ["temperature_2m", "pressure_msl"]
GRID = {"nx": 9, "ny": 9, "lonMin": 6.5, "latMin": 36.5,
        "dx": 1.3375, "dy": 1.3375}
BBOX = {"lat_min": 36.5, "lon_min": 6.5, "lat_max": 47.2, "lon_max": 18.6}


def _load_module():
    spec = importlib.util.spec_from_file_location("render_fm_webp_priority_test",
                                                  MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load_module()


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
        temp += xx * 0.1
        pres = np.full((GRID["ny"], GRID["nx"]), 1008.0 + i, dtype=np.float32)
        pres += yy * 0.5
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
            "--regions", REGION, "--vars", ",".join(VARS),
            "--priority-vars", ",".join(PRIORITY),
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


def _recorder(tmp_path):
    """Helper che scrive una riga JSON per ogni chiamata di pubblicazione."""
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


def _vars_in(files):
    out = set()
    for path in files:
        parts = path.replace("\\", "/").split("/")
        if len(parts) >= 2:
            out.add(parts[-2])
    return out


def test_primo_blocco_contiene_solo_le_prioritarie(domain_tree, tmp_path):
    out = tmp_path / "out"
    cmd, record = _recorder(tmp_path)
    rc = _run(domain_tree["in_root"], out,
              ["--publish-every", "2", "--publish-first", "2",
               "--priority-publish-seconds", "1", "--publish-command", cmd])
    assert rc == 0
    rows = [json.loads(line) for line in
            record.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows, "nessuna pubblicazione"
    assert _vars_in(rows[0]["files"]) == set(PRIORITY), rows[0]
    # Il primo blocco e' stato emesso DOPO aver reso le prioritarie su TUTTI i
    # frame (2 frame x 2 variabili), prima delle altre.
    assert len(rows[0]["files"]) >= len(VALID_TIMES) * len(PRIORITY)
    rest = set()
    for row in rows[1:]:
        rest |= _vars_in(row["files"])
    assert "cloud_cover" in rest, rows
    assert _vars_in(rows[0]["files"]) & {"cloud_cover"} == set()


def test_stessi_byte_con_e_senza_priorita(domain_tree, tmp_path):
    out_a = tmp_path / "pri"
    out_b = tmp_path / "nopri"
    assert _run(domain_tree["in_root"], out_a) == 0
    assert _run(domain_tree["in_root"], out_b, ["--no-priority-first"]) == 0
    assert _webps(out_a) == _webps(out_b)


def test_priority_publish_disabilitato_usa_i_blocchi_storici(domain_tree, tmp_path):
    out = tmp_path / "out"
    cmd, record = _recorder(tmp_path)
    rc = _run(domain_tree["in_root"], out,
              ["--publish-every", "2", "--publish-first", "1",
               "--priority-publish-seconds", "0", "--publish-command", cmd])
    assert rc == 0
    rows = [json.loads(line) for line in
            record.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows
    # Il primo blocco storico e' a 1 frame: contiene anche cloud_cover.
    assert "cloud_cover" in _vars_in(rows[0]["files"]), rows[0]


def test_tutte_prioritarie_una_sola_passata(domain_tree, tmp_path):
    out = tmp_path / "out"
    cmd, record = _recorder(tmp_path)
    rc = _run(domain_tree["in_root"], out,
              ["--vars", "temperature_2m,pressure_msl",
               "--publish-every", "2", "--publish-first", "1",
               "--priority-publish-seconds", "1", "--publish-command", cmd])
    assert rc == 0
    rows = [json.loads(line) for line in
            record.read_text(encoding="utf-8").splitlines() if line.strip()]
    # Stessi blocchi del ciclo storico: blocco a 1 frame, poi il blocco
    # finale a 2 frame (il passo successivo sarebbe 3, oltre la fine).
    assert [r["frames"] for r in rows] == [1, len(VALID_TIMES)], rows
