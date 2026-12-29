"""Retouches libres sur n'importe quel son (voix, chanson, musique, ambiance) : couper, déplacer, accélérer, transposer, effets.

Chaque retouche porte sur tout le son ou sur une zone [start, end] en secondes, comptées APRÈS les retouches précédentes."""
from __future__ import annotations
import subprocess
import numpy as np
from .config import MAX_SECONDS, SR, ffmpeg
from . import audio, dsp

X = 480                                                            # 10 ms de fondu à chaque raccord : jamais de clic
MOVES = {"garder", "couper", "vitesse", "silences", "repeter", "inserer_silence", "ajouter"}
def moves_time(steps): return any(s["do"] in MOVES for s in steps)
def _win(w, x): return w if x.ndim == 1 else w[:, None]
def _two(x): return x if x.ndim == 2 else np.repeat(x[:, None], 2, 1)


def join(a, b, n=X):
    """Raccorde a puis b avec un fondu croisé à puissance constante."""
    if a.ndim != b.ndim: a, b = _two(a), _two(b)
    n = min(n, len(a), len(b))
    if n < 2: return np.concatenate([a, b])
    t = np.linspace(0, np.pi / 2, n, dtype=np.float32); return np.concatenate([a[:-n], a[-n:] * _win(np.cos(t), a) + b[:n] * _win(np.sin(t), b), b[n:]])


def stretch(x, tempo=1.0, semitones=0.0):
    """Tempo et hauteur indépendants, par Rubber Band (filtre de FFmpeg, programme externe)."""
    c = 1 if x.ndim == 1 else 2; o = ["-f", "f32le", "-ar", str(SR), "-ac", str(c)]
    fx = f"rubberband=tempo={tempo:.6f}:pitch={2 ** (semitones / 12):.6f}:pitchq=quality:formant={'preserved:transients=smooth:detector=soft' if c == 1 else 'shifted'}:channels=together"
    r = subprocess.run([ffmpeg(), "-v", "error", "-protocol_whitelist", "pipe", *o, "-i", "pipe:0", "-af", fx, *o, "pipe:1"], input=x.astype(np.float32).tobytes(), capture_output=True, timeout=600)
    if r.returncode or not r.stdout: raise RuntimeError("Le changement de vitesse ou de hauteur a échoué.")
    y = np.frombuffer(r.stdout, np.float32).copy(); return audio.fit(y if c == 1 else y.reshape(-1, 2), int(round(len(x) / tempo)))


def _each(x, f): return f(x) if x.ndim == 1 else np.stack([f(x[:, 0]), f(x[:, 1])], 1)
def _denoise(x, k): from . import clean; return _each(x, lambda c: clean.denoise(c, k))
def _comp(x, k):
    l = dsp.lufs(x); return dsp.compress(x, thresh=l - 2, ratio=1 + 5 * k, attack=8, release=140, makeup=4 * k) if np.isfinite(l) else x


FX = {                                                             # effets qui gardent la durée : applicables à une zone
    "muet": lambda x, s: x * 0, "inverser": lambda x, s: x[::-1].copy(), "volume": lambda x, s: x * dsp.db(s["db"]),
    "hauteur": lambda x, s: stretch(x, 1, s["semitones"]) if s["semitones"] else x,
    "egaliser": lambda x, s: dsp.eq(x, low=s.get("low", 0), mid=s.get("mid", 0), high=s.get("high", 0)),
    "compresser": lambda x, s: _comp(x, s["amount"]), "debruiter": lambda x, s: _denoise(x, s["amount"]),
    "telephone": lambda x, s: np.tanh(3 * dsp.biquad(dsp.biquad(dsp.biquad(x, "hp", 350), "hp", 350), "lp", 3200)) / 2.2,
    "normaliser": lambda x, s: dsp.loudness(x, s["lufs"]),
    "reverbe": lambda x, s: (lambda w: _two(x) + w * dsp.db(-4) * s["amount"])(dsp.biquad(dsp.reverb(x, seconds=s.get("seconds", 1.8)), "hp", 200)),
    "echo": lambda x, s: _two(x) + dsp.delay(x, s.get("time", .35), .45) * s["amount"]}


def silences(x, lo, keep):
    """Raccourcit les silences plus longs que `lo` secondes à `keep` secondes."""
    L = dsp._level(x, 8, SR)[::480]; q = L < max(np.percentile(L, 95) - 38, np.percentile(L, 5) + 4 if np.percentile(L, 5) > -70 else -60)
    e = np.flatnonzero(np.diff(np.concatenate([[0], q.astype(int), [0]]))); k = int(keep * 50); out, p = None, 0
    for a, b in zip(e[::2], e[1::2]):
        if (b - a) / 100 < max(lo, keep + .05): continue
        c = x[p * 480:(a + k) * 480]; out = c if out is None else join(out, c); p = b - k
    c = x[p * 480:]; return c if out is None else join(out, c)


def apply(x, steps, other=None, progress=None):
    for i, s in enumerate(steps):
        d, n = s["do"], len(x); a = int((s.get("start") or 0) * SR); b = min(n, int(s["end"] * SR)) if s.get("end") is not None else n
        if a >= n or b - a < 48: raise ValueError(f"Zone vide : le son dure {n / SR:.1f} s à cette étape.")
        if d == "garder": x = x[a:b].copy(); m = min(X, len(x) // 2); x[:m] *= _win(np.linspace(0, 1, m, dtype=np.float32), x); x[-m:] *= _win(np.linspace(1, 0, m, dtype=np.float32), x)
        elif d == "couper":
            if b - a >= n - 480: raise ValueError("Cette coupe supprimerait tout le son.")
            x = x[b:] if a == 0 else x[:a] if b == n else join(x[:a], x[b:])
        elif d == "vitesse": y = stretch(x[a:b], s["factor"]); x = y if b - a == n else join(join(x[:a], y) if a else y, x[b:]) if b < n else join(x[:a], y)
        elif d == "silences": x = silences(x, s["min"], s.get("keep", .25))
        elif d == "fondu_entree": m = min(n, int(s["seconds"] * SR)); x = x.copy(); x[:m] *= _win(np.linspace(0, 1, m, dtype=np.float32) ** 1.5, x)
        elif d == "fondu_sortie": m = min(n, int(s["seconds"] * SR)); x = x.copy(); x[-m:] *= _win(np.linspace(1, 0, m, dtype=np.float32) ** 1.5, x)
        elif d == "mono": x = x if x.ndim == 1 else x.mean(1)
        elif d == "repeter":
            if (n + (b - a) * (s["times"] - 1)) / SR > MAX_SECONDS: raise ValueError(f"Le résultat dépasserait {MAX_SECONDS // 60} minutes.")
            z = x[a:b]; y = x[:b]
            for _ in range(s["times"] - 1): y = join(y, z)
            x = join(y, x[b:]) if b < n else y
        elif d == "inserer_silence": z = np.zeros((int(s["seconds"] * SR), *x.shape[1:]), np.float32); x = np.concatenate([x[:a], z, x[a:]])
        elif d == "ajouter": x = join(x, other(s["asset"]), max(X, int(s.get("fade", 0) * SR)))
        elif d == "superposer":
            y = other(s["asset"]) * dsp.db(s.get("db", 0)); x, y = (_two(x), _two(y)) if x.ndim != y.ndim else (x, y); m = max(n, a + len(y)); x = audio.fit(x, m).copy(); x[a:a + len(y)] += y
        else:
            y = FX[d](x[a:b], s)
            if b - a == n: x = y
            else:
                if y.ndim != x.ndim: x = _two(x)
                w = np.ones(b - a, np.float32); m = min(X, (b - a) // 4); r = np.linspace(0, 1, m, dtype=np.float32)
                if a: w[:m] = r
                if b < n: w[-m:] = r[::-1]
                x = x.copy(); x[a:b] = x[a:b] * (1 - _win(w, x)) + y * _win(w, x)
        if len(x) > MAX_SECONDS * SR: raise ValueError(f"Le résultat dépasse {MAX_SECONDS // 60} minutes.")
        if progress: progress((i + 1) / len(steps) * .9)
    return x.astype(np.float32)
