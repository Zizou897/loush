"""Réglages du back-office.

La base de données, la clé secrète, les médias et les modèles sont ceux du site
public (../src) : il n'y a qu'une seule source de vérité.
"""

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))

from decouple import config  # noqa: E402

from core import settings as shared  # noqa: E402

SECRET_KEY = shared.SECRET_KEY
DEBUG = shared.DEBUG
PRODUCTION = shared.PRODUCTION
DATABASES = shared.DATABASES
CSRF_TRUSTED_ORIGINS = shared.CSRF_TRUSTED_ORIGINS
AUTH_PASSWORD_VALIDATORS = shared.AUTH_PASSWORD_VALIDATORS

# Envoi des e-mails : mêmes réglages que le site (../src/.env)
for _name in (
    "EMAIL_BACKEND", "EMAIL_FILE_PATH", "EMAIL_HOST", "EMAIL_PORT", "EMAIL_HOST_USER",
    "EMAIL_HOST_PASSWORD", "EMAIL_USE_TLS", "EMAIL_USE_SSL", "EMAIL_TIMEOUT", "DEFAULT_FROM_EMAIL",
):
    globals()[_name] = getattr(shared, _name)
ALLOWED_HOSTS = [
    host.strip()
    for host in config("BACKOFFICE_ALLOWED_HOSTS", default="127.0.0.1,localhost").split(",")
    if host.strip()
]

# Mode strict (liste non vide) : seuls ces comptes et les membres ajoutés par le propriétaire
# peuvent se connecter ; une tentative avec une autre adresse compte comme un échec.
BACKOFFICE_ONLY_EMAILS = [
    email.strip().lower()
    for email in config("BACKOFFICE_ONLY_EMAILS", default="").split(",")
    if email.strip()
]
# Propriétaire : le seul compte qui crée, modifie et désactive les membres de l'équipe
BACKOFFICE_OWNER_EMAIL = config("BACKOFFICE_OWNER_EMAIL", default="").strip().lower()
BAN_MAX_FAILURES = 5  # échecs (mot de passe ou code) depuis une même IP...
BAN_FAILURES_WINDOW_MINUTES = 60  # ...dans cette fenêtre
BAN_FAILURES_HOURS = 24  # durée du bannissement qui s'ensuit
# Derrière Nginx, l'IP du visiteur est dans X-Real-IP (gunicorn n'écoute que 127.0.0.1)
TRUST_X_REAL_IP = shared.PRODUCTION and config("BEHIND_PROXY", default=True, cast=bool)

# Adresse du site public (liens d'activation, aperçus d'annonces)
SITE_URL = config("SITE_URL", default="http://127.0.0.1:8000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "tinymce",
    "colorfield",
    # Modèles partagés avec le site public
    "app",
    "partenariat",
    "propriete",
    "reserves",
    "gestion",
    # Propre au back-office
    "administration",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "administration.middleware.IpBanMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "administration.middleware.NoStoreMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates", SRC_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static", SRC_DIR / "static"]
STATIC_ROOT = BASE_DIR / "static_cdn"
MEDIA_URL = shared.MEDIA_URL
MEDIA_ROOT = shared.MEDIA_ROOT
PRIVATE_MEDIA_ROOT = shared.PRIVATE_MEDIA_ROOT

# Cookies distincts : sur une même machine, le site public ne doit pas écraser
# la session d'administration.
SESSION_COOKIE_NAME = "bo_sessionid"
CSRF_COOKIE_NAME = "bo_csrftoken"
SESSION_COOKIE_HTTPONLY = True
# Lax et non Strict : un lien d'accès ouvert depuis Gmail ou WhatsApp passe par une
# redirection qui a besoin de la session ; en Strict, le cookie n'y est pas renvoyé et le
# lien paraît invalide. Les formulaires restent protégés par le jeton CSRF.
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
X_FRAME_OPTIONS = "DENY"
LOGIN_URL = "bo-connexion"

if PRODUCTION:
    SECURE_SSL_REDIRECT = True
    if config("BEHIND_PROXY", default=True, cast=bool):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
