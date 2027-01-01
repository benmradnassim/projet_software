from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UtilisateurManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Une adresse e-mail est obligatoire.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Utilisateur.Role.ADMIN)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("Un superutilisateur doit avoir is_staff et is_superuser à True.")
        return self._create_user(email, password, **extra_fields)

class Utilisateur(AbstractUser):
    class Role(models.TextChoices):
        UTILISATEUR = "utilisateur", "Utilisateur"
        CITOYEN = "citoyen", "Citoyen"
        ORGANISATEUR = "organisateur", "Organisateur"
        ADMIN = "admin", "Admin"

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"  # adresse e-mail pas encore vérifiée
        ACTIF = "actif", "Actif"
        SUSPENDU = "suspendu", "Suspendu"
        DESACTIVE = "desactive", "Désactivé"

    username = None
    email = models.EmailField(unique=True)
    prenom = models.CharField(max_length=100, blank=True)
    telephone = models.CharField(max_length=30, blank=True)
    date_inscription = models.DateTimeField(default=timezone.now, editable=False)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.ACTIF)
    adresse = models.CharField(max_length=255, blank=True)
    ville = models.CharField(max_length=100, blank=True)
    date_naissance = models.DateField(null=True, blank=True)
    niveau_acces = models.CharField(max_length=100, blank=True)
    nom_organisation = models.CharField(max_length=200, blank=True)
    date_validation = models.DateField(null=True, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.UTILISATEUR)
    points = models.PositiveIntegerField(default=0)

    # Anti-bruteforce : échecs consécutifs et fin du verrouillage temporaire.
    echecs_connexion = models.PositiveSmallIntegerField(default=0)
    verrouille_jusqua = models.DateTimeField(null=True, blank=True)

    # Double authentification TOTP (application d'authentification).
    totp_secret = models.CharField(max_length=64, blank=True)
    totp_actif = models.BooleanField(default=False)
    # Dernier pas de temps accepté : un même code ne peut pas servir deux fois.
    totp_dernier_pas = models.BigIntegerField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]
    objects = UtilisateurManager()

    @property
    def est_admin(self):
        return self.is_staff or self.role == self.Role.ADMIN

    def save(self, *args, **kwargs):
        # Un compte en attente de vérification, suspendu ou désactivé ne peut plus s'authentifier (connexion et jetons JWT).
        self.is_active = self.statut == self.Statut.ACTIF
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "statut" in update_fields:
            kwargs["update_fields"] = {*update_fields, "is_active"}
        super().save(*args, **kwargs)

    @property
    def est_verrouille(self):
        return self.verrouille_jusqua is not None and self.verrouille_jusqua > timezone.now()

    @property
    def nom_complet(self):
        return self.get_full_name() or self.email

    def __str__(self):
        return self.nom_complet


class JournalConnexion(models.Model):
    """
    Une tentative de connexion sur un compte existant, avec son score de risque calculé par
    `detection.py`. Sert d'historique au modèle IA (connexions habituelles du compte), à la page
    « Activité de connexion » de l'utilisateur et à la liste des connexions suspectes de l'admin.
    Les entrées de plus de CONNEXION_JOURNAL_JOURS jours sont supprimées automatiquement.
    """

    class Resultat(models.TextChoices):
        REUSSIE = "reussie", "Réussie"
        ECHEC_MOT_DE_PASSE = "echec_mot_de_passe", "Mot de passe incorrect"
        ECHEC_CODE = "echec_code", "Code incorrect"
        VERIFICATION = "verification", "Vérification demandée"
        ECHEC_VISAGE = "echec_visage", "Visage non reconnu"

    class Methode(models.TextChoices):
        MOT_DE_PASSE = "mot_de_passe", "Mot de passe"
        VISAGE = "visage", "Visage"

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="connexions")
    date = models.DateTimeField(default=timezone.now, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    reseau = models.CharField(max_length=64, blank=True)  # préfixe IP (/24 en IPv4, /48 en IPv6)
    appareil = models.CharField(max_length=60, blank=True)  # ex. « Chrome · Windows »
    user_agent = models.CharField(max_length=255, blank=True)
    echecs_avant = models.PositiveSmallIntegerField(default=0)
    resultat = models.CharField(max_length=20, choices=Resultat.choices)
    score_risque = models.FloatField(null=True, blank=True)
    suspecte = models.BooleanField(default=False, db_index=True)
    motifs = models.JSONField(default=list, blank=True)
    methode = models.CharField(max_length=20, choices=Methode.choices, default=Methode.MOT_DE_PASSE)

    class Meta:
        ordering = ["-date"]
        verbose_name = "connexion"

    def __str__(self):
        return f"{self.utilisateur} · {self.get_resultat_display()} · {self.date:%d/%m/%Y %H:%M}"


class EmpreinteVisage(models.Model):
    """
    Connexion par le visage (facultative) : empreinte faciale d'un compte, calculée par `visage.py`.
    Seul un vecteur de 128 nombres est conservé, chiffré (Fernet) : jamais la photo. L'empreinte ne
    permet pas de reconstituer le visage. Supprimée avec le compte ou dès que l'utilisateur désactive
    la fonction.
    """

    utilisateur = models.OneToOneField(Utilisateur, on_delete=models.CASCADE, related_name="visage")
    empreinte = models.BinaryField()
    date_activation = models.DateTimeField(default=timezone.now)
    derniere_utilisation = models.DateTimeField(null=True, blank=True)
    nombre_connexions = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "connexion par le visage"
        verbose_name_plural = "connexions par le visage"

    def __str__(self):
        return f"Visage de {self.utilisateur}"
