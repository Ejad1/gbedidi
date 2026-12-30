"""Fabrique les sons publiés avec l'interface : un extrait par voix du studio et la démonstration avant / après.

La mélodie est entièrement synthétisée ici : aucune personne n'est enregistrée ni reconnaissable.
Usage : python scripts/extraits_web.py voix | demo"""
import os, shutil, sys, tempfile, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); os.chdir(R); os.environ["STUDIO_DATA"] = tempfile.mkdtemp(prefix="extraits_")
import numpy as np
from scipy import signal
OUT = R / "studio/web/sons"; SR = 48000
V = {"a": (730, 1200, 2600), "o": (450, 850, 2500), "e": (430, 2000, 2700), "i": (300, 2250, 3000), "u": (330, 800, 2400)}
MEL = [(57, .55, "o"), (60, .5, "a"), (62, .5, "a"), (64, 1.05, "e"), (0, .22, ""), (62, .45, "a"), (60, .5, "i"), (57, .55, "e"), (55, 1.0, "o"), (0, .25, ""), (57, .5, "a"), (60, .5, "o"), (59, .5, "a"), (57, 1.5, "a")]


def sing(mel=MEL, faults=(), noise=0.0, seed=3):
    """Source glottique et trois formants qui glissent d'une voyelle à l'autre. `faults` : écarts de justesse, en cents."""
    g = np.random.default_rng(seed); f, a, F = [], [], []; last = None
    for i, (m, d, v) in enumerate(mel):
        n = int(d * SR); t = np.arange(n) / SR
        if not m: f.append(np.full(n, f[-1][-1])); a.append(np.zeros(n)); F.append(np.tile(F[-1][-1], (n, 1))); last = None; continue
        h = m + (faults[i % len(faults)] / 100 if faults else 0); vib = .28 * np.clip((t - .22) / .3, 0, 1) * np.sin(2 * np.pi * 5.4 * t); p = h + vib
        if last is not None: k = min(n, int(.09 * SR)); p[:k] = last + (p[:k] - last) * .5 * (1 - np.cos(np.pi * np.arange(k) / k))
        last = p[-1]; f.append(p); e = np.minimum(1, np.minimum(t / .06 + .35 * (i > 0), (d - t) / .07 + (.4 if i + 1 < len(mel) and mel[i + 1][0] else 0))); a.append(np.clip(e, 0, 1)); F.append(np.tile(np.array(V[v], float), (n, 1)))
    f, a, F = np.concatenate(f), np.concatenate(a), np.concatenate(F); w = np.hanning(int(.08 * SR)); w /= w.sum(); a = np.convolve(a, np.hanning(960) / np.hanning(960).sum(), "same"); F = np.stack([np.convolve(np.pad(c, len(w) // 2, "edge"), w, "same")[len(w) // 2:][:len(f)] for c in F.T], 1)
    hz = 440 * 2 ** ((f - 69) / 12) * (1 + .002 * np.convolve(g.standard_normal(len(f)), np.ones(400) / 20, "same")); ph = np.cumsum(hz) / SR; x = np.zeros(len(f))
    for k in range(1, 46):                                      # somme d'harmoniques pesées par les formants : pas de repliement
        q = hz * k; env = sum(A / (1 + ((q - F[:, j]) / B) ** 2) for j, (A, B) in enumerate([(1, 90), (.55, 120), (.3, 190)])) + .02; x += np.where(q < 11000, env / k ** .9, 0) * np.sin(2 * np.pi * k * ph)
    b, c = signal.butter(2, [1500, 7000], "band", fs=SR); x += .05 * signal.lfilter(b, c, g.standard_normal(len(x))) * np.abs(x).mean() * 6; x *= a; x = x / np.abs(x).max() * .5
    return (x + noise * g.standard_normal(len(x))).astype(np.float32)


def main(what):
    from studio import audio, dsp, store, voices; store.con(); voices.seed_catalog(); OUT.mkdir(exist_ok=True); tmp = Path(os.environ["STUDIO_DATA"])
    if what == "voix":
        from studio import ops, pitch; x = sing(); f = pitch.f0(x)[0]; med = float(np.median(f[f > 0]))
        for v in store.voices_of("local"):
            if v["kind"] != "base" or v["meta"].get("mix"): continue
            t = time.time(); _, fn = ops._voice_fn(v["id"]); y = dsp.loudness(fn(x, ops.auto_semitones(med, v), 0, {}, None), -16); w = audio.save(tmp / f"{v['id']}.wav", y); audio.encode(w, OUT / f"{v['id']}.mp3"); print(v["id"], v["name"], round(time.time() - t, 1), "s", flush=True)
    else:
        from fastapi.testclient import TestClient; from studio.api import app
        x = np.concatenate([np.zeros(SR // 3, np.float32), sing(MEL * 2, faults=(0, 38, -45, 30, 0, 42, -30, -48, 25), noise=.006)])
        with TestClient(app) as c:
            w = audio.save(tmp / "m.wav", x); p = c.post("/api/projects", json={"name": "d"}).json()["id"]; r = c.post(f"/api/projects/{p}/import", files={"file": open(w, "rb")}).json(); a = r["asset"]["id"]
            wait = lambda j: next(q for _ in iter(int, 1) if (q := c.get(f"/api/jobs/{j}").json())["status"] not in ("attente", "en cours") or time.sleep(.5))
            wait(r["job"]["id"]); j = wait(c.post(f"/api/projects/{p}/agent", json={"asset": a, "text": "Mets une voix féminine, corrige les fausses notes, ajoute un accompagnement gospel africain et un chœur mixte"}).json()["job"]["id"]); print(j["status"], j["error"], j["result"] and j["result"]["checks"])
            m = store.asset(j["result"]["assets"][-1]); print(m["kind"], m["label"], m["meta"].get("duration")); off = next(q["meta"]["vocal_offset"] for q in store.all("SELECT * FROM assets WHERE kind='arrangement'"))
            y = audio.load_native(store.path(m)); audio.encode(store.path(m), OUT / "demo-resultat.mp3"); pad = np.concatenate([np.zeros(int(off * SR), np.float32), x]); pad = np.pad(pad, (0, max(0, len(y) - len(pad))))[:len(y)]      # calé sur le résultat : on compare au même instant
            audio.encode(audio.save(tmp / "o.wav", dsp.loudness(pad, -16)), OUT / "demo-original.mp3")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__": main(sys.argv[1])
