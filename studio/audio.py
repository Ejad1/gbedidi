"""Lecture, écriture et vérification des fichiers audio."""
from __future__ import annotations
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
from .config import SR, ffmpeg

EXTS = {".wav", ".mp3", ".ogg", ".opus", ".m4a", ".flac", ".aac"}


def load(path, sr: int = SR, mono: bool = True) -> np.ndarray:
    """Décode via FFmpeg. Mono -> (n,), stéréo -> (n, 2), float32."""
    ch = 1 if mono else 2
    r = subprocess.run([ffmpeg(), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", str(ch),
                        "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, np.float32).copy()
    if r.returncode or not len(x):
        raise ValueError(f"Fichier audio illisible : {Path(path).name} ({r.stderr.decode(errors='replace')[:200]})")
    return x if mono else x.reshape(-1, 2)


def save(path, x: np.ndarray, sr: int = SR) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    x = np.asarray(x, np.float32)
    if not np.isfinite(x).all():
        raise ValueError("Signal invalide (NaN/Inf) : écriture refusée.")
    peak = float(np.abs(x).max()) if x.size else 0
    if peak > 0.999:            # jamais d'écrêtage silencieux
        x = x * (0.999 / peak)
    sf.write(path, x, sr, subtype="PCM_24")
    return path


def verify(path, min_dur: float = 0.05) -> dict:
    """Contrôle qu'un fichier produit existe, se décode, et n'est pas muet."""
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"Fichier non produit : {p.name}")
    x, sr = sf.read(p, dtype="float32")
    dur = len(x) / sr
    if dur < min_dur:
        raise RuntimeError(f"{p.name} : durée anormale ({dur:.2f} s)")
    rms = float(np.sqrt(np.mean(x ** 2)))
    if not np.isfinite(rms) or rms < 1e-5:
        raise RuntimeError(f"{p.name} : fichier muet")
    return {"duration": round(dur, 3), "sr": sr, "peak": round(float(np.abs(x).max()), 4),
            "rms_db": round(20 * np.log10(rms), 1)}


def encode(src, dst):
    """Export MP3/FLAC/M4A/OGG d'un WAV."""
    args = {".mp3": ["-b:a", "320k"], ".m4a": ["-b:a", "256k"], ".ogg": ["-c:a", "libvorbis", "-q:a", "7"]}
    r = subprocess.run([ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(src),
                        *args.get(Path(dst).suffix, []), str(dst)], capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace")[:300])
    return dst


def resample(x, a, b):
    if a == b:
        return x
    import soxr
    return soxr.resample(x, a, b).astype(np.float32)


def fit(x, n):
    """Ajuste la longueur à n échantillons."""
    return x[:n] if len(x) >= n else np.pad(x, [(0, n - len(x))] + [(0, 0)] * (x.ndim - 1))
