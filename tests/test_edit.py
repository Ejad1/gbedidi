"""Retouches libres : chaque effet est mesuré, sur des sons quelconques (pas seulement du chant)."""
import subprocess
import numpy as np, pytest
from studio import agent, audio, config, dsp, edit, nature, schemas
SR = 48000


def tone(f=440, d=4.0, a=.3): t = np.arange(int(d * SR)) / SR; return (a * np.sin(2 * np.pi * f * t)).astype(np.float32)
def peak(x): x = x if x.ndim == 1 else x.mean(1); s = np.abs(np.fft.rfft(x * np.hanning(len(x)))); return s.argmax() * SR / len(x)
def go(x, *s, other=None): q, _, _ = schemas.check("edit", {"asset": "a", "steps": list(s)}); return edit.apply(x, q["steps"], other)
def clicks(x): return float(np.abs(np.diff(x, 2, axis=0)).max())


def test_couper_garder_sans_clic():
    x = tone(); y = go(x, {"do": "couper", "start": 1.003, "end": 2.5007}); assert abs(len(y) / SR - 2.5) < .02 and clicks(y) < 3 * clicks(x)
    y = go(x, {"do": "garder", "start": 1, "end": 2}); assert len(y) == SR and abs(y[0]) < 1e-3 and abs(y[-1]) < 1e-3
    with pytest.raises(ValueError): go(x, {"do": "couper"})
    with pytest.raises(ValueError): go(x, {"do": "muet", "start": 9})


def test_vitesse_et_hauteur_independantes():
    x = tone(); y = go(x, {"do": "vitesse", "factor": 1.25}); assert abs(len(y) - len(x) / 1.25) < 100 and abs(peak(y) - 440) < 3
    y = go(x, {"do": "hauteur", "semitones": 3}); assert len(y) == len(x) and abs(peak(y) - 440 * 2 ** .25) < 4


def test_zone_seule_modifiee():
    x = tone(); y = go(x, {"do": "volume", "db": -20, "start": 1, "end": 2}); r = lambda z, a, b: np.sqrt(np.mean(z[int(a * SR):int(b * SR)] ** 2))
    assert np.array_equal(y[:SR], x[:SR]) and np.array_equal(y[2 * SR:], x[2 * SR:]) and abs(dsp.to_db(r(y, 1.1, 1.9) / r(x, 1.1, 1.9)) + 20) < .2 and clicks(y) < 2 * clicks(x)
    y = go(x, {"do": "vitesse", "factor": 2, "start": 1, "end": 3}); assert abs(len(y) / SR - 3) < .05
    y = go(x, {"do": "inverser", "start": 1, "end": 2}, {"do": "muet", "start": 3, "end": 4}); assert np.abs(y[int(3.05 * SR):]).max() < 1e-6


def test_stereo_conservee():
    x = np.stack([tone(440), tone(660)], 1); assert go(x, {"do": "hauteur", "semitones": -2}, {"do": "egaliser", "low": 3}, {"do": "debruiter", "amount": .1}, {"do": "couper", "end": 1}).shape == (3 * SR, 2)
    y = go(x, {"do": "vitesse", "factor": .8}); assert abs(peak(y[:, 0]) - 440) < 3 and abs(peak(y[:, 1]) - 660) < 3; assert go(x, {"do": "mono"}).ndim == 1


def test_silences_fondus_repetition_assemblage():
    x = np.concatenate([tone(d=1), np.zeros(3 * SR, np.float32), tone(d=1)]); y = go(x, {"do": "silences", "min": .6, "keep": .3}); assert abs(len(y) / SR - 2.3) < .1
    y = go(tone(), {"do": "fondu_entree", "seconds": 1}, {"do": "fondu_sortie", "seconds": 1}); assert np.abs(y[:480]).max() < .01 and np.abs(y[-480:]).max() < .01
    assert abs(len(go(tone(d=1), {"do": "repeter", "times": 3})) / SR - 3) < .05 and len(go(tone(), {"do": "inserer_silence", "seconds": 2, "start": 1})) == 6 * SR
    st = np.stack([tone(200), tone(300)], 1); y = go(tone(), {"do": "ajouter", "asset": "b", "fade": 1}, other=lambda i: st); assert y.shape == (7 * SR, 2)
    y = go(tone(), {"do": "superposer", "asset": "b", "start": 2, "db": -6}, other=lambda i: st); assert y.shape == (6 * SR, 2)
    with pytest.raises(ValueError): go(np.zeros(200 * SR, np.float32), {"do": "repeter", "times": 16})


def test_effets_audibles():
    x = np.concatenate([tone(d=1), np.zeros(2 * SR, np.float32)]); tail = lambda y: dsp.to_db(np.sqrt(np.mean(y[int(1.3 * SR):2 * SR] ** 2)) + 1e-9)
    assert tail(go(x, {"do": "reverbe", "amount": .6})) > -50 and tail(go(x, {"do": "echo", "amount": .6, "time": .5})) > -50; n = np.random.default_rng(0).standard_normal(3 * SR).astype(np.float32) * .1
    b = lambda y, lo, hi: (np.abs(np.fft.rfft(y if y.ndim == 1 else y[:, 0])) ** 2)[int(lo * 3):int(hi * 3)].mean(); y = go(n, {"do": "telephone"}); assert b(y, 6000, 9000) < .05 * b(y, 800, 2500); y = go(n, {"do": "egaliser", "low": 9}); assert 4 < b(y, 40, 80) / b(n, 40, 80) < 12
    assert abs(dsp.lufs(go(tone(), {"do": "normaliser", "lufs": -20})) + 20) < .5


@pytest.mark.parametrize("ext,args", [("aiff", []), ("wma", []), ("webm", ["-c:a", "libopus"]), ("caf", []), ("3gp", ["-c:a", "aac", "-f", "3gp"]), ("m4a", []), ("mp4", ["video"]), ("mov", ["video"]), ("mkv", ["video"])])
def test_formats_audio_et_video(tmp_path, ext, args):
    w = audio.save(tmp_path / "a.wav", np.stack([tone(440), tone(660)], 1)); f = tmp_path / f"b.{ext}"; v = ["-f", "lavfi", "-i", "color=c=red:s=64x64:d=4", "-shortest"] if args == ["video"] else []
    subprocess.run([config.ffmpeg(), "-v", "error", "-y", "-i", str(w), *v, *(args if not v else []), str(f)], check=True); x = audio.load_native(f); assert x.ndim == 2 and abs(len(x) / SR - 4) < .15 and abs(peak(x[:, 0]) - 440) < 3 and audio.probe(f)["codec"] != "?"


@pytest.mark.parametrize("t,want", [("coupe les 10 premières secondes", [("couper", 0, 10)]), ("Supprime de 1:05 à 1 min 20", [("couper", 65, 80)]), ("garde de 5 s à 12,5 s", [("garder", 5, 12.5)]), ("enlève les silences puis accélère de 15 %", [("silences", None, None), ("vitesse", None, None)]), ("mets un fondu à la fin", [("fondu_sortie", None, None)]), ("ralentis un peu", [("vitesse", None, None)]), ("corrige légèrement la justesse", [])])
def test_assistant_comprend_les_retouches(t, want): assert [(s["do"], s.get("start"), s.get("end")) for s in agent.edits(agent.norm(t))[0]] == want


def test_type_parole_ou_chant(voice):
    from studio import pitch
    assert nature.steady(pitch.f0(voice)[0]) > .27
    t = np.arange(400) / 100; f = 120 * 2 ** (np.abs((t * 2.2) % 2 - 1) * 5 / 12); assert nature.steady(f) < .2              # parole : la hauteur glisse sans cesse


def test_transposer_une_chanson_monte_aussi_la_musique():
    from studio import store, voices
    store.con(); voices.seed_catalog(); d, _ = agent.rules("mets une voix d'homme et monte de 2 demi-tons"); P = agent.build(agent.merge({}, d), "a", {"duration": 60}, {}, typ="chanson"); i = [s["as"] for s in P]
    assert i.index("hauteur") < i.index("sep") and all(not s["params"].get("semitones") and not s["params"].get("transpose") for s in P) and "$sep.instrumental" in next(s for s in P if s["as"] == "remix")["params"]["tracks"]
    d, _ = agent.rules("mets une voix féminine et garde la musique"); assert "style" not in d
