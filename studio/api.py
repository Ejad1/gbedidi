"""API du studio. En local : écoute sur 127.0.0.1, un seul utilisateur, pas de compte.
En ligne (STUDIO_ONLINE=1) : comptes obligatoires. Toute route /api absente de security.PUBLIC exige une session,
et toute donnée est cherchée AVEC son propriétaire : une ressource d'autrui répond « introuvable »."""
from __future__ import annotations
import json, pickle, re, shutil, tempfile, threading, time, zipfile
from contextlib import asynccontextmanager
from pathlib import Path
import numpy as np
from fastapi import Body, Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from . import __version__, agent, audio, auth, compose, config, dsp, harmony, jobs, mix, schemas, security, storage, store, tune, voices
from .config import MAX_BYTES, MAX_SECONDS, ONLINE, QUOTA

runner = jobs.Runner()
LOCAL = {"id": "local", "email": None, "name": "Moi", "role": "local", "created": 0, "sid": None}
decode = threading.BoundedSemaphore(2)                 # un décodage peut prendre plusieurs centaines de Mo


@asynccontextmanager
async def life(app):
    security.startup(); store.con(); voices.seed_catalog(); runner.start(); yield; runner.stop = True
    if runner.job: runner.cancel(runner.job)

app = FastAPI(title="Gbedidi", version=__version__, lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(security.Shield)


@app.exception_handler(KeyError)
async def nf(_, e): m = str(e.args[0]) if e.args else ""; return JSONResponse({"detail": m if m.endswith(("introuvable", "disque")) else "Élément introuvable"}, 404)
@app.exception_handler(ValueError)
async def bad(_, e): return JSONResponse({"detail": str(e)[:300] if type(e) is ValueError else "Demande illisible."}, 400)
@app.exception_handler(RequestValidationError)
async def shape(_, e): return JSONResponse({"detail": "Demande refusée : un champ manque ou n'a pas la bonne forme."}, 422)      # ne renvoie pas ce qui a été saisi
@app.exception_handler(auth.Denied)
async def no(_, e): return JSONResponse({"detail": str(e)}, e.code)


def me(req: Request): return req.scope.get("studio.user") or LOCAL
def ip(req: Request): return req.client.host if req.client else "?"
Me = Depends(me)


# ---- accès : seul chemin vers une donnée depuis une route
def own_project(pid, u):
    p = store.one("SELECT * FROM projects WHERE id=? AND owner=?", pid, u["id"])
    if not p: raise KeyError("Projet introuvable")
    return p
def own_asset(aid, u, pid=None):
    a = store.one("SELECT a.* FROM assets a JOIN projects p ON p.id=a.project WHERE a.id=? AND p.owner=?", aid, u["id"])
    if not a: raise KeyError("Piste introuvable")
    if pid and a["project"] != pid: raise ValueError("Cette piste appartient à un autre projet.")
    return a
def own_voice(vid, u, write=False):
    v = store.one("SELECT * FROM voices WHERE id=? AND (owner=? OR (owner IS NULL AND ?=0))", vid, u["id"], int(write))
    if not v: raise KeyError("Voix introuvable")
    return v
def own_job(jid, u):
    j = store.one("SELECT * FROM jobs WHERE id=? AND owner=?", jid, u["id"])
    if not j: raise KeyError("Tâche introuvable")
    return clean_job(j)
def clean_job(j): return {k: v for k, v in j.items() if k not in ("owner", "call") and not (ONLINE and k == "params")}
def clean_asset(a): return {k: v for k, v in a.items() if k not in ("path", "key", "size")} | {"key": a["key"] and a["key"][:12]}
def clean_voice(v): return {k: v[k] for k in ("id", "name", "kind", "created")} | {"meta": {k: x for k, x in v["meta"].items() if k != "files"}, "mine": v["owner"] is not None}
def offline_only():
    if ONLINE: raise auth.Denied("Cette fonction existe seulement dans la version installée sur ordinateur.", 403)


# ---- quotas (en ligne)
def usage(u):
    day = time.time() // 86400 * 86400; spent = "SELECT COALESCE(SUM(COALESCE(ended, ?) - started), 0) n FROM jobs WHERE started>=?"; now = time.time()
    return {"storage": int(store.one("SELECT COALESCE(SUM(a.size), 0) n FROM assets a JOIN projects p ON p.id=a.project WHERE p.owner=?", u["id"])["n"]), "minutes": round(store.one(spent + " AND owner=?", now, day, u["id"])["n"] / 60, 1), "all_minutes": store.one(spent, now, day)["n"] / 60,
            "projects": store.one("SELECT count(*) n FROM projects WHERE owner=?", u["id"])["n"], "voices": store.one("SELECT count(*) n FROM voices WHERE owner=?", u["id"])["n"]}
def room(u, n=0):
    if ONLINE and usage(u)["storage"] + n > QUOTA["storage"]: raise auth.Denied("Espace plein : supprimez des prises ou des projets dont vous n'avez plus besoin.", 413)
def enqueue(op, params, u, pid=None):
    if ONLINE:
        jobs.reap(); auth.limit("taches " + u["id"], 80, 3600); room(u); g = usage(u)
        if g["minutes"] >= QUOTA["minutes_day"]: raise auth.Denied(f"Vous avez utilisé vos {QUOTA['minutes_day']} minutes de calcul du jour. Le compteur repart à minuit (UTC).", 429)
        if g["all_minutes"] >= QUOTA["global_minutes_day"]: raise auth.Denied("Le studio a atteint sa capacité du jour. Revenez demain.", 503)
        if store.one("SELECT count(*) n FROM jobs WHERE owner=? AND status IN ('attente','en cours')", u["id"])["n"] >= QUOTA["queue"]: raise auth.Denied(f"{QUOTA['queue']} tâches sont déjà en cours : attendez qu'une se termine.", 429)
    j = jobs.submit(store.add_job(op, params, pid, u["id"])); runner.wake.set(); return clean_job(j)


def keep(f: UploadFile, folder: Path, exts=audio.EXTS) -> Path:
    ext = Path(f.filename or "").suffix.lower()
    if ext not in exts: raise ValueError(f"Format non pris en charge : {ext[:12] or 'inconnu'}. Formats acceptés : {', '.join(e[1:] for e in sorted(exts))}")
    folder.mkdir(parents=True, exist_ok=True); p = folder / f"{store.nid()}{ext}"; n = 0
    with open(p, "wb") as o:
        while b := f.file.read(2**20):
            n += len(b)
            if n > MAX_BYTES: o.close(); p.unlink(); raise ValueError(f"Fichier trop volumineux ({MAX_BYTES // 2**20} Mo maximum).")
            o.write(b)
    return p
safe = lambda t: re.sub(r"[^\w\- ]", "", t or "").strip()[:80]


# ---- comptes
@app.get("/api/session")
def session(req: Request):
    """Ce que l'interface doit savoir avant la connexion."""
    from . import mailer
    if not ONLINE: return {"online": False, "user": {"name": "Moi"}}
    try: u = auth.who(req.cookies.get(auth.COOKIE)); u = {k: u[k] for k in ("name", "email", "created")}
    except auth.Denied: u = None
    return {"online": True, "user": u, "signup": mailer.ready(), "contact": config.CONTACT}
def signed(t):
    r = JSONResponse({"ok": True}); r.set_cookie(auth.COOKIE, t, max_age=auth.DAYS * 86400, path="/", secure=True, httponly=True, samesite="lax"); return r
if ONLINE:
    @app.post("/api/auth/register")
    def register(req: Request, email: str = Body(max_length=254), password: str = Body(max_length=200), name: str = Body("", max_length=60), terms: bool = Body(False)):
        if terms is not True: raise ValueError("Acceptez les conditions d'utilisation pour créer un compte.")
        auth.register(email, password, name, ip(req)); return {"ok": True}
    @app.post("/api/auth/confirm")
    def confirm(req: Request, token: str = Body(max_length=100), password: str = Body(max_length=200)): return signed(auth.confirm(token, password, ip(req), req.headers.get("user-agent", "")))
    @app.post("/api/auth/login")
    def login(req: Request, email: str = Body(max_length=254), password: str = Body(max_length=200)): return signed(auth.login(email, password, ip(req), req.headers.get("user-agent", "")))
    @app.post("/api/auth/logout")
    def logout(req: Request): auth.logout(req.cookies.get(auth.COOKIE, "")); r = JSONResponse({"ok": True}); r.delete_cookie(auth.COOKIE, path="/", secure=True, httponly=True, samesite="lax"); return r
    @app.post("/api/auth/forgot")
    def forgot(req: Request, email: str = Body(max_length=254, embed=True)): auth.forgot(email, ip(req)); return {"ok": True}
    @app.post("/api/auth/reset")
    def reset(req: Request, token: str = Body(max_length=100), password: str = Body(max_length=200)): auth.reset(token, password, ip(req)); return {"ok": True}

    @app.get("/api/account")
    def account(u=Me):
        g = usage(u); g.pop("all_minutes"); return {"name": u["name"], "email": u["email"], "created": u["created"], "usage": g, "quota": {k: v for k, v in QUOTA.items() if k != "global_minutes_day"},
            "sessions": [{"id": s["id"][:16], "seen": s["seen"], "created": s["created"], "agent": s["agent"], "current": s["id"] == u["sid"]} for s in store.all("SELECT * FROM sessions WHERE owner=? AND expires>? ORDER BY seen DESC", u["id"], time.time())]}
    @app.patch("/api/account")
    def acc_name(name: str = Body(embed=True, min_length=1, max_length=60), u=Me): store.run("UPDATE users SET name=? WHERE id=?", name.strip(), u["id"]); return {"ok": True}
    @app.post("/api/account/password")
    def acc_pw(req: Request, old: str = Body(max_length=200), new: str = Body(max_length=200), u=Me): auth.change(u, old, new, ip(req)); return {"ok": True}
    @app.delete("/api/account/sessions/{sid}")
    def acc_out(sid: str, u=Me):
        for s in store.all("SELECT id FROM sessions WHERE owner=?", u["id"]):
            if len(sid) == 16 and s["id"].startswith(sid): store.run("DELETE FROM sessions WHERE id=? AND owner=?", s["id"], u["id"])
        return {"ok": True}
    @app.get("/api/account/export")
    def acc_export(u=Me):
        """Toutes les données du compte (hors fichiers audio, exportables projet par projet)."""
        d = {"compte": {k: u[k] for k in ("name", "email", "created")}, "projets": [{**p, "pistes": [clean_asset(a) for a in store.all("SELECT * FROM assets WHERE project=?", p["id"])]} for p in store.all("SELECT id,name,created FROM projects WHERE owner=?", u["id"])],
             "voix": [clean_voice(v) for v in store.all("SELECT * FROM voices WHERE owner=?", u["id"])], "taches": store.all("SELECT id,project,op,params,status,created,ended FROM jobs WHERE owner=?", u["id"]), "journal": store.all("SELECT at,action,ip FROM events WHERE owner=?", u["id"])}
        return JSONResponse(json.loads(store.js(d)), headers={"Content-Disposition": 'attachment; filename="gbedidi-mes-donnees.json"'})
    @app.post("/api/account/delete")
    def acc_del(req: Request, password: str = Body(max_length=200, embed=True), u=Me):
        auth.recheck(u, password, ip(req))
        for j in store.all("SELECT id FROM jobs WHERE owner=? AND status IN ('attente','en cours')", u["id"]): runner.cancel(j["id"])
        for p in store.all("SELECT id FROM projects WHERE owner=?", u["id"]): wipe(p["id"])
        for v in store.all("SELECT * FROM voices WHERE owner=?", u["id"]): wipe_voice(v)
        store.event("compte_supprime", u["id"], ip(req)); store.run("UPDATE events SET ip=NULL WHERE owner=?", u["id"])
        for t in ("jobs", "sessions", "tokens"): store.run(f"DELETE FROM {t} WHERE owner=?", u["id"])
        store.run("DELETE FROM users WHERE id=?", u["id"]); r = JSONResponse({"ok": True}); r.delete_cookie(auth.COOKIE, path="/", secure=True, httponly=True, samesite="lax"); return r


# ---- système
@app.get("/api/system")
def system():
    from . import seedvc
    eng = {"rvc": config.RVC_G.exists() and config.CONTENTVEC.exists() and config.RMVPE.exists(), "zero_shot": seedvc.available(), "denoise": bool(config.deepfilter()),
           "separation": config.DEMUCS.exists(), "instruments": bool(config.fluidsynth()) and config.SOUNDFONT.exists(), "llm": [] if ONLINE else agent.llm_available()}
    lim = {"max_mb": MAX_BYTES // 2**20, "max_minutes": MAX_SECONDS // 60, "formats": sorted(audio.EXTS)}
    if ONLINE: return {"version": __version__, "hardware": {"gpu": True}, "engines": eng, "warnings": [], "limits": lim}      # rien sur la machine
    h = config.hardware(); w = []
    if h["ram_free_gb"] < 3: w.append(f"Mémoire libre faible ({h['ram_free_gb']} Go) : fermez des applications avant une conversion.")
    if h["disk_data_free_gb"] < 1: w.append(f"Espace disque faible pour les projets ({h['disk_data_free_gb']} Go).")
    if not h["gpu"]: w.append("Pas de GPU compatible CUDA : la conversion prend environ 2 fois la durée du morceau, l'entraînement est lent.")
    return {"version": __version__, "hardware": h, "engines": eng, "warnings": w, "limits": lim}


@app.get("/api/catalog")
def catalog():
    return {"styles": {k: {"label": s["label"], "tracks": s["tracks"]} for k, s in compose.STYLES.items()}, "instruments": list(compose.GM), "choirs": list(harmony.PRESETS), "kinds": voices.KINDS, "channel": mix.CHANNEL, "strip": mix.DEFAULT, "levels": tune.LEVELS,
            "qualities": compose.QUAL}


# ---- projets
@app.get("/api/projects")
def projects(q: str = "", u=Me):
    L = store.all("SELECT p.id, p.name, p.created, count(a.id) n, COALESCE(max(a.created), p.created) used, COALESCE(sum(a.size), 0) size FROM projects p LEFT JOIN assets a ON a.project=p.id WHERE p.owner=? GROUP BY p.id, p.name, p.created ORDER BY used DESC", u["id"])
    L = [p for p in L if q.lower() in p["name"].lower()]; best, busy = {}, {j["project"] for j in store.all("SELECT project FROM jobs WHERE owner=? AND status IN ('attente','en cours')", u["id"])}
    for a in store.all("SELECT a.id, a.project, a.kind FROM assets a JOIN projects p ON p.id=a.project WHERE p.owner=? AND a.kind IN ('source','master','acappella') ORDER BY a.created", u["id"]):
        if a["kind"] != "source" or a["project"] not in best: best[a["project"]] = a                # carte illustrée par le dernier résultat, sinon par l'original
    states = {p["id"]: p["state"].get("intent") or {} for p in store.all("SELECT id, state FROM projects WHERE owner=?", u["id"])}; names = {v["id"]: v["name"] for v in store.voices_of(u["id"])} if any(states.values()) else {}
    for p in L:
        a, s = best.get(p["id"]), states[p["id"]]; p["cover"] = a and a["id"]; p["duration"] = store.asset(a["id"])["meta"].get("duration") if a else None
        p["status"] = "en cours" if p["id"] in busy else "vide" if not a else "brouillon" if a["kind"] == "source" else "finalisé"
        p["made"] = {"voice": names.get(s.get("voice")), "gender": s.get("gender"), "choir": s.get("choir"), "style": compose.STYLES[s["style"]]["label"] if s.get("style") in compose.STYLES else None, "tune": s.get("tune")} if s and a and a["kind"] != "source" else None
    return L
@app.post("/api/projects")
def create(name: str = Body(embed=True, max_length=200), u=Me):
    if ONLINE and usage(u)["projects"] >= QUOTA["projects"]: raise auth.Denied(f"{QUOTA['projects']} projets maximum : supprimez-en un d'abord.", 429)
    return store.new_project(name, u["id"])
@app.get("/api/projects/{pid}")
def project(pid: str, u=Me):
    p = own_project(pid, u); return {"id": p["id"], "name": p["name"], "created": p["created"], "state": {"ui": p["state"].get("ui", {})}, "assets": [clean_asset(a) for a in store.all("SELECT * FROM assets WHERE project=? ORDER BY created", pid)], "jobs": [clean_job(j) for j in store.all("SELECT * FROM jobs WHERE project=? ORDER BY created DESC LIMIT 30", pid)]}
@app.patch("/api/projects/{pid}")
def patch(pid: str, name: str | None = Body(None, max_length=200), state: dict | None = Body(None), u=Me):
    own_project(pid, u)
    if name and name.strip(): store.run("UPDATE projects SET name=? WHERE id=?", name.strip()[:120], pid)
    if state is not None:                                        # l'interface ne range que ses réglages d'affichage ; le reste est tenu par le serveur
        if set(state) != {"ui"} or not isinstance(state["ui"], dict) or len(store.js(state["ui"])) > 60000: raise ValueError("Réglages d'affichage refusés.")
        store.set_state(pid, ui=state["ui"])
    return project(pid, u)
@app.post("/api/projects/{pid}/duplicate")
def duplicate(pid: str, u=Me):
    """Copie complète et indépendante : fichiers, prises et réglages."""
    p = own_project(pid, u); A = store.all("SELECT * FROM assets WHERE project=? ORDER BY created", pid)
    if ONLINE:
        auth.limit("copie " + u["id"], 20, 3600); room(u, sum(a["size"] or 0 for a in A))
        if usage(u)["projects"] >= QUOTA["projects"]: raise auth.Denied(f"{QUOTA['projects']} projets maximum : supprimez-en un d'abord.", 429)
    if shutil.disk_usage(config.DATA).free < sum(a["size"] or 0 for a in A) + 2**28: raise ValueError("Pas assez de place sur le disque pour cette copie.")
    n = store.new_project(p["name"][:110] + " (copie)", u["id"])["id"]; ids = {a["id"]: store.nid() for a in A} | {pid: n}
    swap = lambda o: json.loads(re.sub(r"(?<![0-9a-f])[0-9a-f]{12}(?![0-9a-f])", lambda m: ids.get(m[0], m[0]), store.js(o)))
    try:
        for a in A:
            for f in [a["path"], a["meta"].get("original")]:
                if f: s = storage.ensure(config.DATA / f); d = config.DATA / swap(f); d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(s, d); storage.push(d)
            store.run("INSERT INTO assets(id,project,parent,op,kind,label,params,path,meta,key,created,size) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", ids[a["id"]], n, ids.get(a["parent"], a["parent"]), a["op"], a["kind"], a["label"], store.js(swap(a["params"])), swap(a["path"]), store.js(swap(a["meta"])), a["key"], a["created"], a["size"])
        for j in store.all("SELECT * FROM jobs WHERE project=? AND status='terminée' ORDER BY created", pid):              # l'historique suit ; sans heure de départ, il ne pèse pas sur le quota du jour
            store.run("INSERT INTO jobs(id,project,op,params,status,progress,message,result,created,ended,owner) VALUES(?,?,?,?,?,?,?,?,?,?,?)", store.nid(), n, j["op"], store.js(swap(j["params"])), j["status"], 1, "", store.js(swap(j["result"])), j["created"], j["ended"], u["id"])
        store.set_state(n, **swap(p["state"]))
    except BaseException: wipe(n); raise
    return {"id": n}
def wipe(pid):
    shutil.rmtree(config.PROJECTS / pid, ignore_errors=True); storage.remove(config.PROJECTS / pid, folder=True)
    for t in ("assets", "jobs"): store.run(f"DELETE FROM {t} WHERE project=?" + (" AND ended IS NULL" if ONLINE and t == "jobs" else ""), pid)      # en ligne, l'historique des tâches porte le quota du jour
    store.run("DELETE FROM projects WHERE id=?", pid)
@app.delete("/api/projects/{pid}")
def delete(pid: str, u=Me):
    own_project(pid, u)
    if store.one("SELECT id FROM jobs WHERE project=? AND status IN ('attente','en cours')", pid): raise ValueError("Une tâche est en cours sur ce projet : annulez-la d'abord.")
    wipe(pid); return {"ok": True}


@app.post("/api/projects/{pid}/import")
def imp(pid: str, file: UploadFile = File(), u=Me):
    own_project(pid, u)
    if ONLINE: auth.limit("import " + u["id"], 40, 3600); room(u, file.size or 0)
    raw = keep(file, config.PROJECTS / pid / "original"); p = None
    try:
        with decode:
            info = audio.probe(raw)
            if info.get("seconds", 0) > MAX_SECONDS: raise ValueError(f"Enregistrement trop long : {MAX_SECONDS // 60} minutes maximum.")
            x = audio.load_native(raw)                            # la stéréo d'une musique est conservée
            if len(x) < config.SR // 2: raise ValueError("Enregistrement trop court : une demi-seconde au minimum.")
            p = audio.save(config.PROJECTS / pid / f"{store.nid()}_source.wav", x); m = audio.verify(p); lu = round(dsp.lufs(x), 1); del x      # l'original reste intact à côté
        room(u, raw.stat().st_size + p.stat().st_size)
    except Exception:
        raw.unlink(missing_ok=True); p and p.unlink(missing_ok=True); raise
    storage.push(raw); first = not store.one("SELECT id FROM assets WHERE project=? AND kind='source'", pid)
    a = store.add_asset(pid, "import", "source", Path(file.filename).stem[:80], p, None, {}, {**m, "lufs": lu, "original": raw.relative_to(config.DATA).as_posix(), "file": info})
    store.run("UPDATE assets SET size=size+? WHERE id=?", raw.stat().st_size, a["id"])
    return {"asset": clean_asset(a), "job": enqueue("analyze", {"asset": a["id"]}, u, pid), "first": first}


# ---- pistes
@app.get("/api/assets/{aid}/file")
def file(aid: str, format: str = "wav", download: bool = False, u=Me):
    a = own_asset(aid, u); p = store.path(a)
    if not p.is_file(): raise KeyError("Fichier absent du disque")
    name = safe(a["label"]) or a["kind"]
    if a["kind"] in ("midi", "arrangement"): return FileResponse(p, filename=name + p.suffix)
    if format != "wav":
        if format not in ("mp3", "flac", "ogg", "m4a"): raise ValueError("Format d'export inconnu")
        p = encoded(p, "." + format)
    return FileResponse(p, filename=f"{name}.{format}" if download else None)
def encoded(p, ext):
    q = p.with_suffix(ext)
    if not q.exists():                                            # écrit à part puis renommé : deux demandes simultanées ne se gênent pas
        t = p.with_name(f"{p.stem}.{store.nid()}{ext}")
        try: audio.encode(p, t); t.replace(q)
        finally: t.unlink(missing_ok=True)
    return q


@app.get("/api/assets/{aid}/peaks")
def peaks(aid: str, n: int = 1200, u=Me):
    a = own_asset(aid, u); n = min((300, 1200, 3000), key=lambda k: abs(k - n)); c = config.PROJECTS / a["project"] / (Path(a["path"]).stem + f".pk{n}")
    if not c.exists():
        import soundfile as sf
        k = 0; p = store.path(a)
        with sf.SoundFile(p) as f: k = max(1, int(np.ceil(len(f) / n))); v = [float(np.abs(b).max()) for b in f.blocks(k, dtype="float32")]      # par blocs : mémoire constante
        c.write_text(json.dumps([round(q, 3) for q in v]))
    return json.loads(c.read_text())


@app.get("/api/assets/{aid}/pitch")
def curve(aid: str, u=Me):
    from . import pitch
    a = own_asset(aid, u); p = store.path(a); c = p.with_suffix(".notes")
    if a["kind"] in ("midi", "arrangement"): raise ValueError("Cette piste n'a pas de mélodie chantée.")
    if not c.exists():
        from . import theory
        with decode:
            f = pitch.f0(audio.load(p))[0]; pitch.session.cache_clear(); N = pitch.notes(f); k = theory.tonality([dict(n) for n in N]) if N else None
            c.write_text(store.js({"hop": .01, "f0": [round(float(v), 1) for v in f], "notes": [{k2: round(float(n[k2]), 3) for k2 in ("start", "end", "midi")} for n in N], "key": k and {"name": k["name"], "tuning": float(k["tuning"])}}))
    return json.loads(c.read_text())


@app.get("/api/assets/{aid}/arrangement")
def arrangement(aid: str, u=Me):
    a = own_asset(aid, u)
    if a["kind"] != "arrangement": raise KeyError("Arrangement introuvable")
    return json.loads(store.path(a).read_text("utf8"))
@app.patch("/api/assets/{aid}")
def rename(aid: str, label: str = Body(embed=True, min_length=1, max_length=120), u=Me): own_asset(aid, u); store.run("UPDATE assets SET label=? WHERE id=?", label.strip() or "Sans titre", aid); return clean_asset(own_asset(aid, u))
@app.delete("/api/assets/{aid}")
def del_asset(aid: str, u=Me):
    a = own_asset(aid, u)
    if a["kind"] == "source": raise ValueError("L'enregistrement d'origine n'est jamais supprimé (supprimez le projet).")
    p = config.DATA / a["path"]; store.run("DELETE FROM assets WHERE id=?", aid); storage.remove(p)
    for f in p.parent.glob(p.stem + ".*"): f.unlink(missing_ok=True)
    return {"ok": True}


def temp_zip(): (config.DATA / "tmp").mkdir(parents=True, exist_ok=True); f = tempfile.NamedTemporaryFile(dir=config.DATA / "tmp", suffix=".zip", delete=False); f.close(); return Path(f.name)
@app.get("/api/projects/{pid}/export")
def export(pid: str, ids: str = "", format: str = "wav", u=Me):
    """Archive des pistes choisies (toutes par défaut) avec un manifeste de provenance."""
    p = own_project(pid, u); want = set(ids.split(",")) - {""}; A = [a for a in store.all("SELECT * FROM assets WHERE project=? ORDER BY created", pid) if not want or a["id"] in want]
    if format not in ("wav", "mp3", "flac"): raise ValueError("Format d'export inconnu")
    if ONLINE: auth.limit("export " + u["id"], 20, 3600)
    out = temp_zip()
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for i, a in enumerate(A):
                f = store.path(a)
                if format != "wav" and f.suffix == ".wav": f = encoded(f, "." + format)
                z.write(f, f"{i + 1:02d} {safe(a['label'])}{f.suffix}")
            z.writestr("manifeste.json", store.js([{k: a[k] for k in ("label", "op", "kind", "params", "created")} for a in A]))
    except BaseException: out.unlink(missing_ok=True); raise
    return FileResponse(out, filename=f"{safe(p['name']) or 'projet'}.zip", background=BackgroundTask(out.unlink, missing_ok=True))


# ---- tâches
@app.post("/api/projects/{pid}/run")
def run(pid: str, op: str = Body(max_length=20), params: dict = Body(), u=Me):
    own_project(pid, u); q, A, V = schemas.check(op, params)
    for i in A: own_asset(i, u, pid)
    if q.get("arrangement") and own_asset(q["arrangement"], u, pid)["kind"] != "arrangement": raise ValueError("Cette piste n'est pas un accompagnement.")
    for i in V: own_voice(i, u)
    j = enqueue(op, q, u, pid); it = store.project(pid)["state"].get("intent")
    if op == "edit" and it and it.get("edits"): store.set_state(pid, intent={**it, "edits": []})      # déjà contenues dans la prise retouchée à la main : ne pas les appliquer deux fois
    return j
@app.get("/api/jobs")
def alljobs(u=Me):
    if ONLINE: jobs.reap()
    return store.all("SELECT id,project,op,status,progress,message,error,created,started,ended,result FROM jobs WHERE owner=? ORDER BY created DESC LIMIT 40", u["id"])
@app.get("/api/jobs/{jid}")
def job(jid: str, u=Me): return own_job(jid, u)
@app.post("/api/jobs/{jid}/cancel")
def cancel(jid: str, u=Me): own_job(jid, u); runner.cancel(jid); return own_job(jid, u)


# ---- agent
@app.post("/api/projects/{pid}/agent")
def ask(pid: str, text: str = Body("", max_length=2000), asset: str = Body(max_length=16), llm: str | None = Body(None, max_length=80), execute: bool = Body(True), choices: dict | None = Body(None), u=Me):
    ch = schemas.parse(schemas.Choices, choices) if choices else None
    if not text.strip() and not ch: raise ValueError("Décrivez ce que vous voulez obtenir.")
    own_project(pid, u); own_asset(asset, u, pid)
    if ONLINE or llm not in agent.llm_available(): llm = None
    if ch and ch.get("voice"): own_voice(ch["voice"], u)
    r = agent.interpret(pid, text, asset, llm, u["id"], ch)
    if r["steps"] and execute: r["job"] = enqueue("plan", {"steps": r["steps"], "text": text, "summary": r["summary"], "state": r["state"]}, u, pid); store.set_state(pid, intent=r["state"])
    return r
@app.get("/api/projects/{pid}/intent")
def intent(pid: str, u=Me): return own_project(pid, u)["state"].get("intent") or {}
@app.post("/api/projects/{pid}/restore")
def restore(pid: str, job: str | None = Body(None, max_length=16, embed=True), u=Me):
    """Revient aux réglages d'une version précédente (ou à zéro). Les sons, eux, ne sont jamais effacés."""
    own_project(pid, u); st = None
    if job:
        j = store.one("SELECT * FROM jobs WHERE id=? AND owner=? AND project=?", job, u["id"], pid)
        if not j: raise KeyError("Version introuvable")
        st = j["params"].get("state")
    store.set_state(pid, intent=st); return {"ok": True, "known": bool(st)}


# ---- voix, datasets, entraînement
@app.get("/api/voices")
def vlist(u=Me): return [clean_voice(v) for v in store.all("SELECT * FROM voices WHERE owner IS NULL OR owner=? ORDER BY kind DESC, name", u["id"])]
@app.post("/api/voices")
def vadd(req: Request, kind: str = Form(max_length=20), name: str = Form("", max_length=80), meta: str = Form(max_length=4000), file: UploadFile = File(), index: UploadFile | None = File(None), u=Me):
    if kind != "zero_shot": offline_only()                        # un modèle ou une archive d'inconnu n'est jamais ouvert sur le serveur
    try: m = json.loads(meta); m = {k: m[k] for k in ("owner", "license", "source", "consent", "gender", "language", "notes", "f0_hz") if k in m}
    except (ValueError, TypeError): raise ValueError("Informations sur la voix illisibles.")
    if any(not isinstance(v, (str, bool, int, float, type(None))) or len(str(v)) > 500 for v in m.values()) or m.get("gender") not in (None, "", "femme", "homme"): raise ValueError("Informations sur la voix invalides.")
    if kind != "archive":
        if not name.strip(): raise ValueError("Donnez un nom à cette voix.")
        voices.check_rights(m)
    if ONLINE:
        auth.limit("voix " + u["id"], 10, 86400)
        if usage(u)["voices"] >= QUOTA["voices"]: raise auth.Denied(f"{QUOTA['voices']} voix personnelles maximum : supprimez-en une d'abord.", 429)
    tmp = config.DATA / "tmp"; ps = []
    try:
        ps.append(keep(file, tmp, audio.EXTS if kind == "zero_shot" else {".pth"} if kind == "importe" else {".zip"}))
        if index and index.filename: ps.append(keep(index, tmp, {".npy"}))
        if kind == "zero_shot":
            with decode: v = voices.add_reference(ps[0], name.strip(), m, u["id"])
        elif kind == "importe": v = voices.import_rvc(ps[0], ps[1] if len(ps) > 1 else None, name.strip(), m, u["id"])
        elif kind == "archive": v = voices.reimport(ps[0], u["id"])
        else: raise ValueError("Type de voix inconnu")
        store.event("voix_ajoutee", u["id"], ip(req), voix=v["id"], consentement=True, type=kind); return clean_voice(v)      # preuve datée du consentement déclaré
    except (pickle.UnpicklingError, zipfile.BadZipFile, RuntimeError, KeyError, EOFError, TypeError): raise ValueError("Fichier illisible ou incompatible. Formats acceptés : un enregistrement, un modèle RVC v2 avec hauteur (.pth récent) ou une archive exportée par ce studio.")
    finally:
        for p in ps: p.unlink(missing_ok=True)
@app.post("/api/voices/mix")
def vmix(name: str = Body(max_length=80), weights: dict[str, float] = Body(), u=Me):
    if ONLINE and usage(u)["voices"] >= QUOTA["voices"]: raise auth.Denied(f"{QUOTA['voices']} voix personnelles maximum : supprimez-en une d'abord.", 429)
    return clean_voice(voices.mix_voice(name, weights, u["id"]))
@app.get("/api/voices/{vid}/export")
def vexp(vid: str, u=Me):
    v = own_voice(vid, u, True)
    if v["kind"] == "base": raise ValueError("Un mélange n'a pas de fichier à exporter.")
    out = temp_zip(); return FileResponse(voices.export(vid, out), filename=(safe(v["name"]) or "voix") + ".zip", background=BackgroundTask(out.unlink, missing_ok=True))
@app.get("/api/voices/{vid}/sample")
def vsample(vid: str, u=Me):
    """L'extrait d'origine d'une voix personnelle, pour la réécouter. Réservé à son propriétaire."""
    v = own_voice(vid, u, True)
    if v["kind"] != "zero_shot": raise KeyError("Extrait introuvable")
    return FileResponse(store.vpath(v))
def wipe_voice(v):
    if v["kind"] != "base": shutil.rmtree(config.VOICES / v["id"], ignore_errors=True); storage.remove(config.VOICES / v["id"], folder=True)
    store.run("DELETE FROM voices WHERE id=?", v["id"])
@app.delete("/api/voices/{vid}")
def vdel(vid: str, u=Me):
    if own_voice(vid, u)["owner"] is None: raise ValueError("Les voix du modèle de base ne peuvent pas être supprimées.")
    wipe_voice(own_voice(vid, u, True)); return {"ok": True}
@app.get("/api/voices/{vid}/metrics")
def vmet(vid: str, u=Me): f = store.vpath(own_voice(vid, u, True)).parent / "metrics.jsonl"; return [json.loads(l) for l in open(f, encoding="utf8")] if f.exists() else []
@app.post("/api/voices/{vid}/version")
def vver(vid: str, version: int = Body(embed=True, ge=0), u=Me):
    offline_only(); v = own_voice(vid, u, True); w = store.vpath(v); p = w.parent / f"step_{version}.pth"
    if not p.exists(): raise KeyError("Version introuvable")
    shutil.copy(p, w); v["meta"]["active_version"] = version; return clean_voice(store.add_voice(v["name"], v["kind"], w, v["meta"], vid))


@app.get("/api/datasets")
def dlist():
    if ONLINE: return []
    from . import train; return train.datasets()
@app.post("/api/datasets")
def dadd(name: str = Form(max_length=80), rights: str = Form(max_length=4000), files: list[UploadFile] = File(max_length=200), u=Me):
    offline_only(); r = json.loads(rights); voices.check_rights(r)
    if not name.strip(): raise ValueError("Donnez un nom au dataset.")
    d = config.DATA / "tmp" / store.nid(); ps = [str(keep(f, d)) for f in files]; return enqueue("dataset", {"files": ps, "name": name.strip(), "rights": r}, u)
@app.post("/api/train")
def dtrain(b: schemas.Train, u=Me):
    offline_only(); from . import train
    if b.dataset not in {d["id"] for d in train.datasets()}: raise KeyError("Dataset introuvable")
    if not b.name.strip(): raise ValueError("Donnez un nom à cette voix.")
    if b.resume and own_voice(b.resume, u, True)["kind"] != "personnalise": raise ValueError("Cette voix ne vient pas d'un entraînement.")
    return enqueue("train", b.model_dump(exclude_none=True), u)


app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True))


def main():
    import argparse, threading, webbrowser, uvicorn
    p = argparse.ArgumentParser(); p.add_argument("--port", type=int, default=7870); p.add_argument("--no-browser", action="store_true"); a = p.parse_args()
    if not a.no_browser: threading.Timer(2, lambda: webbrowser.open(f"http://127.0.0.1:{a.port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__": main()
