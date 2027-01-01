import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("api", "0021_eventattendanceclosure_event_date_at_close")]

    operations = [
        migrations.AlterField(
            model_name="qrvalidationattempt",
            name="reason",
            field=models.CharField(
                choices=[
                    ("success", "Validation réussie"),
                    ("malformed", "Format invalide"),
                    ("unknown", "Code introuvable"),
                    ("wrong_organizer", "Organisateur non propriétaire"),
                    ("not_accepted", "Participation non acceptée"),
                    ("already_used", "Présence déjà enregistrée"),
                    ("unauthorized_role", "Rôle non autorisé"),
                    ("event_closed", "Pointage clôturé"),
                    ("too_early", "Scan avant la fenêtre autorisée"),
                ],
                max_length=24,
            ),
        ),
        migrations.AddField(
            model_name="qrvalidationattempt",
            name="scanner_is_demo",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="qrvalidationattempt",
            name="participant_is_demo",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="qrvalidationattempt",
            name="participation_campagne",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="qr_validation_attempts",
                to="api.demandeparticipationcampagne",
            ),
        ),
        migrations.AddField(
            model_name="qrvalidationattempt",
            name="participation_evenement",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="qr_validation_attempts",
                to="api.demandeparticipationevenement",
            ),
        ),
    ]
