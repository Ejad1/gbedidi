"""Métriques objectives. Elles complètent l'écoute par des locuteurs natifs, sans la remplacer."""
from __future__ import annotations
import sys
from functools import lru_cache
import numpy as np
from scipy import signal
from .config import CAMPPLUS, SEEDVC_SRC, SR
from . import audio, dsp, pitch, rvc


@lru_cache(1)
def _campplus():
    import torch
    if not CAMPPLUS.exists() or not SEEDVC_SRC.exists(): return None
    sys.path.insert(0, str(SEEDVC_SRC))
    try: from modules.campplus.DTDNN import CAMPPlus
    finally: sys.path.pop(0)
    m = CAMPPlus(feat_dim=80, embedding_size=192); m.load_state_dict(torch.load(CAMPPLUS, map_location="cpu", weights_only=True))
    return m.eval()


def speaker(x):
    """Empreinte vocale normalisée (CAM++), ou None si le modèle n'est pas installé."""
    import torch, torchaudio
    m = _campplus()
    if m is None: return None
    w = torch.from_numpy(audio.resample(x, SR, 16000))[None]
    f = torchaudio.compliance.kaldi.fbank(w, num_mel_bins=80, dither=0, sample_frequency=16000)
    with torch.inference_mode(): e = m((f - f.mean(0, keepdim=True))[None])[0].numpy()
    return e / np.linalg.norm(e)


def melody(fa, fb):
    """Conservation de la mélodie : écart médian (transposition globale retirée), erreurs > 50 cents, voisement."""
    n = min(len(fa), len(fb)); a, b = fa[:n], fb[:n]; v = (a > 0) & (b > 0)
    if v.sum() < 20: return {}
    c = 1200 * np.log2(b[v] / a[v]); t = np.median(c); e = np.abs(c - t)
    return {"transposition_cents": round(float(t)), "f0_error_cents": round(float(np.median(e)), 1),
            "f0_gross_error": round(float((e > 50).mean()), 3), "voicing_error": round(float(((a > 0) != (b > 0)).mean()), 3)}


def tones(fa, fb, hop=5):
    """Préservation des tons : corrélation des mouvements locaux de hauteur (pente sur 50 ms).
    Un ton lexical est porté par ces mouvements relatifs, pas par la hauteur absolue."""
    n = min(len(fa), len(fb)); a, b = pitch.midi(fa[:n]), pitch.midi(fb[:n])
    da, db_ = a[hop:] - a[:-hop], b[hop:] - b[:-hop]; v = np.isfinite(da) & np.isfinite(db_) & (np.abs(da) < 6) & (np.abs(db_) < 6)
    if v.sum() < 20: return {}
    mv = v & (np.abs(da) > .5)
    return {"tone_corr": round(float(np.corrcoef(da[v], db_[v])[0, 1]), 3),
            "tone_direction": round(float((np.sign(da[mv]) == np.sign(db_[mv])).mean()), 3) if mv.sum() > 10 else None}


def phonetic(x, y):
    """Fidélité phonétique indépendante de la langue : similarité ContentVec trame à trame,
    rapportée au hasard (trames mélangées). 1 = identique, 0 = sans rapport."""
    n = min(len(x), len(y)); a, b = rvc.content(x[:n]), rvc.content(y[:n]); m = min(len(a), len(b)); a, b = a[:m], b[:m]
    L = dsp._level(x[:n], 25, SR)[::960]; act = audio.fit(L, m) > np.percentile(L, 75) - 30
    mu = a.mean(0); a, b = a - mu, b - b.mean(0)
    cos = lambda p, q: (p * q).sum(1) / (np.linalg.norm(p, axis=1) * np.linalg.norm(q, axis=1) + 1e-9)
    s = np.max([cos(a[2:-2], b[2 + d:m - 2 + d]) for d in (-1, 0, 1)], 0)[act[2:-2]].mean()
    r = np.max([cos(a[2:-2], np.roll(b, 37 + 11 * d, 0)[2:-2]) for d in range(3)], 0)[act[2:-2]].mean()
    return round(float((s - r) / (1 - r)), 3)


def artifacts(y):
    """Défauts audibles probables : trous dans les notes, clics, saturation, souffle métallique."""
    f, _ = pitch.f0(y); L = dsp._level(y, 10, SR)[::480]; v = audio.fit(f, len(L)) > 0
    med = signal.medfilt(L, 21); drop = int((np.diff((v & (L < med - 15)).astype(int)) == 1).sum())
    d = np.abs(np.diff(y, 2)); loc = np.convolve(d, np.ones(480) / 480, "same") + 1e-4; clicks = int((np.diff(np.flatnonzero(d > 25 * loc), prepend=-9999) > 480).sum())
    _, _, S = signal.stft(y, SR, nperseg=1024, noverlap=544); P = np.abs(S[:, :]) ** 2 + 1e-12; hf = P[int(9000 / 46.9):].sum(0) / P.sum(0)
    return {"dropouts": drop, "clicks": clicks, "clipped": int((np.abs(y) > .998).sum()), "hf_ratio_db": round(float(10 * np.log10(np.mean(hf[audio.fit(f, len(hf)) > 0]) + 1e-9)), 1) if v.any() else None}


def compare(x, y, target=None):
    """x : source, y : résultat, target : enregistrement de la voix visée (facultatif)."""
    fa, fb = pitch.f0(x)[0], pitch.f0(y)[0]
    r = {**melody(fa, fb), **tones(fa, fb), "phonetic": phonetic(x, y), **artifacts(y)}
    e = speaker(y)
    if e is not None:
        r["similarity_to_source"] = round(float(e @ speaker(x)), 3)
        if target is not None: r["similarity_to_target"] = round(float(e @ speaker(target)), 3)
    return r
