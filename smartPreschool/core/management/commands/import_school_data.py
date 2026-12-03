# ==============================================================================
# PARTIE 3 - QUESTIONS 2 & 3 :
# Commande Django personnalisée :
#   python manage.py import_school_data chemin/vers/smartPreschool_data.xlsx
#
# - Lit le fichier Excel fourni (smartPreschool_data.xlsx).
# - Enregistre les données via l'ORM Django en respectant les relations.
# - Utilise update_or_create pour éviter tout doublon lors d'exécutions répétées.
# - Signale de manière explicite les erreurs rencontrées ligne par ligne.
# - Vérifie l'intégrité en comparant les nombres d'enregistrements dans le
#   fichier Excel et dans la base de données.
# ==============================================================================

import os
from datetime import datetime, date
from decimal import Decimal
import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from core.models import (
    AnneeScolaire,
    Enseignant,
    Classe,
    Eleve,
    Inscription,
    Matiere,
    Note,
)


def convertir_date(valeur):
    """Convertit une cellule Excel (date, datetime ou chaîne) en objet date Python."""
    if valeur is None or str(valeur).strip() == "":
        raise ValueError("Date manquante ou vide.")
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(texte, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Format de date invalide : '{valeur}'.")


def lire_feuille_excel(classeur, nom_feuille):
    """
    Lit une feuille du fichier Excel et retourne une liste de tuples :
    (numero_ligne_excel, dictionnaire_de_la_ligne).
    """
    if nom_feuille not in classeur.sheetnames:
        return []
    feuille = classeur[nom_feuille]
    lignes = list(feuille.iter_rows(values_only=True))
    if not lignes:
        return []

    colonnes = [str(c).strip() if c is not None else "" for c in lignes[0]]
    resultats = []
    for num_ligne, valeurs in enumerate(lignes[1:], start=2):
        if all(v is None or str(v).strip() == "" for v in valeurs):
            continue
        dico = {}
        for i in range(len(colonnes)):
            if colonnes[i]:
                dico[colonnes[i]] = valeurs[i] if i < len(valeurs) else None
        resultats.append((num_ligne, dico))
    return resultats


class Command(BaseCommand):
    help = "Importe les données historiques de l'école primaire depuis smartPreschool_data.xlsx"

    def add_arguments(self, parser):
        parser.add_argument(
            "excel_file",
            type=str,
            help="Chemin vers le fichier Excel (.xlsx) contenant les données historiques"
        )

    def handle(self, *args, **options):
        chemin_fichier = options["excel_file"]

        if not os.path.exists(chemin_fichier):
            raise CommandError(f"ERREUR : Le fichier '{chemin_fichier}' est introuvable.")

        try:
            classeur = openpyxl.load_workbook(chemin_fichier, read_only=True)
        except Exception as e:
            raise CommandError(f"ERREUR : Impossible d'ouvrir le fichier Excel '{chemin_fichier}' : {e}")

        self.stdout.write(self.style.NOTICE(f"--- Début de l'importation depuis : {chemin_fichier} ---"))

        nb_lignes_excel = {
            "AnneeScolaire": 0,
            "Enseignant": 0,
            "Classe": 0,
            "Eleve": 0,
            "Inscription": 0,
            "Matiere": 0,
            "Note": 0,
        }
        erreurs = []

        # ----------------------------------------------------------------------
        # 1. Feuille "AnneesScolaires" : (id, libelle, date_debut, date_fin)
        # ----------------------------------------------------------------------
        lignes_annees = lire_feuille_excel(classeur, "AnneesScolaires")
        nb_lignes_excel["AnneeScolaire"] = len(lignes_annees)
        with transaction.atomic():
            for num_ligne, row in lignes_annees:
                try:
                    id_val = int(row["id"])
                    libelle = str(row["libelle"]).strip()
                    d_debut = convertir_date(row["date_debut"])
                    d_fin = convertir_date(row["date_fin"])

                    AnneeScolaire.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "libelle": libelle,
                            "date_debut": d_debut,
                            "date_fin": d_fin,
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille AnneesScolaires - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        # ----------------------------------------------------------------------
        # 2. Feuille "Enseignants" : (id, matricule, nom, prenom, telephone)
        # ----------------------------------------------------------------------
        lignes_enseignants = lire_feuille_excel(classeur, "Enseignants")
        nb_lignes_excel["Enseignant"] = len(lignes_enseignants)
        with transaction.atomic():
            for num_ligne, row in lignes_enseignants:
                try:
                    id_val = int(row["id"])
                    matricule = str(row["matricule"]).strip()
                    nom = str(row["nom"]).strip()
                    prenom = str(row["prenom"]).strip()
                    telephone = str(row["telephone"]).strip()

                    Enseignant.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "matricule": matricule,
                            "nom": nom,
                            "prenom": prenom,
                            "telephone": telephone,
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille Enseignants - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        # Dictionnaires de vérification des clés étrangères pour Classe
        annees_existantes = {a.id: a for a in AnneeScolaire.objects.all()}
        enseignants_existants = {e.id: e for e in Enseignant.objects.all()}

        # ----------------------------------------------------------------------
        # 3. Feuille "Classes" : (id, annee_scolaire_id, niveau, nom, enseignant_id)
        # ----------------------------------------------------------------------
        lignes_classes = lire_feuille_excel(classeur, "Classes")
        nb_lignes_excel["Classe"] = len(lignes_classes)
        with transaction.atomic():
            for num_ligne, row in lignes_classes:
                try:
                    id_val = int(row["id"])
                    annee_id = int(row["annee_scolaire_id"])
                    niveau = int(row["niveau"])
                    nom_classe = str(row["nom"]).strip()
                    ens_id = int(row["enseignant_id"]) if row.get("enseignant_id") is not None else None

                    if annee_id not in annees_existantes:
                        raise ValueError(f"AnneeScolaire id={annee_id} introuvable.")
                    if ens_id is not None and ens_id not in enseignants_existants:
                        raise ValueError(f"Enseignant id={ens_id} introuvable.")

                    Classe.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "niveau": niveau,
                            "nom": nom_classe,
                            "annee_scolaire": annees_existantes[annee_id],
                            "enseignant": enseignants_existants.get(ens_id),
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille Classes - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        # ----------------------------------------------------------------------
        # 4. Feuille "Eleves" : (id, matricule, nom, prenom, date_naissance, sexe)
        # ----------------------------------------------------------------------
        lignes_eleves = lire_feuille_excel(classeur, "Eleves")
        nb_lignes_excel["Eleve"] = len(lignes_eleves)
        with transaction.atomic():
            for num_ligne, row in lignes_eleves:
                try:
                    id_val = int(row["id"])
                    matricule = str(row["matricule"]).strip()
                    nom = str(row["nom"]).strip()
                    prenom = str(row["prenom"]).strip()
                    date_naiss = convertir_date(row["date_naissance"])
                    sexe = str(row["sexe"]).strip()

                    Eleve.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "matricule": matricule,
                            "nom": nom,
                            "prenom": prenom,
                            "date_naissance": date_naiss,
                            "sexe": sexe,
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille Eleves - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        eleves_existants = {el.id: el for el in Eleve.objects.all()}
        classes_existantes = {c.id: c for c in Classe.objects.all()}

        # ----------------------------------------------------------------------
        # 5. Feuille "Inscriptions" : (id, eleve_id, classe_id, date_inscription, statut)
        # ----------------------------------------------------------------------
        lignes_inscriptions = lire_feuille_excel(classeur, "Inscriptions")
        nb_lignes_excel["Inscription"] = len(lignes_inscriptions)
        with transaction.atomic():
            for num_ligne, row in lignes_inscriptions:
                try:
                    id_val = int(row["id"])
                    eleve_id = int(row["eleve_id"])
                    classe_id = int(row["classe_id"])
                    date_insc = convertir_date(row["date_inscription"])
                    statut = str(row["statut"]).strip()

                    if eleve_id not in eleves_existants:
                        raise ValueError(f"Eleve id={eleve_id} introuvable.")
                    if classe_id not in classes_existantes:
                        raise ValueError(f"Classe id={classe_id} introuvable.")

                    Inscription.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "eleve": eleves_existants[eleve_id],
                            "classe": classes_existantes[classe_id],
                            "date_inscription": date_insc,
                            "statut": statut,
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille Inscriptions - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        # ----------------------------------------------------------------------
        # 6. Feuille "Matieres" : (id, code, libelle)
        # ----------------------------------------------------------------------
        lignes_matieres = lire_feuille_excel(classeur, "Matieres")
        nb_lignes_excel["Matiere"] = len(lignes_matieres)
        with transaction.atomic():
            for num_ligne, row in lignes_matieres:
                try:
                    id_val = int(row["id"])
                    code = str(row["code"]).strip()
                    libelle = str(row["libelle"]).strip()

                    Matiere.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "code": code,
                            "libelle": libelle,
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille Matieres - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        inscriptions_existantes = {i.id: i for i in Inscription.objects.all()}
        matieres_existantes = {m.id: m for m in Matiere.objects.all()}

        # ----------------------------------------------------------------------
        # 7. Feuille "Notes" : (id, inscription_id, matiere_id, evaluation, date_evaluation, valeur)
        # ----------------------------------------------------------------------
        lignes_notes = lire_feuille_excel(classeur, "Notes")
        nb_lignes_excel["Note"] = len(lignes_notes)
        with transaction.atomic():
            for num_ligne, row in lignes_notes:
                try:
                    id_val = int(row["id"])
                    insc_id = int(row["inscription_id"])
                    mat_id = int(row["matiere_id"])
                    evaluation = str(row["evaluation"]).strip()
                    date_eval = convertir_date(row["date_evaluation"])
                    valeur_note = Decimal(str(row["valeur"]).replace(",", "."))

                    if insc_id not in inscriptions_existantes:
                        raise ValueError(f"Inscription id={insc_id} introuvable.")
                    if mat_id not in matieres_existantes:
                        raise ValueError(f"Matiere id={mat_id} introuvable.")

                    Note.objects.update_or_create(
                        id=id_val,
                        defaults={
                            "inscription": inscriptions_existantes[insc_id],
                            "matiere": matieres_existantes[mat_id],
                            "evaluation": evaluation,
                            "date_evaluation": date_eval,
                            "valeur": valeur_note,
                        }
                    )
                except Exception as e:
                    msg = f"[Feuille Notes - Ligne {num_ligne}] Erreur : {e}"
                    erreurs.append(msg)
                    self.stdout.write(self.style.ERROR(msg))

        classeur.close()

        # ----------------------------------------------------------------------
        # QUESTION 3 : Vérification de l'intégrité des données importées
        # ----------------------------------------------------------------------
        self.stdout.write("\n=================================================================")
        self.stdout.write("QUESTION 3 : VÉRIFICATION DE L'INTÉGRITÉ (EXCEL vs BASE DE DONNÉES)")
        self.stdout.write("=================================================================")

        comparaisons = [
            ("AnneeScolaire", nb_lignes_excel["AnneeScolaire"], AnneeScolaire.objects.count()),
            ("Enseignant", nb_lignes_excel["Enseignant"], Enseignant.objects.count()),
            ("Classe", nb_lignes_excel["Classe"], Classe.objects.count()),
            ("Eleve", nb_lignes_excel["Eleve"], Eleve.objects.count()),
            ("Inscription", nb_lignes_excel["Inscription"], Inscription.objects.count()),
            ("Matiere", nb_lignes_excel["Matiere"], Matiere.objects.count()),
            ("Note", nb_lignes_excel["Note"], Note.objects.count()),
        ]

        integrite_ok = True
        for modele, nb_ex, nb_bd in comparaisons:
            statut = "OK (Intègre, 0 doublon)" if nb_ex == nb_bd else "ÉCART DÉTECTÉ"
            if nb_ex != nb_bd:
                integrite_ok = False
            self.stdout.write(
                f" - Table {modele:<15} | Fichier Excel : {nb_ex:<6} | Base Django : {nb_bd:<6} --> {statut}"
            )

        self.stdout.write("-----------------------------------------------------------------")
        self.stdout.write(f"Nombre d'erreurs rencontrées pendant l'importation : {len(erreurs)}")
        if integrite_ok:
            self.stdout.write(
                self.style.SUCCESS("RÉSULTAT : Intégrité 100% vérifiée entre smartPreschool_data.xlsx et la BD Django !")
            )
        else:
            self.stdout.write(
                self.style.ERROR("RÉSULTAT : Un écart existe entre le fichier Excel et la BD Django.")
            )
