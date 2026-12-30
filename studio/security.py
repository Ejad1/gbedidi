"""Bouclier placé devant toute l'application : hôte, origine, taille des corps, session, débit, en-têtes.

Refus par défaut : une route /api ajoutée demain est protégée sans qu'on y pense."""
from __future__ import annotations
import os, threading, time
from urllib.parse import urlparse
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from . import auth, mailer
from .config import DB_URL, MAX_BYTES, ONLINE, PUBLIC_URL

PUBLIC = {("GET", "/api/session"), *(("POST", "/api/auth/" + k) for k in ("register", "confirm", "login", "logout", "forgot", "reset"))}
LOCALS = {"127.0.0.1", "localhost"}
SITE = urlparse(PUBLIC_URL)
CSP = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; media-src 'self' blob:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
HEAD = {"content-security-policy": CSP, "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "x-frame-options": "DENY", "cross-origin-opener-policy": "same-origin", "cross-origin-resource-policy": "same-origin",
        "permissions-policy": "camera=(), geolocation=(), microphone=(self), payment=()"}
if ONLINE: HEAD["strict-transport-security"] = "max-age=31536000"
_seen, _lk = {}, threading.Lock()


def startup():
    """En ligne, une configuration incomplète empêche le démarrage plutôt que d'ouvrir une faille."""
    if not ONLINE: return
    if os.environ.get("STUDIO_DEV") == "1" and SITE.hostname in {*LOCALS, "testserver"}: return             # essais sur cette machine seulement
    miss = [n for n, ok in (("DATABASE_URL (postgresql://…)", DB_URL.startswith(("postgresql://", "postgres://"))), ("STUDIO_URL (https://…)", SITE.scheme == "https" and SITE.hostname not in LOCALS),
                            ("STUDIO_CONTACT", bool(os.environ.get("STUDIO_CONTACT"))), ("SMTP_HOST et MAIL_FROM", mailer.ready() and os.environ.get("STUDIO_MAIL") != "console")) if not ok]
    if miss: raise SystemExit("Mise en ligne refusée, réglages manquants : " + ", ".join(miss))


def burst(ip, n=600, window=60):
    """Première barrière, en mémoire : au plus n requêtes par minute et par adresse et par serveur."""
    t = int(time.time() // window)
    with _lk:
        if len(_seen) > 20000: _seen.clear()
        a, c = _seen.get(ip, (t, 0)); c = c + 1 if a == t else 1; _seen[ip] = (t, c); return c <= n


class TooBig(Exception): pass


class Shield:
    def __init__(s, app): s.app = app

    async def __call__(s, scope, receive, send):
        if scope["type"] == "websocket": return await send({"type": "websocket.close", "code": 1008})
        if scope["type"] != "http": return await s.app(scope, receive, send)
        h = {}
        for k, v in scope["headers"]: h.setdefault(k.decode("latin1").lower(), v.decode("latin1"))
        path, verb, api, started = scope["path"], scope["method"], scope["path"].startswith("/api"), False

        async def out(m):
            nonlocal started
            if m["type"] == "http.response.start":
                started = True; have = {k.lower() for k, _ in m["headers"]}; H = {**HEAD, "cache-control": "no-store" if api else "no-cache"}
                m = {**m, "headers": [*m["headers"], *((k.encode(), v.encode()) for k, v in H.items() if k.encode() not in have)]}
            await send(m)
        async def refuse(msg, code): await JSONResponse({"detail": msg}, code)(scope, receive, out)

        host = urlparse("//" + h.get("host", "")).hostname; o = h.get("origin"); write = verb not in ("GET", "HEAD", "OPTIONS")
        if ONLINE:
            if host != SITE.hostname: return await refuse("Hôte refusé", 421)
            if (o and o != f"{SITE.scheme}://{SITE.netloc}") or (write and not o) or h.get("sec-fetch-site", "same-origin") not in ("same-origin", "none") and api: return await refuse("Origine refusée", 403)
            if not burst((scope.get("client") or ("?",))[0]): return await refuse("Trop de requêtes. Patientez une minute.", 429)
        elif host not in {*LOCALS, "testserver"} or (o and urlparse(o).hostname not in LOCALS) or h.get("sec-fetch-site", "none") == "cross-site": return await refuse("Origine refusée", 403)

        big = verb == "POST" and (path in ("/api/voices", "/api/datasets") or path.startswith("/api/projects/") and path.endswith("/import")); cap = MAX_BYTES + 2**20 if big and ONLINE else MAX_BYTES * 20 if big else 2**20
        if api and ONLINE and (verb, path) not in PUBLIC:                       # AVANT de lire le corps : un inconnu ne peut rien nous faire stocker
            try: scope["studio.user"] = await run_in_threadpool(auth.who, cookie(h.get("cookie", "")))
            except auth.Denied as e: return await refuse(str(e), e.code)
        n = h.get("content-length", "")
        if n and (not n.isdigit() or int(n) > cap): return await refuse(f"Envoi trop volumineux ({cap // 2**20} Mo maximum).", 413)
        got = 0
        async def read():
            nonlocal got
            m = await receive(); got += len(m.get("body", b""))
            if got > cap: raise TooBig
            return m
        try: await s.app(scope, read, out)
        except TooBig:
            if not started: await refuse("Envoi trop volumineux.", 413)


def cookie(raw):
    for p in raw.split(";"):
        k, _, v = p.strip().partition("=")
        if k == auth.COOKIE: return v
