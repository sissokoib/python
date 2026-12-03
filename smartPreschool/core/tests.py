"""
Suite de tests automatisés Django pour smartPreschool (TP2 - Partie 2).

Vérifie :
- Les calculs métier (moyenne, mention, dernière inscription, signatures HMAC)
- La génération des fichiers PDF (en-tête %PDF et nombre exact de pages :
  attestations 1/N pages, cartes scolaires 8 par feuille, relevés de notes mensuels)
- L'intégration complète au panel d'administration Django/Jazzmin :
  A.1, A.2, A.3 (Attestations d'inscription)
  B.1, B.2, B.3 (Cartes scolaires)
  C.1, C.2, C.3 (Relevés de notes mensuels)
- Les pages publiques d'accueil et de vérification d'authenticité QR Code (valide & falsifié).
"""

import re
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    AnneeScolaire,
    Classe,
    Eleve,
    Enseignant,
    Inscription,
    Matiere,
    Note,
)
from .pdf_utils import (
    calculer_mention,
    formater_mois_fr,
    generer_attestations_pdf,
    generer_cartes_scolaires_pdf,
    generer_releves_notes_pdf,
    generer_token_verification,
    get_derniere_inscription,
    verifier_token,
)


def compter_pages_pdf(pdf_bytes):
    """Compte le nombre de pages dans un PDF généré par ReportLab."""
    return len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))


class SmartPreschoolTP2Tests(TestCase):
    """Tests complets des fonctionnalités PDF, Admin Jazzmin et vérification QR."""

    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin_test",
            email="admin@smartpreschool.ml",
            password="PasswordTest123!",
        )
        self.client = Client()
        self.client.force_login(self.admin_user)

        # Deux années scolaires pour vérifier la détection de la "dernière inscription"
        self.annee_2024 = AnneeScolaire.objects.create(
            libelle="2024-2025",
            date_debut=date(2024, 10, 1),
            date_fin=date(2025, 7, 31),
        )
        self.annee_2025 = AnneeScolaire.objects.create(
            libelle="2025-2026",
            date_debut=date(2025, 10, 1),
            date_fin=date(2026, 7, 31),
        )

        self.enseignant = Enseignant.objects.create(
            matricule="ENS01",
            nom="Diallo",
            prenom="Mamadou",
            telephone="70112233",
        )

        self.classe_ancienne = Classe.objects.create(
            niveau=1,
            nom="1e année",
            annee_scolaire=self.annee_2024,
            enseignant=self.enseignant,
        )
        self.classe_actuelle = Classe.objects.create(
            niveau=2,
            nom="2e année",
            annee_scolaire=self.annee_2025,
            enseignant=self.enseignant,
        )

        self.mat_fra = Matiere.objects.create(code="FRA", libelle="Français")
        self.mat_mat = Matiere.objects.create(code="MAT", libelle="Mathématiques")

        # Création de 9 élèves dans classe_actuelle (pour vérifier la pagination 8 cartes/feuille -> 2 pages)
        self.eleves = []
        self.inscriptions = []
        for i in range(1, 10):
            eleve = Eleve.objects.create(
                matricule=f"SP000{i}",
                nom=f"Traore{i}",
                prenom=f"Aminata{i}",
                date_naissance=date(2016, 5, i),
                sexe="F" if i % 2 == 0 else "M",
            )
            self.eleves.append(eleve)
            insc = Inscription.objects.create(
                eleve=eleve,
                classe=self.classe_actuelle,
                date_inscription=date(2025, 10, 5),
                statut="Validée",
            )
            self.inscriptions.append(insc)

            Note.objects.create(
                inscription=insc,
                matiere=self.mat_fra,
                evaluation="Composition 1",
                date_evaluation=date(2025, 12, 11),
                valeur=Decimal("15.00"),
            )
            Note.objects.create(
                inscription=insc,
                matiere=self.mat_mat,
                evaluation="Composition 1",
                date_evaluation=date(2025, 12, 12),
                valeur=Decimal("17.00"),
            )

        # Inscription plus ancienne pour le 1er élève afin de tester get_derniere_inscription
        self.ancienne_inscription = Inscription.objects.create(
            eleve=self.eleves[0],
            classe=self.classe_ancienne,
            date_inscription=date(2024, 10, 5),
            statut="Validée",
        )

    # --- Tests des fonctions utilitaires ---

    def test_calculer_mention_et_formater_mois(self):
        self.assertEqual(calculer_mention(17.5), "Très Bien")
        self.assertEqual(calculer_mention(14.5), "Bien")
        self.assertEqual(calculer_mention(12.0), "Assez Bien")
        self.assertEqual(calculer_mention(10.0), "Passable")
        self.assertEqual(calculer_mention(8.5), "Insuffisant")
        self.assertEqual(formater_mois_fr("2025-12"), "Décembre 2025")

    def test_derniere_inscription_selectionne_annee_plus_recente(self):
        derniere = get_derniere_inscription(self.eleves[0])
        self.assertEqual(derniere.pk, self.inscriptions[0].pk)
        self.assertEqual(derniere.classe.annee_scolaire.libelle, "2025-2026")

    def test_token_verification_hmac(self):
        token = generer_token_verification("releve", self.inscriptions[0].pk, extra="2025-12")
        self.assertTrue(verifier_token("releve", self.inscriptions[0].pk, token, extra="2025-12"))
        self.assertFalse(verifier_token("releve", self.inscriptions[0].pk, "FAUXTOKEN123456", extra="2025-12"))
        self.assertFalse(verifier_token("releve", self.inscriptions[0].pk, token, extra="2026-03"))

    # --- Tests directs de génération PDF ---

    def test_pdf_attestations_simple_et_multiple(self):
        pdf_un = generer_attestations_pdf([self.inscriptions[0]])
        self.assertTrue(pdf_un.startswith(b"%PDF-"))
        self.assertEqual(compter_pages_pdf(pdf_un), 1)

        pdf_trois = generer_attestations_pdf(self.inscriptions[:3])
        self.assertTrue(pdf_trois.startswith(b"%PDF-"))
        self.assertEqual(compter_pages_pdf(pdf_trois), 3)

    def test_pdf_cartes_scolaires_huit_par_feuille(self):
        # 8 élèves -> exactement 1 feuille A4
        pdf_8 = generer_cartes_scolaires_pdf(self.inscriptions[:8])
        self.assertTrue(pdf_8.startswith(b"%PDF-"))
        self.assertEqual(compter_pages_pdf(pdf_8), 1)

        # 9 élèves -> exactement 2 feuilles A4 (8 + 1)
        pdf_9 = generer_cartes_scolaires_pdf(self.inscriptions)
        self.assertTrue(pdf_9.startswith(b"%PDF-"))
        self.assertEqual(compter_pages_pdf(pdf_9), 2)

    def test_pdf_releves_notes_mensuels(self):
        pdf_classe = generer_releves_notes_pdf(self.inscriptions[:4], "2025-12")
        self.assertTrue(pdf_classe.startswith(b"%PDF-"))
        self.assertEqual(compter_pages_pdf(pdf_classe), 4)

    # --- Tests Partie 2.A : Attestations dans Django Admin ---

    def test_admin_A1_et_A3_action_liste_inscriptions_une_et_plusieurs(self):
        url_liste = reverse("admin:core_inscription_changelist")

        # A.1 : 1 inscription sélectionnée
        resp1 = self.client.post(
            url_liste,
            {
                "action": "action_generer_attestations_pdf",
                "_selected_action": [str(self.inscriptions[0].pk)],
            },
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp1.content), 1)

        # A.3 : 3 inscriptions sélectionnées -> 1 PDF multi-pages (3 pages)
        resp3 = self.client.post(
            url_liste,
            {
                "action": "action_generer_attestations_pdf",
                "_selected_action": [str(i.pk) for i in self.inscriptions[:3]],
            },
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(resp3["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp3.content), 3)

    def test_admin_A2_page_edition_inscription_bouton_et_pdf(self):
        insc = self.inscriptions[0]
        resp_edit = self.client.get(reverse("admin:core_inscription_change", args=[insc.pk]))
        self.assertEqual(resp_edit.status_code, 200)
        url_pdf = reverse("admin:core_inscription_attestation_pdf", args=[insc.pk])
        self.assertContains(resp_edit, url_pdf)

        resp_pdf = self.client.get(url_pdf)
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp_pdf.content), 1)

    # --- Tests Partie 2.B : Cartes scolaires dans Django Admin ---

    def test_admin_B1_action_liste_classe_cartes_pdf(self):
        url_liste = reverse("admin:core_classe_changelist")
        resp = self.client.post(
            url_liste,
            {
                "action": "action_generer_cartes_scolaires_pdf",
                "_selected_action": [str(self.classe_actuelle.pk)],
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp.content), 2)  # 9 élèves -> 2 feuilles (8 + 1)

    def test_admin_B2_page_edition_classe_cartes_pdf(self):
        resp_edit = self.client.get(reverse("admin:core_classe_change", args=[self.classe_actuelle.pk]))
        self.assertEqual(resp_edit.status_code, 200)
        url_cartes = reverse("admin:core_classe_cartes_pdf", args=[self.classe_actuelle.pk])
        self.assertContains(resp_edit, url_cartes)

        resp_pdf = self.client.get(url_cartes)
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf["Content-Type"], "application/pdf")

    def test_admin_B3_page_edition_eleve_carte_derniere_inscription(self):
        eleve = self.eleves[0]
        resp_edit = self.client.get(reverse("admin:core_eleve_change", args=[eleve.pk]))
        self.assertEqual(resp_edit.status_code, 200)
        url_carte = reverse("admin:core_eleve_carte_pdf", args=[eleve.pk])
        self.assertContains(resp_edit, url_carte)

        resp_pdf = self.client.get(url_carte)
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf["Content-Type"], "application/pdf")
        self.assertIn("2025-2026", resp_pdf["Content-Disposition"])

    # --- Tests Partie 2.C : Relevés de notes mensuels dans Django Admin ---

    def test_admin_C1_action_liste_classe_releves_mensuels(self):
        url_liste = reverse("admin:core_classe_changelist")
        resp_redirect = self.client.post(
            url_liste,
            {
                "action": "action_generer_releves_notes_pdf",
                "_selected_action": [str(self.classe_actuelle.pk)],
            },
        )
        self.assertEqual(resp_redirect.status_code, 302)

        # Page de sélection du mois
        resp_form = self.client.get(resp_redirect.url)
        self.assertEqual(resp_form.status_code, 200)
        self.assertContains(resp_form, "Décembre 2025")

        # Soumission du mois -> PDF 9 pages (1 par élève)
        resp_pdf = self.client.post(resp_redirect.url, {"mois": "2025-12"})
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp_pdf.content), 9)

    def test_admin_C2_page_edition_classe_releves_pdf(self):
        url_releves = reverse("admin:core_classe_releves_pdf", args=[self.classe_actuelle.pk])
        resp_form = self.client.get(url_releves)
        self.assertEqual(resp_form.status_code, 200)
        self.assertContains(resp_form, "Décembre 2025")

        resp_pdf = self.client.post(url_releves, {"mois": "2025-12"})
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp_pdf.content), 9)

    def test_admin_C3_page_edition_eleve_releve_derniere_inscription(self):
        eleve = self.eleves[0]
        url_releve = reverse("admin:core_eleve_releve_pdf", args=[eleve.pk])
        resp_form = self.client.get(url_releve)
        self.assertEqual(resp_form.status_code, 200)
        self.assertContains(resp_form, "2025-2026")

        resp_pdf = self.client.post(url_releve, {"mois": "2025-12"})
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf["Content-Type"], "application/pdf")
        self.assertEqual(compter_pages_pdf(resp_pdf.content), 1)

    # --- Tests des pages publiques & vérification QR Code ---

    def test_accueil_et_verification_qr_authentique_et_invalide(self):
        client_public = Client()
        resp_home = client_public.get(reverse("accueil"))
        self.assertEqual(resp_home.status_code, 200)
        self.assertContains(resp_home, "SMARTPRESCHOOL")

        insc = self.inscriptions[0]
        token_ok = generer_token_verification("releve", insc.pk, extra="2025-12")
        url_ok = reverse("verifier_releve", args=[insc.pk, "2025-12", token_ok])
        resp_ok = client_public.get(url_ok)
        self.assertEqual(resp_ok.status_code, 200)
        self.assertContains(resp_ok, "DOCUMENT AUTHENTIQUE VÉRIFIÉ")
        self.assertContains(resp_ok, "16,00")  # (15 + 17) / 2 = 16,00 (format FR)
        self.assertContains(resp_ok, "Très Bien")

        url_ko = reverse("verifier_releve", args=[insc.pk, "2025-12", "MAUVAISTOKEN"])
        resp_ko = client_public.get(url_ko)
        self.assertEqual(resp_ko.status_code, 200)
        self.assertContains(resp_ko, "DOCUMENT NON VALIDE")
