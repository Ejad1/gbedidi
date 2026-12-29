"""Hauteur vocale (RMVPE via ONNX Runtime) et segmentation en notes."""
from __future__ import annotations
from functools import lru_cache
import numpy as np
from .config import RMVPE, SR, threads
from . import audio

HOP = 0.01  # s : pas de toutes les courbes de hauteur du studio


@lru_cache(4)
def session(path: str):
    import onnxruntime as ort
    if hasattr(ort, "preload_dlls") and "CUDAExecutionProvider" in ort.get_available_providers(): import torch; ort.preload_dlls()      # bibliothèques CUDA livrées avec PyTorch
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads()
    o.enable_cpu_mem_arena = False       # rend la mémoire entre deux appels
    prov = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
    return ort.InferenceSession(path, o, providers=prov)


@lru_cache(1)
def _mel():
    import librosa
    return librosa.filters.mel(sr=16000, n_fft=1024, n_mels=128, fmin=30, fmax=8000, htk=True)


def _salience(x16):
    import librosa
    m = np.log(np.maximum(_mel() @ np.abs(librosa.stft(x16, n_fft=1024, hop_length=160, pad_mode="reflect")), 1e-5))
    n = m.shape[1]
    m = np.pad(m, ((0, 0), (0, -n % 32)))
    s = session(str(RMVPE))
    return s.run(None, {s.get_inputs()[0].name: m[None].astype(np.float32)})[0][0][:n]


def f0(x, sr=SR, thresh=0.03):
    """Retourne (f0 en Hz, 0 si non voisé ; confiance) au pas de 10 ms."""
    x16 = audio.resample(x, sr, 16000)
    n = len(x16) // 160 + 1
    seg, ov, sal = 30 * 16000, 16000, np.zeros((n, 360), np.float32)
    for a in range(0, max(1, len(x16) - ov), seg - ov):      # blocs de 30 s : mémoire bornée
        h = _salience(np.pad(x16[a:a + seg], (0, max(0, 2048 - len(x16[a:a + seg])))))
        i, skip = a // 160, (ov // 320 if a else 0)
        k = min(len(h), n - i)
        sal[i + skip:i + k] = h[skip:k]
    c = np.pad(sal, ((0, 0), (4, 4)))
    cents = np.pad(20 * np.arange(360) + 1997.3794084376191, 4)
    idx = sal.argmax(1)[:, None] + np.arange(9)
    w = np.take_along_axis(c, idx, 1)
    f = 10 * 2 ** ((w * cents[idx]).sum(1) / np.maximum(w.sum(1), 1e-9) / 1200)
    conf = sal.max(1)
    f[conf <= thresh] = 0
    return f.astype(np.float32), conf


def midi(f): 
    with np.errstate(divide="ignore"):
        return np.where(f > 0, 69 + 12 * np.log2(np.maximum(f, 1e-6) / 440), np.nan)


def hz(m): return 440 * 2 ** ((np.asarray(m, float) - 69) / 12)


def contour(f):
    """Hauteur MIDI interpolée dans les zones non voisées + masque voisé."""
    v = f > 0
    if v.sum() < 2: return np.zeros(len(f)), v
    i = np.arange(len(f))
    return np.interp(i, i[v], midi(f[v])), v


def notes(f, x=None, sr=SR, min_dur=.08, jump=.7):
    """Découpe la courbe en notes : ruptures de voisement ou plateau qui change de hauteur.
    Chaque note : start, end (s), midi (médiane robuste), dev (instabilité, cents)."""
    from scipy.ndimage import median_filter
    m, v = contour(f)
    if not v.any(): return []
    # comble les micro-trous de voisement (<30 ms)
    s = median_filter(m, 9)
    out, i, n = [], 0, len(f)
    gap = 0
    start, ref = None, []
    def close(a, b):
        idx = np.arange(a, b)[v[a:b]]
        if len(idx) * HOP >= min_dur:
            k = len(idx) // 6                       # attaque et chute exclues
            core = m[idx][k:len(idx) - k]
            c = float(np.median(core))
            out.append({"start": round(a * HOP, 3), "end": round(b * HOP, 3), "midi": round(c, 3),
                        "dev": round(float(np.std(core)) * 100, 1)})
    pend = 0
    for i in range(n):
        if not v[i]:
            gap += 1
            if start is not None and gap > 3: close(start, i - gap + 1); start = None
            continue
        gap = 0
        if start is None: start, ref, pend = i, [s[i]], 0; continue
        if abs(s[i] - np.median(ref[-40:])) > jump:
            pend += 1
            if pend >= 6:                # 60 ms sur une nouvelle hauteur = nouvelle note
                close(start, i - pend + 1); start, ref, pend = i - pend + 1, list(s[i - pend + 1:i + 1]), 0
        else: pend = 0; ref.append(s[i])
    if start is not None: close(start, n)
    return out
