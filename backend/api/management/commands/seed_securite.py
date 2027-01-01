"""
Données de démonstration du module « Auth & utilisateurs » : de quoi voir les fonctions IA dans le front.

- journal des connexions de plusieurs comptes : habitudes, échecs, connexions suspectes, connexions par
  le visage ; les scores de risque sont calculés par la vraie détection (detection.py), dans l'ordre
  chronologique, comme si les connexions avaient eu lieu ;
- demandes organisateur variées (solide, imitation d'un nom, trop vague, infos demandées, refusée…),
  avec de vrais justificatifs (PDF texte et image scannée), analysées par la vraie IA (analyse.py).

À lancer après `seed_demo`. Peut être relancée : rien n'est créé deux fois, rien n'est supprimé.
    python manage.py seed_securite            # avec l'analyse IA (1 à 3 min la première fois)
    python manage.py seed_securite --sans-ia  # sans l'analyse (rapide)
"""
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from api.components.demande_organisateur.analyse import analyser_et_enregistrer
from api.components.utilisateur import detection
from api.models import DemandeOrganisateur, JournalConnexion, Utilisateur

MOT_DE_PASSE = "MoubedraDemo2026!"

CHROME_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
EDGE_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0"

# Nom officiel des organisations existantes de seed_demo (utile pour repérer les noms imités).
ORGANISATIONS = {
    "contact@maindanslamain.tn": "Association Main dans la Main",
    "bonjour@vertmahdia.tn": "Collectif Vert Mahdia",
    "contact@bat.tn": "Banque Alimentaire Tunisienne",
    "hello@liregrandir.tn": "Association Lire et Grandir Kairouan",
}

DEMANDEURS = [
    ("leila.trabelsi@example.tn", "Leila", "Trabelsi", "Sousse"),
    ("karim.haddad@example.tn", "Karim", "Haddad", "Tunis"),
    ("olfa.riahi@example.tn", "Olfa", "Riahi", "Bizerte"),
    ("walid.mansour@example.tn", "Walid", "Mansour", "Gabès"),
    ("salma.bouzid@example.tn", "Salma", "Bouzid", "Monastir"),
    ("youssef.gharbi@example.tn", "Youssef", "Gharbi", "Nabeul"),
]


# --------------------------------------------------------------------------- justificatifs
def _pdf_texte(lignes):
    """Petit PDF d'une page avec un vrai texte (lisible par pypdf, comme un document numérique)."""
    def echapper(texte):
        return texte.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    flux = b"BT\n/F1 13 Tf\n60 780 Td\n16 TL\n"
    for taille, texte in lignes:
        flux += f"/F1 {taille} Tf\n".encode() + b"(" + echapper(texte) + b") Tj T*\n"
    flux += b"ET\n"
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"endstream",
    ]
    sortie, positions = b"%PDF-1.4\n", []
    for i, objet in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += f"{i} 0 obj\n".encode() + objet + b"\nendobj\n"
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    sortie += b"".join(f"{p:010d} 00000 n \n".encode() for p in positions)
    sortie += f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return sortie


def _image_scannee(lignes):
    """Image PNG d'un document « scanné » (lu par OCR)."""
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1240, 900), (250, 249, 244))
    dessin = ImageDraw.Draw(image)
    y = 70
    for taille, texte in lignes:
        try:
            police = ImageFont.truetype("arial.ttf", taille * 2)
        except OSError:
            police = ImageFont.load_default(size=taille * 2)
        dessin.text((80, y), texte, fill=(25, 25, 35), font=police)
        y += taille * 2 + 26
    sortie = BytesIO()
    image.rotate(0.6, fillcolor=(250, 249, 244)).save(sortie, format="PNG")
    return sortie.getvalue()


def _recepisse(nom, gouvernorat, date, numero):
    return [
        (11, "RÉPUBLIQUE TUNISIENNE"),
        (11, f"Gouvernorat de {gouvernorat}"),
        (11, ""),
        (16, "RÉCÉPISSÉ DE DÉCLARATION D'ASSOCIATION"),
        (11, ""),
        (12, f"Dénomination : {nom}"),
        (12, f"Siège social : {gouvernorat}"),
        (12, f"Date de la déclaration : {date}"),
        (12, f"Numéro d'enregistrement : {numero}"),
        (12, "Conformément au décret-loi n° 2011-88 du 24 septembre 2011 portant organisation des associations."),
        (11, ""),
        (11, f"Fait à {gouvernorat}, le {date}"),
    ]


# Nom de la structure, motif, justificatif (None | ("pdf" | "png", lignes)), statut, message de l'admin.
DEMANDES = {
    "leila.trabelsi@example.tn": (
        "Association Jeunesse Solidaire Sousse",
        "Depuis 2019, notre association organise chaque mois des collectes de vêtements et des maraudes à Sousse "
        "auprès d'une centaine de familles et de personnes âgées isolées. Nous animons aussi du soutien scolaire "
        "pour 40 enfants du quartier Bouhsina avec 25 bénévoles. Nous souhaitons publier nos campagnes de dons "
        "et nos événements sur moubedra pour recruter de nouveaux bénévoles.",
        ("pdf", _recepisse("Association Jeunesse Solidaire Sousse", "Sousse", "14/03/2019", "2019S04127")),
        DemandeOrganisateur.Statut.EN_ATTENTE,
        "",
    ),
    "karim.haddad@example.tn": (
        "Banque Alimentaire Tunisie",
        "Nous collectons des denrées alimentaires pour les familles dans le besoin à Tunis et nous voulons lancer "
        "des campagnes de dons sur la plateforme.",
        None,
        DemandeOrganisateur.Statut.EN_ATTENTE,
        "",
    ),
    "olfa.riahi@example.tn": (
        "Club Environnement Bizerte",
        "Le club nettoie les plages de Bizerte chaque été depuis 2021 et plante des arbres avec les écoles de la "
        "ville. Nous organisons aussi des ateliers de tri des déchets pour les jeunes.",
        ("png", _recepisse("Club Environnement Bizerte", "Bizerte", "02/06/2021", "2021B00981")),
        DemandeOrganisateur.Statut.EN_ATTENTE,
        "",
    ),
    "walid.mansour@example.tn": (
        "Les amis du quartier",
        "On veut aider les gens du quartier et faire des activités ensemble, c'est important pour nous.",
        None,
        DemandeOrganisateur.Statut.INFOS,
        "Merci pour votre demande. Pouvez-vous préciser vos actions (quoi, où, pour qui) et joindre le récépissé "
        "de déclaration de votre association ?",
    ),
    "salma.bouzid@example.tn": (
        "Association Main dans la Main",
        "Association caritative qui aide les familles nécessiteuses.",
        None,
        DemandeOrganisateur.Statut.REFUSEE,
        "Ce nom est déjà utilisé par une organisation validée sur moubedra. Si vous faites partie de cette "
        "association, demandez à ses responsables de vous ajouter.",
    ),
    "youssef.gharbi@example.tn": (
        "Association Sourire d'Enfant Nabeul",
        "Depuis 2018, nous accompagnons 60 enfants hospitalisés à l'hôpital régional de Nabeul : ateliers de "
        "dessin, lecture et distribution de jouets chaque semaine avec 18 bénévoles.",
        ("pdf", _recepisse("Association Sourire d'Enfant Nabeul", "Nabeul", "09/11/2018", "2018N07733")),
        DemandeOrganisateur.Statut.ACCEPTEE,
        "",
    ),
}


# --------------------------------------------------------------------------- journal des connexions
MAISON = "196.203.10.25"
BUREAU = "197.14.52.8"
MOBILE = "102.157.3.14"


def _profil(jours, heure, ip, ua, resultat=JournalConnexion.Resultat.REUSSIE, echecs=0, methode=JournalConnexion.Methode.MOT_DE_PASSE):
    return {"jours": jours, "heure": heure, "ip": ip, "ua": ua, "resultat": resultat, "echecs": echecs, "methode": methode}


def _habitudes(n, ip=MAISON, ua=CHROME_WINDOWS, heures=(9, 13, 20), depuis=40, methode_tous_les=0):
    liste = []
    for i in range(n):
        methode = JournalConnexion.Methode.VISAGE if methode_tous_les and i % methode_tous_les == methode_tous_les - 1 else JournalConnexion.Methode.MOT_DE_PASSE
        liste.append(_profil(depuis - i * depuis / n, heures[i % len(heures)] + (i % 3) * 0.3, ip, ua, methode=methode))
    return liste


R = JournalConnexion.Resultat
SCENARIOS = {
    # Citoyenne démo : habitudes stables, une connexion suspecte (nouvel appareil + réseau), un essai raté.
    "nour.saada@example.tn": _habitudes(14, methode_tous_les=4)
    + [
        _profil(9, 3.2, "41.226.7.80", FIREFOX_LINUX, R.ECHEC_MOT_DE_PASSE),
        _profil(8.99, 3.25, "41.226.7.80", FIREFOX_LINUX, R.ECHEC_MOT_DE_PASSE, echecs=1),
        _profil(8.98, 3.3, "41.226.7.80", FIREFOX_LINUX, R.ECHEC_MOT_DE_PASSE, echecs=2),
        _profil(8.97, 3.35, "41.226.7.80", FIREFOX_LINUX, R.VERIFICATION, echecs=3),
        _profil(2, 21, MOBILE, CHROME_ANDROID),
        _profil(0.5, 20.5, MAISON, CHROME_WINDOWS, methode=JournalConnexion.Methode.VISAGE),
    ],
    # Attaque probable : de nombreux échecs depuis l'étranger, puis une connexion vérifiée par e-mail.
    "yasmine.ayari@example.tn": _habitudes(10, ip=BUREAU, ua=EDGE_WINDOWS, heures=(8, 12, 17))
    + [_profil(4.1 - k * 0.001, 2.5, "185.220.101.44", FIREFOX_LINUX, R.ECHEC_MOT_DE_PASSE, echecs=k) for k in range(4)]
    + [_profil(4.09, 2.6, "185.220.101.44", FIREFOX_LINUX, R.VERIFICATION, echecs=4)],
    # Nouveau téléphone : suspecte, mais vérifiée avec le code (devenue habituelle ensuite).
    "mehdi.bs@example.tn": _habitudes(9, heures=(18, 19, 22))
    + [_profil(6, 23.5, MOBILE, SAFARI_IPHONE), _profil(3, 19, MOBILE, SAFARI_IPHONE)],
    "marwa.ltifi@example.tn": _habitudes(12, ip=BUREAU, heures=(10, 14, 16))
    + [_profil(1, 11, "41.62.18.200", SAFARI_IPHONE)],
    "admin@moubedra.tn": _habitudes(16, ip=BUREAU, ua=CHROME_WINDOWS, heures=(8.5, 11, 15)) + [_profil(1.5, 0.5, "41.226.7.80", FIREFOX_LINUX)],
}


class Command(BaseCommand):
    help = "Ajoute des connexions (scores IA) et des demandes organisateur (analyse IA) de démonstration."

    def add_arguments(self, parser):
        parser.add_argument("--sans-ia", action="store_true", help="Ne pas lancer l'analyse IA des demandes (rapide).")

    def handle(self, *args, sans_ia=False, **options):
        self.noms_organisations()
        comptes = self.demandeurs()
        connexions = self.connexions()
        demandes = self.demandes(comptes, sans_ia)
        self.stdout.write(self.style.SUCCESS(
            f"Connexions ajoutées : {connexions} ; demandes organisateur ajoutées : {demandes}. "
            f"Comptes demandeurs : mot de passe {MOT_DE_PASSE}."
        ))

    def noms_organisations(self):
        for email, nom in ORGANISATIONS.items():
            Utilisateur.objects.filter(email=email, role=Utilisateur.Role.ORGANISATEUR, nom_organisation="").update(nom_organisation=nom)

    def demandeurs(self):
        comptes = {}
        for email, prenom, nom, ville in DEMANDEURS:
            user, cree = Utilisateur.objects.get_or_create(
                email=email,
                defaults={
                    "first_name": prenom, "prenom": prenom, "last_name": nom, "ville": ville,
                    "role": Utilisateur.Role.CITOYEN, "statut": Utilisateur.Statut.ACTIF,
                },
            )
            if cree:
                user.date_inscription = timezone.now() - timedelta(days=5 + len(comptes) * 30)
                user.set_password(MOT_DE_PASSE)
                user.save()
            elif user.role == Utilisateur.Role.UTILISATEUR:  # créés par une version précédente de cette commande
                Utilisateur.objects.filter(pk=user.pk).update(role=Utilisateur.Role.CITOYEN)
            comptes[email] = user
        return comptes

    def connexions(self):
        total = 0
        maintenant = timezone.now()
        for email, scenario in SCENARIOS.items():
            user = Utilisateur.objects.filter(email=email).first()
            if user is None:
                self.stdout.write(self.style.WARNING(f"{email} absent : lancez d'abord `python manage.py seed_demo`."))
                continue
            if user.connexions.exists():
                continue
            for etape in sorted(scenario, key=lambda e: -e["jours"]):
                date = (maintenant - timedelta(days=etape["jours"])).replace(hour=int(etape["heure"]), minute=int(etape["heure"] % 1 * 60))
                contexte = detection.Contexte(
                    ip=etape["ip"], reseau=detection.reseau_de(etape["ip"]), appareil=detection.appareil_de(etape["ua"]), user_agent=etape["ua"]
                )
                user.echecs_connexion = etape["echecs"]  # en mémoire seulement : contexte de l'analyse
                echec = etape["resultat"] == R.ECHEC_MOT_DE_PASSE
                analyse = detection.Analyse() if echec else detection.analyser(user, contexte, maintenant=date)
                JournalConnexion.objects.create(
                    utilisateur=user, date=date, ip=contexte.ip, reseau=contexte.reseau, appareil=contexte.appareil,
                    user_agent=contexte.user_agent, echecs_avant=etape["echecs"], resultat=etape["resultat"],
                    score_risque=None if echec else analyse.score, suspecte=analyse.suspecte, motifs=analyse.motifs,
                    methode=etape["methode"],
                )
                total += 1
            user.refresh_from_db(fields=["echecs_connexion"])
        return total

    def demandes(self, comptes, sans_ia):
        admin = Utilisateur.objects.filter(email="admin@moubedra.tn").first()
        creees = []
        for i, (email, (nom, motif, justificatif, statut, message)) in enumerate(DEMANDES.items()):
            user = comptes[email]
            if DemandeOrganisateur.objects.filter(utilisateur=user, nom_structure=nom).exists():
                continue
            demande = DemandeOrganisateur.objects.create(utilisateur=user, nom_structure=nom, motif=motif)
            if justificatif:
                format_, lignes = justificatif
                contenu = _pdf_texte(lignes) if format_ == "pdf" else _image_scannee(lignes)
                demande.justificatif.save(f"recepisse-{user.pk}.{format_}", ContentFile(contenu), save=False)
            demande.date_demande = timezone.now() - timedelta(days=i * 2 + 1, hours=i * 3)
            demande.statut = statut
            demande.message_admin = message
            if statut != DemandeOrganisateur.Statut.EN_ATTENTE:
                demande.traite_par, demande.date_traitement = admin, timezone.now() - timedelta(days=i)
            demande.save()
            DemandeOrganisateur.objects.filter(pk=demande.pk).update(date_demande=demande.date_demande)
            if statut == DemandeOrganisateur.Statut.ACCEPTEE:
                Utilisateur.objects.filter(pk=user.pk).update(
                    role=Utilisateur.Role.ORGANISATEUR, nom_organisation=nom, date_validation=demande.date_traitement
                )
            creees.append(demande)
        # Demandes plus anciennes (seed_demo…) jamais analysées : sinon l'admin les verrait « en cours » sans fin.
        creees += [d for d in DemandeOrganisateur.objects.filter(analyse__isnull=True) if d not in creees]
        if not sans_ia:
            for demande in creees:
                self.stdout.write(f"Analyse IA : {demande.nom_structure}…")
                resultat = analyser_et_enregistrer(demande.pk) or {}
                self.stdout.write(f"  score {resultat.get('score')} · {resultat.get('recommandation', resultat.get('erreur', ''))}")
        return sum(1 for d in creees if d.nom_structure in {n for n, *_ in DEMANDES.values()})
