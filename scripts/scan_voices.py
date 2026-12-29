"""Mesure les 109 locuteurs du modèle de base et choisit une sélection variée.
Usage : python scripts/scan_voices.py extrait_chanté.wav   (~10 min sur CPU)
Le genre est déduit de l'empreinte vocale et des formants (répartition bimodale nette), pas d'une identité."""
import json, sys, tempfile, time, warnings
from pathlib import Path
warnings.filterwarnings("ignore"); ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
import librosa, numpy as np


def scan(path, out):
    import torch
    from studio import audio, evaluate as E, pitch, rvc
    from studio.config import SR
    x = audio.load(path); f = pitch.f0(x)[0]; a = int(np.convolve(f > 0, np.ones(260), "valid").argmax()) * 480; x = x[a:a + int(SR * 2.6)]; n = len(x) // 480
    f = audio.fit(pitch.f0(x)[0], n); f = (f * 165 / np.median(f[f > 0])).astype(np.float32)
    net, _ = rvc.load_net(); h = torch.from_numpy(rvc.content10(x, n))[None]; F = torch.from_numpy(f)[None]; c = torch.from_numpy(rvc.coarse(f))[None]; R = []

    def formants(y):
        y = librosa.resample(y, orig_sr=SR, target_sr=11000); y = np.append(y[0], y[1:] - .95 * y[:-1]); o = []
        for i in range(0, len(y) - 330, 110):
            s = y[i:i + 330] * np.hamming(330)
            if np.sqrt((s ** 2).mean()) < .008: continue
            r = np.roots(librosa.lpc(s, order=12)); r = r[r.imag > 0]; fr, bw = np.angle(r) * 11000 / 2 / np.pi, -np.log(np.abs(r)) * 11000 / np.pi
            fr = np.sort(fr[(fr > 200) & (bw < 500)])
            if len(fr) >= 4: o.append(fr[:4])
        return np.median(o, 0) if o else np.zeros(4)
    with torch.inference_mode():
        for sid in range(109):
            g = net.emb_g.weight[sid][None, :, None]; m, l, k = net.enc_p(h, c, torch.tensor([n]))
            y = rvc._decode(net, net.flow((m + torch.exp(l) * torch.randn(m.shape, generator=torch.Generator().manual_seed(0)) * .4) * k, k, g=g, reverse=True), F, g)
            S = np.abs(librosa.stft(y, n_fft=2048))
            R.append(dict(sid=sid, formants=[round(float(v)) for v in formants(y)], centroid=round(float((S.sum(1) * np.arange(1025) * 23.4).sum() / S.sum())), phonetic=E.phonetic(x[:len(y)], y), emb=[round(float(v), 4) for v in E.speaker(y)]))
            print(f"{sid + 1}/109", end="\r", flush=True)
    Path(out).write_text(json.dumps(R))


def select(src, per=6):
    R = json.loads(Path(src).read_text()); E = np.array([r["emb"] for r in R]); F = np.array([r["formants"] for r in R], float); Z = E - E.mean(0)
    u, s, _ = np.linalg.svd(Z, full_matrices=False); pc = u[:, 0] * s[0]; pc *= np.sign(np.corrcoef(pc, F[:, 1:].mean(1))[0, 1])       # + = formants aigus
    a, b = np.percentile(pc, [10, 90])
    for _ in range(50): m = np.abs(pc - a) < np.abs(pc - b); a, b = pc[m].mean(), pc[~m].mean()
    fem = ~m; mg = np.abs(pc - (a + b) / 2) / (b - a); ph = np.array([r["phonetic"] for r in R]); cen = np.array([r["centroid"] for r in R]); out = []
    print("voix féminines :", int(fem.sum()), "masculines :", int((~fem).sum()))
    for g, mask in (("femme", fem), ("homme", ~fem)):
        ok = [i for i in np.flatnonzero(mask) if mg[i] > .3]; q = lambda i: (ph[i] - ph.min()) / np.ptp(ph); ch = [max(ok, key=q)]
        while len(ch) < per: ch.append(max((i for i in ok if i not in ch), key=lambda i: q(i) * .5 - max(E[i] @ E[j] for j in ch)))      # intelligible ET différente des précédentes
        ch.sort(key=lambda i: cen[i])
        for n, i in enumerate(ch):
            tone = ["très douce", "douce", "ronde", "équilibrée", "claire", "brillante"][n * 6 // per]
            out.append({"id": f"base{i:03d}", "sid": int(i), "name": f"{'Féminine' if g == 'femme' else 'Masculine'} {tone}", "gender": g, "f0_hz": 210 if g == "femme" else 122, "score": float(ph[i]), "formants": R[i]["formants"], "character": f"Brillance {cen[i] / 1000:.1f} kHz, formants F2 {R[i]['formants'][1]} et F3 {R[i]['formants'][2]} Hz"})
    (ROOT / "studio" / "voices_base.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf8"); np.save(ROOT / "studio" / "speakers.npy", E.astype(np.float32)); print("\n".join(f"{v['name']:24s} sid {v['sid']:3d}  {v['score']:.3f}  {v['character']}" for v in out))


if __name__ == "__main__":
    t = Path(tempfile.gettempdir()) / "scan_voix.json"
    if sys.argv[1].endswith(".json"): t = sys.argv[1]
    else: scan(sys.argv[1], t)
    select(t)
