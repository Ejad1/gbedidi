"""Modèles neuronaux réels : conversion, entraînement (les deux modes), reprise, export. ~3 min sur CPU."""
import json
from pathlib import Path
import numpy as np, pytest
from conftest import SR, sing, SCALE
from studio import audio, config, evaluate, rvc, store, train, voices
pytestmark = pytest.mark.skipif(not config.RVC_G.exists(), reason="modèles non installés")
R = dict(owner="Voix synthétique", source="test", license="CC0", consent=True)


def test_conversion_garde_melodie_et_duree(voice):
    net, sr = rvc.load_net(); y = rvc.convert(voice, net, sr, 42, 0); assert len(y) == len(voice); m = evaluate.compare(voice, y); assert m["f0_error_cents"] < 15 and m["f0_gross_error"] < .1 and m["tone_direction"] > .9          # corrélation des pentes non pertinente sur des notes synthétiques plates
    a, b = (rvc.convert(voice[:SR * 2], net, sr, s) for s in (42, 37)); assert abs(float(evaluate.speaker(a) @ evaluate.speaker(b))) < .7          # deux voix réellement différentes


def test_decoupage_long_sans_trou(voice):
    x = np.concatenate([voice] * 3); net, sr = rvc.load_net(); y = rvc.convert(x, net, sr, 5); assert len(y) == len(x); f = lambda s: np.sqrt(np.convolve(s ** 2, np.ones(2400) / 2400, "same"))[::2400]
    e, g = f(x), f(y); assert (g[e > .1] > .01).mean() > .97


def test_entrainement(tmp_path, voice):
    fs = [str(audio.save(tmp_path / f"{i}.wav", sing([(m + i, d, g) for m, d, g in SCALE]))) for i in (0, 3)]; pytest.raises(ValueError, train.prepare, fs, "x", {**R, "consent": False})
    d = train.prepare(fs, "Essai", R); assert d["clips"] >= 4; v = train.train(d["id"], "Rapide", steps=4, save_every=2); assert v["meta"]["versions"] == [2, 4] and v["meta"]["val_mel_best"] <= v["meta"]["val_mel_start"]
    w = train.train(d["id"], "Complet", mode="complet", steps=2, save_every=2); w = train.train(d["id"], "Complet", mode="complet", steps=1, save_every=1, resume=w["id"]); assert w["meta"]["steps"] == 3 and w["meta"]["versions"] == [2, 3]
    M = [json.loads(l) for l in open(Path(w["path"]).parent / "metrics.jsonl")]; assert all(np.isfinite(m.get("mel", 0)) for m in M) and "disc" in M[-1]; net, sr = rvc.load_net(w["path"]); assert np.abs(rvc.convert(voice[:SR * 2], net, sr)).max() > .01
    z = voices.reimport(voices.export(v["id"], tmp_path / "v.zip")); assert z["kind"] == "personnalise" and z["meta"]["owner"] == R["owner"]


def test_comparaison_des_versions(tmp_path, voice):
    from studio import ops
    p = str(audio.save(tmp_path / "v.wav", sing(SCALE))); d = train.prepare([p, p], "Cmp", R); v = train.train(d["id"], "Cmp", steps=2, save_every=1); pid = store.new_project("cmp")["id"]
    a = store.add_asset(pid, "import", "source", "s", audio.save(config.PROJECTS / pid / "s.wav", voice))["id"]; r = ops.versions(pid, {"asset": a, "voice": v["id"]}, lambda *x: None)
    A = [store.asset(i) for i in r["assets"]]; assert [x["params"]["version"] for x in A] == [1, 2] and all(audio.verify(store.path(x)) for x in A)
