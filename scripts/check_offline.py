"""Prouve le fonctionnement hors connexion et chronomètre chaque module.
Toute connexion non locale, ici ou dans un sous-processus Python, est bloquée ET consignée.
Usage : python scripts/check_offline.py chant.wav [--zero-shot]"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
HOOK = '''import sys, os
def _h(e, a):
    if e in ("socket.connect", "socket.getaddrinfo"):
        h = a[1][0] if e == "socket.connect" and isinstance(a[1], tuple) else a[0] if e == "socket.getaddrinfo" else "local"
        if h not in ("127.0.0.1", "localhost", "::1", "local", None):
            open(os.environ["NETLOG"], "a").write(f"{h}\\n"); raise OSError("réseau bloqué par le test")
sys.addaudithook(_h)
'''
if "--run" not in sys.argv:
    d = tempfile.mkdtemp(prefix="hors_ligne_"); Path(d, "sitecustomize.py").write_text(HOOK, "utf8"); log = Path(d, "net.log")
    env = {**os.environ, "PYTHONPATH": d, "NETLOG": str(log), "STUDIO_DATA": str(Path(d, "data")), "PYTHONUTF8": "1"}; t = subprocess.run([sys.executable, "-c", "import urllib.request as u; u.urlopen('https://example.com')"], env=env, capture_output=True, text=True, encoding="utf8")
    if "bloqué" not in t.stderr: raise SystemExit("Le blocage réseau ne fonctionne pas : test non concluant.")
    log.unlink(missing_ok=True); r = subprocess.run([sys.executable, __file__, *sys.argv[1:], "--run"], env=env, cwd=ROOT).returncode; n = log.read_text().split() if log.exists() else []
    print("Connexions tentées :", n or "aucune"); shutil.rmtree(d, ignore_errors=True); sys.exit(r or bool(n))
sys.path.insert(0, str(ROOT)); import warnings; warnings.filterwarnings("ignore")
import numpy as np
from studio import audio, dsp, evaluate, mix, ops, store, voices
from studio.config import SR, PROJECTS
store.con(); voices.seed_catalog(); pid = store.new_project("test")["id"]; x = audio.load(sys.argv[1])[:SR * 10]; s = store.add_asset(pid, "import", "source", "s", audio.save(PROJECTS / pid / "s.wav", x))["id"]; T = []
def do(op, dur=10, **p):
    t = time.time(); r = ops.OPS[op](pid, p, lambda *a: None); A = [store.asset(i) for i in r["assets"]]; e = time.time() - t
    for a in A: a["kind"] in ("midi", "arrangement") or audio.verify(store.path(a))
    T.append((op, e)); print(f"{op:10s} {e:6.1f} s  x{e / dur:.1f} temps réel  {len(A)} fichier(s) vérifié(s)", flush=True); return A
do("analyze", asset=s); c = do("clean", asset=s)[0]["id"]; t = do("tune", asset=c, level="leger", retune_to_440=True)[0]["id"]; v = do("convert", asset=t, voice="base042")[0]["id"]; M = do("accompany", asset=v, style="afrobeat"); H = do("choir", asset=v, preset="duo")
do("mix", tracks=[{"asset": a["id"]} for a in M if a["kind"] == "instrument"] + [{"asset": v}] + [{"asset": a["id"]} for a in H])
# séparation : on remélange voix + instrumental connus, puis on mesure ce qui est retrouvé
i = audio.load(store.path(next(a for a in M if a["kind"] == "instrumental"))); y = audio.load(store.path(store.asset(v))); n = min(len(i), len(y)); z = audio.save(PROJECTS / pid / "z.wav", y[:n] * .7 + i[:n] * .4); z = store.add_asset(pid, "import", "source", "z", z)["id"]
S = do("separate", asset=z); w = audio.load(store.path(S[0])); n = min(n, len(w)); a, b = y[:n], w[:n]; k = a @ b / (a @ a); sdr = lambda r, e: 10 * np.log10(((r) ** 2).sum() / ((e - r) ** 2).sum()); m = y[:n] * .7 + i[:n] * .4
print(f"séparation : rapport voix/reste {sdr(a * .7, m):.1f} dB avant, {sdr(a * k, b):.1f} dB après")
if "--zero-shot" in sys.argv:
    q = voices.add_reference(audio.save(PROJECTS / pid / "r.wav", np.concatenate([y, y])), "Réf", dict(owner="synthèse", source="test", license="CC0", consent=True)); s3 = store.add_asset(pid, "import", "source", "c", audio.save(PROJECTS / pid / "c.wav", x[:SR * 3]))["id"]; do("convert", dur=3, asset=s3, voice=q["id"], steps=4)
