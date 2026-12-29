"""Stockage durable des fichiers. En local : le disque. En ligne : un volume Modal, chaque conteneur gardant une copie de travail.

Les fichiers ne sont jamais modifiés après écriture (noms uniques) : une copie locale présente est donc toujours à jour.
On passe par l'API du volume et non par un montage : recharger un montage le vide un instant pour tous les visiteurs."""
from __future__ import annotations
import os, threading
from pathlib import Path
from .config import DATA

VOLUME = os.environ.get("STUDIO_VOLUME", "")
_locks, _l = {}, threading.Lock()


def _vol():
    import modal
    return modal.Volume.from_name(VOLUME, create_if_missing=True, version=2)


def _rel(p): return Path(p).resolve().relative_to(DATA.resolve()).as_posix()          # lève si le chemin sort du dossier de données


def _missing(e): return type(e).__name__ in ("FileNotFoundError", "NotFoundError")


def push(*files):
    if not VOLUME: return
    F = [Path(f) for f in files if Path(f).is_file()]
    if F:
        with _vol().batch_upload(force=True) as b:
            for f in F: b.put_file(str(f), "/" + _rel(f))


def ensure(p) -> Path:
    """Rend le fichier disponible sur le disque de ce conteneur."""
    p = Path(p); rel = _rel(p)
    if p.exists() or not VOLUME: return p
    with _l: k = _locks.setdefault(rel, threading.Lock())
    with k:
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True); t = p.with_name(f"{p.name}.{os.getpid()}.part")
            try:
                with open(t, "wb") as o:
                    for c in _vol().read_file(rel): o.write(c)
                t.replace(p)
            except Exception as e:
                if not _missing(e): raise
            finally: t.unlink(missing_ok=True)
    return p


def remove(*paths, folder=False):
    if not VOLUME: return
    for p in paths:
        try: _vol().remove_file("/" + _rel(p), recursive=folder)
        except Exception as e:
            if not _missing(e): raise
