"""Moteur de conversion chantée RVC v2 : ContentVec (contenu) + RMVPE (mélodie) + VITS/NSF-HiFiGAN.

Le contenu phonétique vient d'un encodeur auto-supervisé, sans texte ni phonèmes d'une langue
donnée : c'est ce qui rend la conversion utilisable en éwé, mina ou kabyè."""
from __future__ import annotations
from pathlib import Path
import numpy as np
from .config import CACHE, CONTENTVEC, RVC_G, SR, device, threads
from . import audio, dsp, pitch, psola

CFG = [1025, 36, 192, 192, 768, 2, 6, 3, 0, "1", [3, 7, 11], [[1, 3, 5]] * 3,
       [12, 10, 2, 2], 512, [24, 20, 4, 4]]
SHIFT = 480  # 10 ms à 48 kHz


def content(x, sr=SR):
    """Traits ContentVec couche 12 (n, 768), un vecteur toutes les 20 ms."""
    x16 = audio.resample(x, sr, 16000)
    s = pitch.session(str(CONTENTVEC))
    name = s.get_inputs()[0].name
    shape = s.get_inputs()[0].shape
    a = x16[None] if len(shape) == 2 else x16[None, None]
    feed = {name: a.astype(np.float32)}
    if any(i.name == "attention_mask" for i in s.get_inputs()): feed["attention_mask"] = np.ones((1, len(x16)), np.int64)
    h = s.run(None, feed)[0]
    h = h[0] if h.ndim == 3 else h
    return (h if h.shape[-1] == 768 else h.T).astype(np.float32)


def content10(x, n, sr=SR):
    """Traits ramenés au pas de 10 ms, exactement n trames."""
    h = np.repeat(content(np.pad(x, (int(sr * .01), int(sr * .03)), "constant"), sr), 2, 0)
    return h[:n] if len(h) >= n else np.concatenate([h, np.repeat(h[-1:], n - len(h), 0)])


def coarse(f):
    lo, hi = 1127 * np.log(1 + 50 / 700), 1127 * np.log(1 + 1100 / 700)
    m = 1127 * np.log(1 + f / 700)
    m = np.where(m > 0, (m - lo) * 254 / (hi - lo) + 1, m)
    return np.rint(np.clip(m, 1, 255)).astype(np.int64)


def build(spk=109, segment=36):
    from .vendor.rvc.models import SynthesizerTrnMs768NSFsid
    cfg = list(CFG); cfg[1] = segment
    return SynthesizerTrnMs768NSFsid(*cfg, spk, 256, SR, is_half=False)


def load_net(path=RVC_G):
    """Charge un générateur : base ({'model'}) ou modèle exporté ({'weight','config'})."""
    import torch
    torch.set_num_threads(threads())
    ck = torch.load(path, map_location="cpu", weights_only=True)
    if "weight" in ck:
        c = ck.get("config")
        if ck.get("version", "v1") != "v2" or int(ck.get("f0", 1)) != 1:
            raise ValueError("Seuls les modèles RVC v2 avec hauteur (f0) sont pris en charge.")
        from .vendor.rvc.models import SynthesizerTrnMs768NSFsid
        sr = c[-1] if isinstance(c[-1], int) else {"32k": 32000, "40k": 40000, "48k": 48000}[c[-1]]
        net, w = SynthesizerTrnMs768NSFsid(*c[:-1], sr, is_half=False), ck["weight"]
    else:
        net, w, sr = build(), ck["model"], SR
    miss = [k for k in net.load_state_dict({k: v.float() for k, v in w.items()}, strict=False).missing_keys
            if not k.startswith("enc_q")]
    if miss: raise ValueError(f"Modèle incomplet : {miss[:3]}")
    del net.enc_q
    net.dec.remove_weight_norm(); net.flow.remove_weight_norm()
    net.eval().to(device()); net.fast = None
    if device() == "cpu": net.fast = _onnx_decoder(net, path)
    return net, sr


def _onnx_decoder(net, path):
    """Décodeur exporté en ONNX (1,3x plus rapide sur CPU, sortie équivalente). Mis en cache par modèle."""
    import torch
    st = Path(path).stat(); out = CACHE / f"dec_{Path(path).stem}_{st.st_size}_{int(st.st_mtime)}.onnx"
    if not out.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        class D(torch.nn.Module):
            def __init__(s, d): super().__init__(); s.d = d
            def forward(s, z, f, g): return s.d(z, f, g=g)
        try:
            with torch.no_grad():
                tmp = out.with_suffix(".tmp")
                torch.onnx.export(D(net.dec), (torch.randn(1, 192, 60), torch.full((1, 60), 200.), torch.zeros(1, 256, 1)), str(tmp),
                                  input_names=["z", "f", "g"], output_names=["y"], opset_version=17, dynamo=False,
                                  dynamic_axes={"z": {2: "t"}, "f": {1: "t"}, "y": {2: "s"}})
                tmp.replace(out)
            for old in sorted(CACHE.glob("dec_*.onnx"), key=lambda q: q.stat().st_mtime)[:-6]:      # 60 Mo pièce : on garde les 6 derniers
                if old != out and "f0G48k" not in old.name: old.unlink(missing_ok=True)
        except Exception as e:                       # repli sûr : décodeur PyTorch
            print(f"Export ONNX indisponible ({type(e).__name__}) : décodeur PyTorch utilisé."); return None
    return str(out)


def _decode(net, z, f, g):
    if net.fast is None: return net.dec(z, f, g=g)[0, 0].float().cpu().numpy()
    return pitch.session(net.fast).run(None, {"z": z.numpy(), "f": f.numpy(), "g": g.detach().numpy()})[0][0, 0]


def _cuts(x, n, seg=1000):
    """Points de coupe dans les creux d'énergie, tous les ~10 s (mémoire bornée)."""
    e = np.sqrt(np.convolve(np.pad(x ** 2, (0, SHIFT * 5)), np.ones(SHIFT * 5), "valid")[::SHIFT])[:n]
    c = [0]
    while n - c[-1] > seg * 1.3:
        a = c[-1] + int(seg * .6); c.append(a + int(e[a:c[-1] + seg].argmin()))
    return c + [n]


def retrieve(h, index, rate, voiced, protect=.33):
    """Rapproche les traits de ceux du chanteur cible (k-NN). Les trames non voisées (consonnes)
    ne reçoivent qu'une fraction `protect` : l'articulation d'origine est conservée."""
    if index is None or rate <= 0: return h
    from scipy.spatial import cKDTree
    d, i = cKDTree(index).query(h[::2], k=min(8, len(index)), workers=-1)
    w = 1 / np.maximum(d, 1e-3) ** 2; w /= w.sum(1, keepdims=True)
    r = np.repeat((index[i] * w[..., None]).sum(1), 2, 0)[:len(h)].astype(np.float32)
    a = (rate * np.where(voiced, 1, protect))[:, None].astype(np.float32)
    return h * (1 - a) + r * a


def convert(x, net, sr_out, sid=0, semitones=0.0, f0=None, index=None, index_rate=.5, protect=.33,
            noise=.4, seed=0, progress=None):
    """Convertit x (48 kHz mono). sid : entier ou {locuteur: poids} pour un mélange de timbres.
    f0 : courbe cible facultative (Hz, 10 ms). Retourne un signal 48 kHz de même durée."""
    import torch
    dev = next(net.parameters()).device
    n = len(x) // SHIFT + 1
    if f0 is None: f0 = pitch.f0(x)[0]
    f = audio.fit(f0, n) * 2 ** (semitones / 12)
    if (f > 1050).any(): f = np.where(f > 1050, f / 2, f)
    xs = dsp.biquad(x, "hp", 48)
    mix = sid if isinstance(sid, dict) else {int(sid): 1.0}
    tot = sum(mix.values())
    out, wsum = np.zeros(len(x) + SR, np.float32), np.zeros(len(x) + SR, np.float32)
    up = sr_out // 100
    cuts, pad, fade = _cuts(x, n), 60, 10
    gen = torch.Generator().manual_seed(int(seed))
    with torch.inference_mode():
        g = sum(net.emb_g.weight[k] * (w / tot) for k, w in mix.items())[None, :, None]
        for c, (a, b) in enumerate(zip(cuts[:-1], cuts[1:])):
            p, q = max(0, a - pad), min(n, b + pad)
            seg = xs[p * SHIFT:q * SHIFT]
            m = q - p
            h = content10(seg, m)
            h = retrieve(h, index, index_rate, f[p:q] > 0, protect)
            H = torch.from_numpy(h)[None].to(dev)
            fs = torch.from_numpy(f[p:q].astype(np.float32))[None].to(dev)
            cs = torch.from_numpy(coarse(f[p:q]))[None].to(dev)
            mp, logs, mask = net.enc_p(H, cs, torch.tensor([m], device=dev))
            zp = (mp + torch.exp(logs) * torch.randn(mp.shape, generator=gen).to(dev) * noise) * mask
            y = _decode(net, net.flow(zp, mask, g=g, reverse=True) * mask, fs, g)
            y = audio.resample(y[:m * up], sr_out, SR)
            w = np.ones(m, np.float32)
            if a: w[:a - p - fade] = 0; w[a - p - fade:a - p + fade] = np.linspace(0, 1, 2 * fade)
            if b < n: w[b - p + fade:] = 0; w[b - p - fade:b - p + fade] = np.linspace(1, 0, 2 * fade)
            w = np.interp(np.arange(len(y)) / SHIFT, np.arange(m), w).astype(np.float32)
            s = p * SHIFT
            out[s:s + len(y)] += (y * w)[:len(out) - s]; wsum[s:s + len(y)] += w[:len(out) - s]
            if progress: progress((c + 1) / (len(cuts) - 1))
    return (out / np.maximum(wsum, 1e-3))[:len(x)]


def match_dynamics(y, x, amount=.8, floor_db=-60):
    """Reporte les nuances (enveloppe d'énergie) de l'original x sur y : expressivité préservée."""
    n = 2400
    def env(s): return np.sqrt(np.convolve(s ** 2, np.hanning(n) / np.hanning(n).sum(), "same") + 1e-12)
    ex, ey = env(x), env(y)
    g = np.clip((ex / np.maximum(ey, dsp.db(floor_db))) ** amount, .02, 12)
    return (y * g).astype(np.float32)


def blend(orig, conv, strength):
    """Force de conversion : interpole l'enveloppe spectrale (timbre) entre original et converti.
    `orig` doit déjà être à la même hauteur que `conv`."""
    if strength >= .999: return conv
    n = min(len(orig), len(conv))
    So, Eo = dsp.envelope(orig[:n]); Sc, Ec = dsp.envelope(conv[:n])
    # excitation convertie, enveloppe interpolée ; sous 50 % l'excitation revient aussi à l'original
    base, E, tgt = (Sc, Ec, Ec * strength + Eo * (1 - strength)) if strength >= .5 else (So, Eo, Ec * strength + Eo * (1 - strength))
    return dsp.istft(base * np.exp(np.clip(tgt - E, -3, 3)), n)
