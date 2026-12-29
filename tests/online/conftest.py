"""Studio en mode « en ligne », base jetable. Lancé dans son propre processus : le mode est lu au démarrage."""
import atexit, os, re, shutil, sys, tempfile
from pathlib import Path
os.environ.update(STUDIO_DATA=tempfile.mkdtemp(prefix="studio_online_"), STUDIO_ONLINE="1", STUDIO_DEV="1", STUDIO_URL="https://testserver", STUDIO_MAIL="console", STUDIO_QUOTA_MB="60", STUDIO_MAX_MB="8", STUDIO_MAX_SECONDS="60")
atexit.register(shutil.rmtree, os.environ["STUDIO_DATA"], ignore_errors=True)
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[1])]
import pytest
from fastapi.testclient import TestClient
from studio import auth, mailer, security, store
from studio.api import app, runner
security.burst.__defaults__ = (100000, 60)
O = {"Origin": "https://testserver"}
PW = "tam-tam du soir 42"


def client(): return TestClient(app, base_url="https://testserver", headers=O, raise_server_exceptions=False)
def link(mail, kind): return re.search(f"#{kind}=(\\S+)", next(t for m, _, t in reversed(mailer.OUTBOX) if m == mail and f"#{kind}=" in t))[1]


@pytest.fixture(scope="session", autouse=True)
def life():
    runner.run = lambda: None                                      # pas d'exécution : on teste les accès
    with TestClient(app): yield


@pytest.fixture(autouse=True)
def frais(): store.run("DELETE FROM hits")


@pytest.fixture(scope="session")
def join():
    def f(mail):
        c = client(); r = c.post("/api/auth/register", json={"email": mail, "password": PW, "name": mail[:4], "terms": True}); assert r.status_code == 200, r.text
        r = c.post("/api/auth/confirm", json={"token": link(mail, "confirmer"), "password": PW}); assert r.status_code == 200, r.text; return c
    return f


@pytest.fixture(scope="session")
def wav():
    import io, numpy as np, soundfile as sf
    b = io.BytesIO(); t = np.arange(48000 * 2) / 48000; sf.write(b, .3 * np.sin(2 * np.pi * 220 * t), 48000, format="WAV"); return b.getvalue()


@pytest.fixture(scope="session")
def ada(join, wav):
    c = join("ada@exemple.org"); c.pid = c.post("/api/projects", json={"name": "Secret"}).json()["id"]; r = c.post(f"/api/projects/{c.pid}/import", files={"file": ("chant.wav", wav)}); assert r.status_code == 200, r.text
    c.aid, c.jid = r.json()["asset"]["id"], r.json()["job"]["id"]; v = c.post("/api/voices/mix", json={"name": "Mienne", "weights": {"1": .5, "2": .5}}); assert v.status_code == 200, v.text; c.vid = v.json()["id"]; return c


@pytest.fixture(scope="session")
def eve(join): c = join("eve@exemple.org"); c.pid = c.post("/api/projects", json={"name": "Eve"}).json()["id"]; return c
