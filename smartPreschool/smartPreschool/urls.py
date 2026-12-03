"""
Configuration des URLs de smartPreschool (TP2 - Partie 2).
Inclut le panel d'administration Jazzmin et les endpoints publics de vérification QR Code.
"""

from django.contrib import admin
from django.urls import path

from core import views

urlpatterns = [
    path('', views.accueil, name='accueil'),
    path('admin/', admin.site.urls),
    path(
        'verifier/attestation/<int:inscription_id>/<str:token>/',
        views.verifier_attestation,
        name='verifier_attestation',
    ),
    path(
        'verifier/carte/<int:inscription_id>/<str:token>/',
        views.verifier_carte,
        name='verifier_carte',
    ),
    path(
        'verifier/releve/<int:inscription_id>/<str:mois>/<str:token>/',
        views.verifier_releve,
        name='verifier_releve',
    ),
]
