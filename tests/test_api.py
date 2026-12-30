"""API : sécurité, erreurs claires, consentement, et une vraie tâche exécutée par la file d'attente."""
import json, time
import numpy as np, pytest
from fastapi.testclient import TestClient
from studio import audio, store
from studio.api import app


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as t: yield t


def done(c, j):
    for _ in range(240):
        r = c.get(f"/api/jobs/{j['id']}").json()
        if r["status"] not in ("attente", "en cours"): return r
        time.sleep(.5)
    raise AssertionError("tâche trop longue")


@pytest.fixture(scope="module")
def proj(c, voice, tmp_path_factory):
    f = audio.save(tmp_path_factory.mktemp("a") / "chant ɖeka.wav", voice); p = c.post("/api/projects", json={"name": "Essai ŋutɔ"}).json(); r = c.post(f"/api/projects/{p['id']}/import", files={"file": open(f, "rb")}).json(); j = done(c, r["job"]); assert j["status"] == "terminée", j["error"]; return p["id"], r["asset"]["id"]


def test_origine_etrangere_refusee(c):
    assert c.get("/api/projects", headers={"Origin": "https://exemple.com"}).status_code == 403; assert c.get("/api/projects", headers={"Host": "pirate.com"}).status_code == 403


def test_erreurs_claires(c, proj):
    pid, a = proj; assert c.get("/api/projects/nada").status_code == 404
    assert c.post(f"/api/projects/{pid}/import", files={"file": ("x.exe", b"MZ")}).status_code == 400; assert c.post(f"/api/projects/{pid}/import", files={"file": ("x.wav", b"rien")}).status_code == 400
    assert c.post(f"/api/projects/{pid}/run", json={"op": "rm", "params": {"asset": a}}).status_code == 400; assert "Accord" in c.post(f"/api/projects/{pid}/run", json={"op": "accompany", "params": {"asset": a, "chords": ["H9"]}}).json()["detail"]
    q = c.post("/api/projects", json={"name": "autre"}).json()["id"]; assert c.post(f"/api/projects/{q}/run", json={"op": "clean", "params": {"asset": a}}).status_code == 400; assert c.delete(f"/api/assets/{a}").status_code == 400


def test_consentement_obligatoire(c, voice, tmp_path):
    f = audio.save(tmp_path / "r.wav", np.concatenate([voice, voice])); m = {"owner": "Test", "source": "synthèse", "license": "CC0"}
    r = c.post("/api/voices", data={"kind": "zero_shot", "name": "V", "meta": json.dumps(m)}, files={"file": open(f, "rb")}); assert r.status_code == 400 and "consentement" in r.json()["detail"]
    r = c.post("/api/voices", data={"kind": "zero_shot", "name": "V", "meta": json.dumps({**m, "consent": True})}, files={"file": open(f, "rb")}); assert r.status_code == 200, r.text; v = r.json()["id"]
    z = tmp_path / "v.zip"; z.write_bytes(c.get(f"/api/voices/{v}/export").content); r = c.post("/api/voices", data={"kind": "archive", "name": "", "meta": "{}"}, files={"file": open(z, "rb")}); assert r.status_code == 200 and r.json()["meta"]["owner"] == "Test"
    r = c.post("/api/voices", data={"kind": "importe", "name": "X", "meta": json.dumps({**m, "consent": True})}, files={"file": ("m.pth", b"faux")}); assert r.status_code == 400


def test_chaine_cache_et_non_destruction(c, proj):
    pid, a = proj; src = store.path(store.asset(a)).read_bytes(); q = {"op": "tune", "params": {"asset": a, "level": "leger"}}; j = done(c, c.post(f"/api/projects/{pid}/run", json=q).json()); assert j["status"] == "terminée", j["error"]; k = done(c, c.post(f"/api/projects/{pid}/run", json=q).json()); assert k["result"]["cached"] and k["result"]["assets"] == j["result"]["assets"]
    n = j["result"]["assets"][0]; assert store.path(store.asset(a)).read_bytes() == src; assert len(c.get(f"/api/assets/{n}/peaks?n=300").json()) >= 290; assert c.get(f"/api/assets/{n}/file?format=mp3").status_code == 200; assert c.get(f"/api/projects/{pid}/export?ids={n}").content[:2] == b"PK"


def test_fichier_perdu_est_recalcule(c, proj):
    """Le cache ne doit jamais annoncer un fichier qui n'existe plus."""
    pid, a = proj; q = {"op": "tune", "params": {"asset": a, "level": "naturel"}}; j = done(c, c.post(f"/api/projects/{pid}/run", json=q).json()); store.path(store.asset(j["result"]["assets"][0])).unlink(); k = done(c, c.post(f"/api/projects/{pid}/run", json=q).json()); assert k["status"] == "terminée" and not k["result"]["cached"]


def test_llm_sans_citation_est_ignore():
    from studio import agent
    t = "Corrige légèrement et garde ma voix"; c = lambda q, f, v: {"quote": q, "field": f, "value": v}
    assert agent.grounded(t, [c("Corrige légèrement", "tune", "leger"), c("Corrige légèrement", "choir", "duo"), c("avec guitare", "only", "guitare_acoustique"), c("", "style", "jazz"), c("garde ma voix", "gender", "robot")]) == {"tune": "leger"}


def test_ecrans_plan_versions_copie(c, proj):
    """Écrans du parcours simple : plan ajusté, version restaurée, carte de création, copie indépendante, notes."""
    pid, a = proj; ask = lambda **k: c.post(f"/api/projects/{pid}/agent", json={"asset": a, "execute": False, **k})
    r = ask(text="voix féminine et corrige les notes").json(); assert r["state"]["gender"] == "femme" and "tune" in r["explicit"]
    r = ask(text="voix féminine et corrige les notes", choices={"gender": None, "clean": False}).json(); assert {s["op"] for s in r["steps"]} == {"tune", "mix"}      # décoché = pas fait
    assert ask(text="").status_code == 400 and ask(choices={"chords": ["Zut"]}).status_code == 400 and ask(choices={"inconnu": 1}).status_code == 400 and ask(choices={"voice": "nada"}).status_code == 404
    N = c.get(f"/api/assets/{a}/pitch").json(); assert len(N["notes"]) >= 8 and N["key"]["name"]; n = N["notes"][2]
    j = ask(choices={"clean": False, "tune": None, "notes": [[(n["start"] + n["end"]) / 2, n["midi"] + 2]]}, execute=True).json()["job"]; j = done(c, j); assert j["status"] == "terminée", j["error"]
    t = store.asset(j["result"]["steps"][0]["assets"][0]); M = c.get(f"/api/assets/{t['id']}/pitch").json()["notes"]; mid = (n["start"] + n["end"]) / 2
    got = min(M, key=lambda m: abs((m["start"] + m["end"]) / 2 - mid))["midi"]; assert abs(got - n["midi"] - 2) < .35, (got, n)      # la note a vraiment bougé
    card = next(p for p in c.get("/api/projects").json() if p["id"] == pid); assert card["status"] == "finalisé" and card["cover"] and card["duration"] > 3
    assert c.post(f"/api/projects/{pid}/restore", json={"job": j["id"]}).json()["known"] and c.get(f"/api/projects/{pid}/intent").json()["notes"]; c.post(f"/api/projects/{pid}/restore", json={}); assert c.get(f"/api/projects/{pid}/intent").json() == {}
    assert c.post(f"/api/projects/{pid}/restore", json={"job": "nada"}).status_code == 404
    q = c.post(f"/api/projects/{pid}/duplicate").json()["id"]; P, Q = c.get(f"/api/projects/{pid}").json(), c.get(f"/api/projects/{q}").json(); assert len(P["assets"]) == len(Q["assets"]) and not {x["id"] for x in P["assets"]} & {x["id"] for x in Q["assets"]}
    assert c.delete(f"/api/projects/{q}").status_code == 200 and all(store.path(store.asset(x["id"])).is_file() for x in P["assets"])      # effacer la copie ne touche pas l'original
