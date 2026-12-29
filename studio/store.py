"""Persistance : comptes, projets, pistes produites (jamais écrasées), voix, tâches. SQLite en local, PostgreSQL en ligne.

Toutes les requêtes sont paramétrées (`?`). `owner` : compte propriétaire ; en local, l'unique compte est « local ».
Une voix sans propriétaire appartient au catalogue commun."""
from __future__ import annotations
import hashlib, json, sqlite3, threading, time, uuid
from pathlib import Path
from . import storage
from .config import DATA, DB, DB_URL, PROJECTS, ensure_dirs

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, created REAL, state TEXT DEFAULT '{}', owner TEXT);
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, project TEXT, parent TEXT, op TEXT, kind TEXT, label TEXT, params TEXT,
  path TEXT, meta TEXT, key TEXT, created REAL, size REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS a_proj ON assets(project, created);
CREATE INDEX IF NOT EXISTS a_key ON assets(project, key);
CREATE TABLE IF NOT EXISTS voices(id TEXT PRIMARY KEY, name TEXT, kind TEXT, path TEXT, meta TEXT, created REAL, owner TEXT);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project TEXT, op TEXT, params TEXT, status TEXT, progress REAL DEFAULT 0,
  message TEXT DEFAULT '', result TEXT, error TEXT, created REAL, started REAL, ended REAL, owner TEXT, call TEXT);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT, password TEXT NOT NULL, verified REAL, created REAL, role TEXT DEFAULT 'membre', disabled REAL);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL, seen REAL, expires REAL, agent TEXT);
CREATE TABLE IF NOT EXISTS tokens(id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT, expires REAL);
CREATE TABLE IF NOT EXISTS hits(key TEXT, at REAL);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, at REAL, owner TEXT, action TEXT, ip TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS h_key ON hits(key, at);
CREATE INDEX IF NOT EXISTS s_owner ON sessions(owner);
"""
LATER = "CREATE INDEX IF NOT EXISTS p_owner ON projects(owner); CREATE INDEX IF NOT EXISTS j_owner ON jobs(owner, created); CREATE INDEX IF NOT EXISTS v_owner ON voices(owner)"
ADDED = {"projects": ["owner TEXT"], "assets": ["size REAL DEFAULT 0"], "voices": ["owner TEXT"], "jobs": ["owner TEXT", "call TEXT"]}      # bases créées avant les comptes
_l, _pool, _lock = threading.local(), None, threading.Lock()


def _pg():
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                from psycopg.rows import dict_row
                from psycopg_pool import ConnectionPool
                p = ConnectionPool(DB_URL, min_size=0, max_size=8, kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": None}, open=True)
                with p.connection() as c:
                    c.execute("SELECT pg_advisory_lock(714001)")                    # deux conteneurs peuvent démarrer ensemble
                    try:
                        for s in (SCHEMA + LATER).replace(" REAL", " DOUBLE PRECISION").split(";"): s.strip() and c.execute(s)
                    finally: c.execute("SELECT pg_advisory_unlock(714001)")
                ensure_dirs(); _pool = p
    return _pool


def con():
    if DB_URL: return _pg()
    if getattr(_l, "path", None) != DB:
        ensure_dirs(); c = _l.c = sqlite3.connect(DB, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row; c.execute("PRAGMA journal_mode=WAL"); c.executescript(SCHEMA)
        with _lock:
            for t, C in ADDED.items():
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({t})")}
                for d in C:
                    if d.split()[0] not in have:
                        c.execute(f"ALTER TABLE {t} ADD COLUMN {d}")
                        if d == "owner TEXT": c.execute(f"UPDATE {t} SET owner='local'" + (" WHERE kind<>'base' OR meta LIKE '%\"mix\"%'" if t == "voices" else ""))
        c.executescript(LATER); _l.path = DB
    return _l.c


def _row(r):
    if r is None: return None
    d = dict(r)
    for k in ("state", "params", "meta", "result"):
        if k in d: d[k] = json.loads(d[k]) if d[k] else ({} if k != "result" else None)
    return d


def _do(q, a, how):
    if DB_URL:
        with _pg().connection() as c:
            r = c.execute(q.replace("?", "%s"), a); return r.fetchone() if how == 1 else r.fetchall() if how == 2 else r.rowcount
    r = con().execute(q, a); return r.fetchone() if how == 1 else r.fetchall() if how == 2 else r.rowcount


def nid(): return uuid.uuid4().hex[:12]
def one(q, *a): return _row(_do(q, a, 1))
def all(q, *a): return [_row(r) for r in _do(q, a, 2)]
def run(q, *a): return _do(q, a, 0)
js = lambda o: json.dumps(o, ensure_ascii=False, default=float)


def project(pid):
    p = one("SELECT * FROM projects WHERE id=?", pid)
    if not p: raise KeyError("Projet introuvable")
    return p


def new_project(name, owner="local"):
    i = nid(); run("INSERT INTO projects(id,name,created,owner) VALUES(?,?,?,?)", i, name.strip()[:120] or "Sans titre", time.time(), owner)
    (PROJECTS / i).mkdir(parents=True, exist_ok=True); return project(i)


def set_state(pid, **kw):
    s = project(pid)["state"]; s.update(kw); run("UPDATE projects SET state=? WHERE id=?", js(s), pid)


def asset(aid):
    a = one("SELECT * FROM assets WHERE id=?", aid)
    if not a: raise KeyError("Piste introuvable")
    return a


def path(a) -> Path: return storage.ensure(DATA / a["path"])


def cache_key(op, params, parents):
    return hashlib.sha1(js([op, params, parents]).encode()).hexdigest()


def add_asset(pid, op, kind, label, file, parent=None, params=None, meta=None, key=None):
    i = nid(); f = Path(file); rel = f.resolve().relative_to(DATA.resolve()).as_posix(); storage.push(f)
    run("INSERT INTO assets(id,project,parent,op,kind,label,params,path,meta,key,created,size) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", i, pid, parent, op, kind, label, js(params or {}), rel, js(meta or {}), key, time.time(), f.stat().st_size)
    return asset(i)


def voice(vid):
    v = one("SELECT * FROM voices WHERE id=?", vid)
    if not v: raise KeyError("Voix introuvable")
    return v


def vpath(v) -> Path:
    """Fichier d'une voix ajoutée. Les chemins sont relatifs aux données (absolus dans les bases plus anciennes)."""
    p = Path(v["path"])
    if p.is_absolute(): return p
    for n in v["meta"].get("files", []): storage.ensure(DATA / p.parent / n)
    return storage.ensure(DATA / p)


def voices_of(owner): return all("SELECT * FROM voices WHERE owner IS NULL OR owner=?", owner)


def add_voice(name, kind, file, meta, vid=None, owner=None):
    """owner=None : catalogue commun pour une voix de base, compte local sinon."""
    i = vid or nid(); f = Path(file); old = one("SELECT owner FROM voices WHERE id=?", i); owner = old["owner"] if old else owner or (None if kind == "base" else "local")
    if f.is_relative_to(DATA):
        meta = {**meta, "files": [p.name for p in f.parent.iterdir() if p.name in (f.name, "model.npy")]}; storage.push(*(f.parent / n for n in meta["files"])); f = f.relative_to(DATA)
    run("INSERT INTO voices(id,name,kind,path,meta,created,owner) VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, kind=excluded.kind, path=excluded.path, meta=excluded.meta", i, name, kind, f.as_posix(), js(meta), time.time(), owner)
    return voice(i)


def add_job(op, params, pid=None, owner="local"):
    i = nid(); run("INSERT INTO jobs(id,project,op,params,status,created,owner) VALUES(?,?,?,?,'attente',?,?)", i, pid, op, js(params), time.time(), owner)
    return one("SELECT * FROM jobs WHERE id=?", i)


def event(action, owner=None, ip=None, **detail):
    """Journal de sécurité. Jamais de mot de passe, de jeton ni d'adresse e-mail."""
    run("INSERT INTO events VALUES(?,?,?,?,?,?)", nid(), time.time(), owner, action, ip, js(detail)); print(js({"securite": action, "compte": owner, **detail}), flush=True)
