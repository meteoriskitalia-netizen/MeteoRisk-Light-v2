#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Keep only the newest WebP forecast runs in an isolated Git index.

The old render blobs do not need to be checked out: ``git ls-files`` reads the
temporary index tree and ``git update-index --force-remove`` prunes old paths
while preserving the retained run blobs by object id.

PERCHE' UNA SOLA INVOCAZIONE (misurato il 2026-12-01)
-----------------------------------------------------
La prima versione lanciava ``git update-index --force-remove -- <path>`` UNA
volta per ogni path rimosso. Ogni invocazione rilegge e riscrive l'INTERO file
di indice, quindi il costo e' lineare nel numero di path e non nel lavoro utile:

  * run ECMWF 12Z (merge 46602390203, 2026-12-01): 3 regioni x 85 frame x ~32
    variabili, ``[prep] preparazione unica ... durata=299.984s`` e il merge
    intero a 418 s -> la potatura era il 71,8% dello step;
  * run GFS 0.25 (209 frame, 4 regioni): ~13.800 path -> ~32,9 min.

Ora si raccolgono TUTTI i path da rimuovere e si passa una sola lista separata
da NUL a ``git update-index -z --force-remove --stdin``: una lettura e una
scrittura dell'indice per potatura, indipendente dal numero di path.
"""

import argparse
import os
import subprocess


def git(index_path, *args):
    env = os.environ.copy()
    env["GIT_INDEX_FILE"] = index_path
    return subprocess.check_output(["git", *args], env=env, text=True).splitlines()


def git_nul(index_path, *args):
    """Come ``git`` ma con output/input separato da NUL (path non quotati).

    ``-z`` e' obbligatorio: senza, un path con caratteri speciali verrebbe
    quotato da ``ls-files`` e poi interpretato come pathspec da ``update-index``.
    """
    env = os.environ.copy()
    env["GIT_INDEX_FILE"] = index_path
    return subprocess.check_output(["git", *args], env=env)


def remove_paths(index_path, paths):
    """Rimuove TUTTI i path con UNA invocazione di ``git update-index``.

    Ritorna il numero di path passati a git. Con lista vuota non invoca nulla
    (una chiamata con stdin vuoto sarebbe un no-op ma costerebbe comunque una
    riscrittura dell'indice).
    """
    paths = [p for p in paths if p]
    if not paths:
        return 0
    payload = b"\0".join(p.encode("utf-8", "surrogateescape") for p in paths) + b"\0"
    env = os.environ.copy()
    env["GIT_INDEX_FILE"] = index_path
    subprocess.run(
        ["git", "update-index", "-z", "--force-remove", "--stdin"],
        input=payload, env=env, check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return len(paths)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", required=True)
    parser.add_argument("--path", required=True)
    parser.add_argument("--keep", type=int, default=3)
    args = parser.parse_args()
    base = args.path.rstrip("/")
    paths = git(args.index, "ls-files", "--", base)
    run_ids = sorted({p[len(base) + 6:].split("/", 1)[0]
                      for p in paths
                      if p.startswith(base + "/runs/") and
                      len(p[len(base) + 6:].split("/")) >= 3})
    remove = []
    while len(run_ids) > max(1, args.keep):
        oldest = run_ids.pop(0)
        prefix = base + "/runs/" + oldest
        remove.extend(p for p in paths if p.startswith(prefix + "/"))
        print("[runs] rimossa run WebP obsoleta:", oldest)
    if len(run_ids) >= max(1, args.keep):
        # Elimina il layout non versionato dopo la migrazione: la nuova struttura
        # mantiene al massimo tre run complete e la vecchia run non è più indicizzata.
        for path in paths:
            if not path.startswith(base + "/"):
                continue
            relative = path[len(base) + 1:]
            if relative.split("/", 1)[0] != "runs":
                remove.append(path)
    # Dedup (un path puo' comparire in entrambe le liste) e UNA sola scrittura.
    removed = remove_paths(args.index, list(dict.fromkeys(remove)))
    if removed:
        print("[runs] %d path rimossi in una sola invocazione di update-index"
              % removed)
    print("[runs] %s: conservate %d run" % (base, len(run_ids)))


if __name__ == "__main__":
    main()
