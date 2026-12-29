"""Diagnostic : matériel, fichiers, chargement réel des moteurs."""
import subprocess, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore"); sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
bad = 0


def check(name, f, fix=""):
    global bad
    try: r = f(); print(f"  OK     {name}" + (f" : {r}" if isinstance(r, str) else ""))
    except BaseException as e: bad += 1; print(f"  ÉCHEC  {name} : {str(e)[:160]}" + (f"\n         Remède : {fix}" if fix else ""))


from studio import config as C
h = C.hardware(); print("Matériel"); [print(f"  {k:22s} {v}") for k, v in h.items()]
if h["ram_free_gb"] < 3: print("  ATTENTION : moins de 3 Go de RAM libres, fermez des applications.")
if h["disk_data_free_gb"] < 1: print("  ATTENTION : disque des projets presque plein.")
print("Moteurs"); R = "python scripts/install.py"
def need(p):
    if not Path(p).exists(): raise FileNotFoundError(f"absent : {p}")
def ort(p):
    import onnxruntime; need(p); onnxruntime.InferenceSession(str(p), providers=["CPUExecutionProvider"])
def tool(p):
    if not p: raise FileNotFoundError("absent")
    return subprocess.run([p, "--version"], capture_output=True, text=True, timeout=20).stdout.splitlines()[0][:70]
def net():
    from studio import rvc; import torch; torch.load(C.RVC_G, map_location="cpu", weights_only=True); rvc.build()
def dem():
    from studio.demucs_load import load_htdemucs; load_htdemucs(C.DEMUCS)
check("FFmpeg", lambda: subprocess.run([C.ffmpeg(), "-version"], capture_output=True, text=True).stdout[:40], "winget install Gyan.FFmpeg"); check("ContentVec", lambda: ort(C.CONTENTVEC), R); check("RMVPE", lambda: ort(C.RMVPE), R); check("RVC v2", net, R); check("HTDemucs", dem, R)
check("DeepFilterNet", lambda: tool(C.deepfilter()), R); check("FluidSynth", lambda: tool(C.fluidsynth()), R); check("SoundFont", lambda: need(C.SOUNDFONT), R)
from studio import agent, seedvc
print("  " + ("OK     Zero-shot Seed-VC" if seedvc.available() else "ABSENT Zero-shot Seed-VC (facultatif) : python scripts/install.py --zero-shot")); m = agent.llm_available(); print(f"  {'OK    ' if m else 'ABSENT'} LLM Ollama (facultatif) {', '.join(m)}")
print("Tout fonctionne." if not bad else f"{bad} problème(s) à corriger."); sys.exit(bool(bad))
