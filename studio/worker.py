"""Exécution d'une tâche (processus local ou conteneur Modal)."""
import sys, time, traceback, warnings
warnings.filterwarnings("ignore")
from . import store
from .config import DATA, ONLINE


def main(jid):
    if store.run("UPDATE jobs SET status='en cours', started=? WHERE id=? AND status='attente'", time.time(), jid) != 1: return False      # déjà prise ou annulée
    j = store.one("SELECT * FROM jobs WHERE id=?", jid); last = [0.0]
    def progress(p, msg=None):
        if time.time() - last[0] < (1 if ONLINE else .3) and p < 1 and msg is None: return
        last[0] = time.time(); p = round(float(p), 3)
        if msg is None: store.run("UPDATE jobs SET progress=? WHERE id=?", p, jid)
        else: store.run("UPDATE jobs SET progress=?, message=? WHERE id=?", p, msg, jid)
    try:
        import psutil, shutil
        try: ONLINE or psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 5)   # l'ordinateur reste utilisable
        except Exception: pass
        from . import ops
        if not ONLINE and shutil.disk_usage(DATA).free < 200 * 2**20: raise RuntimeError("Moins de 200 Mo libres sur le disque des projets : libérez de la place.")
        r = ops.OPS[j["op"]](j["project"], j["params"], progress)
        m = psutil.Process().memory_info(); r = {**(r or {}), "peak_mb": round(getattr(m, "peak_wset", m.rss) / 2**20)}
        store.run("UPDATE jobs SET status='terminée', progress=1, result=?, ended=? WHERE id=? AND status='en cours'", store.js(r), time.time(), jid); return True
    except Exception as e:
        traceback.print_exc()
        # en ligne, seuls nos propres messages (ValueError) sont montrés : les autres peuvent révéler des chemins du serveur
        msg = str(e) if isinstance(e, ValueError) and type(e) is ValueError or not ONLINE else f"Le traitement a échoué. Référence à transmettre : {jid}."
        store.run("UPDATE jobs SET status='erreur', error=?, ended=? WHERE id=? AND status='en cours'", (msg or type(e).__name__)[:500], time.time(), jid); return False


if __name__ == "__main__": sys.exit(0 if main(sys.argv[1]) else 1)
