"""API locale. N'écoute que sur 127.0.0.1 et refuse les requêtes d'autres origines."""
from __future__ import annotations
import json, pickle, re, shutil, zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse
import numpy as np
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from . import __version__, agent, audio, compose, config, dsp, harmony, jobs, mix, store, tune, voices

runner = jobs.Runner()
MAX = 500 * 2**20


@asynccontextmanager
async def life(app):
    store.con(); voices.seed_catalog(); runner.start(); yield; runner.stop = True
    if runner.job: runner.cancel(runner.job)

app = FastAPI(title="Studio vocal local", version=__version__, lifespan=life)


@app.middleware("http")
async def guard(req: Request, nxt):
    """Bloque les pages web tierces (CSRF / rebinding DNS) : les voix sont des données personnelles."""
    host = urlparse(f"//{req.headers.get('host', '')}").hostname; o = req.headers.get("origin")
    if host not in ("127.0.0.1", "localhost", "testserver") or (o and urlparse(o).hostname not in ("127.0.0.1", "localhost")): return JSONResponse({"detail": "Origine refusée"}, 403)
    r = await nxt(req); r.headers["Cache-Control"] = "no-store" if req.url.path.startswith("/api") else "no-cache"; return r


@app.exception_handler(KeyError)
async def nf(_, e): return JSONResponse({"detail": str(e.args[0])}, 404)
@app.exception_handler(ValueError)
async def bad(_, e): return JSONResponse({"detail": str(e)}, 400)


async def keep(f: UploadFile, folder: Path, exts=audio.EXTS) -> Path:
    ext = Path(f.filename or "").suffix.lower()
    if ext not in exts: raise ValueError(f"Format non pris en charge : {ext or 'inconnu'}. Formats acceptés : {', '.join(sorted(exts))}")
    folder.mkdir(parents=True, exist_ok=True); p = folder / f"{store.nid()}{ext}"; n = 0
    with open(p, "wb") as o:
        while b := await f.read(2**20):
            n += len(b)
            if n > MAX: o.close(); p.unlink(); raise ValueError("Fichier trop volumineux (500 Mo maximum).")
            o.write(b)
    return p


# ---- système
@app.get("/api/system")
def system():
    h = config.hardware(); from . import seedvc
    eng = {"rvc": config.RVC_G.exists() and config.CONTENTVEC.exists() and config.RMVPE.exists(), "zero_shot": seedvc.available(), "denoise": bool(config.deepfilter()),
           "separation": config.DEMUCS.exists(), "instruments": bool(config.fluidsynth()) and config.SOUNDFONT.exists(), "llm": agent.llm_available()}
    w = []
    if h["ram_free_gb"] < 3: w.append(f"Mémoire libre faible ({h['ram_free_gb']} Go) : fermez des applications avant une conversion.")
    if h["disk_data_free_gb"] < 1: w.append(f"Espace disque faible pour les projets ({h['disk_data_free_gb']} Go).")
    if not h["gpu"]: w.append("Pas de GPU compatible CUDA : la conversion prend environ 2 fois la durée du morceau, l'entraînement est lent.")
    return {"version": __version__, "hardware": h, "engines": eng, "warnings": w}


@app.get("/api/catalog")
def catalog():
    return {"styles": {k: {"label": s["label"], "tracks": s["tracks"]} for k, s in compose.STYLES.items()}, "instruments": list(compose.GM), "choirs": list(harmony.PRESETS), "kinds": voices.KINDS, "channel": mix.CHANNEL, "strip": mix.DEFAULT, "levels": tune.LEVELS,
            "qualities": list(compose.QUAL)}


# ---- projets
@app.get("/api/projects")
def projects(): return store.all("SELECT p.*, (SELECT count(*) FROM assets a WHERE a.project=p.id) n FROM projects p ORDER BY created DESC")
@app.post("/api/projects")
def create(name: str = Body(embed=True)): return store.new_project(name)
@app.get("/api/projects/{pid}")
def project(pid: str): return {**store.project(pid), "assets": store.all("SELECT * FROM assets WHERE project=? ORDER BY created", pid), "jobs": store.all("SELECT * FROM jobs WHERE project=? ORDER BY created DESC LIMIT 30", pid)}
@app.patch("/api/projects/{pid}")
def patch(pid: str, b: dict = Body()):
    store.project(pid)
    if b.get("name"): store.run("UPDATE projects SET name=? WHERE id=?", str(b["name"])[:120], pid)
    if isinstance(b.get("state"), dict): store.set_state(pid, **b["state"])
    return store.project(pid)
@app.delete("/api/projects/{pid}")
def delete(pid: str):
    store.project(pid)
    if store.one("SELECT id FROM jobs WHERE project=? AND status IN ('attente','en cours')", pid): raise ValueError("Une tâche est en cours sur ce projet : annulez-la d'abord.")
    shutil.rmtree(config.PROJECTS / pid, ignore_errors=True)
    for t in ("assets", "jobs"): store.run(f"DELETE FROM {t} WHERE project=?", pid)
    store.run("DELETE FROM projects WHERE id=?", pid); return {"ok": True}


@app.post("/api/projects/{pid}/import")
async def imp(pid: str, file: UploadFile = File()):
    store.project(pid); raw = await keep(file, config.PROJECTS / pid / "original")
    try: x = audio.load(raw)
    except ValueError: raw.unlink(); raise
    p = audio.save(config.PROJECTS / pid / f"{store.nid()}_source.wav", x); m = audio.verify(p)          # l'original reste intact à côté
    from .analysis import probe
    a = store.add_asset(pid, "import", "source", Path(file.filename).stem[:80], p, None, {}, {**m, "lufs": round(dsp.lufs(x), 1), "original": raw.relative_to(config.DATA).as_posix(), "file": probe(raw)})
    return {"asset": a, "job": store.add_job("analyze", {"asset": a["id"]}, pid)}


# ---- pistes
@app.get("/api/assets/{aid}/file")
def file(aid: str, format: str = "wav", download: bool = False):
    a = store.asset(aid); p = store.path(a)
    if not p.is_file(): raise KeyError("Fichier absent du disque")
    name = re.sub(r"[^\w\- ]", "", a["label"]).strip() or a["kind"]
    if a["kind"] in ("midi", "arrangement"): return FileResponse(p, filename=name + p.suffix)
    if format != "wav":
        if format not in ("mp3", "flac", "ogg", "m4a"): raise ValueError("Format d'export inconnu")
        q = p.with_suffix("." + format)
        if not q.exists(): audio.encode(p, q)
        p = q
    return FileResponse(p, filename=f"{name}.{format}" if download else None)


@app.get("/api/assets/{aid}/peaks")
def peaks(aid: str, n: int = 1200):
    a = store.asset(aid); p = store.path(a); n = max(50, min(n, 6000)); c = p.with_suffix(f".pk{n}")
    if not c.exists():
        import soundfile as sf
        x, _ = sf.read(p, dtype="float32", always_2d=True); x = np.abs(x).max(1); k = max(1, int(np.ceil(len(x) / n))); x = np.pad(x, (0, -len(x) % k)).reshape(-1, k).max(1); c.write_text(json.dumps([round(float(v), 3) for v in x]))
    return json.loads(c.read_text())


@app.get("/api/assets/{aid}/pitch")
def curve(aid: str):
    from . import pitch
    a = store.asset(aid); c = store.path(a).with_suffix(".f0")
    if not c.exists(): c.write_text(json.dumps([round(float(v), 1) for v in pitch.f0(audio.load(store.path(a)))[0]])); pitch.session.cache_clear()
    return {"hop": .01, "f0": json.loads(c.read_text())}


@app.get("/api/assets/{aid}/arrangement")
def arrangement(aid: str): return json.loads(store.path(store.asset(aid)).read_text("utf8"))
@app.patch("/api/assets/{aid}")
def rename(aid: str, label: str = Body(embed=True)): store.asset(aid); store.run("UPDATE assets SET label=? WHERE id=?", label[:120], aid); return store.asset(aid)
@app.delete("/api/assets/{aid}")
def del_asset(aid: str):
    a = store.asset(aid)
    if a["kind"] == "source": raise ValueError("L'enregistrement d'origine n'est jamais supprimé (supprimez le projet).")
    p = store.path(a); store.run("DELETE FROM assets WHERE id=?", aid)
    for f in p.parent.glob(p.stem + ".*"): f.unlink()
    return {"ok": True}


@app.get("/api/projects/{pid}/export")
def export(pid: str, ids: str = "", format: str = "wav"):
    """Archive des pistes choisies (toutes par défaut) avec un manifeste de provenance."""
    p = store.project(pid); want = set(ids.split(",")) - {""}; A = [a for a in store.all("SELECT * FROM assets WHERE project=? ORDER BY created", pid) if not want or a["id"] in want]
    if format not in ("wav", "mp3", "flac"): raise ValueError("Format d'export inconnu")
    out = config.PROJECTS / pid / "export.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for i, a in enumerate(A):
            f = store.path(a)
            if format != "wav" and f.suffix == ".wav":
                q = f.with_suffix("." + format); q.exists() or audio.encode(f, q); f = q
            z.write(f, f"{i + 1:02d} {re.sub(r'[^\w\- ]', '', a['label'])}{f.suffix}")
        z.writestr("manifeste.json", store.js([{k: a[k] for k in ("label", "op", "kind", "params", "created")} for a in A]))
    return FileResponse(out, filename=f"{re.sub(r'[^\w\- ]', '', p['name'])}.zip")


# ---- tâches
RUN = {"analyze", "separate", "clean", "tune", "convert", "choir", "accompany", "mix", "versions"}
@app.post("/api/projects/{pid}/run")
def run(pid: str, op: str = Body(), params: dict = Body()):
    store.project(pid)
    if op not in RUN: raise ValueError(f"Opération inconnue : {op}")
    for i in ([params["asset"]] if "asset" in params else [t["asset"] for t in params.get("tracks", [])]) or [""]:
        if store.asset(i)["project"] != pid: raise ValueError("Cette piste appartient à un autre projet.")
    for c in params.get("chords") or []: c and compose.parse_chord(c)              # refus immédiat plutôt qu'après 2 min
    if op in ("convert", "versions"): store.voice(params.get("voice", ""))
    return store.add_job(op, params, pid)
@app.get("/api/jobs")
def alljobs(): return store.all("SELECT id,project,op,status,progress,message,error,created,started,ended,result FROM jobs ORDER BY created DESC LIMIT 40")
@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = store.one("SELECT * FROM jobs WHERE id=?", jid)
    if not j: raise KeyError("Tâche introuvable")
    return j
@app.post("/api/jobs/{jid}/cancel")
def cancel(jid: str): runner.cancel(jid); return job(jid)


# ---- agent
@app.post("/api/projects/{pid}/agent")
def ask(pid: str, text: str = Body(), asset: str = Body(), llm: str | None = Body(None), execute: bool = Body(True)):
    if not text.strip(): raise ValueError("Décrivez ce que vous voulez obtenir.")
    if store.asset(asset)["project"] != pid: raise ValueError("Cette piste appartient à un autre projet.")
    r = agent.interpret(pid, text[:2000], asset, llm)
    if r["steps"] and execute: store.set_state(pid, intent=r["state"]); r["job"] = store.add_job("plan", {"steps": r["steps"], "text": text[:2000], "summary": r["summary"]}, pid)
    return r


# ---- voix, datasets, entraînement
@app.get("/api/voices")
def vlist(): return store.all("SELECT id,name,kind,meta,created FROM voices ORDER BY kind DESC, name")
@app.post("/api/voices")
async def vadd(kind: str = Form(), name: str = Form(""), meta: str = Form(), file: UploadFile = File(), index: UploadFile | None = File(None)):
    m = json.loads(meta); m = {k: m[k] for k in ("owner", "license", "source", "consent", "gender", "language", "notes", "f0_hz") if k in m}; tmp = config.DATA / "tmp"; ps = []
    try:
        ps.append(await keep(file, tmp, audio.EXTS if kind == "zero_shot" else {".pth"} if kind == "importe" else {".zip"}))
        if index and index.filename: ps.append(await keep(index, tmp, {".npy"}))
        if not name.strip() and kind != "archive": raise ValueError("Donnez un nom à cette voix.")
        if kind == "zero_shot": return voices.add_reference(ps[0], name.strip(), m)
        if kind == "importe": return voices.import_rvc(ps[0], ps[1] if len(ps) > 1 else None, name.strip(), m)
        if kind == "archive": return voices.reimport(ps[0])
        raise ValueError("Type de voix inconnu")
    except (pickle.UnpicklingError, zipfile.BadZipFile, RuntimeError, KeyError, EOFError, TypeError): raise ValueError("Modèle illisible ou incompatible. Formats acceptés : RVC v2 avec hauteur (.pth récent) ou archive exportée par ce studio.")
    finally:
        for p in ps: p.unlink(missing_ok=True)
@app.post("/api/voices/mix")
def vmix(name: str = Body(), weights: dict = Body()): return voices.mix_voice(name, weights)
@app.get("/api/voices/{vid}/export")
def vexp(vid: str): v = store.voice(vid); return FileResponse(voices.export(vid, config.VOICES / vid / "export.zip"), filename=re.sub(r"[^\w\- ]", "", v["name"]) + ".zip")
@app.delete("/api/voices/{vid}")
def vdel(vid: str):
    v = store.voice(vid)
    if v["kind"] != "base": shutil.rmtree(config.VOICES / vid, ignore_errors=True)
    elif not v["meta"].get("mix"): raise ValueError("Les voix du modèle de base ne peuvent pas être supprimées.")
    store.run("DELETE FROM voices WHERE id=?", vid); return {"ok": True}
@app.get("/api/voices/{vid}/metrics")
def vmet(vid: str): f = Path(store.voice(vid)["path"]).parent / "metrics.jsonl"; return [json.loads(l) for l in open(f, encoding="utf8")] if f.exists() else []
@app.post("/api/voices/{vid}/version")
def vver(vid: str, version: int = Body(embed=True)):
    v = store.voice(vid); p = Path(v["path"]).parent / f"step_{version}.pth"
    if not p.exists(): raise KeyError("Version introuvable")
    shutil.copy(p, v["path"]); v["meta"]["active_version"] = version; return store.add_voice(v["name"], v["kind"], v["path"], v["meta"], vid)


@app.get("/api/datasets")
def dlist(): from . import train; return train.datasets()
@app.post("/api/datasets")
async def dadd(name: str = Form(), rights: str = Form(), files: list[UploadFile] = File()):
    r = json.loads(rights); voices.check_rights(r)
    if not name.strip(): raise ValueError("Donnez un nom au dataset.")
    d = config.DATA / "tmp" / store.nid(); ps = [str(await keep(f, d)) for f in files]; return store.add_job("dataset", {"files": ps, "name": name.strip(), "rights": r})
@app.post("/api/train")
def dtrain(b: dict = Body()):
    from . import train
    if b.get("dataset") not in {d["id"] for d in train.datasets()}: raise KeyError("Dataset introuvable")
    if b.get("mode", "rapide") not in ("rapide", "complet") or not str(b.get("name", "")).strip(): raise ValueError("Nom ou mode d'entraînement invalide.")
    return store.add_job("train", {**{k: b[k] for k in ("dataset", "name", "mode", "lr", "resume") if b.get(k)}, "steps": max(10, min(20000, int(b.get("steps", 300)))), "batch": max(1, min(16, int(b.get("batch", 2)))), "save_every": max(10, int(b.get("save_every", 100)))})


app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True))


def main():
    import argparse, threading, webbrowser, uvicorn
    p = argparse.ArgumentParser(); p.add_argument("--port", type=int, default=7870); p.add_argument("--no-browser", action="store_true"); a = p.parse_args()
    if not a.no_browser: threading.Timer(2, lambda: webbrowser.open(f"http://127.0.0.1:{a.port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__": main()
