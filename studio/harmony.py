"""Doublages, harmonies et chœurs à partir du chant."""
from __future__ import annotations
import numpy as np
from scipy.ndimage import gaussian_filter1d
from .config import SR
from . import audio, dsp, pitch, psola, theory

# parties : (nom, écart diatonique en degrés, formant, panoramique, gain dB, locuteur RVC conseillé)
PRESETS = {
    "doublage": [("Doublage G", 0, 1.01, -.6, -9), ("Doublage D", 0, .99, .6, -9)],
    "tierce": [("Harmonie haute", 2, 1.03, .35, -7)],
    "duo": [("Harmonie haute", 2, 1.03, .4, -7), ("Harmonie basse", -3, .97, -.4, -8)],
    "choeur_feminin": [("Soprano", 4, 1.16, .5, -9), ("Mezzo", 2, 1.13, -.3, -8), ("Voix alto", 0, 1.10, -.6, -10)],
    "choeur_masculin": [("Ténor", 2, .97, .5, -9), ("Baryton", -3, .92, -.4, -8), ("Voix basse", -7, .86, 0, -9)],
    "choeur_mixte": [("Soprano", 4, 1.16, .6, -10), ("Voix alto", 2, 1.12, -.5, -9), ("Ténor", -3, .95, .3, -9), ("Voix basse", -7, .87, -.1, -10)],
}


def diatonic(midi, degrees, sc, tonic, chord=None):
    """Déplace une note de `degrees` degrés dans la gamme ; si un accord est connu, glisse vers
    sa note la plus proche quand elle est à un degré."""
    s = sorted((d - tonic) % 12 for d in sc)
    base = int(round(midi)); rel = (base - tonic) % 12
    i = min(range(len(s)), key=lambda j: min(abs(s[j] - rel), 12 - abs(s[j] - rel)))
    o = (base - tonic - s[i]) / 12
    j = i + degrees
    out = tonic + s[j % len(s)] + 12 * (round(o) + j // len(s))
    if chord and degrees and out % 12 not in chord:
        c = [out + d for d in (-1, 1, -2, 2) if (out + d) % 12 in chord and (out + d) % 12 in sc]
        if c: out = c[0]
    return out


def part(x, f, ns, degrees, formant, key, offset, chords=None, seed=0, humanize=1.0, vibrato=.8):
    """Une voix : transposition parallèle dans la gamme, avec micro-décalages de temps et de justesse
    pour éviter l'effet « même voix copiée »."""
    rng = np.random.default_rng(seed); m, v = pitch.contour(f); n = len(m)
    sc = theory.scale(key); d = np.zeros(n); known = np.zeros(n, bool)
    for nt in ns:
        a, b = int(nt["start"] * 100), min(n, int(nt["end"] * 100))
        c = next((c["pcs"] for c in chords or [] if c["start"] <= (nt["start"] + nt["end"]) / 2 < c["end"]), None)
        q = theory.q(nt)
        d[a:b] = diatonic(q, degrees, sc, key["tonic"], c) - (q if degrees else round(q)) + (0 if degrees else round(q) - q) * 1.0
        if not degrees: d[a:b] = 0
        known[a:b] = True
    if not known.any(): return np.zeros_like(x)
    i = np.arange(n); d = gaussian_filter1d(np.interp(i, i[known], d[known]), 2.5)
    drift = gaussian_filter1d(rng.standard_normal(n), 40); drift *= .08 * humanize / (drift.std() + 1e-9)
    slow = gaussian_filter1d(m, 6)
    tgt = np.where(v, pitch.hz(slow + (m - slow) * vibrato + d + drift), 0)
    dur = len(x) / SR; k = np.arange(0, dur + .5, .5)
    j = .012 * humanize * rng.standard_normal(len(k)) + .012 * humanize; j[0] = j[-1] = 0
    ts = np.maximum.accumulate(np.clip(k - j, 0, dur)); k[-1] = dur; ts[-1] = dur
    keep = np.concatenate([[True], np.diff(k) > 1e-6]); 
    return audio.fit(psola.shift(x, f, tgt, formant, (k[keep], ts[keep])), len(x))


def choir(x, preset="duo", key=None, chords=None, convert=None, seed=0, progress=None):
    """Retourne [(nom, signal, panoramique, gain)]. `convert(signal, indice, nom)` change le timbre."""
    f, _ = pitch.f0(x); ns = pitch.notes(f); key = theory.tonality(ns, key); off = key["tuning"]
    med = np.median(f[f > 0]) if (f > 0).any() else 200
    out, P = [], PRESETS[preset]
    for i, (name, deg, form, pn, g) in enumerate(P):
        # registre : ramène les chœurs féminins au-dessus et masculins au-dessous selon la voix source
        o = 0
        if preset == "choeur_feminin" and med < 180: o = 7
        if preset == "choeur_masculin" and med > 230: o = -7
        if preset == "choeur_mixte": o = 7 if (i < 2 and med < 180) else -7 if (i >= 2 and med > 230) else 0
        y = part(x, f, ns, deg + o, form, key, off, chords, seed + i, vibrato=.6)
        if convert: y = convert(y, i, name)
        y = dsp.eq(y, hp=140, presence=-2, high=-1)     # se place derrière la voix principale
        out.append((name, y.astype(np.float32), pn, g))
        if progress: progress((i + 1) / len(P))
    return out
