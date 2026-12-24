"""Step 3: the resume became optional, so the profile belongs to the user, not the resume."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def delete_profiles(apps, schema_editor):
    # Only test/dev data existed when this ran; profiles can't be mapped without a user link.
    apps.get_model("resumes", "Profile").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("resumes", "0001_initial"),
        ("searches", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(delete_profiles, migrations.RunPython.noop),
        migrations.RemoveField(model_name="profile", name="resume"),
        migrations.AddField(
            model_name="profile",
            name="user",
            field=models.OneToOneField(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="profile",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="profile",
            name="user",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="profile",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="profile",
            name="description",
            field=models.TextField(
                blank=True,
                max_length=5000,
                help_text="Free text: the user's experience and the job they are looking for.",
            ),
        ),
        migrations.AlterField(
            model_name="profile",
            name="extracted",
            field=models.JSONField(
                blank=True, default=dict, help_text="Resume parser output + evidence, for debugging."
            ),
        ),
    ]
