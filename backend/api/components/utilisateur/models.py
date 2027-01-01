from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone
from api.components.provenance import DataProvenance, ProvenanceQuerySet, ProvenanceTrackedModel, _REAL_USER_CREATION_TOKEN


class UtilisateurManager(BaseUserManager.from_queryset(ProvenanceQuerySet)):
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

    def create_real_user(self, email, password=None, **extra_fields):
        """Create a platform registration through the sole trusted real-origin path."""
        if not email:
            raise ValueError("Une adresse e-mail est obligatoire.")
        if extra_fields.get("is_demo", False):
            raise ValueError("Un compte de démonstration ne peut pas être créé comme réel.")
        extra_fields.pop("data_provenance", None)
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db, _provenance_authority=_REAL_USER_CREATION_TOKEN)
        return user

    def create_demo_user(self, email, password=None, **extra_fields):
        extra_fields["is_demo"] = True
        extra_fields.pop("data_provenance", None)
        return self.create_user(email=email, password=password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Utilisateur.Role.ADMIN)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("Un superutilisateur doit avoir is_staff et is_superuser à True.")
        return self._create_user(email, password, **extra_fields)

class Utilisateur(AbstractUser, ProvenanceTrackedModel):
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
    is_demo = models.BooleanField(default=False, editable=False, db_index=True)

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

    def infer_data_provenance(self):
        return DataProvenance.DEMO if self.is_demo else DataProvenance.UNKNOWN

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
