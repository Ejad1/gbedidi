"""Chaque test joue une attaque réelle contre l'API et vérifie qu'elle échoue."""
import io, json, re, subprocess, time, zipfile
import pytest
from conftest import O, PW, client, link
from studio import auth, config, mailer, security, store
from studio.api import app


# ---------------------------------------------------------------- A01 : contrôle d'accès
def routes():
    for r in app.routes:
        for m in getattr(r, "methods", None) or []:
            if r.path.startswith("/api") and m not in ("HEAD", "OPTIONS"): yield m, r.path
def test_toute_route_exige_un_compte():
    c = client(); n = 0
    for m, p in routes():
        if (m, p) in security.PUBLIC: continue
        r = c.request(m, re.sub(r"\{\w+\}", "abc", p), json={}); assert r.status_code == 401, (m, p, r.status_code); n += 1
    assert n > 30


def test_copie_et_versions_restent_chez_leur_proprietaire(ada, eve):
    P = f"/api/projects/{ada.pid}"; avant = ada.get("/api/account").json()["usage"]["minutes"]; n = ada.post(P + "/duplicate"); assert n.status_code == 200, n.text; Q = f"/api/projects/{n.json()['id']}"
    assert eve.get(Q).status_code == 404 and ada.get(Q).status_code == 200 and ada.get("/api/account").json()["usage"]["minutes"] == avant            # la copie ne consomme pas de calcul
    M = eve.post("/api/projects", json={"name": "E"}).json()["id"]; assert eve.post(f"/api/projects/{M}/restore", json={"job": ada.jid}).status_code == 404            # restaurer la version d'une autre personne dans son projet
    assert ada.delete(Q).status_code == 200 and ada.get(P).status_code == 200


def test_les_donnees_d_un_autre_sont_introuvables(ada, eve, wav):
    P, A, J, V = f"/api/projects/{ada.pid}", f"/api/assets/{ada.aid}", f"/api/jobs/{ada.jid}", f"/api/voices/{ada.vid}"
    T = [("GET", P), ("PATCH", P), ("DELETE", P), ("GET", P + "/export"), ("GET", A + "/file"), ("GET", A + "/peaks"), ("GET", A + "/pitch"), ("GET", A + "/arrangement"), ("DELETE", A), ("GET", J), ("POST", J + "/cancel"), ("DELETE", V), ("GET", V + "/export"), ("GET", V + "/metrics"), ("GET", V + "/sample"), ("GET", P + "/intent"), ("POST", P + "/duplicate"), ("POST", P + "/restore")]
    for m, u in T: r = eve.request(m, u, json={} if m == "PATCH" else None); assert r.status_code == 404, (m, u, r.status_code, r.text[:100])
    assert eve.patch(A, json={"label": "volé"}).status_code == 404 and eve.post(P + "/import", files={"file": ("a.wav", wav)}).status_code == 404
    assert eve.post(P + "/run", json={"op": "clean", "params": {"asset": ada.aid}}).status_code == 404 and eve.post(P + "/agent", json={"text": "nettoie", "asset": ada.aid}).status_code == 404
    assert all(x["id"] != ada.pid for x in eve.get("/api/projects").json()) and all(x["id"] != ada.jid for x in eve.get("/api/jobs").json()) and all(x["id"] != ada.vid for x in eve.get("/api/voices").json())
    assert ada.get(P).status_code == 200 and ada.get(A + "/file").status_code == 200            # et rien n'a été abîmé


def test_reference_cachee_vers_la_piste_d_un_autre(ada, eve, wav):
    """Attaque par paramètre : le projet est à moi, mais une piste citée dans la demande ne l'est pas."""
    r = eve.post(f"/api/projects/{eve.pid}/import", files={"file": ("e.wav", wav)}); a = r.json()["asset"]["id"]; run = lambda op, **p: eve.post(f"/api/projects/{eve.pid}/run", json={"op": op, "params": p}).status_code
    assert run("clean", asset=ada.aid) == 404 and run("mix", tracks=[{"asset": a}, {"asset": ada.aid}]) == 404 and run("choir", asset=a, arrangement=ada.aid) == 404
    assert run("choir", asset=a, voices=[ada.vid]) == 404 and run("convert", asset=a, voice=ada.vid) == 404 and run("versions", asset=a, voice=ada.vid) == 404
    assert run("edit", asset=a, steps=[{"do": "superposer", "asset": ada.aid}]) == 404 and run("edit", asset=a, steps=[{"do": "ajouter", "asset": ada.aid}]) == 404
    assert run("plan", steps=[]) == 400 and run("train", dataset="x") == 400 and run("mix", asset=a, tracks=[{"asset": ada.aid}]) == 400


def test_etat_du_projet_non_falsifiable(ada):
    P = f"/api/projects/{ada.pid}"
    for s in ({"intent": {"voice": "x"}}, {"ui": {}, "env": {"a": "b"}}, {"ui": "x"}, {"ui": {"x": "y" * 70000}}): assert ada.patch(P, json={"state": s}).status_code == 400
    assert ada.patch(P, json={"state": {"ui": {"lead": "x"}}, "owner": "autre"}).status_code == 200 and store.project(ada.pid)["owner"] != "autre"


def test_requete_depuis_un_autre_site(ada):
    P = f"/api/projects/{ada.pid}"
    for h in ({"Origin": "https://pirate.example"}, {"Origin": "null"}, {"Origin": "https://testserver.pirate.example"}, {"Origin": "http://testserver"}): assert ada.delete(P, headers=h).status_code == 403
    assert ada.get(P, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403 and ada.get(P, headers={"Host": "pirate.example"}).status_code == 421
    c = client(); del c.headers["Origin"]; assert c.post("/api/auth/login", json={"email": "a@b.co", "password": "x"}).status_code == 403


def test_sortie_du_dossier(ada):
    for p in ("/../studio/config.py", "/%2e%2e/config.py", "/..%5cconfig.py", "/api/assets/..%2f..%2fstudio.db/file"): r = ada.get(p); assert r.status_code in (404, 400) and "STUDIO" not in r.text, p


# ---------------------------------------------------------------- A02, A10 : configuration et fuites
def test_en_tetes_et_pages_techniques(ada):
    r = client().get("/"); h = r.headers; assert "script-src 'self'" in h["content-security-policy"] and "unsafe-inline" not in h["content-security-policy"].split("style-src")[0] and h["x-content-type-options"] == "nosniff" and "max-age" in h["strict-transport-security"]
    for p in ("/docs", "/redoc", "/openapi.json"): assert client().get(p).status_code == 404
    assert ada.get("/api/projects").headers["cache-control"] == "no-store"


def test_aucun_chemin_ni_materiel_expose(ada):
    t = "".join(ada.get(p).text for p in ("/api/system", "/api/voices", "/api/jobs", f"/api/projects/{ada.pid}", "/api/account", "/api/account/export", f"/api/jobs/{ada.jid}")).lower()
    for x in (str(config.DATA).lower().replace("\\", "\\\\"), str(config.ROOT).lower().replace("\\", "\\\\"), "c:\\\\", "/users/", "ram_gb", "scrypt", '"owner": "' + store.project(ada.pid)["owner"]): assert x not in t, x


def test_panne_interne_muette(ada, monkeypatch):
    monkeypatch.setattr("studio.api.usage", lambda u: 1 / 0); r = ada.get("/api/account"); assert r.status_code == 500 and "Zero" not in r.text and "Traceback" not in r.text


def test_demarrage_refuse_si_incomplet(monkeypatch):
    monkeypatch.delenv("STUDIO_DEV")
    with pytest.raises(SystemExit) as e: security.startup()
    assert "SMTP_HOST" in str(e.value) and "STUDIO_CONTACT" in str(e.value)


# ---------------------------------------------------------------- A05 : injections et fichiers piégés
def test_injection_sql(ada):
    for x in ("' OR '1'='1", "x'; DROP TABLE users;--", '"'): assert ada.get(f"/api/projects/{x}").status_code == 404; assert ada.get("/api/projects", params={"q": x}).json() == []
    assert client().post("/api/auth/login", json={"email": "' OR 1=1--", "password": "x"}).status_code == 401


def envoi(c, nom, data): r = c.post(f"/api/projects/{c.pid}/import", files={"file": (nom, data)}); return r.status_code, r.text
def test_faux_audio_ne_lit_pas_d_autres_fichiers(ada, eve):
    vol = str(store.path(store.asset(ada.aid))).replace("\\", "/")
    for nom, d in {"a.wav": f"ffconcat version 1.0\nfile '{vol}'\n", "b.mp3": f"#EXTM3U\n#EXT-X-TARGETDURATION:9\n#EXTINF:9,\n{vol}\n#EXT-X-ENDLIST\n", "c.m4a": f"#EXTM3U\n#EXTINF:9,\nhttp://169.254.169.254/latest/meta-data\n", "d.ogg": "v=0\no=- 0 0 IN IP4 127.0.0.1\ns=x\nc=IN IP4 127.0.0.1\nt=0 0\nm=audio 9 RTP/AVP 0\n",
                   "e.flac": '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011"/>', "f.wav": "<svg onload=alert(1)>"}.items(): s, t = envoi(eve, nom, d.encode()); assert s == 400, (nom, t)
    assert not list((config.PROJECTS / eve.pid / "original").glob("*.mp3"))                     # rien ne reste sur le disque


def test_liste_de_lecture_bloquee_aussi_dans_le_decodeur(ada, tmp_path):
    from studio import audio
    f = tmp_path / "x.wav"; f.write_text(f"ffconcat version 1.0\nfile '{store.path(store.asset(ada.aid)).as_posix()}'\n")
    with pytest.raises(ValueError): audio.load(f)


def test_bombe_audio(eve, tmp_path, monkeypatch):
    """Dix heures de silence dans un petit fichier : refusé vite, sans remplir la mémoire."""
    f = tmp_path / "b.flac"; subprocess.run([config.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "3600", "-y", str(f)], check=True); d = f.read_bytes(); assert len(d) < 8e6
    t = time.time(); s, m = envoi(eve, "b.flac", d); assert s == 400 and "trop long" in m and time.time() - t < 5
    i = d.index(b"fLaC") + 8; e = bytearray(d); e[i + 13] &= 0xF0; e[i + 14:i + 18] = b"\0" * 4; from studio import audio; lu = []; vrai = audio._run      # même si le fichier cache sa durée : le décodeur s'arrête à la limite
    def compte(*k, **q): r = vrai(*k, **q); lu.append(len(r.stdout)); return r
    monkeypatch.setattr(audio, "_run", compte); s, m = envoi(eve, "b.flac", bytes(e)); assert s == 400 and "trop long" in m and max(lu) < 62 * 48000 * 8


def test_nom_de_fichier_hostile(eve, wav):
    r = eve.post(f"/api/projects/{eve.pid}/import", files={"file": ("../../../<img src=x onerror=alert(1)>.wav", wav)}); assert r.status_code == 200; a = r.json()["asset"]; r = eve.get(f"/api/assets/{a['id']}/file?download=1"); assert "/" not in r.headers["content-disposition"].split("filename")[1].replace("*=utf-8''", "") and "<" not in r.headers["content-disposition"]
    assert not list(config.DATA.parent.glob("*.wav"))


def test_modeles_et_archives_refuses(eve):
    for k in ("importe", "archive"): r = eve.post("/api/voices", data={"kind": k, "name": "x", "meta": "{}"}, files={"file": ("m.pth", b"x")}); assert r.status_code == 403
    assert eve.post("/api/train", json={"dataset": "abc", "name": "x"}).status_code == 403 and eve.post("/api/datasets", data={"name": "x", "rights": "{}"}, files={"files": ("a.wav", b"x")}).status_code == 403


def test_voix_sans_accord_refusee_et_accord_journalise(eve, wav):
    m = {"owner": "X", "source": "y", "license": "z"}; r = eve.post("/api/voices", data={"kind": "zero_shot", "name": "x", "meta": json.dumps(m)}, files={"file": ("a.wav", wav)}); assert r.status_code == 400 and "consentement" in r.json()["detail"]
    r = eve.post("/api/voices", data={"kind": "zero_shot", "name": "x", "meta": json.dumps({**m, "consent": "true"})}, files={"file": ("a.wav", wav)}); assert r.status_code == 400


# ---------------------------------------------------------------- A06 : abus
def test_corps_trop_gros(eve):
    assert eve.post("/api/projects", content=b"x" * (2**20 + 9), headers={"Content-Type": "application/json"}).status_code == 413
    def flux():
        for _ in range(3): yield b"x" * 2**19
    assert eve.post("/api/projects", content=flux(), headers={"Content-Type": "application/json"}).status_code in (400, 413)       # taille non annoncée
    assert envoi(eve, "a.wav", b"RIFF" + b"\0" * (8 * 2**20))[0] == 400 and envoi(eve, "a.wav", b"\0" * (10 * 2**20))[0] == 413
    assert client().post("/api/auth/login", content=b"x" * (2 * 2**20), headers={"Content-Type": "multipart/form-data; boundary=a"}).status_code == 413


def test_file_et_minutes_limitees(join, wav):
    c = join("file@exemple.org"); c.pid = c.post("/api/projects", json={"name": "F"}).json()["id"]; a = c.post(f"/api/projects/{c.pid}/import", files={"file": ("a.wav", wav)}).json()["asset"]["id"]; go = lambda: c.post(f"/api/projects/{c.pid}/run", json={"op": "clean", "params": {"asset": a}})
    assert [go().status_code for _ in range(3)] == [200, 200, 429]; uid = store.project(c.pid)["owner"]
    store.run("UPDATE jobs SET status='terminée', started=?, ended=? WHERE owner=?", time.time() - 1, time.time() + 500, uid); assert "minutes" in go().json()["detail"]
    assert c.delete(f"/api/projects/{c.pid}").status_code == 200; p = c.post("/api/projects", json={"name": "G"}).json()["id"]; r = c.post(f"/api/projects/{p}/import", files={"file": ("a.wav", wav)}); assert r.status_code == 429      # supprimer un projet ne remet pas le compteur à zéro


def test_espace_limite(join, wav):
    c = join("plein@exemple.org"); c.pid = c.post("/api/projects", json={"name": "F"}).json()["id"]; a = c.post(f"/api/projects/{c.pid}/import", files={"file": ("a.wav", wav)}).json()["asset"]["id"]; store.run("UPDATE assets SET size=? WHERE id=?", 61 * 2**20, a); assert envoi(c, "a.wav", wav)[0] == 413


def test_reglages_absurdes(eve, wav):
    for op, p in (("edit", {"steps": [{"do": "repeter", "times": 99999}]}), ("edit", {"steps": [{"do": "vitesse", "factor": .0001}]}), ("edit", {"steps": [{"do": "mono"}] * 41}), ("convert", {"voice": "base0", "variants": 500}), ("tune", {"transpose": 1e9}), ("accompany", {"bpm": .001}), ("clean", {"cmd": "rm"})): assert eve.post(f"/api/projects/{eve.pid}/run", json={"op": op, "params": {"asset": "abc", **p}}).status_code == 400, op


# ---------------------------------------------------------------- A07 : comptes
def test_force_brute():
    c = client(); L = [c.post("/api/auth/login", json={"email": "ada@exemple.org", "password": f"essai {i}"}).status_code for i in range(10)]; assert L[0] == 401 and L[-1] == 429


def test_on_ne_devine_pas_qui_a_un_compte(ada):
    c = client(); q = lambda p, **j: (lambda r: (r.status_code, r.text))(c.post("/api/auth/" + p, json=j))
    assert q("login", email="ada@exemple.org", password="faux") == q("login", email="inconnu@exemple.org", password="faux") and q("forgot", email="ada@exemple.org") == q("forgot", email="inconnu@exemple.org")
    assert q("register", email="ada@exemple.org", password=PW, terms=True) == q("register", email="neuf@exemple.org", password=PW, terms=True)
    def t(m): a = time.perf_counter(); q("login", email=m, password="faux mot de passe"); return time.perf_counter() - a
    store.run("DELETE FROM hits"); a, b = (sorted(t(m) for _ in range(5))[2] for m in ("ada@exemple.org", "inconnu@exemple.org")); assert abs(a - b) < .5 * max(a, b)


def test_adresse_non_confirmee_et_reservation():
    c = client(); reg = lambda pw: c.post("/api/auth/register", json={"email": "vic@exemple.org", "password": pw, "terms": True}); reg("mot du pirate 77")
    assert c.post("/api/auth/login", json={"email": "vic@exemple.org", "password": "mot du pirate 77"}).status_code == 403
    # la victime clique sur le lien reçu : sans le mot de passe du pirate, le compte du pirate ne s'active pas
    assert c.post("/api/auth/confirm", json={"token": link("vic@exemple.org", "confirmer"), "password": "mot de la victime 1"}).status_code == 403
    reg("mot de la victime 1"); assert c.post("/api/auth/confirm", json={"token": link("vic@exemple.org", "confirmer"), "password": "mot de la victime 1"}).status_code == 200
    assert client().post("/api/auth/login", json={"email": "vic@exemple.org", "password": "mot du pirate 77"}).status_code == 401


def test_cookie_et_sessions(join):
    c = join("ses@exemple.org"); r = c.post("/api/auth/login", json={"email": "ses@exemple.org", "password": PW}); k = r.headers["set-cookie"]; assert all(x in k for x in ("__Host-", "HttpOnly", "Secure", "SameSite=lax", "Path=/")) and "Domain" not in k
    t = c.cookies[auth.COOKIE]; assert not store.one("SELECT id FROM sessions WHERE id=?", t) and store.one("SELECT id FROM sessions WHERE id=?", auth.sha(t))      # la base ne contient pas le jeton
    c.post("/api/auth/logout"); d = client(); assert d.get("/api/projects", headers={"Cookie": f"{auth.COOKIE}={t}"}).status_code == 401                              # jeton volé inutilisable après déconnexion


def test_changement_et_oubli_de_mot_de_passe(join):
    a = join("mdp@exemple.org"); b = client(); b.post("/api/auth/login", json={"email": "mdp@exemple.org", "password": PW}); assert b.get("/api/projects").status_code == 200
    assert a.post("/api/account/password", json={"old": "faux", "new": "nouveau mot 123"}).status_code == 403 and a.post("/api/account/password", json={"old": PW, "new": "court"}).status_code == 400
    assert a.post("/api/account/password", json={"old": PW, "new": "nouveau mot 123"}).status_code == 200 and b.get("/api/projects").status_code == 401 and a.get("/api/projects").status_code == 200
    b.post("/api/auth/forgot", json={"email": "mdp@exemple.org"}); t = link("mdp@exemple.org", "motdepasse"); r = lambda: b.post("/api/auth/reset", json={"token": t, "password": "encore un autre 9"}).status_code; assert r() == 200 and r() == 400 and a.get("/api/projects").status_code == 401


def test_liens_expires(join):
    c = client(); c.post("/api/auth/forgot", json={"email": "ada@exemple.org"}); t = link("ada@exemple.org", "motdepasse"); store.run("UPDATE tokens SET expires=1"); assert c.post("/api/auth/reset", json={"token": t, "password": PW}).status_code == 400


def test_injection_dans_les_courriels():
    for m in ("a@b.co\nBcc: x@y.co", "a@b.co,x@y.co", "a@b", "<a@b.co>"): assert client().post("/api/auth/register", json={"email": m, "password": PW, "terms": True}).status_code == 400


# ---------------------------------------------------------------- A09 et vie privée
def test_journal_sans_secret(ada):
    client().post("/api/auth/login", json={"email": "ada@exemple.org", "password": "un faux secret"}); t = store.js(store.all("SELECT * FROM events")); assert "connexion_refusee" in t and "un faux secret" not in t and PW not in t and "@" not in t


def test_suppression_du_compte(join, wav):
    c = join("fin@exemple.org"); p = c.post("/api/projects", json={"name": "F"}).json()["id"]; c.post(f"/api/projects/{p}/import", files={"file": ("a.wav", wav)}); uid = store.project(p)["owner"]; d = c.get("/api/account/export").json(); assert d["projets"][0]["pistes"] and "password" not in json.dumps(d)
    assert c.post("/api/account/delete", json={"password": "faux"}).status_code == 403 and c.post("/api/account/delete", json={"password": PW}).status_code == 200 and c.get("/api/projects").status_code == 401
    assert not (config.PROJECTS / p).exists() and not any(store.one(f"SELECT * FROM {t} WHERE owner=?", uid) for t in ("projects", "jobs", "voices", "sessions", "tokens")) and not store.one("SELECT id FROM users WHERE id=?", uid) and not store.one("SELECT id FROM assets WHERE project=?", p)
