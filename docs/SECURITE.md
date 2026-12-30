# Audit de sécurité

Décembre 2026, grille OWASP Top 10:2025. Revue du code, puis attaques jouées contre l'application sur cette machine. **Aucun test sur un serveur public : le studio n'est pas encore déployé.** Ce n'est pas un test d'intrusion par un tiers.

L'état d'origine était sain pour un usage local (écoute sur 127.0.0.1), mais aurait été grave une fois en ligne. La gravité ci-dessous suppose une mise en ligne.

## Constats, tous corrigés

| # | Constat | Gravité | Catégorie, CWE | Correction |
|---|---|---|---|---|
| 1 | Aucun compte : tout visiteur lisait, modifiait et supprimait projets, sons et voix de tous | Critique | A01, CWE-862 | Session exigée par défaut sur toute route `/api` (`security.py`) ; chaque lecture cherche la donnée **avec** son propriétaire (`own_*` dans `api.py`) |
| 2 | Un faux `.wav` contenant une liste de lecture faisait lire à FFmpeg un autre fichier du serveur. Démontré | Élevée | A01, CWE-22 | Liste blanche de formats et protocole `file` seul, au décodage comme à l'analyse (`audio.py`) |
| 3 | Pistes, voix et accompagnements cités dans les paramètres d'une opération, non vérifiés | Élevée | A01, CWE-639 | Paramètres typés et bornés, contrôle de chaque identifiant cité (`schemas.py`) |
| 4 | Petit fichier de plusieurs heures : plusieurs Go de mémoire au décodage | Élevée | A06, CWE-770 | Durée lue bornée, délai maximal, deux décodages à la fois |
| 5 | Ni taille d'envoi contrôlée avant écriture, ni débit, ni quota : disque plein, facture GPU sans limite | Élevée | A06, CWE-770 | Session vérifiée avant de lire le corps, tailles bornées, quotas par compte et plafond quotidien global |
| 6 | Archives et modèles `.pth` d'inconnus ouverts par le serveur | Élevée | A08, CWE-502 | Refusés en ligne ; en local, chargement restreint et taille décompressée bornée |
| 7 | État interne d'un projet modifiable par le client | Moyenne | A08, CWE-915 | Seuls les réglages d'affichage sont acceptés |
| 8 | Chemins du serveur, matériel et fin de journaux renvoyés au client | Moyenne | A10, CWE-209 | Champs filtrés, erreurs internes remplacées par une référence |
| 9 | Ni politique de contenu, ni protection contre l'encadrement ; documentation technique publique | Moyenne | A02, CWE-1021 | En-têtes stricts, `/docs` retiré |
| 10 | Champs d'une archive de voix affichés sans échappement | Moyenne | A05, CWE-79 | Échappement ; la politique de contenu bloque aussi tout script injecté |
| 11 | Ajout de voix sans trace de l'accord | Moyenne | A09, CWE-778 | Déclaration obligatoire et datée dans le journal |
| 12 | `export.zip` à chemin fixe : deux demandes simultanées se mélangeaient | Faible | A06, CWE-362 | Fichier unique, effacé après envoi |
| 13 | setuptools 78.1.0, vulnérabilités connues | Faible | A03, CWE-1395 | 84.1.0. `pip-audit` ne signale plus rien d'autre dans le verrou |

## Comptes

scrypt (64 Mo par calcul), jetons aléatoires dont seule l'empreinte est en base, cookie `__Host-` HttpOnly, Secure, SameSite. Réponses et durées identiques que le compte existe ou non. L'activation redemande le mot de passe : personne ne peut réserver l'adresse d'un autre. Changer de mot de passe déconnecte les autres appareils. Journal sans e-mail ni secret, gardé six mois.

## Vérification

`tests/online/` joue 31 scénarios d'attaque avec deux comptes, sur SQLite et sur PostgreSQL (versions 16 et 18). Huit protections ont été retirées une à une pour vérifier que les tests les voient : sept ont été vues d'emblée, la huitième (bombe audio) après renforcement de son test.

## Risques restants

- **Imitation de voix.** Le consentement est déclaré, pas prouvé. L'inscription étant ouverte, il faut lire les signalements et suspendre les comptes en faute. Pour suspendre : `UPDATE users SET disabled=extract(epoch from now()) WHERE email='…'`.
- **FFmpeg** lit des fichiers d'inconnus. La liste blanche réduit l'exposition sans supprimer les failles éventuelles de ses décodeurs : redéployer régulièrement pour le mettre à jour.
- **Quotas** : deux demandes exactement simultanées peuvent dépasser la limite d'une tâche.
- **Comptes multiples** : pas de CAPTCHA. Le plafond quotidien protège la facture, mais un abuseur peut l'épuiser et bloquer les autres jusqu'au lendemain.
- **Copies temporaires** : après une suppression, un conteneur encore actif garde sa copie de travail jusqu'à son extinction, quelques minutes plus tard.
- Pas de double authentification. Les textes légaux sont des modèles, à faire relire.
