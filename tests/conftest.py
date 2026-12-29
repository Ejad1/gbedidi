import atexit, os, shutil, sys, tempfile
from pathlib import Path
import numpy as np, pytest
os.environ["STUDIO_DATA"] = tempfile.mkdtemp(prefix="studio_test_")      # jamais les vraies données de l'utilisateur
atexit.register(shutil.rmtree, os.environ["STUDIO_DATA"], ignore_errors=True)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SR = 48000


def sing(notes, sr=SR, drift=0.0, vib=20):
    """Voix synthétique : source glottique + formants. notes = [(midi, durée, silence)]."""
    from scipy import signal
    f, a = [], []
    for m, d, g in notes:
        n = int(d * sr); t = np.arange(n) / sr; f.append(440 * 2 ** ((m - 69 + vib / 100 * np.sin(2 * np.pi * 5.5 * t)) / 12)); e = np.minimum(1, np.minimum(t / .03, (d - t) / .04)); a.append(e); f.append(np.full(int(g * sr), f[-1][-1])); a.append(np.zeros(int(g * sr)))
    f, a = np.concatenate(f), np.concatenate(a); f = f * 2 ** (np.linspace(0, drift, len(f)) / 1200); ph = np.cumsum(f) / sr
    x = 2 * (ph % 1) - 1; y = sum(g * signal.lfilter(*signal.iirpeak(c, c / b, fs=sr), x) for c, b, g in ((700, 90, 1), (1200, 110, .6), (2600, 160, .3), (3400, 250, .15)))
    y = y * a; return (y / np.abs(y).max() * .5 + 1e-4 * np.random.default_rng(0).standard_normal(len(y))).astype(np.float32)


SCALE = [(60, .5, .05), (62, .5, .05), (64, .5, .05), (65, .5, .05), (67, .9, .3), (69, .5, .05), (67, .5, .05), (64, .5, .05), (62, .5, .05), (60, 1.1, .2)]


@pytest.fixture(scope="session")
def voice(): return sing(SCALE)
