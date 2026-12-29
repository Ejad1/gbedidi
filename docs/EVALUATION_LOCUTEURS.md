# Évaluation par des locuteurs natifs

En éwé, mina ou kabyè, changer un ton peut changer le mot. Les mesures signalent un mouvement de hauteur inversé, elles ne savent pas si le mot est resté le même. Cette étape est donc indispensable avant de dire qu'une voix convient à une langue. **Elle n'a pas encore été faite.**

## Préparer

```powershell
python scripts\blind_test.py original.ogg version1.wav version2.wav
```

(avec le Python du studio). Les extraits sont renommés au hasard et mis au même niveau, l'original est caché parmi eux. La clé reste fermée jusqu'à la fin.

## Déroulement

- 5 auditeurs au minimum par langue, langue maternelle, de régions notées dans la grille. Au casque.
- D'abord écrire les paroles entendues, **sans** le texte sous les yeux, une version par auditeur si possible : une fois les paroles connues, tout semble intelligible.
- Ensuite remplir `grille.csv` pour chaque extrait.

| Critère | Question |
|---|---|
| Intelligibilité | part des mots correctement écrits |
| Tons | un mot est-il devenu un autre ? lequel ? |
| Sons propres à la langue | ɖ, ƒ, ʋ, ɣ, ŋ, kp, gb, voyelles nasales sont-ils intacts ? |
| Mélodie | est-ce le même chant ? |
| Naturel, accent | est-ce une personne ? parle-t-elle notre langue ? |
| Défauts | souffle métallique, tremblement, syllabe avalée |

## Conclure

- Si l'original lui-même obtient moins de 90 % de mots compris, l'extrait est mauvais : en changer.
- Proposition de seuil : une voix est validée pour une langue si elle perd moins de 5 points d'intelligibilité par rapport à l'original, ne change aucun mot par le ton chez la majorité, et obtient 3,5/5 en naturel.
- Rapporter les réponses par voix et par langue : une voix bonne en français peut échouer en kabyè.
