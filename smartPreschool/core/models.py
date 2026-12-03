from django.db import models

# ==============================================================================
# PARTIE 3 - QUESTION 1 : Modèles Django correspondant au diagramme de classes
# ==============================================================================

# 1. Classe AnneeScolaire
#    Attributs : id (int), libelle (str), date_debut (date), date_fin (date)
class AnneeScolaire(models.Model):
    libelle = models.CharField(max_length=50, unique=True)
    date_debut = models.DateField()
    date_fin = models.DateField()

    objects = models.Manager()

    def __str__(self):
        return self.libelle


# 2. Classe Enseignant
#    Attributs : id (int), matricule (str), nom (str), prenom (str), telephone (str)
class Enseignant(models.Model):
    matricule = models.CharField(max_length=50, unique=True)
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100)
    telephone = models.CharField(max_length=30)

    objects = models.Manager()

    def __str__(self):
        return f"{self.matricule} - {self.nom} {self.prenom}"


# 3. Classe Classe
#    Attributs : id (int), niveau (int), nom (str)
#    Relations entrantes sur le diagramme :
#    - AnneeScolaire (1) --- comprend ---> (6) Classe
#    - Enseignant (1) --- prend en charge ---> (0..*) Classe
class Classe(models.Model):
    niveau = models.IntegerField()
    nom = models.CharField(max_length=100)
    annee_scolaire = models.ForeignKey(
        AnneeScolaire,
        on_delete=models.CASCADE,
        related_name="classes",
    )
    enseignant = models.ForeignKey(
        Enseignant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="classes",
    )

    objects = models.Manager()

    class Meta:
        # Évite d'avoir deux fois la même classe dans la même année scolaire
        unique_together = ("nom", "annee_scolaire")

    def __str__(self):
        return f"{self.nom} ({self.annee_scolaire.libelle})"


# 4. Classe Eleve
#    Attributs : id (int), matricule (str), nom (str), prenom (str),
#                date_naissance (date), sexe (str)
class Eleve(models.Model):
    matricule = models.CharField(max_length=50, unique=True)
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100)
    date_naissance = models.DateField()
    sexe = models.CharField(max_length=10)

    objects = models.Manager()

    def __str__(self):
        return f"{self.matricule} - {self.nom} {self.prenom}"


# 5. Classe Inscription
#    Attributs : id (int), date_inscription (date), statut (str)
#    Relations entrantes sur le diagramme :
#    - Classe (1) --- accueille ---> (0..*) Inscription
#    - Eleve (1) --- possède ---> (0..*) Inscription
class Inscription(models.Model):
    date_inscription = models.DateField()
    statut = models.CharField(max_length=50)
    classe = models.ForeignKey(
        Classe,
        on_delete=models.CASCADE,
        related_name="inscriptions",
    )
    eleve = models.ForeignKey(
        Eleve,
        on_delete=models.CASCADE,
        related_name="inscriptions",
    )

    objects = models.Manager()

    class Meta:
        # Un élève n'est inscrit qu'une seule fois dans une même classe
        unique_together = ("classe", "eleve")

    def __str__(self):
        return f"{self.eleve} -> {self.classe}"


# 6. Classe Matiere
#    Attributs : id (int), code (str), libelle (str)
class Matiere(models.Model):
    code = models.CharField(max_length=50, unique=True)
    libelle = models.CharField(max_length=100)

    objects = models.Manager()

    def __str__(self):
        return f"{self.code} - {self.libelle}"


# 7. Classe Note
#    Attributs : id (int), valeur (decimal), evaluation (str), date_evaluation (date)
#    Relations entrantes sur le diagramme :
#    - Inscription (1) --- obtient ---> (0..*) Note
#    - Matiere (1) --- concerne ---> (0..*) Note
class Note(models.Model):
    valeur = models.DecimalField(max_digits=5, decimal_places=2)
    evaluation = models.CharField(max_length=100)
    date_evaluation = models.DateField()
    inscription = models.ForeignKey(
        Inscription,
        on_delete=models.CASCADE,
        related_name="notes",
    )
    matiere = models.ForeignKey(
        Matiere,
        on_delete=models.CASCADE,
        related_name="notes",
    )

    objects = models.Manager()

    class Meta:
        unique_together = ("inscription", "matiere", "evaluation", "date_evaluation")

    def __str__(self):
        return f"{self.inscription.eleve} - {self.matiere.code} : {self.valeur}"
