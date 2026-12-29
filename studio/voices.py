"""Bibliothèque de voix : provenance, licence et consentement sont obligatoires."""
from __future__ import annotations
import json, shutil, zipfile
from pathlib import Path
import numpy as np
from .config import RVC_G, SR, VOICES
from . import audio, store

KINDS = {"base": "Préentraînée (VCTK)", "zero_shot": "Zero-shot (extrait de référence)", "importe": "Modèle importé", "personnalise": "Modèle personnalisé (entraîné ici)"}


def seed_catalog():
    """Inscrit les voix du modèle de base sélectionnées par mesure (scripts/scan_voices.py)."""
    f = Path(__file__).with_name("voices_base.json")
    if not f.exists(): return
    for v in json.loads(f.read_text("utf8")):
        if not store.one("SELECT id FROM voices WHERE id=?", v["id"]):
            store.add_voice(v["name"], "base", RVC_G, {**v, "license": "Poids RVC : MIT · données VCTK : CC BY 4.0", "source": "lj1995/VoiceConversionWebUI pretrained_v2/f0G48k",
                                                       "owner": "Locuteurs du corpus VCTK (Université d'Édimbourg)", "consent": True}, v["id"])


def check_rights(m):
    for k, l in (("owner", "la personne à qui appartient la voix"), ("license", "la licence"), ("source", "la provenance")):
        m[k] = str(m.get(k) or "").strip()[:300]
        if not m[k]: raise ValueError(f"Information obligatoire manquante : {l}.")
    if m.get("consent") is not True: raise ValueError("Le consentement explicite de la personne est obligatoire.")


def import_rvc(path, index, name, meta, owner="local"):
    """Vérifie que le modèle se charge réellement avant de l'accepter. weights_only : aucun code exécuté."""
    check_rights(meta); from . import rvc
    net, sr = rvc.load_net(path); vid = store.nid(); d = VOICES / vid; d.mkdir(parents=True)
    out = d / "model.pth"; shutil.copy(path, out)
    if index:
        a = np.load(index, allow_pickle=False)
        if a.ndim != 2 or a.shape[1] != 768: raise ValueError("Index incompatible : matrice (n, 768) au format .npy attendue.")
        np.save(d / "model.npy", a.astype(np.float32))
    return store.add_voice(name, "importe", out, {**meta, "sid": 0, "sr": sr}, vid, owner)


def add_reference(path, name, meta, owner="local"):
    check_rights(meta); x = audio.load(path); from . import pitch
    if len(x) < 5 * SR: raise ValueError("Il faut au moins 5 secondes de voix seule.")
    f, _ = pitch.f0(x[:30 * SR]); v = (f > 0)
    if v.mean() < .25: raise ValueError("Trop peu de voix dans cet extrait.")
    c = np.convolve(v, np.ones(1000), "valid") if len(v) > 1000 else np.array([0]); a = int(c.argmax()) * 480      # les 10 s les plus chantées
    vid = store.nid(); p = VOICES / vid / "reference.wav"; audio.save(p, x[a:a + 10 * SR]); med = float(np.median(f[v]))
    return store.add_voice(name, "zero_shot", p, {**meta, "f0_hz": round(med), "gender": meta.get("gender") or None}, vid, owner)


def export(vid, out):
    v = store.voice(vid)
    if v["kind"] == "base": raise ValueError("Une voix du modèle de base n'a pas de fichier propre à exporter.")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for f in store.vpath(v).parent.iterdir():
            if f.name in ("model.pth", "model.npy", "reference.wav"): z.write(f, f.name)
        z.writestr("voice.json", store.js({"name": v["name"], "kind": v["kind"], "meta": v["meta"], "format": 1}))
    return out


def reimport(path, owner="local"):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 600 * 2**20: raise ValueError("Archive trop volumineuse.")          # bombe de décompression
        n = set(z.namelist())
        if "voice.json" not in n or not n <= {"voice.json", "model.pth", "model.npy", "reference.wav"}: raise ValueError("Archive de voix invalide.")
        j = json.loads(z.read("voice.json")); check_rights(j["meta"])
        if j["kind"] not in KINDS or j["kind"] == "base": raise ValueError("Type de voix invalide.")
        vid = store.nid(); d = VOICES / vid; d.mkdir(parents=True)
        for f in n - {"voice.json"}:
            with z.open(f) as s, open(d / f, "wb") as o: shutil.copyfileobj(s, o)
    main = d / ("reference.wav" if j["kind"] == "zero_shot" else "model.pth")
    if j["kind"] != "zero_shot": from . import rvc; rvc.load_net(main)
    return store.add_voice(j["name"], j["kind"], main, j["meta"], vid, owner)


def mix_voice(name, weights, owner="local"):
    """Nouvelle voix par mélange de locuteurs du modèle de base."""
    if not str(name).strip() or len(weights) > 8: raise ValueError("Donnez un nom et au plus 8 voix.")
    w = {int(k): float(v) for k, v in weights.items() if 0 < float(v) <= 1}
    if len(w) < 2 or any(not 0 <= k < 109 for k in w): raise ValueError("Choisissez au moins deux voix du modèle de base.")
    b = [v for v in store.all("SELECT * FROM voices WHERE kind='base'") if v["meta"].get("sid") in w]
    f0 = np.mean([v["meta"]["f0_hz"] for v in b]) if b else 180; g = {v["meta"]["gender"] for v in b}
    return store.add_voice(str(name).strip()[:80], "base", RVC_G, {"mix": w, "f0_hz": round(float(f0)), "gender": g.pop() if len(g) == 1 else None, "license": "Poids RVC : MIT · données VCTK : CC BY 4.0",
                                                 "source": "mélange de locuteurs VCTK", "owner": "Voix synthétique (mélange)", "consent": True}, owner=owner)
