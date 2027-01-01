import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0022_qrvalidationattempt_provenance"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="QRBehaviorReview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("decision", models.CharField(choices=[("expected", "Comportement attendu"), ("unusual", "Comportement inhabituel confirmé"), ("inconclusive", "Non concluant")], db_index=True, max_length=12)),
                ("reviewed_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("note", models.CharField(blank=True, default="", max_length=240)),
                ("attempt", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="behavior_review", to="api.qrvalidationattempt")),
                ("reviewed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="qr_behavior_reviews", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-reviewed_at", "-pk"]},
        ),
    ]

