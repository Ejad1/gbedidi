# Architecture et décisions

```
navigateur (studio/web)  ->  API FastAPI, 127.0.0.1 seulement (api.py)
                                 |            |
                           SQLite (store.py)  file d'attente (jobs.py)
                                              |  une tâche = un processus (worker.py)
                                           opérations (ops.py) : cache, vérification des fichiers
   analyse | nettoyage | justesse | conversion | chœurs | composition | rendu | mixage | entraînement
                                              |
                               engines/seedvc_worker.py (GPL, processus séparé)
```

Le code est dans le dépôt, les modèles et l'environnement Python dans `~/studio_vocal`, les projets dans `data/`. Les deux derniers se déplacent avec `STUDIO_HOME` et `STUDIO_DATA`.

## Mode en ligne

`STUDIO_ONLINE=1` change quatre choses, sans autre version du code : PostgreSQL au lieu de SQLite (`store.py`), volume Modal au lieu du disque (`storage.py`), conteneurs au lieu de processus (`jobs.py`), session exigée (`security.py`, `auth.py`). Entraînement et import de modèles restent réservés à l'ordinateur.

| Décision | Raison |
|---|---|
| Un seul code pour les deux modes | Rien de payant ni de distant n'est obligatoire, et chaque correction sert aux deux. |
| Base hors du volume | Un volume partagé ne supporte pas les écritures concurrentes d'un même fichier, donc pas SQLite. |
| Volume lu par son interface, non monté | Recharger un volume monté le rend vide un instant pour tous les visiteurs. |
| Interface sans framework | Aucune étape de construction, aucune dépendance JavaScript à surveiller. Un module par famille d'écrans, une adresse par écran : [liste](DESIGN.md). |

## Décisions

| Décision | Raison |
|---|---|
| Une tâche = un processus, une seule à la fois | La RAM est la ressource critique (16 Go, 2 à 3 libres). Elle est entièrement rendue, et l'annulation est immédiate. |
| Cache par empreinte (opération, réglages, entrées) | Une retouche ne recalcule que ce qui change : 49 s contre 187 s. Un fichier perdu est détecté et recalculé. |
| Conversion directe, sans transcription | Aucun modèle de parole ne couvre bien éwé, mina et kabyè, et les tons seraient perdus. |
| Justesse par référence dérivante | Sans instrument, le chanteur dérive (105 à 130 cents ici). Corriger vers un diapason fixe fausserait les notes. On suit sa référence, puis on la redresse. |
| Correction de la note, pas des glissés | En langue tonale, le mouvement de hauteur porte du sens. |
| L'accompagnement suit la pulsation du chanteur | Un tempo fixe se décalerait d'un chant libre. |
| Composition par règles plutôt que générateur audio | Tout reste modifiable, tourne sur CPU et ne reproduit aucun enregistrement. En contrepartie, le son est moins réaliste. |
| Le LLM doit citer la demande | Testé sans cette règle, `qwen3:4b` ajoutait chœurs et guitare que personne n'avait demandés. Toute proposition sans citation exacte est rejetée, et les règles priment. |
| Seed-VC dans un processus à part | Licence GPL-3.0 : il reste séparé du reste du code. |
| Serveur local, contrôle de l'origine | Un site web ouvert dans le navigateur ne peut pas piloter le studio. |

## Vérifications

- `pytest tests/test_dsp.py`, `tests/test_api.py`, `tests/test_models.py` : environ 1, 1,5 et 6 min sur la machine de développement.
- `scripts/check_offline.py chant.ogg [--zero-shot]` : toute la chaîne avec le réseau bloqué, et les temps de calcul.
- `scripts/doctor.py` : charge réellement chaque moteur.
