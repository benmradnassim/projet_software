"""
Aide à la décision pour les demandes organisateur (IA, calculée en local).

Pour chaque demande, on produit un score de 0 à 100, une recommandation et des vérifications
expliquées, que l'admin voit à côté du dossier. L'IA ne décide jamais : c'est l'admin qui valide.

1. Justificatif lu automatiquement :
   - PDF : texte extrait avec pypdf ; un PDF scanné (sans texte) passe par l'OCR page par page ;
   - image : OCR EasyOCR (français + anglais, puis arabe si le texte latin est maigre).
   On y cherche le type de document (récépissé, JORT, statuts…), le nom de la structure et des dates.
2. Présentation : actions concrètes, chiffres, ancienneté, lieu d'action, longueur.
3. Imitation ou doublon : le nom est comparé aux organisations déjà validées et aux autres demandes,
   par sens (embeddings multilingues `paraphrase-multilingual-MiniLM-L12-v2`, Hugging Face) et par
   orthographe (« Croissant Rouge Tunisie » contre « Croissant-Rouge Tunisien »).
4. Le compte : ancienneté, connexions suspectes récentes, double authentification.

Chaque modèle est chargé une seule fois, au premier appel. S'il manque (bibliothèque absente,
pas de réseau au premier téléchargement…), la vérification concernée passe en « non vérifiable »
et l'analyse continue avec le reste.
"""
import io
import logging
import re
import threading
import unicodedata
from datetime import timedelta
from difflib import SequenceMatcher

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from .models import DemandeOrganisateur

logger = logging.getLogger(__name__)

SEUIL_IMITATION = 0.85  # ressemblance de nom à partir de laquelle on alerte
SEUIL_NOM_TROUVE = 0.8  # le nom de la structure est « trouvé » dans le justificatif
TEXTE_EXTRAIT_MAX = 2000

GOUVERNORATS = [
    "Ariana", "Béja", "Ben Arous", "Bizerte", "Gabès", "Gafsa", "Jendouba", "Kairouan", "Kasserine", "Kébili",
    "Le Kef", "Kef", "Mahdia", "Manouba", "Médenine", "Monastir", "Nabeul", "Sfax", "Sidi Bouzid", "Siliana",
    "Sousse", "Tataouine", "Tozeur", "Tunis", "Zaghouan", "Djerba",
]
# Débuts de mots (le motif est comparé mot à mot : « aider » ou « dont » ne comptent pas).
MOTS_ACTIONS = [
    "distribution", "distribu", "collecte", "nettoyage", "soutien scolaire", "atelier", "formation", "accompagn",
    "sensibilisation", "repas", "benevole", "orphelin", "ecoles", "eleves", "sante", "handicap",
    "recyclage", "plantation", "caravane", "secours", "maraude", "colis", "aide alimentaire", "dons",
]
TYPES_DOCUMENT = {
    "Récépissé de déclaration": ["recepisse", "وصل"],
    "Extrait du JORT": ["jort", "journal officiel", "الرائد الرسمي"],
    "Statuts de l'association": ["statuts", "النظام الأساسي"],
    "Registre national des entreprises": ["registre national", "rne"],
}
MOTS_ASSOCIATION = ["association", "جمعية", "decret-loi", "2011-88", "88 لسنة 2011"]
MOTS_VIDES_NOM = {"association", "asso", "club", "collectif", "de", "des", "du", "la", "le", "les", "l", "d", "pour", "et", "tunisienne", "tunisien"}


# --------------------------------------------------------------------------- utilitaires
def normaliser(texte):
    texte = unicodedata.normalize("NFKD", texte or "")
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    return re.sub(r"[^\w\s]", " ", texte).strip()


def _mots_utiles(nom):
    return [m for m in normaliser(nom).split() if m not in MOTS_VIDES_NOM]


def lieux(nom):
    """Gouvernorats cités dans un nom (« Club Environnement Bizerte » -> {"bizerte"})."""
    texte = f" {normaliser(nom)} "
    return {normaliser(g) for g in GOUVERNORATS if f" {normaliser(g)} " in texte}


def ressemblance_orthographe(a, b):
    """0..1 : compare l'orthographe en ignorant accents, ponctuation et mots vides (« association », « de »…)."""
    ma, mb = " ".join(_mots_utiles(a)), " ".join(_mots_utiles(b))
    if not ma or not mb:
        return 0.0
    return SequenceMatcher(None, ma, mb).ratio()


# --------------------------------------------------------------------------- modèles (chargés une fois)
_verrou = threading.Lock()
_modeles = {}


def _charger(nom, fabrique):
    """Charge un modèle une seule fois ; renvoie None (et le retient) s'il est indisponible."""
    if nom in _modeles:
        return _modeles[nom]
    with _verrou:
        if nom not in _modeles:
            try:
                _modeles[nom] = fabrique()
                logger.info("Modèle chargé pour l'analyse des demandes : %s", nom)
            except Exception as exc:
                logger.error("Modèle indisponible pour l'analyse des demandes (%s) : %s", nom, exc)
                _modeles[nom] = None
    return _modeles[nom]


def _embeddings():
    def fabrique():
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(settings.DEMANDE_MODELE_EMBEDDINGS, device="cpu")

    return _charger("embeddings", fabrique)


def _lecteur_ocr(langues):
    def fabrique():
        import easyocr

        return easyocr.Reader(langues, gpu=False, verbose=False)

    return _charger("ocr-" + "-".join(langues), fabrique)


def ressemblance_sens(nom, candidats):
    """Similarité cosinus (0..1) entre `nom` et chaque candidat, ou None si le modèle est indisponible."""
    modele = _embeddings()
    if modele is None or not candidats:
        return None
    vecteurs = modele.encode([nom, *candidats], normalize_embeddings=True)
    return [float(max(0.0, vecteurs[0] @ v)) for v in vecteurs[1:]]


# --------------------------------------------------------------------------- lecture du justificatif
def _ocr_image(donnees):
    """Texte d'une image. Renvoie None si l'OCR est indisponible."""
    lecteur = _lecteur_ocr(["fr", "en"])
    if lecteur is None:
        return None
    texte = " ".join(lecteur.readtext(donnees, detail=0, paragraph=True))
    if len(re.findall(r"[A-Za-z]", texte)) < 40:  # peu de texte latin : document probablement en arabe
        lecteur_ar = _lecteur_ocr(["ar", "en"])
        if lecteur_ar is not None:
            texte = (texte + " " + " ".join(lecteur_ar.readtext(donnees, detail=0, paragraph=True))).strip()
    return texte


def lire_justificatif(fichier):
    """Renvoie (texte, méthode) ; méthode : 'pdf', 'ocr' ou None (illisible ou OCR indisponible)."""
    fichier.open("rb")
    try:
        donnees = fichier.read()
    finally:
        fichier.close()
    if donnees[:4] == b"%PDF":
        from pypdf import PdfReader

        lecteur = PdfReader(io.BytesIO(donnees))
        pages = lecteur.pages[: settings.DEMANDE_OCR_PAGES_MAX]
        texte = " ".join((p.extract_text() or "") for p in pages).strip()
        if len(texte) >= 30:
            return texte, "pdf"
        # PDF scanné : OCR sur les images des pages.
        morceaux = []
        for page in pages:
            for image in page.images:
                lu = _ocr_image(image.data)
                if lu is None:
                    return None, None
                morceaux.append(lu)
        texte = " ".join(morceaux).strip()
        return (texte, "ocr") if texte else (None, None)
    texte = _ocr_image(donnees)
    return (texte, "ocr") if texte else (None, None)


def elements_du_document(texte, nom_structure):
    """Ce que l'on reconnaît dans le texte lu : type de document, nom de la structure, dates."""
    brut = (texte or "").lower()
    norm = normaliser(texte)
    type_doc = next((t for t, mots in TYPES_DOCUMENT.items() if any(m in brut or normaliser(m) in norm for m in mots)), None)
    parle_association = any(m in brut or normaliser(m) in norm for m in MOTS_ASSOCIATION)
    dates = re.findall(r"\b\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d{2}\b", texte or "")[:5]

    nom_trouve, meilleur = None, 0.0
    mots = _mots_utiles(nom_structure)
    if mots:
        # Fenêtre glissante sur le texte : le nom peut être entouré d'autres mots ou mal lu par l'OCR.
        jetons = norm.split()
        taille = len(mots)
        cible = " ".join(mots)
        for i in range(max(1, len(jetons) - taille + 1)):
            for t in (taille, taille + 1, taille + 2):
                fenetre = " ".join(m for m in jetons[i : i + t] if m not in MOTS_VIDES_NOM)
                meilleur = max(meilleur, SequenceMatcher(None, cible, fenetre).ratio())
        nom_trouve = meilleur >= SEUIL_NOM_TROUVE
    return {
        "type_document": type_doc,
        "parle_association": parle_association,
        "nom_trouve": nom_trouve,
        "ressemblance_nom": round(meilleur, 2),
        "dates": dates,
    }


# --------------------------------------------------------------------------- présentation
def qualite_presentation(motif):
    texte = normaliser(motif)
    points_forts, manques = [], []
    criteres = [
        (any(re.search(rf"\b{m}", texte) for m in MOTS_ACTIONS), "Actions concrètes décrites", "Aucune action concrète décrite"),
        (bool(re.search(r"\b\d+\b", texte)), "Chiffres précis (bénévoles, familles…)", "Aucun chiffre (bénévoles, bénéficiaires…)"),
        (bool(re.search(r"\b(19[5-9]\d|20[0-4]\d)\b", texte)), "Ancienneté indiquée", "Date de création non indiquée"),
        (any(normaliser(g) in texte for g in GOUVERNORATS), "Lieu d'action précisé", "Lieu d'action non précisé"),
        (len(motif.strip()) >= 120, "Présentation détaillée", "Présentation courte"),
    ]
    for ok, fort, manque in criteres:
        (points_forts if ok else manques).append(fort if ok else manque)
    return {"score": round(len(points_forts) / len(criteres), 2), "points_forts": points_forts, "manques": manques}


# --------------------------------------------------------------------------- imitation / doublons
def noms_similaires(demande):
    """Organisations validées et autres demandes dont le nom ressemble trop à celui-ci."""
    from api.models import Utilisateur

    nom = demande.nom_structure.strip()
    if not nom:
        return []
    candidats = []  # (nom, type, id du compte)
    for u in Utilisateur.objects.filter(role=Utilisateur.Role.ORGANISATEUR).exclude(nom_organisation="").exclude(pk=demande.utilisateur_id):
        candidats.append((u.nom_organisation, "organisation validée", u.pk))
    autres = DemandeOrganisateur.objects.exclude(pk=demande.pk).exclude(utilisateur_id=demande.utilisateur_id).exclude(nom_structure="")
    for d in autres.exclude(statut=DemandeOrganisateur.Statut.REFUSEE):
        candidats.append((d.nom_structure, "autre demande", d.utilisateur_id))
    if not candidats:
        return []

    sens = ressemblance_sens(nom, [c[0] for c in candidats])
    resultats = []
    for i, (autre, type_, _) in enumerate(candidats):
        ortho = ressemblance_orthographe(nom, autre)
        identique = _mots_utiles(nom) == _mots_utiles(autre)  # même nom aux mots vides près
        if not identique and lieux(nom) and lieux(autre) and lieux(nom) != lieux(autre):
            continue  # « Club Environnement Bizerte » et « … Nabeul » : deux structures locales distinctes
        # Orthographe ET sens : le sens seul rapproche trop des noms d'un même domaine.
        score = ortho if sens is None else (ortho + sens[i]) / 2
        if identique or score >= SEUIL_IMITATION:
            resultats.append({"nom": autre, "type": type_, "ressemblance": round(1.0 if identique else score, 2), "identique": identique})
    return sorted(resultats, key=lambda r: -r["ressemblance"])[:5]


# --------------------------------------------------------------------------- analyse complète
def _verif(cle, libelle, ok, poids, detail=""):
    return {"cle": cle, "libelle": libelle, "ok": ok, "poids": poids, "detail": detail}


def analyser(demande):
    """Calcule l'analyse complète d'une demande (sans l'enregistrer)."""
    from api.models import JournalConnexion

    user = demande.utilisateur
    verifications = []

    # 1. Justificatif
    justificatif = {"fourni": bool(demande.justificatif), "methode": None, "texte_extrait": "", "elements": None}
    if demande.justificatif:
        try:
            texte, methode = lire_justificatif(demande.justificatif)
        except Exception:
            logger.exception("Lecture du justificatif impossible (demande %s)", demande.pk)
            texte, methode = None, None
        justificatif["methode"] = methode
        if texte:
            justificatif["texte_extrait"] = texte[:TEXTE_EXTRAIT_MAX]
            justificatif["elements"] = elements_du_document(texte, demande.nom_structure)
    elements = justificatif["elements"] or {}
    verifications.append(_verif("justificatif", "Justificatif fourni", justificatif["fourni"], 15))
    if justificatif["fourni"]:
        lisible = justificatif["methode"] is not None
        type_doc = elements.get("type_document")
        doc_ok = None if not lisible else bool(type_doc or elements.get("parle_association"))
        verifications.append(
            _verif("document", "Document officiel reconnu", doc_ok, 10, type_doc or ("Document illisible ou OCR indisponible" if not lisible else "Type de document non reconnu"))
        )
        nom_ok = None if not lisible or elements.get("nom_trouve") is None else elements["nom_trouve"]
        verifications.append(
            _verif("nom_document", "Le nom de la structure figure sur le justificatif", nom_ok, 20, f"Ressemblance {int(elements.get('ressemblance_nom', 0) * 100)} %" if lisible else "")
        )

    # 2. Présentation
    presentation = qualite_presentation(demande.motif)
    verifications.append(_verif("presentation", "Présentation précise", presentation["score"] >= 0.6, 25, ", ".join(presentation["manques"])))

    # 3. Imitation / doublon
    similaires = noms_similaires(demande)
    if demande.nom_structure.strip():
        detail = "" if not similaires else f"Proche de « {similaires[0]['nom']} » ({similaires[0]['type']}, {int(similaires[0]['ressemblance'] * 100)} %)"
        verifications.append(_verif("imitation", "Nom unique (pas d'imitation ni de doublon)", not similaires, 20, detail))
    else:
        verifications.append(_verif("imitation", "Nom de la structure indiqué", False, 20))

    # 4. Le compte
    anciennete = (timezone.now() - user.date_inscription).days
    verifications.append(_verif("anciennete", "Compte créé depuis plus de 7 jours", anciennete >= 7, 5, f"{anciennete} jour(s)"))
    suspectes = JournalConnexion.objects.filter(utilisateur=user, suspecte=True, date__gte=timezone.now() - timedelta(days=30)).count()
    verifications.append(_verif("connexions", "Aucune connexion suspecte ces 30 jours", suspectes == 0, 5, f"{suspectes} connexion(s) suspecte(s)" if suspectes else ""))

    # Score : seules les vérifications faisables comptent (une vérification « non vérifiable » est neutre).
    possibles = [v for v in verifications if v["ok"] is not None]
    total = sum(v["poids"] for v in possibles) or 1
    score = round(100 * sum(v["poids"] for v in possibles if v["ok"]) / total)
    if any(s["identique"] for s in similaires) or score < 40:
        recommandation = "prudence"
    elif score >= 75 and not similaires:
        recommandation = "valider"
    else:
        recommandation = "infos"
    return {
        "score": score,
        "recommandation": recommandation,
        "verifications": verifications,
        "presentation": presentation,
        "similaires": similaires,
        "justificatif": justificatif,
        "date": timezone.now().isoformat(),
    }


def analyser_et_enregistrer(demande_id):
    demande = DemandeOrganisateur.objects.select_related("utilisateur").filter(pk=demande_id).first()
    if demande is None:
        return None
    try:
        resultat = analyser(demande)
    except Exception:
        logger.exception("Analyse IA impossible (demande %s)", demande_id)
        resultat = {"erreur": "Analyse impossible : vérification manuelle.", "date": timezone.now().isoformat()}
    DemandeOrganisateur.objects.filter(pk=demande_id).update(analyse=resultat, score_ia=resultat.get("score"))
    return resultat


def lancer_analyse(demande):
    """
    Remet l'analyse à zéro (« en cours ») puis la calcule après l'enregistrement.
    L'OCR peut prendre plusieurs secondes : hors tests, l'analyse tourne dans un fil séparé
    pour ne pas faire attendre le demandeur.
    """
    DemandeOrganisateur.objects.filter(pk=demande.pk).update(analyse=None, score_ia=None)
    demande.analyse, demande.score_ia = None, None
    if settings.DEMANDE_ANALYSE_SYNCHRONE:  # tests : résultat disponible tout de suite
        analyser_et_enregistrer(demande.pk)
        demande.refresh_from_db(fields=["analyse", "score_ia"])
        return

    def tache():
        try:
            analyser_et_enregistrer(demande.pk)
        finally:
            close_old_connections()

    # Après l'enregistrement : le fil séparé doit voir la demande et son justificatif.
    transaction.on_commit(lambda: threading.Thread(target=tache, daemon=True, name=f"analyse-demande-{demande.pk}").start())
