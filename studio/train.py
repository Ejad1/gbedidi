"""Datasets et entraînement de voix personnalisées (fine-tuning RVC v2)."""
from __future__ import annotations
import json, time
from pathlib import Path
import numpy as np
from .config import DATA, RVC_D, RVC_G, SR, VOICES, device, threads
from . import analysis, audio, dsp, pitch, rvc, store, voices

SETS = DATA / "datasets"
SEG = 36


def slices(x, lo=2.0, hi=4.0):
    """Découpe aux creux d'énergie en extraits de 2 à 4 s ; écarte les silences."""
    L = dsp._level(x, 60, SR)[::480]; n, a, out = len(L), 0, []; act = np.percentile(L, 90) - 32
    while n - a > lo * 100:
        if L[a:a + 30].max() < act: a += 15; continue
        w = L[a + int(lo * 100):min(n, a + int(hi * 100))]; b = a + int(lo * 100) + (int(w.argmin()) if len(w) else 0)
        if (L[a:b] > act).mean() > .5: out.append((a * 480, b * 480))
        a = b
    return out


def quality(x):
    f, _ = pitch.f0(x); v = f > 0; L = dsp._level(x, 50, SR)[::480]; m = pitch.midi(f[v]) if v.any() else np.zeros(1)
    return {"snr": round(float(np.percentile(L, 75) - np.percentile(L, 5)), 1), "clipped": int((np.abs(x) > .995).sum()), "voiced": round(float(v.mean()), 2),
            "low": round(float(np.percentile(m, 2)), 1), "high": round(float(np.percentile(m, 98)), 1), "bandwidth": round(analysis.clean.bandwidth(x)),
            "instruments": analysis.instruments(x, f, np.where(v, .5, 0))}


def prepare(files, name, rights, progress=lambda *a: None):
    voices.check_rights(rights); did = store.nid(); d = SETS / did; (d / "clips").mkdir(parents=True); rep, k, tot, f0s = [], 0, 0.0, []
    for i, p in enumerate(files):
        progress(.9 * i / len(files), f"Fichier {i + 1}/{len(files)}")
        x = audio.load(p); x = dsp.biquad(x, "hp", 50); q = quality(x[:60 * SR]); warn = []
        if q["snr"] < 20: warn.append("bruyant")
        if q["clipped"] > 100: warn.append("saturé")
        if q["bandwidth"] < 12000: warn.append(f"bande limitée à {q['bandwidth'] / 1000:.0f} kHz")
        if q["instruments"] > .5: warn.append("instruments probables : écarté"); rep.append({"file": Path(p).name, **q, "warnings": warn, "clips": 0}); continue
        x = x * dsp.db(np.clip(-20 - dsp.lufs(x), -20, 25)); c0 = k
        for a, b in slices(x):
            s = dsp.limiter(x[a:b], -1); f, _ = pitch.f0(s); n = (b - a) // 480
            if (f > 0).mean() < .3: continue
            audio.save(d / "clips" / f"{k:04d}.wav", s[:n * 480]); np.savez(d / "clips" / f"{k:04d}.npz", f0=audio.fit(f, n), h=rvc.content10(s, n)[::2].astype(np.float16)); f0s.append(f[f > 0]); k += 1; tot += (b - a) / SR
        rep.append({"file": Path(p).name, **q, "warnings": warn, "clips": k - c0})
    if k < 4: raise ValueError(f"Dataset insuffisant : {k} extrait(s) exploitable(s). Fournissez au moins 30 s de voix seule.")
    advice = ["Moins de 5 min : le timbre sera approximatif. Visez 10 à 30 min." if tot < 300 else "Durée correcte." if tot < 900 else "Bonne durée."]
    r = {"id": did, "name": name, "rights": rights, "clips": k, "seconds": round(tot, 1), "f0_hz": round(float(np.median(np.concatenate(f0s)))), "files": rep, "advice": advice, "created": time.time()}
    (d / "dataset.json").write_text(store.js(r), "utf8"); return r


def prepare_job(pid, prm, progress): return {"dataset": prepare(prm["files"], prm["name"], prm["rights"], progress)}
def datasets(): return [json.loads(p.read_text("utf8")) for p in sorted(SETS.glob("*/dataset.json"))] if SETS.exists() else []


def closest_speaker(clips):
    """Locuteur du modèle de base le plus proche : point de départ bien meilleur qu'un hasard."""
    from . import evaluate
    f = Path(__file__).with_name("speakers.npy")
    if not f.exists(): return 0
    e = evaluate.speaker(np.concatenate([audio.load(c) for c in clips[:6]]))
    return int((np.load(f) @ e).argmax()) if e is not None else 0


def train(ds, name, mode="rapide", steps=300, batch=2, lr=1e-4, save_every=100, resume=None, progress=lambda *a: None):
    """mode rapide : timbre + flux + décodeur final, sans adversaire (CPU). mode complet : GAN entier (GPU conseillé)."""
    import shutil, torch, torch.nn.functional as F, librosa
    need = 0.3 + .04 * (steps / save_every)
    if shutil.disk_usage(DATA).free / 2**30 < need: raise RuntimeError(f"Espace disque insuffisant : {need:.1f} Go nécessaires pour les checkpoints.")
    from .vendor.rvc import commons, losses
    from .vendor.rvc.models import MultiPeriodDiscriminatorV2
    torch.set_num_threads(threads()); torch.manual_seed(0); dev = device(); d = SETS / ds; info = json.loads((d / "dataset.json").read_text("utf8"))
    clips = sorted((d / "clips").glob("*.wav")); vid = resume or store.nid(); out = VOICES / vid; out.mkdir(parents=True, exist_ok=True); full = mode == "complet"
    G = rvc.build(109, SEG); G.load_state_dict({k: v.float() for k, v in torch.load(RVC_G, map_location="cpu", weights_only=True)["model"].items()}); sid = closest_speaker(clips)
    with torch.no_grad(): G.emb_g.weight[0] = G.emb_g.weight[sid].clone()
    start, hist = 0, []
    if resume and (out / "ckpt.pt").exists():
        ck = torch.load(out / "ckpt.pt", map_location="cpu", weights_only=True); G.load_state_dict(ck["g"]); start = ck["step"]; hist = [json.loads(l) for l in open(out / "metrics.jsonl", encoding="utf8")]
    G.to(dev).train(); P = list(G.parameters())
    if not full:
        for n, p in G.named_parameters(): p.requires_grad = n.startswith(("emb_g", "flow", "dec.cond", "dec.conv_pre", "dec.ups.0", "dec.conv_post", "dec.resblocks.0", "dec.resblocks.1", "dec.resblocks.2"))
        P = [p for p in G.parameters() if p.requires_grad]
    og = torch.optim.AdamW(P, lr, betas=(.8, .99), eps=1e-9); D = od = None
    if full:
        D = MultiPeriodDiscriminatorV2(False).to(dev); D.load_state_dict(torch.load(RVC_D, map_location="cpu", weights_only=True)["model"]); od = torch.optim.AdamW(D.parameters(), lr, betas=(.8, .99), eps=1e-9)
    mb = torch.from_numpy(librosa.filters.mel(sr=SR, n_fft=2048, n_mels=128, fmin=0, fmax=None)).to(dev); win = torch.hann_window(2048).to(dev)
    def spec(y):
        y = F.pad(y[:, None], (784, 784), mode="reflect")[:, 0]; s = torch.stft(y, 2048, 480, 2048, win, center=False, return_complex=True); return torch.sqrt(s.real ** 2 + s.imag ** 2 + 2e-7)
    mel = lambda s: torch.log(torch.clamp(mb @ s, min=2e-6))
    data = [(audio.load(c), np.load(c.with_suffix(".npz"))) for c in clips]; data = [(x, z["f0"], np.repeat(z["h"].astype(np.float32), 2, 0)) for x, z in data]
    rng = np.random.default_rng(start); val = list(range(0, len(data), max(4, len(data) // 3)))[:3] if len(data) >= 6 else [0]; tr = [i for i in range(len(data)) if i not in val] or val
    def get(ids, T=160):
        T = min([T] + [len(data[i][1]) for i in ids]); W, S0, H = [], [], []
        for i in ids:
            x, f, h = data[i]; a = int(rng.integers(0, len(f) - T + 1)); W.append(x[a * 480:(a + T) * 480]); S0.append(f[a:a + T]); H.append(h[a:a + T])
        t = lambda v: torch.from_numpy(np.stack(v)).to(dev); f = np.stack(S0); return t(W).float(), torch.from_numpy(f).float().to(dev), torch.from_numpy(rvc.coarse(f)).to(dev), t(H).float(), torch.full((len(ids),), T, device=dev)
    def forward(ids):
        w, f, c, h, n = get(ids); s = spec(w); y, at, xm, zm, (z, zp, mp, lp, mq, lq) = G(h, n, c, f, s, n, torch.zeros(len(ids), dtype=torch.long, device=dev))
        m = commons.slice_segments(mel(s), at, SEG); wv = commons.slice_segments(w[:, None], at * 480, SEG * 480); return y, wv, F.l1_loss(m, mel(spec(y[:, 0]))), losses.kl_loss(zp, lq, mp, lp, zm)
    def validate():
        nonlocal rng
        keep, rng, st = rng, np.random.default_rng(7), torch.get_rng_state(); torch.manual_seed(7); G.eval()
        with torch.no_grad(): v = float(np.mean([float(forward([i])[2]) for i in val for _ in range(2)]))
        G.train(); rng = keep; torch.set_rng_state(st); return v
    log = open(out / "metrics.jsonl", "a", encoding="utf8"); t0 = time.time(); best = min([h["val_mel"] for h in hist if "val_mel" in h], default=9e9)
    def save(o, path):
        t = Path(path).with_suffix(".tmp"); torch.save(o, t); t.replace(path)          # jamais de checkpoint à moitié écrit
    def export(path):
        sd = {k: v.detach().cpu().half() for k, v in G.state_dict().items() if not k.startswith("enc_q")}; sd["emb_g.weight"] = sd["emb_g.weight"][:1]
        save({"weight": sd, "config": [*rvc.CFG[:1], 32, *rvc.CFG[2:], 1, 256, SR], "version": "v2", "f0": 1, "sr": "48k", "info": f"{name} {mode}"}, path)
    if start == 0: v0 = best = validate(); log.write(json.dumps({"step": 0, "val_mel": v0}) + "\n"); log.flush(); export(out / "model.pth")
    for step in range(start + 1, start + steps + 1):
        y, w, lm, kl = forward(list(rng.choice(tr, min(batch, len(tr)), replace=False))); m = {"step": step, "mel": round(float(lm), 4), "kl": round(float(kl), 3)}
        if full:
            dr, dg, _, _ = D(w, y.detach()); ld, _, _ = losses.discriminator_loss(dr, dg); od.zero_grad(); ld.backward(); commons.clip_grad_value_(D.parameters(), None); od.step()
            dr, dg, fr, fg = D(w, y); lg = lm * 45 + kl + losses.feature_loss(fr, fg) + losses.generator_loss(dg)[0]; m["disc"] = round(float(ld), 3)
        else: lg = lm * 45 + kl
        if not torch.isfinite(lg): raise RuntimeError("Entraînement divergent (perte non finie) : baissez le taux d'apprentissage.")
        og.zero_grad(); lg.backward(); torch.nn.utils.clip_grad_norm_(P, 10 if not full else 1e3); og.step()
        if step % save_every == 0 or step == start + steps:
            m["val_mel"] = round(validate(), 4); export(out / f"step_{step}.pth"); save({"g": G.state_dict(), "step": step}, out / "ckpt.pt")
            if m["val_mel"] < best: best = m["val_mel"]; export(out / "model.pth"); m["best"] = True
        log.write(json.dumps(m) + "\n"); log.flush(); el = time.time() - t0; k = step - start
        progress(k / steps * .97, f"Étape {step}/{start + steps} · mel {m['mel']:.3f} · reste {el / k * (steps - k) / 60:.0f} min")
    log.close(); H = np.concatenate([h[::2] for _, _, h in data]); np.save(out / "model.npy", H[np.random.default_rng(0).permutation(len(H))[:12000]])
    M = [json.loads(l) for l in open(out / "metrics.jsonl", encoding="utf8")]; meta = {**info["rights"], "sid": 0, "sr": SR, "f0_hz": info["f0_hz"], "dataset": ds, "mode": mode, "steps": start + steps, "seconds": info["seconds"], "base_speaker": sid,
            "val_mel_start": next((m["val_mel"] for m in M if "val_mel" in m), None), "val_mel_best": round(best, 4), "versions": sorted((int(p.stem[5:]) for p in out.glob("step_*.pth")))}
    return store.add_voice(name, "personnalise", out / "model.pth", meta, vid)


def train_job(pid, prm, progress):
    v = train(prm["dataset"], prm["name"], prm.get("mode", "rapide"), int(prm.get("steps", 300)), int(prm.get("batch", 2)), float(prm.get("lr", 1e-4)), int(prm.get("save_every", 100)), prm.get("resume"), progress)
    return {"voice": v["id"], "val_mel_start": v["meta"]["val_mel_start"], "val_mel_best": v["meta"]["val_mel_best"]}


def compare_versions(vid, clip):
    """Même phrase passée dans chaque version enregistrée d'un modèle."""
    v = store.voice(vid); x = audio.load(clip)[:6 * SR]; from . import evaluate; R = []
    for p in sorted(Path(v["path"]).parent.glob("step_*.pth"), key=lambda p: int(p.stem[5:])):
        net, sr = rvc.load_net(p); y = rvc.convert(x, net, sr); R.append({"version": int(p.stem[5:]), "phonetic": evaluate.phonetic(x, y)})
    return R
