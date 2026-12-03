"""
Module de génération des documents PDF officiels pour smartPreschool (TP2 - Partie 2).

Documents pris en charge :
A. Attestation d'inscription / de scolarité (individuelle ou en lot multi-pages)
B. Cartes scolaires (8 cartes par feuille A4 avec informations école, élève et QR Code)
C. Relevé de notes mensuel (infos école, élève, mois, matières/notes, moyenne, mention,
   nom + signature de l'autorité signataire, et QR Code pointant vers l'URL de vérification)
"""

import hashlib
import hmac
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

import qrcode
from django.conf import settings
from django.urls import reverse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .models import Inscription, Note

# Palette institutionnelle sobre et élégante
NAVY = colors.HexColor("#1B365D")
BLUE_ACCENT = colors.HexColor("#2B6CB0")
GOLD = colors.HexColor("#C59B27")
LIGHT_BG = colors.HexColor("#F4F7FB")
ROW_ALT = colors.HexColor("#EDF2F7")
BORDER_GRAY = colors.HexColor("#CBD5E0")
TEXT_DARK = colors.HexColor("#1A202C")
TEXT_MUTED = colors.HexColor("#4A5568")
SUCCESS_GREEN = colors.HexColor("#22543D")
DANGER_RED = colors.HexColor("#9B2C2C")

MOIS_FR = {
    1: "Janvier",
    2: "Février",
    3: "Mars",
    4: "Avril",
    5: "Mai",
    6: "Juin",
    7: "Juillet",
    8: "Août",
    9: "Septembre",
    10: "Octobre",
    11: "Novembre",
    12: "Décembre",
}


# ==============================================================================
# OUTILS MÉTIER : DATES, MENTIONS, TOKENS HMAC ET QR CODE
# ==============================================================================

def get_school_info():
    """Retourne les informations de l'établissement configurées dans settings.py."""
    return getattr(settings, "SCHOOL_INFO", {
        "tutelle": "RÉPUBLIQUE DU MALI — MINISTÈRE DE L'ÉDUCATION NATIONALE",
        "devise": "Un Peuple - Un But - Une Foi",
        "nom": "ÉCOLE PRIMAIRE SMARTPRESCHOOL",
        "sous_titre": "Établissement d'Enseignement Fondamental — Premier Cycle",
        "adresse": "Bamako, ACI 2000 — Rue 312, Porte 45",
        "telephone": "+223 20 22 45 67",
        "email": "direction@smartpreschool.edu.ml",
        "ville": "Bamako",
        "signataire_titre": "Le Directeur de l'Établissement",
        "signataire_nom": "M. Amadou TRAORÉ",
    })


def formater_date_fr(d):
    if d is None:
        return "—"
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime("%d/%m/%Y")


def formater_mois_fr(mois_str):
    """Transforme 'YYYY-MM' (ex: '2025-12') en libellé lisible ('Décembre 2025')."""
    try:
        annee, mois = mois_str.split("-")
        return f"{MOIS_FR[int(mois)]} {annee}"
    except Exception:
        return str(mois_str)


def calculer_mention(moyenne):
    """Calcule la mention officielle selon la moyenne sur 20."""
    if moyenne is None:
        return "Non évalué"
    val = float(moyenne)
    if val >= 16:
        return "Très Bien"
    if val >= 14:
        return "Bien"
    if val >= 12:
        return "Assez Bien"
    if val >= 10:
        return "Passable"
    return "Insuffisant"


def appreciation_matiere(valeur):
    val = float(valeur)
    if val >= 16:
        return "Excellent"
    if val >= 14:
        return "Très bien"
    if val >= 12:
        return "Bien"
    if val >= 10:
        return "Passable"
    return "À améliorer"


def get_derniere_inscription(eleve):
    """Retourne la dernière inscription d'un élève (année scolaire la plus récente)."""
    return (
        Inscription.objects.select_related(
            "eleve", "classe", "classe__annee_scolaire", "classe__enseignant"
        )
        .filter(eleve=eleve)
        .order_by("-classe__annee_scolaire__date_debut", "-date_inscription", "-id")
        .first()
    )


def mois_disponibles_pour_inscriptions(inscriptions):
    """Retourne la liste triée (plus récent d'abord) des mois 'YYYY-MM' ayant des notes."""
    dates = (
        Note.objects.filter(inscription__in=inscriptions)
        .values_list("date_evaluation", flat=True)
        .distinct()
    )
    mois_set = {f"{d.year:04d}-{d.month:02d}" for d in dates if d is not None}
    return sorted(mois_set, reverse=True)


def notes_du_mois(inscription, mois_str):
    """Retourne les notes d'une inscription pour un mois donné 'YYYY-MM', triées par matière."""
    try:
        annee, mois = [int(x) for x in mois_str.split("-")]
    except Exception:
        return Note.objects.none()
    return (
        Note.objects.select_related("matiere")
        .filter(
            inscription=inscription,
            date_evaluation__year=annee,
            date_evaluation__month=mois,
        )
        .order_by("matiere__code", "date_evaluation", "id")
    )


def calculer_statistiques_releve(notes_qs):
    """Calcule la moyenne (Decimal arrondi à 2 décimales) et la mention pour un ensemble de notes."""
    notes = list(notes_qs)
    if not notes:
        return [], None, "Non évalué"
    total = sum((Decimal(n.valeur) for n in notes), Decimal("0"))
    moyenne = (total / Decimal(len(notes))).quantize(Decimal("0.01"))
    return notes, moyenne, calculer_mention(moyenne)


def generer_token_verification(type_doc, inscription_id, extra=""):
    """Génère une signature HMAC-SHA256 tronquée pour authentifier un document."""
    payload = f"smartPreschool|{type_doc}|{inscription_id}|{extra}"
    signature = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return signature[:20].upper()


def verifier_token(type_doc, inscription_id, token, extra=""):
    attendu = generer_token_verification(type_doc, inscription_id, extra=extra)
    return hmac.compare_digest(str(token).upper(), attendu)


def construire_url_verification(request, type_doc, inscription_id, extra=""):
    """Construit l'URL absolue de vérification à encoder dans le QR Code."""
    token = generer_token_verification(type_doc, inscription_id, extra=extra)
    if type_doc == "releve":
        chemin = reverse(
            "verifier_releve",
            kwargs={"inscription_id": inscription_id, "mois": extra, "token": token},
        )
    elif type_doc == "attestation":
        chemin = reverse(
            "verifier_attestation",
            kwargs={"inscription_id": inscription_id, "token": token},
        )
    else:
        chemin = reverse(
            "verifier_carte",
            kwargs={"inscription_id": inscription_id, "token": token},
        )

    if request is not None:
        return request.build_absolute_uri(chemin), token
    return f"http://127.0.0.1:8000{chemin}", token


def generer_qr_imagereader(contenu, box_size=8, border=2):
    """Génère une image QR Code en mémoire prête à être dessinée sur un Canvas ReportLab."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(contenu)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


# ==============================================================================
# COMPOSANTS GRAPHIQUES PARTAGÉS (EN-TÊTE, SIGNATURE, CACHET)
# ==============================================================================

def _dessiner_cadre_page(c, largeur, hauteur):
    """Dessine un double cadre institutionnel élégant sur une page A4."""
    c.saveState()
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.8)
    c.rect(12 * mm, 12 * mm, largeur - 24 * mm, hauteur - 24 * mm)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.7)
    c.rect(14 * mm, 14 * mm, largeur - 28 * mm, hauteur - 28 * mm)
    c.restoreState()


def _dessiner_entete_officiel(c, largeur, hauteur, school):
    """Dessine l'en-tête officiel de l'établissement en haut de page A4."""
    c.saveState()
    # Bandeau supérieur bleu marine
    bandeau_h = 26 * mm
    y_top = hauteur - 14 * mm
    c.setFillColor(NAVY)
    c.rect(14 * mm, y_top - bandeau_h, largeur - 28 * mm, bandeau_h, fill=1, stroke=0)

    # Emblème circulaire "SP" à gauche
    cx = 29 * mm
    cy = y_top - bandeau_h / 2
    c.setFillColor(GOLD)
    c.circle(cx, cy, 9.5 * mm, fill=1, stroke=0)
    c.setFillColor(NAVY)
    c.circle(cx, cy, 8 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(cx, cy - 4, "SP")

    # Textes officiels centrés
    centre_x = largeur / 2 + 5 * mm
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setFont("Helvetica", 7.5)
    c.drawCentredString(centre_x, y_top - 6.5 * mm, f"{school['tutelle']}  •  {school['devise']}")

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(centre_x, y_top - 13.5 * mm, school["nom"])

    c.setFillColor(colors.HexColor("#FBD38D"))
    c.setFont("Helvetica-Oblique", 8.5)
    c.drawCentredString(centre_x, y_top - 18.5 * mm, school.get("sous_titre", ""))

    c.setFillColor(colors.HexColor("#CBD5E0"))
    c.setFont("Helvetica", 7.5)
    c.drawCentredString(
        centre_x,
        y_top - 23.5 * mm,
        f"{school['adresse']}  |  Tél : {school['telephone']}  |  Email : {school['email']}",
    )
    c.restoreState()
    return y_top - bandeau_h


def _dessiner_signature_et_cachet(c, x_centre, y_base, school):
    """Dessine la date, le titre, une signature manuscrite vectorielle, un cachet officiel et le nom."""
    c.saveState()
    # Lieu et date
    c.setFillColor(TEXT_DARK)
    c.setFont("Helvetica", 9.5)
    c.drawCentredString(x_centre, y_base + 34 * mm, f"Fait à {school['ville']}, le {formater_date_fr(date.today())}")

    # Titre du signataire
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(NAVY)
    c.drawCentredString(x_centre, y_base + 27 * mm, school["signataire_titre"])

    # Cachet circulaire officiel (semi-discret à gauche de la signature)
    sx = x_centre - 22 * mm
    sy = y_base + 14 * mm
    c.setStrokeColor(BLUE_ACCENT)
    c.setLineWidth(1.2)
    c.circle(sx, sy, 10.5 * mm, fill=0, stroke=1)
    c.setLineWidth(0.5)
    c.circle(sx, sy, 8.8 * mm, fill=0, stroke=1)
    c.setFillColor(BLUE_ACCENT)
    c.setFont("Helvetica-Bold", 4.7)
    c.drawCentredString(sx, sy + 3.2, "SMARTPRESCHOOL")
    c.setFont("Helvetica", 4.6)
    c.drawCentredString(sx, sy - 1.5, "LA DIRECTION")
    c.drawCentredString(sx, sy - 5.8, "* BAMAKO *")

    # Signature manuscrite vectorielle stylisée (encre bleu foncé)
    p = c.beginPath()
    x0 = x_centre - 10 * mm
    y0 = y_base + 12 * mm
    p.moveTo(x0, y0)
    p.curveTo(x0 + 4 * mm, y0 + 9 * mm, x0 + 8 * mm, y0 + 10 * mm, x0 + 9 * mm, y0 + 2 * mm)
    p.curveTo(x0 + 11 * mm, y0 - 3 * mm, x0 + 14 * mm, y0 + 8 * mm, x0 + 17 * mm, y0 + 4 * mm)
    p.curveTo(x0 + 19 * mm, y0 + 1 * mm, x0 + 22 * mm, y0 + 6 * mm, x0 + 25 * mm, y0 + 2 * mm)
    p.curveTo(x0 + 28 * mm, y0 - 1 * mm, x0 + 32 * mm, y0 + 5 * mm, x0 + 36 * mm, y0 + 3 * mm)
    c.setStrokeColor(colors.HexColor("#1A365D"))
    c.setLineWidth(1.3)
    c.drawPath(p, stroke=1, fill=0)

    # Paraphe soulignant la signature
    c.setLineWidth(0.9)
    c.line(x0 - 1 * mm, y0 - 2 * mm, x0 + 34 * mm, y0)

    # Nom imprimé du signataire
    c.setFillColor(TEXT_DARK)
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(x_centre, y_base + 1.5 * mm, school["signataire_nom"])
    c.restoreState()


def _dessiner_pied_de_page(c, largeur, school, ref_doc):
    c.saveState()
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.5)
    c.line(18 * mm, 20 * mm, largeur - 18 * mm, 20 * mm)
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 7.5)
    c.drawString(18 * mm, 16 * mm, f"{school['nom']} — Document officiel généré automatiquement")
    c.drawRightString(largeur - 18 * mm, 16 * mm, f"Réf : {ref_doc}")
    c.restoreState()


# ==============================================================================
# A. GÉNÉRATION D'ATTESTATION D'INSCRIPTION / DE SCOLARITÉ (1 ou N pages)
# ==============================================================================

def _dessiner_page_attestation(c, inscription, school, request=None):
    largeur, hauteur = A4
    eleve = inscription.eleve
    classe = inscription.classe
    annee = classe.annee_scolaire
    enseignant = classe.enseignant

    _dessiner_cadre_page(c, largeur, hauteur)
    y = _dessiner_entete_officiel(c, largeur, hauteur, school)

    # Bandeau titre
    y -= 14 * mm
    c.setFillColor(LIGHT_BG)
    c.setStrokeColor(NAVY)
    c.setLineWidth(1)
    c.roundRect(30 * mm, y - 10 * mm, largeur - 60 * mm, 14 * mm, 3 * mm, fill=1, stroke=1)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 14.5)
    c.drawCentredString(largeur / 2, y - 4.5 * mm, "ATTESTATION D'INSCRIPTION ET DE SCOLARITÉ")

    ref_doc = f"ATT-{annee.libelle}-{inscription.id:04d}"
    y -= 17 * mm
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawCentredString(largeur / 2, y, f"Année scolaire : {annee.libelle}   •   N° {ref_doc}")

    # Texte d'introduction officiel
    y -= 14 * mm
    c.setFillColor(TEXT_DARK)
    c.setFont("Helvetica", 11)
    sexe_lib = "Masculin" if str(eleve.sexe).upper().startswith("M") else "Féminin"
    civilite_ne = "né le" if sexe_lib == "Masculin" else "née le"
    civilite_inscrit = "régulièrement inscrit" if sexe_lib == "Masculin" else "régulièrement inscrite"

    lignes_intro = [
        f"Je soussigné(e), {school['signataire_titre']} ({school['signataire_nom']}),",
        f"certifie par la présente que l'élève identifié(e) ci-dessous est {civilite_inscrit}",
        f"au sein de {school['nom']} pour l'année scolaire {annee.libelle} :",
    ]
    for ligne in lignes_intro:
        c.drawString(24 * mm, y, ligne)
        y -= 6.5 * mm

    # Fiche récapitulative encadrée
    y -= 4 * mm
    box_x = 24 * mm
    box_w = largeur - 48 * mm
    box_h = 74 * mm
    c.setFillColor(LIGHT_BG)
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.8)
    c.roundRect(box_x, y - box_h, box_w, box_h, 2.5 * mm, fill=1, stroke=1)

    infos = [
        ("Nom et Prénom", f"{eleve.nom.upper()} {eleve.prenom}"),
        ("Numéro Matricule", eleve.matricule),
        ("Date de naissance", f"{formater_date_fr(eleve.date_naissance)} ({civilite_ne})"),
        ("Sexe", sexe_lib),
        ("Classe fréquentée", f"{classe.nom} (Niveau {classe.niveau})"),
        ("Année scolaire", f"{annee.libelle} (du {formater_date_fr(annee.date_debut)} au {formater_date_fr(annee.date_fin)})"),
        ("Enseignant titulaire", f"{enseignant.prenom} {enseignant.nom}" if enseignant else "Non assigné"),
        ("Date & Statut d'inscription", f"Le {formater_date_fr(inscription.date_inscription)} — Statut : {inscription.statut}"),
    ]

    row_y = y - 8.5 * mm
    for idx, (label, val) in enumerate(infos):
        if idx % 2 == 1:
            c.setFillColor(colors.white)
            c.rect(box_x + 1 * mm, row_y - 2.5 * mm, box_w - 2 * mm, 8.2 * mm, fill=1, stroke=0)
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(box_x + 5 * mm, row_y, f"{label} :")
        c.setFillColor(TEXT_DARK)
        c.setFont("Helvetica", 9.5)
        c.drawString(box_x + 58 * mm, row_y, str(val))
        row_y -= 8.8 * mm

    # Formule de clôture
    y = y - box_h - 12 * mm
    c.setFillColor(TEXT_DARK)
    c.setFont("Helvetica", 11)
    c.drawString(24 * mm, y, "En foi de quoi, la présente attestation est délivrée à l'intéressé(e) pour servir")
    c.drawString(24 * mm, y - 6.5 * mm, "et valoir ce que de droit.")

    # Zone basse : QR Code de vérification à gauche + Signature & cachet à droite
    y_bas = 32 * mm
    url_verif, token = construire_url_verification(request, "attestation", inscription.id)
    qr_img = generer_qr_imagereader(url_verif, box_size=8, border=2)

    c.setFillColor(colors.white)
    c.setStrokeColor(BORDER_GRAY)
    c.roundRect(24 * mm, y_bas, 52 * mm, 42 * mm, 2 * mm, fill=1, stroke=1)
    c.drawImage(qr_img, 35 * mm, y_bas + 11 * mm, width=28 * mm, height=28 * mm)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 7)
    c.drawCentredString(50 * mm, y_bas + 6.5 * mm, "VÉRIFICATION D'AUTHENTICITÉ")
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 6.2)
    c.drawCentredString(50 * mm, y_bas + 2.5 * mm, f"Code : {token[:12]}")

    _dessiner_signature_et_cachet(c, largeur - 58 * mm, y_bas + 2 * mm, school)
    _dessiner_pied_de_page(c, largeur, school, ref_doc)


def generer_attestations_pdf(inscriptions, request=None):
    """
    Génère un PDF unique contenant une attestation d'inscription par page
    pour une ou plusieurs inscriptions sélectionnées.
    Retourne les octets (bytes) du fichier PDF.
    """
    inscriptions = list(inscriptions)
    school = get_school_info()
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Attestation d'inscription - smartPreschool")

    for idx, inscription in enumerate(inscriptions):
        if idx > 0:
            c.showPage()
        _dessiner_page_attestation(c, inscription, school, request=request)

    c.save()
    return buf.getvalue()


# ==============================================================================
# B. GÉNÉRATION DE CARTES SCOLAIRES (8 CARTES PAR FEUILLE A4)
# ==============================================================================

def _dessiner_carte_scolaire(c, x, y, w, h, inscription, school, request=None):
    """Dessine une carte scolaire individuelle à la position (x, y) de taille (w, h)."""
    eleve = inscription.eleve
    classe = inscription.classe
    annee = classe.annee_scolaire

    c.saveState()
    # Repères discrets de découpe (pointillés autour de la carte)
    c.setStrokeColor(colors.HexColor("#A0AEC0"))
    c.setLineWidth(0.4)
    c.setDash(2, 2)
    c.rect(x - 1 * mm, y - 1 * mm, w + 2 * mm, h + 2 * mm, fill=0, stroke=1)
    c.setDash()

    # Fond de carte
    c.setFillColor(colors.white)
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.0)
    c.roundRect(x, y, w, h, 2.5 * mm, fill=1, stroke=1)

    # En-tête bleu marine de la carte
    header_h = 13.5 * mm
    c.setFillColor(NAVY)
    c.roundRect(x, y + h - header_h, w, header_h, 2.5 * mm, fill=1, stroke=0)
    c.rect(x, y + h - header_h, w, 3 * mm, fill=1, stroke=0)  # coins inférieurs droits

    # Liseré doré sous l'en-tête
    c.setFillColor(GOLD)
    c.rect(x, y + h - header_h - 1.0 * mm, w, 1.0 * mm, fill=1, stroke=0)

    # Textes de l'en-tête
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 7.8)
    c.drawString(x + 3.5 * mm, y + h - 5.5 * mm, school["nom"])
    c.setFillColor(colors.HexColor("#FBD38D"))
    c.setFont("Helvetica-Bold", 6.8)
    c.drawString(x + 3.5 * mm, y + h - 10.5 * mm, "CARTE D'IDENTITÉ SCOLAIRE")

    # Badge Année scolaire à droite dans l'en-tête
    c.setFillColor(BLUE_ACCENT)
    c.roundRect(x + w - 21 * mm, y + h - 10.8 * mm, 18 * mm, 6.2 * mm, 1.5 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 6.5)
    c.drawCentredString(x + w - 12 * mm, y + h - 8.7 * mm, annee.libelle)

    # Zone Avatar / Initiales (à gauche)
    avatar_x = x + 3.5 * mm
    avatar_y = y + 18 * mm
    avatar_w = 17 * mm
    avatar_h = 22 * mm
    c.setFillColor(LIGHT_BG)
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.6)
    c.roundRect(avatar_x, avatar_y, avatar_w, avatar_h, 1.5 * mm, fill=1, stroke=1)

    initiales = f"{(eleve.prenom[:1] or '').upper()}{(eleve.nom[:1] or '').upper()}"
    c.setFillColor(NAVY if str(eleve.sexe).upper().startswith("M") else colors.HexColor("#7B341E"))
    c.circle(avatar_x + avatar_w / 2, avatar_y + avatar_h / 2 + 2 * mm, 5.5 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawCentredString(avatar_x + avatar_w / 2, avatar_y + avatar_h / 2 - 0.5, initiales)
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 5)
    c.drawCentredString(avatar_x + avatar_w / 2, avatar_y + 2 * mm, eleve.matricule)

    # Informations de l'élève au centre
    info_x = avatar_x + avatar_w + 3 * mm
    top_info_y = y + h - header_h - 6.5 * mm
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 8.5)
    nom_complet = f"{eleve.nom.upper()} {eleve.prenom}"
    if len(nom_complet) > 22:
        nom_complet = nom_complet[:21] + "…"
    c.drawString(info_x, top_info_y, nom_complet)

    sexe_lib = "Masculin" if str(eleve.sexe).upper().startswith("M") else "Féminin"
    details = [
        ("Matricule :", eleve.matricule),
        ("Classe :", classe.nom),
        ("Né(e) le :", formater_date_fr(eleve.date_naissance)),
        ("Sexe :", sexe_lib),
        ("Statut :", inscription.statut),
    ]
    curr_y = top_info_y - 5.5 * mm
    for lbl, val in details:
        c.setFillColor(TEXT_MUTED)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(info_x, curr_y, lbl)
        c.setFillColor(TEXT_DARK)
        c.setFont("Helvetica", 6.8)
        c.drawString(info_x + 15 * mm, curr_y, str(val)[:18])
        curr_y -= 4.7 * mm

    # QR Code de la carte (à droite)
    url_verif, _ = construire_url_verification(request, "carte", inscription.id)
    qr_img = generer_qr_imagereader(url_verif, box_size=6, border=1)
    qr_size = 21 * mm
    qr_x = x + w - qr_size - 3 * mm
    qr_y = y + 16 * mm
    c.setStrokeColor(BORDER_GRAY)
    c.rect(qr_x - 0.8 * mm, qr_y - 0.8 * mm, qr_size + 1.6 * mm, qr_size + 1.6 * mm, fill=0, stroke=1)
    c.drawImage(qr_img, qr_x, qr_y, width=qr_size, height=qr_size)
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 5)
    c.drawCentredString(qr_x + qr_size / 2, qr_y - 3.3 * mm, "Scanner pour vérifier")

    # Pied de carte (infos établissement)
    footer_h = 8.5 * mm
    c.setFillColor(LIGHT_BG)
    c.rect(x + 0.5, y + 0.5, w - 1, footer_h, fill=1, stroke=0)
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.4)
    c.line(x, y + footer_h, x + w, y + footer_h)

    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 5.5)
    c.drawString(x + 3 * mm, y + 4.8 * mm, f"{school['adresse']} • Tél: {school['telephone']}")
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 5.5)
    c.drawString(x + 3 * mm, y + 1.8 * mm, f"Carte N° CS-{annee.libelle}-{inscription.id:04d}")
    c.drawRightString(x + w - 3 * mm, y + 1.8 * mm, school["email"])

    c.restoreState()


def generer_cartes_scolaires_pdf(inscriptions, request=None):
    """
    Génère un PDF contenant les cartes scolaires à raison de 8 cartes par feuille A4
    (grille 2 colonnes x 4 lignes) avec informations établissement, élève et QR Code.
    """
    inscriptions = list(inscriptions)
    school = get_school_info()
    largeur, hauteur = A4

    marge_x = 10 * mm
    marge_y = 10 * mm
    gap_x = 6 * mm
    gap_y = 6 * mm
    cols = 2
    rows = 4
    cartes_par_page = cols * rows  # 8 cartes par feuille

    card_w = (largeur - 2 * marge_x - (cols - 1) * gap_x) / cols
    card_h = (hauteur - 2 * marge_y - (rows - 1) * gap_y) / rows

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Cartes scolaires - smartPreschool")

    for idx, inscription in enumerate(inscriptions):
        pos_page = idx % cartes_par_page
        if idx > 0 and pos_page == 0:
            c.showPage()

        col = pos_page % cols
        row = pos_page // cols  # 0 en haut -> 3 en bas

        x = marge_x + col * (card_w + gap_x)
        y = hauteur - marge_y - (row + 1) * card_h - row * gap_y
        _dessiner_carte_scolaire(c, x, y, card_w, card_h, inscription, school, request=request)

    c.save()
    return buf.getvalue()


# ==============================================================================
# C. GÉNÉRATION DE RELEVÉ DE NOTES MENSUEL (1 page A4 par élève)
# ==============================================================================

def _dessiner_page_releve(c, inscription, mois_str, school, request=None):
    largeur, hauteur = A4
    eleve = inscription.eleve
    classe = inscription.classe
    annee = classe.annee_scolaire
    enseignant = classe.enseignant

    notes, moyenne, mention = calculer_statistiques_releve(notes_du_mois(inscription, mois_str))
    libelle_mois = formater_mois_fr(mois_str)
    ref_doc = f"REL-{mois_str.replace('-', '')}-{inscription.id:04d}"

    _dessiner_cadre_page(c, largeur, hauteur)
    y = _dessiner_entete_officiel(c, largeur, hauteur, school)

    # Titre du relevé + mois concerné
    y -= 11 * mm
    c.setFillColor(LIGHT_BG)
    c.setStrokeColor(NAVY)
    c.setLineWidth(1)
    c.roundRect(22 * mm, y - 10 * mm, largeur - 44 * mm, 13 * mm, 2.5 * mm, fill=1, stroke=1)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 13.5)
    c.drawCentredString(largeur / 2, y - 4.5 * mm, f"RELEVÉ DE NOTES — {libelle_mois.upper()}")

    # Informations de l'élève (2 colonnes dans un encadré)
    y -= 16 * mm
    info_h = 30 * mm
    c.setFillColor(colors.white)
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.8)
    c.roundRect(20 * mm, y - info_h, largeur - 40 * mm, info_h, 2 * mm, fill=1, stroke=1)

    c.setFillColor(NAVY)
    c.rect(20 * mm, y - 6.5 * mm, largeur - 40 * mm, 6.5 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(23 * mm, y - 4.7 * mm, "IDENTIFICATION DE L'ÉLÈVE ET DE LA CLASSE")
    c.drawRightString(largeur - 23 * mm, y - 4.7 * mm, f"Année scolaire : {annee.libelle}")

    sexe_lib = "Masculin" if str(eleve.sexe).upper().startswith("M") else "Féminin"
    col1_x = 23 * mm
    col2_x = largeur / 2 + 4 * mm
    ry = y - 12.5 * mm

    gauche = [
        ("Élève :", f"{eleve.nom.upper()} {eleve.prenom}"),
        ("Matricule :", eleve.matricule),
        ("Né(e) le :", f"{formater_date_fr(eleve.date_naissance)} ({sexe_lib})"),
    ]
    droite = [
        ("Classe :", f"{classe.nom} (Niveau {classe.niveau})"),
        ("Mois concerné :", libelle_mois),
        ("Enseignant :", f"{enseignant.prenom} {enseignant.nom}" if enseignant else "—"),
    ]
    for (l1, v1), (l2, v2) in zip(gauche, droite):
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(col1_x, ry, l1)
        c.setFillColor(TEXT_DARK)
        c.setFont("Helvetica", 8.5)
        c.drawString(col1_x + 22 * mm, ry, str(v1))

        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(col2_x, ry, l2)
        c.setFillColor(TEXT_DARK)
        c.setFont("Helvetica", 8.5)
        c.drawString(col2_x + 26 * mm, ry, str(v2))
        ry -= 6 * mm

    # Tableau des matières et notes associées
    y = y - info_h - 10 * mm
    table_x = 20 * mm
    table_w = largeur - 40 * mm
    # Colonnes : Code (18mm), Matière (58mm), Évaluation (34mm), Date (22mm), Note / 20 (20mm), Appréciation (18mm)
    col_widths = [18 * mm, 52 * mm, 32 * mm, 22 * mm, 22 * mm, table_w - 146 * mm]
    headers = ["Code", "Matière", "Évaluation", "Date", "Note / 20", "Appréciation"]

    header_h = 8.5 * mm
    c.setFillColor(NAVY)
    c.rect(table_x, y - header_h, table_w, header_h, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)

    cx = table_x
    for title, cw in zip(headers, col_widths):
        if title == "Note / 20":
            c.drawCentredString(cx + cw / 2, y - 5.8 * mm, title)
        else:
            c.drawString(cx + 2.5 * mm, y - 5.8 * mm, title)
        cx += cw

    y -= header_h
    row_h = 8.2 * mm

    if notes:
        for idx, note in enumerate(notes):
            if idx % 2 == 1:
                c.setFillColor(ROW_ALT)
                c.rect(table_x, y - row_h, table_w, row_h, fill=1, stroke=0)

            c.setStrokeColor(BORDER_GRAY)
            c.setLineWidth(0.4)
            c.rect(table_x, y - row_h, table_w, row_h, fill=0, stroke=1)

            val_float = float(note.valeur)
            note_color = SUCCESS_GREEN if val_float >= 10 else DANGER_RED

            valeurs_ligne = [
                note.matiere.code,
                note.matiere.libelle,
                note.evaluation,
                formater_date_fr(note.date_evaluation),
                f"{val_float:.2f}",
                appreciation_matiere(val_float),
            ]
            cx = table_x
            for col_i, (val, cw) in enumerate(zip(valeurs_ligne, col_widths)):
                if col_i == 4:
                    c.setFillColor(note_color)
                    c.setFont("Helvetica-Bold", 9)
                    c.drawCentredString(cx + cw / 2, y - 5.5 * mm, val)
                else:
                    c.setFillColor(TEXT_DARK)
                    c.setFont("Helvetica-Bold" if col_i == 0 else "Helvetica", 8.5)
                    c.drawString(cx + 2.5 * mm, y - 5.5 * mm, str(val)[:30])
                cx += cw
            y -= row_h
    else:
        c.setStrokeColor(BORDER_GRAY)
        c.rect(table_x, y - 12 * mm, table_w, 12 * mm, fill=0, stroke=1)
        c.setFillColor(TEXT_MUTED)
        c.setFont("Helvetica-Oblique", 9.5)
        c.drawCentredString(
            largeur / 2,
            y - 7.5 * mm,
            f"Aucune note enregistrée pour cet élève au mois de {libelle_mois}.",
        )
        y -= 12 * mm

    # Encadré Résumé : Moyenne Générale + Mention
    y -= 8 * mm
    recap_h = 22 * mm
    c.setFillColor(LIGHT_BG)
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.0)
    c.roundRect(table_x, y - recap_h, table_w, recap_h, 2.5 * mm, fill=1, stroke=1)

    moy_txt = f"{float(moyenne):.2f} / 20" if moyenne is not None else "N/A"
    moy_color = SUCCESS_GREEN if (moyenne is not None and float(moyenne) >= 10) else DANGER_RED

    # 3 blocs : Nombre de notes | Moyenne Générale | Mention
    tiers = table_w / 3
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica-Bold", 8)
    c.drawCentredString(table_x + tiers * 0.5, y - 7 * mm, "MATIÈRES ÉVALUÉES")
    c.drawCentredString(table_x + tiers * 1.5, y - 7 * mm, "MOYENNE GÉNÉRALE")
    c.drawCentredString(table_x + tiers * 2.5, y - 7 * mm, "MENTION")

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(table_x + tiers * 0.5, y - 16 * mm, str(len(notes)))

    c.setFillColor(moy_color)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(table_x + tiers * 1.5, y - 16 * mm, moy_txt)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 12.5)
    c.drawCentredString(table_x + tiers * 2.5, y - 16 * mm, mention.upper())

    # Séparateurs verticaux dans l'encadré récapitulatif
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.6)
    c.line(table_x + tiers, y - 3 * mm, table_x + tiers, y - recap_h + 3 * mm)
    c.line(table_x + 2 * tiers, y - 3 * mm, table_x + 2 * tiers, y - recap_h + 3 * mm)

    # Zone basse : QR Code d'authenticité (avec lien) à gauche + Signature autorité à droite
    y_bas = 28 * mm
    url_verif, token = construire_url_verification(request, "releve", inscription.id, extra=mois_str)
    qr_img = generer_qr_imagereader(url_verif, box_size=8, border=2)

    c.setFillColor(colors.white)
    c.setStrokeColor(BORDER_GRAY)
    c.roundRect(20 * mm, y_bas, 78 * mm, 40 * mm, 2 * mm, fill=1, stroke=1)
    c.drawImage(qr_img, 23 * mm, y_bas + 5 * mm, width=30 * mm, height=30 * mm)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(56 * mm, y_bas + 30 * mm, "AUTHENTICITÉ DU RELEVÉ")
    c.setFillColor(TEXT_DARK)
    c.setFont("Helvetica", 7)
    c.drawString(56 * mm, y_bas + 23.5 * mm, "Scannez ce QR Code pour")
    c.drawString(56 * mm, y_bas + 19.5 * mm, "vérifier en ligne l'authenticité")
    c.drawString(56 * mm, y_bas + 15.5 * mm, "de ce relevé de notes.")
    c.setFillColor(BLUE_ACCENT)
    c.setFont("Helvetica-Bold", 7)
    c.drawString(56 * mm, y_bas + 8.5 * mm, f"Clé : {token[:14]}")

    _dessiner_signature_et_cachet(c, largeur - 52 * mm, y_bas + 1 * mm, school)
    _dessiner_pied_de_page(c, largeur, school, ref_doc)


def generer_releves_notes_pdf(inscriptions, mois_str, request=None):
    """
    Génère un PDF unique contenant un relevé de notes mensuel par page
    pour chaque inscription fournie.
    """
    inscriptions = list(inscriptions)
    school = get_school_info()
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Relevé de notes {mois_str} - smartPreschool")

    for idx, inscription in enumerate(inscriptions):
        if idx > 0:
            c.showPage()
        _dessiner_page_releve(c, inscription, mois_str, school, request=request)

    c.save()
    return buf.getvalue()
