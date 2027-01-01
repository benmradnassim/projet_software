from django.conf import settings
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.validators import UniqueValidator
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.settings import api_settings as jwt_settings

from api.components.utilisateur import detection, securite, visage
from api.models import (
    DemandeOrganisateur,
    DemandeParticipationCampagne,
    DemandeParticipationEvenement,
    EmpreinteVisage,
    JournalConnexion,
    Utilisateur,
)

EMAIL_DEJA_UTILISE = "Adresse e-mail déjà utilisée"


def email_unique():
    return UniqueValidator(queryset=Utilisateur.objects.all(), message=EMAIL_DEJA_UTILISE, lookup="iexact")


class UtilisateurSerializer(serializers.ModelSerializer):
    """Fiche complète d'un compte, sans mot de passe (profil personnel et vues admin)."""

    nom = serializers.CharField(source="last_name", required=False)
    prenom = serializers.CharField(required=False, allow_blank=True)
    nom_complet = serializers.ReadOnlyField()

    class Meta:
        model = Utilisateur
        # Le secret TOTP ne doit jamais quitter le serveur.
        exclude = ["password", "is_superuser", "groups", "user_permissions", "totp_secret", "totp_dernier_pas"]
        read_only_fields = [
            "id", "email", "role", "statut", "date_inscription", "date_validation", "is_staff", "is_active", "last_login",
            "echecs_connexion", "verrouille_jusqua", "totp_actif", "points",
        ]


class InscriptionSerializer(serializers.ModelSerializer):
    """
    US-UTIL-01 : création de compte par un visiteur.
    Compte « Association » : `nom_structure` et `motif_organisateur` (facultatifs, ensemble) créent en plus
    la demande organisateur, analysée par l'IA comme une demande déposée depuis l'espace citoyen.
    """

    email = serializers.EmailField(validators=[email_unique()])
    password = serializers.CharField(write_only=True, validators=[validate_password], style={"input_type": "password"})
    nom = serializers.CharField(source="last_name", max_length=150)
    prenom = serializers.CharField(max_length=100)
    telephone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    nom_structure = serializers.CharField(max_length=200, required=False, allow_blank=True, write_only=True)
    motif_organisateur = serializers.CharField(max_length=2000, required=False, allow_blank=True, write_only=True)

    class Meta:
        model = Utilisateur
        fields = ["id", "email", "password", "nom", "prenom", "telephone", "ville", "nom_structure", "motif_organisateur"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        nom, motif = attrs.get("nom_structure", "").strip(), attrs.get("motif_organisateur", "").strip()
        if nom or motif:
            if not nom:
                raise serializers.ValidationError({"nom_structure": "Entrez le nom de votre association."})
            if len(motif) < 40:
                raise serializers.ValidationError({"motif_organisateur": "Présentez votre association en 40 caractères minimum."})
        attrs["nom_structure"], attrs["motif_organisateur"] = nom, motif
        return attrs

    def validate_email(self, value):
        return Utilisateur.objects.normalize_email(value).lower()

    def create(self, validated_data):
        # Rôle et statut imposés côté serveur, quelles que soient les données envoyées.
        # Le compte reste « En attente » tant que le lien reçu par e-mail n'a pas été cliqué.
        from api.components.demande_organisateur.analyse import lancer_analyse

        nom_structure = validated_data.pop("nom_structure", "")
        motif = validated_data.pop("motif_organisateur", "")
        validated_data["first_name"] = validated_data["prenom"]
        with transaction.atomic():
            user = Utilisateur.objects.create_user(
                **validated_data, role=Utilisateur.Role.CITOYEN, statut=Utilisateur.Statut.EN_ATTENTE
            )
            if nom_structure:
                lancer_analyse(DemandeOrganisateur.objects.create(utilisateur=user, nom_structure=nom_structure, motif=motif))
        return user


class ProfilSerializer(UtilisateurSerializer):
    """US-UTIL-04 / 05 : profil personnel ; rôle, statut et date d'inscription non modifiables."""

    email = serializers.EmailField(required=False, validators=[email_unique()])
    presences_validees = serializers.SerializerMethodField()
    badges = serializers.SerializerMethodField()
    visage_actif = serializers.SerializerMethodField()

    class Meta(UtilisateurSerializer.Meta):
        read_only_fields = [f for f in UtilisateurSerializer.Meta.read_only_fields if f != "email"] + [
            "niveau_acces", "nom_organisation", "presences_validees", "badges", "visage_actif",
        ]

    def validate_email(self, value):
        return Utilisateur.objects.normalize_email(value).lower()

    def get_presences_validees(self, obj):
        return (
            DemandeParticipationCampagne.objects.filter(utilisateur=obj, date_arrivee__isnull=False).count()
            + DemandeParticipationEvenement.objects.filter(utilisateur=obj, date_arrivee__isnull=False).count()
        )

    def get_visage_actif(self, obj):
        return EmpreinteVisage.objects.filter(utilisateur=obj).exists()

    def get_badges(self, obj):
        total = self.get_presences_validees(obj)
        badges = []
        if total >= 1:
            badges.append({"code": "benevole_actif", "label": "Bénévole actif"})
        if total >= 5:
            badges.append({"code": "ambassadeur_solidaire", "label": "Ambassadeur solidaire"})
        return badges


class ChangementMotDePasseSerializer(serializers.Serializer):
    """US-UTIL-06 : ancien mot de passe vérifié, nouveau conforme et confirmé."""

    ancien_mot_de_passe = serializers.CharField(write_only=True)
    nouveau_mot_de_passe = serializers.CharField(write_only=True)
    confirmation = serializers.CharField(write_only=True)

    def validate_ancien_mot_de_passe(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Ancien mot de passe incorrect.")
        return value

    def validate(self, attrs):
        if attrs["nouveau_mot_de_passe"] != attrs["confirmation"]:
            raise serializers.ValidationError({"confirmation": "La confirmation ne correspond pas au nouveau mot de passe."})
        try:
            validate_password(attrs["nouveau_mot_de_passe"], self.context["request"].user)
        except Exception as exc:  # DjangoValidationError
            raise serializers.ValidationError({"nouveau_mot_de_passe": list(getattr(exc, "messages", [str(exc)]))})
        return attrs

    def save(self):
        user = self.context["request"].user
        user.set_password(self.validated_data["nouveau_mot_de_passe"])
        user.save(update_fields=["password"])
        return user


class ChangementStatutSerializer(serializers.Serializer):
    """US-UTIL-18 : suspendre (avec confirmation), réactiver ou désactiver un compte."""

    # « En attente » est réservé à la vérification de l'e-mail : un admin ne peut pas l'imposer.
    statut = serializers.ChoiceField(
        choices=[c for c in Utilisateur.Statut.choices if c[0] != Utilisateur.Statut.EN_ATTENTE]
    )
    confirmation = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if attrs["statut"] == Utilisateur.Statut.SUSPENDU and not attrs["confirmation"]:
            raise serializers.ValidationError({"confirmation": "Confirmez la suspension du compte."})
        return attrs


def _verifier_nouveau_mot_de_passe(attrs, user, champ="nouveau_mot_de_passe"):
    if attrs[champ] != attrs["confirmation"]:
        raise serializers.ValidationError({"confirmation": "La confirmation ne correspond pas au nouveau mot de passe."})
    try:
        validate_password(attrs[champ], user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({champ: list(exc.messages)})


class CompteVerrouille(exceptions.APIException):
    """429 : trop de tentatives échouées, le compte est verrouillé temporairement."""

    status_code = 429
    default_detail = "Trop de tentatives échouées."
    default_code = "compte_verrouille"


def _echec(message, code, classe=exceptions.AuthenticationFailed, **extra):
    # Le `code` est renvoyé dans le corps pour que le front adapte l'affichage.
    return classe({"detail": message, "code": code, **extra})


def _verrouille(user):
    minutes = securite.minutes_restantes(user)
    return _echec(
        f"Trop de tentatives échouées : compte verrouillé. Réessayez dans {minutes} minute{'s' if minutes > 1 else ''}.",
        "compte_verrouille",
        CompteVerrouille,
        minutes=minutes,
    )


def _jetons(serializer_class, user):
    refresh = serializer_class.get_token(user)
    if jwt_settings.UPDATE_LAST_LOGIN:
        update_last_login(None, user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


IDENTIFIANTS_INCORRECTS = "E-mail ou mot de passe incorrect."


class ConnexionSerializer(TokenObtainPairSerializer):
    """
    Connexion JWT, étape 1 (e-mail + mot de passe).
    - 5 échecs consécutifs verrouillent le compte 15 minutes (anti-bruteforce) ;
    - seuls les comptes « Actif » se connectent (en attente de vérification, suspendu, désactivé : refus explicite) ;
    - si la 2FA est activée, renvoie un jeton intermédiaire au lieu des JWT : voir Connexion2faSerializer ;
    - chaque tentative reçoit un score de risque (detection.py). Connexion suspecte sans 2FA : un code est
      envoyé par e-mail et la réponse est la même qu'avec la 2FA, avec `methode: "email"`.
    """

    messages_statut = {
        Utilisateur.Statut.EN_ATTENTE: "Adresse e-mail non vérifiée : cliquez sur le lien reçu par e-mail pour activer votre compte.",
        Utilisateur.Statut.SUSPENDU: "Compte suspendu : connexion impossible.",
        Utilisateur.Statut.DESACTIVE: "Compte désactivé : connexion impossible.",
    }

    def validate(self, attrs):
        password = attrs.get("password", "")
        user = Utilisateur.objects.filter(email__iexact=attrs.get(self.username_field, "")).first()
        if user is None:
            # Même coût qu'un vrai contrôle : le temps de réponse ne révèle pas si l'e-mail existe.
            Utilisateur().set_password(password)
            raise _echec(IDENTIFIANTS_INCORRECTS, "identifiants_incorrects")
        if user.est_verrouille:
            raise _verrouille(user)
        contexte = detection.contexte_de(self.context.get("request"))
        if not user.check_password(password):
            verrouille = securite.enregistrer_echec(user)
            detection.journaliser(user, contexte, JournalConnexion.Resultat.ECHEC_MOT_DE_PASSE)
            if verrouille:
                raise _verrouille(user)
            raise _echec(IDENTIFIANTS_INCORRECTS, "identifiants_incorrects")
        if user.statut != Utilisateur.Statut.ACTIF:
            code = "email_non_verifie" if user.statut == Utilisateur.Statut.EN_ATTENTE else "compte_inactif"
            raise _echec(self.messages_statut[user.statut], code)

        self.user = user
        analyse = detection.analyser(user, contexte)
        if user.totp_actif or analyse.suspecte:
            # Le compteur d'échecs n'est remis à zéro qu'après le code : sinon, connaître le mot de passe
            # permettrait d'essayer les codes à 6 chiffres sans limite.
            entree = detection.journaliser(user, contexte, JournalConnexion.Resultat.VERIFICATION, analyse)
            if user.totp_actif:
                jeton = securite.jeton_deux_facteurs(user, securite.METHODE_TOTP, entree.pk)
            else:
                code = securite.nouveau_code_email()
                jeton = securite.jeton_deux_facteurs(user, securite.METHODE_EMAIL, entree.pk, code)
                securite.envoyer_code_connexion(user, code, contexte, analyse.motifs)
            methode = securite.METHODE_TOTP if user.totp_actif else securite.METHODE_EMAIL
            return {"2fa_requise": True, "jeton_2fa": jeton, "methode": methode}
        securite.reinitialiser_echecs(user)
        detection.journaliser(user, contexte, JournalConnexion.Resultat.REUSSIE, analyse)
        return _jetons(type(self), user)


class Connexion2faSerializer(serializers.Serializer):
    """
    Connexion, étape 2 : jeton intermédiaire + code -> JWT.
    Le code vient de l'application d'authentification (2FA) ou de l'e-mail envoyé pour une connexion suspecte.
    """

    jeton_2fa = serializers.CharField()
    code = serializers.CharField(max_length=10)

    def validate(self, attrs):
        etape = securite.compte_depuis_jeton_deux_facteurs(attrs["jeton_2fa"])
        if etape is None or etape.user.statut != Utilisateur.Statut.ACTIF:
            raise _echec("Session de connexion expirée : saisissez à nouveau votre mot de passe.", "jeton_2fa_invalide")
        user = etape.user
        if user.est_verrouille:
            raise _verrouille(user)
        if not securite.verifier_code(etape, attrs["code"]):
            verrouille = securite.enregistrer_echec(user)
            contexte = detection.contexte_de(self.context.get("request"))
            detection.journaliser(user, contexte, JournalConnexion.Resultat.ECHEC_CODE)
            if verrouille:
                raise _verrouille(user)
            raise _echec("Code incorrect ou expiré.", "code_2fa_incorrect")
        # Mise à jour conditionnelle et atomique : deux requêtes simultanées avec le même jeton
        # ne peuvent pas réussir toutes les deux. La connexion rejoint aussi les habitudes du compte.
        consomme = JournalConnexion.objects.filter(
            pk=etape.journal_id, utilisateur=user, resultat=JournalConnexion.Resultat.VERIFICATION
        ).update(resultat=JournalConnexion.Resultat.REUSSIE)
        if not consomme:
            raise _echec("Session de connexion expirée : saisissez à nouveau votre mot de passe.", "jeton_2fa_invalide")
        securite.reinitialiser_echecs(user)
        entree = JournalConnexion.objects.get(pk=etape.journal_id)
        if entree.suspecte and etape.methode == securite.METHODE_TOTP:
            securite.envoyer_alerte_connexion(user, entree)
        return _jetons(ConnexionSerializer, user)


class EmailSerializer(serializers.Serializer):
    """Mot de passe oublié et renvoi du lien de vérification."""

    email = serializers.EmailField()


class ReinitialisationMotDePasseSerializer(serializers.Serializer):
    """Nouveau mot de passe à partir du lien reçu par e-mail (usage unique, durée limitée)."""

    uid = serializers.CharField()
    jeton = serializers.CharField()
    nouveau_mot_de_passe = serializers.CharField(write_only=True)
    confirmation = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = securite.compte_depuis_reinitialisation(attrs["uid"], attrs["jeton"])
        if user is None:
            raise serializers.ValidationError(
                {"jeton": "Ce lien est invalide, expiré ou a déjà été utilisé. Demandez un nouveau lien."}
            )
        _verifier_nouveau_mot_de_passe(attrs, user)
        attrs["user"] = user
        return attrs

    def save(self):
        user = self.validated_data["user"]
        user.set_password(self.validated_data["nouveau_mot_de_passe"])
        user.save(update_fields=["password"])
        securite.reinitialiser_echecs(user)
        return user


class VerificationEmailSerializer(serializers.Serializer):
    jeton = serializers.CharField()


class CodeTotpSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=10)


class DesactivationTotpSerializer(CodeTotpSerializer):
    mot_de_passe = serializers.CharField(write_only=True)


class JournalConnexionSerializer(serializers.ModelSerializer):
    """Une tentative de connexion, telle que l'utilisateur la voit dans « Activité de connexion »."""

    resultat_label = serializers.CharField(source="get_resultat_display", read_only=True)

    class Meta:
        model = JournalConnexion
        fields = ["id", "date", "ip", "appareil", "methode", "resultat", "resultat_label", "score_risque", "suspecte", "motifs"]
        read_only_fields = fields


class JournalConnexionAdminSerializer(JournalConnexionSerializer):
    """Connexions suspectes vues par un admin : avec le compte concerné."""

    utilisateur = serializers.SerializerMethodField()

    class Meta(JournalConnexionSerializer.Meta):
        fields = [*JournalConnexionSerializer.Meta.fields, "utilisateur"]
        read_only_fields = fields

    def get_utilisateur(self, obj):
        u = obj.utilisateur
        return {"id": u.id, "email": u.email, "nom_complet": u.nom_complet, "statut": u.statut}


# --------------------------------------------------------------------------- connexion par le visage
class ActivationVisageSerializer(serializers.Serializer):
    """
    Activation de la connexion par le visage (Mon compte) : mot de passe, consentement explicite et
    3 images de face. Seule l'empreinte chiffrée est enregistrée (visage.py).
    """

    mot_de_passe = serializers.CharField(write_only=True)
    consentement = serializers.BooleanField()
    images = serializers.ListField(
        child=serializers.CharField(), min_length=visage.IMAGES_ACTIVATION, max_length=visage.IMAGES_ACTIVATION
    )

    def validate_mot_de_passe(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Mot de passe incorrect.")
        return value

    def validate_consentement(self, value):
        if not value:
            raise serializers.ValidationError("Votre accord est nécessaire pour enregistrer l'empreinte de votre visage.")
        return value

    def validate(self, attrs):
        user = self.context["request"].user
        try:
            empreinte = visage.empreinte_activation(attrs["images"])
        except visage.ErreurVisage as exc:
            raise serializers.ValidationError({"images": exc.message, "code": exc.code})
        if visage.compte_du_meme_visage(empreinte, user) is not None:
            raise serializers.ValidationError(
                {"images": "Ce visage est déjà utilisé pour se connecter à un autre compte.", "code": "visage_deja_utilise"}
            )
        attrs["empreinte"] = empreinte
        return attrs

    def save(self):
        user = self.context["request"].user
        EmpreinteVisage.objects.update_or_create(
            utilisateur=user,
            defaults={
                "empreinte": visage.chiffrer(self.validated_data["empreinte"]),
                "date_activation": timezone.now(),
                "derniere_utilisation": None,
                "nombre_connexions": 0,
            },
        )
        return user


class DefiVisageSerializer(serializers.Serializer):
    email = serializers.EmailField()


class ImageVisageInvalide(exceptions.APIException):
    """400 : image inutilisable (aucun visage, floue…) ; ne compte pas comme un échec de connexion."""

    status_code = 400
    default_code = "image_invalide"


VISAGE_NON_RECONNU = "Visage non reconnu. Réessayez ou connectez-vous avec votre mot de passe."
DEFI_EXPIRE = "Le délai est dépassé : recommencez la reconnaissance."


class ConnexionVisageSerializer(serializers.Serializer):
    """
    Connexion sans mot de passe : jeton du défi + [image de face, image tête tournée] -> JWT.
    Garde-fous, dans l'ordre : défi valable une seule fois ; compte non verrouillé ; images exploitables ;
    tête tournée dans le sens demandé (contre les photos) ; visage identique à l'empreinte (un échec compte
    comme un mauvais mot de passe : 5 échecs verrouillent le compte) ; compte actif ; appareil déjà
    utilisé avec le mot de passe et connexion non suspecte ; 2FA demandée si elle est active.
    """

    jeton = serializers.CharField()
    images = serializers.ListField(child=serializers.CharField(), min_length=2, max_length=2)

    def validate(self, attrs):
        defi = visage.lire_defi(attrs["jeton"])
        # cache.add n'écrit que si la clé n'existe pas : un même défi ne peut pas servir deux fois.
        if defi is None or not cache.add(f"visage-defi:{defi['n']}", 1, settings.VISAGE_DEFI_DUREE):
            raise _echec(DEFI_EXPIRE, "defi_expire")
        user = Utilisateur.objects.filter(email__iexact=defi["e"]).select_related("visage").first()
        empreinte = getattr(user, "visage", None) if user else None
        if user is not None and user.est_verrouille:
            raise _verrouille(user)
        try:
            face, tourne = (visage.analyser_image(visage.decoder_image(image)) for image in attrs["images"])
        except visage.ErreurVisage as exc:
            raise _echec(exc.message, exc.code, ImageVisageInvalide)
        if empreinte is None:
            raise _echec(VISAGE_NON_RECONNU, "visage_non_reconnu")
        contexte = detection.contexte_de(self.context.get("request"))
        if not visage.verifier_defi(defi["d"], face, tourne):
            detection.journaliser(user, contexte, JournalConnexion.Resultat.ECHEC_VISAGE, methode=JournalConnexion.Methode.VISAGE)
            raise _echec(
                "Mouvement non reconnu : regardez la caméra, puis tournez franchement la tête du côté indiqué.",
                "defi_non_releve",
            )
        stockee = visage.dechiffrer(empreinte.empreinte)
        if stockee is None or visage.similarite(face.empreinte, stockee) < settings.VISAGE_SEUIL:
            verrouille = securite.enregistrer_echec(user)
            detection.journaliser(user, contexte, JournalConnexion.Resultat.ECHEC_VISAGE, methode=JournalConnexion.Methode.VISAGE)
            if verrouille:
                raise _verrouille(user)
            raise _echec(VISAGE_NON_RECONNU, "visage_non_reconnu")
        if user.statut != Utilisateur.Statut.ACTIF:
            code = "email_non_verifie" if user.statut == Utilisateur.Statut.EN_ATTENTE else "compte_inactif"
            raise _echec(ConnexionSerializer.messages_statut[user.statut], code)

        analyse = detection.analyser(user, contexte)
        if analyse.suspecte or not detection.appareil_connu(user, contexte):
            raise _echec(
                "Pour votre sécurité, la connexion par le visage ne fonctionne que sur un appareil où vous vous êtes "
                "déjà connecté avec votre mot de passe. Utilisez votre mot de passe cette fois-ci.",
                "visage_appareil_inconnu",
                exceptions.PermissionDenied,
            )
        EmpreinteVisage.objects.filter(pk=empreinte.pk).update(
            derniere_utilisation=timezone.now(), nombre_connexions=F("nombre_connexions") + 1
        )
        if user.totp_actif:
            entree = detection.journaliser(
                user, contexte, JournalConnexion.Resultat.VERIFICATION, analyse, JournalConnexion.Methode.VISAGE
            )
            return {"2fa_requise": True, "jeton_2fa": securite.jeton_deux_facteurs(user, securite.METHODE_TOTP, entree.pk), "methode": "totp"}
        securite.reinitialiser_echecs(user)
        detection.journaliser(user, contexte, JournalConnexion.Resultat.REUSSIE, analyse, JournalConnexion.Methode.VISAGE)
        return _jetons(ConnexionSerializer, user)
