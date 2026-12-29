"""Nettoyage et restauration de la voix."""
from __future__ import annotations
import subprocess, tempfile
from pathlib import Path
import numpy as np
from scipy import signal
from .config import DEMUCS, SR, deepfilter, device, threads
from . import audio, dsp


def denoise(x, amount=.7):
    """DeepFilterNet 3 (modèle de parole). `amount` limite l'atténuation : au-delà de ~25 dB,
    il commence à manger les notes tenues et les fins de phrases."""
    exe = deepfilter()
    if not exe: raise RuntimeError("DeepFilterNet absent : lancez scripts/install.py")
    if amount <= 0: return x
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "in.wav"
        import soundfile as sf
        pk = max(1.0, float(np.abs(x).max()) / .98)
        sf.write(src, x / pk, SR, subtype="PCM_16")
        r = subprocess.run([exe, "-D", "-a", str(round(6 + 34 * amount)), "-o", str(Path(d) / "o"), str(src)],
                           capture_output=True, text=True)
        out = Path(d) / "o" / "in.wav"
        if not out.exists(): raise RuntimeError(f"DeepFilterNet a échoué : {r.stderr[-300:]}")
        return audio.fit(audio.load(out), len(x)) * pk


def dehum(x):
    """Retire un ronflement secteur 50/60 Hz seulement s'il est réellement présent."""
    f, p = signal.welch(x, SR, nperseg=32768)
    for base in (50, 60):
        i, bg = np.argmin(abs(f - base)), np.median(p[(f > base - 15) & (f < base + 15)])
        if p[i] > 30 * bg:
            for k in range(1, 5):
                b, a = signal.iirnotch(base * k, 35, SR); x = signal.filtfilt(b, a, x)
    return x.astype(np.float32)


def declick(x, k=9.0):
    """Interpole les impulsions isolées (< 1 ms) très au-dessus du résidu de prédiction local."""
    r = np.abs(np.diff(x, 2, prepend=0, append=0))
    loc = signal.medfilt(r[::16], 201).repeat(16)
    loc = np.interp(np.arange(len(x)), np.arange(len(loc)), loc) + 1e-5
    bad = r > k * 6 * loc
    lab = np.flatnonzero(np.diff(np.concatenate([[0], bad, [0]])))
    y = x.copy(); fixed = 0
    for a, b in zip(lab[::2], lab[1::2]):
        if b - a > 48: continue
        a, b = max(1, a - 6), min(len(x) - 2, b + 6)
        y[a:b] = np.interp(np.arange(a, b), [a - 1, b], [x[a - 1], x[b]]); fixed += 1
    return y, fixed


def dereverb(x, amount=.5, t60=.7):
    """Filtrage de la réverbération tardive prédite à partir du passé du signal. Expérimental : gain de quelques dB,
    volontairement borné car au-delà les paroles se dégradent (mesures dans docs/RESULTATS.md)."""
    if amount <= 0: return x
    n, hop, d = 2048, 480, 6                                   # 60 ms : avant, réflexions utiles à l'intelligibilité
    _, _, S = signal.stft(x, nperseg=n, noverlap=n - hop, boundary="even")
    P = signal.lfilter([.5], [1, -.5], np.abs(S) ** 2, axis=1)
    late = np.pad(P, ((0, 0), (d, 0)))[:, :P.shape[1]] * np.exp(-13.8 * d * hop / SR / t60)
    snr = signal.lfilter([.4], [1, -.6], np.maximum(P - late, 0) / np.maximum(late, 1e-14), axis=1)
    g = np.maximum(snr / (snr + 2.5 * amount), 10 ** (-24 * amount / 20)) ** min(1, 1.4 * amount)
    return dsp.istft(S * signal.convolve2d(g, np.ones((5, 1)) / 5, mode="same", boundary="symm"), len(x))


def bandwidth(x):
    """Fréquence au-dessus de laquelle il n'y a plus de signal (codec téléphonique)."""
    f, p = signal.welch(x, SR, nperseg=4096)
    c = np.cumsum(10 * np.log10(p + 1e-14) > 10 * np.log10(p.max()) - 72)
    ok = 10 * np.log10(p + 1e-14) > 10 * np.log10(p.max()) - 72
    return float(f[np.flatnonzero(ok)[-1]]) if ok.any() else 0.0


def excite(x, amount=.4):
    """Restaure un peu d'air au-dessus de la bande coupée par un codec : harmoniques générées par
    saturation douce de la bande 3-7 kHz. Ajoute de la brillance, ne retrouve pas l'information perdue."""
    if amount <= 0: return x
    bw = np.clip(bandwidth(x), 4000, 16000)
    s = signal.sosfilt(signal.butter(4, [bw * .45, bw * .95], "bp", fs=SR, output="sos"), x)
    e = np.tanh(6 * s / (np.abs(s).max() + 1e-9)) ** 2 * np.sign(s) * np.abs(s).max()
    e = signal.sosfilt(signal.butter(6, bw * .95, "hp", fs=SR, output="sos"), e)
    return (x + amount * e).astype(np.float32)


def separate(path, progress=None):
    """Séparation voix / instruments par HTDemucs. Retourne (voix mono, instrumental stéréo) à 48 kHz."""
    import torch
    from .demucs_load import load_htdemucs
    torch.set_num_threads(threads())
    net = load_htdemucs(DEMUCS).to(device())
    x = audio.load(path, 44100, mono=False).T
    mu, sd = x.mean(), x.std() + 1e-8
    seg, hop = int(44100 * 7.8), int(44100 * 5.85)
    n = x.shape[1]; win = np.concatenate([np.arange(1, seg // 2 + 1), np.arange(seg - seg // 2, 0, -1)]).astype(np.float32); win /= win.max()
    out, w = np.zeros((2, n), np.float32), np.zeros(n, np.float32)
    starts = list(range(0, n, hop)); vi = net.sources.index("vocals")
    with torch.inference_mode():
        for i, a in enumerate(starts):
            c = (x[:, a:a + seg] - mu) / sd; m = c.shape[1]
            y = net(torch.from_numpy(np.pad(c, ((0, 0), (0, seg - m)))).float()[None].to(device()))[0, vi, :, :m].cpu().numpy()
            out[:, a:a + m] += y * win[:m]; w[a:a + m] += win[:m]
            if progress: progress((i + 1) / len(starts))
    v = out / np.maximum(w, 1e-6) * sd
    return audio.resample(v.mean(0), 44100, SR), audio.resample((x - v).T, 44100, SR)


def clean(x, denoise_amt=.6, dereverb_amt=0.0, deess_amt=.4, eq=True, comp=.4, restore=0.0, declick_on=True,
          target=-16.0, progress=None):
    """Chaîne de nettoyage. Chaque étape est désactivable ; l'original n'est jamais modifié."""
    step = lambda p: progress and progress(p)
    x = dehum(x)
    if declick_on: x, _ = declick(x)
    step(.1)
    x = denoise(x, denoise_amt); step(.6)
    x = dereverb(x, dereverb_amt)
    x = dsp.biquad(dsp.biquad(x, "hp", 75), "hp", 75)
    if restore: x = excite(x, restore)
    if eq: x = dsp.eq(x, mid=-1.0, presence=1.5, high=1.5)
    x = dsp.deess(x, deess_amt); step(.8)
    if comp:
        x = x * dsp.db(-20 - dsp.lufs(x))
        x = dsp.compress(x, thresh=-22, ratio=1 + 3 * comp, attack=10, release=140)
    x = dsp.loudness(x, target); step(1)
    return x
