# Déployer LouhSira

Deux applications Django, **une seule base de données** :

| Application | Dossier | Domaine (exemple) | Port interne |
|---|---|---|---|
| Site public + espace agence | `src/` | `louhsira.com` | 8000 |
| Administration LouhSira | `back-office/` | `backoffice.louhsira.com` | 8003 |

Guide pour un serveur Ubuntu (VPS) avec Nginx, gunicorn et MySQL. Remplacez
`louhsira.com` par votre domaine.

## 0. Avant de commencer

- Les deux domaines pointent vers l'IP du serveur (enregistrements DNS `A`).
- **Si le site est déjà en ligne : sauvegardez d'abord la base** (`mysqldump`) et le
  dossier des médias. Cette version ajoute des migrations (`partenariat`, `propriete`,
  `reserves`, `gestion`, `administration`).
- Ne lancez **jamais** `seed_demo` ni `seed_backoffice_demo` en production : ce sont
  des données de démonstration.

## 1. Paquets système

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-dev build-essential \
  libmysqlclient-dev pkg-config mysql-server nginx certbot python3-certbot-nginx git
sudo adduser --system --group --home /srv/louhsira louhsira
```

## 2. Base de données MySQL

```sql
CREATE DATABASE louhsira CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'louhsira'@'localhost' IDENTIFIED BY 'UN_MOT_DE_PASSE_LONG';
GRANT ALL PRIVILEGES ON louhsira.* TO 'louhsira'@'localhost';
```

## 3. Code et environnement Python

```bash
sudo -u louhsira -H bash
cd /srv/louhsira
git clone https://github.com/Zizou897/loush.git code
python3 -m venv venv && source venv/bin/activate
pip install -r code/requirements-prod.txt
mkdir -p media private_media
```

## 4. Réglages (`code/src/.env`)

```bash
cp code/.env.example code/src/.env
nano code/src/.env     # remplir toutes les valeurs
chmod 600 code/src/.env
```

Points importants :

- `SECRET_KEY` : générez-en une nouvelle (la commande est dans `.env.example`).
- `DEBUG=False`, `PRODUCTION=True`.
- `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` : **les deux domaines**, avec `https://`
  pour les origines. Sans cela, les formulaires sont refusés (erreur CSRF).
- `BACKOFFICE_ALLOWED_HOSTS=backoffice.louhsira.com`, `SITE_URL=https://louhsira.com`.
- `MEDIA_DIR=/srv/louhsira/media`, `PRIVATE_MEDIA_DIR=/srv/louhsira/private_media`.
- Le même fichier sert au site et au back-office.

## 5. Base, fichiers statiques, premier administrateur

```bash
source /srv/louhsira/venv/bin/activate
cd /srv/louhsira/code/src
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy

cd ../back-office
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py create_admin --email prenom.nom@louhsira.com --name "Prénom Nom" --url https://backoffice.louhsira.com
```

`create_admin` affiche un **lien à usage unique (3 jours)** : ouvrez-le pour choisir le
mot de passe, puis scannez le QR code avec une application d'authentification et
notez les 8 codes de secours.

## 6. Services gunicorn (systemd)

`/etc/systemd/system/louhsira-site.service`

```ini
[Unit]
Description=LouhSira site public
After=network.target mysql.service

[Service]
User=louhsira
Group=louhsira
WorkingDirectory=/srv/louhsira/code/src
ExecStart=/srv/louhsira/venv/bin/gunicorn core.wsgi:application --workers 3 --bind 127.0.0.1:8000
Restart=always

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/louhsira-admin.service` : identique, avec
`Description=LouhSira administration`, `WorkingDirectory=/srv/louhsira/code/back-office`,
`config.wsgi:application` et `--bind 127.0.0.1:8003`.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now louhsira-site louhsira-admin
```

## 7. Nginx

`/etc/nginx/sites-available/louhsira`

```nginx
server {
    server_name louhsira.com www.louhsira.com;
    client_max_body_size 25m;                 # photos et documents

    location /static/ { alias /srv/louhsira/code/src/static_cdn/; expires 30d; }
    location /media/  { alias /srv/louhsira/media/; expires 7d; }
    # private_media (mandats, pièces) n'est JAMAIS servi par Nginx.

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;   # indispensable (sinon boucle de redirection)
    }
}

server {
    server_name backoffice.louhsira.com;
    client_max_body_size 25m;

    location /static/ { alias /srv/louhsira/code/back-office/static_cdn/; expires 30d; }
    location /media/  { alias /srv/louhsira/media/; expires 7d; }

    location / {
        proxy_pass http://127.0.0.1:8003;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/louhsira /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d louhsira.com -d www.louhsira.com -d backoffice.louhsira.com
```

Conseil : limitez l'accès à `backoffice.louhsira.com` (liste d'IP, ou VPN) en plus de la
double authentification.

## 8. Vérifications après la mise en ligne

1. `https://louhsira.com` : l'accueil s'affiche, la fiche d'un bien aussi, avec sa carte
   (plan et satellite). Pas de boucle de redirection.
2. `https://louhsira.com/espace-agence/connexion/` : la connexion agence s'affiche.
3. `https://backoffice.louhsira.com/` : connexion, code 2FA, tableau de bord.
4. Envoyez un formulaire (contact) : pas d'erreur CSRF, l'e-mail part.
5. `https://louhsira.com/media/...` répond pour une photo publique ; aucun document de
   `private_media` n'est accessible par URL.

## 9. Mises à jour

```bash
sudo -u louhsira -H bash -c '
  source /srv/louhsira/venv/bin/activate && cd /srv/louhsira/code &&
  git pull &&
  pip install -r requirements-prod.txt &&
  cd src && python manage.py migrate && python manage.py collectstatic --noinput &&
  cd ../back-office && python manage.py migrate && python manage.py collectstatic --noinput'
sudo systemctl restart louhsira-site louhsira-admin
```

Retour arrière : `git checkout <commit précédent>`, restauration de la sauvegarde de
la base si une migration a été appliquée, puis redémarrage des services.

## 10. Points d'attention

- **Cartes** : le plan OpenStreetMap et l'imagerie Esri conviennent pour démarrer. Avec
  beaucoup de visiteurs, prenez un compte MapTiler ou Mapbox (clé) et changez les
  adresses dans `BASES` (`src/static/app/assets/js/louhsira.js`).
- **Photo de fond des connexions** : `src/static/app/assets/img/acces-agence.jpg` est une
  photo de démonstration. Remplacez-la par une photo libre de droits d'au moins 1920×1200.
- **MySQL** : les tests automatiques tournent sur SQLite. Faites un premier essai
  (`migrate`, parcours complet) sur une base MySQL de test avant la vraie mise en ligne.
- **HSTS** : démarré à 1 heure (`SECURE_HSTS_SECONDS`). Passez à un an quand tout est validé.
- **Sauvegardes** : base MySQL et dossiers `media/` et `private_media/` (à planifier).
- Celery/Redis ne sont pas nécessaires pour le moment : aucune tâche Celery n'est utilisée.
