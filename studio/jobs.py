"""File d'attente. En local : un processus par tâche, une seule à la fois (la RAM est la ressource critique).
En ligne : chaque tâche part sur un conteneur GPU Modal, payé à la seconde et éteint au repos."""
from __future__ import annotations
import os, subprocess, sys, threading, time
from .config import DATA, ONLINE, ROOT
from . import store

APP, TIMEOUT = os.environ.get("STUDIO_MODAL_APP", ""), int(os.environ.get("STUDIO_JOB_TIMEOUT", 900))

LIGHT = {"edit", "mix", "tune", "accompany"}                 # sans réseau de neurones lourd : processeur seul, dix fois moins cher


def submit(j):
    """Confie la tâche à Modal (sans effet en local, où Runner la prend)."""
    if not APP: return j
    try:
        import modal
        store.run("UPDATE jobs SET call=? WHERE id=?", modal.Function.from_name(APP, "leger" if j["op"] in LIGHT else "travail").spawn(j["id"]).object_id, j["id"])
    except Exception as e:
        print(f"envoi impossible : {type(e).__name__}", flush=True); store.run("UPDATE jobs SET status='erreur', error='Le service de calcul ne répond pas. Réessayez dans un instant.', ended=? WHERE id=?", time.time(), j["id"])
    return store.one("SELECT * FROM jobs WHERE id=?", j["id"])


def reap():
    """Une tâche dont le conteneur a disparu ne doit pas bloquer le compte pour toujours."""
    if APP: store.run("UPDATE jobs SET status='erreur', error='Tâche interrompue : délai dépassé.', ended=? WHERE (status='en cours' AND started<?) OR (status='attente' AND created<?)", time.time(), time.time() - TIMEOUT - 120, time.time() - 3600)


class Runner(threading.Thread):
    def __init__(s): super().__init__(daemon=True); s.proc = None; s.job = None; s.stop = False; s.wake = threading.Event()

    def run(s):
        if APP: return
        # tâches interrompues par un arrêt brutal
        store.run("UPDATE jobs SET status='erreur', error='Interrompue par l''arrêt du studio', ended=? WHERE status='en cours'", time.time())
        while not s.stop:
            j = store.one("SELECT * FROM jobs WHERE status='attente' ORDER BY created LIMIT 1")
            if not j: s.wake.wait(1); s.wake.clear(); continue
            (DATA / "logs").mkdir(exist_ok=True); log = DATA / "logs" / f"{j['id']}.log"
            with open(log, "w", encoding="utf8") as f:
                s.job = j["id"]; s.proc = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "studio.worker", j["id"]], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
                code = s.proc.wait()
            st = store.one("SELECT status FROM jobs WHERE id=?", j["id"])
            if st and st["status"] in ("en cours", "attente"):            # le processus est mort sans rendre compte (mémoire épuisée le plus souvent)
                tail = "" if ONLINE else "\n" + open(log, encoding="utf8", errors="replace").read()[-500:]
                store.run("UPDATE jobs SET status='erreur', error=?, ended=? WHERE id=?", f"Processus arrêté (code {code}). Mémoire insuffisante possible.{tail}", time.time(), j["id"])
            s.proc = s.job = None

    def cancel(s, jid):
        j = store.one("SELECT * FROM jobs WHERE id=?", jid); store.run("UPDATE jobs SET status='annulée', ended=? WHERE id=? AND status IN ('attente','en cours')", time.time(), jid)
        if APP and j and j["call"]:
            import modal
            try: modal.FunctionCall.from_id(j["call"]).cancel(terminate_containers=True)
            except Exception as e: print(f"annulation : {type(e).__name__}", flush=True)
        if s.job == jid and s.proc:
            import psutil
            try:
                p = psutil.Process(s.proc.pid)
                for c in p.children(recursive=True): c.kill()
                p.kill()
            except psutil.NoSuchProcess: pass
