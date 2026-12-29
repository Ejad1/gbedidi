"""Mixage multipiste et mastering."""
from __future__ import annotations
import numpy as np
from .config import SR
from . import audio, dsp

DEFAULT = dict(gain=0.0, pan=0.0, low=0.0, mid=0.0, high=0.0, comp=0.0, reverb=0.0, delay=0.0, mute=False, solo=False)
# réglages de départ par famille d'instrument
CHANNEL = {"voix": dict(comp=.45, reverb=.16, delay=.05, high=1.0), "choeur": dict(comp=.5, reverb=.32, low=-3), "basse": dict(comp=.5, mid=1.0, high=-2),
           "contrebasse": dict(comp=.3, high=-1), "batterie": dict(comp=.3, low=1.5, high=1.5), "piano": dict(comp=.2, low=-2.5, mid=-1), "clavier": dict(low=-3, mid=-1),
           "orgue": dict(low=-5), "cordes": dict(low=-4), "nappe": dict(low=-6, mid=-2), "choeur_synthe": dict(low=-6), "guitare_acoustique": dict(low=-4, high=1.5), "guitare_electrique": dict(low=-5)}


def process(x, t):
    if any(t[k] for k in ("low", "mid", "high")): x = dsp.eq(x, low=t["low"], mid=t["mid"], high=t["high"])
    if t["comp"] > 0:
        L = dsp.lufs(x)
        if np.isfinite(L): x = dsp.compress(x, thresh=L - 2, ratio=1 + 4 * t["comp"], attack=12, release=150, makeup=3 * t["comp"])
    return x


def mix(tracks, duck=2.5, bpm=90, reverb_time=1.9, normalize_tracks=True, progress=None):
    """tracks : [{name, signal, offset (s), gain, pan, ..., role}]. Voix calée à -18 LUFS, le reste relativement.
    `duck` : atténuation maximale (dB) de l'accompagnement quand la voix chante."""
    T = [{**DEFAULT, **t} for t in tracks]; solo = any(t["solo"] for t in T)
    T = [t for t in T if not t["mute"] and (t["solo"] or not solo)]
    if not T: raise ValueError("Toutes les pistes sont coupées.")
    n = max(len(t["signal"]) + int(t.get("offset", 0) * SR) for t in T) + SR
    bus = {"voix": np.zeros((n, 2), np.float32), "inst": np.zeros((n, 2), np.float32)}
    rv, dl = np.zeros((n, 2), np.float32), np.zeros((n, 2), np.float32); key = np.zeros(n, np.float32)
    for i, t in enumerate(T):
        x = process(t["signal"], t)
        if normalize_tracks:
            L = dsp.lufs(x)
            if np.isfinite(L): x = x * dsp.db(np.clip(-18 - L, -30, 30))
        x = x * dsp.db(t["gain"]); s = dsp.pan(x, t["pan"]); a = int(t.get("offset", 0) * SR); e = a + len(s); lead = t.get("role") == "voix"
        bus["voix" if lead else "inst"][a:e] += s
        if lead: key[a:e] += s.mean(1)
        rv[a:e] += s * t["reverb"]; dl[a:e] += s * t["delay"]
        if progress: progress(.7 * (i + 1) / len(T))
    if duck and np.any(key): bus["inst"] = dsp.compress(bus["inst"], thresh=-30, ratio=1 + duck / 6, attack=25, release=350, key=key)
    out = bus["voix"] + bus["inst"]
    if rv.any(): out += dsp.biquad(dsp.reverb(rv, seconds=reverb_time), "hp", 220)
    if dl.any(): out += dsp.delay(dl, 60 / bpm * .75)
    return out.astype(np.float32)


def master(x, target=-14.0, ceiling=-1.0, warmth=.3, width=1.1, fade=1.2):
    """Égalisation douce, compression de bus, largeur stéréo (graves en mono), niveau LUFS et limiteur."""
    s = x if x.ndim == 2 else np.repeat(x[:, None], 2, 1)
    s = s * dsp.db(-20 - dsp.lufs(s)); s = dsp.biquad(s, "hp", 28); s = dsp.eq(s, low=.8, high=1.0)
    m, d = s.mean(1), (s[:, 0] - s[:, 1]) / 2; d = dsp.biquad(d, "hp", 140) * width; s = np.stack([m + d, m - d], 1)
    s = dsp.compress(s, thresh=-20, ratio=1.8, attack=30, release=200)
    if warmth: s = s * (1 - warmth * .3) + np.tanh(s * 1.5) / 1.5 * warmth * .3
    k = np.flatnonzero(np.abs(s).max(1) > 1e-4); s = s[:min(len(s), k[-1] + SR // 4)] if len(k) else s
    f = min(int(fade * SR), len(s)); s[-f:] *= np.linspace(1, 0, f, dtype=np.float32)[:, None] ** 1.5
    return dsp.loudness(s, target, ceiling)
