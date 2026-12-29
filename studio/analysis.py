"""Analyse automatique d'un enregistrement et réglages conseillés."""
from __future__ import annotations
import json, subprocess
import numpy as np
from scipy import signal
from .config import SR
from . import audio, clean, dsp, pitch, theory


def probe(path) -> dict:
    from .config import ffmpeg
    from pathlib import Path
    exe = ffmpeg(); exe = str(Path(exe).with_name(Path(exe).name.replace("ffmpeg", "ffprobe")))
    r = subprocess.run([exe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=codec_name,sample_rate,channels,bit_rate:format=duration,bit_rate", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try: j = json.loads(r.stdout); s = j["streams"][0]
    except (ValueError, KeyError, IndexError): return {}
    return {"codec": s["codec_name"], "sample_rate": int(s["sample_rate"]), "channels": s["channels"],
            "bitrate_kbps": round(int(j["format"].get("bit_rate", 0)) / 1000)}


def silences(x, floor, min_dur=.4):
    q = dsp._level(x, 30, SR)[::480] < max(floor + 8, -55)
    e = np.flatnonzero(np.diff(np.concatenate([[0], q, [0]])))
    return [[round(a / 100, 2), round(b / 100, 2)] for a, b in zip(e[::2], e[1::2]) if (b - a) / 100 >= min_dur]


def reverberation(x, f):
    """Pente de décroissance après les fins de notes, en s équivalentes T60 (estimation grossière)."""
    L = dsp._level(x, 10, SR)[::480]; v = audio.fit(f, len(L)) > 0; r = []
    for i in np.flatnonzero(v[:-1] & ~v[1:]):
        s = L[i:i + 20]
        if len(s) == 20 and not v[i + 1:i + 20].any() and s[0] - s.min() > 12:
            k = int(s.argmin())
            if k > 4: r.append(-60 / min(np.polyfit(np.arange(k) / 100, s[:k], 1)[0], -30))
    return round(float(np.median(r)), 2) if len(r) >= 3 else None


def instruments(x, f, conf):
    """Présence probable d'instruments : énergie tonale hors des harmoniques de la voix."""
    _, _, S = signal.stft(x, SR, nperseg=4096, noverlap=4096 - 480, boundary="even")
    P = np.abs(S) ** 2; n = min(P.shape[1], len(f)); fr = np.arange(P.shape[0]) * SR / 4096
    band = (fr > 60) & (fr < 4000); out = []
    for t in range(0, n, 5):
        if f[t] <= 0 or conf[t] < .3: continue
        d = np.abs(fr / f[t] - np.round(fr / f[t])) * f[t]
        out.append(P[band & (d > max(45, .12 * f[t])), t].sum() / (P[band, t].sum() + 1e-12))
    r = float(np.median(out)) if out else 1.0
    L = dsp._level(x, 30, SR)[::480][:n]; un = f[:len(L)] == 0
    bg = float(np.median(L[un]) - np.median(L[~un])) if un.sum() > 20 and (~un).any() else -60
    s = float(np.clip((r - .06) / .3, 0, 1) * .7 + np.clip((bg + 22) / 15, 0, 1) * .3)
    return round(s, 2)


def vibrato(f):
    """Taux (Hz) et profondeur (cents) du vibrato sur les notes tenues."""
    r = []
    for n in pitch.notes(f):
        if n["end"] - n["start"] < .45: continue
        m, _ = pitch.contour(f[int(n["start"] * 100):int(n["end"] * 100)])
        m = signal.detrend(m[4:-4] * 100)
        if len(m) < 32: continue
        S = np.abs(np.fft.rfft(m * np.hanning(len(m)), 512)); fr = np.fft.rfftfreq(512, .01)
        b = (fr > 4) & (fr < 8.5)
        if S[b].max() > 1.0 * S[(fr > .5) & (fr <= 4)].max():
            r.append((fr[b][S[b].argmax()], np.std(m) * np.sqrt(2)))
    return {"rate_hz": round(float(np.median([a for a, _ in r])), 1), "depth_cents": round(float(np.median([b for _, b in r])))} if r else None


def analyze(path, bpm=None) -> dict:
    x = audio.load(path); info = probe(path)
    return analyze_signal(x, info, bpm)


def analyze_signal(x, info=None, bpm=None) -> dict:
    f, conf = pitch.f0(x); ns = pitch.notes(f); L = dsp._level(x, 50, SR)[::480]
    floor = float(np.percentile(L, 5)); sp = float(np.percentile(L, 75))
    k = theory.tonality(ns); off = k["tuning"]
    sc = set(theory.scale(k))
    dev = [(theory.q(n) - min((c for c in range(24, 100) if c % 12 in sc), key=lambda c: abs(c - theory.q(n)))) * 100 for n in ns]
    clip = int(((np.abs(x) > .985)[:-1] & (np.abs(np.diff(x)) < 1e-4)).sum())
    v = f[f > 0]; m = pitch.midi(v) if len(v) else np.array([0.])
    bt = theory.beats(x, ns, SR, bpm); sil = silences(x, floor)
    med = float(np.median(v)) if len(v) else 0
    r = {"duration": round(len(x) / SR, 2), "file": info or {}, "lufs": round(dsp.lufs(x), 1),
         "peak_db": round(float(dsp.to_db(np.abs(x).max())), 1), "noise_floor_db": round(floor, 1), "snr_db": round(sp - floor, 1),
         "clipped_samples": clip, "bandwidth_hz": round(clean.bandwidth(x)), "silences": sil, "reverb_t60": reverberation(x, f),
         "instruments": instruments(x, f, conf),
         "pitch": {"median_hz": round(med, 1), "low": round(float(np.percentile(m, 3)), 1), "high": round(float(np.percentile(m, 97)), 1),
                   "voiced_ratio": round(float((f > 0).mean()), 2),
                   "register": "grave (type masculin)" if med < 175 else "médium" if med < 230 else "aigu (type féminin)"},
         "tuning_cents": round(off), "drift_cents": round(k["drift"]), "key": k, "tempo": bt, "vibrato": vibrato(f),
         "stability_cents": round(float(np.median([n["dev"] for n in ns])), 1) if ns else None,
         "intonation_error_cents": round(float(np.mean(np.abs(dev))), 1) if ns else None,
         "off_notes": int(sum(abs(d) > 35 for d in dev)), "notes": ns, "phrases": theory.phrases(f, ns)}
    r["advice"], r["suggested"] = advise(r)
    return r


def advise(r):
    a, s = [], {"denoise": .35, "dereverb": 0.0, "restore": 0.0, "level": "leger", "separate": False}
    if r["instruments"] > .55: a.append("Des instruments semblent présents : séparez d'abord la voix."); s["separate"] = True
    if r["snr_db"] < 25: a.append("Bruit de fond marqué : débruitage conseillé."); s["denoise"] = .75
    elif r["snr_db"] < 40: s["denoise"] = .5
    if r["clipped_samples"] > 200: a.append("Saturation détectée : elle n'est pas réversible, réenregistrez plus loin du micro si possible.")
    if r["bandwidth_hz"] < 14000: a.append(f"Bande passante limitée à {r['bandwidth_hz'] / 1000:.1f} kHz (messagerie ou codec) : restauration légère."); s["restore"] = .3
    if (r["reverb_t60"] or 0) > .7: a.append("Pièce réverbérante : réduction de réverbération conseillée."); s["dereverb"] = .5
    e = r["intonation_error_cents"] or 0
    s["level"] = "naturel" if e < 12 else "leger" if e < 20 else "equilibre"
    if e >= 20: a.append(f"Écart de justesse moyen de {e:.0f} cents : correction équilibrée conseillée.")
    if r["tempo"]["confidence"] < .35: a.append("Tempo incertain (chant libre) : vérifiez-le avant de créer l'accompagnement.")
    if r["drift_cents"] >= 25: a.append(f"La référence de justesse dérive de {r['drift_cents']} cents pendant le chant (normal a cappella) : la correction la redresse progressivement.")
    if abs(r["tuning_cents"]) > 15: a.append(f"Le chant est accordé à {r['tuning_cents']:+d} cents du diapason 440 Hz : il sera recalé pour jouer avec des instruments.")
    return a or ["Enregistrement propre : traitements légers suffisants."], s
