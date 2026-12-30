---
name: Gbedidi, Onde immersive
colors:
  surface: "#0e1020"
  surface-elevated: "#191c32"
  surface-elevated-high: "#252842"
  outline: "#2d2f41"
  outline-field: "#6d7190"
  on-surface: "#f1effa"
  on-surface-variant: "#a5a9c0"
  primary: "#a596f5"
  on-primary: "#0e1020"
  secondary: "#78dec8"
  error: "#ffb4a2"
typography:
  titre: Noto Serif Display (300 à 600, chasse étroite)
  texte: Onest (100 à 900, chiffres tabulaires)
rounded: 28px cartes, 12px champs, pilule pour les boutons
container: 1216px
---

# Gbedidi

**Le nom.** De l'éwé *gbe*, la voix ou la langue, et *ɖiɖi*, sonner. À faire confirmer par un locuteur avant tout imprimé.

**L'idée.** Une voix qui devient une onde, dans le calme de la nuit. L'onde est le seul élément spectaculaire. Une action principale par écran, le reste se découvre quand on en a besoin.

**Couleurs.** Le mauve porte l'action principale et le résultat. Le turquoise porte l'original, l'état et le repère de lecture. Dans le studio avancé, les couleurs de piste codent une information, jamais un décor.

**Typographie.** Les maquettes demandaient Instrument Serif et Instrument Sans. Elles n'ont ni ɛ, ɔ, ɖ, ƒ, ɣ, ʋ : un titre en éwé aurait mélangé deux polices. Noto Serif Display garde le contraste et l'élégance du titre, Onest la clarté du texte, et les deux dessinent ces lettres et leurs tons. Les durées utilisent les chiffres tabulaires d'Onest au lieu d'une troisième police. Le texte courant fait 16 px, les petites mentions 14 px au moins.

**Vignettes.** Chaque création est représentée par un ruban tracé à partir de son propre son. Aucune photo d'illustration, aucun portrait inventé.

**Ton.** Des verbes simples. Un bouton dit ce qui va se passer. Une erreur dit quoi faire. L'interface n'annonce que ce que le studio fait vraiment.

**À éviter.** Motifs « africains » plaqués, troisième accent, majuscules d'étiquette, durées ou chiffres inventés.

Logo : `studio/web/logo.svg`. Jetons : début de `studio/web/style.css`.

## Écrans

| Adresse | Écran | Fichier |
|---|---|---|
| `#/` | accueil, ou site public pour un visiteur | `creer.js`, `site.js` |
| `#/micro` | enregistrement au micro | `micro.js` |
| `#/projet/…/demande`, `/plan`, `/creation` | demande, plan à valider, progression | `creer.js` |
| `#/projet/…` | espace de création : avant et après, outils, historique, export | `creer.js` |
| `#/projet/…/accords`, `/notes` | accords et ambiance, note par note | `affiner.js` |
| `#/projet/…/studio` | studio avancé : pistes et réglages complets | `studio.js` |
| `#/creations`, `#/voix` | mes créations, mes voix | `bibliotheque.js` |
| `#/connexion`, `#/inscription`, `#/oubli`, `#/compte` | comptes et préférences | `compte.js` |
| `#/decouvrir`, `#/installer` | présentation, installation | `site.js` |
| `#/formation`, `#/etat` | entraînement et état, version locale seulement | `studio.js` |
