"""SupportRequest becomes ConcernReport, and the topic is removed: every message is now a reported concern.

Messages that were already saved are kept.
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RenameModel(old_name="SupportRequest", new_name="ConcernReport"),
        migrations.RemoveField(model_name="concernreport", name="topic"),
        migrations.AlterField(
            model_name="concernreport",
            name="user",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="concern_reports",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
