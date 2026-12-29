"""Installation reproductible : environnement Python, modèles et outils, avec contrôle d'intégrité.
    python scripts/install.py [--zero-shot] [--cuda cu128] [--home DOSSIER]
Relançable sans risque : ce qui est déjà présent et intègre est conservé."""
import argparse, concurrent.futures as cf, hashlib, json, os, platform, shutil, subprocess, sys, urllib.request, venv, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HF = "https://huggingface.co/"
WIN = os.name == "nt"
LOCK = json.loads((ROOT / "scripts" / "models.lock.json").read_text("utf8")) if (ROOT / "scripts" / "models.lock.json").exists() else {}
CORE = {
    "models/contentvec_768l12.onnx": HF + "TigreGotico/voiceclonnx-rvc/resolve/main/contentvec_768l12.onnx",
    "models/rmvpe.onnx": HF + "lj1995/VoiceConversionWebUI/resolve/main/rmvpe.onnx",
    "models/rvc/f0G48k.pth": HF + "lj1995/VoiceConversionWebUI/resolve/main/pretrained_v2/f0G48k.pth",
    "models/rvc/f0D48k.pth": HF + "lj1995/VoiceConversionWebUI/resolve/main/pretrained_v2/f0D48k.pth",
    "models/demucs/955717e8-8726e21a.th": "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/955717e8-8726e21a.th",
    "models/sf2/MuseScore_General.sf3": "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf3",
    "models/seedvc/campplus_cn_common.bin": HF + "funasr/campplus/resolve/main/campplus_cn_common.bin",
}
ZERO = {
    "models/seedvc/dit_f0_44k.pth": HF + "Plachta/Seed-VC/resolve/main/DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth",
    "models/seedvc/config.yml": HF + "Plachta/Seed-VC/resolve/main/config_dit_mel_seed_uvit_whisper_base_f0_44k.yml",
    "models/seedvc/bigvgan/bigvgan_generator.pt": HF + "nvidia/bigvgan_v2_44khz_128band_512x/resolve/main/bigvgan_generator.pt",
    "models/seedvc/bigvgan/config.json": HF + "nvidia/bigvgan_v2_44khz_128band_512x/resolve/main/config.json",
    **{f"models/seedvc/whisper-small/{f}": HF + f"openai/whisper-small/resolve/main/{f}" for f in ("model.safetensors", "config.json", "preprocessor_config.json")},
}
DFN = "https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/deep-filter-0.5.6-"
FS = "https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/fluidsynth-v2.6.4-win10-x64-cpp11.zip"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20): h.update(b)
    return h.hexdigest()


SLIM = {"models/seedvc/dit_f0_44k.pth": "dit16.pth", "models/seedvc/bigvgan/bigvgan_generator.pt": "generator16.pt", "models/seedvc/whisper-small/model.safetensors": "encoder16.safetensors"}


def get(home, rel, url):
    p = home / rel;
    if rel in SLIM and p.with_name(SLIM[rel]).exists(): return f"déjà là   {rel} (réduit)"
    want = LOCK.get(rel)
    if p.exists() and (not want or sha(p) == want): return f"déjà là   {rel}"
    p.parent.mkdir(parents=True, exist_ok=True); t = p.with_name(p.name + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "studio-install"}), timeout=60) as r, open(t, "wb") as o: shutil.copyfileobj(r, o, 1 << 20)
    if want and sha(t) != want: t.unlink(); raise SystemExit(f"Empreinte inattendue pour {rel} : fichier refusé.")
    t.replace(p); return f"téléchargé {rel}"


def main():
    a = argparse.ArgumentParser(); a.add_argument("--zero-shot", action="store_true"); a.add_argument("--models-only", action="store_true", help="modèles et outils, sans environnement Python"); a.add_argument("--cuda", help="ex. cu128"); a.add_argument("--home", default=os.environ.get("STUDIO_HOME", str(Path.home() / "studio_vocal"))); a = a.parse_args(); home = Path(a.home); home.mkdir(parents=True, exist_ok=True)
    if sys.version_info < (3, 11): raise SystemExit("Python 3.11 ou plus récent est nécessaire.")
    if not shutil.which("ffmpeg"): raise SystemExit("FFmpeg manque. Windows : winget install Gyan.FFmpeg   Linux : sudo apt install ffmpeg")
    need = 7 if a.zero_shot else 4
    if not (home / "venv").exists() and shutil.disk_usage(home).free < need * 2**30: raise SystemExit(f"Il faut {need} Go libres dans {home}. Choisissez un autre disque avec --home.")
    py = home / "venv" / ("Scripts/python.exe" if WIN else "bin/python")
    if a.models_only: py = Path(sys.executable)
    else:
        if not py.exists(): print("Environnement Python"); venv.create(home / "venv", with_pip=True)
        pip = [str(py), "-m", "pip", "install", "-q", "--no-cache-dir"]
        print("Bibliothèques (plusieurs minutes)"); req = (ROOT / "requirements.lock").read_text().splitlines(); T = [r for r in req if r.startswith(("torch==", "torchaudio=="))]; N = [r for r in req if r.startswith(("demucs==", "openunmix=="))]
        subprocess.check_call([*pip, *[t.split("+")[0] for t in T], "--index-url", f"https://download.pytorch.org/whl/{a.cuda or 'cpu'}"]); subprocess.check_call([*pip, *[r for r in req if r and r not in T + N]]); subprocess.check_call([*pip, "--no-deps", *N])
    files = {**CORE, **(ZERO if a.zero_shot else {})}
    if WIN: files["tools/dfn/deep-filter.exe"] = DFN + "x86_64-pc-windows-msvc.exe"; files["tools/fluidsynth/fs.zip"] = FS
    else: files["tools/dfn/deep-filter"] = DFN + ("aarch64-unknown-linux-gnu" if platform.machine() == "aarch64" else "x86_64-unknown-linux-musl")
    with cf.ThreadPoolExecutor(4) as ex:
        for m in ex.map(lambda k: get(home, k, files[k]), files): print(" ", m)
    if WIN: zipfile.ZipFile(home / "tools/fluidsynth/fs.zip").extractall(home / "tools/fluidsynth")
    else:
        os.chmod(home / "tools/dfn/deep-filter", 0o755)
        if not shutil.which("fluidsynth"): print("  FluidSynth manque : sudo apt install fluidsynth")
    if a.zero_shot: subprocess.check_call([str(py), str(ROOT / "scripts" / "slim.py")], env={**os.environ, "STUDIO_HOME": str(home)})
    if not (home / "engines/seed-vc").exists() and shutil.which("git"):          # fournit aussi CAM++ (mesure de similarité)
        subprocess.check_call(["git", "clone", "-q", "https://github.com/Plachtaa/seed-vc", str(home / "engines/seed-vc")]); LOCK.get("seed-vc") and subprocess.check_call(["git", "-C", str(home / "engines/seed-vc"), "checkout", "-q", LOCK["seed-vc"]])
    if a.models_only: return
    (ROOT / ".studio_home").write_text(str(home), "utf8"); subprocess.call([str(py), "-X", "utf8", str(ROOT / "scripts" / "doctor.py")], cwd=ROOT); print("Installation terminée. Lancez " + ("lancer.bat" if WIN else "./lancer.sh"))


if __name__ == "__main__": main()
