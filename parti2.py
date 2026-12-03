# ==============================================================================
# TP2 - PARTIE 2 : Projet Django `smartPreschool` (Django Jazzmin, génération
#                  de PDF officiels, QR Code de vérification, tests & déploiement)
# ==============================================================================
# Ce fichier centralise et démontre toutes les fonctionnalités de la Partie 2 :
#   - Architecture Django + thème Jazzmin (`TP2/smartPreschool/`)
#   - SOUS-PARTIE A : Génération d'attestation d'inscription (liste 1 ou N, édition)
#   - SOUS-PARTIE B : Génération de carte scolaire (8 par feuille, classe & élève)
#   - SOUS-PARTIE C : Génération de relevé de notes mensuel (moyenne, mention,
#                     signature de l'autorité signataire et QR Code vérifiable)
#   - SOUS-PARTIE D : Tests automatisés Django & préparation au déploiement gratuit
#
# Modes d'exécution :
#   python TP2/parti2.py             -> Exécute la démonstration complète (A, B, C)
#                                       puis lance les 15 tests automatisés Django (D).
#   python TP2/parti2.py --no-tests  -> Génère uniquement les PDF d'exemple (A, B, C).
#   python TP2/parti2.py --serve     -> Lance le serveur Django local (`runserver`)
#                                       avec l'interface d'administration Jazzmin.
# ==============================================================================

import os
import re
import sys

# ------------------------------------------------------------------------------
# Initialisation de l'environnement Django (`TP2/smartPreschool`)
# ------------------------------------------------------------------------------
DOSSIER_TP2 = os.path.dirname(os.path.abspath(__file__))
DOSSIER_DJANGO = os.path.join(DOSSIER_TP2, "smartPreschool")
DOSSIER_EXEMPLES_PDF = os.path.join(DOSSIER_TP2, "exemples_pdf")

if DOSSIER_DJANGO not in sys.path:
    sys.path.insert(0, DOSSIER_DJANGO)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smartPreschool.settings")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402

from core.models import (  # noqa: E402
    AnneeScolaire,
    Classe,
    Eleve,
    Enseignant,
    Inscription,
    Matiere,
    Note,
)
from core.pdf_utils import (  # noqa: E402
    calculer_statistiques_releve,
    construire_url_verification,
    formater_mois_fr,
    generer_attestations_pdf,
    generer_cartes_scolaires_pdf,
    generer_releves_notes_pdf,
    get_derniere_inscription,
    mois_disponibles_pour_inscriptions,
    notes_du_mois,
    verifier_token,
)


def compter_pages_pdf(pdf_bytes: bytes) -> int:
    """Retourne le nombre de pages d'un fichier PDF généré par ReportLab."""
    return len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))


def afficher_etat_base_peuplee():
    """Affiche un aperçu des données peuplées reprises du TP1."""
    print("\n--- Base de données peuplée `smartPreschool/db.sqlite3` ---")
    print(f"  * Années scolaires : {AnneeScolaire.objects.count()}")
    print(f"  * Enseignants      : {Enseignant.objects.count()}")
    print(f"  * Classes          : {Classe.objects.count()}")
    print(f"  * Élèves           : {Eleve.objects.count()}")
    print(f"  * Inscriptions     : {Inscription.objects.count()}")
    print(f"  * Matières         : {Matiere.objects.count()}")
    print(f"  * Notes            : {Note.objects.count()}")


# ==============================================================================
# SOUS-PARTIE A : Génération d'attestation d'inscription (PDF)
#   A.1 : Page de liste des inscriptions -> 1 inscription sélectionnée
#   A.2 : Page d'édition d'une inscription -> bouton dédié Jazzmin
#   A.3 : Page de liste des inscriptions -> plusieurs sélections (1 PDF multi-pages)
#
# Implémenté dans :
#   - smartPreschool/core/pdf_utils.py  (`generer_attestations_pdf`)
#   - smartPreschool/core/admin.py      (`InscriptionAdmin`)
#   - smartPreschool/core/templates/admin/core/inscription/change_form.html
# ==============================================================================

def demonstration_partie_A(inscriptions: list[Inscription]) -> None:
    print("\n=== SOUS-PARTIE A : Attestations d'inscription (PDF) ===")
    os.makedirs(DOSSIER_EXEMPLES_PDF, exist_ok=True)

    # A.1 & A.2 : Attestation individuelle (1 page)
    pdf_simple = generer_attestations_pdf([inscriptions[0]])
    chemin_simple = os.path.join(DOSSIER_EXEMPLES_PDF, "A1_A2_attestation_individuelle.pdf")
    with open(chemin_simple, "wb") as f:
        f.write(pdf_simple)
    print(f"  [A.1 / A.2] 1 attestation générée  -> {chemin_simple} ({compter_pages_pdf(pdf_simple)} page)")

    # A.3 : Attestations multiples en un seul PDF (page par page)
    selection_multi = inscriptions[:3]
    pdf_multi = generer_attestations_pdf(selection_multi)
    chemin_multi = os.path.join(DOSSIER_EXEMPLES_PDF, "A3_attestations_multiples.pdf")
    with open(chemin_multi, "wb") as f:
        f.write(pdf_multi)
    print(
        f"  [A.3]       {len(selection_multi)} attestations en lot -> {chemin_multi} "
        f"({compter_pages_pdf(pdf_multi)} pages)"
    )


# ==============================================================================
# SOUS-PARTIE B : Génération de carte scolaire (8 par feuille A4, PDF)
#   B.1 : Page de liste d'une classe -> cartes de tous les élèves (8 par feuille)
#   B.2 : Page d'édition d'une classe -> bouton dédié Jazzmin
#   B.3 : Page d'édition d'un élève -> carte basée sur sa DERNIÈRE inscription
#
# Implémenté dans :
#   - smartPreschool/core/pdf_utils.py  (`generer_cartes_scolaires_pdf`, `get_derniere_inscription`)
#   - smartPreschool/core/admin.py      (`ClasseAdmin`, `EleveAdmin`)
#   - smartPreschool/core/templates/admin/core/classe/change_form.html
#   - smartPreschool/core/templates/admin/core/eleve/change_form.html
# ==============================================================================

def demonstration_partie_B(classe: Classe, inscriptions: list[Inscription]) -> None:
    print("\n=== SOUS-PARTIE B : Cartes scolaires (8 par feuille A4 + QR Code) ===")
    os.makedirs(DOSSIER_EXEMPLES_PDF, exist_ok=True)

    # B.1 & B.2 : Toutes les cartes de la classe (8 cartes par feuille A4)
    pdf_classe = generer_cartes_scolaires_pdf(inscriptions)
    chemin_classe = os.path.join(DOSSIER_EXEMPLES_PDF, "B1_B2_cartes_classe_8parfeuille.pdf")
    with open(chemin_classe, "wb") as f:
        f.write(pdf_classe)
    print(
        f"  [B.1 / B.2] Classe '{classe}' ({len(inscriptions)} élèves) -> {chemin_classe} "
        f"({compter_pages_pdf(pdf_classe)} feuilles à 8 cartes/page)"
    )

    # B.3 : Carte scolaire d'un élève en considérant sa dernière inscription
    eleve = inscriptions[0].eleve
    derniere_insc = get_derniere_inscription(eleve)
    assert derniere_insc is not None
    pdf_eleve = generer_cartes_scolaires_pdf([derniere_insc])
    chemin_eleve = os.path.join(DOSSIER_EXEMPLES_PDF, "B3_carte_eleve_derniere_inscription.pdf")
    with open(chemin_eleve, "wb") as f:
        f.write(pdf_eleve)
    print(
        f"  [B.3]       Élève '{eleve}' (dernière inscription : {derniere_insc.classe}) -> "
        f"{chemin_eleve} ({compter_pages_pdf(pdf_eleve)} page)"
    )


# ==============================================================================
# SOUS-PARTIE C : Génération de relevé de notes mensuel (PDF + QR Code vérifiable)
#   C.1 : Page de liste d'une classe -> choix du mois -> relevés de toute la classe
#   C.2 : Page d'édition d'une classe -> bouton dédié -> choix du mois -> PDF
#   C.3 : Page d'édition d'un élève -> dernière inscription -> choix du mois -> PDF
#
# Chaque relevé intègre :
#   - Informations de l'établissement et de l'élève
#   - Mois concerné, liste des matières et notes associées
#   - Moyenne générale et mention
#   - Nom et signature (+ cachet) de l'autorité signataire
#   - QR Code renvoyant vers le lien public de vérification d'authenticité (HMAC)
#
# Implémenté dans :
#   - smartPreschool/core/pdf_utils.py  (`generer_releves_notes_pdf`, `construire_url_verification`)
#   - smartPreschool/core/views.py      (`verifier_releve`, `verifier_attestation`, `verifier_carte`)
#   - smartPreschool/core/admin.py      (`ClasseAdmin`, `EleveAdmin`)
#   - smartPreschool/core/templates/admin/core/choisir_mois_releve.html
# ==============================================================================

def demonstration_partie_C(classe: Classe, inscriptions: list[Inscription]) -> None:
    print("\n=== SOUS-PARTIE C : Relevés de notes mensuels (PDF + Vérification QR Code) ===")
    os.makedirs(DOSSIER_EXEMPLES_PDF, exist_ok=True)

    mois_dispos = mois_disponibles_pour_inscriptions(inscriptions)
    mois_cible = mois_dispos[0] if mois_dispos else "2025-12"

    # C.1 & C.2 : Relevés de tous les élèves de la classe pour le mois choisi
    pdf_classe = generer_releves_notes_pdf(inscriptions, mois_cible)
    chemin_classe = os.path.join(DOSSIER_EXEMPLES_PDF, f"C1_C2_releves_classe_{mois_cible}.pdf")
    with open(chemin_classe, "wb") as f:
        f.write(pdf_classe)
    print(
        f"  [C.1 / C.2] Classe '{classe}' ({formater_mois_fr(mois_cible)}) -> {chemin_classe} "
        f"({compter_pages_pdf(pdf_classe)} pages)"
    )

    # C.3 : Relevé d'un élève sur sa dernière inscription + vérification du lien QR Code
    eleve = inscriptions[0].eleve
    derniere_insc = get_derniere_inscription(eleve)
    assert derniere_insc is not None
    notes, moyenne, mention = calculer_statistiques_releve(notes_du_mois(derniere_insc, mois_cible))
    pdf_eleve = generer_releves_notes_pdf([derniere_insc], mois_cible)
    chemin_eleve = os.path.join(DOSSIER_EXEMPLES_PDF, f"C3_releve_eleve_{eleve.matricule}_{mois_cible}.pdf")
    with open(chemin_eleve, "wb") as f:
        f.write(pdf_eleve)

    url_verif, token = construire_url_verification(None, "releve", derniere_insc.pk, extra=mois_cible)
    est_authentique = verifier_token("releve", derniere_insc.pk, token, extra=mois_cible)

    print(
        f"  [C.3]       Élève '{eleve}' ({len(notes)} notes, moyenne={moyenne}/20, mention='{mention}') -> "
        f"{chemin_eleve}"
    )
    print(f"              Lien encodé dans le QR Code : {url_verif}")
    print(f"              Vérification HMAC-SHA256    : {'AUTHENTIQUE' if est_authentique else 'INVALIDE'}")


# ==============================================================================
# SOUS-PARTIE D : Tests automatisés Django & Déploiement sur hébergeur gratuit
#   - Suite de 15 tests dans : smartPreschool/core/tests.py
#   - Fichiers de déploiement gratuit (Render.com / PythonAnywhere) :
#     requirements.txt, Procfile, build.sh, render.yaml, WhiteNoise + collectstatic
# ==============================================================================

SYNTHESE_DEPLOIEMENT_DJANGO = """
=== SOUS-PARTIE D : Tests Django & Déploiement sur hébergeur gratuit ===

1. Tests automatisés Django (`core/tests.py`) :
   - Base isolée en mémoire créée par `django.test.TestCase`.
   - Simulation d'un administrateur connecté avec `django.test.Client`.
   - Vérification de toutes les actions/boutons Admin (A.1 à C.3), du nombre exact
     de pages PDF générées et des pages publiques de vérification QR Code.

2. Préparation au déploiement gratuit (Render.com ou PythonAnywhere) :
   - `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY` et `DJANGO_ALLOWED_HOSTS` via variables d'env.
   - Serveur WSGI `gunicorn` (`Procfile`) + fichiers statiques Jazzmin via `WhiteNoise`.
   - Guide complet pas-à-pas disponible dans `TP2/README.md`.
"""


def demonstration_partie_D(lancer_tests=True):
    print(SYNTHESE_DEPLOIEMENT_DJANGO)
    fichiers_deploiement = ["requirements.txt", "Procfile", "build.sh", "render.yaml"]
    for nom in fichiers_deploiement:
        chemin = os.path.join(DOSSIER_DJANGO, nom)
        statut = "OK" if os.path.exists(chemin) else "ABSENT"
        print(f"  [{statut}] {chemin}")

    if lancer_tests:
        print("\n--- Exécution de la suite de 15 tests automatisés Django (`core/tests.py`) ---")
        call_command("test", "core", verbosity=2)


# ==============================================================================
# POINT D'ENTRÉE PRINCIPAL
# ==============================================================================

if __name__ == "__main__":
    if "--serve" in sys.argv:
        print("Démarrage du serveur Django `smartPreschool` (Admin Jazzmin : http://127.0.0.1:8000/admin/)")
        print("Identifiants admin par défaut : admin / admin123")
        call_command("runserver", "127.0.0.1:8000")
    else:
        print("======================================================================")
        print("  TP2 — PARTIE 2 : smartPreschool (Jazzmin, PDF officiels, QR & Tests)")
        print("======================================================================")
        afficher_etat_base_peuplee()

        classe_demo = (
            Classe.objects.select_related("annee_scolaire", "enseignant")
            .filter(annee_scolaire__libelle="2025-2026")
            .first()
        )
        assert classe_demo is not None, "Aucune classe trouvée pour l'année scolaire 2025-2026."
        inscriptions_demo = list(
            Inscription.objects.select_related(
                "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
            )
            .filter(classe=classe_demo)
            .order_by("eleve__nom", "eleve__prenom")
        )

        demonstration_partie_A(inscriptions_demo)
        demonstration_partie_B(classe_demo, inscriptions_demo)
        demonstration_partie_C(classe_demo, inscriptions_demo)
        demonstration_partie_D(lancer_tests=("--no-tests" not in sys.argv))

        print("\nAstuces d'utilisation :")
        print("  - Lancer le site web + Admin Jazzmin : python TP2/parti2.py --serve")
        print("  - Générer uniquement les PDF d'exemple : python TP2/parti2.py --no-tests")
