# Back-office LouhSira

Administration réservée à l'équipe LouhSira. Projet Django séparé du site public,
mais **même base de données, mêmes modèles et mêmes réglages** (`../src`).

## Lancer en local

Depuis `back-office/` (le fichier `../src/.env` sert aux deux projets) :

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py create_admin --email prenom.nom@louhsira.com --name "Prénom Nom"
python manage.py runserver 127.0.0.1:8003
```

`create_admin` affiche un lien pour choisir le mot de passe. À la première
connexion, scannez le code QR avec une application d'authentification.

Données de démonstration : `python manage.py seed_demo` dans `../src`, puis
`python manage.py seed_backoffice_demo` ici. Sans téléphone, en développement
uniquement : `python manage.py code_2fa <e-mail>`.

## Réglages (`../src/.env`)

| Variable | Rôle |
|---|---|
| `SITE_URL` | adresse du site public (liens d'activation, aperçus) |
| `BACKOFFICE_ALLOWED_HOSTS` | domaines autorisés pour l'administration |

## Les deux circuits de validation

**Agence partenaire** : demande sur le site → dossier dans « Agences » →
vérification (RCCM) → « Valider et activer le compte » → le lien à usage unique
(3 jours) est transmis au responsable, qui choisit son mot de passe.

**Annonce** : l'agence envoie le bien → « Validation des annonces » → 7 contrôles
→ « Valider et publier ». Sinon : corrections ou refus, avec un message visible
dans l'espace agence. Toute modification de fond d'une annonce en ligne la
renvoie en validation.

## Organisation

| Dossier | Contenu |
|---|---|
| `config/` | réglages, URL |
| `administration/views/` | accès, tableau de bord, annonces, agences, demandes, finance, système |
| `administration/permissions.py` | rôles et droits (source unique) |
| `administration/security.py` | double authentification, codes de secours, verrouillage |
| `../src/propriete/moderation.py` | règles de publication |
| `../src/gestion/onboarding.py` | création des comptes agences |

## Tests

```bash
python manage.py test administration
```

## Mise en production

Domaine distinct (par exemple `admin.…`) en HTTPS, `PRODUCTION=True`,
`DEBUG=False`, `migrate` et `collectstatic` dans les deux projets. Les dossiers
des médias et des documents privés doivent être partagés par les deux projets.
