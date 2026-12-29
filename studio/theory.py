"""Tonalité, accordage, tempo et mesures : adaptés à une voix seule, qui n'est pas calée sur la=440 Hz."""
from __future__ import annotations
import numpy as np

NAMES = ["Do", "Do#", "Ré", "Mib", "Mi", "Fa", "Fa#", "Sol", "Lab", "La", "Sib", "Si"]
MAJ, MIN = [0, 2, 4, 5, 7, 9, 11], [0, 2, 3, 5, 7, 8, 10]
_KMAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_KMIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def tuning(notes):
    """Décalage d'accordage (cents, -50..50) : moyenne circulaire pondérée par la durée."""
    if not notes: return 0.0, 0.0
    m = np.array([n["midi"] for n in notes]); w = np.array([min(n["end"] - n["start"], 1.5) for n in notes])
    z = (w * np.exp(2j * np.pi * m)).sum() / w.sum()
    return float(np.angle(z) / (2 * np.pi) * 100), float(abs(z))


def q(n):
    """Hauteur d'une note dans le repère du chanteur (dérive retirée)."""
    return n["midi"] - n.get("ref", 0.0) / 100


def tonality(notes, forced=None, step=5, span=150):
    """Estime ensemble la tonalité et la référence d'accordage, qui dérive lentement quand on chante
    sans instrument. Pour chaque tonalité, un Viterbi cherche le chemin d'accordage le plus régulier ;
    la tonalité qui explique le mieux les notes avec le moins de dérive l'emporte.
    Écrit n["ref"] (cents) dans chaque note et retourne la tonalité."""
    nm = lambda t, m: f"{NAMES[t]} {'majeur' if m == 'maj' else 'mineur'}"
    if not notes: return {"tonic": 0, "mode": "maj", "name": "Do majeur", "confidence": 0.0, "alternatives": [], "tuning": 0.0, "drift": 0.0, "histogram": [0] * 12}
    m = np.array([n["midi"] for n in notes]); t = np.array([(n["start"] + n["end"]) / 2 for n in notes])
    w = np.array([min(n["end"] - n["start"], 1.0) / (1 + n["dev"] / 40) for n in notes])
    O = np.arange(-span, span + 1, step); res = []
    D = (O[:, None] - O[None]) / 100.0
    for mode, prof, sc in (("maj", _KMAJ, MAJ), ("min", _KMIN, MIN)):
        for k in range(12):
            if forced and (k, mode) != (forced["tonic"], forced["mode"]): continue
            deg = np.array(sorted({(k + s) % 12 for s in sc})); grid = np.concatenate([deg - 12, deg, deg + 12])
            x = (m[:, None] - O[None] / 100) % 12                       # notes x décalages
            d = np.abs(x[..., None] - grid).min(-1)
            E = w[:, None] * np.minimum(d, .5) ** 2 * 12
            V, B = E[0] + (O / 100.0) ** 2 * .05, []
            for i in range(1, len(m)):
                C = V[None] + D ** 2 * (2.5 / max(t[i] - t[i - 1], .08)); j = C.argmin(1); B.append(j); V = C[np.arange(len(O)), j] + E[i]
            j = int(V.argmin()); path = [j]
            for bk in B[::-1]: j = int(bk[j]); path.append(j)
            o = O[path[::-1]]; h = np.bincount(np.round(m - o / 100).astype(int) % 12, w, 12)
            c = np.corrcoef(h, np.roll(prof, k))[0, 1] if h.std() > 0 else 0
            last = int(round(m[-1] - o[-1] / 100)) % 12
            res.append((V.min() / w.sum() - .22 * c - (.05 if last == k else 0), k, mode, o, h))
    res.sort(key=lambda r: r[0]); s, k, mode, o, h = res[0]
    for n, r in zip(notes, o): n["ref"] = float(r)
    conf = float(np.clip((res[1][0] - s) * 8, 0, 1)) if len(res) > 1 else 1.0
    return {"tonic": k, "mode": mode, "name": nm(k, mode), "confidence": round(conf, 2), "alternatives": [nm(r[1], r[2]) for r in res[1:4]],
            "tuning": round(float(np.average(o, weights=w)), 1), "drift": float(o.max() - o.min()), "histogram": [round(float(v), 2) for v in h]}


def scale(k): return [(k["tonic"] + s) % 12 for s in (MAJ if k["mode"] == "maj" else MIN)]


def beats(x, notes, sr, bpm=None, lo=60, hi=140):
    """Pulsation suivie dans le temps (le chanteur peut fluctuer).
    Retourne tempo, temps des pulsations et confiance."""
    import librosa
    hop = 480
    env = librosa.onset.onset_strength(y=x, sr=sr, hop_length=hop, aggregate=np.median)
    env = env / (env.max() + 1e-9)
    for n in notes:                        # attaques de notes : plus fiables que le flux spectral seul
        i = int(n["start"] * sr / hop)
        w = .6 + min(n["end"] - n["start"], 1.0)
        for d, g in ((-1, .5), (0, 1), (1, .5)):
            if 0 <= i + d < len(env): env[i + d] += g * w
    env = np.clip(env, 0, 2)
    fr = sr / hop
    ac = librosa.autocorrelate(env - env.mean())
    cand = np.arange(lo, hi + .1, .5)
    def score(b):
        L = 60 * fr / b
        s = sum(g * np.interp(L * k, np.arange(len(ac)), ac) for k, g in ((1, 1), (2, .8), (3, .4), (4, .6)))
        return s * np.exp(-.5 * (np.log2(b / 88) / .7) ** 2)
    sc = np.array([score(b) for b in cand])
    tempo = float(bpm or cand[sc.argmax()])
    conf = float(np.clip((sc.max() - np.median(sc)) / (ac[0] * 2.8 + 1e-9) * 2.5, 0, 1))
    _, bt = librosa.beat.beat_track(onset_envelope=env, sr=sr, hop_length=hop, bpm=tempo, tightness=300, trim=False)
    bt = np.asarray(bt) * hop / sr
    if len(bt) < 4: bt = np.arange(0, len(x) / sr, 60 / tempo)
    # prolonge aux deux extrémités, puis lisse la dérive (un musicien ne suit pas chaque écart)
    p = float(np.median(np.diff(bt)))
    while bt[0] - p > 0: bt = np.insert(bt, 0, bt[0] - p)
    while bt[-1] < len(x) / sr: bt = np.append(bt, bt[-1] + p)
    k = np.arange(len(bt)); lin = np.polyval(np.polyfit(k, bt, 1), k)
    r = bt - lin; ker = np.hanning(11); ker /= ker.sum()
    bt = lin + np.convolve(np.pad(r, 5, "edge"), ker, "valid")
    return {"bpm": round(60 / float(np.median(np.diff(bt))), 1), "beats": np.round(bt, 4).tolist(), "confidence": round(conf, 2)}


def phrases(f0, notes, min_gap=.35):
    """Phrases musicales : groupes de notes séparés par une respiration."""
    out = []
    for n in notes:
        if out and n["start"] - out[-1]["end"] < min_gap: out[-1]["end"] = n["end"]; out[-1]["n"] += 1
        else: out.append({"start": n["start"], "end": n["end"], "n": 1})
    return out
