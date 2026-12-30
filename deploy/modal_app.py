"""Mise en ligne de Gbedidi sur Modal :  modal deploy deploy/modal_app.py   (voir docs/DEPLOIEMENT.md)

  web      l'interface et l'API, sur processeur
  travail  un morceau à la fois, sur GPU : séparation, conversion, analyse
  leger    retouches, justesse, composition, mixage, sur processeur
Au repos, tout s'éteint. Les plafonds max_containers et STUDIO_GLOBAL_MINUTES bornent la facture."""
import os
from pathlib import Path
import modal

NOM = "gbedidi"
GPU = os.environ.get("GBEDIDI_GPU", "T4")
R = Path(__file__).resolve().parent.parent
app = modal.App(NOM)
ENV = {"STUDIO_ONLINE": "1", "STUDIO_HOME": "/opt/studio", "STUDIO_DATA": "/tmp/gbedidi", "STUDIO_VOLUME": "gbedidi-fichiers", "STUDIO_MODAL_APP": NOM, "STUDIO_JOB_TIMEOUT": "900", "STUDIO_THREADS": "4", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}


def paquets():
    """Mêmes versions que le verrou, avec PyTorch et ONNX Runtime pour GPU."""
    if not (R / "requirements.lock").exists(): return [], []                 # relu dans le conteneur : l'image est déjà faite
    L = [l.split("+")[0].strip() for l in (R / "requirements.lock").read_text().splitlines() if l.strip()]; T = [l for l in L if l.startswith(("torch==", "torchaudio=="))]
    return T, [l.replace("onnxruntime==", "onnxruntime-gpu==") for l in L if l not in T and not l.startswith(("pytest==", "colorama=="))]


T, L = paquets()
image = (modal.Image.debian_slim(python_version="3.13").apt_install("ca-certificates", "ffmpeg", "fluidsynth", "git", "libsndfile1")
         .pip_install(*T).pip_install(*L, "nvidia-curand==10.4.5.76", extra_options="--no-deps")      # curand : exigé par ONNX Runtime, absent de PyTorch
         .add_local_dir(R / "scripts", "/build/scripts", copy=True, ignore=["**/__pycache__"]).add_local_file(R / "studio/config.py", "/build/studio/config.py", copy=True).add_local_file(R / "studio/__init__.py", "/build/studio/__init__.py", copy=True).run_commands("cd /build && PYTHONPATH=/build python scripts/install.py --models-only --zero-shot --home /opt/studio")
         .env(ENV).workdir("/app").add_local_dir(R / "engines", "/app/engines", ignore=["**/__pycache__"]).add_local_dir(R / "studio", "/app/studio", ignore=["**/__pycache__"]))
secret = modal.Secret.from_name("gbedidi")                                    # DATABASE_URL, STUDIO_URL, STUDIO_CONTACT, SMTP_*, MAIL_FROM


def faire(jid):
    import sys
    sys.path.insert(0, "/app")
    from studio import worker
    worker.main(jid)


@app.function(image=image, secrets=[secret], gpu=GPU, cpu=4, memory=12288, timeout=900, max_containers=2, scaledown_window=60, retries=0)
def travail(jid: str): faire(jid)


@app.function(image=image, secrets=[secret], cpu=4, memory=8192, timeout=900, max_containers=3, scaledown_window=60, retries=0)
def leger(jid: str): faire(jid)


@app.function(image=image, secrets=[secret], cpu=1, memory=3072, max_containers=2, scaledown_window=300)
@modal.concurrent(max_inputs=40)
@modal.asgi_app(label=NOM)
def web():
    import sys
    sys.path.insert(0, "/app")
    from studio.api import app as api
    return api
