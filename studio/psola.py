"""TD-PSOLA : hauteur, formants et temps modifiés indépendamment.

Les zones non voisées (consonnes, souffles) sont recopiées telles quelles : c'est ce qui
protège l'articulation des langues riches en consonnes (gb, kp, ʋ, ƒ...)."""
from __future__ import annotations
import numpy as np
from numba import njit
from .config import SR


@njit(cache=True)
def _marks(x, per, voiced, unv):
    """Marques d'analyse : maxima calés par corrélation avec la période précédente."""
    n, out, vo = len(x), [], []
    t, prev = 0, False
    while t < n:
        if not voiced[t]:
            out.append(t); vo.append(False); t += unv; prev = False; continue
        T = int(per[t])
        if not prev:
            a, b = t, min(n, t + T)
            best, k = -1e9, t
            for j in range(a, b):
                if x[j] > best: best, k = x[j], j
        else:
            last = out[-1]; r = max(2, T // 5); h = T // 2
            best, k = -1e18, last + T
            for c in range(last + T - r, last + T + r + 1):
                if c + h >= n or last - h < 0: continue
                s, e = 0.0, 1e-9
                for j in range(-h, h, 2):
                    s += x[last + j] * x[c + j]; e += x[c + j] ** 2
                s = s / np.sqrt(e)
                if s > best: best, k = s, c
        if k >= n: break
        if not voiced[k]: prev = False; t = k + 1 if k >= t else t + 1; continue
        out.append(k); vo.append(True); prev = True
        t = k + 1
        # avance jusqu'à la prochaine position candidate
        nx = k + int(per[k])
        if nx >= n: break
        t = nx if voiced[nx] else k + int(per[k]) // 2
        if not voiced[t]:
            while t < n and not voiced[t] and t < nx: t += 1
            prev = False
    return np.array(out), np.array(vo)


@njit(cache=True)
def _synth(x, marks, vo, per, per_t, tmap, form, n_out, unv):
    n, y, w = len(x), np.zeros(n_out + 1), np.zeros(n_out + 1)
    t, k = 0.0, 0
    while t < n_out:
        src = tmap[int(t)]
        while k + 1 < len(marks) and abs(marks[k + 1] - src) <= abs(marks[k] - src): k += 1
        while k > 0 and abs(marks[k - 1] - src) < abs(marks[k] - src): k -= 1
        m = marks[k]
        if vo[k]:
            h, r, step = int(per[m]), form[min(int(t), n_out - 1)], per_t[min(int(src), n - 1)]
            c = t
        else:                       # recopie : garde le décalage exact marque <-> source
            h, r, step = unv, 1.0, float(unv)
            c = t + (m - src)
        ho = int(h / r)
        c0 = int(round(c))
        for j in range(-ho, ho + 1):
            o = c0 + j
            if o < 0 or o >= n_out: continue
            p = m + j * r
            i = int(np.floor(p)); fr = p - i
            if i < 0 or i + 1 >= n: continue
            g = 0.5 + 0.5 * np.cos(np.pi * j / (ho + 1))
            y[o] += g * (x[i] * (1 - fr) + x[i + 1] * fr); w[o] += g
        t += max(16.0, step)
    for i in range(n_out): y[i] /= max(w[i], 0.6)
    return y[:n_out]


def shift(x, f0_src, f0_tgt, formant=1.0, times=None, sr=SR, hop=.01):
    """f0_src/f0_tgt : Hz au pas `hop` (0 = non voisé), dans le temps de la source.
    formant : rapport des formants (>1 = conduit vocal plus court, voix plus claire).
    times : (t_sortie, t_source) croissants pour déformer le temps."""
    n = len(x)
    t = np.arange(n) / sr
    g = np.arange(len(f0_src)) * hop
    v = f0_src > 0
    if v.sum() < 3: return x.copy()
    fs = np.interp(t, g[v], f0_src[v])
    ft = np.interp(t, g[v], np.where(f0_tgt > 0, f0_tgt, f0_src)[v])
    voiced = v[np.minimum((t / hop + .5).astype(int), len(v) - 1)]
    if times is None:
        n_out, tmap = n, np.arange(n, dtype=np.float64)
    else:
        to, ts = map(np.asarray, times)
        n_out = int(to[-1] * sr); tmap = np.clip(np.interp(np.arange(n_out) / sr, to, ts) * sr, 0, n - 1)
    form = np.full(n_out, float(formant))
    unv = int(sr * .004)
    per = sr / np.clip(fs, 50, 1500)
    mk, vo = _marks(x.astype(np.float64), per, voiced, unv)
    return _synth(x.astype(np.float64), mk, vo, per, sr / np.clip(ft, 50, 1500), tmap, form, n_out, unv).astype(np.float32)
