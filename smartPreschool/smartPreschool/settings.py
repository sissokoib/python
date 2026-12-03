"""
Django settings for smartPreschool project (TP2 - Python Avancé).

Configuration prête pour le développement local ET le déploiement gratuit
(Render / PythonAnywhere) avec Django Jazzmin et WhiteNoise.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Clé secrète et mode DEBUG configurables par variables d'environnement en production
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-bajzhwqochvwpa$rq0(025l%iflykgzlzj5sg$u6he5916o+a*',
)

DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('1', 'true', 'yes')

_env_hosts = os.environ.get(
    'DJANGO_ALLOWED_HOSTS',
    '127.0.0.1,localhost,.onrender.com,.pythonanywhere.com',
)
ALLOWED_HOSTS = [h.strip() for h in _env_hosts.split(',') if h.strip()]

_env_csrf = os.environ.get(
    'DJANGO_CSRF_TRUSTED_ORIGINS',
    'https://*.onrender.com,https://*.pythonanywhere.com',
)
CSRF_TRUSTED_ORIGINS = [o.strip() for o in _env_csrf.split(',') if o.strip()]

# Informations de l'établissement utilisées dans les documents PDF officiels
SCHOOL_INFO = {
    'tutelle': os.environ.get('SCHOOL_TUTELLE', "RÉPUBLIQUE DU MALI — MINISTÈRE DE L'ÉDUCATION NATIONALE"),
    'devise': os.environ.get('SCHOOL_DEVISE', 'Un Peuple - Un But - Une Foi'),
    'nom': os.environ.get('SCHOOL_NAME', 'ÉCOLE PRIMAIRE SMARTPRESCHOOL'),
    'sous_titre': os.environ.get('SCHOOL_SUBTITLE', "Établissement d'Enseignement Fondamental — Premier Cycle"),
    'adresse': os.environ.get('SCHOOL_ADDRESS', 'Bamako, ACI 2000 — Rue 312, Porte 45'),
    'telephone': os.environ.get('SCHOOL_PHONE', '+223 20 22 45 67'),
    'email': os.environ.get('SCHOOL_EMAIL', 'direction@smartpreschool.edu.ml'),
    'ville': os.environ.get('SCHOOL_CITY', 'Bamako'),
    'signataire_titre': os.environ.get('SCHOOL_SIGNER_TITLE', "Le Directeur de l'Établissement"),
    'signataire_nom': os.environ.get('SCHOOL_SIGNER_NAME', 'M. Amadou TRAORÉ'),
}

# Application definition
INSTALLED_APPS = [
    'jazzmin',  # Thème moderne pour le panel d'administration Django
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # Fichiers statiques en production
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'smartPreschool.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'smartPreschool.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'fr-fr'
TIME_ZONE = 'Africa/Bamako'
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Sécurité HTTP renforcée automatiquement lorsque DEBUG=False en production
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# ==============================================================================
# CONFIGURATION DJANGO JAZZMIN (Interface d'administration modernisée)
# ==============================================================================
JAZZMIN_SETTINGS = {
    'site_title': 'smartPreschool — Administration',
    'site_header': 'smartPreschool',
    'site_brand': 'smartPreschool',
    'welcome_sign': "Bienvenue sur le portail d'administration smartPreschool",
    'copyright': 'TechnoLAB-ISTA — smartPreschool',
    'search_model': ['core.Eleve', 'core.Classe', 'core.Inscription'],
    'topmenu_links': [
        {'name': 'Accueil public', 'url': 'accueil', 'permissions': []},
        {'model': 'core.Inscription'},
        {'model': 'core.Classe'},
        {'model': 'core.Eleve'},
    ],
    'show_sidebar': True,
    'navigation_expanded': True,
    'icons': {
        'auth': 'fas fa-users-cog',
        'auth.user': 'fas fa-user',
        'auth.Group': 'fas fa-users',
        'core.AnneeScolaire': 'fas fa-calendar-alt',
        'core.Enseignant': 'fas fa-chalkboard-teacher',
        'core.Classe': 'fas fa-school',
        'core.Eleve': 'fas fa-user-graduate',
        'core.Inscription': 'fas fa-file-signature',
        'core.Matiere': 'fas fa-book-open',
        'core.Note': 'fas fa-clipboard-check',
    },
    'default_icon_parents': 'fas fa-folder',
    'default_icon_children': 'fas fa-circle',
    'related_modal_active': False,
    'use_google_fonts_cdn': True,
    'show_ui_builder': False,
}

JAZZMIN_UI_TWEAKS = {
    'theme': 'flatly',
    'navbar': 'navbar-dark bg-primary',
    'sidebar': 'sidebar-dark-primary',
    'accent': 'accent-primary',
    'brand_colour': 'navbar-primary',
    'button_classes': {
        'primary': 'btn-primary',
        'secondary': 'btn-secondary',
        'info': 'btn-info',
        'warning': 'btn-warning',
        'danger': 'btn-danger',
        'success': 'btn-success',
    },
}
