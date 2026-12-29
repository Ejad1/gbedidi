"""Processus d'exécution d'une tâche."""
import sys, time, traceback, warnings
warnings.filterwarnings("ignore")
from . import store


def main(jid):
    j = store.one("SELECT * FROM jobs WHERE id=?", jid); last = [0.0]
    def progress(p, msg=None):
        if time.time() - last[0] < .3 and p < 1 and msg is None: return
        last[0] = time.time()
        if msg is None: store.run("UPDATE jobs SET progress=? WHERE id=?", round(float(p), 3), jid)
        else: store.run("UPDATE jobs SET progress=?, message=? WHERE id=?", round(float(p), 3), msg, jid)
    try:
        import psutil
        try: psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 5)   # l'ordinateur reste utilisable
        except Exception: pass
        from . import ops
        import shutil
        from .config import DATA
        if shutil.disk_usage(DATA).free < 200 * 2**20: raise RuntimeError("Moins de 200 Mo libres sur le disque des projets : libérez de la place.")
        r = ops.OPS[j["op"]](j["project"], j["params"], progress)
        m = psutil.Process().memory_info(); r = {**(r or {}), "peak_mb": round(getattr(m, "peak_wset", m.rss) / 2**20)}
        store.run("UPDATE jobs SET status='terminée', progress=1, result=?, ended=? WHERE id=?", store.js(r), time.time(), jid)
    except Exception as e:
        traceback.print_exc()
        store.run("UPDATE jobs SET status='erreur', error=?, ended=? WHERE id=?", str(e) or type(e).__name__, time.time(), jid)
        sys.exit(1)


if __name__ == "__main__": main(sys.argv[1])
