"""Lecture, écriture et vérification des fichiers audio."""
from __future__ import annotations
import json, subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
from .config import MAX_SECONDS, SR, ffmpeg

EXTS = {".wav", ".mp3", ".ogg", ".oga", ".opus", ".m4a", ".flac", ".aac", ".aif", ".aiff", ".caf", ".wma", ".amr", ".3gp", ".weba",      # audio
        ".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}                                                                                # vidéo : on garde la bande-son
# FFmpeg devine le format d'après le CONTENU : sans liste blanche, un faux .wav contenant une liste de lecture
# lui fait ouvrir d'autres fichiers du serveur ou des adresses réseau.
SAFE = ["-protocol_whitelist", "file", "-format_whitelist", "wav,w64,mp3,ogg,mov,mp4,m4a,3gp,3g2,mj2,flac,aac,aiff,caf,asf,amr,amrnb,amrwb,matroska,webm,avi"]


def _run(cmd, timeout, **kw):
    try: return subprocess.run(cmd, capture_output=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired: raise ValueError("Ce fichier demande trop de temps à lire : il est peut-être endommagé.")


def probe(path) -> dict:
    exe = Path(ffmpeg()); exe = str(exe.with_name(exe.name.replace("ffmpeg", "ffprobe")))
    r = _run([exe, "-v", "error", *SAFE, "-select_streams", "a:0", "-show_entries", "stream=codec_name,sample_rate,channels,bit_rate:format=duration,bit_rate", "-of", "json", "file:" + str(path)], 30)
    try: j = json.loads(r.stdout); s = j["streams"][0]
    except (ValueError, KeyError, IndexError): return {}
    num = lambda v: float(v) if str(v or "").replace(".", "", 1).isdigit() else 0
    return {"codec": s.get("codec_name", "?"), "sample_rate": int(num(s.get("sample_rate"))), "channels": int(s.get("channels") or 1), "bitrate_kbps": round(num(j["format"].get("bit_rate")) / 1000), "seconds": round(num(j["format"].get("duration")), 2)}


def load(path, sr: int = SR, mono: bool = True) -> np.ndarray:
    """Décode via FFmpeg. Mono -> (n,), stéréo -> (n, 2), float32. La durée lue est bornée : 1 Mo d'Opus peut contenir des heures."""
    ch = 1 if mono else 2
    r = _run([ffmpeg(), "-v", "error", "-nostdin", *SAFE, "-t", str(MAX_SECONDS + 1), "-i", "file:" + str(path), "-map", "0:a:0", "-vn", "-sn", "-dn", "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"], 60 + MAX_SECONDS / 2)
    x = np.frombuffer(r.stdout, np.float32).copy()
    if r.returncode or not len(x): raise ValueError("Fichier audio illisible, ou sans piste sonore.")
    if len(x) > (MAX_SECONDS + .5) * sr * ch: raise ValueError(f"Enregistrement trop long : {MAX_SECONDS // 60} minutes maximum.")
    if not np.isfinite(x).all(): raise ValueError("Fichier audio corrompu.")
    return x if mono else x.reshape(-1, 2)


def load_native(path) -> np.ndarray:
    """Garde la stéréo quand elle existe vraiment ; mono sinon."""
    x = load(path, mono=False); d = np.abs(x[:, 0] - x[:, 1]).max()
    return x if d > 1e-3 else x[:, 0]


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
                        *args.get(Path(dst).suffix, []), str(dst)], capture_output=True, timeout=300)
    if r.returncode:
        raise RuntimeError("Conversion du fichier impossible.")
    return dst


def resample(x, a, b):
    if a == b:
        return x
    import soxr
    return soxr.resample(x, a, b).astype(np.float32)


def fit(x, n):
    """Ajuste la longueur à n échantillons."""
    return x[:n] if len(x) >= n else np.pad(x, [(0, n - len(x))] + [(0, 0)] * (x.ndim - 1))
