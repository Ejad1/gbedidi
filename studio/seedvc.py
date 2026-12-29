"""Pont vers le moteur zero-shot Seed-VC (processus séparé, licence GPL-3.0)."""
from __future__ import annotations
import json, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
from .config import ROOT, SEEDVC, SEEDVC_SRC, SR
from . import audio, pitch


def available(): return (SEEDVC / "dit_f0_44k.pth").exists() and (SEEDVC / "bigvgan" / "bigvgan_generator.pt").exists() and SEEDVC_SRC.exists()


def convert(x, ref, steps=12, cfg=.6, semitones=0.0, seed=0, f0=None, progress=None):
    """ref : 5 à 12 s de la voix cible. Retourne un signal 48 kHz de même durée."""
    if not available(): raise RuntimeError("Moteur zero-shot non installé : scripts/install.py --zero-shot")
    with tempfile.TemporaryDirectory() as d:
        p = lambda n: str(Path(d) / n)
        audio.save(p("s.wav"), x); audio.save(p("r.wav"), ref[:SR * 12])
        np.save(p("fs.npy"), f0 if f0 is not None else pitch.f0(x)[0]); np.save(p("fr.npy"), pitch.f0(ref[:SR * 12])[0])
        pitch.session.cache_clear()                                  # libère RMVPE avant de charger Seed-VC
        pr = subprocess.Popen([sys.executable, str(ROOT / "engines" / "seedvc_worker.py"), p("s.wav"), p("r.wav"), p("fs.npy"), p("fr.npy"), p("o.wav"),
                               str(steps), str(cfg), str(seed), str(semitones), str(SEEDVC_SRC), str(SEEDVC)],
                              stdout=subprocess.PIPE, stderr=open(p("err.txt"), "w", encoding="utf8"), text=True, encoding="utf8", errors="replace")
        for l in pr.stdout:
            if l.startswith("{") and progress: progress(json.loads(l)["p"])
        if pr.wait() or not Path(p("o.wav")).exists():
            raise RuntimeError("Seed-VC a échoué : " + open(p("err.txt"), encoding="utf8", errors="replace").read()[-600:])
        return audio.fit(audio.load(p("o.wav")), len(x))
