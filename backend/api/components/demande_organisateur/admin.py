"""Django admin registration for DemandeOrganisateur."""
from django.contrib import admin

from api.models import DemandeOrganisateur


@admin.register(DemandeOrganisateur)
class DemandeOrganisateurAdmin(admin.ModelAdmin):
    list_display = ("id", "nom_structure", "utilisateur", "statut", "score_ia", "date_demande", "traite_par")
    list_filter = ("statut",)
    search_fields = ("nom_structure", "motif", "utilisateur__email")
    readonly_fields = ("score_ia", "analyse", "date_demande")
