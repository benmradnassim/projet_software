"""Development-ready settings for the Moubedra API."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-change-me-before-deployment")
DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in {"1", "true", "yes"}
ALLOWED_HOSTS = [host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if host.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "django_filters",
    "api.apps.ApiConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": BASE_DIR / "db.sqlite3",
}}

AUTH_USER_MODEL = "api.Utilisateur"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Tunis"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        f"{FRONTEND_URL},http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticatedOrReadOnly"],
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend", "rest_framework.filters.SearchFilter", "rest_framework.filters.OrderingFilter"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}

# --- E-mails ---------------------------------------------------------------
# Sans EMAIL_HOST_USER (développement), les e-mails s'affichent dans la console du serveur.
# Avec Gmail : EMAIL_HOST_USER=adresse@gmail.com et EMAIL_HOST_PASSWORD=<mot de passe d'application>.
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() in {"1", "true", "yes"}
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST_USER else "django.core.mail.backends.console.EmailBackend",
)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", f"moubedra <{EMAIL_HOST_USER or 'no-reply@moubedra.tn'}>")

# --- Sécurité de l'authentification -----------------------------------------
# Lien « mot de passe oublié » : usage unique, valable 30 minutes.
PASSWORD_RESET_TIMEOUT = int(os.getenv("PASSWORD_RESET_TIMEOUT_MINUTES", "30")) * 60
# Lien de vérification de l'adresse e-mail : valable 24 heures.
VERIFICATION_EMAIL_DUREE = int(os.getenv("VERIFICATION_EMAIL_HEURES", "24")) * 3600
# Anti-bruteforce : après 5 échecs, le compte est verrouillé 15 minutes.
CONNEXION_MAX_ECHECS = 5
CONNEXION_VERROUILLAGE_MINUTES = 15
# Double authentification (TOTP) : le jeton intermédiaire entre mot de passe et code vaut 5 minutes.
DEUX_FACTEURS_JETON_DUREE = 5 * 60
DEUX_FACTEURS_EMETTEUR = "moubedra"
# Détection des connexions suspectes (api/components/utilisateur/detection.py).
# Score de risque de 0 à 1 ; à partir du seuil, la connexion demande un code (e-mail, ou application si 2FA).
CONNEXION_SEUIL_RISQUE = float(os.getenv("CONNEXION_SEUIL_RISQUE", "0.5"))
# Le modèle IA (IsolationForest) n'est utilisé qu'à partir de ce nombre de connexions réussies du compte.
CONNEXION_HISTORIQUE_MIN = 8
# Code de connexion envoyé par e-mail : valable 10 minutes.
CONNEXION_CODE_EMAIL_DUREE = 10 * 60
# Durée de conservation du journal des connexions (adresses IP comprises).
CONNEXION_JOURNAL_JOURS = int(os.getenv("CONNEXION_JOURNAL_JOURS", "90"))

# --- Connexion par le visage (api/components/utilisateur/visage.py) -----------
# Modèles OpenCV (YuNet : détection, SFace : empreinte) ; `python manage.py telecharger_modeles_visage`.
VISAGE_MODELES_DIR = Path(os.getenv("VISAGE_MODELES_DIR", BASE_DIR / "modeles" / "visage"))
# Similarité cosinus minimale avec l'empreinte enregistrée (SFace : 0,363 recommandé ; plus haut = plus strict).
VISAGE_SEUIL = float(os.getenv("VISAGE_SEUIL", "0.45"))
# Le défi (« tournez la tête à gauche ») doit être relevé en 2 minutes, une seule fois.
VISAGE_DEFI_DUREE = 120
# Clé de chiffrement des empreintes ; par défaut dérivée de SECRET_KEY (la changer rend les empreintes illisibles).
VISAGE_CLE = os.getenv("VISAGE_CLE", "")

# --- Demandes organisateur (api/components/demande_organisateur) --------------
# Justificatifs : hors de MEDIA_ROOT (servi publiquement), lisibles seulement via l'API.
STOCKAGE_PRIVE_ROOT = Path(os.getenv("STOCKAGE_PRIVE_ROOT", BASE_DIR / "prive"))
DEMANDE_JUSTIFICATIF_MAX_MO = 5
# Analyse IA (analyse.py) : modèle Hugging Face d'embeddings multilingue (noms et présentations).
DEMANDE_MODELE_EMBEDDINGS = os.getenv("DEMANDE_MODELE_EMBEDDINGS", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
DEMANDE_OCR_PAGES_MAX = 3
# True : l'analyse est calculée pendant la requête (tests) ; False : dans un fil séparé.
DEMANDE_ANALYSE_SYNCHRONE = False

# Limite les envois d'e-mails publics (mot de passe oublié, renvoi du lien) par adresse IP.
# Connexion par le visage : tentatives limitées par adresse IP.
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "auth_email": os.getenv("THROTTLE_AUTH_EMAIL", "10/hour"),
    "auth_visage": os.getenv("THROTTLE_AUTH_VISAGE", "20/hour"),
}
