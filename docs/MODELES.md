# Modèles comparés et licences

Licences relevées dans les dépôts en décembre 2026. « Testé » veut dire exécuté sur cette machine ; le reste vient de la documentation des projets.

## Conversion de voix chantée

| Projet | Principe | Entraînement requis | Sur CPU | Licence | Verdict |
|---|---|---|---|---|---|
| **RVC v2** | ContentVec + VITS + hauteur | oui, ou voix du modèle de base | **testé** : ~2,3× la durée | code et poids MIT | **moteur principal** |
| Applio | interface et améliorations autour de RVC | oui | comme RVC | MIT | même technologie, application entière : non repris |
| **Seed-VC** | diffusion, zero-shot | non | **testé** : ~30× la durée | GPL-3.0, dépôt archivé | **zero-shot, isolé, expérimental** |
| So-VITS-SVC | VITS chanté | oui | non testé | AGPL-3.0, dépôt archivé | plus maintenu, licence contraignante |
| FreeSVC | zero-shot multilingue | non | non testé | MIT | petite communauté ; à réévaluer |
| YingMusic-SVC | diffusion, zero-shot | non | non testé | code MIT, poids non commerciaux | écarté : licence des poids |
| SoulX-Singer | synthèse et conversion | non | trop lourd (2,8 Go) | Apache-2.0 | à essayer avec un GPU |

**Fidélité phonétique hors langues dominantes.** RVC utilise ContentVec, qui décrit les sons sans dictionnaire. Seed-VC s'appuie sur Whisper, entraîné surtout sur des langues dominantes ; la mesure va dans ce sens (0,85 contre 0,89 à 0,92), mais les conditions diffèrent.

## Autres briques

| Besoin | Retenu | Alternatives | Raison |
|---|---|---|---|
| Contenu phonétique | ContentVec (MIT) | HuBERT | retire mieux le timbre d'origine, attendu par RVC v2 |
| Hauteur | RMVPE | CREPE (MIT), FCPE (MIT) | conçu pour la voix chantée, tolère un fond musical |
| Séparation | HTDemucs (MIT) | BS-RoFormer | assez léger pour un CPU |
| Débruitage | DeepFilterNet 3 (MIT ou Apache) | | exécutable autonome, rapide ; dosé pour garder les notes tenues |
| Instruments | FluidSynth (LGPL) + MuseScore General (MIT) | | léger ; appelé comme programme externe |
| Percussions africaines | synthèse maison | | pas de banque libre de provenance claire |
| Effets | traitements maison (SciPy) | Pedalboard (GPL-3.0) | évite d'étendre la GPL au studio |
| Analyse | SciPy et code maison, Librosa (ISC) | | |
| Accompagnement neuronal | aucun | ACE-Step 1.5 (MIT), AnyAccomp (CC-BY-4.0) | demandent un GPU ; meilleure piste d'amélioration |

## Provenance des voix fournies

Les 12 voix viennent du modèle de base RVC, entraîné sur le corpus VCTK de l'université d'Édimbourg (109 locuteurs volontaires, CC BY 4.0 : attribution obligatoire si vous publiez). Elles sont décrites par mesure, jamais par identité. Ce sont des anglophones qui **parlent** : ce n'est ni un timbre africain ni une voix chantée à l'origine. Une voix entraînée sur un chanteur consentant de la langue visée devrait faire mieux.

Un modèle RVC trouvé en ligne n'offre souvent aucune garantie de consentement : le studio exige d'en déclarer la provenance, il ne peut pas la vérifier.

## Sources

- https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI · https://github.com/IAHispano/Applio
- https://github.com/Plachtaa/seed-vc · https://github.com/svc-develop-team/so-vits-svc · https://github.com/freds0/free-svc
- https://arxiv.org/pdf/2512.04793 (YingMusic-SVC) · https://arxiv.org/abs/2602.07803 (SoulX-Singer)
- https://arxiv.org/abs/2602.00744 (ACE-Step 1.5) · https://huggingface.co/Amphion/anyaccomp
- https://huggingface.co/TigreGotico/voiceclonnx-rvc (ContentVec ONNX)
- https://github.com/marl/crepe · https://github.com/CNChTu/FCPE · https://github.com/Dream-High/RMVPE
- https://github.com/adefossez/demucs · https://github.com/Rikorose/DeepFilterNet · https://github.com/spotify/pedalboard · https://github.com/FluidSynth/fluidsynth

Vitesse et hauteur : filtre Rubber Band de FFmpeg (GPL, programme externe). Hauteur mesurée après accélération de 25 % sur le vrai chant : écart médian inférieur à 1 cent.
