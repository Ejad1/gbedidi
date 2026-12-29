"""Reconnaît ce que contient un enregistrement, pour proposer les bons outils. L'utilisateur peut toujours corriger."""
from __future__ import annotations
import tempfile
from pathlib import Path
import numpy as np
from .config import DEMUCS, SR
from . import audio

LABEL = {"chant": "Voix chantée seule", "parole": "Voix parlée", "chanson": "Chanson : voix et musique", "musique": "Musique sans voix", "autre": "Autre son"}


def steady(f):
    """Part du temps voisé où la hauteur tient (moins de 60 cents d'écart sur 200 ms, vibrato lissé) : élevée en chant, faible en parole."""
    v = f > 0
    if v.sum() < 50: return 0.0
    m = np.where(v, 69 + 12 * np.log2(np.maximum(f, 1) / 440), np.nan); k = 16; ok = tot = 0
    c = np.convolve(np.nan_to_num(m), np.ones(k) / k, "valid"); g = np.convolve(v, np.ones(k), "valid") == k
    for i in range(0, len(c) - 20, 5):
        if g[i:i + 21].all(): tot += 1; ok += np.ptp(c[i:i + 21]) < .6
    return round(float(ok / tot), 2) if tot >= 10 else 0.0


def balance(path, x):
    """Voix / musique (dB) mesuré par HTDemucs sur les 8 s les plus fortes."""
    from . import clean
    n = 8 * SR; e = np.convolve(x[::4800] ** 2, np.ones(80), "valid") if len(x) > n else np.zeros(1); a = int(e.argmax()) * 4800
    with tempfile.TemporaryDirectory() as d:
        s = audio.load_native(path)[a:a + n]; p = audio.save(Path(d) / "x.wav", s); v, i = clean.separate(p); return float(10 * np.log10((np.mean(v ** 2) + 1e-10) / (np.mean(i ** 2) + 1e-10)))


def detect(path, x, f, ins):
    v = float((f > 0).mean()); st = steady(f); r = {"steady": st, "balance_db": None}
    if ins > .25 or v < .15:
        if DEMUCS.exists():
            r["balance_db"] = b = round(balance(path, x), 1)
            if b < -14: return {**r, "type": "musique" if v > .03 else "autre"}
            if b < 16: return {**r, "type": "chanson"}
        elif ins > .55: return {**r, "type": "chanson"}
    if v < .15: return {**r, "type": "autre"}
    return {**r, "type": "chant" if st > .27 else "parole"}
