"""Opérations du studio. Chacune lit des pistes, en produit de nouvelles, vérifie les fichiers et ne détruit rien.
Le résultat est mis en cache par (opération, paramètres, entrées) : relancer à l'identique est instantané."""
from __future__ import annotations
import json, re
from functools import lru_cache
from pathlib import Path
import numpy as np
from .config import PROJECTS, RVC_G, SR
from . import analysis, audio, clean, compose, dsp, edit, evaluate, harmony, mix, pitch, render, rvc, seedvc, store, theory, tune

SKIP = {"asset", "label"}


def _cached(pid, key):
    o = store.all("SELECT * FROM assets WHERE project=? AND key=? ORDER BY created", pid, key)
    if not o: return None
    try:
        for a in o:
            if a["kind"] in ("midi", "arrangement"):
                if not store.path(a).is_file(): return None
            else: audio.verify(store.path(a))
    except RuntimeError: return None
    return o


def _dir(pid): return PROJECTS / pid


def _put(pid, op, kind, label, x, parent, params, key, meta=None):
    p = audio.save(_dir(pid) / f"{store.nid()}_{kind}.wav", x); m = audio.verify(p)
    return store.add_asset(pid, op, kind, label, p, parent, params, {**m, "lufs": round(dsp.lufs(x), 1), **(meta or {})}, key)


def _op(kind_fn):
    """Décorateur : charge la piste d'entrée, gère le cache, renvoie les identifiants produits."""
    def run(pid, prm, progress):
        a = store.asset(prm["asset"]); q = {k: v for k, v in prm.items() if k not in SKIP and v is not None}
        key = store.cache_key(kind_fn.__name__, q, [a["key"] or a["id"]])
        hit = _cached(pid, key)
        if hit: progress(1, "Résultat déjà calculé"); return {"assets": [h["id"] for h in hit], "cached": True}
        out = kind_fn(pid, a, q, key, progress)
        return {"assets": [o["id"] for o in out], "cached": False}
    run.__name__ = kind_fn.__name__
    return run


def _an(a, bpm=None, typ=None):
    """Analyse d'une piste (mémorisée dans ses métadonnées)."""
    m = a["meta"].get("analysis")
    if m and (bpm is None or m["tempo"].get("forced") == bpm): return m
    r = analysis.analyze(store.path(a), bpm, typ); r["file"] = a["meta"].get("file") or r["file"]; r["tempo"]["forced"] = bpm
    meta = {**a["meta"], "analysis": r}; store.run("UPDATE assets SET meta=? WHERE id=?", store.js(meta), a["id"]); a["meta"] = meta
    return r


def analyze(pid, prm, progress):
    a = store.asset(prm["asset"]); progress(.1, "Analyse de la voix, de la mélodie et du tempo")
    if prm.get("force") or prm.get("type"): a["meta"].pop("analysis", None)
    r = _an(a, prm.get("bpm"), prm.get("type")); return {"assets": [a["id"]], "advice": r["advice"]}


@_op
def separate(pid, a, q, key, progress):
    progress(.05, "Séparation voix / instruments")
    v, i = clean.separate(store.path(a), progress)
    return [_put(pid, "separate", "voix", "Voix isolée", v, a["id"], q, key), _put(pid, "separate", "instrumental", "Instrumental isolé", i, a["id"], q, key)]


@_op
def cleanup(pid, a, q, key, progress):
    progress(.05, "Nettoyage")
    x = audio.load(store.path(a))
    y = clean.clean(x, **{k: v for k, v in q.items() if k in ("denoise_amt", "dereverb_amt", "deess_amt", "eq", "comp", "restore", "declick_on", "target")}, progress=progress)
    ph = evaluate.phonetic(x, y)      # garde-fou : un débruitage trop fort mange les consonnes
    return [_put(pid, "cleanup", "nettoyee", "Voix nettoyée", y, a["id"], q, key, {"phonetic": ph, "warning": "Traitement agressif : paroles altérées, réduisez le débruitage." if ph < .85 else None})]


@_op
def perform(pid, a, q, key, progress):
    progress(.05, "Correction de l'interprétation"); x = audio.load(store.path(a)); q = dict(q); k = q.get("key_override"); an = _an(a) if q.get("rhythm") or q.get("level") in ("equilibre", "prononce") else None
    args = {n: v for n, v in q.items() if n in ("level", "vibrato", "edits", "transpose", "formant", "retune_to_440", "expression", "correction", "stability", "rhythm", "dynamics", "drift", "pitch_at")}
    y, info = tune.perform(x, key=k, beats=an["tempo"]["beats"] if an and an["tempo"]["confidence"] > .3 else None, progress=progress, **args)
    y = dsp.loudness(y, float(np.clip(dsp.lufs(x), -30, -14)))          # même niveau que la source : comparaison honnête à l'oreille
    m = evaluate.tones(pitch.f0(x)[0], pitch.f0(y)[0]) if len(x) == len(y) else {}
    return [_put(pid, "perform", "amelioree", f"Voix améliorée ({q.get('level', 'leger')})", y, a["id"], q, key, {**info, **m})]


@_op
def retouch(pid, a, q, key, progress):
    """Retouches libres, dans l'ordre, sur n'importe quel son. La stéréo est conservée."""
    x = audio.load_native(store.path(a)); progress(.05, "Retouches")
    def other(i):
        b = store.asset(i)
        if b["project"] != pid: raise ValueError("Cette piste appartient à un autre projet.")
        return audio.load_native(store.path(b))
    n = store.one("SELECT count(*) n FROM assets WHERE project=? AND op='retouch'", pid)["n"] + 1
    y = edit.apply(x, q["steps"], other, progress); k = a["kind"] if a["kind"] in ("master", "acappella", "instrumental") else "retouche"
    return [_put(pid, "retouch", k, re.sub(r" \(retouche \d+\)$", "", a["label"]) + f" (retouche {n})", y, a["id"], q, key, {"offset_changed": edit.moves_time(q["steps"])})]


# ---------------------------------------------------------------- conversion
@lru_cache(2)
def _net(path): return rvc.load_net(path)


def _voice_fn(vid):
    """Retourne f(x, semitones, seed, params, progress) pour n'importe quel type de voix."""
    v = store.voice(vid); m = v["meta"]
    if v["kind"] == "zero_shot":
        ref = audio.load(store.vpath(v))
        return v, lambda x, st, seed, q, pr: seedvc.convert(x, ref, steps=int(q.get("steps", 12)), semitones=st, seed=seed, progress=pr)
    net, sr = _net(str(store.vpath(v))) if v["kind"] != "base" else _net(str(RVC_G))
    ix = store.vpath(v).with_suffix(".npy") if v["kind"] != "base" else None; ix = np.load(ix) if ix and ix.exists() else None
    sid = {int(k): w for k, w in m["mix"].items()} if m.get("mix") else int(m.get("sid", 0))
    return v, lambda x, st, seed, q, pr: rvc.convert(x, net, sr, sid, st, index=ix, index_rate=q.get("index_rate", .5), protect=q.get("protect", .33), noise=q.get("noise", .4), seed=seed, progress=pr)


def auto_semitones(med, voice):
    """Transposition vers le registre de la voix visée, par octave ou quinte : la tonalité reste jouable."""
    t = voice["meta"].get("f0_hz")
    if not t or not med: return 0
    d = 12 * np.log2(t / med)
    return int(min((-12, 0, 12), key=lambda s: abs(s - d)) if abs(d) > 5 else 0)


@_op
def convert(pid, a, q, key, progress):
    """Conversion chantée. strength<1 mélange le timbre ; variants>1 produit plusieurs interprétations."""
    x = audio.load(store.path(a)); progress(.03, "Chargement de la voix"); v, fn = _voice_fn(q["voice"])
    f = pitch.f0(x)[0]; med = float(np.median(f[f > 0])) if (f > 0).any() else 0
    st = q.get("semitones"); st = auto_semitones(med, v) if st in (None, "auto") else float(st)
    out, N = [], max(1, min(5, int(q.get("variants", 1))))
    for i in range(N):
        progress(.05 + .85 * i / N, f"Conversion vers « {v['name']} »" + (f" ({i + 1}/{N})" if N > 1 else ""))
        # chaque variante change réellement l'interprétation : aléa du modèle, souffle, vibrato
        p = {**q, "noise": q.get("noise", .4) + .13 * (i % 3)}; xi = x
        if i: xi = tune.perform(x, "naturel", correction=0, stability=0, dynamics=0, drift=0, vibrato=[1, 1.35, .7, 1.2, .85][i], expression=[1, 1.2, .9, 1.35, 1][i])[0]
        y = fn(xi, st, int(q.get("seed", 0)) + i, p, lambda r: progress(.05 + .85 * (i + .9 * r) / N))
        y = rvc.match_dynamics(y, xi, .8)
        fy = None
        if q.get("formant", 1) != 1 or q.get("vibrato", 1) != 1:
            fy = pitch.f0(y)[0]; ns = pitch.notes(fy); tg, _ = tune.curve(fy, ns, set(range(12)), 0, correction=0, stability=0, drift=0, vibrato=q.get("vibrato", 1))
            y = psola_shift(y, fy, tg, q.get("formant", 1))
        s = float(q.get("strength", 1))
        if s < .999:
            o = xi if not st else psola_shift(xi, f, f * 2 ** (st / 12), 1)
            y = rvc.blend(o, y, s)
        y = dsp.loudness(y, -16); progress(.05 + .85 * (i + .95) / N, "Contrôle qualité")
        out.append(_put(pid, "convert", "convertie", v["name"] + (f" · variante {i + 1}" if N > 1 else ""), y, a["id"], {**q, "variant": i}, key,
                        {"quality": evaluate.compare(x, y), "semitones": st, "voice_name": v["name"], "engine": v["kind"]}))
    return out


@_op
def versions(pid, a, q, key, progress):
    """Même phrase (8 s) chantée par chaque version enregistrée d'un modèle personnel, pour les départager à l'écoute."""
    v = store.voice(q["voice"]); P = sorted(store.vpath(v).parent.glob("step_*.pth"), key=lambda p: int(p.stem[5:]))
    if not P: raise ValueError("Ce modèle n'a pas de versions enregistrées.")
    x = audio.load(store.path(a)); n = 8 * SR
    if len(x) > n: e = np.convolve(x[::480] ** 2, np.ones(800), "valid"); x = x[int(e.argmax()) * 480:][:n]            # passage le plus chanté
    f = pitch.f0(x)[0]; st = auto_semitones(float(np.median(f[f > 0])) if (f > 0).any() else 0, v); out = []
    for i, p in enumerate(P):
        progress(i / len(P), f"Version {p.stem[5:]} ({i + 1}/{len(P)})"); net, sr = rvc.load_net(p); y = dsp.loudness(rvc.match_dynamics(rvc.convert(x, net, sr, 0, st), x, .8), -16)
        out.append(_put(pid, "versions", "essai", f"{v['name']}, version {p.stem[5:]}", y, a["id"], {**q, "version": int(p.stem[5:])}, key, {"quality": evaluate.compare(x, y)}))
    return out


def psola_shift(x, f, tg, form):
    from . import psola
    return psola.shift(x, f, tg, form)


@_op
def choir(pid, a, q, key, progress):
    preset = q.get("preset", "duo"); progress(.05, "Construction des harmonies"); x = audio.load(store.path(a)); voices = q.get("voices") or []
    arr = json.loads(store.path(store.asset(q["arrangement"])).read_text("utf8")) if q.get("arrangement") else None
    off = arr["vocal_offset"] if arr else 0; ch = [{**c, "start": c["start"] - off, "end": c["end"] - off} for c in arr["chords"]] if arr else None
    def conv(y, i, name):
        if not voices: return y
        _, fn = _voice_fn(voices[i % len(voices)]); return rvc.match_dynamics(fn(y, 0, i, {}, None), y, .8)
    out = []
    for name, y, pn, g in harmony.choir(x, preset, q.get("key_override"), ch, conv if voices else None, int(q.get("seed", 0)), progress):
        out.append(_put(pid, "choir", "choeur", name, dsp.loudness(y, -20), a["id"], q, key, {"pan": pn, "gain": g, "preset": preset}))
    return out


@_op
def accompany(pid, a, q, key, progress):
    """Compose, rend chaque instrument et écrit le MIDI. L'arrangement (JSON) reste modifiable."""
    progress(.05, "Analyse musicale"); an = _an(a, q.get("bpm"))
    args = {k: v for k, v in q.items() if k in ("style", "meter", "instruments", "chords", "structure", "intro_bars", "seed", "downbeat_shift", "chords_per_bar")}
    if q.get("key_override"): ns = [dict(n) for n in an["notes"]]; k = theory.tonality(ns, q["key_override"]); an = {**an, "notes": ns, "key": k, "tuning_cents": round(k["tuning"])}
    progress(.2, "Composition"); arr = compose.compose(an, **args); chk = compose.check(arr, an["notes"])
    d = _dir(pid); n = store.nid(); ap = d / f"{n}_arrangement.json"; ap.write_text(store.js(arr), "utf8"); mp = d / f"{n}.mid"; compose.to_midi(arr, mp)
    st = compose.STYLES[arr["style"]]["label"]; meta = {**chk, "bpm": arr["bpm"], "bars": arr["bars"], "key": arr["key"]["name"], "duration": arr["duration"], "vocal_offset": arr["vocal_offset"], "vocal": a["id"]}
    out = [store.add_asset(pid, "accompany", "arrangement", f"Arrangement {st}", ap, a["id"], q, meta, key), store.add_asset(pid, "accompany", "midi", f"MIDI {st}", mp, a["id"], q, meta, key)]
    progress(.3, "Rendu des instruments"); S = render.tracks(arr, lambda p: progress(.3 + .5 * p))
    for name, y in S.items():
        if np.abs(y).max() < 1e-4: raise RuntimeError(f"L'instrument « {name} » est muet.")
        t = arr["tracks"][name]; out.append(_put(pid, "accompany", "instrument", name, y, a["id"], q, key, {"pan": t["pan"], "gain": t["gain"], "reverb": t["reverb"], "arrangement": out[0]["id"]}))
    progress(.85, "Instrumental seul"); m = mix.master(mix.mix([_track(o) | {"signal": S[o["label"]]} for o in out[2:]], bpm=arr["bpm"]), -16)
    out.append(_put(pid, "accompany", "instrumental", f"Instrumental {st}", m, a["id"], q, key, {"arrangement": out[0]["id"], **meta}))
    return out


def _track(a, over=None):
    """Réglages de console par défaut d'une piste."""
    k = a["kind"]; fam = "choeur" if k == "choeur" else a["label"] if k == "instrument" else "voix" if k != "instrumental" else ""
    t = {**mix.DEFAULT, **mix.CHANNEL.get(fam, {}), "name": a["label"], "role": "voix" if fam == "voix" else fam}
    if k in ("instrument", "choeur"): t.update(gain=a["meta"].get("gain", -6), pan=a["meta"].get("pan", 0))
    if k == "instrument": t["reverb"] = a["meta"].get("reverb", .1)
    return {**t, **{x: v for x, v in (over or {}).items() if v is not None and x in mix.DEFAULT}}


def mixdown(pid, prm, progress):
    """prm.tracks : [{asset, gain, pan, ...}] ; offset : retard du chant quand un accompagnement a une introduction."""
    T = prm["tracks"]; q = {k: v for k, v in prm.items() if k != "label"}; A = [store.asset(t["asset"]) for t in T]
    key = store.cache_key("mixdown", q, [a["key"] or a["id"] for a in A]); hit = _cached(pid, key)
    if hit: return {"assets": [h["id"] for h in hit], "cached": True}
    arr = next((store.asset(a["meta"]["arrangement"]) for a in A if a["meta"].get("arrangement")), None); off = arr["meta"]["vocal_offset"] if arr else 0
    progress(.05, "Mixage"); X = []
    for a, t in zip(A, T):
        music = a["kind"] in ("instrument", "instrumental") and a["op"] == "accompany"
        X.append({**_track(a, t), "signal": audio.load_native(store.path(a)) if a["kind"] in ("instrument", "instrumental", "source", "retouche", "master") else audio.load(store.path(a)), "offset": 0 if music else off})
    m = mix.mix(X, duck=float(prm.get("duck", 2.5)), bpm=arr["meta"]["bpm"] if arr else 90, reverb_time=float(prm.get("reverb_time", 1.9)), progress=progress)
    progress(.8, "Mastering"); y = mix.master(m, float(prm.get("target", -14)), warmth=float(prm.get("warmth", .3)), width=float(prm.get("width", 1.1)))
    label = prm.get("label") or ("Morceau masterisé" if arr or any(a["kind"] == "instrumental" for a in A) else "A cappella améliorée")
    o = _put(pid, "mixdown", "master" if arr or any(a["kind"] in ("instrumental", "instrument") for a in A) else "acappella", label, y, A[0]["id"], q, key, {"lufs": round(dsp.lufs(y), 1), "peak_db": round(float(dsp.to_db(np.abs(y).max())), 2)})
    return {"assets": [o["id"]], "cached": False}


def plan(pid, prm, progress):
    """Exécute un plan de l'agent. Chaque étape référence les sorties précédentes ("$clean", "$tune", ...)."""
    env, done = dict(prm.get("env", {})), []; S = prm["steps"]
    def res(v):
        if isinstance(v, str) and v.startswith("$"):
            k = v[1:]
            if k not in env: raise RuntimeError(f"Étape manquante : {k}")
            return env[k]
        if isinstance(v, dict): return {a: res(b) for a, b in v.items()}
        if isinstance(v, list): return [y for x in v for y in (res(x) if isinstance(x, str) and isinstance(res(x), list) else [res(x)])]      # « $music.tracks » se déplie, une paire reste une paire
        return v
    for i, s in enumerate(S):
        p = {k: res(v) for k, v in s["params"].items()}
        if "tracks" in p: p["tracks"] = [t if isinstance(t, dict) else {"asset": t} for t in p["tracks"]]; p["tracks"] = [{**t, **(p.get("console", {}).get(store.asset(t["asset"])["label"], {}))} for t in p["tracks"]]; p.pop("console", None)
        r = OPS[s["op"]](pid, p, lambda q, m=None: progress((i + q) / len(S), f"{i + 1}/{len(S)} · {m}" if m else None))
        A = [store.asset(x) for x in r["assets"]]
        for x in A:                                       # aucune réussite annoncée sans fichier vérifié
            if x["kind"] not in ("midi", "arrangement"): audio.verify(store.path(x))
            elif not store.path(x).is_file(): raise RuntimeError(f"Fichier absent : {x['label']}")
        n = s.get("as", s["op"]); ids = [x["id"] for x in A]
        env[n] = ids[0]; env[n + ".all"] = ids; env[n + ".tracks"] = [x["id"] for x in A if x["kind"] in ("instrument", "choeur", "convertie")]
        for x in A: env[f"{n}.{x['kind']}"] = x["id"]
        done.append({"op": s["op"], "as": n, "assets": ids, "cached": r.get("cached", False)})
    store.set_state(pid, env=env)
    return {"steps": done, "assets": [x for d in done for x in d["assets"]], "checks": quality(done), "text": prm.get("text") or "", "summary": prm.get("summary") or []}


def quality(done):
    """Relit les mesures des pistes produites et formule des alertes honnêtes."""
    w = []
    for d in done:
        for i in d["assets"]:
            a = store.asset(i); q = a["meta"].get("quality") or {}
            if q.get("phonetic", 1) < .7: w.append(f"« {a['label']} » : paroles possiblement altérées (fidélité {q['phonetic']:.2f}).")
            if (q.get("tone_direction") or 1) < .85: w.append(f"« {a['label']} » : mouvements de hauteur modifiés, à faire vérifier par un locuteur natif.")
            if a["meta"].get("warning"): w.append(a["meta"]["warning"])
            if a["kind"] == "arrangement" and a["meta"]["chord_melody_fit"] < .55: w.append("Les accords suivent mal la mélodie : vérifiez la tonalité.")
    return w


def _lazy(mod, fn):
    def f(*a):
        import importlib
        return getattr(importlib.import_module(f"studio.{mod}"), fn)(*a)
    return f


OPS = {"analyze": analyze, "separate": separate, "clean": cleanup, "tune": perform, "convert": convert, "choir": choir, "accompany": accompany, "mix": mixdown, "versions": versions, "edit": retouch, "plan": plan,
       "dataset": _lazy("train", "prepare_job"), "train": _lazy("train", "train_job")}
