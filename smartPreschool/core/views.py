"""
Vues publiques de smartPreschool :
- Page d'accueil avec statistiques rapides et lien vers l'administration
- Pages de vérification d'authenticité accessibles en scannant les QR Codes
  imprimés sur les relevés de notes, attestations d'inscription et cartes scolaires.
"""

from django.shortcuts import get_object_or_404, render

from .models import AnneeScolaire, Classe, Eleve, Inscription, Note
from .pdf_utils import (
    calculer_statistiques_releve,
    formater_mois_fr,
    get_school_info,
    notes_du_mois,
    verifier_token,
)


def accueil(request):
    """Page d'accueil publique du portail smartPreschool."""
    contexte = {
        "school": get_school_info(),
        "stats": {
            "annees": AnneeScolaire.objects.count(),
            "classes": Classe.objects.count(),
            "eleves": Eleve.objects.count(),
            "inscriptions": Inscription.objects.count(),
            "notes": Note.objects.count(),
        },
    }
    return render(request, "core/accueil.html", contexte)


def verifier_attestation(request, inscription_id, token):
    """Vérifie l'authenticité d'une attestation d'inscription via son QR Code."""
    inscription = get_object_or_404(
        Inscription.objects.select_related(
            "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
        ),
        pk=inscription_id,
    )
    est_valide = verifier_token("attestation", inscription.id, token)
    return render(
        request,
        "core/verification_document.html",
        {
            "school": get_school_info(),
            "type_doc": "Attestation d'inscription et de scolarité",
            "est_valide": est_valide,
            "token": token,
            "inscription": inscription,
        },
    )


def verifier_carte(request, inscription_id, token):
    """Vérifie l'authenticité d'une carte scolaire via son QR Code."""
    inscription = get_object_or_404(
        Inscription.objects.select_related(
            "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
        ),
        pk=inscription_id,
    )
    est_valide = verifier_token("carte", inscription.id, token)
    return render(
        request,
        "core/verification_document.html",
        {
            "school": get_school_info(),
            "type_doc": "Carte d'identité scolaire",
            "est_valide": est_valide,
            "token": token,
            "inscription": inscription,
        },
    )


def verifier_releve(request, inscription_id, mois, token):
    """Vérifie l'authenticité d'un relevé de notes mensuel via son QR Code."""
    inscription = get_object_or_404(
        Inscription.objects.select_related(
            "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
        ),
        pk=inscription_id,
    )
    est_valide = verifier_token("releve", inscription.id, token, extra=mois)
    notes, moyenne, mention = calculer_statistiques_releve(notes_du_mois(inscription, mois))
    return render(
        request,
        "core/verification_document.html",
        {
            "school": get_school_info(),
            "type_doc": f"Relevé de notes — {formater_mois_fr(mois)}",
            "est_valide": est_valide,
            "token": token,
            "inscription": inscription,
            "mois_libelle": formater_mois_fr(mois),
            "notes": notes,
            "moyenne": moyenne,
            "mention": mention,
            "est_releve": True,
        },
    )
