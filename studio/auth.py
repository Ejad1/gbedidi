"""Comptes, sessions et limitation de débit. Sessions opaques côté serveur : révocables à tout instant.

Seules les empreintes des jetons sont stockées : une fuite de la base ne permet pas de se connecter."""
from __future__ import annotations
import base64, hashlib, hmac, re, secrets, threading, time
from . import mailer, store
from .config import PUBLIC_URL

DAYS, IDLE = 30, 14                       # durée maximale, puis d'inactivité, d'une session (jours)
N, R, P = 2 ** 16, 8, 2                   # scrypt, réglage recommandé par l'OWASP (64 Mo par calcul)
COOKIE = "__Host-gbedidi"
_mem = threading.BoundedSemaphore(3)      # borne la mémoire prise par des connexions simultanées
MAIL = re.compile(r"[^@\s,;<>\"'\\]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,250})\.[A-Za-z]{2,24}")
COMMON = {"motdepasse", "password", "azertyuiop", "qwertyuiop", "1234567890", "0123456789", "iloveyou", "gbedidi"}


class Denied(Exception):
    def __init__(s, msg, code=401): super().__init__(msg); s.code = code


def _kdf(pw, salt):
    with _mem: return hashlib.scrypt(pw.encode(), salt=salt, n=N, r=R, p=P, maxmem=2 ** 28, dklen=32)
def hash_pw(pw): s = secrets.token_bytes(16); return "scrypt$" + base64.b64encode(s).decode() + "$" + base64.b64encode(_kdf(pw, s)).decode()
def check_pw(pw, h): _, s, k = h.split("$"); return hmac.compare_digest(_kdf(pw, base64.b64decode(s)), base64.b64decode(k))
DUMMY = "scrypt$" + base64.b64encode(b"0" * 16).decode() + "$" + base64.b64encode(b"0" * 32).decode()
sha = lambda t: hashlib.sha256(str(t).encode()).hexdigest()


def limit(key, n, window):
    """Au plus n essais par fenêtre (s), partagé entre tous les serveurs."""
    now = time.time(); k = sha(key); store.run("DELETE FROM hits WHERE at<?", now - 86400) if secrets.randbelow(50) == 0 else None
    store.run("INSERT INTO hits VALUES(?,?)", k, now)
    if store.one("SELECT count(*) n FROM hits WHERE key=? AND at>?", k, now - window)["n"] > n: raise Denied("Trop de tentatives. Patientez quelques minutes.", 429)


def clean_mail(m):
    m = str(m or "").strip().lower()
    if len(m) > 254 or not MAIL.fullmatch(m) or ".." in m: raise ValueError("Adresse e-mail invalide.")
    return m
def clean_pw(pw, mail=""):
    pw = str(pw or "")
    if not 10 <= len(pw) <= 200: raise ValueError("Le mot de passe doit contenir entre 10 et 200 caractères.")
    if pw.lower() in COMMON or len(set(pw)) < 5 or (mail and mail.split("@")[0] in pw.lower() and len(pw) < 16): raise ValueError("Ce mot de passe est trop facile à deviner.")
    return pw


def _token(uid, kind, hours):
    t = secrets.token_urlsafe(32); store.run("DELETE FROM tokens WHERE owner=? AND kind=?", uid, kind); store.run("INSERT INTO tokens VALUES(?,?,?,?)", sha(t), uid, kind, time.time() + hours * 3600); return t
def _use(t, kind):
    r = store.one("SELECT * FROM tokens WHERE id=? AND kind=?", sha(t), kind)
    if not r or r["expires"] < time.time() or store.run("DELETE FROM tokens WHERE id=?", r["id"]) != 1: raise Denied("Ce lien est expiré ou a déjà servi. Demandez-en un nouveau.", 400)
    return r["owner"]


def register(mail, pw, name, ip):
    limit("inscription " + ip, 5, 3600); mail = clean_mail(mail); h = hash_pw(clean_pw(pw, mail)); limit("courriel " + mail, 4, 3600)
    if not mailer.ready(): raise Denied("Les inscriptions sont fermées pour le moment.", 503)
    i = store.nid(); n = store.run("INSERT INTO users(id,email,name,password,created) VALUES(?,?,?,?,?) ON CONFLICT(email) DO NOTHING", i, mail, str(name or "").strip()[:60] or mail.split("@")[0], h, time.time())
    if n == 1: store.event("inscription", i, ip); u = store.one("SELECT * FROM users WHERE id=?", i)
    else: u = store.one("SELECT * FROM users WHERE email=?", mail)
    if not u["verified"]:
        # adresse non confirmée : seul le dernier mot de passe choisi compte, personne ne peut « réserver » l'adresse d'un autre
        if n != 1: store.run("UPDATE users SET password=? WHERE id=? AND verified IS NULL", h, u["id"])
        mailer.send(mail, "confirmez votre adresse", f"Pour activer votre compte, ouvrez ce lien dans les 24 heures :\n{PUBLIC_URL}/#confirmer={_token(u['id'], 'confirmer', 24)}\n\nSi vous n'avez rien demandé, ignorez ce message.")
    else: mailer.send(mail, "vous avez déjà un compte", f"Quelqu'un a voulu créer un compte avec votre adresse. Vous en avez déjà un : {PUBLIC_URL}\n\nSi ce n'était pas vous, rien n'a changé.")


def confirm(t, pw, ip, agent=""):
    """Le mot de passe est redemandé : sans cela, un tiers pourrait inscrire votre adresse avec SON mot de passe et attendre votre clic."""
    limit("confirmer " + ip, 20, 900); r = store.one("SELECT u.* FROM tokens t JOIN users u ON u.id=t.owner WHERE t.id=? AND t.kind='confirmer' AND t.expires>?", sha(t), time.time())
    if not r: raise Denied("Ce lien est expiré ou a déjà servi. Demandez-en un nouveau.", 400)
    if not check_pw(str(pw or "")[:200], r["password"]): raise Denied("Mot de passe incorrect pour ce compte. Utilisez « Mot de passe oublié » si besoin.", 403)
    _use(t, "confirmer"); store.run("UPDATE users SET verified=? WHERE id=?", time.time(), r["id"]); store.event("adresse_confirmee", r["id"], ip); return session(r["id"], agent)


def login(mail, pw, ip, agent=""):
    mail = str(mail or "").strip().lower()[:254]; limit("connexion ip " + ip, 30, 900); limit("connexion " + mail + ip, 8, 900); limit("connexion compte " + mail, 100, 3600)
    u = store.one("SELECT * FROM users WHERE email=?", mail); ok = check_pw(str(pw or "")[:200], u["password"] if u else DUMMY)      # même durée si le compte n'existe pas
    if not u or not ok: store.event("connexion_refusee", u["id"] if u else None, ip); raise Denied("Adresse ou mot de passe incorrect.")
    if u["disabled"]: raise Denied("Ce compte est suspendu.", 403)
    if not u["verified"]: raise Denied("Confirmez d'abord votre adresse : le lien est dans votre boîte e-mail (regardez aussi les indésirables).", 403)
    store.event("connexion", u["id"], ip); return session(u["id"], agent)


def session(uid, agent=""):
    now = time.time(); store.run("DELETE FROM sessions WHERE expires<?", now); store.run("DELETE FROM tokens WHERE expires<?", now); store.run("DELETE FROM events WHERE at<?", now - 180 * 86400)      # journal gardé 6 mois
    t = secrets.token_urlsafe(32); store.run("INSERT INTO sessions VALUES(?,?,?,?,?,?)", sha(t), uid, now, now, now + DAYS * 86400, str(agent)[:160]); return t


def who(t):
    if not t: raise Denied("Connectez-vous pour continuer.")
    now = time.time(); s = store.one("SELECT s.id sid, s.seen, u.id, u.email, u.name, u.role, u.created FROM sessions s JOIN users u ON u.id=s.owner WHERE s.id=? AND s.expires>? AND s.seen>? AND u.disabled IS NULL AND u.verified IS NOT NULL", sha(t), now, now - IDLE * 86400)
    if not s: raise Denied("Votre session a expiré. Reconnectez-vous.")
    if now - s["seen"] > 600: store.run("UPDATE sessions SET seen=? WHERE id=?", now, s["sid"])
    return s


def logout(t): store.run("DELETE FROM sessions WHERE id=?", sha(t))


def forgot(mail, ip):
    limit("oubli " + ip, 6, 3600); mail = clean_mail(mail); limit("courriel " + mail, 4, 3600); u = store.one("SELECT * FROM users WHERE email=? AND disabled IS NULL", mail)
    if u: store.event("mot_de_passe_oublie", u["id"], ip); mailer.send(mail, "nouveau mot de passe", f"Pour choisir un nouveau mot de passe, ouvrez ce lien dans l'heure :\n{PUBLIC_URL}/#motdepasse={_token(u['id'], 'motdepasse', 1)}\n\nSi vous n'avez rien demandé, ignorez ce message.")


def reset(t, pw, ip):
    limit("reinit " + ip, 10, 3600); clean_pw(pw); uid = _use(t, "motdepasse"); store.run("UPDATE users SET password=?, verified=COALESCE(verified, ?) WHERE id=?", hash_pw(pw), time.time(), uid)
    store.run("DELETE FROM sessions WHERE owner=?", uid); store.event("mot_de_passe_reinitialise", uid, ip)


def recheck(u, pw, ip):
    limit("verif " + u["id"], 8, 900)
    if not check_pw(str(pw or "")[:200], store.one("SELECT password FROM users WHERE id=?", u["id"])["password"]): store.event("mot_de_passe_refuse", u["id"], ip); raise Denied("Mot de passe actuel incorrect.", 403)


def change(u, old, new, ip):
    recheck(u, old, ip); store.run("UPDATE users SET password=? WHERE id=?", hash_pw(clean_pw(new, u["email"])), u["id"]); store.run("DELETE FROM sessions WHERE owner=? AND id<>?", u["id"], u["sid"])
    store.event("mot_de_passe_change", u["id"], ip); mailer.send(u["email"], "mot de passe modifié", f"Le mot de passe de votre compte vient d'être modifié et vos autres appareils ont été déconnectés.\n\nSi ce n'était pas vous, choisissez-en un nouveau : {PUBLIC_URL}/#oubli")
