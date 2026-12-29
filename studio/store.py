"""Persistance SQLite : projets, pistes produites (jamais écrasées), voix, tâches."""
from __future__ import annotations
import hashlib, json, sqlite3, threading, time, uuid
from pathlib import Path
from .config import DATA, DB, PROJECTS, ensure_dirs

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, created REAL, state TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, project TEXT, parent TEXT, op TEXT, kind TEXT, label TEXT, params TEXT,
  path TEXT, meta TEXT, key TEXT, created REAL);
CREATE INDEX IF NOT EXISTS a_proj ON assets(project, created);
CREATE INDEX IF NOT EXISTS a_key ON assets(project, key);
CREATE TABLE IF NOT EXISTS voices(id TEXT PRIMARY KEY, name TEXT, kind TEXT, path TEXT, meta TEXT, created REAL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project TEXT, op TEXT, params TEXT, status TEXT, progress REAL DEFAULT 0,
  message TEXT DEFAULT '', result TEXT, error TEXT, created REAL, started REAL, ended REAL);
"""
_l = threading.local()


def con() -> sqlite3.Connection:
    if getattr(_l, "path", None) != DB:
        ensure_dirs(); _l.c = sqlite3.connect(DB, timeout=30, isolation_level=None); _l.path = DB
        _l.c.row_factory = sqlite3.Row; _l.c.execute("PRAGMA journal_mode=WAL"); _l.c.executescript(SCHEMA)
    return _l.c


def _row(r):
    if r is None: return None
    d = dict(r)
    for k in ("state", "params", "meta", "result"):
        if k in d: d[k] = json.loads(d[k]) if d[k] else ({} if k != "result" else None)
    return d


def nid(): return uuid.uuid4().hex[:12]
def one(q, *a): return _row(con().execute(q, a).fetchone())
def all(q, *a): return [_row(r) for r in con().execute(q, a).fetchall()]
def run(q, *a): con().execute(q, a)
js = lambda o: json.dumps(o, ensure_ascii=False, default=float)


def project(pid):
    p = one("SELECT * FROM projects WHERE id=?", pid)
    if not p: raise KeyError("Projet introuvable")
    return p


def new_project(name):
    i = nid(); run("INSERT INTO projects(id,name,created) VALUES(?,?,?)", i, name.strip()[:120] or "Sans titre", time.time())
    (PROJECTS / i).mkdir(parents=True, exist_ok=True); return project(i)


def set_state(pid, **kw):
    s = project(pid)["state"]; s.update(kw); run("UPDATE projects SET state=? WHERE id=?", js(s), pid)


def asset(aid):
    a = one("SELECT * FROM assets WHERE id=?", aid)
    if not a: raise KeyError("Piste introuvable")
    return a


def path(a) -> Path: return DATA / a["path"]


def cache_key(op, params, parents):
    return hashlib.sha1(js([op, params, parents]).encode()).hexdigest()


def add_asset(pid, op, kind, label, file, parent=None, params=None, meta=None, key=None):
    i = nid(); rel = Path(file).resolve().relative_to(DATA.resolve()).as_posix()
    run("INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?,?,?)", i, pid, parent, op, kind, label, js(params or {}), rel, js(meta or {}), key, time.time())
    return asset(i)


def voice(vid):
    v = one("SELECT * FROM voices WHERE id=?", vid)
    if not v: raise KeyError(f"Voix introuvable : {vid}")
    return v


def add_voice(name, kind, file, meta, vid=None):
    i = vid or nid(); run("INSERT OR REPLACE INTO voices VALUES(?,?,?,?,?,?)", i, name, kind, str(file), js(meta), time.time()); return voice(i)


def add_job(op, params, pid=None):
    i = nid(); run("INSERT INTO jobs(id,project,op,params,status,created) VALUES(?,?,?,?,'attente',?)", i, pid, op, js(params), time.time())
    return one("SELECT * FROM jobs WHERE id=?", i)
