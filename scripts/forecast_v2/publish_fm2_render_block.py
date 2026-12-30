#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pubblica UN BLOCCO di render WebP (+ manifest + indici) su ``fm2-rendered``.

Perche' esiste
==============
Fino al 2026-12-01 il renderer scriveva i manifest per-variabile SOLO dopo il
ciclo dei frame e il job ``render-merge`` pubblicava i WebP solo alla fine.
Il client costruisce l'elenco dei frame da ``data/fm2-rendered/<regione>/
index.json`` (``runs[].frames_available``) e la sequenza da ``<regione>/
timeline.json``: fino alla fine del render vedeva quindi la run PRECEDENTE,
anche quando i frame erano gia' pronti sul disco del runner.

Questo script e' il punto in cui un blocco di render esce dalla macchina. Il
renderer lo invoca (``--publish-command``) ogni N frame, dopo aver riscritto i
manifest del prefisso reso.

Cosa pubblica, per ogni tentativo
=================================
 1. ``data/fm2-rendered/<regione>/<dominio>/...`` (WebP + ``latest.json`` per
    variabile) presi dal working tree del job: SOLO aggiunte/aggiornamenti, mai
    cancellazioni (la retention resta al merge finale, che possiede l'albero
    completo del branch);
 2. ``data/fm2-rendered/<regione>/index.json``: il documento del branch viene
    riletto e si sostituisce SOLO ``domains[<dominio>]`` con quello ricostruito
    dai manifest locali (``rebuild_index``). Gli altri domini restano intatti:
    il client legge UN indice per regione e perderli sarebbe un lost-update;
 3. ``data/fm2-rendered/<regione>/timeline.json``: stesso principio, si
    sostituisce SOLO ``domains[<dominio>]``; i campi di testa (runs, summary,
    projection) vengono ricalcolati con le stesse formule di
    ``build_timeline_index.build_region``.
 4. ``data/fm2-rendered/color_scales.json`` (copia esatta della palette usata).

Limite DICHIARATO: durante la run in corso il documento del dominio pubblicato
contiene la run corrente (il renderer ha solo quella sul disco del job); le run
precedenti del dominio tornano quando l'index-builder canonico
(``forecast-maps-index.yml``) rigenera gli indici a fine run. Il merge finale
resta la rete di sicurezza: se un blocco fallisce, ripubblica il delta.

Commit ORPHAN + ``push --force-with-lease`` (mai ``--force`` nudo): la storia
del branch dati resta un commit e una scrittura concorrente deve fallire, non
essere sovrascritta in silenzio. Il lease viene ricalcolato a ogni tentativo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import build_timeline_index as T  # noqa: E402
import render_fm_webp as R  # noqa: E402

LOG = "[publish-render]"
MISSING_REF = re.compile(r"couldn't find remote ref|could not find remote ref", re.I)
BASE_REF = "refs/fm2publish/base"


def git(args, cwd, env=None, check=True, input_bytes=None):
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, input=input_bytes,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = (proc.stdout or b"").decode("utf-8", "replace")
    if check and proc.returncode != 0:
        raise RuntimeError("git %s -> %d\n%s" % (" ".join(args), proc.returncode, out))
    return proc.returncode, out


def env_with(index_path):
    env = os.environ.copy()
    if index_path is None:
        env.pop("GIT_INDEX_FILE", None)
    else:
        env["GIT_INDEX_FILE"] = index_path
    env.setdefault("GIT_AUTHOR_NAME", "meteorisk-bot")
    env.setdefault("GIT_AUTHOR_EMAIL", "actions@users.noreply.github.com")
    env.setdefault("GIT_COMMITTER_NAME", env["GIT_AUTHOR_NAME"])
    env.setdefault("GIT_COMMITTER_EMAIL", env["GIT_AUTHOR_EMAIL"])
    return env


def fetch_base(repo, branch):
    """Ritorna ``(parent, base_tree)``. Branch assente = primo commit."""
    rc, out = git(["fetch", "--no-tags", "--depth=1", "origin",
                   "+refs/heads/%s:%s" % (branch, BASE_REF)], repo, check=False)
    if rc == 0:
        parent = git(["rev-parse", BASE_REF], repo)[1].strip()
        tree = git(["rev-parse", BASE_REF + "^{tree}"], repo)[1].strip()
        return parent, tree
    if MISSING_REF.search(out):
        print("%s branch %s assente: primo commit." % (LOG, branch))
        return "", git(["mktree"], repo, input_bytes=b"")[1].strip()
    raise RuntimeError("fetch di %s fallito (non e' un branch assente): %s"
                       % (branch, out.strip()[-400:]))


def show_json(repo, rev, path):
    """Legge un blob JSON del branch (None se assente o illeggibile)."""
    rc, out = git(["show", "%s:%s" % (rev, path)], repo, check=False)
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def local_files(root, rel_dir):
    base = os.path.join(root, rel_dir.replace("/", os.sep))
    found = []
    for dirpath, _dirnames, filenames in os.walk(base):
        for name in filenames:
            full = os.path.join(dirpath, name)
            found.append(os.path.relpath(full, root).replace(os.sep, "/"))
    return sorted(found)


def own_branch_paths(repo, rev, out_rel, region, domain):
    """Path del dominio sul branch, relativi a ``<out>/<regione>/``."""
    prefix = "%s/%s/" % (out_rel, region)
    rc, out = git(["ls-tree", "-r", "--name-only", rev, "--",
                   "%s%s" % (prefix, domain)], repo, check=False)
    if rc != 0:
        return set()
    return {line[len(prefix):] for line in out.splitlines()
            if line.startswith(prefix)}


def existing_predicate(paths):
    def exists(domain, run_id, var, file_name):
        return ("%s/runs/%s/%s/%s" % (domain, run_id, var, file_name)) in paths
    return exists


def rebuild_local_index(in_dir, out_dir, domain, regions, themes):
    """Riscrive index.json del SOLO dominio sui manifest locali; li rilegge."""
    written = R.rebuild_index(in_dir, out_dir, [domain], list(regions), list(themes))
    docs = {}
    for region in regions:
        path = os.path.join(out_dir, region, "index.json")
        if os.path.isfile(path):
            try:
                docs[region] = json.loads(open(path, "r", encoding="utf-8-sig").read())
            except ValueError:
                continue
    print("%s indice locale: %d regioni scritte (%d richieste)"
          % (LOG, len(docs), written))
    return docs


def _region_projection(domains):
    for entry in (domains or {}).values():
        current = entry.get("current_run")
        proj = meta = None
        for run in entry.get("runs") or []:
            if run.get("id") == current:
                proj, meta = run.get("projection"), run.get("projection_meta")
                break
        if not proj:
            proj, meta = entry.get("projection"), entry.get("projection_meta")
        if proj:
            return proj, meta
    return None, None


def merge_index_on_disk(out_dir, region, base_doc, local_doc, domain, themes):
    domains = dict((base_doc or {}).get("domains") or {})
    own = (local_doc or {}).get("domains") or {}
    if domain not in own:
        return False
    entry = dict(own[domain])
    # CONSERVA LE RUN PRECEDENTI: il documento locale viene dallo shard di
    # QUESTA run (una sola run), il base ha le altre run ancora sul branch.
    # Sostituire in blocco la voce del dominio faceva sparire le run
    # precedenti da index.json finche' l'index-builder non riscriveva l'indice
    # (misurato il 2026-12-30: per dwd_icon_d2 la run 21Z parziale 10/49 e le
    # run complete 18Z/15Z sono state per ~5 minuti le UNICHE assenti
    # dall'indice, cioe' il client vedeva solo il parziale). Si uniscono per
    # id (la voce locale, appena resa, vince su quella del base) e si tengono
    # le 3 piu' recenti per reference_time, come fa rebuild_index.
    base_entry = domains.get(domain) or {}
    by_id = {}
    for rec in base_entry.get("runs") or []:
        if isinstance(rec, dict) and rec.get("id"):
            by_id[rec["id"]] = rec
    for rec in entry.get("runs") or []:
        if isinstance(rec, dict) and rec.get("id"):
            by_id[rec["id"]] = rec
    runs = sorted(by_id.values(),
                  key=lambda r: str(r.get("reference_time") or r.get("id") or ""),
                  reverse=True)[:3]
    if runs:
        entry["runs"] = runs
        if runs[0].get("id") != entry.get("current_run"):
            # Una run piu' recente era gia' sul base: la sua voce e' quella
            # corrente, la run locale appena resa resta in runs[].
            newer = runs[0]
            entry["current_run"] = newer.get("id")
            for key in ("variables", "bbox", "bounds", "grid",
                        "reference_time"):
                if key in newer:
                    entry[key] = newer[key]
        dom_proj, dom_proj_meta = R.consensus_projection(runs)
        if dom_proj:
            entry["projection"] = dom_proj
        else:
            entry.pop("projection", None)
        if dom_proj_meta:
            entry["projection_meta"] = dom_proj_meta
        else:
            entry.pop("projection_meta", None)
    domains[domain] = entry
    projection, projection_meta = _region_projection(domains)
    # NO-OP di CONTENUTO: se il documento (a meno di generated_at) e' identico
    # al base, non si riscrive e il commit resta invariato. Senza questo ogni
    # blocco identico produrrebbe un commit solo per il timestamp.
    if (base_doc and base_doc.get("domains") == domains
            and base_doc.get("projection") == projection):
        return False
    region_bbox = R.REGIONS.get(region)
    if region == R.NORTH_REGION and projection == R.POLAR_PROJECTION:
        region_bbox = (R.NORTH_DISC_EDGE_LAT, -180.0, 90.0, 180.0)
    R.write_region_index(out_dir, region, region_bbox, domains, themes,
                         projection=projection, projection_meta=projection_meta)
    return True


def timeline_summary(domains):
    return {
        "domains": len(domains),
        "runs": sum(len(doc.get("runs") or []) for doc in domains.values()),
        "variables": sum(len(doc.get("variables") or {}) for doc in domains.values()),
        "groups": sum(len(doc.get("timeline_groups") or {}) for doc in domains.values()),
        "timeline_frames": sum(group.get("frames") or 0
                               for doc in domains.values()
                               for group in (doc.get("timeline_groups") or {}).values()),
        "variable_frames": sum(entry.get("frames") or 0
                               for doc in domains.values()
                               for entry in (doc.get("variables") or {}).values()),
        "head_trim_dropped": sum((doc.get("head_trim") or {}).get("dropped_frames") or 0
                                 for doc in domains.values()),
    }


def merge_timeline_on_disk(out_dir, region, base_doc, local_doc, domain):
    own = (local_doc or {}).get("domains") or {}
    if domain not in own:
        return False
    if not base_doc:
        document = dict(local_doc)
    else:
        document = json.loads(json.dumps(base_doc))
        domains = dict(document.get("domains") or {})
        domains[domain] = own[domain]
        document["domains"] = domains
        flat = []
        for name, doc in domains.items():
            for record in doc.get("runs") or []:
                item = dict(record)
                item["domain"] = name
                flat.append(item)
        flat.sort(key=lambda r: (r["domain"], r["bucket"]))
        document["runs"] = flat
        # I conteggi "files_checked/files_missing/files_verified" non sono
        # ricostruibili dai documenti dei domini: si conservano quelli del base.
        document["summary"] = dict(document.get("summary") or {},
                                   **timeline_summary(domains))
        projection, projection_meta = T.consensus_projection(list(domains.values()))
        document.pop("projection", None)
        document.pop("projection_meta", None)
        if projection:
            document["projection"] = projection
            if projection_meta:
                document["projection_meta"] = projection_meta
    if base_doc is not None:
        # Confronto a meno di generated_at: un blocco identico e' un NO-OP.
        probe = dict(document)
        probe["generated_at"] = base_doc.get("generated_at")
        if probe == base_doc:
            return False
    document["generated_at"] = T.utcnow_iso()
    path = os.path.join(out_dir, region, "timeline.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    T.write_json(path, document)
    return True


def hash_and_stage(repo, env, paths):
    """Scrive i blob dei path e li mette nell'indice temporaneo (un processo)."""
    if not paths:
        return 0
    payload = ("\n".join(paths) + "\n").encode("utf-8")
    rc, out = git(["hash-object", "-w", "--stdin-paths"], repo,
                  input_bytes=payload, check=False)
    if rc != 0:
        raise RuntimeError("git hash-object fallito: %s" % out.strip()[-500:])
    shas = out.splitlines()
    if len(shas) != len(paths):
        raise RuntimeError("hash-object: %d sha per %d path" % (len(shas), len(paths)))
    info = "".join("100644 %s\t%s\n" % (sha, path)
                   for sha, path in zip(shas, paths)).encode("utf-8")
    git(["update-index", "--index-info"], repo, env=env, input_bytes=info)
    return len(paths)


def read_changed_list(repo, list_path, out_dir, regions, domain):
    """Path (relativi al repo) dei WebP scritti dopo l'ultimo blocco riuscito.

    Il renderer passa il delta in ``FM2_RENDER_BLOCK_FILES``; senza il file
    (renderer vecchio o comando manuale) si torna allo staging completo. Ogni
    path deve stare sotto ``<out>/<regione>/<dominio>/``: la lista non puo'
    allargare lo scope del commit.
    """
    prefixes = tuple("%s/%s/%s/" % (out_dir, region, domain)
                     for region in regions)
    out = []
    seen = set()
    with open(list_path, "r", encoding="utf-8-sig") as fh:
        for line in fh:
            path = line.strip().replace("\\", "/")
            if not path or path in seen:
                continue
            if os.path.isabs(path) or not path.startswith(prefixes):
                raise RuntimeError(
                    "FM2_RENDER_BLOCK_FILES: path fuori scope: %r" % path)
            if not os.path.isfile(os.path.join(repo, path)):
                continue
            seen.add(path)
            out.append(path)
    return out


def publish_once(repo, branch, in_dir, out_dir, domain, regions, themes,
                 message, base_cache):
    parent, base_tree = fetch_base(repo, branch)
    idx = os.path.join(repo, ".git", "fm2-publish-render-%d.index" % os.getpid())
    try:
        if os.path.exists(idx):
            os.remove(idx)
        env = env_with(idx)
        git(["read-tree", base_tree], repo, env=env)

        shard_root = os.path.join(repo, out_dir)
        # L'indice locale si costruisce in una radice TEMPORANEA con un link
        # alla directory del dominio: scriverlo nello shard sovrascriverebbe
        # `index.json` con la sola voce del dominio, e un blocco NO-OP
        # pubblicherebbe comunque quel file (perdita degli altri domini).
        tmp_root = tempfile.mkdtemp(prefix="fm2idx_")
        try:
            for _region in regions:
                src_dir = os.path.join(shard_root, _region, domain)
                if not os.path.isdir(src_dir):
                    continue
                os.makedirs(os.path.join(tmp_root, _region), exist_ok=True)
                dst_dir = os.path.join(tmp_root, _region, domain)
                try:
                    os.symlink(src_dir, dst_dir, target_is_directory=True)
                except (OSError, NotImplementedError):
                    shutil.copytree(src_dir, dst_dir)
            local_index = rebuild_local_index(in_dir, tmp_root, domain, regions, themes)
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)
        for region in regions:
            base_index = show_json(repo, BASE_REF,
                                   "%s/%s/index.json" % (out_dir, region))
            if not merge_index_on_disk(shard_root, region, base_index,
                                       local_index.get(region), domain, themes):
                print("%s %s/%s: indice non modificato (voce locale assente o contenuto identico)"
                      % (LOG, region, domain))
            paths = own_branch_paths(repo, BASE_REF, out_dir, region, domain)
            # I file del blocco corrente NON sono ancora sul branch: senza
            # questa unione il predicato di esistenza direbbe "frame assente"
            # per OGNI frame del primo blocco e la timeline uscirebbe vuota
            # (`merge_domain` -> None). Il path e' relativo a <out>/<regione>/.
            prefix = "%s/%s/" % (out_dir, region)
            for full_path in local_files(repo, "%s/%s/%s" % (out_dir, region, domain)):
                if full_path.startswith(prefix):
                    paths.add(full_path[len(prefix):])
            exists = existing_predicate(paths)
            local_doc = T.build_region(shard_root, region,
                                       max_runs=3, exists=exists)
            base_doc = show_json(repo, BASE_REF,
                                 "%s/%s/timeline.json" % (out_dir, region))
            if local_doc is None:
                print("%s %s/%s: nessun manifest locale (timeline non toccata)"
                      % (LOG, region, domain))
                continue
            merge_timeline_on_disk(shard_root, region,
                                   base_doc, local_doc, domain)

        R.copy_color_scales(shard_root)

        changed_list = (os.environ.get("FM2_RENDER_BLOCK_FILES") or "").strip()
        paths = []
        if changed_list and os.path.isfile(changed_list):
            # DELTA: i WebP gia' nel tree di base non si ri-hashano. Il tree
            # finale e' identico allo staging completo (base_tree + delta).
            delta = read_changed_list(repo, changed_list, out_dir, regions, domain)
            paths.extend(delta)
            print("%s delta: %d WebP nuovi/riscritti da list=%s"
                  % (LOG, len(delta), os.path.basename(changed_list)))
        else:
            # Fallback storico: nessuna lista (comando manuale o renderer
            # vecchio). Staging completo dello shard.
            for region in regions:
                paths.extend(local_files(repo, "%s/%s/%s"
                                         % (out_dir, region, domain)))
            print("%s delta: nessuna lista, staging completo dello shard" % LOG)
        # I manifest per-variabile cambiano a OGNI blocco: sono ~35x3 file
        # piccoli e vanno staggiati sempre (il client li legge per i frame).
        for region in regions:
            base = os.path.join(repo, out_dir, region, domain)
            for dirpath, _dirnames, filenames in os.walk(base):
                for name in filenames:
                    if name == "latest.json":
                        full = os.path.join(dirpath, name)
                        paths.append(os.path.relpath(full, repo)
                                     .replace(os.sep, "/"))
            for name in ("index.json", "timeline.json"):
                full = os.path.join(repo, out_dir, region, name)
                if os.path.isfile(full):
                    paths.append("%s/%s/%s" % (out_dir, region, name))
        full = os.path.join(repo, out_dir, "color_scales.json")
        if os.path.isfile(full):
            paths.append("%s/color_scales.json" % out_dir)
        staged = hash_and_stage(repo, env, sorted(set(paths)))
        tree = git(["write-tree", "--missing-ok"], repo, env=env)[1].strip()
    finally:
        if os.path.exists(idx):
            os.remove(idx)

    if tree == base_tree:
        print("%s nessuna modifica (tree %s invariato): NO-OP" % (LOG, tree[:12]))
        return 0, parent

    # GUARDIA DI SCOPE: solo il dominio del fornitore + i 3 file di indice.
    _, changed = git(["diff-tree", "-r", "--no-commit-id", "--name-only",
                      base_tree, tree], repo)
    allowed = []
    for region in regions:
        allowed.append("%s/%s/%s/" % (out_dir, region, domain))
        allowed.append("%s/%s/index.json" % (out_dir, region))
        allowed.append("%s/%s/timeline.json" % (out_dir, region))
    allowed.append("%s/color_scales.json" % out_dir)
    bad = [line for line in changed.splitlines()
           if line and not any(line == a or line.startswith(a) for a in allowed)]
    if bad:
        raise RuntimeError("GUARDIA DI SCOPE VIOLATA: path fuori allowlist: %s"
                           % bad[:5])

    commit = git(["commit-tree", tree, "-m", message], repo)[1].strip()
    ref = "refs/heads/%s" % branch
    lease = "%s:%s" % (ref, parent) if parent else "%s:" % ref
    rc, out = git(["push", "--force-with-lease=%s" % lease, "origin",
                   "%s:%s" % (commit, ref)], repo, check=False)
    if rc != 0:
        print("%s push rifiutato (lease %s): %s"
              % (LOG, parent[:12] or "<assente>", out.strip()[-300:]))
        return 1, parent
    print("%s push %s riuscito: %s (%d path, %d file nello shard)"
          % (LOG, branch, commit[:12], len(changed.splitlines()), staged))
    return 0, parent


def _github_get_json(url, token, timeout=15):
    req = urllib.request.Request(url)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "meteorisk-publish-render")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def index_builder_busy(repo_slug, token):
    """True se l'index-builder e' in corso o in coda (DEBOUNCE del dispatch).

    Il publisher ha GIA' scritto `index.json`/`timeline.json` nel commit dei WebP.
    Un secondo dispatch mentre l'index-builder gira finirebbe in coda e verrebbe
    CANCELLATO dal dispatch successivo (GitHub tiene UN solo pending per
    concurrency group): misurato il 2026-12-05, 27/100 run CANCELLED. Il run in
    corso o in coda legge comunque il branch aggiornato, quindi saltare il
    dispatch non perde nulla. Fail-open: qualunque errore API -> False (si
    dispatcha come prima, mai un blocco per un controllo accessorio).
    """
    url = ("https://api.github.com/repos/%s/actions/workflows/"
           "forecast-maps-index.yml/runs?per_page=10" % repo_slug)
    try:
        data = _github_get_json(url, token)
    except Exception as exc:  # noqa: BLE001 - il publisher non deve morire
        print("%s debounce: controllo index-builder non disponibile (%s): dispatch."
              % (LOG, exc))
        return False
    for run in data.get("workflow_runs") or []:
        if run.get("status") not in (None, "completed"):
            print("%s debounce: index-builder gia' %s (run %s): dispatch saltato."
                  % (LOG, run.get("status"), run.get("id")))
            return True
    return False


def dispatch_index(repo_slug):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token or not repo_slug:
        print("%s dispatch indice saltato (token/repo assenti)" % LOG)
        return
    if index_builder_busy(repo_slug, token):
        return
    body = json.dumps({"event_type": "forecast-maps-published"}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/dispatches" % repo_slug,
        data=body, method="POST")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "meteorisk-publish-render")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print("%s dispatch indice OK (HTTP %s)" % (LOG, resp.status))
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        print("%s dispatch indice fallito (non fatale): %s" % (LOG, exc))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pubblica un blocco di render WebP su fm2-rendered.")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--branch", default="fm2-rendered")
    ap.add_argument("--in", dest="in_dir", default="data/fm2")
    ap.add_argument("--out", dest="out_dir", default="data/fm2-rendered")
    ap.add_argument("--domains", required=True)
    ap.add_argument("--regions", default="italia,europa,north,domain")
    ap.add_argument("--themes", default="light")
    ap.add_argument("--message", default="chore(fm2): aggiornamento WebP (blocco)")
    ap.add_argument("--max-attempts", type=int, default=6)
    args = ap.parse_args(argv)

    repo = os.path.abspath(args.repo)
    in_dir = args.in_dir.replace("\\", "/").strip("/")
    out_dir = args.out_dir.replace("\\", "/").strip("/")
    domains = [d.strip() for d in args.domains.split(",") if d.strip()]
    regions = [r.strip() for r in args.regions.split(",") if r.strip()]
    themes = [t.strip() for t in args.themes.split(",") if t.strip()] or ["light"]
    if len(domains) != 1:
        raise SystemExit("--domains deve contenere UN dominio (ricevuto %r)" % domains)

    os.environ.setdefault("GIT_AUTHOR_NAME", "meteorisk-bot")
    os.environ.setdefault("GIT_AUTHOR_EMAIL", "actions@users.noreply.github.com")
    os.environ.setdefault("GIT_COMMITTER_NAME", os.environ["GIT_AUTHOR_NAME"])
    os.environ.setdefault("GIT_COMMITTER_EMAIL", os.environ["GIT_AUTHOR_EMAIL"])

    block = os.environ.get("FM2_RENDER_BLOCK_INDEX") or None
    frames = os.environ.get("FM2_RENDER_BLOCK_FRAMES") or "?"
    last = os.environ.get("FM2_RENDER_BLOCK_LAST") == "1"
    message = args.message
    if block:
        message = "%s [blocco %s, %s frame%s]" % (
            message.rstrip(), block, frames, ", finale" if last else "")

    repo_slug = os.environ.get("GITHUB_REPOSITORY", "")
    for attempt in range(1, max(1, args.max_attempts) + 1):
        try:
            rc, _parent = publish_once(repo, args.branch, in_dir, out_dir,
                                       domains[0], regions, themes, message, {})
        except Exception as exc:  # noqa: BLE001 - il renderer non deve morire
            print("%s [ERROR] %s" % (LOG, exc))
            return 1
        if rc == 0:
            if last:
                dispatch_index(repo_slug)
            return 0
        time.sleep(min(8.0, 1.5 * attempt))
    print("%s [ERROR] pubblicazione non riuscita dopo %d tentativi: il merge "
          "finale del workflow ripubblica il delta." % (LOG, args.max_attempts))
    return 1


if __name__ == "__main__":
    sys.exit(main())
