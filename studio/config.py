"""Chemins, constantes et détection matérielle."""
from __future__ import annotations
import os, platform, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("STUDIO_HOME", Path.home() / "studio_vocal"))   # modèles + outils (lourd)
DATA = Path(os.environ.get("STUDIO_DATA", ROOT / "data"))                  # projets + voix (personnel)
MODELS, TOOLS, ENGINES = HOME / "models", HOME / "tools", HOME / "engines"
VOICES, PROJECTS, DB = DATA / "voices", DATA / "projects", DATA / "studio.db"
ONLINE = os.environ.get("STUDIO_ONLINE") == "1"                            # plusieurs comptes, accessible sur Internet
PUBLIC_URL = os.environ.get("STUDIO_URL", "http://localhost:7870").rstrip("/")
CONTACT = os.environ.get("STUDIO_CONTACT", "")                              # adresse de signalement, affichée publiquement
DB_URL = os.environ.get("DATABASE_URL", "") if ONLINE else ""             # PostgreSQL ; vide : SQLite local
_n = lambda k, d: int(os.environ.get(k, d))
MAX_BYTES = _n("STUDIO_MAX_MB", 100 if ONLINE else 500) * 2**20
MAX_SECONDS = _n("STUDIO_MAX_SECONDS", 600 if ONLINE else 1200)
QUOTA = {"storage": _n("STUDIO_QUOTA_MB", 1024) * 2**20, "minutes_day": _n("STUDIO_QUOTA_MINUTES", 20), "queue": 3, "projects": 50, "voices": 10,
         "global_minutes_day": _n("STUDIO_GLOBAL_MINUTES", 240)}          # garde-fou de facture : au-delà, plus aucune tâche acceptée ce jour
SR = 48000  # fréquence de travail unique du studio

CONTENTVEC = MODELS / "contentvec_768l12.onnx"
RMVPE = MODELS / "rmvpe.onnx"
RVC_G = MODELS / "rvc" / "f0G48k.pth"
RVC_D = MODELS / "rvc" / "f0D48k.pth"
CACHE = HOME / "cache"
CAMPPLUS = MODELS / "seedvc" / "campplus_cn_common.bin"
SEEDVC = MODELS / "seedvc"
SEEDVC_SRC = ENGINES / "seed-vc"
DEMUCS = MODELS / "demucs" / "955717e8-8726e21a.th"
SOUNDFONT = MODELS / "sf2" / "MuseScore_General.sf3"


def ensure_dirs():
    for d in (DATA, VOICES, PROJECTS):
        d.mkdir(parents=True, exist_ok=True)


def ffmpeg() -> str:
    p = shutil.which("ffmpeg")
    if not p:
        raise RuntimeError("FFmpeg introuvable : installez-le et ajoutez-le au PATH.")
    return p


def _tool(folder: str, name: str) -> str | None:
    exe = name + (".exe" if os.name == "nt" else "")
    for p in (TOOLS / folder).rglob(exe):
        return str(p)
    return shutil.which(name)


def deepfilter() -> str | None: return _tool("dfn", "deep-filter")
def fluidsynth() -> str | None: return _tool("fluidsynth", "fluidsynth")


def threads() -> int:
    """Cœurs physiques : l'hyperthreading n'accélère pas les produits matriciels."""
    import psutil
    return int(os.environ.get("STUDIO_THREADS", 0)) or max(1, psutil.cpu_count(logical=False) or 1)      # un conteneur voit tous les cœurs de son hôte


def device() -> str:
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def hardware() -> dict:
    import psutil
    m = psutil.virtual_memory()
    info = {"os": f"{platform.system()} {platform.release()}", "python": platform.python_version(),
            "cpu": platform.processor(), "cores": threads(), "threads": psutil.cpu_count(),
            "ram_gb": round(m.total / 2**30, 1), "ram_free_gb": round(m.available / 2**30, 1),
            "disk_data_free_gb": round(shutil.disk_usage(ROOT).free / 2**30, 1),
            "disk_models_free_gb": round(shutil.disk_usage(HOME if HOME.exists() else Path.home()).free / 2**30, 1),
            "gpu": None, "vram_gb": 0.0}
    try:
        import torch
        if torch.cuda.is_available():
            p = torch.cuda.get_device_properties(0)
            info.update(gpu=p.name, vram_gb=round(p.total_memory / 2**30, 1))
    except ImportError:
        pass
    return info
