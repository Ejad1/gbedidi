"""Réduit de 1,4 Go les poids zero-shot : 16 bits, sans le décodeur Whisper (inutilisé). Recalculés en 32 bits au chargement."""
import sys
from pathlib import Path
import torch
from safetensors import safe_open
from safetensors.torch import save_file
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from studio.config import SEEDVC as D


def half(o): return o.half() if torch.is_tensor(o) and o.dtype == torch.float32 else {k: half(v) for k, v in o.items()} if isinstance(o, dict) else o


def pt(src, dst, key):
    if dst.exists() or not src.exists(): return
    o = torch.load(src, map_location="cpu", weights_only=True, mmap=True); t = dst.with_suffix(".tmp"); torch.save(half({key: dict(o[key])}), t); del o; t.replace(dst); src.unlink(); print(dst.name, dst.stat().st_size >> 20, "Mo")


def main():
    w = D / "whisper-small"; s, d = w / "model.safetensors", w / "encoder16.safetensors"
    if s.exists() and not d.exists():
        with safe_open(s, "pt") as f: x = {k.split("encoder.", 1)[1]: f.get_tensor(k).half() for k in f.keys() if "encoder." in k and "decoder" not in k}
        save_file(x, d); s.unlink(); print(d.name, d.stat().st_size >> 20, "Mo")
    pt(D / "bigvgan" / "bigvgan_generator.pt", D / "bigvgan" / "generator16.pt", "generator"); pt(D / "dit_f0_44k.pth", D / "dit16.pth", "net")


if __name__ == "__main__": main()
