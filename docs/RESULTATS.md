# Résultats mesurés

Machine : Ryzen 5 7520U (4 cœurs), 16 Go de RAM, pas de GPU, Windows 11. Chant éwé a cappella compressé par une messagerie, 32 s. **Aucun de ces chiffres ne remplace une écoute.**

## Conversion, comparée à Audimee

| | Écart de mélodie | Suivi des tons | Sens des mouvements de ton | Paroles (ContentVec) |
|---|---|---|---|---|
| Audimee (référence du commerce) | 6,2 cents | 0,877 | 0,963 | 0,903 |
| RVC v2, chant nettoyé, voix de base | 3,2 | 0,977 | 0,994 | 0,918 |
| RVC v2, voix féminine, +12 demi-tons | 2,3 | 0,980 | 0,994 | 0,892 |
| RVC v2, voix masculine | 2,8 | 0,969 | 0,992 | 0,908 |
| Seed-VC zero-shot, 8 s, 8 pas | 18,2 | 0,807 | 0,913 | 0,851 |

À lire avec prudence : la mesure des paroles utilise le même réseau que RVC, ce qui l'avantage, et **le naturel n'est pas mesuré**. Audimee peut sonner mieux malgré ces chiffres.

## Autres modules

| Module | Résultat |
|---|---|
| Justesse | dérive ramenée de 130 à 20 cents, sens des tons conservé ≥ 0,992, paroles 0,985 |
| Éditeur de notes | +200 cents demandés, +185 mesurés (la voix entière est réaccordée d'environ −15) |
| Accompagnement | accords compatibles avec la mélodie à 81 %, calage médian 6 ms sur la pulsation détectée |
| Mixage | voix 3,5 à 3,9 dB au-dessus des instruments, −14 LUFS, crête −1 dB |
| Séparation | rapport voix/reste de 4,5 à 18,9 dB (mélange fabriqué par le studio, donc cas favorable) |
| Dé-réverbération | environ 3 dB de moins dans les silences, paroles inchangées. Aller plus loin abîme les paroles. |
| Variantes | trois interprétations réellement différentes (5 dB d'écart spectral moyen), paroles 0,85 à 0,87 |
| Entraînement rapide | erreur 0,308 → 0,275 en 16 étapes sur 32 s de voix **synthétique** : prouve le mécanisme, pas la qualité |
| Entraînement complet | 3 étapes, reprise et export vérifiés. Qualité **non évaluée**. |
| Hors connexion | toute la chaîne et le zero-shot, aucune connexion tentée par le code Python. Les programmes externes (FFmpeg, DeepFilterNet, FluidSynth) ne sont pas surveillés par ce test. |

## Temps de calcul (extrait de 10 s)

| Analyse | Nettoyage | Justesse | Conversion | Accompagnement | Chœurs (2) | Mixage | Séparation |
|---|---|---|---|---|---|---|---|
| 22 s | 12 s | 4 s | 58 s | 30 s | 1 s | 4 s | 14 s |

Le chargement des modèles pèse lourd sur un extrait court : le chant complet de 32 s, de la demande au morceau final, prend 187 s avec un pic de 2,1 Go de RAM. Zero-shot : 239 s pour 8 s. Entraînement rapide : environ 5 s par étape.

## Points faibles connus

- **Tempo incertain** sur ce chant libre (confiance 0,12) : si l'accompagnement semble décalé, imposez le tempo ou décalez le premier temps.
- **Tonalité** La♭ majeur, mais des lectures voisines sont presque aussi probables. À corriger à la main si les accords gênent.
- L'enregistrement s'arrête à 12 kHz (codec de messagerie) : ce qui manque est perdu.
- Le compteur de « trous » (`dropouts`) compte aussi les consonnes : 9 dans la source, 14 chez Audimee.
- Les chœurs dérivent de la voix principale : ils peuvent sonner comme des copies. Choisir d'autres timbres aide.
- Le LLM local `qwen3:4b` prend 26 à 40 s et n'apporte presque rien de plus que les règles.
