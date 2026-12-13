# Architecture du Projet LouhSira

Plateforme immobilière Django 4.2 — annonces, réservations, mise en relation propriétaires/chercheurs.

---

## Structure générale

```
loush/
├── .gitignore
├── requirements.txt
├── ARCHITECTURE.md
└── src/
    ├── manage.py
    ├── db.sqlite3                  # Base dev (SQLite)
    ├── core/                       # Configuration Django
    ├── app/                        # Contenu du site
    ├── propriete/                  # Gestion des propriétés
    ├── partenariat/                # Partenaires & chercheurs
    ├── reserves/                   # Réservations & contact
    ├── templates/                  # Templates HTML
    ├── static/                     # CSS, images
    ├── static_cdn/                 # Statiques collectés (prod)
    ├── media_cdn/                  # Fichiers uploadés
    └── data/                       # Listes d'import (txt)
```

---

## Dépendances principales

| Package | Version | Rôle |
|---|---|---|
| django | — | Framework web |
| django-jazzmin | — | Interface admin thème Cyborg |
| django-tinymce | 4.0.0 | Éditeur WYSIWYG |
| django-colorfield | 0.11.0 | Champ couleur admin |
| django-cors-headers | 4.3.1 | CORS pour API cross-domain |
| django-ninja | 1.2.2 | Framework API REST (non utilisé) |
| pillow | 10.3.0 | Traitement images |
| celery[redis] | — | Tâches asynchrones |
| python-decouple | 3.8 | Variables d'environnement (.env) |
| sweetify | — | Notifications SweetAlert2 |
| django-after-response | — | Exécution post-réponse HTTP |

---

## Configuration (core/)

### settings.py

| Paramètre | Valeur |
|---|---|
| Langue | `fr-fr` |
| Timezone | `UTC` |
| DEBUG | via `.env` |
| ALLOWED_HOSTS | `["*"]` (à restreindre en prod) |
| Admin URL | désactivée (l'ancien `/louhsira-admin/` n'existe plus, tout passe par `back-office/`) |

**Base de données switchable :**

- **Dev :** SQLite3 (`new1.sqlite3`)
- **Prod :** MySQL avec SSL (variables : `MYSQL_DB`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_HOST`, `MYSQL_PORT`)

**Fichiers media/static :**

```
STATIC_URL    = /static/
STATIC_ROOT   = src/static_cdn/
MEDIA_URL     = /media/
MEDIA_ROOT    = src/media_cdn/
```

**Email :** SMTP configuré via `.env` (HOST, USER, PASSWORD, PORT, TLS)

**Celery/Redis :** Broker + backend sur `redis://127.0.0.1:6379` — sérialisation JSON

**Sécurité prod :**
- `SECURE_SSL_REDIRECT = True`
- `SESSION_COOKIE_SECURE = True`
- `CSRF_COOKIE_SECURE = True`
- `X_FRAME_OPTIONS = "DENY"`

### urls.py (routing principal)

```
/                  →  app.urls
/post/             →  partenariat.urls
/tinymce/          →  tinymce.urls
```

### constants.py (chemins d'upload)

```python
BANNER_IMAGE_PATH = "uploads/banner"
LOCATION_PATH     = "uploads/location"
ABOUT_PATH        = "uploads/abouts"
PICTURE_PATH      = "uploads/propriete"
Team_PATH         = "updloads/team"      # typo existante
LOGO_SITE_PATH    = "updloads/site_logo" # typo existante
DO_TRUSTH_PATH    = "updloads/svg"       # typo existante
```

### utils.py

- `send_costumize_email(subject, receivers, template, context)` — rendu template + envoi SMTP, décorateur `@after_response`
- `get_ip()` — IP locale via socket (fallback `127.0.0.1`)

---

## Applications

### app/ — Contenu du site

#### Modèles (15)

| Modèle | Description |
|---|---|
| `Banner` | Bannières page d'accueil |
| `AboutBanner` | Bannières page À propos |
| `About` | Section À propos |
| `Whychoose` | Section "Pourquoi nous choisir" (HTMLField) |
| `Configuration` | Config globale (nom, email, tél, adresse, logo) |
| `Vision` | Vision de l'entreprise |
| `DoTrust` | Section "Faire confiance" |
| `Valeur` | Valeurs de l'entreprise |
| `Team` | Membres de l'équipe |
| `Social` | Liens réseaux sociaux |
| `ClassButton` | Classes CSS pour boutons |
| `Links` | Liens du menu |
| `SectionTriple` | Blocs couleur (titre, texte, bouton, image, bg) |
| `CGU` | Conditions Générales d'Utilisation |
| `Partenaire` | Partenaires (nom, image, lien) |

Tous héritent de la classe abstraite `Convention` :

```python
class Convention(models.Model):
    created_at = DateTimeField(auto_now_add=True)
    update_at  = DateTimeField(auto_now=True)
    publish    = BooleanField(default=False)
    class Meta:
        abstract = True
```

#### Routes (app/urls.py)

| URL | Nom | Vue | Page |
|---|---|---|---|
| `/` | `welcome` | `home()` | Accueil |
| `/chercher-une-maison` | `home-search` | `search_page()` | Recherche |
| `/chercheur` | `home-searcher` | `home_searcher()` | Interface chercheur |
| `/proprietaire` | `owner-page` | `owner_page()` | Interface propriétaire |
| `/catalogue` | `catalogue` | `catalogue()` | Listing avec filtres |
| `/catalogue/propriete-<id>` | `home-detail` | `home_detail()` | Détail propriété |
| `/propriete-<id>` | `home-detail-index` | `home_detail()` | Détail (alt) |
| `/a-propos` | `about` | `about()` | À propos |
| `/contact` | `contact` | `contact()` | Contact |
| `/agence-immobiliere` | `agence` | `agence()` | Agence |
| `/condition-generale-utilisation` | `condition-generale` | `condition_generale()` | CGU |
| `/data/caract` | `data` | `data_caract()` | API JSON caractéristiques |
| `/data/local` | `data-local` | `data_local()` | API JSON localisations |

#### Vues principales

- `home()` — bannières, top 6 propriétés, config, équipe, partenaires
- `catalogue()` — filtrage par type, statut, localité, prix min/max
- `home_detail()` — détail propriété + galerie photos
- `about()` — équipe, vision, valeurs, sections

#### Template tags (custom_tags.py)

- `format_with_dot` — formate les nombres avec points (`250.000`)
- `my_enumerate` — énumère un queryset
- `icone_caracteristique` — retourne l'icône FontAwesome selon la caractéristique

---

### propriete/ — Gestion des propriétés

#### Modèles (6)

| Modèle | Champs clés |
|---|---|
| `TypePropriete` | nom (maison, appartement, studio, villa…) |
| `Localite` | nom, longitude, latitude (quartiers Ouagadougou) |
| `CaracteristiqueMaison` | nom (jardin, piscine, garage…) |
| `Photo` | titre, fichier image |
| `Proprietaire` | nom, email |
| `Proprietes` | voir ci-dessous |

**Modèle `Proprietes` (principal) :**

```
titre_annonce           CharField(220)
proprietaire            FK → Proprietaire (PROTECT)
type_propriete          FK → TypePropriete (PROTECT)
prix_propriete          PositiveIntegerField
adresse_propriete       CharField(220)
localite                FK → Localite (PROTECT)
annee_construction      DateField
nbre_chambre            IntegerField
nbre_salle_bain         IntegerField
description             HTMLField (TinyMCE)
status                  CharField ["à vendre" | "à louer"]
caracteristique_speciale  ManyToMany → CaracteristiqueMaison
pictures                ManyToMany → Photo
is_new (property)       True si créée < 7 jours
```

#### Commandes management

- `register_homes.py` — import caractéristiques depuis `data/maison.txt`
- `register_localites.py` — import localités depuis `data/secteurs.txt`
- `register_types.py` — import types depuis `data/type_maison.txt`

---

### partenariat/ — Partenaires & chercheurs

#### Modèles (4)

| Modèle | Description |
|---|---|
| `AgencyRealEstate` | Agences immobilières partenaires |
| `Searcher` | Profils chercheurs de propriétés |
| `Owner` | Propriétaires souhaitant vendre/louer |
| `Newsletters` | Abonnés newsletter |

**`Searcher` :** type souhaité, achat/location, nb chambres, nb sdb, surface, localisation, caractéristiques, date déménagement, commentaires

**`Owner` :** type propriété, statut, budget, adresse, année construction, surface, nb chambres, nb sdb, caractéristiques, description

#### Routes POST (partenariat/urls.py)

| URL | Fonction | Retour |
|---|---|---|
| `/post/agence/` | `post_agence()` | `{success, msg}` JSON |
| `/post/searcher/` | `post_searcher()` | `{success, msg}` JSON |
| `/post/owner/` | `post_owner()` | `{success, msg}` JSON |
| `/post/newsletter/` | `post_newsletter()` | `{success, msg}` JSON |
| `/post/reservation/` | `post_reservation()` | `{success, msg}` JSON |
| `/post/contact-us/` | `contact_us()` | `{success, msg}` JSON |

**Validations :**
- Email : `django.core.validators.validate_email`
- Téléphone : longueur >= 10 chiffres
- Prix : nettoyage `.` et `,` → conversion `int`
- `get_or_create()` pour éviter les doublons

---

### reserves/ — Réservations & contact

#### Modèles (2)

| Modèle | Champs |
|---|---|
| `Reservation` | name_of_reserver, phone, email, propriete_reserve (FK → Proprietes) |
| `ContactUs` | name, email, subject, message |

Les vues POST sont gérées dans `partenariat/views.py`.

---

## Templates

```
templates/
├── app/
│   ├── base/
│   │   └── base.html           # Template parent
│   ├── layout/
│   │   ├── index.html          # Accueil
│   │   ├── catalogue.html      # Listing propriétés
│   │   ├── home_detail.html    # Détail propriété
│   │   ├── home_search.html    # Recherche
│   │   ├── home_searcher.html  # Interface chercheur
│   │   ├── owner.html          # Interface propriétaire
│   │   ├── about.html          # À propos
│   │   ├── agence.html         # Agence
│   │   ├── contact.html        # Contact
│   │   └── condition.html      # CGU
│   └── includes/
│       ├── _email_sub.html     # Newsletter
│       ├── _modal_owner.html   # Modal propriétaire
│       ├── _modal_search.html  # Modal chercheur
│       ├── _partenaire.html    # Partenaires
│       └── _trusts.html        # Section confiance
└── emails/
    ├── agence_emails/agence.html
    ├── chercheur/chercheur.html
    └── reservation/reservation.html
```

**base.html** inclut : Bootstrap, Select2, Slick carousel, Vue.js, Flatpickr, MDB, Google Fonts (Roboto, Raleway)

---

## Fichiers statiques

```
static/app/assets/
├── css/
│   ├── style.css
│   ├── theme.css
│   ├── bootstrap-select.css
│   ├── select2-bootstrap-5-theme.min.css
│   ├── slick.css / slick-theme.css
│   ├── mdb.min.css
│   └── multiple.css
└── img/
    └── (logos SVG/PNG)
```

---

## Flux utilisateur

### Visiteur

```
/ → Accueil (bannières, propriétés, équipe)
↓
/catalogue → Filtres (type, prix, localité, statut)
↓
/catalogue/propriete-<id> → Détail + formulaire réservation (POST /post/reservation/)
```

### Propriétaire

```
/proprietaire → Formulaire (POST /post/owner/)
→ Enregistrement Owner + email confirmation (désactivé)
```

### Chercheur

```
/chercheur → Formulaire (POST /post/searcher/)
→ Enregistrement Searcher + email confirmation (désactivé)
```

### Agence partenaire

```
/agence-immobiliere → Formulaire (POST /post/agence/)
→ Enregistrement AgencyRealEstate
```

### Admin

```
Désactivé : l'ancienne administration Django (`/louhsira-admin/`, Jazzmin) n'est plus
routée. La gestion complète passe par le projet `back-office/`.
```

---

## Modèles de données — vue d'ensemble

```
Proprietes ──FK──► TypePropriete
           ──FK──► Localite
           ──FK──► Proprietaire
           ──M2M─► CaracteristiqueMaison
           ──M2M─► Photo

Reservation ─FK──► Proprietes

Searcher ──FK──► TypePropriete
         ──M2M─► Localite
         ──M2M─► CaracteristiqueMaison

Owner ──FK──► TypePropriete
      ──M2M─► CaracteristiqueMaison
```

---

## Points à noter

- **Emails asynchrones :** infrastructure Celery/Redis en place, envois commentés dans `partenariat/views.py`
- **Admin :** Jazzmin thème Cyborg, titre "Admin LouhSira"
- **Typo dans les chemins :** `updloads/` au lieu de `uploads/` pour team, svg, site_logo
- **Base de données multiple :** plusieurs fichiers SQLite à la racine de `src/` (`new.db`, `new.sqlite3`, `new1.sqlite3`)
- **Données géographiques :** localités avec longitude/latitude (quartiers Ouagadougou)
- **Icônes :** mapping caractéristiques → FontAwesome dans `custom_tags.py`
- **ALLOWED_HOSTS = ["*"]** à restreindre avant mise en production

---

## Refonte de l’interface (décembre 2026)

- Templates rendus côté serveur ; styles dans `src/static/app/assets/css/` (`louhsira.css`, `agence.css`), scripts sans dépendance dans `js/`. Les cartes utilisent Leaflet et OpenStreetMap.
- Nouvelle app `gestion/` : espace agence (`/espace-agence/`) avec agences, membres, baux, loyers et quittances.
- Recherche d’annonces : `app/search.py`. Icônes : `app/icons.py` et la balise `{% icon %}`.
- Publication : l’agence envoie un bien, l’équipe LouhSira le publie depuis l’admin avec l’action « Publier après visite de vérification ».
- Mandats des propriétaires : `PRIVATE_MEDIA_ROOT`, jamais servis directement.
- Un compte agence = un utilisateur Django + un « Membre d’agence » (admin) rattaché à une agence publiée.

### Lancer la démonstration (depuis `src/`)

`.env` : `PRODUCTION=False`, `SQLITE_NAME=demo.sqlite3`, `MEDIA_DIR=media_demo`.

```bash
python manage.py migrate
python manage.py seed_demo --password <mot de passe>
python manage.py runserver 127.0.0.1:8000
```

### Mise en production

Exécuter `python manage.py migrate` puis `collectstatic`.

## Back-office (`back-office/`)

Projet Django distinct, au même niveau que `src/`, partageant sa base, ses modèles
et son `.env`. Les modèles du domaine restent dans `src/` ; `back-office/` ne
possède que les comptes de l'équipe et le journal d'audit. Voir
`back-office/README.md`.

Rien n'est publié sur le site sans validation dans le back-office, et une agence
n'a de compte qu'après validation de son dossier.
