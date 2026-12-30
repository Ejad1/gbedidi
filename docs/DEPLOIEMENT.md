# Mettre Gbedidi en ligne

**Pas encore ouvert au public.** Le 30 décembre 2026, l'image s'est construite chez Modal et toute la chaîne audio a tourné sous Linux avec un GPU T4 : 48 s pour un extrait de synthèse de 10 s, moteurs à froid. Restent à essayer : le site lui-même, la base distante, l'envoi d'e-mails et le vrai volume.

```
navigateur -> web (Modal, processeur)  -> PostgreSQL (comptes, projets, tâches)
                 |  confie la tâche        |
                 +-> travail (GPU) ou leger (processeur) <-> volume Modal (sons, voix)
```

## 1. Ouvrir trois comptes

| Besoin | Exemple | À récupérer |
|---|---|---|
| Calcul et fichiers | [Modal](https://modal.com) | l'espace de travail, qui donne l'adresse `https://ESPACE--gbedidi.modal.run` |
| Base de données | Neon, Supabase ou tout PostgreSQL | l'adresse de connexion, avec `sslmode=require` |
| Envoi d'e-mails | tout fournisseur SMTP | serveur, identifiant, mot de passe, adresse d'expédition validée |

Un domaine comme `gbedidi.com` demande un forfait Modal payant, d'après sa documentation. L'adresse `.modal.run` suffit pour commencer.

## 2. Enregistrer les réglages

Dans Modal, page Secrets, créez un secret nommé `gbedidi` (saisissez-le dans le site plutôt qu'en ligne de commande, qui garde l'historique) :

`DATABASE_URL`, `STUDIO_URL` (l'adresse ci-dessus, sans barre finale), `STUDIO_CONTACT` (adresse de signalement, publique), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`

S'il en manque un, le studio refuse de démarrer et dit lequel.

## 3. Déployer

```powershell
pip install modal
```
```powershell
modal setup
```
```powershell
modal deploy deploy/modal_app.py
```

La première construction télécharge plusieurs Go de modèles, chez Modal et non chez vous.

## 4. Vérifier avant de partager

Créer un compte, recevoir l'e-mail, importer un son, le retoucher, le convertir, se déconnecter, supprimer le compte. Relever la durée d'une conversion et le coût sur la page Usage de Modal.

## Maîtriser la facture

| Réglage (secret `gbedidi`) | Défaut |
|---|---|
| `STUDIO_QUOTA_MINUTES` calcul par compte et par jour | 20 |
| `STUDIO_GLOBAL_MINUTES` calcul de tous les comptes par jour | 240 |
| `STUDIO_QUOTA_MB` espace par compte | 1024 |
| `STUDIO_MAX_MB`, `STUDIO_MAX_SECONDS` par fichier | 100, 600 |

Fixez aussi un plafond de dépense dans Modal : c'est la seule limite que le code ne peut pas contourner. Les tarifs sont sur [modal.com/pricing](https://modal.com/pricing).

## Essayer le mode en ligne chez soi

`python scripts/essai_en_ligne.py`, avec le Python du studio, puis http://localhost:7871. Les e-mails s'affichent dans la console.
