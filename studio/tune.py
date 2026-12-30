"""Interprétation : justesse, stabilité, vibrato, rythme et dynamique."""
from __future__ import annotations
import numpy as np
from scipy.ndimage import gaussian_filter1d
from .config import SR
from . import audio, dsp, pitch, psola, theory

# correction : part de l'écart de justesse corrigée ; stability : part de la dérive lente retirée
LEVELS = {
    "naturel":   dict(correction=.35, stability=.15, transition=.09, rhythm=0.0, dynamics=.15),
    "leger":     dict(correction=.55, stability=.30, transition=.07, rhythm=0.0, dynamics=.25),
    "equilibre": dict(correction=.80, stability=.50, transition=.05, rhythm=.25, dynamics=.40),
    "prononce":  dict(correction=1.0, stability=.80, transition=.025, rhythm=.50, dynamics=.55),
}


def target(m, scale, cap=1.0):
    """Degré visé. Au-delà de `cap` demi-ton de l'échelle, on vise la note chromatique :
    mieux vaut une altération voulue qu'une mélodie (ou un ton lexical) réécrite."""
    c = min((k for k in range(int(m) - 3, int(m) + 5) if k % 12 in scale), key=lambda k: abs(k - m))
    if abs(c - m) > .6 * cap: c = int(round(m))
    return c


def curve(f, ns, scale, offset, correction=.55, stability=.3, transition=.07, vibrato=1.0, transpose=0.0, drift=1.0,
          retune_to_440=False, edits=None, preserve_glides=True, **_):
    """Calcule la courbe de hauteur cible. `edits` = {indice de note: hauteur MIDI imposée}."""
    m, v = pitch.contour(f)
    out, n = m.copy(), len(m)
    delta = np.zeros(n); known = np.zeros(n, bool); info = []
    edits = {int(k): float(x) for k, x in (edits or {}).items()}
    for i, nt in enumerate(ns):
        a, b = int(round(nt["start"] * 100)), min(n, int(round(nt["end"] * 100)))
        if b - a < 4: continue
        if i in edits: d = edits[i] - nt["midi"]
        else:
            ref = nt.get("ref", offset) / 100; tg = target(nt["midi"] - ref, scale) + ref
            # les notes brèves et très mobiles sont des ornements/glissés : on les corrige peu
            w = np.clip((b - a) / 15, .3, 1) * (np.clip(1.4 - nt["dev"] / 80, .2, 1) if preserve_glides else 1)
            d = (tg - nt["midi"]) * correction * w + drift * (offset / 100 - ref)   # la dérive lente est redressée à part
        seg = m[a:b]; slow = gaussian_filter1d(seg, 9, mode="nearest")      # dérive < ~3 Hz
        fast = seg - slow
        mid = np.clip(slow - nt["midi"], -.5, .5)                            # les glissés amples restent intacts
        out[a:b] = seg - stability * mid * np.hanning(b - a + 2)[1:-1] ** .3 + (vibrato - 1) * fast
        delta[a:b] = d; known[a:b] = True
        info.append({"i": i, "from": nt["midi"], "to": round(nt["midi"] + d, 3), "cents": round(d * 100)})
    if known.any():
        idx = np.arange(n); delta = np.interp(idx, idx[known], delta[known])
        delta = gaussian_filter1d(delta, max(.5, transition * 100 / 2), mode="nearest")
    out = out + delta + transpose - (offset / 100 if retune_to_440 else 0)
    return np.where(v, pitch.hz(out), 0).astype(np.float32), info


def rhythm_map(ns, beats, dur, strength, sub=2, max_shift=.09):
    """Rapproche les attaques des subdivisions de la pulsation : (t_sortie, t_source)."""
    b = np.asarray(beats); g = np.interp(np.arange(0, len(b) - 1, 1 / sub), np.arange(len(b)), b)
    to, ts = [0.0], [0.0]
    for n in ns:
        d = g[np.abs(g - n["start"]).argmin()] - n["start"]
        if abs(d) > max_shift or n["start"] - ts[-1] < .12: continue
        t = n["start"] + d * strength
        if t - to[-1] > .06: to.append(t); ts.append(n["start"])
    return np.array(to + [dur]), np.array(ts + [dur])


def even_dynamics(x, f, amount):
    """Rapproche le niveau des phrases sans écraser les accents (fenêtre lente de 400 ms)."""
    if amount <= 0: return x
    L = dsp._level(x, 400, SR)[::480]; v = audio.fit(f, len(L)) > 0
    if v.sum() < 10: return x
    g = np.clip((np.median(L[v]) - L) * amount, -8, 8) * v
    g = gaussian_filter1d(g, 12)
    return x * dsp.db(np.interp(np.arange(len(x)), np.arange(len(g)) * 480, g)).astype(np.float32)


def perform(x, level="leger", key=None, beats=None, vibrato=1.0, edits=None, transpose=0.0, formant=1.0,
            retune_to_440=False, expression=1.0, progress=None, pitch_at=None, **over):
    """Améliore l'interprétation. `expression` >1 accentue les nuances, <1 les lisse."""
    p = {**LEVELS[level], **{k: v for k, v in over.items() if v is not None}}
    f, _ = pitch.f0(x); ns = pitch.notes(f)
    if progress: progress(.4)
    if not ns: raise ValueError("Aucune note chantée détectée dans cet enregistrement.")
    if pitch_at:                                # notes déplacées à la main, retrouvées par leur instant : insensible à un redécoupage
        edits = dict(edits or {})
        for t, m in pitch_at:
            i = min(range(len(ns)), key=lambda i: max(ns[i]["start"] - t, t - ns[i]["end"], 0))
            if ns[i]["start"] - .12 <= t <= ns[i]["end"] + .12: edits[str(i)] = m
    k = theory.tonality(ns, key); off = k["tuning"]
    tgt, info = curve(f, ns, set(theory.scale(k)), off, vibrato=vibrato, edits=edits, transpose=transpose,
                      retune_to_440=retune_to_440, **p)
    times = None
    if p["rhythm"] and beats: times = rhythm_map(ns, beats, len(x) / SR, p["rhythm"])
    y = psola.shift(x, f, tgt, formant, times)
    y = even_dynamics(y, audio.fit(f, len(y) // 480 + 1), p["dynamics"])
    if expression != 1:
        L = dsp._level(y, 250, SR); ref = np.median(L[L > -45]) if (L > -45).any() else -20
        y = y * dsp.db(np.clip((L - ref) * (expression - 1), -9, 6)).astype(np.float32)
    if progress: progress(1)
    return y.astype(np.float32), {"key": k["name"], "tuning_cents": round(off), "drift_cents": round(k["drift"]), "corrections": info,
                                  "mean_correction_cents": round(float(np.mean([abs(i["cents"]) for i in info])), 1) if info else 0}
