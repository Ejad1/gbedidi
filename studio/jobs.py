"""File d'attente. Une tâche = un processus : la mémoire des modèles est entièrement rendue à la fin,
et l'annulation est immédiate. Une seule tâche à la fois : la RAM est la ressource critique."""
from __future__ import annotations
import subprocess, sys, threading, time
from .config import DATA, ROOT
from . import store


class Runner(threading.Thread):
    def __init__(s): super().__init__(daemon=True); s.proc = None; s.job = None; s.stop = False; s.wake = threading.Event()

    def run(s):
        # tâches interrompues par un arrêt brutal
        store.run("UPDATE jobs SET status='erreur', error='Interrompue par l''arrêt du studio', ended=? WHERE status='en cours'", time.time())
        while not s.stop:
            j = store.one("SELECT * FROM jobs WHERE status='attente' ORDER BY created LIMIT 1")
            if not j: s.wake.wait(1); s.wake.clear(); continue
            (DATA / "logs").mkdir(exist_ok=True); log = DATA / "logs" / f"{j['id']}.log"
            with open(log, "w", encoding="utf8") as f:
                s.job = j["id"]; store.run("UPDATE jobs SET status='en cours', started=? WHERE id=?", time.time(), j["id"])
                s.proc = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "studio.worker", j["id"]], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
                code = s.proc.wait()
            st = store.one("SELECT status FROM jobs WHERE id=?", j["id"])["status"]
            if st == "en cours":            # le processus est mort sans rendre compte (mémoire épuisée le plus souvent)
                tail = open(log, encoding="utf8", errors="replace").read()[-500:]
                store.run("UPDATE jobs SET status='erreur', error=?, ended=? WHERE id=?", f"Processus arrêté (code {code}). Mémoire insuffisante possible.\n{tail}", time.time(), j["id"])
            s.proc = s.job = None

    def cancel(s, jid):
        store.run("UPDATE jobs SET status='annulée', ended=? WHERE id=? AND status IN ('attente','en cours')", time.time(), jid)
        if s.job == jid and s.proc:
            import psutil
            try:
                p = psutil.Process(s.proc.pid)
                for c in p.children(recursive=True): c.kill()
                p.kill()
            except psutil.NoSuchProcess: pass
