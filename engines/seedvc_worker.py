# SPDX-License-Identifier: GPL-3.0-only
"""Conversion chantée zero-shot avec Seed-VC (https://github.com/Plachtaa/seed-vc, GPL-3.0).

Programme séparé, lancé comme processus : le studio (MIT) ne lie aucun code GPL. Les modèles sont
chargés l'un après l'autre pour tenir dans ~4 Go. Adapté de inference.py du projet d'origine.
Usage : python seedvc_worker.py source.wav reference.wav f0src.npy f0ref.npy sortie.wav ETAPES CFG GRAINE DEMITONS SRC MODELES"""
import gc, json, sys, types, warnings
warnings.filterwarnings("ignore")
import numpy as np, soundfile as sf, torch, torchaudio, yaml, psutil

src, ref, f0s, f0r, out, steps, cfg, seed, semi, SRC, MD = sys.argv[1:]
for n in ("dac", "dac.nn", "dac.nn.quantize", "matplotlib", "matplotlib.pylab"): sys.modules[n] = types.ModuleType(n)   # inutilisés à l'inférence
sys.modules["matplotlib"].use = lambda *a, **k: None; sys.modules["matplotlib"].pylab = sys.modules["matplotlib.pylab"]
sys.modules["dac.nn.quantize"].VectorQuantize = object
if not hasattr(torch.jit, "script"): torch.jit.script = lambda f=None, *a, **k: f      # retiré des torch récents
sys.path.insert(0, SRC)
dev = "cuda" if torch.cuda.is_available() else "cpu"
torch.set_num_threads(psutil.cpu_count(logical=False)); torch.manual_seed(int(seed)); torch.set_grad_enabled(False)
say = lambda p, m: print(json.dumps({"p": p, "m": m}), flush=True)
SR, HOP = 44100, 512


def read(p, limit=None):
    x, sr = sf.read(p, dtype="float32"); x = x if x.ndim == 1 else x.mean(1)
    x = torchaudio.functional.resample(torch.from_numpy(x)[None], sr, SR)
    return x[:, :int(limit * SR)] if limit else x


x, r = read(src), read(ref, 12)
x16, r16 = (torchaudio.functional.resample(a, SR, 16000) for a in (x, r))

say(.02, "contenu phonétique")
from transformers import WhisperConfig, WhisperFeatureExtractor
from transformers.models.whisper.modeling_whisper import WhisperEncoder
from safetensors.torch import load_file
enc = WhisperEncoder(WhisperConfig.from_pretrained(f"{MD}/whisper-small", local_files_only=True)); enc.load_state_dict({k: v.float() for k, v in load_file(f"{MD}/whisper-small/encoder16.safetensors").items()}); enc.to(dev).eval()
fe = WhisperFeatureExtractor.from_pretrained(f"{MD}/whisper-small", local_files_only=True)
def sem(w):
    h = enc(fe([w[0].numpy()], return_tensors="pt", sampling_rate=16000).input_features.to(dev)).last_hidden_state
    return h[:, :w.size(-1) // 320 + 1].float()
def long(w, S=30 * 16000, O=5 * 16000):
    o, a = [sem(w[:, :S])], S
    while a < w.size(-1): o.append(sem(w[:, a - O:a - O + S])[:, O // 320:]); a += S - O
    return torch.cat(o, 1)
Sx, Sr = long(x16), long(r16); del enc; gc.collect()

from modules.campplus.DTDNN import CAMPPlus
cp = CAMPPlus(feat_dim=80, embedding_size=192); cp.load_state_dict(torch.load(f"{MD}/campplus_cn_common.bin", map_location="cpu", weights_only=True)); cp.eval()
fb = torchaudio.compliance.kaldi.fbank(r16, num_mel_bins=80, dither=0, sample_frequency=16000)
style = cp((fb - fb.mean(0, keepdim=True))[None]).to(dev); del cp

say(.1, "modèle de diffusion")
from modules.commons import build_model, recursive_munch
from modules.audio import mel_spectrogram
C = yaml.safe_load(open(f"{MD}/config.yml", encoding="utf8")); mp = recursive_munch(C["model_params"]); mp.dit_type = "DiT"
net = build_model(mp, "DiT"); ck = torch.load(f"{MD}/dit16.pth", map_location="cpu", weights_only=True, mmap=True)["net"]
for k in net:
    own = net[k].state_dict(); w = {a.removeprefix("module."): b for a, b in ck[k].items()}
    miss = net[k].load_state_dict({a: b for a, b in w.items() if a in own and own[a].shape == b.shape}, strict=False).missing_keys
    miss = [m for m in miss if "cache" not in m and "freqs" not in m and "causal_mask" not in m and "input_pos" not in m]
    if miss: raise SystemExit(f"poids manquants dans {k}: {miss[:4]}")
    net[k].eval().to(dev)
del ck; gc.collect()
net.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=8192)
mel = lambda a: mel_spectrogram(a.to(dev), 2048, 128, SR, HOP, 2048, 0, None, center=False)
mx, mr = mel(x), mel(r)
fs, fr = (torch.from_numpy(np.load(p).astype(np.float32))[None].to(dev) for p in (f0s, f0r))
fr = fr[:, :Sr.size(1) * 2]
cond = net.length_regulator(Sx, ylens=torch.tensor([mx.size(2)], device=dev), n_quantizers=3, f0=fs * 2 ** (float(semi) / 12))[0]
pc = net.length_regulator(Sr, ylens=torch.tensor([mr.size(2)], device=dev), n_quantizers=3, f0=fr)[0]
win, ov = SR // HOP * 30 - mr.size(2), 16
win = min(win, SR // HOP * 14)                       # fenêtres de 14 s : mémoire bornée
steps = int(steps); est = net.cfm.estimator; tot = max(1, int(np.ceil(cond.size(1) / (win - ov)))) * steps; cnt = [0]
def hook(*_): cnt[0] += 1; cnt[0] % 2 == 0 and say(.15 + .6 * min(1, cnt[0] / tot), "diffusion")
est.register_forward_hook(hook)
mels, a = [], 0
while a < cond.size(1):
    c = torch.cat([pc, cond[:, a:a + win]], 1)
    m = net.cfm.inference(c, torch.tensor([c.size(1)], device=dev), mr, style, None, steps, inference_cfg_rate=float(cfg))[:, :, mr.size(2):]
    mels.append(m); a += win - ov
    if a + ov >= cond.size(1): break
del net, est; gc.collect()

say(.78, "vocodeur")
from modules.bigvgan import bigvgan
from modules.bigvgan.env import AttrDict
h = AttrDict(json.load(open(f"{MD}/bigvgan/config.json"))); voc = bigvgan.BigVGAN(h, use_cuda_kernel=False)
voc.load_state_dict(torch.load(f"{MD}/bigvgan/generator16.pt", map_location="cpu", weights_only=True)["generator"]); voc.remove_weight_norm(); voc.eval().to(dev)
y = np.zeros(x.size(1) + SR, np.float32); pos, O = 0, ov * HOP
f = np.linspace(0, 1, O, dtype=np.float32) ** 1
for i, m in enumerate(mels):
    w = voc(m)[0, 0].cpu().numpy()
    if i: w[:O] *= np.sin(f * np.pi / 2) ** 2; y[pos:pos + O] *= np.cos(f * np.pi / 2) ** 2
    n = min(len(w), len(y) - pos); y[pos:pos + n] += w[:n]; pos += (win - ov) * HOP
    say(.78 + .2 * (i + 1) / len(mels), "vocodeur")
sf.write(out, y[:x.size(1)], SR, subtype="FLOAT"); say(1, "ok")
