"""Lance la suite d'attaques (tests/online) dans son propre processus : le mode en ligne se décide au démarrage."""
import subprocess, sys
from pathlib import Path


def test_attaques():
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "online", "-p", "no:cacheprovider"], cwd=Path(__file__).parent, capture_output=True, text=True, encoding="utf8", timeout=300); assert r.returncode == 0, r.stdout[-3000:]
