"""Prépare une écoute à l'aveugle : fichiers renommés au hasard, au même niveau, avec une grille à remplir.
Usage : python scripts/blind_test.py original.ogg version1.wav version2.wav ... [--out dossier]
La clé de correspondance va dans CLE_ne_pas_ouvrir.json : à ne lire qu'après les réponses."""
import argparse, csv, json, secrets, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from studio import audio, dsp
Q = ["paroles comprises (0-100 %)", "tons corrects (1-5)", "mots devenus autres (liste)", "mélodie fidèle (1-5)", "voix naturelle (1-5)", "accent préservé (1-5)", "défauts entendus (liste)"]
p = argparse.ArgumentParser(); p.add_argument("original"); p.add_argument("versions", nargs="+"); p.add_argument("--out", default="resultats/test_aveugle"); a = p.parse_args(); d = Path(a.out); d.mkdir(parents=True, exist_ok=True)
put = lambda f, n: audio.verify(audio.save(d / n, dsp.loudness(audio.load(f), -18)))
V = [a.original, *a.versions]; secrets.SystemRandom().shuffle(V); key = {chr(65 + i): Path(f).name for i, f in enumerate(V)}      # l'original est caché parmi les versions : témoin de fiabilité
for (k, _), f in zip(key.items(), V): put(f, f"{k}.wav")
(d / "CLE_ne_pas_ouvrir.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), "utf8")
with open(d / "grille.csv", "w", newline="", encoding="utf-8-sig") as g:
    w = csv.writer(g, delimiter=";"); w.writerow(["auditeur", "langue maternelle", "région", "extrait", *Q]); [w.writerow(["", "", "", k, *[""] * len(Q)]) for k in key]
print(f"{len(key)} extraits et grille.csv dans {d}")
