"""
Connexion par le visage (facultative, sans mot de passe), entièrement calculée en local avec OpenCV.

- YuNet (détection) trouve le visage et 5 points de repère (yeux, nez, coins de la bouche) ;
- SFace (reconnaissance) transforme le visage aligné en une empreinte de 128 nombres.
  Deux empreintes de la même personne ont une similarité cosinus élevée (≈ 0,6 à 0,95),
  deux personnes différentes une similarité basse (≈ 0 à 0,3).

Ce qui est conservé : l'empreinte seule, chiffrée (Fernet), jamais la photo.

Contre une photo ou une vidéo rejouée, la connexion est un défi : le serveur tire au hasard
« tournez la tête à gauche / à droite ». Le navigateur envoie une image de face puis une image tournée :
le sens de rotation est mesuré sur les points de repère (position du nez entre les yeux). Une photo
imprimée ne tourne pas, une vidéo enregistrée à l'avance n'a qu'une chance sur deux d'être dans le bon
sens, et le défi ne sert qu'une fois, pendant VISAGE_DEFI_DUREE secondes.

Le visage seul reste un facteur plus faible qu'un mot de passe (sosie, jumeau, vidéo truquée) :
la connexion par le visage n'est donc acceptée que sur un appareil déjà utilisé avec le mot de passe,
et jamais quand la connexion paraît suspecte (detection.py). La 2FA, si elle est active, reste demandée.

Les modèles (≈ 38 Mo) sont téléchargés au premier usage dans VISAGE_MODELES_DIR, empreinte SHA-256 vérifiée.
"""
import base64
import binascii
import hashlib
import logging
import secrets
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.core import signing

logger = logging.getLogger(__name__)

_ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
MODELES = {
    "detection": (
        "face_detection_yunet_2023mar.onnx",
        _ZOO + "face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "reconnaissance": (
        "face_recognition_sface_2021dec.onnx",
        _ZOO + "face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}

IMAGE_MAX_OCTETS = 2 * 1024 * 1024
IMAGE_LARGEUR_MAX = 640
VISAGE_TAILLE_MIN = 70  # largeur minimale du visage, en pixels, après redimensionnement
NETTETE_MIN = 25.0  # variance du laplacien : en dessous, l'image est trop floue
LACET_FACE_MAX = 0.18  # |lacet| d'une image « de face »
LACET_TOURNE_MIN = 0.22  # |lacet| minimal d'une tête tournée
COHERENCE_MIN = 0.5  # similarité minimale entre les images d'une même activation
MEME_PERSONNE_DEFI = 0.3  # image tournée vs image de face (la rotation fait baisser la similarité)
IMAGES_ACTIVATION = 3

GAUCHE, DROITE = "gauche", "droite"
SEL_DEFI = "moubedra.visage-defi"
SEL_CLE = "moubedra.visage-empreinte"


class ErreurVisage(Exception):
    """Image inutilisable : le message s'adresse à l'utilisateur, le code au front."""

    def __init__(self, message, code="image_invalide"):
        super().__init__(message)
        self.message, self.code = message, code


@dataclass
class Visage:
    empreinte: object  # numpy.ndarray (128,), normée
    lacet: float  # < 0 : tête tournée vers sa droite, > 0 : vers sa gauche
    largeur: float


# --------------------------------------------------------------------------- modèles
_verrou = threading.Lock()
_modeles = {}


def _telecharger(nom_fichier, url, sha256, dossier):
    chemin = Path(dossier) / nom_fichier
    if chemin.exists() and hashlib.sha256(chemin.read_bytes()).hexdigest() == sha256:
        return chemin
    Path(dossier).mkdir(parents=True, exist_ok=True)
    logger.info("Téléchargement du modèle %s", nom_fichier)
    with urllib.request.urlopen(url, timeout=120) as reponse:  # noqa: S310 (URL fixe, HTTPS)
        contenu = reponse.read()
    if hashlib.sha256(contenu).hexdigest() != sha256:
        raise RuntimeError(f"Empreinte SHA-256 inattendue pour {nom_fichier} : téléchargement refusé.")
    temporaire = chemin.with_suffix(".tmp")
    temporaire.write_bytes(contenu)
    temporaire.replace(chemin)
    return chemin


def telecharger_modeles():
    dossier = settings.VISAGE_MODELES_DIR
    return {cle: _telecharger(*infos, dossier) for cle, infos in MODELES.items()}


def _charger():
    """Détecteur et reconnaisseur OpenCV, créés une fois (à appeler sous `_verrou`)."""
    if not _modeles:
        import cv2

        journal_cv = getattr(getattr(cv2, "utils", None), "logging", None)
        if journal_cv is not None:  # erreurs seulement : OpenCV 5 affiche des avertissements sans importance
            journal_cv.setLogLevel(journal_cv.LOG_LEVEL_ERROR)
        chemins = telecharger_modeles()
        _modeles["detection"] = cv2.FaceDetectorYN.create(str(chemins["detection"]), "", (320, 320), 0.8, 0.3, 5)
        _modeles["reconnaissance"] = cv2.FaceRecognizerSF.create(str(chemins["reconnaissance"]), "")
    return _modeles["detection"], _modeles["reconnaissance"]


# --------------------------------------------------------------------------- images
def decoder_image(donnees):
    """Image envoyée par le navigateur (data URL ou base64 JPEG/PNG/WebP) -> tableau BGR redimensionné."""
    import cv2
    import numpy as np

    if not isinstance(donnees, str) or not donnees:
        raise ErreurVisage("Image manquante.")
    if donnees.startswith("data:"):
        entete, _, donnees = donnees.partition(",")
        if not entete.endswith(";base64") or entete[5:].split(";")[0] not in {"image/jpeg", "image/png", "image/webp"}:
            raise ErreurVisage("Format d'image non pris en charge.")
    if len(donnees) > IMAGE_MAX_OCTETS * 4 // 3 + 4:
        raise ErreurVisage("Image trop lourde.")
    try:
        brut = base64.b64decode(donnees, validate=True)
    except (binascii.Error, ValueError):
        raise ErreurVisage("Image illisible.")
    image = cv2.imdecode(np.frombuffer(brut, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ErreurVisage("Image illisible.")
    hauteur, largeur = image.shape[:2]
    if largeur > IMAGE_LARGEUR_MAX:
        image = cv2.resize(image, (IMAGE_LARGEUR_MAX, round(hauteur * IMAGE_LARGEUR_MAX / largeur)))
    return image


def lacet(repere):
    """
    Rotation gauche/droite de la tête, d'après les points de repère YuNet (image non inversée) :
    position horizontale du nez par rapport au milieu des yeux, rapportée à l'écart entre les yeux.
    ≈ 0 de face ; > 0 quand la personne tourne la tête vers SA gauche, < 0 vers sa droite.
    """
    oeil_a, oeil_b, nez = repere[4:6], repere[6:8], repere[8:10]
    ecart = abs(float(oeil_b[0] - oeil_a[0])) or 1.0
    return float((nez[0] - (oeil_a[0] + oeil_b[0]) / 2) / ecart)


def analyser_image(image):
    """Un seul visage net et assez grand -> Visage ; sinon ErreurVisage avec un conseil précis."""
    import cv2
    import numpy as np

    if cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() < NETTETE_MIN:
        raise ErreurVisage("Image trop floue : restez immobile et éclairez votre visage.", "image_floue")
    with _verrou:
        detecteur, reconnaisseur = _charger()
        detecteur.setInputSize((image.shape[1], image.shape[0]))
        _, visages = detecteur.detect(image)
        if visages is None or len(visages) == 0:
            raise ErreurVisage("Aucun visage détecté : placez votre visage au centre, bien éclairé.", "aucun_visage")
        if len(visages) > 1:
            raise ErreurVisage("Plusieurs visages détectés : une seule personne doit être face à la caméra.", "plusieurs_visages")
        repere = visages[0]
        if repere[2] < VISAGE_TAILLE_MIN:
            raise ErreurVisage("Visage trop loin : rapprochez-vous de la caméra.", "visage_trop_petit")
        empreinte = reconnaisseur.feature(reconnaisseur.alignCrop(image, repere)).flatten().astype(np.float32)
    norme = float(np.linalg.norm(empreinte)) or 1.0
    return Visage(empreinte=empreinte / norme, lacet=lacet(repere), largeur=float(repere[2]))


def similarite(a, b):
    import numpy as np

    return float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1.0))


# --------------------------------------------------------------------------- stockage chiffré
def _fernet():
    from cryptography.fernet import Fernet

    secret = settings.VISAGE_CLE or settings.SECRET_KEY
    cle = hashlib.sha256(f"{SEL_CLE}:{secret}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(cle))


def chiffrer(empreinte):
    import numpy as np

    return _fernet().encrypt(np.asarray(empreinte, dtype=np.float32).tobytes())


def dechiffrer(donnees):
    """Empreinte déchiffrée, ou None si la clé a changé (l'utilisateur devra réactiver la fonction)."""
    import numpy as np
    from cryptography.fernet import InvalidToken

    try:
        return np.frombuffer(_fernet().decrypt(bytes(donnees)), dtype=np.float32)
    except InvalidToken:
        return None


# --------------------------------------------------------------------------- activation
def empreinte_activation(images):
    """
    IMAGES_ACTIVATION images de face -> empreinte moyenne (normée).
    Refuse si une image n'est pas de face ou si les images ne montrent pas la même personne.
    """
    import numpy as np

    visages = []
    for image in images:
        visage = analyser_image(decoder_image(image))
        if abs(visage.lacet) > LACET_FACE_MAX:
            raise ErreurVisage("Regardez bien la caméra de face pendant l'enregistrement.", "pas_de_face")
        visages.append(visage)
    for i, a in enumerate(visages):
        for b in visages[i + 1:]:
            if similarite(a.empreinte, b.empreinte) < COHERENCE_MIN:
                raise ErreurVisage("Les images ne montrent pas la même personne : recommencez.", "images_incoherentes")
    moyenne = np.mean([v.empreinte for v in visages], axis=0)
    return moyenne / (float(np.linalg.norm(moyenne)) or 1.0)


def compte_du_meme_visage(empreinte, sauf_utilisateur):
    """Autre compte dont l'empreinte correspond (une personne = une connexion par le visage), ou None."""
    from .models import EmpreinteVisage

    for autre in EmpreinteVisage.objects.exclude(utilisateur=sauf_utilisateur).select_related("utilisateur").iterator():
        stockee = dechiffrer(autre.empreinte)
        if stockee is not None and similarite(empreinte, stockee) >= settings.VISAGE_SEUIL:
            return autre.utilisateur
    return None


# --------------------------------------------------------------------------- défi de connexion
def creer_defi(email):
    """
    Jeton signé : e-mail, sens de rotation demandé, nonce. Il est remis pour n'importe quelle adresse
    (même sans compte ni visage enregistré) : la réponse ne révèle pas qui a activé la fonction.
    """
    direction = secrets.choice((GAUCHE, DROITE))
    jeton = signing.dumps({"e": (email or "").strip().lower(), "d": direction, "n": secrets.token_hex(12)}, salt=SEL_DEFI)
    return jeton, direction


def lire_defi(jeton):
    """{e, d, n} si le jeton est authentique et récent, sinon None."""
    try:
        return signing.loads(jeton, salt=SEL_DEFI, max_age=settings.VISAGE_DEFI_DUREE)
    except signing.BadSignature:
        return None


def verifier_defi(direction, face, tourne):
    """Image de face, puis tête tournée dans le sens demandé, par la même personne."""
    if abs(face.lacet) > LACET_FACE_MAX:
        return False
    if direction == GAUCHE and tourne.lacet < LACET_TOURNE_MIN:
        return False
    if direction == DROITE and tourne.lacet > -LACET_TOURNE_MIN:
        return False
    return similarite(face.empreinte, tourne.empreinte) >= MEME_PERSONNE_DEFI
