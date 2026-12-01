#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pubblica UN BLOCCO di frame `.om` sul branch dati del fornitore.

Perche' esiste
==============
Fino al 2026-12-01 il commit dei `.om` avveniva in UN SOLO colpo alla fine del
job `engine`, DOPO `wait "$RENDER_PID"`. Il motore finiva i frame molto prima
del renderer: nel run ECMWF 46602390203 (2026-12-01) il motore ha scritto
l'ottantatreesimo frame alle 08:04:42Z, il renderer ha finito alle 08:20:09Z e
il push e' avvenuto alle 08:21:58Z -> i frame erano pronti 17 minuti prima di
essere online. Con una run GFS da 209 frame il ritardo e' molto piu' grande.

Questo script e' l'unico punto in cui un blocco lascia la macchina. Il motore
lo invoca (`--publish-command`) a ogni blocco di N frame e alla fine, dopo aver
scritto `latest.json`/`state.json` con il PREFISSO corrente (`expected_frames`
= orizzonte del modello, `complete: false` fino all'ultimo blocco).

Cosa fa, per ogni tentativo
===========================
 1. `git fetch --depth=1 origin <branch>` (branch assente = primo commit);
 2. indice TEMPORANEO (`GIT_INDEX_FILE`) seedato con il tree del branch, poi
    `git add -A -- <path>`: il working tree del job e' autorevole per il solo
    path del dominio (gli altri path restano identici al branch);
 3. GUARDIA DI SCOPE: il diff base->tree non deve contenere path fuori da
    `<path>/`;
 4. tree invariato => niente commit ("NO-OP"), exit 0;
 5. `git commit-tree` ORPHAN (nessun parent: la storia del branch dati resta
    profonda UN commit) + `git push --force-with-lease=<branch>:<parent>`.
    Mai `--force` nudo: una sovrascrittura concorrente deve FALLIRE, non
    cancellare in silenzio. Il lease viene ricalcolato a ogni tentativo: due
    leg della stessa matrix (es. ncep_gfs025 e ncep_gfs013) scrivono path
    DISGIUNTI sullo stesso branch e il perdente riprova sulla tip fresca.

Il fallimento NON e' fatale per il motore: il blocco successivo (o il passo
`Commit cache aggiornata` del workflow, che resta come rete di sicurezza)
ripubblica il prefisso completo.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

LOG = "[publish]"
MISSING_REF = re.compile(r"couldn't find remote ref|could not find remote ref", re.I)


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
    # Identita' ESPLICITA: `git commit-tree` la richiede e nel job `engine` il
    # `git config user.*` del passo "Commit cache aggiornata" arriva DOPO.
    env.setdefault("GIT_AUTHOR_NAME", "meteorisk-bot")
    env.setdefault("GIT_AUTHOR_EMAIL", "actions@users.noreply.github.com")
    env.setdefault("GIT_COMMITTER_NAME", env["GIT_AUTHOR_NAME"])
    env.setdefault("GIT_COMMITTER_EMAIL", env["GIT_AUTHOR_EMAIL"])
    return env


def block_message(base, block, frames, last):
    parts = [base.rstrip()]
    if block is not None:
        parts.append("[blocco %s, %s frame%s]"
                     % (block, frames, ", finale" if last else ""))
    return " ".join(p for p in parts if p)


def publish_once(repo, branch, path, message):
    """Un tentativo completo. Ritorna 0 (pubblicato o NO-OP) o 1 (rifiutato)."""
    # (1) base = tip del branch. Branch assente != errore di rete: solo il
    #     primo e' un caso legittimo (primo commit), il secondo va ABORTITO:
    #     un fetch fallito creerebbe un albero radice con il solo dominio.
    rc, out = git(["fetch", "--no-tags", "--depth=1", "origin", branch],
                  repo, check=False)
    if rc == 0:
        parent = git(["rev-parse", "FETCH_HEAD"], repo)[1].strip()
        base_tree = git(["rev-parse", "FETCH_HEAD^{tree}"], repo)[1].strip()
    elif MISSING_REF.search(out):
        print("%s branch %s assente: primo commit." % (LOG, branch))
        parent = ""
        base_tree = git(["mktree"], repo, input_bytes=b"")[1].strip()
    else:
        raise RuntimeError("fetch di %s fallito (non e' un branch assente): %s"
                           % (branch, out.strip()[-400:]))

    idx = os.path.join(repo, ".git", "fm2-publish-%d.index" % os.getpid())
    try:
        if os.path.exists(idx):
            os.remove(idx)
        env = env_with(idx)
        git(["read-tree", base_tree], repo, env=env)
        rc, out = git(["add", "-A", "--", path], repo, env=env, check=False)
        if rc != 0:
            raise RuntimeError("git add fallito: %s" % out.strip()[-500:])
        tree = git(["write-tree", "--missing-ok"], repo, env=env)[1].strip()
    finally:
        if os.path.exists(idx):
            os.remove(idx)

    if tree == base_tree:
        print("%s nessuna modifica per %s (tree %s invariato): NO-OP"
              % (LOG, path, tree[:12]))
        return 0

    # (3) GUARDIA DI SCOPE: il commit deve toccare SOLO il path del dominio.
    _, changed = git(["diff-tree", "-r", "--no-commit-id", "--name-only",
                      base_tree, tree], repo)
    prefix = path + "/"
    lines = [ln for ln in changed.splitlines() if ln]
    bad = [ln for ln in lines if not ln.startswith(prefix)]
    if bad:
        raise RuntimeError("GUARDIA DI SCOPE VIOLATA: path fuori da %s: %s"
                           % (prefix, bad[:5]))

    # (4) commit ORPHAN + push con lease sul tip letto in (1).
    commit = git(["commit-tree", tree, "-m", message], repo)[1].strip()
    ref = "refs/heads/%s" % branch
    lease = "%s:%s" % (ref, parent) if parent else "%s:" % ref
    rc, out = git(["push", "--force-with-lease=%s" % lease, "origin",
                   "%s:%s" % (commit, ref)], repo, check=False)
    if rc != 0:
        print("%s push rifiutato (lease %s): %s"
              % (LOG, parent[:12] or "<assente>", out.strip()[-300:]))
        return 1
    print("%s push %s riuscito: %s (%d path toccati)"
          % (LOG, branch, commit[:12], len(lines)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pubblica un blocco .om sul branch dati.")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--branch", required=True)
    ap.add_argument("--path", required=True)
    ap.add_argument("--message", default="chore(fm2): aggiornamento cache dominio")
    ap.add_argument("--max-attempts", type=int, default=8)
    args = ap.parse_args(argv)

    repo = os.path.abspath(args.repo)
    path = args.path.replace("\\", "/").rstrip("/")
    # Identita' ESPLICITA: `git commit-tree` la richiede e nel job `engine` il
    # `git config user.*` del passo "Commit cache aggiornata" arriva DOPO.
    os.environ.setdefault("GIT_AUTHOR_NAME", "meteorisk-bot")
    os.environ.setdefault("GIT_AUTHOR_EMAIL", "actions@users.noreply.github.com")
    os.environ.setdefault("GIT_COMMITTER_NAME", os.environ["GIT_AUTHOR_NAME"])
    os.environ.setdefault("GIT_COMMITTER_EMAIL", os.environ["GIT_AUTHOR_EMAIL"])
    block = os.environ.get("FM2_BLOCK_INDEX") or None
    frames = os.environ.get("FM2_BLOCK_FRAMES") or "?"
    last = os.environ.get("FM2_BLOCK_LAST") == "1"
    message = block_message(args.message, block, frames, last)

    for attempt in range(1, max(1, args.max_attempts) + 1):
        try:
            rc = publish_once(repo, args.branch, path, message)
        except Exception as exc:  # noqa: BLE001 - il motore non deve morire
            print("%s [ERROR] %s" % (LOG, exc))
            return 1
        if rc == 0:
            return 0
        time.sleep(min(8.0, 1.5 * attempt))
    print("%s [ERROR] pubblicazione del blocco non riuscita dopo %d tentativi: "
          "i .om restano locali, il commit finale del workflow riprova."
          % (LOG, args.max_attempts))
    return 1


if __name__ == "__main__":
    sys.exit(main())
