<img src="studio/web/logo.svg" width="72" alt="">

# Gbedidi

Studio vocal et musical. **Sur votre ordinateur**, il tourne entièrement chez vous : aucune API payante, aucun compte, aucun envoi de fichier. **En ligne**, le même studio ajoute comptes, historique et quotas pour être partagé ([déploiement](docs/DEPLOIEMENT.md), prêt mais pas encore exécuté). Conçu en pensant au chant en éwé, mina, kabyè, français et anglais : la voix est convertie directement, sans passer par une transcription, donc sans qu'un modèle ait besoin de connaître la langue.

## Installer

Il faut Python 3.11 ou plus récent, Git et FFmpeg, 4 Go libres (7 Go avec la conversion zero-shot).

```powershell
winget install Gyan.FFmpeg
```
```powershell
git clone https://github.com/Ejad1/gbedidi.git
```
```powershell
cd gbedidi
```
```powershell
python scripts\install.py --zero-shot
```
```powershell
.\lancer.bat
```

L'interface s'ouvre sur http://127.0.0.1:7870. Options d'installation : `--cuda cu128` pour une carte NVIDIA, `--home D:\studio_vocal` pour un autre disque. Relancer l'installation ne retélécharge pas ce qui est présent. Diagnostic : `python scripts\doctor.py` avec le Python du studio.

Sous Linux : `python3 scripts/install.py` puis `./lancer.sh`. **Ce chemin est écrit mais n'a jamais été testé.**

## Utiliser

1. Déposez un son, ou enregistrez-vous au micro : chant, voix parlée, chanson complète, musique seule ou bruitage. Formats audio courants, notes vocales WhatsApp et vidéos. Le type est reconnu, vous pouvez le corriger.
2. Écrivez votre demande, par exemple : « Transforme cette chanson en voix féminine naturelle, corrige légèrement les fausses notes et ajoute un accompagnement gospel avec piano, basse et percussions africaines. »
3. Vérifiez le plan proposé, étape par étape, puis lancez la création.
4. Écoutez, comparez à l'original, puis demandez une retouche : « ajoute de l'orgue, un peu plus de basse ». Seul ce qui change est recalculé. Les retouches se demandent aussi : « coupe les 10 premières secondes », « accélère de 10 % », « mets une voix d'homme et garde la musique ».

Vous pouvez aussi changer un accord, déplacer une note à la main ou revenir à une version précédente. Le studio avancé donne accès à toutes les pistes et à tous les réglages. L'original n'est jamais modifié et chaque prise reste dans l'historique.

## État des fonctions

| Fonction | État |
|---|---|
| Retouches libres sur tout son ou une zone : couper, assembler, vitesse, hauteur, volume, fondus, égalisation, effets | opérationnel |
| Reconnaissance du type de son | opérationnel, essayée sur six sons seulement |
| Comptes, historique, quotas, PostgreSQL | opérationnel sur cette machine, pas encore déployé |
| Import, analyse, nettoyage, justesse, éditeur de notes | opérationnel |
| Conversion par les 12 voix fournies, variantes, force réglable, mélange de voix | opérationnel |
| Chœurs, accompagnement (12 styles), accords modifiables, mixage, mastering, exports, MIDI | opérationnel ; rendu de maquette, voir les limites |
| Séparation voix / instruments | opérationnel |
| Assistant en français | opérationnel sans LLM ; Ollama facultatif et peu utile avec un petit modèle |
| Conversion zero-shot depuis un extrait | expérimental, très lent sans GPU |
| Réduction de réverbération, restauration des aigus | expérimental |
| Entraînement d'une voix | rapide : opérationnel, lent sur CPU ; complet : mécanisme vérifié, qualité **non** évaluée |

## Limites à connaître

- **La qualité n'a pas été jugée à l'oreille.** Les contrôles sont des mesures. Seule l'écoute, notamment par des locuteurs natifs, tranche : [protocole](docs/EVALUATION_LOCUTEURS.md).
- Un seul vrai chant (éwé, 32 s) a servi aux essais. Mina et kabyè n'ont pas été testés.
- L'accompagnement vient d'une banque de sons généraliste et de percussions synthétisées. C'est une bonne maquette, pas une production de studio. Le MIDI et les pistes séparées servent à aller plus loin.
- Sans GPU, une conversion prend environ 2,5 fois la durée du chant, davantage sur un extrait court.

## Documentation

[Architecture et décisions](docs/ARCHITECTURE.md) · [Modèles comparés et licences](docs/MODELES.md) · [Résultats mesurés](docs/RESULTATS.md) · [Évaluation par des locuteurs](docs/EVALUATION_LOCUTEURS.md) · [Feuille de route](docs/FEUILLE_DE_ROUTE.md) · [Sécurité](docs/SECURITE.md) · [Déploiement](docs/DEPLOIEMENT.md) · [Charte](docs/DESIGN.md)

## Consentement

Le studio refuse d'ajouter ou d'entraîner une voix sans propriétaire, provenance, licence et accord déclaré. N'imitez pas quelqu'un sans son accord.

## Licence

Code sous [licence MIT](LICENSE), sauf :

- [`engines/seedvc_worker.py`](engines/seedvc_worker.py), adapté de Seed-VC : [GPL-3.0](engines/LICENSE). C'est un programme séparé et facultatif ;
- [`studio/vendor/rvc`](studio/vendor/rvc), repris de RVC : [MIT, de ses auteurs](studio/vendor/rvc/LICENSE) ;
- les polices [Noto Serif Display](studio/web/fonts/titre-OFL.txt) et [Onest](studio/web/fonts/texte-OFL.txt), réduites aux caractères utiles : SIL OFL 1.1.

Les modèles sont téléchargés à l'installation et gardent [leurs propres licences](docs/MODELES.md). Les voix fournies viennent du corpus VCTK (CC BY 4.0). Les extraits de `studio/web/sons` partent d'une mélodie de synthèse (`scripts/extraits_web.py`). Aucun enregistrement personnel n'est inclus.
