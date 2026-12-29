"""Traitements du signal du studio (sans dépendance GPL)."""
from __future__ import annotations
import numpy as np
from numba import njit
from scipy import signal
from .config import SR

db = lambda v: 10 ** (v / 20)


def to_db(x): return 20 * np.log10(np.maximum(x, 1e-9))


def biquad(x, kind, f, gain=0.0, q=0.707, sr=SR):
    """Filtres RBJ : peak, lowshelf, highshelf, hp, lp."""
    A, w = 10 ** (gain / 40), 2 * np.pi * min(f, sr * .49) / sr
    c, al = np.cos(w), np.sin(w) / (2 * q)
    s = 2 * np.sqrt(A) * al
    b, a = {
        "peak": lambda: ([1 + al * A, -2 * c, 1 - al * A], [1 + al / A, -2 * c, 1 - al / A]),
        "lowshelf": lambda: ([A * ((A + 1) - (A - 1) * c + s), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - s)],
                             [(A + 1) + (A - 1) * c + s, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - s]),
        "highshelf": lambda: ([A * ((A + 1) + (A - 1) * c + s), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - s)],
                              [(A + 1) - (A - 1) * c + s, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - s]),
        "hp": lambda: ([(1 + c) / 2, -(1 + c), (1 + c) / 2], [1 + al, -2 * c, 1 - al]),
        "lp": lambda: ([(1 - c) / 2, 1 - c, (1 - c) / 2], [1 + al, -2 * c, 1 - al]),
    }[kind]()
    b, a = np.array(b) / a[0], np.array(a) / a[0]
    return signal.lfilter(b, a, x, axis=0).astype(np.float32)


def eq(x, low=0.0, mid=0.0, high=0.0, hp=0.0, presence=0.0):
    if hp: x = biquad(biquad(x, "hp", hp), "hp", hp)
    if low: x = biquad(x, "lowshelf", 180, low)
    if mid: x = biquad(x, "peak", 900, mid, .8)
    if presence: x = biquad(x, "peak", 3600, presence, .9)
    if high: x = biquad(x, "highshelf", 8000, high)
    return x


@njit(cache=True)
def _smooth(g, at, rl):
    out, s = np.empty_like(g), 0.0
    for i in range(len(g)):
        s = g[i] + (at if g[i] < s else rl) * (s - g[i])
        out[i] = s
    return out


def _level(x, ms, sr):
    p = np.square(x if x.ndim == 1 else np.abs(x).max(1)).astype(np.float64)
    n = max(1, int(sr * ms / 1000))
    return to_db(np.sqrt(np.maximum(signal.lfilter([1 / n], [1, -(1 - 1 / n)], p), 1e-18)))


def compress(x, thresh=-20.0, ratio=3.0, attack=8.0, release=120.0, knee=6.0, makeup=0.0, key=None, sr=SR):
    """Compresseur feed-forward à genou doux ; `key` = signal de commande (sidechain)."""
    over = _level(x if key is None else key, 5, sr) - thresh
    over = np.where(over < -knee / 2, 0, np.where(over > knee / 2, over, (over + knee / 2) ** 2 / (2 * knee)))
    g = _smooth(-over * (1 - 1 / ratio), np.exp(-1 / (sr * attack / 1000)), np.exp(-1 / (sr * release / 1000)))
    g = db(g + makeup).astype(np.float32)
    return x * (g if x.ndim == 1 else g[:, None])


def deess(x, amount=0.5, sr=SR):
    """Atténue 5–10 kHz uniquement quand cette bande domine le reste de la voix."""
    if amount <= 0: return x
    sos = signal.butter(2, [5000, 10500], "bp", fs=sr, output="sos")
    s = signal.sosfiltfilt(sos, x).astype(np.float32)
    over = np.maximum(_level(s, 4, sr) - _level(x, 30, sr) + 9, 0)
    gate = _level(s, 4, sr) > -48
    g = _smooth(-np.minimum(over * amount * gate, 12 * amount), np.exp(-1 / (sr * .001)), np.exp(-1 / (sr * .04)))
    return x + s * (db(g).astype(np.float32) - 1)


def limiter(x, ceiling=-1.0, sr=SR):
    """Limiteur à anticipation (5 ms), crêtes estimées par suréchantillonnage x4."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    up = np.abs(signal.resample_poly(x, 4, 1, axis=0))
    up = up if up.ndim == 1 else up.max(1)
    pk = up[:len(x) * 4].reshape(-1, 4).max(1)
    c = db(ceiling)
    g = np.minimum(1, c / np.maximum(pk, 1e-9))
    n = int(sr * .005)
    g = minimum_filter1d(g, 2 * n + 1)
    rel = np.exp(-1 / (sr * .08))
    g = _smooth(to_db(g), 0.0, rel)
    g = db(np.minimum(uniform_filter1d(g, n), 0)).astype(np.float32)
    return x * (g if x.ndim == 1 else g[:, None])


def lufs(x, sr=SR):
    import pyloudnorm as pyln
    if len(x) < sr * .45: x = np.pad(x, [(0, int(sr * .5))] + [(0, 0)] * (x.ndim - 1))
    return float(pyln.Meter(sr).integrated_loudness(x.astype(np.float64)))


def loudness(x, target=-16.0, ceiling=-1.0, sr=SR):
    """Normalisation LUFS puis limiteur ; 2 passes car la limitation baisse le niveau."""
    for _ in range(2):
        l = lufs(x, sr)
        if not np.isfinite(l): return x
        x = limiter(x * db(float(np.clip(target - l, -40, 30))), ceiling, sr)
    return x.astype(np.float32)


def reverb_ir(seconds=1.8, predelay=.02, bright=6000, seed=3, sr=SR):
    """Réponse impulsionnelle stéréo synthétique : réflexions précoces + queue diffuse
    dont les aigus s'éteignent plus vite que les graves."""
    rng = np.random.default_rng(seed)
    n = int(sr * seconds)
    t = np.arange(n) / sr
    ir = np.zeros((n, 2))
    for lo, hi, k in ((120, 500, 1.0), (500, 2000, .9), (2000, bright, .55), (bright, 14000, .28)):
        sos = signal.butter(2, [lo, hi], "bp", fs=sr, output="sos")
        ir += signal.sosfilt(sos, rng.standard_normal((n, 2)), axis=0) * np.exp(-6.9 * t / (seconds * k))[:, None]
    ir *= np.minimum(1, t / .03)[:, None]
    for _ in range(14):
        i = int(sr * rng.uniform(.004, .055)); ir[i] += rng.uniform(-1, 1, 2) * .8 * np.exp(-i / sr / .04)
    ir = np.concatenate([np.zeros((int(sr * predelay), 2)), ir])
    return (ir / np.sqrt((ir ** 2).sum(0).mean())).astype(np.float32)


def reverb(x, **kw):
    """Signal 100 % réverbéré (stéréo), même longueur que x."""
    ir = reverb_ir(**kw)
    s = x if x.ndim == 2 else np.repeat(x[:, None], 2, 1)
    return signal.fftconvolve(s, ir, axes=0)[:len(s)].astype(np.float32)


def delay(x, time=.35, feedback=.3, taps=5, sr=SR):
    """Délai ping-pong (signal traité seul)."""
    s = x if x.ndim == 1 else x.mean(1)
    s = biquad(biquad(s, "hp", 250), "lp", 4500)
    out, d = np.zeros((len(s), 2), np.float32), int(time * sr)
    for k in range(1, taps + 1):
        if k * d < len(s): out[k * d:, k % 2] += s[:len(s) - k * d] * feedback ** (k - 1)
    return out


def pan(x, p=0.0):
    """Panoramique à puissance constante, p dans [-1, 1]."""
    s = x if x.ndim == 2 else np.repeat(x[:, None], 2, 1)
    a = (np.clip(p, -1, 1) + 1) * np.pi / 4
    return s * np.array([np.cos(a), np.sin(a)], np.float32) * np.float32(np.sqrt(2))


def envelope(x, hop=480, order=60, n_fft=2048):
    """Enveloppe spectrale log (cepstre tronqué) -> (freq, frames), avec la STFT."""
    f = signal.get_window("hann", n_fft)
    _, _, S = signal.stft(x, nperseg=n_fft, noverlap=n_fft - hop, window=f, boundary="even")
    L = np.log(np.abs(S) + 1e-7)
    c = np.fft.irfft(L, axis=0)
    c[order:-order + 1] = 0
    return S, np.fft.rfft(c, axis=0).real


def istft(S, n, hop=480, n_fft=2048):
    _, y = signal.istft(S, nperseg=n_fft, noverlap=n_fft - hop, window="hann", boundary=True)
    return np.pad(y, (0, max(0, n - len(y))))[:n].astype(np.float32)
