"""Rendu des instruments : SoundFont (FluidSynth) et percussions africaines par synthèse modale."""
from __future__ import annotations
import subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from scipy import signal
from .config import SOUNDFONT, SR, fluidsynth
from . import audio, compose, dsp


def soundfont(arr, name, n):
    exe = fluidsynth()
    if not exe or not SOUNDFONT.exists(): raise RuntimeError("FluidSynth ou SoundFont absent : lancez scripts/install.py")
    with tempfile.TemporaryDirectory() as d:
        mid, wav = Path(d) / "a.mid", Path(d) / "a.wav"
        compose.to_midi(arr, mid, only=name)
        r = subprocess.run([exe, "-ni", "-q", "-g", "0.6", "-r", str(SR), "-R", "0", "-C", "0", "-O", "float", "-T", "wav",
                            "-o", "synth.polyphony=128", "-F", str(wav), str(SOUNDFONT), str(mid)], capture_output=True, text=True)
        if not wav.exists(): raise RuntimeError(f"FluidSynth a échoué ({name}) : {r.stderr[-300:]}")
        return audio.fit(audio.load(wav, mono=False), n)


def hit(kind, vel, rng):
    """Une frappe : modes propres d'une membrane ou d'une cloche + bruit d'impact."""
    n = int(SR * .9); t = np.arange(n) / SR; v = vel / 127; j = rng.normal(1, .006)
    def modes(f, ratios, amps, dec, bend=0.0):
        ph = 2 * np.pi * np.cumsum(f * j * (1 + bend * np.exp(-t / .03))) / SR
        return sum(a * np.sin(r * ph + rng.uniform(0, .5)) * np.exp(-t / (d)) for r, a, d in zip(ratios, amps, dec))
    def noise(lo, hi, dec, a):
        sos = signal.butter(2, [lo, hi], "bp", fs=SR, output="sos"); return a * signal.sosfilt(sos, rng.standard_normal(n)) * np.exp(-t / dec)
    M = [1, 1.59, 2.14, 2.30, 2.65, 2.92]                # membrane circulaire
    if kind == "djembe_basse": y = modes(68, M, [1, .25, .1, .05, 0, 0], [.22, .08, .05, .04, .03, .03], .35) + noise(60, 900, .012, .5)
    elif kind == "djembe_ton": y = modes(205, M, [.8, .6, .35, .3, .2, .1], [.11, .09, .07, .06, .05, .04], .06) + noise(400, 3000, .010, .5)
    elif kind == "djembe_claque": y = modes(330, M, [.35, .5, .45, .4, .4, .35], [.05, .06, .05, .05, .05, .04]) + noise(1200, 8000, .022, 1.1)
    elif kind == "conga_grave": y = modes(150, M, [1, .4, .2, .1, .05, 0], [.24, .1, .07, .05, .04, .03], .05) + noise(300, 2500, .008, .4)
    elif kind == "conga_aigu": y = modes(225, M, [1, .45, .25, .15, .1, 0], [.17, .09, .06, .05, .04, .03], .04) + noise(400, 3500, .008, .5)
    elif kind == "kagan": y = modes(410, M, [.7, .5, .35, .25, .2, .1], [.06, .05, .04, .04, .03, .03], .05) + noise(900, 6000, .010, .7)
    elif kind == "tambour_parlant":
        f = rng.choice([150, 180, 210]) * (1 + .28 * v * np.sin(np.pi * np.minimum(t / .28, 1))); ph = 2 * np.pi * np.cumsum(f) / SR
        y = (np.sin(ph) + .4 * np.sin(1.59 * ph) + .15 * np.sin(2.14 * ph)) * np.exp(-t / .17) + noise(300, 2500, .008, .4)
    elif kind.startswith("cloche"):
        f = 560 if kind.endswith("grave") else 845
        y = modes(f, [1, 1.51, 2.27, 2.98, 4.12, 5.4], [.7, .6, .4, .3, .2, .12], [.22, .16, .12, .09, .06, .04]) + noise(2500, 9000, .006, .4); y = np.tanh(1.3 * y) * .55
    else: y = signal.sosfilt(signal.butter(2, [4500, 12000], "bp", fs=SR, output="sos"), rng.standard_normal(n)) * (np.minimum(1, t / .012) * np.exp(-np.maximum(t - .012, 0) / .028)) * .7
    y[-480:] *= np.linspace(1, 0, 480); y[:24] *= np.linspace(0, 1, 24)
    lp = 2500 + 11000 * v                                  # une frappe douce est plus sombre
    return dsp.biquad(y, "lp", lp) * v ** 1.5


PAN = {"shaker": .45, "cloche_haute": -.4, "cloche_grave": -.4, "djembe_basse": 0, "djembe_ton": .1, "djembe_claque": .15, "kagan": .5, "conga_grave": -.25, "conga_aigu": -.3, "tambour_parlant": .3}


def percussion(notes, n, seed=0):
    rng = np.random.default_rng(seed); out = np.zeros((n, 2), np.float32)
    for s, _, p, v in notes:
        k = compose.PERC[p]; y = dsp.pan(hit(k, v, rng), PAN[k]); a = int(s * SR); m = min(len(y), n - a)
        if m > 0: out[a:a + m] += y[:m] * .5
    return out


def tracks(arr, progress=None):
    """{piste: signal stéréo} ; l'horloge est commune, tous les fichiers ont la même longueur."""
    n = int(arr["duration"] * SR); names = list(arr["tracks"]); done = []
    def one(k):
        y = percussion(arr["tracks"][k]["notes"], n, arr["seed"]) if k == "percussions" else soundfont(arr, k, n)
        done.append(k); progress and progress(len(done) / len(names)); return y
    with ThreadPoolExecutor(3) as ex: return dict(zip(names, ex.map(one, names)))
