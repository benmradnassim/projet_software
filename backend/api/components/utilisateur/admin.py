"""Django admin configuration for users."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from api.models import EmpreinteVisage, JournalConnexion, Utilisateur
@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    ordering = ("email",)
    list_display = ("email", "first_name", "last_name", "role", "statut", "is_staff")
    search_fields = ("email", "first_name", "last_name", "ville")
    fieldsets = ((None, {"fields": ("email", "password")}), ("Identit?", {"fields": ("first_name", "last_name", "prenom", "telephone", "date_naissance", "adresse", "ville")}), ("Organisation", {"fields": ("nom_organisation", "date_validation", "role", "statut", "niveau_acces")}), ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}), ("Dates", {"fields": ("last_login", "date_inscription")}), ("Sécurité", {"fields": ("echecs_connexion", "verrouille_jusqua", "totp_actif")}))
    readonly_fields = ("echecs_connexion",)
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "first_name", "last_name", "password1", "password2")}),)


@admin.register(JournalConnexion)
class JournalConnexionAdmin(admin.ModelAdmin):
    list_display = ("date", "utilisateur", "resultat", "methode", "appareil", "ip", "score_risque", "suspecte")
    list_filter = ("resultat", "methode", "suspecte")
    search_fields = ("utilisateur__email", "ip", "appareil")
    readonly_fields = [f.name for f in JournalConnexion._meta.fields]


@admin.register(EmpreinteVisage)
class EmpreinteVisageAdmin(admin.ModelAdmin):
    """L'empreinte chiffrée n'est jamais affichée ; un admin peut seulement la supprimer."""

    list_display = ("utilisateur", "date_activation", "derniere_utilisation", "nombre_connexions")
    search_fields = ("utilisateur__email",)
    fields = ("utilisateur", "date_activation", "derniere_utilisation", "nombre_connexions")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False
