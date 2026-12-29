"""Tests rapides, sans modèle neuronal (sauf RMVPE)."""
import numpy as np, pytest
from conftest import SCALE, SR, sing
from studio import agent, audio, clean, compose, dsp, harmony, mix, pitch, psola, theory, tune


def test_formats(tmp_path, voice):
    w = audio.save(tmp_path / "a.wav", voice)
    for e in (".mp3", ".flac", ".m4a", ".ogg"):
        y = audio.load(audio.encode(w, tmp_path / ("a" + e))); assert abs(len(y) - len(voice)) < SR * .1 and np.corrcoef(y[:SR], voice[:SR])[0, 1] > .9 or e in (".m4a", ".mp3")


def test_refuse_fichiers_invalides(tmp_path):
    (tmp_path / "x.wav").write_bytes(b"pas du son"); pytest.raises(ValueError, audio.load, tmp_path / "x.wav")
    audio.save(tmp_path / "m.wav", np.zeros(SR)); pytest.raises(RuntimeError, audio.verify, tmp_path / "m.wav"); pytest.raises(RuntimeError, audio.verify, tmp_path / "absent.wav")
    pytest.raises(ValueError, audio.save, tmp_path / "n.wav", np.array([np.nan]))


def test_notes_et_tonalite(voice):
    n = pitch.notes(pitch.f0(voice)[0]); assert len(n) == len(SCALE); assert max(abs(a["midi"] - b[0]) for a, b in zip(n, SCALE)) < .15
    k = theory.tonality(n); assert (k["tonic"], k["mode"]) == (0, "maj") and k["drift"] <= 20


def test_derive_a_cappella():
    """Un chant qui descend de 90 cents doit être redressé sans changer la mélodie."""
    x = sing(SCALE * 2, drift=-90); y, i = tune.perform(x, "leger"); n = pitch.notes(pitch.f0(y)[0]); assert i["drift_cents"] >= 50
    m = np.array([a["midi"] for a in n]); assert len(m) == 20 and np.abs(np.diff(m) - np.diff([s[0] for s in SCALE * 2])).max() < .25 and abs((m[0] - m[-1])) < .25


def test_correction_graduee():
    off = [(m + d, a, g) for (m, a, g), d in zip(SCALE, [.3, -.25, .3, -.3, .25, -.3, .3, -.2, .3, 0])]; x = sing(off); e = {}
    for lv in tune.LEVELS:
        n = pitch.notes(pitch.f0(tune.perform(x, lv, key={"tonic": 0, "mode": "maj"})[0])[0]); theory.tonality(n); m = np.array([theory.q(a) for a in n]); e[lv] = np.mean(np.abs(m - np.round(m)))
    assert e["prononce"] <= e["leger"] + .02 and e["prononce"] < .08


def test_edition_manuelle(voice):
    n = pitch.notes(pitch.f0(voice)[0]); y, _ = tune.perform(voice, "naturel", edits={4: n[4]["midi"] + 1.4}, correction=0, drift=0); m = pitch.notes(pitch.f0(y)[0]); assert abs(m[4]["midi"] - n[4]["midi"] - 1.4) < .12 and abs(m[2]["midi"] - n[2]["midi"]) < .1


def test_psola_neutre_et_consonnes(voice):
    f = pitch.f0(voice)[0]; y = psola.shift(voice, f, f); assert len(y) == len(voice); assert np.corrcoef(np.abs(dsp.envelope(voice)[0]).ravel(), np.abs(dsp.envelope(y)[0]).ravel())[0, 1] > .97
    r = np.random.default_rng(0).standard_normal(SR).astype(np.float32) * .1; z = np.concatenate([r, voice[:SR]]); g = np.concatenate([np.zeros(100), f[:101]]); assert np.corrcoef(psola.shift(z, g, g * 1.2)[2000:SR - 4000], r[2000:SR - 4000])[0, 1] > .95


@pytest.mark.parametrize("st", [-7, -3, 4, 7])
def test_transposition(voice, st):
    f = pitch.f0(voice)[0]; g = pitch.f0(psola.shift(voice, f, f * 2 ** (st / 12)))[0]; v = (f > 0) & (g > 0); assert abs(np.median(12 * np.log2(g[v] / f[v])) - st) < .1


def test_dynamique():
    t = np.arange(SR * 3) / SR; x = (np.sin(2 * np.pi * 220 * t) * np.where(t < 1.5, .05, .8)).astype(np.float32); assert np.abs(dsp.limiter(x * 3, -1)).max() <= dsp.db(-.9)
    y = dsp.compress(x, -25, 4); r = lambda s: dsp.to_db(np.sqrt((s[SR * 2:] ** 2).mean()) / np.sqrt((s[SR // 2:SR] ** 2).mean())); assert r(y) < r(x) - 6; assert abs(dsp.lufs(dsp.loudness(x, -16)) + 16) < 1


def test_nettoyage_ne_mange_pas_la_voix(voice):
    b = voice + .02 * np.random.default_rng(1).standard_normal(len(voice)).astype(np.float32); y = clean.denoise(b, .6); L = lambda s: dsp._level(s, 50, SR)[int(SR * 3.2)]; assert L(y) < L(b) - 10; f, g = pitch.f0(voice)[0], pitch.f0(y)[0]; v = (f > 0) & (g > 0); assert v.sum() / (f > 0).sum() > .9
    c = voice.copy(); c[SR] += .9; assert clean.declick(c)[1] >= 1


def test_harmonie_diatonique():
    s = theory.scale({"tonic": 0, "mode": "maj"}); assert [harmony.diatonic(m, 2, s, 0) for m in (60, 62, 64, 71)] == [64, 65, 67, 74]; assert harmony.diatonic(60, -7, s, 0) == 48


def an(x):
    from studio import analysis
    return analysis.analyze_signal(x)


def test_tous_les_styles(voice, tmp_path):
    import mido
    a = an(np.concatenate([voice, voice]))
    for s in compose.STYLES:
        r = compose.compose(a, s); c = compose.check(r, a["notes"]); assert c["chord_melody_fit"] > .5 and c["sync_error_ms"] < 25, (s, c); assert set(r["tracks"]) <= set(compose.GM) and r["tracks"]; assert mido.MidiFile(compose.to_midi(r, tmp_path / "a.mid")).length > r["beats"][-1] - 1
    a1, a2 = (compose.compose(a, "gospel_africain", seed=i) for i in (1, 2)); assert a1["tracks"]["piano"]["notes"] != a2["tracks"]["piano"]["notes"]
    f = compose.compose(a, "worship", chords=["Am", None, "F#m7"]); assert [f["chords"][i]["symbol"] for i in (0, 2)] == ["Am", "F#m7"]; pytest.raises(ValueError, compose.parse_chord, "H7")


def test_rendu_synchrone(voice):
    """L'attaque audible doit tomber sur l'instant composé (FluidSynth et percussions)."""
    from studio import render
    a = an(voice); r = compose.compose(a, "afropop", instruments=["clavier", "percussions"], seed=3); T = render.tracks(r); assert len({len(v) for v in T.values()}) == 1
    for k, y in T.items():
        s = r["tracks"][k]["notes"][0][0]; e = np.abs(y).max(1); i = np.flatnonzero(e > e.max() * .02)[0] / SR; assert abs(i - s) < .025, (k, i, s)


def test_mixage(voice):
    b = np.random.default_rng(0).standard_normal((len(voice), 2)).astype(np.float32) * .1; m = mix.mix([{"signal": voice, "role": "voix", "offset": 1.0}, {"signal": b, "gain": -12}]); assert m.shape[1] == 2 and len(m) == len(voice) + 2 * SR
    y = mix.master(m, -14); assert abs(dsp.lufs(y) + 14) < 1 and np.abs(y).max() <= dsp.db(-.9); p = mix.mix([{"signal": voice, "pan": -1}]); assert (p[:, 0] ** 2).sum() > 100 * (p[:, 1] ** 2).sum(); pytest.raises(ValueError, mix.mix, [{"signal": voice, "mute": True}])


Q = "Améliore cette chanson en éwé, utilise une voix féminine naturelle, corrige légèrement les fausses notes, conserve les paroles et crée un accompagnement gospel avec du piano, de la basse et des percussions."
@pytest.mark.parametrize("t,want", [(Q, dict(tune="leger", gender="femme", style="gospel_africain", only=["piano", "basse", "percussions"])), ("sans correction, voix d'homme, a cappella avec un chœur mixte", dict(tune=None, gender="homme", choir="choeur_mixte", style=None)),
    ("plus de basse et moins de batterie", dict(gains={"basse": 3, "batterie": -4})), ("ajoute de l'orgue", dict(add=["orgue"])), ("enlève les percussions", dict(remove=["percussions"])), ("3 variantes en afrobeat à 104 bpm", dict(variants=3, style="afrobeat", bpm=104)), ("garde ma voix, piano seul", dict(gender=None, style="piano_solo")), ("corrige fortement la justesse", dict(tune="prononce")), ("baisse de 2 demi-tons", dict(semitones=-2)), ("bonjour", {})])
def test_agent_comprend(t, want):
    d, _ = agent.rules(t); assert {k: d.get(k, "absent") for k in want} == want and (want or not d)


def test_agent_retouche_successive():
    s = agent.merge({}, agent.rules(Q)[0]); u = agent.merge(s, agent.rules("ajoute de l'orgue, plus de basse")[0]); assert u["instruments"] == ["piano", "basse", "percussions", "orgue"] and u["console"]["basse"]["delta"] == 3 and u["gender"] == "femme" and u["tune"] == "leger"


def test_dereverb_reduit_vraiment_la_queue():
    from studio import clean
    r = np.random.default_rng(0); n = SR * 3; t = np.arange(n) / SR; on = (t % 1 < .5).astype(float); x = (on * .3 * sum(np.sin(2 * np.pi * 220 * k * t) / k for k in range(1, 8))).astype(np.float32)
    u = np.arange(int(SR * .9)) / SR; ir = r.standard_normal(len(u)) * np.exp(-6.9 * u / .9) * .02; ir[0] = 1; w = np.convolve(x, ir)[:n].astype(np.float32); off = (t % 1 > .6) & (t % 1 < .95); q = lambda y: 10 * np.log10((y[off] ** 2).mean() / (y[on > 0] ** 2).mean())
    y = clean.dereverb(w, .8); assert len(y) == n and q(y) < q(w) - 3; assert clean.dereverb(w, 0) is w
