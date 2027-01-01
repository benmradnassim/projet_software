from django.db import migrations, models


def copy_event_dates(apps, schema_editor):
    Closure = apps.get_model("api", "EventAttendanceClosure")
    alias = schema_editor.connection.alias
    for closure in Closure.objects.using(alias).select_related("event").iterator():
        Closure.objects.using(alias).filter(pk=closure.pk).update(
            event_date_at_close=closure.event.date_evenement
        )


class Migration(migrations.Migration):
    dependencies = [("api", "0020_attendancefeaturesnapshot")]

    operations = [
        migrations.AddField(
            model_name="eventattendanceclosure",
            name="event_date_at_close",
            field=models.DateTimeField(null=True),
        ),
        migrations.RunPython(copy_event_dates, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="eventattendanceclosure",
            name="event_date_at_close",
            field=models.DateTimeField(),
        ),
    ]
