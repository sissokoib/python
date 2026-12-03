"""
Administration Django (avec thème Jazzmin) pour smartPreschool (TP2 - Partie 2).

Fonctionnalités PDF intégrées au panel d'administration :
A. Attestations d'inscription :
   - A.1 & A.3 : Action sur la liste des inscriptions (1 ou plusieurs sélections -> PDF multi-pages)
                 + bouton direct par ligne.
   - A.2 : Bouton dédié dans la page d'édition d'une inscription.

B. Cartes scolaires (8 par feuille A4) :
   - B.1 : Action sur la liste des classes (tous les élèves des classes sélectionnées) + bouton direct.
   - B.2 : Bouton dédié dans la page d'édition d'une classe.
   - B.3 : Bouton dédié dans la page d'édition d'un élève (selon sa dernière inscription).

C. Relevés de notes mensuels (avec QR Code d'authenticité et signature) :
   - C.1 : Action sur la liste des classes -> choix du mois -> PDF de tous les élèves.
   - C.2 : Bouton dédié dans la page d'édition d'une classe -> choix du mois -> PDF.
   - C.3 : Bouton dédié dans la page d'édition d'un élève (dernière inscription) -> choix du mois -> PDF.
"""

from django.contrib import admin, messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils.html import format_html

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
    formater_mois_fr,
    generer_attestations_pdf,
    generer_cartes_scolaires_pdf,
    generer_releves_notes_pdf,
    get_derniere_inscription,
    mois_disponibles_pour_inscriptions,
)


def _reponse_pdf(contenu_pdf, nom_fichier):
    """Retourne une HttpResponse PDF prête à être affichée ou imprimée."""
    response = HttpResponse(contenu_pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{nom_fichier}"'
    return response


# ==============================================================================
# A. INSCRIPTION ADMIN (Attestations d'inscription : liste 1/N + édition)
# ==============================================================================

@admin.register(Inscription)
class InscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "eleve",
        "classe",
        "get_annee_scolaire",
        "date_inscription",
        "statut",
        "bouton_attestation",
    )
    list_select_related = ("eleve", "classe", "classe__annee_scolaire")
    list_filter = ("classe__annee_scolaire", "classe", "statut")
    search_fields = ("eleve__matricule", "eleve__nom", "eleve__prenom", "classe__nom")
    actions = ["action_generer_attestations_pdf"]

    @admin.display(description="Année scolaire", ordering="classe__annee_scolaire__libelle")
    def get_annee_scolaire(self, obj):
        return obj.classe.annee_scolaire.libelle

    @admin.display(description="Document PDF")
    def bouton_attestation(self, obj):
        url = reverse("admin:core_inscription_attestation_pdf", args=[obj.pk])
        return format_html(
            '<a class="btn btn-sm btn-outline-primary" href="{}" target="_blank">'
            '<i class="fas fa-file-pdf"></i> Attestation</a>',
            url,
        )

    @admin.action(description="Générer attestation(s) d'inscription (PDF)")
    def action_generer_attestations_pdf(self, request, queryset):
        inscriptions = list(
            queryset.select_related(
                "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
            ).order_by("classe__annee_scolaire__libelle", "classe__niveau", "eleve__nom", "eleve__prenom")
        )
        if not inscriptions:
            self.message_user(request, "Aucune inscription sélectionnée.", level=messages.WARNING)
            return None

        pdf_bytes = generer_attestations_pdf(inscriptions, request=request)
        if len(inscriptions) == 1:
            insc = inscriptions[0]
            nom = f"attestation_{insc.eleve.matricule}_{insc.classe.annee_scolaire.libelle}.pdf"
        else:
            nom = f"attestations_inscriptions_{len(inscriptions)}_eleves.pdf"
        return _reponse_pdf(pdf_bytes, nom)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:object_id>/attestation-pdf/",
                self.admin_site.admin_view(self.vue_attestation_pdf),
                name="core_inscription_attestation_pdf",
            ),
        ]
        return custom_urls + urls

    def vue_attestation_pdf(self, request, object_id):
        inscription = get_object_or_404(
            Inscription.objects.select_related(
                "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
            ),
            pk=object_id,
        )
        pdf_bytes = generer_attestations_pdf([inscription], request=request)
        nom = f"attestation_{inscription.eleve.matricule}_{inscription.classe.annee_scolaire.libelle}.pdf"
        return _reponse_pdf(pdf_bytes, nom)


# ==============================================================================
# B & C. CLASSE ADMIN (Cartes scolaires 8/feuille + Relevés de notes mensuels)
# ==============================================================================

@admin.register(Classe)
class ClasseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "nom",
        "niveau",
        "annee_scolaire",
        "enseignant",
        "nb_eleves",
        "boutons_documents",
    )
    list_select_related = ("annee_scolaire", "enseignant")
    list_filter = ("annee_scolaire", "niveau")
    search_fields = ("nom", "annee_scolaire__libelle", "enseignant__nom", "enseignant__prenom")
    actions = ["action_generer_cartes_scolaires_pdf", "action_generer_releves_notes_pdf"]

    @admin.display(description="Effectif")
    def nb_eleves(self, obj):
        return obj.inscriptions.count()

    @admin.display(description="Documents PDF")
    def boutons_documents(self, obj):
        url_cartes = reverse("admin:core_classe_cartes_pdf", args=[obj.pk])
        url_releves = reverse("admin:core_classe_releves_pdf", args=[obj.pk])
        return format_html(
            '<a class="btn btn-sm btn-outline-success me-1" href="{}" target="_blank">'
            '<i class="fas fa-id-card"></i> Cartes (8/p)</a> '
            '<a class="btn btn-sm btn-outline-info" href="{}">'
            '<i class="fas fa-file-alt"></i> Relevés</a>',
            url_cartes,
            url_releves,
        )

    def _inscriptions_des_classes(self, classes_qs):
        return list(
            Inscription.objects.select_related(
                "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
            )
            .filter(classe__in=classes_qs)
            .order_by("classe__annee_scolaire__libelle", "classe__niveau", "eleve__nom", "eleve__prenom")
        )

    @admin.action(description="Générer les cartes scolaires (8 par feuille, PDF)")
    def action_generer_cartes_scolaires_pdf(self, request, queryset):
        classes = list(queryset.select_related("annee_scolaire"))
        inscriptions = self._inscriptions_des_classes(classes)
        if not inscriptions:
            self.message_user(
                request,
                "Aucun élève inscrit trouvé dans la/les classe(s) sélectionnée(s).",
                level=messages.WARNING,
            )
            return None

        pdf_bytes = generer_cartes_scolaires_pdf(inscriptions, request=request)
        if len(classes) == 1:
            cl = classes[0]
            nom = f"cartes_scolaires_{cl.nom.replace(' ', '_')}_{cl.annee_scolaire.libelle}.pdf"
        else:
            nom = f"cartes_scolaires_{len(classes)}_classes.pdf"
        return _reponse_pdf(pdf_bytes, nom)

    @admin.action(description="Générer les relevés de notes mensuels (PDF)")
    def action_generer_releves_notes_pdf(self, request, queryset):
        ids = ",".join(str(pk) for pk in queryset.values_list("pk", flat=True))
        if not ids:
            self.message_user(request, "Veuillez sélectionner au moins une classe.", level=messages.WARNING)
            return None
        url = reverse("admin:core_classe_releves_selection_pdf")
        return redirect(f"{url}?ids={ids}")

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:object_id>/cartes-pdf/",
                self.admin_site.admin_view(self.vue_cartes_classe_pdf),
                name="core_classe_cartes_pdf",
            ),
            path(
                "<int:object_id>/releves-pdf/",
                self.admin_site.admin_view(self.vue_releves_classe_pdf),
                name="core_classe_releves_pdf",
            ),
            path(
                "releves-selection-pdf/",
                self.admin_site.admin_view(self.vue_releves_selection_classes_pdf),
                name="core_classe_releves_selection_pdf",
            ),
        ]
        return custom_urls + urls

    def vue_cartes_classe_pdf(self, request, object_id):
        classe = get_object_or_404(Classe.objects.select_related("annee_scolaire"), pk=object_id)
        inscriptions = self._inscriptions_des_classes([classe])
        if not inscriptions:
            self.message_user(request, f"Aucun élève inscrit dans la classe {classe}.", level=messages.WARNING)
            return redirect(reverse("admin:core_classe_change", args=[classe.pk]))

        pdf_bytes = generer_cartes_scolaires_pdf(inscriptions, request=request)
        nom = f"cartes_scolaires_{classe.nom.replace(' ', '_')}_{classe.annee_scolaire.libelle}.pdf"
        return _reponse_pdf(pdf_bytes, nom)

    def _traiter_choix_mois_et_generer(self, request, classes, titre_cible, url_retour):
        inscriptions = self._inscriptions_des_classes(classes)
        if not inscriptions:
            self.message_user(request, "Aucun élève inscrit pour générer des relevés.", level=messages.WARNING)
            return redirect(url_retour)

        mois_dispos = mois_disponibles_pour_inscriptions(inscriptions)
        mois_choisi = (request.POST.get("mois") or request.GET.get("mois") or "").strip()

        if mois_choisi:
            pdf_bytes = generer_releves_notes_pdf(inscriptions, mois_choisi, request=request)
            if len(classes) == 1:
                cl = classes[0]
                nom = f"releves_{cl.nom.replace(' ', '_')}_{cl.annee_scolaire.libelle}_{mois_choisi}.pdf"
            else:
                nom = f"releves_{len(classes)}_classes_{mois_choisi}.pdf"
            return _reponse_pdf(pdf_bytes, nom)

        contexte = {
            **self.admin_site.each_context(request),
            "title": f"Relevés de notes mensuels — {titre_cible}",
            "titre_cible": titre_cible,
            "nb_eleves": len(inscriptions),
            "mois_options": [(m, formater_mois_fr(m)) for m in mois_dispos],
            "url_retour": url_retour,
            "opts": self.model._meta,
        }
        return render(request, "admin/core/choisir_mois_releve.html", contexte)

    def vue_releves_classe_pdf(self, request, object_id):
        classe = get_object_or_404(Classe.objects.select_related("annee_scolaire"), pk=object_id)
        return self._traiter_choix_mois_et_generer(
            request,
            [classe],
            str(classe),
            reverse("admin:core_classe_change", args=[classe.pk]),
        )

    def vue_releves_selection_classes_pdf(self, request):
        ids_brut = request.GET.get("ids", "")
        id_list = [int(x) for x in ids_brut.split(",") if x.strip().isdigit()]
        classes = list(Classe.objects.select_related("annee_scolaire").filter(pk__in=id_list))
        if not classes:
            self.message_user(request, "Aucune classe valide sélectionnée.", level=messages.WARNING)
            return redirect(reverse("admin:core_classe_changelist"))

        titre = ", ".join(str(c) for c in classes[:3])
        if len(classes) > 3:
            titre += f" (+{len(classes) - 3} autres)"
        return self._traiter_choix_mois_et_generer(
            request,
            classes,
            titre,
            reverse("admin:core_classe_changelist"),
        )


# ==============================================================================
# B.3 & C.3. ELEVE ADMIN (Carte scolaire & Relevé de notes sur dernière inscription)
# ==============================================================================

@admin.register(Eleve)
class EleveAdmin(admin.ModelAdmin):
    list_display = (
        "matricule",
        "nom",
        "prenom",
        "date_naissance",
        "sexe",
        "derniere_classe",
        "boutons_documents",
    )
    list_filter = ("sexe",)
    search_fields = ("matricule", "nom", "prenom")

    @admin.display(description="Dernière inscription")
    def derniere_classe(self, obj):
        insc = get_derniere_inscription(obj)
        return str(insc.classe) if insc else "Aucune"

    @admin.display(description="Documents (dernière inscription)")
    def boutons_documents(self, obj):
        url_carte = reverse("admin:core_eleve_carte_pdf", args=[obj.pk])
        url_releve = reverse("admin:core_eleve_releve_pdf", args=[obj.pk])
        return format_html(
            '<a class="btn btn-sm btn-outline-success me-1" href="{}" target="_blank">'
            '<i class="fas fa-id-card"></i> Carte</a> '
            '<a class="btn btn-sm btn-outline-info" href="{}">'
            '<i class="fas fa-file-alt"></i> Relevé</a>',
            url_carte,
            url_releve,
        )

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:object_id>/carte-pdf/",
                self.admin_site.admin_view(self.vue_carte_eleve_pdf),
                name="core_eleve_carte_pdf",
            ),
            path(
                "<int:object_id>/releve-pdf/",
                self.admin_site.admin_view(self.vue_releve_eleve_pdf),
                name="core_eleve_releve_pdf",
            ),
        ]
        return custom_urls + urls

    def vue_carte_eleve_pdf(self, request, object_id):
        eleve = get_object_or_404(Eleve, pk=object_id)
        derniere_insc = get_derniere_inscription(eleve)
        if not derniere_insc:
            self.message_user(
                request,
                f"L'élève {eleve} ne possède aucune inscription enregistrée.",
                level=messages.WARNING,
            )
            return redirect(reverse("admin:core_eleve_change", args=[eleve.pk]))

        pdf_bytes = generer_cartes_scolaires_pdf([derniere_insc], request=request)
        nom = f"carte_scolaire_{eleve.matricule}_{derniere_insc.classe.annee_scolaire.libelle}.pdf"
        return _reponse_pdf(pdf_bytes, nom)

    def vue_releve_eleve_pdf(self, request, object_id):
        eleve = get_object_or_404(Eleve, pk=object_id)
        derniere_insc = get_derniere_inscription(eleve)
        if not derniere_insc:
            self.message_user(
                request,
                f"L'élève {eleve} ne possède aucune inscription enregistrée.",
                level=messages.WARNING,
            )
            return redirect(reverse("admin:core_eleve_change", args=[eleve.pk]))

        mois_dispos = mois_disponibles_pour_inscriptions([derniere_insc])
        mois_choisi = (request.POST.get("mois") or request.GET.get("mois") or "").strip()

        if mois_choisi:
            pdf_bytes = generer_releves_notes_pdf([derniere_insc], mois_choisi, request=request)
            nom = f"releve_notes_{eleve.matricule}_{mois_choisi}.pdf"
            return _reponse_pdf(pdf_bytes, nom)

        contexte = {
            **self.admin_site.each_context(request),
            "title": f"Relevé de notes mensuel — {eleve}",
            "titre_cible": f"{eleve} (Dernière inscription : {derniere_insc.classe})",
            "nb_eleves": 1,
            "mois_options": [(m, formater_mois_fr(m)) for m in mois_dispos],
            "url_retour": reverse("admin:core_eleve_change", args=[eleve.pk]),
            "opts": self.model._meta,
        }
        return render(request, "admin/core/choisir_mois_releve.html", contexte)


# ==============================================================================
# AUTRES MODÈLES (Affichage enrichi dans Jazzmin)
# ==============================================================================

@admin.register(AnneeScolaire)
class AnneeScolaireAdmin(admin.ModelAdmin):
    list_display = ("id", "libelle", "date_debut", "date_fin")
    search_fields = ("libelle",)
    ordering = ("-date_debut",)


@admin.register(Enseignant)
class EnseignantAdmin(admin.ModelAdmin):
    list_display = ("matricule", "nom", "prenom", "telephone")
    search_fields = ("matricule", "nom", "prenom", "telephone")


@admin.register(Matiere)
class MatiereAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle")
    search_fields = ("code", "libelle")


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ("inscription", "matiere", "evaluation", "date_evaluation", "valeur")
    list_select_related = ("inscription", "inscription__eleve", "inscription__classe", "matiere")
    list_filter = ("matiere", "evaluation", "inscription__classe__annee_scolaire", "inscription__classe")
    search_fields = ("inscription__eleve__nom", "inscription__eleve__prenom", "inscription__eleve__matricule")
